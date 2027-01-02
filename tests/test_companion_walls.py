"""Companions are never put down on the far side of a wall, and get back to the player if something parts them."""
from __future__ import annotations

import math
import random
import unittest

from assets.items.pet_catalog import PET_SPECS
from assets.monsters.base import pick_companion_spawn_pos, sync_player_allies_to_zone
from assets.monsters.mercenary import create_mercenary
from core.pets import CosmeticPet
from tools.qa.harness import WallWorld, controller, creature
from world.castle_garden import GARDEN_HALF_V, GARDEN_U0, GARDEN_U1, garden_axis
from world.overworld_data import CASTLE_EXTERIOR_CENTER, WorldData

CX, CZ = CASTLE_EXTERIOR_CENTER
AZ = garden_axis(CX, CZ)


def _in_garden(x: float, z: float) -> bool:
    return CX + GARDEN_U0 + 0.3 < x < CX + GARDEN_U1 - 0.3 and abs(z - AZ) < GARDEN_HALF_V - 0.3


class CompanionWallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.world = WorldData()
        cls.world.set_castle((0, False, (), False, False), True)
        rng = random.Random(7)
        cls.outside = []
        for _ in range(60):
            along = rng.uniform(5.0, 16.0)
            u, v = rng.choice(((GARDEN_U1 + 0.4, rng.uniform(-8.5, 8.5)), (along, GARDEN_HALF_V + 0.4), (along, -GARDEN_HALF_V - 0.4)))
            x, z = cls.world.resolve_collisions(CX + u, AZ + v)
            cls.outside.append((x, cls.world.sample_ground(x, z)[0], z, rng.uniform(0.0, 360.0)))

    def _allies(self) -> list:
        allies = [create_mercenary("merc_barbarian", 0.0, 0.0, 0.0)]
        allies += [creature("skeleton", 0.0, 0.0, ally=True, seed=i) for i in range(3)]
        for i, a in enumerate(allies):
            a.id, a.is_player_ally = f"ally{i}", True
        return allies

    def test_summons_appear_on_the_players_side(self) -> None:
        for x, _y, z, yaw in self.outside:
            others = []
            for _ in range(4):
                sx, sz = pick_companion_spawn_pos(x, z, yaw, others, self.world)
                self.assertFalse(_in_garden(sx, sz), (x - CX, z - AZ, yaw))
                others.append(creature("skeleton", sx, sz, ally=True))

    def test_zone_changes_put_the_party_on_the_players_side(self) -> None:
        for x, y, z, yaw in self.outside:
            allies = self._allies()
            sync_player_allies_to_zone(player_x=x, player_z=z, player_y=y, player_facing_deg=yaw, dest_world=self.world,
                                       dest_monsters=[], source_monster_lists=[], explicit_allies=allies)
            for a in allies:
                self.assertFalse(_in_garden(a.x, a.z), (x - CX, z - AZ, yaw))
                self.assertLess(math.hypot(a.x - x, a.z - z), 3.5)

    def test_regrouping_puts_an_outrun_ally_on_the_players_side(self) -> None:
        c = controller()
        for x, y, z, _yaw in self.outside:
            allies = self._allies()
            for a in allies:
                a.x, a.z = x + 60.0, z
                c._update_player_ally(a, 0.05, x, y, z, allies, self.world, [], living_allies=allies)
                self.assertLess(math.hypot(a.x - x, a.z - z), 3.5)
                self.assertFalse(_in_garden(a.x, a.z), (x - CX, z - AZ))

    def test_pets_appear_on_the_players_side(self) -> None:
        for x, y, z, yaw in self.outside:
            for spec in PET_SPECS:
                pet = CosmeticPet(spec)
                pet.place_near(x, y, z, yaw, lambda px, pz, _y: self.world.sample_ground(px, pz),
                               lambda px, pz, _y: self.world.resolve_collisions(px, pz))
                self.assertFalse(_in_garden(pet.x, pet.z), (spec.pet_id, x - CX, z - AZ))

    def test_a_companion_walled_off_from_the_player_rejoins_them(self) -> None:
        world, c = WallWorld(3.0, 0.25), controller()
        ally = self._allies()[0]
        ally.x, ally.z = 0.0, 8.0
        for i in range(int(20.0 / 0.05)):
            c._update_player_ally(ally, 0.05, 0.0, 0.0, 0.0, [ally], world, [], living_allies=[ally])
            if i < 8.0 / 0.05:
                self.assertGreater(ally.z, 3.0)     # it gets time to look for a way round first
        self.assertLess(ally.z, 3.0)


if __name__ == "__main__":
    unittest.main()
