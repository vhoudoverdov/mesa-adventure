"""Realm ecology: shared pools, food-web cascades, seasons, node/roll/market hooks, spawn tickets, persistence."""
from __future__ import annotations

import random
import unittest
from types import SimpleNamespace

from core import ecology
from core.ecology import (
    FISH_BIOMES,
    HERB_BIOMES,
    MINERAL_TYPES,
    MONSTER_POOL,
    POOL_SPECS,
    EcologySim,
)
from core.emergence import EmergenceManager
from core.history import DAYS_PER_YEAR, SEASONS, WorldCalendar, WorldHistory, season_for_day


def _sim(seed: int = 3) -> EcologySim:
    return EcologySim(random.Random(seed))


def _run(sim: EcologySim, hours: int, season: str | None = None) -> None:
    for _ in range(hours):
        sim.tick_hours(1.0, season=season)


class TestCalendarSeasons(unittest.TestCase):
    def test_four_equal_seasons_wrap_the_year(self) -> None:
        self.assertEqual([season_for_day(d) for d in (0, 24, 25, 49, 50, 74, 75, 99, 100)],
                         ["spring", "spring", "summer", "summer", "autumn", "autumn", "winter", "winter", "spring"])
        self.assertEqual(WorldCalendar(day=80).season, "winter")
        self.assertEqual(len(SEASONS) * 25, DAYS_PER_YEAR)


class TestCoverage(unittest.TestCase):
    def test_every_catalog_group_has_a_pool(self) -> None:
        from assets.professions.fishing import FISH_CATALOG
        from assets.professions.herbalism import HERB_CATALOG
        from assets.professions.mining import DEPOSIT_TYPES, MINERAL_CATALOG

        for f in FISH_CATALOG:
            self.assertIn(f"fish:{f.biome}", POOL_SPECS, f.id)
        for h in HERB_CATALOG:
            self.assertIn(f"herb:{h.biome}", POOL_SPECS, h.id)
        for m in MINERAL_CATALOG:
            self.assertIn(f"mineral:{m.deposit_type}", POOL_SPECS, m.id)
        self.assertEqual(set(MINERAL_TYPES), set(DEPOSIT_TYPES))
        self.assertTrue(set(FISH_BIOMES) and set(HERB_BIOMES))

    def test_tracked_species_are_real_monsters(self) -> None:
        from assets.monsters import MONSTER_TYPES

        for sp in MONSTER_POOL:
            if sp != "pirate":  # pirate is a roaming NPC-style monster in some zones; absence is fine
                self.assertIn(sp, MONSTER_TYPES, sp)


