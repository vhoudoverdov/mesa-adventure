"""Ad hoc spell audit: does every spell hurt only foes and help only friends, and does damage scale by rank?

Everything is read from the live catalogs (`MAGIC_CATALOG`, `SPELL_CATALOG`, `MONSTER_TYPES`), so added or
changed spells and casters are covered without editing this file. Not part of the unit test suite.

Checks
  1. Declaration   every spell classifies as harm / help / dispel / neutral, and `target_type` agrees.
  2. Click target  `is_valid_staff_spell_target` accepts and rejects the right side for the player.
  3. AI factions   `can_cast_on` never lets monsters help explorers, or explorers help monsters.
  4. Player cast   each learnable-style spell is really cast and simulated; only the right side changes.
  5. Enemy cast    every projectile, ground spell and beam, fired by a monster, spares other monsters.
  6. Species sweep every monster fights the party for a while, hostile and then charmed.
  7. Damage ladder damage by rank and delivery shape; outliers are warnings, never failures.

Sides: "party" is the player plus `is_player_ally` creatures. A charmed monster counts as party.

Usage (from the mesa-adventure repo root; exit code 1 on any failure):
    .venv\\Scripts\\python.exe tools\\audit_spells.py
    .venv\\Scripts\\python.exe tools\\audit_spells.py --spell adept_heal --spell archmage_nova
    .venv\\Scripts\\python.exe tools\\audit_spells.py --no-sweep --strict
"""
from __future__ import annotations

import argparse
import random
import statistics
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from assets.combat import CombatController  # noqa: E402
from assets.magic import SPELL_CATALOG  # noqa: E402
from assets.magic.spells import MAGIC_CATALOG  # noqa: E402
from assets.monsters import MONSTER_TYPES, spawn_monster  # noqa: E402
from assets.weapons import InventoryStaffWeapon  # noqa: E402
from core import status_effects as st  # noqa: E402
from core.player_effects import PlayerEffectManager  # noqa: E402
from core.spell_targeting import GroundTarget, is_valid_staff_spell_target  # noqa: E402
from core.spellbook import _make_entry, is_learnable  # noqa: E402

DT = 0.05
FROZEN = 1e6  # stop timer that keeps a probe creature from acting
PLAYER_HP = 1000
ORIGIN = (0.0, 0.0, 0.0)
# Foes tried in order until the spell accepts one (Smite wants small undead, Charm a non-boss, ...).
PROBE_FOES = ("ogre", "skeleton", "zombie", "goblin")

fails: list[str] = []
warns: list[str] = []


def fail(check: str, subject: str, message: str) -> None:
    line = f"[{check}] {subject}: {message}"
    if line not in fails:
        fails.append(line)


def warn(check: str, subject: str, message: str) -> None:
    line = f"[{check}] {subject}: {message}"
    if line not in warns:
        warns.append(line)


class FlatWorld:
    colliders: tuple = ()

    def sample_ground(self, x: float, z: float):
        return 0.0, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.45):
        return x, z


# ------------------------------------------------------------------ classification
def classify(spell) -> str:
    """`harm`, `help`, `dispel`, `neutral`, or "" when the spell's declaration is unknown."""
    effect = str(spell.effect_type)
    if effect == "dispel":
        return "dispel"
    if effect in ("damage", "debuff"):
        return "harm"
    if effect in ("healing", "regen", "buff"):
        return "help"
    if effect in ("summon", "utility", "unlock", "unwind", "portal"):
        return "neutral"
    return ""


ALLOWED_TARGETS = {
    "harm": {"enemy"},
    "help": {"self", "allies", "all_allies", "self_or_allies", "any"},
    "dispel": {"any"},
    "neutral": {"self", "lock", "ground"},
}


def check_declaration(sid: str, spell) -> None:
    side = classify(spell)
    if not side:
        fail("declaration", sid, f"unknown effect_type {spell.effect_type!r}; teach classify() which side it is for")
    elif spell.target_type not in ALLOWED_TARGETS[side]:
        fail("declaration", sid, f"is a {side} spell but target_type is {spell.target_type!r}")


# ------------------------------------------------------------------ probes
def toughen(m):
    """Give one probe a huge health pool (`max_hp` is read-only, so it is overridden on a throwaway subclass)."""
    m.__class__ = type(type(m).__name__, (type(m),), {"max_hp": property(lambda self: 1000)})
    return m


