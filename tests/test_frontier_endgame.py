"""Headless unit tests for post-T5 Frontier Outposts progressions:
1. Offensive Campaigns, Relief Columns & Regiment Veterancy
2. T5 Citadel Specializations (Foundry, Relay, Staging, Apothecary)
3. Network Synergy (Fortified Corridors, Mutual Relief), Grand Siege & Symmetrical Hostile Mirror
4. Far Shore Footholds, Maritime Regiment Shipping & Far Shore War Table
"""
from __future__ import annotations

import math
import random
import unittest

from core.currency import Currency
from core.far_shore_sim import FarShoreSim
from core.fort_garrison import (
    FULL_STRENGTH,
    SHIP_REGIMENT_FEE,
    SPECIALIZATION_FEE,
    FortHoldings,
    charter_cap,
    refit_cost,
    vet_rank,
)
from core.frontier_outposts import (
    FrontierOutpostsSim,
    war_spoils_bounty,
)
from core.frontier_outposts_site import (
    ALL_OUTPOST_SITES,
    FAR_SHORE_OUTPOST_SITES,
    OUTPOST_SITE_BY_ID,
    OUTPOST_SITES,
    is_far_site,
)
from core.living_dungeons import LivingDungeonsSim
from core.war_table import (
    ASSAULT_KEEP_CELLS,
    ASSAULT_WALL_COL,
    GARRISON,
    GRAND_SIEGE_ROUNDS,
    RAIDERS,
    WarTableAI,
    WarTableBattle,
    assault_battle,
    raid_battle,
)
from world import farshore_data as fs


def _make_friendly_t5(fo: FrontierOutpostsSim, site_id: str, *, charter: bool = True, treasury: int = 10_000) -> None:
    st = fo.states[site_id]
    st.stage = "thriving_post"
    st.tier = 5
    st.build_hours = 600.0
    st.control = 90.0
    st.player_contrib = 80.0
    st.skirmish = None
    st.sync_prosperity()
    if charter and not fo.holdings.is_chartered(site_id):
        h = fo.holdings.add_charter(site_id, st.occupation_serial)
        h.treasury = treasury


def _make_hostile_t5(fo: FrontierOutpostsSim, site_id: str, *, tier: int = 5, sabotaged: bool = False) -> None:
    st = fo.states[site_id]
    st.stage = "raider_camp"
    st.tier = tier
    st.build_hours = 600.0 if tier >= 5 else 360.0
    st.control = -85.0
    st.sabotaged = sabotaged
    st.skirmish = None
    st.sync_prosperity()