class TestDynamics(unittest.TestCase):
    def test_untouched_realm_stays_bounded_for_years(self) -> None:
        for seed in (1, 2, 3):
            sim = _sim(seed)
            for day in range(DAYS_PER_YEAR * 3):
                for _ in range(24):
                    sim.tick_hours(1.0, season=season_for_day(day))
                for p in sim.pools.values():
                    self.assertGreaterEqual(p.pop, 0.0)
                    self.assertLessEqual(p.pop, p.spec.cap * ecology.POP_CEILING + 1e-6)
            self.assertGreater(min(p.pop / p.spec.cap for p in sim.pools.values()), 0.08)

    def test_seasons_shift_herbs_and_hibernators(self) -> None:
        sim = _sim()
        _run(sim, 24 * 24, "spring")
        spring_herb = sim.kind_abundance("herb")
        spring_w = sim.spawn_weight("frog")
        _run(sim, 24 * 25, "winter")
        self.assertLess(sim.kind_abundance("herb"), spring_herb * 0.7)
        self.assertLess(sim.spawn_weight("frog"), spring_w * 0.1)
        self.assertEqual(sim.spawn_weights()["butterfly"], 0.0)

    def test_overhunted_pool_recovers_without_help(self) -> None:
        sim = _sim()
        sim.pools["fish:valley"].pop = 1.0
        self.assertLess(sim.abundance("fish", "valley"), 0.05)
        _run(sim, 24 * 40, "summer")
        self.assertGreater(sim.abundance("fish", "valley"), 0.6)

    def test_culling_predators_cascades_to_herbs(self) -> None:
        a, b = _sim(), _sim()
        _run(a, 24 * 10, "summer")
        _run(b, 24 * 10, "summer")
        for _ in range(30):                       # a hunter wipes out the wolves and bears
            b.note_monster_kill("snow_wolf", "w", 0, 0)
            b.note_monster_kill("bear", "b", 0, 0)
        self.assertLess(b.abundance("monster", "bear"), 0.05)
        frog_gain = horse_gain = herb_loss = 0.0
        for _ in range(30):                       # days of fallout
            _run(a, 24, "summer")
            _run(b, 24, "summer")
            frog_gain = max(frog_gain, b.abundance("monster", "frog") - a.abundance("monster", "frog"))
            horse_gain = max(horse_gain, b.abundance("monster", "brown_horse") - a.abundance("monster", "brown_horse"))
            herb_loss = max(herb_loss, a.kind_abundance("herb") - b.kind_abundance("herb"))
        self.assertGreater(frog_gain, 0.05)       # prey released from predation
        self.assertGreater(horse_gain, 0.1)
        self.assertGreater(herb_loss, 0.03)       # ...then overgrazed herbs
        self.assertGreater(b.abundance("monster", "bear"), 0.8)   # and the realm heals

    def test_killing_pollinators_thins_herbs_and_node_regrowth_slows(self) -> None:
        a, b = _sim(), _sim()
        for _ in range(28):
            b.note_monster_kill("butterfly", "x", 0, 0)
        loss = slow = 0.0
        for _ in range(20):
            _run(a, 24, "summer")
            _run(b, 24, "summer")
            loss = max(loss, a.abundance("herb", "valley") - b.abundance("herb", "valley"))
            slow = max(slow, b.regrowth_mult("herb", "valley") - a.regrowth_mult("herb", "valley"))
        self.assertGreater(loss, 0.02)
        self.assertGreater(slow, 0.02)

    def test_overhunting_raiders_makes_roads_safer(self) -> None:
        sim = _sim()
        base = sim.supply_mult("tonics")
        for _ in range(18):
            sim.note_monster_kill("goblin", "g", 0, 0)
        self.assertGreater(sim.supply_mult("tonics"), base)
        self.assertGreater(sim.supply_mult("steel"), 1.0)