def creature(species: str, name: str, x: float, z: float, *, ally: bool = False, hp: float = 0.5, frozen: bool = True):
    """A sturdy probe creature at `hp` fraction of its health."""
    m = toughen(spawn_monster(species, name, x, z, seed=1))
    m.hp = int(1000 * hp)
    m.is_player_ally = ally
    m.engaged = not ally
    if frozen:
        m.stop_timer = FROZEN
    return m


def timers(m, names) -> float:
    return sum(float(getattr(m, t, 0.0) or 0.0) > 0.0 for t in names)


def state(m) -> tuple[int, int, int]:
    """(hp, enchantments, afflictions); stop is excluded because probes are frozen with it."""
    wards = sum(w[0] > 0.0 for w in (getattr(m, "element_wards", None) or {}).values())
    return (
        m.hp,
        int(timers(m, st.ENCHANTMENT_TIMERS)) + wards,
        int(timers(m, [t for t in st.AFFLICTION_TIMERS if t != "stop_timer"])),
    )


def harmed(before, after) -> bool:
    return after[0] < before[0] or after[2] > before[2]


def helped(before, after) -> bool:
    return after[0] > before[0] or after[1] > before[1]


def player_effect_sides(effects: PlayerEffectManager) -> tuple[list[str], list[str]]:
    buffs, debuffs = [], []
    for sid, eff in effects.active.items():
        if not eff.is_cast_fx:
            (debuffs if eff.is_debuff else buffs).append(sid)
    return buffs, debuffs


def controller() -> CombatController:
    c = CombatController(max_hp=PLAYER_HP)
    c.hp = PLAYER_HP // 2
    return c


def run(c: CombatController, monsters: list, effects: PlayerEffectManager, seconds: float,
        seen: set | None = None) -> list:
    """Simulate `seconds`; `seen` collects the ids of spells that were in flight or named in the combat log."""
    events = []
    before_uses: dict[tuple[int, str], int] = {}
    if seen is not None:
        for m in monsters:
            for attr in ("summon_slot", "stop_slot", "spell_slot", "ward_slot", "fervor_slot", "nova_slot", "hazard_slot"):
                slot = getattr(m, attr, None)
                if slot is not None and hasattr(slot, "uses_remaining") and hasattr(slot, "attack"):
                    before_uses[(id(m), slot.attack.id)] = int(slot.uses_remaining)
            for slot in getattr(m, "status_slots", ()) or ():
                if hasattr(slot, "uses_remaining") and hasattr(slot, "attack"):
                    before_uses[(id(m), slot.attack.id)] = int(slot.uses_remaining)
    for _ in range(int(seconds / DT)):
        c.hurt_grace_timer = 0.0
        tick = c.update(DT, *ORIGIN, monsters, FlatWorld(), player_effects=effects)
        events += tick
        if seen is not None:
            seen.update(x.spell_id for x in (*c.projectiles, *c.hazards, *c.beams))
            seen.update(sid for ev in tick for sid, sp in MAGIC_CATALOG.items() if sp.name in (ev.message or ""))
    if seen is not None:
        for m in monsters:
            for attr in ("summon_slot", "stop_slot", "spell_slot", "ward_slot", "fervor_slot", "nova_slot", "hazard_slot"):
                slot = getattr(m, attr, None)
                if slot is not None and hasattr(slot, "uses_remaining") and hasattr(slot, "attack"):
                    prev = before_uses.get((id(m), slot.attack.id))
                    if prev is not None and int(slot.uses_remaining) < prev:
                        seen.add(slot.attack.id)
            for slot in getattr(m, "status_slots", ()) or ():
                if hasattr(slot, "uses_remaining") and hasattr(slot, "attack"):
                    prev = before_uses.get((id(m), slot.attack.id))
                    if prev is not None and int(slot.uses_remaining) < prev:
                        seen.add(slot.attack.id)
    return events


# ------------------------------------------------------------------ 2 + 3: static targeting
def click(spell, target) -> bool:
    return is_valid_staff_spell_target(spell, target, player_pos=ORIGIN, facing_deg=0.0)[0]


def probe_foe(spell):
    for species in PROBE_FOES:
        foe = creature(species, "foe", 0.0, 3.0)
        if click(spell, foe):
            return foe
    return None


