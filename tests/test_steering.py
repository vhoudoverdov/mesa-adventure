"""Walkers notice an obstacle they keep pressing against and go round it or somewhere else (`core/steering.py`)."""
from __future__ import annotations

import math
import random
from types import SimpleNamespace
import unittest

from assets.monsters import spawn_monster
from core.frontier_skirmish import FrontierSkirmishSession
from core.steering import steer_step
from tools.qa.harness import FlatWorld, controller, creature, simulate

DT = 0.05


class _Boxes(FlatWorld):
    """Flat ground with solid boxes given as `(centre_x, centre_z, half_x, half_z)`."""

    def __init__(self, *boxes) -> None:
        self.boxes = boxes

    def resolve_collisions(self, x, z, player_radius=0.45):
        for cx, cz, hx, hz in self.boxes * 2:
            ox, oz = hx + player_radius - abs(x - cx), hz + player_radius - abs(z - cz)
            if ox > 1e-9 and oz > 1e-9:
                if ox < oz:
                    x = cx + math.copysign(hx + player_radius, x - cx)
                else:
                    z = cz + math.copysign(hz + player_radius, z - cz)
        return x, z


CART = _Boxes((0.0, 4.0, 1.6, 0.8))
POCKET = _Boxes((0.0, 4.0, 2.0, 0.2), (-2.0, 5.0, 0.2, 1.2), (2.0, 5.0, 0.2, 1.2))


def _longest_treadmill(m, step, seconds: float) -> float:
    """Longest time (s) `m` spent animating a walk while covering under 0.12u per second."""
    trail, run, worst = [], 0, 0
    for _ in range(int(seconds / DT)):
        step()
        trail.append((m.x, m.z))
        still = len(trail) > 20 and math.dist(trail[-1], trail[-21]) < 0.12
        run = run + 1 if still and m.speed_ratio > 0.12 else 0
        worst = max(worst, run)
    return worst * DT


class SteeringTests(unittest.TestCase):
    def test_open_ground_steps_are_untouched(self) -> None:
        walker = SimpleNamespace(x=0.0, y=0.0, z=0.0)
        for _ in range(200):
            nx, nz = walker.x + 0.03, walker.z + 0.04
            walker.x, walker.z = steer_step(walker, FlatWorld(), nx, nz, DT, 0.4)
            self.assertAlmostEqual(walker.x, nx, places=9)
            self.assertAlmostEqual(walker.z, nz, places=9)

    def test_idle_monsters_give_up_on_a_spot_behind_an_obstacle(self) -> None:
        for species in ("brown_bear", "crownwatch_guard", "mage", "seer", "mushroom", "soot_imp", "machine_elf"):
            with self.subTest(species=species):
                m = spawn_monster(species, f"{species}-probe", 0.0, 7.0, seed=3)
                m._wander_x, m._wander_z = 0.0, 3.9  # inside the cart
                worst = _longest_treadmill(m, lambda: m.update_ai(DT, 900.0, 900.0, CART, player_alive=False), 30.0)
                self.assertLess(worst, 1.0)
                self.assertLess(math.hypot(m.x - m.home_x, m.z - m.home_z), 9.0)

    def test_wagon_guards_do_not_walk_into_the_royal_wagon(self) -> None:
        from world.overworld_data import WorldData

        world = WorldData()
        guards = [m for m in world.monsters if m.species_id == "crownwatch_guard"]
        self.assertTrue(guards)
        for m in guards:
            worst = _longest_treadmill(m, lambda: m.update_ai(DT, 9e3, 9e3, world, player_alive=False), 120.0)
            self.assertLess(worst, 1.0, m.id)

    def test_chasers_get_round_a_cart_and_out_of_a_pocket(self) -> None:
        for world in (CART, POCKET):
            for species in ("brown_bear", "orc", "keep_sapper", "sea_hag"):
                with self.subTest(species=species, pocket=world is POCKET):
                    m, c = creature(species, 0.0, 9.0), controller()
                    random.seed(1)
                    m.engaged = True
                    hp = c.hp
                    simulate(c, [m], world, 40.0)
                    self.assertLess(c.hp, hp)

    def test_unreachable_target_does_not_leave_the_chaser_running_in_place(self) -> None:
        sealed = _Boxes((0.0, 4.0, 400.0, 0.2))
        m, c = creature("orc", 0.0, 9.0), controller()
        m.engaged = True
        self.assertLess(_longest_treadmill(m, lambda: simulate(c, [m], sealed, DT), 30.0), 1.0)

    def test_allies_follow_and_fight_round_a_cart(self) -> None:
        pal, c = creature("skeleton", 0.0, 9.0, ally=True), controller()
        simulate(c, [pal], CART, 20.0)
        self.assertLess(math.hypot(pal.x, pal.z), 3.2)

        pal, foe, c = creature("skeleton", 0.0, 9.0, ally=True), creature("zombie", 0.0, 0.0, frozen=True), controller()
        hp = foe.hp
        simulate(c, [pal, foe], CART, 20.0, player=(0.0, 0.0, 14.0))
        self.assertLess(foe.hp, hp)

    def test_skirmishing_explorers_get_round_a_cart(self) -> None:
        sp = SimpleNamespace(x=0.0, y=0.0, z=9.0, ground_y=0.0, facing_deg=0.0, speed_ratio=0.0, walk_phase=0.0)
        for _ in range(int(15.0 / DT)):
            FrontierSkirmishSession._move_sp_toward(sp, 0.0, 0.0, 3.6, DT, CART)
        self.assertLess(math.hypot(sp.x, sp.z), 0.3)


if __name__ == "__main__":
    unittest.main()
