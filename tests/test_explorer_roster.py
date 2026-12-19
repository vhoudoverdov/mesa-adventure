import unittest

from assets.npcs.mmo_sim import WANDERER_ROSTER
from core.explorer_roster import WANDERER_HANDLES
from core.living_dungeons import _DELVER_HANDLES
from core.market import GATHERERS
from core.virtual_explorers import RESERVED_HANDLES


class TestExplorerRoster(unittest.TestCase):
    def test_roster_matches_rendered_wanderers(self) -> None:
        self.assertEqual(set(WANDERER_HANDLES), {p.handle for p in WANDERER_ROSTER})

    def test_sims_derive_from_roster(self) -> None:
        self.assertTrue(set(GATHERERS) <= set(WANDERER_HANDLES))
        self.assertTrue(set(_DELVER_HANDLES) <= set(WANDERER_HANDLES))
        self.assertTrue(set(WANDERER_HANDLES) <= RESERVED_HANDLES)


if __name__ == "__main__":
    unittest.main()


class TestAccumPersistence(unittest.TestCase):
    def test_cadence_timers_survive_save_load(self) -> None:
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=5)
        em._pulse_hours_accum = 7.25
        em._arc_hours_accum = 3.5
        em2 = EmergenceManager(seed=5)
        em2.load_dict(em.to_dict())
        self.assertAlmostEqual(em2._pulse_hours_accum, 7.25)
        self.assertAlmostEqual(em2._arc_hours_accum, 3.5)

    def test_crowd_rumor_has_no_hardcoded_valley(self) -> None:
        from core.virtual_explorers import VirtualExplorerSim

        sim = VirtualExplorerSim(seed=3)
        for ex in sim.explorers:
            ex.current_biome = "taiga"
        rumor = sim.sample_crowd_rumor()
        self.assertIsNotNone(rumor)
        self.assertNotIn("in the valley", rumor)
