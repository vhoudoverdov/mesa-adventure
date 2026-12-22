"""Offscreen smoke test: the mercenary quest turn-in errand end to end (Quest Log button -> fade -> away -> return).

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_merc_errand_smoke.py
"""
from __future__ import annotations

import unittest


class TestMercErrandSmoke(unittest.TestCase):
    def test_errand_cycle_in_the_real_game(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse
        from assets.monsters.mercenary import create_mercenary
        from core import merc_errand as me
        from core.quests import Quest, QuestObjective
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()

        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            game.update()
            merc = create_mercenary("merc_barbarian", game.player.x - 1.4, game.player.y, game.player.z - 1.2)
            game.active_mercenary = merc
            game.world_data.monsters.append(merc)

            page = game.inventory_ui.quest_page
            game._sync_errand_button()
            self.assertFalse(page._errand_visible)  # no completed quests yet

            q = Quest(
                quest_id="q_errand_smoke",
                template_id="tpl_errand_smoke",
                title="Smoke Herbs",
                giver="Tester",
                reward_copper=400,
                xp_reward=10,
                objectives=[QuestObjective(text="Gather", target=1, kind="gather_herb")],
            )
            self.assertTrue(game.quest_log.accept(q))
            game.quest_log.record_gather("herb", amount=1)
            game.profile.currency.add(1000)
            game._sync_errand_button()
            self.assertTrue(page._errand_visible and page._errand_enabled)

            # Indoors the button stays visible but disabled
            game.current_zone = "tavern"
            game._sync_errand_button()
            self.assertTrue(page._errand_visible and not page._errand_enabled)
            game.current_zone = "overworld"
            game._sync_errand_button()
            self.assertTrue(page._errand_enabled)

            # Stealth-style ghosting: parts turn translucent and tinted, then fully restore
            merc.errand_fade = 0.4
            game.update()
            vis = game.combat_vis._monster_visuals[merc.id]
            self.assertLess(vis._parts[0][0].color.a, 0.6)
            merc.errand_fade = 0.0
            game.update()
            self.assertFalse(vis.root.enabled)
            merc.errand_fade = 1.0
            game.update()
            self.assertTrue(vis.root.enabled)
            self.assertAlmostEqual(vis._parts[0][0].color.a, 1.0, places=2)

            before = game.profile.currency.total_copper
            page._errand_root.enabled = True
            game._start_merc_errand()
            self.assertIsNone(game.quest_log.get("q_errand_smoke"))  # turned in
            self.assertIsNotNone(game._errand)
            self.assertEqual(game._errand.fee, 100)
            self.assertEqual(game._errand.state, me.LEAVING)
            self.assertEqual(game.profile.currency.total_copper, before + 400 - 100)

            # Fade out -> merc leaves the world, errand HUD shows the hourglass bar
            for _ in range(40):
                game._update_merc_errand(0.1)
            self.assertIsNone(game.active_mercenary)
            self.assertNotIn(merc, game.world_data.monsters)
            self.assertEqual(game._errand.state, me.AWAY)
            game.merc_health_bar_ui.update_errand(game._errand, show_hud=True)
            self.assertTrue(game.merc_health_bar_ui.root.enabled)
            self.assertTrue(game.merc_health_bar_ui._hg_root.enabled)
            game.persist()
            self.assertEqual(game.profile.merc_errand["state"], me.AWAY)
            self.assertIsNotNone(game.profile.mercenary_data)

            # Hiring is refused while away
            ok, _msg = game._hire_mercenary_contract("merc_rogue")
            self.assertFalse(ok)

            # Timer ends while the player is indoors: it waits
            game.current_zone = "tavern"
            game._update_merc_errand(game._errand.total_s + 1.0)
            self.assertEqual(game._errand.state, me.WAITING)
            self.assertIsNone(game.active_mercenary)
            game._update_merc_errand(5.0)
            self.assertIsNone(game.active_mercenary)

            # Back outside: the merc fades in beside the player
            game.current_zone = "overworld"
            game._update_merc_errand(0.1)
            self.assertIs(game.active_mercenary, merc)
            self.assertIn(merc, game.world_data.monsters)
            self.assertLess(merc.errand_fade, 0.5)
            for _ in range(20):
                game._update_merc_errand(0.1)
            self.assertIsNone(game._errand)
            self.assertEqual(merc.errand_fade, 1.0)
            game.merc_health_bar_ui.update_mercenary(merc, show_hud=True)
            self.assertFalse(game.merc_health_bar_ui._hg_root.enabled)
            game.update()
            # Clean up test mercenary so shared smoke runner starts subsequent tests cleanly
            if merc in game.world_data.monsters:
                game.world_data.monsters.remove(merc)
            game.combat_vis._evict_monster_visual(merc.id)
            game.active_mercenary = None
            game._errand = None
            game.profile.mercenary_data = None
            game.profile.merc_errand = None
            game.merc_health_bar_ui.update_mercenary(None, show_hud=True)

    def test_unpaid_wages_send_the_mercenary_back_to_vane(self) -> None:
        from assets.monsters.mercenary import create_mercenary
        from core import merc_wages
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        game.update()
        merc = create_mercenary("merc_rogue", game.player.x - 1.4, game.player.y, game.player.z - 1.2)
        game.active_mercenary = merc
        game.world_data.monsters.append(merc)
        purse = game.profile.currency.total_copper
        wage = game._mercenary_wage(merc)

        game.profile.currency.total_copper = wage
        game.profile.merc_wage_hours_left = 0.0
        game._update_merc_wages()
        self.assertIs(game.active_mercenary, merc)
        self.assertEqual(game.profile.currency.total_copper, 0)
        self.assertEqual(game.profile.merc_wage_hours_left, merc_wages.WAGE_PERIOD_HOURS)

        game.update()  # the world clock runs the countdown down
        self.assertLess(game.profile.merc_wage_hours_left, merc_wages.WAGE_PERIOD_HOURS)

        game.profile.merc_wage_hours_left = 0.0
        game._update_merc_wages()
        self.assertTrue(game._errand.departing)
        self.assertEqual(merc.speech_text, merc_wages.DEPARTURE_LINES["merc_rogue"])
        self.assertIsNone(game.profile.mercenary_data)  # a save mid-fade must not bring them back
        for _ in range(40):
            game._update_merc_errand(0.1)
        self.assertIsNone(game._errand)
        self.assertIsNone(game.active_mercenary)
        self.assertNotIn(merc, game.world_data.monsters)
        self.assertIn("merc_rogue", game.profile.merc_roster)

        game.combat_vis._evict_monster_visual(merc.id)
        game.profile.merc_roster.pop("merc_rogue", None)
        game.profile.merc_wage_hours_left = None
        game.profile.currency.total_copper = purse


if __name__ == "__main__":
    unittest.main()
