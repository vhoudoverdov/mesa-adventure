"""Engine-agnostic `CombatController` and `CombatEvent` coordinating weapons, magic projectiles, and monsters."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from assets.magic import MagicProjectile
from assets.monsters import Monster
from assets.weapons import ShortSword, Weapon


@dataclass(frozen=True)
class CombatEvent:
    kind: str                      # "hit" | "kill" | "miss" | "player_hurt" | "player_ko"
    damage: int = 0
    damage_type: str = "physical"  # "physical" | "magic"
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    target_name: str = ""
    message: str = ""


class CombatController:
    """Tracks player health, equipped weapon, active swing timing, magic projectiles, and monster combat ticks."""

    def __init__(self, weapon: Weapon | None = None, max_hp: int = 20) -> None:
        self.weapon: Weapon = weapon or ShortSword()
        self.max_hp: int = max_hp
        self.hp: int = max_hp

        self.swing_timer: float = 0.0
        self.cooldown_timer: float = 0.0
        self.hurt_grace_timer: float = 0.0
        self.out_of_combat_timer: float = 0.0
        self.total_defeated: int = 0
        self.projectiles: list[MagicProjectile] = []

    def clear_projectiles(self) -> None:
        self.projectiles.clear()

    @property
    def is_swinging(self) -> bool:
        return self.swing_timer > 0.0

    @property
    def swing_progress(self) -> float:
        if self.swing_timer <= 0.0:
            return 0.0
        return 1.0 - (self.swing_timer / max(1e-4, self.weapon.swing_duration))

    def equip(self, weapon: Weapon) -> None:
        self.weapon = weapon
        self.swing_timer = 0.0
        self.cooldown_timer = 0.0

    def try_attack(
        self,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        monsters: list[Monster],
        rng: random.Random | None = None,
    ) -> list[CombatEvent]:
        """Swing the equipped weapon and resolve damage against all contacted alive monsters."""
        if self.cooldown_timer > 0.0:
            return []

        self.swing_timer = self.weapon.swing_duration
        self.cooldown_timer = self.weapon.cooldown
        events: list[CombatEvent] = []

        hit_any = False
        for m in monsters:
            if not m.alive:
                continue
            if self.weapon.can_hit(px, pz, facing_deg, m.x, m.z, target_radius=m.collision_radius):
                hit_any = True
                self.out_of_combat_timer = 0.0
                dmg = self.weapon.roll_damage(rng=rng)
                actual, killed = m.take_damage(dmg, px, pz, knockback=self.weapon.knockback)
                if killed:
                    is_chest = m.species_id == "loot_chest"
                    if not is_chest:
                        self.total_defeated += 1
                    msg_k = (
                        f"Shattered {m.name}! Treasure bursts onto the floor!"
                        if is_chest
                        else f"Defeated {m.name} with {self.weapon.name} (-{actual} dmg)!"
                    )
                    events.append(
                        CombatEvent(
                            kind="kill",
                            damage=actual,
                            damage_type=self.weapon.damage_type,
                            x=m.x,
                            y=m.y + 1.5,
                            z=m.z,
                            target_name=m.name,
                            message=msg_k,
                        )
                    )
                else:
                    events.append(
                        CombatEvent(
                            kind="hit",
                            damage=actual,
                            damage_type=self.weapon.damage_type,
                            x=m.x,
                            y=m.y + 1.5,
                            z=m.z,
                            target_name=m.name,
                            message=f"Hit {m.name} for {actual} damage ({m.hp}/{m.max_hp} HP)",
                        )
                    )

        if not hit_any:
            events.append(CombatEvent(kind="miss", x=px, y=py + 1.0, z=pz))
        return events

    def _apply_player_damage(
        self,
        dmg_in: int,
        attacker_name: str,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        events: list[CombatEvent],
        verb: str = "struck",
        damage_type: str = "physical",
    ) -> None:
        if dmg_in <= 0 or self.hurt_grace_timer > 0.0:
            return
        self.hurt_grace_timer = 0.65
        self.out_of_combat_timer = 0.0
        self.hp = max(0, self.hp - dmg_in)
        if self.hp <= 0:
            self.hp = self.max_hp
            self.projectiles.clear()
            for om in monsters:
                om.engaged = False
            events.append(
                CombatEvent(
                    kind="player_ko",
                    damage=dmg_in,
                    damage_type=damage_type,
                    x=px,
                    y=py + 1.5,
                    z=pz,
                    target_name=attacker_name,
                    message=f"Knocked out by {attacker_name}! Recovered at full HP.",
                )
            )
        else:
            events.append(
                CombatEvent(
                    kind="player_hurt",
                    damage=dmg_in,
                    damage_type=damage_type,
                    x=px,
                    y=py + 1.5,
                    z=pz,
                    target_name=attacker_name,
                    message=f"{attacker_name} {verb} you for -{dmg_in} HP ({self.hp}/{self.max_hp})",
                )
            )

    def update(
        self,
        dt: float,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        world,
    ) -> list[CombatEvent]:
        """Tick weapon timers, monster AI, ranged MagicProjectiles, incoming damage, and passive regen."""
        dt = min(dt, 0.05)
        events: list[CombatEvent] = []

        if self.swing_timer > 0.0:
            self.swing_timer = max(0.0, self.swing_timer - dt)
        if self.cooldown_timer > 0.0:
            self.cooldown_timer = max(0.0, self.cooldown_timer - dt)
        if self.hurt_grace_timer > 0.0:
            self.hurt_grace_timer = max(0.0, self.hurt_grace_timer - dt)

        any_engaged = False
        for m in monsters:
            if m.removed:
                continue
            if m.alive and m.engaged:
                any_engaged = True
            dmg_in = m.update_ai(dt, px, pz, world, player_alive=(self.hp > 0))
            if hasattr(m, "try_cast_ally_buff") and m.alive:
                buffed_allies = m.try_cast_ally_buff(dt, monsters)
                for ally in buffed_allies:
                    events.append(
                        CombatEvent(
                            kind="buff",
                            x=ally.x,
                            y=ally.y + 3.4,
                            z=ally.z,
                            target_name=ally.name,
                            message=f"{m.name} cast Strength Buff on {ally.name} — ENRAGED!",
                        )
                    )
            new_bolts = m.pop_projectiles()
            if new_bolts:
                self.projectiles.extend(new_bolts)
            if dmg_in > 0:
                self._apply_player_damage(dmg_in, m.name, px, py, pz, monsters, events, verb="struck")

        alive_bolts: list[MagicProjectile] = []
        for bolt in self.projectiles:
            if not bolt.alive:
                continue
            bolt.age += dt
            if bolt.age >= bolt.max_age:
                bolt.alive = False
                continue
            bolt.x += bolt.vx * dt
            bolt.y += bolt.vy * dt
            bolt.z += bolt.vz * dt

            rx, rz = world.resolve_collisions(bolt.x, bolt.z, player_radius=bolt.radius)
            gy, _ = world.sample_ground(bolt.x, bolt.z)
            if math.hypot(rx - bolt.x, rz - bolt.z) > 0.05 or bolt.y <= gy + 0.05:
                bolt.alive = False
                continue

            if math.hypot(bolt.x - px, bolt.z - pz) <= (bolt.radius + 0.48) and abs(bolt.y - (py + 0.95)) <= 1.15:
                bolt.alive = False
                self._apply_player_damage(
                    bolt.damage,
                    bolt.owner_name,
                    px,
                    py,
                    pz,
                    monsters,
                    events,
                    verb="blasted",
                    damage_type=bolt.damage_type,
                )
                continue

            alive_bolts.append(bolt)
        self.projectiles = alive_bolts

        if not any_engaged and self.hp < self.max_hp:
            self.out_of_combat_timer += dt
            if self.out_of_combat_timer >= 3.5:
                self.out_of_combat_timer = 0.0
                self.hp = min(self.max_hp, self.hp + 1)

        return events