def check_click(sid: str, spell) -> None:
    side = classify(spell)
    friend = creature("ogre", "friend", 0.0, 3.0, ally=True)
    foe = probe_foe(spell)
    if side == "harm":
        if foe is None and spell.target_type == "enemy":
            fail("click", sid, f"no probe foe accepted ({', '.join(PROBE_FOES)}); add one the spell can hit")
        if click(spell, "player"):
            fail("click", sid, "harmful spell can be aimed at the player")
        if click(spell, friend):
            fail("click", sid, "harmful spell can be aimed at a companion")
    elif side in ("help", "neutral"):
        if foe is not None:
            fail("click", sid, f"{side} spell can be aimed at a hostile {foe.species_id}")
        if side == "help" and spell.target_type != "self" and not click(spell, friend):
            fail("click", sid, "helpful spell rejects a companion")
        if side == "help" and not click(spell, "player"):
            fail("click", sid, "helpful spell rejects the player")
    if spell.target_type == "ground":
        if not click(spell, GroundTarget(0.0, 0.0, 3.0)):
            fail("click", sid, "ground spell rejects open ground in range")
        if click(spell, GroundTarget(0.0, 0.0, float(spell.cast_range) + 5.0)):
            fail("click", sid, "ground spell accepts ground out of range")
        if click(spell, "player") or click(spell, friend):
            fail("click", sid, "ground spell can be aimed at the player or a companion")


def check_factions(sid: str, spell) -> None:
    side = classify(spell)
    if side == "help":
        expected = {("monster", "monster"): True, ("monster", "explorer"): False,
                    ("explorer", "explorer"): True, ("explorer", "monster"): False}
    elif side == "harm":
        expected = {("monster", "monster"): False, ("monster", "explorer"): True,
                    ("explorer", "explorer"): False, ("explorer", "monster"): True}
    else:
        return
    for (caster, target), want in expected.items():
        if bool(spell.can_cast_on(caster, target)) != want:
            fail("factions", sid, f"can_cast_on({caster!r}, {target!r}) should be {want}")


# ------------------------------------------------------------------ 4: the player really casts it
def cast_as_player(sid: str, target_name: str, foe_species: str):
    """Cast `sid` on "foe" / "friend" / "player"; returns (changes, events)."""
    random.seed(1)
    c, effects = controller(), PlayerEffectManager()
    c.weapon = InventoryStaffWeapon("spellbook", "audit staff", source_item=_make_entry(sid))
    foe = creature(foe_species, "foe", 0.0, 3.0)
    friend = creature("ogre", "friend", 0.8, 3.0, ally=True)  # inside splash, field and wall reach of the foe
    monsters = [foe, friend]
    target = {"foe": foe, "friend": friend, "player": "player"}[target_name]
    before = state(foe), state(friend), c.hp
    events = c.try_cast_staff_spell(*ORIGIN, 0.0, monsters, target=target, player_effects=effects, world=FlatWorld(),
                                    rng=random.Random(3))
    events += run(c, monsters, effects, 4.0)
    buffs, debuffs = player_effect_sides(effects)
    changes = {
        "foe": (before[0], state(foe)), "friend": (before[1], state(friend)),
        "player_hp": c.hp - before[2], "player_buffs": buffs, "player_debuffs": debuffs,
    }
    return changes, events


def check_player_cast(sid: str, spell) -> None:
    side = classify(spell)
    if side not in ("harm", "help"):
        return
    if getattr(spell, "is_song", False):  # sustained by a Bard, so a one-off cast has nothing to verify
        if is_learnable(sid):
            fail("player cast", sid, "is learnable, but a learned song does nothing when cast (only a Bard sustains it)")
        return
    foe = probe_foe(spell) or creature("ogre", "foe", 0.0, 3.0)
    if side == "harm":
        got, events = cast_as_player(sid, "foe", foe.species_id)
        if harmed(*got["friend"]):
            fail("player cast", sid, "hurt a companion standing beside the foe")
        if got["player_hp"] < 0 or got["player_debuffs"]:
            fail("player cast", sid, "hurt or afflicted the caster")
        landed = harmed(*got["foe"]) or any(e.kind in ("debuff", "smite") for e in events)
        if not landed and getattr(spell, "aura_style", "") != "ward_wall":  # a shield wall harms nothing
            fail("player cast", sid, "had no effect on the foe")
        return
    targets = ["player"] if spell.target_type == "self" else ["player", "friend"]
    for name in targets:
        got, events = cast_as_player(sid, name, foe.species_id)
        if helped(*got["foe"]):
            fail("player cast", sid, f"cast on the {name} also helped the foe")
        if harmed(*got["friend"]) or got["player_hp"] < 0 or got["player_debuffs"]:
            fail("player cast", sid, f"cast on the {name} hurt the party")
        if name == "friend":
            benefited = helped(*got["friend"])
        else:
            benefited = got["player_hp"] > 0 or bool(got["player_buffs"])
        if not benefited:
            fail("player cast", sid, f"cast on the {name} did nothing for them")


