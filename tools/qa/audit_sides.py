"""Sides and immunities beyond spells (spell targeting itself is covered by `tools/audit_spells.py`).

  * friendly-fire   no player weapon, swing or shot, and no companion of any species, hurts the party.
  * immunity        undead shrug off poison / sleep / dread, and bosses, mercenaries and critters cannot be charmed,
                    both through status spells and through status-carrying ammunition.
  * undead-bane     silvered ammunition really does hit undead harder.
  * undead-family   species that are undead by name carry the family the immunity rules key on.

Cosmetic familiars are never in a monster list (`tests/test_pets.py`), so they need no check here.
"""
from __future__ import annotations

import random
import sys

if __package__ in (None, ""):
    import pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.qa.common import Finding, main_for
from tools.qa.harness import FlatWorld, controller, creature, simulate

from assets.items import ITEM_CATALOG
from assets.magic import SPELL_CATALOG
from assets.monsters import MONSTER_TYPES
from assets.weapons.base import weapon_from_inventory_item
from core import status_effects as st

AUDIT = "sides"
FOE = "ogre"
UNDEAD_NAMES = ("skeleton", "zombie", "ghost", "lich", "mummy", "revenant", "dread_skull", "embalmed", "rotten",
                "gravestepper")
IMMUNE_TIMERS = {"poison": "poison_timer", "sleep": "sleep_timer", "dread": "dread_timer"}


class _Quiver:
    def __init__(self, ammo_id: str) -> None:
        self.ammo_id = ammo_id

    def consume_ammo(self, _kind, _n):
        return ITEM_CATALOG[self.ammo_id].to_inventory_item()

    def count_ammo(self, _kind):
        return 99


class _Lucky(random.Random):
    """Every chance roll succeeds."""

    def random(self):
        return 0.0


def check_player_weapons() -> list[Finding]:
    out = []
    seen = set()
    for item in ITEM_CATALOG.values():
        if getattr(item, "category", "") != "weapon":
            continue
        weapon = weapon_from_inventory_item(item.to_inventory_item(rng=random.Random(0)))
        key = (type(weapon).__name__, round(float(weapon.reach), 2))
        if key in seen:
            continue
        seen.add(key)
        c = controller()
        c.equip(weapon)
        friend = creature(FOE, 0.0, 1.4, ally=True, frozen=True)
        before = friend.hp
        ammo_type = getattr(weapon, "ammo_type", "")
        for _ in range(6):
            c.cooldown_timer = 0.0
            c.try_attack(0.0, 0.0, 0.0, 0.0, [friend], rng=random.Random(2), world=FlatWorld(),
                         inventory=_Quiver(ammo_type) if ammo_type else None)
            simulate(c, [friend], FlatWorld(), 0.5)
        if friend.hp < before:
            out.append(Finding(AUDIT, "friendly-fire", f"weapon:{type(weapon).__name__}", f"{item.id} hurt a companion"))
    return out


def check_companions(species, seconds: float) -> list[Finding]:
    out = []
    for sp in species:
        ally = creature(sp, 0.0, 1.0, ally=True)
        if ally.never_engages:
            continue
        friend = creature(FOE, 0.8, 2.0, ally=True)     # beside both the companion and its target
        foe = creature(FOE, 0.0, 3.0, frozen=True)
        c = controller()
        random.seed(1)
        hp, friend_hp = c.hp, friend.hp
        simulate(c, [ally, friend, foe], FlatWorld(), seconds)
        if c.hp < hp:
            out.append(Finding(AUDIT, "friendly-fire", sp, "as a companion, hurt the player"))
        if friend.hp < friend_hp:
            out.append(Finding(AUDIT, "friendly-fire", f"{sp}>party", "as a companion, hurt another companion"))
    return out


