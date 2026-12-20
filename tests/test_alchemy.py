"""Alchemy profession: aspects, recipe matching, brewing, potion items, buffs/cooldowns, vendor and economy hooks."""
from __future__ import annotations

import itertools
import random
import unittest

from assets.items import ITEM_CATALOG, get_item, make_inventory_item
from assets.items.alchemy_items import PotionBrewItem, ReagentItem, alchemy_item_catalog
from assets.professions import alchemy as alch
from assets.professions.core import PlayerProfile
from assets.professions.herbalism import HERB_CATALOG
from core.market import CRAFTERS, GOODS, good_for_item
from core.player_effects import PlayerEffectManager
from core.stats import compute_character_stats


def _pool_names(mix):
    m = alch.match_potion(mix)
    return m[0].id if m else None


class TestAlchemyCatalog(unittest.TestCase):
    def test_herb_aspect_table_covers_every_herb(self) -> None:
        self.assertEqual({h.id for h in HERB_CATALOG}, set(alch.HERB_ASPECTS))
        for aspects in alch.HERB_ASPECTS.values():
            self.assertTrue(1 <= len(aspects) <= 3)
            self.assertTrue(set(aspects) <= set(alch.ASPECTS))

    def test_ids_are_globally_unique_across_specimen_catalogs(self) -> None:
        from assets.professions.cooking import DISH_CATALOG
        from assets.professions.fishing import FISH_CATALOG
        from assets.professions.mining import MINERAL_CATALOG

        ids = [p.id for p in alch.POTION_CATALOG]
        others = {s.id for s in (*FISH_CATALOG, *MINERAL_CATALOG, *HERB_CATALOG, *DISH_CATALOG)}
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & others)

    def test_every_potion_is_brewable_from_real_ingredients(self) -> None:
        all_keys = list(alch.HERB_ASPECTS) + [r.id for r in alch.REAGENT_CATALOG if r.kind in ("catalyst", "drop")]
        # `match_potion` depends solely on `ingredient_aspects(k)` vectors; keep one representative per distinct vector
        rep_by_sig: dict[tuple[tuple[str, int], ...], str] = {}
        ing_aspects: dict[str, dict[str, int]] = {}
        for k in all_keys:
            vec = dict(alch.ingredient_aspects(k))
            sig = tuple(sorted(vec.items()))
            if sig not in rep_by_sig:
                rep_by_sig[sig] = k
                ing_aspects[k] = vec
        rep_keys = list(ing_aspects)

        def _can_brew_spec(spec: alch.PotionSpec) -> bool:
            req_set = {a for a, _ in spec.reqs}
            cands = [k for k in rep_keys if req_set.intersection(ing_aspects[k])]
            cands.sort(
                key=lambda k: (
                    sum(pts for a, pts in ing_aspects[k].items() if a not in req_set),
                    -sum(pts for a, pts in ing_aspects[k].items() if a in req_set),
                )
            )
            greedy: dict[str, int] = {}
            pool: dict[str, int] = {}
            for aspect, needed in spec.reqs:
                providers = [k for k in cands if aspect in ing_aspects[k]]
                if providers and pool.get(aspect, 0) < needed:
                    best_k = providers[0]
                    while pool.get(aspect, 0) < needed:
                        greedy[best_k] = greedy.get(best_k, 0) + 1
                        for a, pts in ing_aspects[best_k].items():
                            pool[a] = pool.get(a, 0) + pts
            if greedy and _pool_names(greedy) == spec.id:
                return True
            for n in (1, 2, 3):
                counts = range(1, 7) if n < 3 else range(1, 5)
                for combo in itertools.combinations(cands, n):
                    if not req_set.issubset({a for k in combo for a in ing_aspects[k]}):
                        continue
                    for cnt in itertools.product(counts, repeat=n):
                        if sum(cnt) > 6:
                            continue
                        if _pool_names(dict(zip(combo, cnt))) == spec.id:
                            return True
            return False

        missing = [p.id for p in alch.POTION_CATALOG if not _can_brew_spec(p)]
        self.assertFalse(missing, f"unreachable potions: {sorted(missing)}")

    def test_matching_prefers_the_more_specific_recipe(self) -> None:
        self.assertEqual(_pool_names({"rg_honeycomb": 1}), "pot_minor_healing")
        self.assertEqual(_pool_names({"rg_honeycomb": 2}), "pot_healing_draught")
        self.assertEqual(_pool_names({"rg_honeycomb": 2, "rg_silver_filings": 1}), "pot_sunmend_philter")
        self.assertEqual(_pool_names({"canyon_poppy": 2}), "pot_umbraward")
        self.assertIsNone(alch.match_potion({}))

    def test_potion_item_ids_roundtrip(self) -> None:
        for p in alch.POTION_CATALOG:
            for tier in (1, 2, 3):
                for q in (False, True):
                    self.assertEqual(alch.parse_potion_item_id(p.item_id(tier, q)), (p, tier, q))
        self.assertIsNone(alch.parse_potion_item_id("pot_nope_d"))


