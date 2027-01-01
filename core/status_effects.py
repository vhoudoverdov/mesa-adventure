"""Status-affliction spells: Poison, Frailty, Silence, Sleep, Dread, Charm and Dispel (pure, headless-testable).

Spell -> status mapping lives in `SPELL_STATUS_KIND`. Monsters carry one timer per status (`poison_timer`,
`frailty_timer`, `silence_timer`, `sleep_timer`, `dread_timer`, `charm_timer`; see `assets/monsters/base.py`); the
player carries `ActiveSpellEffect`s on `PlayerEffectManager` (see `apply_status_to_player`). Every status follows the
"Refresh, Never Stack" rule: recasting keeps the longer timer and the stronger potency.

Rules of thumb
- Poison: nature damage over time (never lethal to the player, like potion poison). Does not wake sleepers.
- Frailty: peels 75% of the target's elemental resistances and adds +20% to every hit it takes.
- Silence: no spells (monster `SpellSlot`s are gated through the shared cast GCD; the player cannot use staves/maces).
- Sleep: frozen like Stop, but the first hit wakes the target and lands 50% harder ("rude awakening").
- Dread: monsters bolt away from the caster; the player is rattled (-2 damage, spells recover 50% slower).
- Charm: a hostile monster fights for the player (or an enemy turns a player summon) until the timer ends.
- Dispel: strips enchantments from enemies (and breaks Charm); cleanses afflictions from the player and allies.
"""
from __future__ import annotations

SPELL_STATUS_KIND: dict[str, str] = {
    "apprentice_envenom": "poison",
    "archmage_venom_mist": "poison",
    "adept_hex_of_frailty": "frailty",
    "archmage_silence": "silence",
    "adept_lullaby": "sleep",
    "adept_dread": "dread",
    "archmage_charm": "charm",
    "apprentice_dispel": "dispel",
}
STATUS_SPELL_IDS: frozenset[str] = frozenset(SPELL_STATUS_KIND)

# Instant, targeted spells (no projectile / hazard): applied the moment they are cast on a clicked target.
INSTANT_STATUS_KINDS: frozenset[str] = frozenset({"frailty", "silence", "sleep", "dread", "charm", "dispel"})

# Tunables shared by monsters, the player and the Wiki text.
FRAILTY_RESIST_PEEL = 0.75
FRAILTY_DAMAGE_BONUS = 0.20
SLEEP_WAKE_BONUS = 0.50
DREAD_PLAYER_DAMAGE = -2
DREAD_PLAYER_SPELL_CD = 1.5
CHARM_BOSS_RANKS = ("boss",)

_MONSTER_TIMERS: dict[str, str] = {
    "poison": "poison_timer",
    "frailty": "frailty_timer",
    "silence": "silence_timer",
    "sleep": "sleep_timer",
    "dread": "dread_timer",
    "charm": "charm_timer",
}
AFFLICTION_TIMERS: tuple[str, ...] = tuple(_MONSTER_TIMERS.values()) + ("slow_timer", "stop_timer")
ENCHANTMENT_TIMERS: tuple[str, ...] = (
    "bless_timer", "regen_timer", "fire_ward_timer", "water_ward_timer", "shadow_ward_timer",
    "fervor_timer", "enrage_timer", "haste_timer", "barrier_timer", "stoneskin_timer", "water_walk_timer",
)


def status_kind(spell) -> str:
    """Status kind of `spell` (`""` when it is not one of the affliction spells)."""
    return SPELL_STATUS_KIND.get(str(getattr(spell, "id", "") or ""), "")


def is_status_spell(spell) -> bool:
    return status_kind(spell) != ""


# ------------------------------------------------------------------ immunities
_IMMUNE_FAMILIES: dict[str, tuple[str, ...]] = {
    "poison": ("undead",),
    "sleep": ("undead",),
    "dread": ("undead",),
}


def is_status_immune(monster, kind: str) -> bool:
    """True when `monster` can never be afflicted by `kind` (mindless undead, un-targetable props, ...)."""
    if monster is None or not monster.alive:
        return True
    if not bool(monster.is_spell_targetable) or bool(getattr(monster, "is_locked", False)):
        return True
    if str(monster.family).lower() in _IMMUNE_FAMILIES.get(kind, ()):
        return True
    if kind in ("sleep", "dread", "charm") and bool(monster.never_engages):
        return True
    if kind in ("poison", "sleep", "dread") and bool(getattr(monster, "is_totem", False)):
        return True
    if kind in (monster.song_immunities or ()):
        return True
    return False


def is_boss_monster(monster) -> bool:
    return str(monster.monster_rank).lower() in CHARM_BOSS_RANKS or bool(getattr(monster, "WORLD_BOSS", False))


def charm_block_reason(monster) -> str:
    """Why `monster` cannot be charmed (`""` when it can)."""
    if is_status_immune(monster, "charm"):
        return "cannot be charmed"
    if is_boss_monster(monster):
        return "is too mighty to charm"
    if bool(monster.is_mercenary):
        return "has a will of its own"
    if bool(getattr(monster, "is_totem", False)):
        return "is a mindless wooden totem"
    if str(monster.family).lower() == "critter":
        return "is too small to be worth charming"
    return ""