def check_immunities(species) -> list[Finding]:
    out: dict[str, Finding] = {}

    def flag(code, subject, detail):
        out.setdefault(f"{code}:{subject}", Finding(AUDIT, code, subject, detail))

    by_kind = {kind: SPELL_CATALOG[sid] for sid, kind in st.SPELL_STATUS_KIND.items() if sid in SPELL_CATALOG}
    for sp in species:
        probe = creature(sp, 0.0, 3.0)
        undead = str(getattr(probe, "family", "")).lower() == "undead"
        if any(name in sp for name in UNDEAD_NAMES) and not undead:
            flag("undead-family", sp, f"family is {getattr(probe, 'family', '')!r}")
        if undead:
            for kind, timer in IMMUNE_TIMERS.items():
                if kind in by_kind:
                    victim = creature(sp, 0.0, 3.0)
                    st.apply_status_to_monster(by_kind[kind], victim)
                    if getattr(victim, timer, 0.0) > 0.0:
                        flag("immunity", f"{sp}:{kind}", "spell afflicted it")
        unwilling = (str(getattr(probe, "monster_rank", "")).lower() in st.CHARM_BOSS_RANKS
                     or getattr(probe, "WORLD_BOSS", False) or getattr(probe, "is_mercenary", False)
                     or str(getattr(probe, "family", "")).lower() == "critter")
        if unwilling and "charm" in by_kind:
            st.apply_status_to_monster(by_kind["charm"], probe)
            if getattr(probe, "charm_timer", 0.0) > 0.0:
                flag("immunity", f"{sp}:charm", "spell charmed it")
    return list(out.values())


def check_ammo_immunities(species) -> list[Finding]:
    out: dict[str, Finding] = {}
    bows = {}
    for item in ITEM_CATALOG.values():
        if getattr(item, "category", "") == "weapon":
            weapon = weapon_from_inventory_item(item.to_inventory_item(rng=random.Random(0)))
            if getattr(weapon, "ammo_type", ""):
                bows.setdefault(weapon.ammo_type, weapon)
    for ammo in ITEM_CATALOG.values():
        kind = str(getattr(ammo, "status_effect", "") or "").lower()
        weapon = bows.get(getattr(ammo, "ammo_type", ""))
        if getattr(ammo, "category", "") != "ammo" or kind not in IMMUNE_TIMERS or weapon is None:
            continue
        for sp in species:
            victim = creature(sp, 0.0, 3.0, frozen=True)
            if not st.is_status_immune(victim, kind) or not victim.is_spell_targetable:
                continue
            c = controller()
            c.equip(weapon)
            c.try_attack(0.0, 0.0, 0.0, 0.0, [victim], rng=_Lucky(1), world=FlatWorld(), inventory=_Quiver(ammo.id))
            random.seed(1)
            real, random.random = random.random, lambda: 0.0
            try:
                simulate(c, [victim], FlatWorld(), 1.0)
            finally:
                random.random = real
            if getattr(victim, IMMUNE_TIMERS[kind], 0.0) > 0.0:
                out.setdefault(ammo.id, Finding(AUDIT, "immunity", f"ammo:{ammo.id}",
                                                f"applied {kind} to immune {sp}"))
    return list(out.values())


def _shot_damage(weapon, ammo_id: str, species: str) -> int:
    victim = creature(species, 0.0, 3.0, frozen=True)
    c = controller()
    c.equip(weapon)
    before = victim.hp
    c.try_attack(0.0, 0.0, 0.0, 0.0, [victim], rng=random.Random(5), world=FlatWorld(), inventory=_Quiver(ammo_id))
    simulate(c, [victim], FlatWorld(), 1.0)
    return before - victim.hp


def check_undead_bane() -> list[Finding]:
    """Ammunition advertising bonus damage against undead must actually deal it."""
    out = []
    bows = {}
    for item in ITEM_CATALOG.values():
        if getattr(item, "category", "") == "weapon":
            weapon = weapon_from_inventory_item(item.to_inventory_item(rng=random.Random(0)))
            if getattr(weapon, "ammo_type", ""):
                bows.setdefault(weapon.ammo_type, weapon)
    for ammo in ITEM_CATALOG.values():
        bonus = int(getattr(ammo, "undead_bonus_damage", 0) or 0)
        weapon = bows.get(getattr(ammo, "ammo_type", ""))
        if bonus <= 0 or weapon is None:
            continue
        kind = type(ammo)
        with_bonus = _shot_damage(weapon, ammo.id, "skeleton")
        saved = kind.__dict__.get("undead_bonus_damage")
        kind.undead_bonus_damage = 0
        try:
            without = _shot_damage(weapon, ammo.id, "skeleton")
        finally:
            if saved is None:
                del kind.undead_bonus_damage
            else:
                kind.undead_bonus_damage = saved
        if with_bonus <= without:
            out.append(Finding(AUDIT, "undead-bane", ammo.id, f"+{bonus} vs undead never lands"))
    return out


def run(quick: bool = False) -> list[Finding]:
    species = sorted(MONSTER_TYPES)
    return (check_player_weapons() + check_companions(species, 6.0 if quick else 20.0)
            + check_immunities(species) + check_ammo_immunities(species) + check_undead_bane())


if __name__ == "__main__":
    sys.exit(main_for(AUDIT, run))
