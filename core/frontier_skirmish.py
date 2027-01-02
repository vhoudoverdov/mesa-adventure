"""Engine-agnostic real-time unscripted combat engine for live Frontier Outpost skirmishes.

Unlike scripted world-boss choreography, outcomes here are NOT pre-rolled when live:
  - Participating named explorers (`SimulatedPlayer` + `ExplorerGear`) enter with real HP,
    armor mitigation, shield block chance, and class-authentic roles:
      * fighter: melee frontline, draws raider focus, blocks with shield (-55% dmg)
      * ranger (crossbow/slingshot): kites at 6.5-9.0u firing 3D bolts, backpedals under pressure
      * rogue (daggers/rapier/seax): agile flanking melee strikes
      * caster (wand/staff): fires 3D elemental bolts & heals wounded allies below 55% HP
  - `outpost~` raiders genuinely target the nearest living opponent (explorer OR player/merc),
    move with collision resolution, swing on real attack cooldowns, and deal real `attack_damage`.
  - Wounded explorers (`<= 15%` HP) physically break off and retreat out of the courtyard.
  - Battle ends organically when all raiders hit 0 HP (`"explorers_won"`) or all explorers
    retreat without the player holding the post (`"raiders_won"`).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

from core.frontier_outposts_site import OutpostSiteSpec, local_to_world
from core.steering import WalkerNav, face_detour, nav_of, steer_step

_RANGED_SUBTYPES: frozenset[str] = frozenset({"bow", "crossbow", "slingshot"})
CHARTERED_RAID_STAGING_SECONDS: float = 8.0
_CASTER_BOLT_RGBS: tuple[tuple[int, int, int], ...] = (
    (255, 142, 54),   # ember fire
    (114, 212, 255),  # glacial frost
    (196, 134, 255),  # arcane thunder
    (112, 232, 136),  # verdant nature
)

_FIGHT_CALLOUTS: tuple[str, ...] = (
    "Hold the crossroads!",
    "Push them back!",
    "Watch your flank!",
    "Don't let them take the post!",
)
_RETREAT_CALLOUTS: tuple[str, ...] = (
    "Taking heavy hits — falling back!",
    "Too many of them — pulling back!",
    "Need to regroup!",
)
_HEAL_CALLOUTS: tuple[str, ...] = (
    "Hold fast — mending you!",
    "Stay up — healing light!",
)


def classify_explorer_role(sp: Any) -> tuple[str, bool, float]:
    """Return `(role, has_shield, armor_mitigation)` from `sp.gear`."""
    gear = getattr(sp, "gear", None)
    if gear is None:
        return "fighter", False, 0.14
    loadout = getattr(gear, "loadout", None)
    bucket = str(getattr(loadout, "bucket", "fighter"))
    weap = gear.equipped("weapon")
    weap_kind = str(getattr(weap, "subtype", "") or "").lower()
    has_shield = gear.equipped("offhand") is not None
    stats = getattr(gear, "stats", None)
    armor_val = float(getattr(stats, "armor_rating", 0) or 0)
    mit = max(0.08, min(0.36, 0.08 + armor_val * 0.008))
    if bucket == "caster":
        return "caster", has_shield, mit
    if bucket == "leather":
        return ("ranger" if weap_kind in _RANGED_SUBTYPES else "rogue"), has_shield, mit
    return "fighter", has_shield, mit


@dataclass
class SkirmishCombatant:
    sp: Any
    handle: str
    role: str                    # "fighter" | "ranger" | "rogue" | "caster"
    max_hp: int
    hp: int
    has_shield: bool
    armor_mit: float
    base_damage: int
    bolt_rgb: tuple[int, int, int] = (232, 206, 118)
    attack_cd: float = 0.4
    heal_cd: float = 1.8
    retreating: bool = False
    retreated: bool = False
    retreat_x: float = 0.0
    retreat_z: float = 0.0
    callout_cd: float = 3.5
    damage_dealt: int = 0
    unit_id: str = ""              # garrison troop type (`core.fort_garrison`); "" for named explorers
    perched: bool = False          # True when stationed on an elevated watchtower / wall perch


@dataclass
class SkirmishProjectile:
    proj_id: int
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    target_id: str
    damage: int
    rgb: tuple[int, int, int]
    ttl: float = 1.6


@dataclass
class SkirmishEvent:
    kind: str                    # "hit_raider" | "hit_explorer" | "block" | "heal" | "retreat" | "callout"
    x: float
    y: float
    z: float
    amount: int = 0
    actor: str = ""
    text: str = ""


class FrontierSkirmishSession:
    """Real-time, unscripted skirmish controller for one contested Frontier Outpost."""

    def __init__(
        self,
        site: OutpostSiteSpec,
        skirmish_serial: int,
        explorers: list[Any],
        raiders: list[Any],
        *,
        rng: random.Random | None = None,
        fort_tier: int = 1,
        fort_faction: str = "explorers",
        sabotaged: bool = False,
        tower_level: int = 0,
        fort_works: tuple[str, ...] = (),
        staging_seconds: float = 0.0,
        pending_waves: tuple[tuple[str, ...], ...] = (),
    ) -> None:
        self.site = site
        self.serial = int(skirmish_serial)
        self.rng = rng or random.Random(skirmish_serial * 7919 + 17)
        self.fort_tier = max(1, min(5, int(fort_tier)))
        self.fort_faction = str(fort_faction)
        self.sabotaged = bool(sabotaged)
        self.tower_level = max(0, min(3, int(tower_level))) if self.fort_faction == "explorers" else 0
        self.fort_works: frozenset[str] = frozenset(str(w) for w in fort_works) if self.fort_faction == "explorers" else frozenset()
        self.raiders: list[Any] = list(raiders)
        self.combatants: list[SkirmishCombatant] = []
        self.projectiles: list[SkirmishProjectile] = []
        self._raider_navs: dict[str, WalkerNav] = {}  # apart from the raiders' own AI, which also moves them
        self._raider_cds: dict[str, float] = {str(getattr(r, "id", i)): 0.55 + 0.25 * i for i, r in enumerate(self.raiders)}
        self._next_proj_id: int = 1
        self.player_helped: bool = False
        self.elapsed: float = 0.0
        self.outcome: str | None = None   # None | "explorers_won" | "raiders_won"
        self.staging_left: float = max(0.0, float(staging_seconds))
        self._was_staging: bool = self.staging_left > 0.0
        self.pending_waves: list[tuple[str, ...]] = [tuple(w) for w in pending_waves if w]
        self.wave_index: int = 0
        self.total_waves: int = 1 + len(self.pending_waves)
        # Active watchtower / lookout perch firing slots (T2: 1 tower, T3+: 2 towers, plus defensive Fort Works)
        self._tower_cds: list[float] = []
        self._tower_kinds: list[str] = []   # "watchtower" | "archer_tower" | "ballista_bastion"
        if self.fort_tier >= 2 or self.tower_level >= 1:
            self._tower_cds.append(2.0)
            self._tower_kinds.append("watchtower")
        if self.fort_tier >= 3 or self.tower_level >= 2:
            self._tower_cds.append(3.4)
            self._tower_kinds.append("watchtower")
        if "archer_tower" in self.fort_works:
            self._tower_cds.append(1.8)
            self._tower_kinds.append("archer_tower")
        if "ballista_bastion" in self.fort_works:
            self._tower_cds.append(2.8)
            self._tower_kinds.append("ballista_bastion")

        # Scale explorer HP & damage from real raider stats + explorer gear so fights stay tense (20-50s)
        ref_raider_hp = max(40, int(sum(max(1, int(getattr(r, "max_hp", 80))) for r in self.raiders) / max(1, len(self.raiders))))
        ref_raider_dmg = max(5, int(sum(max(1, int(getattr(r, "attack_damage", 10))) for r in self.raiders) / max(1, len(self.raiders))))

        for idx, sp in enumerate(explorers):
            role, has_shield, armor_mit = classify_explorer_role(sp)
            role = str(getattr(sp, "troop_role", "") or role)
            power = max(0.4, float(getattr(sp, "troop_power", 1.0) or 1.0))  # garrison troops scale by unit
            hp_mult = {"fighter": 1.45, "rogue": 1.12, "ranger": 1.02, "caster": 0.96}[role] * power
            # Blend with gear vitality for individual character feel
            gear = getattr(sp, "gear", None)
            vit_bonus = 1.0 + min(0.25, float(getattr(getattr(gear, "stats", None), "vitality", 10) or 10) * 0.004)
            max_hp = max(45, int(round(max(ref_raider_hp * 0.85, ref_raider_dmg * 6.0) * hp_mult * vit_bonus)))
            dmg_mult = {"fighter": 0.095, "rogue": 0.090, "ranger": 0.100, "caster": 0.105}[role]
            base_dmg = max(5, int(round(ref_raider_hp * dmg_mult * power)))
            unit_id = str(getattr(sp, "troop_unit", "") or "")
            perched = bool(getattr(sp, "troop_perched", False))
            bolt_rgb = (
                _CASTER_BOLT_RGBS[idx % len(_CASTER_BOLT_RGBS)]
                if role == "caster"
                else ((186, 214, 244) if unit_id == "ballista" else (238, 212, 128))
            )
            c = SkirmishCombatant(
                sp=sp,
                handle=str(getattr(getattr(sp, "profile", None), "handle", f"explorer_{idx}")),
                role=role,
                max_hp=max_hp,
                hp=max_hp,
                has_shield=has_shield,
                armor_mit=armor_mit,
                base_damage=base_dmg,
                bolt_rgb=bolt_rgb,
                attack_cd=0.55 + idx * 0.30,
                heal_cd=0.6,
                callout_cd=2.0 + idx * 1.8,
                unit_id=unit_id,
                perched=perched,
            )
            self._sync_sp_hp(c)
            self.combatants.append(c)

    @staticmethod
    def _sync_sp_hp(c: SkirmishCombatant) -> None:
        c.sp.skirmish_hp = int(max(0, c.hp))
        c.sp.skirmish_max_hp = int(max(1, c.max_hp))

    def active_explorers(self) -> list[SkirmishCombatant]:
        return [c for c in self.combatants if not c.retreated and c.hp > 0]

    def live_raiders(self) -> list[Any]:
        return [r for r in self.raiders if getattr(r, "alive", False) and not getattr(r, "removed", False)]

    def needs_next_wave(self) -> bool:
        """True when the current wave is nearly spent and another raider wave is waiting to march in."""
        return (
            self.outcome is None
            and self.staging_left <= 0.0
            and bool(self.pending_waves)
            and len(self.live_raiders()) <= 1
        )

    def pop_next_wave(self) -> tuple[str, ...] | None:
        if not self.pending_waves:
            return None
        return self.pending_waves.pop(0)

    def add_wave_raiders(self, new_raiders: list[Any]) -> None:
        """Append a reinforcement wave of raiders to the active live skirmish."""
        if not new_raiders:
            return
        self.wave_index += 1
        for i, r in enumerate(new_raiders):
            self.raiders.append(r)
            rid = str(getattr(r, "id", id(r)))
            self._raider_cds[rid] = 0.65 + 0.25 * i

    def _end_staging(self, raiders: list[Any], events: list[SkirmishEvent]) -> None:
        self.staging_left = 0.0
        self._was_staging = False
        for r in raiders:
            if hasattr(r, "temperament"):
                r.temperament = "aggressive"
        if self.combatants:
            lead = self.combatants[0]
            msg = "Here they come — hold the gate!"
            lead.sp.chat_text = msg
            events.append(SkirmishEvent("callout", lead.sp.x, lead.sp.y + 1.9, lead.sp.z, actor=lead.handle, text=msg))

    def step(
        self,
        dt: float,
        *,
        world_data: Any,
        player_pos: tuple[float, float] | None = None,
        player_engaged_raiders: bool = False,
    ) -> tuple[str | None, list[SkirmishEvent]]:
        """Advance unscripted bidirectional combat by `dt` seconds. Returns `(outcome, events)`."""
        if self.outcome is not None:
            return self.outcome, []
        dt = min(0.05, max(0.0, float(dt)))
        self.elapsed += dt
        events: list[SkirmishEvent] = []

        raiders = self.live_raiders()
        active_ex = self.active_explorers()

        # Check player help (if any raider has taken player damage or player is fighting in courtyard)
        if player_engaged_raiders:
            self.player_helped = True

        # Staging / rally grace window on chartered raids: raiders form up outside the South gate while
        # the player has time to press [F] for the War Table (broken immediately if the player attacks).
        if self.staging_left > 0.0:
            player_struck = player_engaged_raiders or any(
                getattr(r, "engaged", False) or int(getattr(r, "hp", 0)) < int(getattr(r, "max_hp", 0))
                for r in raiders
            )
            if player_struck:
                self.player_helped = True
                self._end_staging(raiders, events)
            else:
                self.staging_left = max(0.0, self.staging_left - dt)
                gate_x, gate_z = local_to_world(self.site, 0.0, -9.2)
                for idx, r in enumerate(raiders):
                    ox = (-2.6, 2.6, -1.1, 1.1)[idx % 4]
                    tx, tz = local_to_world(self.site, ox, -9.4 - 0.8 * (idx // 4))
                    dx, dz = tx - r.x, tz - r.z
                    dist = math.hypot(dx, dz)
                    r.facing_deg = math.degrees(math.atan2(gate_x - r.x, gate_z - r.z))
                    if dist > 0.45:
                        spd = 1.45
                        step_d = min(dist, spd * dt)
                        nx = r.x + (dx / dist) * step_d
                        nz = r.z + (dz / dist) * step_d
                        rid = str(getattr(r, "id", id(r)))
                        nx, nz = steer_step(r, world_data, nx, nz, dt, float(getattr(r, "collision_radius", 0.55)),
                                            nav=self._raider_navs.setdefault(rid, WalkerNav()))
                        gy, in_w = world_data.sample_ground(nx, nz)
                        if not in_w:
                            r.x, r.y, r.z = nx, gy, nz
                            r.walk_phase = float(getattr(r, "walk_phase", 0.0)) + dt * spd * 2.4
                for c in self.combatants:
                    c.sp.fight_swing = False
                    c.sp.speed_ratio = 0.0
                    c.sp.facing_deg = math.degrees(math.atan2(gate_x - c.sp.x, gate_z - c.sp.z))
                if self.staging_left <= 0.0:
                    self._end_staging(raiders, events)
                return None, events

        # 1. Advance flying 3D bolts / elemental orbs
        raider_by_id = {str(getattr(r, "id", "")): r for r in raiders}
        kept_projs: list[SkirmishProjectile] = []
        for p in self.projectiles:
            p.ttl -= dt
            if p.ttl <= 0.0:
                continue
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.z += p.vz * dt
            tgt = raider_by_id.get(p.target_id)
            if tgt is not None and tgt.alive:
                if math.hypot(tgt.x - p.x, tgt.z - p.z) <= max(0.75, float(getattr(tgt, "collision_radius", 0.55)) + 0.35):
                    self._damage_raider(tgt, p.damage, p.x, p.z, events)
                    continue
            kept_projs.append(p)
        self.projectiles = kept_projs
        raiders = self.live_raiders()

        # 2. Explorer AI: real HP, wounded retreat, caster heals, ranged kiting, melee flanks
        for c in self.combatants:
            sp = c.sp
            if getattr(sp, "skirmish_hit_flash", 0.0) > 0.0:
                sp.skirmish_hit_flash = max(0.0, float(sp.skirmish_hit_flash) - dt)
            if getattr(sp, "skirmish_heal_flash", 0.0) > 0.0:
                sp.skirmish_heal_flash = max(0.0, float(sp.skirmish_heal_flash) - dt)
            c.attack_cd = max(0.0, c.attack_cd - dt)
            c.heal_cd = max(0.0, c.heal_cd - dt)
            c.callout_cd = max(0.0, c.callout_cd - dt)

            if c.retreated:
                sp.fight_swing = False
                sp.speed_ratio = 0.0
                continue

            if c.retreating:
                sp.fight_swing = False
                self._move_sp_toward(sp, c.retreat_x, c.retreat_z, 4.4, dt, world_data)
                if math.hypot(c.retreat_x - sp.x, c.retreat_z - sp.z) <= 1.6:
                    c.retreated = True
                    sp.speed_ratio = 0.0
                continue

            # Trigger wounded retreat at <= 15% HP
            if c.hp <= max(1, int(c.max_hp * 0.15)):
                c.retreating = True
                ang = math.atan2(sp.z - self.site.z, sp.x - self.site.x)
                c.retreat_x = self.site.x + math.cos(ang) * 18.0
                c.retreat_z = self.site.z + math.sin(ang) * 18.0
                msg = self.rng.choice(_RETREAT_CALLOUTS)
                sp.chat_text = msg
                sp.chat_until = self.elapsed + 3.5
                events.append(SkirmishEvent("retreat", sp.x, sp.y + 1.8, sp.z, actor=c.handle, text=msg))
                continue

            if not raiders:
                sp.fight_swing = False
                sp.speed_ratio = 0.0
                continue

            # Caster healing check: mend any active ally below 55% HP!
            if c.role == "caster" and c.heal_cd <= 0.0:
                wounded = [
                    a for a in active_ex if not a.retreating and a.hp < int(a.max_hp * 0.55)
                ]
                if wounded:
                    ally = min(wounded, key=lambda a: a.hp / max(1, a.max_hp))
                    heal_amt = max(10, int(round(ally.max_hp * 0.22)))
                    ally.hp = min(ally.max_hp, ally.hp + heal_amt)
                    self._sync_sp_hp(ally)
                    ally.sp.skirmish_heal_flash = 0.55
                    c.heal_cd = 5.5
                    c.attack_cd = max(c.attack_cd, 0.9)
                    sp.facing_deg = math.degrees(math.atan2(ally.sp.x - sp.x, ally.sp.z - sp.z))
                    sp.fight_swing = True
                    msg = self.rng.choice(_HEAL_CALLOUTS)
                    sp.chat_text = msg
                    events.append(SkirmishEvent("heal", ally.sp.x, ally.sp.y + 1.7, ally.sp.z, amount=heal_amt, actor=c.handle, text=msg))
                    continue

            foe = min(raiders, key=lambda r: math.hypot(r.x - sp.x, r.z - sp.z))
            dx, dz = foe.x - sp.x, foe.z - sp.z
            dist = math.hypot(dx, dz)
            sp.facing_deg = math.degrees(math.atan2(dx, dz))

            if c.perched:
                # Perched tower archer / ballista crew: holds the high platform, never backpedals off the tower.
                if c.unit_id == "ballista":
                    foe = max(raiders, key=lambda r: (int(getattr(r, "hp", 1)), -math.hypot(r.x - sp.x, r.z - sp.z)))
                else:
                    foe = min(raiders, key=lambda r: math.hypot(r.x - sp.x, r.z - sp.z))
                dx, dz = foe.x - sp.x, foe.z - sp.z
                dist = math.hypot(dx, dz)
                sp.facing_deg = math.degrees(math.atan2(dx, dz))
                sp.speed_ratio = 0.0
                sp.fight_swing = c.attack_cd < 0.28
                perch_range = 20.0 + 2.0 * self.tower_level
                if dist <= perch_range and c.attack_cd <= 0.0:
                    dmg_boost = 1.0 + 0.06 * self.tower_level + (0.08 if "archer_tower" in self.fort_works else 0.0)
                    if c.unit_id == "ballista" and "ballista_bastion" in self.fort_works:
                        dmg_boost += 0.10
                    self._launch_projectile(c, foe, dmg_mult=dmg_boost)
                    cadence = 2.20 if c.unit_id == "ballista" else 1.55
                    cadence *= max(0.78, 1.0 - 0.06 * self.tower_level - (0.06 if "archer_tower" in self.fort_works else 0.0))
                    c.attack_cd = cadence
            elif c.role in ("ranger", "caster"):
                # Ranged kiting: backpedal (slower than a charging raider so unguarded ranged allies can be caught!)
                if dist < 4.2 and dist > 0.05:
                    bx = sp.x - (dx / dist) * 3.0
                    bz = sp.z - (dz / dist) * 3.0
                    self._move_sp_toward(sp, bx, bz, 2.15, dt, world_data)
                    sp.facing_deg = math.degrees(math.atan2(dx, dz))
                    sp.fight_swing = False
                elif dist > 9.2:
                    self._move_sp_toward(sp, foe.x, foe.z, 3.6, dt, world_data)
                    sp.fight_swing = False
                else:
                    sp.speed_ratio = 0.0
                    sp.fight_swing = c.attack_cd < 0.28
                    if c.attack_cd <= 0.0:
                        self._launch_projectile(c, foe)
                        c.attack_cd = 1.65 if c.role == "caster" else 1.45
            else:
                # Melee fighter / rogue
                strike_r = float(getattr(foe, "collision_radius", 0.55)) + 1.45
                if dist > strike_r:
                    spd = 4.1 if c.role == "rogue" else 3.75
                    self._move_sp_toward(sp, foe.x, foe.z, spd, dt, world_data)
                    sp.fight_swing = False
                else:
                    sp.speed_ratio = 0.0
                    sp.walk_phase += dt * 11.0
                    sp.fight_swing = True
                    if c.attack_cd <= 0.0:
                        dmg = max(4, int(round(c.base_damage * self.rng.uniform(0.85, 1.20))))
                        self._damage_raider(foe, dmg, sp.x, sp.z, events)
                        c.damage_dealt += dmg
                        c.attack_cd = 0.88 if c.role == "rogue" else 1.15

            if c.callout_cd <= 0.0 and self.rng.random() < 0.18:
                c.callout_cd = self.rng.uniform(7.0, 12.0)
                msg = self.rng.choice(_FIGHT_CALLOUTS)
                sp.chat_text = msg
                events.append(SkirmishEvent("callout", sp.x, sp.y + 1.9, sp.z, actor=c.handle, text=msg))

        # 3. Raider AI: two-way aggro against closest ground explorer (or volley perched archers if no ground foes remain!)
        raiders = self.live_raiders()
        active_ex = [c for c in self.combatants if not c.retreated and not c.retreating and c.hp > 0]
        ground_ex = [c for c in active_ex if not c.perched]
        for r in raiders:
            # If the player is right next to this raider and engaged, yield movement to CombatController
            if player_pos is not None and getattr(r, "engaged", False):
                if math.hypot(r.x - player_pos[0], r.z - player_pos[1]) <= 7.5:
                    continue
            if not active_ex:
                continue
            targets = ground_ex if ground_ex else active_ex
            # Raiders favor frontline fighters within 4.5u, else closest explorer
            target_c = min(
                targets,
                key=lambda c: math.hypot(c.sp.x - r.x, c.sp.z - r.z) - (1.8 if c.role == "fighter" else 0.0),
            )
            dx, dz = target_c.sp.x - r.x, target_c.sp.z - r.z
            dist = math.hypot(dx, dz)
            r.facing_deg = math.degrees(math.atan2(dx, dz))
            rid = str(getattr(r, "id", id(r)))
            self._raider_cds[rid] = max(0.0, self._raider_cds.get(rid, 0.0) - dt)
            atk_r = 10.5 if target_c.perched else max(2.15, float(getattr(r, "attack_range", 2.0)))
            if dist > atk_r:
                spd = max(3.15, float(getattr(r, "move_speed", 3.15)))
                step_d = min(dist - atk_r * 0.85, spd * dt)
                if step_d > 1e-4:
                    nx = r.x + (dx / dist) * step_d
                    nz = r.z + (dz / dist) * step_d
                    nx, nz = steer_step(r, world_data, nx, nz, dt, float(getattr(r, "collision_radius", 0.55)),
                                        nav=self._raider_navs.setdefault(rid, WalkerNav()))
                    gy, in_w = world_data.sample_ground(nx, nz)
                    if not in_w:
                        r.x, r.y, r.z = nx, gy, nz
                        r.walk_phase = float(getattr(r, "walk_phase", 0.0)) + dt * spd * 2.8
            else:
                if self._raider_cds[rid] <= 0.0:
                    r.attack_swing_timer = 0.34
                    self._raider_cds[rid] = max(1.20, float(getattr(r, "attack_cooldown", 1.55))) * (1.35 if target_c.perched else 1.0)
                    base_atk = float(getattr(r, "attack_damage", 10)) * (0.50 if target_c.perched else 1.0)
                    # Monster T4-T5 Shaman Altar Aura (+20% raider attack damage unless sabotaged!)
                    if self.fort_faction == "raiders" and self.fort_tier >= 4 and not self.sabotaged:
                        base_atk *= 1.20
                    raw_dmg = max(4, int(round(base_atk * self.rng.uniform(0.85, 1.15))))
                    blocked = target_c.has_shield and self.rng.random() < 0.28
                    mit_mult = (1.0 - target_c.armor_mit) * (0.45 if blocked else 1.0)
                    # Explorer T5 Regional Citadel Aura (-15% incoming damage to defenders!)
                    if self.fort_faction == "explorers" and self.fort_tier >= 5:
                        mit_mult *= 0.85
                    final_dmg = max(2, int(round(raw_dmg * mit_mult)))
                    target_c.hp = max(0, target_c.hp - final_dmg)
                    self._sync_sp_hp(target_c)
                    target_c.sp.skirmish_hit_flash = 0.24
                    events.append(
                        SkirmishEvent(
                            "block" if blocked else "hit_explorer",
                            target_c.sp.x,
                            target_c.sp.y + 1.55,
                            target_c.sp.z,
                            amount=final_dmg,
                            actor=target_c.handle,
                        )
                    )

        # 3b. Active Watchtower Archers (Explorer T2+: 1 tower, T3+: 2 towers, plus upgraded bastions) & Monster Lookout Perches!
        if self._tower_cds:
            tower_locals = (
                ((-0.55, 0.78), (2.35, 2.55), (8.22, -5.14), (-8.22, -5.14))
                if self.fort_faction == "explorers"
                else ((-2.85, 1.45), (2.55, 2.25))
            )
            for ti in range(len(self._tower_cds)):
                self._tower_cds[ti] = max(0.0, self._tower_cds[ti] - dt)
                if self._tower_cds[ti] > 0.0:
                    continue
                kind = self._tower_kinds[ti] if ti < len(self._tower_kinds) else "watchtower"
                tlx, tlz = tower_locals[ti % len(tower_locals)]
                twx, twz = local_to_world(self.site, tlx, tlz)
                twy = float(world_data.sample_ground(twx, twz)[0]) + (3.3 if kind != "watchtower" else 3.0)
                if self.fort_faction == "explorers" and raiders:
                    if kind == "ballista_bastion" or self.tower_level >= 3:
                        # Heavy turrets / Ballista Bastion prioritize highest-HP brute raiders
                        foe = max(raiders, key=lambda r: (int(getattr(r, "hp", 1)), -math.hypot(r.x - twx, r.z - twz)))
                    else:
                        foe = min(raiders, key=lambda r: math.hypot(r.x - twx, r.z - twz))
                    dx, dz = foe.x - twx, foe.z - twz
                    dy = (foe.y + 0.95) - twy
                    dist = max(0.05, math.sqrt(dx * dx + dy * dy + dz * dz))
                    if kind == "ballista_bastion":
                        spd = 18.0
                        dmg_frac = 0.11 + 0.015 * self.tower_level
                        rgb = (182, 218, 252)
                        cd = max(2.8, 3.8 - 0.20 * self.tower_level)
                    elif kind == "archer_tower":
                        spd = 15.5
                        dmg_frac = 0.075 + 0.010 * self.tower_level
                        rgb = (255, 226, 118)
                        cd = max(2.2, 3.0 - 0.15 * self.tower_level)
                    else:
                        spd = 14.5 + 1.0 * self.tower_level
                        dmg_frac = 0.065 + 0.010 * self.tower_level
                        rgb = (212, 226, 246) if self.tower_level >= 3 else (252, 224, 118)
                        cd = max(2.6, 3.6 - 0.25 * self.tower_level)
                    tower_dmg = max(6, int(round(max(1, int(getattr(foe, "max_hp", 80))) * dmg_frac)))
                    self.projectiles.append(
                        SkirmishProjectile(
                            proj_id=self._next_proj_id,
                            x=twx,
                            y=twy,
                            z=twz,
                            vx=(dx / dist) * spd,
                            vy=(dy / dist) * spd,
                            vz=(dz / dist) * spd,
                            target_id=str(getattr(foe, "id", "")),
                            damage=tower_dmg,
                            rgb=rgb,
                            ttl=min(2.0, dist / spd + 0.35),
                        )
                    )
                    self._next_proj_id += 1
                    self._tower_cds[ti] = cd
                elif self.fort_faction == "raiders" and active_ex and not self.sabotaged:
                    tgt_c = min(active_ex, key=lambda c: math.hypot(c.sp.x - twx, c.sp.z - twz))
                    perch_dmg = max(3, int(round(tgt_c.max_hp * 0.06 * (1.0 - tgt_c.armor_mit))))
                    tgt_c.hp = max(0, tgt_c.hp - perch_dmg)
                    self._sync_sp_hp(tgt_c)
                    tgt_c.sp.skirmish_hit_flash = 0.22
                    events.append(
                        SkirmishEvent(
                            "hit_explorer",
                            tgt_c.sp.x,
                            tgt_c.sp.y + 1.55,
                            tgt_c.sp.z,
                            amount=perch_dmg,
                            actor=tgt_c.handle,
                        )
                    )
                    self._tower_cds[ti] = 3.6

        # 4. Unscripted Victory / Defeat Check
        if not self.live_raiders() and not self.pending_waves:
            self.outcome = "explorers_won"
        elif not any(not c.retreated and not c.retreating and c.hp > 0 for c in self.combatants):
            player_holding = (
                player_pos is not None
                and math.hypot(player_pos[0] - self.site.x, player_pos[1] - self.site.z) <= 12.0
            )
            if not player_holding:
                self.outcome = "raiders_won"

        return self.outcome, events

    def _damage_raider(self, raider: Any, dmg: int, from_x: float, from_z: float, events: list[SkirmishEvent]) -> None:
        if not getattr(raider, "alive", False):
            return
        if hasattr(raider, "take_damage"):
            raider.take_damage(dmg, from_x, from_z)
        else:
            raider.hp = max(0, int(raider.hp) - int(dmg))
        raider.hit_flash_timer = 0.14
        raider.since_hit = 0.0
        events.append(SkirmishEvent("hit_raider", raider.x, raider.y + 1.4, raider.z, amount=dmg))

    def _launch_projectile(self, c: SkirmishCombatant, foe: Any, *, dmg_mult: float = 1.0) -> None:
        sp = c.sp
        dx, dz = foe.x - sp.x, foe.z - sp.z
        launch_y = sp.y + (1.35 if c.perched else 1.15)
        dy = (foe.y + 0.95) - launch_y
        dist = max(0.05, math.sqrt(dx * dx + dy * dy + dz * dz))
        spd = 16.5 if (c.perched and c.unit_id == "ballista") else (15.0 if c.perched else (13.5 if c.role == "ranger" else 10.5))
        dmg = max(5, int(round(c.base_damage * dmg_mult * self.rng.uniform(0.88, 1.22))))
        self.projectiles.append(
            SkirmishProjectile(
                proj_id=self._next_proj_id,
                x=sp.x,
                y=launch_y,
                z=sp.z,
                vx=(dx / dist) * spd,
                vy=(dy / dist) * spd,
                vz=(dz / dist) * spd,
                target_id=str(getattr(foe, "id", "")),
                damage=dmg,
                rgb=c.bolt_rgb,
                ttl=min(2.0, dist / spd + 0.35),
            )
        )
        self._next_proj_id += 1

    @staticmethod
    def _move_sp_toward(sp: Any, tx: float, tz: float, spd: float, dt: float, world_data: Any) -> None:
        if math.hypot(tx - sp.x, tz - sp.z) < 0.05:
            sp.speed_ratio = 0.0
            return
        if hasattr(world_data, "fort_waypoint"):    # walk out by the gate, not into the wall
            tx, tz = world_data.fort_waypoint(sp.x, sp.z, tx, tz)
        dx, dz = tx - sp.x, tz - sp.z
        dist = max(1e-3, math.hypot(dx, dz))
        step_d = min(dist, spd * dt)
        nx = sp.x + (dx / dist) * step_d
        nz = sp.z + (dz / dist) * step_d
        nx, nz = steer_step(sp, world_data, nx, nz, dt, 0.35)
        gy, in_w = world_data.sample_ground(nx, nz)
        if not in_w:
            sp.x, sp.y, sp.z = nx, gy, nz
            sp.ground_y = gy
        sp.facing_deg = math.degrees(math.atan2(dx, dz))
        face_detour(sp)
        sp.speed_ratio = min(1.0, spd / 3.8) * nav_of(sp).pace
        sp.walk_phase += dt * spd * 2.6


def troop_staging_positions(site: OutpostSiteSpec, n_troops: int) -> list[tuple[float, float, float]]:
    """Clear `(x, z, facing_deg)` muster spots inside the courtyard for a chartered fort's garrison troops."""
    offsets = ((-1.8, -1.7), (1.8, -1.7), (-5.0, -2.0), (5.0, -2.0))
    out: list[tuple[float, float, float]] = []
    for i in range(max(0, min(len(offsets), n_troops))):
        ox, oz = offsets[i]
        wx, wz = local_to_world(site, ox, oz)
        facing = math.degrees(math.atan2(site.x - wx, site.z - wz)) + 180.0
        out.append((wx, wz, facing))
    return out