class TestBrewing(unittest.TestCase):
    def _profile(self, level: int = 1) -> PlayerProfile:
        prof = PlayerProfile()
        prof.get_profession("alchemy").level = level
        return prof

    def test_brew_needs_vials_and_consumes_nothing_when_missing(self) -> None:
        res = alch.brew(self._profile(), {"rg_honeycomb": 1}, vials=0, rng=random.Random(1))
        self.assertTrue(res.no_vials)
        self.assertEqual(res.produced, [])

    def test_unknown_mix_makes_sludge(self) -> None:
        res = alch.brew(self._profile(), {"rg_honeycomb": 1, "rg_ectoplasm": 1, "rg_spider_venom": 1}, vials=3, rng=random.Random(2))
        if res.spec is None:
            self.assertEqual(res.produced, [(alch.SLUDGE_ID, 1)])
        self.assertGreaterEqual(res.xp_gained, 3)

    def test_batch_size_and_solvent_tier(self) -> None:
        prof = self._profile(10)
        res = alch.brew(prof, {"rg_honeycomb": 4}, solvent_id="rg_distilled_spirit", solvent_qty=2, vials=9, rng=random.Random(3))
        self.assertEqual(res.tier, 3)
        self.assertEqual(res.portions, 2)  # 4 honeycomb = 8 vigor = two Healing Draughts; capped by 2 spirits
        ids = {i for i, _ in res.produced}
        self.assertTrue(all(alch.parse_potion_item_id(i) is None or alch.parse_potion_item_id(i)[1] == 3 for i in ids))
        rec = prof.get_record("pot_healing_draught")
        self.assertTrue(rec.discovered or res.failed == res.portions)

    def test_quintessence_is_skill_scaled_and_boosted_by_shiny_herb(self) -> None:
        spec = alch.POTION_BY_ID["pot_minor_healing"]
        self.assertEqual(alch.quintessence_chance(0, spec), 0.0)
        low = alch.quintessence_chance(1, spec)
        high = alch.quintessence_chance(8, spec)
        self.assertGreater(high, low)
        self.assertAlmostEqual(alch.quintessence_chance(1, spec, shiny_herb=True) - low, 0.35, places=6)

    def test_quint_bonus_pulse_raises_the_roll(self) -> None:
        wins = 0
        for seed in range(40):
            prof = self._profile(1)
            res = alch.brew(prof, {"rg_honeycomb": 1}, vials=1, rng=random.Random(seed), quint_bonus=0.95)
            wins += res.quintessence
        self.assertGreater(wins, 20)