class TestHooks(unittest.TestCase):
    def tearDown(self) -> None:
        ecology.set_active_ecology(None)

    def test_neutral_without_an_active_ecology(self) -> None:
        self.assertIsNone(ecology.active_ecology())
        from assets.professions.fishing import roll_fish_catch

        sp, _, _ = roll_fish_catch("valley", "DAY", 1, rng=random.Random(2))
        self.assertTrue(sp.id)

    def test_rare_fish_vanish_first_from_a_depleted_pool(self) -> None:
        from assets.professions.fishing import FISH_CATALOG, roll_fish_catch

        def rare_share(sim: EcologySim | None) -> float:
            ecology.set_active_ecology(sim)
            rng = random.Random(11)
            hits = sum(roll_fish_catch("mesa", "DAY", 5, rng=rng)[0].rarity in ("rare", "mythic") for _ in range(3000))
            return hits / 3000.0

        self.assertTrue(any(f.biome == "mesa" and f.rarity in ("rare", "mythic") for f in FISH_CATALOG))
        full = rare_share(_sim())
        thin = _sim()
        thin.pools["fish:mesa"].pop = 3.0
        self.assertLess(rare_share(thin), full * 0.6)

    def test_herb_gather_draws_pool_and_lengthens_regrowth(self) -> None:
        from assets.professions.core import PlayerProfile
        from assets.professions.herbalism import HERB_CATALOG, HerbNode, gather_herb_node

        spec = next(h for h in HERB_CATALOG if h.biome == "valley")
        sim = _sim()
        ecology.set_active_ecology(sim)
        profile = PlayerProfile()
        before = sim.abundance("herb", "valley")
        node = HerbNode("n1", spec.id, "valley", 0.0, 0.0, 0.0)
        gather_herb_node(node, profile, random.Random(1))
        self.assertLess(sim.abundance("herb", "valley"), before)
        base = node.respawn_duration
        self.assertGreaterEqual(node.respawn_timer, base)
        sim.pools["herb:valley"].pop = 2.0
        node2 = HerbNode("n2", spec.id, "valley", 1.0, 0.0, 0.0)
        gather_herb_node(node2, profile, random.Random(1))
        self.assertGreater(node2.respawn_timer, base * 3.0)

    def test_market_supply_and_demand_follow_the_season_and_pools(self) -> None:
        em = EmergenceManager(seed=9)
        eco = em.ecology
        self.assertIs(em.market.ecology, eco)
        eco.season_idx = 3
        self.assertGreater(eco.demand_mult("meals"), 1.2)
        eco.season_idx = 0
        self.assertLess(eco.demand_mult("meals"), 1.0)
        full = eco.supply_mult("herbs")
        for k, p in eco.pools.items():
            if k.startswith("herb:"):
                p.pop *= 0.2
        self.assertLess(eco.supply_mult("herbs"), full * 0.5)

    def test_npc_gatherers_draw_down_the_shared_pools(self) -> None:
        em = EmergenceManager(seed=4)
        eco = em.ecology
        before = eco.kind_abundance("herb")
        em.market.tick_hours(1.0)          # market alone (no ecology regrowth step): gatherers only draw down
        self.assertLess(eco.kind_abundance("herb"), before)
        eco2 = _sim()
        eco2.note_npc_harvest("herbs", 400.0)
        self.assertLess(eco2.kind_abundance("herb"), 0.9)

    def test_season_comes_from_the_world_calendar_and_is_chronicled(self) -> None:
        em = EmergenceManager(seed=2)
        hist = WorldHistory()
        em.history = hist
        hist.calendar.day = 26
        em.tick_game_hours(1.0)
        self.assertEqual(em.ecology.season, "summer")
        self.assertTrue(any("summer" in e.text.lower() for e in hist.entries))

    def test_long_run_through_emergence_stays_sane(self) -> None:
        from tests._mesa_base import get_shared_emergence_year_run

        em, _hist, _samples = get_shared_emergence_year_run()
        for g in ("ore", "herbs", "fish"):
            self.assertGreater(em.market.index(g), 0.0)
        self.assertGreater(min(p.pop / p.spec.cap for p in em.ecology.pools.values()), 0.05)


def _dead_monster(sid: str, mid: str) -> SimpleNamespace:
    return SimpleNamespace(
        alive=False, removed=True, species_id=sid, id=mid, x=5.0, z=6.0, home_x=5.0, home_z=6.0,
        temperament="passive", _initial_facing_deg=30.0, _spawn_seed=77, is_player_ally=False, is_summoned=False,
    )


