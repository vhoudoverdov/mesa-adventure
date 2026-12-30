"""Discovery professions (Fishing, Mining, Herbalism, Cooking), shiny variants, records, and Wiki parity."""
from __future__ import annotations

from core.ecology import active_ecology, set_active_ecology
from tests._mesa_base import (
    MesaWorldTestCase,
    get_wiki_data,
    BIOME_IDS,
    DEPOSIT_TYPES,
    FAST_TRAVEL_SPOTS,
    FISH_CATALOG,
    POND_CATALOG,
    FishingSession,
    MINERAL_CATALOG,
    MMOSimulator,
    MiningSession,
    Path,
    PlayerProfile,
    dominant_biome,
    find_cast_target,
    find_nearby_deposit,
    fishing_stats_for_level,
    load_profile,
    mining_stats_for_level,
    random,
    roll_fish_catch,
    roll_mineral_yield,
    save_profile,
    spawn_monster,
    tempfile,
    tick_deposits,
    unittest,
)


class TestProfessions(MesaWorldTestCase):
    def setUp(self) -> None:
        super().setUp()
        # A booted game (smoke tests) leaves its ecology installed, which stretches node regrowth: start neutral.
        self.addCleanup(set_active_ecology, active_ecology())
        set_active_ecology(None)

    def test_professions_and_save_roundtrip(self) -> None:
        prof = PlayerProfile()
        fish = prof.get_profession("fishing")
        self.assertTrue(fish.add_xp(450))
        self.assertGreaterEqual(fish.level, 3)

        rec = prof.get_record("mirage_koi")
        is_new, is_pb = rec.record_catch(71.2, True, "mesa")
        self.assertTrue(is_new)
        self.assertFalse(is_pb)
        self.assertTrue(rec.has_shiny)
        prof.discovered_landmarks.add("arch")

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "save.json"
            self.assertTrue(save_profile(prof, p))
            loaded = load_profile(p)
            self.assertEqual(loaded.get_profession("fishing").level, fish.level)
            self.assertEqual(loaded.get_record("mirage_koi").best_cm, 71.2)
            self.assertTrue(loaded.get_record("mirage_koi").has_shiny)
            self.assertIn("arch", loaded.discovered_landmarks)

    def test_unreadable_save_is_copied_aside_before_it_can_be_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "save.json"
            p.write_text('{"inventory": ', encoding="utf-8")
            loaded = load_profile(p)
            self.assertIn("could not be read", loaded.load_warning)
            self.assertTrue(save_profile(loaded, p))
            (backup,) = Path(tmp).glob("save.unreadable-*.json")
            self.assertEqual(backup.read_text(encoding="utf-8"), '{"inventory": ')

    def test_fishing_cast_bite_catch_flow(self) -> None:
        s1 = fishing_stats_for_level(1)
        s8 = fishing_stats_for_level(8)
        self.assertLess(s8["wait_mult"], s1["wait_mult"])
        self.assertGreater(s8["shiny_chance"], s1["shiny_chance"])

        rng = random.Random(11)
        for biome in ("mesa", "valley", "alpine"):
            sp, sz, _ = roll_fish_catch(biome, "SUNSET", 4, rng=rng)
            self.assertEqual(sp.biome, biome)
            self.assertGreaterEqual(sz, sp.min_cm)
            self.assertLessEqual(sz, sp.max_cm)

        spot = FAST_TRAVEL_SPOTS["mesa"]
        self.assertIsNotNone(find_cast_target(spot.x, spot.z, spot.facing_deg, self.world))

        profile = PlayerProfile()
        sess = FishingSession()
        ok, _ = sess.try_cast(spot.x, spot.z, spot.facing_deg, self.world, "SUNSET", profile, rng=rng)
        self.assertTrue(ok)
        self.assertEqual(sess.state, FishingSession.WAITING)

        bite_msg = sess.update(sess.wait_duration + 0.1)
        self.assertIsNotNone(bite_msg)
        self.assertEqual(sess.state, FishingSession.BITE)

        msg, res = sess.attempt_reel(profile, allow_failure=False)
        self.assertIsNotNone(res)
        self.assertIn("Caught", msg)
        self.assertEqual(profile.get_profession("fishing").total_catches, 1)
        self.assertTrue(profile.get_record(res.species.id).discovered)
        self.assertGreaterEqual(len(FISH_CATALOG), 24)

    def test_mining_deposits_and_extraction_flow(self) -> None:
        # Overworld contains copper, silver, gold, quartz, and amethyst deposits
        overworld_types = {d.deposit_type for d in self.world.ore_deposits}
        self.assertTrue({"copper", "silver", "gold", "quartz", "amethyst"}.issubset(overworld_types))
        self.assertGreaterEqual(len(MINERAL_CATALOG), 24)
        self.assertIn("sunstone", DEPOSIT_TYPES)

        s1 = mining_stats_for_level(1)
        s8 = mining_stats_for_level(8)
        self.assertLess(s8["chip_mult"], s1["chip_mult"])
        self.assertGreater(s8["shiny_chance"], s1["shiny_chance"])

        rng = random.Random(21)
        m, ct, _ = roll_mineral_yield("copper", "mesa", 3, rng=rng)
        self.assertGreaterEqual(ct, m.min_ct)
        self.assertLessEqual(ct, m.max_ct)

        dep = self.world.ore_deposits[0]
        self.assertIs(find_nearby_deposit(dep.x + 1.1, dep.z, self.world.ore_deposits), dep)

        profile = PlayerProfile()
        sess = MiningSession()
        ok, _ = sess.try_start(dep.x + 1.1, dep.z, self.world.ore_deposits, profile, rng=rng)
        self.assertTrue(ok)
        self.assertEqual(sess.state, MiningSession.CHIPPING)

        strike_msg = sess.update(sess.chip_duration + 0.1)
        self.assertIsNotNone(strike_msg)
        self.assertEqual(sess.state, MiningSession.STRIKE)

        msg, res = sess.attempt_strike(profile, allow_failure=False)
        self.assertIsNotNone(res)
        self.assertIn("Mined", msg)
        self.assertTrue(dep.is_depleted)
        self.assertEqual(profile.get_profession("mining").total_catches, 1)
        self.assertTrue(profile.get_record(res.mineral.id).discovered)

        # Regenerating deposit cooldown brings the node back online
        tick_deposits(self.world.ore_deposits, MiningSession.RESPAWN_SECONDS + 1.0)
        self.assertFalse(dep.is_depleted)

    def test_expanded_professions_and_wiki_shiny_variants(self) -> None:
        import json
        from pathlib import Path
        from assets.colors import PaintColor
        from world.overworld_data import BIOME_DISPLAY_NAMES

        # At least 24 fish species and 24 mineral/ore types, all with unique IDs & valid biomes
        self.assertGreaterEqual(len(FISH_CATALOG), 24)
        self.assertGreaterEqual(len(MINERAL_CATALOG), 24)
        self.assertEqual(len({f.id for f in FISH_CATALOG}), len(FISH_CATALOG))
        self.assertEqual(len({m.id for m in MINERAL_CATALOG}), len(MINERAL_CATALOG))
        for f in FISH_CATALOG:
            self.assertIn(f.biome, BIOME_DISPLAY_NAMES)
        for m in MINERAL_CATALOG:
            self.assertIn(m.biome, BIOME_DISPLAY_NAMES)

        # wiki/data.json exports every fish, mineral & herb once, with normal + shiny variant models & PaintColor palettes
        from assets.professions.alchemy import POTION_CATALOG
        from assets.professions.cooking import DISH_CATALOG
        from assets.professions.forgecraft import FORGE_RECIPES
        from assets.professions.herbalism import HERB_CATALOG
        root = Path(__file__).resolve().parent.parent
        wiki_data = get_wiki_data()
        profs = wiki_data.get("professions", [])
        self.assertEqual(len(profs), len(FISH_CATALOG) + len(POND_CATALOG) + len(MINERAL_CATALOG) + len(HERB_CATALOG) + len(DISH_CATALOG) + len(POTION_CATALOG) + len(FORGE_RECIPES))
        self.assertEqual(len({p["id"] for p in profs}), len(profs))
        valid_enums = {p.name for p in PaintColor}
        for p in profs:
            self.assertIn(p["profession"], ("fishing", "mining", "herbalism", "cooking", "alchemy", "forging"))
            self.assertTrue(p["has_shiny"])
            self.assertIsNotNone(p["model"])
            self.assertIsNotNone(p["shiny_model"])
            if p["profession"] == "fishing":
                self.assertGreaterEqual(p["part_count"], 40, f"Fish {p['id']} should have detailed 3D geometry")
            self.assertGreater(len(p["palette"]), 0)
            self.assertGreater(len(p["shiny_palette"]), 0)
            for sw in p["palette"] + p["shiny_palette"]:
                self.assertIn(sw["enum"], valid_enums)

        # GitHub Pages workflow automatically triggers on profession & paint color changes
        wf = (root / ".github" / "workflows" / "deploy-wiki.yml").read_text(encoding="utf-8")
        self.assertIn("assets/professions/**", wf)
        self.assertIn("assets/colors.py", wf)

    def test_herbalism_profession_nodes_and_wiki_export(self) -> None:
        import json
        import random
        from pathlib import Path
        from assets.professions.herbalism import (
            HERB_BY_ID,
            HERB_CATALOG,
            find_nearby_herb,
            gather_herb_node,
            tick_herbs,
        )

        # Exactly 24 unique botanical herbs spanning all 11 overworld biomes
        self.assertGreaterEqual(len(HERB_CATALOG), 24)
        self.assertEqual(len(HERB_BY_ID), len(HERB_CATALOG))
        covered_biomes = {h.biome for h in HERB_CATALOG}
        self.assertEqual(covered_biomes, set(BIOME_IDS) | {"jungle"})

        # Sporadic overworld herb nodes: a few per biome, all on dry land & in matching biome
        self.assertGreaterEqual(len(self.world.herb_nodes), 11)
        self.assertLessEqual(len(self.world.herb_nodes), 70)
        for node in self.world.herb_nodes:
            self.assertIn(node.herb_id, HERB_BY_ID)
            self.assertEqual(dominant_biome(node.x, node.z), node.biome, f"Herb {node.id} in wrong biome!")
            _, in_water = self.world.sample_ground(node.x, node.z)
            self.assertFalse(in_water, f"Herb {node.id} spawned in water!")

        # Gathering & regrowth cycle
        node = self.world.herb_nodes[0]
        self.assertIs(find_nearby_herb(node.x, node.z, self.world.herb_nodes), node)
        prof = PlayerProfile()
        res = gather_herb_node(node, prof, rng=random.Random(42))
        self.assertEqual(res.spec.id, node.herb_id)
        self.assertTrue(node.depleted)
        self.assertIsNone(find_nearby_herb(node.x, node.z, self.world.herb_nodes, include_depleted=False))
        self.assertTrue(prof.get_record(node.herb_id).discovered)
        self.assertGreater(prof.get_profession("herbalism").xp, 0)
        tick_herbs([node], node.respawn_duration + 1.0)
        self.assertFalse(node.depleted)

        # Explorer's Guide wiki/data.json includes all 24 herbs with botanical species & 3D models
        root = Path(__file__).resolve().parent.parent
        wiki_data = get_wiki_data()
        wiki_herbs = [p for p in wiki_data["professions"] if p["profession"] == "herbalism"]
        self.assertEqual(len(wiki_herbs), len(HERB_CATALOG))
        for wh in wiki_herbs:
            self.assertTrue(wh.get("species"))
            self.assertIsNotNone(wh.get("model"))
            self.assertIsNotNone(wh.get("shiny_model"))

    def test_female_npcs_tight_radii_grand_canyon_badlands_zombies_and_prof_variability(self) -> None:
        from pathlib import Path
        from assets.npcs.mmo_sim import WANDERER_ROSTER
        from assets.professions.herbalism import find_nearby_herb
        from world.overworld_data import sample_terrain_height
        from world.tavern_data import TavernWorldData

        # 1. Female character schema in Inn (>=2 female NPCs) & Overworld (3 new in coast/fen/hollow + mixed across zones)
        for s in range(6):
            tav = TavernWorldData(seed=s)
            f_inn = [n for n in tav.npcs if n.gender == "female"]
            self.assertGreaterEqual(len(f_inn), 2)

        f_ow = [w for w in WANDERER_ROSTER if w.gender == "female"]
        m_ow = [w for w in WANDERER_ROSTER if w.gender == "male"]
        self.assertGreaterEqual(len(f_ow), 5)
        self.assertGreaterEqual(len(m_ow), 5)
        new_zone_females = {w.home_biome for w in f_ow if w.home_biome in ("coast", "fen", "hollow")}
        self.assertEqual(new_zone_females, {"coast", "fen", "hollow"})

        # 2. Tightened contextual interaction radii (ore <= 2.0, herb <= 1.75)
        dep = self.world.ore_deposits[0]
        self.assertIsNone(find_nearby_deposit(dep.x + 2.4, dep.z, self.world.ore_deposits))
        self.assertIsNotNone(find_nearby_deposit(dep.x + 1.5, dep.z, self.world.ore_deposits))
        herb = self.world.herb_nodes[0]
        self.assertIsNone(find_nearby_herb(herb.x + 2.2, herb.z, self.world.herb_nodes))
        self.assertIsNotNone(find_nearby_herb(herb.x + 1.4, herb.z, self.world.herb_nodes))

        # 3. Zero zombies in Mesa or Petrified Badlands exterior; Zombie always aggressive
        mesa_zombies = [m for m in self.world.monsters if m.species_id == "zombie" and dominant_biome(m.x, m.z) == "mesa"]
        badlands_zombies = [m for m in self.world.monsters if m.species_id == "zombie" and dominant_biome(m.x, m.z) == "badlands"]
        self.assertEqual(len(mesa_zombies), 0)
        self.assertEqual(len(badlands_zombies), 0)
        forced_z = spawn_monster("zombie", "z_force", 0.0, 0.0, temperament="passive", seed=9)
        self.assertEqual(forced_z.temperament, "aggressive")

        # 5. Monster nameplates no longer contain "AGGRO" verbiage
        vis_files = sorted(Path("assets/monsters/visuals").glob("*.py"))
        self.assertGreater(len(vis_files), 1)
        for vf in vis_files:
            self.assertNotIn("AGGRO", vf.read_text(encoding="utf-8"))

        # 6. Fishing & Mining timing variability + chance of failure inside the window
        prof = PlayerProfile()
        spot = FAST_TRAVEL_SPOTS["mesa"]
        fish_waits = []
        fish_fails = 0
        fish_wins = 0
        rng = random.Random(42)
        for _ in range(40):
            fs = FishingSession()
            ok, _ = fs.try_cast(spot.x, spot.z, spot.facing_deg, self.world, "SUNSET", prof, rng=rng)
            self.assertTrue(ok)
            fish_waits.append(fs.wait_duration)
            fs.update(fs.wait_duration + 0.1)
            _, res = fs.attempt_reel(prof, rng=rng, allow_failure=True)
            if res is None:
                fish_fails += 1
            else:
                fish_wins += 1
        self.assertGreater(max(fish_waits) - min(fish_waits), 15.0)
        self.assertGreater(fish_fails, 0)
        self.assertGreater(fish_wins, 0)
        # Rare & shiny fish are strictly harder to reel in than common fish
        fs_chk = FishingSession()
        self.assertLess(
            fs_chk.reel_failure_chance(1, "common", False),
            fs_chk.reel_failure_chance(1, "rare", False),
        )
        self.assertLess(
            fs_chk.reel_failure_chance(1, "rare", False),
            fs_chk.reel_failure_chance(1, "rare", True),
        )

        mine_waits = []
        mine_fails = 0
        mine_wins = 0
        for _ in range(40):
            dep.depleted_remaining = 0.0
            ms = MiningSession()
            ok, _ = ms.try_start(dep.x + 1.0, dep.z, self.world.ore_deposits, prof, rng=rng)
            self.assertTrue(ok)
            mine_waits.append(ms.chip_duration)
            ms.update(ms.chip_duration + 0.1)
            _, res = ms.attempt_strike(prof, rng=rng, allow_failure=True)
            if res is None:
                mine_fails += 1
            else:
                mine_wins += 1
        self.assertGreater(max(mine_waits) - min(mine_waits), 1.8)
        self.assertGreater(mine_fails, 0)
        self.assertGreater(mine_wins, 0)

    def test_fishing_records_gated_greetings_explorer_variety_and_gathering(self) -> None:
        """Personal fish records, fishing-gated greetings, varied explorer outfits, and explorer mining/herbalism."""
        from assets.npcs.mmo_sim import (
            MMOSimulator,
            WANDERER_ROSTER,
            _FISHING_GREET_LINES,
            _GREET_LINES,
        )
        from assets.professions.fishing import FISH_CATALOG
        from core.emergence import EmergenceManager

        # 1. Personal fish records in EmergenceManager persist and only trigger beat_pb after baseline
        em = EmergenceManager(seed=7)
        beat1, prev1 = em.record_fish_catch("cactus_jack", "Canyon Perch", 22.5)
        self.assertFalse(beat1)
        self.assertEqual(prev1, 0.0)
        beat2, prev2 = em.record_fish_catch("cactus_jack", "Canyon Perch", 19.0)
        self.assertFalse(beat2)
        self.assertAlmostEqual(prev2, 22.5)
        beat3, prev3 = em.record_fish_catch("cactus_jack", "Mirage Koi", 31.4)
        self.assertTrue(beat3)
        self.assertAlmostEqual(prev3, 22.5)

        em2 = EmergenceManager(seed=8)
        em2.load_dict(em.to_dict())
        self.assertIn("cactus_jack", em2.fish_records)
        self.assertAlmostEqual(em2.fish_records["cactus_jack"]["size_cm"], 31.4)

        # 2. Ordinary local catches don't spam chat; personal bests do
        mmo = MMOSimulator(self.world, seed=11)
        mmo.emergence = em
        common_fish = next(f for f in FISH_CATALOG if f.rarity == "common")
        before_len = len(mmo.chat_log)
        mmo.notify_local_player_catch(0.0, 0.0, common_fish, 18.0, is_shiny=False, is_new_pb=False)
        self.assertEqual(len(mmo.chat_log), before_len)
        mmo.notify_local_player_catch(0.0, 0.0, common_fish, 29.5, is_shiny=False, is_new_pb=True)
        self.assertGreater(len(mmo.chat_log), before_len)
        self.assertTrue(any("personal best" in m.text.lower() for m in mmo.chat_log))

        # 3. Fishing greeting line is strictly gated behind nearby fishing activity
        for ln in _GREET_LINES:
            self.assertNotIn("catch", ln.lower())
        self.assertTrue(any("catch anything good" in ln.lower() for ln in _FISHING_GREET_LINES))
        self.assertFalse(mmo._someone_fishing_nearby(999.0, 999.0, local_is_fishing=False))
        self.assertTrue(mmo._someone_fishing_nearby(999.0, 999.0, local_is_fishing=True))

        # 4. All 24 explorers have rich variety across hats, outfits, packs, and pants colors
        self.assertGreaterEqual(len({p.hat_style for p in WANDERER_ROSTER}), 6)
        self.assertGreaterEqual(len({p.outfit_style for p in WANDERER_ROSTER}), 5)
        self.assertGreaterEqual(len({p.pack_style for p in WANDERER_ROSTER}), 6)
        self.assertGreaterEqual(len({p.pants_rgb for p in WANDERER_ROSTER}), 12)

        # 5. Explorers can target nearby ore deposits & herb nodes to mine/gather
        dep = self.world.ore_deposits[0]
        sp = mmo.players[1]
        sp.x, sp.z = dep.x + 2.5, dep.z
        self.assertTrue(mmo._try_start_gather(sp))
        self.assertEqual(sp.state, "gather_walk")
        self.assertIn(sp.gather_kind, ("mine", "herb"))

        # 6. (#149) Active 3D fishing rod is built as a connected staff-like rod under rod_pivot + slightly crooked rod_tip_piv
        from unittest.mock import patch
        import assets.professions.fishing_visuals as fv
        from wiki.export import _ShimColor, _ShimEntity

        with patch.multiple(fv, Entity=_ShimEntity, color=_ShimColor):
            fvis = fv.FishingVisuals()
            self.assertIsNotNone(fvis.rod_pivot)
            self.assertIsNotNone(fvis.rod_tip_piv)
            self.assertIs(fvis.rod_tip_piv.parent, fvis.rod_pivot)
            self.assertIs(fvis.rod_eyelet.parent, fvis.rod_tip_piv)
            # Every segment of the rod is parented to rod_pivot or rod_tip_piv (never floating as unrotated root siblings)
            for seg in fvis.rod_segs:
                self.assertIn(seg.parent, (fvis.rod_pivot, fvis.rod_tip_piv))

    def test_invisible_variable_gather_windows_and_chat_logging(self) -> None:
        """Fishing/mining gather windows vary randomly in length, stay off-screen, and log results to chat."""
        prof = PlayerProfile()
        spot = FAST_TRAVEL_SPOTS["mesa"]
        rng = random.Random(101)

        fish_windows: list[float] = []
        for _ in range(30):
            fs = FishingSession()
            ok, _ = fs.try_cast(spot.x, spot.z, spot.facing_deg, self.world, "DAY", prof, rng=rng)
            self.assertTrue(ok)
            self.assertGreaterEqual(fs.bite_window, 0.75)
            fish_windows.append(fs.bite_window)
        self.assertGreater(max(fish_windows) - min(fish_windows), 0.6)

        dep = self.world.ore_deposits[0]
        mine_windows: list[float] = []
        for _ in range(30):
            dep.depleted_remaining = 0.0
            ms = MiningSession()
            ok, _ = ms.try_start(dep.x + 1.0, dep.z, self.world.ore_deposits, prof, rng=rng)
            self.assertTrue(ok)
            self.assertGreaterEqual(ms.strike_window, 0.80)
            mine_windows.append(ms.strike_window)
        self.assertGreater(max(mine_windows) - min(mine_windows), 0.6)

        # notify_local_player_catch/mine with announce=False suppresses duplicate system lines
        mmo = MMOSimulator(self.world, seed=19)
        before_sys = len([m for m in mmo.chat_log if m.is_system])
        mmo.notify_local_player_catch(0.0, 0.0, FISH_CATALOG[0], 35.0, is_shiny=False, is_new_pb=True, announce=False)
        mmo.notify_local_player_mine(0.0, 0.0, "Copper Ore", 8.0, is_shiny=False, rarity="common", announce=False)
        after_sys = len([m for m in mmo.chat_log if m.is_system])
        self.assertEqual(after_sys, before_sys)

        # main.py no longer renders on-screen fishing/mining waiting, bite, or strike banners
        main_src = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
        for forbidden in (
            "FISHING: Watching the bobber",
            "!! BITE !!",
            "!! VEIN CRACKING !!",
            "MINING {self.mining.target_deposit.label.upper()}",
        ):
            self.assertNotIn(forbidden, main_src)


