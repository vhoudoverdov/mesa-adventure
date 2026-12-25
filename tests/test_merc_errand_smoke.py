"""Offscreen smoke test: unified mercenary errands tab ([O] -> green arrow tab -> fade -> away -> return).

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
            self.assertFalse(hasattr(page, "_errand_root"))  # removed from Quest Log

            game.mercenary_inv_ui.show(merc)
            self.assertTrue(game.mercenary_inv_ui.set_tab("errands"))
            epage = game.mercenary_inv_ui.errands_page
            game._sync_errand_button()
            self.assertEqual(len(epage.options), 0)  # no errands yet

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
            self.assertEqual(len(epage.options), 1)
            self.assertEqual(epage.options[0].key, "quests")
            self.assertEqual(epage.options[0].title, "Turn in quests")
            self.assertTrue(epage.options[0].enabled)

            # Indoors the option stays visible but disabled
            game.current_zone = "tavern"
            game._sync_errand_button()
            self.assertEqual(len(epage.options), 1)
            self.assertFalse(epage.options[0].enabled)
            game.current_zone = "overworld"
            game._sync_errand_button()
            self.assertTrue(epage.options[0].enabled)

            # Add Auction House claims (profits + unsold item): both individual & bundled package options appear
            from assets.items import make_inventory_item

            ah = game.profile.emergence.item_market.auction
            saved_claims = list(ah.claims)
            unsold_sword = make_inventory_item("longsword")
            ah.claims.clear()
            ah.claims.append({"kind": "copper", "amount": 500, "label": "Sold: Test"})
            ah.claims.append({"kind": "item", "item": unsold_sword.to_dict(), "label": "Longsword (unsold)"})
            game._sync_errand_button()
            by_key = {o.key: o for o in epage.options}
            self.assertEqual(set(by_key.keys()), {"quests", "auction", "all"})
            self.assertTrue(by_key["auction"].enabled)
            self.assertTrue(by_key["all"].enabled)
            self.assertLess(by_key["all"].fee_copper, by_key["quests"].fee_copper + by_key["auction"].fee_copper)

            # If merc bag is full, auction and package options are blocked while quests stays enabled
            fillers = []
            while me.merc_free_bag_slots(merc) > 0:
                s = merc.inventory.add_item(make_inventory_item("longsword"))
                if s is None:
                    break
                fillers.append(s)
            game._sync_errand_button()
            by_key = {o.key: o for o in epage.options}
            self.assertTrue(by_key["quests"].enabled)
            self.assertFalse(by_key["auction"].enabled)
            self.assertFalse(by_key["all"].enabled)
            for s in fillers:
                merc.inventory.remove_slot(s)
            game._sync_errand_button()
            by_key = {o.key: o for o in epage.options}
            self.assertTrue(by_key["all"].enabled)
            pkg_fee = by_key["all"].fee_copper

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
            game._start_errand_by_key("all")
            # Outcomes are deferred until the mercenary returns — only the upfront fee is charged now!
            self.assertIsNotNone(game.quest_log.get("q_errand_smoke"))
            self.assertEqual(len(ah.claims), 2)
            self.assertFalse(any(it is not None and it.item_id == "longsword" for it in merc.inventory.active_bag.slots))
            self.assertIsNotNone(game._errand)
            self.assertEqual(game._errand.kind, "all")
            self.assertEqual(game._errand.tasks, ("quests", "auction"))
            self.assertEqual(game._errand.fee, pkg_fee)
            self.assertEqual(game._errand.state, me.LEAVING)
            self.assertEqual(game.profile.currency.total_copper, before - pkg_fee)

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

            # Back outside: the merc fades in beside the player and delivers all deferred outcomes!
            game.current_zone = "overworld"
            game._update_merc_errand(0.1)
            self.assertIs(game.active_mercenary, merc)
            self.assertIn(merc, game.world_data.monsters)
            self.assertIsNone(game.quest_log.get("q_errand_smoke"))  # turned in on return
            self.assertEqual(len(ah.claims), 0)  # auction collected on return
            self.assertTrue(any(it is not None and it.item_id == "longsword" for it in merc.inventory.active_bag.slots))
            self.assertEqual(game.profile.currency.total_copper, before - pkg_fee + 400 + 500)
            ah.claims[:] = saved_claims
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
