"""Engine-agnostic interior layout & collisions for the Sunken Bell-Shrine (ruined bell tower in Lantern Fen)."""
from __future__ import annotations

import math

# Intentionally oversized inside relative to the modest vine-draped exterior ruin!
BELL_SHRINE_HALF_X: float = 9.5
BELL_SHRINE_HALF_Z: float = 9.5
BELL_SHRINE_CEIL_Y: float = 12.5

BELL_SHRINE_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -7.2, 0.0)
BELL_SHRINE_EXIT_POS: tuple[float, float] = (0.0, -8.8)
BELL_SHRINE_ROPE_POS: tuple[float, float] = (0.0, 0.0)


class BellShrineWorldData:
    """Walkable oversized ruined bell-tower interior with shallow flooded corners, raised mossy
    flagstone walkways, soaring belfry scaffolding, and a colossal suspended bronze bell."""

    def __init__(self) -> None:
        self.name: str = "Sunken Bell-Shrine"
        self.exit_pos: tuple[float, float] = BELL_SHRINE_EXIT_POS
        self.rope_pos: tuple[float, float] = BELL_SHRINE_ROPE_POS
        self.bell_ring_count: int = 0

        # Solid AABBs: (min_x, max_x, min_z, max_z) for the 4 massive corner stone buttress piers
        # and north relic altar plinth (leaving central dais & walkways wide open)
        self._aabbs: list[tuple[float, float, float, float]] = [
            (-8.8, -6.2, -8.8, -6.2),
            (6.2, 8.8, -8.8, -6.2),
            (-8.8, -6.2, 6.2, 8.8),
            (6.2, 8.8, 6.2, 8.8),
            (-1.9, 1.9, 6.8, 8.8),  # North mossy lantern altar
        ]

    def sample_ground(self, x: float, z: float, current_y: float | None = None) -> tuple[float, bool]:
        # Raised central dais & cardinal flagstone walkways are dry; outer corner basins are shallow bog water
        on_walkway = abs(x) <= 2.35 or abs(z) <= 2.35 or (x * x + z * z) <= (3.6 * 3.6)
        if on_walkway:
            return 0.0, False
        return -0.14, True

    def resolve_collisions(
        self,
        x: float,
        z: float,
        player_radius: float = 0.36,
        y: float = 0.0,
    ) -> tuple[float, float]:
        r = player_radius
        x = max(-BELL_SHRINE_HALF_X + r, min(BELL_SHRINE_HALF_X - r, x))
        z = max(-BELL_SHRINE_HALF_Z + r, min(BELL_SHRINE_HALF_Z - r, z))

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
        return x, z

    def is_near_exit(self, px: float, pz: float, radius: float = 2.25) -> bool:
        dx = px - self.exit_pos[0]
        dz = pz - self.exit_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def is_near_bell_rope(self, px: float, pz: float, radius: float = 2.35) -> bool:
        dx = px - self.rope_pos[0]
        dz = pz - self.rope_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def camera_bounds_for_pos(self, px: float, py: float, pz: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera strictly inside the ruined bell-tower walls & soaring ceiling."""
        return (
            -BELL_SHRINE_HALF_X + 0.65,
            BELL_SHRINE_HALF_X - 0.65,
            -BELL_SHRINE_HALF_Z + 0.65,
            BELL_SHRINE_HALF_Z - 0.65,
            BELL_SHRINE_CEIL_Y - 0.55,
        )