class TestVeterancyAndOffensiveCampaigns(unittest.TestCase):
    def test_veterancy_promotion_persistence_and_war_table_bonuses(self) -> None:
        fo = FrontierOutpostsSim(seed=42)
        _make_friendly_t5(fo, "badlands_pass")
        ok, _ = fo.hire_troop("badlands_pass", "shieldwall")
        self.assertTrue(ok)
        ok, _ = fo.hire_troop("badlands_pass", "shieldwall")
        self.assertTrue(ok)
        h = fo.holdings.forts["badlands_pass"]
        self.assertEqual(h.vet_ranks("shieldwall"), [0, 0])

        # Win 1 battle -> Veteran (rank 1), win 2 more -> Elite (rank 2)
        fo.holdings.apply_battle("badlands_pass", "Sunscorch Pass", {"shieldwall": [8, 10]}, "b1")
        self.assertEqual(h.vet_ranks("shieldwall"), [1, 1])
        fo.holdings.apply_battle("badlands_pass", "Sunscorch Pass", {"shieldwall": [9, 9]}, "b2")
        fo.holdings.apply_battle("badlands_pass", "Sunscorch Pass", {"shieldwall": [9, 9]}, "b3")
        self.assertEqual(h.vet_ranks("shieldwall"), [2, 2])
        self.assertEqual(vet_rank(3), 2)

        # Persistence round-trip preserves veterancy
        raw = fo.to_dict()
        fo2 = FrontierOutpostsSim(seed=42)
        fo2.load_dict(raw)
        self.assertEqual(fo2.holdings.forts["badlands_pass"].vet_ranks("shieldwall"), [2, 2])

        # War Table applies Veteran/Elite bonuses (+2 nerve at Elite)
        b = assault_battle(
            "badlands_pass", "fen_causeway", target_tier=3,
            troops={"shieldwall": 1}, strengths={"shieldwall": [10]},
            veterancies={"shieldwall": [3]}, heroes=("badlands_kade",), seed=123,
        )
        sw = next(u for u in b.units if u.kind == "shieldwall")
        self.assertEqual(sw.vet, 2)
        self.assertEqual(sw.max_nerve, sw.cls.nerve + 2)
        self.assertEqual(sw.nerve, sw.cls.nerve + 2)

    def test_assault_mode_barricades_sappers_and_settlement(self) -> None:
        fo = FrontierOutpostsSim(seed=77)
        _make_friendly_t5(fo, "badlands_pass", treasury=20_000)
        _make_hostile_t5(fo, "fen_causeway", tier=4, sabotaged=False)
        for u in ("captain", "shieldwall", "shieldwall", "sapper", "ballista", "crossbowman"):
            self.assertTrue(fo.hire_troop("badlands_pass", u)[0])

        self.assertIn("fen_causeway", fo.assault_targets("badlands_pass"))
        b = fo.build_assault_battle("badlands_pass", "fen_causeway")
        self.assertIsNotNone(b)
        assert b is not None
        self.assertTrue(b.is_assault)
        self.assertEqual(b.wall_col, ASSAULT_WALL_COL)
        self.assertEqual(b.keep_cells, ASSAULT_KEEP_CELLS)
        self.assertTrue(b.altar_aura)  # T4 unsabotaged Monster altar

        # Serialization round-trip preserves assault mode & altar aura
        b2 = WarTableBattle.from_dict(b.to_dict())
        self.assertIsNotNone(b2)
        assert b2 is not None
        self.assertTrue(b2.is_assault)
        self.assertTrue(b2.altar_aura)

        # Force a Garrison victory and settle -> target razed to Explorer bivouac T1
        b.winner = GARRISON
        b.reason = "Your column seized the enemy bastion!"
        rep = fo.settle_assault("badlands_pass", "fen_causeway", b)
        self.assertIsNotNone(rep)
        assert rep is not None
        self.assertTrue(rep.won)
        self.assertEqual(rep.razed_tier, 4)
        self.assertEqual(fo.states["fen_causeway"].stage, "bivouac")
        self.assertEqual(fo.states["fen_causeway"].tier, 1)
        # Origin fort stays chartered
        self.assertTrue(fo.holdings.is_chartered("badlands_pass"))

        # Defeat on assault does NOT forfeit origin fort
        _make_hostile_t5(fo, "dwarven_approach", tier=5)
        b_loss = fo.build_assault_battle("badlands_pass", "dwarven_approach")
        assert b_loss is not None
        b_loss.winner = RAIDERS
        b_loss.reason = "The enemy stronghold held out."
        rep_loss = fo.settle_assault("badlands_pass", "dwarven_approach", b_loss)
        assert rep_loss is not None
        self.assertFalse(rep_loss.won)
        self.assertTrue(fo.holdings.is_chartered("badlands_pass"))

    def test_relief_column_dispatch_and_raid_integration(self) -> None:
        fo = FrontierOutpostsSim(seed=99)
        _make_friendly_t5(fo, "badlands_pass")
        _make_friendly_t5(fo, "fen_causeway")
        self.assertTrue(fo.hire_troop("badlands_pass", "shieldwall")[0])
        self.assertTrue(fo.hire_troop("badlands_pass", "crossbowman")[0])
        self.assertTrue(fo.hire_troop("fen_causeway", "militia")[0])

        from core.frontier_outposts import ActiveSkirmish
        fo.states["fen_causeway"].skirmish = ActiveSkirmish(
            kind="raid_assault", explorer_handles=("fen_fiona", "forest_rowan"), serial=1,
        )
        self.assertIn("fen_causeway", fo.relief_targets("badlands_pass"))
        ok, _msg = fo.send_relief("badlands_pass", "fen_causeway")
        self.assertTrue(ok)
        self.assertEqual(len(fo.states["fen_causeway"].skirmish.relief), 2)

        b = fo.raid_battle("fen_causeway")
        relief_units = [u for u in b.units if u.source == "relief"]
        self.assertEqual(len(relief_units), 2)


