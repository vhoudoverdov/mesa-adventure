"""Dead-end audit: every Catch Book entry, recipe, species and delivery target can actually be obtained.

  * fish / herb / mineral  each species has water, a node or a vein somewhere, and a tool able to take it is sold.
  * dish / potion / forge  every ingredient is obtainable and no recipe asks for a level above the cap.
  * monster                every species is placed in a zone, or spawned by name by some other system.
  * quest                  every objective kind the Notice Board posts is reported by the game, and couriers go to
                           people who exist.

Nothing in the professions is gated by season or weather (time of day only weights fishing), so none is modelled.
"""
from __future__ import annotations

import random
import re
import sys

if __package__ in (None, ""):
    import pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.qa.common import REPO_ROOT, Finding, main_for
from tools.qa.audit_money import _shelves
from tools.qa.zones import dungeon_themes, interiors, overworld, tomb_rooms

from assets.items.tool_catalog import tool_tier_of_item
from assets.monsters import MONSTER_TYPES
from assets.professions import alchemy, fishing, forgecraft, herbalism, mining
from assets.professions.cooking import DISH_CATALOG
from core.emergence import EmergenceManager
from world import farshore_data as farshore
from world.overworld_data import dominant_biome, sample_terrain_height, sample_water_level

AUDIT = "progress"
LEVEL_CAP = 99


def _tool_tiers() -> dict[str, int]:
    """Best tool tier of each kind that any vendor sells."""
    best = {"fishing_rod": 1, "sickle": 1, "pickaxe": 1}
    for shelf in _shelves().values():
        for item in shelf:
            kind = str(getattr(item, "subtype", ""))
            if kind in best:
                best[kind] = max(best[kind], tool_tier_of_item(item.to_inventory_item(rng=random.Random(0))))
    return best


def _water_biomes(step: float = 3.0, half: float = 260.0) -> set[str]:
    out = set()
    n = int(half * 2 / step)
    for i in range(n):
        for j in range(n):
            x, z = -half + i * step, -half + j * step
            if sample_terrain_height(x, z) < sample_water_level(x, z) - 0.04:
                out.add(dominant_biome(x, z))
    out.update(dominant_biome(px, pz) for px, pz, _r in farshore.ALL_PONDS)  # the Far Shore lies off this scan
    out.update(dominant_biome(x, z) for _species, x, z, _face in farshore.FLATS_SPAWNS)
    return out


class _Pick(random.Random):
    """`choices` records the whole candidate pool instead of sampling it."""

    pool: list = []

    def choices(self, population, weights=None, k=1, **_kw):
        self.pool = [p for p, w in zip(population, weights or [1] * len(population)) if w > 0]
        return [population[0]]


def _world_contents(seeds):
    """Every species placed somewhere, plus the `(deposit type, biome)` of every vein."""
    species, veins = set(), set()
    zone = overworld()
    species.update(m.species_id for m in zone.data.monsters)
    veins.update((d.deposit_type, d.biome) for d in zone.data.ore_deposits)
    herbs = {n.herb_id for n in zone.data.herb_nodes}
    for interior in interiors():
        species.update(m.species_id for m in getattr(interior.data, "monsters", ()) or ())
    for theme in dungeon_themes():
        for seed in seeds:
            for _dungeon, room in tomb_rooms(theme, seed):
                species.update(m.species_id for m in room.data.spec.monsters)
                veins.update((d.deposit_type, d.biome) for d in room.data.ore_deposits)
    return species, veins, herbs


def check_fish(rod: int) -> tuple[list[Finding], set[str]]:
    catchable = set()
    for biome in _water_biomes():
        picker = _Pick()
        fishing.roll_fish_catch(biome, "day", LEVEL_CAP, rng=picker, tool_tier=rod)
        catchable.update(f.id for f in picker.pool)
    out = [Finding(AUDIT, "fish", f.id, f"no {f.biome} water or rod tier to land it")
           for f in fishing.FISH_CATALOG if f.id not in catchable]
    # Pond-only species are bred at the inn rather than caught wild.
    return out, catchable | {f.id for f in fishing.POND_CATALOG}


def check_herbs(nodes: set[str], sickle: int) -> tuple[list[Finding], set[str]]:
    out, obtainable = [], set()
    for herb in herbalism.HERB_CATALOG:
        if herb.id not in nodes:
            out.append(Finding(AUDIT, "herb", herb.id, "no node grows it anywhere"))
        elif herb.required_tool_tier > sickle:
            out.append(Finding(AUDIT, "herb", herb.id, f"needs a tier {herb.required_tool_tier} sickle none sells"))
        else:
            obtainable.add(herb.id)
    return out, obtainable


def check_minerals(veins: set[tuple[str, str]], pick: int) -> list[Finding]:
    rollable = set()
    for deposit_type, biome in veins:
        picker = _Pick()
        mining.roll_mineral_yield(deposit_type, biome, LEVEL_CAP, rng=picker)
        rollable.update(m.id for m in picker.pool)
    return [Finding(AUDIT, "mineral", m.id, f"no reachable {m.deposit_type} vein yields it")
            for m in mining.MINERAL_CATALOG if m.id not in rollable or m.required_tool_tier > pick]


