"""Engine-agnostic active spell effects tracker for the player (Bless, Regen, future dispellable buffs)."""
from __future__ import annotations

from dataclasses import dataclass

from assets.magic import MagicAttack


@dataclass
class ActiveSpellEffect:
    """Represents a spell currently affecting the player (with duration & dispellable metadata)."""

    spell_id: str
    name: str
    effect_type: str
    remaining_s: float
    duration_s: float
    dispellable: bool = True
    is_debuff: bool = False
    damage_bonus: int = 0
    speed_multiplier: float = 1.0
    regen_tick_hp: int = 0
    regen_tick_interval: float = 4.0
    _regen_accum: float = 0.0
    color_rgb: tuple[int, int, int] = (136, 212, 255)
    core_rgb: tuple[int, int, int] = (226, 246, 255)
    icon_style: str = "blue_cross"  # "blue_cross" | "green_cross" | "red_orb"
    aura_style: str = ""            # "" (auto) | "bless" | "regen" | "heal" | "enrage" | "rising_rings"
    aura_ring_count: int = 1        # Number of staggered rising circles when aura_style == "rising_rings"
    ward_element: str = ""          # Lowercase elemental damage type shielded (e.g. "fire", "water", "shadow")
    ward_tier: int = 0              # SpellRank.tier of active ward (1=25%, 2=50%, 3=75% reduction)
    is_time_stop: bool = False      # True when target is completely frozen in time (Archmage's Stop)
    is_cast_fx: bool = False        # True for instantaneous cast-FX animations (e.g. Heal burst; hidden from BuffBar, no expiry toast)
    caster_name: str = ""

    @property
    def can_cancel_by_click(self) -> bool:
        """True if the player can dismiss this effect by right-clicking its HUD icon (buffs only, never debuffs)."""
        return (not self.is_debuff) and self.dispellable

    def format_remaining(self) -> str:
        secs = max(0, int(round(self.remaining_s)))
        if secs >= 60:
            return f"{secs // 60}:{secs % 60:02d}"
        return f"{secs}s"


def _icon_style_for_spell(spell: MagicAttack) -> str:
    explicit = str(getattr(spell, "icon_style", "") or "").strip()
    if explicit:
        return explicit
    if spell.effect_type == "regen":
        return "green_cross"
    if "bless" in spell.id or spell.school == "restorative":
        return "blue_cross"
    return "red_orb"