class TestCitadelSpecializations(unittest.TestCase):
    def test_all_four_wings_effects_and_persistence(self) -> None:
        fo = FrontierOutpostsSim(seed=11)
        _make_friendly_t5(fo, "badlands_pass", treasury=8_000)
        _make_friendly_t5(fo, "fen_causeway", treasury=8_000)
        _make_friendly_t5(fo, "taiga_ridge", treasury=8_000)
        _make_friendly_t5(fo, "dwarven_approach", treasury=8_000)

        # Foundry: -35% refit cost, extra forge output
        ok, _ = fo.dedicate_citadel("badlands_pass", "foundry")
        self.assertTrue(ok)
        self.assertEqual(fo.holdings.forts["badlands_pass"].treasury, 8_000 - SPECIALIZATION_FEE)
        self.assertLess(refit_cost("shieldwall", foundry=True), refit_cost("shieldwall", foundry=False))

        # Relay: lowers caravan risk on linked route
        risk_before = fo.caravan_risk_multiplier("dwarven_ore")
        ok, _ = fo.dedicate_citadel("dwarven_approach", "relay")
        self.assertTrue(ok)
        self.assertLess(fo.caravan_risk_multiplier("dwarven_ore"), risk_before)

        # Staging: negative infestation delta on linked biomes
        ok, _ = fo.dedicate_citadel("fen_causeway", "staging")
        self.assertTrue(ok)
        deltas = fo.dungeon_infestation_deltas()
        self.assertLess(deltas.get("dark_forest", 0.0), 0.0)

        # Apothecary: aura covers self and adjacent fort + extra medic heal on War Table
        ok, _ = fo.dedicate_citadel("taiga_ridge", "apothecary")
        self.assertTrue(ok)
        self.assertTrue(fo.has_apothecary_aura("taiga_ridge"))
        self.assertTrue(fo.has_apothecary_aura("fen_causeway"))
        self.assertTrue(fo.hire_troop("taiga_ridge", "medic")[0])
        b = assault_battle(
            "taiga_ridge", "hollow_glade", target_tier=2,
            troops={"medic": 1, "militia": 1}, strengths={"medic": [10], "militia": [10]},
            heroes=("taiga_astrid",), seed=5, specialization="apothecary",
        )
        med = next(u for u in b.units if u.kind == "medic")
        self.assertEqual(med.uses, med.cls.uses + 1)

        # Round-trip save
        fo2 = FrontierOutpostsSim(seed=11)
        fo2.load_dict(fo.to_dict())
        self.assertEqual(fo2.holdings.specialization_of("badlands_pass"), "foundry")
        self.assertEqual(fo2.holdings.specialization_of("dwarven_approach"), "relay")


class TestCorridorsGrandSiegeAndHostileMirror(unittest.TestCase):
    def test_corridor_mutual_treasury_relief_prevents_desertion(self) -> None:
        fo = FrontierOutpostsSim(seed=21)
        _make_friendly_t5(fo, "badlands_pass", treasury=5_000)
        _make_friendly_t5(fo, "fen_causeway", treasury=5_000)
        self.assertIn(("badlands_pass", "fen_causeway"), fo.linked_t5_corridors())
        self.assertTrue(fo.hire_troop("fen_causeway", "shieldwall")[0])  # wage 100c

        # Drain fen_causeway treasury right before payday; sister fort badlands_pass covers it!
        h_fen = fo.holdings.forts["fen_causeway"]
        h_bad = fo.holdings.forts["badlands_pass"]
        h_fen.treasury = 10
        h_fen.wage_hours_left = 1.0
        bad_before = h_bad.treasury
        fo.tick_hours(1.0)
        self.assertEqual(h_fen.count("shieldwall"), 1)  # no desertion!
        self.assertLess(h_bad.treasury, bad_before)

    def test_grand_siege_warlord_and_marshal_commission(self) -> None:
        fo = FrontierOutpostsSim(seed=33)
        for sid in ("badlands_pass", "fen_causeway", "taiga_ridge", "dwarven_approach"):
            _make_friendly_t5(fo, sid, charter=(sid == "badlands_pass"), treasury=15_000)
        self.assertTrue(fo.hire_troop("badlands_pass", "captain")[0])
        self.assertTrue(fo.hire_troop("badlands_pass", "shieldwall")[0])

        # Force flashpoint roll -> triggers Grand Siege
        fo.next_flashpoint_h = 0.5
        fo.tick_hours(1.0)
        sk = fo.states["badlands_pass"].skirmish
        self.assertIsNotNone(sk)
        assert sk is not None
        self.assertTrue(sk.grand_siege)

        b = fo.raid_battle("badlands_pass")
        self.assertEqual(b.mode, "grand_siege")
        self.assertEqual(b.max_rounds, GRAND_SIEGE_ROUNDS)
        self.assertTrue(any(u.cls.class_id == "warlord" for u in b.units))

        self.assertTrue(fo.begin_command("badlands_pass", b))
        b.winner = GARRISON
        b.reason = "The Coalition broke."
        rep = fo.settle_command("badlands_pass")
        assert rep is not None
        self.assertTrue(rep.grand_siege_won)
        self.assertEqual(fo.grand_sieges_won, 1)
        self.assertTrue(fo.has_marshal_commission())
        self.assertEqual(charter_cap(500.0, marshal_commission=True), 5)

    def test_symmetrical_hostile_mirror_gauntlets_projections_and_dread_hegemony(self) -> None:
        fo = FrontierOutpostsSim(seed=44)
        # Build a 4-site unsabotaged Monster T5 Dread Hegemony
        for sid in ("badlands_pass", "fen_causeway", "taiga_ridge", "dwarven_approach"):
            _make_hostile_t5(fo, sid, tier=5, sabotaged=False)
        self.assertTrue(fo.dread_hegemony_active())
        self.assertGreaterEqual(len(fo.linked_hostile_t5_corridors()), 3)
        self.assertEqual(fo.hostile_bastion_projection("badlands_pass"), "plunder")
        self.assertEqual(fo.hostile_bastion_projection("fen_causeway"), "hex")
        self.assertEqual(fo.hostile_bastion_projection("dwarven_approach"), "war_forge")

        # Dread Hegemony pays +50% crusade war spoils
        base_c, _, _, _ = war_spoils_bounty(5, dread_hegemony=False)
        crus_c, _, _, _ = war_spoils_bounty(5, dread_hegemony=True)
        self.assertGreater(crus_c, base_c)

        # Infestation pushes UP in LivingDungeonsSim during hourly tick
        ld = LivingDungeonsSim(rng=random.Random(1))
        deltas = fo.dungeon_infestation_deltas()
        self.assertGreater(deltas.get("dark_forest", 0.0), 0.0)
        before_inf = {did: d.infestation for did, d in ld.states.items()}
        fo.tick_hours(2.0, living_dungeons=ld)
        self.assertTrue(any(ld.states[did].infestation > before_inf[did] for did in ld.states))

        # Sabotaging a Bastion suppresses its projection and breaks its Raider Gauntlet link
        ok, _, _ = fo.sabotage_outpost("badlands_pass")
        self.assertTrue(ok)
        self.assertEqual(fo.hostile_bastion_projection("badlands_pass"), "")
        self.assertEqual(fo.hostile_corridor_neighbors("badlands_pass"), [])
        self.assertFalse(fo.dread_hegemony_active())