# ------------------------------------------------------------------ 5: a monster fires it
def check_enemy_cast(sid: str, spell) -> None:
    if classify(spell) != "harm":
        return
    for victim in ("player", "friend"):
        random.seed(1)
        c, effects = controller(), PlayerEffectManager()
        caster = creature("ogre", "caster", 0.0, 6.0)
        x = 0.0 if victim == "player" else 5.0
        friend = creature("ogre", "friend", x if victim == "friend" else 30.0, 0.0, ally=True)
        other = creature("ogre", "other", x + 0.8, 0.0)  # hostile bystander beside the victim
        monsters = [caster, friend, other]
        before = state(other), state(caster)
        if hasattr(spell, "spawn_hazard"):
            c.hazards.append(spell.spawn_hazard(caster.id, caster.name, (x, 0.0, 0.0), 1))
        elif spell.school == "channeled" and hasattr(spell, "spawn_beam"):
            beam = spell.spawn_beam(caster.id, caster.name, (0.0, 1.4, 6.0), (x, 1.0, 0.0), 1)
            beam.target_ally_id = friend.id if victim == "friend" else None
            c.beams.append(beam)
        else:
            bolts = spell.cast(caster.id, caster.name, (x, 1.0, 2.5), (x, 1.0, 0.0), 1)
            if not bolts:
                return  # instant or caster-centred: the species sweep covers it
            for bolt in bolts:
                if bolt.homing_speed > 0.0 and victim == "friend":
                    bolt.homing_target_id = friend.id
            c.projectiles.extend(bolts)
        run(c, monsters, effects, 6.0)
        if harmed(before[0], state(other)):
            fail("enemy cast", sid, f"aimed at the {victim}, also hurt another monster")
        if harmed(before[1], state(caster)):
            fail("enemy cast", sid, f"aimed at the {victim}, hurt its own caster")


# ------------------------------------------------------------------ 6: every species fights
def neutral_species() -> str:
    for species in sorted(MONSTER_TYPES):
        if spawn_monster(species, "n", 0.0, 0.0).never_engages:
            return species
    return ""


def sweep(species: str, neutral: str, charmed: bool, seconds: float, seen: set) -> None:
    random.seed(1)
    c, effects = controller(), PlayerEffectManager()
    caster = spawn_monster(species, "caster", 0.0, 6.0, seed=1)
    if caster.is_player_ally or not caster.is_spell_targetable or caster.never_engages:
        return
    toughen(caster).hp = 800  # hurt, so self-healing casters have a reason to act
    caster.engaged = True
    if hasattr(caster, "stop_decision_timer"):
        seconds = max(seconds, 40.0)
    if charmed and not caster.apply_charm(FROZEN):
        return
    other = creature("ogre", "other", 2.0, 6.0)  # a hostile friend of the caster
    friend = creature("ogre", "friend", 1.5, 0.0, ally=True)
    friend.is_summoned = True
    if not charmed:
        friend.apply_bless(60.0)  # gives hostile dispellers (e.g. Hierophant) a live buff to strip
        effects.apply_spell(SPELL_CATALOG["apprentice_bless"], caster_name="audit")
    monsters = [caster, other, friend]
    critter = None
    if neutral:
        critter = creature(neutral, "neutral", -2.0, 6.0)
        critter.engaged = False
        monsters.append(critter)

    label = f"{species} ({'charmed' if charmed else 'hostile'})"
    for _ in range(int(seconds)):
        before = state(other), state(friend), state(critter) if critter else None
        run(c, monsters, effects, 1.0, seen)
        buffs, debuffs = player_effect_sides(effects)
        if not charmed:
            buffs = [b for b in buffs if b != "apprentice_bless"]
        if charmed:
            if harmed(before[1], state(friend)) or debuffs:
                fail("sweep", label, "a charmed monster hurt or afflicted the party")
            if helped(before[0], state(other)):
                fail("sweep", label, "a charmed monster helped a hostile")
        else:
            if (friend.is_player_ally and helped(before[1], state(friend))) or buffs:
                fail("sweep", label, f"helped the party {buffs or ''}".strip())
            if harmed(before[0], state(other)):
                fail("sweep", label, "hurt or afflicted another hostile")
        if critter is not None and helped(before[2], state(critter)):
            fail("sweep", label, f"enchanted a neutral {neutral}")
        c.hp, c.is_ko = PLAYER_HP // 2, False
        friend.hp, other.hp = 500, 500  # keep both injured and alive
        if not charmed and friend.charm_timer <= 0.0:
            friend.is_player_ally = True
            friend.apply_bless(60.0)