class TestPotionItemsAndEffects(unittest.TestCase):
    def test_every_generated_id_resolves_and_stays_out_of_item_catalog(self) -> None:
        cat = alchemy_item_catalog()
        self.assertEqual(len(cat), len(alch.REAGENT_CATALOG) + len(alch.POTION_CATALOG) * 6)
        for item_id in cat:
            self.assertIs(get_item(item_id), cat[item_id])
            self.assertNotIn(item_id, ITEM_CATALOG)
        inv = make_inventory_item("pot_hush_draught_e_q", quantity=2)
        self.assertEqual(inv.quantity, 2)

    def test_apothecary_sells_vendor_reagents_only(self) -> None:
        from ui.merchant_shop_ui import get_merchant_stock

        stock_ids = {it.item_id for it in get_merchant_stock("faire_apothecary")}
        self.assertTrue(set(alch.VENDOR_REAGENT_IDS) <= stock_ids)
        self.assertIn(alch.VIAL_ID, stock_ids)
        self.assertFalse({"rg_spider_venom", "rg_ectoplasm", "rg_dweller_ichor", alch.SLUDGE_ID} & stock_ids)

    def test_potions_have_cooldown_groups(self) -> None:
        self.assertEqual(get_item("pot_minor_healing_d").potion_cooldown[0], "heal")
        pot = get_item("pot_emberward_d")
        self.assertIsInstance(pot, PotionBrewItem)
        self.assertEqual(pot.potion_cooldown[0], "brew")
        self.assertIsInstance(get_item("rg_honeycomb"), ReagentItem)

    def test_ward_potion_mitigates_matching_element_only(self) -> None:
        fx = PlayerEffectManager()
        fx.apply_potion(alch.make_effect(alch.POTION_BY_ID["pot_emberward"], 1, False))
        self.assertEqual(fx.mitigate_damage(20, "fire")[0], 10)
        self.assertEqual(fx.mitigate_damage(20, "water")[0], 20)

    def test_tradeoff_potion_buffs_one_element_and_hurts_the_opposite(self) -> None:
        fx = PlayerEffectManager()
        fx.apply_potion(alch.make_effect(alch.POTION_BY_ID["pot_salamander_brew"], 1, False))
        self.assertLess(fx.mitigate_damage(20, "fire")[0], 20)
        self.assertGreater(fx.mitigate_damage(20, "water")[0], 20)
        self.assertGreaterEqual(fx.mitigate_damage(1, "fire")[0], 1)  # never absorbed to zero by a potion alone

    def test_potions_in_one_group_replace_each_other(self) -> None:
        fx = PlayerEffectManager()
        fx.apply_potion(alch.make_effect(alch.POTION_BY_ID["pot_emberward"], 1, False))
        fx.apply_potion(alch.make_effect(alch.POTION_BY_ID["pot_tideward"], 1, False))
        self.assertEqual([e.spell_id for e in fx.active_list()], ["potion_tideward"])

    def test_invisibility_breaks_and_poison_drains(self) -> None:
        fx = PlayerEffectManager()
        fx.apply_potion(alch.make_effect(alch.POTION_BY_ID["pot_nightshade_cloak"], 1, False))
        self.assertTrue(fx.is_invisible)
        drained = 0
        for _ in range(10):  # 2.5 s: one 2 s poison pulse
            fx.tick(0.25)
            drained += fx.last_drain_hp
        self.assertEqual(drained, 3)
        self.assertTrue(fx.break_invisibility())
        self.assertFalse(fx.is_invisible)

    def test_cooldown_ticks_down_without_sickness(self) -> None:
        fx = PlayerEffectManager()
        fx.start_cooldown("heal", 15.0)
        self.assertGreater(fx.cooldown_remaining("heal"), 14.0)
        for _ in range(70):
            fx.tick(0.25)
        self.assertEqual(fx.cooldown_remaining("heal"), 0.0)
        self.assertEqual(fx.cooldown_remaining("brew"), 0.0)

    def test_magic_potions_feed_character_stats(self) -> None:
        fx = PlayerEffectManager()
        base = compute_character_stats(player_effects=fx)
        fx.apply_potion(alch.make_effect(alch.POTION_BY_ID["pot_quickcast_tonic"], 1, False))
        fast = compute_character_stats(player_effects=fx)
        self.assertLess(fast.spell_cooldown_mult, base.spell_cooldown_mult)
        fx.apply_potion(alch.make_effect(alch.POTION_BY_ID["pot_siphon_tonic"], 1, False))
        slow = compute_character_stats(player_effects=fx)
        self.assertGreater(slow.spell_cooldown_mult, 1.0)
        self.assertGreater(slow.spell_damage_bonus, base.spell_damage_bonus)
        fx.apply_potion(alch.make_effect(alch.POTION_BY_ID["pot_clear_mind_draught"], 1, False))
        self.assertGreater(compute_character_stats(player_effects=fx).magic, base.magic)

    def test_luck_potion_adds_shiny_bonus_to_every_profession(self) -> None:
        from assets.professions.core import set_shiny_bonus_provider, shiny_bonus_now

        fx = PlayerEffectManager()
        set_shiny_bonus_provider(fx.total_shiny_bonus)
        try:
            self.assertEqual(shiny_bonus_now(), 0.0)
            fx.apply_potion(alch.make_effect(alch.POTION_BY_ID["pot_fortune_draught"], 1, False))
            self.assertGreater(shiny_bonus_now(), 0.0)
        finally:
            set_shiny_bonus_provider(None)

    def test_cleanse_removes_debuffs(self) -> None:
        from core.player_effects import ActiveSpellEffect

        fx = PlayerEffectManager()
        fx.active["curse"] = ActiveSpellEffect("curse", "Curse", "debuff", 30.0, 30.0, is_debuff=True)
        self.assertEqual(fx.cleanse(), ["Curse"])
        self.assertFalse(fx.active_list())

    def test_quintessence_and_tier_scale_duration_and_power(self) -> None:
        spec = alch.POTION_BY_ID["pot_hares_draught"]
        d1 = alch.make_effect(spec, 1, False)
        d3q = alch.make_effect(spec, 3, True)
        self.assertGreater(d3q.duration_s, d1.duration_s * 12)
        self.assertGreater(d3q.speed_multiplier, d1.speed_multiplier)
        self.assertIsNone(alch.make_effect(alch.POTION_BY_ID["pot_healing_draught"], 1, False))
        self.assertGreater(alch.potion_heal(alch.POTION_BY_ID["pot_healing_draught"], 3, True), alch.potion_heal(alch.POTION_BY_ID["pot_healing_draught"], 1, False))


class TestEconomyHooks(unittest.TestCase):
    def test_elixir_good_is_traded_and_mapped(self) -> None:
        self.assertIn("elixirs", GOODS)
        self.assertTrue(any(c.output == "elixirs" for c in CRAFTERS))
        self.assertEqual(good_for_item(get_item("pot_emberward_d")), "elixirs")
        self.assertEqual(good_for_item(get_item("rg_honeycomb")), "elixirs")
        self.assertEqual(good_for_item(get_item("pot_minor_healing_d")), "elixirs")

    def test_alchemy_rumor_and_pulse(self) -> None:
        line = alch.sample_alchemy_rumor(random.Random(5))
        self.assertIsInstance(line, str)
        self.assertTrue(line)
        from core.emergence import WORLD_PULSE_CATALOG

        self.assertTrue(any(p.effect_kind == "brew_quint" for p in WORLD_PULSE_CATALOG))

    def test_monster_reagent_drops_reference_real_reagents(self) -> None:
        for rid, chance in alch.MONSTER_REAGENT_DROPS.values():
            self.assertIn(rid, alch.REAGENT_BY_ID)
            self.assertTrue(0.0 < chance <= 1.0)


if __name__ == "__main__":
    unittest.main()
