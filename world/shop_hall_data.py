"""Engine-agnostic layout, collision and interaction for the four specialty shop interiors (tailor, tanner,
trapper's lodge, Deepforge) and the Crownwatch Bank.

One small room per shop: south door, a counter across the middle with the shopkeeper behind it, display racks along
the side walls. The room holds no state of its own; `[F]` on the shopkeeper opens the normal merchant dialog, so the
shelf, purse and prices come from the vendor's profile (`assets/npcs/vendors.py`). In the bank it opens the banker's menu.
"""
from __future__ import annotations

import math

from assets.npcs.townsfolk import TownsfolkNPC
from world.shop_sites import ShopSite
from world.hall_collision import resolve_hall_collisions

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
        # The bank's counter runs wall to wall, so nobody walks round it to the teller's side and the vault.
        bank = site.service == "bank"
        self.counter_half_x: float = HALL_HALF_X if bank else COUNTER_HALF[0]
        rear_z = 4.1 if bank else 3.6                      # the bank's rear cabinets stand clear of the long counter
        # Display racks along the side walls: (cx, cz, half_x, half_z)
        self.racks: tuple[tuple[float, float, float, float], ...] = (
            (-HALL_HALF_X + 0.55, -1.0, 0.45, 1.6),
            (HALL_HALF_X - 0.55, -1.0, 0.45, 1.6),
            (-HALL_HALF_X + 0.55, rear_z, 0.45, 1.3),
            (HALL_HALF_X - 0.55, rear_z, 0.45, 1.3),
        )
        self._aabbs: list[tuple[float, float, float, float]] = [
            (-self.counter_half_x, self.counter_half_x, COUNTER_Z - COUNTER_HALF[1], COUNTER_Z + COUNTER_HALF[1]),
            # South exit-door standoff so players stop at the closed door face before pressing [F]
            (-1.10, 1.10, -HALL_HALF_Z, -HALL_HALF_Z + 0.26),
        ]
        for cx, cz, hx, hz in self.racks:
            self._aabbs.append((cx - hx, cx + hx, cz - hz, cz + hz))
        theme = getattr(site, "theme", "")
        if theme == "forge":
            self._aabbs.extend([
                (-3.98, -3.12, -5.06, -3.42),                      # SW anvil & stone plinth
                (-2.81, -2.09, -5.01, -4.29),                      # SW quench barrel
                (HALL_HALF_X - 1.95, HALL_HALF_X - 0.45, -5.58, -4.12),  # SE molten forge hearth
            ])
        elif theme == "lodge":
            self._aabbs.extend([
                (HALL_HALF_X - 1.00, HALL_HALF_X, 4.95, 6.15),     # NE stone fireplace
                (-4.08, -3.12, -HALL_HALF_Z + 0.69, -HALL_HALF_Z + 1.21),  # SW firewood stack
                (3.16, 4.04, -HALL_HALF_Z + 0.36, -HALL_HALF_Z + 1.74),    # SE rolled fur rugs
            ])
        elif theme == "tudor_leather":
            self._aabbs.extend([
                (-4.08, -2.92, -HALL_HALF_Z + 0.74, -HALL_HALF_Z + 1.36),  # SW saddle horse
                (3.19, 4.01, -HALL_HALF_Z + 0.54, -HALL_HALF_Z + 1.36),    # SE tanning barrel
            ])
        elif theme == "bank":
            self._aabbs.extend([
                (-4.20, -3.00, -HALL_HALF_Z + 0.50, -HALL_HALF_Z + 1.30),  # SW iron-bound strongbox
                (3.00, 4.20, -HALL_HALF_Z + 0.55, -HALL_HALF_Z + 1.15),    # SE waiting bench
            ])
        else:  # tudor_cloth
            for side in (-1.0, 1.0):
                bx, bz = side * 3.6, -HALL_HALF_Z + 0.85
                self._aabbs.append((bx - 0.47, bx + 0.47, bz - 0.47, bz + 0.47))

    def sample_ground(self, x: float, z: float, current_y: float | None = None) -> tuple[float, bool]:
        return 0.0, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.36, y: float = 0.0) -> tuple[float, float]:
        """Keep a circle of `player_radius` inside the hall and out of its furniture and townsfolk."""
        return resolve_hall_collisions(x, z, player_radius, HALL_HALF_X, HALL_HALF_Z, self._aabbs, self.npcs)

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
