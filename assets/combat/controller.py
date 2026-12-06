"""Engine-agnostic `CombatController` and `CombatEvent` coordinating weapons, magic projectiles, and monsters."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from assets.magic import GroundHazard, MagicProjectile
from assets.monsters import Monster
from assets.weapons import ShortSword, Weapon
from core.currency import CoinDrop, Currency, format_copper, roll_monster_currency_drop
from core.emergence import (
    DEFAULT_MONSTER_REACTION_RULES,
    MonsterReactionRule,
    evaluate_monster_reactions,
)


@dataclass(frozen=True)
class CombatEvent:
    kind: str                      # "hit" | "kill" | "miss" | "player_hurt" | "player_ko" | "alert"
    damage: int = 0
    damage_type: str = "physical"  # "physical" | "magic"
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    target_name: str = ""
    message: str = ""


class CombatController:
    """Tracks player health, equipped weapon, active swing timing, magic projectiles, and monster combat ticks."""

    def __init__(
        self,
        weapon: Weapon | None = None,
        max_hp: int = 20,
        reaction_rules: tuple[MonsterReactionRule, ...] = DEFAULT_MONSTER_REACTION_RULES,
    ) -> None:
        self.weapon: Weapon = weapon or ShortSword()
        self.reaction_rules: tuple[MonsterReactionRule, ...] = reaction_rules
        self.max_hp: int = max_hp
        self.hp: int = max_hp

        self.swing_timer: float = 0.0
        self.cooldown_timer: float = 0.0
        self.hurt_grace_timer: float = 0.0
        self.out_of_combat_timer: float = 0.0
        self.total_defeated: int = 0
        self.projectiles: list[MagicProjectile] = []
        self.hazards: list[GroundHazard] = []
        self.coin_drops: list[CoinDrop] = []
        self._coin_seq: int = 0
        self.weapon_drawn: bool = True
        self.is_ko: bool = False
        self.ko_attacker_name: str = ""
        self.ko_summary: str = ""

    def respawn(self, monsters: list[Monster] | None = None) -> None:
        """Acknowledge a KO, restore full HP, and clear active projectiles/aggro."""
        self.is_ko = False
        self.hp = self.max_hp
        self.hurt_grace_timer = 1.0
        self.out_of_combat_timer = 0.0
        self.swing_timer = 0.0
        self.cooldown_timer = 0.0
        self.projectiles.clear()
        self.hazards.clear()
        if monsters is not None:
            for om in monsters:
                om.engaged = False

    def toggle_sheath(self) -> bool:
        """Sheath or unsheath the active weapon (returns new `weapon_drawn` state)."""
        self.weapon_drawn = not self.weapon_drawn
        return self.weapon_drawn

    def clear_projectiles(self, currency: Currency | None = None) -> None:
        self.projectiles.clear()
        self.hazards.clear()
        if currency is not None:
            for c in self.coin_drops:
                if c.alive and c.amount_copper > 0:
                    currency.add(c.amount_copper)
        self.coin_drops.clear()

    def _spawn_coin_burst(self, x: float, y: float, z: float, total_copper: int, rng: random.Random | None = None) -> None:
        """Spawn 1-3 playful shiny coins popping out of a defeated monster (like chest loot)."""
        r = rng or random
        n_coins = 3 if total_copper >= 12 else (2 if total_copper >= 5 else 1)
        base_share = total_copper // n_coins
        rem = total_copper % n_coins
        base_ang = r.uniform(0.0, math.tau)
        for i in range(n_coins):
            amt = base_share + (1 if i < rem else 0)
            if amt <= 0:
                continue
            self._coin_seq += 1
            ang = base_ang + i * (math.tau / n_coins) + r.uniform(-0.35, 0.35)
            spd = r.uniform(1.6, 2.9)
            self.coin_drops.append(
                CoinDrop(
                    drop_id=f"coin_{self._coin_seq}",
                    amount_copper=amt,
                    x=x,
                    y=y + 0.85,
                    z=z,
                    vx=math.cos(ang) * spd,
                    vy=r.uniform(3.8, 5.2),
                    vz=math.sin(ang) * spd,
                    ground_y=y,
                    pickup_delay=0.48 + i * 0.08,
                )
            )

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
        biome_id: str | None = None,
    ) -> list[CombatEvent]:
        """Swing the equipped weapon and resolve damage against all contacted alive monsters."""
        if self.is_ko or self.cooldown_timer > 0.0:
            return []

        if not self.weapon_drawn:
            self.weapon_drawn = True

        self.swing_timer = self.weapon.swing_duration
        self.cooldown_timer = self.weapon.cooldown
        events: list[CombatEvent] = []

        hit_any = False
        alerted_messages: set[str] = set()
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
                        dropped_c = roll_monster_currency_drop(m, rng=rng)
                        if dropped_c > 0:
                            self._spawn_coin_burst(m.x, m.y, m.z, dropped_c, rng=rng)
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

                # Evaluate general relational monster emergence rules (e.g. Mushrooms defending Will-o'-Wisps)
                react_hits = evaluate_monster_reactions(
                    trigger="attacked",
                    subject=m,
                    monsters=monsters,
                    rules=self.reaction_rules,
                    biome_id=biome_id,
                )
                if killed:
                    react_hits.extend(
                        evaluate_monster_reactions(
                            trigger="killed",
                            subject=m,
                            monsters=monsters,
                            rules=self.reaction_rules,
                            biome_id=biome_id,
                        )
                    )
                for reactor, rule in react_hits:
                    alert_msg = rule.message or f"Nearby {reactor.name} reacts aggressively!"
                    if alert_msg not in alerted_messages:
                        alerted_messages.add(alert_msg)
                        events.append(
                            CombatEvent(
                                kind="alert",
                                x=reactor.x,
                                y=reactor.y + 1.6,
                                z=reactor.z,
                                target_name=reactor.name,
                                message=alert_msg,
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
        player_effects=None,
    ) -> None:
        if dmg_in <= 0 or self.hurt_grace_timer > 0.0:
            return
        ward_name = ""
        if player_effects is not None and hasattr(player_effects, "mitigate_damage"):
            dmg_in, ward_name = player_effects.mitigate_damage(dmg_in, damage_type)
            if dmg_in <= 0:
                self.hurt_grace_timer = 0.45
                events.append(
                    CombatEvent(
                        kind="buff",
                        damage=0,
                        damage_type=damage_type,
                        x=px,
                        y=py + 1.5,
                        z=pz,
                        target_name=attacker_name,
                        message=f"{ward_name} absorbed {attacker_name}'s {damage_type} damage!",
                    )
                )
                return
        self.hurt_grace_timer = 0.65
        self.out_of_combat_timer = 0.0
        self.hp = max(0, self.hp - dmg_in)
        if self.hp <= 0:
            self.hp = 0
            self.is_ko = True
            self.ko_attacker_name = attacker_name
            self.ko_summary = f"Knocked out by {attacker_name} (-{dmg_in} HP)"
            self.projectiles.clear()
            self.hazards.clear()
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
                    message=f"Knocked out by {attacker_name} (-{dmg_in} HP)! Review the log and press [Space] or [Enter] to respawn.",
                )
            )
        else:
            ward_note = f" [{ward_name}]" if ward_name else ""
            events.append(
                CombatEvent(
                    kind="player_hurt",
                    damage=dmg_in,
                    damage_type=damage_type,
                    x=px,
                    y=py + 1.5,
                    z=pz,
                    target_name=attacker_name,
                    message=f"{attacker_name} {verb} you for -{dmg_in} HP{ward_note} ({self.hp}/{self.max_hp})",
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
        currency: Currency | None = None,
        biome_id: str | None = None,
        player_effects=None,
    ) -> list[CombatEvent]:
        """Tick weapon timers, monster AI, ranged MagicProjectiles, incoming damage, and passive regen."""
        if self.is_ko:
            return []
        dt = min(dt, 0.05)
        events: list[CombatEvent] = []

        if self.swing_timer > 0.0:
            self.swing_timer = max(0.0, self.swing_timer - dt)
        if self.cooldown_timer > 0.0:
            self.cooldown_timer = max(0.0, self.cooldown_timer - dt)
        if self.hurt_grace_timer > 0.0:
            self.hurt_grace_timer = max(0.0, self.hurt_grace_timer - dt)

        engaged_rules = tuple(r for r in self.reaction_rules if r.trigger == "engaged_in_combat")
        any_engaged = False
        active_r2 = 68.0 * 68.0
        for m in monsters:
            if m.removed:
                continue
            if m.alive and m.engaged:
                any_engaged = True
                if engaged_rules:
                    for reactor, rule in evaluate_monster_reactions(
                        trigger="engaged_in_combat",
                        subject=m,
                        monsters=monsters,
                        rules=engaged_rules,
                        biome_id=biome_id,
                    ):
                        events.append(
                            CombatEvent(
                                kind="alert",
                                x=reactor.x,
                                y=reactor.y + 1.6,
                                z=reactor.z,
                                target_name=reactor.name,
                                message=rule.message or f"Nearby {reactor.name} joins the fray!",
                            )
                        )
            elif m.alive:
                # Skip off-screen movement/terrain AI beyond 68u (respawn timers on dead monsters still tick!)
                dx_p = m.x - px
                dz_p = m.z - pz
                if (dx_p * dx_p + dz_p * dz_p) > active_r2:
                    continue
            dmg_in = m.update_ai(dt, px, pz, world, player_alive=(self.hp > 0))
            if m.alive:
                m.tick_restorative_effects(dt)
            if hasattr(m, "try_cast_ally_buff") and m.alive:
                buffed_allies = m.try_cast_ally_buff(dt, monsters)
                sp_name = getattr(getattr(m, "buff_spell", None), "name", "Adept's Enrage")
                for ally in buffed_allies:
                    events.append(
                        CombatEvent(
                            kind="buff",
                            x=ally.x,
                            y=ally.y + 3.4,
                            z=ally.z,
                            target_name=ally.name,
                            message=f"{m.name} cast {sp_name} on {ally.name} — ENRAGED!",
                        )
                    )
            if hasattr(m, "try_cast_fervor") and m.alive:
                fervor_casts = m.try_cast_fervor(dt, monsters)
                for sp, ally in fervor_casts:
                    events.append(
                        CombatEvent(
                            kind="buff",
                            x=ally.x,
                            y=ally.y + 2.35,
                            z=ally.z,
                            target_name=ally.name,
                            message=f"{m.name} cast {sp.name} on {ally.name} — INSPIRED!",
                        )
                    )
            if hasattr(m, "try_cast_debuff") and m.alive:
                debuff_casts = m.try_cast_debuff(dt, px, pz, player_alive=(self.hp > 0))
                for sp in debuff_casts:
                    if player_effects is not None:
                        player_effects.apply_spell(sp, caster_name=m.name, is_debuff=True)
                    events.append(
                        CombatEvent(
                            kind="debuff",
                            x=px,
                            y=py + 1.65,
                            z=pz,
                            target_name=m.name,
                            message=f"{m.name} cast {sp.name} on you (-50% move speed for {int(round(sp.buff_duration))}s)!",
                        )
                    )
            if hasattr(m, "try_cast_ward") and m.alive:
                ward_casts = m.try_cast_ward(dt, monsters)
                for sp, ally in ward_casts:
                    tgt_label = "itself" if ally is m else ally.name
                    events.append(
                        CombatEvent(
                            kind="buff",
                            x=ally.x,
                            y=ally.y + 2.0,
                            z=ally.z,
                            target_name=ally.name,
                            message=f"{m.name} cast {sp.name} on {tgt_label}!",
                        )
                    )
            if hasattr(m, "try_cast_restorative") and m.alive:
                restorative_casts = m.try_cast_restorative(dt, monsters)
                for sp, ally, healed_amt in restorative_casts:
                    tgt_label = "itself" if ally is m else ally.name
                    if sp.effect_type == "healing":
                        msg = f"{m.name} cast {sp.name} on {tgt_label} (+{healed_amt} HP)"
                    elif sp.effect_type == "regen":
                        msg = f"{m.name} cast {sp.name} on {tgt_label} (Regen 2m)"
                    else:
                        msg = f"{m.name} cast {sp.name} on {tgt_label} (Blessed 10m)"
                    events.append(
                        CombatEvent(
                            kind="buff",
                            x=ally.x,
                            y=ally.y + 2.4,
                            z=ally.z,
                            target_name=ally.name,
                            message=msg,
                        )
                    )
            if hasattr(m, "try_cast_ground_hazard") and m.alive:
                gy_p, _ = world.sample_ground(px, pz)
                new_hazards = m.try_cast_ground_hazard(dt, px, gy_p, pz, player_alive=(self.hp > 0))
                for hz in new_hazards:
                    self.hazards.append(hz)
                    events.append(
                        CombatEvent(
                            kind="hazard",
                            damage_type=hz.damage_type,
                            x=hz.x,
                            y=hz.y + 0.1,
                            z=hz.z,
                            target_name=m.name,
                            message=f"{m.name} tore open Adept's Void beneath you!",
                        )
                    )
            new_bolts = m.pop_projectiles()
            if new_bolts:
                self.projectiles.extend(new_bolts)
            if dmg_in > 0:
                self._apply_player_damage(
                    dmg_in,
                    m.name,
                    px,
                    py,
                    pz,
                    monsters,
                    events,
                    verb="struck",
                    player_effects=player_effects,
                )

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
                    player_effects=player_effects,
                )
                continue

            alive_bolts.append(bolt)
        self.projectiles = alive_bolts

        # Update persistent ground hazards (player-only; enemies are unaffected)
        alive_hazards: list[GroundHazard] = []
        for hz in self.hazards:
            if not hz.alive:
                continue
            hz.age += dt
            if hz.age >= hz.max_age:
                hz.alive = False
                continue
            in_zone = (
                math.hypot(px - hz.x, pz - hz.z) <= (hz.radius + 0.25)
                and abs(py - hz.y) <= 1.6
            )
            if in_zone:
                if hz.player_tick_timer > 0.0:
                    hz.player_tick_timer = max(0.0, hz.player_tick_timer - dt)
                if hz.player_tick_timer <= 0.0 and self.hurt_grace_timer <= 0.0 and not self.is_ko:
                    hz.player_tick_timer = hz.tick_interval
                    self._apply_player_damage(
                        hz.damage,
                        f"{hz.owner_name}'s Void",
                        px,
                        py,
                        pz,
                        monsters,
                        events,
                        verb="seared",
                        damage_type=hz.damage_type,
                        player_effects=player_effects,
                    )
            else:
                hz.player_tick_timer = 0.0
            alive_hazards.append(hz)
        self.hazards = alive_hazards

        # Update playful bouncing currency drops & magnetically auto-pickup into player pouch
        alive_coins: list[CoinDrop] = []
        picked_total = 0
        for coin in self.coin_drops:
            if not coin.alive:
                continue
            coin.age += dt
            if coin.age < coin.pickup_delay:
                # Playful fountain arc + floor bounce
                coin.vy -= 13.5 * dt
                coin.x += coin.vx * dt
                coin.y += coin.vy * dt
                coin.z += coin.vz * dt
                floor_y = coin.ground_y + 0.16
                if coin.y <= floor_y:
                    coin.y = floor_y
                    if coin.vy < -0.9:
                        coin.vy = -coin.vy * 0.44
                        coin.vx *= 0.65
                        coin.vz *= 0.65
                    else:
                        coin.vy = 0.0
                        coin.vx *= 0.80
                        coin.vz *= 0.80
            else:
                # Magnetically zip into the explorer for effortless auto-pickup!
                tx, ty, tz = px, py + 0.90, pz
                dx, dy, dz = tx - coin.x, ty - coin.y, tz - coin.z
                dist = math.sqrt(dx * dx + dy * dy + dz * dz)
                if dist <= 0.72 or coin.age >= 2.2:
                    coin.alive = False
                    picked_total += coin.amount_copper
                    continue
                pull = min(dist, 13.5 * dt)
                coin.x += (dx / dist) * pull
                coin.y += (dy / dist) * pull
                coin.z += (dz / dist) * pull
            alive_coins.append(coin)
        self.coin_drops = alive_coins

        if picked_total > 0:
            if currency is not None:
                currency.add(picked_total)
            events.append(
                CombatEvent(
                    kind="coin_pickup",
                    damage=picked_total,
                    x=px,
                    y=py + 1.55,
                    z=pz,
                    message=f"+{format_copper(picked_total)}",
                )
            )

        if not any_engaged and self.hp < self.max_hp:
            self.out_of_combat_timer += dt
            if self.out_of_combat_timer >= 3.5:
                self.out_of_combat_timer = 0.0
                self.hp = min(self.max_hp, self.hp + 1)

        return events
