"""Read-only view of a monster's timed buffs/debuffs as `ActiveSpellEffect` rows (for the mercenary stats page)."""
from __future__ import annotations

from core.player_effects import ActiveSpellEffect

# (timer attribute, display name, is_debuff, icon_style)
_TIMED_EFFECTS: tuple[tuple[str, str, bool, str], ...] = (
    ("bless_timer", "Bless", False, "blue_cross"),
    ("regen_timer", "Regen", False, "green_cross"),
    ("fire_ward_timer", "Ward: Fire", False, "red_orb"),
    ("water_ward_timer", "Ward: Water", False, "blue_cross"),
    ("shadow_ward_timer", "Ward: Shadow", False, "red_orb"),
    ("fervor_timer", "Fervor", False, "red_orb"),
    ("enrage_timer", "Enrage", False, "red_orb"),
    ("haste_timer", "Haste", False, "green_cross"),
    ("water_walk_timer", "Water Walking", False, "blue_cross"),
    ("slow_timer", "Slow", True, "red_orb"),
    ("stop_timer", "Stop", True, "analog_clock"),
    ("poison_timer", "Poison", True, "red_orb"),
    ("frailty_timer", "Frailty", True, "red_orb"),
    ("silence_timer", "Silence", True, "red_orb"),
    ("sleep_timer", "Sleep", True, "red_orb"),
    ("dread_timer", "Dread", True, "red_orb"),
    ("turn_timer", "Turned", True, "red_orb"),
    ("charm_timer", "Charm", False, "red_orb"),
)


def monster_active_effects(monster) -> list[ActiveSpellEffect]:
    """Return every running buff/debuff timer on `monster`, longest remaining first within buffs then debuffs."""
    out: list[ActiveSpellEffect] = []
    for attr, name, is_debuff, style in _TIMED_EFFECTS:
        remaining = float(getattr(monster, attr, 0.0) or 0.0)
        if remaining <= 0.0:
            continue
        out.append(
            ActiveSpellEffect(
                spell_id=attr,
                name=name,
                effect_type="debuff" if is_debuff else "buff",
                remaining_s=remaining,
                duration_s=remaining,
                dispellable=False,
                is_debuff=is_debuff,
                icon_style=style,
            )
        )
    out.sort(key=lambda e: (e.is_debuff, -e.remaining_s))
    return out


class MonsterEffectsView:
    """`PlayerEffectManager`-shaped adapter (`active_list()`) bound to one monster's live timers."""

    def __init__(self, monster=None) -> None:
        self.monster = monster

    def active_list(self) -> list[ActiveSpellEffect]:
        return monster_active_effects(self.monster) if self.monster is not None else []