def troop_perch_positions(
    site: OutpostSiteSpec,
    roster: list[tuple[str, int]],
    *,
    fort_tier: int = 1,
    tower_level: int = 0,
    fort_works: tuple[str, ...] = (),
) -> list[tuple[float, float, float, float]]:
    """Return `(x, z, facing_deg, perch_dy)` for every troop in `roster`.

    Ranged garrison units (`crossbowman`, `ballista`) reuse their existing rig on elevated watchtower platforms
    (`perch_dy > 0`) when the fort has watchtowers or defensive bastions; melee troops muster on the ground.
    """
    ground_offsets = ((-1.8, -1.7), (1.8, -1.7), (-5.0, -2.0), (5.0, -2.0))
    perch_locals: list[tuple[float, float, float]] = []
    works_set = set(fort_works)
    if fort_tier >= 2 or tower_level >= 1 or "archer_tower" in works_set or "ballista_bastion" in works_set:
        perch_locals.append((-0.55, 0.78, 2.55))
    if fort_tier >= 3 or tower_level >= 2 or ("archer_tower" in works_set and "ballista_bastion" in works_set):
        perch_locals.append((2.35, 2.55, 2.65))
    g_idx = 0
    p_idx = 0
    out: list[tuple[float, float, float, float]] = []
    for unit_id, _idx in roster:
        if unit_id in ("crossbowman", "ballista") and p_idx < len(perch_locals):
            ox, oz, dy = perch_locals[p_idx]
            p_idx += 1
            wx, wz = local_to_world(site, ox, oz)
            facing = math.degrees(math.atan2(site.x - wx, site.z - wz)) + 180.0
            out.append((wx, wz, facing, dy))
        else:
            ox, oz = ground_offsets[g_idx % len(ground_offsets)]
            g_idx += 1
            wx, wz = local_to_world(site, ox, oz)
            facing = math.degrees(math.atan2(site.x - wx, site.z - wz)) + 180.0
            out.append((wx, wz, facing, 0.0))
    return out


