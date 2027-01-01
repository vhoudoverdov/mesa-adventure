"""Offscreen smoke test: the throne room window, the castle's wings in 3D, the siege on the War Table and the garden.

Run on demand (boots real Ursina offscreen):
    python -m unittest -q -b tests/test_crown_seat_smoke.py
"""
from __future__ import annotations

import unittest


class TestCrownSeatSmoke(unittest.TestCase):
    def test_castle_court_wings_siege_and_garden(self) -> None:
        from core import crown_seat as cs
        from core.frontier_outposts_site import OUTPOST_SITES
        from core.frontier_outposts_site import OUTPOST_SPAWN_ID_PREFIX
        from core.wagon_routes import wagon_xz
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        fo = game.profile.emergence.frontier_outposts
        old_states, old_crown = {s: (st.stage, st.tier, st.control, st.skirmish) for s, st in fo.states.items()}, fo.crown
        old_wagons, fo.wagons.wagons = fo.wagons.wagons, []
        try:
            for i, s in enumerate(OUTPOST_SITES):
                st = fo.states[s.site_id]
                st.stage, st.tier, st.control, st.skirmish = ("raider_camp", 3, -50.0, None) if i == 0 else ("waystation", 3, 60.0, None)
            crown = fo.crown = cs.CrownSeat(3)
            crown.built = {"rangers", "feast", "infirmary", "garden", "masons", "campaign"}
            crown.burned, crown.walls = {"rangers"}, 2
            crown._open_petition(fo)

            # Inside: wings, keepers and envoys; every tab of the throne room window
            game.enter_castle()
            ids = {n.npc_id for n in game.castle_data.npcs}
            self.assertTrue({"castle_keeper_feast", "castle_envoy_hollow_glade"} <= ids)
            self.assertFalse({"castle_keeper_rangers", "castle_keeper_campaign", "castle_envoy_badlands_pass"} & ids)
            game._open_castle_court()
            ui = game.castle_court_ui
            self.assertEqual(ui.tab, "court")
            ui._rows[0]["btn"]._clicked()
            self.assertIsNone(crown.petition)
            for _ in range(4):
                ui.handle_input("tab")
                game.update()
                self.assertTrue(ui._rows[0]["name"].text)
            ui.set_tab("works")
            row = next(r for r in ui._rows if r["name"].text.startswith("Rangers"))
            self.assertEqual(row["btn"].action, ("build", "rangers"))
            row["btn"]._clicked()
            self.assertEqual(crown.project, "rangers")
            game.handle_input("escape")
            self.assertFalse(ui.is_open)

            # Out through the postern and back in
            game._sync_frontier_outposts()
            game.exit_interior("castle")
            game.player.teleport(*game.world_data.royal_garden_entry())
            game.update()
            self.assertTrue(game.world_data.is_near_garden_postern(game.player.x, game.player.z))

            # The vanguard on the road
            crown._start_march(fo, 3)
            march = crown.march
            march.hours_done = march.hours_total * 0.5
            x, z, _f = wagon_xz(game.world_data, march, march.hour_fraction(fo.hour_fraction))
            game.player.teleport(x + 8.0, z, 0.0)
            game._update_warhost()
            self.assertTrue(march.held)
            raiders = [m for m in game.world_data.monsters if m.id.startswith(f"{OUTPOST_SPAWN_ID_PREFIX}wh~")]
            self.assertEqual(len(raiders), 6)
            game._update_frontier_outposts(0.1)
            self.assertTrue(all(m in game.world_data.monsters for m in raiders))
            for m in raiders:
                m.hp = 0
            game._update_warhost()
            self.assertTrue(march.vanguard_beaten)
            self.assertFalse(march.held)
            game._update_frontier_outposts(0.1)
            self.assertFalse([m for m in game.world_data.monsters if m.id.startswith(f"{OUTPOST_SPAWN_ID_PREFIX}wh~") and not m.removed])

            # The siege, commanded from the throne room
            march.siege_left = cs.SIEGE_HOURS
            game._sync_frontier_outposts()
            copper = game.profile.currency.total_copper
            game._open_castle_court()
            self.assertEqual(ui.tab, "defence")
            game._on_castle_action("command", "")
            table = game.war_table_ui
            self.assertTrue(table.is_open and march.live)
            self.assertIn("Gates", table._o_title.text)
            table.leave()                                            # "Not now"
            self.assertFalse(table.is_open or march.live)
            game._on_castle_action("command", "")
            table._o_go._clicked()
            self.assertIsNotNone(march.battle)
            table.leave()
            table.leave()                                            # confirmed: the captains finish it
            self.assertIsNone(crown.march)
            self.assertIn(table._o_title.text, ("Victory!", "The Castle Was Sacked"))
            self.assertEqual(game.profile.currency.total_copper - copper, cs.SIEGE_BOUNTY[0] if crown.sieges_won else 0)
            table.leave()
            self.assertFalse(table.is_open)
        finally:
            game.castle_court_ui.close()
            game.war_table_ui.close()
            fo.crown, fo.wagons.wagons = old_crown, old_wagons
            for sid, (stage, tier, control, sk) in old_states.items():
                st = fo.states[sid]
                st.stage, st.tier, st.control, st.skirmish = stage, tier, control, sk
            if game.current_zone == "castle":
                game.exit_interior("castle")
            game._sync_frontier_outposts()


if __name__ == "__main__":
    unittest.main()
