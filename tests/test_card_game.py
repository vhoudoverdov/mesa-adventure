"""Headless unit tests for Bestiary Cards (100-monster Style C2 catalog, Holo foil, trading, grid-flip rules)."""
from __future__ import annotations

import random
from types import SimpleNamespace
import unittest

import numpy as np

from assets.items import ITEM_CATALOG, get_item, make_inventory_item
from assets.items.card_items import card_item_id, monster_card_item_catalog, parse_card_item_id
from assets.monsters import MONSTER_TYPES
from assets.professions.core import PlayerProfile
from core.card_catalog import (
    ALL_CARD_IDS,
    CARD_CATALOG,
    HOLO_CHANCE,
    HOLO_VALUE_MULTIPLIER,
    card_trade_value,
    roll_monster_card_drop,
)
from core.card_collection import CardCollection
from core.card_game import BestiaryMatch, CardAI, build_npc_deck, evaluate_orthogonal_clash
from core.card_sprites import CARD_SPRITES, PALETTE, SPRITE_SIZE
from core.elements import Element
from core.explorer_trade import ensure_explorer_resources, item_trade_value_copper
from core.inventory import Inventory
from ui.card_art import CARD_H, CARD_W, HOLO_PHASE_COUNT, render_card_rgba


class TestCardCatalogAndSprites(unittest.TestCase):
    def test_all_100_monsters_have_cards_and_valid_sprites(self) -> None:
        expected = {sid for sid in MONSTER_TYPES if sid != "loot_chest"} | {"dwarven_miner"}  # miners are townsfolk
        self.assertEqual(set(CARD_CATALOG), expected)
        self.assertEqual(len(CARD_CATALOG), len(expected))
        self.assertEqual(set(CARD_SPRITES), expected)

        for sid, spec in CARD_CATALOG.items():
            self.assertIn(spec.power, range(1, 10), sid)
            self.assertIsInstance(spec.element, Element, sid)
            self.assertGreater(spec.base_value_copper, 0, sid)
            self.assertEqual(spec.holo_value_copper, spec.base_value_copper * HOLO_VALUE_MULTIPLIER, sid)
            grid = CARD_SPRITES[sid]
            self.assertEqual(len(grid), SPRITE_SIZE, sid)
            for row in grid:
                self.assertEqual(len(row), SPRITE_SIZE, sid)
                for ch in row:
                    if ch != ".":
                        self.assertIn(ch, PALETTE, f"{sid} unknown palette char {ch!r}")

    def test_holo_drop_rate_is_ultra_rare(self) -> None:
        self.assertLessEqual(HOLO_CHANCE, 0.005)
        rng = random.Random(12345)
        drops = 0
        holos = 0
        for _ in range(10000):
            res = roll_monster_card_drop("skeleton", rng=rng)
            if res is not None:
                drops += 1
                if res[1]:
                    holos += 1
        # Rare treasure drop rate (~1.5% common): ~150 drops in 10k kills
        self.assertGreater(drops, 80)
        self.assertLess(drops, 260)
        self.assertLess(holos, 6)
        self.assertEqual(HOLO_VALUE_MULTIPLIER, 25)


class TestLazyCardItemsAndTrading(unittest.TestCase):
    def test_card_items_resolve_lazily_and_stay_out_of_item_catalog(self) -> None:
        cat = monster_card_item_catalog()
        self.assertEqual(len(cat), len(CARD_CATALOG) * 2)  # standard + holo
        for sid in ALL_CARD_IDS:
            nid = card_item_id(sid, holo=False)
            hid = card_item_id(sid, holo=True)
            self.assertNotIn(nid, ITEM_CATALOG)
            self.assertNotIn(hid, ITEM_CATALOG)
            n_it = get_item(nid)
            h_it = get_item(hid)
            self.assertIsNotNone(n_it)
            self.assertIsNotNone(h_it)
            self.assertEqual(h_it.value_copper, n_it.value_copper * HOLO_VALUE_MULTIPLIER)
            self.assertEqual(parse_card_item_id(nid), (sid, False))
            self.assertEqual(parse_card_item_id(hid), (sid, True))

    def test_trade_valuation_and_explorer_card_stashes(self) -> None:
        norm = make_inventory_item(card_item_id("green_dragon", holo=False))
        holo = make_inventory_item(card_item_id("green_dragon", holo=True))
        v_norm = item_trade_value_copper(norm)
        v_holo = item_trade_value_copper(holo)
        self.assertGreater(v_norm, 0)
        self.assertEqual(v_holo, v_norm * HOLO_VALUE_MULTIPLIER)

        fake_sp = SimpleNamespace(
            profile=SimpleNamespace(handle="card_trader_test"),
            gear=SimpleNamespace(char_level=30),
        )
        stash = ensure_explorer_resources(fake_sp)
        card_keys = [k for k in stash if k.startswith("card_")]
        self.assertGreaterEqual(len(card_keys), 1)
        for ck in card_keys:
            self.assertIsNotNone(get_item(ck))


