"""Couplings between hourly sims that once silently did nothing (wrong attribute names, state read after reset)."""
from __future__ import annotations

import math
import random
import unittest
from types import SimpleNamespace

from assets.npcs.explorer_gear import build_explorer_gear
from core.caravans import ActiveDispatch, CaravanSim
from core.emergence import TAVERN_GAMERS, EmergenceManager
from core.frontier_outposts_site import OUTPOST_SITES
from core.frontier_skirmish import classify_explorer_role
from core.history import WorldHistory
from core.living_dungeons import DUNGEON_SPECS
from core.weather_fronts import BIOME_CENTERS, WeatherFront
from core.world_events import OGRE_WARLORD_SPEC, YETI_PATRIARCH_SPEC


def _staged_fight(outcome: str) -> tuple[EmergenceManager, list[str]]:
    em = EmergenceManager(seed=5)
    em.history = WorldHistory(start_hour=8.0)
    sim = em.world_event_sim
    sim.debug_command("clear")
    sim.debug_command("spawn ogre_warlord")
    sim.debug_command("party")
    sim.debug_command("skip")
    assert sim.phase == "engaged", sim.phase
    sim.state.outcome = outcome
    return em, sim.party_handles()


class SilentCouplingTests(unittest.TestCase):
    def test_doran_project_delivers_ore(self) -> None:
        em = EmergenceManager(seed=3)
        before = em.market.goods["ore"].stock
        em._apply_mini_arc_outcome(em.mini_arcs["tavern_patron_doran"])
        self.assertAlmostEqual(em.market.goods["ore"].stock, before + 1.0)

    def test_infested_dungeons_swell_raiders_without_trimming_them(self) -> None:
        em = EmergenceManager(seed=3)
        pool = em.ecology.pools["monster:raiders"]
        for st in em.living_dungeons.states.values():
            st.infestation = 1.0
        pool.pop = 10.0
        em.living_dungeons.tick_hours(0.5, ecology=em.ecology)
        self.assertEqual(pool.pop, 10.0)
        em.living_dungeons.state(DUNGEON_SPECS[0].dungeon_id).infestation = 1.5
        em.living_dungeons.tick_hours(0.5, ecology=em.ecology)
        self.assertGreater(pool.pop, 10.0)
        pool.pop = high = pool.spec.cap * 1.4
        em.living_dungeons.tick_hours(0.5, ecology=em.ecology)
        self.assertEqual(pool.pop, high)

    def test_storm_over_a_linked_biome_drags_outpost_control(self) -> None:
        site = OUTPOST_SITES[0]
        x, z = BIOME_CENTERS[site.primary_biome]

        def control_after(kind: str) -> float:
            em = EmergenceManager(seed=3)
            em.weather_fronts.fronts = [WeatherFront(kind, x, z, 0.0, 0.0)]
            for st in em.frontier_outposts.states.values():
                st.skirmish = None
            st = em.frontier_outposts.state_for(site.site_id)
            st.stage, st.control = "bivouac", 0.0
            em.frontier_outposts.next_flashpoint_h = 99.0
            em.frontier_outposts.tick_hours(1.0, weather_fronts=em.weather_fronts)
            return st.control

        calm = control_after("coastal_fog")
        self.assertAlmostEqual(control_after("storm"), calm - 0.55)
        self.assertAlmostEqual(control_after("early_frost"), calm - 0.55)

    def test_only_a_storm_over_the_route_endangers_a_caravan(self) -> None:
        class _Roll(random.Random):
            def random(self) -> float:
                return 0.15  # between the calm risk (0.12) and the storm risk (0.20)

        def summary(kind: str, biome: str) -> str:
            em = EmergenceManager(seed=3)
            x, z = BIOME_CENTERS[biome]
            em.weather_fronts.fronts = [WeatherFront(kind, x, z, 0.0, 0.0)]
            disp = ActiveDispatch("caravan", "dwarven_ore", "Dwarven Ore Train", 0.0, False)
            sim = CaravanSim(rng=_Roll(1))
            return sim._resolve_caravan(disp, market=None, ecology=None, weather_fronts=em.weather_fronts)

        self.assertIn("safely", summary("coastal_fog", "dwarven"))
        self.assertIn("safely", summary("storm", "crownwatch"))  # far side of the map
        self.assertIn("salvaged", summary("storm", "dwarven"))
        self.assertIn("salvaged", summary("early_frost", "dwarven"))

    def test_offscreen_boss_win_credits_the_party_and_scars_the_right_field(self) -> None:
        em, party = _staged_fight("win")
        for _ in range(OGRE_WARLORD_SPEC.fight_hours + 1):
            em.tick_game_hours(1.0)
        self.assertEqual(em.world_event_sim.spec, YETI_PATRIARCH_SPEC)  # the sim has already moved on
        self.assertTrue(party)
        for h in party:
            self.assertEqual(em.careers.get(h).world_boss_kills, 1, h)
            self.assertEqual(em.careers.get(h).epithet, "Warlord-Breaker")
        scars = [s for s in em.world_scars.scars if s.kind == "world_boss_victory"]
        self.assertEqual([(s.biome_id, s.label) for s in scars], [("badlands", "Ogre Warlord")])

    def test_live_boss_win_beside_the_player_credits_the_party_once(self) -> None:
        em, party = _staged_fight("wipe")
        self.assertTrue(em.world_event_sim.begin_live_fight())
        em.world_event_sim.note_boss_slain(by_player=True)
        em.settle_world_events()
        em.tick_game_hours(2.0)
        self.assertEqual([em.careers.get(h).world_boss_kills for h in party], [1] * len(party))

    def test_boss_wipe_scars_but_credits_nobody(self) -> None:
        em, party = _staged_fight("wipe")
        for _ in range(OGRE_WARLORD_SPEC.fight_hours + 1):
            em.tick_game_hours(1.0)
        self.assertEqual([em.careers.get(h).world_boss_kills for h in party], [0] * len(party))
        self.assertEqual([s.kind for s in em.world_scars.scars if s.kind.startswith("world_boss")], ["world_boss_wipe"])

    def test_heavier_armor_mitigates_more_in_skirmishes(self) -> None:
        def mit(handle: str) -> float:
            return classify_explorer_role(SimpleNamespace(gear=build_explorer_gear(handle)))[2]

        self.assertLess(mit("frost_pip"), mit("coral_claire"))
        self.assertLess(mit("coral_claire"), mit("watch_garrick"))

    def test_pawned_keepsake_reaches_the_charm_market(self) -> None:
        em = EmergenceManager(seed=3)
        before = em.market.goods["charms"].stock
        pawned: list[str] = []
        while not pawned:
            for pid, _name in TAVERN_GAMERS:
                em.get_npc_state(pid).purse_copper = 0
            pawned = [ev for ev in em._tick_tavern_patron_games(5.0) if "pawned a keepsake" in ev]
        self.assertAlmostEqual(em.market.goods["charms"].stock, before + 0.6 * len(pawned))

    def test_supply_notice_restocks_the_pantry_and_purge_calms_a_dungeon(self) -> None:
        em = EmergenceManager(seed=3)
        em.pantry.fish = 20.0
        em.pantry.restock("fish", 3)
        self.assertGreater(em.pantry.fish, 40.0)
        ld = em.living_dungeons
        did = DUNGEON_SPECS[3].dungeon_id
        ld.state(did).infestation = 1.6
        band = ld.infestation_band(did)
        ld.note_purge(did, 6, by="You")
        self.assertGreater(band, 0)
        self.assertLess(ld.state(did).infestation, 1.6)

    def test_infested_dungeon_adds_guardians_and_restores_exactly(self) -> None:
        from world.tomb_dungeon import TombDungeon

        dg = TombDungeon.generate(num_rooms=25, seed=5, theme="the_ossuary")
        before = [[m.id for m in r.monsters] for r in dg.rooms]
        few, many = dg.apply_infestation(1), dg.apply_infestation(2)
        ids = [m.id for r in dg.rooms for m in r.monsters]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreater(many, few)
        dg.apply_infestation(0)
        self.assertEqual([[m.id for m in r.monsters] for r in dg.rooms], before)

    def test_herds_follow_the_far_shore_sim(self) -> None:
        from core.far_shore_life import HERD_ID_PREFIX, sync_wildlife
        from world import farshore_data as farshore
        from world.overworld_data import WorldData, sample_terrain_height

        world, sim = WorldData(), EmergenceManager(seed=3).far_shore_sim
        herd = [m for m in world.monsters if m.id.startswith(HERD_ID_PREFIX)]
        self.assertEqual(len(herd), 3)
        for sector, homes in farshore.HERD_HOMES.items():
            sim.herd_sector = sector
            sync_wildlife(world.monsters, sim, 0.0, 0.0, sample_terrain_height)
            self.assertEqual({(m.home_x, m.home_z) for m in herd}, set(homes))
            for x, z in homes:
                ground, wet = world.sample_ground(x, z)
                self.assertFalse(wet, (sector, x, z))
                qx, qz = world.resolve_collisions(x, z, player_radius=0.8)
                self.assertAlmostEqual(math.hypot(qx - x, qz - z), 0.0, places=3)
        # In front of the player they walk instead of blinking away
        spot = (herd[0].x, herd[0].z)
        sim.herd_sector = "waterholes"
        sync_wildlife(world.monsters, sim, *spot, sample_terrain_height)
        self.assertEqual((herd[0].x, herd[0].z), spot)
        dragon = next(m for m in world.monsters if m.species_id == "green_dragon")
        sim.dragon_restlessness = 0.1
        sync_wildlife(world.monsters, sim, 0.0, 0.0, sample_terrain_height)
        calm = dragon.sight_range
        sim.dragon_restlessness = 0.9
        sync_wildlife(world.monsters, sim, 0.0, 0.0, sample_terrain_height)
        self.assertGreater(dragon.sight_range, calm)

    def test_barter_pays_less_than_any_shop_asks_and_wears_off(self) -> None:
        from assets.items.catalog import make_inventory_item
        from assets.professions.herbalism import HERB_CATALOG
        from core.currency import Currency
        from core.economy import vendor_buy_unit_price
        from core.far_shore_life import barter_staple
        from core.inventory import Inventory

        inv, purse, sim = Inventory(), Currency(), EmergenceManager(seed=3).far_shore_sim
        herb = make_inventory_item(f"ing_{HERB_CATALOG[0].id}")
        herb.quantity = 3
        inv.add_item(herb)
        sim.hearthwind_staple_demand = 1.45
        ask = vendor_buy_unit_price(herb)
        pays = [barter_staple(inv, purse, sim)[1] for _ in range(3)]
        self.assertIsNone(barter_staple(inv, purse, sim))
        self.assertLess(pays[0], ask)
        self.assertLess(sim.hearthwind_staple_demand, 1.45)
        self.assertEqual(purse.total_copper, sum(pays))

    def test_exile_visits_count_once_a_day_and_survive_saving(self) -> None:
        f = EmergenceManager(seed=3).factions
        self.assertTrue(f.first_visit_today("ilse", 4))
        self.assertFalse(f.first_visit_today("ilse", 4))
        g = type(f)()
        g.load_dict(f.to_dict())
        self.assertFalse(g.first_visit_today("ilse", 4))
        self.assertTrue(g.first_visit_today("ilse", 5))

    def test_ambushed_caravans_leave_a_wreck_and_scarce_pools_thin_out(self) -> None:
        from core.caravans import CARAVAN_ROUTES
        from core.world_scars import AMBUSH_SPOTS
        from world.overworld_data import WorldData, dominant_biome

        self.assertEqual({r.biome for r in CARAVAN_ROUTES}, set(AMBUSH_SPOTS))
        for biome, (x, z) in AMBUSH_SPOTS.items():
            self.assertEqual(dominant_biome(x, z), biome)
        em, world = EmergenceManager(seed=3), WorldData()
        herbs = [n for n in world.herb_nodes if n.biome == "valley"]
        pool = em.ecology.pools["herb:valley"]

        def asleep(share: float) -> int:
            for n in world.herb_nodes:
                n.depleted, n.respawn_timer = False, 0.0
            pool.pop = pool.spec.cap * share
            em.world_scars.thin_out_nodes(world.herb_nodes, [], em.ecology, 900.0, 900.0)
            return sum(n.depleted for n in herbs)

        self.assertEqual(asleep(1.0), 0)
        self.assertGreater(asleep(0.05), 0)
        self.assertLess(asleep(0.05), len(herbs) * 0.75)

    def test_marks_are_free_of_coplanar_faces(self) -> None:
        from core.festivals import FESTIVAL_BY_ID
        from world.living_marks_visuals import FESTIVAL_LOOKS, garland_boxes, rain_layers, scar_clusters

        self.assertEqual(set(FESTIVAL_LOOKS), set(FESTIVAL_BY_ID))
        self.assertEqual(rain_layers(0.1), 0)
        self.assertEqual(rain_layers(0.95), 3)
        sets = {f: garland_boxes(f) for f in FESTIVAL_LOOKS}
        for kind in ("world_boss_victory", "world_boss_wipe", "caravan_ambush"):
            for i, (_dx, _dz, boxes) in enumerate(scar_clusters(kind)):
                sets[f"{kind}{i}"] = boxes
        for name, boxes in sets.items():
            for i, a in enumerate(boxes):
                for b in boxes[i + 1:]:
                    if a[2] == b[2] or a[3] != b[3] or any(a[3]):
                        continue
                    lo = [[c - s / 2 for c, s in zip(q[0], q[1])] for q in (a, b)]
                    hi = [[c + s / 2 for c, s in zip(q[0], q[1])] for q in (a, b)]
                    for ax in range(3):
                        others = [k for k in range(3) if k != ax]
                        if all(min(hi[0][k], hi[1][k]) - max(lo[0][k], lo[1][k]) > 0.004 for k in others):
                            for side in (lo, hi):
                                self.assertGreaterEqual(abs(side[0][ax] - side[1][ax]), 0.006, (name, a, b))

    def test_dialogue_only_pairs_things_that_belong_together(self) -> None:
        from core.dialogue_grammar import DUNGEON_DENIZENS, _BIOME_PRETTY, build_biome_context, generate_dialogue
        from assets.professions.fishing import FISH_CATALOG
        from world.cinder_city_data import CinderCityWorldData
        from world.tomb_dungeon import TombDungeon

        for spec in DUNGEON_SPECS:
            if spec.name not in DUNGEON_DENIZENS:
                continue
            real: set[str] = set()
            if not spec.roguelike:
                real = {m.species_id for m in CinderCityWorldData().monsters}
            for seed in (5, 6) if spec.roguelike else ():
                dg = TombDungeon.generate(num_rooms=25, seed=seed, theme=spec.dungeon_id)
                real |= {m.species_id for r in dg.rooms for m in r.monsters}
            self.assertLessEqual(set(DUNGEON_DENIZENS[spec.name]), real, spec.name)
        rng = random.Random(8)
        home = {s.name: _BIOME_PRETTY[s.biome] for s in FISH_CATALOG}
        for _ in range(500):
            line = generate_dialogue("tavern_angler", rng=rng)
            for tpl_biome in ("near ", "out in "):
                for fish, biome in home.items():
                    if f"{fish} {tpl_biome}" in line:
                        self.assertIn(biome, line)
        self.assertNotIn("local_fish", build_biome_context("dark_forest"))  # no fish swim there
        for dungeon in DUNGEON_DENIZENS:
            strangers = [n for d, t in DUNGEON_DENIZENS.items() if d != dungeon for n in t.values()
                         if n not in DUNGEON_DENIZENS[dungeon].values()]
            for _ in range(60):
                line = generate_dialogue("tavern_innkeeper", rng=rng)
                if f"near {dungeon}" in line:
                    self.assertFalse([n for n in strangers if n in line], line)

    def test_dialogue_grammar_has_no_nested_slots_fake_prices_or_stale_lore(self) -> None:
        from assets.magic.spells import MAGIC_CATALOG
        from core.dialogue_grammar import BASE_RULES, DUNGEON_DENIZENS, ROLE_GRAMMARS, _TOKEN_RE

        # No nested #slot# tokens inside BASE_RULES (prevents _bind_facts bypasses)
        for key, choices in BASE_RULES.items():
            for line in choices:
                self.assertFalse(_TOKEN_RE.search(line), f"Nested slot in BASE_RULES[{key!r}]: {line}")

        # No invented #price# / #big_price# anecdotes or unbound cross-slot claims in ROLE_GRAMMARS
        for role, templates in ROLE_GRAMMARS.items():
            for tpl in templates:
                tokens = {raw.split(":", 1)[-1] for raw in _TOKEN_RE.findall(tpl)}
                self.assertFalse(tokens & {"price", "big_price"}, f"Invented price in {role}: {tpl}")
                self.assertFalse({"biome", "wildlife"} <= tokens, f"Unbound biome+wildlife in {role}: {tpl}")
                self.assertFalse({"dungeon", "spell_lore"} <= tokens, f"Unbound dungeon+spell in {role}: {tpl}")
                self.assertFalse("dungeon" in tokens and (tokens & {"herb", "fish", "mineral"}), f"Unbound dungeon+gather in {role}: {tpl}")

        # Hand-maintained lore pools match live game catalogs
        live_spells = {sp.name for sp in MAGIC_CATALOG.values()}
        for name in BASE_RULES["spell_lore"]:
            self.assertIn(name, live_spells, f"Stale spell_lore entry: {name}")
        live_dungeons = {spec.name for spec in DUNGEON_SPECS}
        self.assertEqual(set(BASE_RULES["dungeon"]), set(DUNGEON_DENIZENS))
        self.assertLessEqual(set(BASE_RULES["dungeon"]), live_dungeons)

    def test_cinder_wards_tide_follows_live_astral_phase_and_reserves_away_explorers(self) -> None:
        from core.cinder_wards import tide_at, tide_phase

        em = EmergenceManager(seed=7)
        em.history = WorldHistory(start_hour=8.0)
        em.tick_game_hours(1.0)
        expected_tide = tide_phase(tide_at(em.astral.current().lunar_phase))
        self.assertEqual(em.cinder_wards.tide, expected_tide)
        away = em.cinder_wards.away_handles()
        self.assertLessEqual(away, em._busy_named_handles())

    def test_fort_supply_wagon_sale_credits_treasury_and_market(self) -> None:
        from core.frontier_outposts_site import OUTPOST_SITES
        from core.supply_wagons import MARKET_ID

        em = EmergenceManager(seed=9)
        em.history = WorldHistory(start_hour=8.0)
        sid = OUTPOST_SITES[0].site_id
        fo = em.frontier_outposts
        st = fo.states[sid]
        st.stage, st.tier, st.skirmish, st.control = "thriving_post", 5, None, 80.0
        st.sync_prosperity()
        h = fo.holdings.add_charter(sid, st.occupation_serial)
        h.treasury = 500
        h.line = MARKET_ID
        h.stores["ore"] = 10.0
        before_treasury = h.treasury
        before_stock = em.market.goods["ore"].stock
        for _ in range(48):
            fo.next_flashpoint_h = 99.0
            em.tick_game_hours(1.0)
            if h.treasury > before_treasury and em.market.goods["ore"].stock > before_stock:
                break
        self.assertGreater(h.treasury, before_treasury)
        self.assertGreater(em.market.goods["ore"].stock, before_stock)


if __name__ == "__main__":
    unittest.main()
