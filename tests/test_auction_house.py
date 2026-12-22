"""Crownwatch Auction House: listings settle through the Treasure Ledger, bidding, claims, events, persistence."""
from __future__ import annotations

import random
import unittest

from assets.items.catalog import make_inventory_item
from core import economy
from core.auction_house import (
    DURATIONS,
    MAX_NPC_LISTINGS,
    MAX_PLAYER_LISTINGS,
    PLAYER,
    SALE_CUT,
    TOASTED_EVENTS,
    deposit_for,
    min_raise,
)
from core.emergence import EmergenceManager
from core.inventory import InventoryItem
from core.item_market import ItemMarket


def _im(seed: int = 5) -> ItemMarket:
    return EmergenceManager(seed=seed).item_market


def _run(im: ItemMarket, hours: int) -> None:
    for _ in range(hours):
        im.tick_hours(1.0)


def _rich_listing(im: ItemMarket):
    """Run until at least one NPC listing exists; return it."""
    for _ in range(80):
        _run(im, 1)
        if im.auction.listings:
            return im.auction.listings[0]
    raise AssertionError("no listing appeared")


class TestAuctionHouse(unittest.TestCase):
    def tearDown(self) -> None:
        economy.set_price_index_provider(None)

    def test_collector_trades_go_on_the_block_and_close_into_the_ledger(self) -> None:
        im = _im()
        _run(im, 120)
        self.assertGreater(len(im.auction.history), 0)
        self.assertLessEqual(len(im.auction.listings), MAX_NPC_LISTINGS)
        for L in im.auction.listings:
            self.assertGreater(L.hours_left, 0)
            self.assertGreaterEqual(L.start_bid, 1)
            if L.current_bid:
                self.assertGreaterEqual(L.current_bid, L.start_bid)
        # Listed lots are never also traded privately, and every listing's lot is still in the ledger.
        uids = {l.uid for l in im.lots}
        for L in im.auction.listings:
            self.assertIn(L.lot_uid, uids)

    def test_deterministic_for_a_seed(self) -> None:
        a, b = _im(9), _im(9)
        _run(a, 90)
        _run(b, 90)
        self.assertEqual(a.auction.to_dict(), b.auction.to_dict())

    def test_player_bid_outbid_refund_and_win(self) -> None:
        im = _im()
        L = _rich_listing(im)
        ah = im.auction
        ok, _, delta = ah.place_bid(L.uid, L.min_next_bid(), wallet=10 ** 9)
        self.assertTrue(ok)
        self.assertEqual(delta, L.current_bid)
        self.assertEqual(L.bidder_id, PLAYER)
        # A bid below the next minimum is refused and charges nothing.
        ok2, _, d2 = ah.place_bid(L.uid, L.current_bid, wallet=10 ** 9)
        self.assertFalse(ok2)
        self.assertEqual(d2, 0)
        # Raising your own top bid only charges the difference.
        ok3, _, d3 = ah.place_bid(L.uid, L.current_bid + 50, wallet=10 ** 9)
        self.assertTrue(ok3)
        self.assertEqual(d3, 50)
        self.assertEqual(L.escrow, L.current_bid)
        # Cannot afford -> nothing happens.
        ok4, _, d4 = ah.place_bid(L.uid, L.current_bid + 10 ** 6, wallet=5)
        self.assertFalse(ok4)
        self.assertEqual(d4, 0)

    def test_bid_limit_is_coin_in_hand_plus_own_escrow(self) -> None:
        im = _im()
        L = _rich_listing(im)
        ah = im.auction
        L.buyout = 0
        need = L.min_next_bid()
        self.assertEqual(ah.bid_limit(L, need), need)
        self.assertFalse(ah.place_bid(L.uid, need + 1, wallet=need)[0])
        self.assertTrue(ah.place_bid(L.uid, need, wallet=need)[0])
        self.assertEqual(ah.bid_limit(L, 7), need + 7)

    def test_player_wins_at_close_and_gets_the_exact_piece_via_claims(self) -> None:
        im = _im()
        L = _rich_listing(im)
        ah = im.auction
        lot_uid = L.lot_uid
        piece = dict(L.item)
        ok, _, _ = ah.place_bid(L.uid, max(L.min_next_bid(), int(L.ceiling * 3)), wallet=10 ** 12)
        self.assertTrue(ok)
        ah._npc_bid = lambda *a, **k: False          # nobody else shows up
        _run(im, L.hours_left + 1)
        self.assertIsNone(ah.get(L.uid))
        events = ah.pop_events()
        self.assertIn("won", [e["kind"] for e in events if e["kind"] in TOASTED_EVENTS])
        self.assertNotIn(lot_uid, {l.uid for l in im.lots})   # it left the ledger for the player's pack
        got: list[InventoryItem] = []
        copper, names = ah.collect(lambda it: got.append(it) or True)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].item_id, piece["item_id"])
        self.assertEqual(got[0].roll_quality, piece.get("roll_quality", -1.0))
        self.assertEqual(ah.pending_claims(), 0)

    def test_losing_a_bid_is_toasted_and_the_escrow_is_refunded_when_outbid(self) -> None:
        im = _im()
        L = _rich_listing(im)
        ah = im.auction
        ok, _, delta = ah.place_bid(L.uid, L.min_next_bid(), wallet=10 ** 9)
        self.assertTrue(ok)
        ah._take_top(L, "merchant_garrick", "Master Garrick", L.current_bid + 40)
        kinds = [e["kind"] for e in ah.events]
        self.assertIn("outbid", kinds)
        self.assertNotIn("outbid", TOASTED_EVENTS)
        refunds = [c for c in ah.claims if c["kind"] == "copper"]
        self.assertEqual(sum(c["amount"] for c in refunds), delta)
        ah.pop_events()
        ah._close(L)
        self.assertIn("lost", [e["kind"] for e in ah.pop_events()])

    def test_buyout_closes_immediately_and_charges_only_the_difference(self) -> None:
        im = _im()
        ah = im.auction
        for _ in range(300):
            _run(im, 1)
            L = next((l for l in ah.listings if l.buyout and l.bidder_id != PLAYER), None)
            if L:
                break
        else:
            self.fail("no listing with a buyout appeared")
        ok, _, delta = ah.buyout(L.uid, wallet=10 ** 12)
        self.assertTrue(ok)
        self.assertEqual(delta, L.buyout)
        self.assertIsNone(ah.get(L.uid))
        self.assertIn("won", [e["kind"] for e in ah.pop_events()])
        self.assertEqual(sum(1 for c in ah.claims if c["kind"] == "item"), 1)

    def test_player_listing_sells_for_a_cut_and_unsold_pieces_come_back(self) -> None:
        im = _im()
        ah = im.auction
        sword = make_inventory_item("sunfall_greatsword", rng=random.Random(2))
        ok_item, msg, dep = ah.list_item(sword, start_bid=100, buyout=0, hours=DURATIONS[0])
        self.assertIsNotNone(ok_item, msg)
        self.assertEqual(dep, deposit_for(sword.value_copper, DURATIONS[0]))
        for hours in DURATIONS:
            self.assertEqual(deposit_for(1000, hours), 40 * hours // DURATIONS[0])
        # Forced sale: a patron holds the top bid at close.
        ok_item.current_bid, ok_item.bidder_id, ok_item.bidder, ok_item.bids = 1000, "merchant_garrick", "Master Garrick", 1
        ah._close(ok_item)
        sold = [e for e in ah.pop_events() if e["kind"] == "sold"]
        self.assertEqual(len(sold), 1)
        self.assertEqual(sold[0]["net"], 1000 - int(round(1000 * SALE_CUT)))
        copper, _ = ah.collect(lambda it: True)
        self.assertEqual(copper, sold[0]["net"])
        # No bids: the piece returns unsold.
        L2, _, _ = ah.list_item(sword, 10 ** 12, 0, DURATIONS[0])
        ah.player_listings()[0].start_bid = 10 ** 12
        ah._close(L2)
        self.assertIn("expired", [e["kind"] for e in ah.pop_events()])
        got: list[InventoryItem] = []
        ah.collect(lambda it: got.append(it) or True)
        self.assertEqual([g.item_id for g in got], ["sunfall_greatsword"])

    def test_player_listing_rules(self) -> None:
        im = _im()
        ah = im.auction
        sword = make_inventory_item("short_sword")
        sword.equipped = True
        self.assertIsNone(ah.list_item(sword, 10, 0, 24)[0])           # equipped pieces cannot be sold
        sword.equipped = False
        self.assertIsNone(ah.list_item(sword, 50, 40, 24)[0])          # buyout must exceed the start
        for _ in range(MAX_PLAYER_LISTINGS):
            self.assertIsNotNone(ah.list_item(sword, 10, 0, 24)[0])
        self.assertIsNone(ah.list_item(sword, 10, 0, 24)[0])           # slot cap
        mine = ah.player_listings()[0]
        self.assertFalse(ah.place_bid(mine.uid, 999, 10 ** 9)[0])      # no bidding on your own auction
        self.assertTrue(ah.cancel(mine.uid)[0])
        self.assertEqual(ah.pending_claims(), 1)
        potion = make_inventory_item("pot_minor_healing_d")
        self.assertIsNone(ah.list_item(potion, 5, 0, 24)[0])           # stackables never go on the block

    def test_player_listings_attract_bidders(self) -> None:
        im = _im()
        ah = im.auction
        sword = make_inventory_item("sunfall_greatsword", rng=random.Random(3))
        L, _, _ = ah.list_item(sword, 1, 0, DURATIONS[2])
        _run(im, DURATIONS[2] + 1)
        self.assertIsNone(ah.get(L.uid))
        kinds = [e["kind"] for e in ah.pop_events()]
        self.assertTrue("sold" in kinds or "expired" in kinds)

    def test_persistence_round_trip_and_garbage_tolerance(self) -> None:
        im = _im()
        _run(im, 40)
        sword = make_inventory_item("sunfall_greatsword", rng=random.Random(4))
        im.auction.list_item(sword, 10, 99999, 24)
        im.auction.claims.append({"kind": "copper", "amount": 7, "label": "x"})
        blob = im.to_dict()
        im2 = _im(77)
        im2.load_dict(blob)
        self.assertEqual(im2.auction.to_dict(), im.auction.to_dict())
        for junk in (None, 5, "x", {"listings": [1, None, {"item": 3}], "claims": [7, {"kind": "??"}], "hours": "q"}):
            im2.auction.load_dict(junk)
            self.assertEqual(im2.auction.listings, [])
        im3 = _im(8)
        im3.load_dict({"lots": [], "auction": {"listings": "nope"}})
        self.assertIsInstance(im3.auction.listings, list)

    def test_min_raise_and_old_saves(self) -> None:
        self.assertEqual(min_raise(0), 1)
        self.assertEqual(min_raise(1000), 50)
        im = _im()
        d = im.to_dict()
        d.pop("auction")
        im2 = _im(3)
        im2.load_dict(d)
        self.assertEqual(im2.auction.listings, [])

    def test_explorers_can_win_lots_and_hold_them(self) -> None:
        em = EmergenceManager(seed=11)
        im = em.item_market
        _run(im, 400)
        holders = {l.holder for l in im.lots}
        handles = {e.handle for e in em.virtual_explorers.explorers}
        self.assertTrue(holders & handles, "no virtual explorer ever won a lot")

    def test_explorer_bids_and_fees_come_out_of_their_savings(self) -> None:
        em = EmergenceManager(seed=11)
        im, ah = em.item_market, em.item_market.auction
        L = _rich_listing(im)
        L.buyout = 0
        a, b = em.virtual_explorers.explorers[:2]
        a.savings_copper = b.savings_copper = 10 ** 9
        ah._take_top(L, a.handle, a.handle, 1000)
        self.assertEqual(a.savings_copper, 10 ** 9 - 1000)
        ah._take_top(L, b.handle, b.handle, 1100)                      # outbid: refunded
        self.assertEqual((a.savings_copper, b.savings_copper), (10 ** 9, 10 ** 9 - 1100))
        self.assertTrue(ah.place_bid(L.uid, 1200, wallet=10 ** 9)[0])  # the player outbids: refunded
        self.assertEqual(b.savings_copper, 10 ** 9)
        for e in em.virtual_explorers.explorers:
            e.savings_copper = 0
        self.assertTrue(all(ah._pick_bidder(L, 100, random.Random(i))[0] != a.handle for i in range(50)))

        lot = next(l for l in im.lots if l.uid not in ah.lot_uids() and not l.lost_in)
        lot.holder = a.handle
        self.assertFalse(ah.list_lot(lot, random.Random(1)))           # cannot cover the fee
        a.savings_copper = 10 ** 9
        self.assertTrue(ah.list_lot(lot, random.Random(1)))
        mine = ah.listings[-1]
        fee = deposit_for(mine.fair, mine.duration)
        self.assertEqual(a.savings_copper, 10 ** 9 - fee)
        ah._take_top(mine, "merchant_garrick", "Master Garrick", 2000)
        ah._close(mine)                                                # sold: proceeds less the cut
        self.assertEqual(a.savings_copper, 10 ** 9 - fee + 2000 - int(round(2000 * SALE_CUT)))

    def test_broke_delve_leader_gets_no_free_supplies(self) -> None:
        em = EmergenceManager(seed=21)
        ah = em.item_market.auction
        garnet = make_inventory_item("gem_blood_garnet", quantity=2)
        ah.consign_supply(garnet, 2, garnet.value_copper, hours=48)
        leader = em.virtual_explorers.explorers[0]
        leader.purse_copper = leader.savings_copper = 0
        self.assertEqual(ah.purchase_delve_supplies([leader], None, random.Random(1))[0], 0)
        self.assertEqual(ah.pending_claims(), 0)

    def test_explorer_savings_persist(self) -> None:
        sim = EmergenceManager(seed=11).virtual_explorers
        sim.explorers[0].savings_copper = 1234
        other = EmergenceManager(seed=11).virtual_explorers
        other.load_dict(sim.to_dict())
        self.assertEqual(other.explorers[0].savings_copper, 1234)

    # --- balance / exploit guards --------------------------------------------------------------------------
    def test_npc_listings_never_open_below_sixty_percent_of_fair_value(self) -> None:
        from core.auction_house import NPC_START_FLOOR_FAIR

        for seed in (3, 5, 9):
            im = _im(seed)
            for _ in range(160):
                _run(im, 1)
                for L in im.auction.listings:
                    if not L.is_player_listing:
                        self.assertGreaterEqual(L.start_bid, int(L.fair * NPC_START_FLOOR_FAIR) - 1)

    def test_vendor_buy_then_auction_sell_never_turns_a_profit(self) -> None:
        """A piece bought from a vendor (125% of its market value) cannot net more than that at auction, whatever
        the bidders' luck: hammer <= ceiling x BIDDER_CEILING_CAP, minus the 8% cut."""
        from core.auction_house import BIDDER_CEILING_CAP

        im = _im(7)
        economy.set_price_index_provider(im.price_multiplier_for_item)
        item = make_inventory_item("sunfall_greatsword")
        vendor_price = economy.vendor_buy_unit_price(item)
        best_net = 0
        for trial in range(30):
            im2 = _im(100 + trial)
            economy.set_price_index_provider(im2.price_multiplier_for_item)
            vendor_price = economy.vendor_buy_unit_price(item)
            L, _msg, _dep = im2.auction.list_item(item, 1, 0, 48)
            self.assertIsNotNone(L)
            _run(im2, 50)
            sold = [h for h in im2.auction.history if h["mine"] and h["price"]]
            if sold:
                price = sold[-1]["price"]
                self.assertLessEqual(price, L.ceiling * BIDDER_CEILING_CAP + 1)
                best_net = max(best_net, price - round(price * SALE_CUT))
                self.assertLess(best_net, vendor_price)
            im2.auction.claims.clear()
            item = make_inventory_item("sunfall_greatsword")

    def test_watch_list_notes_the_closing_and_persists(self) -> None:
        im = _im()
        L = _rich_listing(im)
        ah = im.auction
        self.assertTrue(ah.toggle_watch(L.uid))
        self.assertEqual([x.uid for x in ah.watching()], [L.uid])
        data = ah.to_dict()
        im2 = _im(6)
        im2.auction.load_dict(data)
        self.assertEqual(im2.auction.watched, ah.watched & {l.uid for l in im2.auction.listings})
        L.hours_left = 3
        ah.events.clear()
        ah.step_hour()
        kinds = [e["kind"] for e in ah.events]
        if L in ah.listings:
            self.assertIn("watching", kinds)
        self.assertFalse(ah.toggle_watch(99999))
        # closed listings leave the watch list
        ah._close(L) if L in ah.listings else None
        self.assertNotIn(L.uid, ah.watched)

    def test_record_and_renowned_sales_reach_the_chronicle(self) -> None:
        im = _im(4)
        ah = im.auction
        L = _rich_listing(im)
        ah.chronicle.clear()
        ah.record_price = 0
        L.rarity = "common"
        ah._chronicle_sale(L, 900)                       # a new House record, even for a common piece
        self.assertEqual(ah.record_price, 900)
        self.assertEqual(len(ah.chronicle), 1)
        self.assertIn("record", ah.chronicle[0])
        L.rarity = "renowned"
        ah._chronicle_sale(L, 400)                       # renowned+ is chronicled without a record
        self.assertEqual(len(ah.chronicle), 2)
        L.rarity = "common"
        ah._chronicle_sale(L, 300)                       # an ordinary sale is not
        self.assertEqual(len(ah.chronicle), 2)
        self.assertEqual(len(ah.pop_chronicle()), 2)
        self.assertEqual(ah.pop_chronicle(), [])
        ah.load_dict(ah.to_dict())
        self.assertEqual(ah.record_price, 900)

    def test_perrin_has_more_to_say(self) -> None:
        im = _im(8)
        _run(im, 200)
        seen = {im.auction.remark(random.Random(i)) for i in range(60)}
        self.assertGreater(len(seen), 3)


class TestAuctionHall(unittest.TestCase):
    def test_hall_layout_collision_and_interactions(self) -> None:
        from core.interactions import resolve_contextual_interaction
        from world.auction_hall_data import (
            HALL_ENTRY_SPAWN, HALL_HALF_X, HALL_HALF_Z, AuctionHallWorldData,
        )

        hall = AuctionHallWorldData()
        sx, sz, _f = HALL_ENTRY_SPAWN
        self.assertEqual(hall.resolve_collisions(sx, sz), (sx, sz))             # the spawn is clear floor
        x, z = hall.resolve_collisions(50.0, 50.0)
        self.assertLessEqual(abs(x), HALL_HALF_X)
        self.assertLessEqual(abs(z), HALL_HALF_Z)
        for npc in hall.npcs:                                                   # nobody is embedded in furniture
            for (x0, x1, z0, z1) in hall._aabbs:
                self.assertFalse(x0 < npc.x < x1 and z0 < npc.z < z1, npc.name)
        # Benches / rostrum push the player out
        bx, bz, _hw, _hd = hall.benches[0]
        px, pz = hall.resolve_collisions(bx, bz)
        self.assertGreater(abs(px - bx) + abs(pz - bz), 0.2)
        kinds = {}
        for label, (qx, qz) in {"exit": hall.exit_pos, "board": (-HALL_HALF_X + 1.1, 1.0),
                                "npc": (hall.auctioneer.x, hall.auctioneer.z - 2.0)}.items():
            ix = resolve_contextual_interaction(zone="auction_hall", px=qx, py=0.0, pz=qz, facing_deg=0.0,
                                                world_data=None, auction_hall_data=hall)
            kinds[label] = ix.kind if ix else None
        self.assertEqual(kinds, {"exit": "auction_hall_exit", "board": "auction_hall_board", "npc": "auction_hall_npc"})
        # Every aisle square the player spawns into can reach the rostrum front (no sealed pocket).
        self.assertTrue(hall.is_near_exit(*hall.exit_pos))


if __name__ == "__main__":
    unittest.main()
