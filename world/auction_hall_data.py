"""Engine-agnostic interior layout, collision and interaction zones for the Crownwatch Auction House hall.

A single warm timber-and-plaster salesroom: entry door on the south wall, gallery benches facing a rostrum where
Auctioneer Perrin Vale runs the block (`core/auction_house.py`), a lot board on the west wall and glass-topped
display plinths either side of the rostrum. The hall holds no state of its own; the auction window opens through
Perrin's compact menu exactly as the old stoop did.
"""
from __future__ import annotations

import math

from assets.npcs.townsfolk import TownsfolkNPC, make_hall_auctioneer, make_hall_regulars

HALL_HALF_X: float = 7.0
HALL_HALF_Z: float = 9.5
HALL_CEIL_Y: float = 14.6  # tall enough for the isometric-only camera

HALL_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -6.9, 0.0)
HALL_EXIT_POS: tuple[float, float] = (0.0, -8.7)
ROSTRUM_POS: tuple[float, float] = (0.0, 6.1)        # the front of the rostrum desk
AUCTIONEER_POS: tuple[float, float] = (0.0, 7.35)
BOARD_Z: float = 1.0                                   # the lot board on the west wall is centred here


class AuctionHallWorldData:
    """Walkable hall, bench/rostrum collision and the Auctioneer's interaction for the Auction House."""

    def __init__(self) -> None:
        self.name: str = "Crownwatch Auction House"
        self.exit_pos: tuple[float, float] = HALL_EXIT_POS
        self.auctioneer: TownsfolkNPC = make_hall_auctioneer(*AUCTIONEER_POS)
        self.npcs: list[TownsfolkNPC] = [self.auctioneer] + make_hall_regulars()
        # Gallery benches facing the rostrum: (cx, cz, half_w, half_d)
        self.benches: tuple[tuple[float, float, float, float], ...] = (
            (-2.5, -3.4, 1.55, 0.34),
            (2.5, -3.4, 1.55, 0.34),
            (-2.5, -0.9, 1.55, 0.34),
            (2.5, -0.9, 1.55, 0.34),
            (-2.5, 1.6, 1.55, 0.34),
            (2.5, 1.6, 1.55, 0.34),
        )
        # Display plinths flanking the rostrum: (cx, cz, half)
        self.plinths: tuple[tuple[float, float, float], ...] = ((-4.6, 6.6, 0.55), (4.6, 6.6, 0.55))
        # Solid AABBs: (min_x, max_x, min_z, max_z)
        self._aabbs: list[tuple[float, float, float, float]] = [
            (-1.35, 1.35, ROSTRUM_POS[1] - 0.15, ROSTRUM_POS[1] + 0.55),      # the rostrum desk
            # South exit-door standoff
            (-1.15, 1.15, -HALL_HALF_Z, -HALL_HALF_Z + 0.28),
        ]
        for cx, cz, hw, hd in self.benches:
            self._aabbs.append((cx - hw, cx + hw, cz - hd, cz + hd))
        for cx, cz, h in self.plinths:
            self._aabbs.append((cx - h, cx + h, cz - h, cz + h))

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
        for npc in self.npcs:                                   # stationary NPC bodies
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

    def find_nearby_npc(self, x: float, z: float, radius: float = 2.6) -> TownsfolkNPC | None:
        best: TownsfolkNPC | None = None
        best_d2 = radius * radius
        for npc in self.npcs:
            d2 = (x - npc.x) ** 2 + (z - npc.z) ** 2
            if d2 <= best_d2:
                best_d2, best = d2, npc
        return best

    def is_near_exit(self, x: float, z: float, radius: float = 2.0) -> bool:
        return math.hypot(x - self.exit_pos[0], z - self.exit_pos[1]) <= radius

    def is_near_board(self, x: float, z: float, radius: float = 1.9) -> bool:
        return math.hypot(x - (-HALL_HALF_X + 1.1), z - BOARD_Z) <= radius

    def camera_bounds_for_pos(self, x: float, y: float, z: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera inside the hall's walls and ceiling."""
        return (
            -HALL_HALF_X + 1.20,
            HALL_HALF_X - 1.20,
            -HALL_HALF_Z + 0.65,
            HALL_HALF_Z - 0.65,
            HALL_CEIL_Y - 0.45,
        )
