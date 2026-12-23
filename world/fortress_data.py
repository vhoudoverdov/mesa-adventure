"""Engine-agnostic interior layout, collision, treasure chest & explorer notes for Hollow Tree Fortress."""
from __future__ import annotations

import math

FORTRESS_HALF_X: float = 7.4
FORTRESS_HALF_Z: float = 9.0
FORTRESS_CEIL_Y: float = 15.4  # raised +10.0 for the isometric-only camera

FORTRESS_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -6.4, 0.0)
FORTRESS_EXIT_POS: tuple[float, float] = (0.0, -8.3)
FORTRESS_CHEST_POS: tuple[float, float] = (0.0, 5.8)
FORTRESS_NOTES_BOARD_POS: tuple[float, float] = (-5.6, 1.8)
FORTRESS_FENCE_POS: tuple[float, float] = (0.0, 1.8)    # the Greenwood Fence, mid-room on the rug between the door and the chest (night only)


class FortressWorldData:
    """Walkable hollow-tree hideout interior with a Forestmen treasure chest and pinned explorer notes."""

    def __init__(self) -> None:
        self.name: str = "Hollow Tree Fortress"
        self.exit_pos: tuple[float, float] = FORTRESS_EXIT_POS
        self.chest_pos: tuple[float, float] = FORTRESS_CHEST_POS
        self.notes_board_pos: tuple[float, float] = FORTRESS_NOTES_BOARD_POS
        self.chest_looted: bool = False
        self.fence_pos: tuple[float, float] = FORTRESS_FENCE_POS
        # Set each frame by `main.py` from the clock: the thieves are present only at night.
        self.fence_open: bool = False

        # Solid AABBs: (min_x, max_x, min_z, max_z)
        self._aabbs: list[tuple[float, float, float, float]] = [
            # North root dais + treasure chest
            (-1.45, 1.45, 5.05, 6.75),
            # East woodland planning table & mapmaker's stool
            (3.4, 5.8, -1.2, 2.2),
            (2.55, 3.25, 0.15, 0.85),
            # Corner supply barrels (North & South)
            (-6.8, -5.2, 5.8, 7.6),
            (5.2, 6.8, 5.8, 7.6),
            (-6.5, -5.1, -7.2, -5.8),
            (5.1, 6.5, -7.2, -5.8),
            # 6 perimeter tree-root buttresses
            (-7.4, -6.5, -4.4, -3.2),
            (-7.4, -6.5, 2.8, 4.0),
            (6.5, 7.4, -4.4, -3.2),
            (6.5, 7.4, 2.8, 4.0),
            (-4.2, -3.0, 8.1, 9.0),
            (3.0, 4.2, 8.1, 9.0),
            # South exit-door standoff so players stop at the closed door slab before pressing [F]
            (-1.20, 1.20, -9.0, -8.72),
        ]
        # Night-only Greenwood Fence colliders (crate table + 3 thieves) active when `fence_open` is True
        self._fence_aabbs: tuple[tuple[float, float, float, float], ...] = (
            (-1.55, 1.55, 2.70, 3.70),
            (-1.35, -0.65, 1.15, 1.85),
            (-0.35, 0.35, 1.45, 2.15),
            (0.65, 1.35, 1.15, 1.85),
        )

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
        x = max(-FORTRESS_HALF_X + r, min(FORTRESS_HALF_X - r, x))
        z = max(-FORTRESS_HALF_Z + r, min(FORTRESS_HALF_Z - r, z))

        active_aabbs = self._aabbs + (list(self._fence_aabbs) if self.fence_open else [])
        for min_x, max_x, min_z, max_z in active_aabbs:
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
        x = max(-FORTRESS_HALF_X + r, min(FORTRESS_HALF_X - r, x))
        z = max(-FORTRESS_HALF_Z + r, min(FORTRESS_HALF_Z - r, z))
        return x, z

    def is_near_exit(self, px: float, pz: float, radius: float = 2.15) -> bool:
        dx = px - self.exit_pos[0]
        dz = pz - self.exit_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def is_near_chest(self, px: float, pz: float, radius: float = 2.65) -> bool:
        dx = px - self.chest_pos[0]
        dz = pz - self.chest_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def is_near_fence(self, px: float, pz: float, radius: float = 2.6) -> bool:
        dx = px - self.fence_pos[0]
        dz = pz - self.fence_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def is_near_notes_board(self, px: float, pz: float, radius: float = 2.85) -> bool:
        dx = px - self.notes_board_pos[0]
        dz = pz - self.notes_board_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def camera_bounds_for_pos(self, px: float, py: float, pz: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera strictly inside Hollow Tree Fortress walls & ceiling."""
        return (
            -FORTRESS_HALF_X + 0.65,
            FORTRESS_HALF_X - 0.65,
            -FORTRESS_HALF_Z + 0.65,
            FORTRESS_HALF_Z - 0.65,
            FORTRESS_CEIL_Y - 0.45,
        )