class TestCooking(unittest.TestCase):
    def test_catalog_has_50_unique_fish_and_herb_stews(self) -> None:
        from assets.professions.cooking import DISH_CATALOG, MAX_COOK_SLOTS, is_fish_species
        from assets.professions.fishing import FISH_BY_ID
        from assets.professions.herbalism import HERB_BY_ID
        from assets.professions.core import RARITY_ORDER

        self.assertEqual(len(DISH_CATALOG), 54)
        self.assertEqual(len({d.id for d in DISH_CATALOG}), 54)
        self.assertEqual(len({d.recipe_key for d in DISH_CATALOG}), 54)
        all_ids = {f for f in FISH_BY_ID} | {h for h in HERB_BY_ID}
        for d in DISH_CATALOG:
            self.assertIn(d.rarity, RARITY_ORDER)
            self.assertTrue(2 <= len(d.ingredients) <= MAX_COOK_SLOTS, d.id)
            self.assertTrue(any(is_fish_species(s) for s, _ in d.ingredients), d.id)
            self.assertTrue(any(not is_fish_species(s) for s, _ in d.ingredients), d.id)
            for sid, q in d.ingredients:
                self.assertIn(sid, all_ids)
                self.assertGreaterEqual(q, 1)
            self.assertGreater(d.masterwork_hp, d.heal_hp)
            self.assertNotIn(d.id, all_ids)

    def test_porchetta_example_and_matching(self) -> None:
        from assets.professions.cooking import DISH_BY_ID, match_recipe

        p = DISH_BY_ID["dish_porchetta"]
        self.assertEqual((p.heal_hp, p.masterwork_hp), (50, 80))
        d, k = match_recipe({"moonlight_carp": 1, "desert_rosemary": 2})
        self.assertEqual((d.id, k), ("dish_porchetta", 1))
        self.assertEqual(match_recipe({"moonlight_carp": 2, "desert_rosemary": 4})[1], 2)
        self.assertIsNone(match_recipe({"moonlight_carp": 1, "desert_rosemary": 3}))
        self.assertIsNone(match_recipe({"moonlight_carp": 1}))
        self.assertIsNone(match_recipe({"moonlight_carp": 1, "wild_clover": 1}))

    def test_masterwork_chance_scales_with_skill(self) -> None:
        from assets.professions.cooking import DISH_BY_ID, cook_success_chance, masterwork_chance

        d = DISH_BY_ID["dish_sunfish_chowder"]
        self.assertEqual(masterwork_chance(d.min_level - 1, d), 0.0) if d.min_level > 1 else None
        vals = [masterwork_chance(lv, d) for lv in range(1, 15)]
        self.assertEqual(vals, sorted(vals))
        self.assertGreater(vals[-1], vals[0])
        high = DISH_BY_ID["dish_porchetta"]
        self.assertEqual(masterwork_chance(1, high), 0.0)
        self.assertLessEqual(cook_success_chance(1, high), cook_success_chance(20, high))

    def test_cook_outcomes_and_records(self) -> None:
        from assets.professions.cooking import cook

        prof = PlayerProfile()
        res = cook(prof, {"mesa_sunfish": 2, "wild_clover": 1}, rng=random.Random(3))
        self.assertEqual(res.dish.id, "dish_sunfish_chowder")
        self.assertEqual(res.succeeded + res.failed, res.portions)
        self.assertGreater(prof.get_profession("cooking").xp + prof.get_profession("cooking").level - 1, 0)

        class AlwaysLow(random.Random):
            def random(self) -> float:
                return 0.0

        prof2 = PlayerProfile()
        prof2.get_profession("cooking").level = 30
        win = cook(prof2, {"mesa_sunfish": 4, "wild_clover": 2}, rng=AlwaysLow())
        self.assertEqual((win.portions, win.masterwork, win.failed), (2, 2, 0))
        self.assertEqual(prof2.get_record("dish_sunfish_chowder").shiny_count, 2)

        class AlwaysHigh(random.Random):
            def random(self) -> float:
                return 0.999

        bad = cook(PlayerProfile(), {"mesa_sunfish": 1, "wild_clover": 1}, rng=AlwaysHigh())
        self.assertIsNone(bad.dish)
        self.assertEqual(bad.failed, 1)

    def test_items_stack_heal_and_persist(self) -> None:
        from assets.items import get_item, make_inventory_item
        from assets.items.cooking_items import add_ingredient_to_inventory
        from core.inventory import Inventory

        item = get_item("dish_porchetta")
        mw = get_item("dish_porchetta_mw")
        self.assertEqual((item.heal_hp, mw.heal_hp), (50, 80))
        self.assertTrue(item.stackable and item.category == "consumable")
        inv = Inventory()
        for _ in range(3):
            self.assertTrue(add_ingredient_to_inventory(inv, "moonlight_carp"))
        carp_stacks = [s for s in inv.active_bag.slots if s is not None and s.item_id == "ing_moonlight_carp"]
        self.assertEqual([c.quantity for c in carp_stacks], [3])
        inv.add_item(make_inventory_item("dish_porchetta", quantity=5))
        restored = Inventory.from_dict(inv.to_dict())
        self.assertEqual(sum(s.quantity for s in restored.active_bag.slots if s is not None and s.item_id == "dish_porchetta"), 5)
        ok, _msg, consumed = inv.consume_slot(next(i for i in range(inv.capacity) if (s := inv.get_slot(i)) is not None and s.item_id == "dish_porchetta"))
        self.assertTrue(ok)
        self.assertEqual(consumed.item_id, "dish_porchetta")

    def test_shiny_catches_become_shiny_ingredient_items(self) -> None:
        """Every fish and herb has a distinct Shiny inventory item that still cooks as its base species."""
        from assets.items import get_item
        from assets.items.cooking_items import add_ingredient_to_inventory
        from assets.professions.cooking import species_id_from_item_id
        from assets.professions.fishing import FISH_CATALOG
        from assets.professions.herbalism import HERB_CATALOG
        from core.inventory import Inventory
        from ui.ingredient_icons import split_ingredient_key

        for spec in (*FISH_CATALOG, *HERB_CATALOG):
            normal = get_item(f"ing_{spec.id}")
            shiny = get_item(f"ing_{spec.id}_shiny")
            self.assertIsNotNone(shiny, spec.id)
            self.assertEqual(shiny.name, f"Shiny {spec.name}")
            self.assertGreater(shiny.value_copper, normal.value_copper)
            self.assertEqual(species_id_from_item_id(shiny.id), spec.id)
            self.assertIsNotNone(split_ingredient_key(shiny.icon_key))
        inv = Inventory()
        self.assertTrue(add_ingredient_to_inventory(inv, "mesa_sunfish", 1, shiny=True))
        self.assertTrue(add_ingredient_to_inventory(inv, "mesa_sunfish", 1))
        ids = sorted(s.item_id for s in inv.active_bag.slots if s is not None)
        self.assertEqual(ids, ["ing_mesa_sunfish", "ing_mesa_sunfish_shiny"])

    def test_campfire_interaction_and_wiki_catalog(self) -> None:
        from core.interactions import resolve_contextual_interaction
        from world.overworld_data import WorldData

        world = WorldData(seed=7) if "seed" in WorldData.__init__.__code__.co_varnames else WorldData()
        fx, fy, fz = world.campfires[0]
        ix = resolve_contextual_interaction(
            zone="overworld", px=fx + 0.8, py=fy, pz=fz, facing_deg=0.0, world_data=world, include_professions=False
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "campfire")
        self.assertIsNone(world.find_nearby_campfire(fx + 40.0, fz + 40.0))


