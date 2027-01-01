"""Companions the player has outrun are brought back to their side and follow them onto the right floor."""
from __future__ import annotations

import math
import unittest

from assets.combat.controller import CombatController
from assets.monsters import spawn_monster
from assets.monsters.base import sync_player_allies_to_zone
from assets.monsters.mercenary import create_mercenary


class _Hill:
    """Open ground rising one unit every two units east, like the overworld away from roads."""

    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        return x * 0.5, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.35) -> tuple[float, float]:
        return x, z


class _Ledge(_Hill):
    def is_isolated_location(self, *_args) -> bool:
        return True


def _gap_after(world, gap: float, *, enemy_near_merc: bool = False, frames: int = 5) -> float:
    merc = create_mercenary("merc_bard", 0.0, 0.0, 0.0)
    monsters = [merc]
    if enemy_near_merc:
        foe = spawn_monster("skeleton", "foe", x=-6.0, z=0.0, temperament="aggressive")
        foe.hp = foe._max_hp = 10_000
        monsters.append(foe)
    cc = CombatController()
    for _ in range(frames):
        cc.update(1 / 30, gap, world.sample_ground(gap, 0.0)[0], 0.0, monsters, world)
    return math.hypot(gap - merc.x, merc.z)


class TestCompanionRegroup(unittest.TestCase):
    def test_height_difference_does_not_strand_a_companion(self) -> None:
        self.assertLess(_gap_after(_Hill(), 40.0), 4.0)

    def test_far_off_fight_is_dropped_but_a_near_one_is_not(self) -> None:
        self.assertLess(_gap_after(_Hill(), 40.0, enemy_near_merc=True), 4.0)
        self.assertGreater(_gap_after(_Hill(), 25.0, enemy_near_merc=True), 20.0)

    def test_leap_only_ledges_still_separate(self) -> None:
        self.assertGreater(_gap_after(_Ledge(), 40.0), 30.0)

    def test_zone_entry_uses_the_players_floor(self) -> None:
        from world.tavern_data import TavernWorldData

        tavern = TavernWorldData()
        merc = create_mercenary("merc_bard", 60.0, 9.0, 60.0)  # left behind on a hillside
        dest: list = []
        sync_player_allies_to_zone(
            player_x=0.0, player_y=0.0, player_z=-4.0, player_facing_deg=0.0,
            dest_world=tavern, dest_monsters=dest, source_monster_lists=[[merc]], explicit_allies=(merc,),
        )
        self.assertEqual(dest, [merc])
        self.assertAlmostEqual(merc.y, 0.0, places=2)

    def test_cinderstead_ramps_are_walkable_but_lofts_are_not(self) -> None:
        from world.cinder_city_data import CinderCityWorldData

        city = CinderCityWorldData()

        def centre(rect) -> tuple[float, float, float]:
            x, z = (rect.min_x + rect.max_x) / 2, (rect.min_z + rect.max_z) / 2
            return x, z, city.sample_ground(x, z)[0]

        spots = [(city.walk_rect_at(*centre(r)[:2]), centre(r)) for r in city.walk_rects]
        street = next(s for r, s in spots if not r.is_leap_loft and abs(s[2]) < 0.1)
        other_level = max((s for r, s in spots if not r.is_leap_loft), key=lambda s: abs(s[2] - street[2]))
        loft = next(s for r, s in spots if r.is_leap_loft)
        self.assertGreater(abs(other_level[2] - street[2]), 0.72)
        self.assertFalse(city.is_isolated_location(*other_level, *street))
        self.assertTrue(city.is_isolated_location(*loft, *street))


if __name__ == "__main__":
    unittest.main()
