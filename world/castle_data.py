"""Engine-agnostic interior layout, collision, and exit trigger for Crownwatch Castle.

Intentionally oversized relative to the compact overworld castle exterior (in the same vein as the
Sunken Bell-Shrine and Hollow Tree Fortress). Currently a clean blank stone hall placeholder ready
for future castle interior expansion.
"""
from __future__ import annotations

CASTLE_HALF_X: float = 16.0
CASTLE_HALF_Z: float = 18.0
CASTLE_CEIL_Y: float = 19.2  # raised +10.0 for the isometric-only camera

CASTLE_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -14.2, 0.0)
CASTLE_EXIT_POS: tuple[float, float] = (0.0, -17.1)


class CastleWorldData:
    """Walkable blank stone chamber inside Crownwatch Castle with boundary collision and exit trigger."""

    def __init__(self) -> None:
        self.name: str = "Crownwatch Castle"
        self.exit_pos: tuple[float, float] = CASTLE_EXIT_POS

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
        x = max(-CASTLE_HALF_X + r, min(CASTLE_HALF_X - r, x))
        z = max(-CASTLE_HALF_Z + r, min(CASTLE_HALF_Z - r, z))
        return x, z

    def is_near_exit(self, px: float, pz: float, radius: float = 2.35) -> bool:
        dx = px - self.exit_pos[0]
        dz = pz - self.exit_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def camera_bounds_for_pos(self, px: float, py: float, pz: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera strictly inside Crownwatch Castle walls & ceiling."""
        return (
            -CASTLE_HALF_X + 0.65,
            CASTLE_HALF_X - 0.65,
            -CASTLE_HALF_Z + 0.65,
            CASTLE_HALF_Z - 0.65,
            CASTLE_CEIL_Y - 0.45,
        )
