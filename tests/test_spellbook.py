"""Spellbook: learning from Spell Pages, casting without a staff, page drops and bad-luck protection."""
from __future__ import annotations

import random
import unittest

from assets.combat.controller import CombatController
from assets.items import ITEM_CATALOG, get_item, make_inventory_item
from assets.magic import SPELL_CATALOG
from assets.magic.spells import MONSTER_ONLY_SPELL_IDS, SpellRank
from assets.monsters import Skeleton
from assets.professions import forgecraft as fc
from assets.professions.core import PlayerProfile
from assets.weapons import ShortSword
from core import spellbook as sb
from core.action_bar import ACTION_SLOTS, ActionBar, is_bar_item, item_key, spell_key
from core.stats import CharacterStats


class _Roll:
    """Stand-in rng whose `random()` always returns `value`."""

    def __init__(self, value: float) -> None:
        self.value = value

    def random(self) -> float:
        return self.value


def _spell_gear(spell_id: str, quality: float = 0.0):
    staff = make_inventory_item("simple_wooden_staff")
    staff.rarity, staff.spell_id, staff.roll_quality = "magic", spell_id, quality
    return staff


class TestSpellbook(unittest.TestCase):
    def test_learnable_set_excludes_monster_only_and_wizard_except_the_walls(self):
        self.assertEqual(len(sb.LEARNABLE_SPELL_IDS), 91)
        self.assertFalse([s for s in sb.LEARNABLE_SPELL_IDS if "_song_" in s])
        for sid in sb.LEARNABLE_SPELL_IDS:
            self.assertNotIn(sid, MONSTER_ONLY_SPELL_IDS)
            if SPELL_CATALOG[sid].rank is SpellRank.WIZARD:
                self.assertIn(sid, sb.LEARNABLE_WIZARD_SPELL_IDS)
        self.assertLessEqual(sb.LEARNABLE_WIZARD_SPELL_IDS, set(sb.LEARNABLE_SPELL_IDS))
        for sid in sb.LEARNABLE_WIZARD_SPELL_IDS:
            self.assertEqual(make_inventory_item(sb.page_item_id(sid)).item_id, sb.page_item_id(sid))
            book = sb.Spellbook()
            self.assertTrue(book.learn(sid)[0])
            self.assertEqual(book.entry(sid).max_charges, 2)

    def test_learn_once_and_survive_save(self):
        profile = PlayerProfile()
        book = profile.spellbook
        self.assertTrue(book.learn("apprentice_magic_bolt")[0])
        self.assertFalse(book.learn("apprentice_magic_bolt")[0])
        profile.action_bar.assign(1, spell_key("apprentice_magic_bolt"))
        loaded = PlayerProfile.from_dict(profile.to_dict())
        self.assertTrue(loaded.spellbook.knows("apprentice_magic_bolt"))
        self.assertEqual(loaded.action_bar.slots, ["", "spell:apprentice_magic_bolt"] + [""] * (ACTION_SLOTS - 2))

    def test_bar_slots_move_swap_clear_and_stay_as_saved(self):
        bar = ActionBar()
        bar.add_first_empty(spell_key("apprentice_bless"))
        bar.add_first_empty(item_key("pot_x"))
        bar.assign(3, spell_key("apprentice_bless"))  # moves rather than duplicates
        self.assertEqual(bar.slots, ["", "item:pot_x", "", "spell:apprentice_bless"] + [""] * (ACTION_SLOTS - 4))
        bar.swap(1, ACTION_SLOTS - 1)
        bar.clear(3)
        bar.hidden = True
        loaded = ActionBar()
        loaded.load_dict(bar.to_dict())
        self.assertEqual(loaded.slots, [""] * (ACTION_SLOTS - 1) + ["item:pot_x"])
        self.assertTrue(loaded.hidden)

    def test_five_slot_save_loads_into_the_ten_slot_bar(self):
        old = [spell_key("apprentice_bless"), "", item_key("pot_x"), "", spell_key("adept_slow")]
        bar = ActionBar()
        bar.load_dict({"slots": old, "hidden": False})
        self.assertEqual(ACTION_SLOTS, 10)
        self.assertEqual(bar.slots, old + [""] * 5)

    def test_spell_pages_and_gear_stay_off_the_bar(self):
        self.assertFalse(is_bar_item(make_inventory_item("page_apprentice_bless")))
        self.assertFalse(is_bar_item(None))

    def test_charges_refill_slowly_and_fully_on_rest(self):
        book = sb.Spellbook()
        book.learn("adept_slow")
        entry = book.entry("adept_slow")
        entry.charges = 0
        book.tick(89.0)
        self.assertEqual(entry.charges, 0)
        book.tick(2.0)
        self.assertEqual(entry.charges, 1)
        book.restore_all()
        self.assertEqual(entry.charges, entry.max_charges)

    def test_pages_stay_out_of_pinned_catalog(self):
        for sid in sb.LEARNABLE_SPELL_IDS:
            item_id = sb.page_item_id(sid)
            self.assertNotIn(item_id, ITEM_CATALOG)
            self.assertIsNotNone(get_item(item_id))
            page = make_inventory_item(item_id)
            self.assertEqual((page.category, page.subtype), ("consumable", "spell_page"))
            self.assertEqual(sb.spell_id_from_page(page.item_id), sid)