class TestSpawnTickets(unittest.TestCase):
    def test_kill_is_counted_once_and_replaced_in_season(self) -> None:
        sim = _sim()
        husk = _dead_monster("squirrel", "sq_1")
        self.assertEqual(sim.sync_kills([husk]), 1)
        self.assertEqual(sim.sync_kills([husk]), 0)
        self.assertEqual(len(sim.tickets), 1)
        _run(sim, 24 * 8, "spring")
        ready = sim.pop_ready_spawns()
        self.assertEqual([t.mid for t in ready], ["sq_1"])
        self.assertEqual((ready[0].x, ready[0].temperament, ready[0].seed), (5.0, "passive", 77))

    def test_hibernators_do_not_return_in_winter_and_untracked_species_are_ignored(self) -> None:
        sim = _sim()
        sim.sync_kills([_dead_monster("frog", "f1"), _dead_monster("skeleton", "s1")])
        self.assertEqual(len(sim.tickets), 1)
        _run(sim, 24 * 20, "winter")
        self.assertEqual(sim.pop_ready_spawns(), [])
        _run(sim, 24 * 25, "spring")
        self.assertEqual(len(sim.pop_ready_spawns()), 1)

    def test_manager_respawns_into_the_monster_list_and_drops_the_husk(self) -> None:
        em = EmergenceManager(seed=1)
        husk = _dead_monster("squirrel", "sq_9")
        monsters = [husk]
        made = SimpleNamespace(removed=False, alive=True, id="sq_9~1", species_id="squirrel")
        em.tick_ecology_spawns(1.1, monsters, lambda t: made)      # records the kill
        for _ in range(24 * 8):
            em.ecology.tick_hours(1.0, season="spring")
        self.assertEqual(em.tick_ecology_spawns(1.1, monsters, lambda t: made), 1)
        self.assertEqual([m.id for m in monsters], ["sq_9~1"])


    def test_roster_monsters_outside_any_pool_respawn_but_chests_and_strangers_do_not(self) -> None:
        sim = _sim()
        sim.bind_roster([SimpleNamespace(id="hound_1"), SimpleNamespace(id="chest_1")])
        sim.sync_kills([
            _dead_monster("wyrd_hound", "hound_1"), _dead_monster("loot_chest", "chest_1"),
            _dead_monster("skeleton", "not_on_roster"),
        ])
        self.assertEqual([t.mid for t in sim.tickets], ["hound_1"])
        _run(sim, 24 * 3, "winter")
        self.assertEqual([t.mid for t in sim.pop_ready_spawns()], ["hound_1"])

    def test_hunted_out_pool_still_trickles_back(self) -> None:
        sim = _sim()
        sim.pools["monster:predators"].pop = 0.0
        self.assertGreater(sim.spawn_weight("bear"), 0.0)

    def test_due_monster_waits_until_the_player_has_left(self) -> None:
        sim = _sim()
        sim.sync_kills([_dead_monster("squirrel", "sq_1")])
        _run(sim, 24 * 8, "spring")
        self.assertEqual(sim.pop_ready_spawns(avoid=(6.0, 6.0)), [])
        self.assertEqual(len(sim.pop_ready_spawns(avoid=(500.0, 500.0))), 1)

    def test_kills_stay_dead_after_a_reload(self) -> None:
        sim = _sim()
        sim.bind_roster([SimpleNamespace(id="bear_1"), SimpleNamespace(id="bear_2")])
        sim.sync_kills([_dead_monster("bear", "bear_1")])
        reloaded = _sim()
        reloaded.load_dict(sim.to_dict())
        fresh = [SimpleNamespace(id="bear_1"), SimpleNamespace(id="bear_2")]
        reloaded.bind_roster(fresh)
        self.assertEqual([m.id for m in fresh], ["bear_2"])

    def test_duplicate_tickets_from_an_older_save_collapse_to_one(self) -> None:
        sim = _sim()
        row = ["bear", "bear_1", 0.0, 0.0, "passive", 0.0, 1, 5.0]
        sim.load_dict({"tickets": [[*row, 1], [*row, 2]]})
        self.assertEqual(len(sim.tickets), 1)


class TestPersistence(unittest.TestCase):
    def test_round_trip_keeps_pools_season_and_tickets(self) -> None:
        sim = _sim()
        _run(sim, 100, "autumn")
        sim.note_harvest("herb", "valley", 5.0)
        sim.sync_kills([_dead_monster("frog", "f1")])
        em = EmergenceManager(seed=1)
        em.ecology = sim
        data = em.to_dict()
        em2 = EmergenceManager(seed=2)
        em2.load_dict(data)
        self.assertEqual(em2.ecology.season, "autumn")
        self.assertAlmostEqual(em2.ecology.abundance("herb", "valley"), sim.abundance("herb", "valley"), places=2)
        self.assertEqual([t.mid for t in em2.ecology.tickets], ["f1"])

    def test_bad_save_data_is_ignored(self) -> None:
        sim = _sim()
        sim.load_dict({"pools": {"herb:valley": "x", "nope": 1}, "tickets": [[1, 2]], "season_idx": "bad"})
        sim.load_dict("garbage")
        self.assertGreaterEqual(sim.abundance("herb", "valley"), 0.0)


if __name__ == "__main__":
    unittest.main()
