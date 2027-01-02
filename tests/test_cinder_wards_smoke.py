"""Offscreen smoke test: the Ward War played through the real game (city, bell, Gideon, hounds, camp).

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_cinder_wards_smoke.py
"""
from __future__ import annotations

import random
import unittest

from core import cinder_wards as cw


class TestCinderWardsSmoke(unittest.TestCase):
    def setUp(self) -> None:
        from tests.test_smoke import get_shared_offscreen_game

        _app, self.game = get_shared_offscreen_game()
        self.game.modals.close_all()
        self.em = self.game.profile.emergence
        self.old = self.em.cinder_wards
        self.sim = self.em.cinder_wards = cw.CinderWardsSim(random.Random(4))
        self.copper = self.game.profile.currency.total_copper

    def tearDown(self) -> None:
        if self.game.current_zone == "cinder_city":
            self.game.exit_interior("cinder_city")
        monsters = self.game.world_data.monsters
        monsters[:] = [m for m in monsters if not str(m.id).startswith("wyrdpack~")]
        self.em.cinder_wards = self.old
        self.game.cinder_marks.sync_camp(0)
        self.game.profile.currency.total_copper = self.copper

    def _tick(self, n: int = 3) -> None:
        from tests.test_smoke import stub_offscreen_mouse

        with stub_offscreen_mouse():
            for _ in range(n):
                self.game.combat.hp = self.game.combat.max_hp
                self.game.update()

    def _give(self, item_id: str, n: int) -> None:
        from assets.items import make_inventory_item

        self.game.profile.inventory.add_item(make_inventory_item(item_id, quantity=n, rng=random.Random(1)))

    def test_every_tide_and_ruler_builds_ticks_and_unloads(self) -> None:
        g = self.game
        for fac, level in zip(cw.FACTIONS, (0.0, 0.5, 1.0)):
            self.sim.holders = {w: fac for w in cw.WARDS}
            self.sim.lord, self.sim.tide_level = fac, level
            self.sim.reign += 1
            self.sim.omen_ward, self.sim.omen_by = "canal_bridge", next(f for f in cw.FACTIONS if f != fac)
            g.enter_interior("cinder_city")
            self.assertEqual(g.cinder_city_data.snapshot.lord, fac)
            self.assertEqual(g.combat.active_dungeon_theme, "cinder_city")
            self._tick()
            g.full_map.open_city_map(g.cinder_city_data, 0.0, 0.0, 0.0)
            g.full_map.close_map()
            g.exit_interior("cinder_city")
            self.assertIsNone(g.cinder_city_scene)
            self.assertIsNone(g.combat.active_dungeon_theme)
            self._tick()

    def test_bell_gideon_purge_scent_and_a_slain_lord(self) -> None:
        """Exercise bell, Gideon, infestation purge bounty, wyrd-scent hounds, and boss death in one city visit."""
        from assets.combat.controller import CombatEvent
        from core.quests import Quest, QuestObjective
        from world.cinder_city_data import BELL_POS

        g, sim = self.game, self.sim
        sim.gideon_ward, sim.gideon_kind, sim.gideon_timer = "tanners_row", "trouble", 99.0
        st = self.em.living_dungeons.state("cinder_city")
        kept, st.infestation = st.infestation, 1.45
        purge = QuestObjective(text="", target=5, kind="defeat_monster", target_biome="cinder_city")
        quest = Quest(quest_id="t_purge", template_id="t_purge", title="Purge Old Cinderstead", description="",
                      category="hunting", term="short", source_type="notice_board", source_id="t", giver="t",
                      turn_in_label="t", objectives=[purge])
        self.assertTrue(g.quest_log.accept(quest))
        try:
            g.enter_interior("cinder_city")

            # Infestation guardians spawn and kills count toward the purge bounty
            self.assertTrue([m for m in g.cinder_city_data.monsters if m.id.endswith("~inf")])
            self._tick()
            fell = CombatEvent(kind="kill", target_name="Crazed Burgher", message="t", monster_species_id="cinder_flagellant")
            g._process_player_combat_events([fell])
            self.assertEqual(purge.current, 1)
            g._handle_combat_events([fell])
            self.assertEqual(purge.current, 2)

            # Bell repair + ring cooldown
            g.player.teleport(BELL_POS[0], BELL_POS[1] - 3.4, 0.0)
            self._tick(1)
            self.assertEqual(g._resolve_interaction().kind, "cinder_bell")
            self._give("min_raw_wyrdstone", 3)
            g.profile.currency.total_copper = 9000
            g.cinder_life.use_bell()
            self.assertTrue(sim.bell_repaired)
            self.assertEqual(g.profile.currency.total_copper, 9000 - 2500)
            g.cinder_life.use_bell()
            self.assertGreater(sim.bell_cooldown, 0.0)
            self._tick()

            # Gideon rescue interaction
            npc = g.cinder_city_data.gideon_npc
            g.player.teleport(npc.x, npc.z - 1.6, 0.0)
            self._tick(1)
            self.assertEqual(g._resolve_interaction().kind, "cinder_gideon")
            g.cinder_life.talk_to_gideon()
            self.assertFalse(sim.gideon_met)
            for m in g.cinder_city_data.monsters:
                if getattr(m, "ward_group", "") == "gideon":
                    m.hp = 0
            g.cinder_life.talk_to_gideon()
            self.assertTrue(sim.gideon_met)

            # Wyrd-scent spawns hounds + ash salve masks exposure
            self._give("min_raw_wyrdstone", 6)
            sim.exposure = 1.0 - 1e-9
            g.cinder_life._stones_check = 0.0
            self._tick(3)
            self.assertTrue([m for m in g.cinder_city_data.monsters if m.id.startswith("wyrdpack~")])
            self.assertTrue(g.cinder_life.wyrd_sight)
            self.assertEqual(g.cinder_life.note_consumed("pot_ash_salve_d"), "Wyrd-scent masked")
            self.assertEqual(sim.exposure, 0.0)
            cw.spend_wyrdstone(g.profile.inventory, cw.carried_wyrdstone(g.profile.inventory))

            # Slaying the lord persists across exit and re-entry
            lord = next(m for m in g.cinder_city_data.monsters if m.id == "cc_boss_haldrin")
            lord.hp = 0
            self._tick()
            self.assertEqual(sim.lord, "")
            g.exit_interior("cinder_city")
            g.enter_interior("cinder_city")
            self.assertFalse(g.cinder_city_data.is_boss_alive("cc_boss_haldrin"))
        finally:
            if quest in g.quest_log.quests:
                g.quest_log.quests.remove(quest)
            st.infestation = kept

    def test_camp_grows_heals_and_is_defended(self) -> None:
        from world.cinder_marks_data import INFIRMARY_POS

        g, sim = self.game, self.sim
        sim.camp_points, sim.stores, sim.raid_hours, sim.raid_serial = 300.0, 10.0, 8.0, 1
        g.player.teleport(INFIRMARY_POS[0], INFIRMARY_POS[1] - 2.0, 0.0)
        g.cinder_marks._timer = 0.0
        self._tick(2)
        self.assertEqual(g.cinder_marks._tier, 3)
        raiders = [m for m in g.world_data.monsters if str(m.id).startswith("wyrdpack~raid")]
        self.assertTrue(raiders)
        self.assertEqual(g._resolve_interaction().kind, "cinder_infirmary")
        g.cinder_life.rest_at_infirmary()
        self.assertGreater(sim.rest_cooldown, 0.0)
        for m in raiders:
            m.hp = 0
        self._tick(3)
        self.assertEqual(sim.raid_hours, 0.0)


if __name__ == "__main__":
    unittest.main()