class TestCookingBuffsAndMercFeeding(unittest.TestCase):
    def test_all_dishes_build_well_fed_buff_and_scale_with_masterwork(self) -> None:
        from assets.items import get_item
        from assets.professions.cooking import DISH_CATALOG
        from core.player_effects import PlayerEffectManager

        mgr = PlayerEffectManager()
        for d in DISH_CATALOG:
            normal = get_item(d.id)
            mw = get_item(d.masterwork_item_id)
            self.assertIsNotNone(normal)
            self.assertIsNotNone(mw)
            fx_n = normal.build_effect()
            fx_mw = mw.build_effect()
            self.assertEqual(fx_n.stack_group, "well_fed")
            self.assertEqual(fx_mw.stack_group, "well_fed")
            self.assertGreater(fx_mw.duration_s, fx_n.duration_s)
            mgr.apply_potion(fx_n)
            mgr.apply_potion(fx_mw)
            self.assertIn("well_fed", mgr.active)
            self.assertEqual(mgr.active["well_fed"].duration_s, fx_mw.duration_s)

    def test_mercenary_feed_dish_heals_and_buffs(self) -> None:
        from assets.items import get_item
        from assets.monsters.mercenary import create_mercenary
        from assets.professions.cooking import DISH_CATALOG

        merc = create_mercenary("merc_barbarian", 0.0, 0.0, 0.0, seed=5)
        merc.hp = max(1, merc.max_hp - 15)
        dish = get_item(DISH_CATALOG[0].masterwork_item_id)
        gained, msg = merc.feed_dish(dish)
        self.assertGreater(gained, 0)
        self.assertIn("Well-Fed", msg)
        self.assertGreater(merc.bless_timer, 0.0)
        self.assertGreater(merc.bless_damage_bonus, 0)
        self.assertGreater(merc.regen_timer, 0.0)


