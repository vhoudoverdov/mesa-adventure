"""Unit tests for evolved and new zero-GPU emergence systems."""
from __future__ import annotations

import random
import unittest

from core.black_market import FENCE_FEE_COPPER, door_fee_copper
from core.caravans import CARAVAN_STAKE
from core.currency import Currency
from core.dialogue_grammar import build_emergence_context
from core.emergence import EmergenceManager, WORLD_PULSE_CATALOG
from core.guilds import set_active_guilds
from core.history import WorldHistory
from core.quests import QuestLog
from core.work_orders import WORK_ORDER_SPECS, order_hours


class TestEmergenceEvolution(unittest.TestCase):
    def test_causal_pulse_weighting_responds_to_world_state(self) -> None:
        em = EmergenceManager(seed=42)
        fen_cond = next(c for c in WORLD_PULSE_CATALOG if c.pulse_id == "fen_mist")
        base_w = em._pulse_causal_weight(fen_cond)
        em.weather_fronts.rain_soak["fen"] = 0.9
        em.guilds.last_winner = "greenhand"
        boosted_w = em._pulse_causal_weight(fen_cond)
        self.assertGreater(boosted_w, base_w + 2.0)

    def test_dungeon_infestation_spillover_and_purge_notice(self) -> None:
        em = EmergenceManager(seed=7)
        em.living_dungeons.state("sun_tomb").infestation = 1.48
        infested = em.living_dungeons.infested_dungeons()
        self.assertTrue(any(d.dungeon_id == "sun_tomb" for d in infested))
        self.assertGreater(em.living_dungeons.biome_infestation_pressure("mesa"), 0.0)
        q = em._make_notice("hunt", 99)
        self.assertIsNotNone(q)
        assert q is not None
        self.assertIn("Purge", q.title)
        self.assertIn("Sunken Sun Tomb", q.title)

    def test_guild_champion_perks(self) -> None:
        em = EmergenceManager(seed=11)
        em.guilds.last_winner = "wayfarers"
        cur = Currency(1000)
        ok, _msg = em.caravans.dispatch_caravan(cur, market=em.market, guilds=em.guilds)
        self.assertTrue(ok)
        self.assertEqual(cur.total_copper, 1000 - int(round(CARAVAN_STAKE * 0.90)))

        em.guilds.last_winner = "ironvein"
        set_active_guilds(em.guilds)
        try:
            spec = WORK_ORDER_SPECS["faire_weapons"]
            self.assertLess(order_hours(spec), spec.hours)
        finally:
            set_active_guilds(None)

    def test_social_drift_and_mini_arc_outcomes(self) -> None:
        em = EmergenceManager(seed=19)
        aff = em.adjust_relationship("Doran", "Lyra", -0.5)
        self.assertAlmostEqual(aff, -0.5)
        self.assertAlmostEqual(em.relationship_affinity("Lyra", "Doran"), -0.5)

        sable_arc = em.mini_arcs["tavern_patron_sable"]
        em._apply_mini_arc_outcome(sable_arc)
        self.assertIn("Twilight Tea", em.pantry.daily_special)

    def test_faction_standing_modifiers_and_persistence(self) -> None:
        em = EmergenceManager(seed=23)
        self.assertEqual(door_fee_copper(em.factions), FENCE_FEE_COPPER)
        score, line = em.factions.adjust("greenwood", 55, reason="tested")
        self.assertEqual(score, 55)
        self.assertIsNotNone(line)
        self.assertEqual(em.factions.tier("greenwood"), "Trusted")
        self.assertLess(door_fee_copper(em.factions), FENCE_FEE_COPPER)
        self.assertGreater(em.factions.fence_buy_rate_bonus(), 0.0)

        # Notice turn-in grants Crownwatch standing
        ql = QuestLog()
        em.ensure_notices(ql)
        ok, _m, q = em.accept_notice(0, ql)
        self.assertTrue(ok and q is not None)
        assert q is not None
        q.objectives[0].current = q.objectives[0].target
        cur = Currency(0)
        ok2, _m2, _q2 = em.turn_in_notice(q.quest_id, ql, cur)
        self.assertTrue(ok2)
        self.assertGreater(em.factions.score("crownwatch"), 0)

    def test_named_explorer_careers_and_gear_upgrades(self) -> None:
        em = EmergenceManager(seed=29)
        lines = em.careers.note_world_boss_victory(["iron_bram"], boss_title="Ogre Warlord")
        self.assertTrue(any("Warlord-Breaker" in ln for ln in lines))
        career = em.careers.get("iron_bram")
        self.assertEqual(career.epithet, "Warlord-Breaker")
        self.assertTrue(bool(career.upgraded_slots))

        # Verify sync_to_mmo applies upgrades to a live ExplorerGear rig
        from assets.npcs.explorer_gear import build_explorer_gear

        class _FakeSP:
            def __init__(self, handle: str) -> None:
                self.handle = handle
                self.gear = build_explorer_gear(handle)

        class _FakeMMO:
            def __init__(self) -> None:
                self.players = [_FakeSP("iron_bram")]

        mmo = _FakeMMO()
        prev_rev = mmo.players[0].gear.revision
        applied = em.careers.sync_to_mmo(mmo)
        self.assertGreaterEqual(applied, 1)
        self.assertGreater(mmo.players[0].gear.revision, prev_rev)

    def test_far_shore_sim_and_maritime_demand(self) -> None:
        em = EmergenceManager(seed=31)
        em.far_shore_sim.tick_hours(48.0, season="summer")
        self.assertLess(em.far_shore_sim.waterhole_level, 0.72)
        self.assertGreater(em.far_shore_sim.maritime_export_mult(factions=em.factions), 0.8)
        self.assertIsNotNone(em.far_shore_sim.sample_rumor())

    def test_spatial_rumor_propagation_festivals_and_scars(self) -> None:
        em = EmergenceManager(seed=37)
        em.history = WorldHistory(start_hour=8.0)
        em.history.calendar.day = 10  # Spring Planting Faire
        em.record_event("A giant trout leaped at Coral Cove", origin_biome="coast")
        # Immediate local rumor in coast has 0 hops
        local = em.sample_rumor(rng=random.Random(1), biome_id="coast")
        self.assertEqual(local, "A giant trout leaped at Coral Cove")
        # Propagate across several hops
        em.tick_game_hours(12.0)
        self.assertEqual(em.festivals.active_festival_id, "spring_planting")
        self.assertGreater(em.festivals.tavern_stake_multiplier(), 1.0)
        # World scar lifecycle
        em.world_scars.add_scar("world_boss_victory", biome_id="badlands", x=-142.0, z=30.0, hours=10.0)
        self.assertEqual(len(em.world_scars.active_scars_near(-142.0, 30.0, 20.0)), 1)
        em.world_scars.tick_hours(12.0)
        self.assertEqual(len(em.world_scars.active_scars_near(-142.0, 30.0, 20.0)), 0)

    def test_dialogue_context_and_save_round_trip(self) -> None:
        em = EmergenceManager(seed=41)
        em.history = WorldHistory(start_hour=9.0)
        em.history.calendar.day = 60  # Autumn Harvest Faire
        em.factions.adjust("hearthwind", 30)
        em.careers.note_world_boss_victory(["cactus_jack"], boss_title="Yeti Patriarch")
        em.guilds.last_winner = "deepdelvers"
        em.tick_game_hours(6.0)
        em.world_scars.add_scar("world_boss_victory", biome_id="alpine", x=94.0, z=136.5, hours=20.0)

        ctx, reactive = build_emergence_context(em, biome_id="coast", rng=random.Random(2))
        self.assertIn("faction_rumor", ctx)
        self.assertIn("festival_rumor", ctx)
        self.assertIn("far_shore_rumor", ctx)
        self.assertIn("career_rumor", ctx)
        self.assertIn("guild_champion", ctx)
        self.assertTrue(len(reactive) > 0)

        blob = em.to_dict()
        em2 = EmergenceManager(seed=99)
        em2.load_dict(blob)
        self.assertEqual(em2.factions.score("hearthwind"), 30)
        self.assertEqual(em2.careers.get("cactus_jack").epithet, "Giant-Slayer")
        self.assertEqual(em2.festivals.active_festival_id, "autumn_harvest")
        self.assertEqual(len(em2.world_scars.scars), 1)
        self.assertEqual(em2.far_shore_sim.herd_sector, em.far_shore_sim.herd_sector)


if __name__ == "__main__":
    unittest.main()
