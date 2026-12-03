"""Breakable Metal Loot Chest (`LootChest`) and `LootDropItem` physics."""
from __future__ import annotations

import math
from dataclasses import dataclass

from assets.monsters.base import Monster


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
        self.dropped_loot: list[LootDropItem] = []

    @property
    def species_id(self) -> str:
        return "loot_chest"

    @property
    def name(self) -> str:
        if self.special_item == "tomb_compass":
            return "Compass Chest"
        return "Metal Loot Chest"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 0.0

    @property
    def wander_speed(self) -> float:
        return 0.0

    @property
    def attack_damage(self) -> int:
        return 0

    @property
    def collision_radius(self) -> float:
        return 0.72

    def take_damage(
        self,
        amount: int,
        from_x: float,
        from_z: float,
        knockback: float = 0.0,
    ) -> tuple[int, bool]:
        """Shatter the chest on first hit and spawn a fountain of random treasure drops!"""
        actual, killed = super().take_damage(amount, from_x, from_z, knockback=0.0)
        self.vx = 0.0
        self.vz = 0.0
        if killed and not self.dropped_loot:
            if self.special_item == "tomb_compass":
                kinds = ["compass", "gold", "sapphire", "gold"]
            else:
                n_items = self._rng.randint(8, 11)
                guaranteed = ["sword", "gold", "ruby", "emerald", "chalice"]
                kinds = list(guaranteed) + [self._rng.choice(_LOOT_KINDS) for _ in range(max(0, n_items - len(guaranteed)))]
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