class TestCollectionAndPersistence(unittest.TestCase):
    def test_pack_binder_roundtrip_and_profile_persistence(self) -> None:
        prof = PlayerProfile()
        col = prof.card_collection
        col.add_card("skeleton", holo=False, qty=2)
        col.add_card("brimstone_imp", holo=True, qty=1)
        col.toggle_deck_card("skeleton", holo=False)
        col.toggle_deck_card("brimstone_imp", holo=True)

        inv = Inventory()
        ok, _ = col.withdraw_to_inventory(inv, "brimstone_imp", holo=True)
        self.assertTrue(ok)
        self.assertEqual(col.count("brimstone_imp", True), 0)
        # Withdrawing last copy trims it from active_deck
        self.assertNotIn(("brimstone_imp", True), col.active_deck)

        # Deposit back from pack
        slot_idx = next(i for i, s in enumerate(inv.active_bag.slots) if s is not None and s.item_id == "card_brimstone_imp_holo")
        ok2, _ = col.deposit_from_inventory(inv, slot_idx)
        self.assertTrue(ok2)
        self.assertEqual(col.count("brimstone_imp", True), 1)
        self.assertIsNone(inv.active_bag.slots[slot_idx])

        # JSON save round-trip
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(restored.card_collection.count("skeleton", False), 2)
        self.assertEqual(restored.card_collection.count("brimstone_imp", True), 1)
        self.assertIn(("skeleton", False), restored.card_collection.active_deck)


class TestOrthogonalGridFlipMatch(unittest.TestCase):
    def test_orthogonal_only_and_elemental_weakness_bonus(self) -> None:
        # Holy (church_mouse P1) vs Undead (skeleton P3): +3 weakness -> eff 4 >= 3 -> FLIPS!
        will_flip, mod, eff, reason = evaluate_orthogonal_clash(CARD_CATALOG["church_mouse"], CARD_CATALOG["skeleton"])
        self.assertTrue(will_flip)
        self.assertEqual(mod, 3)
        self.assertEqual(eff, 4)
        self.assertEqual(reason, "weakness")

        # Water (frog P1) vs Fire Fiend (brimstone_imp P4): +3 weakness -> eff 4 >= 4 -> FLIPS!
        will_flip2, mod2, eff2, _ = evaluate_orthogonal_clash(CARD_CATALOG["frog"], CARD_CATALOG["brimstone_imp"])
        self.assertTrue(will_flip2)
        self.assertEqual(mod2, 3)
        self.assertEqual(eff2, 4)

        # Diagonal neighbor must NOT flip
        match = BestiaryMatch(
            [("green_dragon", False), ("church_mouse", False), ("skeleton", False), ("frog", False), ("goblin", False)],
            [("skeleton", False), ("brimstone_imp", False), ("frog", False), ("goblin", False), ("mushroom", False)],
            first_turn="opponent",
        )
        # Opponent places Skeleton (P3) at (0,0)
        res0 = match.place_card("opponent", 0, 0, 0)
        self.assertTrue(res0.ok)
        # Player places Green Dragon (P8) diagonally at (1,1) -> 0 flips!
        res1 = match.place_card("player", 0, 1, 1)
        self.assertTrue(res1.ok)
        self.assertEqual(len(res1.flips), 0)
        self.assertEqual(match.board[0][0].owner, "opponent")

        # Opponent places Brimstone Imp (P4) at (2,2)
        match.place_card("opponent", 0, 2, 2)
        # Player places Church Mouse (P1, Holy) orthogonally at (0,1) -> flips Skeleton at (0,0)!
        res2 = match.place_card("player", 0, 0, 1)
        self.assertTrue(res2.ok)
        self.assertEqual(len(res2.flips), 1)
        self.assertEqual(match.board[0][0].owner, "player")

    def test_full_match_with_all_ai_difficulties(self) -> None:
        for diff, bsize in (("novice", 3), ("regular", 3), ("master", 4)):
            hsize = 8 if bsize == 4 else 5
            opp_hand, _, _ = build_npc_deck("maren", level=35, hand_size=hsize, seed=7)
            col = CardCollection()
            for sid in ALL_CARD_IDS[:10]:
                col.add_card(sid, holo=False, qty=1)
            p_hand = col.build_hand_for_match(hand_size=hsize)
            match = BestiaryMatch(p_hand, opp_hand, difficulty=diff, board_size=bsize)
            rng = random.Random(99)
            steps = 0
            while not match.finished and steps < 25:
                mv = CardAI.choose_move(match, side=match.turn, rng=rng)
                self.assertIsNotNone(mv)
                res = match.place_card(match.turn, *mv)
                self.assertTrue(res.ok)
                steps += 1
            self.assertTrue(match.finished)
            self.assertIn(match.winner, ("player", "opponent", "draw"))