class PlayerEffectManager:
    """Manages active spells affecting the player, including ticking, stat bonuses, and dispelling."""

    def __init__(self) -> None:
        self.active: dict[str, ActiveSpellEffect] = {}

    def apply_spell(
        self,
        spell: MagicAttack,
        caster_name: str = "",
        is_debuff: bool | None = None,
    ) -> ActiveSpellEffect:
        """Apply or refresh an active spell effect on the player."""
        dur = float(spell.buff_duration if spell.buff_duration > 0.0 else spell.cast_fx_duration)
        is_cast_fx = (spell.buff_duration <= 0.0) and (spell.cast_fx_duration > 0.0)
        if is_debuff is None:
            inferred_debuff = (spell.effect_type == "debuff") or (not getattr(spell, "is_beneficial", True))
        else:
            inferred_debuff = bool(is_debuff)
        ward_el = str(getattr(spell, "ward_element", "") or "").lower().strip()
        ward_tier = int(getattr(getattr(spell, "rank", None), "tier", 0)) if ward_el else 0
        eff = ActiveSpellEffect(
            spell_id=spell.id,
            name=spell.name,
            effect_type=spell.effect_type,
            remaining_s=dur,
            duration_s=dur,
            dispellable=not is_cast_fx,
            is_debuff=inferred_debuff,
            damage_bonus=int(spell.damage_bonus),
            speed_multiplier=float(spell.speed_multiplier),
            regen_tick_hp=int(spell.regen_tick_hp),
            regen_tick_interval=max(0.5, float(spell.regen_tick_interval or 4.0)),
            color_rgb=spell.color_rgb,
            core_rgb=spell.core_rgb,
            icon_style=_icon_style_for_spell(spell),
            aura_style=str(getattr(spell, "aura_style", "")),
            aura_ring_count=max(1, int(getattr(spell, "aura_ring_count", 1))),
            ward_element=ward_el,
            ward_tier=ward_tier,
            is_time_stop=bool(getattr(spell, "is_time_stop", False)),
            is_cast_fx=is_cast_fx,
            caster_name=caster_name,
        )
        self.active[spell.id] = eff
        return eff

    def cancel_buff(self, spell_id: str) -> ActiveSpellEffect | None:
        """Player-initiated right-click cancellation of a buff icon. Never removes debuffs."""
        eff = self.active.get(spell_id)
        if eff is None or not eff.can_cancel_by_click:
            return None
        del self.active[spell_id]
        return eff

    def dispel(self, spell_id: str) -> bool:
        """Dispel a specific dispellable spell currently active on the player."""
        eff = self.active.get(spell_id)
        if eff is None or not eff.dispellable:
            return False
        del self.active[spell_id]
        return True

    def dispel_all(self) -> list[str]:
        """Dispel all dispellable spells currently active on the player; returns their names."""
        removed: list[str] = []
        for sid in list(self.active.keys()):
            eff = self.active[sid]
            if eff.dispellable:
                removed.append(eff.name)
                del self.active[sid]
        return removed

    def has(self, spell_id: str) -> bool:
        return spell_id in self.active

    def get(self, spell_id: str) -> ActiveSpellEffect | None:
        return self.active.get(spell_id)

    def active_list(self) -> list[ActiveSpellEffect]:
        return list(self.active.values())

    @property
    def is_stopped(self) -> bool:
        """True while the player is frozen in place by Archmage's Stop."""
        return any(e.is_time_stop and e.remaining_s > 0.0 for e in self.active.values())

    def counter_time_stop(self, caster_id: str) -> list[str]:
        """Remove active time-stop effects ONLY when cast by another entity (never by the stopped player themselves)."""
        cid = (caster_id or "").strip().lower()
        if not cid or cid in ("player", "self", "you"):
            return []
        removed: list[str] = []
        for sid in list(self.active.keys()):
            eff = self.active[sid]
            if eff.is_time_stop:
                removed.append(eff.name)
                del self.active[sid]
        return removed

    def total_damage_bonus(self) -> int:
        return sum(e.damage_bonus for e in self.active.values())

    def total_speed_multiplier(self) -> float:
        if self.is_stopped:
            return 0.0
        boost = 1.0
        slow = 1.0
        for e in self.active.values():
            if e.speed_multiplier > boost:
                boost = e.speed_multiplier
            elif 0.0 < e.speed_multiplier < slow:
                slow = e.speed_multiplier
        return boost * slow

    def mitigate_damage(self, amount: int, damage_type: str) -> tuple[int, str]:
        """Apply the strongest active elemental Ward matching `damage_type`.

        Returns `(mitigated_amount, ward_name)` where `ward_name` is empty if no matching ward is active.
        """
        if amount <= 0:
            return 0, ""
        dt = (damage_type or "").lower().strip()
        if not dt:
            return amount, ""
        best_tier = 0
        best_name = ""
        for e in self.active.values():
            if e.ward_element and e.ward_element == dt and e.ward_tier > best_tier:
                best_tier = e.ward_tier
                best_name = e.name
        if best_tier <= 0:
            return amount, ""
        reduction = min(0.75, 0.25 * best_tier)
        mitigated = max(0, int(amount * (1.0 - reduction) + 1e-9))
        return mitigated, best_name

    def tick(self, dt: float) -> tuple[int, list[str]]:
        """Tick active durations and periodic Regen; returns `(regen_hp, expired_spell_names)`."""
        dt = max(0.0, min(dt, 0.25))
        regen_hp = 0
        expired: list[str] = []
        for sid in list(self.active.keys()):
            eff = self.active[sid]
            eff.remaining_s = max(0.0, eff.remaining_s - dt)
            if eff.regen_tick_hp > 0 and eff.remaining_s > 0.0:
                eff._regen_accum += dt
                while eff._regen_accum >= eff.regen_tick_interval:
                    eff._regen_accum -= eff.regen_tick_interval
                    regen_hp += eff.regen_tick_hp
            if eff.remaining_s <= 0.0:
                if not eff.is_cast_fx:
                    expired.append(eff.name)
                del self.active[sid]
        return regen_hp, expired
