"""Interrupted-state audit: whatever cuts an action short, nothing stays stuck on.

  * player-reset   after a KO respawn or a zone change, no bolt, ground spell or tether from any spell survives.
  * player-ko      a knocked-out caster's tether ends.
  * monster-cast   killing, stopping or putting to sleep a channelling monster ends its beam.
  * expiry         every status on a monster wears off, restores its side, and leaves it able to act.
  * effect-expiry  every timed effect a spell puts on the player ends.

Save/load of persistent data is fuzzed separately by `tools/fuzz_state_persistence.py`.
"""
from __future__ import annotations

import random
import sys

if __package__ in (None, ""):
    import pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.qa.common import Finding, main_for
from tools.qa.harness import DT, FlatWorld, controller, creature, simulate

from assets.magic import SPELL_CATALOG
from assets.monsters import MONSTER_TYPES
from assets.weapons import InventoryStaffWeapon
from core import status_effects as st
from core.player_effects import PlayerEffectManager
from core.spellbook import _make_entry

AUDIT = "interrupts"


def _cast(sid: str):
    """A player cast of `sid` at a foe (or friend / self), a few frames into its effect."""
    spell = SPELL_CATALOG[sid]
    c, effects = controller(), PlayerEffectManager()
    c.weapon = InventoryStaffWeapon("spellbook", "audit staff", source_item=_make_entry(sid))
    foe = creature("ogre", 0.0, 3.0, frozen=True)
    friend = creature("ogre", 0.8, 3.0, ally=True, frozen=True)
    target = {"enemy": foe, "self": "player"}.get(spell.target_type, friend)
    c.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [foe, friend], target=target, player_effects=effects,
                           world=FlatWorld(), rng=random.Random(3))
    simulate(c, [foe, friend], FlatWorld(), 0.15, player_effects=effects)
    return c, effects, [foe, friend]


def _lingering(c) -> list[str]:
    left = []
    if c.projectiles:
        left.append("bolts")
    if c.hazards:
        left.append("ground spells")
    if c.beams or c.is_channeling:
        left.append("tether")
    return left


def check_player_resets() -> list[Finding]:
    out = []
    for sid in sorted(SPELL_CATALOG):
        for how, reset in (("respawn", lambda c, m: c.respawn(m)), ("zone-change", lambda c, m: c.clear_projectiles())):
            c, _effects, monsters = _cast(sid)
            reset(c, monsters)
            left = _lingering(c)
            if left:
                out.append(Finding(AUDIT, "player-reset", f"{sid}:{how}", f"left {', '.join(left)}"))
        c, effects, monsters = _cast(sid)
        if c.is_channeling:
            c.hurt_grace_timer = 0.0
            c._apply_player_damage(10**9, "audit", 0.0, 0.0, 0.0, monsters, [])
            simulate(c, monsters, FlatWorld(), 0.2, player_effects=effects)
            if c.is_ko and c.is_channeling:
                out.append(Finding(AUDIT, "player-ko", sid, "tether survives the caster's knockout"))
    return out


def check_monster_casts(species, seconds: float) -> list[Finding]:
    out = []
    interrupts = (
        ("death", lambda m: m.take_damage(10**9, m.x, m.z)),
        ("stop", lambda m: setattr(m, "stop_timer", 30.0)),
        ("sleep", lambda m: m.apply_sleep(30.0)),
    )
    for sp in species:
        for how, interrupt in interrupts:
            c = controller()
            m = creature(sp, 0.0, 6.0)
            if not hasattr(m, "try_cast_channel") or m.never_engages:
                break
            m.engaged = True
            random.seed(1)
            for _ in range(int(seconds / DT)):
                c.hurt_grace_timer = 0.0
                c.update(DT, 0.0, 0.0, 0.0, [m], FlatWorld())
                if any(b.alive and not b.from_player for b in c.beams):
                    break
            else:
                break  # never channels in this setup
            if how == "death":
                m.hp = 1
            interrupt(m)
            simulate(c, [m], FlatWorld(), 0.3)
            if any(b.alive and not b.from_player for b in c.beams):
                out.append(Finding(AUDIT, "monster-cast", f"{sp}:{how}", "beam kept going"))
    return out


def check_status_expiry(species) -> list[Finding]:
    out = {}
    spells = {kind: SPELL_CATALOG[sid] for sid, kind in st.SPELL_STATUS_KIND.items()
              if sid in SPELL_CATALOG and kind != "dispel"}
    for sp in species:
        for kind, spell in spells.items():
            m = creature(sp, 0.0, 30.0)
            side = m.is_player_ally
            applied, _note = st.apply_status_to_monster(spell, m)
            if not applied:
                continue
            c = controller()
            longest = max(float(getattr(spell, "poison_duration", 0.0)), float(getattr(spell, "buff_duration", 0.0)))
            simulate(c, [m], FlatWorld(), longest + 1.0, player=(0.0, 0.0, -40.0))
            stuck = [t for t in (*st.AFFLICTION_TIMERS,) if float(getattr(m, t, 0.0) or 0.0) > 0.0]
            if m.alive and (stuck or m.is_player_ally != side or m.is_stopped):
                out.setdefault(kind, Finding(AUDIT, "expiry", kind, f"{sp} still has {stuck or 'a changed side'}"))
    return list(out.values())


def check_player_effect_expiry() -> list[Finding]:
    out = []
    for sid, spell in sorted(SPELL_CATALOG.items()):
        if getattr(spell, "is_song", False) or float(getattr(spell, "buff_duration", 0.0)) <= 0.0:
            continue
        effects = PlayerEffectManager()
        effect = effects.apply_spell(spell, caster_name="audit")
        if effect is None:
            continue
        for _ in range(int(effect.duration_s * 4) + 8):  # `tick` caps each step at 0.25 s
            effects.tick(0.25)
        if effects.active:
            out.append(Finding(AUDIT, "effect-expiry", sid, "never wears off"))
    return out


def run(quick: bool = False) -> list[Finding]:
    species = sorted(MONSTER_TYPES)
    return (check_player_resets() + check_monster_casts(species, 10.0 if quick else 30.0)
            + check_status_expiry(species) + check_player_effect_expiry())


if __name__ == "__main__":
    sys.exit(main_for(AUDIT, run))