class TestStyleC2PixelRenderer(unittest.TestCase):
    def test_render_all_100_cards_and_holo_tilt_phases(self) -> None:
        # Render all 100 species headlessly (zero OpenGL)
        for sid in ALL_CARD_IDS:
            arr = render_card_rgba(sid, owner="player", holo=False)
            self.assertEqual(arr.shape, (CARD_H, CARD_W, 4))
            self.assertTrue(np.any(arr[:, :, 3] == 255))

        # Verify Holo tilt phases visibly shift foil backdrop while keeping monster ink opaque
        h0 = render_card_rgba("skeleton", owner="blue", holo=True, holo_phase=0)
        h3 = render_card_rgba("skeleton", owner="blue", holo=True, holo_phase=3)
        self.assertEqual(h0.shape, (CARD_H, CARD_W, 4))
        self.assertFalse(np.array_equal(h0[18:65, 11:61], h3[18:65, 11:61]))
        # Undiscovered silhouette also renders cleanly
        sil = render_card_rgba("green_dragon", owner="neutral", holo=False, discovered=False)
        self.assertEqual(sil.shape, (CARD_H, CARD_W, 4))


class TestCardMarketEmergence(unittest.TestCase):
    def test_hourly_market_drift_spotlights_remarks_and_persistence(self) -> None:
        from core.card_catalog import set_card_market_provider
        from core.card_market import CardMarket
        from core.emergence import EmergenceManager

        em = EmergenceManager(seed=42)
        cm = em.card_market
        self.assertIsInstance(cm, CardMarket)
        self.assertIn(cm.spotlight_hot, CARD_CATALOG)
        self.assertIn(cm.spotlight_glut, CARD_CATALOG)

        # Spotlight hot card should trade above baseline; glut below baseline
        hot_m = cm.multiplier_for(cm.spotlight_hot, holo=False)
        glut_m = cm.multiplier_for(cm.spotlight_glut, holo=False)
        self.assertGreater(hot_m, 1.2)
        self.assertLess(glut_m, 0.85)

        # Advance 48 hours and verify Chronicle notices & remarks work
        notices = cm.tick_hours(48.0)
        self.assertGreaterEqual(len(notices), 1)
        remark = cm.remark(random.Random(7))
        self.assertIsInstance(remark, str)
        self.assertGreater(len(remark), 10)

        # Live provider hooks into card_trade_value & ExplorerTrade valuation
        try:
            set_card_market_provider(cm.multiplier_for)
            v_live = card_trade_value(cm.spotlight_hot, holo=False, apply_market=True)
            v_base = card_trade_value(cm.spotlight_hot, holo=False, apply_market=False)
            self.assertNotEqual(v_live, v_base)
        finally:
            set_card_market_provider(None)

        # Persistence round-trip through EmergenceManager
        em2 = EmergenceManager(seed=99)
        em2.load_dict(em.to_dict())
        self.assertEqual(em2.card_market.spotlight_hot, cm.spotlight_hot)
        self.assertEqual(em2.card_market.spotlight_glut, cm.spotlight_glut)
        self.assertAlmostEqual(em2.card_market.holo_index, cm.holo_index, places=3)


if __name__ == "__main__":
    unittest.main()
