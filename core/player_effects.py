"""Engine-agnostic active spell effects tracker for the player (Bless, Regen, future dispellable buffs)."""
from __future__ import annotations

from dataclasses import dataclass

from assets.magic import MagicAttack
from core.elements import SONG_RESIST_ELEMENTS, element_of
from core.status_effects import SLEEP_WAKE_BONUS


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
    # --- Alchemy potion extras (see assets/professions/alchemy.py) ---
    is_potion: bool = False
    stack_group: str = ""           # a new potion replaces any active potion sharing this group
    stat_deltas: dict | None = None  # core-stat offsets, e.g. {"magic": 3, "dexterity": -3}
    resist_mods: dict | None = None  # element -> signed damage fraction (+ resists, - takes extra)
    spell_cd_mult: float = 1.0       # < 1 faster staff/wand recharge, > 1 slower
    charge_refresh_pct: float = 0.0  # extra passive staff-charge refresh
    spell_focus_pct: float = 0.0     # extra spell damage (x10 flat, like the Spell Focus affix)
    invisible: bool = False          # unnoticed by monsters that have not already engaged at close range
    drain_hp: int = 0                # HP lost per `regen_tick_interval` while active
    shiny_bonus: float = 0.0         # added to gather shiny chance
    ward_shield_hp: int = 0          # absorb shield (elixir overheal, Barrier spells)
    physical_reduction: int = 0      # Stoneskin: flat amount off each physical hit
    water_walk: bool = False
    _drain_accum: float = 0.0
    # --- Affliction-spell extras (see core/status_effects.py) ---
    vulnerability: float = 0.0       # Frailty: extra fraction of every hit taken
    silenced: bool = False           # Silence: staves/maces/trinket spells cannot be cast
    wakes_on_damage: bool = False    # Lullaby: the first hit ends the effect
    # --- Persistent Bardic Song extras ---
    is_persistent: bool = False      # Never expires on timer (active while source Bard is alive & present)
    is_song: bool = False            # Only one Bardic Song can be active at a time
    immune_statuses: tuple[str, ...] = ()  # Status kinds blocked while active (e.g. "charm", "dread", "sleep")
    # --- Persistent Shapeshift (Morph) extras ---
    morph_form: str = ""             # "" | "werebear" | "cheetah" (mutually exclusive; right-click to revert)
    blocks_spellcasting: bool = False  # Prevents casting spells while morphed (distinct from enemy Silence)
    morph_block_reduction: int = 0   # Forearm block reduction while morphed (Werebear > 0, Cheetah == 0)
    morph_threat_multiplier: float = 1.0  # Threat multiplier on claw attacks (Werebear == 2.0)

    @property
    def can_cancel_by_click(self) -> bool:
        """True if the player can dismiss this effect by right-clicking its HUD icon (buffs only, never debuffs)."""
        return (not self.is_debuff) and self.dispellable

    def format_remaining(self) -> str:
        if self.is_persistent:
            if self.morph_form:
                return "Morph"
            return "Song" if self.is_song else "Active"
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
        self.cooldowns: dict[str, float] = {}   # potion use cooldowns by group ("heal", "brew")
        self.held_s: float = 0.0                # caught in a claw: no walking, but still free to fight
        self._hold_grace_s: float = 0.0
        self.last_drain_hp: int = 0             # HP lost to potion drawbacks during the latest `tick`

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
        morph_form = str(getattr(spell, "morph_form", "") or "").lower().strip()
        is_morph = bool(morph_form)
        morph_stats = dict(getattr(spell, "morph_stat_deltas", {}) or {}) if is_morph else None
        eff = ActiveSpellEffect(
            spell_id=spell.id,
            name=spell.name,
            effect_type=spell.effect_type,
            remaining_s=9999.0 if is_morph else dur,
            duration_s=9999.0 if is_morph else dur,
            dispellable=True if is_morph else (not is_cast_fx),
            is_debuff=False if is_morph else inferred_debuff,
            damage_bonus=int(spell.damage_bonus),
            speed_multiplier=(
                float(getattr(spell, "morph_speed_multiplier", 1.0))
                if is_morph else float(spell.speed_multiplier)
            ),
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
            is_cast_fx=False if is_morph else is_cast_fx,
            caster_name=caster_name,
            stat_deltas=morph_stats or None,
            ward_shield_hp=int(getattr(spell, "barrier_hp", 0)),
            physical_reduction=(
                int(getattr(spell, "morph_physical_reduction", 0))
                if is_morph else int(getattr(spell, "physical_reduction", 0))
            ),
            water_walk=bool(getattr(spell, "water_walk", False)),
            invisible=bool(getattr(spell, "invisible", False)),
            is_persistent=is_morph or bool(getattr(spell, "is_persistent_buff", False)),
            morph_form=morph_form,
            blocks_spellcasting=is_morph,
            morph_block_reduction=int(getattr(spell, "morph_block_reduction", 0)) if is_morph else 0,
            morph_threat_multiplier=float(getattr(spell, "morph_threat_multiplier", 1.0)) if is_morph else 1.0,
        )
        if is_morph:  # mutually exclusive: shifting into a new form replaces any active Morph
            for sid in [k for k, e in self.active.items() if e.morph_form and k != spell.id]:
                del self.active[sid]
        if eff.aura_style == "candlelight":  # one orb at a time: a new light snuffs the other
            for sid in [k for k, e in self.active.items() if e.aura_style == "candlelight" and k != spell.id]:
                del self.active[sid]
        self.active[spell.id] = eff
        return eff

    def apply_song(self, spell: MagicAttack, caster_name: str = "Lirael") -> ActiveSpellEffect:
        """Activate a persistent Bardic Song on the player, replacing any other active Song."""
        for sid in [k for k, e in self.active.items() if e.is_song and k != spell.id]:
            del self.active[sid]
        resist_val = float(getattr(spell, "song_resist_bonus", 0.0) or 0.0)
        resist_mods = (
            {el: resist_val for el in SONG_RESIST_ELEMENTS}
            if resist_val > 0.0 else None
        )
        stat_deltas = dict(getattr(spell, "song_stat_deltas", {}) or {}) or None
        immunities = tuple(str(k).lower() for k in (getattr(spell, "song_immunities", ()) or ()))
        eff = ActiveSpellEffect(
            spell_id=spell.id,
            name=spell.name,
            effect_type="buff",
            remaining_s=9999.0,
            duration_s=9999.0,
            dispellable=False,
            is_debuff=False,
            damage_bonus=int(getattr(spell, "song_damage_bonus", 0) or 0),
            color_rgb=spell.color_rgb,
            core_rgb=spell.core_rgb,
            icon_style="song",
            aura_style="song",
            caster_name=caster_name,
            stat_deltas=stat_deltas,
            resist_mods=resist_mods,
            is_persistent=True,
            is_song=True,
            immune_statuses=immunities,
        )
        self.active[spell.id] = eff
        # Immediately cleanse any debuffs this song grants immunity to
        if immunities:
            from core.status_effects import SPELL_STATUS_KIND
            for sid in list(self.active.keys()):
                if SPELL_STATUS_KIND.get(sid, "") in immunities:
                    del self.active[sid]
        return eff

    def clear_songs(self) -> list[str]:
        """Remove any active persistent Bardic Song (e.g. Bard died, dismissed, or unequipped instrument)."""
        removed: list[str] = []
        for sid in [k for k, e in self.active.items() if e.is_song]:
            removed.append(self.active[sid].name)
            del self.active[sid]
        return removed

    def active_song(self) -> ActiveSpellEffect | None:
        for e in self.active.values():
            if e.is_song:
                return e
        return None

    def is_immune_to(self, status_kind_name: str) -> bool:
        k = (status_kind_name or "").strip().lower()
        if not k:
            return False
        return any(k in e.immune_statuses for e in self.active.values())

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

    HOLD_GRACE_S: float = 4.0  # after a hold ends, before anything can catch the player again

    @property
    def is_held(self) -> bool:
        return self.held_s > 0.0

    def hold(self, seconds: float) -> bool:
        """Catch the player for `seconds`, leaving every spell on them running. False while they cannot be caught."""
        if self.is_held or self._hold_grace_s > 0.0:
            return False
        self.held_s = float(seconds)
        self._hold_grace_s = float(seconds) + self.HOLD_GRACE_S
        return True

    @property
    def water_walk_left_s(self) -> float:
        return max((e.remaining_s for e in self.active.values() if e.water_walk), default=0.0)

    def dispel_all(self) -> list[str]:
        """Dispel all dispellable spells currently active on the player; returns their names."""
        self.held_s = 0.0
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

    @property
    def is_silenced(self) -> bool:
        return any(e.silenced and e.remaining_s > 0.0 for e in self.active.values())

    def active_morph_effect(self) -> ActiveSpellEffect | None:
        """Return the currently active persistent Morph effect, if any."""
        for e in self.active.values():
            if e.morph_form:
                return e
        return None

    @property
    def morph_form(self) -> str:
        eff = self.active_morph_effect()
        return eff.morph_form if eff is not None else ""

    @property
    def is_morphed(self) -> bool:
        return bool(self.morph_form)

    @property
    def cannot_cast_spells(self) -> bool:
        """True when spellcasting is blocked (either by Silence debuff or by an active Morph)."""
        return self.is_silenced or any(e.blocks_spellcasting for e in self.active.values())

    @property
    def morph_block_reduction(self) -> int:
        eff = self.active_morph_effect()
        return int(eff.morph_block_reduction) if eff is not None else 0

    @property
    def morph_threat_multiplier(self) -> float:
        eff = self.active_morph_effect()
        return float(eff.morph_threat_multiplier) if eff is not None else 1.0

    @property
    def is_asleep(self) -> bool:
        return any(e.wakes_on_damage and e.remaining_s > 0.0 for e in self.active.values())

    def wake(self) -> bool:
        """A hit rouses a Lullaby-sleeper; returns True when someone was actually asleep."""
        ids = [k for k, e in self.active.items() if e.wakes_on_damage]
        for k in ids:
            del self.active[k]
        return bool(ids)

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

    # ------------------------------------------------------------------ alchemy potions
    def apply_potion(self, eff: ActiveSpellEffect) -> ActiveSpellEffect:
        """Apply a potion buff, replacing any other active potion in the same `stack_group`."""
        if eff.stack_group:
            for sid in [k for k, e in self.active.items() if e.is_potion and e.stack_group == eff.stack_group and k != eff.spell_id]:
                del self.active[sid]
        self.active[eff.spell_id] = eff
        return eff

    def cooldown_remaining(self, group: str) -> float:
        return max(0.0, float(self.cooldowns.get(group, 0.0)))

    def start_cooldown(self, group: str, seconds: float) -> None:
        if group and seconds > 0.0:
            self.cooldowns[group] = float(seconds)

    def has_cleansable(self) -> bool:
        """True when `cleanse` would remove something."""
        return any(e.is_debuff and e.dispellable for e in self.active.values())

    def cleanse(self) -> list[str]:
        """Remove every active debuff (potion of cleansing); returns their names."""
        removed = [e.name for e in self.active.values() if e.is_debuff and e.dispellable]
        for sid in [k for k, e in self.active.items() if e.is_debuff and e.dispellable]:
            del self.active[sid]
        return removed

    @property
    def is_invisible(self) -> bool:
        return any(e.invisible and e.remaining_s > 0.0 for e in self.active.values())

    def break_invisibility(self) -> list[str]:
        """Attacking or casting ends invisibility; returns the names of the effects removed."""
        gone = [e.name for e in self.active.values() if e.invisible]
        for sid in [k for k, e in self.active.items() if e.invisible]:
            del self.active[sid]
        return gone

    @property
    def is_water_walking(self) -> bool:
        return any(e.water_walk and e.remaining_s > 0.0 for e in self.active.values())

    def total_shiny_bonus(self) -> float:
        return sum(e.shiny_bonus for e in self.active.values())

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
        """Apply Wards/resist potions, then Frailty (+20% of every hit) and Lullaby's rude awakening (+50%).

        Returns `(mitigated_amount, ward_name)` where `ward_name` is empty if no matching ward is active.
        """
        out, name = self._mitigate_core(amount, damage_type)
        if out <= 0:
            return out, name
        if (damage_type or "physical").lower().strip() in ("", "physical", "slashing", "piercing", "bludgeoning"):
            shave = max((e.physical_reduction for e in self.active.values() if e.remaining_s > 0.0), default=0)
            out = max(1, out - shave)
        vuln = sum(e.vulnerability for e in self.active.values() if e.remaining_s > 0.0)
        if self.wake():
            vuln += SLEEP_WAKE_BONUS
        if vuln > 0.0:
            out = max(out + 1, int(round(out * (1.0 + vuln))))
        if out > 0:
            for sid in list(self.active.keys()):
                eff = self.active[sid]
                if eff.ward_shield_hp > 0 and eff.remaining_s > 0.0:
                    absorbed = min(out, eff.ward_shield_hp)
                    eff.ward_shield_hp -= absorbed
                    out -= absorbed
                    name = name or eff.name
                    if eff.ward_shield_hp <= 0:
                        del self.active[sid]
                    if out <= 0:
                        break
        return out, name

    def _mitigate_core(self, amount: int, damage_type: str) -> tuple[int, str]:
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
        mitigated = amount
        if best_tier > 0:
            reduction = min(0.75, 0.25 * best_tier)
            mitigated = max(0, int(amount * (1.0 - reduction) + 1e-9))
        # Alchemy resist potions: signed, additive per element, capped. Never reduces a hit below 1 on its own.
        net = 0.0
        pot_name = ""
        el = element_of(dt)
        if el is not None:
            for e in self.active.values():
                if e.resist_mods and el.value in e.resist_mods:
                    frac = float(e.resist_mods[el.value])
                    net += frac
                    if frac > 0 and not pot_name:
                        pot_name = e.name
        if net != 0.0 and mitigated > 0:
            net = max(-1.0, min(0.75, net))
            mitigated = max(1, int(round(mitigated * (1.0 - net))))
            best_name = best_name or pot_name
        if best_tier <= 0 and net == 0.0:
            return amount, ""
        return mitigated, best_name

    def tick(self, dt: float) -> tuple[int, list[str]]:
        """Tick active durations and periodic Regen; returns `(regen_hp, expired_spell_names)`."""
        dt = max(0.0, min(dt, 0.25))
        self.last_drain_hp = 0
        self.held_s = max(0.0, self.held_s - dt)
        self._hold_grace_s = max(0.0, self._hold_grace_s - dt)
        for grp in list(self.cooldowns):
            self.cooldowns[grp] -= dt
            if self.cooldowns[grp] <= 0.0:
                del self.cooldowns[grp]
        regen_hp = 0
        expired: list[str] = []
        for sid in list(self.active.keys()):
            eff = self.active[sid]
            if eff.is_persistent:
                continue
            eff.remaining_s = max(0.0, eff.remaining_s - dt)
            if eff.regen_tick_hp > 0 and eff.remaining_s > 0.0:
                eff._regen_accum += dt
                while eff._regen_accum >= eff.regen_tick_interval:
                    eff._regen_accum -= eff.regen_tick_interval
                    regen_hp += eff.regen_tick_hp
            if eff.drain_hp > 0 and eff.remaining_s > 0.0:
                eff._drain_accum += dt
                while eff._drain_accum >= eff.regen_tick_interval:
                    eff._drain_accum -= eff.regen_tick_interval
                    self.last_drain_hp += eff.drain_hp
            if eff.remaining_s <= 0.0:
                if not eff.is_cast_fx:
                    expired.append(eff.name)
                del self.active[sid]
        return regen_hp, expired
