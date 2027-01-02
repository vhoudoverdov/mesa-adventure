"""Engine-agnostic `CombatController` and `CombatEvent` coordinating weapons, magic projectiles, and monsters."""
from __future__ import annotations

import math
import random
from typing import Callable
from dataclasses import dataclass, field

from assets.magic import SPELL_CATALOG as _SPELL_CATALOG
from assets.magic import ChanneledBeam, GroundHazard, LockSpell, MagicProjectile, SpellSlot

# Cap (seconds) on the player staff/wand spell cooldown so 10s+ spells never lock out the weapon.
PLAYER_SPELL_CD_CAP: float = 3.0
from assets.monsters import ChestTrap, LootChest, Monster, TrapSpellStep
from assets.monsters.tomb_bosses import TOMB_BOSS_SPECIES
from assets.monsters.base import (
    compute_combat_peer_nudge,
    compute_follower_follow_step,
    formation_spots,
    pick_companion_spawn_pos,
)
from assets.weapons import InventoryMaceWeapon, InventoryStaffWeapon, RangedWeapon, ShortSword, Weapon
from core.blocking import roll_block
from core.currency import CoinDrop, Currency, format_copper, roll_monster_currency_drop
from core import threat as _threat
from core.elements import apply_elemental_hit, scale_incoming_elemental
from core import status_effects as _status
from core.steering import clear_walk, face_detour, nav_of, place_beside, resolver, steer_step
from core.ko_pose import KO_RESPAWN_PAUSE, MERC_CORPSE_LINGER, ko_duration, pick_ko_style
from core.stats import CharacterStats
from core.emergence import (
    DEFAULT_MONSTER_REACTION_RULES,
    MonsterReactionRule,
    evaluate_monster_reactions,
)
from core.diagnostics import note_swallowed


def has_line_of_sight(
    world,
    x0: float,
    z0: float,
    x1: float,
    z1: float,
    probe_radius: float = 0.14,
    step: float = 0.30,
    ignore_grates: bool = True,
) -> bool:
    """Return True if the horizontal segment `(x0, z0) -> (x1, z1)` is clear of world obstacles/pillars."""
    if world is None or not hasattr(world, "resolve_collisions"):
        return True
    dx = x1 - x0
    dz = z1 - z0
    dist = math.hypot(dx, dz)
    if dist <= 0.9:
        return True
    # Skip 0.45u margins at both endpoints so hugging a wall doesn't self-occlude
    start_d = 0.45
    end_d = dist - 0.45
    if end_d <= start_d:
        return True
    blink_walls = world.resolve_blink_collisions if (ignore_grates and hasattr(type(world), "resolve_blink_collisions")) else None
    steps = max(1, int(math.ceil((end_d - start_d) / max(0.1, step))))
    for i in range(steps + 1):
        d = start_d + (end_d - start_d) * (i / float(steps))
        t = d / dist
        sx = x0 + dx * t
        sz = z0 + dz * t
        if blink_walls is not None:
            rx, rz = blink_walls(sx, sz, player_radius=probe_radius)
        else:
            rx, rz = world.resolve_collisions(sx, sz, player_radius=probe_radius)
        if math.hypot(rx - sx, rz - sz) > 0.04:
            return False
    return True


@dataclass
class WorldItemDrop:
    """Real pickable `InventoryItem` dropped onto the tomb floor from a shattered LootChest."""

    drop_id: str
    item: object  # core.inventory.InventoryItem
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    spin_speed: float
    landed: bool = False
    bounced: bool = False
    picked_up: bool = False
    age: float = 0.0


LOCKED_CHEST_HINT = "The chest is securely locked and won't budge. It looks too tough to break."


HEDGE_MAGE_SPECIES_ID = "merc_hedge_mage"  # tags Fennick's log-only flavor events (no toast)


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
    monster_species_id: str = ""
    monster_level: int = 1
    monster_xp_reward: int = 0
    is_mercy: bool = False


@dataclass
class ActiveChestTrapSequence:
    """In-flight multi-step spell trap triggered from a locked `LootChest`."""

    chest: LootChest
    trap: ChestTrap
    elapsed_s: float = 0.0
    fired_indices: set[int] = field(default_factory=set)


_THREAT_RNG = random.Random()


