"""Cut timber: raider drops, wooden gear salvage, `wood` market/ecology/virtual-explorer loops, caravans, work orders, and outposts."""
from __future__ import annotations

import random
import unittest
from types import SimpleNamespace

from assets.combat.controller import CombatController
from assets.items import ITEM_CATALOG, get_item, make_inventory_item
from assets.items.wood_items import WOOD_DROPS, WOOD_SHAPES, WOOD_SPECS
from assets.monsters.goblin import Goblin
from assets.monsters.ogre_mage import OgreMage
from assets.professions import forgecraft as fc
from core.caravans import ROUTE_BY_ID, SUPPLY_RUN_HOURS
from core.currency import Currency
from core.ecology import TIMBER_BIOMES
from core.emergence import EmergenceManager
from core.explorer_trade import _is_persistent_resource_id, ensure_explorer_resources
from core.frontier_outposts_site import OUTPOST_SITES
from core.history import PRICE_GROUPS
from core.inventory import Inventory
from core.market import CRAFTERS, EVENT_CATALOG, GATHERERS, good_for_item
from core.virtual_explorers import ACTIVITY_KEYS
from core.work_orders import BOUNTY_QTY, SHORTAGE_THRESHOLD, raw_good_of_item


class TestWood(unittest.TestCase):
    def test_items_are_lazy_stackable_and_traded_as_wood(self) -> None:
        for spec in WOOD_SPECS:
            self.assertNotIn(spec.id, ITEM_CATALOG)
            self.assertTrue(get_item(spec.id).stackable)
            inv_item = make_inventory_item(spec.id, quantity=3)
            self.assertEqual(good_for_item(inv_item), "wood")
            self.assertEqual(raw_good_of_item(inv_item), "wood")
        self.assertEqual({d[0] for d in WOOD_DROPS.values()}, {s.id for s in WOOD_SPECS})

    def test_raiders_drop_wood(self) -> None:
        ctrl = CombatController()
        for monster, wood_id in ((Goblin("g1", 0.0, 0.0), "wood_pine"), (OgreMage("om1", 0.0, 0.0), "wood_ironwood")):
            drops = ctrl.spawn_monster_item_drop(monster, rng=random.Random(1), force_drop=True)
            woods = [d for d in drops if d.item.item_id == wood_id]
            self.assertEqual(len(woods), 1, wood_id)
            self.assertIsNotNone(Inventory().add_item(woods[0].item))

    def test_salvaging_bows_and_staves_yields_wood(self) -> None:
        bow = next(k for k, v in ITEM_CATALOG.items() if getattr(v, "subtype", "") == "bow")
        staff = next(k for k, v in ITEM_CATALOG.items() if getattr(v, "subtype", "") == "staff")
        bow_out = fc.salvage_outputs(1, [make_inventory_item(bow)], random.Random(3))
        staff_out = fc.salvage_outputs(1, [make_inventory_item(staff)], random.Random(3))
        self.assertTrue(any(k.startswith("wood_") for k in bow_out), bow_out)
        self.assertTrue(any(k.startswith("wood_") for k in staff_out), staff_out)

    def test_market_has_woodcutters_and_consumers(self) -> None:
        self.assertGreaterEqual(sum(1 for good, _ in GATHERERS.values() if good == "wood"), 2)
        users = {c.actor for c in CRAFTERS if any(g == "wood" for g, _ in c.inputs)}
        self.assertTrue({"merchant_garrick", "merchant_toren", "tavern_innkeeper"}.issubset(users))

    def test_timber_ecology_pools_draw_and_recover(self) -> None:
        em = EmergenceManager(seed=7)
        for biome in TIMBER_BIOMES:
            self.assertIn(f"timber:{biome}", em.ecology.pools)
        before = em.ecology.abundance("timber", "dark_forest")
        em.ecology.note_npc_harvest("wood", 40.0, biome="dark_forest")
        after_draw = em.ecology.abundance("timber", "dark_forest")
        self.assertLess(after_draw, before)
        for _ in range(24 * 15):
            em.ecology.tick_hours(1.0, season="summer")
        self.assertGreater(em.ecology.abundance("timber", "dark_forest"), after_draw)

    def test_virtual_explorers_chop_and_supply_market(self) -> None:
        self.assertEqual(ACTIVITY_KEYS[-1], "chop")
        em = EmergenceManager(seed=9)
        sim = em.virtual_explorers
        cutters = [ex for ex in sim.explorers if ex.affinity_good == "wood"]
        self.assertTrue(0 < len(cutters) < len(sim.explorers) * 0.10)
        self.assertTrue(any(ex.activity == "chop" for ex in cutters))
        sim.tick_hours(3.0, market=em.market, ecology=em.ecology)
        self.assertGreater(em.market._virtual_gather_received["wood"], 0.0)

    def test_every_wood_has_its_own_silhouette(self) -> None:
        self.assertEqual(set(WOOD_SHAPES), {s.id for s in WOOD_SPECS})
        self.assertEqual(len(set(WOOD_SHAPES.values())), len(WOOD_SPECS))

    def test_supply_runs_and_caravans_carry_wood(self) -> None:
        em = EmergenceManager(seed=10)
        route = ROUTE_BY_ID["forest_timber"]
        for _ in range(20):
            self.assertEqual(good_for_item(em.caravans._cargo_item(route, 3, shiny=True)), "wood")
        em.market.goods["wood"].index = 1.9
        self.assertTrue(em.caravans.dispatch_caravan(Currency(1000), market=em.market)[0])
        self.assertEqual(em.caravans.caravan.route_id, "forest_timber")
        inv, cur = Inventory(), Currency(1000)
        em.caravans._eco_abundance = lambda eco, r: 1.5 if r.good == "wood" else 0.1
        self.assertTrue(em.caravans.dispatch_supply_run(cur)[0])
        em.caravans.tick_hours(SUPPLY_RUN_HOURS, market=em.market)
        self.assertTrue(em.caravans.collect("supply", inv, cur)[0])
        self.assertTrue(any(it and it.item_id.startswith("wood_") for bag in inv.bags for it in bag.slots))

    def test_work_order_shortage_bounty_and_outpost_bolster_accept_wood(self) -> None:
        em = EmergenceManager(seed=11)
        inv, cur = Inventory(), Currency(0)
        em.market.goods["wood"].index = SHORTAGE_THRESHOLD + 0.25
        em.market.goods["ore"].index = 1.0
        bounty = em.work_orders.active_bounty("faire_weapons", em.market)
        self.assertIsNotNone(bounty)
        self.assertEqual(bounty[0], "wood")

        inv.add_item(make_inventory_item("wood_oak", quantity=BOUNTY_QTY))
        ok, msg, reward = em.work_orders.fulfill_bounty("faire_weapons", inv, cur, em.market, guilds=em.guilds)
        self.assertTrue(ok, msg)
        self.assertGreater(reward, 0)

        # Bolster a friendly frontier outpost using cut timber
        site = OUTPOST_SITES[0]
        em.frontier_outposts.states[site.site_id].stage = "bivouac"
        em.frontier_outposts.states[site.site_id].control = 15.0
        em.frontier_outposts.states[site.site_id].skirmish = None
        inv2 = Inventory()
        inv2.add_item(make_inventory_item("wood_pine", quantity=4))
        ok_b, msg_b, _ = em.frontier_outposts.bolster_from_inventory(site.site_id, inv2, guilds=em.guilds)
        self.assertTrue(ok_b, msg_b)
        self.assertIn("cut timber", msg_b)

    def test_chronicle_chart_and_market_events_cover_wood(self) -> None:
        self.assertEqual(PRICE_GROUPS["wood"], ("wood",))
        self.assertEqual(sorted(e.mult > 1.0 for e in EVENT_CATALOG if e.good == "wood"), [False, True])

    def test_woodcutters_barter_wood(self) -> None:
        def pack(handle: str) -> dict[str, int]:
            return ensure_explorer_resources(SimpleNamespace(profile=SimpleNamespace(handle=handle)))

        self.assertTrue(any(k.startswith("wood_") for k in pack("forest_rowan")))
        self.assertTrue(any(k.startswith("wood_") for k in pack("pine_lofi")))
        self.assertFalse(any(k.startswith("wood_") for k in pack("iron_bram")))
        self.assertTrue(_is_persistent_resource_id("wood_oak"))

    def test_old_saves_load_wood_at_fair_price(self) -> None:
        em = EmergenceManager(seed=8)
        blob = em.market.to_dict()
        del blob["goods"]["wood"]
        em.market.load_dict(blob)
        self.assertEqual(em.market.index("wood"), 1.0)


if __name__ == "__main__":
    unittest.main()