class _SpecIconModel:
    name = "cube"
    vertices = ()


class _SpecIconEnt:
    """Minimal stand-in for an Ursina entity (position / rotation / scale / color / model / children)."""

    def __init__(self, pos=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), color=(1.0, 0.0, 0.0, 1.0), model=True, enabled=True):
        self.position, self.rotation, self.scale, self.color = pos, rot, scale, color
        self.model = _SpecIconModel() if model else None
        self.enabled = enabled
        self.children: list[_SpecIconEnt] = []


class SpecimenIconTests(unittest.TestCase):
    def test_collects_nested_boxes_and_skips_disabled_or_invisible(self) -> None:
        from ui.specimen_icons import collect_boxes

        holder = _SpecIconEnt(model=False)
        body = _SpecIconEnt(scale=(2, 1, 1))
        body.children.append(_SpecIconEnt(pos=(1, 0, 0), scale=(0.5, 0.5, 0.5)))
        holder.children += [body, _SpecIconEnt(enabled=False), _SpecIconEnt(color=(1, 1, 1, 0.0)), _SpecIconEnt(model=False)]
        boxes = collect_boxes(holder)
        self.assertEqual(len(boxes), 2)
        corners, rgba = boxes[0]
        self.assertEqual(corners.shape, (8, 3))
        self.assertEqual(rgba, (255, 0, 0, 255))
        self.assertAlmostEqual(float(boxes[1][0][:, 0].mean()), 2.0, places=5)

    def test_render_icon_fits_size_and_draws_shaded_faces(self) -> None:
        import numpy as np
        from ui.specimen_icons import ICON_H, ICON_W, collect_boxes, render_icon

        holder = _SpecIconEnt(model=False)
        holder.children.append(_SpecIconEnt(scale=(3, 1, 1), color=(0.2, 0.7, 0.3, 1.0)))
        img = render_icon(collect_boxes(holder))
        self.assertEqual(img.size, (ICON_W, ICON_H))
        px = np.array(img)
        self.assertGreater(int((px[..., 3] > 200).sum()), 200)
        self.assertEqual(int(px[0, 0, 3]), 0)
        self.assertGreater(len({tuple(p[:3]) for p in px.reshape(-1, 4) if p[3] > 250}), 3)

    def test_silhouette_is_one_flat_colour_and_empty_input_is_transparent(self) -> None:
        import numpy as np
        from ui.specimen_icons import SILHOUETTE_RGB, collect_boxes, render_icon

        holder = _SpecIconEnt(model=False)
        holder.children.append(_SpecIconEnt(scale=(2, 1, 1), rot=(0, 25, 0)))
        sil = render_icon(collect_boxes(holder), silhouette=True)
        px = np.array(sil).reshape(-1, 4)
        solid = px[px[:, 3] > 250][:, :3].astype(int)
        self.assertGreater(len(solid), 100)
        self.assertLessEqual(int(np.abs(solid - np.array(SILHOUETTE_RGB)).max()), 14)
        self.assertEqual(int(np.array(render_icon([]))[..., 3].max()), 0)


if __name__ == "__main__":
    unittest.main()