class CombatController:
    """Tracks player health, equipped weapon, active swing timing, magic projectiles, and monster combat ticks."""

    DEFAULT_REGEN_INTERVAL_S: float = 3.5
    CAMPFIRE_REGEN_INTERVAL_S: float = 1.6

    def __init__(
        self,
        weapon: Weapon | None = None,
        max_hp: int = 20,
        reaction_rules: tuple[MonsterReactionRule, ...] = DEFAULT_MONSTER_REACTION_RULES,
        inventory=None,
    ) -> None:
        self.player_control: tuple | None = None  # last grab or shove landed on the player, drained by `main`
        self.weapon: Weapon = weapon or ShortSword()
        self.has_weapon_equipped: bool = True
        self.player_inventory = inventory
        self.reaction_rules: tuple[MonsterReactionRule, ...] = reaction_rules
        # Extra item rolls for a chest at (x, z), set by the game for places with their own economy.
        self.area_chest_bonus: Callable[[float, float], int] | None = None
        self.max_hp: int = max_hp
        self.hp: int = max_hp
        self.player_stats: CharacterStats = CharacterStats()

        self.swing_timer: float = 0.0
        self.morph_swing_duration: float = 0.25
        self.morph_swing_side: int = 1  # alternates +1/-1 for left/right claw swipes
        self.cooldown_timer: float = 0.0
        # Player staff/wand spell cooldown (separate from the melee-swing `cooldown_timer`).
        self.spell_cd_timer: float = 0.0
        self.hurt_grace_timer: float = 0.0
        # True while the player's off-hand shield is fully raised (set by the app from right-mouse input).
        self.shield_raised: bool = False
        self.room_entry_grace_timer: float = 0.0
        self.player_acted: bool = False  # set by attacks/casts; consumed by `update` to break Alchemy invisibility
        self.out_of_combat_timer: float = 0.0
        self.total_defeated: int = 0
        self.projectiles: list[MagicProjectile] = []
        self._sight_world = None  # zone geometry for wall checks, set by each `update` / attack / cast
        self.hazards: list[GroundHazard] = []
        self.beams: list[ChanneledBeam] = []
        self.active_traps: list[ActiveChestTrapSequence] = []
        self.coin_drops: list[CoinDrop] = []
        self._coin_seq: int = 0
        self.item_drops: list[WorldItemDrop] = []
        self._item_drop_seq: int = 0
        self._proj_seq: int = 0
        # Monsters conjured mid-tick by allied casters (flushed into the monster list at the end of `update`).
        self._pending_ally_spawns: list[Monster] = []
        self.weapon_drawn: bool = True
        self.is_ko: bool = False
        self.ko_style: str = ""
        self.ko_timer: float = 0.0
        self.ko_attacker_name: str = ""
        self.ko_summary: str = ""
        self.last_unwind_result = None
        # Torvald's innate Scrounge passive: recent hostile KO sites & combat-state edge detection
        self._scrounge_clock: float = 0.0
        self._scrounge_seen_ids: set[str] = set()
        self._scrounge_kills: list[tuple[float, float, float, float]] = []  # (time, x, y, z)
        self._scrounge_prev_combat: bool = False
        self.active_dungeon_theme: str | None = None
        self.emergence: Any = None
        self.current_biome_id: str | None = None

    def _update_torvald_scrounge(
        self,
        dt: float,
        monsters: list[Monster],
        living_allies: list[Monster],
        in_combat: bool,
        events: list[CombatEvent],
        rng: random.Random | None = None,
    ) -> None:
        """Torvald's innate (non-spell) Scrounge: after combat ends, a single 10% roll to scrounge loot."""
        r = rng or random
        self._scrounge_clock += dt
        for m in monsters:
            if m.alive or m.is_player_ally or m.species_id == "loot_chest":
                continue
            if m.id in self._scrounge_seen_ids:
                continue
            self._scrounge_seen_ids.add(m.id)
            self._scrounge_kills.append((self._scrounge_clock, m.x, m.y, m.z))
        if len(self._scrounge_seen_ids) > 256:
            self._scrounge_seen_ids = {m.id for m in monsters}
        horizon = self._scrounge_clock - 90.0
        self._scrounge_kills = [k for k in self._scrounge_kills if k[0] >= horizon][-12:]

        ended = self._scrounge_prev_combat and not in_combat
        self._scrounge_prev_combat = in_combat
        if not ended or not self._scrounge_kills:
            return
        for ally in living_allies:
            if not hasattr(ally, "roll_scrounge_trigger"):
                continue
            near = [
                k for k in self._scrounge_kills
                if math.hypot(k[1] - ally.x, k[3] - ally.z) <= float(getattr(ally, "SCROUNGE_RANGE", 16.0))
            ]
            if not near or not ally.roll_scrounge_trigger(r):
                continue
            _, kx, ky, kz = r.choice(near)
            self._spawn_coin_burst(kx, ky, kz, r.randint(2, 10), rng=r)
            found = ["coins"]
            if r.random() < 0.5:
                from assets.items import make_inventory_item

                n_pot = 1 if r.random() < 0.75 else 2
                for _ in range(n_pot):
                    self.spawn_ground_item(make_inventory_item("pot_minor_healing_d", rng=r), kx, ky, kz, rng=r)
                found.append("a potion" if n_pot == 1 else "potions")
            events.append(
                CombatEvent(
                    kind="alert",
                    x=ally.x,
                    y=ally.y + 1.5,
                    z=ally.z,
                    target_name=ally.name,
                    message=f"{ally.name} scrounged {' and '.join(found)} from a fallen foe!",
                )
            )
            self._scrounge_kills = []
            break

    @property
    def is_channeling(self) -> bool:
        """True while the player holds a channeled tether: rooted, with no attacks or other casts."""
        return any(bm.from_player and bm.alive for bm in self.beams)

    def begin_room_entry_grace(self, seconds: float = 0.95) -> None:
        """Pause the room's monster combat/spell loop briefly (~1s max) right after entering a new room."""
        self.room_entry_grace_timer = max(0.0, min(1.0, float(seconds)))

    def respawn(self, monsters: list[Monster] | None = None) -> None:
        """Acknowledge a KO, restore full HP, and clear active projectiles/aggro."""
        self.is_ko = False
        self.ko_style = ""
        self.ko_timer = 0.0
        self.hp = self.max_hp
        self.player_control = None
        self.hurt_grace_timer = 1.0
        self.room_entry_grace_timer = 0.0
        self.out_of_combat_timer = 0.0
        self.swing_timer = 0.0
        self.cooldown_timer = 0.0
        self.spell_cd_timer = 0.0
        self.projectiles.clear()
        self.hazards.clear()
        self.beams.clear()
        self._clear_active_traps()
        if monsters is not None:
            for om in monsters:
                om.engaged = False
                om.stop_timer = 0.0
                _threat.forget(_threat.PLAYER_ID, (om,))
                if hasattr(om, "channel_timer"):
                    om.channel_timer = 0.0

    def tick_ko(self, dt: float) -> None:
        """Advance the KO collapse animation clock (no-op unless knocked out)."""
        if self.is_ko:
            self.ko_timer += max(0.0, float(dt))

    @property
    def ko_ready(self) -> bool:
        """True once the KO collapse has finished and the respawn prompt may be shown / acknowledged."""
        return bool(self.is_ko and self.ko_timer >= ko_duration(self.ko_style) + KO_RESPAWN_PAUSE)

    @property
    def is_weapon_visibly_drawn(self) -> bool:
        """True only when a weapon is both equipped and currently unsheathed."""
        return bool(self.has_weapon_equipped and self.weapon_drawn)

    def set_equipped_weapon(self, weapon: Weapon | None) -> None:
        """Update the player's equipped combat weapon, or pass None for unarmed/empty hands."""
        if weapon is None:
            self.has_weapon_equipped = False
            self.swing_timer = 0.0
        else:
            self.weapon = weapon
            self.has_weapon_equipped = True

    def sheath_weapon(self) -> bool:
        """Immediately sheath any drawn weapon (returns True if weapon was previously drawn)."""
        was_drawn = bool(self.has_weapon_equipped and self.weapon_drawn)
        self.weapon_drawn = False
        return was_drawn

    def unsheath_weapon(self) -> bool:
        """Immediately draw the equipped weapon if armed (returns True if weapon is now visibly drawn)."""
        if not self.has_weapon_equipped:
            self.weapon_drawn = False
            return False
        self.weapon_drawn = True
        return True

    def toggle_sheath(self) -> bool:
        """Sheath or unsheath the active weapon (returns new `weapon_drawn` state; False if unarmed)."""
        if not self.has_weapon_equipped:
            self.weapon_drawn = False
            return False
        self.weapon_drawn = not self.weapon_drawn
        return self.weapon_drawn

    def clear_projectiles(self, currency: Currency | None = None) -> None:
        self.projectiles.clear()
        self.hazards.clear()
        self.beams.clear()
        self._clear_active_traps()
        if currency is not None:
            for c in self.coin_drops:
                if c.alive and c.amount_copper > 0:
                    currency.add(c.amount_copper)
        self.coin_drops.clear()
        self.item_drops.clear()

    def _clear_active_traps(self) -> None:
        for seq in self.active_traps:
            seq.chest.trap_active = False
        self.active_traps.clear()

    def try_open_locked_chest(
        self,
        chest: LootChest,
        *,
        mercenary: Monster | None,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        world=None,
        player_effects=None,
        rng: random.Random | None = None,
    ) -> tuple[str, list[CombatEvent]]:
        """Attempt to open a locked `LootChest` via a hired lockpicking mercenary (Vex).

        Returns `(outcome, events)` where `outcome` is one of:
        `"not_locked"`, `"trap_busy"`, `"no_lockpicker"`, `"in_combat"`, `"unavailable"`,
        `"unlocked"`, or `"trap_sprung"`.
        """
        events: list[CombatEvent] = []
        if not chest.alive or chest.removed or not chest.is_locked:
            return "not_locked", events
        if chest.trap_active:
            msg = f"{chest.name}'s arcane ward trap is actively discharging!"
            events.append(CombatEvent(kind="alert", x=chest.x, y=chest.y + 1.3, z=chest.z, target_name=chest.name, message=msg))
            return "trap_busy", events

        if mercenary is None or not getattr(mercenary, "can_pick_locks", False):
            msg = LOCKED_CHEST_HINT
            events.append(CombatEvent(kind="alert", x=chest.x, y=chest.y + 1.3, z=chest.z, target_name=chest.name, message=msg))
            return "no_lockpicker", events

        hostiles_engaged = any(
            m.alive
            and not m.removed
            and not m.is_player_ally
            and m.family != "destructible"
            and not m.never_engages
            and m.engaged
            for m in monsters
        )
        can_pick, reason = mercenary.can_attempt_lockpick(hostiles_engaged=hostiles_engaged)
        if not can_pick:
            outcome = "in_combat" if ("combat" in reason.lower()) else "unavailable"
            events.append(CombatEvent(kind="alert", x=chest.x, y=chest.y + 1.3, z=chest.z, target_name=chest.name, message=reason))
            return outcome, events

        # Mercenaries cannot follow onto Blink/Leap-only ledges or behind closed iron grates
        iso_fn = world.is_isolated_location if (world is not None and hasattr(type(world), "is_isolated_location")) else None
        chest_isolated = (
            bool(iso_fn(chest.x, chest.z, chest.y, mercenary.x, mercenary.z, mercenary.y))
            if iso_fn is not None
            else (abs(chest.y - mercenary.y) > 0.72)
        )
        if chest_isolated:
            msg = f"{mercenary.name} cannot reach {chest.name} here — cast Adept's Fiddle or Wizard's Disengage instead!"
            events.append(CombatEvent(kind="alert", x=chest.x, y=chest.y + 1.3, z=chest.z, target_name=chest.name, message=msg))
            return "unreachable", events

        # Position Vex right beside the chest's front clasp to work the tumblers
        f_rad = math.radians(chest.facing_deg)
        pick_x = chest.x + math.sin(f_rad) * 1.15
        pick_z = chest.z + math.cos(f_rad) * 1.15
        if world is not None and hasattr(type(world), "resolve_collisions_3d"):
            pick_x, pick_z = world.resolve_collisions_3d(pick_x, pick_z, chest.y, player_radius=mercenary.collision_radius)
        elif world is not None and hasattr(world, "resolve_collisions"):
            pick_x, pick_z = world.resolve_collisions(pick_x, pick_z, player_radius=mercenary.collision_radius)
        if world is not None and hasattr(type(world), "sample_ground_3d"):
            mercenary.y = float(world.sample_ground_3d(pick_x, pick_z, chest.y)[0])
        elif world is not None and hasattr(world, "sample_ground"):
            mercenary.y = float(world.sample_ground(pick_x, pick_z)[0])
        mercenary.x, mercenary.z = pick_x, pick_z
        mercenary.facing_deg = math.degrees(math.atan2(chest.x - mercenary.x, chest.z - mercenary.z))
        mercenary.attack_swing_timer = 0.35

        r = rng if rng is not None else random
        if mercenary.roll_lockpick(rng=r):
            chest.unlock_and_open()
            chest_drops = self.spawn_tomb_chest_items(chest.x, chest.y, chest.z, rng=r)
            n_cd = len(chest_drops)
            drop_note = (
                f" ({n_cd} item{'s' if n_cd != 1 else ''} dropped!)"
                if n_cd > 0
                else " (No equipment inside.)"
            )
            events.append(
                CombatEvent(
                    kind="kill",
                    damage=0,
                    damage_type="physical",
                    x=chest.x,
                    y=chest.y + 1.5,
                    z=chest.z,
                    target_name=chest.name,
                    message=f"{mercenary.name} picked the lock on {chest.name}! Treasure bursts onto the floor!{drop_note}",
                )
            )
            return "unlocked", events

        # Failed lockpick (25% chance): 100% chance of springing the chest's trap!
        events.append(
            CombatEvent(
                kind="alert",
                x=chest.x,
                y=chest.y + 1.4,
                z=chest.z,
                target_name=chest.name,
                message=f"{mercenary.name} failed to pick {chest.name} — TRAP SPRUNG!",
            )
        )
        if chest.trap is not None:
            trap_evs = self.trigger_chest_trap(
                chest,
                px=px,
                py=py,
                pz=pz,
                monsters=monsters,
                world=world,
                player_effects=player_effects,
                rng=r,
            )
            events.extend(trap_evs)
        return "trap_sprung", events

    def cast_lock_spell(
        self,
        spell: LockSpell,
        *,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        monsters: list[Monster],
        world=None,
        player_effects=None,
        tavern_data=None,
        inventory=None,
        rng: random.Random | None = None,
        consume_charge=None,
        target=None,
    ) -> list[CombatEvent]:
        """Cast Adept's Fiddle / Wizard's Disengage at the locked chest or door in front of the player.

        Only locked chests and locked doors are valid targets. A charge is consumed (via `consume_charge`)
        only once a target is found. Chests always spring their trap, whether or not the lock yields.
        """
        events: list[CombatEvent] = []
        r = rng if rng is not None else random
        rng_range = float(spell.cast_range)
        dir_x = math.sin(math.radians(facing_deg))
        dir_z = math.cos(math.radians(facing_deg))

        def _in_front(tx: float, tz: float) -> float | None:
            dx, dz = tx - px, tz - pz
            dist = math.hypot(dx, dz)
            if dist > rng_range:
                return None
            if dist >= 0.25 and (dx / dist) * dir_x + (dz / dist) * dir_z < 0.25:
                return None
            return dist

        best_chest: LootChest | None = None
        best_door = None
        if target is not None:
            if isinstance(target, LootChest) and target.alive and not target.removed and target.is_locked:
                if _in_front(target.x, target.z) is not None:
                    best_chest = target
            elif hasattr(target, "is_open") and getattr(target, "is_locked", False) and not getattr(target, "is_open", False):
                if _in_front(target.x, target.z) is not None:
                    best_door = target
        else:
            best_d = 1e9
            for m in monsters:
                if not isinstance(m, LootChest) or not m.alive or m.removed or not m.is_locked:
                    continue
                d = _in_front(m.x, m.z)
                if d is not None and d < best_d:
                    best_chest, best_d = m, d
            if tavern_data is not None:
                for door in getattr(tavern_data, "doors", ()):
                    if not door.is_locked or door.is_open:
                        continue
                    d = _in_front(door.x, door.z)
                    if d is not None and d < best_d:
                        best_door, best_chest, best_d = door, None, d

        if best_chest is None and best_door is None:
            events.append(
                CombatEvent(
                    kind="alert",
                    x=px,
                    y=py + 1.25,
                    z=pz,
                    target_name=spell.name,
                    message=f"{spell.name} fizzles — it only works on a locked chest or door in front of you!",
                )
            )
            return events
        if best_chest is not None and best_chest.trap_active:
            events.append(
                CombatEvent(
                    kind="alert",
                    x=best_chest.x,
                    y=best_chest.y + 1.3,
                    z=best_chest.z,
                    target_name=best_chest.name,
                    message=f"{best_chest.name}'s arcane ward trap is actively discharging!",
                )
            )
            return events

        if consume_charge is not None and not consume_charge():
            return events
        succeeded = spell.roll_unlock(r)

        if best_door is not None:
            if succeeded:
                best_door.is_locked = False
                msg = f"Cast {spell.name} — the lock on {best_door.label} door clicks open!"
            else:
                msg = f"Cast {spell.name} — the {best_door.label} door lock resists and stays locked."
            events.append(
                CombatEvent(kind="cast", x=best_door.x, y=py + 1.4, z=best_door.z, target_name=best_door.label, message=msg)
            )
            return events

        chest = best_chest
        # The trap springs on every attempt; capture it before unlocking clears it.
        if chest.trap is not None:
            events.append(
                CombatEvent(
                    kind="alert",
                    x=chest.x,
                    y=chest.y + 1.4,
                    z=chest.z,
                    target_name=chest.name,
                    message=f"{spell.name} sets off {chest.name} — TRAP SPRUNG!",
                )
            )
            events.extend(
                self.trigger_chest_trap(
                    chest, px=px, py=py, pz=pz, monsters=monsters, world=world, player_effects=player_effects, rng=r
                )
            )
        if succeeded:
            chest.unlock_and_open()
            chest_drops = self.spawn_tomb_chest_items(chest.x, chest.y, chest.z, rng=r)
            n_cd = len(chest_drops)
            drop_note = (
                f" ({n_cd} item{'s' if n_cd != 1 else ''} dropped!)" if n_cd > 0 else " (No equipment inside.)"
            )
            events.append(
                CombatEvent(
                    kind="kill",
                    damage=0,
                    damage_type="magic",
                    x=chest.x,
                    y=chest.y + 1.5,
                    z=chest.z,
                    target_name=chest.name,
                    message=f"{spell.name} unlocked {chest.name}! Treasure bursts onto the floor!{drop_note}",
                )
            )
        else:
            events.append(
                CombatEvent(
                    kind="alert",
                    x=chest.x,
                    y=chest.y + 1.3,
                    z=chest.z,
                    target_name=chest.name,
                    message=f"{spell.name} failed — {chest.name} remains locked.",
                )
            )
        return events

    def trigger_chest_trap(
        self,
        chest: LootChest,
        *,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        world=None,
        player_effects=None,
        rng: random.Random | None = None,
    ) -> list[CombatEvent]:
        """Spring `chest.trap`, firing immediate (`delay_s <= 0`) steps and queueing delayed steps."""
        events: list[CombatEvent] = []
        trap = chest.trap
        if trap is None or not trap.steps:
            return events
        chest.trap_sprung_count += 1
        seq = ActiveChestTrapSequence(chest=chest, trap=trap, elapsed_s=0.0)
        for idx, step in enumerate(trap.steps):
            if step.delay_s <= 1e-6:
                seq.fired_indices.add(idx)
                self._execute_trap_spell_step(
                    chest,
                    step,
                    px=px,
                    py=py,
                    pz=pz,
                    monsters=monsters,
                    world=world,
                    events=events,
                    player_effects=player_effects,
                    rng=rng,
                )
        if len(seq.fired_indices) < len(trap.steps) and not self.is_ko:
            chest.trap_active = True
            self.active_traps.append(seq)
        else:
            chest.trap_active = False
        return events

    def _execute_trap_spell_step(
        self,
        chest: LootChest,
        step: TrapSpellStep,
        *,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        world=None,
        events: list[CombatEvent],
        player_effects=None,
        rng: random.Random | None = None,
    ) -> None:
        """Execute a single generalized spell step cast radially from `chest` onto everyone in range."""
        from assets.magic import MAGIC_CATALOG

        spell = MAGIC_CATALOG.get(step.spell_id)
        if spell is None:
            return
        r = rng if rng is not None else random
        cx, cy, cz = chest.x, chest.y, chest.z
        caster_label = f"{chest.name} Trap"

        # 1. Time-Stop trap step (e.g. Archmage's Stop): freezes EVERYONE in radius (player, Vex/allies, critters, monsters)
        if getattr(spell, "is_time_stop", False) or spell.id == "archmage_stop":
            stop_r = float(step.radius_override) if step.radius_override is not None else 7.5
            dur_s = float(getattr(spell, "buff_duration", 5.0))
            dur_lbl = int(round(dur_s))

            if self.hp > 0 and not self.is_ko and math.hypot(px - cx, pz - cz) <= stop_r:
                if player_effects is not None:
                    player_effects.apply_spell(spell, caster_name=caster_label, is_debuff=True)
                events.append(
                    CombatEvent(
                        kind="debuff",
                        x=px,
                        y=py + 1.65,
                        z=pz,
                        target_name="player",
                        message=f"{caster_label} cast {spell.name} on you — STOPPED in place for {dur_lbl}s!",
                    )
                )

            for m in monsters:
                if not m.alive or m.removed or m is chest or not m.is_spell_targetable:
                    continue
                if math.hypot(m.x - cx, m.z - cz) <= stop_r + float(m.collision_radius):
                    if m.apply_stop(dur_s):
                        events.append(
                            CombatEvent(
                                kind="debuff",
                                x=m.x,
                                y=m.y + 1.6,
                                z=m.z,
                                target_name=m.name,
                                message=f"{caster_label} cast {spell.name} on {m.name} — STOPPED in place for {dur_lbl}s!",
                            )
                        )
            return

        # 2. Radial Nova trap step (e.g. Archmage's Nova): blasts EVERYONE in radius per usual Nova mechanics
        if getattr(spell, "aura_style", "") == "cosmic_nova" or spell.id == "archmage_nova":
            default_nr = max(5.5, float(getattr(spell, "zone_radius", 3.8)))
            nova_r = float(step.radius_override) if step.radius_override is not None else default_nr
            dmg = max(1, spell.roll_damage(rng=r))
            dmg_type = getattr(spell, "damage_type", "magic")
            self.out_of_combat_timer = 0.0
            events.append(
                CombatEvent(
                    kind="nova",
                    damage=dmg,
                    damage_type=dmg_type,
                    x=cx,
                    y=cy + 0.45,
                    z=cz,
                    target_name=chest.name,
                    message=f"{caster_label} erupted with {spell.name}!",
                )
            )
            for m in list(monsters):
                if not m.alive or m.removed or m is chest or getattr(m, "is_locked", False):
                    continue
                if math.hypot(m.x - cx, m.z - cz) <= nova_r + float(m.collision_radius):
                    actual, killed = m.take_damage(self._scale_hit_on(m, dmg, dmg_type, cx, cz, events), cx, cz, knockback=3.2)
                    if m.last_hit_phased:
                        events.append(
                            CombatEvent(
                                kind="miss",
                                damage=0,
                                damage_type=dmg_type,
                                x=m.x,
                                y=m.y + 1.5,
                                z=m.z,
                                target_name=m.name,
                                message=f"{m.name} phased through {caster_label}'s {spell.name}!",
                            )
                        )
                    elif killed:
                        if m.is_player_ally:
                            self._finalize_dead_ally(m, events)
                        else:
                            is_chest = m.species_id == "loot_chest"
                            if not is_chest:
                                if m.family != "critter":
                                    self.total_defeated += 1
                                dropped_c = roll_monster_currency_drop(m, rng=r)
                                if dropped_c > 0:
                                    self._spawn_coin_burst(m.x, m.y, m.z, dropped_c, rng=r)
                                self.spawn_monster_item_drop(m, rng=r)
                            else:
                                self.spawn_tomb_chest_items(m.x, m.y, m.z, rng=r)
                            events.append(
                                CombatEvent(
                                    kind="kill",
                                    damage=actual,
                                    damage_type=dmg_type,
                                    x=m.x,
                                    y=m.y + 1.5,
                                    z=m.z,
                                    target_name=m.name,
                                    message=f"{caster_label}'s {spell.name} defeated {m.name} (-{actual} dmg)!",
                                    monster_species_id=m.species_id,
                                    monster_level=m.level,
                                    monster_xp_reward=0 if m.is_player_ally else m.xp_reward,
                                )
                            )
                    else:
                        events.append(
                            CombatEvent(
                                kind="hit",
                                damage=actual,
                                damage_type=dmg_type,
                                x=m.x,
                                y=m.y + 1.5,
                                z=m.z,
                                target_name=m.name,
                                message=f"{caster_label}'s {spell.name} blasted {m.name} for -{actual} HP ({m.hp}/{m.max_hp})",
                            )
                        )
            if self.hp > 0 and not self.is_ko and math.hypot(px - cx, pz - cz) <= nova_r + 0.35:
                self._apply_player_damage(
                    dmg,
                    f"{caster_label}'s {spell.name}",
                    px,
                    py,
                    pz,
                    monsters,
                    events,
                    verb="blasted",
                    damage_type=dmg_type,
                    player_effects=player_effects,
                )
            return

        # 3. Ground Hazard trap step (e.g. Adept's Void): persistent neutral hazard centered on the chest
        if getattr(spell, "school", "") == "hazard":
            hz_r = float(step.radius_override) if step.radius_override is not None else float(getattr(spell, "zone_radius", 2.8))
            hz_dmg = max(1, spell.roll_damage(rng=r))
            self._proj_seq += 1
            hz = GroundHazard(
                hazard_id=f"traphz_{self._proj_seq}",
                spell_id=spell.id,
                owner_id=chest.id,
                owner_name=caster_label,
                x=cx,
                y=cy,
                z=cz,
                radius=hz_r,
                damage=hz_dmg,
                damage_type=getattr(spell, "damage_type", "magic"),
                tick_interval=float(getattr(spell, "tick_interval", 1.0) or 1.0),
                max_age=float(getattr(spell, "zone_duration", getattr(spell, "max_age", 6.0)) or 6.0),
                color_rgb=spell.color_rgb,
                core_rgb=spell.core_rgb,
                from_player=False,
            )
            hz.from_trap = True
            self.hazards.append(hz)
            events.append(
                CombatEvent(
                    kind="hazard",
                    damage=hz_dmg,
                    damage_type=hz.damage_type,
                    x=cx,
                    y=cy + 0.35,
                    z=cz,
                    target_name=spell.name,
                    message=f"{caster_label} unleashed {spell.name}!",
                )
            )
            return

        # 4. Other debuffs (e.g. Adept's Slow): apply to player in range
        if getattr(spell, "effect_type", "") == "debuff":
            deb_r = float(step.radius_override) if step.radius_override is not None else float(getattr(spell, "cast_range", 7.5))
            if self.hp > 0 and not self.is_ko and math.hypot(px - cx, pz - cz) <= deb_r:
                if player_effects is not None:
                    player_effects.apply_spell(spell, caster_name=caster_label, is_debuff=True)
                events.append(
                    CombatEvent(
                        kind="debuff",
                        x=px,
                        y=py + 1.65,
                        z=pz,
                        target_name="player",
                        message=f"{caster_label} afflicted you with {spell.name}!",
                    )
                )
            return

        # 5. Projectile / Sky-strike spells (e.g. Adept's Bolt, Magic Bolts, Entropic Decay)
        proj_r = float(step.radius_override) if step.radius_override is not None else float(getattr(spell, "cast_range", 10.0))
        targets: list[tuple[float, float, float]] = []
        if self.hp > 0 and not self.is_ko and math.hypot(px - cx, pz - cz) <= proj_r:
            targets.append((px, py + 0.9, pz))
        for m in monsters:
            if m.alive and not m.removed and m is not chest and m.is_spell_targetable:
                if math.hypot(m.x - cx, m.z - cz) <= proj_r:
                    targets.append((m.x, m.y + 0.9, m.z))
        if not targets:
            targets.append((cx + 3.0, cy + 0.9, cz))
        for tx, ty, tz in targets[:4]:
            self._proj_seq += 1
            spawned = spell.cast(
                owner_id=chest.id,
                owner_name=caster_label,
                origin=(cx, cy + 0.85, cz),
                target=(tx, ty, tz),
                seq=self._proj_seq,
                rng=r,
            )
            for p in spawned:
                p.from_player = False
                self.projectiles.append(p)
        events.append(
            CombatEvent(
                kind="alert",
                x=cx,
                y=cy + 1.2,
                z=cz,
                target_name=spell.name,
                message=f"{caster_label} triggered {spell.name}!",
            )
        )

    def _finalize_dead_ally(self, ally: Monster, events: list[CombatEvent]) -> None:
        """Handle mercenary death (the merc is marked fallen by `main`, keeping its gear; revived by Brother Aldric) or summon removal idempotently."""
        if ally.is_mercenary:
            if getattr(ally, "_death_dropped", False):
                return
            ally._death_dropped = True
            # Fall (kneel -> face-plant, or backward) and linger; `_tick_dead_ally` removes the body afterwards.
            ally.ko_style = pick_ko_style()
            ally.ko_timer = 0.0
            ally.vx = 0.0
            ally.vz = 0.0
            events.append(
                CombatEvent(
                    kind="merc_died",
                    damage=0,
                    damage_type="physical",
                    x=ally.x,
                    y=ally.y + 1.4,
                    z=ally.z,
                    target_name=ally.name,
                    message=f"{ally.name} has fallen in battle! Brother Aldric can revive them; their gear is kept.",
                )
            )
        elif ally.is_summoned:
            # Same shrink-out used when a summon expires, instead of vanishing instantly.
            if not ally.is_dissipating:
                ally.begin_summon_dissipate()
                for bm in self.beams:
                    if bm.owner_id == ally.id:
                        bm.alive = False

    def _tick_dead_ally(self, ally: Monster, dt: float, events: list[CombatEvent]) -> None:
        """Advance a fallen companion: mercenaries play their KO collapse then linger; summons shrink away."""
        self._finalize_dead_ally(ally, events)
        if ally.is_mercenary:
            ally.ko_timer += max(0.0, float(dt))
            if ally.ko_timer >= ko_duration(ally.ko_style) + MERC_CORPSE_LINGER:
                ally.removed = True
        elif ally.is_dissipating:
            if ally.tick_summon_dissipate(dt):
                ally.removed = True

    def apply_character_stats(self, stats: CharacterStats) -> None:
        """Apply live 4-stat snapshot (Strength, Dexterity, Magic, Vitality) to combat & Max HP."""
        old_max = self.max_hp
        self.player_stats = stats
        new_max = stats.max_hp
        if new_max != old_max:
            was_full = self.hp >= old_max
            self.max_hp = new_max
            if was_full and new_max > old_max:
                self.hp = new_max
            else:
                self.hp = min(self.hp, new_max)

    def spawn_monster_item_drop(
        self,
        monster: Monster,
        *,
        rng: random.Random | None = None,
        force_drop: bool = False,
    ) -> list[WorldItemDrop]:
        """Sporadically drop a rolled item onto the floor when a monster is defeated.

        Higher rarities are increasingly sporadic; elites and apex guardians have higher drop odds.
        """
        sp_id = str(monster.species_id or "")
        fam = str(monster.family or "")
        if sp_id == "loot_chest":
            return []

        from assets.items import ITEM_CATALOG, ItemRarity, make_inventory_item

        r = rng or random
        reagent_drops: list[WorldItemDrop] = []
        from assets.professions.alchemy import MONSTER_REAGENT_DROPS

        rg = MONSTER_REAGENT_DROPS.get(sp_id)
        if rg is not None and (force_drop or r.random() < rg[1]):
            # Alchemy reagent (spider venom, ectoplasm, Dweller ichor): a separate drop on top of the normal loot roll.
            reagent_drops.append(self.spawn_ground_item(make_inventory_item(rg[0], rng=r), monster.x, monster.y, monster.z, rng=r))
        from assets.items.hide_items import HIDE_DROPS

        hide = HIDE_DROPS.get(sp_id)
        if hide is not None and (force_drop or r.random() < hide[1]):
            inv_hide = make_inventory_item(hide[0], quantity=r.randint(hide[2], hide[3]), rng=r)
            reagent_drops.append(self.spawn_ground_item(inv_hide, monster.x, monster.y, monster.z, rng=r))
        from assets.items.wood_items import WOOD_DROPS

        wood = WOOD_DROPS.get(sp_id)
        if wood is not None and (force_drop or r.random() < wood[1]):
            inv_wood = make_inventory_item(wood[0], quantity=r.randint(wood[2], wood[3]), rng=r)
            reagent_drops.append(self.spawn_ground_item(inv_wood, monster.x, monster.y, monster.z, rng=r))
        if fam == "critter":
            return reagent_drops
        apex_ids = {"arch_tesseract", "yeti", *TOMB_BOSS_SPECIES}
        catacomb_ids = {"dweller", "embalmed", "gravestepper", "ectoplasm", "congregation"}
        elite_ids = {
            "ogre",
            "ogre_mage",
            "tesseract",
            "chapel_guardian",
            "overseer",
            "cosmic_tear",
            "hierophant",
            "congregation",
            "mummy",
            "runeforge_sentinel",
            "lich",
        }
        m_lvl = int(monster.level or 1)

        if sp_id in apex_ids:
            chance = 1.0
            rarity_weights = (
                (ItemRarity.COMMON, 8.0),
                (ItemRarity.MAGIC, 48.0),
                (ItemRarity.RENOWNED, 36.0),
                (ItemRarity.SACRED, 8.0),
            )
        elif sp_id in catacomb_ids or m_lvl >= 75:
            chance = 0.24
            rarity_weights = (
                (ItemRarity.COMMON, 38.0),
                (ItemRarity.MAGIC, 38.0),
                (ItemRarity.RENOWNED, 20.0),
                (ItemRarity.SACRED, 4.0),
            )
        elif sp_id in elite_ids:
            chance = 0.22
            rarity_weights = (
                (ItemRarity.COMMON, 56.5),
                (ItemRarity.MAGIC, 34.0),
                (ItemRarity.RENOWNED, 8.0),
                (ItemRarity.SACRED, 1.5),
            )
        else:
            chance = 0.10
            rarity_weights = ((ItemRarity.COMMON, 72.0), (ItemRarity.MAGIC, 25.0), (ItemRarity.RENOWNED, 3.0))

        # Rare socketable gem drop chance (independent of standard gear drop; slightly higher on bosses/elites)
        gem_chance = 0.08 if sp_id in apex_ids else (0.05 if sp_id in elite_ids else 0.03)
        if r.random() < gem_chance:
            from assets.items.gem_catalog import roll_random_gem

            gem_spec = roll_random_gem(rng=r)
            gem_inv = make_inventory_item(gem_spec.id, quantity=1, rng=r)
            reagent_drops.append(self.spawn_ground_item(gem_inv, monster.x, monster.y, monster.z, rng=r))

        if not force_drop and r.random() >= chance:
            return reagent_drops

        # Pick target rarity tier by weight
        tot_w = sum(w for _, w in rarity_weights)
        pick_w = r.uniform(0.0, tot_w)
        chosen_rarity = ItemRarity.COMMON
        acc = 0.0
        for rar, w in rarity_weights:
            acc += w
            if pick_w <= acc:
                chosen_rarity = rar
                break

        excluded_ids = {"fragment_of_a_dead_star", "pickaxe", "fishing_rod", "herbalist_sickle"}
        pool = [
            it.id
            for it in ITEM_CATALOG.values()
            if it.rarity == chosen_rarity and it.id not in excluded_ids and it.category != "gem"
        ]
        if not pool:
            pool = [it.id for it in ITEM_CATALOG.values() if it.id not in excluded_ids and it.category != "gem"]
        if not pool:
            return reagent_drops

        if sp_id == "forestman" and r.random() < 0.45:
            from core.item_sets import ITEM_SET_CATALOG

            fset = ITEM_SET_CATALOG.get("forestman")
            item_id = r.choice(fset.item_ids) if fset is not None else "forestmans_shield"
        else:
            item_id = r.choice(pool)
        cat_drop = ITEM_CATALOG.get(item_id)
        drop_qty = r.randint(12, 25) if (cat_drop is not None and cat_drop.category == "ammo") else 1
        inv_item = make_inventory_item(item_id, quantity=drop_qty, rng=r)
        ang = r.uniform(0.0, 2.0 * math.pi)
        spd = r.uniform(1.4, 2.5)
        self._item_drop_seq += 1
        drop = WorldItemDrop(
            drop_id=f"itemdrop_{self._item_drop_seq}",
            item=inv_item,
            x=monster.x,
            y=monster.y + 0.55,
            z=monster.z,
            vx=math.cos(ang) * spd,
            vy=r.uniform(4.0, 5.8),
            vz=math.sin(ang) * spd,
            spin_speed=r.uniform(95.0, 200.0),
        )
        self.item_drops.append(drop)
        return reagent_drops + [drop]

    def spawn_tomb_chest_items(
        self,
        x: float,
        y: float,
        z: float,
        *,
        rng: random.Random | None = None,
        count: int | None = None,
        dungeon_theme: str | None = None,
    ) -> list[WorldItemDrop]:
        """Roll 0-5 random items from the full `ITEM_CATALOG` and launch them with LootChest fountain physics."""
        from assets.items import ITEM_CATALOG, make_inventory_item
        from core.living_dungeons import active_living_dungeons

        r = rng or random
        theme = dungeon_theme or self.active_dungeon_theme
        ld = active_living_dungeons()
        bonus = ld.chest_drop_bonus(theme) if (ld is not None and theme and count is None) else 0
        if count is None and self.area_chest_bonus is not None:
            bonus += self.area_chest_bonus(x, z)
        n_drops = max(0, min(6, r.randint(0, 5) + bonus)) if count is None else max(0, int(count))
        spawned: list[WorldItemDrop] = []
        if ld is not None and theme:
            em = self.emergence
            im = getattr(em, "item_market", None) if em is not None else None
            relic, rec_line = ld.claim_lost_relic_for_chest(theme, im, rng=r)
            if relic is not None:
                spawned.append(self.spawn_ground_item(relic, x, y, z, rng=r))
                if rec_line and em is not None:
                    em.record_event(rec_line, category="world")
        if n_drops <= 0 or not ITEM_CATALOG:
            return spawned
        pool_ids = list(ITEM_CATALOG.keys())
        high_pool_ids = [
            iid
            for iid, it in ITEM_CATALOG.items()
            if getattr(it, "rarity", None) is not None
            and getattr(it.rarity, "id", "common") in ("renowned", "sacred")
            and iid != "fragment_of_a_dead_star"
        ]
        endgame_chest_bias = (
            0.45
            if theme == "crownwatch_catacombs"
            else (0.25 if theme in ("astral_realm", "desecrated_fane") else 0.0)
        )
        for idx in range(n_drops):
            if idx == 0 and endgame_chest_bias > 0.0 and high_pool_ids and r.random() < endgame_chest_bias:
                item_id = r.choice(high_pool_ids)
            else:
                item_id = r.choice(pool_ids)
            cat_drop = ITEM_CATALOG.get(item_id)
            drop_qty = r.randint(12, 25) if (cat_drop is not None and cat_drop.category == "ammo") else 1
            inv_item = make_inventory_item(item_id, quantity=drop_qty, rng=r)
            base_ang = (2.0 * math.pi * idx) / float(n_drops) + r.uniform(-0.30, 0.30)
            spd = r.uniform(1.65, 3.15)
            self._item_drop_seq += 1
            drop = WorldItemDrop(
                drop_id=f"itemdrop_{self._item_drop_seq}",
                item=inv_item,
                x=x,
                y=y + 0.55,
                z=z,
                vx=math.cos(base_ang) * spd,
                vy=r.uniform(4.2, 6.4),
                vz=math.sin(base_ang) * spd,
                spin_speed=r.uniform(95.0, 210.0),
            )
            self.item_drops.append(drop)
            spawned.append(drop)
        return spawned

    def spawn_ground_item(
        self,
        inv_item,
        x: float,
        y: float,
        z: float,
        *,
        rng: random.Random | None = None,
    ) -> WorldItemDrop:
        """Drop a specific existing `InventoryItem` onto the floor (e.g. mercenary permadeath)."""
        r = rng or random
        ang = r.uniform(0.0, 2.0 * math.pi)
        spd = r.uniform(1.1, 2.4)
        self._item_drop_seq += 1
        drop = WorldItemDrop(
            drop_id=f"itemdrop_{self._item_drop_seq}",
            item=inv_item,
            x=x,
            y=y + 0.55,
            z=z,
            vx=math.cos(ang) * spd,
            vy=r.uniform(3.6, 5.4),
            vz=math.sin(ang) * spd,
            spin_speed=r.uniform(95.0, 190.0),
        )
        self.item_drops.append(drop)
        return drop

    def find_nearest_ground_item(
        self,
        px: float,
        pz: float,
        max_dist: float = 4.2,
    ) -> WorldItemDrop | None:
        """Return the closest landed, uncollected `WorldItemDrop` within `max_dist` units of `(px, pz)`."""
        best: WorldItemDrop | None = None
        best_d = float(max_dist)
        for drop in self.item_drops:
            if drop.picked_up or not drop.landed:
                continue
            d = math.hypot(drop.x - px, drop.z - pz)
            if d <= best_d:
                best_d = d
                best = drop
        return best

    def pickup_ground_item(self, drop: WorldItemDrop, inventory) -> tuple[bool, str]:
        """Attempt to pick up a landed `WorldItemDrop` into `inventory`."""
        if drop.picked_up:
            return False, "Item already collected."
        slot_idx = inventory.add_item(drop.item)
        if slot_idx is None:
            return False, f"Backpack full! Could not pick up {drop.item.name}."
        drop.picked_up = True
        self.item_drops = [d for d in self.item_drops if not d.picked_up]
        return True, f"Picked up {drop.item.name}!"

    def _spawn_coin_burst(self, x: float, y: float, z: float, total_copper: int, rng: random.Random | None = None) -> None:
        """Spawn a single shiny coin drop representing the total currency looted from a monster or chest."""
        coin_mult = 1.0 + max(0.0, float(getattr(self.player_stats, "coin_find_pct", 0.0) or 0.0))
        amt = int(round(int(total_copper) * coin_mult))
        if amt <= 0:
            return
        r = rng or random
        self._coin_seq += 1
        ang = r.uniform(0.0, math.tau)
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
                pickup_delay=0.48,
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

    # ------------------------------------------------------------------ affliction spells (core/status_effects.py)
    def _monster_status_kill(self, m: Monster, events: list[CombatEvent], label: str, damage_type: str = "nature") -> None:
        """Pay out a monster that a poison tick just killed (loot + XP once; allies/charmed foes give nothing)."""
        m.status_killed = False
        if m.is_player_ally:
            if m.is_mercenary or m.is_summoned:
                events.append(
                    CombatEvent(kind="hit", damage=0, damage_type=damage_type, x=m.x, y=m.y + 1.5, z=m.z,
                                target_name=m.name, message=f"{m.name} succumbs to {label}!")
                )
            self._finalize_dead_ally(m, events)
            return
        if m.species_id == "loot_chest":
            return
        self.total_defeated += 1
        dropped_c = roll_monster_currency_drop(m)
        if dropped_c > 0:
            self._spawn_coin_burst(m.x, m.y, m.z, dropped_c)
        self.spawn_monster_item_drop(m)
        events.append(
            CombatEvent(
                kind="kill", damage=1, damage_type=damage_type, x=m.x, y=m.y + 1.5, z=m.z, target_name=m.name,
                message=f"{m.name} succumbed to {label}!", monster_species_id=m.species_id,
                monster_level=m.level, monster_xp_reward=m.xp_reward,
            )
        )

    def _tick_monster_status(self, m: Monster, dt: float, events: list[CombatEvent]) -> None:
        """Advance one monster's afflictions (poison ticks, sleep, silence, dread, charm expiry)."""
        if not (m.poison_timer > 0.0 or m.frailty_timer > 0.0 or m.silence_timer > 0.0 or m.sleep_timer > 0.0
                or m.dread_timer > 0.0 or m.turn_timer > 0.0 or m.charm_timer > 0.0):
            return
        was_charmed = m.charm_timer > 0.0
        lost = m.tick_status_effects(dt)
        if was_charmed and m.charm_timer <= 0.0 and m.alive:
            events.append(
                CombatEvent(kind="alert", x=m.x, y=m.y + 1.6, z=m.z, target_name=m.name,
                            message=f"{m.name} shakes off the charm and remembers whose side it is on!")
            )
        if m.status_killed:
            self._monster_status_kill(m, events, "poison")
        elif lost > 0 and not m.is_player_ally:
            events.append(
                CombatEvent(kind="hit", damage=lost, damage_type="nature", x=m.x, y=m.y + 1.5, z=m.z, target_name=m.name,
                            message=f"{m.name} writhes from poison for {lost} nature dmg ({m.hp}/{m.max_hp} HP)")
            )

    def _apply_bolt_status(self, bolt, victim, events: list[CombatEvent], *, player_effects=None) -> None:
        """On-hit status of a bolt (Envenom): poison a monster/ally `victim`, or the player when `victim == "player"`."""
        sp = _SPELL_CATALOG.get(bolt.spell_id)
        if sp is None or _status.status_kind(sp) != "poison":
            return
        if victim == "player":
            eff = _status.apply_status_to_player(sp, player_effects, caster_name=bolt.owner_name)
            if eff is not None:
                events.append(
                    CombatEvent(kind="debuff", x=0.0, y=0.0, z=0.0, target_name="player",
                                message=f"{bolt.owner_name}'s {sp.name} POISONS you ({sp.poison_damage}/s for {int(sp.buff_duration)}s)!")
                )
            return
        ok, _ = _status.apply_status_to_monster(sp, victim, caster_id=bolt.owner_id or "player")
        if ok:
            events.append(
                CombatEvent(kind="debuff", x=victim.x, y=victim.y + 1.6, z=victim.z, target_name=victim.name,
                            message=f"{victim.name} is POISONED by {sp.name} ({sp.poison_damage}/s for {int(sp.buff_duration)}s)!")
            )

    def _cast_affliction_spell(
        self, spell, target, *, px: float, py: float, pz: float, monsters, player_effects, rem: int, max_c: int,
        depleted_note: str, events: list[CombatEvent], rng=None,
    ) -> bool:
        """Player-cast Dispel / Hex / Silence / Lullaby / Dread / Charm / Venom Mist (charge already spent). True if handled."""
        kind = _status.status_kind(spell)
        if kind not in ("dispel", "frailty", "silence", "sleep", "dread", "charm", "poison") or spell.id == "apprentice_envenom":
            return False
        note = f"[{rem}/{max_c} charges]{depleted_note}"
        if kind == "dispel" and target == "player":
            washed = player_effects.cleanse() if player_effects is not None else []
            events.append(CombatEvent(kind="cast", damage=0, damage_type="holy", x=px, y=py + 1.25, z=pz, target_name=spell.name,
                                      message=f"Cast {spell.name} on yourself ({', '.join(washed) if washed else 'nothing to wash away'}) {note}"))
            return True
        if kind == "poison":  # Venom Mist: a lingering cloud under the target
            self._proj_seq += 1
            dmg = max(1, spell.roll_damage(rng=rng) + self.player_stats.spell_damage_bonus)
            self.hazards.append(
                GroundHazard(
                    hazard_id=f"pmist_{self._proj_seq}", spell_id=spell.id, owner_id="player", owner_name=self.weapon.name,
                    x=target.x, y=target.y, z=target.z, radius=float(spell.zone_radius), damage=dmg, damage_type="nature",
                    tick_interval=float(spell.tick_interval), max_age=float(spell.buff_duration), from_player=True,
                    color_rgb=tuple(spell.color_rgb), core_rgb=tuple(spell.core_rgb),
                )
            )
            events.append(CombatEvent(kind="cast", damage=dmg, damage_type="nature", x=target.x, y=target.y + 0.5, z=target.z,
                                      target_name=spell.name, message=f"Cast {spell.name} {note}"))
            return True
        if target == "player" or target is None:
            return False
        ok, detail = _status.apply_status_to_monster(spell, target, caster_id="player", origin=(px, pz))
        label = {"frailty": "FRAIL", "silence": "SILENCED", "sleep": "ASLEEP", "dread": "TERRIFIED", "charm": "CHARMED", "dispel": "DISPELLED"}[kind]
        if kind == "dispel":
            msg = f"Cast {spell.name} on {target.name} ({detail}) {note}"
        elif ok:
            msg = f"Cast {spell.name} on {target.name} - {label} for {int(round(float(spell.buff_duration)))}s! {note}"
        else:
            msg = f"{target.name} {detail or 'shrugs off ' + spell.name}! {note}"
        if kind == "charm" and ok:
            _threat.note_cc(target, _threat.PLAYER_ID)
        elif ok and kind in ("frailty", "silence") and not target.is_player_ally:
            target.engaged = True
            _threat.note_cc(target, _threat.PLAYER_ID)
        events.append(CombatEvent(kind="debuff", damage=0, damage_type="magic", x=target.x, y=target.y + 1.6, z=target.z,
                                  target_name=target.name, message=msg))
        return True

    @staticmethod
    def _travel_destination(world, px: float, py: float, pz: float, facing_deg: float, reach: float, leap: bool):
        """Furthest spot up to `reach` ahead that Blink (phases through grates, stays level) or Leap (arcs up ledges) reaches."""
        dx, dz = math.sin(math.radians(facing_deg)), math.cos(math.radians(facing_deg))
        ground = world.sample_ground_3d if (world is not None and hasattr(type(world), "sample_ground_3d")) else None
        walls = world.resolve_collisions_3d if (world is not None and hasattr(type(world), "resolve_collisions_3d")) else None
        blink_walls = world.resolve_blink_collisions if (world is not None and hasattr(type(world), "resolve_blink_collisions")) else None
        rise = float(getattr(type(world), "LEAP_RISE", 2.8))  # a zone with taller ledges says so
        best, height = (px, pz), py
        for i in range(1, int(reach / 0.5) + 1):
            x, z = px + dx * i * 0.5, pz + dz * i * 0.5
            if world is None:
                best = (x, z)
                continue
            if not leap and blink_walls is not None:
                rx, rz = blink_walls(x, z, player_radius=0.45)
            elif walls is not None:
                rx, rz = walls(x, z, height, player_radius=0.45)
            else:
                rx, rz = world.resolve_collisions(x, z, player_radius=0.45)
            if math.hypot(rx - x, rz - z) > 0.05:
                break
            gy, wet = ground(x, z, height) if ground else world.sample_ground(x, z)
            if leap:
                if gy - py <= rise and not wet:
                    best = (x, z)
            else:
                if gy - height > 0.72:
                    break
                # Blink can phase through iron grates mid-step, but must land clear of them.
                if blink_walls is not None:
                    lx, lz = walls(x, z, gy, player_radius=0.45) if walls else world.resolve_collisions(x, z, player_radius=0.45)
                    if math.hypot(lx - x, lz - z) > 0.05:
                        continue
                best, height = (x, z), gy
        return best

    def _cast_support_spell(self, spell, events: list, *, px, py, pz, facing_deg, monsters, world, player_effects, rng) -> None:
        """Party heals, movement, stealth and Detect."""
        kind = spell.support
        destination = None
        if kind in ("blink", "leap"):
            destination = self._travel_destination(world, px, py, pz, facing_deg, spell.reach, kind == "leap")
            if math.hypot(destination[0] - px, destination[1] - pz) < 1.0:
                events.append(CombatEvent(kind="alert", x=px, y=py + 1.25, z=pz, target_name=spell.name,
                                          message=f"{spell.name} fizzles - there is no room ahead of you."))
                return
        if not self.weapon.consume_spell_charge():
            return
        note = f"[{self.weapon.current_charges}/{self.weapon.max_charges} charges]"
        allies = [m for m in monsters if m.is_player_ally and m.alive and not m.removed
                  and math.hypot(m.x - px, m.z - pz) <= spell.cast_range]
        message = f"Cast {spell.name} {note}"
        if kind in ("heal_party", "heal_chain"):
            self.out_of_combat_timer = 0.0
            targets = ["player", *allies]
            shares = [1.0] * len(targets)
            if kind == "heal_chain":
                hurt = lambda t: self.hp / max(1, self.max_hp) if t == "player" else t.hp / max(1, t.max_hp)
                targets = sorted(targets, key=hurt)[: len(spell.jumps)]
                shares = list(spell.jumps)
            total = 0
            for target, share in zip(targets, shares):
                amount = max(1, int(spell.roll_healing(rng=rng) * share))
                if target == "player":
                    before = self.hp
                    self.hp = min(self.max_hp, self.hp + amount)
                    total += self.hp - before
                    if player_effects is not None:
                        player_effects.apply_spell(spell, caster_name=self.weapon.name)
                else:
                    total += target.apply_heal(amount)
            _threat.note_heal(_threat.PLAYER_ID, total, _threat.PLAYER_ID, monsters)
            message = f"Cast {spell.name} (+{total} HP across the party) {note}"
        elif kind == "invisibility":
            if player_effects is not None:
                player_effects.apply_spell(spell, caster_name=self.weapon.name)
            self.player_acted = False  # this cast must not break the invisibility it grants
        elif kind == "detect":
            chests = [m for m in monsters if m.species_id == "loot_chest" and m.alive and not m.removed
                      and math.hypot(m.x - px, m.z - pz) <= spell.reach]
            for chest in chests:
                trap = getattr(chest, "trap", None)
                label = trap.name if trap is not None else ("Locked" if getattr(chest, "is_locked", False) else "Treasure")
                events.append(CombatEvent(kind="alert", x=chest.x, y=chest.y + 1.6, z=chest.z, target_name=chest.name,
                                          message=f"Detected: {label} ({chest.name}, {math.hypot(chest.x - px, chest.z - pz):.0f}u)"))
            foes = sum(1 for m in monsters if m.alive and not m.removed and not m.is_player_ally
                       and m.species_id != "loot_chest" and math.hypot(m.x - px, m.z - pz) <= spell.reach)
            message = f"Cast {spell.name}: {len(chests)} chest(s) and {foes} foe(s) within {int(spell.reach)}u {note}"
        x, z = destination if destination is not None else (px, pz)
        events.append(CombatEvent(kind=kind if destination is not None else "cast", x=x, y=py + 1.25, z=z,
                                  target_name=spell.name, message=message))

    def _warded(self, x0: float, z0: float, x1: float, z1: float) -> bool:
        """True when a standing shield wall (Wizard's Arcane Wall) lies between the two points."""
        return any(hz.blocks and hz.alive and hz.crosses(x0, z0, x1, z1) for hz in self.hazards)

    @staticmethod
    def _ward_event(x: float, y: float, z: float, source: str) -> CombatEvent:
        return CombatEvent(kind="miss", x=x, y=y, z=z, target_name=source,
                           message=f"The Arcane Wall stopped {source}'s magic!")

    def _add_enemy_hazard(self, caster, hz, events: list) -> bool:
        """Lay an enemy's ground spell unless a shield wall stands between the caster and its mark."""
        if self._warded(caster.x, caster.z, hz.x, hz.z):
            events.append(self._ward_event(hz.x, hz.y + 1.2, hz.z, caster.name))
            return False
        if not self._clear(caster.x, caster.z, hz.x, hz.z):
            return False  # no ground spell can be laid on the far side of a wall
        self.hazards.append(hz)
        return True

    def _splash_monsters(self, bolt: MagicProjectile, monsters: list[Monster], events: list, *, exclude) -> None:
        """Impact burst of a player projectile: `splash_damage` to every other foe within `splash_radius`."""
        for m in monsters:
            if m is exclude or not m.alive or m.removed or m.is_player_ally or getattr(m, "is_locked", False):
                continue
            if math.hypot(m.x - bolt.x, m.z - bolt.z) > bolt.splash_radius + float(m.collision_radius):
                continue
            if not self._clear(bolt.x, bolt.z, m.x, m.z):
                continue
            dmg = self._elemental_scale(m, bolt.splash_damage, bolt.damage_type, bolt.x, bolt.z, events)
            actual, killed = m.take_damage(dmg, bolt.x, bolt.z, knockback=1.6)
            m.engaged = True
            _threat.note_damage(m, bolt.owner_id if bolt.owner_id != "player" else _threat.PLAYER_ID, actual)
            event = CombatEvent(
                kind="kill" if killed else "hit", damage=actual, damage_type=bolt.damage_type, x=m.x, y=m.y + 1.5, z=m.z,
                target_name=m.name, message=f"The burst caught {m.name} for {actual} {bolt.damage_type} dmg ({m.hp}/{m.max_hp} HP)",
            )
            if killed:
                event.message = f"The burst felled {m.name} (-{actual} {bolt.damage_type} dmg)!"
                event.monster_species_id, event.monster_level, event.monster_xp_reward = m.species_id, m.level, m.xp_reward
                if m.species_id == "loot_chest":
                    self.spawn_tomb_chest_items(m.x, m.y, m.z)
                else:
                    self.total_defeated += 1
                    dropped_c = roll_monster_currency_drop(m)
                    if dropped_c > 0:
                        self._spawn_coin_burst(m.x, m.y, m.z, dropped_c)
                    self.spawn_monster_item_drop(m)
            events.append(event)

    def try_cast_staff_spell(
        self,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        monsters: list[Monster],
        target=None,
        *,
        biome_id: str | None = None,
        player_effects=None,
        tomb_dungeon=None,
        current_room_id: int | None = None,
        world=None,
        inventory=None,
        tavern_data=None,
        rng: random.Random | None = None,
    ) -> list[CombatEvent]:
        """Explicitly cast the equipped magic staff, wand or mace's bound spell on a clicked `target`.

        Gated by existing spell mechanics (`target_type`, `is_spell_targetable`, range, and
        forward-facing directionality). Clicking an invalid target fizzles cleanly via an
        `alert` event without consuming a charge.
        """
        events: list[CombatEvent] = []
        if self.is_ko or self.cooldown_timer > 0.0 or self.is_channeling:
            return events
        if not isinstance(self.weapon, (InventoryStaffWeapon, InventoryMaceWeapon)) or not self.weapon.has_active_spell:
            return events
        if self.spell_cd_timer > 0.0:
            events.append(
                CombatEvent(
                    kind="alert",
                    x=px,
                    y=py + 1.25,
                    z=pz,
                    target_name=self.weapon.name,
                    message=f"Spell recovering ({self.spell_cd_timer:.1f}s).",
                )
            )
            self.cooldown_timer = 0.3  # avoid spamming the alert every frame
            return events
        if not self.weapon.can_cast_spell:
            events.append(
                CombatEvent(
                    kind="alert",
                    x=px,
                    y=py + 1.25,
                    z=pz,
                    target_name=self.weapon.name,
                    message=f"{self.weapon.name} is out of charges — let it refresh or visit Cantor Orin at the Faire.",
                )
            )
            return events
        spell = self.weapon.get_active_spell()
        if spell is None:
            return events
        if player_effects is not None and getattr(player_effects, "cannot_cast_spells", False):
            if getattr(player_effects, "is_morphed", False):
                msg_block = f"Cannot cast {spell.name} while morphed! Right-click your Morph icon to revert."
            else:
                msg_block = f"{spell.name} dies on your lips - you are SILENCED!"
            events.append(
                CombatEvent(kind="alert", x=px, y=py + 1.25, z=pz, target_name=spell.name, message=msg_block)
            )
            self.cooldown_timer = 0.3
            return events

        if not self.weapon_drawn:
            self.weapon_drawn = True
        if getattr(spell, "support", "") and spell.target_type in ("self", "all_allies"):
            target = "player"  # nothing to aim

        from core.spell_targeting import (
            GroundTarget,
            apply_beneficial_spell_to_monster,
            apply_slow_to_monster,
            is_valid_staff_spell_target,
        )

        ok, err = is_valid_staff_spell_target(
            spell,
            target,
            player_pos=(px, py, pz),
            facing_deg=facing_deg,
        )
        if not ok:
            events.append(
                CombatEvent(
                    kind="alert",
                    x=px,
                    y=py + 1.25,
                    z=pz,
                    target_name=spell.name,
                    message=f"{spell.name} fizzles — {err}",
                )
            )
            return events

        self._sight_world = world
        if (getattr(target, "x", None) is not None and not getattr(target, "is_player_ally", False)
                and not isinstance(spell, LockSpell) and not has_line_of_sight(world, px, pz, target.x, target.z)):
            events.append(
                CombatEvent(kind="alert", x=px, y=py + 1.25, z=pz, target_name=spell.name,
                            message=f"{spell.name} fizzles — no line of sight.")
            )
            return events

        if isinstance(target, GroundTarget):
            gx, gz = float(target.x), float(target.z)
            if world is not None:
                rx, rz = world.resolve_collisions(gx, gz, player_radius=0.48)
                if math.hypot(rx - gx, rz - gz) > 0.35:
                    events.append(
                        CombatEvent(
                            kind="alert", x=px, y=py + 1.25, z=pz, target_name=spell.name,
                            message=f"{spell.name} fizzles — that ground is blocked.",
                        )
                    )
                    return events
                if hasattr(world, "sample_water_depth") and float(world.sample_water_depth(gx, gz)) > 0.5:
                    events.append(
                        CombatEvent(
                            kind="alert", x=px, y=py + 1.25, z=pz, target_name=spell.name,
                            message=f"{spell.name} fizzles — cannot plant in deep water.",
                        )
                    )
                    return events
            for m in monsters:
                if not m.alive or m.removed or m.is_dissipating:
                    continue
                if math.hypot(m.x - gx, m.z - gz) < float(m.collision_radius) + 0.45:
                    events.append(
                        CombatEvent(
                            kind="alert", x=px, y=py + 1.25, z=pz, target_name=spell.name,
                            message=f"{spell.name} fizzles — that space is occupied.",
                        )
                    )
                    return events

        self.swing_timer = self.weapon.swing_duration
        self.cooldown_timer = round(self.weapon.cooldown * self.player_stats.attack_cooldown_multiplier, 3)
        self.spell_cd_timer = round(
            min(PLAYER_SPELL_CD_CAP, max(0.0, float(getattr(spell, "cooldown", 0.0))))
            * self.player_stats.attack_cooldown_multiplier
            * float(getattr(self.player_stats, "spell_cooldown_mult", 1.0)),
            3,
        )
        self.player_acted = True  # casting breaks Alchemy invisibility

        # 1. Lock-picking spells (Adept's Fiddle / Wizard's Disengage)
        if isinstance(spell, LockSpell):
            self.out_of_combat_timer = 0.0
            lock_evs = self.cast_lock_spell(
                spell,
                px=px,
                py=py,
                pz=pz,
                facing_deg=facing_deg,
                monsters=monsters,
                world=world,
                player_effects=player_effects,
                tavern_data=tavern_data,
                inventory=inventory,
                rng=rng,
                consume_charge=self.weapon.consume_spell_charge,
                target=target,
            )
            events.extend(lock_evs)
            return events

        # 2. Wizard's Unwind (pre-validate dungeon state before consuming a charge)
        if spell.id == "wizard_unwind":
            if tomb_dungeon is None or current_room_id is None or not tomb_dungeon.can_unwind(current_room_id):
                events.append(
                    CombatEvent(
                        kind="alert",
                        x=px,
                        y=py + 1.25,
                        z=pz,
                        target_name=spell.name,
                        message="Wizard's Unwind fizzles — there is no previous dungeon chamber to unwind to!",
                    )
                )
                return events
            if self.weapon.consume_spell_charge():
                rem = self.weapon.current_charges
                max_c = self.weapon.max_charges
                depleted_note = " (Depleted)" if rem <= 0 else ""
                allies_here = [
                    am for am in monsters
                    if am.is_player_ally and am.alive and not am.removed
                ]
                res = tomb_dungeon.unwind_room(current_room_id, extra_allies=allies_here)
                self.last_unwind_result = res
                self.projectiles.clear()
                self.hazards.clear()
                self.beams.clear()
                self.item_drops.clear()
                dest_name = tomb_dungeon.get_room(res.to_room_id).name if res is not None else "Previous Chamber"
                events.append(
                    CombatEvent(
                        kind="unwind",
                        damage=0,
                        damage_type="magic",
                        x=res.player_spawn[0] if res is not None else px,
                        y=py + 1.25,
                        z=res.player_spawn[1] if res is not None else pz,
                        target_name=dest_name,
                        message=f"Cast {spell.name}! Rewound party to {dest_name} and reset chamber [{rem}/{max_c} charges]{depleted_note}",
                    )
                )
            return events

        # 2b. Wizard's Portal (instant self-cast; `main` pre-checks zone gates, then moves the party after the swirl)
        if spell.id == "wizard_portal":
            if self.weapon.consume_spell_charge():
                rem = self.weapon.current_charges
                max_c = self.weapon.max_charges
                depleted_note = " (Depleted)" if rem <= 0 else ""
                self.out_of_combat_timer = 0.0
                events.append(
                    CombatEvent(
                        kind="portal",
                        damage=0,
                        damage_type="magic",
                        x=px,
                        y=py + 1.25,
                        z=pz,
                        target_name="Crownwatch Temple",
                        message=f"Cast {spell.name}! Blue force gathers around your party [{rem}/{max_c} charges]{depleted_note}",
                    )
                )
            return events

        # 3. Targeted Time-Magic debuffs (Archmage's Stop / Adept's Slow)
        if spell.id in ("archmage_stop", "adept_slow"):
            if not self.weapon.consume_spell_charge():
                return events
            self.out_of_combat_timer = 0.0
            rem = self.weapon.current_charges
            max_c = self.weapon.max_charges
            depleted_note = " (Depleted)" if rem <= 0 else ""
            dur_s = float(getattr(spell, "buff_duration", 5.0))
            if spell.id == "adept_slow":
                apply_slow_to_monster(spell, target)
                pct_s = int(round((1.0 - float(getattr(spell, "speed_multiplier", 0.5))) * 100))
                stop_msg = f"Cast {spell.name} on {target.name} — SLOWED {pct_s}% for {int(round(dur_s))}s! [{rem}/{max_c} charges]{depleted_note}"
            else:
                target.apply_stop(dur_s)
                _threat.note_cc(target, _threat.PLAYER_ID)
                stop_msg = f"Cast {spell.name} on {target.name} — STOPPED for {int(round(dur_s))}s! [{rem}/{max_c} charges]{depleted_note}"
            events.append(
                CombatEvent(
                    kind="debuff",
                    damage=0,
                    damage_type="magic",
                    x=target.x,
                    y=target.y + 1.6,
                    z=target.z,
                    target_name=target.name,
                    message=stop_msg,
                )
            )
            for reactor, rule in evaluate_monster_reactions(
                trigger="attacked",
                subject=target,
                monsters=monsters,
                rules=self.reaction_rules,
                biome_id=biome_id,
                player_pos=(px, pz),
            ):
                events.append(
                    CombatEvent(
                        kind="alert",
                        x=reactor.x,
                        y=reactor.y + 1.6,
                        z=reactor.z,
                        target_name=reactor.name,
                        message=rule.message or f"Nearby {reactor.name} reacts aggressively!",
                    )
                )
            return events

        # 4. Archmage's Smite (50% instant KO on small undead)
        if spell.id == "archmage_smite":
            if not self.weapon.consume_spell_charge():
                return events
            self.out_of_combat_timer = 0.0
            rem, max_c = self.weapon.current_charges, self.weapon.max_charges
            depleted_note = " (Depleted)" if rem <= 0 else ""
            ko = spell.roll_ko(rng=rng)
            events.append(
                CombatEvent(
                    kind="smite",
                    damage=1 if ko else 0,
                    damage_type="holy",
                    x=target.x,
                    y=target.y,
                    z=target.z,
                    target_name=target.name,
                    message=f"Cast {spell.name} on {target.name} [{rem}/{max_c} charges]{depleted_note}",
                )
            )
            if not ko:
                target.engaged = True
                events.append(
                    CombatEvent(
                        kind="alert",
                        x=target.x,
                        y=target.y + 1.5,
                        z=target.z,
                        target_name=target.name,
                        message=f"{target.name} withstood the {spell.name}!",
                    )
                )
                return events
            actual, killed = target.take_damage(max(1, int(target.hp)), px, pz, knockback=0.0)
            if killed:
                self.total_defeated += 1
                dropped_c = roll_monster_currency_drop(target, rng=rng)
                if dropped_c > 0:
                    self._spawn_coin_burst(target.x, target.y, target.z, dropped_c, rng=rng)
                self.spawn_monster_item_drop(target, rng=rng)
                events.append(
                    CombatEvent(
                        kind="kill",
                        damage=actual,
                        damage_type="holy",
                        x=target.x,
                        y=target.y + 1.5,
                        z=target.z,
                        target_name=target.name,
                        message=f"{spell.name} struck down {target.name}!",
                        monster_species_id=target.species_id,
                        monster_level=target.level,
                        monster_xp_reward=target.xp_reward,
                    )
                )
                for reactor, rule in evaluate_monster_reactions(
                    trigger="killed",
                    subject=target,
                    monsters=monsters,
                    rules=self.reaction_rules,
                    biome_id=biome_id,
                    player_pos=(px, pz),
                ):
                    events.append(
                        CombatEvent(
                            kind="alert",
                            x=reactor.x,
                            y=reactor.y + 1.6,
                            z=reactor.z,
                            target_name=reactor.name,
                            message=rule.message or f"Nearby {reactor.name} reacts aggressively!",
                        )
                    )
            return events

        if getattr(spell, "support", "") in ("heal_party", "heal_chain", "blink", "leap", "invisibility", "detect"):
            self._cast_support_spell(
                spell, events, px=px, py=py, pz=pz, facing_deg=facing_deg, monsters=monsters, world=world,
                player_effects=player_effects, rng=rng,
            )
            return events

        if not self.weapon.consume_spell_charge():
            return events

        self.out_of_combat_timer = 0.0
        rem = self.weapon.current_charges
        max_c = self.weapon.max_charges
        depleted_note = " (Depleted)" if rem <= 0 else ""
        eff_type = str(getattr(spell, "effect_type", "damage") or "damage").lower()
        tgt_type = str(getattr(spell, "target_type", "enemy") or "enemy").lower()

        # 4b. Affliction spells (Dispel, Hex of Frailty, Silence, Lullaby, Dread, Charm, Venom Mist)
        if _status.is_status_spell(spell) and self._cast_affliction_spell(
            spell, target, px=px, py=py, pz=pz, monsters=monsters, player_effects=player_effects,
            rem=rem, max_c=max_c, depleted_note=depleted_note, events=events, rng=rng,
        ):
            return events

        # 5. Beneficial spells (healing, buff, ward, regen) on player, ally, or party (`all_allies`)
        if eff_type in ("healing", "buff", "regen"):
            if tgt_type == "all_allies":
                if player_effects is not None:
                    player_effects.apply_spell(spell, caster_name=self.weapon.name)
                allies_buffed = 0
                c_range = max(16.0, float(getattr(spell, "cast_range", 16.0) or 16.0))
                for am in monsters:
                    if not am.is_player_ally or not am.alive or am.removed:
                        continue
                    if math.hypot(am.x - px, am.z - pz) <= c_range:
                        apply_beneficial_spell_to_monster(spell, am, rng=rng)
                        allies_buffed += 1
                ally_note = f" on party (+{allies_buffed} allies)" if allies_buffed > 0 else ""
                msg = f"Cast {spell.name}{ally_note} [{rem}/{max_c} charges]{depleted_note}"
                ex, ey, ez = px, py + 1.25, pz
            elif target == "player":
                if eff_type == "healing":
                    heal_amt = spell.roll_healing(rng=rng) if hasattr(spell, "roll_healing") else max(1, int(getattr(spell, "healing_max", 6)))
                    before = self.hp
                    self.hp = min(self.max_hp, self.hp + heal_amt)
                    gained = self.hp - before
                    _threat.note_heal(_threat.PLAYER_ID, gained, _threat.PLAYER_ID, monsters or [])
                    if player_effects is not None:
                        player_effects.apply_spell(spell, caster_name=self.weapon.name)
                    msg = f"Cast {spell.name} (+{gained} HP) [{rem}/{max_c} charges]{depleted_note}"
                else:
                    if player_effects is not None:
                        player_effects.apply_spell(spell, caster_name=self.weapon.name)
                    msg = f"Cast {spell.name} [{rem}/{max_c} charges]{depleted_note}"
                ex, ey, ez = px, py + 1.25, pz
            else:
                _ev_kind, detail = apply_beneficial_spell_to_monster(spell, target, rng=rng)
                detail_s = f" ({detail})" if detail else ""
                msg = f"Cast {spell.name} on {target.name}{detail_s} [{rem}/{max_c} charges]{depleted_note}"
                ex, ey, ez = target.x, target.y + 1.25, target.z
            events.append(
                CombatEvent(
                    kind="cast",
                    damage=0,
                    damage_type=str(getattr(spell, "damage_type", "magic")),
                    x=ex,
                    y=ey,
                    z=ez,
                    target_name=spell.name if target == "player" else target.name,
                    message=msg,
                )
            )
            return events

        # 6. Summoning spells (Apprentice's/Adept's/Archmage's/Wizard's Summon & Totems)
        if eff_type == "summon" and hasattr(spell, "spawn_summon"):
            from assets.magic import enforce_totem_limit

            max_totems = int(getattr(spell, "max_active_totems", 0) or 0)
            replaced = (
                enforce_totem_limit(monsters, summoner_id="player", max_totems=max_totems)
                if max_totems > 0
                else []
            )
            if isinstance(target, GroundTarget):
                sx, sz = float(target.x), float(target.z)
            else:
                sx, sz = pick_companion_spawn_pos(
                    px,
                    pz,
                    facing_deg,
                    monsters,
                    world=world,
                    base_dist=2.4,
                )
            sy = world.sample_ground(sx, sz)[0] if world is not None else py
            summoned, is_hostile = spell.spawn_summon(sx, sz, sy, rng=rng)
            monsters.append(summoned)
            if not is_hostile:
                if max_totems > 0:
                    rep_note = " (earlier totem fades)" if replaced else ""
                    msg = f"Cast {spell.name}! {summoned.name} is planted{rep_note} [{rem}/{max_c} charges]{depleted_note}"
                else:
                    msg = f"Cast {spell.name}! {summoned.name} rises to fight by your side [{rem}/{max_c} charges]{depleted_note}"
            else:
                msg = f"Cast {spell.name} — BACKFIRED! {summoned.name} broke free and attacks you! [{rem}/{max_c} charges]{depleted_note}"
            events.append(
                CombatEvent(
                    kind="summon",
                    damage=0,
                    damage_type=str(getattr(spell, "damage_type", "arcane")),
                    x=sx,
                    y=py + 1.2,
                    z=sz,
                    target_name=summoned.name,
                    message=msg,
                )
            )
            return events

        base_dmg = spell.roll_damage(rng=rng) if hasattr(spell, "roll_damage") else int(getattr(spell, "max_damage", 2))
        dmg = max(1, base_dmg + self.player_stats.spell_damage_bonus)
        dmg_type = str(getattr(spell, "damage_type", "magic"))
        max_rng = float(getattr(spell, "cast_range", 14.0))

        # 7. Adept's Void: spawns a dark swirling void pool directly under the clicked target
        if spell.id == "adept_void":
            vx_t, vy_t, vz_t = target.x, target.y, target.z
            self._proj_seq += 1
            self.hazards.append(
                GroundHazard(
                    hazard_id=f"pvoid_{self._proj_seq}",
                    spell_id=spell.id,
                    owner_id="player",
                    owner_name=self.weapon.name,
                    x=vx_t,
                    y=vy_t,
                    z=vz_t,
                    radius=float(getattr(spell, "hazard_radius", 2.6) or 2.6),
                    damage=max(1, dmg),
                    damage_type="shadow",
                    tick_interval=float(getattr(spell, "hazard_tick_interval", 0.9) or 0.9),
                    max_age=float(getattr(spell, "hazard_duration", 7.0) or 7.0),
                    from_player=True,
                    color_rgb=tuple(getattr(spell, "color_rgb", (14, 10, 22))),
                    core_rgb=tuple(getattr(spell, "core_rgb", (106, 54, 178))),
                )
            )
            events.append(
                CombatEvent(
                    kind="cast",
                    damage=dmg,
                    damage_type="shadow",
                    x=vx_t,
                    y=vy_t + 0.5,
                    z=vz_t,
                    target_name=spell.name,
                    message=f"Cast {spell.name} [{rem}/{max_c} charges]{depleted_note}",
                )
            )
            return events

        # 7b. Flame Field / Umbral Field / Flame Wall: hazardous ground raised under the clicked target
        if str(getattr(spell, "aura_style", "")) in ("flame_field", "umbral_field", "flame_wall", "ward_wall"):
            self._proj_seq += 1
            hazard = spell.spawn_hazard(
                "player", self.weapon.name, (target.x, target.y, target.z), self._proj_seq, rng=rng, origin=(px, py, pz)
            )
            hazard.damage = dmg
            hazard.from_player = True
            self.hazards.append(hazard)
            events.append(
                CombatEvent(kind="cast", damage=dmg, damage_type=dmg_type, x=target.x, y=target.y + 0.5, z=target.z,
                            target_name=spell.name, message=f"Cast {spell.name} [{rem}/{max_c} charges]{depleted_note}")
            )
            return events

        # 8. Archmage's Nova: expanding radial cosmic shockwave hitting all nearby monsters
        if spell.id == "archmage_nova":
            nova_r = max(5.5, min(9.5, float(getattr(spell, "cast_range", 7.5))))
            events.append(
                CombatEvent(
                    kind="nova",
                    damage=dmg,
                    damage_type=dmg_type,
                    x=px,
                    y=py + 0.6,
                    z=pz,
                    target_name=spell.name,
                    message=f"Cast {spell.name} [{rem}/{max_c} charges]{depleted_note}",
                )
            )
            for m in monsters:
                if not m.alive or m.removed or m.is_player_ally:
                    continue
                if (math.hypot(m.x - px, m.z - pz) <= nova_r + float(m.collision_radius)
                        and has_line_of_sight(world, px, pz, m.x, m.z)):
                    if getattr(m, "is_locked", False):
                        m.take_damage(dmg, px, pz, knockback=0.0)
                        events.append(
                            CombatEvent(
                                kind="alert",
                                x=m.x,
                                y=m.y + 1.35,
                                z=m.z,
                                target_name=m.name,
                                message=f"{m.name} is warded and cannot be broken open by magic!",
                            )
                        )
                        continue
                    if not self._is_physical_damage(dmg_type) and self._try_reflect_magic(
                        m,
                        caster_id="player",
                        damage=dmg,
                        damage_type=dmg_type,
                        spell_label=spell.name,
                        px=px,
                        py=py,
                        pz=pz,
                        monsters=monsters,
                        events=events,
                    ):
                        continue
                    actual, killed = m.take_damage(
                        self._elemental_scale(m, dmg, dmg_type, px, pz, events, rng), px, pz, knockback=3.2
                    )
                    _threat.note_damage(m, _threat.PLAYER_ID, actual)
                    if killed:
                        is_chest = m.species_id == "loot_chest"
                        if not is_chest:
                            self.total_defeated += 1
                            dropped_c = roll_monster_currency_drop(m, rng=rng)
                            if dropped_c > 0:
                                self._spawn_coin_burst(m.x, m.y, m.z, dropped_c, rng=rng)
                            self.spawn_monster_item_drop(m, rng=rng)
                        else:
                            self.spawn_tomb_chest_items(m.x, m.y, m.z, rng=rng)
                        events.append(
                            CombatEvent(
                                kind="kill",
                                damage=actual,
                                damage_type=dmg_type,
                                x=m.x,
                                y=m.y + 1.5,
                                z=m.z,
                                target_name=m.name,
                                message=f"Defeated {m.name} with {spell.name} (-{actual} dmg)!",
                                monster_species_id=m.species_id,
                                monster_level=m.level,
                                monster_xp_reward=0 if m.is_player_ally else m.xp_reward,
                            )
                        )
                    else:
                        events.append(
                            CombatEvent(
                                kind="hit",
                                damage=actual,
                                damage_type=dmg_type,
                                x=m.x,
                                y=m.y + 1.5,
                                z=m.z,
                                target_name=m.name,
                                message=f"{spell.name} blasted {m.name} for {actual} dmg ({m.hp}/{m.max_hp} HP)",
                            )
                        )
            return events

        # 9. Adept's Bolt: sky-strike lightning plunging directly onto the clicked target
        if spell.id == "adept_bolt":
            tx_b, ty_b, tz_b = target.x, target.y, target.z
            self._proj_seq += 1
            self.projectiles.append(
                MagicProjectile(
                    projectile_id=f"pbolt_{self._proj_seq}",
                    spell_id=spell.id,
                    owner_id="player",
                    owner_name=self.weapon.name,
                    x=tx_b,
                    y=ty_b + 5.2,
                    z=tz_b,
                    vx=0.0,
                    vy=-22.0,
                    vz=0.0,
                    damage=dmg,
                    damage_type=dmg_type,
                    radius=0.85,
                    max_age=0.65,
                    from_player=True,
                )
            )
            events.append(
                CombatEvent(
                    kind="cast",
                    damage=dmg,
                    damage_type=dmg_type,
                    x=tx_b,
                    y=ty_b + 1.5,
                    z=tz_b,
                    target_name=spell.name,
                    message=f"Cast {spell.name} [{rem}/{max_c} charges]{depleted_note}",
                )
            )
            return events

        # 10. Channeled tether (Archmage's Chain Lightning): roots the caster and shocks the target once a second
        if spell.school == "channeled":
            self._proj_seq += 1
            beam = spell.spawn_beam("player", self.weapon.name, (px, py + 1.38, pz), (target.x, target.y + 1.05, target.z), self._proj_seq)
            beam.from_player = True
            beam.target_id = target.id
            beam.min_damage = max(1, beam.min_damage + self.player_stats.spell_damage_bonus)
            beam.max_damage = max(beam.min_damage, beam.max_damage + self.player_stats.spell_damage_bonus)
            self.beams.append(beam)
            events.append(
                CombatEvent(
                    kind="cast",
                    damage=0,
                    damage_type=dmg_type,
                    x=px,
                    y=py + 1.38,
                    z=pz,
                    target_name=spell.name,
                    message=f"Channeling {spell.name} on {target.name} [{rem}/{max_c} charges]{depleted_note}",
                )
            )
            return events

        # 11. Standard projectile spells aimed directly at the clicked target
        yaw_rad = math.radians(facing_deg)
        ox = px + math.sin(yaw_rad) * 0.65
        oy = py + 1.28
        oz = pz + math.cos(yaw_rad) * 0.65
        ddx = target.x - ox
        ddy = (target.y + 1.05) - oy
        ddz = target.z - oz
        dlen = max(1e-4, math.sqrt(ddx * ddx + ddy * ddy + ddz * ddz))
        dir_x, dir_y, dir_z = ddx / dlen, ddy / dlen, ddz / dlen

        spd = max(9.5, float(getattr(spell, "projectile_speed", 11.0) or 11.0))
        self._proj_seq += 1
        bolt = (
            MagicProjectile(
                projectile_id=f"pbolt_{self._proj_seq}",
                spell_id=spell.id,
                owner_id="player",
                owner_name=self.weapon.name,
                x=ox,
                y=oy,
                z=oz,
                vx=dir_x * spd,
                vy=dir_y * spd,
                vz=dir_z * spd,
                damage=dmg,
                damage_type=dmg_type,
                radius=0.36,
                max_age=max(1.4, min(3.2, max_rng / max(1.0, spd) + 0.35)),
                from_player=True,
            )
        )
        if hasattr(spell, "arm"):
            spell.arm(bolt)
        self.projectiles.append(bolt)
        events.append(
            CombatEvent(
                kind="cast",
                damage=dmg,
                damage_type=dmg_type,
                x=ox,
                y=oy,
                z=oz,
                target_name=spell.name,
                message=f"Cast {spell.name} [{rem}/{max_c} charges]{depleted_note}",
            )
        )
        return events

    def _resolve_chain_jumps(
        self,
        bm: ChanneledBeam,
        start_x: float,
        start_z: float,
        start_id: str,
        candidates: list[tuple[str, float, float, float, object]],
        *,
        world=None,
        check_ward: bool = False,
    ) -> list[tuple[str, float, float, float, object]]:
        """Greedily pick up to `max_chain_targets - 1` nearest valid jump targets within `chain_range`."""
        max_jumps = max(0, int(getattr(bm, "max_chain_targets", 3)) - 1)
        jump_range = float(getattr(bm, "chain_range", 6.5))
        if max_jumps <= 0 or jump_range <= 0.0 or not candidates:
            return []
        visited = {start_id}
        cur_x, cur_z = start_x, start_z
        chosen: list[tuple[str, float, float, float, object]] = []
        for _ in range(max_jumps):
            best = None
            best_dist = jump_range + 1e-6
            for cand in candidates:
                cid, cx, cy, cz, _obj = cand
                if cid in visited:
                    continue
                d = math.hypot(cx - cur_x, cz - cur_z)
                if d > best_dist:
                    continue
                if check_ward and self._warded(cur_x, cur_z, cx, cz):
                    continue
                if bm.breaks_on_los and not has_line_of_sight(world, cur_x, cur_z, cx, cz):
                    continue
                best = cand
                best_dist = d
            if best is None:
                break
            chosen.append(best)
            visited.add(best[0])
            cur_x, cur_z = best[1], best[3]
        return chosen

    def _tick_player_beam(
        self,
        bm: ChanneledBeam,
        dt: float,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        events: list[CombatEvent],
        *,
        world=None,
        player_effects=None,
        biome_id: str | None = None,
    ) -> None:
        """Advance the player's channeled tether, ending it on KO, Stop, lost target, range or cover."""
        target = next((m for m in monsters if m.id == bm.target_id), None)
        bm.age += dt
        if (
            self.is_ko
            or bm.age >= bm.max_age
            or (player_effects is not None and getattr(player_effects, "is_stopped", False))
            or target is None
            or not target.alive
            or target.removed
            or target.is_player_ally
            or not target.is_spell_targetable
            or math.hypot(target.x - px, target.z - pz) > bm.max_range
        ):
            bm.alive = False
            bm.chain_points = []
            bm.chain_target_ids = []
            return
        spell_name = _SPELL_CATALOG[bm.spell_id].name
        if bm.breaks_on_los and not has_line_of_sight(world, px, pz, target.x, target.z):
            bm.alive = False
            bm.chain_points = []
            bm.chain_target_ids = []
            events.append(
                CombatEvent(kind="alert", x=px, y=py + 1.4, z=pz, target_name=spell_name,
                            message=f"Your {spell_name} was disrupted by cover!")
            )
            return
        bm.ox, bm.oy, bm.oz = px, py + 1.38, pz
        bm.tx, bm.ty, bm.tz = target.x, target.y + 1.05, target.z
        jump_candidates = [
            (m.id, m.x, m.y + 1.05, m.z, m)
            for m in monsters
            if m.id != target.id
            and m.alive
            and not m.removed
            and not m.is_player_ally
            and m.is_spell_targetable
            and m.species_id != "loot_chest"
            and not getattr(m, "is_locked", False)
        ]
        jumps = self._resolve_chain_jumps(bm, target.x, target.z, target.id, jump_candidates, world=world)
        chain_targets: list[Monster] = [target, *(c[4] for c in jumps)]
        bm.chain_points = [(c[1], c[2], c[3]) for c in jumps]
        bm.chain_target_ids = [m.id for m in chain_targets]
        bm.tick_timer = max(0.0, bm.tick_timer - dt)
        if bm.tick_timer > 0.0:
            return
        bm.tick_timer = bm.tick_interval
        self.out_of_combat_timer = 0.0
        if getattr(target, "is_locked", False):
            bm.alive = False
            events.append(
                CombatEvent(kind="alert", x=target.x, y=target.y + 1.35, z=target.z, target_name=target.name,
                            message=f"{target.name} resists your spell and cannot be broken!")
            )
            return
        primary_killed = False
        for t in chain_targets:
            if not t.alive or t.removed:
                continue
            dmg = random.randint(bm.min_damage, bm.max_damage)
            if self._try_reflect_magic(
                t, caster_id="player", damage=dmg, damage_type=bm.damage_type, spell_label=spell_name,
                px=px, py=py, pz=pz, monsters=monsters, events=events, player_effects=player_effects,
            ):
                continue
            actual, killed = t.take_damage(
                self._elemental_scale(t, dmg, bm.damage_type, px, pz, events), px, pz, knockback=0.0
            )
            _threat.note_damage(t, _threat.PLAYER_ID, actual)
            if killed:
                if t is target:
                    primary_killed = True
                if t.species_id == "loot_chest":
                    self.spawn_tomb_chest_items(t.x, t.y, t.z)
                else:
                    self.total_defeated += 1
                    dropped_c = roll_monster_currency_drop(t)
                    if dropped_c > 0:
                        self._spawn_coin_burst(t.x, t.y, t.z, dropped_c)
                    self.spawn_monster_item_drop(t)
                events.append(
                    CombatEvent(
                        kind="kill", damage=actual, damage_type=bm.damage_type,
                        x=t.x, y=t.y + 1.5, z=t.z, target_name=t.name,
                        message=f"Defeated {t.name} with {spell_name} (-{actual} dmg)!",
                        monster_species_id=t.species_id, monster_level=t.level,
                        monster_xp_reward=t.xp_reward,
                    )
                )
            else:
                events.append(
                    CombatEvent(
                        kind="hit", damage=actual, damage_type=bm.damage_type,
                        x=t.x, y=t.y + 1.5, z=t.z, target_name=t.name,
                        message=f"{spell_name} electrocuted {t.name} for {actual} dmg ({t.hp}/{t.max_hp} HP)",
                    )
                )
            for reactor, rule in evaluate_monster_reactions(
                trigger="killed" if killed else "attacked",
                subject=t,
                monsters=monsters,
                rules=self.reaction_rules,
                biome_id=biome_id,
                player_pos=(px, pz),
            ):
                events.append(
                    CombatEvent(kind="alert", x=reactor.x, y=reactor.y + 1.6, z=reactor.z, target_name=reactor.name,
                                message=rule.message or f"Nearby {reactor.name} reacts aggressively!")
                )
        if primary_killed:
            bm.alive = False

    def learned_spell_problem(self, entry) -> str:
        """Why the spellbook `entry` cannot be cast right now, or "" if it can."""
        from core.spellbook import magic_required

        spell = _SPELL_CATALOG[entry.spell_id]
        need = magic_required(entry.spell_id)
        if self.player_stats.magic < need:
            return f"{spell.name} needs {need} Magic (you have {self.player_stats.magic})."
        if entry.charges <= 0:
            return f"{spell.name} is spent — it refills slowly, or rest at an inn."
        return ""

    def cast_learned_spell(
        self,
        entry,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        monsters: list[Monster],
        target=None,
        **staff_kwargs,
    ) -> list[CombatEvent]:
        """Cast a spellbook `entry` (see `core.spellbook`) with no staff, through the staff-cast rules.

        The entry stands in as the bound spell for this one call; the equipped weapon, its sheath state
        and its swing animation are left exactly as they were.
        """
        spell = _SPELL_CATALOG.get(entry.spell_id)
        if spell is None:
            return []
        problem = self.learned_spell_problem(entry)
        if problem:
            return [CombatEvent(kind="alert", x=px, y=py + 1.25, z=pz, target_name=spell.name, message=problem)]

        held, drawn, swing = self.weapon, self.weapon_drawn, self.swing_timer
        self.weapon = InventoryStaffWeapon("spellbook", "your Spellbook", source_item=entry)
        try:
            return self.try_cast_staff_spell(px, py, pz, facing_deg, monsters, target=target, **staff_kwargs)
        finally:
            self.weapon, self.weapon_drawn, self.swing_timer = held, drawn, swing

    def _try_morph_claw_attack(
        self,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        monsters: list[Monster],
        *,
        rng: random.Random | None = None,
        biome_id: str | None = None,
        player_effects=None,
        world=None,
    ) -> list[CombatEvent]:
        """Resolve a natural claw strike while shifted into Werebear or Cheetah form (no weapons)."""
        morph_eff = player_effects.active_morph_effect()
        sp = _SPELL_CATALOG.get(morph_eff.spell_id) if morph_eff is not None else None
        claw_name = str(getattr(sp, "morph_claw_name", "Claws") or "Claws")
        d_min, d_max = getattr(sp, "morph_claw_damage", (4, 7))
        claw_cd = float(getattr(sp, "morph_claw_cooldown", 0.55))
        claw_swing = float(getattr(sp, "morph_claw_swing_duration", 0.24))
        claw_range = float(getattr(sp, "morph_claw_range", 2.5))
        claw_half_arc = float(getattr(sp, "morph_claw_arc_deg", 85.0)) * 0.5
        claw_kb = float(getattr(sp, "morph_claw_knockback", 1.2))
        is_finesse = bool(getattr(sp, "morph_claw_is_finesse", False))
        threat_mult = float(getattr(player_effects, "morph_threat_multiplier", 1.0))

        self.room_entry_grace_timer = 0.0
        self.player_acted = True
        self.morph_swing_duration = claw_swing
        self.morph_swing_side = -self.morph_swing_side
        self.swing_timer = claw_swing
        self.cooldown_timer = round(claw_cd * self.player_stats.attack_cooldown_multiplier, 3)

        events: list[CombatEvent] = []
        alerted_messages: set[str] = set()
        r = rng or random
        stat_bonus = (
            self.player_stats.finesse_damage_bonus
            if is_finesse
            else self.player_stats.melee_damage_bonus
        )
        eff_bonus = int(player_effects.total_damage_bonus()) if hasattr(player_effects, "total_damage_bonus") else 0

        for m in monsters:
            if not m.alive or m.is_player_ally:
                continue
            if abs(m.y - py) > 1.5:
                continue
            dx = m.x - px
            dz = m.z - pz
            dist = math.hypot(dx, dz)
            if dist > claw_range + float(getattr(m, "collision_radius", 0.4)):
                continue
            if dist > 1e-4:
                ang = ((math.degrees(math.atan2(dx, dz)) - facing_deg + 180.0) % 360.0) - 180.0
                if abs(ang) > claw_half_arc:
                    continue
            if not has_line_of_sight(world, px, pz, m.x, m.z, ignore_grates=False):
                continue

            self.out_of_combat_timer = 0.0
            phase_chance = float(getattr(m, "physical_phase_chance", 0.0))
            if phase_chance > 0.0 and r.random() < phase_chance:
                m.engaged = True
                events.append(
                    CombatEvent(
                        kind="miss",
                        damage=0,
                        damage_type="slashing",
                        x=m.x,
                        y=m.y + 1.5,
                        z=m.z,
                        target_name=m.name,
                        message=f"{m.name} phased right through your {claw_name}!",
                    )
                )
                continue
            miss_chance = float(getattr(m, "incorporeal_miss_chance", 0.0))
            if miss_chance > 0.0 and r.random() < miss_chance:
                m.engaged = True
                events.append(
                    CombatEvent(
                        kind="miss",
                        damage=0,
                        damage_type="slashing",
                        x=m.x,
                        y=m.y + 1.5,
                        z=m.z,
                        target_name=m.name,
                        message=f"Your {claw_name} passed right through {m.name}!",
                    )
                )
                continue
            if getattr(m, "is_locked", False):
                m.take_damage(1, px, pz, knockback=0.0)
                events.append(
                    CombatEvent(
                        kind="alert",
                        damage=0,
                        damage_type="slashing",
                        x=m.x,
                        y=m.y + 1.35,
                        z=m.z,
                        target_name=m.name,
                        message=f"{m.name} is reinforced and cannot be broken! Press [F] to inspect the lock.",
                    )
                )
                continue

            base_roll = r.randint(int(d_min), max(int(d_min), int(d_max)))
            dmg = max(1, base_roll + stat_bonus + eff_bonus)
            kb = claw_kb * self.player_stats.knockback_multiplier
            actual, killed = m.take_damage(m.soften_melee(dmg), px, pz, knockback=kb)
            _threat.note_damage(m, _threat.PLAYER_ID, max(1, int(round(actual * threat_mult))))
            if killed:
                is_chest = m.species_id == "loot_chest"
                chest_drops = []
                if not is_chest:
                    self.total_defeated += 1
                    dropped_c = roll_monster_currency_drop(m, rng=rng)
                    if dropped_c > 0:
                        self._spawn_coin_burst(m.x, m.y, m.z, dropped_c, rng=rng)
                    self.spawn_monster_item_drop(m, rng=rng)
                else:
                    chest_drops = self.spawn_tomb_chest_items(m.x, m.y, m.z, rng=rng)
                if is_chest:
                    n_cd = len(chest_drops)
                    drop_note = f" ({n_cd} item{'s' if n_cd != 1 else ''} dropped!)" if n_cd > 0 else " (No equipment inside.)"
                    msg_k = f"Shattered {m.name}! Treasure bursts onto the floor!{drop_note}"
                else:
                    msg_k = f"Defeated {m.name} with {claw_name} (-{actual} dmg)!"
                events.append(
                    CombatEvent(
                        kind="kill",
                        damage=actual,
                        damage_type="slashing",
                        x=m.x,
                        y=m.y + 1.5,
                        z=m.z,
                        target_name=m.name,
                        message=msg_k,
                        monster_species_id=m.species_id,
                        monster_level=m.level,
                        monster_xp_reward=0 if m.is_player_ally else m.xp_reward,
                    )
                )
            else:
                events.append(
                    CombatEvent(
                        kind="hit",
                        damage=actual,
                        damage_type="slashing",
                        x=m.x,
                        y=m.y + 1.5,
                        z=m.z,
                        target_name=m.name,
                        message=f"Clawed {m.name} for {actual} damage ({m.hp}/{m.max_hp} HP)",
                    )
                )

            react_hits = evaluate_monster_reactions(
                trigger="attacked",
                subject=m,
                monsters=monsters,
                rules=self.reaction_rules,
                biome_id=biome_id,
                player_pos=(px, pz),
            )
            if killed:
                react_hits.extend(
                    evaluate_monster_reactions(
                        trigger="killed",
                        subject=m,
                        monsters=monsters,
                        rules=self.reaction_rules,
                        biome_id=biome_id,
                        player_pos=(px, pz),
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
        return events

    def try_attack(
        self,
        px: float,
        py: float,
        pz: float,
        facing_deg: float,
        monsters: list[Monster],
        rng: random.Random | None = None,
        biome_id: str | None = None,
        player_effects=None,
        tomb_dungeon=None,
        current_room_id: int | None = None,
        world=None,
        inventory=None,
        tavern_data=None,
    ) -> list[CombatEvent]:
        """Swing or fire the equipped weapon and resolve damage against contacted alive monsters."""
        self._sight_world = world
        if self.is_ko or self.cooldown_timer > 0.0 or self.is_channeling:
            return []
        if player_effects is not None and getattr(player_effects, "is_stopped", False):
            return []

        # Morphed forms (Werebear / Cheetah) always fight with natural claws — never weapons or ammo.
        if player_effects is not None and getattr(player_effects, "is_morphed", False):
            return self._try_morph_claw_attack(
                px, py, pz, facing_deg, monsters,
                rng=rng, biome_id=biome_id, player_effects=player_effects, world=world,
            )

        if not self.weapon_drawn:
            self.weapon_drawn = True

        events: list[CombatEvent] = []

        # Physical ranged weapon (Crossbow, Bow, Slingshot, etc.): requires 1+ matching ammo in
        # the player's inventory. When out of ammo, the weapon does nothing (never falls back to melee!).
        if isinstance(self.weapon, RangedWeapon):
            inv = inventory if inventory is not None else self.player_inventory
            ammo_t = (getattr(self.weapon, "ammo_type", "bolts") or "bolts").strip().lower()
            ammo_lbl = ammo_t.replace("_", " ").title()
            consumed_ammo = inv.consume_ammo(ammo_t, 1) if (inv is not None and hasattr(inv, "consume_ammo")) else None
            if consumed_ammo is None:
                events.append(
                    CombatEvent(
                        kind="alert",
                        x=px,
                        y=py + 1.25,
                        z=pz,
                        target_name=self.weapon.name,
                        message=f"Out of {ammo_lbl}! {self.weapon.name} requires {ammo_lbl} in your inventory to fire.",
                    )
                )
                return events

            self.room_entry_grace_timer = 0.0
            self.player_acted = True
            self.swing_timer = self.weapon.swing_duration
            self.cooldown_timer = round(self.weapon.cooldown * self.player_stats.attack_cooldown_multiplier, 3)

            r = rng or random
            ammo_bonus = 0
            ammo_undead_bonus = 0
            ammo_armor_pierce = 0
            ammo_status = ""
            ammo_status_chance = 0.0
            dmg_type = self.weapon.damage_type
            try:
                from assets.items import get_item

                cat_ammo = get_item(consumed_ammo.item_id)
                if cat_ammo is not None:
                    ammo_bonus = int(getattr(cat_ammo, "bonus_damage", 0) or 0)
                    ammo_undead_bonus = int(getattr(cat_ammo, "undead_bonus_damage", 0) or 0)
                    ammo_armor_pierce = int(getattr(cat_ammo, "armor_pierce", 0) or 0)
                    ammo_status = str(getattr(cat_ammo, "status_effect", "") or "").strip().lower()
                    ammo_status_chance = float(getattr(cat_ammo, "status_chance", 0.0) or 0.0)
                    a_dt = str(getattr(cat_ammo, "damage_type", "") or "").strip().lower()
                    if a_dt:
                        dmg_type = a_dt
            except Exception:
                note_swallowed()
            dmg = max(1, self.weapon.roll_damage(r) + ammo_bonus + ammo_armor_pierce + self.player_stats.ranged_damage_bonus)

            yaw_rad = math.radians(facing_deg)
            dir_x = math.sin(yaw_rad)
            dir_z = math.cos(yaw_rad)
            dir_y = 0.0
            ox = px + dir_x * 0.65
            oy = py + 1.22
            oz = pz + dir_z * 0.65

            max_rng = float(self.weapon.reach)
            best_m = None
            best_score = 1e9
            for m in monsters:
                if not m.alive or m.removed or m.is_player_ally:
                    continue
                mdx = m.x - px
                mdz = m.z - pz
                mdist = math.hypot(mdx, mdz)
                if mdist < 0.35 or mdist > max_rng:
                    continue
                if world is not None and not has_line_of_sight(world, px, pz, m.x, m.z):
                    continue
                dot = (mdx / mdist) * dir_x + (mdz / mdist) * dir_z
                if dot >= 0.84:
                    score = mdist * (1.25 - dot)
                    if score < best_score:
                        best_score = score
                        best_m = m

            if best_m is not None:
                tx, ty, tz = best_m.x, best_m.y + 1.0, best_m.z
                ddx, ddy, ddz = tx - ox, ty - oy, tz - oz
                dlen = max(1e-4, math.sqrt(ddx * ddx + ddy * ddy + ddz * ddz))
                dir_x, dir_y, dir_z = ddx / dlen, ddy / dlen, ddz / dlen

            spd = max(10.0, float(getattr(self.weapon, "projectile_speed", 17.0) or 17.0))
            self._proj_seq += 1
            proj = MagicProjectile(
                projectile_id=f"prng_{self._proj_seq}",
                spell_id=f"ranged_{ammo_t}",
                owner_id="player",
                owner_name=self.weapon.name,
                x=ox,
                y=oy,
                z=oz,
                vx=dir_x * spd,
                vy=dir_y * spd,
                vz=dir_z * spd,
                damage=dmg,
                damage_type=dmg_type,
                radius=0.30,
                max_age=max(1.0, min(3.0, max_rng / max(1.0, spd) + 0.25)),
                from_player=True,
                is_magical=False,
            )
            if not has_line_of_sight(world, px, pz, ox, oz):
                proj.x, proj.z = px, pz  # muzzle is past a wall: fire from the archer so the shot strikes it
            proj.ammo_undead_bonus = ammo_undead_bonus
            proj.ammo_status = ammo_status
            proj.ammo_status_chance = ammo_status_chance
            self.projectiles.append(proj)
            rem_ammo = inv.count_ammo(ammo_t) if inv is not None else 0
            events.append(
                CombatEvent(
                    kind="ranged_shot",
                    damage=dmg,
                    damage_type=dmg_type,
                    x=ox,
                    y=oy,
                    z=oz,
                    target_name=self.weapon.name,
                    message=f"Fired {self.weapon.name} [{rem_ammo} {consumed_ammo.name} left]",
                )
            )
            return events

        # Swinging ends any remaining room-entry grace immediately
        self.room_entry_grace_timer = 0.0
        self.player_acted = True

        self.swing_timer = self.weapon.swing_duration
        self.cooldown_timer = round(self.weapon.cooldown * self.player_stats.attack_cooldown_multiplier, 3)

        # NOTE: Both magic staves/wands (`InventoryStaffWeapon`) and maces (`InventoryMaceWeapon`)
        # always perform physical melee swings on normal attacks (`try_attack`).
        # Staff/wand/mace spell charges are cast explicitly via `try_cast_staff_spell(...)` when the
        # player holds Ctrl and clicks a valid target with the targeting reticle
        # (maces cast the same way).

        hit_any = False
        alerted_messages: set[str] = set()
        for m in monsters:
            if not m.alive or m.is_player_ally:
                continue
            if (abs(m.y - py) <= 1.5
                    and self.weapon.can_hit(px, pz, facing_deg, m.x, m.z, target_radius=m.collision_radius)
                    and has_line_of_sight(world, px, pz, m.x, m.z, ignore_grates=False)):
                hit_any = True
                self.out_of_combat_timer = 0.0
                # Phasing monsters (e.g. Echo Shade) have a high chance to phase through physical weapons
                phase_chance = float(getattr(m, "physical_phase_chance", 0.0))
                dmg_type = str(getattr(self.weapon, "damage_type", "")).lower().strip()
                is_physical = dmg_type in ("", "physical", "slashing", "piercing", "bludgeoning")
                r = rng or random
                if phase_chance > 0.0 and is_physical and r.random() < phase_chance:
                    m.engaged = True
                    events.append(
                        CombatEvent(
                            kind="miss",
                            damage=0,
                            damage_type=self.weapon.damage_type,
                            x=m.x,
                            y=m.y + 1.5,
                            z=m.z,
                            target_name=m.name,
                            message=f"{m.name} phased right through your {self.weapon.name}!",
                        )
                    )
                    continue
                # Incorporeal monsters (e.g. Ghost) have an increased miss chance vs non-bludgeoning weapons
                miss_chance = float(getattr(m, "incorporeal_miss_chance", 0.0))
                is_bludgeoning = dmg_type == "bludgeoning"
                if miss_chance > 0.0 and not is_bludgeoning and r.random() < miss_chance:
                    m.engaged = True
                    events.append(
                        CombatEvent(
                            kind="miss",
                            damage=0,
                            damage_type=self.weapon.damage_type,
                            x=m.x,
                            y=m.y + 1.5,
                            z=m.z,
                            target_name=m.name,
                            message=f"Your {self.weapon.name} passed right through {m.name}!",
                        )
                    )
                    continue
                if getattr(m, "is_locked", False):
                    m.take_damage(1, px, pz, knockback=0.0)
                    events.append(
                        CombatEvent(
                            kind="alert",
                            damage=0,
                            damage_type=self.weapon.damage_type,
                            x=m.x,
                            y=m.y + 1.35,
                            z=m.z,
                            target_name=m.name,
                            message=f"{m.name} is reinforced and cannot be broken! Press [F] to inspect the lock.",
                        )
                    )
                    continue
                stat_bonus = (
                    self.player_stats.finesse_damage_bonus
                    if getattr(self.weapon, "is_finesse", False)
                    else self.player_stats.melee_damage_bonus
                )
                dmg = max(1, self.weapon.roll_damage(rng=rng) + stat_bonus)
                # Rare elemental edge on the sword: each edge adds bonus damage scaled by the target's affinity
                roll_edges = getattr(self.weapon, "roll_elemental_edges", None)
                if roll_edges is not None and not getattr(m, "is_locked", False):
                    for edge_el, edge_dmg in roll_edges(rng=rng):
                        dmg += self._elemental_scale(m, edge_dmg, edge_el.value, px, pz, events, rng=rng)
                kb = self.weapon.knockback * self.player_stats.knockback_multiplier
                actual, killed = m.take_damage(m.soften_melee(dmg), px, pz, knockback=kb)
                _threat.note_damage(m, _threat.PLAYER_ID, actual)
                if killed:
                    is_chest = m.species_id == "loot_chest"
                    chest_drops = []
                    if not is_chest:
                        self.total_defeated += 1
                        dropped_c = roll_monster_currency_drop(m, rng=rng)
                        if dropped_c > 0:
                            self._spawn_coin_burst(m.x, m.y, m.z, dropped_c, rng=rng)
                        self.spawn_monster_item_drop(m, rng=rng)
                    else:
                        chest_drops = self.spawn_tomb_chest_items(m.x, m.y, m.z, rng=rng)
                    if is_chest:
                        n_cd = len(chest_drops)
                        drop_note = f" ({n_cd} item{'s' if n_cd != 1 else ''} dropped!)" if n_cd > 0 else " (No equipment inside.)"
                        msg_k = f"Shattered {m.name}! Treasure bursts onto the floor!{drop_note}"
                    else:
                        msg_k = f"Defeated {m.name} with {self.weapon.name} (-{actual} dmg)!"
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
                            monster_species_id=m.species_id,
                            monster_level=m.level,
                            monster_xp_reward=0 if m.is_player_ally else m.xp_reward,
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
                    player_pos=(px, pz),
                )
                if killed:
                    react_hits.extend(
                        evaluate_monster_reactions(
                            trigger="killed",
                            subject=m,
                            monsters=monsters,
                            rules=self.reaction_rules,
                            biome_id=biome_id,
                            player_pos=(px, pz),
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

    @staticmethod
    def _elemental_scale(monster, dmg: int, damage_type: str | None, from_x: float, from_z: float, events: list, rng=None) -> int:
        """Apply elemental weakness/resistance, Astral Tides, and Weather Front resonance to a spell hit."""
        from core.astral import active_astral
        from core.weather_fronts import active_weather_fronts

        scaled_in = dmg
        if dmg > 0 and damage_type:
            env_mult = 1.0
            ast = active_astral()
            if ast is not None:
                env_mult *= ast.element_damage_mult(damage_type)
            wf = active_weather_fronts()
            if wf is not None:
                kind, s = wf.dominant_front_at(from_x, from_z)
                if kind and s >= 0.15:
                    el = str(damage_type).strip().lower()
                    if kind == "storm" and el in ("water", "lightning"):
                        env_mult *= 1.0 + 0.11 * s
                    elif kind == "storm" and el == "fire":
                        env_mult *= 1.0 - 0.08 * s
                    elif kind == "heatwave" and el == "fire":
                        env_mult *= 1.0 + 0.11 * s
                    elif kind == "heatwave" and el == "water":
                        env_mult *= 1.0 - 0.08 * s
                    elif kind == "early_frost" and el == "water":
                        env_mult *= 1.0 + 0.09 * s
                    elif kind == "coastal_fog" and el in ("shadow", "lightning"):
                        env_mult *= 1.0 + 0.08 * s
            if abs(env_mult - 1.0) > 0.005:
                scaled_in = max(1, int(round(dmg * env_mult)))
        hit = apply_elemental_hit(monster, damage_type, scaled_in, from_x=from_x, from_z=from_z, rng=rng)
        if hit.note:
            events.append(
                CombatEvent(
                    kind="debuff",
                    damage_type=str(damage_type or "magic"),
                    x=monster.x,
                    y=monster.y + 1.8,
                    z=monster.z,
                    target_name=monster.name,
                    message=hit.note,
                )
            )
        return hit.damage

    def _scale_hit_on(self, victim, dmg: int, damage_type: str | None, from_x: float, from_z: float, events: list) -> int:
        """Elemental scaling for a hit on any monster: party allies use incoming affinity + Song resist, hostiles the full hook."""
        if victim.is_player_ally:
            return scale_incoming_elemental(victim, dmg, damage_type)
        return self._elemental_scale(victim, dmg, damage_type, from_x, from_z, events)

    def _clear(self, x0: float, z0: float, x1: float, z1: float) -> bool:
        """True when no solid wall stands between two points of the zone last simulated or cast into."""
        return has_line_of_sight(self._sight_world, x0, z0, x1, z1)

    @staticmethod
    def _seek_sight(m: Monster, dt: float, x: float, z: float, tx: float, tz: float, world) -> None:
        """Walk a fighter whose view is blocked toward its target, sliding round the obstacle, instead of
        letting it hold a standoff distance behind cover forever."""
        nav = nav_of(m)
        if nav.stepped and nav.is_detouring:
            return  # already being led round the obstacle
        dist = math.hypot(tx - x, tz - z)
        speed = float(m.move_speed or getattr(m, "RETREAT_SPEED", 0.0))  # planted snipers report 0
        if speed <= 0.0 or dist <= 1.2:
            return
        # A probe as wide as a bolt, and a short commitment once blocked, so a sniper does not dither at the edge
        # of its cover (stepping out to see, then straight back behind it).
        seeking = max(0.0, getattr(m, "_seek_sight_s", 0.0) - dt)
        if not has_line_of_sight(world, m.x, m.z, tx, tz, probe_radius=0.35):
            seeking = 1.0
        m._seek_sight_s = seeking
        if seeking <= 0.0:
            return
        step = speed * min(dt, 0.05)
        ux, uz = (tx - x) / dist, (tz - z) / dist
        radius = m.collision_radius
        if nav.stepped:
            nx, nz = world.resolve_collisions(x + ux * step, z + uz * step, player_radius=radius)
            if math.hypot(nx - x, nz - z) < step * 0.35:  # pressed head-on: sidestep along the obstacle
                nx, nz = world.resolve_collisions(x - uz * step, z + ux * step, player_radius=radius)
        else:  # its own AI is standing still, so nothing else is watching for a dead end
            m.x, m.z = x, z
            nx, nz = steer_step(m, world, x + ux * step, z + uz * step, dt, radius)
            face_detour(m)
        gy = world.sample_ground(nx, nz)[0]
        if abs(gy - m.y) > 0.72:
            return
        m.x, m.z = nx, nz
        m.y = gy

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
        """Damage the player after grace, resistances, armour, block and wards, logging the hit and any knock-out."""
        if dmg_in <= 0 or self.hurt_grace_timer > 0.0:
            return
        dt_l = (damage_type or "physical").lower().strip()
        if dt_l in ("", "physical", "slashing", "piercing", "bludgeoning"):
            armor_shave = self.player_stats.physical_armor_mitigation(dmg_in)
            if armor_shave > 0:
                dmg_in = max(1, dmg_in - armor_shave)
            if (
                self.shield_raised
                and self.player_stats.shield_block_reduction > 0
                and roll_block(self.player_stats.dexterity)
            ):
                dmg_in = max(1, dmg_in - self.player_stats.shield_block_reduction)
                is_bear_block = (
                    player_effects is not None
                    and getattr(player_effects, "morph_form", "") == "werebear"
                )
                block_msg = (
                    f"Werebear forearms blocked {attacker_name}'s blow!"
                    if is_bear_block
                    else f"Shield blocked {attacker_name}'s blow!"
                )
                events.append(
                    CombatEvent(
                        kind="buff",
                        damage=0,
                        damage_type=damage_type,
                        x=px,
                        y=py + 1.5,
                        z=pz,
                        target_name=attacker_name,
                        message=block_msg,
                    )
                )
            if self.player_stats.glancing_dodge_chance > 0.0 and random.random() < self.player_stats.glancing_dodge_chance:
                dmg_in = max(1, dmg_in - self.player_stats.glancing_dodge_reduction(dmg_in))
        elif (resist := self.player_stats.resist_against(dt_l)) > 0:
            dmg_in = max(1, dmg_in - resist)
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
            self.ko_style = pick_ko_style()
            self.ko_timer = 0.0
            self.ko_attacker_name = attacker_name
            self.ko_summary = f"Knocked out by {attacker_name} (-{dmg_in} HP)"
            self.projectiles.clear()
            self.hazards.clear()
            self.beams.clear()
            self._clear_active_traps()
            for om in monsters:
                om.engaged = False
                om.stop_timer = 0.0
                if hasattr(om, "channel_timer"):
                    om.channel_timer = 0.0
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

    @staticmethod
    def _is_physical_damage(damage_type: str | None, spell_id: str = "") -> bool:
        dt = str(damage_type or "magic").lower().strip()
        return dt in ("physical", "piercing", "slashing", "bludgeoning") or str(spell_id).startswith("ranged_")

    @classmethod
    def _is_physical_projectile(cls, bolt) -> bool:
        if not bool(getattr(bolt, "is_magical", True)):
            return True
        return cls._is_physical_damage(getattr(bolt, "damage_type", "magic"), getattr(bolt, "spell_id", ""))

    def _damage_party_ally(
        self,
        ally: Monster,
        damage: int,
        damage_type: str,
        source_name: str,
        src_x: float,
        src_z: float,
        events: list,
        verb: str = "blasted",
        src: Monster | str | None = None,
        hostiles: list[Monster] | None = None,
    ) -> None:
        """Apply area/tick damage (splash, nova, hazard, beam) from a hostile source to a party ally (merc/companion/summon).

        `src` is the attacking monster, or its id (bolts/hazards/beams only carry `owner_id`; resolved by a linear scan of
        `hostiles` on this rare damage event). It feeds `core.threat.note_hit_on` so a monster that is blasting an ally
        stays attached to it. Unknown/dead/player-owned sources are ignored.
        """
        if damage <= 0 or not ally.alive or ally.removed:
            return
        damage = scale_incoming_elemental(ally, damage, damage_type)  # species affinity + Bardic Song resist
        actual, _ = ally.take_damage(damage, src_x, src_z, knockback=0.6)
        if isinstance(src, str) and hostiles:
            src = next((h for h in hostiles if h.id == src), None)
        if src is not None and not isinstance(src, str) and getattr(src, "alive", False) and not getattr(src, "is_player_ally", False):
            _threat.note_hit_on(src, ally.id)
        if ally.last_hit_phased:
            events.append(
                CombatEvent(kind="miss", damage=0, damage_type=damage_type, x=ally.x, y=ally.y + 1.5, z=ally.z,
                            target_name=ally.name, message=f"{ally.name} phased through {source_name}!")
            )
            return
        events.append(
            CombatEvent(kind="hit", damage=actual, damage_type=damage_type, x=ally.x, y=ally.y + 1.5, z=ally.z,
                        target_name=ally.name,
                        message=f"{source_name} {verb} {ally.name} for -{actual} HP ({ally.hp}/{ally.max_hp})")
        )

    def _try_reflect_magic(
        self,
        victim: Monster,
        *,
        caster_id: str,
        damage: int,
        damage_type: str,
        spell_label: str,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        events: list[CombatEvent],
        player_effects=None,
    ) -> bool:
        """If `victim` reflects magic (e.g. Cobalt Demon), bounce `damage` back onto its caster and return True.

        The caster is the player (`caster_id == "player"`) or any monster looked up by id: a companion/summon when the
        reflector is a hostile demon, or an enemy when the reflector is a player-allied (summoned) demon. Physical
        damage is never reflected (callers filter it first). A caster that is gone or dead absorbs nothing: the
        spell simply fizzles against the reflective hide.
        """
        if not victim.reflects_magic or not victim.alive:
            return False
        dmg = max(1, int(damage))
        victim.hit_flash_timer = 0.24
        victim.engaged = True

        caster: Monster | None = None
        to_player = caster_id == "player"
        if not to_player:
            caster = next((c for c in monsters if c.id == caster_id and c is not victim), None)
        who = "you" if to_player else (caster.name if caster is not None else "its caster")
        events.append(
            CombatEvent(
                kind="buff",
                damage=0,
                damage_type=damage_type,
                x=victim.x,
                y=victim.y + 1.6,
                z=victim.z,
                target_name=victim.name,
                message=f"{victim.name} reflects {spell_label} back at {who}!",
            )
        )
        if to_player:
            if not self.is_ko:
                self._apply_player_damage(
                    dmg,
                    f"{victim.name}'s reflected {spell_label}",
                    px,
                    py,
                    pz,
                    monsters,
                    events,
                    verb="scorched",
                    damage_type=damage_type,
                    player_effects=player_effects,
                )
            return True
        if caster is None or not caster.alive or caster.removed:
            return True
        dmg = self._scale_hit_on(caster, dmg, damage_type, victim.x, victim.z, events)
        actual, killed = caster.take_damage(dmg, victim.x, victim.z, knockback=1.6)
        if killed:
            if getattr(caster, "is_player_ally", False):
                self._finalize_dead_ally(caster, events)
            elif victim.is_player_ally:
                self._handle_ally_kill(victim, caster, actual, damage_type, events, verb="reflected magic into")
        else:
            events.append(
                CombatEvent(
                    kind="hit",
                    damage=actual,
                    damage_type=damage_type,
                    x=caster.x,
                    y=caster.y + 1.5,
                    z=caster.z,
                    target_name=caster.name,
                    message=f"{caster.name} is struck by reflected {spell_label} for {actual} damage ({caster.hp}/{caster.max_hp} HP)",
                )
            )
        return True

    def _handle_ally_kill(
        self,
        ally: Monster,
        victim: Monster,
        actual_dmg: int,
        damage_type: str,
        events: list[CombatEvent],
        *,
        verb: str = "defeated",
        rng: random.Random | None = None,
    ) -> None:
        is_chest = victim.species_id == "loot_chest"
        if not is_chest:
            self.total_defeated += 1
            dropped_c = roll_monster_currency_drop(victim, rng=rng)
            if dropped_c > 0:
                self._spawn_coin_burst(victim.x, victim.y, victim.z, dropped_c, rng=rng)
            self.spawn_monster_item_drop(victim, rng=rng)
        else:
            self.spawn_tomb_chest_items(victim.x, victim.y, victim.z, rng=rng)
        events.append(
            CombatEvent(
                kind="kill",
                damage=actual_dmg,
                damage_type=damage_type,
                x=victim.x,
                y=victim.y + 1.5,
                z=victim.z,
                target_name=victim.name,
                message=f"{ally.name} {verb} {victim.name} (-{actual_dmg} dmg)!",
                monster_species_id=victim.species_id,
                monster_level=victim.level,
                monster_xp_reward=0 if victim.is_player_ally else victim.xp_reward,
            )
        )

    # How far the player may get ahead before a companion is brought back to their side.
    ALLY_REGROUP_DIST: float = 22.0
    ALLY_REGROUP_DIST_FIGHTING: float = 30.0  # a companion in a fight gets a little longer to finish it

    ALLY_CUT_OFF_SECONDS: float = 10.0  # how long a companion may look for a way round whatever parts it from the player

    def _is_cut_off(self, ally, dt: float, px: float, py: float, pz: float, world) -> bool:
        """True once an idle companion has wanted to catch up for a while with something solid in between all that time."""
        ally._cut_off_check = getattr(ally, "_cut_off_check", 0.0) + dt
        if ally._cut_off_check >= 0.5:
            waited, ally._cut_off_check = ally._cut_off_check, 0.0
            if clear_walk(resolver(world, ally.y), ally.x, ally.z, px, pz, step=0.3):
                ally._cut_off_s = 0.0
            elif ally._follow_catching_up:
                ally._cut_off_s = getattr(ally, "_cut_off_s", 0.0) + waited
        return getattr(ally, "_cut_off_s", 0.0) >= self.ALLY_CUT_OFF_SECONDS

    def _regroup_ally_if_left_behind(self, ally, dt, px, py, pz, world, living_allies, fighting: bool) -> bool:
        """Put a companion the player has outrun back in formation beside them; True when it was moved.

        Only worlds that define `is_isolated_location` (tomb ledges, closed grates) may keep the two apart: a
        height difference alone is just a hill, and must never leave a companion standing where it was.
        """
        if getattr(ally, "is_stationary_summon", False) or float(ally.move_speed) <= 0.0:
            return False
        limit = self.ALLY_REGROUP_DIST_FIGHTING if fighting else self.ALLY_REGROUP_DIST
        if math.hypot(px - ally.x, pz - ally.z) <= limit and (fighting or not self._is_cut_off(ally, dt, px, py, pz, world)):
            return False
        if hasattr(type(world), "is_isolated_location") and world.is_isolated_location(
            px, pz, py, ally.x, ally.z, ally.y
        ):
            return False
        slot_idx = next((i for i, cand in enumerate(living_allies or ()) if cand is ally), 0)
        others = [(a.x, a.z) for a in living_allies or () if a is not ally]
        nx, nz = place_beside(resolver(world, py), px, pz, formation_spots(px, pz, slot_idx), ally.collision_radius, others)
        ally._cut_off_s = 0.0
        ally.x, ally.y, ally.z = nx, float(py), nz  # the player's height picks the floor in multi-storey zones
        ally.vx = ally.vz = 0.0
        ally._follow_catching_up = False
        ally._follow_vx = 0.0
        ally._follow_vz = 0.0
        return True

    def _update_player_ally(
        self,
        ally: Monster,
        dt: float,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        world,
        events: list[CombatEvent],
        *,
        player_effects=None,
        biome_id: str | None = None,
        living_allies: list[Monster] | None = None,
    ) -> None:
        """Tick a player-friendly companion (hired mercenary or summoned monster).

        - Mercenary death: marks the merc fallen (gear and bag kept in `core.merc_roster`); Brother Aldric revives it.
        - Inverted support spells (e.g. summoned Undead Cleric heals/blesses/regens the player).
        - Spots nearby aggressive/engaged hostiles even outside the player leash (`spot_range`).
        - Runs Barbarian Whirlwind, offensive spells (with `from_player=True`), and melee strikes.
        - Follows the player within `follow_leash` when no enemies are spotted.
        """
        if not ally.alive:
            self._tick_dead_ally(ally, dt, events)
            return

        if ally.is_dissipating:
            if ally.tick_summon_dissipate(dt):
                ally.hp = 0
                ally.removed = True
            return

        if ally.is_mercenary and getattr(ally, "_stowed_ranged_item", None) is not None:
            resumed = ally.try_resume_ranged_weapon()
            if resumed is not None:
                events.append(
                    CombatEvent(
                        kind="alert",
                        x=ally.x,
                        y=ally.y + 1.5,
                        z=ally.z,
                        target_name=ally.name,
                        message=f"{ally.name} is resupplied \u2014 sheathes its melee weapon and draws {resumed}!",
                    )
                )

        # Temporary summon expiry (Tesseract-style shrink-out dissipation rather than instant pop)
        if ally.is_summoned and (ally.summon_lifetime or 0.0) > 0.0:
            ally.summon_lifetime -= dt
            if ally.summon_lifetime <= 0.0:
                ally.begin_summon_dissipate()
                for bm in self.beams:
                    if bm.owner_id == ally.id:
                        bm.alive = False
                events.append(
                    CombatEvent(
                        kind="alert",
                        x=ally.x,
                        y=ally.y + 1.2,
                        z=ally.z,
                        target_name=ally.name,
                        message=f"Summoned {ally.name} faded back to the ether.",
                    )
                )
                return

        # Core timers & knockback decay
        ally.tick_summon_materialize(dt)
        ally.hit_flash_timer = max(0.0, ally.hit_flash_timer - dt)
        ally.tick_restorative_effects(dt)
        if ally.is_stopped:
            ally.vx = 0.0
            ally.vz = 0.0
            return
        ally.attack_swing_timer = max(0.0, ally.attack_swing_timer - dt)
        ally.attack_cooldown_timer = max(0.0, ally.attack_cooldown_timer - dt)
        if hasattr(ally, "stealth_flash_timer") and ally.stealth_flash_timer > 0.0:
            ally.stealth_flash_timer = max(0.0, ally.stealth_flash_timer - dt)
        if hasattr(ally, "tick_arcane"):
            ally.tick_arcane(dt)
            self._flush_hedge_mage_speech(ally, events)

        if abs(ally.vx) > 0.02 or abs(ally.vz) > 0.02:
            nx = ally.x + ally.vx * dt
            nz = ally.z + ally.vz * dt
            nx, nz = world.resolve_collisions(nx, nz, player_radius=ally.collision_radius)
            ally.x, ally.z = nx, nz
            decay = max(0.0, 1.0 - 6.5 * dt)
            ally.vx *= decay
            ally.vz *= decay

        # Inverted support spells: cast healing / blessings / regen / wards on the PLAYER!
        if hasattr(ally, "heal_spell") and hasattr(ally, "_heal_cd") and not ally.is_silenced:
            if ally._heal_cd > 0.0:
                ally._heal_cd = max(0.0, ally._heal_cd - dt)
            sp = ally.heal_spell
            if ally._heal_cd <= 0.0 and self.hp < self.max_hp and math.hypot(px - ally.x, pz - ally.z) <= sp.cast_range:
                ally._heal_cd = float(getattr(sp, "cooldown", 6.0))
                ally.attack_swing_timer = 0.35
                if hasattr(ally, "cast_anim_timer"):
                    ally.cast_anim_timer = 0.45
                amt = sp.roll_healing() if hasattr(sp, "roll_healing") else max(2, int(getattr(sp, "healing_max", 8)))
                before = self.hp
                self.hp = min(self.max_hp, self.hp + amt)
                gained = self.hp - before
                _threat.note_heal(ally.id, gained, _threat.PLAYER_ID, monsters, ally)
                if player_effects is not None:
                    player_effects.apply_spell(sp, caster_name=ally.name)
                events.append(
                    CombatEvent(
                        kind="buff",
                        x=px,
                        y=py + 1.8,
                        z=pz,
                        target_name="player",
                        message=f"{ally.name} cast {sp.name} on you (+{gained} HP)!",
                    )
                )
        for sp_attr, cd_attr in (("bless_spell", "_bless_cd"), ("regen_spell", "_regen_cd")):
            if hasattr(ally, sp_attr) and hasattr(ally, cd_attr) and not ally.is_silenced:
                cd_val = float(getattr(ally, cd_attr))
                if cd_val > 0.0:
                    setattr(ally, cd_attr, max(0.0, cd_val - dt))
                sp = getattr(ally, sp_attr)
                if float(getattr(ally, cd_attr)) <= 0.0 and player_effects is not None and math.hypot(px - ally.x, pz - ally.z) <= sp.cast_range:
                    has_already = any(
                        getattr(ef, "spell_id", "") == sp.id
                        for ef in getattr(player_effects, "effects", [])
                    )
                    if not has_already:
                        setattr(ally, cd_attr, float(getattr(sp, "cooldown", 10.0)))
                        ally.attack_swing_timer = 0.35
                        if hasattr(ally, "cast_anim_timer"):
                            ally.cast_anim_timer = 0.45
                        player_effects.apply_spell(sp, caster_name=ally.name)
                        events.append(
                            CombatEvent(
                                kind="buff",
                                x=px,
                                y=py + 1.8,
                                z=pz,
                                target_name="player",
                                message=f"{ally.name} cast {sp.name} on you!",
                            )
                        )
        for slot_attr in ("ward_slot", "haste_slot"):
            slot = getattr(ally, slot_attr, None)
            if slot is None:
                continue
            slot.tick(dt)
            if not slot.can_cast or player_effects is None:
                continue
            sp = slot.attack
            if math.hypot(px - ally.x, pz - ally.z) > float(getattr(sp, "cast_range", 12.0)):
                continue
            if not player_effects.has(sp.id):
                slot.uses_remaining -= 1
                slot.cooldown_timer = float(sp.cooldown)
                ally.attack_swing_timer = 0.35
                player_effects.apply_spell(sp, caster_name=ally.name)
                events.append(
                    CombatEvent(
                        kind="buff",
                        x=px,
                        y=py + 1.8,
                        z=pz,
                        target_name="player",
                        message=f"{ally.name} cast {sp.name} on you!",
                    )
                )

        # Spot nearest hostile enemy (even outside player leash!)
        spot_range = max(float(getattr(ally, "spot_range", 14.0)), float(ally.attack_range) + 1.0)
        hostiles: list[Monster] = []
        best_enemy: Monster | None = None
        best_dist = 1e9
        for e in monsters:
            if not e.alive or e.removed or e.is_player_ally:
                continue
            if getattr(e, "never_engages", False) or getattr(e, "family", "") == "destructible":
                continue
            if not (e.temperament == "aggressive" or e.engaged):
                continue
            d_ally = math.hypot(e.x - ally.x, e.z - ally.z)
            d_player = math.hypot(e.x - px, e.z - pz)
            if d_ally <= spot_range or d_player <= spot_range:
                hostiles.append(e)
                if d_ally < best_dist:
                    best_dist = d_ally
                    best_enemy = e
        if hostiles:
            # Threat-style pick: danger/priority scored, staggered, sticky, RNG-flavoured (falls back to nearest on ties).
            best_enemy = _threat.choose_enemy(ally, hostiles, dt, _THREAT_RNG, px, pz) or best_enemy
            best_dist = math.hypot(best_enemy.x - ally.x, best_enemy.z - ally.z)
        else:
            ally._tid = None

        regrouped = self._regroup_ally_if_left_behind(ally, dt, px, py, pz, world, living_allies, best_enemy is not None)
        if regrouped:
            best_enemy = None
            ally._tid = None

        moved = False
        prev_ax, prev_az = ally.x, ally.z
        if hasattr(ally, "tick_stealth"):
            in_town_area = bool(biome_id in ("crownwatch", "tavern", "library", "temple", "auction_hall"))
            st_reason = ally.tick_stealth(dt, target_enemy=best_enemy, in_town=in_town_area)
            if getattr(ally, "stealth_active", False):
                _threat.forget(ally.id, hostiles)  # stealth wipes aggro (hostiles in spot range)
            if st_reason == "lay_low":
                events.append(
                    CombatEvent(
                        kind="merc_lay_low",
                        x=ally.x,
                        y=ally.y + 1.6,
                        z=ally.z,
                        target_name=ally.name,
                        message="",
                    )
                )
            elif st_reason is not None:
                events.append(
                    CombatEvent(
                        kind="buff",
                        x=ally.x,
                        y=ally.y + 1.6,
                        z=ally.z,
                        target_name=ally.name,
                        message=(
                            f"{ally.name} vanishes into shadow-stealth!"
                            if st_reason == "low_hp"
                            else f"{ally.name} slips into stealth to ambush {best_enemy.name}!"
                        ),
                    )
                )
        if best_enemy is not None:
            ally.engaged = True
            ally._follow_catching_up = False
            ally._follow_vx = 0.0
            ally._follow_vz = 0.0
            dx = best_enemy.x - ally.x
            dz = best_enemy.z - ally.z
            dist = max(1e-4, math.hypot(dx, dz))
            ally.facing_deg = math.degrees(math.atan2(dx, dz))

            # Barbarian Whirlwind AoE cleave
            if hasattr(ally, "try_whirlwind"):
                ww_hits = ally.try_whirlwind(
                    dt, [h for h in hostiles if has_line_of_sight(world, ally.x, ally.z, h.x, h.z)])
                if ww_hits:
                    for victim, ww_dmg in ww_hits:
                        actual, killed = victim.take_damage(victim.soften_melee(ww_dmg), ally.x, ally.z, knockback=2.5)
                        _threat.note_damage(victim, ally.id, actual, ally)
                        if killed:
                            self._handle_ally_kill(ally, victim, actual, "slashing", events, verb="whirlwind-cleaved")
                        else:
                            events.append(
                                CombatEvent(
                                    kind="hit",
                                    damage=actual,
                                    damage_type="slashing",
                                    x=victim.x,
                                    y=victim.y + 1.5,
                                    z=victim.z,
                                    target_name=victim.name,
                                    message=f"{ally.name}'s Whirlwind cleaved {victim.name} for {actual} dmg ({victim.hp}/{victim.max_hp} HP)",
                                )
                            )

            # Inverted Archmage's Stop casting by player allies (summoned Machine Elf or Stop-staff Mercenary)
            if not getattr(best_enemy, "is_stopped", False) and getattr(best_enemy, "is_spell_targetable", True):
                ally_stop_slot = getattr(ally, "stop_slot", None)
                if ally_stop_slot is not None:
                    ally_stop_slot.tick(dt)
                    sp_st = ally_stop_slot.attack
                    if ally_stop_slot.can_cast and dist <= float(getattr(sp_st, "cast_range", 13.5)):
                        ally_stop_slot.uses_remaining = max(0, ally_stop_slot.uses_remaining - 1)
                        ally_stop_slot.cooldown_timer = float(getattr(sp_st, "cooldown", 8.5))
                        ally.attack_swing_timer = 0.38
                        if hasattr(ally, "cast_anim_timer"):
                            ally.cast_anim_timer = 0.50
                        dur_st = float(getattr(sp_st, "buff_duration", 5.0))
                        best_enemy.apply_stop(dur_st)
                        _threat.note_cc(best_enemy, ally.id)
                        events.append(
                            CombatEvent(
                                kind="debuff",
                                x=best_enemy.x,
                                y=best_enemy.y + 1.6,
                                z=best_enemy.z,
                                target_name=best_enemy.name,
                                message=f"{ally.name} cast {sp_st.name} on {best_enemy.name} — STOPPED for {int(round(dur_st))}s!",
                            )
                        )
                elif ally.is_mercenary and hasattr(ally, "inventory"):
                    eq_w = ally.inventory.get_equipped("weapon")
                    if (
                        eq_w is not None
                        and getattr(eq_w, "spell_id", "") == "archmage_stop"
                        and getattr(eq_w, "charges", 0) > 0
                        and ally.attack_cooldown_timer <= 0.0
                    ):
                        from assets.magic import SPELL_CATALOG

                        sp_st = SPELL_CATALOG.get("archmage_stop")
                        if sp_st is not None and dist <= float(getattr(sp_st, "cast_range", 13.5)) and eq_w.consume_charge():
                            ally.attack_cooldown_timer = float(getattr(sp_st, "cooldown", 8.5))
                            ally.attack_swing_timer = 0.38
                            dur_st = float(getattr(sp_st, "buff_duration", 5.0))
                            best_enemy.apply_stop(dur_st)
                            _threat.note_cc(best_enemy, ally.id)
                            events.append(
                                CombatEvent(
                                    kind="debuff",
                                    x=best_enemy.x,
                                    y=best_enemy.y + 1.6,
                                    z=best_enemy.z,
                                    target_name=best_enemy.name,
                                    message=f"{ally.name} cast {sp_st.name} on {best_enemy.name} — STOPPED for {int(round(dur_st))}s!",
                                )
                            )

            # Offensive spellcasting (inverted: bolts hit monsters, never player!)
            if getattr(ally, "is_stationary_summon", False):
                los_ok = has_line_of_sight(world, ally.x, ally.z, best_enemy.x, best_enemy.z)
                if hasattr(ally, "try_cast_spell"):
                    projs = ally.try_cast_spell(dt, best_enemy.x, best_enemy.y, best_enemy.z, player_alive=los_ok)
                    for p in projs:
                        p.from_player = True
                        p.owner_name = ally.name
                        self.projectiles.append(p)
                for p in ally.pop_projectiles():
                    p.from_player = True
                    p.owner_name = ally.name
                    self.projectiles.append(p)
                ally.speed_ratio = 0.0
                return
            if hasattr(ally, "try_cast_spell"):
                projs = ally.try_cast_spell(dt, best_enemy.x, best_enemy.y, best_enemy.z, player_alive=True)
                for p in projs:
                    p.from_player = True
                    p.owner_name = ally.name
                    self.projectiles.append(p)
            if hasattr(ally, "try_ranged_attack"):
                r_projs = ally.try_ranged_attack(dt, best_enemy.x, best_enemy.y, best_enemy.z, player_alive=True)
                for p in r_projs:
                    p.from_player = True
                    p.owner_name = ally.name
                    self.projectiles.append(p)
            for p in ally.pop_projectiles():
                p.from_player = True
                p.owner_name = ally.name
                self.projectiles.append(p)

            reach = float(ally.attack_range) + float(best_enemy.collision_radius)
            base_spd = float(ally.move_speed) * float(ally.slow_factor)
            peers = living_allies if living_allies is not None else [ally]
            merc_ranged = (
                ally.get_equipped_ranged_weapon()
                if (ally.is_mercenary and hasattr(ally, "get_equipped_ranged_weapon"))
                else None
            )
            merc_staff = (
                ally.get_equipped_staff_caster()
                if (merc_ranged is None and ally.is_mercenary and hasattr(ally, "get_equipped_staff_caster"))
                else None
            )
            if getattr(ally, "arcane_standoff_active", False) and hasattr(ally, "choose_cast"):
                if self._hedge_mage_engage(
                    ally,
                    best_enemy,
                    hostiles,
                    dist,
                    dx,
                    dz,
                    px,
                    py,
                    pz,
                    monsters,
                    world,
                    events,
                    peers,
                    dt,
                    player_effects=player_effects,
                    biome_id=biome_id,
                ):
                    moved = True
            elif merc_ranged is not None or merc_staff is not None:
                ammo_t = merc_ranged.ammo_type if merc_ranged is not None else ""
                if merc_ranged is not None and not ally.inventory.has_ammo(ammo_t, 1):
                    # Out of ammo: sheathe the ranged weapon and draw a carried melee weapon if there is one.
                    melee_name = ally.swap_to_melee_weapon() if hasattr(ally, "swap_to_melee_weapon") else None
                    if melee_name is not None:
                        ally._out_of_ammo_warned = False
                        events.append(
                            CombatEvent(
                                kind="alert",
                                x=ally.x,
                                y=ally.y + 1.5,
                                z=ally.z,
                                target_name=ally.name,
                                message=f"{ally.name} is out of ammo — sheathes {merc_ranged.name} and draws {melee_name}!",
                            )
                        )
                    elif not getattr(ally, "_out_of_ammo_warned", False):
                        ally._out_of_ammo_warned = True
                        ammo_lbl = ammo_t.replace("_", " ").title()
                        events.append(
                            CombatEvent(
                                kind="alert",
                                x=ally.x,
                                y=ally.y + 1.5,
                                z=ally.z,
                                target_name=ally.name,
                                message=f"{ally.name} is out of {ammo_lbl} and cannot fire {merc_ranged.name}!",
                            )
                        )
                    follow_leash = float(getattr(ally, "follow_leash", 5.5))
                    dp = math.hypot(px - ally.x, pz - ally.z)
                    if melee_name is None and dp > follow_leash:
                        spd = base_spd * (ally.haste_speed_multiplier if ally.is_hasted else 1.0)
                        step = min(spd * dt, dp - follow_leash * 0.85)
                        nx = ally.x + ((px - ally.x) / max(1e-4, dp)) * step
                        nz = ally.z + ((pz - ally.z) / max(1e-4, dp)) * step
                        nx, nz = steer_step(ally, world, nx, nz, dt, ally.collision_radius)
                        face_detour(ally)
                        moved = math.hypot(nx - ally.x, nz - ally.z) > 0.002
                        ally.x, ally.z = nx, nz
                else:
                    ally._out_of_ammo_warned = False
                    los_ok = has_line_of_sight(world, ally.x, ally.z, best_enemy.x, best_enemy.z)
                    if dist > reach * 0.88 or not los_ok:
                        spd = base_spd * (ally.haste_speed_multiplier if ally.is_hasted else 1.0)
                        desired_stop = reach * 0.72 if los_ok else 1.5
                        step = min(spd * dt, max(0.0, dist - desired_stop))
                        if step > 0.0:
                            nx = ally.x + (dx / dist) * step
                            nz = ally.z + (dz / dist) * step
                            nx, nz = steer_step(ally, world, nx, nz, dt, ally.collision_radius)
                            face_detour(ally)
                            moved = math.hypot(nx - ally.x, nz - ally.z) > 0.002
                            ally.x, ally.z = nx, nz
                            dx = best_enemy.x - ally.x
                            dz = best_enemy.z - ally.z
                            dist = max(1e-4, math.hypot(dx, dz))
                            los_ok = has_line_of_sight(world, ally.x, ally.z, best_enemy.x, best_enemy.z)
                    if len(peers) > 1:
                        nudge_x, nudge_z = compute_combat_peer_nudge(
                            ally,
                            best_enemy.x,
                            best_enemy.z,
                            min(dist, reach * 0.85),
                            peers,
                            dt,
                        )
                        if abs(nudge_x) > 1e-5 or abs(nudge_z) > 1e-5:
                            nx, nz = world.resolve_collisions(
                                ally.x + nudge_x,
                                ally.z + nudge_z,
                                player_radius=ally.collision_radius,
                            )
                            if math.hypot(nx - ally.x, nz - ally.z) > 0.002:
                                moved = True
                            ally.x, ally.z = nx, nz
                            dx = best_enemy.x - ally.x
                            dz = best_enemy.z - ally.z
                            dist = max(1e-4, math.hypot(dx, dz))
                            los_ok = has_line_of_sight(world, ally.x, ally.z, best_enemy.x, best_enemy.z)
                    if merc_staff is not None:
                        if dist <= reach + 0.15 and los_ok and ally.attack_cooldown_timer <= 0.0:
                            self._merc_cast_staff_spell(ally, merc_staff, best_enemy, events)
                    elif dist <= reach + 0.15 and los_ok and ally.attack_cooldown_timer <= 0.0:
                        consumed = ally.inventory.consume_ammo(ammo_t, 1)
                        if consumed is not None:
                            ally.attack_cooldown_timer = ally.attack_cooldown
                            ally.attack_swing_timer = 0.26
                            ammo_bonus = 0
                            dmg_type = merc_ranged.damage_type
                            try:
                                from assets.items import get_item

                                cat_ammo = get_item(consumed.item_id)
                                if cat_ammo is not None:
                                    ammo_bonus = int(getattr(cat_ammo, "bonus_damage", 0) or 0)
                                    a_dt = str(getattr(cat_ammo, "damage_type", "") or "").strip().lower()
                                    if a_dt:
                                        dmg_type = a_dt
                            except Exception:
                                note_swallowed()
                            gear_st = getattr(ally, "_gear_stats", None)
                            dex_b = int(getattr(gear_st, "ranged_damage_bonus", 0)) if gear_st is not None else 0
                            dmg = max(
                                1,
                                merc_ranged.roll_damage()
                                + ammo_bonus
                                + dex_b
                                + int(ally.bless_damage_bonus)
                                + int(ally.enrage_damage_bonus)
                                + ally.song_damage_for("ranged"),
                            )
                            f_rad = math.radians(ally.facing_deg)
                            ox = ally.x + math.sin(f_rad) * 0.55
                            oy = ally.y + 1.15
                            oz = ally.z + math.cos(f_rad) * 0.55
                            tx, ty, tz = best_enemy.x, best_enemy.y + 1.0, best_enemy.z
                            ddx, ddy, ddz = tx - ox, ty - oy, tz - oz
                            dlen = max(1e-4, math.sqrt(ddx * ddx + ddy * ddy + ddz * ddz))
                            spd = max(10.0, float(getattr(merc_ranged, "projectile_speed", 17.0) or 17.0))
                            self._proj_seq += 1
                            self.projectiles.append(
                                MagicProjectile(
                                    projectile_id=f"mrng_{self._proj_seq}",
                                    spell_id=f"ranged_{ammo_t}",
                                    owner_id=ally.id,
                                    owner_name=ally.name,
                                    x=ox,
                                    y=oy,
                                    z=oz,
                                    vx=(ddx / dlen) * spd,
                                    vy=(ddy / dlen) * spd,
                                    vz=(ddz / dlen) * spd,
                                    damage=dmg,
                                    damage_type=dmg_type,
                                    radius=0.30,
                                    max_age=max(1.0, min(3.0, reach / max(1.0, spd) + 0.25)),
                                    from_player=True,
                                    is_magical=False,
                                )
                            )
                            rem_m = ally.inventory.count_ammo(ammo_t)
                            events.append(
                                CombatEvent(
                                    kind="ranged_shot",
                                    damage=dmg,
                                    damage_type=dmg_type,
                                    x=ox,
                                    y=oy,
                                    z=oz,
                                    target_name=best_enemy.name,
                                    message=f"{ally.name} fired {merc_ranged.name} at {best_enemy.name} [{rem_m} {consumed.name} left]",
                                )
                            )
            else:
                if getattr(ally, "has_depleted_ranged_staff", False):
                    # Staff charges spent: sheathe it and draw a carried melee weapon (melee behavior from next tick).
                    staff_name = ally.get_equipped_weapon().name
                    melee_name = ally.swap_to_melee_weapon()
                    if melee_name is not None:
                        events.append(
                            CombatEvent(
                                kind="alert",
                                x=ally.x,
                                y=ally.y + 1.5,
                                z=ally.z,
                                target_name=ally.name,
                                message=f"{ally.name}'s {staff_name} is spent — sheathes it and draws {melee_name}!",
                            )
                        )
                        reach = float(ally.attack_range) + float(best_enemy.collision_radius)
                if dist > reach * 0.88:
                    spd = base_spd * (ally.haste_speed_multiplier if ally.is_hasted else 1.0)
                    step = min(spd * dt, dist - reach * 0.72)
                    nx = ally.x + (dx / dist) * step
                    nz = ally.z + (dz / dist) * step
                    nx, nz = steer_step(ally, world, nx, nz, dt, ally.collision_radius)
                    face_detour(ally)
                    gy_c = (
                        world.sample_ground_3d(nx, nz, ally.y)[0]
                        if hasattr(type(world), "sample_ground_3d")
                        else world.sample_ground(nx, nz)[0]
                    )
                    if gy_c - ally.y > 0.72:
                        nx, nz = ally.x, ally.z
                    moved = math.hypot(nx - ally.x, nz - ally.z) > 0.002
                    ally.x, ally.z = nx, nz
                if len(peers) > 1:
                    nudge_x, nudge_z = compute_combat_peer_nudge(
                        ally,
                        best_enemy.x,
                        best_enemy.z,
                        reach * 0.90,
                        peers,
                        dt,
                    )
                    if abs(nudge_x) > 1e-5 or abs(nudge_z) > 1e-5:
                        nx, nz = world.resolve_collisions(
                            ally.x + nudge_x,
                            ally.z + nudge_z,
                            player_radius=ally.collision_radius,
                        )
                        gy_c = (
                            world.sample_ground_3d(nx, nz, ally.y)[0]
                            if hasattr(type(world), "sample_ground_3d")
                            else world.sample_ground(nx, nz)[0]
                        )
                        if gy_c - ally.y > 0.72:
                            nx, nz = ally.x, ally.z
                        if math.hypot(nx - ally.x, nz - ally.z) > 0.002:
                            moved = True
                        ally.x, ally.z = nx, nz
                        dist = max(1e-4, math.hypot(best_enemy.x - ally.x, best_enemy.z - ally.z))

                if (dist <= reach + 0.15 and ally.attack_cooldown_timer <= 0.0
                        and abs(best_enemy.y - ally.y) <= 1.5
                        and has_line_of_sight(world, ally.x, ally.z, best_enemy.x, best_enemy.z, ignore_grates=False)):
                    ally.attack_cooldown_timer = ally.attack_cooldown
                    ally.attack_swing_timer = 0.30
                    if hasattr(ally, "tick_arcane") and ally._rng.random() < 0.25:
                        ally._queue_speech("melee_fallback")
                        self._flush_hedge_mage_speech(ally, events)
                    dmg = max(1, int(ally.attack_damage) + ally.song_damage_for("melee"))
                    actual, killed = best_enemy.take_damage(best_enemy.soften_melee(dmg), ally.x, ally.z, knockback=1.8)
                    _threat.note_damage(best_enemy, ally.id, actual, ally)
                    if killed:
                        self._handle_ally_kill(ally, best_enemy, actual, "physical", events)
                    else:
                        events.append(
                            CombatEvent(
                                kind="hit",
                                damage=actual,
                                damage_type="physical",
                                x=best_enemy.x,
                                y=best_enemy.y + 1.5,
                                z=best_enemy.z,
                                target_name=best_enemy.name,
                                message=f"{ally.name} struck {best_enemy.name} for {actual} dmg ({best_enemy.hp}/{best_enemy.max_hp} HP)",
                            )
                        )
        else:
            # No enemies nearby — tick whirlwind timers & follow player with emergent peer spacing
            if getattr(ally, "is_stationary_summon", False):
                ally.engaged = False
                ally.speed_ratio = 0.0
                if hasattr(ally, "try_cast_spell"):
                    ally.try_cast_spell(dt, ally.x, ally.y, ally.z, player_alive=False)
                return
            if hasattr(ally, "try_whirlwind"):
                ally.try_whirlwind(dt, [])
            ally.engaged = False
            follow_leash = float(getattr(ally, "follow_leash", 5.5))
            peers = living_allies if living_allies is not None else [ally]
            if not regrouped:
                step_x, step_z, new_facing = compute_follower_follow_step(
                    ally,
                    px,
                    pz,
                    peers,
                    dt,
                    follow_leash=follow_leash,
                )
                if new_facing is not None:
                    ally.facing_deg = new_facing
                if abs(step_x) > 1e-5 or abs(step_z) > 1e-5:
                    if ally._follow_catching_up:
                        nx, nz = steer_step(ally, world, ally.x + step_x, ally.z + step_z, dt, ally.collision_radius)
                        face_detour(ally)
                    elif hasattr(type(world), "resolve_collisions_3d"):
                        nx, nz = world.resolve_collisions_3d(
                            ally.x + step_x,
                            ally.z + step_z,
                            ally.y,
                            player_radius=ally.collision_radius,
                        )
                    else:
                        nx, nz = world.resolve_collisions(
                            ally.x + step_x,
                            ally.z + step_z,
                            player_radius=ally.collision_radius,
                        )
                    # Guard against sudden vertical cliff step-up (multi-level interiors & Leap ledges)
                    if hasattr(type(world), "sample_ground_3d"):
                        gy_cand, _ = world.sample_ground_3d(nx, nz, ally.y)
                    else:
                        gy_cand, _ = world.sample_ground(nx, nz)
                    if gy_cand - ally.y > 0.72:
                        nx, nz = ally.x, ally.z
                    if not nav_of(ally).is_detouring and math.hypot(nx - ally.x, nz - ally.z) < math.hypot(step_x, step_z) * 0.25:
                        ally._follow_vx *= 0.35
                        ally._follow_vz *= 0.35
                    ally.x, ally.z = nx, nz

        if hasattr(type(world), "sample_ground_3d"):
            gy, in_w = world.sample_ground_3d(ally.x, ally.z, ally.y)
        else:
            gy, in_w = world.sample_ground(ally.x, ally.z)
        ally.y = ally.water_surface_y(world, ally.x, ally.z, gy, in_w) if hasattr(ally, "water_surface_y") else gy
        actual_spd = math.hypot(ally.x - prev_ax, ally.z - prev_az) / max(1e-3, dt)
        if moved or actual_spd > 0.16:
            ally_spd = max(0.5, float(ally.move_speed))
            target_sr = min(1.0, actual_spd / ally_spd)
            prev_sr = float(ally.speed_ratio)
            ally.speed_ratio = prev_sr + (target_sr - prev_sr) * (1.0 - math.exp(-10.0 * dt))
            ally.walk_phase = (ally.walk_phase + dt * (4.2 + actual_spd * 1.55)) % math.tau
        else:
            ally.speed_ratio = max(0.0, float(ally.speed_ratio) - dt * 6.5)
            wrapped_ph = ((ally.walk_phase + math.pi) % math.tau) - math.pi
            ally.walk_phase = wrapped_ph * math.exp(-6.5 * dt)

    # ------------------------------------------------------------------
    # Hedge-Mage mercenary (Fennick the Prodigy): standoff casting, miscasts & brilliance
    # ------------------------------------------------------------------
    @staticmethod
    def _flush_hedge_mage_speech(ally, events: list) -> None:
        """Turn the dialogue keys queued by the Hedge-Mage's casting quirks into `merc_speak` events."""
        for key in ally.pop_speech():
            events.append(
                CombatEvent(
                    kind="merc_speak",
                    x=ally.x,
                    y=ally.y + 1.9,
                    z=ally.z,
                    target_name=ally.name,
                    message=key,
                )
            )

    def _monster_status_casts(
        self, m: Monster, dt: float, tgt_x: float, tgt_y: float, tgt_z: float, tgt_alive: bool, target_ally,
        living_allies, player_effects, world, events: list[CombatEvent],
    ) -> None:
        """Hostile caster uses one of its affliction spells (Envenom, Venom Mist, Hex, Silence, Lullaby, Dread, Charm, Dispel)."""
        in_party = [a for a in (living_allies or ()) if a.alive and not a.removed]

        def charm_victim(sp):
            best, best_d = None, float(sp.cast_range)
            for a in in_party:
                if not getattr(a, "is_summoned", False) or _status.charm_block_reason(a):
                    continue
                d = math.hypot(a.x - m.x, a.z - m.z)
                if d <= best_d:
                    best, best_d = a, d
            return best

        def wanted(sp) -> bool:
            kind = _status.status_kind(sp)
            if kind == "charm":
                return charm_victim(sp) is not None
            if target_ally is not None:
                a = target_ally
                if kind == "dispel":
                    return any(float(getattr(a, t, 0.0) or 0.0) > 0.0 for t in _status.ENCHANTMENT_TIMERS)
                if kind in ("poison", "frailty", "silence", "sleep", "dread"):
                    return not _status.is_status_immune(a, kind) and float(getattr(a, f"{kind}_timer", 0.0) or 0.0) <= 0.0
                return True
            pe = player_effects
            if kind == "dispel":
                return _status.player_has_buffs(pe)
            if pe is None:
                return False
            if kind == "poison":
                return not pe.has("apprentice_envenom") and not pe.has("archmage_venom_mist")
            if kind == "silence":
                return not pe.is_silenced
            if kind == "sleep":
                return not pe.is_asleep and not pe.is_stopped
            return not pe.has(sp.id)

        for sp in m.try_cast_status(dt, tgt_x, tgt_z, tgt_alive, wanted=wanted):
            kind = _status.status_kind(sp)
            who = target_ally.name if target_ally is not None else "you"
            self._proj_seq += 1
            if sp.school == "projectile":
                f_rad = math.atan2(tgt_x - m.x, tgt_z - m.z)
                origin = (m.x + math.sin(f_rad) * 0.5, m.y + 0.85, m.z + math.cos(f_rad) * 0.5)
                self.projectiles.extend(sp.cast(m.id, m.name, origin, (tgt_x, tgt_y + 1.0, tgt_z), self._proj_seq, rng=m._rng))
                events.append(CombatEvent(kind="cast", damage_type=sp.damage_type, x=origin[0], y=origin[1], z=origin[2],
                                          target_name=m.name, message=f"{m.name} spat {sp.name} at {who}!"))
                continue
            if sp.school == "hazard":
                gy, _ = world.sample_ground(tgt_x, tgt_z)
                hz = sp.spawn_hazard(owner_id=m.id, owner_name=m.name, target=(tgt_x, gy, tgt_z), seq=self._proj_seq, rng=m._rng)
                if not self._add_enemy_hazard(m, hz, events):
                    continue
                events.append(CombatEvent(kind="hazard", damage_type=hz.damage_type, x=hz.x, y=hz.y + 0.1, z=hz.z,
                                          target_name=m.name, message=f"{m.name} exhaled {sp.name} over {who}!"))
                continue
            if self._warded(m.x, m.z, tgt_x, tgt_z):
                events.append(self._ward_event(tgt_x, tgt_y + 1.4, tgt_z, m.name))
                continue
            if kind == "charm":
                victim = charm_victim(sp)
                if victim is not None and _status.apply_status_to_monster(sp, victim, caster_id=m.id)[0]:
                    events.append(CombatEvent(kind="debuff", x=victim.x, y=victim.y + 1.8, z=victim.z, target_name=victim.name,
                                              message=f"{m.name} cast {sp.name} - {victim.name} turns on you for {int(sp.buff_duration)}s!"))
                continue
            if target_ally is not None:
                ok, detail = _status.apply_status_to_monster(sp, target_ally, caster_id=m.id, origin=(m.x, m.z), hostile=True)
                msg = f"{m.name} cast {sp.name} on {target_ally.name}" + (f" ({detail})" if kind == "dispel" else "")
                events.append(CombatEvent(kind="debuff", x=target_ally.x, y=target_ally.y + 1.7, z=target_ally.z,
                                          target_name=target_ally.name, message=msg + "!"))
                continue
            if kind == "dispel":
                gone = _status.dispel_player_buffs(player_effects)
                msg = f"{m.name} cast {sp.name} - your {', '.join(gone) if gone else 'enchantments'} unravel!"
            else:
                _status.apply_status_to_player(sp, player_effects, caster_name=m.name)
                msg = {
                    "frailty": f"{m.name} cast {sp.name} on you - your defences crack (+20% damage taken for {int(sp.buff_duration)}s)!",
                    "silence": f"{m.name} cast {sp.name} on you - SILENCED for {int(sp.buff_duration)}s!",
                    "sleep": f"{m.name} cast {sp.name} on you - you drift into sleep (a hit wakes you, harder)!",
                    "dread": f"{m.name} cast {sp.name} on you - DREAD grips you for {int(sp.buff_duration)}s!",
                }.get(kind, f"{m.name} cast {sp.name} on you!")
            events.append(CombatEvent(kind="debuff", x=tgt_x, y=tgt_y + 1.65, z=tgt_z, target_name="player", message=msg))

    def _hedge_mage_engage(
        self,
        ally,
        enemy: Monster,
        hostiles: list[Monster],
        dist: float,
        dx: float,
        dz: float,
        px: float,
        py: float,
        pz: float,
        monsters: list[Monster],
        world,
        events: list[CombatEvent],
        peers: list[Monster],
        dt: float,
        *,
        player_effects=None,
        biome_id: str | None = None,
    ) -> bool:
        """Hold a casting standoff against `enemy`, back away from melee-range foes, and cast when ready.

        Returns True when the mage moved this tick (drives the walk animation).
        """
        moved = False
        reach = float(ally.attack_range) + float(enemy.collision_radius)
        spd = max(0.5, float(ally.move_speed))
        los_ok = has_line_of_sight(world, ally.x, ally.z, enemy.x, enemy.z)
        if dist > reach * 0.9 or not los_ok:
            desired_stop = reach * 0.7 if los_ok else 1.5
            step = min(spd * dt, max(0.0, dist - desired_stop))
            if step > 0.0:
                nx = ally.x + (dx / dist) * step
                nz = ally.z + (dz / dist) * step
                nx, nz = steer_step(ally, world, nx, nz, dt, ally.collision_radius)
                face_detour(ally)
                moved = math.hypot(nx - ally.x, nz - ally.z) > 0.002
                ally.x, ally.z = nx, nz
        elif dist < 3.0:
            # Squishy caster: give ground to anything that has closed in.
            step = spd * dt * 0.9
            nx = ally.x - (dx / dist) * step
            nz = ally.z - (dz / dist) * step
            if hasattr(type(world), "resolve_collisions_3d"):
                nx, nz = world.resolve_collisions_3d(nx, nz, ally.y, player_radius=ally.collision_radius)
            else:
                nx, nz = world.resolve_collisions(nx, nz, player_radius=ally.collision_radius)
            moved = math.hypot(nx - ally.x, nz - ally.z) > 0.002
            ally.x, ally.z = nx, nz
        if len(peers) > 1:
            nudge_x, nudge_z = compute_combat_peer_nudge(ally, enemy.x, enemy.z, min(dist, reach * 0.85), peers, dt)
            if abs(nudge_x) > 1e-5 or abs(nudge_z) > 1e-5:
                if hasattr(type(world), "resolve_collisions_3d"):
                    nx, nz = world.resolve_collisions_3d(ally.x + nudge_x, ally.z + nudge_z, ally.y, player_radius=ally.collision_radius)
                else:
                    nx, nz = world.resolve_collisions(ally.x + nudge_x, ally.z + nudge_z, player_radius=ally.collision_radius)
                if math.hypot(nx - ally.x, nz - ally.z) > 0.002:
                    moved = True
                ally.x, ally.z = nx, nz
        dx = enemy.x - ally.x
        dz = enemy.z - ally.z
        dist = max(1e-4, math.hypot(dx, dz))
        los_ok = has_line_of_sight(world, ally.x, ally.z, enemy.x, enemy.z)

        if los_ok and ally.attack_cooldown_timer <= 0.0:
            effect_ids = (
                {str(getattr(e, "spell_id", "")) for e in player_effects.active_list()}
                if player_effects is not None and hasattr(player_effects, "active_list")
                else set()
            )
            plan = ally.choose_cast(
                enemy=enemy,
                hostiles=hostiles,
                dist=dist,
                player_hp_ratio=self.hp / max(1, self.max_hp),
                dist_player=math.hypot(px - ally.x, pz - ally.z),
                player_effect_ids=effect_ids,
                damp_air=biome_id in ("hollow", "fen", "coast", "smugglers_grotto"),
            )
            if plan is not None:
                self._hedge_mage_execute(
                    ally, plan, enemy, hostiles, monsters, world, events, px, py, pz, player_effects=player_effects
                )
        self._flush_hedge_mage_speech(ally, events)
        return moved

    def _hedge_mage_execute(
        self,
        ally,
        plan,
        enemy: Monster,
        hostiles: list[Monster],
        monsters: list[Monster],
        world,
        events: list[CombatEvent],
        px: float,
        py: float,
        pz: float,
        *,
        player_effects=None,
    ) -> None:
        """Resolve one `ArcaneCastPlan` of the Hedge-Mage: miscast flavor first, then the released spell's real effect."""
        if ally.is_silenced:
            return
        from assets.monsters.mercenary import hedge_mage_spell_kind

        def say(kind: str, msg: str, x: float, y: float, z: float, target: str = "") -> None:
            # Fennick's miscast/brilliance flavor is combat-log only: tagging the event lets `main.py` skip the on-screen toast.
            tag = HEDGE_MAGE_SPECIES_ID if kind in ("alert", "buff") else ""
            events.append(
                CombatEvent(kind=kind, x=x, y=y, z=z, target_name=target or ally.name, message=msg, monster_species_id=tag)
            )

        intended = ally.spell_slots[plan.intended_id].attack
        # Miscast / brilliance log lines are occasional flavor: throttled per mage (mechanics unaffected).
        flavor = plan.outcome != "clean" or plan.burn_extra > 0
        show_flavor = bool(flavor and ally.take_log_flavor())
        if plan.outcome == "forgot":
            if show_flavor:
                say("alert", f"{ally.name} squints at a crumpled parchment, hunting for the right incantation...", ally.x, ally.y + 1.6, ally.z)
            ally.commit_cast(plan)
            self._flush_hedge_mage_speech(ally, events)
            return
        if plan.outcome == "fizzle" or not plan.spell_id:
            if show_flavor:
                say("alert", f"{ally.name}'s {intended.name} fizzles into harmless sparks!", ally.x, ally.y + 1.6, ally.z)
            ally.commit_cast(plan)
            self._flush_hedge_mage_speech(ally, events)
            return

        slot = ally.spell_slots[plan.spell_id]
        atk = slot.attack
        kind = hedge_mage_spell_kind(plan.spell_id)
        left = max(0, slot.uses_remaining - 1 - max(0, plan.burn_extra))
        note = f" [{left}/{slot.max_uses} charges]" + (" (Depleted)" if left <= 0 else "")
        gear_st = getattr(ally, "_gear_stats", None)
        bonus = (
            (int(getattr(gear_st, "spell_damage_bonus", 0)) if gear_st is not None else 0)
            + int(ally.bless_damage_bonus)
            + int(ally.enrage_damage_bonus)
            + ally.song_damage_for("spell")
        )
        dmg_type = str(getattr(atk, "damage_type", "magic"))
        if not show_flavor:
            pass
        elif plan.outcome in ("wrong_rank", "wrong_element"):
            say(
                "alert",
                f"{ally.name} meant {intended.name} but unleashed {atk.name} instead!",
                ally.x,
                ally.y + 1.6,
                ally.z,
            )
        elif plan.outcome == "singe":
            say("alert", f"{ally.name}'s sleeve catches a stray spark from {atk.name}!", ally.x, ally.y + 1.6, ally.z)
        elif plan.outcome == "brilliant":
            say("buff", f"{ally.name} locks in: a flawless {atk.name}!", ally.x, ally.y + 1.9, ally.z)
        if show_flavor and plan.burn_extra > 0:
            say("alert", f"{ally.name} over-channels, burning extra {atk.name} charges!", ally.x, ally.y + 1.5, ally.z)

        if kind in ("bolt", "sky", "entropic"):
            self._merc_emit_bolt(ally, atk, enemy, events, note=note)
            if plan.outcome == "brilliant" and kind != "entropic":
                # A streak of brilliance hits harder than a regular cast of the same spell.
                for proj in reversed(self.projectiles):
                    if proj.owner_id == ally.id and proj.spell_id == atk.id:
                        proj.damage = max(proj.damage + 1, int(proj.damage * 1.5))
                        break
        elif kind == "void":
            self._proj_seq += 1
            dmg = max(1, atk.roll_damage() + bonus)
            self.hazards.append(
                GroundHazard(
                    hazard_id=f"mvoid_{self._proj_seq}",
                    spell_id=atk.id,
                    owner_id=ally.id,
                    owner_name=ally.name,
                    x=enemy.x,
                    y=enemy.y,
                    z=enemy.z,
                    radius=float(getattr(atk, "hazard_radius", 2.6) or 2.6),
                    damage=dmg,
                    damage_type="shadow",
                    tick_interval=float(getattr(atk, "hazard_tick_interval", 0.9) or 0.9),
                    max_age=float(getattr(atk, "hazard_duration", 7.0) or 7.0),
                    from_player=True,
                    color_rgb=tuple(getattr(atk, "color_rgb", (14, 10, 22))),
                    core_rgb=tuple(getattr(atk, "core_rgb", (106, 54, 178))),
                )
            )
            say("cast", f"{ally.name} cast {atk.name} under {enemy.name}{note}", enemy.x, enemy.y + 0.5, enemy.z, atk.name)
        elif kind == "nova":
            dmg = max(1, atk.roll_damage() + bonus)
            blast_r = 6.5
            say("nova", f"{ally.name} cast {atk.name}{note}", ally.x, ally.y + 0.6, ally.z, atk.name)
            for victim in hostiles:
                if not victim.alive or victim.removed:
                    continue
                if math.hypot(victim.x - ally.x, victim.z - ally.z) > blast_r + float(victim.collision_radius):
                    continue
                actual, killed = victim.take_damage(
                    self._elemental_scale(victim, dmg, dmg_type, ally.x, ally.z, events), ally.x, ally.z, knockback=3.2
                )
                if killed:
                    self._handle_ally_kill(ally, victim, actual, dmg_type, events, verb="blasted")
                else:
                    say(
                        "hit",
                        f"{atk.name} blasted {victim.name} for {actual} dmg ({victim.hp}/{victim.max_hp} HP)",
                        victim.x,
                        victim.y + 1.5,
                        victim.z,
                        victim.name,
                    )
        elif kind == "chain":
            targets = sorted(
                (h for h in hostiles if h.alive and not h.removed and math.hypot(h.x - ally.x, h.z - ally.z) <= float(atk.cast_range)),
                key=lambda h: math.hypot(h.x - ally.x, h.z - ally.z),
            )[:3] or [enemy]
            for tgt in targets:
                self._proj_seq += 1
                self.projectiles.append(
                    MagicProjectile(
                        projectile_id=f"mchain_{self._proj_seq}",
                        spell_id="adept_bolt",
                        owner_id=ally.id,
                        owner_name=ally.name,
                        x=tgt.x,
                        y=tgt.y + 5.2,
                        z=tgt.z,
                        vx=0.0,
                        vy=-22.0,
                        vz=0.0,
                        damage=max(1, atk.roll_damage() + 1 + bonus),
                        damage_type="lightning",
                        radius=0.85,
                        max_age=0.65,
                        from_player=True,
                    )
                )
            say("cast", f"{ally.name}'s {atk.name} arcs through {len(targets)} foe(s){note}", enemy.x, enemy.y + 1.5, enemy.z, atk.name)
        elif kind == "slow":
            from core.spell_targeting import apply_slow_to_monster

            if apply_slow_to_monster(atk, enemy):
                pct_sl = int(round((1.0 - float(getattr(atk, "speed_multiplier", 0.5))) * 100))
                say("debuff", f"{ally.name} cast {atk.name} on {enemy.name} — SLOWED {pct_sl}% for {int(round(float(atk.buff_duration)))}s!{note}", enemy.x, enemy.y + 1.6, enemy.z, enemy.name)
            else:
                say("alert", f"{enemy.name} shrugs off {atk.name}!", enemy.x, enemy.y + 1.6, enemy.z, enemy.name)
        elif kind == "stop":
            dur_st = float(getattr(atk, "buff_duration", 5.0))
            if getattr(enemy, "is_spell_targetable", True) and enemy.apply_stop(dur_st):
                say("debuff", f"{ally.name} cast {atk.name} on {enemy.name} — STOPPED for {int(round(dur_st))}s!{note}", enemy.x, enemy.y + 1.6, enemy.z, enemy.name)
            else:
                say("alert", f"{enemy.name} shrugs off {atk.name}!", enemy.x, enemy.y + 1.6, enemy.z, enemy.name)
        elif kind == "status":
            self._merc_status_cast(ally, atk, enemy, events, note=note)
        elif kind in ("heal", "regen", "bless", "ward", "haste", "enrage", "fervor"):
            self._hedge_mage_cast_support(ally, atk, kind, plan.target, monsters, px, py, pz, events, note, player_effects)
        elif kind == "summon":
            from assets.magic import enforce_totem_limit

            max_totems = int(getattr(atk, "max_active_totems", 0) or 0)
            if max_totems > 0:
                enforce_totem_limit(monsters, summoner_id=ally.id, max_totems=max_totems)
            sx, sz = pick_companion_spawn_pos(ally.x, ally.z, ally.facing_deg, monsters, world=world, base_dist=2.2)
            sy = world.sample_ground(sx, sz)[0] if world is not None else ally.y
            summoned, is_hostile = atk.spawn_summon(
                sx, sz, sy, rng=ally._rng, summoner_id=(ally.id if max_totems > 0 else "player")
            )
            self._pending_ally_spawns.append(summoned)
            if is_hostile:
                msg = f"{ally.name} cast {atk.name} — BACKFIRED! {summoned.name} broke free and attacks!{note}"
            else:
                ally.summoned_minions.append(summoned)
                msg = f"{ally.name} cast {atk.name}! {summoned.name} rises to fight by your side{note}"
            say("summon", msg, sx, ally.y + 1.2, sz, summoned.name)

        ally.commit_cast(plan)
        self._flush_hedge_mage_speech(ally, events)

    def _hedge_mage_cast_support(
        self,
        ally,
        atk,
        kind: str,
        target: str,
        monsters: list[Monster],
        px: float,
        py: float,
        pz: float,
        events: list[CombatEvent],
        note: str,
        player_effects,
    ) -> None:
        """Healing / blessing / regen / ward / haste / enrage / fervor from the Hedge-Mage on the player or himself."""
        on_player = target == "player" and player_effects is not None
        if kind == "heal":
            amt = atk.roll_healing() if hasattr(atk, "roll_healing") else 4
            if on_player:
                before = self.hp
                self.hp = min(self.max_hp, self.hp + amt)
                player_effects.apply_spell(atk, caster_name=ally.name)
                msg = f"{ally.name} cast {atk.name} on you (+{self.hp - before} HP)!{note}"
                tx, ty, tz = px, py + 1.8, pz
            else:
                gained = ally.apply_heal(amt, fx_duration=float(getattr(atk, "cast_fx_duration", 1.6)))
                msg = f"{ally.name} cast {atk.name} on himself (+{gained} HP)!{note}"
                tx, ty, tz = ally.x, ally.y + 1.8, ally.z
            events.append(CombatEvent(kind="buff", x=tx, y=ty, z=tz, target_name="player" if on_player else ally.name, message=msg))
            return
        dur = float(getattr(atk, "buff_duration", 0.0) or 0.0)
        from core.spell_targeting import is_valid_beneficial_target

        allies_near = [
            m
            for m in monsters
            if m is not ally and m.is_player_ally and m.alive and not m.removed
            and math.hypot(m.x - ally.x, m.z - ally.z) <= 8.0
            and is_valid_beneficial_target(atk, m, caster=ally)[0]
        ]
        if on_player and kind in ("regen", "bless", "ward", "haste"):
            player_effects.apply_spell(atk, caster_name=ally.name)
            who, tx, ty, tz = "you", px, py + 1.8, pz
        else:
            who, tx, ty, tz = "himself", ally.x, ally.y + 1.8, ally.z
            if kind == "regen":
                ally.apply_regen(duration=dur or 120.0, tick_hp=int(atk.regen_tick_hp) or 1, tick_interval=float(atk.regen_tick_interval) or 4.0)
            elif kind == "bless":
                ally.apply_bless(duration=dur or 600.0, damage_bonus=int(atk.damage_bonus) or 1, speed_multiplier=float(atk.speed_multiplier))
            elif kind == "ward":
                el = str(getattr(atk, "ward_element", "")).lower()
                if el == "fire":
                    ally.apply_fire_ward(dur or 300.0)
                elif el == "water":
                    ally.apply_water_ward(dur or 300.0)
                elif el in ("lightning", "nature", "holy"):
                    ally.apply_element_ward(el, atk.rank.tier, dur or 300.0)
                else:
                    ally.apply_shadow_ward(dur or 600.0)
            elif kind == "haste":
                ally.apply_haste(duration=dur or 8.0, speed_multiplier=float(atk.speed_multiplier))
                if atk.id == "archmage_haste":
                    for m in allies_near:
                        m.apply_haste(duration=dur or 8.0, speed_multiplier=float(atk.speed_multiplier))
            elif kind == "enrage":
                ally.apply_enrage(duration=dur or 7.0, damage_bonus=int(atk.damage_bonus) or 3, speed_multiplier=float(atk.speed_multiplier))
                for m in (allies_near if atk.id == "archmage_enrage" else allies_near[:1]):
                    m.apply_enrage(duration=dur or 7.0, damage_bonus=int(atk.damage_bonus) or 3, speed_multiplier=float(atk.speed_multiplier))
            elif kind == "fervor":
                ally.apply_fervor(duration=dur or 60.0)
                for m in allies_near:
                    m.apply_fervor(duration=dur or 60.0)
        events.append(
            CombatEvent(kind="buff", x=tx, y=ty, z=tz, target_name=ally.name, message=f"{ally.name} cast {atk.name} on {who}!{note}")
        )

    def _merc_status_cast(self, ally, spell, enemy, events: list, *, note: str = "") -> None:
        """A mercenary or Hedge-Mage casts an affliction spell (Hex, Silence, Lullaby, Dread, Charm, Dispel, Venom Mist) at `enemy`."""
        kind = _status.status_kind(spell)
        if kind == "poison" and spell.school == "hazard":
            self._proj_seq += 1
            self.hazards.append(
                GroundHazard(
                    hazard_id=f"mmist_{self._proj_seq}", spell_id=spell.id, owner_id=ally.id, owner_name=ally.name,
                    x=enemy.x, y=enemy.y, z=enemy.z, radius=float(spell.zone_radius), damage=max(1, spell.roll_damage()),
                    damage_type="nature", tick_interval=float(spell.tick_interval), max_age=float(spell.buff_duration),
                    from_player=True, color_rgb=tuple(spell.color_rgb), core_rgb=tuple(spell.core_rgb),
                )
            )
            events.append(CombatEvent(kind="cast", damage_type="nature", x=enemy.x, y=enemy.y + 0.5, z=enemy.z, target_name=spell.name,
                                      message=f"{ally.name} cast {spell.name} under {enemy.name}{note}"))
            return
        ok, detail = _status.apply_status_to_monster(spell, enemy, caster_id=ally.id, origin=(ally.x, ally.z))
        if ok:
            msg = f"{ally.name} cast {spell.name} on {enemy.name}" + (f" ({detail})" if kind == "dispel" else f" - {kind.upper()} for {int(round(float(spell.buff_duration)))}s") + f"!{note}"
        else:
            msg = f"{enemy.name} shrugs off {spell.name}!{note}"
        events.append(CombatEvent(kind="debuff", x=enemy.x, y=enemy.y + 1.6, z=enemy.z, target_name=enemy.name, message=msg))

    def _merc_cast_staff_spell(self, ally, staff, enemy, events: list) -> bool:
        """Mercenary fires one charge of its staff's ranged spell (Magic Bolt family or Adept's Bolt) at `enemy`."""
        from core.spell_targeting import is_valid_hostile_spell_target

        spell = staff.get_active_spell()
        if spell is None or ally.is_silenced:
            return False
        if not is_valid_hostile_spell_target(spell, enemy, caster=ally)[0]:
            return False
        if not staff.consume_spell_charge():
            return False
        rem, max_c = staff.current_charges, staff.max_charges
        depleted_note = " (Depleted)" if rem <= 0 else ""
        if _status.is_status_spell(spell) and spell.id != "apprentice_envenom":
            ally.attack_cooldown_timer = max(0.9, float(getattr(spell, "cooldown", 1.6)))
            ally.attack_swing_timer = 0.30
            if hasattr(ally, "cast_anim_timer"):
                ally.cast_anim_timer = 0.50
            self._merc_status_cast(ally, spell, enemy, events, note=f" [{rem}/{max_c} charges]{depleted_note}")
            return True
        if spell.id == "adept_slow":
            from core.spell_targeting import apply_slow_to_monster

            ally.attack_cooldown_timer = max(0.9, float(getattr(spell, "cooldown", 1.6)))
            ally.attack_swing_timer = 0.30
            if hasattr(ally, "cast_anim_timer"):
                ally.cast_anim_timer = 0.50
            if apply_slow_to_monster(spell, enemy):
                events.append(
                    CombatEvent(
                        kind="debuff",
                        x=enemy.x,
                        y=enemy.y + 1.6,
                        z=enemy.z,
                        target_name=enemy.name,
                        message=f"{ally.name} cast {spell.name} on {enemy.name} — SLOWED for {int(round(float(spell.buff_duration)))}s! [{rem}/{max_c} charges]{depleted_note}",
                    )
                )
            return True
        self._merc_emit_bolt(ally, spell, enemy, events, note=f" [{rem}/{max_c} charges]{depleted_note}")
        return True

    def _merc_emit_bolt(
        self,
        ally,
        spell,
        enemy,
        events: list,
        *,
        note: str = "",
        damage_override: int | None = None,
        verb: str = "cast",
    ) -> None:
        """Release one ranged bolt-type spell (Magic Bolt family, Adept's Bolt sky-strike, Entropic Decay orb) from `ally`."""
        gear_st = getattr(ally, "_gear_stats", None)
        spell_b = int(getattr(gear_st, "spell_damage_bonus", 0)) if gear_st is not None else 0
        base_dmg = spell.roll_damage() if hasattr(spell, "roll_damage") else int(getattr(spell, "max_damage", 2))
        dmg = max(
            1,
            base_dmg
            + spell_b
            + int(ally.bless_damage_bonus)
            + int(ally.enrage_damage_bonus)
            + ally.song_damage_for("spell"),
        )
        if damage_override is not None:
            dmg = max(1, int(damage_override))
        dmg_type = str(getattr(spell, "damage_type", "magic"))
        ally.attack_cooldown_timer = max(
            0.9, min(1.6, float(getattr(spell, "cooldown", 1.6))) * float(getattr(gear_st, "attack_cooldown_multiplier", 1.0))
        )
        ally.attack_swing_timer = 0.30
        if hasattr(ally, "cast_anim_timer"):
            ally.cast_anim_timer = 0.50
        self._proj_seq += 1
        if spell.id == "archmage_entropic_decay":
            # Slow pulsing void orb: severs half the target's current HP on impact.
            f_rad = math.radians(ally.facing_deg)
            ox = ally.x + math.sin(f_rad) * 0.55
            oy = ally.y + 1.28
            oz = ally.z + math.cos(f_rad) * 0.55
            ddx, ddy, ddz = enemy.x - ox, enemy.y + 1.05 - oy, enemy.z - oz
            dlen = max(1e-4, math.sqrt(ddx * ddx + ddy * ddy + ddz * ddz))
            spd = 4.4
            vx, vy, vz = ddx / dlen * spd, ddy / dlen * spd, ddz / dlen * spd
            radius = 0.42
            max_age = max(2.0, min(6.0, dlen / spd + 1.2))
            ex, ey, ez = ox, oy, oz
            dmg = max(1, int(enemy.hp) // 2)
        elif spell.id == "adept_bolt":
            ox, oy, oz = enemy.x, enemy.y + 5.2, enemy.z
            vx, vy, vz, radius, max_age = 0.0, -22.0, 0.0, 0.85, 0.65
            ex, ey, ez = enemy.x, enemy.y + 1.5, enemy.z
        else:
            f_rad = math.radians(ally.facing_deg)
            ox = ally.x + math.sin(f_rad) * 0.55
            oy = ally.y + 1.28
            oz = ally.z + math.cos(f_rad) * 0.55
            ddx, ddy, ddz = enemy.x - ox, enemy.y + 1.05 - oy, enemy.z - oz
            dlen = max(1e-4, math.sqrt(ddx * ddx + ddy * ddy + ddz * ddz))
            spd = max(9.5, float(getattr(spell, "projectile_speed", 11.0) or 11.0))
            vx, vy, vz = ddx / dlen * spd, ddy / dlen * spd, ddz / dlen * spd
            radius = 0.36
            max_age = max(1.4, min(3.2, float(getattr(spell, "cast_range", 12.5)) / max(1.0, spd) + 0.35))
            ex, ey, ez = ox, oy, oz
        merc_bolt = (
            MagicProjectile(
                projectile_id=f"mstaff_{self._proj_seq}",
                spell_id=spell.id,
                owner_id=ally.id,
                owner_name=ally.name,
                x=ox,
                y=oy,
                z=oz,
                vx=vx,
                vy=vy,
                vz=vz,
                damage=dmg,
                damage_type=dmg_type,
                radius=radius,
                max_age=max_age,
                from_player=True,
                dissipate_fx=(spell.id == "archmage_entropic_decay"),
            )
        )
        if hasattr(spell, "arm"):
            spell.arm(merc_bolt)
        self.projectiles.append(merc_bolt)
        events.append(
            CombatEvent(
                kind="cast",
                damage=dmg,
                damage_type=dmg_type,
                x=ex,
                y=ey,
                z=ez,
                target_name=enemy.name,
                message=f"{ally.name} {verb} {spell.name} at {enemy.name}{note}",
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
        resting_near_campfire: bool = False,
        allow_passive_regen: bool | None = None,
    ) -> list[CombatEvent]:
        """Tick weapon timers, monster AI, ranged MagicProjectiles, incoming damage, and passive regen."""
        self._sight_world = world
        if self.is_ko:
            return []
        dt = min(dt, 0.05)
        events: list[CombatEvent] = []
        hidden = False
        if player_effects is not None and hasattr(player_effects, "is_invisible"):
            if self.player_acted and player_effects.is_invisible:
                player_effects.break_invisibility()
            hidden = player_effects.is_invisible
        self.player_acted = False

        if self.swing_timer > 0.0:
            self.swing_timer = max(0.0, self.swing_timer - dt)
        if self.cooldown_timer > 0.0:
            self.cooldown_timer = max(0.0, self.cooldown_timer - dt)
        if self.spell_cd_timer > 0.0:
            self.spell_cd_timer = max(0.0, self.spell_cd_timer - dt)
        if self.hurt_grace_timer > 0.0:
            self.hurt_grace_timer = max(0.0, self.hurt_grace_timer - dt)

        if self._tick_traps(dt, monsters, player_effects, px, py, pz, world, events):
            return events
        if self._hold_for_room_grace(dt, monsters, events):
            return events

        engaged_rules = tuple(r for r in self.reaction_rules if r.trigger == "engaged_in_combat")
        engaged_reactors: list[Monster] = (
            [
                rm
                for rm in monsters
                if rm.alive
                and not rm.removed
                and not rm.is_player_ally
                and any(
                    r.matches_reactor(rm.species_id) and (r.reaction != "aggro" or not getattr(rm, "engaged", False))
                    for r in engaged_rules
                )
            ]
            if (engaged_rules and self.hp > 0)
            else []
        )
        alerted_messages: set[str] = set()
        any_engaged = False
        active_r2 = 56.0 * 56.0  # isometric-only camera
        newly_spawned_monsters: list[Monster] = []
        # Statuses expire before the two sides are listed: a charm ending mid-frame would otherwise leave its bearer
        # on both, free to cast at itself.
        for m in monsters:
            if m.alive and not m.removed:
                self._tick_monster_status(m, dt, events)
        living_allies = [
            am for am in monsters
            if am.is_player_ally and am.alive and not am.removed and not am.is_dissipating
        ]
        if len(living_allies) > 1:
            living_allies.sort(key=lambda am: 0 if getattr(am, "is_mercenary", False) else 1)
        # Persistent Bardic Song aura: active across the entire party while a living Bard has an instrument equipped.
        active_bard = next(
            (am for am in living_allies if getattr(am, "species_id", "") == "merc_bard" and hasattr(am, "sync_party_song")),
            None,
        )
        if active_bard is not None:
            started_song, stopped_song = active_bard.sync_party_song(player_effects, living_allies)
            if started_song:
                events.append(CombatEvent(
                    kind="buff", x=active_bard.x, y=active_bard.y + 1.8, z=active_bard.z,
                    target_name=active_bard.name,
                    message=f"{active_bard.name} strikes up {started_song}!",
                ))
            elif stopped_song:
                events.append(CombatEvent(
                    kind="buff", x=active_bard.x, y=active_bard.y + 1.8, z=active_bard.z,
                    target_name=active_bard.name,
                    message=f"{stopped_song} fades.",
                ))
        else:
            if player_effects is not None and player_effects.active_song() is not None:
                gone = player_effects.clear_songs()
                if gone:
                    events.append(CombatEvent(
                        kind="buff", x=px, y=py + 1.6, z=pz,
                        target_name="player",
                        message=f"{gone[0]} fades.",
                    ))
            for am in living_allies:
                if getattr(am, "active_song_id", ""):
                    am.clear_song_aura()
        hostile_monsters = [
            hm for hm in monsters
            if not hm.is_player_ally
        ]
        # Cheaply index enemy-summoned follower groups only when any hostile monster has `summoner_id` set
        enemy_followers_by_leader: dict[str, list[Monster]] = {}
        enemy_leaders_by_id: dict[str, Monster] = {}
        has_enemy_followers = any(
            hm.alive and not hm.removed and getattr(hm, "summoner_id", None)
            for hm in hostile_monsters
        )
        if has_enemy_followers:
            for hm in hostile_monsters:
                if hm.alive and not hm.removed and not hm.is_dissipating:
                    enemy_leaders_by_id[hm.id] = hm
            for hm in hostile_monsters:
                sid = getattr(hm, "summoner_id", None)
                if (
                    sid
                    and sid in enemy_leaders_by_id
                    and sid != hm.id
                    and hm.alive
                    and not hm.removed
                    and not hm.is_dissipating
                ):
                    enemy_followers_by_leader.setdefault(sid, []).append(hm)
        for m in list(monsters):
            any_engaged = self._update_monster(biome_id, dt, monsters, player_effects, px, py, pz, world, active_r2, alerted_messages, enemy_followers_by_leader, enemy_leaders_by_id, engaged_reactors, engaged_rules, events, hidden, hostile_monsters, living_allies, m, newly_spawned_monsters, any_engaged)

        if newly_spawned_monsters:
            monsters.extend(newly_spawned_monsters)
        if self._pending_ally_spawns:
            monsters.extend(self._pending_ally_spawns)
            self._pending_ally_spawns.clear()

        alive_bolts: list[MagicProjectile] = []
        for bolt in self.projectiles:
            self._step_projectile(biome_id, dt, monsters, player_effects, px, py, pz, world, alerted_messages, alive_bolts, events, hostile_monsters, living_allies, bolt)
        self.projectiles = alive_bolts

        # Update persistent ground hazards (enemy-owned hurts player; player-owned hurts monsters!)
        alive_hazards: list[GroundHazard] = []
        self._update_hazards(dt, monsters, player_effects, px, py, pz, alive_hazards, events, hostile_monsters, living_allies)
        self.hazards = alive_hazards

        # Update persistent channeled beams (a monster's hits the party only; the player's hits its one target)
        monster_by_id = {m.id: m for m in monsters}
        alive_beams: list[ChanneledBeam] = []
        self._update_beams(biome_id, dt, monsters, player_effects, px, py, pz, world, alive_beams, events, monster_by_id)
        self.beams = alive_beams

        self._update_loot(currency, dt, px, py, pz, world, events)

        self._update_torvald_scrounge(
            dt,
            monsters,
            [am for am in living_allies if am.is_mercenary and am.alive and not am.removed],
            any_engaged or any(getattr(am, "engaged", False) for am in living_allies),
            events,
        )

        passive_regen_ok = (
            (not getattr(world, "is_dungeon_world", False))
            if allow_passive_regen is None
            else bool(allow_passive_regen)
        )
        if passive_regen_ok and not any_engaged and self.hp < self.max_hp:
            regen_interval = self.CAMPFIRE_REGEN_INTERVAL_S if resting_near_campfire else self.DEFAULT_REGEN_INTERVAL_S
            regen_interval = max(0.8, regen_interval / max(0.5, self.player_stats.regen_speed_multiplier))
            self.out_of_combat_timer += dt
            if self.out_of_combat_timer >= regen_interval:
                self.out_of_combat_timer = 0.0
                self.hp = min(self.max_hp, self.hp + 1)
        elif not passive_regen_ok:
            self.out_of_combat_timer = 0.0

        # Mercenary overworld & explorer-campfire regeneration: matches the player's healing rate
        # on the overworld (and faster near explorer campfires), never passively inside tombs!
        has_campfire_check = hasattr(world, "is_near_campfire")
        for am in living_allies:
            if not am.is_mercenary or not am.alive or am.removed:
                continue
            merc_near_campfire = bool(
                passive_regen_ok and has_campfire_check and world.is_near_campfire(am.x, am.z, radius=4.0)
            )
            if passive_regen_ok and not any_engaged and not am.engaged and am.hp < am.max_hp:
                merc_stats = getattr(am, "_gear_stats", None)
                merc_regen_mult = float(getattr(merc_stats, "regen_speed_multiplier", 1.0)) if merc_stats is not None else 1.0
                if merc_near_campfire:
                    am.out_of_combat_regen_timer = 0.0
                    merc_interval = max(0.8, self.CAMPFIRE_REGEN_INTERVAL_S / max(0.5, merc_regen_mult))
                    am.campfire_regen_timer = float(getattr(am, "campfire_regen_timer", 0.0)) + dt
                    if am.campfire_regen_timer >= merc_interval:
                        am.campfire_regen_timer = 0.0
                        am.hp = min(am.max_hp, am.hp + 1)
                else:
                    am.campfire_regen_timer = 0.0
                    merc_interval = max(0.8, self.DEFAULT_REGEN_INTERVAL_S / max(0.5, merc_regen_mult))
                    am.out_of_combat_regen_timer = float(getattr(am, "out_of_combat_regen_timer", 0.0)) + dt
                    if am.out_of_combat_regen_timer >= merc_interval:
                        am.out_of_combat_regen_timer = 0.0
                        am.hp = min(am.max_hp, am.hp + 1)
            else:
                am.campfire_regen_timer = 0.0
                am.out_of_combat_regen_timer = 0.0

        return events

    def _tick_traps(self, dt, monsters, player_effects, px, py, pz, world, events) -> bool:
        """Run in-flight chest trap sequences. True ends the frame because the player went down."""
        # Tick any in-flight multi-step chest trap sequences (e.g. delayed Archmage's Nova after Stop!)
        if self.active_traps:
            remaining_traps: list[ActiveChestTrapSequence] = []
            for seq in self.active_traps:
                if seq.chest.removed or self.is_ko:
                    seq.chest.trap_active = False
                    continue
                seq.elapsed_s += dt
                for idx, step in enumerate(seq.trap.steps):
                    if idx not in seq.fired_indices and seq.elapsed_s >= step.delay_s:
                        seq.fired_indices.add(idx)
                        self._execute_trap_spell_step(
                            seq.chest,
                            step,
                            px=px,
                            py=py,
                            pz=pz,
                            monsters=monsters,
                            world=world,
                            events=events,
                            player_effects=player_effects,
                        )
                if len(seq.fired_indices) < len(seq.trap.steps) and not self.is_ko:
                    remaining_traps.append(seq)
                else:
                    seq.chest.trap_active = False
            self.active_traps = remaining_traps
            if self.is_ko:
                return True
        return False

    def _hold_for_room_grace(self, dt, monsters, events) -> bool:
        """While the room-entry grace lasts only summon animations run. True ends the frame."""
        if self.room_entry_grace_timer > 0.0:
            for m in monsters:
                if not m.removed and m.summon_materialize_timer > 0.0:
                    m.tick_summon_materialize(dt)
                if not m.removed and m.is_dissipating:
                    if m.tick_summon_dissipate(dt):
                        m.hp = 0
                        m.removed = True
            self.room_entry_grace_timer = max(0.0, self.room_entry_grace_timer - dt)
            return True
        return False

    def _update_monster(self, biome_id, dt, monsters, player_effects, px, py, pz, world, active_r2, alerted_messages, enemy_followers_by_leader, enemy_leaders_by_id, engaged_reactors, engaged_rules, events, hidden, hostile_monsters, living_allies, m, newly_spawned_monsters, any_engaged):
        """One creature's frame: timers, ally or enemy AI, its spells and its blow."""
        if m.removed:
            return any_engaged
        m.tick_shield_guard(dt)
        if not m.is_player_ally:
            if not getattr(m, "_gcd_bound", False):
                m._gcd_bound = True
                m.cast_gcd = 0.0
                for _v in vars(m).values():
                    if isinstance(_v, SpellSlot):
                        _v.gcd_owner = m
            elif m.cast_gcd > 0.0:
                m.cast_gcd = max(0.0, m.cast_gcd - dt)
        if m.summon_materialize_timer > 0.0 and not m.is_player_ally:
            m.tick_summon_materialize(dt)
        if (m.is_dreading or m.is_turned) and not m.is_stopped and not m.is_dissipating:
            m.tick_restorative_effects(dt)
            m.step_terror(dt, world)
            return any_engaged
        if m.is_player_ally:
            self._update_player_ally(
                m,
                dt,
                px,
                py,
                pz,
                monsters,
                world,
                events,
                player_effects=player_effects,
                biome_id=biome_id,
                living_allies=living_allies,
            )
            return any_engaged
        if m.is_dissipating:
            if m.tick_summon_dissipate(dt):
                m.hp = 0
                m.removed = True
            return any_engaged
        if m.alive and m.is_summoned and m.summon_lifetime is not None and m.summon_lifetime > 0.0:
            m.summon_lifetime -= dt
            if m.summon_lifetime <= 0.0:
                m.begin_summon_dissipate()
                for bm in self.beams:
                    if bm.owner_id == m.id:
                        bm.alive = False
                return any_engaged
        if m.alive and m.is_stopped:
            if m.engaged:
                any_engaged = True
            m.hit_flash_timer = max(0.0, m.hit_flash_timer - dt)
            m.tick_restorative_effects(dt)
            m.vx = 0.0
            m.vz = 0.0
            if hasattr(m, "channel_timer"):
                m.channel_timer = 0.0
            for bm in self.beams:
                if bm.owner_id == m.id:
                    bm.alive = False
            return any_engaged
        if m.brawl_timer > 0.0:  # busy with a rival or answering the bell; the street-fight module moves it
            m.brawl_timer = max(0.0, m.brawl_timer - dt)
            if m.alive and not m.engaged:
                m.tick_restorative_effects(dt)
                return any_engaged
        if m.alive and m.engaged:
            any_engaged = True
            if engaged_reactors and self.hp > 0:
                for reactor, rule in evaluate_monster_reactions(
                    trigger="engaged_in_combat",
                    subject=m,
                    monsters=engaged_reactors,
                    rules=engaged_rules,
                    biome_id=biome_id,
                    player_pos=(px, pz),
                ):
                    alert_msg = rule.message or f"Nearby {reactor.name} joins the fray!"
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
        elif m.alive:
            # Skip off-screen movement/terrain AI beyond 68u (respawn timers on dead monsters still tick!)
            dx_p = m.x - px
            dz_p = m.z - pz
            if (dx_p * dx_p + dz_p * dz_p) > active_r2:
                return any_engaged
        if m.alive and m.evaluate_combat_flee(px, pz, monsters=hostile_monsters, player_alive=(self.hp > 0)):
            _threat.clear(m)
            mercy = bool(getattr(m, "kneels_for_mercy", False))
            events.append(
                CombatEvent(
                    kind="flee",
                    x=m.x,
                    y=m.y + 1.6,
                    z=m.z,
                    target_name=m.name,
                    message=(
                        f"{m.name} kneels and begs for mercy."
                        if mercy
                        else f"{m.name} flees from combat."
                    ),
                    is_mercy=mercy,
                )
            )
        target_ally: Monster | None = None
        tx_ai, tz_ai = px, pz
        if m.alive and living_allies and not m.never_engages and (m.engaged or m.temperament == "aggressive"):
            # Threat-driven pick (staggered, sticky, RNG-flavoured); empty table == nearest party member.
            m._channeling = any(bm.owner_id == m.id and bm.alive for bm in self.beams) if self.beams else False
            target_ally = _threat.choose_party_target(m, living_allies, px, pz, self.hp > 0, dt, _THREAT_RNG)
            if target_ally is not None:
                tx_ai, tz_ai = target_ally.x, target_ally.z
        # Party-wide targeting: ranged attacks, spells, hazards, beams and novas aim at whichever party member
        # (player, merc, companion or summon) the monster picked, not always the player.
        if target_ally is not None and target_ally.alive:
            tgt_x, tgt_y, tgt_z = target_ally.x, target_ally.y, target_ally.z
            tgt_alive = True
            tgt_label_ai = target_ally.name
        else:
            tgt_x, tgt_y, tgt_z = px, py, pz
            tgt_alive = self.hp > 0
            tgt_label_ai = "you"
        enemy_leader = (
            enemy_leaders_by_id.get(m.summoner_id)
            if (enemy_followers_by_leader and m.summoner_id and m.summoner_id != m.id)
            else None
        )
        if enemy_leader is not None and enemy_leader.alive and not enemy_leader.removed:
            m.home_x, m.home_z = enemy_leader.x, enemy_leader.z
            if not m.never_engages and not m.is_fleeing_combat and m.flee_timer <= 0.0:
                if enemy_leader.engaged and (self.hp > 0 or target_ally is not None):
                    m.engaged = True
                elif (self.hp > 0 or target_ally is not None) and m.temperament == "aggressive" and math.hypot(tx_ai - m.x, tz_ai - m.z) <= m.sight_range:
                    m.engaged = True
        if (
            enemy_leader is not None
            and enemy_leader.alive
            and not enemy_leader.removed
            and m.alive
            and not m.engaged
            and m.flee_timer <= 0.0
        ):
            m.update_follower_follow(
                dt,
                enemy_leader.x,
                enemy_leader.z,
                enemy_followers_by_leader.get(enemy_leader.id, [m]),
                world,
            )
            dmg_in = 0
        else:
            ai_alive = self.hp > 0 or target_ally is not None
            if hidden and target_ally is None:
                # Invisible: unengaged monsters never notice the player and engaged ones lose track beyond close range.
                if not m.engaged or math.hypot(tx_ai - m.x, tz_ai - m.z) > 3.2:
                    m.engaged = False
                    ai_alive = False
            before_x, before_z = m.x, m.z
            nav_of(m).stepped = False
            dmg_in = m.update_ai(dt, tx_ai, tz_ai, world, player_alive=ai_alive)
            if ai_alive and m.engaged and m.alive and m.flee_timer <= 0.0:
                self._seek_sight(m, dt, before_x, before_z, tx_ai, tz_ai, world)
            if dmg_in > 0 and (
                abs(m.y - tgt_y) > 1.5
                or not has_line_of_sight(world, m.x, m.z, tx_ai, tz_ai, ignore_grates=False)
            ):
                dmg_in = 0  # the blow lands on the wall/grate or vertical gap between them
            pop_control = getattr(m, "pop_player_control", None)  # a grab or shove that rides on this blow
            if pop_control is not None:
                control = pop_control()
                if control is not None and dmg_in > 0 and target_ally is None:
                    self.player_control = control
            pop_notice = getattr(m, "pop_notice", None)  # monster-side combat-log lines (e.g. Ectoplasm form shifts)
            if pop_notice is not None:
                notice = pop_notice()
                if notice and math.hypot(m.x - px, m.z - pz) <= 24.0:
                    events.append(CombatEvent(kind="debuff", damage_type="arcane", x=m.x, y=m.y + 1.8, z=m.z,
                                              target_name=m.name, message=notice))
            if (
                enemy_leader is not None
                and m.alive
                and m.engaged
                and len(enemy_followers_by_leader.get(enemy_leader.id, ())) > 1
            ):
                en_nudge_x, en_nudge_z = compute_combat_peer_nudge(
                    m,
                    tx_ai,
                    tz_ai,
                    float(m.attack_range) * 0.90,
                    enemy_followers_by_leader[enemy_leader.id],
                    dt,
                )
                if abs(en_nudge_x) > 1e-5 or abs(en_nudge_z) > 1e-5:
                    nx_e, nz_e = world.resolve_collisions(
                        m.x + en_nudge_x,
                        m.z + en_nudge_z,
                        player_radius=m.collision_radius,
                    )
                    gy_e = world.sample_ground(nx_e, nz_e)[0]
                    if abs(gy_e - m.y) <= 0.72:
                        m.x, m.z = nx_e, nz_e
                        m.y = gy_e
        first_new_bolt = self._cast_monster_spells(dt, events, hostile_monsters, living_allies, m, monsters, newly_spawned_monsters, player_effects, px, py, pz, world, target_ally, tgt_alive, tgt_label_ai, tgt_x, tgt_y, tgt_z)
        if hasattr(m, "try_ranged_attack") and m.alive:
            ranged_projs = m.try_ranged_attack(dt, tgt_x, tgt_y, tgt_z, player_alive=tgt_alive)
            if ranged_projs:
                self.projectiles.extend(ranged_projs)
        if hasattr(m, "try_cast_spell") and m.alive:
            spell_projs = m.try_cast_spell(dt, tgt_x, tgt_y, tgt_z, player_alive=tgt_alive)
            if spell_projs:
                self.projectiles.extend(spell_projs)
        new_bolts = m.pop_projectiles()
        if new_bolts:
            self.projectiles.extend(new_bolts)
        if target_ally is not None:
            for orb in self.projectiles[first_new_bolt:]:
                if orb.homing_speed > 0.0:
                    orb.homing_target_id = target_ally.id
        self._apply_monster_hit(events, m, monsters, player_effects, px, py, pz, dmg_in, target_ally)
        return any_engaged

    def _cast_monster_spells(self, dt, events, hostile_monsters, living_allies, m, monsters, newly_spawned_monsters, player_effects, px, py, pz, world, target_ally, tgt_alive, tgt_label_ai, tgt_x, tgt_y, tgt_z):
        """Give a creature its chance at each kind of spell it knows."""
        if m.alive and hasattr(m, "try_cast_summon"):
            summoned_minions = m.try_cast_summon(dt, world, hostile_monsters + newly_spawned_monsters)
            for sp_sum, minion in summoned_minions:
                minion.is_player_ally = False
                minion.is_summoned = True
                minion.summoner_id = m.id
                sx_m, sz_m = pick_companion_spawn_pos(
                    m.x,
                    m.z,
                    m.facing_deg,
                    monsters + newly_spawned_monsters,
                    world=world,
                    base_dist=2.2,
                    collision_radius=minion.collision_radius,
                )
                if not has_line_of_sight(world, m.x, m.z, sx_m, sz_m):
                    sx_m, sz_m = m.x, m.z  # never summon through a wall
                minion.x, minion.z = sx_m, sz_m
                minion.y = world.sample_ground(sx_m, sz_m)[0]
                minion.home_x, minion.home_z = sx_m, sz_m
                newly_spawned_monsters.append(minion)
                events.append(
                    CombatEvent(
                        kind="summon",
                        damage=0,
                        damage_type=str(getattr(sp_sum, "damage_type", "arcane")),
                        x=sx_m,
                        y=minion.y + 1.2,
                        z=sz_m,
                        target_name=minion.name,
                        message=f"{m.name} summoned {minion.name}!",
                    )
                )
        if m.alive and hasattr(m, "sense_activity"):
            m.sense_activity(dt, px, pz, monsters)
        if m.alive:
            m.tick_restorative_effects(dt)
        if hasattr(m, "try_split") and m.alive:
            split_clones = m.try_split(world)
            if split_clones:
                newly_spawned_monsters.extend(split_clones)
                events.append(
                    CombatEvent(
                        kind="alert",
                        x=m.x,
                        y=m.y + 1.2,
                        z=m.z,
                        target_name=m.name,
                        message=f"{m.name} split into two!",
                    )
                )
        if hasattr(m, "try_cast_haste") and m.alive:
            haste_casts = m.try_cast_haste(dt, hostile_monsters)
            for sp, ally in haste_casts:
                tgt_label = "itself" if ally is m else ally.name
                events.append(
                    CombatEvent(
                        kind="buff",
                        x=ally.x,
                        y=ally.y + 1.8,
                        z=ally.z,
                        target_name=ally.name,
                        message=f"{m.name} cast {sp.name} on {tgt_label}!",
                    )
                )
        if hasattr(m, "try_cast_nova") and m.alive:
            nova_casts = m.try_cast_nova(dt, tgt_x, tgt_y, tgt_z, player_alive=tgt_alive)
            for sp, nova_dmg in nova_casts:
                events.append(
                    CombatEvent(
                        kind="nova",
                        damage=nova_dmg,
                        damage_type=sp.damage_type,
                        x=m.x,
                        y=m.y + 0.35,
                        z=m.z,
                        target_name=m.name,
                        message=f"{m.name} erupted with {sp.name}!",
                    )
                )
                if nova_dmg > 0:
                    zone_r = float(getattr(sp, "zone_radius", 0.0))
                    if (self.hp > 0 and math.hypot(px - m.x, pz - m.z) <= zone_r and not self._warded(m.x, m.z, px, pz)
                            and self._clear(m.x, m.z, px, pz)):
                        self._apply_player_damage(
                            nova_dmg,
                            f"{m.name}'s Nova",
                            px,
                            py,
                            pz,
                            monsters,
                            events,
                            verb="blasted",
                            damage_type=sp.damage_type,
                            player_effects=player_effects,
                        )
                    for am in living_allies:
                        if (math.hypot(am.x - m.x, am.z - m.z) <= zone_r and not self._warded(m.x, m.z, am.x, am.z)
                                and self._clear(m.x, m.z, am.x, am.z)):
                            self._damage_party_ally(am, nova_dmg, sp.damage_type, f"{m.name}'s Nova", m.x, m.z, events, src=m)
        if hasattr(m, "try_cast_archmage_war_chant") and m.alive:
            chant_casts = m.try_cast_archmage_war_chant(dt, hostile_monsters)
            for sp, allies in chant_casts:
                tag = "ENRAGED" if "enrage" in sp.id else "HASTED"
                ally_summary = f"{len(allies)} allies" if len(allies) > 1 else allies[0].name
                events.append(
                    CombatEvent(
                        kind="buff",
                        x=m.x,
                        y=m.y + 2.6,
                        z=m.z,
                        target_name=ally_summary,
                        message=f"{m.name} cast {sp.name} on {ally_summary} — {tag}!",
                    )
                )
        if hasattr(m, "try_cast_ally_buff") and m.alive:
            buffed_allies = m.try_cast_ally_buff(dt, hostile_monsters)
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
            fervor_casts = m.try_cast_fervor(dt, hostile_monsters)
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
        if hasattr(m, "try_cast_stop") and m.alive:
            p_stopped = bool(player_effects is not None and getattr(player_effects, "is_stopped", False))
            stop_cast = m.try_cast_stop(
                dt,
                px,
                pz,
                living_allies,
                player_alive=(self.hp > 0),
                player_is_stopped=p_stopped,
            )
            if stop_cast is not None:
                sp_s, tgt_kind, tgt_ally = stop_cast
                dur_s = int(round(float(getattr(sp_s, "buff_duration", 5.0))))
                stopped_ally = tgt_kind == "ally" and tgt_ally is not None and tgt_ally.alive
                sx, sz = (tgt_ally.x, tgt_ally.z) if stopped_ally else (px, pz)
                if self._warded(m.x, m.z, sx, sz):
                    events.append(self._ward_event(sx, py + 1.65, sz, m.name))
                elif stopped_ally:
                    tgt_ally.apply_stop(float(getattr(sp_s, "buff_duration", 5.0)))
                    events.append(
                        CombatEvent(
                            kind="debuff",
                            x=tgt_ally.x,
                            y=tgt_ally.y + 1.6,
                            z=tgt_ally.z,
                            target_name=tgt_ally.name,
                            message=f"{m.name} cast {sp_s.name} on {tgt_ally.name} — STOPPED in place for {dur_s}s!",
                        )
                    )
                else:
                    if player_effects is not None:
                        player_effects.apply_spell(sp_s, caster_name=m.name, is_debuff=True)
                    events.append(
                        CombatEvent(
                            kind="debuff",
                            x=px,
                            y=py + 1.65,
                            z=pz,
                            target_name="player",
                            message=f"{m.name} cast {sp_s.name} on you — STOPPED in place for {dur_s}s!",
                        )
                    )
        if hasattr(m, "try_cast_debuff") and m.alive:
            debuff_casts = m.try_cast_debuff(dt, px, pz, player_alive=(self.hp > 0))
            for sp in debuff_casts:
                # Adept's Slow hits anyone but the caster: a player ally standing nearer than the player is hexed instead.
                slow_victim = None
                if getattr(sp, "id", "") == "adept_slow":
                    d_player = math.hypot(px - m.x, pz - m.z)
                    for al in living_allies or ():
                        if al is m or not al.alive or al.removed or not getattr(al, "is_spell_targetable", True):
                            continue
                        d_al = math.hypot(al.x - m.x, al.z - m.z)
                        if d_al < d_player and d_al <= float(sp.cast_range):
                            slow_victim, d_player = al, d_al
                if slow_victim is not None:
                    from core.spell_targeting import apply_slow_to_monster

                    apply_slow_to_monster(sp, slow_victim)
                    events.append(
                        CombatEvent(
                            kind="debuff",
                            x=slow_victim.x,
                            y=slow_victim.y + 1.6,
                            z=slow_victim.z,
                            target_name=slow_victim.name,
                            message=f"{m.name} cast {sp.name} on {slow_victim.name} (-50% move speed for {int(round(sp.buff_duration))}s)!",
                        )
                    )
                    continue
                if player_effects is not None:
                    player_effects.apply_spell(sp, caster_name=m.name, is_debuff=True)
                events.append(
                    CombatEvent(
                        kind="debuff",
                        x=px,
                        y=py + 1.65,
                        z=pz,
                        target_name=m.name,
                        message=getattr(m, "debuff_line", None)
                        or f"{m.name} cast {sp.name} on you (-50% move speed for {int(round(sp.buff_duration))}s)!",
                    )
                )
        if m.status_slots and m.alive:
            self._monster_status_casts(m, dt, tgt_x, tgt_y, tgt_z, tgt_alive, target_ally, living_allies, player_effects, world, events)
        if hasattr(m, "try_cast_ward") and m.alive:
            ward_casts = m.try_cast_ward(dt, hostile_monsters)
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
            restorative_casts = m.try_cast_restorative(dt, hostile_monsters)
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
        first_new_bolt = len(self.projectiles)
        if m.alive and m.loadout_slots:
            gy_l, _ = world.sample_ground(tgt_x, tgt_z)
            extra_bolts, extra_zones = m.try_cast_loadout(
                dt, tgt_x, gy_l, tgt_z, player_alive=tgt_alive,
                has_sight=lambda: has_line_of_sight(world, m.x, m.z, tgt_x, tgt_z),
            )
            self.projectiles.extend(extra_bolts)
            for hz in extra_zones:
                if not self._add_enemy_hazard(m, hz, events):
                    continue
                events.append(CombatEvent(kind="hazard", damage_type=hz.damage_type, x=hz.x, y=hz.y + 0.1, z=hz.z,
                                          target_name=m.name,
                                          message=f"{m.name} cast {_SPELL_CATALOG[hz.spell_id].name} beneath {tgt_label_ai}!"))
        if hasattr(m, "try_cast_ground_hazard") and m.alive:
            gy_p, _ = world.sample_ground(tgt_x, tgt_z)
            new_hazards = m.try_cast_ground_hazard(dt, tgt_x, gy_p, tgt_z, player_alive=tgt_alive)
            for hz in new_hazards:
                if not self._add_enemy_hazard(m, hz, events):
                    continue
                events.append(
                    CombatEvent(
                        kind="hazard",
                        damage_type=hz.damage_type,
                        x=hz.x,
                        y=hz.y + 0.1,
                        z=hz.z,
                        target_name=m.name,
                        message=f"{m.name} cast {_SPELL_CATALOG[hz.spell_id].name} beneath {tgt_label_ai}!",
                    )
                )
        if hasattr(m, "try_cast_channel") and m.alive:
            new_beams = m.try_cast_channel(
                dt, tgt_x, tgt_y, tgt_z, player_alive=tgt_alive,
                has_sight=lambda: (has_line_of_sight(world, m.x, m.z, tgt_x, tgt_z)
                                   and not self._warded(m.x, m.z, tgt_x, tgt_z)),
            )
            for bm in new_beams:
                bm.target_ally_id = target_ally.id if target_ally is not None else None
                self.beams.append(bm)
                events.append(
                    CombatEvent(
                        kind="channel",
                        damage_type=bm.damage_type,
                        x=bm.ox,
                        y=bm.oy,
                        z=bm.oz,
                        target_name=m.name,
                        message=f"{m.name} began channeling Archmage's Chain Lightning on {tgt_label_ai}!",
                    )
                )
        return first_new_bolt

    def _apply_monster_hit(self, events, m, monsters, player_effects, px, py, pz, dmg_in, target_ally):
        """Resolve the blow a creature landed this frame on the player or a companion."""
        if dmg_in > 0:
            if target_ally is not None and target_ally.alive:
                if target_ally.stoneskin_timer > 0.0:
                    dmg_in = max(1, dmg_in - target_ally.stoneskin_reduction)
                actual_a, killed_a = target_ally.take_damage(dmg_in, m.x, m.z, knockback=1.2)
                _threat.note_hit_on(m, target_ally.id)
                if target_ally.last_hit_phased:
                    events.append(
                        CombatEvent(
                            kind="miss",
                            damage=0,
                            damage_type="physical",
                            x=target_ally.x,
                            y=target_ally.y + 1.5,
                            z=target_ally.z,
                            target_name=target_ally.name,
                            message=f"{target_ally.name} phased through {m.name}'s attack!",
                        )
                    )
                else:
                    events.append(
                        CombatEvent(
                            kind="hit",
                            damage=actual_a,
                            damage_type="physical",
                            x=target_ally.x,
                            y=target_ally.y + 1.5,
                            z=target_ally.z,
                            target_name=target_ally.name,
                            message=f"{m.name} struck {target_ally.name} for -{actual_a} HP ({target_ally.hp}/{target_ally.max_hp})",
                        )
                    )
            else:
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

    def _step_projectile(self, biome_id, dt, monsters, player_effects, px, py, pz, world, alerted_messages, alive_bolts, events, hostile_monsters, living_allies, bolt):
        """Move one projectile a frame and resolve whatever it strikes."""
        if not bolt.alive:
            return
        if bolt.age == 0.0 and not bolt.from_player:
            # A muzzle offset can reach past a wall the caster is hugging: start such a bolt at the caster.
            owner = next((o for o in monsters if o.id == bolt.owner_id), None)
            if owner is not None and not has_line_of_sight(world, owner.x, owner.z, bolt.x, bolt.z):
                bolt.x, bolt.z = owner.x, owner.z
        bolt.age += dt
        if bolt.age >= bolt.max_age:
            bolt.alive = False
            if getattr(bolt, "dissipate_fx", False):
                events.append(
                    CombatEvent(
                        kind="entropic_dissipate",
                        damage=0,
                        damage_type=bolt.damage_type,
                        x=bolt.x,
                        y=bolt.y,
                        z=bolt.z,
                        target_name=bolt.owner_name,
                        message="",
                    )
                )
            return
        homing_spd = float(getattr(bolt, "homing_speed", 0.0))
        if homing_spd > 0.0 and not bolt.from_player:
            prey = next((a for a in living_allies if a.id == bolt.homing_target_id and a.alive), None)
            hx, hy, hz_ = (prey.x, prey.y, prey.z) if prey is not None else (px, py, pz)
            hdx = hx - bolt.x
            hdy = (hy + 1.05) - bolt.y
            hdz = hz_ - bolt.z
            hdist = math.sqrt(hdx * hdx + hdy * hdy + hdz * hdz)
            if hdist > 1e-4:
                bolt.vx = (hdx / hdist) * homing_spd
                bolt.vy = (hdy / hdist) * homing_spd
                bolt.vz = (hdz / hdist) * homing_spd
        if getattr(bolt, "gravity", 0.0) > 0.0:
            bolt.vy -= bolt.gravity * dt
        proj_walls = world.resolve_blink_collisions if hasattr(type(world), "resolve_blink_collisions") else world.resolve_collisions
        # Move in short steps so a fast bolt cannot jump clean over a thin wall.
        hops = max(1, int(math.ceil(math.hypot(bolt.vx, bolt.vz) * dt / 0.30)))
        for hop in range(hops):
            last_x, last_z = bolt.x, bolt.z
            bolt.x += bolt.vx * dt / hops
            bolt.y += bolt.vy * dt / hops
            bolt.z += bolt.vz * dt / hops
            if hop < hops - 1:
                hx_, hz2 = proj_walls(bolt.x, bolt.z, player_radius=bolt.radius)
                if math.hypot(hx_ - bolt.x, hz2 - bolt.z) > 0.05:
                    break

        if (not bolt.from_player and bolt.owner_id != "player" and not any(a.id == bolt.owner_id for a in living_allies)
                and self._warded(bolt.x - bolt.vx * dt, bolt.z - bolt.vz * dt, bolt.x, bolt.z)):
            bolt.alive = False
            events.append(self._ward_event(bolt.x, bolt.y, bolt.z, bolt.owner_name))
            return

        rx, rz = proj_walls(bolt.x, bolt.z, player_radius=bolt.radius)
        gy, _ = world.sample_ground(bolt.x, bolt.z)
        if math.hypot(rx - bolt.x, rz - bolt.z) > 0.05 or bolt.y <= gy + 0.05:
            bolt.alive = False
            if math.hypot(rx - bolt.x, rz - bolt.z) > 0.05:
                bolt.x, bolt.z = last_x, last_z
            if getattr(bolt, "dissipate_fx", False):
                events.append(
                    CombatEvent(
                        kind="entropic_dissipate",
                        damage=0,
                        damage_type=bolt.damage_type,
                        x=bolt.x,
                        y=max(gy + 0.25, bolt.y),
                        z=bolt.z,
                        target_name=bolt.owner_name,
                        message="",
                    )
                )
            if getattr(bolt, "is_explosive", False):
                ey = max(gy + 0.18, bolt.y)
                events.append(
                    CombatEvent(
                        kind="explosion",
                        damage=bolt.damage,
                        damage_type=bolt.damage_type,
                        x=bolt.x,
                        y=ey,
                        z=bolt.z,
                        target_name=bolt.owner_name,
                        message="",
                    )
                )
                splash_r = float(getattr(bolt, "splash_radius", 0.0))
                burst_dmg = int(getattr(bolt, "splash_damage", 0)) or bolt.damage
                if bolt.from_player and int(getattr(bolt, "splash_damage", 0)) > 0:
                    self._splash_monsters(bolt, monsters, events, exclude=None)
                if (not bolt.from_player and splash_r > 0.0 and math.hypot(bolt.x - px, bolt.z - pz) <= splash_r
                        and abs(ey - (py + 0.6)) <= 1.8 and self._clear(bolt.x, bolt.z, px, pz)):
                    self._apply_player_damage(
                        burst_dmg,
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
                if not bolt.from_player and splash_r > 0.0:
                    for am in living_allies:
                        if (
                            am.alive
                            and not am.removed
                            and math.hypot(bolt.x - am.x, bolt.z - am.z) <= splash_r
                            and self._clear(bolt.x, bolt.z, am.x, am.z)
                            and abs(ey - (am.y + 0.6)) <= 1.8
                        ):
                            self._damage_party_ally(am, burst_dmg, bolt.damage_type, bolt.owner_name, bolt.x, bolt.z, events, src=bolt.owner_id, hostiles=hostile_monsters)
            return

        if bolt.from_player:
            hit_monster = None
            for m in monsters:
                if not m.alive or m.removed or m.is_player_ally:
                    continue
                hit_r = bolt.radius + float(m.collision_radius) + 0.22
                if math.hypot(bolt.x - m.x, bolt.z - m.z) <= hit_r and abs(bolt.y - (m.y + 1.0)) <= 1.35:
                    hit_monster = m
                    break
            if hit_monster is not None:
                bolt.alive = False
                self.out_of_combat_timer = 0.0
                b_dt = str(getattr(bolt, "damage_type", "magic") or "magic").lower().strip()
                is_phys_proj = self._is_physical_projectile(bolt)
                if is_phys_proj:
                    phase_chance = float(getattr(hit_monster, "physical_phase_chance", 0.0))
                    if phase_chance > 0.0 and random.random() < phase_chance:
                        hit_monster.engaged = True
                        events.append(
                            CombatEvent(
                                kind="miss",
                                damage=0,
                                damage_type=bolt.damage_type,
                                x=hit_monster.x,
                                y=hit_monster.y + 1.5,
                                z=hit_monster.z,
                                target_name=hit_monster.name,
                                message=f"{hit_monster.name} phased right through {bolt.owner_name}'s shot!",
                            )
                        )
                        return
                    miss_chance = float(getattr(hit_monster, "incorporeal_miss_chance", 0.0))
                    if miss_chance > 0.0 and b_dt != "bludgeoning" and random.random() < miss_chance:
                        hit_monster.engaged = True
                        events.append(
                            CombatEvent(
                                kind="miss",
                                damage=0,
                                damage_type=bolt.damage_type,
                                x=hit_monster.x,
                                y=hit_monster.y + 1.5,
                                z=hit_monster.z,
                                target_name=hit_monster.name,
                                message=f"{bolt.owner_name}'s shot passed right through {hit_monster.name}!",
                            )
                        )
                        return
                if getattr(hit_monster, "is_locked", False):
                    hit_monster.take_damage(1, bolt.x, bolt.z, knockback=0.0)
                    resist_msg = (
                        f"{hit_monster.name} resists the shot and cannot be broken!"
                        if is_phys_proj
                        else f"{hit_monster.name} resists your spell and cannot be broken!"
                    )
                    events.append(
                        CombatEvent(
                            kind="alert",
                            damage=0,
                            damage_type=bolt.damage_type,
                            x=hit_monster.x,
                            y=hit_monster.y + 1.35,
                            z=hit_monster.z,
                            target_name=hit_monster.name,
                            message=resist_msg,
                        )
                    )
                    return
                if not is_phys_proj and self._try_reflect_magic(
                    hit_monster,
                    caster_id=bolt.owner_id,
                    damage=bolt.damage,
                    damage_type=bolt.damage_type,
                    spell_label=str(bolt.spell_id).replace("_", " ").title(),
                    px=px,
                    py=py,
                    pz=pz,
                    monsters=monsters,
                    events=events,
                    player_effects=player_effects,
                ):
                    return
                if int(getattr(bolt, "splash_damage", 0)) > 0:
                    events.append(CombatEvent(kind="explosion", damage=bolt.damage, damage_type=bolt.damage_type,
                                              x=bolt.x, y=bolt.y, z=bolt.z, target_name=bolt.owner_name, message=""))
                    self._splash_monsters(bolt, monsters, events, exclude=hit_monster)
                bolt_raw_dmg = int(bolt.damage)
                pct = float(getattr(bolt, "current_hp_pct", 0.0))
                if pct > 0.0:
                    cap = _SPELL_CATALOG["archmage_entropic_decay"].FOE_DAMAGE_CAP
                    bolt_raw_dmg = max(1, min(cap, int(hit_monster.hp * pct)))
                undead_bonus = int(getattr(bolt, "ammo_undead_bonus", 0) or 0)
                if undead_bonus > 0 and str(getattr(hit_monster, "family", "") or "").lower() == "undead":
                    bolt_raw_dmg += undead_bonus
                bolt_hit_dmg = self._elemental_scale(hit_monster, bolt_raw_dmg, bolt.damage_type, bolt.x - bolt.vx * 0.1, bolt.z - bolt.vz * 0.1, events)
                actual, killed = hit_monster.take_damage(bolt_hit_dmg, bolt.x - bolt.vx * 0.1, bolt.z - bolt.vz * 0.1, knockback=2.4)
                if not killed:
                    a_stat = str(getattr(bolt, "ammo_status", "") or "").strip().lower()
                    a_ch = float(getattr(bolt, "ammo_status_chance", 0.0) or 0.0)
                    if a_stat and a_ch > 0.0 and random.random() < a_ch:
                        if a_stat == "slow" and hasattr(hit_monster, "apply_slow"):
                            hit_monster.apply_slow(4.0, speed_multiplier=0.58)
                        elif a_stat == "poison" and not _status.is_status_immune(hit_monster, "poison"):
                            if hit_monster.apply_poison(5.0, 2.0, 1.0, owner_id=bolt.owner_id or "player"):
                                events.append(
                                    CombatEvent(kind="debuff", x=hit_monster.x, y=hit_monster.y + 1.6, z=hit_monster.z,
                                                target_name=hit_monster.name,
                                                message=f"{hit_monster.name} is POISONED by your arrow (2/s for 5s)!")
                                )
                if getattr(bolt, "drain", False) and actual > 0:
                    if bolt.owner_id == "player":
                        self.hp = min(self.max_hp, self.hp + actual)
                    else:
                        drinker = next((a for a in living_allies if a.id == bolt.owner_id), None)
                        if drinker is not None:
                            drinker.apply_heal(actual)
                from_ally = bolt.owner_id != "player"
                if not getattr(hit_monster, "is_player_ally", False):
                    _src = next((a for a in living_allies if a.id == bolt.owner_id), None) if from_ally else None
                    _threat.note_damage(hit_monster, bolt.owner_id or _threat.PLAYER_ID, actual, _src)
                dmg_lbl = bolt.damage_type if is_phys_proj else "magic"
                if killed:
                    is_chest = hit_monster.species_id == "loot_chest"
                    if not is_chest:
                        self.total_defeated += 1
                        dropped_c = roll_monster_currency_drop(hit_monster)
                        if dropped_c > 0:
                            self._spawn_coin_burst(hit_monster.x, hit_monster.y, hit_monster.z, dropped_c)
                        self.spawn_monster_item_drop(hit_monster)
                    else:
                        self.spawn_tomb_chest_items(hit_monster.x, hit_monster.y, hit_monster.z)
                    if is_chest:
                        msg_k = f"Shattered {hit_monster.name}! Treasure bursts onto the floor!"
                    elif from_ally:
                        msg_k = f"{bolt.owner_name} defeated {hit_monster.name} (-{actual} {dmg_lbl} dmg)!"
                    else:
                        msg_k = f"Defeated {hit_monster.name} with {bolt.owner_name} (-{actual} {dmg_lbl} dmg)!"
                    events.append(
                        CombatEvent(
                            kind="kill",
                            damage=actual,
                            damage_type=bolt.damage_type,
                            x=hit_monster.x,
                            y=hit_monster.y + 1.5,
                            z=hit_monster.z,
                            target_name=hit_monster.name,
                            message=msg_k,
                            monster_species_id=hit_monster.species_id,
                            monster_level=hit_monster.level,
                            monster_xp_reward=0 if getattr(hit_monster, "is_player_ally", False) else hit_monster.xp_reward,
                        )
                    )
                else:
                    if from_ally:
                        hit_msg = f"{bolt.owner_name} shot {hit_monster.name} for {actual} {dmg_lbl} damage ({hit_monster.hp}/{hit_monster.max_hp} HP)"
                    elif is_phys_proj:
                        hit_msg = f"Shot {hit_monster.name} with {bolt.owner_name} for {actual} {dmg_lbl} damage ({hit_monster.hp}/{hit_monster.max_hp} HP)"
                    else:
                        hit_msg = f"Blasted {hit_monster.name} for {actual} magic damage ({hit_monster.hp}/{hit_monster.max_hp} HP)"
                    events.append(
                        CombatEvent(
                            kind="hit",
                            damage=actual,
                            damage_type=bolt.damage_type,
                            x=hit_monster.x,
                            y=hit_monster.y + 1.5,
                            z=hit_monster.z,
                            target_name=hit_monster.name,
                            message=hit_msg,
                        )
                    )
                if not killed:
                    self._apply_bolt_status(bolt, hit_monster, events)
                react_hits = evaluate_monster_reactions(
                    trigger="attacked",
                    subject=hit_monster,
                    monsters=monsters,
                    rules=self.reaction_rules,
                    biome_id=biome_id,
                    player_pos=(px, pz),
                )
                if killed:
                    react_hits.extend(
                        evaluate_monster_reactions(
                            trigger="killed",
                            subject=hit_monster,
                            monsters=monsters,
                            rules=self.reaction_rules,
                            biome_id=biome_id,
                            player_pos=(px, pz),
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
                return
        else:
            # Enemy projectile: check living player allies first, then player
            hit_ally = None
            for am in living_allies:
                if not am.alive or am.removed:
                    continue
                hr_a = bolt.radius + float(getattr(am, "collision_radius", 0.45)) + 0.18
                if math.hypot(bolt.x - am.x, bolt.z - am.z) <= hr_a and abs(bolt.y - (am.y + 1.0)) <= 1.25:
                    hit_ally = am
                    break
            if hit_ally is not None:
                bolt.alive = False
                if int(getattr(bolt, "splash_damage", 0)) > 0:
                    events.append(CombatEvent(kind="explosion", damage=bolt.damage, damage_type=bolt.damage_type,
                                              x=bolt.x, y=bolt.y, z=bolt.z, target_name=bolt.owner_name, message=""))
                    blast_r = float(bolt.splash_radius)
                    for am in living_allies:
                        if am is not hit_ally and am.alive and not am.removed and math.hypot(am.x - bolt.x, am.z - bolt.z) <= blast_r:
                            self._damage_party_ally(am, bolt.splash_damage, bolt.damage_type, bolt.owner_name, bolt.x, bolt.z, events, src=bolt.owner_id, hostiles=hostile_monsters)
                    if math.hypot(px - bolt.x, pz - bolt.z) <= blast_r:
                        self._apply_player_damage(bolt.splash_damage, bolt.owner_name, px, py, pz, monsters, events,
                                                  verb="blasted", damage_type=bolt.damage_type, player_effects=player_effects)
                if not self._is_physical_projectile(bolt) and self._try_reflect_magic(
                    hit_ally,
                    caster_id=bolt.owner_id,
                    damage=bolt.damage,
                    damage_type=bolt.damage_type,
                    spell_label=str(bolt.spell_id).replace("_", " ").title(),
                    px=px,
                    py=py,
                    pz=pz,
                    monsters=monsters,
                    events=events,
                    player_effects=player_effects,
                ):
                    return
                pct = float(getattr(bolt, "current_hp_pct", 0.0))
                raw_ally_dmg = max(1, int(hit_ally.hp * pct)) if pct > 0.0 else bolt.damage
                ally_bolt_dmg = raw_ally_dmg if self._is_physical_projectile(bolt) else scale_incoming_elemental(hit_ally, raw_ally_dmg, bolt.damage_type)
                actual_a, _ = hit_ally.take_damage(ally_bolt_dmg, bolt.x - bolt.vx * 0.1, bolt.z - bolt.vz * 0.1, knockback=1.0)
                if getattr(hit_ally, "last_hit_phased", False):
                    events.append(
                        CombatEvent(
                            kind="miss",
                            damage=0,
                            damage_type=bolt.damage_type,
                            x=hit_ally.x,
                            y=hit_ally.y + 1.5,
                            z=hit_ally.z,
                            target_name=hit_ally.name,
                            message=f"{hit_ally.name} phased through {bolt.owner_name}'s {bolt.spell_id}!",
                        )
                    )
                else:
                    events.append(
                        CombatEvent(
                            kind="hit",
                            damage=actual_a,
                            damage_type=bolt.damage_type,
                            x=hit_ally.x,
                            y=hit_ally.y + 1.5,
                            z=hit_ally.z,
                            target_name=hit_ally.name,
                            message=f"{bolt.owner_name} blasted {hit_ally.name} for -{actual_a} HP ({hit_ally.hp}/{hit_ally.max_hp})",
                        )
                    )
                if hit_ally.alive:
                    self._apply_bolt_status(bolt, hit_ally, events)
                return
            if math.hypot(bolt.x - px, bolt.z - pz) <= (bolt.radius + 0.48) and abs(bolt.y - (py + 0.95)) <= 1.15:
                bolt.alive = False
                if getattr(bolt, "dissipate_fx", False):
                    events.append(
                        CombatEvent(
                            kind="entropic_dissipate",
                            damage=0,
                            damage_type=bolt.damage_type,
                            x=bolt.x,
                            y=bolt.y,
                            z=bolt.z,
                            target_name=bolt.owner_name,
                            message="",
                        )
                    )
                if getattr(bolt, "is_explosive", False):
                    events.append(
                        CombatEvent(
                            kind="explosion",
                            damage=bolt.damage,
                            damage_type=bolt.damage_type,
                            x=bolt.x,
                            y=bolt.y,
                            z=bolt.z,
                            target_name=bolt.owner_name,
                            message="",
                        )
                    )
                if int(getattr(bolt, "splash_damage", 0)) > 0:
                    for am in living_allies:
                        if am.alive and not am.removed and math.hypot(am.x - bolt.x, am.z - bolt.z) <= float(bolt.splash_radius):
                            self._damage_party_ally(am, bolt.splash_damage, bolt.damage_type, bolt.owner_name, bolt.x, bolt.z, events, src=bolt.owner_id, hostiles=hostile_monsters)
                pct = float(getattr(bolt, "current_hp_pct", 0.0))
                hit_dmg = max(1, int(self.hp * pct)) if pct > 0.0 else bolt.damage
                self._apply_player_damage(
                    hit_dmg,
                    bolt.owner_name,
                    px,
                    py,
                    pz,
                    monsters,
                    events,
                    verb="withered" if pct > 0.0 else "blasted",
                    damage_type=bolt.damage_type,
                    player_effects=player_effects,
                )
                self._apply_bolt_status(bolt, "player", events, player_effects=player_effects)
                return

        alive_bolts.append(bolt)

    def _update_hazards(self, dt, monsters, player_effects, px, py, pz, alive_hazards, events, hostile_monsters, living_allies):
        """Advance ground hazards and damage whoever stands in them."""
        for hz in self.hazards:
            if not hz.alive:
                continue
            hz.age += dt
            if hz.age >= hz.max_age:
                hz.alive = False
                continue
            if hz.blocks or hz.age < getattr(hz, "warmup", 0.0):
                alive_hazards.append(hz)
                continue
            _hz_spell = _SPELL_CATALOG.get(hz.spell_id)
            _hz_name = getattr(_hz_spell, "name", "Adept's Void")
            _hz_status = _status.is_status_spell(_hz_spell) and _status.status_kind(_hz_spell) == "poison"
            _hz_short = "Venom Mist" if _hz_status else _hz_name.partition("'s ")[2] or "Void"
            _hz_wall = hz.half_length > 0.0
            if getattr(hz, "from_player", False):
                if hz.player_tick_timer > 0.0:
                    hz.player_tick_timer = max(0.0, hz.player_tick_timer - dt)
                for victim_id in list(hz.victim_timers):
                    hz.victim_timers[victim_id] = max(0.0, hz.victim_timers[victim_id] - dt)
                # A wall is thin enough to cross between shared ticks, so it burns each foe on entry.
                if _hz_wall or hz.player_tick_timer <= 0.0:
                    hz.player_tick_timer = hz.tick_interval
                    for m in monsters:
                        if _hz_wall and hz.victim_timers.get(m.id, 0.0) > 1e-6:
                            continue
                        if not m.alive or m.removed or m.is_player_ally or getattr(m, "is_locked", False):
                            continue
                        if (hz.covers(m.x, m.z, float(m.collision_radius)) and abs(m.y - hz.y) <= 1.8
                                and self._clear(hz.x, hz.z, m.x, m.z)):
                            if _hz_wall:
                                hz.victim_timers[m.id] = hz.tick_interval
                            if self._try_reflect_magic(
                                m,
                                caster_id="player",
                                damage=hz.damage,
                                damage_type=hz.damage_type,
                                spell_label=_hz_name,
                                px=px,
                                py=py,
                                pz=pz,
                                monsters=monsters,
                                events=events,
                                player_effects=player_effects,
                            ):
                                continue
                            actual, killed = m.take_damage(
                                self._elemental_scale(m, hz.damage, hz.damage_type, hz.x, hz.z, events), hz.x, hz.z, knockback=0.5
                            )
                            if killed:
                                is_chest = m.species_id == "loot_chest"
                                if not is_chest:
                                    self.total_defeated += 1
                                    dropped_c = roll_monster_currency_drop(m)
                                    if dropped_c > 0:
                                        self._spawn_coin_burst(m.x, m.y, m.z, dropped_c)
                                    self.spawn_monster_item_drop(m)
                                else:
                                    self.spawn_tomb_chest_items(m.x, m.y, m.z)
                                events.append(
                                    CombatEvent(
                                        kind="kill",
                                        damage=actual,
                                        damage_type=hz.damage_type,
                                        x=m.x,
                                        y=m.y + 1.5,
                                        z=m.z,
                                        target_name=m.name,
                                        message=f"Defeated {m.name} with {_hz_name} (-{actual} {hz.damage_type} dmg)!",
                                        monster_species_id=m.species_id,
                                        monster_level=m.level,
                                        monster_xp_reward=0 if m.is_player_ally else m.xp_reward,
                                    )
                                )
                            else:
                                events.append(
                                    CombatEvent(
                                        kind="hit",
                                        damage=actual,
                                        damage_type=hz.damage_type,
                                        x=m.x,
                                        y=m.y + 1.5,
                                        z=m.z,
                                        target_name=m.name,
                                        message=f"{_hz_name} seared {m.name} for {actual} {hz.damage_type} dmg ({m.hp}/{m.max_hp} HP)",
                                    )
                                )
                                if _hz_status:
                                    _status.apply_status_to_monster(_hz_spell, m, caster_id="player")
                alive_hazards.append(hz)
                continue
            if getattr(hz, "from_trap", False):
                hz.trap_entity_tick_timer = max(0.0, float(getattr(hz, "trap_entity_tick_timer", 0.0)) - dt)
                if hz.trap_entity_tick_timer <= 0.0:
                    hz.trap_entity_tick_timer = hz.tick_interval
                    for m in list(monsters):
                        if not m.alive or m.removed or getattr(m, "is_locked", False) or m.id == hz.owner_id:
                            continue
                        if (hz.covers(m.x, m.z, float(m.collision_radius)) and abs(m.y - hz.y) <= 1.8
                                and self._clear(hz.x, hz.z, m.x, m.z)):
                            actual, killed = m.take_damage(
                                self._scale_hit_on(m, hz.damage, hz.damage_type, hz.x, hz.z, events), hz.x, hz.z, knockback=0.5
                            )
                            if killed:
                                if m.is_player_ally:
                                    self._finalize_dead_ally(m, events)
                                else:
                                    events.append(
                                        CombatEvent(
                                            kind="kill",
                                            damage=actual,
                                            damage_type=hz.damage_type,
                                            x=m.x,
                                            y=m.y + 1.5,
                                            z=m.z,
                                            target_name=m.name,
                                            message=f"{hz.owner_name} defeated {m.name} (-{actual} dmg)!",
                                            monster_species_id=m.species_id,
                                            monster_level=m.level,
                                            monster_xp_reward=0 if m.is_player_ally else m.xp_reward,
                                        )
                                    )
                            elif actual > 0:
                                events.append(
                                    CombatEvent(
                                        kind="hit",
                                        damage=actual,
                                        damage_type=hz.damage_type,
                                        x=m.x,
                                        y=m.y + 1.5,
                                        z=m.z,
                                        target_name=m.name,
                                        message=f"{hz.owner_name} seared {m.name} for -{actual} HP ({m.hp}/{m.max_hp})",
                                    )
                                )
            in_zone = hz.covers(px, pz, 0.25) and abs(py - hz.y) <= 1.6 and self._clear(hz.x, hz.z, px, pz)
            if in_zone:
                if _hz_status and player_effects is not None and not self.is_ko:
                    cur = player_effects.get(hz.spell_id)
                    if cur is None or cur.remaining_s < 1.6:
                        _status.apply_status_to_player(_hz_spell, player_effects, caster_name=hz.owner_name)
                if hz.player_tick_timer > 0.0:
                    hz.player_tick_timer = max(0.0, hz.player_tick_timer - dt)
                if hz.player_tick_timer <= 0.0 and self.hurt_grace_timer <= 0.0 and not self.is_ko:
                    hz.player_tick_timer = hz.tick_interval
                    self._apply_player_damage(
                        hz.damage,
                        f"{hz.owner_name}'s {_hz_short}",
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
            # Enemy hazards also sear party allies standing in them (own tick clock so the player's does not gate it)
            ally_tick = max(0.0, float(getattr(hz, "ally_tick_timer", 0.0)) - dt)
            if ally_tick <= 0.0:
                hit_any = False
                for am in living_allies:
                    if (hz.covers(am.x, am.z, float(getattr(am, "collision_radius", 0.45))) and abs(am.y - hz.y) <= 1.8
                            and self._clear(hz.x, hz.z, am.x, am.z)):
                        self._damage_party_ally(am, hz.damage, hz.damage_type, f"{hz.owner_name}'s {_hz_short}", hz.x, hz.z, events, verb="seared", src=hz.owner_id, hostiles=hostile_monsters)
                        if _hz_status and am.alive:
                            _status.apply_status_to_monster(_hz_spell, am, caster_id=hz.owner_id)
                        hit_any = True
                ally_tick = hz.tick_interval if hit_any else 0.0
            hz.ally_tick_timer = ally_tick
            alive_hazards.append(hz)

    def _update_beams(self, biome_id, dt, monsters, player_effects, px, py, pz, world, alive_beams, events, monster_by_id):
        """Advance channeled beams and apply their damage ticks."""
        for bm in self.beams:
            if not bm.alive:
                continue
            if bm.from_player:
                self._tick_player_beam(
                    bm, dt, px, py, pz, monsters, events, world=world, player_effects=player_effects, biome_id=biome_id
                )
                if bm.alive:
                    alive_beams.append(bm)
                continue
            owner = monster_by_id.get(bm.owner_id)
            if owner is None or not owner.alive or owner.removed or (self.is_ko and not getattr(bm, "target_ally_id", None)):
                bm.alive = False
                if owner is not None and hasattr(owner, "channel_timer"):
                    owner.channel_timer = 0.0
                continue
            bm.age += dt
            if bm.age >= bm.max_age:
                bm.alive = False
                if hasattr(owner, "channel_timer"):
                    owner.channel_timer = 0.0
                continue
            beam_ally = None
            beam_ally_id = getattr(bm, "target_ally_id", None)
            if beam_ally_id:
                beam_ally = monster_by_id.get(beam_ally_id)
                if beam_ally is None or not beam_ally.alive or beam_ally.removed:
                    bm.alive = False
                    if hasattr(owner, "channel_timer"):
                        owner.channel_timer = 0.0
                    continue
            bx, by, bz = (beam_ally.x, beam_ally.y, beam_ally.z) if beam_ally is not None else (px, py, pz)
            dist_p = math.hypot(bx - owner.x, bz - owner.z)
            if dist_p > bm.max_range:
                bm.alive = False
                if hasattr(owner, "channel_timer"):
                    owner.channel_timer = 0.0
                continue
            if self._warded(owner.x, owner.z, bx, bz) or (bm.breaks_on_los and not has_line_of_sight(world, owner.x, owner.z, bx, bz)):
                bm.alive = False
                if hasattr(owner, "channel_timer"):
                    owner.channel_timer = 0.0
                events.append(
                    CombatEvent(
                        kind="channel",
                        damage_type=bm.damage_type,
                        x=owner.x,
                        y=owner.y + 1.4,
                        z=owner.z,
                        target_name=owner.name,
                        message=f"{owner.name}'s channel was disrupted by cover!",
                    )
                )
                continue
            bm.ox, bm.oy, bm.oz = owner.x, owner.y + 1.38, owner.z
            bm.tx, bm.ty, bm.tz = bx, by + 1.05, bz
            primary_id = beam_ally.id if beam_ally is not None else "player"
            party_candidates: list[tuple[str, float, float, float, object]] = []
            if beam_ally is not None and not self.is_ko:
                party_candidates.append(("player", px, py + 1.05, pz, "player"))
            for am in monsters:
                if (
                    am.is_player_ally
                    and am.alive
                    and not am.removed
                    and am.id != primary_id
                    and getattr(am, "is_spell_targetable", True)
                ):
                    party_candidates.append((am.id, am.x, am.y + 1.05, am.z, am))
            party_jumps = self._resolve_chain_jumps(
                bm, bx, bz, primary_id, party_candidates, world=world, check_ward=True
            )
            bm.chain_points = [(c[1], c[2], c[3]) for c in party_jumps]
            bm.chain_target_ids = [primary_id, *(c[0] for c in party_jumps)]
            if bm.tick_timer > 0.0:
                bm.tick_timer = max(0.0, bm.tick_timer - dt)
            if bm.tick_timer <= 0.0:
                chain_party = [beam_ally if beam_ally is not None else "player", *(c[4] for c in party_jumps)]
                can_hit_any = any(
                    (t != "player") or (self.hurt_grace_timer <= 0.0 and not self.is_ko)
                    for t in chain_party
                )
                if can_hit_any:
                    bm.tick_timer = bm.tick_interval
                    for t in chain_party:
                        if t == "player":
                            if self.hurt_grace_timer <= 0.0 and not self.is_ko:
                                dmg_roll = random.randint(bm.min_damage, bm.max_damage)
                                self._apply_player_damage(
                                    dmg_roll,
                                    f"{bm.owner_name}'s Chain Lightning",
                                    px,
                                    py,
                                    pz,
                                    monsters,
                                    events,
                                    verb="electrocuted",
                                    damage_type=bm.damage_type,
                                    player_effects=player_effects,
                                )
                        elif t.alive and not t.removed:
                            self._damage_party_ally(
                                t,
                                random.randint(bm.min_damage, bm.max_damage),
                                bm.damage_type,
                                f"{bm.owner_name}'s Chain Lightning",
                                owner.x,
                                owner.z,
                                events,
                                verb="electrocuted",
                                src=owner,
                            )
            if beam_ally is not None or not self.is_ko:
                alive_beams.append(bm)

    def _update_loot(self, currency, dt, px, py, pz, world, events):
        """Fly dropped items and coins along their arcs and collect the ones the player reaches."""
        # Update real dropped tomb-chest items using the exact same fountain-arc & floor-bounce physics as LootChest
        for drop in self.item_drops:
            if drop.picked_up:
                continue
            drop.age += dt
            if drop.landed:
                continue
            drop.vy -= 14.5 * dt
            nx = drop.x + drop.vx * dt
            nz = drop.z + drop.vz * dt
            nx, nz = world.resolve_collisions(nx, nz, player_radius=0.18)
            drop.x, drop.z = nx, nz
            drop.y += drop.vy * dt
            gy = world.sample_ground(drop.x, drop.z)[0] + 0.16
            if drop.y <= gy:
                drop.y = gy
                if not drop.bounced and abs(drop.vy) > 1.8:
                    drop.bounced = True
                    drop.vy = abs(drop.vy) * 0.36
                    drop.vx *= 0.45
                    drop.vz *= 0.45
                else:
                    drop.landed = True
                    drop.vy = 0.0
                    drop.vx = 0.0
                    drop.vz = 0.0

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
