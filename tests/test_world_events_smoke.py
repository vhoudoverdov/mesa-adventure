"""Offscreen smoke test: the weekly Ogre Warlord world event staged in the real game loop.

Run on demand (boots real Ursina offscreen, ~15s):
    python -m unittest -q -b tests/test_world_events_smoke.py
"""
from __future__ import annotations

import unittest


class TestWorldEventsSmoke(unittest.TestCase):
    def test_boss_spawns_party_hides_and_live_fight_resolves(self) -> None:
        from unittest.mock import PropertyMock, patch
        from ursina import mouse
        from tests.test_smoke import get_shared_offscreen_game

        _app, game = get_shared_offscreen_game()
        em = game.profile.emergence
        sim = em.world_event_sim
        # The shared game may already have rotated to another world boss: this test stages the Ogre Warlord.
        prior_spec_id, prior_specs = sim.state.spec_id, dict(sim.specs)
        sim.state.spec_id = "ogre_warlord"
        spec = sim.spec
        wd = game.world_data
        orig = (game.player.x, game.player.z, game.player.facing_deg)

        with (
            patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
            patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
        ):
            try:
                game.update()
                self.assertFalse(any(m.id == spec.boss_id and not m.removed for m in wd.monsters))  # retired corpses stay listed

                # Announce: the boss appears in the overworld list and the chat gets a system line.
                sim.state.spawn_countdown = 0.5
                sim.state.serial = 40
                sim.lead_interest = 0.0
                sim.specs[spec.event_id] = type(spec)(**{**spec.__dict__, "lead_interest": 5.0, "join_interest": 5.0})
                em.tick_game_hours(1.0)
                self.assertEqual(sim.phase, "recruiting")
                game._world_event_timer = 9.0
                game.update()
                boss = next(m for m in wd.monsters if m.id == spec.boss_id and not m.removed)
                self.assertTrue(boss.alive)
                self.assertEqual(boss.species_id, "ogre_warlord")
                self.assertTrue(any("Ogre Warlord" in msg.text for msg in game.mmo.chat_log))

                # Party recruited: their rigs are hidden while they are away.
                em.tick_game_hours(1.0)
                self.assertEqual(sim.phase, "mustering")
                party = sim.party_handles()
                self.assertGreaterEqual(len(party), 2)
                game._world_event_timer = 9.0
                game.update()
                by_handle = {sp.profile.handle: sp for sp in game.mmo.players}
                self.assertTrue(all(by_handle[h].event_away and by_handle[h].in_tavern for h in party))

                # Muster done; the player stands near the meet point, so the fight plays out live.
                em.tick_game_hours(float(spec.muster_hours))
                self.assertEqual(sim.phase, "engaged")
                sim.state.outcome = "win"
                boss.player_damage = 900  # ~17% of its HP landed by the player: a qualifying contribution
                drops_before = len(game.combat.item_drops)
                deeds_before = game.profile.emergence.guilds.player_deeds
                game.player.teleport(spec.meet[0] + 6.0, spec.meet[1] - 4.0, 0.0)
                game._world_event_timer = 9.0
                game.update()
                self.assertTrue(sim.live)
                self.assertTrue(all(by_handle[h].event_hold and not by_handle[h].event_away for h in party))
                bx = by_handle[party[0]]
                self.assertLess(((bx.x - spec.meet[0]) ** 2 + (bx.z - spec.meet[1]) ** 2) ** 0.5, 8.0)

                # Scripted party damage drains the real boss; the end of the fight kills it.
                sim.live_elapsed = 30.0
                full = boss.max_hp
                game.update()
                self.assertLess(boss.hp, full)
                sim.live_elapsed = 1e6
                game.update()
                game._world_event_timer = 9.0
                game.update()
                self.assertFalse(sim.live)
                self.assertFalse(sim.boss_alive)
                self.assertEqual(boss.hp, 0)
                # Rewards: hoard dropped at the boss's feet, player + party deeds banked, chat/Chronicle report it.
                self.assertGreaterEqual(len(game.combat.item_drops) - drops_before, spec.hoard_renowned)
                self.assertGreater(game.profile.emergence.guilds.player_deeds, deeds_before)
                self.assertTrue(all(game.profile.emergence.guilds.named_deeds.get(h, 0.0) > 0.0 for h in party))
                self.assertTrue(any("hoard" in msg.text for msg in game.mmo.chat_log))
                self.assertTrue(any("claimed its hoard" in e.text for e in game.world_history.entries[-12:]))
                self.assertTrue(all(by_handle[h].event_linger > 0.0 for h in party))  # cheering at the meet
                for _ in range(130):  # ~6.5 s of sim: they vanish from the meet and are back home
                    game.mmo.update(0.05, spec.meet[0] + 6.0, spec.meet[1] - 4.0, "day")
                self.assertTrue(all(not by_handle[h].event_hold for h in party), [(h, by_handle[h].event_hold, by_handle[h].event_linger, by_handle[h].in_tavern, by_handle[h].event_away, game.profile.emergence.visiting_explorer_handle) for h in party])
                # Each victor may add an epithet line and a gear line after the result.
                recent = game.world_history.entries[-(12 + 2 * len(party)):]
                self.assertTrue(any("felled the Ogre Warlord" in e.text for e in recent))
                self.assertTrue(all(em.careers.get(h).world_boss_kills >= 1 for h in party))
            finally:
                game.player.teleport(*orig)
                for m in list(wd.monsters):
                    if m.id == spec.boss_id:
                        m.removed = True
                sim.state.boss_alive = False
                sim.abort_live_fight()
                game.mmo.apply_event_party(set(), {})
                sim.specs, sim.state.spec_id = prior_specs, prior_spec_id
                game.update()


if __name__ == "__main__":
    unittest.main()