def check_recipes(fish: set[str], herbs: set[str], veins: set[tuple[str, str]], shop: set[str]) -> list[Finding]:
    out = []
    gathered = fish | herbs
    for dish in DISH_CATALOG:
        missing = [s for s, _ in dish.ingredients if s not in gathered]
        if missing or dish.min_level > LEVEL_CAP:
            out.append(Finding(AUDIT, "dish", dish.id, f"missing {missing}" if missing else "level above cap"))
    dropped = {reagent for reagent, _chance in alchemy.MONSTER_REAGENT_DROPS.values()}
    sources = herbs | {r.id for r in alchemy.REAGENT_CATALOG if r.id in shop or r.id in dropped}
    have = {a for s in sources for a in alchemy.ingredient_aspects(s)}
    for potion in alchemy.POTION_CATALOG:
        missing = [a for a, _ in potion.reqs if a not in have]
        if missing or potion.min_level > LEVEL_CAP:
            out.append(Finding(AUDIT, "potion", potion.id, f"no source of {missing}" if missing else "level above cap"))
    deposits = {deposit_type for deposit_type, _biome in veins}
    for recipe in forgecraft.FORGE_RECIPES:
        missing = [d for d, _ in recipe.deposits if d not in deposits]
        if missing or recipe.min_level > LEVEL_CAP:
            out.append(Finding(AUDIT, "forge", recipe.id, f"no vein of {missing}" if missing else "level above cap"))
    return out


def _sources() -> dict[str, str]:
    files = [REPO_ROOT / "main.py"]
    for folder in ("core", "assets", "world", "ui"):
        files += (REPO_ROOT / folder).rglob("*.py")
    return {p.relative_to(REPO_ROOT).as_posix(): p.read_text(encoding="utf-8") for p in files}


def check_monsters(placed: set[str]) -> list[Finding]:
    sources = _sources()
    out = []
    for species, cls in sorted(MONSTER_TYPES.items()):
        if species in placed:
            continue
        own = cls.__module__.replace(".", "/") + ".py"
        named = re.compile(rf"[\"']{species}[\"']")
        # The registry, wiki text and element tables merely list species; anything else naming one can spawn it.
        if not any(named.search(text) for path, text in sources.items()
                   if path != own and path not in ("assets/monsters/__init__.py", "assets/monsters/lore.py",
                                                   "core/elements.py")):
            out.append(Finding(AUDIT, "monster", species, "placed nowhere and named by no spawner"))
    return out


def check_quests() -> list[Finding]:
    out: dict[str, Finding] = {}
    manager = EmergenceManager()
    people = {"fortress_notes"}
    zones = [overworld(), *interiors()]
    for zone in zones:
        for attr in ("npcs", "overworld_npcs"):
            people.update(n.npc_id for n in getattr(zone.data, attr, ()) or ())
    temple = next(z for z in zones if z.name == "temple")
    people.add(temple.data.cleric.npc_id)
    sources = _sources()
    reporting = sources["main.py"] + sources["assets/combat/controller.py"]
    reporters = {"gather_herb": "herb", "gather_fish": "fish", "gather_mine": "mine"}
    for seq in range(200):
        for kind in ("herb", "fish", "hunt", "mine", "message"):
            quest = manager._make_notice(kind, seq)
            for goal in quest.objectives if quest else ():
                if goal.kind == "deliver_message" and goal.target_id not in people:
                    out[goal.target_id] = Finding(AUDIT, "quest", f"courier:{goal.target_id}", "nobody by that id")
                if goal.kind in reporters:
                    heard = re.search(rf"record_gather\w*\(\s*[\"']{reporters[goal.kind]}[\"']", reporting)
                else:
                    method = {"defeat_monster": "record_monster_defeat", "deliver_message": "record_delivery"}
                    heard = f".{method.get(goal.kind, 'record_' + goal.kind)}(" in reporting
                if not heard:
                    out[goal.kind] = Finding(AUDIT, "quest", goal.kind, "nothing reports progress for it")
    return list(out.values())


def run(quick: bool = False) -> list[Finding]:
    tiers = _tool_tiers()
    species, veins, nodes = _world_contents((7,) if quick else (7, 11, 23, 101, 977))
    out, fish = check_fish(tiers["fishing_rod"])
    herb_out, herbs = check_herbs(nodes, tiers["sickle"])
    shop = {str(i.id) for shelf in _shelves().values() for i in shelf}
    out += herb_out + check_minerals(veins, tiers["pickaxe"]) + check_recipes(fish, herbs, veins, shop)
    out += check_monsters(species) + check_quests()
    if quick:
        out = [f for f in out if f.code != "monster"]  # rare spawns need the multi-seed sweep
    return out


if __name__ == "__main__":
    sys.exit(main_for(AUDIT, run))
