"""Ectoplasm monster definition (end-game floating neon-green Ooze that shifts between Mist and Core forms)."""
from __future__ import annotations

import math

from assets.monsters.base import Ooze

FORM_MIST = "mist"
FORM_CORE = "core"


class Ectoplasm(Ooze):
    """A floating, amorphous, neon-green ghostly substance haunting the Crownwatch Catacombs.

    Balance intent (level 90+ end-game mob, same tier as the `Dweller`, `Embalmed` and `Gravestepper`): a
    *form-shifter* that punishes whichever damage school the player leans on. It alternates between two forms
    (never more often than every ``FORM_COOLDOWN`` = 3.0 s; after that it shifts at random, biased by distance):

    * **Mist** - its outer neon-green blocks drift apart and pulse. Physical swings *mostly phase through it*
      (``physical_phase_chance`` = 0.80, honoured by the melee and arrow paths in the combat controller); magic
      (anything routed through ``core.elements.apply_elemental_hit``) deals full damage. It drifts faster.
    * **Core** - it condenses into a tight, dense, swamp-thing-like humanoid. Physical blows land (0 phase chance)
      and a heavy hit (knockback >= ``STAGGER_KNOCKBACK``) staggers it; magic is rejected via
      ``magic_hit_response``: each bolt either bounces off (1 chip damage) or is absorbed and heals it slightly.
      It is slower but its slam hits far harder.

    The form is the discrete state (``form``); ``form_blend`` (0 = mist, 1 = core) eases toward it so the visual can
    morph smoothly. Always aggressive; it has no ranged attack.
    """
    # Threat personality: relentless; sticks with whoever it started on.
    threat_stubbornness = 0.35
    threat_fickleness = 0.03


    native_biomes: tuple[str, ...] = ()
    can_cast_magic: bool = False
    FORM_COOLDOWN: float = 3.0
    SHIFT_CHANCE_PER_SEC: float = 0.30
    BLEND_RATE: float = 4.0
    MIST_PHASE_CHANCE: float = 0.80
    CORE_ABSORB_CHANCE: float = 0.5
    CORE_HEAL_FRACTION: float = 0.03
    STAGGER_KNOCKBACK: float = 4.0
    STAGGER_SECONDS: float = 0.9
    form: str = FORM_MIST  # class defaults: read by properties during the base __init__
    form_blend: float = 0.0

    def __init__(self, *args, **kwargs) -> None:
        kwargs["temperament"] = "aggressive"
        super().__init__(*args, **kwargs)
        from assets.magic import SPELL_CATALOG as _SC
        from assets.magic import SpellSlot

        self.status_slots = [SpellSlot(_SC["archmage_venom_mist"], max_uses=2, recharge_seconds=None)]
        self.form: str = FORM_MIST
        self.form_blend: float = 0.0
        # Staggered so a group never shifts in lockstep; the first shift also respects the cooldown.
        self.form_timer: float = self._rng.uniform(1.0, self.FORM_COOLDOWN)
        self.form_shift_count: int = 0
        self._pending_notice: str = ""

    # ----- identity / stats -------------------------------------------------------------------------
    @property
    def species_id(self) -> str:
        return "ectoplasm"

    @property
    def name(self) -> str:
        return "Ectoplasm"

    @property
    def max_hp(self) -> int:
        return 260

    @property
    def is_core(self) -> bool:
        return self.form == FORM_CORE

    @property
    def move_speed(self) -> float:
        base = 1.25 if self.is_core else 2.0
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 0.8

    @property
    def sight_range(self) -> float:
        return 14.0

    @property
    def leash_range(self) -> float:
        return 26.0

    @property
    def attack_range(self) -> float:
        return 1.9 if self.is_core else 1.5

    @property
    def attack_damage(self) -> int:
        return 52 if self.is_core else 24

    @property
    def attack_cooldown(self) -> float:
        return 1.7 if self.is_core else 1.2

    @property
    def collision_radius(self) -> float:
        return 0.55 if self.is_core else 0.7

    # ----- form mechanic ----------------------------------------------------------------------------
    @property
    def physical_phase_chance(self) -> float:  # read via getattr by the combat controller (melee + arrows)
        return 0.0 if self.is_core else self.MIST_PHASE_CHANCE

    def can_shift_form(self) -> bool:
        return self.form_timer >= self.FORM_COOLDOWN

    def shift_form(self) -> str:
        """Toggle Mist <-> Core and restart the 3 s cooldown. Returns the new form."""
        self.form = FORM_MIST if self.is_core else FORM_CORE
        self.form_timer = 0.0
        self.form_shift_count += 1
        self._pending_notice = f"{self.name} morphs!"
        return self.form

    def pop_notice(self) -> str:
        """Drain the queued combat-log line (the CombatController emits it as a Combat message)."""
        msg, self._pending_notice = self._pending_notice, ""
        return msg

    def magic_hit_response(self, damage: int, damage_type: str | None = None) -> tuple[int, str]:
        """Hook used by `core.elements.apply_elemental_hit`: returns `(damage, note)` for an incoming magic hit.

        Mist takes magic in full. Core bounces it (1 chip damage) or absorbs it and heals slightly.
        """
        if not self.is_core:
            return int(damage), ""
        if self._rng.random() < self.CORE_ABSORB_CHANCE:
            heal = max(3, int(self.max_hp * self.CORE_HEAL_FRACTION))
            self.hp = min(self.max_hp, self.hp + heal)
            return 1, f"{self.name}'s dense core absorbs the magic and mends (+{heal} HP)!"
        return 1, f"The magic bounces off {self.name}'s condensed core!"

    def take_damage(self, amount: int, from_x: float, from_z: float, knockback: float = 3.0) -> tuple[int, bool]:
        if self.is_core and self.alive and knockback >= self.STAGGER_KNOCKBACK:
            # Heavy melee in Core form staggers it and shoves it back harder.
            self.slow_timer = max(self.slow_timer, self.STAGGER_SECONDS)
            self.slow_speed_multiplier = min(self.slow_speed_multiplier, 0.25)
            knockback *= 1.35
        return super().take_damage(amount, from_x, from_z, knockback)

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        dt_c = min(dt, 0.05)
        if self.alive:
            self.form_timer = min(self.form_timer + dt_c, self.FORM_COOLDOWN + 30.0)
            target = 1.0 if self.is_core else 0.0
            step = self.BLEND_RATE * dt_c
            self.form_blend += max(-step, min(step, target - self.form_blend))
            if self.engaged and player_alive and self.can_shift_form():
                dist = math.hypot(px - self.x, pz - self.z)
                # Close in -> prefers to condense and slam; kiting/far -> prefers to dissolve and drift.
                chance = self.SHIFT_CHANCE_PER_SEC * dt_c
                if (dist < 4.0 and not self.is_core) or (dist > 7.0 and self.is_core):
                    chance *= 2.0
                if self._rng.random() < chance:
                    self.shift_form()
        return super().update_ai(dt, px, pz, world, player_alive=player_alive)