class TestFarShoreFootholds(unittest.TestCase):
    def test_far_shore_sites_coordinates_shipping_and_hostile_mirror(self) -> None:
        self.assertEqual(len(OUTPOST_SITES), 6)
        self.assertEqual(len(FAR_SHORE_OUTPOST_SITES), 2)
        self.assertEqual(len(ALL_OUTPOST_SITES), 8)
        for site in FAR_SHORE_OUTPOST_SITES:
            self.assertTrue(is_far_site(site.site_id))
            self.assertTrue(fs.is_far(site.x))
            self.assertGreater(fs.terrain_height(site.x, site.z), fs.SEA_LEVEL)

        fo = FrontierOutpostsSim(seed=55)
        # Frontline counts stay strictly 6 near-side sites
        self.assertEqual(sum(fo.frontline_counts()), 6)

        # Far Shore charter blocked without Marshal's Commission
        fo.states["wyrmfall_beachhead"].stage = "waystation"
        fo.states["wyrmfall_beachhead"].tier = 2
        fo.states["wyrmfall_beachhead"].player_contrib = 60.0
        ok, why = fo.can_charter("wyrmfall_beachhead", player_deeds=400.0)
        self.assertFalse(ok)
        self.assertIn("Marshal", why)

        # Unlock Marshal's Commission via 2 near-side T5 Citadels + friendly Saltwind Waypost
        _make_friendly_t5(fo, "cove_waypost", charter=True, treasury=8_000)
        _make_friendly_t5(fo, "dwarven_approach", charter=False)
        self.assertTrue(fo.has_marshal_commission())
        cur = Currency(50_000)
        ok, _, _ = fo.buy_charter("wyrmfall_beachhead", cur, player_deeds=400.0)
        self.assertTrue(ok)

        # Ship a veteran regiment from cove_waypost -> wyrmfall_beachhead
        self.assertTrue(fo.hire_troop("cove_waypost", "shieldwall")[0])
        fo.holdings.forts["cove_waypost"].set_strengths("shieldwall", [9], [3])
        cove_t_before = fo.holdings.forts["cove_waypost"].treasury
        ok, _ = fo.ship_regiment("cove_waypost", "wyrmfall_beachhead", "shieldwall")
        self.assertTrue(ok)
        self.assertEqual(fo.holdings.forts["cove_waypost"].treasury, cove_t_before - SHIP_REGIMENT_FEE)
        self.assertEqual(fo.holdings.forts["wyrmfall_beachhead"].strengths("shieldwall"), [9])
        self.assertEqual(fo.holdings.forts["wyrmfall_beachhead"].vet_ranks("shieldwall"), [2])

        # Far Shore War Table battle auto-resolves cleanly with Far Shore species
        b = raid_battle(
            "wyrmfall_beachhead", tier=2, troops={"shieldwall": 1}, strengths={"shieldwall": [9]},
            veterancies={"shieldwall": [3]}, heroes=("coral_claire",),
            band_label="Wyrmfall pack", species=("ironhorn", "ember_cobra", "scavenger", "grass_python"),
            seed=99,
        )
        winner = WarTableAI.play_out(b)
        self.assertIn(winner, (GARRISON, RAIDERS))

        # Far Shore hostile T5 mirror stirs dragon restlessness & depresses exotic demand
        _make_hostile_t5(fo, "wyrmfall_beachhead", tier=5)
        _make_hostile_t5(fo, "ember_redoubt", tier=5)
        self.assertTrue(fo.far_shore_hostile_t5_pair())
        fsim = FarShoreSim(rng=random.Random(7), dragon_restlessness=0.30, crownwatch_exotic_demand=1.20)
        fo.tick_hours(3.0, far_shore_sim=fsim)
        self.assertGreater(fsim.dragon_restlessness, 0.30)
        self.assertLess(fsim.crownwatch_exotic_demand, 1.20)