def skirmish_staging_positions(site: OutpostSiteSpec, n_explorers: int) -> list[tuple[float, float, float]]:
    """Compute clear arrival `(x, z, facing_deg)` positions on the South apron for rallying explorers."""
    offsets = ((-3.4, -3.2), (3.4, -3.2), (0.0, -4.4))
    out: list[tuple[float, float, float]] = []
    for i in range(max(0, min(len(offsets), n_explorers))):
        ox, oz = offsets[i]
        wx, wz = local_to_world(site, ox, oz)
        facing = math.degrees(math.atan2(site.x - wx, site.z - wz))
        out.append((wx, wz, facing))
    return out


def skirmish_raider_positions(site: OutpostSiteSpec, count: int) -> tuple[tuple[float, float], ...]:
    """Approach positions outside the South gate (`lz < -11`) for raiders assaulting a friendly fort."""
    base = ((-3.4, -11.8), (3.4, -11.8), (-1.4, -13.4), (1.4, -13.4), (0.0, -14.8))
    out: list[tuple[float, float]] = []
    for i in range(max(1, int(count))):
        lx, lz = base[i % len(base)]
        if i >= len(base):
            ring = i // len(base)
            lx += (0.85 if i % 2 == 0 else -0.85) * ring
            lz -= 1.2 * ring
        out.append(local_to_world(site, lx, lz))
    return tuple(out)


