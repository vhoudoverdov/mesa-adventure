"""Where the Pinecrest Inn fish pond sits (`core.fish_pond`). Dependency-free so world modules can import it."""
from __future__ import annotations

POND_CENTER: tuple[float, float] = (-21.0, 124.0)
POND_HALF_X: float = 3.0  # outer edge of the stone rim
POND_HALF_Z: float = 2.3
POND_REACH: float = 1.5  # how far outside the rim [F] works


def in_clearing(x: float, z: float, margin: float = 1.8) -> bool:
    """True over the pond (grown by `margin` for canopies); scattered trees stay out of it."""
    return abs(x - POND_CENTER[0]) < POND_HALF_X + margin and abs(z - POND_CENTER[1]) < POND_HALF_Z + margin