class TestPageDrops(unittest.TestCase):
    def test_pity_guarantees_a_page(self):
        for sid, attempts in (("apprentice_magic_bolt", 4), ("adept_slow", 5), ("archmage_nova", 7)):
            book = sb.Spellbook()
            gear = _spell_gear(sid)
            for n in range(1, attempts + 1):
                dropped, book.page_misses = sb.roll_pages([gear], book, _Roll(0.999999))
                self.assertEqual(dropped, [sid] if n == attempts else [], (sid, n))
            self.assertNotIn(sid, book.page_misses)

    def test_high_roll_counts_double_and_known_spells_drop_nothing(self):
        book = sb.Spellbook()
        _, misses = sb.roll_pages([_spell_gear("adept_slow", quality=0.9)], book, _Roll(0.99))
        self.assertEqual(misses, {"adept_slow": 2})
        self.assertEqual(book.page_misses, {})  # rolling never mutates the book
        book.learn("adept_slow")
        self.assertEqual(sb.roll_pages([_spell_gear("adept_slow")], book, _Roll(0.0))[0], [])

    def test_disenchant_dry_run_matches_and_commits_once(self):
        profile = PlayerProfile()
        gear = [_spell_gear("apprentice_magic_bolt"), _spell_gear("apprentice_magic_bolt")]
        for seed in range(20):
            profile.spellbook.page_misses = {}
            level = profile.get_profession("mining").level
            dry = fc.salvage_outputs(level, gear, random.Random(seed), book=profile.spellbook)
            self.assertEqual(profile.spellbook.page_misses, {})
            real = dict(fc.salvage_gear(profile, gear, rng=random.Random(seed)).outputs)
            self.assertEqual(dry, real, seed)
            self.assertLessEqual(real.get("page_apprentice_magic_bolt", 0), 1)

    def test_odds_preview_names_the_spell(self):
        book = sb.Spellbook()
        self.assertEqual(fc.page_odds_preview([_spell_gear("adept_slow")], book), "Page of Adept's Slow: 20%")
        book.learn("adept_slow")
        self.assertEqual(fc.page_odds_preview([_spell_gear("adept_slow")], book), "")


class TestLearnedCasting(unittest.TestCase):
    def setUp(self):
        self.combat = CombatController(weapon=ShortSword())
        self.combat.player_stats = CharacterStats(magic=40)
        self.combat.weapon_drawn = False
        self.book = sb.Spellbook()

    def _cast(self, spell_id: str, target="player"):
        self.book.learn(spell_id)
        return self.combat.cast_learned_spell(self.book.entry(spell_id), 0.0, 0.0, 0.0, 0.0, [], target=target)

    def test_cast_spends_a_charge_and_leaves_the_weapon_alone(self):
        sword = self.combat.weapon
        events = self._cast("apprentice_bless")
        self.assertEqual([e.kind for e in events], ["cast"])
        self.assertEqual(self.book.entry("apprentice_bless").charges, 5)
        self.assertIs(self.combat.weapon, sword)
        self.assertFalse(self.combat.weapon_drawn)
        self.assertEqual(self.combat.swing_timer, 0.0)

    def test_low_magic_or_empty_refuses_without_spending(self):
        self.combat.player_stats = CharacterStats(magic=11)
        events = self._cast("apprentice_bless")
        self.assertIn("needs 12 Magic", events[0].message)
        self.assertEqual(self.book.entry("apprentice_bless").charges, 6)
        self.combat.player_stats = CharacterStats(magic=40)
        self.book.entry("apprentice_bless").charges = 0
        self.assertIn("spent", self._cast("apprentice_bless")[0].message)

    def test_attack_spell_needs_a_target(self):
        events = self._cast("apprentice_magic_bolt", target=None)
        self.assertIn("fizzles", events[0].message)
        self.assertEqual(self.book.entry("apprentice_magic_bolt").charges, 6)

    def test_attack_spell_launches_at_a_foe(self):
        foe = Skeleton("foe", 0.0, 5.0)
        self.book.learn("apprentice_magic_bolt")
        entry = self.book.entry("apprentice_magic_bolt")
        events = self.combat.cast_learned_spell(entry, 0.0, 0.0, 0.0, 0.0, [foe], target=foe)
        self.assertEqual([e.kind for e in events], ["cast"])
        self.assertEqual([(p.spell_id, p.from_player) for p in self.combat.projectiles], [("apprentice_magic_bolt", True)])
        self.assertEqual(entry.charges, 5)


class TestSpellArt(unittest.TestCase):
    def test_every_learnable_spell_has_specific_art(self):
        from ui.spell_art import outlined_pixels, page_pixels, spell_icon_name

        for sid in sb.LEARNABLE_SPELL_IDS:
            self.assertNotIn(spell_icon_name(sid), ("generic_buff", "generic_debuff"), sid)
            self.assertIn({len(r) for r in outlined_pixels(sid)}, ({12}, {18}))
            self.assertEqual({len(r) for r in page_pixels(sid)}, {18})


if __name__ == "__main__":
    unittest.main()
