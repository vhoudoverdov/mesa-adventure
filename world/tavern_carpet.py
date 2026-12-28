"""Engine-agnostic "Lodge '74" carpet weave for The Pinecrest Inn.

The carpet is a grid of flat coloured cells. `merged_cells` joins equal neighbours into
rectangles, so `TavernScene._add_lodge_carpet` can emit both floors as a few flat quads.
Cells are addressed from the carpet's centre: `i` runs along X and `j` along Z.
"""
from __future__ import annotations

from collections.abc import Callable

RGB = tuple[int, int, int]
Weave = Callable[[int, int], RGB]

CELL: float = 0.22  # target cell size in world units (stretched slightly to fit the carpet exactly)
RUNNER_HALF_ROWS: int = 4  # the upstairs runner is 9 cells across

# Kept muted on purpose: the inn's warm key light brightens reds and yellows a lot in-game
BROWN: RGB = (58, 36, 27)
ORANGE: RGB = (158, 76, 36)
MUSTARD: RGB = (172, 128, 58)
RUST: RGB = (112, 42, 32)
AVOCADO: RGB = (82, 90, 46)
CREAM: RGB = (184, 166, 130)


def _wrap(n: int, period: int) -> int:
    """Signed distance from `n` to the nearest multiple of `period`."""
    return (n + period // 2) % period - period // 2


def hall_weave(i: int, j: int) -> RGB:
    """Common-hall weave: large stepped medallions in half-dropped columns."""
    pitch_x, pitch_z = 16, 18
    odd = (i + pitch_x // 2) // pitch_x % 2 == 1
    a = abs(_wrap(i, pitch_x))
    b = abs(_wrap(j + (pitch_z // 2 if odd else 0), pitch_z))
    d = max(a, b - 1, (a + b) * 0.72)
    if d < 1.5:
        return CREAM
    if d < 3.0:
        return AVOCADO if odd else RUST
    if d < 4.3:
        return MUSTARD
    if d < 5.8:
        return BROWN
    if d < 7.4:
        return ORANGE
    return RUST if d > 9.0 and not odd else BROWN


def runner_weave(i: int, j: int) -> RGB:
    """Upstairs hallway weave: one row of smaller medallions between orange edges."""
    if abs(j) == RUNNER_HALF_ROWS:
        return ORANGE
    pitch = 12
    odd = (i + pitch // 2) // pitch % 2 == 1
    a, b = abs(_wrap(i, pitch)), abs(j)
    d = a * 0.8 + b
    if d < 1.0:
        return CREAM
    if d < 2.0:
        return AVOCADO if odd else RUST
    if d < 3.2:
        return MUSTARD
    if a == pitch // 2 and b <= 1:
        return RUST
    return BROWN


def odd_cell_count(length: float) -> int:
    """Odd number of roughly `CELL`-sized cells spanning `length`, so the weave stays centred."""
    return 2 * max(0, round((length / CELL - 1.0) * 0.5)) + 1


def merged_cells(weave: Weave, half_i: int, half_j: int) -> list[tuple[int, int, int, int, RGB]]:
    """Tile the grid exactly once with same-colour rectangles `(i0, i1, j0, j1, rgb)` (inclusive)."""
    grid = {
        (i, j): weave(i, j) for j in range(-half_j, half_j + 1) for i in range(-half_i, half_i + 1)
    }
    out: list[tuple[int, int, int, int, RGB]] = []
    for j in range(-half_j, half_j + 1):
        for i in range(-half_i, half_i + 1):
            rgb = grid.get((i, j))
            if rgb is None:  # already covered by an earlier rectangle
                continue
            i1 = i
            while grid.get((i1 + 1, j)) == rgb:
                i1 += 1
            j1 = j
            while all(grid.get((x, j1 + 1)) == rgb for x in range(i, i1 + 1)):
                j1 += 1
            for x in range(i, i1 + 1):
                for z in range(j, j1 + 1):
                    del grid[x, z]
            out.append((i, i1, j, j1, rgb))
    return out