def skirmish_wave_plan(
    base_species: tuple[str, ...],
    *,
    fort_tier: int = 1,
    troop_count: int = 0,
    tower_count: int = 0,
    grand_siege: bool = False,
    strength: float = 1.0,
    kind: str = "raid_assault",
    serial: int = 1,
) -> tuple[tuple[str, ...], ...]:
    """Plan 1..4 raider waves for a live 3D skirmish so chartered/fortified forts face a real assault.

    - `explorer_push` (attacking a hostile camp) is always a single garrison wave.
    - `raid_assault` scales wave count with fort tier, hired garrison troops, towers, and Grand Sieges,
      and scales total raiders down proportionally when a Host fleet was weakened (`strength < 1.0`).
    """
    species = tuple(base_species) if base_species else ("goblin", "orc")
    if kind != "raid_assault":
        n = max(1, round(len(species) * max(0.25, min(1.0, float(strength)))))
        return (species[:n],)

    t = max(1, min(5, int(fort_tier)))
    tr = max(0, int(troop_count))
    tw = max(0, int(tower_count))
    n_waves = 1
    if tr >= 2 or t >= 3 or tw >= 2:
        n_waves += 1
    if tr >= 4 and (t >= 4 or tw >= 3):
        n_waves += 1
    if grand_siege:
        n_waves += 1

    per_wave = len(species)
    total_slots = max(2, round(n_waves * per_wave * max(0.25, min(1.0, float(strength)))))
    waves: list[tuple[str, ...]] = []
    remaining = total_slots
    wave_i = 0
    while remaining > 0:
        take = min(per_wave, remaining)
        rot = (serial + wave_i) % len(species)
        rotated = species[rot:] + species[:rot]
        waves.append(tuple(rotated[:take]))
        remaining -= take
        wave_i += 1
    return tuple(waves)