def check_species(seconds: float) -> None:
    neutral, seen = neutral_species(), set()
    for species in sorted(MONSTER_TYPES):
        for charmed in (False, True):
            try:
                sweep(species, neutral, charmed, seconds, seen)
            except Exception as exc:  # a crashing species is itself a finding
                fail("sweep", species, f"{type(exc).__name__}: {exc}")
    for sid, spell in MAGIC_CATALOG.items():
        if sid == "magic_bolt":  # legacy catalog alias; Mage & Lich equip apprentice_magic_bolt
            continue
        casters = [s for s in spell.casters if s in MONSTER_TYPES and not s.startswith("merc_")]
        if casters and sid not in seen:
            warn("sweep", sid, f"never observed from its casters ({', '.join(casters)}); that path is unverified")


# ------------------------------------------------------------------ 7: damage ladder
def shape(spell) -> str:
    if getattr(spell, "id", "") == "archmage_entropic_decay":
        return "tether per tick"
    if spell.school == "channeled":
        return "beam per tick"
    if "nova" in str(getattr(spell, "aura_style", "")):
        return "nova"
    if hasattr(spell, "spawn_hazard") or spell.school == "hazard":
        return "ground per tick"
    if float(getattr(spell, "zone_radius", 0.0) or 0.0) > 0.0:
        return "burst"
    return "bolt"


def check_ladder(spells: dict) -> None:
    groups: dict[tuple[str, int], list] = {}
    for sid, spell in spells.items():
        if classify(spell) == "harm" and spell.max_damage > 0:
            avg = (spell.min_damage + spell.max_damage) / 2.0
            groups.setdefault((shape(spell), spell.rank.tier), []).append((avg, sid, spell))
    print("\nDamage ladder (average per hit)")
    previous: dict[str, tuple[int, float]] = {}
    for (kind, tier), rows in sorted(groups.items()):
        median = statistics.median(r[0] for r in rows)
        rank = rows[0][2].rank.name.title()
        listing = ", ".join(f"{sid} {sp.min_damage}-{sp.max_damage}" for _, sid, sp in sorted(rows, key=lambda r: r[:2]))
        print(f"  {kind:<16} {rank:<10} median {median:>4.1f} | {listing}")
        for avg, sid, sp in rows:
            if float(getattr(sp, "poison_duration", 0.0) or 0.0) > 0.0:
                continue  # damage is split between direct hit and poison DoT
            if avg > median * 1.5 or avg < median / 1.5:
                warn("ladder", sid, f"averages {avg:.1f} against a {rank} {kind} median of {median:.1f}")
        if kind in previous and median <= previous[kind][1]:
            warn("ladder", f"{rank} {kind}", f"median {median:.1f} does not exceed the lower rank's {previous[kind][1]:.1f}")
        previous[kind] = (tier, median)


# ------------------------------------------------------------------ main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--spell", action="append", default=[], help="audit only this spell id (repeatable)")
    ap.add_argument("--no-sweep", action="store_true", help="skip the slower every-species sweep")
    ap.add_argument("--seconds", type=int, default=20, help="simulated seconds per species in the sweep")
    ap.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    args = ap.parse_args()

    unknown = [s for s in args.spell if s not in MAGIC_CATALOG]
    if unknown:
        ap.error(f"unknown spell id(s): {', '.join(unknown)}")
    spells = {s: MAGIC_CATALOG[s] for s in (args.spell or MAGIC_CATALOG)}

    not_cast = []
    for sid, spell in spells.items():
        checks = [check_declaration, check_click, check_factions, check_enemy_cast]
        if sid in SPELL_CATALOG:
            checks.append(check_player_cast)
        else:
            not_cast.append(sid)
        for check in checks:
            try:
                check(sid, spell)
            except Exception as exc:
                fail(check.__name__, sid, f"{type(exc).__name__}: {exc}")
    if not args.no_sweep and not args.spell:
        check_species(args.seconds)
    check_ladder(spells)

    sides = [classify(s) or "unknown" for s in spells.values()]
    print(f"\nAudited {len(spells)} spells: " + ", ".join(f"{sides.count(k)} {k}" for k in sorted(set(sides))))
    if not_cast:
        print(f"Not player-cast (outside SPELL_CATALOG): {', '.join(not_cast)}")
    for title, lines in (("WARNINGS", warns), ("FAILURES", fails)):
        if lines:
            print(f"\n{title} ({len(lines)})")
            print("\n".join(f"  {line}" for line in lines))
    if not fails:
        print("\nNo directionality failures.")
    return 1 if fails or (args.strict and warns) else 0


if __name__ == "__main__":
    sys.exit(main())