# ------------------------------------------------------------------ monsters
def apply_status_to_monster(spell, target, *, caster_id: str = "player", origin: tuple[float, float] | None = None, hostile: bool = False) -> tuple[bool, str]:
    """Afflict a Monster/companion with an instant status spell. Returns `(applied, note)`.

    `hostile` marks an enemy caster: its Dispel strips a companion's enchantments instead of cleansing them.
    """
    kind = status_kind(spell)
    if target is None or not kind:
        return False, ""
    dur = float(getattr(spell, "poison_duration", 0.0) or getattr(spell, "buff_duration", 0.0) or 0.0)
    if kind == "dispel":
        names = cleanse_monster(target) if not hostile and bool(target.is_player_ally) else dispel_monster(target)
        return True, ", ".join(names) if names else "nothing to strip"
    if is_status_immune(target, kind):
        return False, "is immune"
    if kind == "poison":
        return bool(target.apply_poison(dur, float(getattr(spell, "poison_damage", 2)), float(getattr(spell, "poison_interval", 1.0)), owner_id=caster_id)), ""
    if kind == "frailty":
        return bool(target.apply_frailty(dur)), ""
    if kind == "silence":
        return bool(target.apply_silence(dur)), ""
    if kind == "sleep":
        return bool(target.apply_sleep(dur)), ""
    if kind == "dread":
        ox, oz = origin if origin is not None else (None, None)
        return bool(target.apply_dread(dur, ox, oz)), ""
    if kind == "charm":
        why = charm_block_reason(target)
        if why:
            return False, why
        return bool(target.apply_charm(dur)), ""
    return False, ""


def dispel_monster(monster) -> list[str]:
    """Strip an enemy's enchantments (Bless/Regen/Wards/Fervor/Enrage/Haste) and break Charm; returns what went."""
    removed: list[str] = []
    labels = {
        "bless_timer": "Bless", "regen_timer": "Regen", "fire_ward_timer": "Ward: Fire", "water_ward_timer": "Ward: Water",
        "shadow_ward_timer": "Ward: Shadow", "fervor_timer": "Fervor", "enrage_timer": "Enrage", "haste_timer": "Haste",
        "barrier_timer": "Barrier", "stoneskin_timer": "Stoneskin", "water_walk_timer": "Water Walking",
    }
    for attr in ENCHANTMENT_TIMERS:
        if float(getattr(monster, attr, 0.0) or 0.0) > 0.0:
            setattr(monster, attr, 0.0)
            removed.append(labels[attr])
    for element, ward in (monster.element_wards or {}).items():
        if ward[0] > 0.0:
            ward[0] = 0.0
            removed.append(f"Ward: {element.title()}")
    for attr, reset in (
        ("enrage_damage_bonus", 0), ("enrage_speed_multiplier", 1.0), ("haste_speed_multiplier", 1.0),
        ("bless_damage_bonus", 0), ("bless_speed_multiplier", 1.0), ("regen_tick_hp", 0),
    ):
        if hasattr(monster, attr):
            setattr(monster, attr, reset)
    if float(monster.charm_timer or 0.0) > 0.0 and hasattr(monster, "break_charm"):
        monster.break_charm()
        removed.append("Charm")
    return removed


def cleanse_monster(monster) -> list[str]:
    """Remove every affliction (poison, frailty, silence, sleep, dread, slow, stop) from an ally; returns what went."""
    removed: list[str] = []
    labels = {
        "poison_timer": "Poison", "frailty_timer": "Frailty", "silence_timer": "Silence", "sleep_timer": "Sleep",
        "dread_timer": "Dread", "slow_timer": "Slow", "stop_timer": "Stop",
    }
    for attr, label in labels.items():
        if float(getattr(monster, attr, 0.0) or 0.0) > 0.0:
            setattr(monster, attr, 0.0)
            removed.append(label)
    if hasattr(monster, "slow_speed_multiplier"):
        monster.slow_speed_multiplier = 1.0
    if float(monster.charm_timer or 0.0) > 0.0 and hasattr(monster, "break_charm"):
        monster.break_charm()
        removed.append("Charm")
    return removed


# ------------------------------------------------------------------ player
def apply_status_to_player(spell, player_effects, caster_name: str = ""):
    """Afflict the player: records an `ActiveSpellEffect` configured for `spell`'s status. Returns it (or None)."""
    kind = status_kind(spell)
    if player_effects is None or kind in ("", "charm", "dispel"):
        return None
    if hasattr(player_effects, "is_immune_to") and player_effects.is_immune_to(kind):
        return None
    eff = player_effects.apply_spell(spell, caster_name=caster_name, is_debuff=True)
    eff.dispellable = True
    if kind == "poison":
        pd = float(getattr(spell, "poison_duration", 0.0) or 0.0)
        if pd > 0.0:
            eff.remaining_s = eff.duration_s = pd
        eff.drain_hp = max(1, int(getattr(spell, "poison_damage", 2)))
        eff.regen_tick_interval = max(0.5, float(getattr(spell, "poison_interval", 1.0)))
    elif kind == "frailty":
        eff.vulnerability = FRAILTY_DAMAGE_BONUS
    elif kind == "silence":
        eff.silenced = True
    elif kind == "sleep":
        eff.is_time_stop = True  # frozen like Stop (every existing `is_stopped` gate applies) ...
        eff.wakes_on_damage = True  # ... but the first hit wakes the player
    elif kind == "dread":
        eff.damage_bonus = DREAD_PLAYER_DAMAGE
        eff.spell_cd_mult = DREAD_PLAYER_SPELL_CD
    return eff


def dispel_player_buffs(player_effects) -> list[str]:
    """Enemy Dispel on the player: strip active *beneficial* spell effects (never potions); returns their names."""
    if player_effects is None:
        return []
    removed: list[str] = []
    for sid in list(player_effects.active):
        eff = player_effects.active[sid]
        if eff.is_debuff or eff.is_potion or eff.is_cast_fx or not eff.dispellable:
            continue
        removed.append(eff.name)
        del player_effects.active[sid]
    return removed


def player_has_buffs(player_effects) -> bool:
    if player_effects is None:
        return False
    return any(
        (not e.is_debuff) and (not e.is_potion) and (not e.is_cast_fx) and e.dispellable
        for e in player_effects.active.values()
    )
