"""Goblin Sapper monster definition (tiny pyromaniac goblin with hit-and-run bomb-throwing ranged physical attacks)."""
from __future__ import annotations

import math

from assets.magic import MagicProjectile
from assets.monsters.base import Humanoid, _wrap_deg


class KeepSapper(Humanoid):
    """Pint-sized Goblin Sapper in brass blast-goggles with a strapped black-powder keg.
    Follows a skirmishing hit-and-run cycle: approaches into throwing range, lobs an explosive
    powder bomb (non-spell ranged physical attack), sprints away briefly, then turns to throw again.
    """

    native_biomes: tuple[str, ...] = ("badlands",)
    can_cast_magic: bool = False
    BOMB_MIN_RANGE: float = 2.6
    BOMB_MAX_RANGE: float = 12.5
    BOMB_COOLDOWN: float = 2.6
    RUN_DURATION: float = 2.0

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "aggressive",
        facing_deg: float = 0.0,
        seed: int = 0,
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="aggressive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.bomb_cooldown_timer: float = self._rng.uniform(0.3, 0.9)
        self.throw_anim_timer: float = 0.0
        self.ai_phase: str = "approach"  # "approach" -> throw -> "run" -> "approach"
        self.run_timer: float = 0.0
        self._strafe_sign: float = 1.0 if (seed % 2 == 0) else -1.0
        self._proj_seq: int = 0

    @property
    def species_id(self) -> str:
        return "keep_sapper"

    @property
    def name(self) -> str:
        return "Goblin Sapper"

    @property
    def max_hp(self) -> int:
        return 14

    @property
    def move_speed(self) -> float:
        base = 2.95
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def wander_speed(self) -> float:
        return 1.15

    @property
    def sight_range(self) -> float:
        return 14.5

    @property
    def attack_range(self) -> float:
        return 2.10

    @property
    def attack_damage(self) -> int:
        return 3

    @property
    def attack_cooldown(self) -> float:
        return 1.25

    @property
    def collision_radius(self) -> float:
        return 0.36

    def update_ai(self, dt: float, px: float, pz: float, world, player_alive: bool = True) -> int:
        """Alternate between sprinting clear and stepping in to lob bombs, with a melee fallback. Returns damage dealt."""
        dt = min(dt, 0.05)
        if self.bomb_cooldown_timer > 0.0:
            self.bomb_cooldown_timer = max(0.0, self.bomb_cooldown_timer - dt)
        if self.throw_anim_timer > 0.0:
            self.throw_anim_timer = max(0.0, self.throw_anim_timer - dt)
        if not self.alive:
            return super().update_ai(dt, px, pz, world, player_alive=player_alive)

        dx = px - self.x
        dz = pz - self.z
        dist_p = math.hypot(dx, dz)
        if player_alive and dist_p <= self.sight_range:
            self.engaged = True

        if not (self.engaged and player_alive and dist_p <= self.leash_range):
            self.ai_phase = "approach"
            self.run_timer = 0.0
            return super().update_ai(dt, px, pz, world, player_alive=player_alive)

        self.tick_restorative_effects(dt)
        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.attack_cooldown_timer > 0.0:
            self.attack_cooldown_timer = max(0.0, self.attack_cooldown_timer - dt)

        spd = self.move_speed * self.water_speed_multiplier(world, self.x, self.z)

        # Phase 1: "run" — sprint away & slightly sideways right after tossing a bomb, then cycle back!
        if self.ai_phase == "run":
            self.run_timer = max(0.0, self.run_timer - dt)
            if self.run_timer <= 0.0:
                self.ai_phase = "approach"
                self._flee_lock_dir = None
                self._wall_pin_timer = 0.0
                self._strafe_sign = -self._strafe_sign
            else:
                inv_d = 1.0 / max(1e-4, dist_p)
                away_x, away_z = -dx * inv_d, -dz * inv_d
                side_x, side_z = -away_z * self._strafe_sign, away_x * self._strafe_sign
                move_x = away_x * 0.78 + side_x * 0.62
                move_z = away_z * 0.78 + side_z * 0.62
                mlen = max(1e-4, math.hypot(move_x, move_z))
                move_x /= mlen
                move_z /= mlen
                run_spd = spd * 1.15
                halt, rx, rz, used_x, used_z = self.step_flee_with_corner_guard(dt, move_x, move_z, run_spd, world)
                if halt:
                    # Backed into a wall/corner: cleanly halt the run and cycle back to face & attack!
                    self.ai_phase = "approach"
                    self.run_timer = 0.0
                    self._flee_lock_dir = None
                    self._wall_pin_timer = 0.0
                    self.speed_ratio = 0.0
                else:
                    self.x, self.z = rx, rz
                    self.y = world.sample_ground(self.x, self.z)[0]
                    self.facing_deg = _wrap_deg(math.degrees(math.atan2(used_x, used_z)))
                    self.speed_ratio = 1.0
                    self.walk_phase += dt * 7.2
                    return 0

        # Phase 2: "approach" — face the player, step into throwing range, ready to lob next bomb
        target_yaw = math.degrees(math.atan2(dx, dz))
        diff = _wrap_deg(target_yaw - self.facing_deg)
        self.facing_deg = _wrap_deg(self.facing_deg + diff * min(1.0, 10.0 * dt))

        if dist_p > 9.0:
            inv_d = 1.0 / max(1e-4, dist_p)
            nx = self.x + dx * inv_d * spd * dt
            nz = self.z + dz * inv_d * spd * dt
            self.x, self.z = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
            self.y = world.sample_ground(self.x, self.z)[0]
            self.speed_ratio = 0.85
            self.walk_phase += dt * 5.8
        elif dist_p < self.BOMB_MIN_RANGE:
            # Too close to throw safely: scurry back slightly
            inv_d = 1.0 / max(1e-4, dist_p)
            nx = self.x - dx * inv_d * spd * dt
            nz = self.z - dz * inv_d * spd * dt
            self.x, self.z = world.resolve_collisions(nx, nz, player_radius=self.collision_radius)
            self.y = world.sample_ground(self.x, self.z)[0]
            self.speed_ratio = 0.75
            self.walk_phase += dt * 5.5
        else:
            self.speed_ratio = 0.15
        return 0

    def try_ranged_attack(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        player_alive: bool = True,
    ) -> list[MagicProjectile]:
        """Non-spell ranged physical attack: lob a ballistic black-powder bomb, then enter the 'run' phase."""
        if (
            not self.alive
            or not player_alive
            or not self.engaged
            or self.ai_phase != "approach"
            or self.bomb_cooldown_timer > 0.0
        ):
            return []
        dist_p = math.hypot(px - self.x, pz - self.z)
        if dist_p < self.BOMB_MIN_RANGE or dist_p > self.BOMB_MAX_RANGE:
            return []

        self.bomb_cooldown_timer = self.BOMB_COOLDOWN / (self.haste_speed_multiplier if self.is_hasted else 1.0)
        self.throw_anim_timer = 0.42
        self.attack_swing_timer = 0.35
        # Immediately transition to "run" phase after throwing (hit-and-run cycle!)
        self.ai_phase = "run"
        self.run_timer = self.RUN_DURATION
        self._proj_seq += 1

        ox, oy, oz = self.x, self.y + 0.95, self.z
        gravity = 14.5
        horiz_spd = 9.2
        flight_t = max(0.32, min(1.35, dist_p / horiz_spd))
        vx = (px - ox) / flight_t
        vz = (pz - oz) / flight_t
        # Ballistic vertical velocity so the lobbed bomb arcs cleanly onto the target's feet/chest
        vy = ((py + 0.55) - oy + 0.5 * gravity * flight_t * flight_t) / flight_t
        dmg = 4 + (self.enrage_damage_bonus if self.is_enraged else 0)
        return [
            MagicProjectile(
                projectile_id=f"{self.id}_bomb_{self._proj_seq}",
                spell_id="sapper_bomb",
                owner_id=self.id,
                owner_name=self.name,
                x=ox,
                y=oy,
                z=oz,
                vx=vx,
                vy=vy,
                vz=vz,
                damage=dmg,
                damage_type="fire",
                radius=0.34,
                max_age=2.4,
                gravity=gravity,
                splash_radius=2.25,
                is_explosive=True,
                is_magical=False,
            )
        ]
