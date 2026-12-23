"""Engine-agnostic interior layout, collision, and interaction zones for Crownwatch Temple."""
from __future__ import annotations

import math

from assets.npcs.townsfolk import TownsfolkNPC, make_crownwatch_temple_cleric

TEMPLE_HALF_X: float = 8.5
TEMPLE_HALF_Z: float = 12.0
TEMPLE_CEIL_Y: float = 16.2  # raised +10.0 for the isometric-only camera

TEMPLE_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -8.8, 0.0)
TEMPLE_RESPAWN_SPAWN: tuple[float, float, float] = (0.0, 2.2, 0.0)
# Wizard's Portal landing: mid-aisle between the first and second pew rows, ~11u from Brother Aldric.
TEMPLE_PORTAL_SPAWN: tuple[float, float, float] = (0.0, -3.4, 0.0)
TEMPLE_EXIT_POS: tuple[float, float] = (0.0, -11.2)
TEMPLE_ALTAR_POS: tuple[float, float] = (0.0, 7.6)


class TempleWorldData:
    """Walkable sanctuary hall, pew/altar collision, and Town Cleric interaction for Crownwatch Temple."""

    def __init__(self) -> None:
        self.name: str = "Crownwatch Temple"
        self.exit_pos: tuple[float, float] = TEMPLE_EXIT_POS
        self.altar_pos: tuple[float, float] = TEMPLE_ALTAR_POS
        self.cleric: TownsfolkNPC = make_crownwatch_temple_cleric()
        self.npcs: list[TownsfolkNPC] = [self.cleric]

        # Oak sanctuary pews flanking the central aisle: (cx, cz, half_w, half_d)
        self.pews: tuple[tuple[float, float, float, float], ...] = (
            (-4.2, -5.2, 2.0, 0.42),
            (4.2, -5.2, 2.0, 0.42),
            (-4.2, -1.6, 2.0, 0.42),
            (4.2, -1.6, 2.0, 0.42),
            (-4.2, 2.0, 2.0, 0.42),
            (4.2, 2.0, 2.0, 0.42),
        )
        # Back-wall Orthodox sanctuary statues flanking the altar & stained-glass window:
        # (x, z, variant, palette, yaw_deg)
        self.statues: tuple[tuple[float, float, str, str, float], ...] = (
            (-6.8, 10.65, "monk_scroll", "emerald", 162.0),
            (-4.8, 10.85, "hierarch_blessing", "crimson", 172.0),
            (-2.8, 10.95, "seraph_orans", "sapphire", 178.0),
            (2.8, 10.95, "seraph_orans", "ochre", 182.0),
            (4.8, 10.85, "martyr_cross", "sapphire", 188.0),
            (6.8, 10.65, "censer_deacon", "crimson", 198.0),
        )
        # Solid AABBs: (min_x, max_x, min_z, max_z)
        self._aabbs: list[tuple[float, float, float, float]] = [
            # Marble sanctuary altar dais
            (TEMPLE_ALTAR_POS[0] - 1.65, TEMPLE_ALTAR_POS[0] + 1.65, TEMPLE_ALTAR_POS[1] - 0.65, TEMPLE_ALTAR_POS[1] + 0.65),
            # South exit-door standoff
            (-1.25, 1.25, -TEMPLE_HALF_Z, -TEMPLE_HALF_Z + 0.30),
        ]
        # 10 side-wall stone pilasters
        for pz in (-8.4, -4.2, 0.0, 4.2, 8.4):
            self._aabbs.append((-TEMPLE_HALF_X, -TEMPLE_HALF_X + 0.38, pz - 0.35, pz + 0.35))
            self._aabbs.append((TEMPLE_HALF_X - 0.38, TEMPLE_HALF_X, pz - 0.35, pz + 0.35))
        for px, pz, hw, hd in self.pews:
            self._aabbs.append((px - hw, px + hw, pz - hd, pz + hd))
        for sx, sz, *_ in self.statues:
            self._aabbs.append((sx - 0.40, sx + 0.40, sz - 0.40, sz + 0.40))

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
        x = max(-TEMPLE_HALF_X + r, min(TEMPLE_HALF_X - r, x))
        z = max(-TEMPLE_HALF_Z + r, min(TEMPLE_HALF_Z - r, z))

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

        x = max(-TEMPLE_HALF_X + r, min(TEMPLE_HALF_X - r, x))
        z = max(-TEMPLE_HALF_Z + r, min(TEMPLE_HALF_Z - r, z))
        return x, z

    def find_nearby_npc(self, x: float, z: float, radius: float = 2.8) -> TownsfolkNPC | None:
        best: TownsfolkNPC | None = None
        best_d2 = radius * radius
        for npc in self.npcs:
            d2 = (x - npc.x) ** 2 + (z - npc.z) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = npc
        return best

    def is_near_exit(self, x: float, z: float, radius: float = 2.1) -> bool:
        return math.hypot(x - self.exit_pos[0], z - self.exit_pos[1]) <= radius

    def camera_bounds_for_pos(self, x: float, y: float, z: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera strictly inside Crownwatch Temple walls & ceiling."""
        return (
            -TEMPLE_HALF_X + 0.75,
            TEMPLE_HALF_X - 0.75,
            -TEMPLE_HALF_Z + 0.65,
            TEMPLE_HALF_Z - 0.65,
            TEMPLE_CEIL_Y - 0.45,
        )
