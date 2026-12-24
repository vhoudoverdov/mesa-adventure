"""Monster behaviour audit: every species that can be hurt answers back, gives up, and walks around things.

  * retaliate   shot from the longest player bow range, it closes in or attacks (no free kills from outside its leash).
  * stuck       with a boulder squarely in the way it still gets to the player.
  * leash       once the player is long gone it stops chasing and stays near home.

Critters and species that never fight are exempt from `retaliate` and `stuck`.
"""
from __future__ import annotations

import math
import random
import sys

if __package__ in (None, ""):
    import pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.qa.common import Finding, main_for
from tools.qa.harness import FlatWorld, controller, creature, simulate

from assets.items import ITEM_CATALOG
from assets.monsters import MONSTER_TYPES

AUDIT = "behaviour"


class BoulderWorld(FlatWorld):
    def __init__(self, x: float, z: float, radius: float) -> None:
        self.rock = (x, z, radius)

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.45):
        rx, rz, r = self.rock
        d = math.hypot(x - rx, z - rz)
        keep = r + player_radius
        if d >= keep or d < 1e-6:
            return x, z
        return rx + (x - rx) / d * keep, rz + (z - rz) / d * keep


def longest_bow_range() -> float:
    return max(float(getattr(i, "reach", 0.0) or 0.0) for i in ITEM_CATALOG.values()
               if getattr(i, "ammo_type", "") and getattr(i, "category", "") == "weapon")


def _fighter(species: str, x: float, z: float):
    """A probe of `species`, or None when it is not something that fights."""
    m = creature(species, x, z)
    if (m.never_engages or m.is_player_ally or str(getattr(m, "family", "")).lower() == "critter"
            or getattr(m, "is_locked", False) or float(m.move_speed) <= 0.0):
        return None
    return m


def _reaches_player(c, m, world, seconds: float) -> bool:
    hp = c.hp
    for _ in range(int(seconds)):
        simulate(c, [m], world, 1.0)
        if c.hp < hp:
            return True
    return False


def check_retaliate(species, distance: float, seconds: float) -> list[Finding]:
    out = []
    for sp in species:
        m = _fighter(sp, 0.0, distance)
        if m is None:
            continue
        c = controller()
        random.seed(1)
        m.take_damage(1, 0.0, 0.0)
        m.engaged = True
        if _reaches_player(c, m, FlatWorld(), seconds):
            continue
        closed = distance - math.hypot(m.x, m.z)
        if closed < 2.0:
            out.append(Finding(AUDIT, "retaliate", sp,
                               f"hit from {distance:.1f}u, never attacked or closed (leash {m.leash_range:.1f}u)"))
    return out


def check_stuck(species, seconds: float) -> list[Finding]:
    out = []
    # Just off-centre: a perfectly head-on boulder is a knife edge no real approach lands on.
    world = BoulderWorld(0.15, 4.0, 0.9)
    for sp in species:
        m = _fighter(sp, 0.0, 8.0)
        if m is None:
            continue
        c = controller()
        random.seed(1)
        m.engaged = True
        if not _reaches_player(c, m, world, seconds):
            out.append(Finding(AUDIT, "stuck", sp, f"stopped at ({m.x:.1f}, {m.z:.1f}) behind a boulder"))
    return out


def check_leash(species, seconds: float) -> list[Finding]:
    out = []
    for sp in species:
        m = _fighter(sp, 0.0, 0.0)
        if m is None:
            continue
        c = controller()
        random.seed(1)
        m.engaged = True
        far = float(m.leash_range) * 4.0 + 20.0
        simulate(c, [m], FlatWorld(), seconds, player=(0.0, 0.0, -far))
        strayed = math.hypot(m.x - m.home_x, m.z - m.home_z)
        if m.engaged or strayed > float(m.leash_range) * 1.5:
            out.append(Finding(AUDIT, "leash", sp, f"still {'engaged' if m.engaged else 'away'}, {strayed:.1f}u from home"))
    return out


def run(quick: bool = False) -> list[Finding]:
    species = sorted(MONSTER_TYPES)
    return (check_retaliate(species, longest_bow_range(), 15.0 if quick else 40.0)
            + check_stuck(species, 20.0 if quick else 40.0)
            + check_leash(species, 8.0 if quick else 20.0))


if __name__ == "__main__":
    sys.exit(main_for(AUDIT, run))
