"""Headless probe worlds and creatures shared by the combat-facing audits."""
from __future__ import annotations

import math
import random

from tools.qa import common  # noqa: F401  (puts the repo root on sys.path)

from assets.combat import CombatController
from assets.monsters import spawn_monster

DT = 0.05
PROBE_HP = 100_000


class FlatWorld:
    colliders: tuple = ()

    def sample_ground(self, x: float, z: float):
        return 0.0, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.45):
        return x, z


class WallWorld(FlatWorld):
    """An endless thin wall across `z = wall_z`; nothing can walk around it."""

    def __init__(self, wall_z: float, half_thickness: float = 0.15) -> None:
        self.wall_z = float(wall_z)
        self.half = float(half_thickness)

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.45):
        keep = self.half + player_radius
        off = z - self.wall_z
        if abs(off) >= keep:
            return x, z
        return x, self.wall_z + math.copysign(keep, off or -1.0)


def toughen(m):
    """Give one probe a huge health pool (`max_hp` is read-only, so it is overridden on a throwaway subclass)."""
    m.__class__ = type(type(m).__name__, (type(m),), {"max_hp": property(lambda self: PROBE_HP)})
    return m


def creature(species: str, x: float, z: float, *, ally: bool = False, seed: int = 1, frozen: bool = False,
             tough: bool = True):
    m = spawn_monster(species, f"{species}-probe", x, z, seed=seed)
    if tough:
        toughen(m).hp = PROBE_HP
    m.is_player_ally = ally
    if frozen:
        m.stop_timer = 1e6
    return m


def controller() -> CombatController:
    random.seed(1)
    return CombatController(max_hp=PROBE_HP)


def simulate(c: CombatController, monsters: list, world, seconds: float, player=(0.0, 0.0, 0.0), **kw) -> list:
    events = []
    for _ in range(int(seconds / DT)):
        c.hurt_grace_timer = 0.0
        events += c.update(DT, *player, monsters, world, **kw)
    return events


def harmed(c_or_m, before_hp: int) -> bool:
    return c_or_m.hp < before_hp
