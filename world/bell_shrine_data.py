"""Engine-agnostic interior layout, collisions & shaft elevator state for the Sunken Bell-Shrine."""
from __future__ import annotations

import math

from world.elevator import ElevatorPlatformSpec

# Intentionally oversized inside relative to the modest vine-draped exterior ruin!
BELL_SHRINE_HALF_X: float = 9.5
BELL_SHRINE_HALF_Z: float = 9.5
BELL_SHRINE_CEIL_Y: float = 22.5  # raised +10.0 for the isometric-only camera
BELL_SHRINE_ELEVATOR_DURATION: float = 20.0

BELL_SHRINE_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -7.2, 0.0)
BELL_SHRINE_EXIT_POS: tuple[float, float] = (0.0, -8.8)
BELL_SHRINE_ROPE_POS: tuple[float, float] = (0.0, 0.0)
BELL_SHRINE_FANE_PORTAL_POS: tuple[float, float] = (0.0, 8.0)
BELL_SHRINE_FANE_RETURN_SPAWN: tuple[float, float, float] = (0.0, 5.8, 180.0)


class BellShrineWorldData:
    """Two-tier ruined bell-tower interior:
    - `level == "upper"`: Sunken Bell-Shrine Belfry (flooded corners, colossal overhead bell & rope)
    - `level == "lower"`: Sunken Undercroft (subterranean root-choked crypt beneath the marsh)
    Pulling the bell rope activates the bare central stone dais as a rudimentary vertical shaft
    elevator carrying the player smoothly between the two chambers."""

    def __init__(self) -> None:
        self.name: str = "Sunken Bell-Shrine"
        self.exit_pos: tuple[float, float] = BELL_SHRINE_EXIT_POS
        self.rope_pos: tuple[float, float] = BELL_SHRINE_ROPE_POS
        self.bell_ring_count: int = 0

        # Vertical shaft elevator state & generalized passenger platform
        self.elevator_platform: ElevatorPlatformSpec = ElevatorPlatformSpec(
            center_x=0.0,
            center_z=0.0,
            half_width=1.95,
            half_depth=1.95,
            platform_y=0.06,
            board_margin=0.45,
        )
        self.level: str = "upper"          # "upper" | "lower"
        self.elevator_state: str = "idle"  # "idle" | "descending" | "ascending"
        self.elevator_timer: float = 0.0
        self._swapped_midway: bool = False

        # Upper belfry AABBs: 4 corner buttress piers + north altar + lantern posts + south door jambs/standoff
        self._upper_aabbs: list[tuple[float, float, float, float]] = [
            (-8.8, -6.2, -8.8, -6.2),
            (6.2, 8.8, -8.8, -6.2),
            (-8.8, -6.2, 6.2, 8.8),
            (6.2, 8.8, 6.2, 8.8),
            (-1.9, 1.9, 6.8, 8.8),
            (-2.56, -2.24, -BELL_SHRINE_HALF_Z + 1.04, -BELL_SHRINE_HALF_Z + 1.36),
            (2.24, 2.56, -BELL_SHRINE_HALF_Z + 1.04, -BELL_SHRINE_HALF_Z + 1.36),
            (-1.98, -1.32, -BELL_SHRINE_HALF_Z, -BELL_SHRINE_HALF_Z + 0.52),
            (1.32, 1.98, -BELL_SHRINE_HALF_Z, -BELL_SHRINE_HALF_Z + 0.52),
            (-1.32, 1.32, -BELL_SHRINE_HALF_Z, -BELL_SHRINE_HALF_Z + 0.26),
        ]
        # Lower Undercroft AABBs: 4 gnarled root-bound cistern piers + 2 half-buried sunken bells + portal jambs
        self._lower_aabbs: list[tuple[float, float, float, float]] = [
            (-8.6, -5.8, -8.6, -5.8),
            (5.8, 8.6, -8.6, -5.8),
            (-8.6, -5.8, 5.8, 8.6),
            (5.8, 8.6, 5.8, 8.6),
            (-6.6, -4.4, -1.1, 1.1),
            (4.4, 6.6, -1.1, 1.1),
            (-1.98, -1.32, BELL_SHRINE_HALF_Z - 0.60, BELL_SHRINE_HALF_Z),
            (1.32, 1.98, BELL_SHRINE_HALF_Z - 0.60, BELL_SHRINE_HALF_Z),
            (-1.32, 1.32, BELL_SHRINE_HALF_Z - 0.28, BELL_SHRINE_HALF_Z),
        ]

    @property
    def is_riding_elevator(self) -> bool:
        return self.elevator_state != "idle"

    @property
    def elevator_progress(self) -> float:
        if not self.is_riding_elevator:
            return 0.0
        return max(0.0, min(1.0, self.elevator_timer / BELL_SHRINE_ELEVATOR_DURATION))

    def reset_to_upper(self) -> None:
        self.level = "upper"
        self.elevator_state = "idle"
        self.elevator_timer = 0.0
        self._swapped_midway = False

    def start_elevator(self, player=None, companions=None) -> str | None:
        """Begin descending from upper belfry or ascending from lower undercroft, snapping passengers aboard."""
        if self.is_riding_elevator:
            return None
        self.elevator_state = "descending" if self.level == "upper" else "ascending"
        self.elevator_timer = 0.0
        self._swapped_midway = False
        if player is not None or companions is not None:
            self.elevator_platform.snap_passengers(player=player, companions=companions)
        return self.elevator_state

    def tick_elevator(self, dt: float) -> str | None:
        """Advance shaft ride; swaps active chamber at midpoint and returns arrival event when done."""
        if not self.is_riding_elevator:
            return None
        self.elevator_timer += max(0.0, dt)
        prog = self.elevator_timer / BELL_SHRINE_ELEVATOR_DURATION
        if prog >= 0.50 and not self._swapped_midway:
            self._swapped_midway = True
            self.level = "lower" if self.elevator_state == "descending" else "upper"
        if prog >= 1.0:
            arrived = "arrived_lower" if self.elevator_state == "descending" else "arrived_upper"
            self.elevator_state = "idle"
            self.elevator_timer = 0.0
            self._swapped_midway = False
            return arrived
        return None

    def sample_ground(self, x: float, z: float, current_y: float | None = None) -> tuple[float, bool]:
        if self.is_riding_elevator:
            return 0.06, False
        if self.level == "lower":
            # Central stone elevator dais & dry north/south causeway; outer crypt is shallow stagnant water
            on_dry = (x * x + z * z) <= (3.4 * 3.4) or abs(x) <= 2.1
            return (0.0, False) if on_dry else (-0.14, True)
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
        if self.is_riding_elevator:
            # Keep passengers safely atop the bare stone elevator slab while riding the vertical shaft
            return self.elevator_platform.clamp_point(x, z, radius=r)

        x = max(-BELL_SHRINE_HALF_X + r, min(BELL_SHRINE_HALF_X - r, x))
        z = max(-BELL_SHRINE_HALF_Z + r, min(BELL_SHRINE_HALF_Z - r, z))

        aabbs = self._lower_aabbs if self.level == "lower" else self._upper_aabbs
        for min_x, max_x, min_z, max_z in aabbs:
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
        x = max(-BELL_SHRINE_HALF_X + r, min(BELL_SHRINE_HALF_X - r, x))
        z = max(-BELL_SHRINE_HALF_Z + r, min(BELL_SHRINE_HALF_Z - r, z))
        return x, z

    def is_near_exit(self, px: float, pz: float, radius: float = 2.25) -> bool:
        if self.level != "upper" or self.is_riding_elevator:
            return False
        dx = px - self.exit_pos[0]
        dz = pz - self.exit_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def is_near_bell_rope(self, px: float, pz: float, radius: float = 2.35) -> bool:
        if self.is_riding_elevator:
            return False
        dx = px - self.rope_pos[0]
        dz = pz - self.rope_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def is_near_fane_entrance(self, px: float, pz: float, radius: float = 2.65) -> bool:
        if self.level != "lower" or self.is_riding_elevator:
            return False
        dx = px - BELL_SHRINE_FANE_PORTAL_POS[0]
        dz = pz - BELL_SHRINE_FANE_PORTAL_POS[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def camera_bounds_for_pos(self, px: float, py: float, pz: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera strictly inside the active chamber or descending vertical shaft."""
        if self.is_riding_elevator:
            return (-2.65, 2.65, -2.65, 2.65, 6.2)
        return (
            -BELL_SHRINE_HALF_X + 0.65,
            BELL_SHRINE_HALF_X - 0.65,
            -BELL_SHRINE_HALF_Z + 0.65,
            BELL_SHRINE_HALF_Z - 0.65,
            BELL_SHRINE_CEIL_Y - 0.55,
        )
