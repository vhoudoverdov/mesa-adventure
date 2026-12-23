"""Engine-agnostic interior layout, collision, and interaction zones for Crownwatch Library."""
from __future__ import annotations

import math

from assets.npcs.townsfolk import TownsfolkNPC, make_crownwatch_librarians

LIBRARY_HALF_X: float = 10.0
LIBRARY_HALF_Z: float = 16.0
LIBRARY_CEIL_Y: float = 16.4  # raised +10.0 for the isometric-only camera

LIBRARY_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -12.2, 0.0)
LIBRARY_EXIT_POS: tuple[float, float] = (0.0, -15.2)
LIBRARY_LECTERN_POS: tuple[float, float] = (0.0, 9.5)


class LibraryWorldData:
    """Walkable hall, bookshelf/table collision, and Chronicle Lectern trigger for Crownwatch Library."""

    def __init__(self) -> None:
        self.name: str = "Crownwatch Library"
        self.exit_pos: tuple[float, float] = LIBRARY_EXIT_POS
        self.lectern_pos: tuple[float, float] = LIBRARY_LECTERN_POS
        self.npcs: list[TownsfolkNPC] = make_crownwatch_librarians()
        # Reading tables flanking the long central aisle: (cx, cz, half_w, half_d)
        self.tables: tuple[tuple[float, float, float, float], ...] = (
            (-4.8, -8.8, 1.40, 0.72),
            (4.8, -8.8, 1.40, 0.72),
            (-4.8, -2.6, 1.40, 0.72),
            (4.8, -2.6, 1.40, 0.72),
            (-4.8, 3.6, 1.40, 0.72),
            (4.8, 3.6, 1.40, 0.72),
            (-4.8, 9.8, 1.40, 0.72),
            (4.8, 9.8, 1.40, 0.72),
        )
        # Solid AABBs: (min_x, max_x, min_z, max_z)
        self._aabbs: list[tuple[float, float, float, float]] = [
            # West & East floor-to-ceiling bookshelves
            (-LIBRARY_HALF_X, -LIBRARY_HALF_X + 1.05, -LIBRARY_HALF_Z, LIBRARY_HALF_Z),
            (LIBRARY_HALF_X - 1.05, LIBRARY_HALF_X, -LIBRARY_HALF_Z, LIBRARY_HALF_Z),
            # North bookshelves flanking central stained-glass window
            (-LIBRARY_HALF_X, -2.2, LIBRARY_HALF_Z - 1.05, LIBRARY_HALF_Z),
            (2.2, LIBRARY_HALF_X, LIBRARY_HALF_Z - 1.05, LIBRARY_HALF_Z),
            # Central Chronicle Lectern pedestal + flanking brass candle stands
            (LIBRARY_LECTERN_POS[0] - 0.72, LIBRARY_LECTERN_POS[0] + 0.72, LIBRARY_LECTERN_POS[1] - 0.55, LIBRARY_LECTERN_POS[1] + 0.55),
            (-1.47, -1.03, LIBRARY_LECTERN_POS[1] - 0.22, LIBRARY_LECTERN_POS[1] + 0.22),
            (1.03, 1.47, LIBRARY_LECTERN_POS[1] - 0.22, LIBRARY_LECTERN_POS[1] + 0.22),
            # South exit-door standoff
            (-1.20, 1.20, -LIBRARY_HALF_Z, -LIBRARY_HALF_Z + 0.28),
        ]
        for tx, tz, hw, hd in self.tables:
            self._aabbs.append((tx - hw, tx + hw, tz - hd, tz + hd))
            # Study benches flanking each reading table
            for sgn in (-1.0, 1.0):
                bz = tz + sgn * (hd + 0.34)
                self._aabbs.append((tx - hw * 0.85, tx + hw * 0.85, bz - 0.18, bz + 0.18))

    def sample_ground(self, x: float, z: float, current_y: float | None = None) -> tuple[float, bool]:
        return 0.0, False

    def resolve_collisions(
        self,
        x: float,
        z: float,
        player_radius: float = 0.36,
        y: float = 0.0,
    ) -> tuple[float, float]:
        r = player_radius
        x = max(-LIBRARY_HALF_X + r, min(LIBRARY_HALF_X - r, x))
        z = max(-LIBRARY_HALF_Z + r, min(LIBRARY_HALF_Z - r, z))

        for min_x, max_x, min_z, max_z in self._aabbs:
            cx = max(min_x, min(max_x, x))
            cz = max(min_z, min(max_z, z))
            dx = x - cx
            dz = z - cz
            d2 = dx * dx + dz * dz
            if d2 < r * r:
                if d2 > 1e-8:
                    d = math.sqrt(d2)
                    push = r - d
                    x += (dx / d) * push
                    z += (dz / d) * push
                else:
                    # Inside box: push along shallowest axis
                    pen_l = abs(x - min_x)
                    pen_r = abs(max_x - x)
                    pen_b = abs(z - min_z)
                    pen_t = abs(max_z - z)
                    m = min(pen_l, pen_r, pen_b, pen_t)
                    if m == pen_l:
                        x = min_x - r
                    elif m == pen_r:
                        x = max_x + r
                    elif m == pen_b:
                        z = min_z - r
                    else:
                        z = max_z + r
        # Stationary Townsfolk NPC body colliders
        for npc in self.npcs:
            dx = x - npc.x
            dz = z - npc.z
            min_d = r + 0.36
            d2 = dx * dx + dz * dz
            if d2 < min_d * min_d:
                if d2 > 1e-8:
                    d = math.sqrt(d2)
                    push = min_d - d
                    x += (dx / d) * push
                    z += (dz / d) * push
                else:
                    z -= min_d

        x = max(-LIBRARY_HALF_X + r, min(LIBRARY_HALF_X - r, x))
        z = max(-LIBRARY_HALF_Z + r, min(LIBRARY_HALF_Z - r, z))
        return x, z

    def find_nearby_npc(self, x: float, z: float, radius: float = 2.6) -> TownsfolkNPC | None:
        best: TownsfolkNPC | None = None
        best_d2 = radius * radius
        for npc in self.npcs:
            d2 = (x - npc.x) ** 2 + (z - npc.z) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = npc
        return best

    def is_near_exit(self, x: float, z: float, radius: float = 2.0) -> bool:
        return math.hypot(x - self.exit_pos[0], z - self.exit_pos[1]) <= radius

    def is_near_chronicle_lectern(self, x: float, z: float, radius: float = 2.4) -> bool:
        return math.hypot(x - self.lectern_pos[0], z - self.lectern_pos[1]) <= radius

    def camera_bounds_for_pos(self, x: float, y: float, z: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera inside the library walls, bookshelves, and ceiling (zero wall clipping!)."""
        return (
            -LIBRARY_HALF_X + 1.20,
            LIBRARY_HALF_X - 1.20,
            -LIBRARY_HALF_Z + 0.65,
            LIBRARY_HALF_Z - 0.65,
            LIBRARY_CEIL_Y - 0.45,
        )
