"""Headless unit tests for Living Dungeons (#1), Astral Tides (#3), Weather Fronts (#5), and Tavern Patron Games (#7)."""
from __future__ import annotations

import random
import unittest

from assets.combat.controller import CombatController
from core.astral import AstralTidesSim, set_active_astral
from core.dialogue_grammar import build_emergence_context
from core.economy import staff_recharge_cost_per_charge
from core.emergence import EmergenceManager, TAVERN_GAMERS
from core.history import WorldHistory
from core.item_market import ItemMarket, Lot
from core.living_dungeons import (
    MAX_LOST_LOTS,
    LivingDungeonsSim,
    dungeon_display_name,
    set_active_living_dungeons,
)
from core.stats import CharacterStats
from core.weather_fronts import WeatherFront, WeatherFrontsSim, set_active_weather_fronts


class TestEmergenceExtensions(unittest.TestCase):
    def tearDown(self) -> None:
        set_active_living_dungeons(None)
        set_active_astral(None)
        set_active_weather_fronts(None)

    # --- 1. Living Dungeons & Lost Relics -------------------------------------------------------------------
    def test_living_dungeons_lost_relic_lifecycle_and_chest_recovery(self) -> None:
        em = EmergenceManager(seed=101)
        im = em.item_market
        ld = em.living_dungeons
        im.ensure_seeded()

        # Mark a lot lost in Crownwatch Catacombs
        lot = im.mark_lot_lost("crownwatch_catacombs", rng=random.Random(7))
        self.assertIsNotNone(lot)
        assert lot is not None
        self.assertEqual(lot.lost_in, "crownwatch_catacombs")
        self.assertIn("lost in Crownwatch Catacombs", im.status_clause(lot))
        self.assertEqual(len(im.lost_lots("crownwatch_catacombs")), 1)

        # Lost lots are skipped by patron trades and survive persistence
        saved_im = im.to_dict()
        im2 = ItemMarket(random.Random(99), em.market)
        im2.load_dict(saved_im)
        self.assertEqual(len(im2.lost_lots("crownwatch_catacombs")), 1)
        self.assertEqual(im2.lost_lots("crownwatch_catacombs")[0].uid, lot.uid)

        # Legacy 18-element Lot rows still load cleanly
        legacy_row = lot.to_list()[:18]
        parsed_legacy = Lot.from_list(legacy_row)
        self.assertIsNotNone(parsed_legacy)
        assert parsed_legacy is not None
        self.assertEqual(parsed_legacy.lost_in, "")

        # CombatController chest break inside crownwatch_catacombs recovers the exact lost relic
        set_active_living_dungeons(ld)
        cc = CombatController()
        cc.emergence = em
        cc.active_dungeon_theme = "crownwatch_catacombs"
        ld.note_player_enter("crownwatch_catacombs")
        drops = []
        for _ in range(2):
            drops.extend(cc.spawn_tomb_chest_items(0.0, 0.0, 0.0, rng=random.Random(12), count=1))
            if not im.lost_lots("crownwatch_catacombs"):
                break
        self.assertEqual(len(im.lost_lots("crownwatch_catacombs")), 0)
        self.assertTrue(any(d.item.item_id == lot.item_id for d in drops))
        self.assertGreaterEqual(ld.total_recoveries, 1)

    def test_living_dungeons_offscreen_delves_respect_lost_lot_cap_and_persist(self) -> None:
        em = EmergenceManager(seed=202)
        em.history = WorldHistory()
        for _ in range(30):
            em.tick_game_hours(6.0)
        self.assertGreater(em.living_dungeons.total_delves, 0)
        self.assertLessEqual(len(em.item_market.lost_lots()), MAX_LOST_LOTS)

        blob = em.to_dict()
        em2 = EmergenceManager(seed=999)
        em2.load_dict(blob)
        self.assertEqual(em2.living_dungeons.total_delves, em.living_dungeons.total_delves)
        self.assertEqual(dungeon_display_name("crownwatch_catacombs"), "Crownwatch Catacombs")

    # --- 3. Astral Tides, Leylines & Madame Sybil Forecasts -------------------------------------------------
    def test_astral_tides_coupling_and_sybil_forecasts(self) -> None:
        ast = AstralTidesSim(rng=random.Random(303))
        # Find a Full Moon day and a New Moon day
        ast.world_hours = 7.0 * 24.0  # day 7 of 14-day lunar cycle -> Full Moon
        full_snap = ast.current()
        self.assertEqual(full_snap.lunar_name, "Full Moon")
        self.assertGreater(ast.charge_refresh_mult(), 1.0)
        self.assertLess(ast.recharge_cost_mult(), 1.0)
        self.assertGreater(ast.alchemy_quintessence_bonus(), 0.0)

        set_active_astral(ast)
        full_cost = staff_recharge_cost_per_charge(2000, 10)
        full_regen = CharacterStats().charge_regen_multiplier

        ast.world_hours = 0.2 * 24.0  # New Moon
        self.assertEqual(ast.current().lunar_name, "New Moon")
        new_cost = staff_recharge_cost_per_charge(2000, 10)
        new_regen = CharacterStats().charge_regen_multiplier
        self.assertGreater(new_cost, full_cost)
        self.assertLess(new_regen, full_regen)
        self.assertGreater(ast.element_damage_mult("shadow"), 1.0)

        # Sybil & Orin produce meaningful diegetic text
        em = EmergenceManager(seed=404)
        forecast = em.astral.sybil_forecast(
            market=em.market,
            item_market=em.item_market,
            weather_fronts=em.weather_fronts,
            living_dungeons=em.living_dungeons,
        )
        self.assertTrue(len(forecast) > 15)
        self.assertTrue(len(em.astral.orin_aside()) > 15)

        # Persistence round-trip
        blob = ast.to_dict()
        ast2 = AstralTidesSim()
        ast2.load_dict(blob)
        self.assertAlmostEqual(ast2.world_hours, ast.world_hours, places=1)

    # --- 5. Traveling Weather Fronts & Hydrology ------------------------------------------------------------
    def test_weather_fronts_drift_hydrology_and_atmosphere(self) -> None:
        em = EmergenceManager(seed=505)
        wf = em.weather_fronts
        # Place a strong storm directly over Emerald Valley (-8, 124)
        wf.fronts = [WeatherFront("storm", -8.0, 124.0, 2.0, 0.0, radius=90.0, intensity=0.9, hours_left=20.0)]
        self.assertGreater(wf.fishing_bite_mult("valley"), 1.1)
        self.assertGreater(wf.element_damage_mult("valley", "lightning"), 1.0)
        self.assertLess(wf.element_damage_mult("valley", "fire"), 1.0)
        self.assertLess(em.fishing_wait_multiplier("valley"), 1.0)

        # Atmosphere tint responds smoothly inside the storm
        rgb_m, rng_s, sun_s = wf.atmosphere_tint(-8.0, 124.0)
        self.assertLess(rng_s, 0.95)
        self.assertLess(sun_s, 0.95)
        self.assertTrue(all(0.5 <= c <= 1.1 for c in rgb_m))

        # Tick several hours -> rain_soak builds up -> post-rain herb shiny bonus activates
        wf.tick_hours(6.0, season="spring", ecology=em.ecology)
        self.assertGreater(wf.rain_soak["valley"], 0.35)
        self.assertGreater(wf.herb_shiny_bonus("valley"), 0.0)
        self.assertGreater(em.herb_shiny_bonus("valley"), 0.0)

        # Persistence round-trip
        blob = wf.to_dict()
        wf2 = WeatherFrontsSim()
        wf2.load_dict(blob)
        self.assertGreater(len(wf2.fronts), 0)
        self.assertAlmostEqual(wf2.rain_soak["valley"], wf.rain_soak["valley"], places=2)

    # --- 7 (Subset). Tavern Patron Matches & Reactions ------------------------------------------------------
    def test_tavern_patron_games_purses_streaks_and_reactions(self) -> None:
        em = EmergenceManager(seed=707)
        em.history = WorldHistory()
        # Run ~20 in-game days of hourly ticks to exercise matches, streaks, rounds, and bust-outs
        saw_reaction = False
        for _ in range(40):
            evs = em.tick_game_hours(6.0)
            if any("bought a round" in e or "pawned a keepsake" in e or "tab-recovery" in e for e in evs):
                saw_reaction = True
        self.assertTrue(saw_reaction)
        # Patrons should have game memories and varied purses
        patron_mems = [m for pid, _ in TAVERN_GAMERS for m in em.get_npc_state(pid).memories]
        self.assertTrue(any("Poker Dice" in m or "Tavern Darts" in m or "free mug" in m for m in patron_mems))
        # Rounds and thirsty nights drain the casks; a fresh delivery comes in before they run dry
        self.assertLess(em.pantry.ale, 90.0)
        self.assertGreaterEqual(em.pantry.ale, 20.0)

        # Dialogue grammar surfaces new emergence rumors cleanly
        ctx, _reactive = build_emergence_context(em, rng=random.Random(11))
        self.assertIn("astral_rumor", ctx)
        self.assertIn("weather_rumor", ctx)
        self.assertIn("delve_rumor", ctx)


if __name__ == "__main__":
    unittest.main()
