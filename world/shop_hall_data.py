"""Engine-agnostic layout, collision and interaction for the four specialty shop interiors (tailor, tanner,
trapper's lodge, Deepforge).

One small room per shop: south door, a counter across the middle with the shopkeeper behind it, display racks along
the side walls. The room holds no state of its own; `[F]` on the shopkeeper opens the normal merchant dialog, so the
shelf, purse and prices come from the vendor's profile (`assets/npcs/vendors.py`).
"""
from __future__ import annotations

import math

from assets.npcs.townsfolk import TownsfolkNPC
from world.shop_sites import ShopSite

HALL_HALF_X: float = 5.2
HALL_HALF_Z: float = 6.2
HALL_CEIL_Y: float = 13.0  # tall enough for the isometric-only camera
HALL_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -4.6, 0.0)
HALL_EXIT_POS: tuple[float, float] = (0.0, -5.7)
COUNTER_Z: float = 2.2
COUNTER_HALF: tuple[float, float] = (2.6, 0.45)


class ShopHallWorldData:
    """Walkable shop room, counter/rack collision and the shopkeeper interaction."""

    def __init__(self, site: ShopSite, keeper: TownsfolkNPC) -> None:
        self.site = site
        self.name: str = site.name
        self.exit_pos: tuple[float, float] = HALL_EXIT_POS
        self.keeper: TownsfolkNPC = keeper
        self.npcs: list[TownsfolkNPC] = [keeper]
        # Display racks along the side walls: (cx, cz, half_x, half_z)
        self.racks: tuple[tuple[float, float, float, float], ...] = (
            (-HALL_HALF_X + 0.55, -1.0, 0.45, 1.6),
            (HALL_HALF_X - 0.55, -1.0, 0.45, 1.6),
            (-HALL_HALF_X + 0.55, 3.6, 0.45, 1.3),
            (HALL_HALF_X - 0.55, 3.6, 0.45, 1.3),
        )
        self._aabbs: list[tuple[float, float, float, float]] = [
            (-COUNTER_HALF[0], COUNTER_HALF[0], COUNTER_Z - COUNTER_HALF[1], COUNTER_Z + COUNTER_HALF[1]),
        ]
        for cx, cz, hx, hz in self.racks:
            self._aabbs.append((cx - hx, cx + hx, cz - hz, cz + hz))

    def sample_ground(self, x: float, z: float, current_y: float | None = None) -> tuple[float, bool]:
        return 0.0, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.36, y: float = 0.0) -> tuple[float, float]:
        r = player_radius
        x = max(-HALL_HALF_X + r, min(HALL_HALF_X - r, x))
        z = max(-HALL_HALF_Z + r, min(HALL_HALF_Z - r, z))
        for min_x, max_x, min_z, max_z in self._aabbs:
            cx = max(min_x, min(max_x, x))
            cz = max(min_z, min(max_z, z))
            dx, dz = x - cx, z - cz
            d2 = dx * dx + dz * dz
            if d2 < r * r:
                if d2 > 1e-8:
                    d = math.sqrt(d2)
                    x += (dx / d) * (r - d)
                    z += (dz / d) * (r - d)
                else:
                    pens = (abs(x - min_x), abs(max_x - x), abs(z - min_z), abs(max_z - z))
                    m = min(pens)
                    if m == pens[0]:
                        x = min_x - r
                    elif m == pens[1]:
                        x = max_x + r
                    elif m == pens[2]:
                        z = min_z - r
                    else:
                        z = max_z + r
        for npc in self.npcs:
            dx, dz = x - npc.x, z - npc.z
            min_d = r + 0.36
            d2 = dx * dx + dz * dz
            if d2 < min_d * min_d:
                if d2 > 1e-8:
                    d = math.sqrt(d2)
                    x += (dx / d) * (min_d - d)
                    z += (dz / d) * (min_d - d)
                else:
                    z -= min_d
        x = max(-HALL_HALF_X + r, min(HALL_HALF_X - r, x))
        z = max(-HALL_HALF_Z + r, min(HALL_HALF_Z - r, z))
        return x, z

    def find_nearby_npc(self, x: float, z: float, radius: float = 2.9) -> TownsfolkNPC | None:
        best: TownsfolkNPC | None = None
        best_d2 = radius * radius
        for npc in self.npcs:
            d2 = (x - npc.x) ** 2 + (z - npc.z) ** 2
            if d2 <= best_d2:
                best_d2, best = d2, npc
        return best

    def is_near_exit(self, x: float, z: float, radius: float = 1.9) -> bool:
        return math.hypot(x - self.exit_pos[0], z - self.exit_pos[1]) <= radius

    def camera_bounds_for_pos(self, x: float, y: float, z: float) -> tuple[float, float, float, float, float]:
        return (
            -HALL_HALF_X + 1.20,
            HALL_HALF_X - 1.20,
            -HALL_HALF_Z + 0.65,
            HALL_HALF_Z - 0.65,
            HALL_CEIL_Y - 0.45,
        )
