"""Breakable & Locked Metal Loot Chests (`LootChest`), generalized `ChestTrap`, and `LootDropItem` physics."""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from assets.monsters.base import Monster


@dataclass(frozen=True)
class TrapSpellStep:
    """One spell step executed by a `ChestTrap`, cast centered on the chest."""

    spell_id: str
    delay_s: float = 0.0
    radius_override: float | None = None


@dataclass(frozen=True)
class ChestTrap:
    """Generalized spell-casting trap attached to a locked `LootChest`."""

    trap_id: str
    name: str
    steps: tuple[TrapSpellStep, ...]


DEFAULT_LOCKED_CHEST_TRAP: ChestTrap = ChestTrap(
    trap_id="chrono_nova_trap",
    name="Chrono-Nova Trap",
    steps=(
        TrapSpellStep(spell_id="archmage_stop", delay_s=0.0, radius_override=7.5),
        TrapSpellStep(spell_id="archmage_nova", delay_s=0.65, radius_override=5.5),
    ),
)

_DEFAULT_TRAP_SENTINEL = object()


@dataclass
class LootDropItem:
    """Visual treasure item that pops out of a broken LootChest onto the floor."""

    kind: str  # "sword" | "gold" | "ruby" | "emerald" | "sapphire" | "amethyst" | "chalice" | "relic"
    vx: float
    vy: float
    vz: float
    spin_speed: float
    x: float = 0.0
    y: float = 0.5
    z: float = 0.0
    landed: bool = False
    bounced: bool = False


_LOOT_KINDS: tuple[str, ...] = (
    "gold",
    "gold",
    "ruby",
    "emerald",
    "sapphire",
    "amethyst",
    "sword",
    "chalice",
    "relic",
)


class LootChest(Monster):
    """Heavy iron-bound treasure chest tucked away in forgotten chambers—shatter it to spill out glittering loot."""

    family: str = "destructible"

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
        special_item: str | None = None,
        is_locked: bool = False,
        trap: ChestTrap | None | object = _DEFAULT_TRAP_SENTINEL,
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="passive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.special_item: str | None = special_item
        self.is_locked: bool = bool(is_locked)
        self.was_locked: bool = bool(is_locked)
        if trap is _DEFAULT_TRAP_SENTINEL:
            self.trap: ChestTrap | None = DEFAULT_LOCKED_CHEST_TRAP if self.is_locked else None
        else:
            self.trap = trap  # type: ignore[assignment]
        self.trap_active: bool = False
        self.trap_sprung_count: int = 0
        self.locked_clink_timer: float = 0.0
        self.dropped_loot: list[LootDropItem] = []

    @property
    def species_id(self) -> str:
        return "loot_chest"

    @property
    def name(self) -> str:
        if self.is_locked or self.was_locked:
            return "Locked Loot Chest"
        return "Metal Loot Chest"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 0.0 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 0.0

    @property
    def attack_damage(self) -> int:
        return 0

    @property
    def collision_radius(self) -> float:
        return 0.72

    def _spill_visual_loot(self) -> None:
        """Spawn the celebratory fountain of 8-11 3D visual treasure pieces."""
        if self.dropped_loot:
            return
        n_items = self._rng.randint(8, 11)
        guaranteed = ["sword", "gold", "ruby", "emerald", "chalice"]
        kinds = list(guaranteed) + [
            self._rng.choice(_LOOT_KINDS) for _ in range(max(0, n_items - len(guaranteed)))
        ]
        self._rng.shuffle(kinds)
        for idx, kind in enumerate(kinds):
            base_ang = (2.0 * math.pi * idx) / len(kinds) + self._rng.uniform(-0.28, 0.28)
            spd = self._rng.uniform(1.65, 3.15)
            self.dropped_loot.append(
                LootDropItem(
                    kind=kind,
                    vx=math.cos(base_ang) * spd,
                    vy=self._rng.uniform(4.2, 6.4),
                    vz=math.sin(base_ang) * spd,
                    spin_speed=self._rng.uniform(95.0, 210.0),
                    x=self.x,
                    y=self.y + 0.55,
                    z=self.z,
                )
            )

    def unlock_and_open(self) -> bool:
        """Pick the lock, disarm any remaining trap, pop the lid open, and spill visual loot."""
        if not self.alive:
            return False
        self.is_locked = False
        self.trap = None
        self.trap_active = False
        self.hp = 0
        self.vx = 0.0
        self.vz = 0.0
        self._spill_visual_loot()
        return True

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 0.0,
    ) -> tuple[int, bool]:
        """Shatter breakable chests on first hit; locked chests cannot be broken or damaged!"""
        if self.is_locked:
            self.vx = 0.0
            self.vz = 0.0
            self.locked_clink_timer = 0.24
            return 0, False
        actual, killed = super().take_damage(amount, from_x, from_z, knockback=0.0)
        self.vx = 0.0
        self.vz = 0.0
        if killed:
            self._spill_visual_loot()
        return actual, killed

    def update_ai(
        self,
        dt: float,
        px: float,
        pz: float,
        world,
        player_alive: bool = True,
    ) -> int:
        """Chest never moves or attacks; once broken, simulates bouncing loot drops settling on the floor."""
        dt = min(dt, 0.05)
        if self.hit_flash_timer > 0.0:
            self.hit_flash_timer = max(0.0, self.hit_flash_timer - dt)
        if self.locked_clink_timer > 0.0:
            self.locked_clink_timer = max(0.0, self.locked_clink_timer - dt)

        if not self.alive:
            self.death_timer += dt
            for item in self.dropped_loot:
                if item.landed:
                    continue
                item.vy -= 14.5 * dt
                nx = item.x + item.vx * dt
                nz = item.z + item.vz * dt
                nx, nz = world.resolve_collisions(nx, nz, player_radius=0.18)
                item.x, item.z = nx, nz
                item.y += item.vy * dt
                gy = world.sample_ground(item.x, item.z)[0] + 0.14
                if item.y <= gy:
                    item.y = gy
                    if not item.bounced and abs(item.vy) > 1.8:
                        item.bounced = True
                        item.vy = abs(item.vy) * 0.36
                        item.vx *= 0.45
                        item.vz *= 0.45
                    else:
                        item.vy = 0.0
                        item.vx = 0.0
                        item.vz = 0.0
                        item.landed = True
        return 0


def find_nearby_locked_chest(
    px: float,
    pz: float,
    monsters: Sequence[Monster] | None,
    *,
    radius: float = 3.2,
) -> LootChest | None:
    """Return the closest intact locked `LootChest` within `radius` of `(px, pz)`, or `None`."""
    if not monsters:
        return None
    best: LootChest | None = None
    best_d2 = radius * radius
    for m in monsters:
        if not isinstance(m, LootChest) or not m.alive or m.removed or not m.is_locked:
            continue
        d2 = (m.x - px) ** 2 + (m.z - pz) ** 2
        if d2 <= best_d2:
            best_d2 = d2
            best = m
    return best