class TestPostSkirmishTroopPatrol(unittest.TestCase):
    def test_surviving_troops_patrol_around_fort_then_stand_down(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator

        class _FlatWorld:
            def sample_ground(self, x: float, z: float) -> tuple[float, float]:
                return (1.0, 0.0)

            def is_in_water(self, x: float, z: float) -> bool:
                return False

            def resolve_collisions(self, x: float, z: float, player_radius: float = 0.35) -> tuple[float, float]:
                return (x, z)

        mmo = MMOSimulator(_FlatWorld(), seed=7)
        spawned = mmo.spawn_outpost_troops(
            "badlands_pass",
            [("militia", 0), ("crossbowman", 0)],
            [(-184.0, 42.0, 0.0), (-182.0, 42.0, 0.0)],
        )
        self.assertEqual(len(spawned), 2)
        survivor_handle = spawned[0].profile.handle
        kept = mmo.start_outpost_troop_patrol(
            "badlands_pass", (-184.0, 44.0), duration_s=12.0, alive_handles=[survivor_handle],
        )
        self.assertEqual(kept, 1)
        self.assertEqual(len(mmo.troops), 1)
        sp = mmo.troops[0]
        start_pos = (sp.x, sp.z)
        # Advance 3 seconds -> pauses briefly then walks toward a close perimeter waypoint
        saw_walk = False
        for _ in range(60):
            mmo._update_troop_patrols(0.05, -184.0, 44.0)
            if sp.state == "walk":
                saw_walk = True
        self.assertNotEqual((round(sp.x, 2), round(sp.z, 2)), (round(start_pos[0], 2), round(start_pos[1], 2)))
        self.assertTrue(saw_walk)
        # Advance past duration -> troops stand down cleanly
        for _ in range(220):
            mmo._update_troop_patrols(0.05, -184.0, 44.0)
        self.assertEqual(len(mmo.troops), 0)

    def test_patrol_walks_every_fort_in_the_real_world(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator
        from world.overworld_data import WorldData

        world = WorldData()
        for site in ALL_OUTPOST_SITES:
            with self.subTest(site=site.site_id):
                mmo = MMOSimulator(world, seed=7)
                sp = mmo.spawn_outpost_troops(site.site_id, [("militia", 0)], [(site.x, site.z + 6.0, 0.0)])[0]
                mmo.start_outpost_troop_patrol(site.site_id, (site.x, site.z), duration_s=30.0)
                walked = 0.0
                for _ in range(500):
                    px, pz = sp.x, sp.z
                    mmo._update_troop_patrols(0.05, site.x, site.z)
                    walked += math.hypot(sp.x - px, sp.z - pz)
                    self.assertFalse(world.sample_ground(sp.x, sp.z)[1], "patrolled into water")
                self.assertGreater(walked, 8.0)


if __name__ == "__main__":
    unittest.main()
