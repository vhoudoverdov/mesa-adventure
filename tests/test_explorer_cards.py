"""Restocking of the Bestiary Cards explorers carry for trade (`core/explorer_cards.py`)."""
from __future__ import annotations

import json
import random
import unittest
from types import SimpleNamespace

from assets.items import make_inventory_item
from assets.items.card_items import card_item_id, parse_card_item_id
from assets.npcs.explorer_gear import gear_for_handle
from core.card_catalog import CARD_CATALOG
from core.currency import Currency
from core.emergence import EmergenceManager
from core.explorer_cards import RESTOCK_HOURS, STASH_CAP, ExplorerCardStock
from core.explorer_roster import WANDERER_HANDLES
from core.explorer_trade import ExplorerTradeSession, _roll_explorer_offer_items, starting_cards
from core.inventory import Inventory

HOLO = card_item_id("skeleton", holo=True)


def _explorer(handle: str = "mesa_milo") -> SimpleNamespace:
    return SimpleNamespace(profile=SimpleNamespace(handle=handle), gear=gear_for_handle(handle))


def _cards(resources: dict[str, int]) -> dict[str, int]:
    return {k: n for k, n in resources.items() if parse_card_item_id(k)}


class TestExplorerCards(unittest.TestCase):
    def test_stash_turns_over_and_respects_cap_and_level(self) -> None:
        stock = ExplorerCardStock(salt=7)
        seen: set[str] = set()
        for _ in range(30):
            cards = stock.cards("mesa_milo", 4, starting_cards("mesa_milo", 4))
            self.assertTrue(1 <= len(cards) <= STASH_CAP)
            seen.update(cards)
            stock.tick_hours(RESTOCK_HOURS)
        self.assertGreater(len(seen), 15)
        self.assertLessEqual(max(CARD_CATALOG[parse_card_item_id(c)[0]].power for c in seen), 5)
        before = stock.cards("mesa_milo", 4, [])
        self.assertEqual(stock.cards("mesa_milo", 4, []), before)  # nothing changes between restocks

    def test_holos_turn_up_but_stay_rare(self) -> None:
        held = checks = 0
        for salt in range(60):
            stock = ExplorerCardStock(salt=salt)
            stock.tick_hours(24 * 40)
            for handle in WANDERER_HANDLES:
                checks += 1
                held += any(parse_card_item_id(c)[1] for c in stock.cards(handle, 4, []))
        self.assertTrue(0.03 < held / checks < 0.09, held / checks)

    def test_visiting_often_or_reloading_never_rerolls(self) -> None:
        often, once = ExplorerCardStock(salt=3), ExplorerCardStock(salt=3)
        start = starting_cards("fen_fiona", 18)
        for _ in range(12):
            often.tick_hours(RESTOCK_HOURS / 2)
            often.cards("fen_fiona", 18, start)
            again = ExplorerCardStock(salt=99)
            again.load_dict(json.loads(json.dumps(often.to_dict())))
            often = again
        once.tick_hours(RESTOCK_HOURS * 6)
        self.assertEqual(once.cards("fen_fiona", 18, start), often.cards("fen_fiona", 18, start))

    def test_a_bought_holo_is_gone_even_after_a_reload(self) -> None:
        em = EmergenceManager(seed=5)
        sp = _explorer()
        em.explorer_cards.cards("mesa_milo", 4, [])
        number, _ = em.explorer_cards.stashes["mesa_milo"]
        em.explorer_cards.stashes["mesa_milo"] = (number, [HOLO, card_item_id("zombie")])

        inv, purse = Inventory(), Currency(total_copper=100_000)
        trade = ExplorerTradeSession(
            sp, inv, purse, rng=random.Random(1), explorer_items=[make_inventory_item(HOLO)], explorer_copper=0,
            card_stock=em.explorer_cards,
        )
        self.assertEqual(_cards(sp.resources), {HOLO: 1, card_item_id("zombie"): 1})
        trade.set_player_copper(50_000)
        self.assertEqual(trade.player_press_confirm()[0], "completed")
        self.assertIn(HOLO, [it.item_id for it in inv.active_bag.slots if it is not None])

        loaded = EmergenceManager(seed=6)
        loaded.load_dict(json.loads(json.dumps(em.to_dict())))
        for who, manager in ((sp, em), (_explorer(), loaded)):  # same session, then a fresh game
            ExplorerTradeSession(who, inv, purse, card_stock=manager.explorer_cards)
            self.assertEqual(_cards(who.resources), {card_item_id("zombie"): 1})

    def test_a_holo_holder_shows_it_off_now_and_then(self) -> None:
        sp = _explorer()
        sp.resources = {HOLO: 1, "ing_test": 0}
        rng, shown = random.Random(4), 0
        for _ in range(400):
            items = _roll_explorer_offer_items(sp, rng, max_items=2)
            shown += len(items) == 1 and items[0].item_id == HOLO and items[0].quantity == 1
        self.assertGreater(shown, 80)

    def test_a_card_given_to_an_explorer_joins_their_stash(self) -> None:
        stock = ExplorerCardStock(salt=2)
        sp, inv = _explorer(), Inventory()
        slot = inv.add_item(make_inventory_item(card_item_id("skeleton")))
        trade = ExplorerTradeSession(
            sp, inv, Currency(total_copper=0), rng=random.Random(1), explorer_items=[], explorer_copper=1, card_stock=stock,
        )
        had = stock.cards("mesa_milo", 4, []).count(card_item_id("skeleton"))
        self.assertTrue(trade.add_player_slot(slot)[0])
        self.assertEqual(trade.player_press_confirm()[0], "completed")
        self.assertEqual(stock.cards("mesa_milo", 4, []).count(card_item_id("skeleton")), had + 1)

    def test_world_tick_drives_restocks_and_old_saves_load(self) -> None:
        em = EmergenceManager(seed=1)
        em.tick_game_hours(5.0)
        self.assertAlmostEqual(em.explorer_cards.hours, 5.0)
        old = em.to_dict()
        del old["explorer_cards"]
        fresh = EmergenceManager(seed=1)
        fresh.load_dict(old)
        self.assertEqual(fresh.explorer_cards.stashes, {})


if __name__ == "__main__":
    unittest.main()
