"""Animal hides: beast drops, the `hides` market good, and the crafters that consume it."""
from __future__ import annotations

import random
import unittest
from types import SimpleNamespace

from assets.combat.controller import CombatController
from assets.items import ITEM_CATALOG, get_item, make_inventory_item
from assets.items.hide_items import HIDE_DROPS, HIDE_SHAPES, HIDE_SPECS
from assets.monsters.bear import Bear
from assets.monsters.stoat import Stoat
from core.caravans import ROUTE_BY_ID, SUPPLY_RUN_HOURS
from core.currency import Currency
from core.emergence import EmergenceManager
from core.explorer_trade import _is_persistent_resource_id, ensure_explorer_resources
from core.history import PRICE_GROUPS
from core.inventory import Inventory
from core.market import CRAFTERS, EVENT_CATALOG, GATHERERS, good_for_item
from core.work_orders import raw_good_of_item


class TestHides(unittest.TestCase):
    def test_items_are_lazy_stackable_and_traded_as_hides(self) -> None:
        for spec in HIDE_SPECS:
            self.assertNotIn(spec.id, ITEM_CATALOG)
            self.assertTrue(get_item(spec.id).stackable)
            inv_item = make_inventory_item(spec.id, quantity=3)
            self.assertEqual(good_for_item(inv_item), "hides")
            self.assertEqual(raw_good_of_item(inv_item), "hides")
        self.assertEqual({d[0] for d in HIDE_DROPS.values()}, {s.id for s in HIDE_SPECS})

    def test_beasts_and_hide_critters_drop_hides(self) -> None:
        ctrl = CombatController()
        for monster, hide_id in ((Bear("b1", 0.0, 0.0), "hide_bear"), (Stoat("s1", 0.0, 0.0), "hide_small_pelt")):
            drops = ctrl.spawn_monster_item_drop(monster, rng=random.Random(1), force_drop=True)
            hides = [d for d in drops if d.item.item_id == hide_id]
            self.assertEqual(len(hides), 1, hide_id)
            self.assertIsNotNone(Inventory().add_item(hides[0].item))

    def test_market_has_hunters_and_consumers(self) -> None:
        self.assertEqual(sum(1 for good, _ in GATHERERS.values() if good == "hides"), 3)
        users = {c.actor for c in CRAFTERS if any(g == "hides" for g, _ in c.inputs)}
        self.assertEqual(users, {"crown_tanner_hobb", "taiga_trapper_ysolde"})

    def test_hunters_leave_beasts_to_respawn(self) -> None:
        em = EmergenceManager(seed=7)
        before = em.ecology.abundance("monster", "bear")
        for _ in range(24 * 30):
            em.market.tick_hours(1.0)
        self.assertGreater(em.ecology.abundance("monster", "bear"), before - 0.25)

    def test_virtual_explorers_hunt_and_supply_the_market(self) -> None:
        em = EmergenceManager(seed=9)
        sim = em.virtual_explorers
        hunters = [ex for ex in sim.explorers if ex.affinity_good == "hides"]
        self.assertTrue(0 < len(hunters) < len(sim.explorers) * 0.10)
        self.assertTrue(any(ex.activity == "hunt" for ex in hunters))
        sim.tick_hours(3.0, market=em.market, ecology=em.ecology)
        self.assertGreater(em.market._virtual_gather_received["hides"], 0.0)

    def test_every_hide_has_its_own_silhouette(self) -> None:
        self.assertEqual(set(HIDE_SHAPES), {s.id for s in HIDE_SPECS})
        self.assertEqual(len(set(HIDE_SHAPES.values())), len(HIDE_SPECS))

    def test_supply_runs_and_caravans_carry_hides(self) -> None:
        em = EmergenceManager(seed=10)
        route = ROUTE_BY_ID["taiga_hides"]
        for _ in range(20):
            self.assertEqual(good_for_item(em.caravans._cargo_item(route, 3, shiny=True)), "hides")
        em.market.goods["hides"].index = 1.9
        self.assertTrue(em.caravans.dispatch_caravan(Currency(1000), market=em.market)[0])
        self.assertEqual(em.caravans.caravan.route_id, "taiga_hides")
        inv, cur = Inventory(), Currency(1000)
        em.caravans._eco_abundance = lambda eco, r: 1.5 if r.good == "hides" else 0.1
        self.assertTrue(em.caravans.dispatch_supply_run(cur)[0])
        em.caravans.tick_hours(SUPPLY_RUN_HOURS, market=em.market)
        self.assertTrue(em.caravans.collect("supply", inv, cur)[0])
        self.assertTrue(any(it and it.item_id.startswith("hide_") for bag in inv.bags for it in bag.slots))

    def test_chronicle_chart_and_market_events_cover_hides(self) -> None:
        self.assertEqual(PRICE_GROUPS["hides"], ("hides",))
        self.assertEqual(sorted(e.mult > 1.0 for e in EVENT_CATALOG if e.good == "hides"), [False, True])

    def test_hunters_barter_hides(self) -> None:
        def pack(handle: str) -> dict[str, int]:
            return ensure_explorer_resources(SimpleNamespace(profile=SimpleNamespace(handle=handle)))

        self.assertTrue(any(k.startswith("hide_") for k in pack("watch_garrick")))
        self.assertFalse(any(k.startswith("hide_") for k in pack("iron_bram")))
        self.assertTrue(_is_persistent_resource_id("hide_bear"))

    def test_old_saves_load_hides_at_fair_price(self) -> None:
        em = EmergenceManager(seed=8)
        blob = em.market.to_dict()
        del blob["goods"]["hides"]
        em.market.load_dict(blob)
        self.assertEqual(em.market.index("hides"), 1.0)


if __name__ == "__main__":
    unittest.main()
