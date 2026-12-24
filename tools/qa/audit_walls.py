"""Wall audit (heights and floors are not probed): nothing hurts anything on the far side of a solid wall.

A thin wall stands between attacker and target, well inside weapon and monster reach:
  * player-melee   every player weapon swing.
  * player-spell   every offensive spell cast by the player.
  * monster        every species fighting the player (melee, bolts, beams, ground spells, novas).
  * ally           every species fighting as the player's companion.
"""
from __future__ import annotations

import random
import sys

if __package__ in (None, ""):
    import pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.qa.common import Finding, main_for
from tools.qa.harness import WallWorld, controller, creature, simulate

from assets.items import ITEM_CATALOG
from assets.magic import SPELL_CATALOG
from assets.monsters import MONSTER_TYPES
from assets.weapons import InventoryStaffWeapon
from assets.weapons.base import weapon_from_inventory_item
from core.spellbook import _make_entry

AUDIT = "walls"
GAP = 1.5                      # attacker to target, centre to centre
WALL = WallWorld(GAP / 2.0)
FOE = "ogre"


def _weapons():
    c = controller()
    seen = set()
    for item in ITEM_CATALOG.values():
        if getattr(item, "category", "") != "weapon":
            continue
        entry = item.to_inventory_item(rng=random.Random(0))
        c.equip(weapon_from_inventory_item(entry))
        key = (type(c.weapon).__name__, round(float(c.weapon.reach), 2))
        if key not in seen:
            seen.add(key)
            yield item.id, entry


def check_player_weapons() -> list[Finding]:
    out = []
    for item_id, entry in _weapons():
        c = controller()
        c.equip(weapon_from_inventory_item(entry))
        foe = creature(FOE, 0.0, GAP, frozen=True)
        before = foe.hp
        inv = _ammo_bag(getattr(c.weapon, "ammo_type", ""))
        for _ in range(12):
            c.cooldown_timer = 0.0
            c.try_attack(0.0, 0.0, 0.0, 0.0, [foe], rng=random.Random(2), world=WALL, inventory=inv)
            simulate(c, [foe], WALL, 0.5)
        if foe.hp < before:
            out.append(Finding(AUDIT, "player-weapon", type(c.weapon).__name__, f"{item_id} hit through a wall"))
    return out


def _ammo_bag(ammo_type: str):
    if not ammo_type:
        return None

    class Bag:
        def consume_ammo(self, kind, n):
            return ITEM_CATALOG[kind].to_inventory_item()

        def count_ammo(self, kind):
            return 99

    return Bag()


def check_player_spells(spell_ids=None) -> list[Finding]:
    out = []
    for sid, spell in sorted(SPELL_CATALOG.items()):
        if spell_ids is not None and sid not in spell_ids:
            continue
        if str(spell.effect_type) not in ("damage", "debuff") or getattr(spell, "target_type", "") != "enemy":
            continue
        c = controller()
        c.weapon = InventoryStaffWeapon("spellbook", "audit staff", source_item=_make_entry(sid))
        foe = creature(FOE, 0.0, 3.0, frozen=True)
        wall = WallWorld(1.5)
        before = foe.hp
        c.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [foe], target=foe, world=wall, rng=random.Random(3))
        simulate(c, [foe], wall, 4.0)
        if foe.hp < before:
            out.append(Finding(AUDIT, "player-spell", sid, "damaged a foe behind a wall"))
    return out


def check_monsters(species, seconds: float) -> list[Finding]:
    out = []
    for sp in species:
        c = controller()
        m = creature(sp, 0.0, GAP)
        if m.never_engages or m.is_player_ally:
            continue
        m.engaged = True
        random.seed(1)
        events = []
        for _ in range(int(seconds / 0.5)):
            step = simulate(c, [m], WALL, 0.5)
            # Phasing and teleporting species may legitimately get to the player's side; stop judging there.
            if m.z <= WALL.wall_z:
                break
            events += step
        if any(e.kind == "player_hurt" for e in events):
            how = next((e.message for e in events if e.kind == "player_hurt"), "")
            out.append(Finding(AUDIT, "monster", sp, how or "damaged the player through a wall"))
    return out


def check_allies(species, seconds: float) -> list[Finding]:
    out = []
    for sp in species:
        ally = creature(sp, 0.0, 0.0, ally=True)
        if ally.never_engages:
            continue
        foe = creature(FOE, 0.0, GAP, frozen=True)
        c = controller()
        random.seed(1)
        before = foe.hp
        # The player stands on the companion's side so it follows them into the wall rather than leaving.
        simulate(c, [ally, foe], WALL, seconds, player=(0.0, 0.0, -1.0))
        if foe.hp < before and ally.z < WALL.wall_z:
            out.append(Finding(AUDIT, "ally", sp, "damaged a foe through a wall"))
    return out


def run(quick: bool = False) -> list[Finding]:
    species = sorted(MONSTER_TYPES)
    seconds = 4.0 if quick else 20.0
    return (check_player_weapons() + check_player_spells() + check_monsters(species, seconds)
            + check_allies(species, seconds))


if __name__ == "__main__":
    sys.exit(main_for(AUDIT, run))
