"""Automated unit tests for mesa-adventure core modules."""
from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path

from world import atmosphere
from world.atmosphere import sample_sky_state
from assets.combat import CombatController
from assets.magic import MAGIC_CATALOG, MagicAttack, MagicBolt, MagicProjectile, SpellSlot, SporeBolt
from assets.monsters import (
    MONSTER_TYPES,
    Aquatic,
    Badger,
    Bear,
    Beast,
    Butterfly,
    Crab,
    Critter,
    DwarvenMiner,
    Frog,
    GlowMoth,
    Humanoid,
    Lizard,
    LootChest,
    Mage,
    Monster,
    Mushroom,
    Penguin,
    Skeleton,
    Snake,
    Squirrel,
    Stoat,
    Undead,
    Zombie,
    ZombieDwarf,
    spawn_monster,
)
from assets.weapons import (
    WEAPON_CATALOG,
    MagicWeapon,
    MeleeWeapon,
    Pickaxe,
    RangedWeapon,
    Shield,
    ShortSword,
    Trident,
    Weapon,
)
from assets.professions.fishing import FISH_CATALOG, FishingSession, find_cast_target, fishing_stats_for_level, roll_fish_catch
from assets.professions.mining import (
    DEPOSIT_TYPES,
    MINERAL_CATALOG,
    MiningSession,
    find_nearby_deposit,
    mining_stats_for_level,
    roll_mineral_yield,
    tick_deposits,
)
from assets.npcs.mmo_sim import MMOSimulator
from assets.professions.core import PlayerProfile
from core.save_data import load_profile, save_profile
from ui.map_ui import (
    compass_dir,
    cycle_overworld_map_mode,
    format_overworld_coords,
    format_tomb_coords,
    heading_arrow_rotation_z,
)
from core.player import indoor_isometric_pose
from world.tomb_dungeon import DIR_OFFSETS, DIR_OPPOSITE, OVERWORLD_EXIT_ID, TombDungeon, TombRoomWorldData
from world.overworld_data import (
    ALPINE_CENTER,
    BADLANDS_CENTER,
    BIOME_IDS,
    CALDERA_CENTER,
    CAVERNS_EXTERIOR_PORTAL,
    COAST_CENTER,
    DWARVEN_CENTER,
    FAST_TRAVEL_SPOTS,
    FEN_CENTER,
    HOLLOW_CENTER,
    MESA_CENTER,
    PRAIRIE_CENTER,
    TAIGA_CENTER,
    TOMB_EXTERIOR_CENTER,
    TOMB_EXTERIOR_PORTAL,
    VALLEY_CENTER,
    WORLD_BOUND,
    WorldData,
    biome_weight_map,
    biome_weights,
    dominant_biome,
)


class TestMesaUrsinaCore(unittest.TestCase):
    def setUp(self) -> None:
        self.world = WorldData()

    def test_biome_regions_and_blending(self) -> None:
        centers = {
            "mesa": MESA_CENTER,
            "valley": VALLEY_CENTER,
            "alpine": ALPINE_CENTER,
            "taiga": TAIGA_CENTER,
            "prairie": PRAIRIE_CENTER,
            "dwarven": DWARVEN_CENTER,
            "fen": FEN_CENTER,
            "badlands": BADLANDS_CENTER,
            "coast": COAST_CENTER,
            "hollow": HOLLOW_CENTER,
            "caldera": CALDERA_CENTER,
            "dark_forest": (-64.0, 194.0),
            "crownwatch": (128.0, 194.0),
        }
        self.assertEqual(set(centers.keys()), set(BIOME_IDS))
        for bid, (cx, cz) in centers.items():
            self.assertEqual(dominant_biome(cx, cz), bid)

        # Golden Prairie sits between Red-Rock Mesa and the three cooler biomes
        dist_mp = ((MESA_CENTER[0] - PRAIRIE_CENTER[0]) ** 2 + (MESA_CENTER[1] - PRAIRIE_CENTER[1]) ** 2) ** 0.5
        for cool_center in (VALLEY_CENTER, ALPINE_CENTER, TAIGA_CENTER):
            dist_mc = ((MESA_CENTER[0] - cool_center[0]) ** 2 + (MESA_CENTER[1] - cool_center[1]) ** 2) ** 0.5
            self.assertGreater(dist_mc, dist_mp * 1.6)

        # Midpoint borderland between Mesa & Golden Prairie blends smoothly
        mp_x = 0.5 * (MESA_CENTER[0] + PRAIRIE_CENTER[0])
        mp_z = 0.5 * (MESA_CENTER[1] + PRAIRIE_CENTER[1])
        mp_w = biome_weight_map(mp_x, mp_z)
        self.assertGreater(mp_w["mesa"], 0.20)
        self.assertGreater(mp_w["prairie"], 0.20)

        # Borderland between Mesa & Dwarven Mountains (SW) blends smoothly
        md_x = MESA_CENTER[0] + 0.40 * (DWARVEN_CENTER[0] - MESA_CENTER[0])
        md_z = MESA_CENTER[1] + 0.40 * (DWARVEN_CENTER[1] - MESA_CENTER[1])
        md_w = biome_weight_map(md_x, md_z)
        self.assertGreater(md_w["mesa"], 0.20)
        self.assertGreater(md_w["dwarven"], 0.20)

        # Midpoint borderland between Alpine Peaks & Boreal Taiga blends smoothly
        at_x = 0.5 * (ALPINE_CENTER[0] + TAIGA_CENTER[0])
        at_z = 0.5 * (ALPINE_CENTER[1] + TAIGA_CENTER[1])
        at_w = biome_weight_map(at_x, at_z)
        self.assertGreater(at_w["alpine"], 0.20)
        self.assertGreater(at_w["taiga"], 0.20)

        for x, z in list(centers.values()) + [(mp_x, mp_z), (md_x, md_z), (at_x, at_z)]:
            ws = biome_weights(x, z)
            self.assertEqual(len(ws), len(BIOME_IDS))
            self.assertAlmostEqual(float(sum(ws)), 1.0, places=5)

    def test_bridges_keep_player_above_water(self) -> None:
        self.assertGreaterEqual(len(self.world.bridges), 3)
        for br in self.world.bridges:
            gy, in_water = self.world.sample_ground(br.cx, br.cz)
            self.assertFalse(in_water)
            self.assertGreater(gy, -0.8)

    def test_sky_day_night_states(self) -> None:
        night = sample_sky_state(22.5)
        noon = sample_sky_state(12.0)
        sunset = sample_sky_state(17.5)
        self.assertEqual(sunset.phase_name, "SUNSET")
        self.assertEqual(noon.phase_name, "DAY")
        self.assertEqual(night.phase_name, "NIGHT")
        self.assertGreater(night.star_alpha, 0.8)
        self.assertEqual(noon.star_alpha, 0.0)

        # Biome atmospheric tinting shifts gradually from warm Mesa -> cool Alpine
        mesa_noon = sample_sky_state(12.0, 1.0, 0.0, 0.0)
        mid_noon = sample_sky_state(12.0, 0.5, 0.0, 0.5)
        alpine_noon = sample_sky_state(12.0, 0.0, 0.0, 1.0)
        self.assertGreater(mesa_noon.sun_rgb[0], alpine_noon.sun_rgb[0])   # Mesa sun is warmer red
        self.assertGreater(alpine_noon.sun_rgb[2], mesa_noon.sun_rgb[2])   # Alpine sun is cooler blue
        self.assertTrue(alpine_noon.sun_rgb[0] < mid_noon.sun_rgb[0] < mesa_noon.sun_rgb[0])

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

    def test_mmo_simulator_wandering_fishing_and_reactions(self) -> None:
        sim = MMOSimulator(self.world, seed=123)
        self.assertGreaterEqual(len(sim.players), 8)
        biomes = {p.profile.home_biome for p in sim.players}
        self.assertEqual(biomes, set(BIOME_IDS))

        # Step simulation over 15 seconds so roamers move & anglers catch fish
        init_pos = (sim.players[1].x, sim.players[1].z)
        for _ in range(300):
            sim.update(0.05, 2.3, -1.2, "SUNSET")
        moved = abs(sim.players[1].x - init_pos[0]) + abs(sim.players[1].z - init_pos[1])
        self.assertGreater(moved, 1.0)

        # Waving near Mesa logs our wave & triggers nearby replies in overhead speech bubbles
        sim.notify_local_player_wave(2.3, -1.2)
        self.assertTrue(any(m.sender == "You" for m in sim.chat_log))
        speaking = [p for p in sim.players if p.speech_text and p.speech_until > sim.elapsed]
        self.assertGreaterEqual(len(speaking), 1)

        # Catching a non-shiny personal-best logs our catch & triggers cheers from nearby wanderers
        sim.notify_local_player_catch(2.3, -1.2, FISH_CATALOG[3], 78.4, False, is_new_pb=True)
        self.assertTrue(any("Mirage Koi" in m.text for m in sim.chat_log))

    def test_camp_validation_and_persistence(self) -> None:
        # Rejects water (canyon riverbed at x=-1.2, z=0.0)
        ok_w, msg_w, _ = self.world.validate_camp_spot(-1.2, 0.0)
        self.assertFalse(ok_w)
        self.assertIn("water", msg_w.lower())

        # Rejects bridge deck
        br = self.world.bridges[0]
        ok_b, msg_b, _ = self.world.validate_camp_spot(br.cx, br.cz)
        self.assertFalse(ok_b)
        self.assertIn("bridge", msg_b.lower())

        # Rejects colliding with an existing world object (Mesa Outpost campfire at 6.4, 2.0)
        ok_o, msg_o, _ = self.world.validate_camp_spot(6.8, 2.2)
        self.assertFalse(ok_o)
        self.assertIn("object", msg_o.lower())

        # Rejects colliding with another player on clear dry land (x=12.0, z=-4.0)
        ok_p, msg_p, _ = self.world.validate_camp_spot(12.0, -4.0, player_positions=[(12.5, -4.0)])
        self.assertFalse(ok_p)
        self.assertIn("explorer", msg_p.lower())

        # Accepts open dry land when clear of objects & players
        ok_good, _, _ = self.world.validate_camp_spot(12.0, -4.0, player_positions=[(0.0, 0.0)])
        self.assertTrue(ok_good)

        # Persists player_camps cleanly in save.json
        prof = PlayerProfile()
        prof.player_camps.append({"x": 12.0, "z": -4.0, "yaw_deg": 45.0})
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "save.json"
            self.assertTrue(save_profile(prof, p))
            loaded = load_profile(p)
            self.assertEqual(len(loaded.player_camps), 1)
            self.assertAlmostEqual(loaded.player_camps[0]["x"], 12.0)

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

    def test_tomb_zone_portal_layout_and_ore(self) -> None:
        ex, ez, _ = TOMB_EXTERIOR_PORTAL
        self.assertTrue(self.world.is_near_tomb_entrance(ex, ez))
        self.assertFalse(self.world.is_near_tomb_entrance(0.0, 0.0))

        # Test 25-room roguelike dungeon graph invariants across multiple seeds
        for seed in (42, 101, 777):
            dungeon = TombDungeon.generate(num_rooms=25, seed=seed)
            self.assertEqual(len(dungeon.rooms), 25)

            # Room 0 is Entry Vestibule with South overworld exit
            r0 = dungeon.get_room(0)
            self.assertEqual(r0.archetype, "entry_vestibule")
            self.assertEqual(r0.doors.get("S"), OVERWORLD_EXIT_ID)
            self.assertGreaterEqual(len(r0.doors), 2)

            # Every room has unique 2D grid coords (gx, gz), 1-4 doors, and spatially adjacent bidirectional edges!
            seen_coords: set[tuple[int, int]] = set()
            self.assertEqual((r0.grid_x, r0.grid_z), (0, 0))
            for rm in dungeon.rooms:
                self.assertNotIn((rm.grid_x, rm.grid_z), seen_coords)
                self.assertNotEqual((rm.grid_x, rm.grid_z), (0, -1))  # reserved outside exit!
                seen_coords.add((rm.grid_x, rm.grid_z))
                self.assertTrue(1 <= len(rm.doors) <= 4)
                for d, tgt in rm.doors.items():
                    if tgt == OVERWORLD_EXIT_ID:
                        self.assertEqual(rm.room_id, 0)
                        continue
                    opp = DIR_OPPOSITE[d]
                    tgt_rm = dungeon.get_room(tgt)
                    self.assertEqual(tgt_rm.doors.get(opp), rm.room_id)
                    ox, oz = DIR_OFFSETS[d]
                    self.assertEqual((rm.grid_x + ox, rm.grid_z + oz), (tgt_rm.grid_x, tgt_rm.grid_z))

            # Fog of war: initially ONLY Room 0 is explored!
            self.assertEqual(len(dungeon.explored_rooms()), 1)
            self.assertEqual(dungeon.explored_rooms()[0].room_id, 0)

            # Coordinate formatters produce clear bug-reportable strings
            ow_s = format_overworld_coords(12.5, 0.8, -4.2, 90.0)
            self.assertIn("+12.5", ow_s)
            self.assertIn("E", ow_s)
            tb_s = format_tomb_coords(r0, 0.0, 0.0, -8.5, seed)
            self.assertIn("GRID (+0,+0)", tb_s)
            self.assertIn(f"SEED {seed}", tb_s)

            # BFS from Room 0 reaches all 25/25 rooms (100% connected!)
            seen = {0}
            stack = [0]
            while stack:
                cur = stack.pop()
                for tgt in dungeon.get_room(cur).doors.values():
                    if tgt >= 0 and tgt not in seen:
                        seen.add(tgt)
                        stack.append(tgt)
            self.assertEqual(len(seen), 25)

            # Deepest room is the Grand Sun Sanctum; Tomb contains zero ore deposits
            sanctums = [rm for rm in dungeon.rooms if rm.archetype == "sun_sanctum"]
            self.assertEqual(len(sanctums), 1)
            self.assertEqual(len(dungeon.all_deposits), 0)

            # Room physics/collision/door trigger adapter works cleanly
            rw = TombRoomWorldData(r0)
            sx, sz = r0.door_world_pos("S")
            self.assertEqual(rw.find_nearby_door(sx, sz), ("S", OVERWORLD_EXIT_ID))
            cx, _ = rw.resolve_collisions(99.0, 0.0)
            self.assertLess(cx, r0.half_x)
            self.assertIsNotNone(rw.camera_bounds)

    def test_crisp_hd_only_no_pixel_presets(self) -> None:
        self.assertFalse(hasattr(atmosphere, "PIXEL_MODES"))
        self.assertFalse(hasattr(atmosphere, "create_retro_pixel_shader"))

    def test_weapons_monsters_passive_aggressive_and_combat_kill(self) -> None:
        # Abstract Weapon & ShortSword damage range [1, 5] + arc contact check
        sword = ShortSword()
        self.assertIsInstance(sword, Weapon)
        rng = random.Random(99)
        rolls = {sword.roll_damage(rng) for _ in range(120)}
        self.assertEqual(rolls, {1, 2, 3, 4, 5})
        self.assertTrue(sword.can_hit(0.0, 0.0, 0.0, 0.0, 2.0))       # directly ahead (+Z)
        self.assertFalse(sword.can_hit(0.0, 0.0, 0.0, 0.0, -2.2))     # behind explorer
        self.assertFalse(sword.can_hit(0.0, 0.0, 0.0, 0.0, 8.0))      # out of reach

        # Passive monster (Bear) ignores player standing nearby until provoked
        passive_z = spawn_monster("bear", "test_passive", 12.0, -4.0, temperament="passive", seed=1)
        self.assertIsInstance(passive_z, Monster)
        self.assertEqual(passive_z.temperament, "passive")

        dmg_from_passive = passive_z.update_ai(0.05, 12.0, -5.0, self.world)
        self.assertFalse(passive_z.engaged)
        self.assertEqual(dmg_from_passive, 0)

        # Skeletons, Skeleton Mages, and Undead Clerics are ALWAYS aggressive even if spawned with temperament="passive"
        sk_always = spawn_monster("skeleton", "test_sk_always", 12.0, -4.0, temperament="passive", seed=1)
        mg_always = spawn_monster("mage", "test_mg_always", 12.0, -4.0, temperament="passive", seed=2)
        uc_always = spawn_monster("undead_cleric", "test_uc_always", 12.0, -4.0, temperament="passive", seed=3)
        self.assertIsInstance(sk_always, Skeleton)
        self.assertEqual(sk_always.max_hp, 5)
        self.assertEqual(sk_always.hp, 5)
        self.assertEqual(sk_always.temperament, "aggressive")
        self.assertEqual(mg_always.temperament, "aggressive")
        self.assertEqual(uc_always.temperament, "aggressive")
        sk_always.update_ai(0.05, 12.0, -8.0, self.world)
        mg_always.update_ai(0.05, 12.0, -8.0, self.world)
        uc_always.update_ai(0.05, 12.0, -8.0, self.world)
        self.assertTrue(sk_always.engaged)
        self.assertTrue(mg_always.engaged)
        self.assertTrue(uc_always.engaged)

        # CombatController swings Short Sword, provokes passive Zombie, and kills it when HP hits 0
        combat = CombatController(weapon=sword)
        killed = False
        for _ in range(15):
            combat.cooldown_timer = 0.0
            evs = combat.try_attack(
                passive_z.x,
                passive_z.y,
                passive_z.z - 1.4,
                0.0,
                [passive_z],
                rng=rng,
            )
            self.assertTrue(any(e.kind in ("hit", "kill") for e in evs))
            self.assertTrue(passive_z.engaged)
            if any(e.kind == "kill" for e in evs):
                killed = True
                break
        self.assertTrue(killed)
        self.assertFalse(passive_z.alive)
        self.assertEqual(passive_z.hp, 0)
        self.assertEqual(combat.total_defeated, 1)

        # Death topple timer cleanly marks defeated monster as removed
        for _ in range(30):
            passive_z.update_ai(0.05, 0.0, 0.0, self.world)
        self.assertTrue(passive_z.removed)

        # Overworld & Tomb rooms contain Skeleton spawns (while Room 0 stays safe); all Skeletons & Mages are aggressive
        self.assertGreaterEqual(len(self.world.monsters), 2)
        dungeon = TombDungeon.generate(num_rooms=25, seed=42)
        self.assertEqual(len(dungeon.get_room(0).monsters), 0)
        self.assertGreaterEqual(sum(len(r.monsters) for r in dungeon.rooms), 15)
        for r in dungeon.rooms:
            for m in r.monsters:
                if m.species_id in ("skeleton", "mage"):
                    self.assertEqual(m.temperament, "aggressive")

        # Final Sun Sanctum room has a breakable 1-HP Metal Loot Chest + Return Portal to Room 0!
        sanctum = next(r for r in dungeon.rooms if r.archetype == "sun_sanctum")
        self.assertIsNotNone(sanctum.return_portal_pos)
        sw = TombRoomWorldData(sanctum)
        self.assertTrue(sw.is_near_return_portal(*sanctum.return_portal_pos))
        self.assertFalse(sw.is_near_return_portal(99.0, 99.0))

        chests = [m for m in sanctum.monsters if isinstance(m, LootChest)]
        self.assertEqual(len(chests), 1)
        chest = chests[0]
        self.assertEqual(chest.max_hp, 1)
        self.assertEqual(chest.temperament, "passive")
        init_xy = (chest.x, chest.z)
        self.assertEqual(chest.update_ai(0.05, chest.x, chest.z - 1.0, sw), 0)
        self.assertEqual((chest.x, chest.z), init_xy)  # never moves!

        # One sword hit shatters the chest and drops a burst of random treasure items onto the floor
        combat.cooldown_timer = 0.0
        evs = combat.try_attack(chest.x, chest.y, chest.z - 1.4, 0.0, [chest], rng=rng)
        self.assertTrue(any(e.kind == "kill" for e in evs))
        self.assertFalse(chest.alive)
        self.assertGreaterEqual(len(chest.dropped_loot), 8)
        for _ in range(60):
            chest.update_ai(0.05, chest.x, chest.z - 1.4, sw)
        self.assertTrue(all(item.landed for item in chest.dropped_loot))
        self.assertFalse(chest.removed)  # remains visible with scattered loot on floor!

    def test_first_person_swing_scale_and_indoor_isometric_camera(self) -> None:
        # ShortSword exposes first_person_swing_scale > 1.0 for extended first-person readability
        sword = ShortSword()
        self.assertGreater(sword.first_person_swing_scale, 1.0)

        # Indoor isometric camera stays strictly inside tomb walls and below ceiling from every corner
        dungeon = TombDungeon.generate(num_rooms=25, seed=42)
        rw = TombRoomWorldData(dungeon.get_room(0))
        min_x, max_x, min_z, max_z, max_y = rw.camera_bounds

        for fx, fz in ((0.0, 0.0), (min_x + 0.5, min_z + 0.5), (max_x - 0.5, max_z - 0.5)):
            for yaw in (0.0, 45.0, 135.0, -90.0):
                (cx, cy, cz), look_p, _ = indoor_isometric_pose((fx, 0.0, fz), yaw, 34.0, 1.0, rw.camera_bounds)
                self.assertGreaterEqual(cx, min_x)
                self.assertLessEqual(cx, max_x)
                self.assertGreaterEqual(cz, min_z)
                self.assertLessEqual(cz, max_z)
                self.assertLessEqual(cy, max_y)
                self.assertGreater(look_p, 5.0)
                self.assertLess(look_p, 70.0)

    def test_zombie_and_mage_monsters_and_magic_bolts(self) -> None:
        # Both Zombie and Mage extend Monster and are registered in MONSTER_TYPES
        self.assertIn("zombie", MONSTER_TYPES)
        self.assertIn("mage", MONSTER_TYPES)

        skel = spawn_monster("skeleton", "cmp_skel", 0.0, 0.0, temperament="aggressive", seed=1)
        zomb = spawn_monster("zombie", "cmp_zomb", 0.0, 0.0, temperament="passive", seed=2)
        mage = spawn_monster("mage", "cmp_mage", 0.0, 6.0, temperament="aggressive", seed=3)

        self.assertIsInstance(zomb, Zombie)
        self.assertIsInstance(zomb, Monster)
        self.assertGreater(zomb.max_hp, skel.max_hp)
        self.assertLess(zomb.move_speed, skel.move_speed)
        self.assertLess(zomb.wander_speed, skel.wander_speed)
        self.assertEqual(zomb.hp, zomb.max_hp)

        self.assertIsInstance(mage, Mage)
        self.assertIsInstance(mage, Monster)
        self.assertGreater(mage.attack_range, skel.attack_range)

        # MagicAttack hierarchy is distinct from physical Weapon and registered in MAGIC_CATALOG
        self.assertEqual(ShortSword().damage_type, "physical")
        self.assertIn("magic_bolt", MAGIC_CATALOG)
        bolt_spell = MAGIC_CATALOG["magic_bolt"]
        self.assertIsInstance(bolt_spell, MagicAttack)
        self.assertIsInstance(bolt_spell, MagicBolt)
        self.assertEqual(bolt_spell.damage_type, "magic")
        self.assertGreater(bolt_spell.max_uses, 0)

        # SpellSlot enforces per-spell charge limits and optional recharge
        finite_slot = SpellSlot(bolt_spell, max_uses=2, recharge_seconds=None)
        self.assertEqual(finite_slot.uses_remaining, 2)
        p1 = finite_slot.try_cast("caster", "Caster", (0.0, 1.0, 0.0), (0.0, 1.0, 5.0))
        self.assertEqual(len(p1), 1)
        self.assertIsInstance(p1[0], MagicProjectile)
        self.assertEqual(p1[0].spell_id, "magic_bolt")
        self.assertEqual(p1[0].damage_type, "magic")
        self.assertEqual(finite_slot.uses_remaining, 1)
        # Cooldown blocks immediate recast
        self.assertEqual(finite_slot.try_cast("caster", "Caster", (0.0, 1.0, 0.0), (0.0, 1.0, 5.0)), [])
        finite_slot.tick(bolt_spell.cooldown + 0.1)
        p2 = finite_slot.try_cast("caster", "Caster", (0.0, 1.0, 0.0), (0.0, 1.0, 5.0))
        self.assertEqual(len(p2), 1)
        self.assertTrue(finite_slot.is_depleted)
        finite_slot.tick(30.0)
        self.assertTrue(finite_slot.is_depleted)  # non-recharging slot stays at 0
        self.assertEqual(finite_slot.try_cast("caster", "Caster", (0.0, 1.0, 0.0), (0.0, 1.0, 5.0)), [])

        # Recharging slot recovers 1 charge after recharge_seconds
        recharging_slot = SpellSlot(bolt_spell, max_uses=2, recharge_seconds=4.0)
        recharging_slot.try_cast("caster", "Caster", (0.0, 1.0, 0.0), (0.0, 1.0, 5.0))
        self.assertEqual(recharging_slot.uses_remaining, 1)
        recharging_slot.tick(4.05)
        self.assertEqual(recharging_slot.uses_remaining, 2)

        # Mage engages at range, spends a charge from its SpellSlot, and fires a MagicProjectile that damages player
        dungeon = TombDungeon.generate(num_rooms=25, seed=42)
        rw = TombRoomWorldData(dungeon.get_room(0))
        combat = CombatController(weapon=ShortSword(), max_hp=20)
        mage.x, mage.y, mage.z = 0.0, 0.0, 5.0
        mage.home_x, mage.home_z = 0.0, 5.0
        initial_uses = mage.spell_slot.uses_remaining

        # First tick fires a MagicProjectile toward the player at (0, 0, -2)
        combat.update(0.05, 0.0, 0.0, -2.0, [mage], rw)
        self.assertTrue(mage.engaged)
        self.assertEqual(mage.spell_slot.uses_remaining, initial_uses - 1)
        self.assertEqual(len(combat.projectiles), 1)
        self.assertIsInstance(combat.projectiles[0], MagicProjectile)

        # Step simulation until the projectile hits the player with magic damage_type
        hit_events = []
        for _ in range(40):
            evs = combat.update(0.04, 0.0, 0.0, -2.0, [mage], rw)
            hit_events.extend(e for e in evs if e.kind == "player_hurt")
            if hit_events:
                break
        self.assertTrue(hit_events)
        self.assertEqual(hit_events[0].damage_type, "magic")
        self.assertLess(combat.hp, combat.max_hp)

        # Overworld monsters all spawn on dry land; Tomb spawns all three undead species (skeleton, zombie, mage)
        ow_species = {m.species_id for m in self.world.monsters}
        self.assertNotIn("zombie", ow_species)
        self.assertNotIn("skeleton", ow_species)
        self.assertNotIn("mage", ow_species)
        for m in self.world.monsters:
            _, in_water = self.world.sample_ground(m.x, m.z)
            self.assertFalse(in_water, f"Overworld monster {m.id} spawned in water!")

        tomb_species = {m.species_id for rm in dungeon.rooms for m in rm.monsters}
        self.assertTrue({"skeleton", "zombie", "mage", "loot_chest"}.issubset(tomb_species))

    def test_badger_trident_shield_and_grassy_outdoor_spawns(self) -> None:
        # 1-level Weapon taxonomy: Weapon -> MeleeWeapon / RangedWeapon / MagicWeapon
        self.assertTrue(issubclass(MeleeWeapon, Weapon))
        self.assertTrue(issubclass(RangedWeapon, Weapon))
        self.assertTrue(issubclass(MagicWeapon, Weapon))
        self.assertIsInstance(ShortSword(), MeleeWeapon)
        self.assertIn("trident", WEAPON_CATALOG)
        self.assertIsInstance(WEAPON_CATALOG["trident"], Trident)
        self.assertIsInstance(WEAPON_CATALOG["trident"], MeleeWeapon)
        self.assertEqual(WEAPON_CATALOG["trident"].category, "melee")
        self.assertEqual(WEAPON_CATALOG["trident"].damage_type, "physical")

        # 1-level Monster taxonomy: Monster -> Undead / Beast / Humanoid / Aquatic
        self.assertTrue(issubclass(Undead, Monster))
        self.assertTrue(issubclass(Beast, Monster))
        self.assertTrue(issubclass(Humanoid, Monster))
        self.assertTrue(issubclass(Aquatic, Monster))
        self.assertTrue(issubclass(Skeleton, Undead))
        self.assertTrue(issubclass(Zombie, Undead))
        self.assertTrue(issubclass(Mage, Undead))
        self.assertTrue(issubclass(Badger, Beast))
        self.assertTrue(Aquatic.aquatic)

        self.assertIn("badger", MONSTER_TYPES)
        badger = spawn_monster("badger", "test_badger", 0.0, 0.0, temperament="passive", facing_deg=0.0, seed=7)
        self.assertIsInstance(badger, Badger)
        self.assertIsInstance(badger, Beast)
        self.assertIsInstance(badger, Monster)
        self.assertEqual(badger.family, "beast")
        self.assertIsInstance(badger.weapon, Trident)
        self.assertIsInstance(badger.shield, Shield)
        self.assertFalse(badger.can_cast_magic)
        self.assertFalse(badger.indoor_allowed)
        self.assertEqual(badger.native_biomes, ("valley",))
        self.assertEqual(badger.pop_projectiles(), [])

        # Shield softens frontal hits (3 -> 2) while rear hits take full damage (3 -> 3)
        frontal_dmg, _ = badger.take_damage(3, 0.0, 2.0)  # attacker directly in front (+Z)
        self.assertEqual(frontal_dmg, 2)
        rear_dmg, _ = badger.take_damage(3, 0.0, -2.0)    # attacker behind (-Z)
        self.assertEqual(rear_dmg, 3)

        # Outdoors-only: Badgers spawn on dry land in grassy Emerald Valley, and NEVER inside the Tomb
        badgers_ow = [m for m in self.world.monsters if m.species_id == "badger"]
        self.assertGreaterEqual(len(badgers_ow), 1)
        for b in badgers_ow:
            _, in_water = self.world.sample_ground(b.x, b.z)
            self.assertFalse(in_water, f"Badger {b.id} spawned in water!")
            self.assertEqual(dominant_biome(b.x, b.z), "valley")

        for seed in (17, 42, 108):
            dungeon = TombDungeon.generate(num_rooms=25, seed=seed)
            tomb_species = {m.species_id for rm in dungeon.rooms for m in rm.monsters}
            self.assertNotIn("badger", tomb_species)

    def test_minimap_compass_heading_and_arrow_rotation(self) -> None:
        self.assertEqual(compass_dir(0.0), "N")
        self.assertEqual(compass_dir(90.0), "E")
        self.assertEqual(compass_dir(180.0), "S")
        self.assertEqual(compass_dir(-90.0), "W")
        self.assertEqual(compass_dir(45.0), "NE")
        self.assertEqual(compass_dir(-45.0), "NW")

        self.assertAlmostEqual(heading_arrow_rotation_z(0.0), 0.0)
        self.assertAlmostEqual(heading_arrow_rotation_z(90.0), 90.0)
        self.assertAlmostEqual(heading_arrow_rotation_z(-90.0), 270.0)
        self.assertAlmostEqual(heading_arrow_rotation_z(405.0), 45.0)

        # Overworld [M] map cycle: off -> full -> minimap -> off
        self.assertEqual(cycle_overworld_map_mode("off"), "full")
        self.assertEqual(cycle_overworld_map_mode("full"), "minimap")
        self.assertEqual(cycle_overworld_map_mode("minimap"), "off")

        # Tomb Compass is always active as a persistent HUD feature (never dropped from chests)
        d1 = TombDungeon.generate(num_rooms=25, seed=42)
        self.assertTrue(d1.has_compass)
        self.assertIsNone(d1.compass_room_id)
        compass_chests = [
            m for rm in d1.rooms for m in rm.monsters
            if isinstance(m, LootChest) and m.special_item == "tomb_compass"
        ]
        self.assertEqual(len(compass_chests), 0)

        # Regenerating the Tomb keeps the persistent dungeon compass active without spawning chests
        d2 = TombDungeon.generate(num_rooms=25, seed=99)
        self.assertTrue(d2.has_compass)
        self.assertIsNone(d2.compass_room_id)

    def test_taiga_biome_and_passive_bears(self) -> None:
        self.assertIn("taiga", FAST_TRAVEL_SPOTS)
        self.assertIn("bear", MONSTER_TYPES)
        self.assertTrue(issubclass(Bear, Beast))
        self.assertFalse(Bear.indoor_allowed)
        self.assertEqual(Bear.native_biomes, ("taiga",))

        # Exactly two passive Bears spawn outdoors in the Boreal Taiga on dry land
        bears = [m for m in self.world.monsters if m.species_id == "bear"]
        self.assertEqual(len(bears), 2)
        for b in bears:
            self.assertIsInstance(b, Bear)
            self.assertIsInstance(b, Beast)
            self.assertEqual(b.temperament, "passive")
            self.assertEqual(dominant_biome(b.x, b.z), "taiga")
            _, in_water = self.world.sample_ground(b.x, b.z)
            self.assertFalse(in_water, f"Bear {b.id} spawned in water!")

        # Bears never spawn inside the Tomb
        dungeon = TombDungeon.generate(num_rooms=25, seed=42)
        tomb_species = {m.species_id for rm in dungeon.rooms for m in rm.monsters}
        self.assertNotIn("bear", tomb_species)

    def test_camp_unattended_decay_after_six_game_hours(self) -> None:
        prof = PlayerProfile()
        prof.player_camps.append({"x": 10.0, "z": 10.0, "yaw_deg": 0.0, "unattended_hours": 0.0})

        # While player stays near the camp (<= 18 units), unattended_hours stays 0 and camp never expires
        self.assertEqual(prof.tick_camps(4.0, 12.0, 12.0, in_overworld=True), [])
        self.assertEqual(prof.player_camps[0]["unattended_hours"], 0.0)

        # Walking far away for 5.5 in-game hours accumulates unattended time without expiring yet
        self.assertEqual(prof.tick_camps(5.5, 90.0, 90.0, in_overworld=True), [])
        self.assertEqual(len(prof.player_camps), 1)
        self.assertAlmostEqual(prof.player_camps[0]["unattended_hours"], 5.5, places=3)

        # Returning near the camp resets unattended_hours back to 0!
        self.assertEqual(prof.tick_camps(0.5, 10.0, 15.0, in_overworld=True), [])
        self.assertEqual(prof.player_camps[0]["unattended_hours"], 0.0)

        # Leaving it unattended for >= 6.0 in-game hours (e.g., far away or inside the Tomb) phases it out!
        self.assertEqual(prof.tick_camps(3.0, 10.0, 10.0, in_overworld=False), [])
        expired = prof.tick_camps(3.1, 10.0, 10.0, in_overworld=False)
        self.assertEqual(len(expired), 1)
        self.assertEqual(len(prof.player_camps), 0)

    def test_dwarven_mountains_miners_pickaxe_and_ore_cleanup(self) -> None:
        # Pickaxe weapon is registered under MeleeWeapon
        self.assertIn("pickaxe", WEAPON_CATALOG)
        self.assertIsInstance(WEAPON_CATALOG["pickaxe"], Pickaxe)
        self.assertIsInstance(WEAPON_CATALOG["pickaxe"], MeleeWeapon)

        # DwarvenMiner is a Humanoid registered in MONSTER_TYPES
        self.assertIn("dwarven_miner", MONSTER_TYPES)
        self.assertTrue(issubclass(DwarvenMiner, Humanoid))
        self.assertIn("dwarven", FAST_TRAVEL_SPOTS)

        # Dwarven Mountains extends SW of Mesa while leaving outer SW/W/S space inside WORLD_BOUND
        self.assertLess(DWARVEN_CENTER[0], MESA_CENTER[0] - 40.0)
        self.assertLess(DWARVEN_CENTER[1], MESA_CENTER[1] - 40.0)
        self.assertGreater(DWARVEN_CENTER[0], -WORLD_BOUND + 60.0)
        self.assertGreater(DWARVEN_CENTER[1], -WORLD_BOUND + 60.0)

        # Exactly three passive Dwarven Miners spawn in the Dwarven Mountains holding a Pickaxe
        miners = [m for m in self.world.monsters if m.species_id == "dwarven_miner"]
        self.assertEqual(len(miners), 3)
        for miner in miners:
            self.assertIsInstance(miner, DwarvenMiner)
            self.assertIsInstance(miner, Humanoid)
            self.assertEqual(miner.temperament, "passive")
            self.assertIsInstance(miner.weapon, Pickaxe)
            self.assertEqual(dominant_biome(miner.x, miner.z), "dwarven")
            _, in_water = self.world.sample_ground(miner.x, miner.z)
            self.assertFalse(in_water, f"DwarvenMiner {miner.id} spawned in water!")

        # Zero ore deposits in Emerald Valley, Golden Prairie, or Sunken Sun Tomb
        for dep in self.world.ore_deposits:
            self.assertNotIn(dep.biome, ("valley", "prairie", "tomb"))
            self.assertNotIn(dominant_biome(dep.x, dep.z), ("valley", "prairie"))

        # Rich ore deposits exist in Dwarven Mountains
        dwarven_ores = [d for d in self.world.ore_deposits if d.biome == "dwarven"]
        self.assertGreaterEqual(len(dwarven_ores), 8)

    def test_echoing_caverns_and_zombie_dwarf(self) -> None:
        # ZombieDwarf is a Humanoid, always aggressive, wielding a Pickaxe
        self.assertIn("zombie_dwarf", MONSTER_TYPES)
        self.assertTrue(issubclass(ZombieDwarf, Humanoid))
        zd = spawn_monster("zombie_dwarf", "zd_test", 0.0, 0.0, temperament="passive", seed=7)
        self.assertIsInstance(zd, ZombieDwarf)
        self.assertIsInstance(zd, Humanoid)
        self.assertEqual(zd.temperament, "aggressive")  # forced always-aggressive
        self.assertIsInstance(zd.weapon, Pickaxe)

        # Ironpeak Minehead exterior portal triggers cleanly in Dwarven Mountains
        cx, cz, _ = CAVERNS_EXTERIOR_PORTAL
        self.assertTrue(self.world.is_near_caverns_entrance(cx, cz))
        self.assertFalse(self.world.is_near_caverns_entrance(0.0, 0.0))

        # Echoing Caverns is a 25-room dungeon with distinct tileset palettes, Compass Chest, zero ore, and Zombie Dwarves
        caverns = TombDungeon.generate(num_rooms=25, seed=77, theme="echoing_caverns")
        sun_tomb = TombDungeon.generate(num_rooms=25, seed=77, theme="sun_tomb")
        self.assertEqual(len(caverns.rooms), 25)
        self.assertEqual(caverns.theme, "echoing_caverns")
        self.assertEqual(caverns.display_name, "Echoing Caverns")
        self.assertEqual(len(caverns.all_deposits), 0)
        self.assertIsNone(caverns.compass_room_id)
        self.assertTrue(caverns.has_compass)
        # Distinct cavern palette from the warm sandstone Sunken Sun Tomb
        self.assertNotEqual(caverns.get_room(0).palette, sun_tomb.get_room(0).palette)

        cavern_zds = [m for rm in caverns.rooms for m in rm.monsters if m.species_id == "zombie_dwarf"]
        self.assertGreaterEqual(len(cavern_zds), 10)
        for m in cavern_zds:
            self.assertIsInstance(m, ZombieDwarf)
            self.assertEqual(m.temperament, "aggressive")

    def test_passive_critters_penguins_and_butterflies(self) -> None:
        # Critter subclasses Monster, is outdoors-only, and never engages the player
        self.assertTrue(issubclass(Critter, Monster))
        self.assertTrue(issubclass(Penguin, Critter))
        self.assertTrue(issubclass(Butterfly, Critter))
        self.assertIn("penguin", MONSTER_TYPES)
        self.assertIn("butterfly", MONSTER_TYPES)

        # Even if instantiated with "aggressive" or poked, critters remain passive & unengaged
        p_test = spawn_monster("penguin", "p_test", 0.0, 0.0, temperament="aggressive", seed=1)
        self.assertEqual(p_test.temperament, "passive")
        self.assertTrue(p_test.never_engages)
        self.assertEqual(p_test.attack_damage, 0)
        p_test.take_damage(1, 1.0, 0.0)
        self.assertFalse(p_test.engaged)
        dmg = p_test.update_ai(0.05, 0.5, 0.0, self.world, player_alive=True)
        self.assertEqual(dmg, 0)
        self.assertFalse(p_test.engaged)

        # All Penguins spawn strictly in Alpine Peaks on dry land
        penguins = [m for m in self.world.monsters if m.species_id == "penguin"]
        self.assertGreaterEqual(len(penguins), 4)
        for p in penguins:
            self.assertIsInstance(p, Penguin)
            self.assertEqual(dominant_biome(p.x, p.z), "alpine")
            _, in_water = self.world.sample_ground(p.x, p.z)
            self.assertFalse(in_water, f"Penguin {p.id} spawned in water!")

        # All Butterflies spawn strictly in Golden Prairie with multiple distinct wing colors
        butterflies = [m for m in self.world.monsters if m.species_id == "butterfly"]
        self.assertGreaterEqual(len(butterflies), 9)
        wing_colors = set()
        for b in butterflies:
            self.assertIsInstance(b, Butterfly)
            self.assertEqual(dominant_biome(b.x, b.z), "prairie")
            wing_colors.add(b.wing_colors)
            _, in_water = self.world.sample_ground(b.x, b.z)
            self.assertFalse(in_water, f"Butterfly {b.id} spawned in water!")
        self.assertGreaterEqual(len(wing_colors), 4)

        # All Squirrels spawn strictly in Emerald Valley on dry land
        self.assertTrue(issubclass(Squirrel, Critter))
        self.assertIn("squirrel", MONSTER_TYPES)
        squirrels = [m for m in self.world.monsters if m.species_id == "squirrel"]
        self.assertGreaterEqual(len(squirrels), 4)
        for sq in squirrels:
            self.assertIsInstance(sq, Squirrel)
            self.assertEqual(sq.temperament, "passive")
            self.assertTrue(sq.never_engages)
            self.assertEqual(dominant_biome(sq.x, sq.z), "valley")
            _, in_water = self.world.sample_ground(sq.x, sq.z)
            self.assertFalse(in_water, f"Squirrel {sq.id} spawned in water!")

        # All White Stoats spawn strictly in Boreal Taiga on dry land
        self.assertTrue(issubclass(Stoat, Critter))
        self.assertIn("stoat", MONSTER_TYPES)
        stoats = [m for m in self.world.monsters if m.species_id == "stoat"]
        self.assertGreaterEqual(len(stoats), 4)
        for st in stoats:
            self.assertIsInstance(st, Stoat)
            self.assertEqual(st.temperament, "passive")
            self.assertTrue(st.never_engages)
            self.assertEqual(dominant_biome(st.x, st.z), "taiga")
            _, in_water = self.world.sample_ground(st.x, st.z)
            self.assertFalse(in_water, f"Stoat {st.id} spawned in water!")

    def test_combat_log_no_global_shiny_mmo_spread_and_mesa_skeletons(self) -> None:
        mmo = MMOSimulator(self.world, seed=17)

        # 1. Combat Log filtering ('all' vs 'combat')
        mmo.push_combat("Hit Skeleton for 4 dmg (1/5 HP)")
        mmo.push_combat("Defeated Skeleton!")
        all_msgs = mmo.recent_messages("all", limit=6)
        combat_msgs = mmo.recent_messages("combat", limit=6)
        self.assertGreaterEqual(len(all_msgs), 3)
        self.assertEqual(len(combat_msgs), 2)
        self.assertTrue(all(m.channel == "combat" for m in combat_msgs))

        # 2. No global shiny announcements on catch or mine
        before_len = len(mmo.chat_log)
        mmo.notify_local_player_catch(0.0, 0.0, FISH_CATALOG[0], 42.0, is_shiny=True)
        mmo.notify_local_player_mine(0.0, 0.0, "Gold", 12.5, is_shiny=True, rarity="rare")
        new_sys = [m for m in mmo.chat_log[before_len:] if m.is_system]
        self.assertEqual(new_sys, [])

        # 3. 14 simulated players (including 3 new female explorers in coast/fen/hollow) spread across 9 overworld biomes
        self.assertEqual(len(mmo.players), 24)
        self.assertEqual(len({p.profile.handle for p in mmo.players}), 24)
        player_biomes = {sp.profile.home_biome for sp in mmo.players}
        self.assertEqual(player_biomes, set(BIOME_IDS))

        # 4. In Red-Rock Mesa, no outdoor skeletons or skeleton mages spawn (undead remain inside the Tomb)
        mesa_undead = [
            m for m in self.world.monsters
            if m.species_id in ("skeleton", "mage") and dominant_biome(m.x, m.z) == "mesa"
        ]
        self.assertEqual(mesa_undead, [])

    def test_five_new_expansion_biomes_and_critters(self) -> None:
        for bid in ("fen", "badlands", "coast", "hollow", "caldera"):
            self.assertIn(bid, FAST_TRAVEL_SPOTS)
            self.assertIn(bid, BIOME_IDS)

        for sp_id, cls, expected_biome in (
            ("frog", Frog, "fen"),
            ("snake", Snake, "fen"),
            ("lizard", Lizard, "badlands"),
            ("crab", Crab, "coast"),
            ("glow_moth", GlowMoth, "hollow"),
        ):
            self.assertTrue(issubclass(cls, Critter))
            self.assertIn(sp_id, MONSTER_TYPES)
            found = [m for m in self.world.monsters if m.species_id == sp_id]
            self.assertGreaterEqual(len(found), 4)
            for m in found:
                self.assertIsInstance(m, cls)
                self.assertTrue(m.never_engages)
                self.assertEqual(dominant_biome(m.x, m.z), expected_biome)
                _, in_water = self.world.sample_ground(m.x, m.z)
                self.assertFalse(in_water, f"{sp_id} {m.id} spawned in water!")

        caldera_ores = [d for d in self.world.ore_deposits if d.biome == "caldera"]
        self.assertGreaterEqual(len(caldera_ores), 4)

        # Mushroom Hollow passive Mushroom monsters cast yellow SporeBolt magic attacks when provoked
        self.assertIn("mushroom", MONSTER_TYPES)
        self.assertIn("spore_bolt", MAGIC_CATALOG)
        self.assertTrue(issubclass(SporeBolt, MagicBolt))
        mushrooms = [m for m in self.world.monsters if m.species_id == "mushroom"]
        self.assertGreaterEqual(len(mushrooms), 4)
        for shroom in mushrooms:
            self.assertIsInstance(shroom, Mushroom)
            self.assertEqual(shroom.temperament, "passive")
            self.assertTrue(shroom.can_cast_magic)
            self.assertIsInstance(shroom.spell_slot.attack, SporeBolt)
            self.assertEqual(dominant_biome(shroom.x, shroom.z), "hollow")
            _, in_water = self.world.sample_ground(shroom.x, shroom.z)
            self.assertFalse(in_water, f"Mushroom {shroom.id} spawned in water!")

        # Provoking a Mushroom makes it fire a SporeBolt projectile
        sh = mushrooms[0]
        sh.take_damage(1, sh.x + 5.0, sh.z)
        self.assertTrue(sh.engaged)
        sh.update_ai(0.05, sh.x + 5.0, sh.z, self.world, player_alive=True)
        projs = sh.pop_projectiles()
        self.assertEqual(len(projs), 1)
        self.assertEqual(projs[0].spell_id, "spore_bolt")

    def test_paint_color_enum_and_wiki_palettes(self) -> None:
        import json
        from pathlib import Path
        from assets.colors import PaintColor, nearest_paint, paint_swatch_dict

        # All PaintColor entries have unique display names and valid 0..255 RGB triples
        names = [p.display_name for p in PaintColor]
        self.assertEqual(len(names), len(set(names)))
        for paint in PaintColor:
            r, g, b = paint.rgb
            self.assertTrue(0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255)
            self.assertEqual(nearest_paint(paint.rgb), paint)

        # Spot-check iconic model-paint colors (0..255 and 0..1 inputs)
        self.assertEqual(nearest_paint((206, 44, 42)), PaintColor.CRIMSON_RED)
        self.assertEqual(nearest_paint((54, 146, 80)), PaintColor.VIRIDIAN_GREEN)
        self.assertEqual(nearest_paint((206 / 255.0, 44 / 255.0, 42 / 255.0)), PaintColor.CRIMSON_RED)

        sw = paint_swatch_dict((54, 146, 80))
        self.assertEqual(sw["name"], "Viridian Green")
        self.assertEqual(sw["enum"], "VIRIDIAN_GREEN")
        self.assertEqual(sw["rgb"], [54, 146, 80])

        # Verify wiki/data.json exports named paint palettes for every monster and biome
        wiki_data = json.loads((Path(__file__).resolve().parent.parent / "wiki" / "data.json").read_text(encoding="utf-8"))
        valid_enums = {p.name for p in PaintColor}
        for m in wiki_data["monsters"]:
            self.assertGreater(len(m.get("palette", [])), 0, f"Monster {m['id']} missing palette")
            for entry in m["palette"]:
                self.assertIn(entry["enum"], valid_enums)
                self.assertTrue(entry["name"])
                self.assertEqual(len(entry["rgb"]), 3)
        for b in wiki_data["biomes"]:
            self.assertGreater(len(b.get("palette", [])), 0, f"Biome {b['id']} missing palette")
            for entry in b["palette"]:
                self.assertIn(entry["enum"], valid_enums)
                self.assertTrue(entry["name"])
                self.assertEqual(len(entry["rgb"]), 3)

    def test_the_ossuary_and_random_compass_in_all_dungeons(self) -> None:
        import math
        from world.overworld_data import OSSUARY_EXTERIOR_CENTER, OSSUARY_EXTERIOR_PORTAL, OSSUARY_RETURN_SPAWN, BIOME_DISPLAY_NAMES

        # Overworld portal, Ogre guards & landmark inside Petrified Badlands on dry land
        self.assertIn("the_ossuary", BIOME_DISPLAY_NAMES)
        ox, oz, _ = OSSUARY_EXTERIOR_PORTAL
        self.assertEqual(dominant_biome(ox, oz), "badlands")
        self.assertTrue(self.world.is_near_ossuary_entrance(ox, oz))
        _, in_water = self.world.sample_ground(OSSUARY_RETURN_SPAWN[0], OSSUARY_RETURN_SPAWN[1])
        self.assertFalse(in_water, "The Ossuary return spawn must be on dry land!")
        self.assertTrue(any(lm.id == "badlands_ossuary" and lm.biome == "badlands" for lm in self.world.landmarks))

        guards = [m for m in self.world.monsters if m.id in ("badlands_ossuary_guard_l", "badlands_ossuary_guard_r")]
        self.assertEqual(len(guards), 2)
        for g in guards:
            self.assertEqual(g.species_id, "ogre")
            self.assertEqual(g.temperament, "aggressive")
            _, g_water = self.world.sample_ground(g.x, g.z)
            self.assertFalse(g_water, f"Ossuary guard {g.id} spawned in water!")
            self.assertLessEqual(math.hypot(g.x - OSSUARY_EXTERIOR_CENTER[0], g.z - OSSUARY_EXTERIOR_CENTER[1]), 8.0)

        # Every dungeon (Sunken Sun Tomb, Echoing Caverns, The Ossuary) is 25 rooms
        for theme, expected_name in (
            ("sun_tomb", "Sunken Sun Tomb"),
            ("echoing_caverns", "Echoing Caverns"),
            ("the_ossuary", "The Ossuary"),
        ):
            for seed in (11, 42, 108, 777):
                d = TombDungeon.generate(num_rooms=25, seed=seed, theme=theme)
                self.assertEqual(len(d.rooms), 25)
                self.assertEqual(d.display_name, expected_name)
                self.assertTrue(d.has_compass)
                self.assertIsNone(d.compass_room_id)

                compass_chests = [
                    m for rm in d.rooms for m in rm.monsters
                    if isinstance(m, LootChest) and m.special_item == "tomb_compass"
                ]
                self.assertEqual(len(compass_chests), 0, f"{theme} seed={seed} should not spawn a Compass Chest")

        # The Ossuary room titles and cohesive Petrified Badlands monster roster
        ossuary = TombDungeon.generate(num_rooms=25, seed=42, theme="the_ossuary")
        self.assertEqual(ossuary.get_room(0).name, "Rib-Arch Vestibule")
        sanctum = next(r for r in ossuary.rooms if r.archetype == "sun_sanctum")
        self.assertEqual(sanctum.name, "Sanctum of the Petrified Titan")
        species_inside = {m.species_id for rm in ossuary.rooms for m in rm.monsters}
        for req_sp in ("petrified_golem", "dread_skull", "ogre", "ogre_mage", "loot_chest"):
            self.assertIn(req_sp, species_inside, f"The Ossuary missing {req_sp}!")

    def test_chat_dialogue_filter_excludes_combat_and_system_status(self) -> None:
        mmo = MMOSimulator(self.world, seed=19)
        # Initial welcome system message should not mention [Y] wave
        self.assertTrue(mmo.chat_log)
        self.assertNotIn("[Y]", mmo.chat_log[0].text)

        mmo.push_combat("You struck Skeleton for 4 DMG.")
        mmo.push_dialogue("cactus_jack", "Mesa", "nice breeze today!")
        mmo.push_dialogue("Mushroom", "Hollow", "*soft spore chime*")
        mmo.notify_local_player_camp(0.0, 0.0)  # system status message

        dlg = mmo.recent_messages(tab="dialogue", limit=10)
        dlg_texts = [m.text for m in dlg]
        self.assertIn("nice breeze today!", dlg_texts)
        self.assertIn("*soft spore chime*", dlg_texts)
        for m in dlg:
            self.assertFalse(m.is_system, f"System message leaked into Dialogue tab: {m}")
            self.assertNotEqual(m.channel, "combat", f"Combat message leaked into Dialogue tab: {m}")

        cbt = mmo.recent_messages(tab="combat", limit=10)
        self.assertEqual(len(cbt), 1)
        self.assertEqual(cbt[0].channel, "combat")

    def test_lantern_fen_red_salamander_and_firefly(self) -> None:
        from assets.monsters import Beast, Critter, Firefly, RedSalamander

        self.assertIn("red_salamander", MONSTER_TYPES)
        self.assertIn("firefly", MONSTER_TYPES)
        self.assertTrue(issubclass(RedSalamander, Beast))
        self.assertTrue(issubclass(Firefly, Critter))

        sals = [m for m in self.world.monsters if m.species_id == "red_salamander"]
        self.assertGreaterEqual(len(sals), 3)
        for s in sals:
            self.assertIsInstance(s, RedSalamander)
            self.assertEqual(s.temperament, "aggressive")
            self.assertEqual(dominant_biome(s.x, s.z), "fen")
            _, in_water = self.world.sample_ground(s.x, s.z)
            self.assertFalse(in_water, f"RedSalamander {s.id} spawned in water!")
        # Solitary: pairwise spacing between salamanders should be >= 10u
        for i in range(len(sals)):
            for j in range(i + 1, len(sals)):
                d = ((sals[i].x - sals[j].x) ** 2 + (sals[i].z - sals[j].z) ** 2) ** 0.5
                self.assertGreaterEqual(d, 10.0)

        flies = [m for m in self.world.monsters if m.species_id == "firefly"]
        self.assertGreaterEqual(len(flies), 6)
        for f in flies:
            self.assertIsInstance(f, Firefly)
            self.assertTrue(f.never_engages)
            self.assertEqual(dominant_biome(f.x, f.z), "fen")
            _, in_water = self.world.sample_ground(f.x, f.z)
            self.assertFalse(in_water, f"Firefly {f.id} spawned in water!")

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
        from assets.professions.herbalism import HERB_CATALOG
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        profs = wiki_data.get("professions", [])
        self.assertEqual(len(profs), len(FISH_CATALOG) + len(MINERAL_CATALOG) + len(HERB_CATALOG))
        self.assertEqual(len({p["id"] for p in profs}), len(profs))
        valid_enums = {p.name for p in PaintColor}
        for p in profs:
            self.assertIn(p["profession"], ("fishing", "mining", "herbalism"))
            self.assertTrue(p["has_shiny"])
            self.assertIsNotNone(p["model"])
            self.assertIsNotNone(p["shiny_model"])
            self.assertGreater(len(p["palette"]), 0)
            self.assertGreater(len(p["shiny_palette"]), 0)
            for sw in p["palette"] + p["shiny_palette"]:
                self.assertIn(sw["enum"], valid_enums)

        # GitHub Pages workflow automatically triggers on profession & paint color changes
        wf = (root / ".github" / "workflows" / "deploy-wiki.yml").read_text(encoding="utf-8")
        self.assertIn("assets/professions/**", wf)
        self.assertIn("assets/colors.py", wf)

    def test_inventory_grid_move_swap_and_save_roundtrip(self) -> None:
        from core.inventory import DEFAULT_BAG_SLOTS, Inventory, InventoryItem, default_starter_inventory

        inv = default_starter_inventory()
        self.assertEqual(inv.capacity, DEFAULT_BAG_SLOTS)
        self.assertEqual(inv.capacity, 25)
        self.assertEqual(inv.used_slots, 3)
        self.assertEqual(inv.get_slot(0).item_id, "short_sword")
        self.assertEqual(inv.get_slot(1).item_id, "pickaxe")
        self.assertEqual(inv.get_slot(2).item_id, "fishing_rod")
        self.assertIsNone(inv.get_slot(3))

        # Move Short Sword from slot 0 -> slot 12 (center of 5x5 grid)
        self.assertTrue(inv.move_or_swap(0, 12))
        self.assertIsNone(inv.get_slot(0))
        self.assertEqual(inv.get_slot(12).item_id, "short_sword")

        # Swap Pickaxe (slot 1) with Short Sword (slot 12)
        self.assertTrue(inv.move_or_swap(1, 12))
        self.assertEqual(inv.get_slot(1).item_id, "short_sword")
        self.assertEqual(inv.get_slot(12).item_id, "pickaxe")

        # Add a new stackable item and verify stacking + PlayerProfile save roundtrip
        potion = InventoryItem("berry_tea", "Berry Tea", category="consumable", stackable=True, quantity=2)
        slot_idx = inv.add_item(potion)
        self.assertEqual(slot_idx, 0)
        inv.add_item(InventoryItem("berry_tea", "Berry Tea", category="consumable", stackable=True, quantity=3))
        self.assertEqual(inv.get_slot(0).quantity, 5)

        prof = PlayerProfile()
        prof.inventory = inv
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(restored.inventory.capacity, 25)
        self.assertEqual(restored.inventory.get_slot(0).quantity, 5)
        self.assertEqual(restored.inventory.get_slot(1).item_id, "short_sword")
        self.assertEqual(restored.inventory.get_slot(12).item_id, "pickaxe")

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
        self.assertEqual(covered_biomes, set(BIOME_IDS))

        # Sporadic overworld herb nodes: 1-2 per biome, all on dry land & in matching biome
        self.assertGreaterEqual(len(self.world.herb_nodes), 11)
        self.assertLessEqual(len(self.world.herb_nodes), 28)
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
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        wiki_herbs = [p for p in wiki_data["professions"] if p["profession"] == "herbalism"]
        self.assertEqual(len(wiki_herbs), len(HERB_CATALOG))
        for wh in wiki_herbs:
            self.assertTrue(wh.get("species"))
            self.assertIsNotNone(wh.get("model"))
            self.assertIsNotNone(wh.get("shiny_model"))

    def test_manual_client_updater_paths_and_restart_command(self) -> None:
        import subprocess
        from pathlib import Path
        from core.updater import ManualUpdater, pull_latest_update, spawn_restarted_game

        repo = Path(__file__).resolve().parent.parent

        def make_cp(stdout: str = "", returncode: int = 0, stderr: str = "") -> subprocess.CompletedProcess:
            return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)

        # 1. Non-main branch refuses pull safely
        res_branch = pull_latest_update(
            repo,
            runner=lambda cmd, cwd, timeout: make_cp("feat/test\n"),
        )
        self.assertEqual(res_branch.status, "wrong_branch")
        self.assertFalse(res_branch.should_restart)

        # 2. Dirty working tree refuses pull safely
        def dirty_runner(cmd, cwd, timeout):
            if cmd[:2] == ["git", "rev-parse"]:
                return make_cp("main\n")
            if cmd[:2] == ["git", "status"]:
                return make_cp(" M main.py\n")
            return make_cp()

        res_dirty = pull_latest_update(repo, runner=dirty_runner)
        self.assertEqual(res_dirty.status, "dirty")
        self.assertFalse(res_dirty.should_restart)

        # 3. Already up to date -> no pull, no restart
        def up_to_date_runner(cmd, cwd, timeout):
            if cmd == ["git", "rev-parse", "--abbrev-ref", "HEAD"]:
                return make_cp("main\n")
            if cmd[:2] == ["git", "status"]:
                return make_cp("")
            if cmd == ["git", "rev-parse", "--short", "HEAD"]:
                return make_cp("abc1234\n")
            if cmd[:2] == ["git", "fetch"]:
                return make_cp("")
            if cmd[:2] == ["git", "rev-list"]:
                return make_cp("0\n")
            raise AssertionError(f"Unexpected command: {cmd}")

        res_uptodate = pull_latest_update(repo, boot_sha="abc1234", runner=up_to_date_runner)
        self.assertEqual(res_uptodate.status, "up_to_date")
        self.assertFalse(res_uptodate.should_restart)

        # 3b. External git pull advanced disk HEAD ahead of boot_sha (0 incoming commits, still restarts!)
        def drifted_runner(cmd, cwd, timeout):
            if cmd == ["git", "rev-parse", "--abbrev-ref", "HEAD"]:
                return make_cp("main\n")
            if cmd[:2] == ["git", "status"]:
                return make_cp("")
            if cmd == ["git", "rev-parse", "--short", "HEAD"]:
                return make_cp("4167b98\n")
            if cmd[:2] == ["git", "fetch"]:
                return make_cp("")
            if cmd[:2] == ["git", "rev-list"]:
                return make_cp("0\n")
            if cmd[:2] == ["git", "diff"]:
                return make_cp("assets/monsters/goblin.py\n")
            raise AssertionError(f"Unexpected command: {cmd}")

        res_drifted = pull_latest_update(repo, boot_sha="c147446", runner=drifted_runner)
        self.assertEqual(res_drifted.status, "updated")
        self.assertTrue(res_drifted.should_restart)
        self.assertEqual(res_drifted.old_sha, "c147446")
        self.assertEqual(res_drifted.new_sha, "4167b98")

        # 4. Fast-forward update with requirements.txt change triggers pip & restart
        calls: list[list[str]] = []
        sha_seq = iter(["abc1234\n", "def5678\n"])

        def update_runner(cmd, cwd, timeout):
            calls.append(cmd)
            if cmd == ["git", "rev-parse", "--abbrev-ref", "HEAD"]:
                return make_cp("main\n")
            if cmd[:2] == ["git", "status"]:
                return make_cp("")
            if cmd == ["git", "rev-parse", "--short", "HEAD"]:
                return make_cp(next(sha_seq))
            if cmd[:2] == ["git", "fetch"]:
                return make_cp("")
            if cmd[:2] == ["git", "rev-list"]:
                return make_cp("2\n")
            if cmd[:2] == ["git", "pull"]:
                return make_cp("Updating abc1234..def5678\n")
            if cmd[:2] == ["git", "diff"]:
                return make_cp("main.py\npyproject.toml\n")
            if "pip" in cmd:
                return make_cp("")
            raise AssertionError(f"Unexpected command: {cmd}")

        res_upd = pull_latest_update(repo, python_exe="python", runner=update_runner)
        self.assertEqual(res_upd.status, "updated")
        self.assertTrue(res_upd.should_restart)
        self.assertEqual(res_upd.commits_pulled, 2)
        self.assertEqual(res_upd.old_sha, "abc1234")
        self.assertEqual(res_upd.new_sha, "def5678")
        self.assertTrue(res_upd.deps_updated)
        self.assertTrue(any("pip" in c for c in calls))

        # 5. ManualUpdater never runs until start() is called and delivers result via poll_result()
        upd = ManualUpdater(repo, runner=up_to_date_runner)
        self.assertFalse(upd.is_running)
        self.assertIsNone(upd.poll_result())
        self.assertTrue(upd.start())
        import time as _time
        deadline = _time.monotonic() + 3.0
        polled = None
        while _time.monotonic() < deadline:
            polled = upd.poll_result()
            if polled is not None:
                break
            _time.sleep(0.01)
        self.assertIsNotNone(polled)
        self.assertEqual(polled.status, "up_to_date")

        # 6. spawn_restarted_game preserves CLI flags and targets main.py
        spawned: list[tuple[list[str], dict]] = []
        cmd = spawn_restarted_game(
            repo,
            argv=["main.py", "--biome", "valley", "--no-save"],
            python_exe="py.exe",
            popen_fn=lambda c, **kw: spawned.append((c, kw)),
        )
        self.assertEqual(cmd[0], "py.exe")
        self.assertTrue(cmd[1].endswith("main.py"))
        self.assertEqual(cmd[2:], ["--biome", "valley", "--no-save"])
        self.assertEqual(len(spawned), 1)

    def test_caldera_goblins_and_orcs(self) -> None:
        import json
        import math
        from pathlib import Path
        from assets.monsters import Beast, Goblin, MONSTER_TYPES, Orc, spawn_monster
        from assets.weapons import GreatSword, SmallClub

        # Both Goblin and Orc subclass Beast and are registered in MONSTER_TYPES
        self.assertTrue(issubclass(Goblin, Beast))
        self.assertTrue(issubclass(Orc, Beast))
        self.assertIn("goblin", MONSTER_TYPES)
        self.assertIn("orc", MONSTER_TYPES)

        # Always aggressive even if caller passes temperament="passive"
        g_probe = spawn_monster("goblin", "g_probe", 0.0, 0.0, temperament="passive", seed=1)
        o_probe = spawn_monster("orc", "o_probe", 0.0, 0.0, temperament="passive", seed=2)
        self.assertEqual(g_probe.temperament, "aggressive")
        self.assertEqual(o_probe.temperament, "aggressive")
        self.assertIsInstance(g_probe.weapon, SmallClub)
        self.assertIsInstance(o_probe.weapon, GreatSword)
        self.assertGreater(o_probe.max_hp, g_probe.max_hp)

        # Goblins spawn in Obsidian Caldera in groups of 3 on dry land
        goblins = [m for m in self.world.monsters if m.species_id == "goblin"]
        self.assertGreaterEqual(len(goblins), 6)
        self.assertEqual(len(goblins) % 3, 0)
        for g in goblins:
            self.assertEqual(dominant_biome(g.x, g.z), "caldera")
            _, in_water = self.world.sample_ground(g.x, g.z)
            self.assertFalse(in_water, f"Goblin {g.id} spawned in water!")
            # Each goblin has 2 packmates within 4.5 units
            mates = [o for o in goblins if o is not g and math.hypot(o.x - g.x, o.z - g.z) <= 4.5]
            self.assertEqual(len(mates), 2, f"Goblin {g.id} should be in a group of 3!")

        # Roaming Orcs spawn solitary in Obsidian Caldera on dry land (spaced well apart; gatehouse sentinels flank the Keep)
        orcs = [m for m in self.world.monsters if m.species_id == "orc" and not m.id.startswith("caldera_keep_guard")]
        self.assertGreaterEqual(len(orcs), 3)
        for idx, o in enumerate(orcs):
            self.assertEqual(dominant_biome(o.x, o.z), "caldera")
            _, in_water = self.world.sample_ground(o.x, o.z)
            self.assertFalse(in_water, f"Orc {o.id} spawned in water!")
            for o2 in orcs[idx + 1:]:
                self.assertGreaterEqual(math.hypot(o.x - o2.x, o.z - o2.z), 12.0, "Orcs should be solitary!")

        # Explorer's Guide exports both Goblin and Orc with their weapons & 3D models
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        by_id = {m["id"]: m for m in wiki_data["monsters"]}
        self.assertIn("goblin", by_id)
        self.assertIn("orc", by_id)
        self.assertEqual(by_id["goblin"]["family"], "beast")
        self.assertEqual(by_id["orc"]["family"], "beast")
        self.assertEqual(by_id["goblin"]["equipment"]["weapon"]["id"], "small_club")
        self.assertEqual(by_id["orc"]["equipment"]["weapon"]["id"], "great_sword")
        self.assertGreater(by_id["goblin"]["part_count"], 10)
        self.assertGreater(by_id["orc"]["part_count"], 20)

    def test_badlands_ogres_ogre_mage_and_enrage_buff(self) -> None:
        import json
        from pathlib import Path
        from assets.combat import CombatController
        from assets.monsters import Humanoid, MONSTER_TYPES, Ogre, OgreMage, spawn_monster
        from assets.weapons import HugeClub

        # Both Ogre and OgreMage subclass Humanoid and are registered
        self.assertTrue(issubclass(Ogre, Humanoid))
        self.assertTrue(issubclass(OgreMage, Humanoid))
        self.assertIn("ogre", MONSTER_TYPES)
        self.assertIn("ogre_mage", MONSTER_TYPES)

        ogres = [m for m in self.world.monsters if m.species_id == "ogre"]
        ogre_mages = [m for m in self.world.monsters if m.species_id == "ogre_mage"]
        self.assertGreaterEqual(len(ogres), 2)
        self.assertGreaterEqual(len(ogre_mages), 1)
        for m in ogres + ogre_mages:
            self.assertEqual(dominant_biome(m.x, m.z), "badlands")
            _, in_water = self.world.sample_ground(m.x, m.z)
            self.assertFalse(in_water, f"{m.id} spawned in water!")

        # Ogre wields HugeClub; Ogre Mage casts Strength Buff that enrages nearby Ogre (+damage, +speed)
        ogre = spawn_monster("ogre", "test_ogre", 0.0, 0.0, seed=10)
        mage = spawn_monster("ogre_mage", "test_ogre_mage", 3.0, 0.0, seed=11)
        self.assertIsInstance(ogre.weapon, HugeClub)
        self.assertFalse(ogre.is_enraged)
        base_speed = ogre.move_speed

        # Unengaged wander tick (player far away) runs cleanly without attribute errors
        self.assertEqual(mage.update_ai(0.05, 100.0, 100.0, self.world, player_alive=True), 0)

        combat = CombatController()
        # Engage the Ogre Mage with a player within sight range -> buffs the nearby Ogre!
        events = combat.update(0.05, 6.0, 0.0, 0.0, [ogre, mage], self.world)
        self.assertTrue(ogre.is_enraged)
        self.assertGreater(ogre.move_speed, base_speed)
        self.assertGreaterEqual(ogre.attack_damage, ogre.weapon.min_damage + Ogre.ENRAGED_DAMAGE_BONUS)
        self.assertTrue(any(ev.kind == "buff" for ev in events))

        # Explorer's Guide exports both Ogre and Ogre Mage with Humanoid family & 3D models
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        by_id = {m["id"]: m for m in wiki_data["monsters"]}
        self.assertIn("ogre", by_id)
        self.assertIn("ogre_mage", by_id)
        self.assertEqual(by_id["ogre"]["family"], "humanoid")
        self.assertEqual(by_id["ogre_mage"]["family"], "humanoid")
        self.assertEqual(by_id["ogre"]["equipment"]["weapon"]["id"], "huge_club")
        self.assertTrue(by_id["ogre_mage"]["traits"]["can_cast_magic"])
        self.assertGreater(by_id["ogre"]["part_count"], 25)
        self.assertGreater(by_id["ogre_mage"]["part_count"], 25)

    def test_all_monsters_smoke_tick_unengaged_and_engaged(self) -> None:
        from assets.combat import CombatController
        from assets.monsters import MONSTER_TYPES, spawn_monster
        from world.overworld_data import FAST_TRAVEL_SPOTS, WorldData

        # 1. Tick every overworld monster from the default Mesa spawn (real launch path)
        fresh_world = WorldData()
        spot = FAST_TRAVEL_SPOTS["mesa"]
        combat = CombatController()
        for _ in range(10):
            combat.update(0.05, spot.x, 0.0, spot.z, fresh_world.monsters, fresh_world)

        # 2. Exercise every registered monster species across idle/wander, engaged, and death ticks
        for idx, sp_id in enumerate(MONSTER_TYPES):
            m = spawn_monster(sp_id, f"smoke_{sp_id}", 0.0, 0.0, seed=idx + 1)
            for _ in range(3):
                m.update_ai(0.05, 200.0, 200.0, fresh_world, player_alive=True)
            for _ in range(3):
                m.update_ai(0.05, 2.0, 0.0, fresh_world, player_alive=True)
            m.take_damage(999, 2.0, 0.0)
            for _ in range(2):
                m.update_ai(0.05, 2.0, 0.0, fresh_world, player_alive=True)

    def test_shattered_keep_ruined_castle_dungeon_and_orc_guards(self) -> None:
        import math
        from world.overworld_data import KEEP_EXTERIOR_CENTER, KEEP_EXTERIOR_PORTAL
        from world.tomb_dungeon import TombDungeon

        # 1. Exterior portal triggers cleanly in Obsidian Caldera
        kx, kz, _ = KEEP_EXTERIOR_PORTAL
        self.assertEqual(dominant_biome(kx, kz), "caldera")
        self.assertTrue(self.world.is_near_keep_entrance(kx, kz))
        self.assertFalse(self.world.is_near_keep_entrance(0.0, 0.0))
        self.assertTrue(any(lm.id == "caldera_keep" and lm.biome == "caldera" for lm in self.world.landmarks))

        # 2. Front of Shattered Keep is guarded by two armored Orc warriors on dry land
        guards = [m for m in self.world.monsters if m.id in ("caldera_keep_guard_l", "caldera_keep_guard_r")]
        self.assertEqual(len(guards), 2)
        for g in guards:
            self.assertEqual(g.species_id, "orc")
            self.assertEqual(g.temperament, "aggressive")
            _, in_water = self.world.sample_ground(g.x, g.z)
            self.assertFalse(in_water, f"Keep guard {g.id} spawned in water!")
            dist_to_keep = math.hypot(g.x - KEEP_EXTERIOR_CENTER[0], g.z - KEEP_EXTERIOR_CENTER[1])
            self.assertLessEqual(dist_to_keep, 8.0)

        # 3. 25-room roguelike dungeon with zero ore and cohesive Orc/Goblin warbands
        keep = TombDungeon.generate(num_rooms=25, seed=88, theme="shattered_keep")
        self.assertEqual(len(keep.rooms), 25)
        self.assertEqual(keep.theme, "shattered_keep")
        self.assertEqual(keep.display_name, "Shattered Keep")
        self.assertIsNone(keep.compass_room_id)
        self.assertTrue(keep.has_compass)
        self.assertEqual(len(keep.all_deposits), 0)

        species_inside = {m.species_id for rm in keep.rooms for m in rm.monsters}
        for req_sp in ("banner_shaman", "keep_sapper", "orc", "goblin", "loot_chest"):
            self.assertIn(req_sp, species_inside, f"Shattered Keep missing {req_sp}!")

    def test_smugglers_grotto_pirates_crabs_and_beach_cave(self) -> None:
        import json
        from pathlib import Path
        from assets.monsters import Humanoid, MONSTER_TYPES, Pirate, spawn_monster
        from assets.weapons import Cutlass
        from world.overworld_data import GROTTO_EXTERIOR_PORTAL
        from world.tomb_dungeon import TombDungeon

        # 1. Pirate subclasses Humanoid, is always aggressive, wields Cutlass, and has varied shoulder bird colors
        self.assertTrue(issubclass(Pirate, Humanoid))
        self.assertIn("pirate", MONSTER_TYPES)
        pirates = [spawn_monster("pirate", f"p_{i}", 0.0, 0.0, temperament="passive", seed=i) for i in range(5)]
        for p in pirates:
            self.assertEqual(p.temperament, "aggressive")
            self.assertIsInstance(p.weapon, Cutlass)
        bird_colors = {p.bird_color_name for p in pirates}
        self.assertGreaterEqual(len(bird_colors), 4)

        # 2. Beach-side cave portal triggers cleanly in Coral Cove on dry land
        gx, gz, _ = GROTTO_EXTERIOR_PORTAL
        self.assertEqual(dominant_biome(gx, gz), "coast")
        self.assertTrue(self.world.is_near_grotto_entrance(gx, gz))
        self.assertFalse(self.world.is_near_grotto_entrance(0.0, 0.0))
        _, in_water = self.world.sample_ground(gx, gz)
        self.assertFalse(in_water, "Smuggler's Grotto entrance portal is in water!")

        # 3. 25-room sea-cavern dungeon with Compass Chest, zero ore, Pirates, and Beach Crabs
        grotto = TombDungeon.generate(num_rooms=25, seed=99, theme="smugglers_grotto")
        self.assertEqual(len(grotto.rooms), 25)
        self.assertEqual(grotto.theme, "smugglers_grotto")
        self.assertEqual(grotto.display_name, "Smuggler's Grotto")
        self.assertIsNone(grotto.compass_room_id)
        self.assertTrue(grotto.has_compass)
        self.assertEqual(len(grotto.all_deposits), 0)

        species_inside = {m.species_id for rm in grotto.rooms for m in rm.monsters}
        for req_sp in ("pirate", "crab", "loot_chest"):
            self.assertIn(req_sp, species_inside, f"Smuggler's Grotto missing {req_sp}!")

        # 4. Explorer's Guide exports Pirate with Humanoid family, Cutlass, & 3D model
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        by_id = {m["id"]: m for m in wiki_data["monsters"]}
        self.assertIn("pirate", by_id)
        self.assertEqual(by_id["pirate"]["family"], "humanoid")
        self.assertEqual(by_id["pirate"]["equipment"]["weapon"]["id"], "cutlass")
        self.assertGreater(by_id["pirate"]["part_count"], 25)

    def test_astral_realm_space_tomb_and_monsters(self) -> None:
        from assets.combat import CombatController
        from assets.monsters import CosmicTear, Fiend, InkBlot, Ooze, Overseer, Ozone, Quicksilver, Tesseract
        from core.player_effects import PlayerEffectManager
        from world.overworld_data import ASTRAL_PORTAL_TRIGGER
        from world.tomb_dungeon import TombDungeon

        # 1. Swirling vortex portal on stone pedestal triggers cleanly in Mushroom Hollow on dry land
        ax, az, _ = ASTRAL_PORTAL_TRIGGER
        self.assertEqual(dominant_biome(ax, az), "hollow")
        self.assertTrue(self.world.is_near_astral_portal(ax, az))
        self.assertFalse(self.world.is_near_astral_portal(0.0, 0.0))
        _, in_water = self.world.sample_ground(ax, az)
        self.assertFalse(in_water, "Astral Realm portal pedestal is in water!")

        # 2. 25-room outer-space dungeon ("Astral Realm") with Compass Chest, zero ore, Overseer + Oozes
        astral = TombDungeon.generate(num_rooms=25, seed=108, theme="astral_realm")
        self.assertEqual(len(astral.rooms), 25)
        self.assertEqual(astral.theme, "astral_realm")
        self.assertEqual(astral.display_name, "Astral Realm")
        self.assertIsNone(astral.compass_room_id)
        self.assertTrue(astral.has_compass)
        self.assertEqual(len(astral.all_deposits), 0)

        astral_roster = (
            "overseer",
            "tesseract",
            "arch_tesseract",
            "machine_elf",
            "echo_shade",
            "ozone",
            "ink_blot",
            "quicksilver",
            "cosmic_tear",
        )
        combat_mobs = [m for rm in astral.rooms for m in rm.monsters if m.species_id != "loot_chest"]
        self.assertGreaterEqual(len(combat_mobs), 10)
        self.assertTrue(all(m.species_id in astral_roster for m in combat_mobs))
        self.assertEqual({m.species_id for m in combat_mobs}, set(astral_roster))
        self.assertIn("loot_chest", {m.species_id for rm in astral.rooms for m in rm.monsters})
        self.assertFalse(any(m.species_id in astral_roster for m in self.world.monsters))

        # 3. Overseer (Fiend triad of 3 smaller eyes sharing one HP pool: dies & grows at 1/3 and 2/3 HP lost!)
        ov = Overseer("ov_probe", 0.0, 0.0, seed=2)
        oz = Ozone("oz_probe", 2.0, 0.0, seed=3)
        ib = InkBlot("ib_probe", 2.0, 1.0, seed=4)
        self.assertIsInstance(ov, Fiend)
        self.assertEqual(ov.family, "fiend")
        self.assertEqual(ov.max_hp, 15)
        self.assertEqual(ov.active_eye_count, 3)
        self.assertAlmostEqual(ov.eye_scale, 1.0, places=2)
        # Lose 1/3 HP (15 -> 10): 1 eye dies, remaining 2 grow larger
        ov.take_damage(5, 1.0, 0.0)
        self.assertEqual(ov.active_eye_count, 2)
        self.assertGreater(ov.eye_scale, 1.15)
        scale_2 = ov.eye_scale
        # Lose 2/3 HP (10 -> 5): 2nd eye dies, final surviving eye grows larger still
        ov.take_damage(5, 1.0, 0.0)
        self.assertEqual(ov.active_eye_count, 1)
        self.assertGreater(ov.eye_scale, scale_2)
        # Final 1/3 HP lost (5 -> 0): dead with 0 active eyes
        ov.take_damage(5, 1.0, 0.0)
        self.assertFalse(ov.alive)
        self.assertEqual(ov.active_eye_count, 0)

        self.assertIsInstance(oz, Ooze)
        self.assertIsInstance(ib, Ooze)
        self.assertEqual(oz.family, "ooze")
        self.assertEqual(ib.family, "ooze")
        self.assertLess(oz.move_speed, 2.0)
        self.assertLess(ib.move_speed, 2.0)
        self.assertTrue(ib.can_cast_magic)
        self.assertEqual(ib.hazard_spell.id, "adept_void")
        self.assertEqual(ib.hazard_spell.damage_type, "shadow")
        self.assertEqual(ib.hazard_slot.max_uses, 5)
        self.assertIsNone(ib.hazard_slot.recharge_seconds)

        # 4. Ozone casts Adept's Slow (50% slow for 5s, 5 casts, non-dispellable debuff on player)
        self.assertEqual(oz.debuff_spell.id, "adept_slow")
        self.assertEqual(oz.debuff_slot.max_uses, 5)
        self.assertIsNone(oz.debuff_slot.recharge_seconds)
        effects = PlayerEffectManager()
        combat = CombatController()
        oz.engaged = True
        evs = combat.update(0.05, 5.0, 0.0, 0.0, [oz], self.world, player_effects=effects)
        self.assertTrue(any(ev.kind == "debuff" for ev in evs))
        self.assertTrue(effects.has("adept_slow"))
        slow_eff = effects.get("adept_slow")
        self.assertIsNotNone(slow_eff)
        self.assertTrue(slow_eff.is_debuff)
        self.assertFalse(slow_eff.can_cancel_by_click)
        self.assertAlmostEqual(slow_eff.duration_s, 5.0, places=1)
        self.assertAlmostEqual(effects.total_speed_multiplier(), 0.50, places=2)
        self.assertEqual(oz.debuff_slot.uses_remaining, 4)

        # 4b. Ink Blot casts Adept's Void ground hazard: deals Shadow damage every 1s to player,
        #     ignores enemies, and automatically mitigates via Ward: Shadow taxonomy!
        from assets.magic import AdeptWardShadow, ApprenticeWardShadow, ArchmageWardShadow

        v_combat = CombatController(max_hp=20)
        v_effects = PlayerEffectManager()
        ib.x, ib.z = -2.0, 1.0
        ib.engaged = True
        px_v, pz_v = 5.0, 1.0
        gy_v, _ = self.world.sample_ground(px_v, pz_v)
        # Keep Ozone standing right on top of the void to confirm enemies are unaffected
        oz_bystander = Ozone("oz_bystander", px_v, pz_v, y=gy_v, seed=9)
        oz_bystander.temperament = "passive"
        oz_bystander.engaged = False
        oz_hp_before = oz_bystander.hp
        v_evs = v_combat.update(0.05, px_v, gy_v, pz_v, [ib, oz_bystander], self.world, player_effects=v_effects)
        self.assertTrue(any(ev.kind == "hazard" for ev in v_evs))
        self.assertEqual(len(v_combat.hazards), 1)
        self.assertEqual(ib.hazard_slot.uses_remaining, 4)
        # Initial shadow tick hit the player immediately upon opening beneath them (-2 HP)
        self.assertEqual(v_combat.hp, 18)
        self.assertEqual(oz_bystander.hp, oz_hp_before)
        # Tick forward 1.05s while standing inside: takes another -2 Shadow damage
        for _ in range(21):
            v_combat.update(0.05, px_v, gy_v, pz_v, [ib, oz_bystander], self.world, player_effects=v_effects)
        self.assertEqual(v_combat.hp, 16)
        self.assertEqual(oz_bystander.hp, oz_hp_before)
        # Generic Ward: Shadow taxonomy automatically mitigates Shadow damage (no Ink Blot special-casing)
        v_effects.apply_spell(ApprenticeWardShadow(), caster_name="Acolyte")
        mit_app, name_app = v_effects.mitigate_damage(2, "shadow")
        self.assertEqual(mit_app, 1)
        self.assertEqual(name_app, "Apprentice's Ward: Shadow")
        v_effects.apply_spell(AdeptWardShadow(), caster_name="Acolyte")
        mit_adp, _ = v_effects.mitigate_damage(2, "shadow")
        self.assertEqual(mit_adp, 1)
        v_effects.apply_spell(ArchmageWardShadow(), caster_name="Archmage")
        mit_arc, _ = v_effects.mitigate_damage(2, "shadow")
        self.assertEqual(mit_arc, 0)
        # Standing in the void with Archmage's Ward: Shadow absorbs the next 1s tick cleanly
        hp_with_ward = v_combat.hp
        for _ in range(21):
            v_combat.update(0.05, px_v, gy_v, pz_v, [ib, oz_bystander], self.world, player_effects=v_effects)
        self.assertEqual(v_combat.hp, hp_with_ward)

        # 4c. Overseer channels Archmage's Chain Lightning (3 casts, 5s channel, heavy lightning/sec, rooted while casting)
        from world.tomb_dungeon import TombRoomWorldData

        entry_world = TombRoomWorldData(astral.rooms[0])
        ov_cast = Overseer("ov_channel", -3.0, 0.0, seed=11)
        self.assertTrue(ov_cast.can_cast_magic)
        self.assertEqual(ov_cast.channel_spell.id, "archmage_chain_lightning")
        self.assertEqual(ov_cast.channel_spell.rank.id, "archmage")
        self.assertEqual(ov_cast.channel_slot.max_uses, 5)
        self.assertIsNone(ov_cast.channel_slot.recharge_seconds)
        c_combat = CombatController(max_hp=30)
        ov_cast.engaged = True
        bystander_oz = Ozone("oz_near_ov", 1.0, 0.0, seed=12)
        bystander_oz.temperament = "passive"
        bystander_oz.engaged = False
        bystander_hp0 = bystander_oz.hp
        c_evs = c_combat.update(0.05, 3.0, 0.0, 0.0, [ov_cast, bystander_oz], entry_world)
        self.assertTrue(any(ev.kind == "channel" for ev in c_evs))
        self.assertEqual(len(c_combat.beams), 1)
        self.assertEqual(ov_cast.channel_slot.uses_remaining, 4)
        self.assertTrue(ov_cast.is_channeling)
        # Snapshot position once channeling begins; Overseer must stay completely rooted while channeling
        start_ox, start_oz = ov_cast.x, ov_cast.z
        # Initial heavy lightning tick (3-4 damage)
        self.assertLessEqual(c_combat.hp, 27)
        self.assertGreaterEqual(c_combat.hp, 26)
        hp_after_tick1 = c_combat.hp
        # Player moves to (4.0, 2.0) while Overseer channels: Overseer stays rooted, beam tracks player, ticks again at 1s
        for _ in range(21):
            c_combat.update(0.05, 4.0, 0.0, 2.0, [ov_cast, bystander_oz], entry_world)
        self.assertAlmostEqual(ov_cast.x, start_ox, places=4)
        self.assertAlmostEqual(ov_cast.z, start_oz, places=4)
        self.assertAlmostEqual(c_combat.beams[0].tx, 4.0, places=2)
        self.assertAlmostEqual(c_combat.beams[0].tz, 2.0, places=2)
        self.assertLess(c_combat.hp, hp_after_tick1)
        self.assertEqual(bystander_oz.hp, bystander_hp0)
        # Breaking beyond tether range snaps the beam cleanly
        c_combat.update(0.05, 25.0, 0.0, 0.0, [ov_cast, bystander_oz], entry_world)
        self.assertEqual(len(c_combat.beams), 0)
        self.assertFalse(ov_cast.is_channeling)

        # 4d. Pillar / obstacle line-of-sight breaks channeled chain spells and consumes the cast!
        pillared_rm = next((rm for rm in astral.rooms if rm.pillar_coords), None)
        self.assertIsNotNone(pillared_rm, "Astral Realm should have at least one room with pillars!")
        rm_world = TombRoomWorldData(pillared_rm)
        pil_x, pil_z = pillared_rm.pillar_coords[0]
        ov_pil = Overseer("ov_pillar", pil_x - 2.6, pil_z, seed=13)
        ov_pil.engaged = True
        p_combat = CombatController(max_hp=30)
        # Start channeling with clear LOS (player on same side of pillar as Overseer)
        p_evs_start = p_combat.update(0.05, pil_x - 2.6, 0.0, pil_z + 2.2, [ov_pil], rm_world)
        self.assertTrue(any(ev.kind == "channel" for ev in p_evs_start))
        self.assertEqual(len(p_combat.beams), 1)
        self.assertTrue(ov_pil.is_channeling)
        self.assertEqual(ov_pil.channel_slot.uses_remaining, 4)
        # Player ducks directly behind the pillar: line-of-sight breaks, beam snaps, cast stays consumed!
        p_evs_break = p_combat.update(0.05, pil_x + 2.6, 0.0, pil_z, [ov_pil], rm_world)
        self.assertEqual(len(p_combat.beams), 0)
        self.assertFalse(ov_pil.is_channeling)
        self.assertEqual(ov_pil.channel_slot.uses_remaining, 4)
        self.assertTrue(any("disrupted" in ev.message.lower() for ev in p_evs_break))

        # 4e. Quicksilver (Ooze): splits at <= 50% HP and ONLY THEN casts Apprentice's Haste (3 charges, self & allies)
        qs = Quicksilver("qs_probe", -2.0, 0.0, seed=14)
        ally_oz = Ozone("oz_ally_qs", -0.5, 0.0, seed=15)
        ally_oz.temperament = "passive"
        qs.engaged = True
        qs_combat = CombatController(max_hp=30)
        qs_list = [qs, ally_oz]
        # Above 50% HP: does not split and does not cast Haste
        qs_combat.update(0.05, 4.0, 0.0, 0.0, qs_list, entry_world)
        self.assertFalse(qs.has_split)
        self.assertEqual(len(qs_list), 2)
        self.assertFalse(qs.is_hasted)
        self.assertEqual(qs.haste_slot.uses_remaining, 3)
        # Drop Quicksilver to <= 50% HP (18 -> 9): splits into 2 and immediately casts Apprentice's Haste on itself!
        qs.take_damage(9, 4.0, 0.0)
        qs_evs = qs_combat.update(0.05, 4.0, 0.0, 0.0, qs_list, entry_world)
        self.assertTrue(qs.has_split)
        self.assertEqual(len(qs_list), 3)
        self.assertAlmostEqual(qs.body_scale, 0.72, places=2)
        self.assertTrue(qs.is_hasted)
        self.assertEqual(qs.haste_slot.uses_remaining, 2)
        self.assertTrue(any("split into two" in ev.message.lower() for ev in qs_evs))
        # Once cooldown expires, Quicksilver hastes a nearby allied monster (its split twin or Ozone)!
        qs.haste_slot.cooldown_timer = 0.0
        qs_combat.update(0.05, 4.0, 0.0, 0.0, qs_list, entry_world)
        self.assertTrue(any(m.is_hasted for m in qs_list if m is not qs))
        self.assertEqual(qs.haste_slot.uses_remaining, 1)

        # 4f. Cosmic Tear (Ooze): erupts with Archmage's Nova (4 casts, heavy radial Magic damage)
        ct = CosmicTear("ct_probe", 0.0, 0.0, seed=16)
        self.assertIsInstance(ct, Ooze)
        self.assertEqual(ct.nova_spell.id, "archmage_nova")
        self.assertEqual(ct.nova_slot.max_uses, 4)
        ct.engaged = True
        ct_combat = CombatController(max_hp=30)
        ct_evs = ct_combat.update(0.05, 2.5, 0.0, 0.0, [ct], entry_world)
        self.assertTrue(any(ev.kind == "nova" for ev in ct_evs))
        self.assertEqual(ct.nova_slot.uses_remaining, 3)
        self.assertLess(ct_combat.hp, 30)

        # 4g. Tesseract (Fiend): casts Archmage's Ward: Shadow (3 casts) & Adept's Magic Bolt (6 casts) and Phase-Blinks
        ts = Tesseract("ts_probe", -3.0, 0.0, seed=17)
        self.assertIsInstance(ts, Fiend)
        self.assertEqual(ts.ward_spell.id, "archmage_ward_shadow")
        self.assertEqual(ts.ward_slot.max_uses, 3)
        self.assertEqual(ts.spell_slot.attack.id, "adept_magic_bolt")
        ts.engaged = True
        ts_combat = CombatController(max_hp=30)
        ts_combat.update(0.05, 3.0, 0.0, 0.0, [ts], entry_world)
        self.assertTrue(ts.is_shadow_warded)
        self.assertEqual(ts.ward_slot.uses_remaining, 2)

        # 4h. Sunken Tomb Undead: Mummy (slow, no spells) & Ghost (incorporeal miss vs non-bludgeoning, room blink)
        import random as _rnd
        from assets.monsters import Ghost, Mummy, Undead
        from assets.weapons import ShortSword

        mummy = Mummy("mummy_probe", 0.0, 0.0, seed=21)
        ghost = Ghost("ghost_probe", 0.0, 1.4, seed=22)
        self.assertIsInstance(mummy, Undead)
        self.assertIsInstance(ghost, Undead)
        self.assertFalse(mummy.can_cast_magic)
        self.assertFalse(ghost.can_cast_magic)
        self.assertLess(mummy.move_speed, 1.6)
        self.assertAlmostEqual(ghost.incorporeal_miss_chance, 0.50, places=2)

        # Non-bludgeoning ShortSword misses Ghost roughly half the time; bludgeoning weapon never misses!
        class _ProbeMace(ShortSword):
            @property
            def id(self) -> str:
                return "probe_mace"

            @property
            def name(self) -> str:
                return "Probe Mace"

            @property
            def damage_type(self) -> str:
                return "bludgeoning"

        sword_c = CombatController(weapon=ShortSword())
        rng_probe = _rnd.Random(7)
        phased_misses = 0
        for _ in range(30):
            ghost.hp = ghost.max_hp
            sword_c.cooldown_timer = 0.0
            evs_g = sword_c.try_attack(0.0, 0.0, 0.0, 0.0, [ghost], rng=rng_probe)
            if any(ev.kind == "miss" and ev.target_name == "Ghost" for ev in evs_g):
                phased_misses += 1
        self.assertGreater(phased_misses, 5)
        self.assertLess(phased_misses, 25)

        mace_c = CombatController(weapon=_ProbeMace())
        for _ in range(20):
            ghost.hp = ghost.max_hp
            mace_c.cooldown_timer = 0.0
            evs_m = mace_c.try_attack(0.0, 0.0, 0.0, 0.0, [ghost], rng=rng_probe)
            self.assertFalse(any(ev.kind == "miss" for ev in evs_m))

        # Sunken Tomb populates Mummy, Ghost, Skeleton, Zombie commonly (and Mage uncommonly)
        sunken = TombDungeon.generate(num_rooms=25, seed=42)
        sunken_species = [m.species_id for rm in sunken.rooms for m in rm.monsters if m.species_id != "loot_chest"]
        for req_sp in ("mummy", "ghost", "skeleton", "zombie"):
            self.assertIn(req_sp, sunken_species)
        self.assertGreater(sunken_species.count("mummy") + sunken_species.count("ghost"), sunken_species.count("mage"))

        # 4i. Church Mouse (Critter): 1 HP, always passive, 4 coats, low-tick flee from player/monsters, Forsaken Chapel only
        from assets.monsters import ChurchMouse, Critter

        coats = {ChurchMouse(f"cm_{i}", 0.0, 0.0, seed=i).coat_variant for i in range(4)}
        self.assertEqual(coats, {"brown", "black", "white", "tan"})
        cm = ChurchMouse("cm_probe", 0.0, 0.0, temperament="aggressive", seed=1)
        self.assertIsInstance(cm, Critter)
        self.assertEqual(cm.max_hp, 1)
        self.assertEqual(cm.temperament, "passive")
        self.assertTrue(cm.never_engages)
        cm._sense_timer = 0.0
        self.assertTrue(cm.sense_activity(0.05, 2.0, 0.0, [cm]))
        self.assertGreater(cm.flee_timer, 0.5)

        chapel = TombDungeon.generate(num_rooms=25, seed=77, theme="forsaken_chapel")
        mouse_groups = [
            sum(1 for m in rm.monsters if m.species_id == "church_mouse")
            for rm in chapel.rooms
        ]
        non_zero_groups = [n for n in mouse_groups if n > 0]
        self.assertGreaterEqual(len(non_zero_groups), 3)
        self.assertTrue(all(1 <= n <= 3 for n in non_zero_groups))
        self.assertFalse(any(m.species_id == "church_mouse" for m in self.world.monsters))

        # 4j. Destructibles (e.g. Metal Loot Chest) are excluded from all monster spell targeting & buffs
        from assets.monsters import Acolyte, LootChest, UndeadCleric

        chest = LootChest("chest_no_buff", 0.0, 0.0)
        self.assertFalse(chest.is_spell_targetable)
        chest.apply_bless(600.0)
        chest.apply_shadow_ward(600.0)
        chest.apply_haste(8.0)
        self.assertFalse(chest.is_blessed)
        self.assertFalse(chest.is_shadow_warded)
        self.assertFalse(chest.is_hasted)
        ac_nb = Acolyte("ac_nb", 2.0, 0.0, seed=5)
        ac_nb.engaged = True
        ac_nb.apply_shadow_ward(600.0)
        self.assertEqual(ac_nb.try_cast_ward(0.05, [ac_nb, chest]), [])
        uc_nb = UndeadCleric("uc_nb", 2.0, 0.0, seed=6)
        uc_nb.engaged = True
        uc_nb.apply_bless(600.0)
        self.assertEqual(uc_nb.try_cast_restorative(0.05, [uc_nb, chest]), [])

        # 4k. Seaweed (Ooze): passive, Tidal Bolt (Water damage mitigated by Ward: Water), Ward: Water on self/allies, Regen
        from assets.magic import ApprenticeWardWater
        from assets.monsters import Pirate, Seaweed

        sw = Seaweed("sw_probe", 0.0, 0.0, temperament="aggressive", seed=31)
        self.assertIsInstance(sw, Ooze)
        self.assertEqual(sw.family, "ooze")
        self.assertEqual(sw.temperament, "passive")
        self.assertEqual(sw.spell_slot.attack.id, "apprentice_tidal_bolt")
        self.assertEqual(sw.spell_slot.attack.damage_type, "water")
        self.assertEqual(sw.ward_spell.id, "apprentice_ward_water")
        # Provoked Seaweed fires Tidal Bolt at player and wards self & nearby pirate (never chest!)
        sw.engaged = True
        sw.update_ai(0.05, 5.0, 0.0, self.world, player_alive=True)
        tidal_bolts = sw.pop_projectiles()
        self.assertEqual(len(tidal_bolts), 1)
        self.assertEqual(tidal_bolts[0].damage_type, "water")
        pir = Pirate("pir_ally", 2.0, 0.0, seed=32)
        w1 = sw.try_cast_ward(0.05, [sw, pir, chest])
        self.assertEqual(len(w1), 1)
        self.assertTrue(sw.is_water_warded)
        sw.ward_slot.cooldown_timer = 0.0
        w2 = sw.try_cast_ward(0.05, [sw, pir, chest])
        self.assertEqual(len(w2), 1)
        self.assertTrue(pir.is_water_warded)
        self.assertFalse(chest.is_water_warded)
        # Ward: Water mitigates Tidal Bolt Water damage automatically
        w_eff = PlayerEffectManager()
        w_eff.apply_spell(ApprenticeWardWater(), caster_name="Seaweed")
        mit_w, w_name = w_eff.mitigate_damage(3, "water")
        self.assertEqual(mit_w, 2)
        self.assertEqual(w_name, "Apprentice's Ward: Water")
        # Spawns sparingly on Coral Cove beach (<= 4) and more commonly in Smuggler's Grotto
        coast_sw = [m for m in self.world.monsters if m.species_id == "seaweed"]
        self.assertEqual(len(coast_sw), 3)
        grotto_sw = TombDungeon.generate(num_rooms=25, seed=42, theme="smugglers_grotto")
        grotto_sw_count = sum(1 for rm in grotto_sw.rooms for m in rm.monsters if m.species_id == "seaweed")
        self.assertGreaterEqual(grotto_sw_count, 10)

        # 4l. Room-entry grace (~0.95s, <= 1.0s) pauses monster combat & spells right after entering a new room
        grace_c = CombatController(max_hp=20)
        grace_c.begin_room_entry_grace(0.95)
        self.assertLessEqual(grace_c.room_entry_grace_timer, 1.0)
        ov_wait = Overseer("ov_grace", -2.0, 0.0, seed=40)
        ov_wait.engaged = True
        # During the 0.95s grace window, no spells or combat events fire
        for _ in range(18):  # 0.90s
            self.assertEqual(grace_c.update(0.05, 3.0, 0.0, 0.0, [ov_wait], entry_world), [])
        self.assertEqual(len(grace_c.beams), 0)
        # Once the 0.95s grace expires, combat resumes normally
        grace_c.update(0.05, 3.0, 0.0, 0.0, [ov_wait], entry_world)
        post_evs = grace_c.update(0.05, 3.0, 0.0, 0.0, [ov_wait], entry_world)
        self.assertTrue(any(ev.kind == "channel" for ev in post_evs))

        # 4m. Item taxonomy (Weapon/Armor/Trinket/Profession) & ItemRarity (Common < Magic < Renowned < Sacred)
        from assets.items import (
            ITEM_CATALOG,
            ITEM_RARITIES,
            ArmorItem,
            FishingRodItem,
            Item,
            ItemRarity,
            NecklaceItem,
            PickaxeItem,
            ProfessionItem,
            RobeItem,
            SwordItem,
            TrinketItem,
            WeaponItem,
            parse_item_rarity,
        )
        from core.inventory import Inventory, default_starter_inventory

        self.assertEqual(ITEM_RARITIES, (ItemRarity.COMMON, ItemRarity.MAGIC, ItemRarity.RENOWNED, ItemRarity.SACRED))
        self.assertTrue(ItemRarity.COMMON < ItemRarity.MAGIC < ItemRarity.RENOWNED < ItemRarity.SACRED)
        self.assertEqual(parse_item_rarity("sacred"), ItemRarity.SACRED)
        self.assertEqual(parse_item_rarity("unknown"), ItemRarity.COMMON)

        self.assertTrue(issubclass(SwordItem, WeaponItem) and issubclass(WeaponItem, Item))
        self.assertTrue(issubclass(RobeItem, ArmorItem) and issubclass(ArmorItem, Item))
        self.assertTrue(issubclass(NecklaceItem, TrinketItem) and issubclass(TrinketItem, Item))
        self.assertTrue(issubclass(FishingRodItem, ProfessionItem) and issubclass(PickaxeItem, ProfessionItem))

        sw_item = ITEM_CATALOG["short_sword"]
        rod_item = ITEM_CATALOG["fishing_rod"]
        pk_item = ITEM_CATALOG["pickaxe"]
        self.assertEqual(sw_item.taxonomy_path, "Item > Weapon > Sword")
        self.assertEqual(rod_item.name, "Explorer's Fishing Rod")
        self.assertEqual(rod_item.taxonomy_path, "Item > Profession > Fishing Rod")
        self.assertEqual(pk_item.taxonomy_path, "Item > Profession > Pickaxe")
        for it in (sw_item, rod_item, pk_item):
            self.assertEqual(it.rarity, ItemRarity.COMMON)
            self.assertGreater(it.value_copper, 0)

        # Historical sword catalog entries (all Common, ordered by strength with Zweihander > Claymore > ...)
        for sid in ("estoc", "falchion", "tulwar", "shamshir", "longsword", "claymore", "zweihander"):
            self.assertIn(sid, ITEM_CATALOG)
            s_it = ITEM_CATALOG[sid]
            self.assertIsInstance(s_it, SwordItem)
            self.assertEqual(s_it.rarity, ItemRarity.COMMON)
            self.assertEqual(s_it.taxonomy_path, "Item > Weapon > Sword")
        self.assertGreater(ITEM_CATALOG["zweihander"].value_copper, ITEM_CATALOG["claymore"].value_copper)
        self.assertGreater(ITEM_CATALOG["claymore"].value_copper, ITEM_CATALOG["longsword"].value_copper)

        inv = default_starter_inventory()
        self.assertEqual(inv.get_slot(0).name, "Short Sword")
        self.assertEqual(inv.get_slot(0).rarity, "common")
        self.assertEqual(inv.get_slot(2).name, "Explorer's Fishing Rod")
        self.assertEqual(inv.get_slot(2).category, "profession")
        self.assertEqual(inv.get_slot(2).subtype, "fishing_rod")
        # Legacy save migration upgrades old "Fishing Rod" / "tool" into the new taxonomy cleanly
        legacy_dict = {
            "active_bag_idx": 0,
            "bags": [
                {
                    "name": "Backpack",
                    "capacity": 25,
                    "slots": {
                        "2": {"item_id": "fishing_rod", "name": "Fishing Rod", "category": "tool", "icon_key": "fishing_rod"}
                    },
                }
            ],
        }
        migrated = Inventory.from_dict(legacy_dict)
        migrated_rod = migrated.get_slot(2)
        self.assertEqual(migrated_rod.name, "Explorer's Fishing Rod")
        self.assertEqual(migrated_rod.category, "profession")
        self.assertEqual(migrated_rod.subtype, "fishing_rod")
        self.assertEqual(migrated_rod.rarity, "common")

        # 5. Player KO pauses combat at 0 HP until explicitly acknowledged via respawn()
        ko_combat = CombatController(max_hp=3)
        ko_events: list = []
        ko_combat._apply_player_damage(5, "Overseer", 0.0, 0.0, 0.0, [oz], ko_events)
        self.assertTrue(ko_combat.is_ko)
        self.assertEqual(ko_combat.hp, 0)
        self.assertEqual(ko_events[0].kind, "player_ko")
        # Combat updates and attacks are paused while KO'd
        self.assertEqual(ko_combat.update(0.05, 0.0, 0.0, 0.0, [oz], self.world), [])
        self.assertEqual(ko_combat.try_attack(0.0, 0.0, 0.0, 0.0, [oz]), [])
        # Acknowledging respawn restores full HP and unpauses
        ko_combat.respawn([oz])
        self.assertFalse(ko_combat.is_ko)
        self.assertEqual(ko_combat.hp, ko_combat.max_hp)

    def test_currency_taxonomy_monster_drops_auto_pickup_and_persistence(self) -> None:
        import random
        from assets.combat import CombatController
        from assets.monsters import spawn_monster
        from core.currency import Currency, format_copper, roll_monster_currency_drop

        # 1. WoW-style 100c = 1s, 100s = 1g, 100g = 1p conversion
        c = Currency()
        c.add(1_020_304)  # 1p 2g 3s 4c
        self.assertEqual((c.platinum, c.gold, c.silver, c.copper), (1, 2, 3, 4))
        self.assertEqual(c.format_short(), "1p 2g 3s 4c")
        self.assertEqual(format_copper(215), "2s 15c")
        self.assertTrue(c.spend(304))
        self.assertEqual((c.platinum, c.gold, c.silver, c.copper), (1, 2, 0, 0))
        self.assertFalse(c.spend(9_999_999))

        # 2. Drop ranges: aggressive non-ogres = 1..15c, Ogres & Ogre Mages = 15..25c, passive/critters = 0c
        rng = random.Random(123)
        skel = spawn_monster("skeleton", "c_skel", 0.0, 0.0, temperament="aggressive", seed=1)
        ogre = spawn_monster("ogre", "c_ogre", 0.0, 0.0, seed=2)
        ogre_mage = spawn_monster("ogre_mage", "c_om", 0.0, 0.0, seed=3)
        passive_b = spawn_monster("badger", "c_pb", 0.0, 0.0, temperament="passive", seed=4)
        crab = spawn_monster("crab", "c_crab", 0.0, 0.0, seed=5)

        skel_drops = [roll_monster_currency_drop(skel, rng=rng) for _ in range(80)]
        self.assertIn(0, skel_drops)  # does not always drop
        nonzero_skel = [d for d in skel_drops if d > 0]
        self.assertGreater(len(nonzero_skel), 20)
        self.assertTrue(all(1 <= d <= 15 for d in nonzero_skel))

        ogre_drops = [roll_monster_currency_drop(ogre, rng=rng, drop_chance=1.0) for _ in range(40)]
        om_drops = [roll_monster_currency_drop(ogre_mage, rng=rng, drop_chance=1.0) for _ in range(40)]
        self.assertTrue(all(15 <= d <= 25 for d in ogre_drops))
        self.assertTrue(all(15 <= d <= 25 for d in om_drops))
        self.assertEqual(roll_monster_currency_drop(passive_b, rng=rng, drop_chance=1.0), 0)
        self.assertEqual(roll_monster_currency_drop(crab, rng=rng, drop_chance=1.0), 0)

        # 3. Defeating an aggressive monster spawns bouncing coins that auto-pickup into PlayerProfile.currency
        prof = PlayerProfile()
        used_before = prof.inventory.used_slots
        combat = CombatController()
        target = spawn_monster("goblin", "c_gob", 0.0, 1.5, temperament="aggressive", seed=7)
        target.hp = 1
        combat.try_attack(0.0, 0.0, 0.0, 0.0, [target], rng=random.Random(1))
        self.assertFalse(target.alive)
        self.assertGreater(len(combat.coin_drops), 0)
        expected_total = sum(cd.amount_copper for cd in combat.coin_drops)
        self.assertTrue(1 <= expected_total <= 15)

        pickup_events = []
        for _ in range(60):
            evs = combat.update(0.05, 0.0, 0.0, 0.0, [target], self.world, currency=prof.currency)
            pickup_events.extend(ev for ev in evs if ev.kind == "coin_pickup")
        self.assertEqual(prof.currency.total_copper, expected_total)
        self.assertEqual(len(combat.coin_drops), 0)
        self.assertGreater(len(pickup_events), 0)
        # Currency takes ZERO inventory grid slots!
        self.assertEqual(prof.inventory.used_slots, used_before)

        # 4. Persists cleanly in PlayerProfile save/load roundtrip
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(restored.currency.total_copper, expected_total)

    def test_alpine_valley_tavern_two_story_doors_and_dialogue(self) -> None:
        from world.overworld_data import TAVERN_EXTERIOR_CENTER, TAVERN_EXTERIOR_PORTAL
        from world.tavern_data import FLOOR1_Y, FLOOR2_Y, STAIR_X_MIN, STAIR_X_MAX, TavernWorldData

        # 1. Exterior placement around (-1.8, +139) in Valley, portal trigger, and landmark
        tx, tz = TAVERN_EXTERIOR_CENTER
        self.assertAlmostEqual(tx, -1.8, places=1)
        self.assertAlmostEqual(tz, 139.0, places=1)
        self.assertEqual(dominant_biome(tx, tz), "valley")
        self.assertTrue(self.world.is_near_tavern_entrance(TAVERN_EXTERIOR_PORTAL[0], TAVERN_EXTERIOR_PORTAL[1]))
        self.assertFalse(self.world.is_near_tavern_entrance(0.0, 0.0))
        lm_ids = {lm.id for lm in self.world.landmarks}
        self.assertIn("valley_tavern", lm_ids)

        # 2. Ground floor always has between 2 and 6 other people across seeds; 6 upstairs rooms (mix occupied & vacant)
        for s in range(12):
            tav = TavernWorldData(seed=s)
            self.assertTrue(2 <= tav.ground_floor_npc_count <= 6)
            self.assertEqual(len(tav.rooms), 6)
            self.assertEqual(len(tav.doors), 6)
            self.assertGreater(len(tav.occupied_rooms), 0)
            self.assertGreater(len(tav.vacant_rooms), 0)
            for rm in tav.rooms:
                self.assertIsNotNone(rm.bed_pos)
                self.assertIsNotNone(rm.chest_pos)

        tav = TavernWorldData(seed=42)
        # 3. Floor-aware stair climbing and second-floor height + camera bounds
        stair_x = (STAIR_X_MIN + STAIR_X_MAX) * 0.5
        y_bot, _ = tav.sample_ground_3d(stair_x, -2.2, FLOOR1_Y)
        y_mid, _ = tav.sample_ground_3d(stair_x, 2.0, 1.8)
        y_top, _ = tav.sample_ground_3d(stair_x, 6.2, 3.8)
        self.assertAlmostEqual(y_bot, FLOOR1_Y, places=2)
        self.assertTrue(1.5 < y_mid < 2.7)
        self.assertAlmostEqual(y_top, FLOOR2_Y, places=2)

        y_hall2, _ = tav.sample_ground_3d(0.0, 0.0, FLOOR2_Y)
        y_hall1, _ = tav.sample_ground_3d(0.0, 0.0, FLOOR1_Y)
        self.assertAlmostEqual(y_hall2, FLOOR2_Y, places=2)
        self.assertAlmostEqual(y_hall1, FLOOR1_Y, places=2)
        self.assertGreater(tav.camera_bounds_for_y(FLOOR2_Y)[4], tav.camera_bounds_for_y(FLOOR1_Y)[4])

        # 4. Interactive doors: closed door blocks passage; open door permits entry; occupied room guest reacts
        occ_room = tav.occupied_rooms[0]
        door = next(d for d in tav.doors if d.room_number == occ_room.room_number)
        self.assertFalse(door.is_open)
        found = tav.find_nearby_door(door.x, FLOOR2_Y, door.z - (0.6 if door.facing == "S" else -0.6))
        self.assertIs(found, door)

        # Closed door pushes player out of doorway plane
        rx_c, rz_c = tav.resolve_collisions_3d(door.x, door.z, FLOOR2_Y)
        self.assertNotAlmostEqual(rz_c, door.z, places=2)

        # Open the door -> guest reacts and player can walk right through doorway!
        now_open, reaction = tav.toggle_door(door, sim_time=10.0)
        self.assertTrue(now_open)
        self.assertIsNotNone(reaction)
        rx_o, rz_o = tav.resolve_collisions_3d(door.x, door.z, FLOOR2_Y)
        self.assertAlmostEqual(rz_o, door.z, places=2)

        # Closing door again re-enables blocking
        now_open2, _ = tav.toggle_door(door, sim_time=11.0)
        self.assertFalse(now_open2)
        _, rz_c2 = tav.resolve_collisions_3d(door.x, door.z, FLOOR2_Y)
        self.assertNotAlmostEqual(rz_c2, door.z, places=2)

        # 5. Tavern NPC dialogue & waving
        innkeeper = next(n for n in tav.npcs if n.role == "innkeeper")
        line1 = tav.talk_to_npc(innkeeper, 7.5, 0.0, sim_time=12.0)
        line2 = tav.talk_to_npc(innkeeper, 7.5, 0.0, sim_time=13.0)
        self.assertTrue(len(line1) > 10)
        self.assertNotEqual(line1, line2)
        wave_msg, replies = tav.wave_at_npcs(6.0, FLOOR1_Y, 0.0, sim_time=14.0)
        self.assertIn("waves back", wave_msg)
        self.assertGreaterEqual(len(replies), 1)

        # 6. Unique tortoiseshell inn cat Sara (Monster -> Critter, cannot be KO'd, resides on 1F or 2F stair overlook)
        from assets.monsters import Critter, Sara

        self.assertIsInstance(tav.cat, Sara)
        self.assertIsInstance(tav.cat, Critter)
        self.assertEqual(tav.cat.family, "critter")
        self.assertEqual(tav.cat.name, "Sara")
        self.assertTrue(tav.cat.is_unique)
        self.assertTrue(tav.cat.indoor_allowed)
        self.assertIn(tav.cat.y, (FLOOR1_Y, FLOOR2_Y))
        # Cannot be knocked out
        dmg, killed = tav.cat.take_damage(999, 0.0, 0.0)
        self.assertEqual(dmg, 0)
        self.assertFalse(killed)
        self.assertTrue(tav.cat.alive)
        self.assertEqual(tav.cat.hp, tav.cat.max_hp)
        # Across seeds, Sara appears on both 1F and 2F stair overlook, and never in the overworld
        sara_floors = {TavernWorldData(seed=s).cat.y for s in range(16)}
        self.assertIn(FLOOR1_Y, sara_floors)
        self.assertIn(FLOOR2_Y, sara_floors)
        self.assertFalse(any(m.species_id == "sara" for m in self.world.monsters))

    def test_enemy_health_bars_default_off_and_persists(self) -> None:
        prof = PlayerProfile()
        self.assertFalse(prof.show_enemy_health_bars)

        # Backwards-compatible load when key is absent -> defaults False
        legacy = PlayerProfile.from_dict({"version": 1})
        self.assertFalse(legacy.show_enemy_health_bars)

        # Toggling ON persists through save/load roundtrip
        prof.show_enemy_health_bars = True
        data = prof.to_dict()
        self.assertTrue(data["show_enemy_health_bars"])
        restored_on = PlayerProfile.from_dict(data)
        self.assertTrue(restored_on.show_enemy_health_bars)

        # Toggling OFF again persists cleanly
        restored_on.show_enemy_health_bars = False
        restored_off = PlayerProfile.from_dict(restored_on.to_dict())
        self.assertFalse(restored_off.show_enemy_health_bars)

    def test_tavern_poker_dice_hands_ai_wagers_and_seating(self) -> None:
        from assets.tavern_dice import TavernDiceSession, choose_ai_holds, evaluate_poker_dice
        from core.currency import Currency
        from world.tavern_data import TavernWorldData

        # 1. Poker Dice hand ranking order & tie-breaking
        h_five = evaluate_poker_dice([6, 6, 6, 6, 6])
        h_four = evaluate_poker_dice([5, 5, 5, 5, 2])
        h_full = evaluate_poker_dice([4, 4, 4, 2, 2])
        h_straight = evaluate_poker_dice([2, 3, 4, 5, 6])
        h_trips = evaluate_poker_dice([3, 3, 3, 6, 1])
        h_two_pair = evaluate_poker_dice([6, 6, 2, 2, 1])
        h_pair = evaluate_poker_dice([5, 5, 6, 3, 1])
        h_high = evaluate_poker_dice([6, 4, 3, 2, 1])

        ordered = [h_high, h_pair, h_two_pair, h_trips, h_straight, h_full, h_four, h_five]
        for lo, hi in zip(ordered, ordered[1:]):
            self.assertLess(lo.sort_key, hi.sort_key)

        # 2. Smart AI hold logic keeps straights/pairs
        self.assertEqual(choose_ai_holds([1, 2, 3, 4, 5]), [True, True, True, True, True])
        self.assertEqual(choose_ai_holds([4, 4, 1, 2, 6]), [True, True, False, False, False])

        # 3. Wager settlement & full state machine roundtrip (WAGER -> ROLL -> HOLD -> OPP -> SHOWDOWN)
        cur = Currency(20)
        sess = TavernDiceSession(seed=7)
        sess.start("Maren", "tavern_patron_maren", cur)
        self.assertEqual(sess.state, TavernDiceSession.WAGER)
        self.assertEqual(sess.wager_copper, 5)
        ok_big, _ = sess.select_wager_index(3, cur)  # 50c > 20c -> rejected
        self.assertFalse(ok_big)
        ok_15, _ = sess.select_wager_index(2, cur)  # 15c <= 20c -> accepted
        self.assertTrue(ok_15)
        ok_roll, _ = sess.confirm_wager_and_roll(cur)
        self.assertTrue(ok_roll)
        self.assertEqual(cur.total_copper, 5)  # 15c staked

        # Advance through player roll -> hold
        for _ in range(20):
            sess.update(0.05, cur)
        self.assertEqual(sess.state, TavernDiceSession.PLAYER_HOLD)
        self.assertTrue(sess.toggle_hold(0))
        self.assertTrue(sess.player_held[0])
        self.assertTrue(sess.finish_player_turn())

        # Advance through reroll + opponent turn -> SHOWDOWN
        reached = False
        for _ in range(100):
            if sess.update(0.05, cur):
                reached = True
                break
        self.assertTrue(reached)
        self.assertEqual(sess.state, TavernDiceSession.SHOWDOWN)
        self.assertIn(sess.outcome, ("win", "lose", "draw"))
        self.assertTrue(len(sess.opponent_reaction) > 5)
        if sess.outcome == "win":
            self.assertEqual(cur.total_copper, 35)
        elif sess.outcome == "draw":
            self.assertEqual(cur.total_copper, 20)
        else:
            self.assertEqual(cur.total_copper, 5)

        # 4. Seating & restoring an opponent NPC at the Tavern Dice Table
        tav = TavernWorldData(seed=5)
        opp = tav.pick_dice_opponent(-3.6, 0.5)
        orig_pos = (opp.x, opp.z)
        tav.seat_npc_at_dice_table(opp)
        self.assertAlmostEqual(opp.x, -3.6, places=2)
        self.assertAlmostEqual(opp.z, 3.12, places=2)
        tav.restore_npc_from_dice_table()
        self.assertAlmostEqual(opp.x, orig_pos[0], places=2)
        self.assertAlmostEqual(opp.z, orig_pos[1], places=2)

    def test_tavern_lodging_10g_permanent_stash_and_no_vacancy_cycle(self) -> None:
        from core.currency import Currency
        from core.inventory import make_starter_sword
        from world.tavern_data import (
            NO_VACANCY_MAX_HOURS,
            NO_VACANCY_MIN_HOURS,
            ROOM_BUY_PERMANENT_COPPER,
            ROOM_RENT_NIGHT_COPPER,
            TavernWorldData,
        )

        # 1. Permanent room costs 10 gold (100,000 copper)
        self.assertEqual(ROOM_BUY_PERMANENT_COPPER, 100_000)

        tav = TavernWorldData(seed=11)
        cur = Currency(50)  # enough for nightly rental (15c), NOT enough for 10g permanent room

        # Nightly rental succeeds: bed allowed, stash chest NOT allowed!
        ok_rent, r_num, _ = tav.rent_room_for_night(cur)
        self.assertTrue(ok_rent)
        self.assertIsNotNone(r_num)
        self.assertEqual(cur.total_copper, 50 - ROOM_RENT_NIGHT_COPPER)
        rented_rm = next(r for r in tav.rooms if r.room_number == r_num)
        self.assertTrue(tav.can_sleep_in_room(rented_rm)[0])
        self.assertFalse(tav.can_use_stash_in_room(rented_rm)[0])

        # Permanent purchase fails when < 10g
        ok_buy_fail, _, _ = tav.buy_permanent_room(cur)
        self.assertFalse(ok_buy_fail)
        self.assertIsNone(tav.owned_room_number)

        # 2. No Vacancy event: all 6 rooms occupied, timer 6-18h, Bramwell reflects No Vacancy, clears after timer!
        tav_nv = TavernWorldData(seed=22)
        self.assertTrue(tav_nv.maybe_roll_occupancy_on_enter(force_no_vacancy=True))
        self.assertTrue(tav_nv.is_no_vacancy)
        self.assertEqual(len(tav_nv.available_rooms), 0)
        self.assertEqual(len(tav_nv.occupied_rooms), 6)
        present_count = sum(1 for r in tav_nv.occupied_rooms if r.guest_present)
        self.assertEqual(sum(1 for n in tav_nv.npcs if n.floor == 2), present_count)
        self.assertTrue(NO_VACANCY_MIN_HOURS <= tav_nv.no_vacancy_hours_remaining <= NO_VACANCY_MAX_HOURS)

        ok_rent_nv, _, msg_nv = tav_nv.rent_room_for_night(Currency(100))
        self.assertFalse(ok_rent_nv)
        self.assertIn("No Vacancy", msg_nv)
        inn = next(n for n in tav_nv.npcs if n.role == "innkeeper")
        line_nv = tav_nv.talk_to_npc(inn, 6.5, 0.0, sim_time=5.0)
        self.assertIn("taken", line_nv.lower())

        # Partial tick does not clear yet; full tick clears No Vacancy and restores vacant rooms!
        ver_before = tav_nv.occupancy_version
        self.assertFalse(tav_nv.tick_in_game_hours(3.0))
        self.assertTrue(tav_nv.is_no_vacancy)
        self.assertTrue(tav_nv.tick_in_game_hours(20.0))
        self.assertFalse(tav_nv.is_no_vacancy)
        self.assertGreater(len(tav_nv.available_rooms), 0)
        self.assertGreater(tav_nv.occupancy_version, ver_before)

        # 3. Buying a permanent room for 10g unlocks personal stash & persists in PlayerProfile
        rich = Currency(ROOM_BUY_PERMANENT_COPPER + 500)
        ok_buy, owned_num, _ = tav_nv.buy_permanent_room(rich)
        self.assertTrue(ok_buy)
        self.assertIsNotNone(owned_num)
        self.assertEqual(rich.total_copper, 500)
        owned_rm = next(r for r in tav_nv.rooms if r.room_number == owned_num)
        self.assertTrue(tav_nv.can_sleep_in_room(owned_rm)[0])
        self.assertTrue(tav_nv.can_use_stash_in_room(owned_rm)[0])

        # 3b. Checked-out room with guest away must NOT trigger "Hey! Hands off..." / "Hey! That's my bed..."
        other_occ = next(r for r in tav_nv.rooms if r.occupied and r.room_number != owned_num)
        other_occ.guest_present = False
        ok_ch, msg_ch = tav_nv.can_use_stash_in_room(other_occ)
        ok_bd, msg_bd = tav_nv.can_sleep_in_room(other_occ)
        self.assertFalse(ok_ch)
        self.assertFalse(ok_bd)
        self.assertNotIn("Hands off", msg_ch)
        self.assertNotIn("Hey!", msg_ch)
        self.assertNotIn("Hey!", msg_bd)
        other_occ.guest_present = True
        self.assertIn("Hands off", tav_nv.can_use_stash_in_room(other_occ)[1])
        self.assertIn("Hey!", tav_nv.can_sleep_in_room(other_occ)[1])

        prof = PlayerProfile()
        prof.owned_tavern_room = owned_num
        prof.inn_stash.active_bag.add_item(make_starter_sword())
        prof.no_vacancy_hours_remaining = 9.5
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(restored.owned_tavern_room, owned_num)
        self.assertEqual(restored.inn_stash.used_slots, 1)
        self.assertAlmostEqual(restored.no_vacancy_hours_remaining, 9.5, places=2)

    def test_tavern_under_stairs_darts_corridor_and_scoring(self) -> None:
        from assets.tavern_darts import TavernDartsSession, score_dart_hit
        from core.currency import Currency
        from world.tavern_data import FLOOR1_Y, TavernWorldData

        # 1. Under-stairs alcove (z in [6.2, 9.3], x in [-11.5, -4.0]) is open & walkable both in AND out (no invisible wall!)
        tav = TavernWorldData(seed=33)
        self.assertTrue(tav.is_near_darts_lane(-4.2, FLOOR1_Y, 7.8))
        self.assertTrue(tav.is_near_darts_lane(-10.2, FLOOR1_Y, 7.8))
        self.assertFalse(tav.is_near_darts_lane(0.0, FLOOR1_Y, 0.0))
        for qx in (-10.8, -9.5, -9.15, -8.8, -7.0, -4.2):
            rx, rz = tav.resolve_collisions_3d(qx, 7.8, FLOOR1_Y)
            self.assertAlmostEqual(rx, qx, places=2)
            self.assertAlmostEqual(rz, 7.8, places=2)

        # 2. Dart scoring rings: bullseye 50 > outer bull 25 > inner 20 > mid 15 > outer 10 > miss 0
        self.assertEqual(score_dart_hit(0.0, 0.0).points, 50)
        self.assertEqual(score_dart_hit(0.20, 0.0).points, 25)
        self.assertEqual(score_dart_hit(0.45, 0.0).points, 20)
        self.assertEqual(score_dart_hit(0.70, 0.0).points, 15)
        self.assertEqual(score_dart_hit(0.95, 0.0).points, 10)
        self.assertEqual(score_dart_hit(1.20, 0.0).points, 0)

        # 3. Full 3-dart match roundtrip + copper wager settlement
        cur = Currency(30)
        sess = TavernDartsSession(seed=9)
        sess.start("Maren", cur)
        self.assertEqual(sess.state, TavernDartsSession.WAGER)
        self.assertTrue(sess.select_wager_index(2, cur)[0])  # 15c
        self.assertTrue(sess.trigger_action(cur)[0])        # confirm wager -> AIM_H
        self.assertEqual(cur.total_copper, 15)
        self.assertEqual(sess.state, TavernDartsSession.AIM_H)

        # Throw 3 bullseyes to guarantee a win
        for _ in range(3):
            sess.aim_u = 0.0
            sess.trigger_action(cur)  # AIM_H -> AIM_V
            sess.aim_v = 0.0
            sess.trigger_action(cur)  # AIM_V -> FLYING
            for _ in range(15):
                if sess.update(0.04, cur):
                    break
        self.assertEqual(sess.state, TavernDartsSession.SHOWDOWN)
        self.assertEqual(sess.player_score, 150)
        self.assertEqual(sess.outcome, "win")
        self.assertEqual(cur.total_copper, 45)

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
        vis_src = Path("assets/monsters/visuals.py").read_text(encoding="utf-8")
        self.assertNotIn("AGGRO", vis_src)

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

    def test_procedural_dialogue_grammar_tavern_and_overworld(self) -> None:
        from core.dialogue_grammar import (
            ROLE_GRAMMARS,
            build_biome_context,
            expand_grammar,
            generate_dialogue,
        )
        from world.tavern_data import TavernWorldData

        rng = random.Random(77)

        # 1. Grammar modifiers (#a:, #cap:, #price#, recursive nested tokens)
        s1 = expand_grammar("Traded #price# for #a:trade_item# out in #biome#!", rng=rng)
        self.assertNotIn("#", s1)
        self.assertIn("Traded ", s1)
        self.assertIn(" out in ", s1)
        self.assertEqual(expand_grammar("#a:item#", context={"item": "iron lantern"}), "an iron lantern")
        self.assertEqual(expand_grammar("#a:item#", context={"item": "wheel of cheese"}), "a wheel of cheese")

        # 2. Every role grammar expands cleanly with zero leftover '#' tokens and high variety
        for role_key in ROLE_GRAMMARS:
            ctx = build_biome_context("valley") if role_key == "overworld_idle" else None
            seen: list[str] = []
            for _ in range(18):
                line = generate_dialogue(role_key, rng=rng, context=ctx, recent=seen[-6:])
                self.assertNotIn("#", line, f"Unexpanded token in {role_key}: {line}")
                self.assertTrue(len(line) > 10)
                if seen:
                    self.assertNotEqual(line, seen[-1])
                seen.append(line)
            self.assertGreaterEqual(len(set(seen)), 10, f"Low variety for {role_key}")

        # 3. Tavern NPCs produce fresh procedural lines through talk_to_npc
        tav = TavernWorldData(seed=19)
        inn = next(n for n in tav.npcs if n.role == "innkeeper")
        inn_lines = [tav.talk_to_npc(inn, 6.5, 0.0, sim_time=float(i * 10)) for i in range(12)]
        self.assertTrue(all("#" not in ln for ln in inn_lines))
        self.assertGreaterEqual(len(set(inn_lines)), 8)

    def test_world_emergence_moods_rumors_ecosystem_pantry_and_records(self) -> None:
        from core.currency import Currency
        from core.dialogue_grammar import build_emergence_context, expand_grammar
        from core.emergence import EmergenceManager
        from world.tavern_data import TavernWorldData

        em = EmergenceManager(seed=101)

        # 1. NPC Mood, Purse, and 4-item Short-Term Memory Ring
        st = em.get_npc_state("tavern_patron_lyra")
        st.adjust_purse(-15)
        st.remember("lost 15c at Poker Dice", mood_delta=-0.35)
        self.assertEqual(st.purse_copper, 30)
        self.assertEqual(st.latest_memory(), "lost 15c at Poker Dice")
        for i in range(6):
            st.remember(f"mem_{i}")
        self.assertEqual(len(st.memories), 4)
        self.assertEqual(st.latest_memory(), "mem_5")

        # 2. World Event Log & Rumor Mill -> Dialogue Grammar injection
        em.record_event("You landed a 92 cm Aurora Sturgeon in Alpine Peaks")
        ctx, reactive = build_emergence_context(em, "tavern_patron_lyra", rng=random.Random(3))
        self.assertIn("recent_rumor", ctx)
        self.assertIn("npc_memory", ctx)
        self.assertIn("daily_special", ctx)
        self.assertIn("darts_champ", ctx)
        self.assertTrue(len(reactive) >= 4)
        for tpl in reactive:
            out = expand_grammar(tpl, rng=random.Random(5), context=ctx)
            self.assertNotIn("#", out)

        # 3. Inn Pantry decay, scarcity bonus payout, and Daily Special update
        em.pantry.fish = 18.0  # scarce!
        self.assertEqual(em.pantry.payout_copper("fish"), 28)
        cur = Currency(0)
        pay, special = em.pantry.deliver_supply("fish", "Brook Trout", cur)
        self.assertEqual(pay, 28)
        self.assertEqual(cur.total_copper, 28)
        self.assertIn("Brook Trout", special)
        self.assertGreater(em.pantry.fish, 45.0)
        self.assertLess(em.pantry.payout_copper("fish"), 28)

        # 4. Tavern Records (Darts & Dice streak)
        self.assertTrue(em.records.record_darts_score(120, holder="You"))
        self.assertEqual(em.records.darts_holder, "You")
        self.assertEqual(em.records.darts_best_score, 120)
        self.assertFalse(em.records.record_darts_score(95, holder="Doran"))
        for _ in range(3):
            em.records.record_dice_outcome("win", holder="You")
        self.assertEqual(em.records.dice_holder, "You")
        self.assertEqual(em.records.dice_best_streak, 3)

        # 5. Local 2 Hz Ecosystem (throttled + predator-prey fleeing + bear campfire curiosity, never breaks combat)
        frog = spawn_monster("frog", "eco_frog", 10.0, 10.0, seed=1)
        sal = spawn_monster("red_salamander", "eco_sal", 12.0, 10.0, seed=2)
        bear = spawn_monster("bear", "eco_bear", 20.0, 20.0, seed=3)
        # Sub-0.5s call is throttled to 0 work!
        self.assertEqual(em.tick_local_ecosystem(0.10, 11.0, 10.0, [frog, sal, bear], campfires=[(12.0, 0.0, 20.0)]), 0)
        # Crossing 0.5s triggers frog fleeing salamander & bear approaching campfire!
        nudges = em.tick_local_ecosystem(0.45, 11.0, 10.0, [frog, sal, bear], campfires=[(12.0, 0.0, 20.0)], phase_name="NIGHT")
        self.assertGreaterEqual(nudges, 2)
        self.assertLess(frog._wander_x, frog.x)  # frog flees West away from salamander!
        self.assertLess(bear._wander_x, bear.x)  # bear approaches campfire to the West!

        # 6. Persistence roundtrip inside PlayerProfile
        prof = PlayerProfile()
        prof.emergence = em
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(restored.emergence.records.darts_best_score, 120)
        self.assertEqual(restored.emergence.records.darts_holder, "You")
        self.assertIn("Brook Trout", restored.emergence.pantry.daily_special)
        self.assertEqual(restored.emergence.get_npc_state("tavern_patron_lyra").purse_copper, 30)
        self.assertIn("You landed a 92 cm Aurora Sturgeon in Alpine Peaks", restored.emergence.world_events)

        # 7. Tavern NPCs seamlessly pull emergence context without errors
        tav = TavernWorldData(seed=5)
        tav.emergence = restored.emergence
        inn = next(n for n in tav.npcs if n.role == "innkeeper")
        for i in range(8):
            ln = tav.talk_to_npc(inn, 6.5, 0.0, sim_time=float(i * 5))
            self.assertNotIn("#", ln)

    def test_emergence_social_arcs_pulses_visitors_and_notice_board(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator
        from core.currency import Currency
        from core.dialogue_grammar import build_emergence_context, expand_grammar
        from core.emergence import EmergenceManager, VISITING_EXPLORER_POOL
        from world.tavern_data import TavernWorldData

        em = EmergenceManager(seed=77)
        rng = random.Random(13)

        # 1. Social Graph (Relationships, Rivalries & Friendships)
        gossip = em.sample_relationship_gossip(rng=rng)
        self.assertIsNotNone(gossip)
        self.assertTrue(len(gossip) > 12)

        # 2. NPC Personal Mini-Arcs advance through 3 stages and log World Events on completion
        arc = em.mini_arcs["tavern_patron_lyra"]
        self.assertEqual(arc.stage_idx, 0)
        done1, ev1 = arc.advance()
        self.assertFalse(done1)
        self.assertEqual(ev1, "")
        self.assertEqual(arc.stage_idx, 1)
        done2, ev2 = arc.advance()
        self.assertTrue(done2)
        self.assertIn("Lyra", ev2)
        self.assertEqual(arc.stage_idx, 2)
        done3, _ = arc.advance()
        self.assertFalse(done3)
        self.assertEqual(arc.stage_idx, 0)
        # World clock also advances mini-arcs every ~5 in-game hours
        stages_before = sum(a.stage_idx for a in em.mini_arcs.values())
        em.tick_game_hours(5.5)
        self.assertNotEqual(sum(a.stage_idx for a in em.mini_arcs.values()), stages_before)

        # 3. Regional World Pulse Conditions (2 active, biome modifiers, rotation after 10h)
        self.assertEqual(len(em.active_pulses), 2)
        initial_ids = {p.pulse_id for p in em.active_pulses}
        # Verify at least one gameplay modifier activates on its target biome
        found_mod = False
        for p in em.active_pulses:
            if (
                em.fishing_wait_multiplier(p.biome_id) < 1.0
                or em.herb_shiny_bonus(p.biome_id) > 0.0
                or em.mining_chip_multiplier(p.biome_id) < 1.0
                or em.bonus_copper_for_biome(p.biome_id) > 0
            ):
                found_mod = True
        self.assertTrue(found_mod)
        # Advance 11h to trigger pulse rotation
        em.tick_game_hours(11.0)
        self.assertEqual(len(em.active_pulses), 2)
        self.assertNotEqual({p.pulse_id for p in em.active_pulses}, initial_ids)

        # Dialogue grammar injects social_gossip, world_pulse, and mini_arc cleanly
        ctx, reactive = build_emergence_context(em, "tavern_patron_lyra", rng=rng)
        self.assertIn("social_gossip", ctx)
        self.assertIn("world_pulse", ctx)
        self.assertIn("mini_arc", ctx)
        for tpl in reactive:
            out = expand_grammar(tpl, rng=rng, context=ctx)
            self.assertNotIn("#", out)

        # 4. Traveling Overworld Explorers Visiting The Pinecrest Inn (never in two places at once)
        em.visiting_explorer_handle = VISITING_EXPLORER_POOL[0]
        em.visitor_version += 1
        tav = TavernWorldData(seed=7)
        tav.emergence = em
        tav.sync_visiting_explorer()
        visitors = [n for n in tav.npcs if n.role == "visitor"]
        self.assertEqual(len(visitors), 1)
        self.assertEqual(visitors[0].npc_id, f"tavern_visitor_{VISITING_EXPLORER_POOL[0]}")
        self.assertLessEqual(tav.ground_floor_npc_count, 6)
        v_line = tav.talk_to_npc(visitors[0], visitors[0].x, visitors[0].z, sim_time=12.0)
        self.assertNotIn("#", v_line)

        mmo = MMOSimulator(self.world)
        mmo.emergence = em
        mmo.update(0.1, 0.0, 0.0, "DAY")
        vis_overworld = next(p for p in mmo.players if p.profile.handle == VISITING_EXPLORER_POOL[0])
        self.assertTrue(vis_overworld.in_tavern)
        others_in_tavern = [p for p in mmo.players if p.profile.handle != VISITING_EXPLORER_POOL[0] and p.in_tavern]
        self.assertEqual(len(others_in_tavern), 0)

        # 5. Dynamic Tavern Notice Board (progress, claim payout, rotation, proximity, persistence)
        self.assertTrue(tav.is_near_notice_board(4.6, 0.0, 8.6))
        self.assertFalse(tav.is_near_notice_board(0.0, 0.0, 0.0))
        self.assertEqual(len(em.notices), 3)
        n0 = em.notices[0]
        cur = Currency(0)
        ok_early, _ = em.claim_notice(0, cur)
        self.assertFalse(ok_early)
        completed = em.record_notice_progress(n0.kind, n0.target_biome, amount=n0.goal)
        self.assertTrue(any(c.notice_id == n0.notice_id for c in completed))
        expected_reward = n0.reward_copper
        ok_claim, msg_claim = em.claim_notice(0, cur)
        self.assertTrue(ok_claim, msg_claim)
        self.assertEqual(cur.total_copper, expected_reward)
        self.assertEqual(len(em.notices), 3)

        # 6. Persistence roundtrip preserves pulses, visitor, arcs, and notices
        prof = PlayerProfile()
        prof.emergence = em
        restored = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(len(restored.emergence.active_pulses), 2)
        self.assertEqual(restored.emergence.visiting_explorer_handle, em.visiting_explorer_handle)
        self.assertEqual(len(restored.emergence.notices), 3)
        self.assertEqual(restored.emergence.mini_arcs["tavern_patron_lyra"].stage_idx, em.mini_arcs["tavern_patron_lyra"].stage_idx)

    def test_chat_word_wrap_and_mode_cycling(self) -> None:
        from assets.npcs.mmo_sim import (
            ChatMessage,
            cycle_chat_mode,
            format_chat_message,
            wrap_chat_messages,
        )

        # 1. Three-state chat view mode cycle matches map-style cycling
        self.assertEqual(cycle_chat_mode("compact"), "expanded")
        self.assertEqual(cycle_chat_mode("expanded"), "off")
        self.assertEqual(cycle_chat_mode("off"), "compact")
        self.assertEqual(cycle_chat_mode("unknown"), "compact")

        # 2. Long messages wrap cleanly without truncation and indent continuation lines
        long_msg = ChatMessage(
            sender="Lyra",
            biome="Tavern",
            text="Just heard Bramwell ran low on Brook Trout and offered extra copper to anyone returning from Emerald Valley with a fresh catch!",
            rgb=(255, 228, 152),
            channel="dialogue",
        )
        full = format_chat_message(long_msg)
        self.assertIn("fresh catch!", full)
        wrapped = wrap_chat_messages([long_msg], max_chars=44, max_lines=10)
        self.assertGreaterEqual(len(wrapped), 3)
        for idx, (ln, rgb) in enumerate(wrapped):
            self.assertLessEqual(len(ln), 44)
            self.assertEqual(rgb, (255, 228, 152))
            if idx > 0:
                self.assertTrue(ln.startswith("  "))
        rejoined = " ".join(ln.strip() for ln, _ in wrapped)
        self.assertIn("fresh catch!", rejoined)

        # 3. Visual line cap keeps only the most recent lines at the bottom
        many = [
            ChatMessage(sender="Bramwell", biome="Tavern", text=f"Line number {i} with enough words to wrap nicely across rows", channel="dialogue")
            for i in range(12)
        ]
        compact_lines = wrap_chat_messages(many, max_chars=40, max_lines=7)
        expanded_lines = wrap_chat_messages(many, max_chars=80, max_lines=20)
        self.assertEqual(len(compact_lines), 7)
        self.assertIn("Line number 11", " ".join(ln for ln, _ in compact_lines))
        self.assertGreater(len(expanded_lines), len(compact_lines))

    def test_tavern_upstairs_windows_and_adjustable_curtains(self) -> None:
        from world.tavern_data import FLOOR2_Y, TavernWorldData

        tav = TavernWorldData(seed=17)
        self.assertEqual(len(tav.windows), 6)
        win101 = next(w for w in tav.windows if w.room_number == 101)
        self.assertTrue(win101.curtain_open)
        self.assertAlmostEqual(win101.curtain_progress, 1.0)

        # Only detectable upstairs near the window
        self.assertIsNone(tav.find_nearby_window(win101.x, 0.0, win101.z - 0.8))
        found = tav.find_nearby_window(win101.x, FLOOR2_Y, win101.z - 1.0)
        self.assertIsNotNone(found)
        self.assertEqual(found.room_number, 101)

        # Toggle curtain closed -> smoothly slides to 0.0 during update
        self.assertFalse(tav.toggle_window_curtain(win101))
        for _ in range(20):
            tav.update(0.05, 1.0, win101.x, FLOOR2_Y, win101.z - 1.0)
        self.assertAlmostEqual(win101.curtain_progress, 0.0, places=3)

        # Toggle curtain open -> smoothly slides back to 1.0
        self.assertTrue(tav.toggle_window_curtain(win101))
        for _ in range(20):
            tav.update(0.05, 2.0, win101.x, FLOOR2_Y, win101.z - 1.0)
        self.assertAlmostEqual(win101.curtain_progress, 1.0, places=3)

    def test_dark_forest_rectangular_biome_lighting_and_brown_bear(self) -> None:
        import json
        from pathlib import Path
        from assets.monsters import Bear, BrownBear, MONSTER_TYPES
        from world.atmosphere import sample_sky_state
        from world.overworld_data import DARK_FOREST_CENTER, TAVERN_EXTERIOR_CENTER, biome_weight_map

        # 1. Rectangular Dark Forest sits North of both Lantern Fen and Emerald Valley without encroaching on the Inn
        self.assertEqual(dominant_biome(*DARK_FOREST_CENTER), "dark_forest")
        self.assertEqual(dominant_biome(-118.0, 194.0), "dark_forest")  # North of Lantern Fen
        self.assertEqual(dominant_biome(-8.0, 194.0), "dark_forest")    # North of Emerald Valley
        self.assertEqual(dominant_biome(*TAVERN_EXTERIOR_CENTER), "valley")

        # 2. Dark Forest canopy lighting is noticeably dimmer than Emerald Valley at noon yet readable
        val_noon = sample_sky_state(12.0, weights_by_biome=biome_weight_map(-8.0, 124.0))
        df_noon = sample_sky_state(12.0, weights_by_biome=biome_weight_map(*DARK_FOREST_CENTER))
        self.assertLess(sum(df_noon.sun_rgb), sum(val_noon.sun_rgb))
        self.assertLess(sum(df_noon.ambient_rgb), sum(val_noon.ambient_rgb))
        self.assertGreater(df_noon.ambient_rgb[1], 0.25)

        # 3. BrownBear subclasses Bear, spawns in Dark Forest on dry land
        self.assertTrue(issubclass(BrownBear, Bear))
        self.assertIn("brown_bear", MONSTER_TYPES)
        df_bears = [m for m in self.world.monsters if m.species_id == "brown_bear"]
        self.assertGreaterEqual(len(df_bears), 3)
        for b in df_bears:
            self.assertEqual(dominant_biome(b.x, b.z), "dark_forest")
            _, in_water = self.world.sample_ground(b.x, b.z)
            self.assertFalse(in_water)

        # 4. Explorer's Guide exports dark_forest, crownwatch, and brown_bear
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        self.assertIn("dark_forest", {b["id"] for b in wiki_data["biomes"]})
        self.assertIn("crownwatch", {b["id"] for b in wiki_data["biomes"]})
        self.assertIn("brown_bear", {m["id"] for m in wiki_data["monsters"]})

        # 5. Crownwatch Village sits in the far Northeast (East of Dark Forest & North of Alpine Peaks)
        from world.overworld_data import CROWNWATCH_CENTER, FAST_TRAVEL_SPOTS
        self.assertEqual(dominant_biome(*CROWNWATCH_CENTER), "crownwatch")
        cw_spot = FAST_TRAVEL_SPOTS["crownwatch"]
        _, cw_in_water = self.world.sample_ground(cw_spot.x, cw_spot.z)
        self.assertFalse(cw_in_water)
        cw_lms = [lm for lm in self.world.landmarks if lm.biome == "crownwatch"]
        self.assertEqual({lm.id for lm in cw_lms}, {"crownwatch_library", "crownwatch_temple", "crownwatch_faire"})
        # All landmarks must strictly be enterable tombs/dungeons or buildings (11 total)
        self.assertEqual(len(self.world.landmarks), 17)
        self.assertTrue(all(lm.kind in ("tomb", "building") for lm in self.world.landmarks))

    def test_weapon_sheath_inn_reactions_and_locked_rooms(self) -> None:
        """Weapon sheath/unsheath, passive inn drawn-weapon reactions, and locked/away-occupant inn rooms."""
        from assets.combat import CombatController
        from world.tavern_data import TavernWorldData, _DRAWN_WEAPON_REACTIONS

        # 1. Weapon starts drawn, toggles cleanly, and auto-unsheaths on attack
        combat = CombatController()
        self.assertTrue(combat.weapon_drawn)
        self.assertFalse(combat.toggle_sheath())
        self.assertFalse(combat.weapon_drawn)
        combat.try_attack(0.0, 0.0, 0.0, 1.0, [])
        self.assertTrue(combat.weapon_drawn)

        # 2. Inn NPCs passively notice drawn weapons (without overriding 100% of dialogue)
        tav = TavernWorldData(seed=17)
        patron = next(n for n in tav.npcs if n.floor == 1 and n.role == "patron")
        drawn_hits = 0
        normal_hits = 0
        for i in range(40):
            line = tav.talk_to_npc(patron, patron.x + 1.0, patron.z, sim_time=10.0 + i * 2.0, player_weapon_drawn=True)
            if line in _DRAWN_WEAPON_REACTIONS:
                drawn_hits += 1
            else:
                normal_hits += 1
        self.assertGreater(drawn_hits, 0)
        self.assertGreater(normal_hits, 0)

        # Sheathed weapon produces zero drawn-weapon remarks when no NPC has weapon drawn
        for n in tav.npcs:
            n.weapon_drawn = False
        sheathed_hits = 0
        for i in range(25):
            line = tav.talk_to_npc(patron, patron.x + 1.0, patron.z, sim_time=120.0 + i * 2.0, player_weapon_drawn=False)
            if line in _DRAWN_WEAPON_REACTIONS:
                sheathed_hits += 1
        self.assertEqual(sheathed_hits, 0)

        # 3. Across seeds, occupied rooms can be locked both with occupant present AND occupant away (empty locked room)
        saw_locked_present = False
        saw_locked_empty = False
        for s in range(1, 25):
            t = TavernWorldData(seed=s)
            t.maybe_roll_occupancy_on_enter(force_no_vacancy=True)
            for rm in t.rooms:
                door = next(d for d in t.doors if d.room_number == rm.room_number)
                if door.is_locked:
                    if rm.guest_present:
                        saw_locked_present = True
                        ok, msg = t.toggle_door(door)
                        self.assertFalse(ok)
                        self.assertFalse(door.is_open)
                        self.assertIn("privacy", msg.lower())
                    else:
                        saw_locked_empty = True
                        ok, msg = t.toggle_door(door)
                        self.assertFalse(ok)
                        self.assertFalse(door.is_open)
                        self.assertIn("locked", msg.lower())
            if saw_locked_present and saw_locked_empty:
                break
        self.assertTrue(saw_locked_present)
        self.assertTrue(saw_locked_empty)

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

    def test_world_calendar_history_chronicle_and_crownwatch_library(self) -> None:
        """Year 0 Day 0 calendar rollover, WorldHistory emergence hooks, and Crownwatch Library layout."""
        from core.emergence import EmergenceManager
        from core.history import DAYS_PER_YEAR, WorldCalendar, WorldHistory
        from world.library_data import LIBRARY_ENTRY_SPAWN, LIBRARY_LECTERN_POS, LibraryWorldData
        from world.overworld_data import LIBRARY_EXTERIOR_CENTER

        # 1. WorldCalendar starts at Year 0, Day 0, rolls over at 24h/day and 100 days/year
        cal = WorldCalendar(year=0, day=0, hour=23.0)
        cal.advance_hours(2.5)
        self.assertEqual((cal.year, cal.day), (0, 1))
        self.assertAlmostEqual(cal.hour, 1.5, places=3)
        cal.advance_hours(24.0 * (DAYS_PER_YEAR - 1))
        self.assertEqual((cal.year, cal.day), (1, 0))
        self.assertEqual(cal.format_short(), "Y1 D0 01:30")

        # 2. WorldHistory records session chronicle entries, filters by category, and receives EmergenceManager beats
        hist = WorldHistory(start_hour=12.0)
        self.assertEqual(len(hist.entries), 1)
        em = EmergenceManager(seed=19)
        em.history = hist
        em.record_event("You purchased the permanent deed to Room 101 at The Pinecrest Inn", category="inn")
        hist.advance_hours(2.0)
        em.tick_game_hours(2.0)
        self.assertGreaterEqual(len(hist.entries), 3)
        self.assertTrue(any("Room 101" in e.text for e in hist.filtered("inn")))

        # 3. Crownwatch Library exterior trigger & interior lectern/exit/collision
        lx, lz = LIBRARY_EXTERIOR_CENTER
        self.assertTrue(self.world.is_near_library_entrance(lx, lz - 3.0))
        lib = LibraryWorldData()
        sx, sz, _ = LIBRARY_ENTRY_SPAWN
        self.assertTrue(lib.is_near_exit(sx, sz - 1.2))
        self.assertTrue(lib.is_near_chronicle_lectern(LIBRARY_LECTERN_POS[0], LIBRARY_LECTERN_POS[1] - 1.2))
        clamped_x, clamped_z = lib.resolve_collisions(99.0, 99.0)
        self.assertLess(clamped_x, 10.0)
        self.assertLess(clamped_z, 16.0)

    def test_brown_horse_beast_dark_forest_wagon_patrol(self) -> None:
        """BrownHorse subclasses Horse/Beast, spawns near Dark Forest wagon, stays near cart, and exports to wiki."""
        import json
        import math
        from assets.monsters import MONSTER_TYPES, Beast, BrownHorse, Horse
        from world.overworld_data import DARK_FOREST_CENTER, dominant_biome

        self.assertTrue(issubclass(Horse, Beast))
        self.assertTrue(issubclass(BrownHorse, Horse))
        self.assertIn("brown_horse", MONSTER_TYPES)

        horses = [m for m in self.world.monsters if m.species_id == "brown_horse" and m.id.startswith("dark_forest_horse_")]
        self.assertEqual(len(horses), 2)
        self.assertEqual({getattr(h, "coat_variant", "bay") for h in horses}, {"bay", "light"})
        h = horses[0]
        self.assertEqual(h.family, "beast")
        self.assertEqual(h.temperament, "passive")
        self.assertEqual(dominant_biome(h.x, h.z), "dark_forest")

        # Positioned right beside the Royal Forest Road wagon in Dark Forest
        wagon_x, wagon_z = DARK_FOREST_CENTER[0] + 42.0, DARK_FOREST_CENTER[1] - 4.0
        for horse in horses:
            self.assertLess(math.hypot(horse.x - wagon_x, horse.z - wagon_z), 10.5)

        # Emergence herd co-location nudges horses back together if separated > 11.5u
        from core.emergence import EmergenceManager
        em = EmergenceManager(seed=5)
        h0, h1 = horses[0], horses[1]
        orig_x0, orig_z0 = h0.x, h0.z
        h0.x, h0.z = h1.x + 15.0, h1.z
        nudges = em.tick_local_ecosystem(1.0, h1.x, h1.z, horses)
        self.assertGreaterEqual(nudges, 1)
        self.assertLess(math.hypot(h0._wander_x - h1.x, h0._wander_z - h1.z), 8.0)
        h0.x, h0.z = orig_x0, orig_z0

        # Patrol ticks keep the horse roaming gently near the wagon inside Dark Forest
        for _ in range(120):
            h.update_ai(0.1, 0.0, 0.0, self.world)
        self.assertEqual(dominant_biome(h.x, h.z), "dark_forest")
        self.assertLess(math.hypot(h.x - wagon_x, h.z - wagon_z), 12.0)

        # Wiki palette deduplication: zero duplicate paint names across all monsters, biomes & professions!
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        self.assertIn("brown_horse", {m["id"] for m in wiki_data["monsters"]})
        for sec in ("monsters", "biomes", "professions"):
            for entry in wiki_data[sec]:
                pnames = [p["name"] for p in entry.get("palette", [])]
                self.assertEqual(len(pnames), len(set(pnames)), f"Duplicate palette in {sec}/{entry['id']}: {pnames}")

        # Mining strike variability spans both quick fractures (<4.5s) and deeper seams (>10s)
        import random
        from assets.professions.mining import MiningSession
        from core.save_data import PlayerProfile
        prof = PlayerProfile()
        dep = self.world.ore_deposits[0]
        ms = MiningSession()
        durs = []
        rng = random.Random(123)
        for _ in range(30):
            ok, _ = ms.try_start(dep.x + 0.5, dep.z, [dep], prof, rng=rng)
            self.assertTrue(ok)
            durs.append(ms.chip_duration)
            ms.cancel()
        self.assertLess(min(durs), 4.5)
        self.assertGreater(max(durs), 10.0)

    def test_spell_taxonomy_ranks_casters_and_wiki_export(self) -> None:
        """SpellRank hierarchy, ranked Magic Bolt & Enrage spells, caster wiring, and wiki export."""
        import json
        from assets.magic import (
            SPELL_CATALOG,
            SPELL_RANKS,
            AdeptEnrage,
            AdeptMagicBolt,
            ApprenticeMagicBolt,
            SpellRank,
        )
        from assets.monsters import Mage, OgreMage

        # 1. Canonical rank ordering: Apprentice < Adept < Archmage < Wizard
        self.assertEqual(
            [r.id for r in SPELL_RANKS],
            ["apprentice", "adept", "archmage", "wizard"],
        )
        self.assertEqual([r.tier for r in SPELL_RANKS], [1, 2, 3, 4])

        # 2. All ranked offensive & restorative spells registered in SPELL_CATALOG
        self.assertTrue(
            {
                "apprentice_magic_bolt",
                "adept_magic_bolt",
                "adept_enrage",
                "apprentice_heal",
                "apprentice_bless",
                "apprentice_regen",
            }.issubset(set(SPELL_CATALOG.keys()))
        )
        app_bolt = SPELL_CATALOG["apprentice_magic_bolt"]
        adept_bolt = SPELL_CATALOG["adept_magic_bolt"]
        enrage = SPELL_CATALOG["adept_enrage"]
        self.assertIsInstance(app_bolt, ApprenticeMagicBolt)
        self.assertIsInstance(adept_bolt, AdeptMagicBolt)
        self.assertIsInstance(enrage, AdeptEnrage)
        self.assertEqual(app_bolt.rank, SpellRank.APPRENTICE)
        self.assertEqual(adept_bolt.rank, SpellRank.ADEPT)
        self.assertGreater(adept_bolt.max_damage, app_bolt.max_damage)
        self.assertGreater(adept_bolt.projectile_speed, app_bolt.projectile_speed)
        self.assertEqual(enrage.school, "buff")
        self.assertGreater(enrage.buff_duration, 0.0)

        # 3. Skeleton Mage uses Apprentice's Magic Bolt; Ogre Mage uses Adept's Magic Bolt & Adept's Enrage
        mage = Mage("test_mage", 0.0, 0.0)
        ogre_mage = OgreMage("test_om", 0.0, 0.0)
        self.assertEqual(mage.spell_slot.attack.id, "apprentice_magic_bolt")
        self.assertEqual(ogre_mage.spell_slot.attack.id, "adept_magic_bolt")
        self.assertEqual(ogre_mage.buff_spell.id, "adept_enrage")

        # 4. Wiki exports spells with animated caster 3D FX and zero duplicate palette names
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        spells = wiki_data.get("spells", [])
        self.assertGreaterEqual(len(spells), 6)
        by_id = {s["id"]: s for s in spells}
        self.assertEqual(by_id["apprentice_magic_bolt"]["showcase_caster"], "Mage")
        self.assertEqual(by_id["adept_magic_bolt"]["showcase_caster"], "Ogre Mage")
        self.assertEqual(by_id["adept_enrage"]["target_type"], "allies")
        self.assertEqual(by_id["adept_enrage"]["showcase_caster"], "Ogre")
        # Adept projectile FX is visibly larger and more impressive than Apprentice
        app_fx = next(ch for ch in by_id["apprentice_magic_bolt"]["model"]["ch"] if ch.get("fx") == "projectile")
        adept_fx = next(ch for ch in by_id["adept_magic_bolt"]["model"]["ch"] if ch.get("fx") == "projectile")
        self.assertGreater(adept_fx["ch"][0]["s"][0], app_fx["ch"][0]["s"][0])
        self.assertGreater(len(adept_fx["ch"]), len(app_fx["ch"]))
        for s in spells:
            fx_tags = [ch.get("fx") for ch in s["model"].get("ch", []) if ch.get("fx")]
            self.assertGreaterEqual(len(fx_tags), 1)
            pnames = [p["name"] for p in s.get("palette", [])]
            self.assertEqual(len(pnames), len(set(pnames)))

    def test_restorative_spells_and_undead_cleric(self) -> None:
        import json
        from pathlib import Path
        from assets.magic import (
            SPELL_CATALOG,
            ApprenticeBless,
            ApprenticeHeal,
            ApprenticeRegen,
            RestorativeSpell,
        )
        from assets.monsters import MONSTER_TYPES, Skeleton, Undead, UndeadCleric

        # 1. Restorative spells exist in the same taxonomy with self_or_allies targeting
        heal = SPELL_CATALOG["apprentice_heal"]
        bless = SPELL_CATALOG["apprentice_bless"]
        regen = SPELL_CATALOG["apprentice_regen"]
        for sp, cls in ((heal, ApprenticeHeal), (bless, ApprenticeBless), (regen, ApprenticeRegen)):
            self.assertIsInstance(sp, cls)
            self.assertIsInstance(sp, RestorativeSpell)
            self.assertTrue(sp.is_restorative)
            self.assertEqual(sp.target_type, "self_or_allies")
            self.assertIn("undead_cleric", sp.casters)
            # Faction casting rules: monsters only heal monsters; NPC explorers never heal monsters; manual player can cast on anyone
            self.assertTrue(sp.can_cast_on("monster", "monster"))
            self.assertFalse(sp.can_cast_on("monster", "explorer"))
            self.assertTrue(sp.can_cast_on("explorer", "explorer"))
            self.assertFalse(sp.can_cast_on("explorer", "monster"))
            self.assertTrue(sp.can_cast_on("explorer", "monster", is_manual_player=True))

        self.assertAlmostEqual(bless.buff_duration, 600.0, places=1)
        self.assertTrue(bless.persistent_fx)
        self.assertAlmostEqual(regen.buff_duration, 120.0, places=1)
        self.assertTrue(regen.persistent_fx)
        self.assertFalse(heal.persistent_fx)

        # 2. Undead Cleric casts Heal (blue bars on caster & target), Regen (2m ticks), and Bless (10m)
        self.assertIn("undead_cleric", MONSTER_TYPES)
        cleric = UndeadCleric("test_cleric", 0.0, 0.0, seed=7)
        self.assertIsInstance(cleric, Undead)
        ally = Skeleton("test_ally_skel", 2.0, 0.0, seed=8)
        ally.hp = 1
        ally.engaged = True

        # Cast 1: Heal mends ally and activates heal_fx_timer on BOTH caster and target
        casts = cleric.try_cast_restorative(0.04, [cleric, ally])
        self.assertEqual(len(casts), 1)
        self.assertIs(casts[0][0], cleric.heal_spell)
        self.assertIs(casts[0][1], ally)
        self.assertGreater(ally.hp, 1)
        self.assertTrue(cleric.is_heal_flashing)
        self.assertTrue(ally.is_heal_flashing)

        # Cast 2: Regen on injured ally (2 minutes)
        ally.hp = 3
        casts2 = cleric.try_cast_restorative(0.04, [cleric, ally])
        self.assertEqual(len(casts2), 1)
        self.assertIs(casts2[0][0], cleric.regen_spell)
        self.assertTrue(ally.is_regenerating)
        self.assertAlmostEqual(ally.regen_timer, 120.0, places=1)
        # Tick Regen for 4.1s -> restores +1 HP
        healed_tick = 0
        for _ in range(100):
            healed_tick += ally.tick_restorative_effects(0.05)
        self.assertGreaterEqual(healed_tick, 1)

        # Cast 3: Bless on unblessed ally (10 minutes)
        casts3 = cleric.try_cast_restorative(0.04, [cleric, ally])
        self.assertEqual(len(casts3), 1)
        self.assertIs(casts3[0][0], cleric.bless_spell)
        self.assertTrue(ally.is_blessed)
        self.assertAlmostEqual(ally.bless_timer, 600.0, places=1)

        # 3. Wiki exports Undead Cleric and shows default target (Crownwatch Escort) for targetable/self_or_allies spells
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        monster_ids = {m["id"] for m in wiki_data.get("monsters", [])}
        self.assertIn("undead_cleric", monster_ids)
        by_id = {s["id"]: s for s in wiki_data.get("spells", [])}
        for sid in ("apprentice_heal", "apprentice_bless", "apprentice_regen"):
            self.assertIn(sid, by_id)
            self.assertEqual(by_id[sid]["target_type"], "self_or_allies")
            self.assertEqual(by_id[sid]["showcase_caster"], "Crownwatch Escort")
            fx = next(ch for ch in by_id[sid]["model"]["ch"] if ch.get("fx") == "aura")
            self.assertEqual(len(fx["ch"]), 8)
        self.assertEqual(by_id["archmage_enrage"]["showcase_caster"], "Crownwatch Escort")
        self.assertEqual(by_id["archmage_enrage"]["showcase_badge"], "Target: Enraged Crownwatch Escort")
        self.assertEqual(by_id["archmage_haste"]["showcase_caster"], "Crownwatch Escort")
        self.assertEqual(by_id["archmage_haste"]["showcase_badge"], "Target: Crownwatch Escort")

    def test_crownwatch_library_static_townsfolk_librarians(self) -> None:
        from assets.npcs.townsfolk import TOWNSFOLK_CATEGORY, TOWNSFOLK_ROLES, TownsfolkNPC
        from world.library_data import LIBRARY_HALF_X, LIBRARY_HALF_Z, LibraryWorldData

        self.assertEqual(TOWNSFOLK_CATEGORY, "townsfolk")
        self.assertIn("librarian", TOWNSFOLK_ROLES)
        self.assertIn("cleric", TOWNSFOLK_ROLES)

        lib = LibraryWorldData()
        self.assertEqual(len(lib.npcs), 4)
        self.assertEqual(len({n.hair_rgb for n in lib.npcs}), 4)
        self.assertEqual(len({n.hair_style for n in lib.npcs}), 4)
        for npc in lib.npcs:
            self.assertIsInstance(npc, TownsfolkNPC)
            self.assertEqual(npc.category, "townsfolk")
            self.assertEqual(npc.role, "librarian")
            self.assertTrue(npc.stationary)
            self.assertEqual(npc.held_item, "book")
            self.assertEqual(npc.faction, "friendly")
            # Positioned cleanly inside walkable hall bounds
            self.assertGreater(npc.x, -LIBRARY_HALF_X + 1.1)
            self.assertLess(npc.x, LIBRARY_HALF_X - 1.1)
            self.assertGreater(npc.z, -LIBRARY_HALF_Z + 1.0)
            self.assertLess(npc.z, LIBRARY_HALF_Z - 1.1)
            # Nearby interaction & dialogue cycling
            self.assertIs(lib.find_nearby_npc(npc.x + 1.0, npc.z), npc)
            self.assertTrue(len(npc.next_dialogue_line()) > 5)
            # Soft body collision pushes player out of NPC center
            rx, rz = lib.resolve_collisions(npc.x + 0.05, npc.z, player_radius=0.36)
            self.assertGreaterEqual(((rx - npc.x) ** 2 + (rz - npc.z) ** 2) ** 0.5, 0.70)

    def test_expanded_dialogue_grammar_relational_tuples_and_natural_features(self) -> None:
        import random
        from assets.npcs.mmo_sim import NATURAL_EYE_COLORS, NATURAL_SKIN_TONES, WANDERER_ROSTER
        from core.dialogue_grammar import (
            BASE_RULES,
            ROLE_GRAMMARS,
            build_biome_context,
            build_emergence_context,
            generate_dialogue,
        )
        from core.emergence import EmergenceManager

        # 1. Expanded grammar atom pools & zero unexpanded tokens across all role grammars
        for atom_key in ("spell_lore", "landmark", "wildlife", "weather_mood", "gear_note", "town_folk"):
            self.assertIn(atom_key, BASE_RULES)
            self.assertGreaterEqual(len(BASE_RULES[atom_key]), 5)
        self.assertIn("townsfolk_librarian", ROLE_GRAMMARS)

        rng = random.Random(101)
        em = EmergenceManager(seed=101)
        em.record_pair_tuple("trout_wizard", "prairie_wren", "traded herbs with", "Crownwatch Village")
        self.assertIn(("trout_wizard", "prairie_wren", "traded herbs with", "Crownwatch Village"), em.pair_tuples)
        self.assertGreater(len(em.sample_pair_tuple(rng=rng) or ""), 10)

        ctx = dict(build_biome_context("valley"))
        em_ctx, em_tpls = build_emergence_context(em, npc_id="trout_wizard", rng=rng, biome_id="valley")
        self.assertIn("pair_story", em_ctx)
        self.assertIn("biome_condition", em_ctx)
        self.assertIn("pantry_status", em_ctx)
        ctx.update(em_ctx)

        generated: set[str] = set()
        for role_key in ROLE_GRAMMARS:
            for _ in range(12):
                line = generate_dialogue(role_key, rng=rng, context=ctx, extra_templates=em_tpls)
                self.assertNotIn("#", line, f"Unexpanded token in {role_key}: {line}")
                self.assertGreater(len(line), 8)
                generated.add(line)
        self.assertGreaterEqual(len(generated), 40)

        # 2. Pantry status tuple reacts to scarcity vs abundance & persists pair_tuples + biome_conditions
        em.pantry.fish = 15.0
        self.assertEqual(em.pantry_status_tuple()[0], "low_fish")
        em.pantry.fish = 90.0
        em.pantry.herbs = 15.0
        self.assertEqual(em.pantry_status_tuple()[0], "low_herbs")
        em.pantry.herbs = 90.0
        self.assertEqual(em.pantry_status_tuple()[0], "abundant")

        em.tick_game_hours(10.5)
        saved = em.to_dict()
        em2 = EmergenceManager(seed=202)
        em2.load_dict(saved)
        self.assertEqual(em2.pair_tuples, em.pair_tuples)
        self.assertEqual(em2.biome_conditions, em.biome_conditions)

        # 3. Natural skin tones (strictly warm R > G > B, never green/blue) and natural eye colors across all 24 explorers
        self.assertEqual(len(WANDERER_ROSTER), 24)
        skins_used = {p.skin_rgb for p in WANDERER_ROSTER}
        eyes_used = {p.eye_rgb for p in WANDERER_ROSTER}
        self.assertEqual(skins_used, set(NATURAL_SKIN_TONES))
        self.assertEqual(eyes_used, set(NATURAL_EYE_COLORS))
        for p in WANDERER_ROSTER:
            r, g, b = p.skin_rgb
            self.assertGreater(r, g, f"Unnatural skin tone on {p.handle}: {p.skin_rgb}")
            self.assertGreater(g, b, f"Unnatural skin tone on {p.handle}: {p.skin_rgb}")

    def test_crownwatch_temple_cleric_bless_player_effects(self) -> None:
        from assets.magic import ApprenticeBless, ApprenticeRegen
        from core.player_effects import PlayerEffectManager
        from world.overworld_data import TEMPLE_EXTERIOR_CENTER
        from world.temple_data import TEMPLE_ENTRY_SPAWN, TempleWorldData

        # 1. Crownwatch Temple exterior entrance & landmark
        tx, tz = TEMPLE_EXTERIOR_CENTER
        self.assertTrue(self.world.is_near_temple_entrance(tx + 2.6, tz))
        ex, ez, _ = self.world.temple_exit_pos()
        self.assertTrue(self.world.is_near_temple_entrance(ex, ez))
        self.assertTrue(any(lm.id == "crownwatch_temple" and lm.biome == "crownwatch" for lm in self.world.landmarks))

        # 2. Temple interior & blue-robed stationary Town Cleric with Holy Scepter
        temple = TempleWorldData()
        cleric = temple.cleric
        self.assertEqual(cleric.role, "cleric")
        self.assertEqual(cleric.category, "townsfolk")
        self.assertTrue(cleric.stationary)
        self.assertTrue(cleric.can_cast_restorative)
        self.assertEqual(cleric.held_item, "scepter")
        self.assertGreater(cleric.robe_primary_rgb[2], cleric.robe_primary_rgb[0])  # blue robes
        self.assertIs(temple.find_nearby_npc(cleric.x, cleric.z - 1.2), cleric)
        sx, sz, _ = TEMPLE_ENTRY_SPAWN
        self.assertTrue(temple.is_near_exit(sx, sz - 1.5))
        bounds = temple.camera_bounds_for_pos(0.0, 0.0, 0.0)
        self.assertEqual(len(bounds), 5)

        # 3. Active Player Spell Effects: Bless (10 min, blue_cross icon, dispellable) + Regen tick
        bless = ApprenticeBless()
        self.assertTrue(bless.can_cast_on(cleric.faction, "player"))
        self.assertFalse(bless.can_cast_on(cleric.faction, "monster"))

        mgr = PlayerEffectManager()
        eff = mgr.apply_spell(bless, caster_name=cleric.name)
        self.assertTrue(mgr.has("apprentice_bless"))
        self.assertAlmostEqual(eff.remaining_s, 600.0, places=1)
        self.assertEqual(eff.icon_style, "blue_cross")
        self.assertTrue(eff.dispellable)
        self.assertEqual(eff.format_remaining(), "10:00")
        self.assertEqual(mgr.total_damage_bonus(), 1)
        self.assertAlmostEqual(mgr.total_speed_multiplier(), 1.15, places=2)

        mgr.tick(0.25)
        mgr.tick(0.25)
        mgr.tick(0.25)
        mgr.tick(0.25)
        self.assertEqual(eff.format_remaining(), "9:59")
        # Re-casting Bless refreshes duration to 10:00 without stacking!
        eff_refreshed = mgr.apply_spell(bless, caster_name=cleric.name)
        self.assertEqual(len(mgr.active_list()), 1)
        self.assertAlmostEqual(eff_refreshed.remaining_s, 600.0, places=1)
        self.assertEqual(mgr.total_damage_bonus(), 1)
        self.assertTrue(mgr.dispel("apprentice_bless"))
        self.assertFalse(mgr.has("apprentice_bless"))

        # Regen ticks HP cleanly, and right-click buff cancellation removes buffs (never debuffs)
        regen_eff = mgr.apply_spell(ApprenticeRegen(), caster_name=cleric.name)
        self.assertFalse(regen_eff.is_debuff)
        self.assertTrue(regen_eff.can_cancel_by_click)
        total_regen = sum(mgr.tick(0.25)[0] for _ in range(18))
        self.assertGreaterEqual(total_regen, 1)
        cancelled = mgr.cancel_buff("apprentice_regen")
        self.assertIsNotNone(cancelled)
        self.assertEqual(cancelled.spell_id, "apprentice_regen")
        self.assertFalse(mgr.has("apprentice_regen"))

        # Debuffs cannot be cancelled by right-clicking their icon
        debuff_eff = mgr.apply_spell(bless, caster_name="Hexer", is_debuff=True)
        self.assertTrue(debuff_eff.is_debuff)
        self.assertFalse(debuff_eff.can_cancel_by_click)
        self.assertIsNone(mgr.cancel_buff("apprentice_bless"))
        self.assertTrue(mgr.has("apprentice_bless"))

        # 4. PlayerProfile persists moved HUD positions cleanly (and ignores malformed entries)
        prof = PlayerProfile()
        prof.hud_positions["health_bar"] = (0.42, -0.38)
        prof.hud_positions["chat"] = (-0.52, -0.22)
        prof.hud_positions["overworld_minimap"] = (0.15, -0.05)
        raw = prof.to_dict()
        raw["hud_positions"]["bad_entry"] = "not_a_pair"
        restored = PlayerProfile.from_dict(raw)
        self.assertEqual(restored.hud_positions["health_bar"], (0.42, -0.38))
        self.assertEqual(restored.hud_positions["chat"], (-0.52, -0.22))
        self.assertEqual(restored.hud_positions["overworld_minimap"], (0.15, -0.05))
        self.assertNotIn("bad_entry", restored.hud_positions)

    def test_monster_reaction_emergence_rules(self) -> None:
        """General MonsterReactionRule tuple schema & Mushroom Hollow Will-o'-Wisp -> Mushroom aggro rule."""
        from assets.combat import CombatController
        from assets.monsters import GlowMoth, Mushroom
        from core.emergence import (
            DEFAULT_MONSTER_REACTION_RULES,
            MonsterReactionRule,
            evaluate_monster_reactions,
        )

        # 1. Verify Mushroom Hollow rule tuple is registered in DEFAULT_MONSTER_REACTION_RULES
        self.assertTrue(
            any(
                r.as_tuple() == ("mushroom", "attacked", "glow_moth", "aggro", "sight_range", 1.0, "hollow")
                for r in DEFAULT_MONSTER_REACTION_RULES
            )
        )

        # 2. Attacking a Will-o'-Wisp aggros Mushrooms within sight_range (11.5u), not distant ones
        wisp = GlowMoth("wisp_1", 0.0, 1.4, temperament="passive", seed=1)
        near_shroom = Mushroom("mush_near", 6.0, 1.4, temperament="passive", seed=2)   # dist = 6.0 <= 11.5
        far_shroom = Mushroom("mush_far", 20.0, 1.4, temperament="passive", seed=3)    # dist = 20.0 > 11.5
        self.assertFalse(near_shroom.engaged)
        self.assertFalse(far_shroom.engaged)

        combat = CombatController()
        events = combat.try_attack(0.0, 0.0, 0.0, 0.0, [wisp, near_shroom, far_shroom], biome_id="hollow")
        self.assertFalse(wisp.alive)
        self.assertTrue(near_shroom.engaged)
        self.assertFalse(far_shroom.engaged)
        self.assertTrue(any(ev.kind == "alert" for ev in events))

        # 3. General schema also supports ongoing 'engaged_in_combat' peer triggers
        peer_rule = MonsterReactionRule(
            reactor_species="mushroom",
            trigger="engaged_in_combat",
            subject_species="mushroom",
            reaction="aggro",
            radius_mode="sight_range",
            radius_scale=1.0,
        )
        buddy = Mushroom("mush_buddy", 12.0, 1.4, temperament="passive", seed=4)  # dist to near_shroom = 6.0 <= 11.5
        self.assertFalse(buddy.engaged)
        hits = evaluate_monster_reactions(
            trigger="engaged_in_combat",
            subject=near_shroom,
            monsters=[near_shroom, buddy, far_shroom],
            rules=(peer_rule,),
        )
        self.assertEqual([r.id for r, _ in hits], ["mush_buddy"])
        self.assertTrue(buddy.engaged)
        self.assertFalse(far_shroom.engaged)

    def test_dark_forest_dynamics_and_fortress(self) -> None:
        """Dark Forest Forestmen, Crownwatch Escorts, horse flee/guard aggro, bear pack, & Hollow Tree Fortress interior."""
        from assets.combat import CombatController
        from assets.monsters import BrownBear, BrownHorse, CrownwatchGuard, Forestman, MONSTER_TYPES
        from core.emergence import EmergenceManager, evaluate_monster_reactions
        from world.fortress_data import (
            FORTRESS_CHEST_POS,
            FORTRESS_ENTRY_SPAWN,
            FORTRESS_NOTES_BOARD_POS,
            FortressWorldData,
        )
        from world.overworld_data import FORTRESS_EXTERIOR_CENTER

        # 1. Forestman & CrownwatchGuard registered and spawned in Dark Forest
        self.assertIn("forestman", MONSTER_TYPES)
        self.assertIn("crownwatch_guard", MONSTER_TYPES)
        df_species = {m.species_id for m in self.world.monsters if m.id.startswith("dark_forest_")}
        self.assertIn("forestman", df_species)
        self.assertIn("crownwatch_guard", df_species)

        # 2. Attacking a Brown Horse aggros nearby Crownwatch Escort & spooks other Brown Horses into fleeing
        horse1 = BrownHorse("h1", 0.0, 1.4, temperament="passive", seed=1)
        horse2 = BrownHorse("h2", 4.0, 1.4, temperament="passive", seed=2)
        guard = CrownwatchGuard("g1", 6.0, 1.4, temperament="passive", seed=3)
        combat = CombatController()
        combat.try_attack(0.0, 0.0, 0.0, 0.0, [horse1, horse2, guard], biome_id="dark_forest")
        self.assertTrue(guard.engaged)
        self.assertGreater(horse2.flee_timer, 0.0)

        # 3. Fighting a Brown Bear pulls nearby Brown Bear via engaged_in_combat rule
        bear1 = BrownBear("b1", 0.0, 0.0, temperament="passive", seed=4)
        bear2 = BrownBear("b2", 6.0, 0.0, temperament="passive", seed=5)
        bear1.engaged = True
        hits = evaluate_monster_reactions(
            trigger="engaged_in_combat",
            subject=bear1,
            monsters=[bear1, bear2],
            biome_id="dark_forest",
        )
        self.assertEqual([r.id for r, _ in hits], ["b2"])
        self.assertTrue(bear2.engaged)

        # 4. Attacking a Forestman rallies nearby Forestman
        fm1 = Forestman("fm1", 0.0, 1.4, temperament="passive", seed=6)
        fm2 = Forestman("fm2", 5.0, 1.4, temperament="passive", seed=7)
        combat2 = CombatController()
        combat2.try_attack(0.0, 0.0, 0.0, 0.0, [fm1, fm2], biome_id="dark_forest")
        self.assertTrue(fm2.engaged)

        # 5. Enterable Hollow Tree Fortress exterior landmark + interior chest & dynamic explorer notes
        fx, fz = FORTRESS_EXTERIOR_CENTER
        self.assertTrue(self.world.is_near_fortress_entrance(fx, fz - 1.5))
        self.assertTrue(any(lm.id == "dark_forest_fortress" and lm.kind == "building" for lm in self.world.landmarks))
        fort = FortressWorldData()
        self.assertTrue(fort.is_near_chest(*FORTRESS_CHEST_POS))
        self.assertTrue(fort.is_near_notes_board(*FORTRESS_NOTES_BOARD_POS))
        self.assertTrue(fort.is_near_exit(*fort.exit_pos))
        self.assertEqual(len(fort.camera_bounds_for_pos(FORTRESS_ENTRY_SPAWN[0], 0.0, FORTRESS_ENTRY_SPAWN[1])), 5)

        em = EmergenceManager(seed=42)
        notes = em.generate_fortress_explorer_notes()
        self.assertEqual(len(notes), 3)
        self.assertTrue(all(len(a) > 0 and len(t) > 0 and len(b) > 0 for a, t, b in notes))

    def test_decoupled_interactions_modals_and_zones(self) -> None:
        """Headless verification of core.interactions, ui.modal_manager, and core.zone_manager."""
        from core.interactions import resolve_contextual_interaction
        from core.zone_manager import ZoneRegistry, ZoneSpec
        from ui.modal_manager import ModalManager
        from world.fortress_data import FORTRESS_CHEST_POS, FORTRESS_NOTES_BOARD_POS, FortressWorldData
        from world.overworld_data import FORTRESS_EXTERIOR_CENTER, TEMPLE_EXTERIOR_CENTER

        # 1. Unified contextual interaction resolver (overworld & interior)
        tx, tz = TEMPLE_EXTERIOR_CENTER
        ix_temple = resolve_contextual_interaction(
            zone="overworld",
            px=tx + 2.6,
            py=0.0,
            pz=tz,
            facing_deg=0.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix_temple)
        self.assertEqual(ix_temple.kind, "enter_zone")
        self.assertEqual(ix_temple.target, "temple")

        fx, fz = FORTRESS_EXTERIOR_CENTER
        ix_fort = resolve_contextual_interaction(
            zone="overworld",
            px=fx,
            py=0.0,
            pz=fz - 1.5,
            facing_deg=0.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix_fort)
        self.assertEqual(ix_fort.kind, "enter_zone")
        self.assertEqual(ix_fort.target, "fortress")

        fort = FortressWorldData()
        ix_chest = resolve_contextual_interaction(
            zone="fortress",
            px=FORTRESS_CHEST_POS[0],
            py=0.0,
            pz=FORTRESS_CHEST_POS[1],
            facing_deg=0.0,
            world_data=self.world,
            fortress_data=fort,
        )
        self.assertIsNotNone(ix_chest)
        self.assertEqual(ix_chest.kind, "fortress_chest")

        ix_notes = resolve_contextual_interaction(
            zone="fortress",
            px=FORTRESS_NOTES_BOARD_POS[0],
            py=0.0,
            pz=FORTRESS_NOTES_BOARD_POS[1],
            facing_deg=0.0,
            world_data=self.world,
            fortress_data=fort,
        )
        self.assertIsNotNone(ix_notes)
        self.assertEqual(ix_notes.kind, "fortress_notes")

        # 2. ModalManager centralized gating & zone-exit cleanup
        class _DummyModal:
            def __init__(self) -> None:
                self.is_open = False

            def close(self) -> None:
                self.is_open = False

        mm = ModalManager()
        m_zone = _DummyModal()
        m_persist = _DummyModal()
        mm.register("zone_m", m_zone, close_on_zone_change=True)
        mm.register("persist_m", m_persist, close_on_zone_change=False)
        self.assertFalse(mm.blocks_movement())
        m_zone.is_open = True
        m_persist.is_open = True
        self.assertTrue(mm.blocks_movement())
        self.assertTrue(mm.blocks_hint())
        mm.close_zone_modals()
        self.assertFalse(m_zone.is_open)
        self.assertTrue(m_persist.is_open)

        # 3. ZoneRegistry active_world, is_safe_zone, and exclusive scene activation
        class _DummyScene:
            def __init__(self) -> None:
                self.active = False

            def set_active(self, flag: bool) -> None:
                self.active = flag

        zr = ZoneRegistry()
        s_ow, s_fort = _DummyScene(), _DummyScene()
        zr.register(ZoneSpec("overworld", self.world, s_ow, is_safe_zone=False))
        zr.register(ZoneSpec("fortress", fort, s_fort, is_safe_zone=True))
        self.assertFalse(zr.is_safe_zone("overworld"))
        self.assertTrue(zr.is_safe_zone("fortress"))
        self.assertIs(zr.active_world("fortress"), fort)
        zr.set_only_active_scene("fortress")
        self.assertFalse(s_ow.active)
        self.assertTrue(s_fort.active)

        # 4. Forsaken Chapel roguelike dungeon in Dark Forest (25 rooms, 0 combat monsters, enterable tomb landmark)
        from world.overworld_data import CHAPEL_EXTERIOR_CENTER
        from world.tomb_dungeon import TombDungeon

        ch_x, ch_z = CHAPEL_EXTERIOR_CENTER
        self.assertTrue(self.world.is_near_chapel_entrance(ch_x + 2.8, ch_z))
        self.assertTrue(any(lm.id == "dark_forest_chapel" and lm.kind == "tomb" for lm in self.world.landmarks))
        ix_chapel = resolve_contextual_interaction(
            zone="overworld",
            px=ch_x + 2.8,
            py=0.0,
            pz=ch_z,
            facing_deg=0.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix_chapel)
        self.assertEqual(ix_chapel.kind, "enter_dungeon")
        self.assertEqual(ix_chapel.target, "forsaken_chapel")

        chapel = TombDungeon.generate(num_rooms=25, seed=777, theme="forsaken_chapel")
        self.assertEqual(chapel.display_name, "Forsaken Chapel")
        self.assertEqual(len(chapel.rooms), 25)
        combat_mobs = [m for r in chapel.rooms for m in r.monsters if m.species_id != "loot_chest"]
        self.assertGreater(len(combat_mobs), 0)
        chapel_roster = ("acolyte", "hierophant", "censer_bearer", "brimstone_imp", "soot_imp", "seer", "chapel_guardian", "church_mouse", "candelabra_wraith", "sconce_crawler")
        self.assertTrue(all(m.species_id in chapel_roster for m in combat_mobs))
        # Brimstone Imps, Seers, and Chapel Guardians are at most 1 per room; across a couple seeds all Forsaken Chapel species appear
        all_species_multi = {m.species_id for m in combat_mobs}
        for extra_seed in (778, 779):
            c2 = TombDungeon.generate(num_rooms=25, seed=extra_seed, theme="forsaken_chapel")
            for r in c2.rooms:
                self.assertLessEqual(sum(1 for m in r.monsters if m.species_id == "brimstone_imp"), 1)
                self.assertLessEqual(sum(1 for m in r.monsters if m.species_id == "seer"), 1)
                self.assertLessEqual(sum(1 for m in r.monsters if m.species_id == "chapel_guardian"), 1)
                for m in r.monsters:
                    if m.species_id != "loot_chest":
                        all_species_multi.add(m.species_id)
        self.assertEqual(all_species_multi, set(chapel_roster))
        from assets.monsters import Beast, ChapelGuardian

        cg = ChapelGuardian("cg_probe", 0.0, 0.0, seed=1)
        self.assertIsInstance(cg, Beast)
        self.assertEqual(cg.family, "beast")
        self.assertFalse(cg.can_cast_magic)
        self.assertEqual(cg.weapon.id, "great_axe")
        for r in chapel.rooms:
            imp_count = sum(1 for m in r.monsters if m.species_id == "brimstone_imp")
            self.assertLessEqual(imp_count, 1)

        # 5. Acolyte, Hierophant, Censer-Bearer (Undead) & Brimstone Imp, Soot Imp, Seer (Fiend) taxonomy & spells
        from assets.monsters import Acolyte, BrimstoneImp, CenserBearer, Fiend, Hierophant, Seer, SootImp, Undead

        aco = next(m for m in combat_mobs if isinstance(m, Acolyte))
        hie = next(m for m in combat_mobs if isinstance(m, Hierophant))
        cen = next(m for m in combat_mobs if isinstance(m, CenserBearer))
        imp = next(m for m in combat_mobs if isinstance(m, BrimstoneImp))
        from assets.monsters import Humanoid as _Hum

        self.assertIsInstance(aco, _Hum)
        self.assertEqual(aco.family, "humanoid")
        self.assertIsNone(getattr(aco, "weapon", None))
        self.assertEqual(aco.spell_slot.attack.id, "adept_magic_bolt")
        self.assertEqual(aco.spell_slot.max_uses, 12)
        self.assertEqual(aco.ward_spell.id, "adept_ward_shadow")
        self.assertEqual(aco.ward_slot.max_uses, 4)
        # Casting Adept's Ward: Shadow when engaged consumes 1 charge and applies shadow ward
        aco.engaged = True
        ward_casts = aco.try_cast_ward(0.05, [aco])
        self.assertEqual(len(ward_casts), 1)
        self.assertEqual(aco.ward_slot.uses_remaining, 3)
        self.assertTrue(aco.is_shadow_warded)

        # Hierophant: upright black-and-gold Humanoid, no offensive spells/weapons, 10x Adept's Fervor (others only!)
        self.assertIsInstance(hie, _Hum)
        self.assertEqual(hie.family, "humanoid")
        self.assertIsNone(getattr(hie, "weapon", None))
        self.assertIsNone(getattr(hie, "spell_slot", None))
        self.assertEqual(hie.attack_damage, 0)
        self.assertEqual(hie.fervor_spell.id, "adept_fervor")
        self.assertEqual(hie.fervor_slot.max_uses, 10)
        # Alone in a room -> never casts Fervor on itself
        self.assertEqual(hie.try_cast_fervor(0.05, [hie]), [])
        self.assertFalse(hie.is_fervor_inspired)
        self.assertEqual(hie.fervor_slot.uses_remaining, 10)
        # With an Acolyte in the same room -> inspires the Acolyte for 60s and consumes 1 charge
        aco.x, aco.z = hie.x + 2.0, hie.z
        fervor_casts = hie.try_cast_fervor(0.05, [hie, aco])
        self.assertEqual(len(fervor_casts), 1)
        self.assertIs(fervor_casts[0][1], aco)
        self.assertTrue(aco.is_fervor_inspired)
        self.assertAlmostEqual(aco.fervor_timer, 60.0, places=1)
        self.assertFalse(hie.is_fervor_inspired)
        self.assertEqual(hie.fervor_slot.uses_remaining, 9)
        # With allies alive, Hierophant stands back (does not charge into melee); when alone, it flees from the player!
        from world.tomb_dungeon import TombRoomWorldData

        chapel_w = TombRoomWorldData(chapel.rooms[0])
        hie.x, hie.z = 0.0, 0.0
        aco.x, aco.z = 2.0, 0.0
        hie.try_cast_fervor(0.05, [hie, aco])
        hie.update_ai(0.05, 8.0, 0.0, chapel_w, player_alive=True)
        self.assertFalse(hie.engaged)
        self.assertAlmostEqual(hie.x, 0.0, places=2)
        # Now alone (no allies left): instead of running away, kneels in place facing the player & begs for mercy!
        hie.try_cast_fervor(0.05, [hie])
        for _ in range(10):
            hie.update_ai(0.05, 4.0, 0.0, chapel_w, player_alive=True)
        self.assertAlmostEqual(hie.x, 0.0, places=2)
        self.assertGreater(hie.kneel_progress, 0.9)
        self.assertFalse(hie.engaged)

        # Censer-Bearer: hooded Humanoid melee bruiser wielding chained censer flail
        self.assertIsInstance(cen, _Hum)
        self.assertEqual(cen.family, "humanoid")
        self.assertEqual(cen.attack_damage, 3)
        self.assertAlmostEqual(cen.attack_range, 2.65, places=2)

        # Brimstone Imp: Monster -> Fiend taxonomy, always aggressive, 10x Apprentice's Magic Bolt
        self.assertIsInstance(imp, Fiend)
        self.assertEqual(imp.family, "fiend")
        self.assertEqual(imp.spell_slot.attack.id, "apprentice_magic_bolt")
        self.assertEqual(imp.spell_slot.max_uses, 10)
        imp_probe = BrimstoneImp("imp_probe", 0.0, 0.0, temperament="passive", seed=9)
        self.assertEqual(imp_probe.temperament, "aggressive")
        imp_probe.update_ai(0.05, 5.0, 0.0, self.world, player_alive=True)
        fired = imp_probe.pop_projectiles()
        self.assertEqual(len(fired), 1)
        self.assertEqual(imp_probe.spell_slot.uses_remaining, 9)

        # Soot Imp: playful jet-black Fiend, no spells, nips in melee then darts away in zig-zags
        soot = SootImp("soot_probe", 0.0, 0.0, temperament="passive", seed=11)
        self.assertIsInstance(soot, Fiend)
        self.assertEqual(soot.family, "fiend")
        self.assertFalse(soot.can_cast_magic)
        self.assertIsNone(getattr(soot, "spell_slot", None))
        dmg_nip = soot.update_ai(0.05, 1.0, 0.0, self.world, player_alive=True)
        self.assertEqual(dmg_nip, 1)
        self.assertTrue(soot.is_darting_away)

        # Seer: floating bulbous veiny Fiend, 15x Adept's Bolt (yellow downward sky-strike onto others, never self)
        seer = Seer("seer_probe", 0.0, 0.0, seed=13)
        self.assertIsInstance(seer, Fiend)
        self.assertEqual(seer.family, "fiend")
        self.assertEqual(seer.spell_slot.attack.id, "adept_bolt")
        self.assertEqual(seer.spell_slot.max_uses, 15)
        self.assertIsNone(seer.spell_slot.recharge_seconds)
        seer.update_ai(0.05, 6.0, 0.0, self.world, player_alive=True)
        bolts = seer.pop_projectiles()
        self.assertEqual(len(bolts), 1)
        self.assertEqual(bolts[0].spell_id, "adept_bolt")
        self.assertLess(bolts[0].vy, 0.0)
        self.assertAlmostEqual(bolts[0].x, 6.0, places=2)
        self.assertGreater(bolts[0].y, 4.0)
        self.assertEqual(seer.spell_slot.uses_remaining, 14)

        # None of the 6 Forsaken Chapel denizens spawn in the overworld
        self.assertFalse(any(m.species_id in chapel_roster for m in self.world.monsters))

    def test_grand_merchant_faire_and_weapon_shop(self) -> None:
        from core.currency import Currency
        from core.interactions import resolve_contextual_interaction
        from core.inventory import Inventory, InventoryItem
        from ui.merchant_shop_ui import get_weapon_merchant_stock, purchase_merchant_item
        from world.overworld_data import CROWNWATCH_CENTER, DARK_FOREST_CENTER, FAIRE_CENTER, sample_terrain_height

        # 1. Faire lies cleanly between Dark Forest and Crownwatch on level dry meadow terrain
        fx, fz = FAIRE_CENTER
        self.assertGreater(fx, DARK_FOREST_CENTER[0])
        self.assertLess(fx, CROWNWATCH_CENTER[0])
        h_center = float(sample_terrain_height(fx, fz))
        self.assertAlmostEqual(h_center, 0.62, delta=0.05)
        _, in_water = self.world.sample_ground(fx, fz)
        self.assertFalse(in_water)
        self.assertTrue(any(lm.id == "crownwatch_faire" for lm in self.world.landmarks))

        # 2. Faire merchants are present, with Master Garrick as the Weapons Merchant
        merchants = {npc.npc_id: npc for npc in self.world.overworld_npcs}
        self.assertIn("merchant_garrick", merchants)
        garrick = merchants["merchant_garrick"]
        self.assertEqual(garrick.role, "merchant")
        self.assertEqual(garrick.shop_id, "faire_weapons")
        self.assertGreaterEqual(len(merchants), 4)

        # 3. Standing in front of Master Garrick's counter resolves contextual interaction to overworld_npc
        ix = resolve_contextual_interaction(
            zone="overworld",
            px=garrick.x,
            py=garrick.y,
            pz=garrick.z - 2.2,
            facing_deg=0.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "overworld_npc")
        self.assertIs(ix.target, garrick)

        # 4. Weapons Merchant stocks ONLY defined swords (no pickaxe, no fishing rod)
        stock = get_weapon_merchant_stock()
        stock_ids = {it.item_id for it in stock}
        expected_swords = {
            "short_sword",
            "estoc",
            "falchion",
            "tulwar",
            "shamshir",
            "longsword",
            "claymore",
            "zweihander",
            "tundra_gothic_axe",
            "twin_daggers",
            "singing_steel_blade",
            "rune_etched_longsword",
            "starforged_claymore",
        }
        self.assertEqual(stock_ids, expected_swords)
        self.assertNotIn("pickaxe", stock_ids)
        self.assertNotIn("fishing_rod", stock_ids)

        # 5. Purchase validation: affordable purchase deducts coin and adds a copy to player inventory
        inv = Inventory()
        cur = Currency(total_copper=100)
        longsword = next(it for it in stock if it.item_id == "longsword")
        ok, msg = purchase_merchant_item(longsword, inv, cur)
        self.assertTrue(ok, msg)
        self.assertEqual(cur.total_copper, 100 - longsword.value_copper)
        self.assertTrue(any((s := inv.get_slot(i)) is not None and s.item_id == "longsword" for i in range(inv.capacity)))

        # 6. Insufficient funds rejected cleanly
        zweihander = next(it for it in stock if it.item_id == "zweihander")
        ok_poor, msg_poor = purchase_merchant_item(zweihander, inv, cur)
        self.assertFalse(ok_poor)
        self.assertIn("Not enough coin", msg_poor)

        # 7. Full backpack rejected cleanly without deducting coin
        full_inv = Inventory()
        for i in range(full_inv.capacity):
            full_inv.add_item(InventoryItem(item_id=f"filler_{i}", name=f"Filler {i}"))
        rich = Currency(total_copper=500)
        ok_full, msg_full = purchase_merchant_item(longsword, full_inv, rich)
        self.assertFalse(ok_full)
        self.assertIn("full", msg_full.lower())
        self.assertEqual(rich.total_copper, 500)

        # 8. NPC purses: Garrick starts with 100 silver (10,000c); buying credits his purse; selling deducts from his purse
        from assets.professions.core import PlayerProfile
        from assets.weapons import weapon_from_inventory_item
        from core.currency import COPPER_PER_SILVER
        from core.inventory import default_starter_inventory
        from ui.merchant_shop_ui import sell_item_to_merchant

        self.assertEqual(garrick.purse.total_copper, 100 * COPPER_PER_SILVER)
        m_purse = Currency(total_copper=100 * COPPER_PER_SILVER)
        p_cur = Currency(total_copper=200)
        p_inv = default_starter_inventory()
        estoc = next(it for it in stock if it.item_id == "estoc")
        ok_buy, _ = purchase_merchant_item(estoc, p_inv, p_cur, merchant_purse=m_purse)
        self.assertTrue(ok_buy)
        self.assertEqual(m_purse.total_copper, 100 * COPPER_PER_SILVER + estoc.value_copper)

        # Sell the purchased Estoc back to Garrick
        estoc_slot = next(i for i in range(p_inv.capacity) if (s := p_inv.get_slot(i)) is not None and s.item_id == "estoc")
        ok_sell, sell_msg, sold_item = sell_item_to_merchant(estoc_slot, p_inv, p_cur, m_purse, merchant_name="Master Garrick")
        self.assertTrue(ok_sell, sell_msg)
        self.assertEqual(sold_item.item_id, "estoc")
        self.assertEqual(m_purse.total_copper, 100 * COPPER_PER_SILVER)
        self.assertEqual(p_cur.total_copper, 200)
        self.assertIsNone(p_inv.get_slot(estoc_slot))

        # Reject sale if merchant purse lacks enough coin
        broke_purse = Currency(total_copper=10)
        ok_broke, broke_msg, _ = sell_item_to_merchant(0, p_inv, p_cur, broke_purse, merchant_name="Master Garrick")
        self.assertFalse(ok_broke)
        self.assertIn("enough coin", broke_msg.lower())
        self.assertIsNotNone(p_inv.get_slot(0))

        # 9. Equipping items across categories (Weapons, Armor, Trinkets, Profession tools)
        eq_inv = default_starter_inventory()
        self.assertEqual(eq_inv.get_equipped("weapon").item_id, "short_sword")
        self.assertEqual(eq_inv.get_equipped("profession", "pickaxe").item_id, "pickaxe")
        self.assertEqual(eq_inv.get_equipped("profession", "fishing_rod").item_id, "fishing_rod")

        # Equipping Estoc replaces Short Sword (Short Sword stays in inventory unequipped)
        estoc_idx = eq_inv.add_item(InventoryItem.from_dict(estoc.to_dict()))
        ok_eq, _ = eq_inv.equip_slot(estoc_idx)
        self.assertTrue(ok_eq)
        self.assertEqual(eq_inv.get_equipped("weapon").item_id, "estoc")
        self.assertFalse(eq_inv.get_slot(0).equipped)
        self.assertTrue(eq_inv.get_slot(estoc_idx).equipped)
        wpn = weapon_from_inventory_item(eq_inv.get_equipped("weapon"))
        self.assertEqual(wpn.id, "estoc")
        self.assertEqual((wpn.min_damage, wpn.max_damage), (3, 6))

        # Equipping Armor & Trinket slots independently + replacing Armor
        r1 = eq_inv.add_item(InventoryItem(item_id="robe_1", name="Linen Robe", category="armor", subtype="robe"))
        r2 = eq_inv.add_item(InventoryItem(item_id="robe_2", name="Silk Robe", category="armor", subtype="robe"))
        t1 = eq_inv.add_item(InventoryItem(item_id="neck_1", name="Amber Pendant", category="trinket", subtype="necklace"))
        eq_inv.equip_slot(r1)
        eq_inv.equip_slot(t1)
        self.assertEqual(eq_inv.get_equipped("armor").item_id, "robe_1")
        self.assertEqual(eq_inv.get_equipped("trinket").item_id, "neck_1")
        eq_inv.equip_slot(r2)
        self.assertEqual(eq_inv.get_equipped("armor").item_id, "robe_2")
        self.assertFalse(eq_inv.get_slot(r1).equipped)
        self.assertEqual(eq_inv.get_equipped("weapon").item_id, "estoc")

        # Equipping a new Pickaxe replaces Pickaxe without unequipping Fishing Rod
        pk2 = eq_inv.add_item(InventoryItem(item_id="steel_pick", name="Steel Pickaxe", category="profession", subtype="pickaxe"))
        eq_inv.equip_slot(pk2)
        self.assertEqual(eq_inv.get_equipped("profession", "pickaxe").item_id, "steel_pick")
        self.assertEqual(eq_inv.get_equipped("profession", "fishing_rod").item_id, "fishing_rod")

        # Save/load round-trip preserves equipped flags and npc_purses
        prof = PlayerProfile(inventory=eq_inv, npc_purses={"merchant_garrick": 9850})
        loaded = PlayerProfile.from_dict(prof.to_dict())
        self.assertEqual(loaded.npc_purses["merchant_garrick"], 9850)
        self.assertEqual(loaded.inventory.get_equipped("weapon").item_id, "estoc")
        self.assertEqual(loaded.inventory.get_equipped("profession", "pickaxe").item_id, "steel_pick")

        # 10. CombatController unarmed/equipped state & sheath rules + Armor visual styles
        from assets.combat import CombatController
        from core.player import ARMOR_VISUAL_STYLES

        ctrl = CombatController()
        self.assertTrue(ctrl.has_weapon_equipped)
        self.assertTrue(ctrl.is_weapon_visibly_drawn)
        # Unequipping weapon hides weapon visually and prevents drawing an empty hand
        ctrl.set_equipped_weapon(None)
        self.assertFalse(ctrl.has_weapon_equipped)
        self.assertFalse(ctrl.is_weapon_visibly_drawn)
        self.assertFalse(ctrl.toggle_sheath())
        # Equipping Zweihander restores drawn state and sheath/unsheath toggling
        zwei = weapon_from_inventory_item(next(it for it in stock if it.item_id == "zweihander"))
        ctrl.set_equipped_weapon(zwei)
        self.assertTrue(ctrl.has_weapon_equipped)
        self.assertEqual(ctrl.weapon.id, "zweihander")
        self.assertTrue(ctrl.toggle_sheath())
        self.assertTrue(ctrl.is_weapon_visibly_drawn)
        self.assertFalse(ctrl.toggle_sheath())
        self.assertFalse(ctrl.is_weapon_visibly_drawn)
        # Extensible armor visual registry covers future armor subtypes
        for sub in ("robe", "tunic", "mail", "plate"):
            self.assertIn(sub, ARMOR_VISUAL_STYLES)

        # 11. Two-handed vs one-handed weapons & shield mutual-exclusion rules
        from assets.items import ITEM_CATALOG

        two_handed_ids = {
            iid for iid, it in ITEM_CATALOG.items() if it.category == "weapon" and getattr(it, "is_two_handed", False)
        }
        self.assertEqual(two_handed_ids, {"zweihander", "tundra_gothic_axe", "twin_daggers"})
        self.assertTrue(zwei.two_handed)
        self.assertFalse(weapon_from_inventory_item(longsword).two_handed)
        self.assertFalse(weapon_from_inventory_item(estoc).two_handed)

        # Shield pairs cleanly with a one-handed sword, but unequips / is unequipped by Zweihander
        sh_inv = default_starter_inventory()
        sh_idx = sh_inv.add_item(InventoryItem(item_id="iron_shield", name="Iron Shield", category="shield", subtype="shield"))
        zwei_idx = sh_inv.add_item(InventoryItem.from_dict(zweihander.to_dict()))
        ok_sh, _ = sh_inv.equip_slot(sh_idx)
        self.assertTrue(ok_sh)
        self.assertEqual(sh_inv.get_equipped("weapon").item_id, "short_sword")
        self.assertEqual(sh_inv.get_equipped("offhand").item_id, "iron_shield")
        # Equipping Zweihander automatically unequips the shield
        ok_zw, zw_msg = sh_inv.equip_slot(zwei_idx)
        self.assertTrue(ok_zw)
        self.assertIn("two-handed", zw_msg.lower())
        self.assertEqual(sh_inv.get_equipped("weapon").item_id, "zweihander")
        self.assertIsNone(sh_inv.get_equipped("offhand"))
        # Equipping the shield back automatically unequips Zweihander
        ok_sh2, sh2_msg = sh_inv.equip_slot(sh_idx)
        self.assertTrue(ok_sh2)
        self.assertIn("two-handed", sh2_msg.lower())
        self.assertEqual(sh_inv.get_equipped("offhand").item_id, "iron_shield")
        self.assertIsNone(sh_inv.get_equipped("weapon"))

    def test_common_medieval_armor_ecosystem(self) -> None:
        import json
        from collections import Counter
        from pathlib import Path
        from assets.items import ARMOR_CATALOG, ITEM_CATALOG, ItemRarity, make_inventory_item
        from core.inventory import default_starter_inventory

        # 1. Exactly 80 common non-magic armor pieces: 10 each across all 8 categories
        self.assertEqual(len(ARMOR_CATALOG), 80)
        by_sub = Counter(it.subtype for it in ARMOR_CATALOG.values())
        expected_subs = (
            "caster_helm",
            "caster_chest",
            "leather_helm",
            "leather_chest",
            "leather_legs",
            "fighter_helm",
            "fighter_chest",
            "fighter_legs",
        )
        for sub in expected_subs:
            self.assertEqual(by_sub[sub], 10, f"Expected 10 items in {sub}, got {by_sub[sub]}")
            group = [it for it in ARMOR_CATALOG.values() if it.subtype == sub]
            # Every piece is Common, non-magic, and spans a value & armor spectrum with distinct traits
            for it in group:
                self.assertEqual(it.rarity, ItemRarity.COMMON)
                self.assertEqual(it.category, "armor")
                self.assertGreater(it.value_copper, 0)
                self.assertGreater(it.defense, 0)
                self.assertIn("Trait", it.stats)
            vals = [it.value_copper for it in group]
            defs = [it.defense for it in group]
            self.assertEqual(vals, sorted(vals), f"{sub} values should form an ascending spectrum")
            self.assertEqual(defs, sorted(defs), f"{sub} defense should form an ascending spectrum")
            self.assertEqual(len({it.stats["Trait"] for it in group}), 10, f"{sub} traits should motivate choice")

        # 2. Head, Chest, and Legs equip slots work independently in Inventory
        inv = default_starter_inventory()
        h1 = inv.add_item(make_inventory_item("novice_cloth_hood"))
        h2 = inv.add_item(make_inventory_item("gothic_sallet"))
        c1 = inv.add_item(make_inventory_item("padded_gambeson"))
        l1 = inv.add_item(make_inventory_item("hinged_steel_greaves"))
        inv.equip_slot(h1)
        inv.equip_slot(c1)
        inv.equip_slot(l1)
        self.assertEqual(inv.get_equipped("armor", "head").item_id, "novice_cloth_hood")
        self.assertEqual(inv.get_equipped("armor", "chest").item_id, "padded_gambeson")
        self.assertEqual(inv.get_equipped("armor", "legs").item_id, "hinged_steel_greaves")
        # Swapping helmet replaces only head, leaving chest and legs equipped
        inv.equip_slot(h2)
        self.assertEqual(inv.get_equipped("armor", "head").item_id, "gothic_sallet")
        self.assertFalse(inv.get_slot(h1).equipped)
        self.assertEqual(inv.get_equipped("armor", "chest").item_id, "padded_gambeson")
        self.assertEqual(inv.get_equipped("armor", "legs").item_id, "hinged_steel_greaves")

        # 3. Wiki data.json exports all 156 items with valid humanoid 3D armor models
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        self.assertEqual(len(wiki_data["items"]), len(ITEM_CATALOG))
        self.assertEqual(len(wiki_data["items"]), 160)
        armor_wiki = [it for it in wiki_data["items"] if it["category"] == "armor"]
        self.assertEqual(len(armor_wiki), 105)
        for it in armor_wiki:
            self.assertGreaterEqual(it["part_count"], 5, f"Armor {it['id']} missing 3D model parts!")

        # 4. Toren is the Faire's Armor Vendor selling all 80 armors with 4-page vendor pagination (25/page)
        from core.currency import COPPER_PER_SILVER, Currency
        from core.interactions import resolve_contextual_interaction
        from ui.merchant_shop_ui import (
            get_merchant_stock,
            paginate_merchant_stock,
            purchase_merchant_item,
        )

        by_npc_id = {npc.npc_id: npc for npc in self.world.overworld_npcs}
        toren = by_npc_id["merchant_toren"]
        self.assertEqual(toren.title, "Armor Merchant")
        self.assertEqual(toren.shop_id, "faire_armor")
        self.assertEqual(toren.purse.total_copper, 150 * COPPER_PER_SILVER)

        ix_toren = resolve_contextual_interaction(
            zone="overworld",
            px=toren.x,
            py=toren.y,
            pz=toren.z - 2.2,
            facing_deg=0.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix_toren)
        self.assertEqual(ix_toren.kind, "overworld_npc")
        self.assertIs(ix_toren.target, toren)

        armor_stock = get_merchant_stock("faire_armor")
        self.assertEqual(len(armor_stock), 105)
        self.assertTrue(set(ARMOR_CATALOG.keys()).issubset({it.item_id for it in armor_stock}))
        self.assertEqual(len(get_merchant_stock("faire_weapons")), 13)

        # Pagination slices 105 items into 5 pages: 25, 25, 25, 25, 5 (with clamping)
        p0, c0, tot = paginate_merchant_stock(armor_stock, 0)
        p1, c1, _ = paginate_merchant_stock(armor_stock, 1)
        p2, c2, _ = paginate_merchant_stock(armor_stock, 2)
        p3, c3, _ = paginate_merchant_stock(armor_stock, 3)
        p4, c4, _ = paginate_merchant_stock(armor_stock, 4)
        p_over, c_over, _ = paginate_merchant_stock(armor_stock, 99)
        self.assertEqual((tot, c0, c1, c2, c3, c4, c_over), (5, 0, 1, 2, 3, 4, 4))
        self.assertEqual([len(p0), len(p1), len(p2), len(p3), len(p4), len(p_over)], [25, 25, 25, 25, 5, 5])
        # Weapon stock (8 items) stays single-page
        _, _, w_tot = paginate_merchant_stock(get_merchant_stock("faire_weapons"), 0)
        self.assertEqual(w_tot, 1)

        # Buying an armor piece from Toren credits Toren's purse and adds it to player inventory
        t_purse = Currency(total_copper=toren.purse.total_copper)
        buyer_cur = Currency(total_copper=300)
        buyer_inv = default_starter_inventory()
        sallet = next(it for it in armor_stock if it.item_id == "gothic_sallet")
        ok_b, _ = purchase_merchant_item(sallet, buyer_inv, buyer_cur, merchant_purse=t_purse)
        self.assertTrue(ok_b)
        self.assertEqual(t_purse.total_copper, toren.purse.total_copper + sallet.value_copper)
        self.assertEqual(buyer_cur.total_copper, 300 - sallet.value_copper)

        # 5. Three passive grazing horses spawn across the path from Garrick & Toren with varied coats & manes
        from assets.monsters.horse import HORSE_COAT_PALETTES

        faire_horses = [m for m in self.world.monsters if m.id.startswith("faire_horse_")]
        self.assertEqual(len(faire_horses), 3)
        for fh in faire_horses:
            self.assertEqual(fh.species_id, "brown_horse")
            self.assertEqual(fh.temperament, "passive")
            self.assertIn(fh.coat_variant, HORSE_COAT_PALETTES)
        self.assertEqual(len({fh.coat_variant for fh in faire_horses}), 3)
        self.assertEqual(len({HORSE_COAT_PALETTES[fh.coat_variant][4] for fh in faire_horses}), 3)

    def test_trinket_vendor_necklaces_and_charms(self) -> None:
        import json
        from pathlib import Path
        from assets.items import ITEM_CATALOG, TRINKET_CATALOG, ItemRarity, make_inventory_item
        from core.currency import COPPER_PER_SILVER, Currency
        from core.interactions import resolve_contextual_interaction
        from core.inventory import default_starter_inventory
        from ui.merchant_shop_ui import get_merchant_stock, paginate_merchant_stock, purchase_merchant_item

        # 1. 20 Common trinkets: 10 Necklaces + 10 Charms
        self.assertEqual(len(TRINKET_CATALOG), 20)
        necklaces = [it for it in TRINKET_CATALOG.values() if it.subtype == "necklace"]
        charms = [it for it in TRINKET_CATALOG.values() if it.subtype == "charm"]
        self.assertEqual(len(necklaces), 10)
        self.assertEqual(len(charms), 10)
        for it in TRINKET_CATALOG.values():
            self.assertEqual(it.category, "trinket")
            self.assertEqual(it.rarity, ItemRarity.COMMON)
            self.assertGreater(it.value_copper, 0)

        # 2. Player can equip 1 Necklace AND 1 Charm independently; equipping another of the same subtype replaces it
        inv = default_starter_inventory()
        n1 = inv.add_item(make_inventory_item("cobalt_nazar_pendant"))
        n2 = inv.add_item(make_inventory_item("solomon_seal_pendant"))
        c1 = inv.add_item(make_inventory_item("pocket_iron_horseshoe"))
        c2 = inv.add_item(make_inventory_item("pocket_lodestone"))
        inv.equip_slot(n1)
        inv.equip_slot(c1)
        self.assertEqual(inv.get_equipped("trinket", "necklace").item_id, "cobalt_nazar_pendant")
        self.assertEqual(inv.get_equipped("trinket", "charm").item_id, "pocket_iron_horseshoe")
        # Equipping a second necklace replaces only the necklace, leaving the charm equipped
        inv.equip_slot(n2)
        self.assertEqual(inv.get_equipped("trinket", "necklace").item_id, "solomon_seal_pendant")
        self.assertFalse(inv.get_slot(n1).equipped)
        self.assertEqual(inv.get_equipped("trinket", "charm").item_id, "pocket_iron_horseshoe")
        # Equipping a second charm replaces only the charm, leaving the necklace equipped
        inv.equip_slot(c2)
        self.assertEqual(inv.get_equipped("trinket", "charm").item_id, "pocket_lodestone")
        self.assertFalse(inv.get_slot(c1).equipped)
        self.assertEqual(inv.get_equipped("trinket", "necklace").item_id, "solomon_seal_pendant")

        # 3. Vespera is positioned next to Mireille with shop_id="faire_trinkets" and sells all 20 trinkets
        by_id = {npc.npc_id: npc for npc in self.world.overworld_npcs}
        self.assertIn("merchant_vespera", by_id)
        vespera = by_id["merchant_vespera"]
        self.assertEqual(vespera.title, "Trinket Merchant")
        self.assertEqual(vespera.shop_id, "faire_trinkets")
        self.assertEqual(vespera.purse.total_copper, 120 * COPPER_PER_SILVER)
        ix = resolve_contextual_interaction(
            zone="overworld",
            px=vespera.x,
            py=vespera.y,
            pz=vespera.z + 2.2,
            facing_deg=180.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix)
        self.assertEqual(ix.kind, "overworld_npc")
        self.assertIs(ix.target, vespera)

        stock = get_merchant_stock("faire_trinkets")
        self.assertEqual(len(stock), 27)
        self.assertTrue(set(TRINKET_CATALOG.keys()).issubset({it.item_id for it in stock}))
        _, _, tot_pages = paginate_merchant_stock(stock, 0)
        self.assertEqual(tot_pages, 2)

        # Purchase from Vespera credits her purse
        v_purse = Currency(total_copper=vespera.purse.total_copper)
        p_cur = Currency(total_copper=200)
        p_inv = default_starter_inventory()
        scarab = next(it for it in stock if it.item_id == "faience_scarab_amulet")
        ok, _ = purchase_merchant_item(scarab, p_inv, p_cur, merchant_purse=v_purse)
        self.assertTrue(ok)
        self.assertEqual(v_purse.total_copper, vespera.purse.total_copper + scarab.value_copper)

        # 4. Wiki exports all 20 trinkets with valid 3D models
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        trinket_wiki = [it for it in wiki_data["items"] if it["category"] == "trinket"]
        self.assertEqual(len(trinket_wiki), 28)
        for it in trinket_wiki:
            self.assertGreaterEqual(it["part_count"], 5, f"Trinket {it['id']} missing 3D model parts!")

    def test_tomb_room_solved_and_option_b_door_barriers(self) -> None:
        from assets.monsters import ChurchMouse, LootChest, Skeleton
        from core.interactions import resolve_contextual_interaction
        from world.tomb_dungeon import OVERWORLD_EXIT_ID, RoomPuzzle, TombDungeon, TombRoomWorldData

        dun = TombDungeon.generate(num_rooms=25, seed=42, theme="sun_tomb")
        # Pick a non-entrance room that has at least 2 room-to-room doors
        rm = next(
            r for r in dun.rooms
            if r.room_id != 0 and sum(1 for tid in r.doors.values() if tid != OVERWORLD_EXIT_ID) >= 2
        )
        rm.visited = True
        door_dirs = [d for d, tid in rm.doors.items() if tid != OVERWORLD_EXIT_ID]
        d_prev, d_unexp = door_dirs[0], door_dirs[1]
        prev_rm = dun.get_room(rm.doors[d_prev])
        unexp_rm = dun.get_room(rm.doors[d_unexp])
        prev_rm.visited = True
        unexp_rm.visited = False

        # 1. Room with ONLY a LootChest (destructible) and ChurchMouse (critter) counts as solved!
        rm.monsters = [
            LootChest("test_chest", 0.0, 0.0),
            ChurchMouse("test_mouse", 1.0, 0.0),
        ]
        rm.puzzles = []
        self.assertTrue(rm.combat_cleared)
        self.assertTrue(rm.puzzles_solved)
        self.assertTrue(rm.is_solved)
        self.assertFalse(dun.is_door_blocked(rm.room_id, d_unexp))

        # 2. Adding a live combat monster marks room unsolved: blocks unexplored door (Option B) but keeps visited door open!
        skel = Skeleton("test_skel", 2.0, 0.0)
        rm.monsters.append(skel)
        self.assertFalse(rm.combat_cleared)
        self.assertFalse(rm.is_solved)
        self.assertFalse(dun.is_door_blocked(rm.room_id, d_prev))   # already-visited room stays open!
        self.assertTrue(dun.is_door_blocked(rm.room_id, d_unexp))   # unexplored room is sealed!

        # Overworld exit (if present on Room 0) is NEVER blocked even if Room 0 has live monsters
        rm0 = dun.get_room(0)
        rm0.monsters.append(Skeleton("rm0_skel", 1.0, 1.0))
        self.assertFalse(dun.is_door_blocked(0, "S"))

        # Contextual interaction reports tomb_door_blocked at the sealed unexplored door
        rw = TombRoomWorldData(rm)
        dx, dz = rm.door_world_pos(d_unexp)
        ix_sealed = resolve_contextual_interaction(
            zone="tomb",
            px=dx,
            py=0.0,
            pz=dz,
            facing_deg=0.0,
            world_data=self.world,
            tomb_active_world=rw,
            tomb_dungeon=dun,
            include_professions=False,
        )
        self.assertIsNotNone(ix_sealed)
        self.assertEqual(ix_sealed.kind, "tomb_door_blocked")

        # 3. KO'ing the combat monster solves the room (even while LootChest & ChurchMouse remain alive) and unseals the door!
        skel.take_damage(99, 0.0, 0.0)
        self.assertTrue(rm.combat_cleared)
        self.assertTrue(rm.is_solved)
        self.assertFalse(dun.is_door_blocked(rm.room_id, d_unexp))
        ix_open = resolve_contextual_interaction(
            zone="tomb",
            px=dx,
            py=0.0,
            pz=dz,
            facing_deg=0.0,
            world_data=self.world,
            tomb_active_world=rw,
            tomb_dungeon=dun,
            include_professions=False,
        )
        self.assertIsNotNone(ix_open)
        self.assertEqual(ix_open.kind, "tomb_door")

        # 4. Future puzzle integration: an unsolved RoomPuzzle blocks unexplored doors until puzzle.solved = True
        puz = RoomPuzzle(puzzle_id="sun_dial_1", solved=False, label="Sun Dial")
        rm.puzzles.append(puz)
        self.assertFalse(rm.puzzles_solved)
        self.assertFalse(rm.is_solved)
        self.assertTrue(dun.is_door_blocked(rm.room_id, d_unexp))
        puz.solved = True
        self.assertTrue(rm.puzzles_solved)
        self.assertTrue(rm.is_solved)
        self.assertFalse(dun.is_door_blocked(rm.room_id, d_unexp))

    def test_no_undefined_names_across_codebase(self) -> None:
        """Static AST check across all game modules (including Ursina 3D scenes & UI) to catch NameErrors."""
        import ast
        import builtins
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        builtin_names = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__package__", "__spec__"}
        scan_paths: list[Path] = [root / "main.py"]
        for sub in ("core", "world", "assets", "ui", "wiki"):
            sub_dir = root / sub
            if sub_dir.is_dir():
                scan_paths.extend(sorted(sub_dir.rglob("*.py")))

        def _collect_targets(node: ast.AST, out: set[str]) -> None:
            if isinstance(node, ast.Name):
                out.add(node.id)
            elif isinstance(node, (ast.Tuple, ast.List)):
                for elt in node.elts:
                    _collect_targets(elt, out)
            elif isinstance(node, ast.Starred):
                _collect_targets(node.value, out)

        def _collect_scope_bindings(stmts: list[ast.AST]) -> set[str]:
            """Collect all names bound directly in a scope (excluding nested function/class bodies)."""
            bound: set[str] = set()

            def _walk(n: ast.AST) -> None:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    bound.add(n.name)
                    return
                if isinstance(n, ast.Lambda):
                    return
                if isinstance(n, ast.Import):
                    for alias in n.names:
                        bound.add(alias.asname or alias.name.split(".")[0])
                    return
                if isinstance(n, ast.ImportFrom):
                    for alias in n.names:
                        if alias.name != "*":
                            bound.add(alias.asname or alias.name)
                    return
                if isinstance(n, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
                    if isinstance(n, ast.Assign):
                        for tgt in n.targets:
                            _collect_targets(tgt, bound)
                    else:
                        _collect_targets(n.target, bound)
                elif isinstance(n, ast.NamedExpr):
                    _collect_targets(n.target, bound)
                elif isinstance(n, (ast.For, ast.AsyncFor)):
                    _collect_targets(n.target, bound)
                elif isinstance(n, (ast.With, ast.AsyncWith)):
                    for item in n.items:
                        if item.optional_vars is not None:
                            _collect_targets(item.optional_vars, bound)
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    bound.add(n.name)
                elif isinstance(n, (ast.Global, ast.Nonlocal)):
                    bound.update(n.names)
                elif isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                    return
                for ch in ast.iter_child_nodes(n):
                    _walk(ch)

            for s in stmts:
                _walk(s)
            return bound

        def _arg_names(args: ast.arguments) -> set[str]:
            out = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
            if args.vararg:
                out.add(args.vararg.arg)
            if args.kwarg:
                out.add(args.kwarg.arg)
            return out

        errors: list[str] = []

        for py_file in scan_paths:
            src = py_file.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(py_file))
            has_future_ann = any(
                isinstance(n, ast.ImportFrom)
                and n.module == "__future__"
                and any(a.name == "annotations" for a in n.names)
                for n in tree.body[:8]
            )
            rel = py_file.relative_to(root)

            def _check_node(node: ast.AST, env: set[str]) -> None:
                if isinstance(node, ast.Name):
                    if isinstance(node.ctx, ast.Load) and node.id not in env:
                        errors.append(f"{rel}:{node.lineno}: undefined name '{node.id}'")
                    return
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for dec in node.decorator_list:
                        _check_node(dec, env)
                    for d in (*node.args.defaults, *[x for x in node.args.kw_defaults if x is not None]):
                        _check_node(d, env)
                    if not has_future_ann:
                        for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                            if a.annotation is not None:
                                _check_node(a.annotation, env)
                        if node.returns is not None:
                            _check_node(node.returns, env)
                    fn_env = env | _arg_names(node.args) | _collect_scope_bindings(node.body)
                    for st in node.body:
                        _check_node(st, fn_env)
                    return
                if isinstance(node, ast.ClassDef):
                    for dec in node.decorator_list:
                        _check_node(dec, env)
                    for b in node.bases:
                        _check_node(b, env)
                    for kw in node.keywords:
                        _check_node(kw.value, env)
                    cls_env = env | _collect_scope_bindings(node.body)
                    for st in node.body:
                        _check_node(st, cls_env)
                    return
                if isinstance(node, ast.Lambda):
                    for d in (*node.args.defaults, *[x for x in node.args.kw_defaults if x is not None]):
                        _check_node(d, env)
                    _check_node(node.body, env | _arg_names(node.args))
                    return
                if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
                    comp_env = set(env)
                    for gen in node.generators:
                        _check_node(gen.iter, comp_env)
                        _collect_targets(gen.target, comp_env)
                        for if_clause in gen.ifs:
                            _check_node(if_clause, comp_env)
                    if isinstance(node, ast.DictComp):
                        _check_node(node.key, comp_env)
                        _check_node(node.value, comp_env)
                    else:
                        _check_node(node.elt, comp_env)
                    return
                if isinstance(node, ast.AnnAssign):
                    if not has_future_ann and node.annotation is not None:
                        _check_node(node.annotation, env)
                    if node.value is not None:
                        _check_node(node.value, env)
                    return
                if isinstance(node, ast.If):
                    # Skip `if TYPE_CHECKING:` blocks since those are type-only imports
                    if isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
                        return
                for ch in ast.iter_child_nodes(node):
                    _check_node(ch, env)

            mod_env = builtin_names | _collect_scope_bindings(tree.body)
            for st in tree.body:
                _check_node(st, mod_env)

        self.assertEqual(errors, [], "Undefined names found:\n" + "\n".join(errors[:20]))

    def test_consumables_healing_potion_stacking_and_mireille(self) -> None:
        import json
        from pathlib import Path
        from assets.items import ConsumableItem, HealingPotionItem, ITEM_CATALOG, ItemRarity, make_inventory_item
        from core.currency import COPPER_PER_SILVER, Currency
        from core.inventory import MAX_STACK_SIZE, default_starter_inventory
        from ui.merchant_shop_ui import get_merchant_stock, purchase_merchant_item, sell_item_to_merchant

        # 1. Taxonomy: Item > Consumable > Healing Potion (Common, 50c, +20 HP, stackable up to 99)
        pot = ITEM_CATALOG["healing_potion"]
        self.assertIsInstance(pot, ConsumableItem)
        self.assertIsInstance(pot, HealingPotionItem)
        self.assertEqual(pot.taxonomy_path, "Item > Consumable > Healing Potion")
        self.assertEqual(pot.rarity, ItemRarity.COMMON)
        self.assertEqual(pot.value_copper, 50)
        self.assertEqual(pot.heal_hp, 20)
        self.assertTrue(pot.stackable)
        self.assertEqual(MAX_STACK_SIZE, 99)

        # 2. Never equippable; stacks up to 99 per slot and overflows cleanly into a second slot
        inv = default_starter_inventory()
        s1 = inv.add_item(make_inventory_item("healing_potion", quantity=95))
        self.assertIsNotNone(s1)
        ok_eq, _ = inv.equip_slot(s1)
        self.assertFalse(ok_eq)
        self.assertFalse(inv.get_slot(s1).equipped)
        inv.add_item(make_inventory_item("healing_potion", quantity=10))
        pot_slots = [inv.get_slot(i) for i in range(inv.capacity) if (it := inv.get_slot(i)) is not None and it.item_id == "healing_potion"]
        self.assertEqual(sorted(p.quantity for p in pot_slots), [6, 99])

        # 3. Consuming decrements stack by 1 and removes slot when depleted
        s_small = next(i for i in range(inv.capacity) if (it := inv.get_slot(i)) is not None and it.item_id == "healing_potion" and it.quantity == 6)
        ok_c, _, consumed = inv.consume_slot(s_small)
        self.assertTrue(ok_c)
        self.assertEqual(consumed.item_id, "healing_potion")
        self.assertEqual(inv.get_slot(s_small).quantity, 5)
        for _ in range(5):
            ok_c, _, _ = inv.consume_slot(s_small)
            self.assertTrue(ok_c)
        self.assertIsNone(inv.get_slot(s_small))

        # 4. Mireille sells Healing Potions at 50c; selling 1 from a stack decrements by 1
        by_id = {npc.npc_id: npc for npc in self.world.overworld_npcs}
        mireille = by_id["merchant_mireille"]
        self.assertEqual(mireille.shop_id, "faire_apothecary")
        self.assertEqual(mireille.purse.total_copper, 80 * COPPER_PER_SILVER)
        stock = get_merchant_stock("faire_apothecary")
        self.assertIn("healing_potion", {it.item_id for it in stock})

        p_inv = default_starter_inventory()
        p_cur = Currency(total_copper=200)
        m_purse = Currency(total_copper=mireille.purse.total_copper)
        hp_stock = next(it for it in stock if it.item_id == "healing_potion")
        for _ in range(3):
            ok_b, _ = purchase_merchant_item(hp_stock, p_inv, p_cur, merchant_purse=m_purse)
            self.assertTrue(ok_b)
        self.assertEqual(p_cur.total_copper, 50)
        pot_idx = next(i for i in range(p_inv.capacity) if (it := p_inv.get_slot(i)) is not None and it.item_id == "healing_potion")
        self.assertEqual(p_inv.get_slot(pot_idx).quantity, 3)

        ok_s, _, sold = sell_item_to_merchant(pot_idx, p_inv, p_cur, m_purse, merchant_name="Mireille")
        self.assertTrue(ok_s)
        self.assertEqual(sold.item_id, "healing_potion")
        self.assertEqual(p_inv.get_slot(pot_idx).quantity, 2)
        self.assertEqual(p_cur.total_copper, 100)

        # 5. Wiki exports Healing Potion with 3D model
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        by_wid = {it["id"]: it for it in wiki_data["items"]}
        self.assertIn("healing_potion", by_wid)
        self.assertEqual(by_wid["healing_potion"]["category"], "consumable")
        self.assertGreaterEqual(by_wid["healing_potion"]["part_count"], 5)

    def test_scrollable_chat_window_slicing_and_history(self):
        from assets.npcs.mmo_sim import (
            MMOSimulator,
            slice_chat_window,
            wrap_all_chat_messages,
        )

        sim = MMOSimulator(self.world, seed=11)
        # Clear any initial greeting so message ordering is deterministic
        sim.chat_log.clear()
        for i in range(1, 31):
            sim.push_dialogue(f"Hero{i}", "General", f"Message number {i}", rgb=(220, 220, 220))

        # 1. all_messages returns full filtered history (not truncated to 8)
        all_msgs = sim.all_messages("all")
        self.assertEqual(len(all_msgs), 30)
        self.assertEqual(all_msgs[0].text, "Message number 1")
        self.assertEqual(all_msgs[-1].text, "Message number 30")

        # 2. Compact mode (7 visible lines): scroll_from_bottom=0 pins to latest 7
        wrapped_compact = wrap_all_chat_messages(all_msgs, max_chars=72)
        self.assertEqual(len(wrapped_compact), 30)
        vis_bottom, clamped_0, max_sc_c = slice_chat_window(wrapped_compact, visible_lines=7, scroll_from_bottom=0)
        self.assertEqual(clamped_0, 0)
        self.assertEqual(max_sc_c, 23)
        self.assertEqual(len(vis_bottom), 7)
        self.assertIn("Message number 24", vis_bottom[0][0])
        self.assertIn("Message number 30", vis_bottom[-1][0])

        # Scrolling up by 5 lines shifts window 5 lines earlier
        vis_mid, clamped_5, _ = slice_chat_window(wrapped_compact, visible_lines=7, scroll_from_bottom=5)
        self.assertEqual(clamped_5, 5)
        self.assertIn("Message number 19", vis_mid[0][0])
        self.assertIn("Message number 25", vis_mid[-1][0])

        # Scrolling past the top clamps cleanly to max_scroll and shows oldest lines
        vis_top, clamped_top, _ = slice_chat_window(wrapped_compact, visible_lines=7, scroll_from_bottom=999)
        self.assertEqual(clamped_top, 23)
        self.assertIn("Message number 1", vis_top[0][0])
        self.assertIn("Message number 7", vis_top[-1][0])

        # Scrolling below 0 clamps cleanly to 0
        _, clamped_neg, _ = slice_chat_window(wrapped_compact, visible_lines=7, scroll_from_bottom=-10)
        self.assertEqual(clamped_neg, 0)

        # 3. Expanded mode (20 visible lines): max_scroll = 10
        wrapped_exp = wrap_all_chat_messages(all_msgs, max_chars=108)
        vis_exp_bot, _, max_sc_e = slice_chat_window(wrapped_exp, visible_lines=20, scroll_from_bottom=0)
        self.assertEqual(max_sc_e, 10)
        self.assertEqual(len(vis_exp_bot), 20)
        self.assertIn("Message number 11", vis_exp_bot[0][0])
        self.assertIn("Message number 30", vis_exp_bot[-1][0])

        vis_exp_top, clamped_e_top, _ = slice_chat_window(wrapped_exp, visible_lines=20, scroll_from_bottom=10)
        self.assertEqual(clamped_e_top, 10)
        self.assertIn("Message number 1", vis_exp_top[0][0])
        self.assertIn("Message number 20", vis_exp_top[-1][0])

    def test_forestman_bribe_refusal_rallies_nearby_allies(self):
        from assets.combat import CombatController
        from assets.monsters.forestman import Forestman
        from core.emergence import evaluate_monster_reactions

        # Place two Forestmen across the Hollow Tree clearing (~18u apart) and a third far away (~38u)
        fm1 = Forestman("fm_1", 0.0, 0.0, seed=1)
        fm2 = Forestman("fm_2", 18.0, 0.0, seed=2)
        fm3 = Forestman("fm_3", -38.0, 0.0, seed=3)
        monsters = [fm1, fm2, fm3]

        # Player stands 4u west of fm1 (so 22u from fm2) and refuses the bribe -> fm1 engages
        fm1.engaged = True
        rallied = evaluate_monster_reactions(
            trigger="engaged_in_combat",
            subject=fm1,
            monsters=monsters,
            biome_id="dark_forest",
        )
        rallied_ids = {r.id for r, _ in rallied}
        self.assertIn("fm_2", rallied_ids)
        self.assertNotIn("fm_3", rallied_ids)
        self.assertTrue(fm2.engaged)
        self.assertFalse(fm3.engaged)

        # Verify both fm1 and rallied fm2 remain engaged through CombatController.update() ticks
        combat = CombatController()
        fm1.x, fm1.z = 0.0, 0.0
        fm2.x, fm2.z = 18.0, 0.0
        fm2.engaged = False  # Let CombatController's engaged_in_combat loop rally fm2 automatically too!
        evs = combat.update(0.05, -4.0, 0.0, 0.0, monsters, self.world, biome_id="dark_forest")
        self.assertTrue(fm1.engaged)
        self.assertTrue(fm2.engaged)
        self.assertFalse(fm3.engaged)
        self.assertTrue(any(ev.kind == "alert" for ev in evs))

    def test_generalized_monster_flee_from_combat(self):
        from assets.combat import CombatController
        from assets.monsters import Goblin, Hierophant

        combat = CombatController()
        # 1. Hierophant uses `flee_when_alone = True` & `kneels_for_mercy = True`, emitting kneel log once when alone
        hie = Hierophant("hie_flee_1", 0.0, 0.0, seed=1)
        self.assertTrue(hie.flee_when_alone)
        self.assertTrue(hie.kneels_for_mercy)
        evs1 = combat.update(0.05, 4.0, 0.0, 0.0, [hie], self.world)
        flee_evs1 = [ev for ev in evs1 if ev.kind == "flee"]
        self.assertEqual(len(flee_evs1), 1)
        self.assertEqual(flee_evs1[0].message, "Hierophant kneels and begs for mercy.")
        self.assertTrue(hie.is_fleeing_combat)

        # Subsequent ticks while already kneeling must NOT spam duplicate combat log messages; stays kneeling in place
        evs2 = combat.update(0.05, 4.0, 0.0, 0.0, [hie], self.world)
        self.assertEqual([ev for ev in evs2 if ev.kind == "flee"], [])
        for _ in range(10):
            combat.update(0.05, 4.0, 0.0, 0.0, [hie], self.world)
        self.assertAlmostEqual(hie.x, 0.0, places=2)
        self.assertGreater(hie.kneel_progress, 0.9)

        # 2. Any other monster opting into `flee_hp_ratio` flees at low HP, logs "<Name> flees from combat.",
        #    and Adept's Fervor cancels fleeing!
        gob = Goblin("gob_coward", 12.0, -4.0, temperament="aggressive", seed=2)
        gob.flee_hp_ratio = 0.35
        gob.hp = max(1, int(gob.max_hp * 0.25))
        evs_g = combat.update(0.05, 16.0, 0.0, -4.0, [gob], self.world)
        flee_g = [ev for ev in evs_g if ev.kind == "flee"]
        self.assertEqual(len(flee_g), 1)
        self.assertEqual(flee_g[0].message, "Goblin flees from combat.")
        self.assertTrue(gob.is_fleeing_combat)
        self.assertFalse(gob.engaged)
        for _ in range(10):
            combat.update(0.05, 16.0, 0.0, -4.0, [gob], self.world)
        self.assertLess(gob.x, 11.4)

        # Inspiring with Adept's Fervor restores courage and stops fleeing
        gob.apply_fervor(60.0)
        self.assertFalse(gob.is_fleeing_combat)
        self.assertFalse(gob.should_flee_combat(16.0, -4.0, monsters=[gob], player_alive=True))

    def test_campfire_accelerated_health_regeneration(self):
        from assets.combat import CombatController

        # 1. WorldData.is_near_campfire detects proximity to any lit overworld campfire
        self.assertGreater(len(self.world.campfires), 0)
        fx, _fy, fz = self.world.campfires[0]
        self.assertTrue(self.world.is_near_campfire(fx + 1.5, fz, radius=4.0))
        self.assertFalse(self.world.is_near_campfire(fx + 12.0, fz + 12.0, radius=4.0))

        # 2. Resting near a campfire regenerates HP faster than default out-of-combat regen
        c_default = CombatController(max_hp=20)
        c_camp = CombatController(max_hp=20)
        c_default.hp = 10
        c_camp.hp = 10
        # Tick 3.3s (66 frames @ 0.05s): default (3.5s/HP) hasn't ticked yet; campfire (1.6s/HP) has healed +2 HP!
        for _ in range(66):
            c_default.update(0.05, 0.0, 0.0, 0.0, [], self.world, resting_near_campfire=False)
            c_camp.update(0.05, fx + 1.5, 0.0, fz, [], self.world, resting_near_campfire=True)
        self.assertEqual(c_default.hp, 10)
        self.assertEqual(c_camp.hp, 12)
        self.assertGreater(c_camp.hp, c_default.hp)

    def test_alpine_peaks_hermit_star_sanctum_yeti_and_snow_wolves(self):
        import json
        import math
        from pathlib import Path
        from assets.monsters import Beast, SnowWolf, Yeti, spawn_monster
        from core.emergence import evaluate_monster_reactions
        from ui.merchant_shop_ui import get_merchant_stock
        from world.overworld_data import ALPINE_CENTER, HERMIT_CABIN_CENTER, STAR_SANCTUM_CENTER, YETI_LAIR_CENTER

        # 1. Hermit Ice-Fisher (Old Halvar) & Star Sanctum Astronomer (Astrid) + Landmarks
        npcs_by_id = {npc.npc_id: npc for npc in self.world.overworld_npcs}
        self.assertIn("hermit_halvar", npcs_by_id)
        self.assertIn("stargazer_astrid", npcs_by_id)
        halvar = npcs_by_id["hermit_halvar"]
        astrid = npcs_by_id["stargazer_astrid"]
        self.assertEqual(halvar.shop_id, "alpine_hermit")
        self.assertIn("healing_potion", {it.item_id for it in get_merchant_stock("alpine_hermit")})
        self.assertTrue(self.world.is_near_campfire(halvar.x, halvar.z, radius=5.0))

        lm_ids = {lm.id for lm in self.world.landmarks}
        self.assertIn("alpine_hermit_cabin", lm_ids)
        self.assertIn("star_sanctum", lm_ids)

        # 2. Rare Yeti Stalker: exactly 1, always aggressive, no weapon/spells, gargoyle-sized melee brute, secluded far from people
        yetis = [m for m in self.world.monsters if m.species_id == "yeti"]
        self.assertEqual(len(yetis), 1)
        yeti = yetis[0]
        self.assertIsInstance(yeti, Yeti)
        self.assertIsInstance(yeti, Beast)
        self.assertEqual(yeti.temperament, "aggressive")
        self.assertFalse(yeti.can_cast_magic)
        self.assertIsNone(getattr(yeti, "weapon", None))
        self.assertGreaterEqual(yeti.attack_damage, 4)
        self.assertAlmostEqual(yeti.collision_radius, 0.62, places=2)
        # Always aggressive even if caller passes temperament="passive"
        yeti_probe = spawn_monster("yeti", "y_probe", 0.0, 0.0, temperament="passive", seed=1)
        self.assertEqual(yeti_probe.temperament, "aggressive")
        # Remote from Halvar, Astrid, cabin, Star Sanctum, and Alpine dock
        for px_ref, pz_ref in (
            (halvar.x, halvar.z),
            (astrid.x, astrid.z),
            HERMIT_CABIN_CENTER,
            STAR_SANCTUM_CENTER,
            (ALPINE_CENTER[0] - 4.4, ALPINE_CENTER[1] - 1.5),
        ):
            self.assertGreater(math.hypot(yeti.x - px_ref, yeti.z - pz_ref), 25.0)
        self.assertAlmostEqual(yeti.x, YETI_LAIR_CENTER[0], places=1)
        self.assertAlmostEqual(yeti.z, YETI_LAIR_CENTER[1], places=1)

        # 3. Snow Wolves: exactly 1 tight pack of <= 4 wolves, with pack rally emergence
        wolves = [m for m in self.world.monsters if m.species_id == "snow_wolf"]
        self.assertGreaterEqual(len(wolves), 2)
        self.assertLessEqual(len(wolves), 4)
        for w in wolves:
            self.assertIsInstance(w, SnowWolf)
            self.assertIsInstance(w, Beast)
            # Tight single group (within 10u of packmate 0)
            self.assertLess(math.hypot(w.x - wolves[0].x, w.z - wolves[0].z), 10.0)
        w0 = SnowWolf("w_0", 0.0, 0.0, seed=1)
        w1 = SnowWolf("w_1", 5.0, 0.0, seed=2)
        w2 = SnowWolf("w_2", 6.0, 2.0, seed=3)
        w_far = SnowWolf("w_far", 16.0, 0.0, seed=4)  # within 1.5*sight_range of w0, but > leash_range from player at -10
        w0.engaged = True
        combat = CombatController()
        # First update rallies w1 & w2 together -> emits the pack-join alert ONCE (not once per wolf),
        # and does not ping-pong re-aggro w_far (which is beyond its leash_range from the player at x=-10)
        evs1 = combat.update(0.05, -10.0, 0.0, 0.0, [w0, w1, w2, w_far], self.world, biome_id="alpine")
        alerts1 = [ev for ev in evs1 if ev.kind == "alert"]
        self.assertEqual(len(alerts1), 1)
        self.assertIn("Nearby Snow Wolves", alerts1[0].message)
        self.assertTrue(w1.engaged and w2.engaged)
        self.assertFalse(w_far.engaged)
        # Subsequent ticks emit zero duplicate pack-join alerts
        evs2 = combat.update(0.05, -10.0, 0.0, 0.0, [w0, w1, w2, w_far], self.world, biome_id="alpine")
        self.assertEqual([ev for ev in evs2 if ev.kind == "alert"], [])
        # Only when a separate unengaged wolf enters leash range does it join and emit once
        w_far.x = 8.0
        evs3 = combat.update(0.05, -10.0, 0.0, 0.0, [w0, w1, w2, w_far], self.world, biome_id="alpine")
        alerts3 = [ev for ev in evs3 if ev.kind == "alert"]
        self.assertEqual(len(alerts3), 1)
        self.assertTrue(w_far.engaged)

        # 4. Wiki exports Yeti Stalker & Snow Wolf with full 3D models
        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        by_mid = {m["id"]: m for m in wiki_data["monsters"]}
        self.assertIn("yeti", by_mid)
        self.assertIn("snow_wolf", by_mid)
        self.assertEqual(by_mid["yeti"]["family"], "beast")
        self.assertEqual(by_mid["snow_wolf"]["family"], "beast")
        self.assertGreaterEqual(by_mid["yeti"]["part_count"], 18)
        self.assertGreaterEqual(by_mid["snow_wolf"]["part_count"], 15)

    def test_all_item_3d_models_are_connected(self):
        """Verify every exported item 3D model (weapons, tools, armor, trinkets, consumables) forms a single connected component."""
        import json
        import math
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        wiki_data = json.loads((root / "wiki" / "data.json").read_text(encoding="utf-8"))
        items = wiki_data["items"]
        self.assertGreaterEqual(len(items), 110)

        def _world_aabb(node: dict) -> tuple[float, float, float, float, float, float]:
            px, py, pz = node.get("p", [0.0, 0.0, 0.0])
            rx, ry, rz = node.get("r", [0.0, 0.0, 0.0])
            sx, sy, sz = node.get("s", [1.0, 1.0, 1.0])
            # Match `wiki/app.js` line 139-140: Euler YXZ with (rx, ry, -rz)
            ax, ay, az = math.radians(rx), math.radians(ry), -math.radians(rz)
            cx, s_x = math.cos(ax), math.sin(ax)
            cy, s_y = math.cos(ay), math.sin(ay)
            cz, s_z = math.cos(az), math.sin(az)
            hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
            xs: list[float] = []
            ys: list[float] = []
            zs: list[float] = []
            for dx in (-hx, hx):
                for dy in (-hy, hy):
                    for dz in (-hz, hz):
                        # Intrinsic YXZ == apply Z, then X, then Y
                        x1 = dx * cz - dy * s_z
                        y1 = dx * s_z + dy * cz
                        z1 = dz
                        y2 = y1 * cx - z1 * s_x
                        z2 = y1 * s_x + z1 * cx
                        x2 = x1
                        x3 = x2 * cy + z2 * s_y
                        z3 = -x2 * s_y + z2 * cy
                        y3 = y2
                        xs.append(px + x3)
                        ys.append(py + y3)
                        zs.append(pz + z3)
            return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))

        def _aabb_touches(a, b, tol: float = 0.015) -> bool:
            return (
                a[0] <= b[1] + tol and a[1] >= b[0] - tol
                and a[2] <= b[3] + tol and a[3] >= b[2] - tol
                and a[4] <= b[5] + tol and a[5] >= b[4] - tol
            )

        for it in items:
            parts = it["model"].get("ch", [])
            self.assertGreaterEqual(len(parts), 2, f"Item {it['id']} has too few 3D parts")
            boxes = [_world_aabb(p) for p in parts]
            visited = {0}
            queue = [0]
            while queue:
                cur = queue.pop()
                for nxt in range(len(boxes)):
                    if nxt not in visited and _aabb_touches(boxes[cur], boxes[nxt]):
                        visited.add(nxt)
                        queue.append(nxt)
            self.assertEqual(
                len(visited),
                len(boxes),
                f"Item '{it['name']}' ({it['id']}, category={it['category']}) has disjointed 3D parts ({len(visited)}/{len(boxes)} connected)!",
            )

    def test_astral_arch_tesseract_echo_shade_dead_star_and_astrid_tie_in(self):
        from assets.combat import CombatController
        from assets.items import ITEM_CATALOG, ItemRarity, make_inventory_item
        from assets.monsters import ArchTesseract, EchoShade, Fiend
        from assets.npcs.townsfolk import pick_astrid_dialogue
        from world.tomb_dungeon import TombDungeon

        # 1. Echo Shade: double-bodied space doppelganger Fiend, always aggressive, does NOT flee,
        #    and has a high (70%) chance to phase through physical weapon strikes
        import random as _rand

        es = EchoShade("es_1", 12.0, -4.0, temperament="passive", seed=1)
        self.assertIsInstance(es, Fiend)
        self.assertEqual(es.temperament, "aggressive")
        self.assertIsNone(es.flee_hp_ratio)
        self.assertAlmostEqual(es.physical_phase_chance, 0.70, places=2)
        es.hp = 2
        self.assertFalse(es.should_flee_combat(16.0, -4.0, monsters=[es], player_alive=True))

        combat = CombatController()
        rng = _rand.Random(42)
        misses = 0
        hits = 0
        for _ in range(100):
            es.hp = es.max_hp
            es.x, es.z = 12.0, -4.0
            combat.cooldown_timer = 0.0
            evs = combat.try_attack(12.0, 0.0, -5.4, 0.0, [es], rng=rng)
            if any(ev.kind == "miss" and "phased" in ev.message for ev in evs):
                misses += 1
            elif any(ev.kind in ("hit", "kill") for ev in evs):
                hits += 1
        self.assertGreaterEqual(misses, 55)
        self.assertGreaterEqual(hits, 15)

        # 2. The Arch-Tesseract spawns in the deepest Astral Realm sanctum, and Echo Shades haunt the Astral Realm
        astral = TombDungeon.generate(num_rooms=25, seed=108, theme="astral_realm")
        sanctum = next(r for r in astral.rooms if r.archetype == "sun_sanctum")
        self.assertTrue(any(isinstance(m, ArchTesseract) for m in sanctum.monsters))
        all_astral = [m for r in astral.rooms for m in r.monsters]
        self.assertTrue(any(isinstance(m, EchoShade) for m in all_astral))

        # 3. Fragment of a Dead Star: Renowned cosmic charm trinket
        star_item = ITEM_CATALOG["fragment_of_a_dead_star"]
        self.assertEqual(star_item.rarity, ItemRarity.RENOWNED)
        self.assertEqual(star_item.trinket_slot, "charm")
        inv_star = make_inventory_item("fragment_of_a_dead_star")
        self.assertEqual(inv_star.item_id, "fragment_of_a_dead_star")

        # 4. Cross-world Star Sanctum <-> Astral Realm reactive dialogue for Astrid
        astrid = next(npc for npc in self.world.overworld_npcs if npc.npc_id == "stargazer_astrid")
        line_default = pick_astrid_dialogue(astrid, [], has_dead_star=False)
        self.assertIn(line_default, astrid.dialogue_lines)
        line_visited = pick_astrid_dialogue(astrid, ["You entered Astral Realm."], has_dead_star=False)
        self.assertIn("purple fog gate", line_visited)
        line_slain = pick_astrid_dialogue(
            astrid,
            ["You shattered The Arch-Tesseract in the depths of the Astral Realm."],
            has_dead_star=True,
        )
        self.assertIn("Arch-Tesseract", line_slain)
        self.assertIn("Fragment of a Dead Star", line_slain)

        # 5. Two-handed swords (currently Zweihander) inherit heavier/slower attack cadence,
        #    while allowing explicit per-weapon override
        from assets.weapons.base import InventorySwordWeapon, weapon_from_inventory_item

        zwei_w = weapon_from_inventory_item(make_inventory_item("zweihander"))
        clay_w = weapon_from_inventory_item(make_inventory_item("claymore"))
        self.assertTrue(zwei_w.two_handed)
        self.assertAlmostEqual(zwei_w.cooldown, 0.90, places=2)
        self.assertGreater(zwei_w.cooldown, clay_w.cooldown)
        self.assertGreater(zwei_w.swing_duration, clay_w.swing_duration)
        fast_2h = InventorySwordWeapon("fast_2h", "Fast 2H", 4, 8, cooldown=0.60, two_handed=True, heavy_two_handed_cadence=False)
        self.assertAlmostEqual(fast_2h.cooldown, 0.60, places=2)

    def test_staff_weapons_magic_charges_and_cantor_orin(self):
        """Item > Weapon > Staff supports physical & charged spellcasting staves, slow refresh, and Cantor Orin's Faire pavilion."""
        from assets.combat import CombatController
        from assets.items import (
            ITEM_CATALOG,
            CantorsApprenticeStaveItem,
            ItemRarity,
            SimpleWoodenStaffItem,
            StaffItem,
            make_inventory_item,
        )
        from assets.magic import SPELL_CATALOG
        from assets.monsters import Skeleton
        from assets.weapons import InventoryStaffWeapon, weapon_from_inventory_item
        from core.currency import Currency
        from core.inventory import Inventory, InventoryItem
        from ui.merchant_shop_ui import get_merchant_stock, purchase_merchant_item, recharge_player_staves

        # 1. Taxonomy & catalog metadata
        wood = ITEM_CATALOG["simple_wooden_staff"]
        cantor = ITEM_CATALOG["cantors_apprentice_stave"]
        self.assertIsInstance(wood, SimpleWoodenStaffItem)
        self.assertIsInstance(cantor, CantorsApprenticeStaveItem)
        self.assertIsInstance(wood, StaffItem)
        self.assertIsInstance(cantor, StaffItem)
        self.assertEqual(wood.taxonomy_path, "Item > Weapon > Staff")
        self.assertEqual(cantor.taxonomy_path, "Item > Weapon > Staff")
        self.assertFalse(wood.is_two_handed)
        self.assertFalse(cantor.is_two_handed)
        self.assertEqual(wood.rarity, ItemRarity.COMMON)
        self.assertEqual(cantor.rarity, ItemRarity.MAGIC)
        self.assertFalse(wood.has_magic)
        self.assertEqual(wood.max_charges, 0)
        self.assertTrue(cantor.has_magic)
        self.assertEqual(cantor.spell_id, "apprentice_magic_bolt")
        self.assertIn(cantor.spell_id, SPELL_CATALOG)
        self.assertEqual(cantor.max_charges, 15)

        # 2. Non-magic Simple Wooden Staff swings physically (no projectiles)
        wood_inv = make_inventory_item("simple_wooden_staff")
        wood_w = weapon_from_inventory_item(wood_inv)
        self.assertIsInstance(wood_w, InventoryStaffWeapon)
        self.assertFalse(wood_w.can_cast_spell)
        ctrl = CombatController(weapon=wood_w)
        skel_melee = Skeleton("sk_staff_melee", 0.0, 1.8, seed=1)
        evs_m = ctrl.try_attack(0.0, 0.0, 0.0, 0.0, [skel_melee])
        self.assertTrue(any(ev.kind in ("hit", "kill") for ev in evs_m))
        self.assertEqual(len(ctrl.projectiles), 0)

        # 3. Cantor's Apprentice Stave rolls 12-18 charges & spell from SPELL_CATALOG, casts on swing, and falls back at 0
        import random as _rnd

        cantor_inv = make_inventory_item("cantors_apprentice_stave", rng=_rnd.Random(7))
        self.assertGreaterEqual(cantor_inv.max_charges, 12)
        self.assertLessEqual(cantor_inv.max_charges, 18)
        self.assertEqual(cantor_inv.charges, cantor_inv.max_charges)
        self.assertIn(cantor_inv.spell_id, SPELL_CATALOG)
        init_max_c = cantor_inv.max_charges
        cantor_w = weapon_from_inventory_item(cantor_inv)
        self.assertIsInstance(cantor_w, InventoryStaffWeapon)
        self.assertTrue(cantor_w.can_cast_spell)

        ctrl_c = CombatController(weapon=cantor_w)
        skel_far = Skeleton("sk_staff_cast", 0.0, 7.0, seed=2)
        hp0 = skel_far.hp
        evs_cast = ctrl_c.try_attack(0.0, 0.0, 0.0, 0.0, [skel_far])
        self.assertTrue(any(ev.kind == "cast" for ev in evs_cast))
        self.assertEqual(cantor_inv.charges, init_max_c - 1)
        self.assertEqual(len(ctrl_c.projectiles), 1)
        self.assertTrue(ctrl_c.projectiles[0].from_player)
        self.assertEqual(ctrl_c.projectiles[0].spell_id, cantor_inv.spell_id)

        # Advance projectile until it strikes skel_far
        hit_bolt = False
        for _ in range(30):
            u_evs = ctrl_c.update(0.05, 0.0, 0.0, 0.0, [skel_far], self.world)
            if any(ev.kind in ("hit", "kill") for ev in u_evs):
                hit_bolt = True
                break
        self.assertTrue(hit_bolt)
        self.assertLess(skel_far.hp, hp0)

        # Drain remaining charges -> staff falls back to physical melee swing!
        cantor_inv.charges = 0
        cantor_inv.sync_charge_stat()
        self.assertFalse(cantor_w.can_cast_spell)
        ctrl_c.cooldown_timer = 0.0
        skel_close = Skeleton("sk_staff_fallback", 0.0, 1.8, seed=3)
        evs_fb = ctrl_c.try_attack(0.0, 0.0, 0.0, 0.0, [skel_close])
        self.assertTrue(any(ev.kind in ("hit", "kill") for ev in evs_fb))
        self.assertFalse(any(ev.kind == "cast" for ev in evs_fb))

        # 4. Save/load persistence & slow passive charge refresh
        reloaded = InventoryItem.from_dict(cantor_inv.to_dict())
        self.assertEqual(reloaded.charges, 0)
        self.assertEqual(reloaded.max_charges, init_max_c)
        inv = Inventory()
        inv.add_item(reloaded)
        self.assertEqual(inv.tick_staff_charges(20.0), [])
        self.assertEqual(reloaded.charges, 0)
        self.assertEqual(len(inv.tick_staff_charges(26.0)), 1)
        self.assertEqual(reloaded.charges, 1)

        # 5. Cantor Orin at the Grand Merchant Faire sells all staves and recharges spent staves
        orin = next((n for n in self.world.overworld_npcs if n.npc_id == "merchant_orin"), None)
        self.assertIsNotNone(orin)
        self.assertEqual(orin.name, "Cantor Orin")
        self.assertEqual(orin.shop_id, "faire_magic_weapons")
        stock_ids = {it.item_id for it in get_merchant_stock("faire_magic_weapons")}
        self.assertIn("simple_wooden_staff", stock_ids)
        self.assertIn("cantors_apprentice_stave", stock_ids)
        self.assertEqual(len(stock_ids), 11)

        cur = Currency(total_copper=200)
        orin_purse = Currency(total_copper=orin.purse.total_copper)
        missing_c = init_max_c - 1
        ok_r, msg_r, restored = recharge_player_staves(inv, cur, merchant_purse=orin_purse, copper_per_charge=1)
        self.assertTrue(ok_r, msg_r)
        self.assertEqual(restored, missing_c)
        self.assertEqual(reloaded.charges, init_max_c)
        self.assertEqual(cur.total_copper, 200 - missing_c)
        self.assertEqual(orin_purse.total_copper, orin.purse.total_copper + missing_c)

    def test_magic_and_renowned_item_rolls_pricing_and_no_real_countries(self):
        """Diablo-style Magic & Renowned items roll variable stats/spells, dynamic value, stock Faire vendors, and avoid real-world country names."""
        import random as _rnd
        import re

        from assets.items import (
            ITEM_CATALOG,
            MAGIC_ARMOR_CATALOG,
            MAGIC_ITEM_CATALOG,
            MAGIC_STAFF_CATALOG,
            MAGIC_SWORD_CATALOG,
            MAGIC_TRINKET_CATALOG,
            ItemRarity,
            compute_rolled_value_copper,
            make_inventory_item,
        )
        from assets.magic import SPELL_CATALOG
        from ui.merchant_shop_ui import get_merchant_stock

        # 1. All 42 Magic/Renowned items exist (32 Magic + 10 Renowned)
        self.assertEqual(len(MAGIC_ITEM_CATALOG), 44)
        magic_n = sum(1 for it in MAGIC_ITEM_CATALOG.values() if it.rarity == ItemRarity.MAGIC)
        renowned_n = sum(1 for it in MAGIC_ITEM_CATALOG.values() if it.rarity == ItemRarity.RENOWNED)
        self.assertEqual(magic_n, 33)
        self.assertEqual(renowned_n, 11)
        self.assertEqual(len(MAGIC_ARMOR_CATALOG), 25)
        self.assertEqual(len(MAGIC_STAFF_CATALOG), 9)
        self.assertEqual(len(MAGIC_TRINKET_CATALOG), 7)
        self.assertEqual(len(MAGIC_SWORD_CATALOG), 3)

        # 2. Every magic staff's spell pool maps strictly to SPELL_CATALOG and rolls within 6..24 charges
        for st in MAGIC_STAFF_CATALOG.values():
            for entry in st.spell_pool:
                self.assertIn(entry.spell_id, SPELL_CATALOG)
            rolled_charges = set()
            rolled_spells = set()
            rolled_values = set()
            for s in range(40):
                inst = make_inventory_item(st.id, rng=_rnd.Random(100 + s))
                self.assertGreaterEqual(inst.max_charges, 6)
                self.assertLessEqual(inst.max_charges, 24)
                self.assertIn(inst.spell_id, SPELL_CATALOG)
                rolled_charges.add(inst.max_charges)
                rolled_spells.add(inst.spell_id)
                rolled_values.add(inst.value_copper)
            self.assertGreater(len(rolled_charges), 1, f"Staff {st.id} should roll variable charges")
            self.assertGreater(len(rolled_spells), 1, f"Staff {st.id} should roll variable spells")
            self.assertGreater(len(rolled_values), 1, f"Staff {st.id} should have dynamic pricing")

        # 3. Dynamic pricing: high rolls pay more than low rolls, and Renowned items hold a rarity floor premium
        low_m = compute_rolled_value_copper(200, ItemRarity.MAGIC, 0.0)
        high_m = compute_rolled_value_copper(200, ItemRarity.MAGIC, 1.0)
        low_r = compute_rolled_value_copper(200, ItemRarity.RENOWNED, 0.0)
        high_r = compute_rolled_value_copper(200, ItemRarity.RENOWNED, 1.0)
        self.assertGreater(high_m, low_m)
        self.assertGreater(high_r, low_r)
        self.assertGreater(low_r, low_m)
        self.assertGreater(low_r, 200)

        # 4. Faire vendors stock their corresponding Magic & Renowned items
        self.assertTrue(set(MAGIC_ARMOR_CATALOG.keys()).issubset({x.item_id for x in get_merchant_stock("faire_armor")}))
        self.assertTrue(set(MAGIC_STAFF_CATALOG.keys()).issubset({x.item_id for x in get_merchant_stock("faire_magic_weapons")}))
        self.assertTrue(set(MAGIC_TRINKET_CATALOG.keys()).issubset({x.item_id for x in get_merchant_stock("faire_trinkets")}))
        self.assertTrue(set(MAGIC_SWORD_CATALOG.keys()).issubset({x.item_id for x in get_merchant_stock("faire_weapons")}))

        # 5. No real-world countries or real-world geographic regions in any item name or description
        banned = re.compile(
            r"\b(italian|german|french|scottish|highland|european|indian|persian|english|venetian|"
            r"burgundian|bohemian|milanese|florentine|norman|renaissance|spanish|roman|byzantine)\b",
            re.IGNORECASE,
        )
        for it in ITEM_CATALOG.values():
            blob = f"{it.name} {it.description}"
            self.assertIsNone(banned.search(blob), f"Real-world location reference found in {it.id}: {blob}")

    def test_tomb_loot_chest_item_drops_and_pickup(self):
        """Breaking a tomb LootChest keeps simulated visual loot AND drops 0-5 real pickable items with bounce physics."""
        import random as _rnd

        from assets.combat import CombatController, WorldItemDrop
        from assets.items import ITEM_CATALOG
        from assets.monsters import LootChest
        from core.inventory import Inventory

        # 1. Across multiple seeds, spawn_tomb_chest_items produces 0..5 real items from ITEM_CATALOG
        seen_counts: set[int] = set()
        for s in range(40):
            c = CombatController()
            drops = c.spawn_tomb_chest_items(0.0, 0.0, 0.0, rng=_rnd.Random(500 + s))
            self.assertGreaterEqual(len(drops), 0)
            self.assertLessEqual(len(drops), 5)
            for d in drops:
                self.assertIsInstance(d, WorldItemDrop)
                self.assertIn(d.item.item_id, ITEM_CATALOG)
            seen_counts.add(len(drops))
        self.assertIn(0, seen_counts)
        self.assertIn(5, seen_counts)

        # 2. Shattering a LootChest spawns both simulated visual loot AND real WorldItemDrops that bounce & land
        ctrl = CombatController()
        chest = LootChest("tomb_chest_1", 0.0, 1.6, seed=11)
        evs = ctrl.try_attack(0.0, 0.0, 0.0, 0.0, [chest], rng=_rnd.Random(2))  # seed 2 -> >0 items
        self.assertFalse(chest.alive)
        self.assertGreater(len(chest.dropped_loot), 0)
        self.assertTrue(any(ev.kind == "kill" for ev in evs))
        if not ctrl.item_drops:
            ctrl.spawn_tomb_chest_items(chest.x, chest.y, chest.z, rng=_rnd.Random(9), count=3)
        self.assertGreater(len(ctrl.item_drops), 0)
        # While airborne, find_nearest_ground_item returns None
        self.assertIsNone(ctrl.find_nearest_ground_item(0.0, 1.6))

        # Tick physics until all drops land on the floor
        for _ in range(80):
            ctrl.update(0.05, 0.0, 0.0, 0.0, [chest], self.world)
            if all(d.landed for d in ctrl.item_drops):
                break
        self.assertTrue(all(d.landed for d in ctrl.item_drops))

        # Standing near a landed drop resolves it and picks it up into Inventory
        target = ctrl.item_drops[0]
        near = ctrl.find_nearest_ground_item(target.x, target.z, max_dist=3.2)
        self.assertIs(near, target)
        inv = Inventory()
        ok, msg = ctrl.pickup_ground_item(near, inv)
        self.assertTrue(ok, msg)
        self.assertTrue(inv.has_item(target.item.item_id))
        self.assertNotIn(target, ctrl.item_drops)

    def test_character_4_stats_tattooed_affixes_bazaar_charges_and_monster_drops(self):
        """Verify 4-stat engine, Diablo-style tattooed affixes (Magic 1 / Renowned 3-5 / Sacred 4-7), Vendor Bazaar, right-click charges & sporadic monster drops."""
        import random as _rnd

        from assets.combat import CombatController
        from assets.items import ItemRarity, make_inventory_item
        from assets.items.rolls import roll_rarity_affixes
        from assets.magic import SPELL_CATALOG
        from assets.monsters import Butterfly, Ogre, Skeleton, Yeti
        from core.inventory import Inventory, InventoryItem
        from core.player_effects import PlayerEffectManager
        from core.stats import BASE_STAT_VALUE, compute_character_stats
        from ui.merchant_shop_ui import get_merchant_stock

        # 1. Tattooed affix counts by rarity: Common=0, Magic=1, Renowned=3..5, Sacred=4..7
        common_sw = make_inventory_item("short_sword", rng=_rnd.Random(1))
        self.assertEqual(len(common_sw.affixes), 0)

        magic_stats_seen: set[tuple[str, int]] = set()
        for s in range(30):
            mh = make_inventory_item("vesper_chant_hood", rng=_rnd.Random(200 + s))
            self.assertEqual(len(mh.affixes), 1)
            afx = mh.affixes[0]
            self.assertIn(afx["stat"], ("strength", "dexterity", "magic", "vitality"))
            self.assertGreaterEqual(afx["value"], 1)
            self.assertLessEqual(afx["value"], 4)
            magic_stats_seen.add((afx["stat"], afx["value"]))
        self.assertGreater(len(magic_stats_seen), 4)

        renowned_charge_seen = False
        for s in range(40):
            ri = make_inventory_item("diadem_of_the_seven_litanies", rng=_rnd.Random(300 + s))
            self.assertGreaterEqual(len(ri.affixes), 3)
            self.assertLessEqual(len(ri.affixes), 5)
            if ri.has_usable_spell_charges:
                renowned_charge_seen = True
                self.assertIn(ri.spell_id, SPELL_CATALOG)
                self.assertGreaterEqual(ri.max_charges, 4)
                before_c = ri.charges
                self.assertTrue(ri.consume_charge())
                self.assertEqual(ri.charges, before_c - 1)
                self.assertIn("Right-Click Spell", ri.stats)
        self.assertTrue(renowned_charge_seen, "Expected Renowned non-weapon items to occasionally roll right-click spell charges")

        # Sacred rolls 4..7 distinct affixes
        for s in range(20):
            sac_afx, _, _, _ = roll_rarity_affixes(ItemRarity.SACRED, category="armor", rng=_rnd.Random(400 + s))
            self.assertGreaterEqual(len(sac_afx), 4)
            self.assertLessEqual(len(sac_afx), 7)

        # Tattooed affixes persist cleanly across to_dict/from_dict
        sample_r = make_inventory_item("aegis_plate_of_the_bastion", rng=_rnd.Random(77))
        reloaded = InventoryItem.from_dict(sample_r.to_dict())
        self.assertEqual(reloaded.affixes, sample_r.affixes)
        self.assertEqual(reloaded.value_copper, sample_r.value_copper)

        # 2. 4-Stat Character System responds to equipped tattooed gear + active buffs/debuffs
        inv = Inventory()
        effects = PlayerEffectManager()
        base_st = compute_character_stats(inv, effects)
        self.assertEqual(
            (base_st.strength, base_st.dexterity, base_st.magic, base_st.vitality),
            (BASE_STAT_VALUE, BASE_STAT_VALUE, BASE_STAT_VALUE, BASE_STAT_VALUE),
        )
        self.assertEqual(base_st.max_hp, 20)

        custom_helm = make_inventory_item("vesper_chant_hood", rng=_rnd.Random(10))
        custom_helm.affixes = [
            {"stat": "strength", "value": 6, "label": "Increases Strength by 6"},
            {"stat": "vitality", "value": 5, "label": "Increases Vitality by 5"},
            {"stat": "magic", "value": 3, "label": "Increases Magic by 3"},
        ]
        slot_h = inv.add_item(custom_helm)
        inv.equip_slot(slot_h)
        effects.apply_spell(SPELL_CATALOG["apprentice_haste"], caster_name="Test")
        buffed_st = compute_character_stats(inv, effects)
        self.assertEqual(buffed_st.strength, 16)
        self.assertEqual(buffed_st.dexterity, 13)
        self.assertEqual(buffed_st.magic, 13)
        self.assertEqual(buffed_st.vitality, 15)
        self.assertEqual(buffed_st.max_hp, 25)
        self.assertEqual(buffed_st.melee_damage_bonus, 2)
        self.assertEqual(
            buffed_st.spell_damage_bonus,
            1 + int(round(buffed_st.bonus_spell_focus_pct * 10.0)),
        )
        self.assertGreater(buffed_st.move_speed_multiplier, 1.0)
        self.assertGreater(buffed_st.charge_regen_multiplier, 1.0)

        ctrl = CombatController()
        ctrl.apply_character_stats(buffed_st)
        self.assertEqual(ctrl.max_hp, 25)
        self.assertEqual(ctrl.hp, 25)

        # 3. Vendor Bazaar rolls fresh instances each time a shop window opens
        seen_hood_affixes = set()
        for _ in range(12):
            stock = get_merchant_stock("faire_armor")
            hood = next(it for it in stock if it.item_id == "vesper_chant_hood")
            seen_hood_affixes.add((hood.affixes[0]["stat"], hood.affixes[0]["value"]))
        self.assertGreater(len(seen_hood_affixes), 1)

        # 4. Sporadic monster item drops (critters never drop, standard monsters sporadic, apex bosses always drop)
        drop_ctrl = CombatController()
        bfly = Butterfly("bf_drop", 0.0, 0.0, seed=1)
        self.assertEqual(drop_ctrl.spawn_monster_item_drop(bfly, rng=_rnd.Random(1), force_drop=True), [])

        skel_drops = 0
        for s in range(100):
            sk = Skeleton(f"sk_d_{s}", 0.0, 0.0, seed=s)
            skel_drops += len(drop_ctrl.spawn_monster_item_drop(sk, rng=_rnd.Random(600 + s)))
        self.assertGreaterEqual(skel_drops, 3)
        self.assertLessEqual(skel_drops, 25)

        yeti = Yeti("yeti_drop", 2.0, 2.0, seed=5)
        y_drops = drop_ctrl.spawn_monster_item_drop(yeti, rng=_rnd.Random(42))
        self.assertEqual(len(y_drops), 1)
        self.assertFalse(y_drops[0].picked_up)

        # 5. Innate signature perks (e.g. Starlight Edge: +2 Magic, Max HP: +6, Stride, All Wards) stack with tattooed affixes
        innate_inv = Inventory()
        claymore = make_inventory_item("starforged_claymore", rng=_rnd.Random(101))
        claymore.stats["Starlight Edge"] = "+2 Magic"
        claymore.stats["Max HP"] = "+6"
        claymore.affixes = [
            {"stat": "magic", "value": 4, "label": "Increases Magic by 4"},
            {"stat": "dexterity", "value": 2, "label": "Increases Dexterity by 2"},
            {"stat": "strength", "value": 5, "label": "Increases Strength by 5"},
        ]
        c_slot = innate_inv.add_item(claymore)
        innate_inv.equip_slot(c_slot)
        c_stats = compute_character_stats(innate_inv)
        self.assertEqual(c_stats.magic, BASE_STAT_VALUE + 6)
        self.assertEqual(c_stats.dexterity, BASE_STAT_VALUE + 2)
        self.assertEqual(c_stats.strength, BASE_STAT_VALUE + 5)
        self.assertEqual(c_stats.max_hp, 26)
        self.assertEqual(c_stats.bonus_max_hp, 6)

        # 6. Every staff (including ivory_stave_of_dying_stars) resolves as a staff pole, and staff spells dispatch true behavior
        from assets.combat.visuals import CombatVisualManager
        from assets.items.magic_catalog import MAGIC_STAFF_CATALOG
        from assets.weapons import weapon_from_inventory_item

        for st_id in ("simple_wooden_staff", "cantors_apprentice_stave", *MAGIC_STAFF_CATALOG.keys()):
            self.assertTrue(CombatVisualManager._is_staff_weapon_id(st_id), f"{st_id} should render as a staff pole!")
        self.assertFalse(CombatVisualManager._is_staff_weapon_id("starforged_claymore"))
        self.assertFalse(CombatVisualManager._is_staff_weapon_id("short_sword"))

        # Ivory Stave of Dying Stars with Adept's Void spawns a player-owned GroundHazard (not a Magic Bolt projectile)
        void_staff_item = make_inventory_item("ivory_stave_of_dying_stars", rng=_rnd.Random(7))
        void_staff_item.spell_id = "adept_void"
        void_staff_item.charges = 6
        void_staff_item.max_charges = 6
        void_ctrl = CombatController()
        void_ctrl.set_equipped_weapon(weapon_from_inventory_item(void_staff_item))
        target_sk = Skeleton("void_target", 0.0, 4.0, seed=1)
        void_evs = void_ctrl.try_attack(0.0, 0.0, 0.0, 0.0, [target_sk], rng=_rnd.Random(3))
        self.assertTrue(any(e.kind == "cast" for e in void_evs))
        self.assertEqual(len(void_ctrl.projectiles), 0)
        self.assertEqual(len(void_ctrl.hazards), 1)
        self.assertTrue(void_ctrl.hazards[0].from_player)
        self.assertEqual(void_ctrl.hazards[0].spell_id, "adept_void")
        self.assertEqual(void_staff_item.charges, 5)

        # Quicksilver-Ferrule Staff with Apprentice's Haste applies the buff directly to PlayerEffectManager
        haste_staff_item = make_inventory_item("quicksilver_ferrule_staff", rng=_rnd.Random(8))
        haste_staff_item.spell_id = "apprentice_haste"
        haste_staff_item.charges = 8
        haste_staff_item.max_charges = 8
        haste_ctrl = CombatController()
        haste_ctrl.set_equipped_weapon(weapon_from_inventory_item(haste_staff_item))
        haste_fx = PlayerEffectManager()
        haste_ctrl.try_attack(0.0, 0.0, 0.0, 0.0, [], rng=_rnd.Random(4), player_effects=haste_fx)
        self.assertEqual(len(haste_ctrl.projectiles), 0)
        self.assertIn("apprentice_haste", haste_fx.active)
        self.assertEqual(haste_staff_item.charges, 7)

        # 7. Concise affix label formatting ("+4 Magic", "+2 Dexterity", "+12% Charge Refresh") including legacy normalization
        from assets.items.rolls import format_affix_label

        self.assertEqual(format_affix_label({"stat": "magic", "value": 4, "label": "Increases Magic by 4"}), "+4 Magic")
        self.assertEqual(format_affix_label({"stat": "dexterity", "value": 2, "label": "+2 Dexterity"}), "+2 Dexterity")
        self.assertEqual(format_affix_label({"stat": "charge_refresh", "value": 12, "label": "Speeds Charge Refresh by 12%"}), "+12% Charge Refresh")
        fresh_magic = make_inventory_item("vesper_chant_hood", rng=_rnd.Random(99))
        self.assertTrue(fresh_magic.affixes[0]["label"].startswith("+"))
        self.assertNotIn("Increases", fresh_magic.affixes[0]["label"])

    def test_smugglers_grotto_tide_and_shattered_keep_shaman_spells(self) -> None:
        """Verify Smuggler's Grotto tidewater + new monsters, and Shattered Keep Banner Shaman multi-target Archmage spells & Sapper."""
        from assets.combat import CombatController
        from assets.magic import SPELL_CATALOG, SpellRank
        from assets.monsters import (
            MONSTER_TYPES,
            BannerShaman,
            BarnacledHulk,
            DrownedDeckhand,
            KeepSapper,
            Ogre,
            SeaHag,
        )
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from world.tomb_dungeon import TombDungeon, TombRoomWorldData

        # 1. Archmage's Haste & Archmage's Enrage are registered Archmage multi-target buffs stronger than lower ranks
        arch_h = SPELL_CATALOG["archmage_haste"]
        arch_e = SPELL_CATALOG["archmage_enrage"]
        self.assertEqual(arch_h.rank, SpellRank.ARCHMAGE)
        self.assertEqual(arch_e.rank, SpellRank.ARCHMAGE)
        self.assertEqual(arch_h.target_type, "all_allies")
        self.assertEqual(arch_e.target_type, "all_allies")
        self.assertGreater(arch_h.speed_multiplier, SPELL_CATALOG["apprentice_haste"].speed_multiplier)
        self.assertGreater(arch_e.damage_bonus, SPELL_CATALOG["adept_enrage"].damage_bonus)

        # 2. All 5 new monsters are registered in MONSTER_TYPES and MONSTER_VISUAL_BUILDERS
        for sp_id in ("barnacled_hulk", "sea_hag", "drowned_deckhand", "keep_sapper", "banner_shaman"):
            self.assertIn(sp_id, MONSTER_TYPES)
            self.assertIn(sp_id, MONSTER_VISUAL_BUILDERS)

        # 3. Banner Shaman single-cast multi-target Archmage's Enrage / Archmage's Haste hits multiple allies at once
        shaman = BannerShaman("bs_1", 0.0, 0.0, seed=2)
        shaman.engaged = True
        sapper = KeepSapper("ks_1", 3.0, 0.0, seed=3)
        ogre = Ogre("og_1", -3.0, 0.0, seed=4)
        casts = shaman.try_cast_archmage_war_chant(0.016, [shaman, sapper, ogre])
        self.assertEqual(len(casts), 1)
        sp_cast, affected = casts[0]
        self.assertIn(sp_cast.id, ("archmage_enrage", "archmage_haste"))
        self.assertEqual(len(affected), 2)
        if sp_cast.id == "archmage_enrage":
            self.assertTrue(sapper.is_enraged and ogre.is_enraged)
            self.assertEqual(ogre.enrage_damage_bonus, arch_e.damage_bonus)
        else:
            self.assertTrue(sapper.is_hasted and ogre.is_hasted)
            self.assertAlmostEqual(ogre.haste_speed_multiplier, arch_h.speed_multiplier)

        # 4. Goblin Sapper uses non-spell ranged physical bomb throw + hit-and-run cycle + explosive detonation;
        #    Sea Hag casts Tidal Bolt & Adept's Slow
        self.assertFalse(sapper.can_cast_magic)
        sapper.engaged = True
        sapper.bomb_cooldown_timer = 0.0
        bombs = sapper.try_ranged_attack(0.016, 8.0, 0.0, 0.0, player_alive=True)
        self.assertEqual(len(bombs), 1)
        self.assertEqual(bombs[0].spell_id, "sapper_bomb")
        self.assertEqual(bombs[0].damage_type, "fire")
        self.assertTrue(bombs[0].is_explosive)
        self.assertGreater(bombs[0].gravity, 0.0)
        # Immediately transitions to "run" phase after throwing, then cycles back to "approach"
        self.assertEqual(sapper.ai_phase, "run")
        keep_room = TombRoomWorldData(TombDungeon.generate(seed=42, theme="shattered_keep").get_room(0))
        for _ in range(50):
            sapper.update_ai(0.05, 8.0, 0.0, keep_room, player_alive=True)
        self.assertEqual(sapper.ai_phase, "approach")

        # Cornered sapper does NOT stutter left/right: randomly either halts cleanly or locks one escape direction
        corner_halts = 0
        corner_locks = 0
        hx_c = keep_room.spec.half_x - 0.8
        hz_c = keep_room.spec.half_z - 0.8
        for seed_i in range(20):
            cs = KeepSapper(f"cs_{seed_i}", hx_c, hz_c, seed=100 + seed_i)
            cs.engaged = True
            cs.ai_phase = "run"
            cs.run_timer = 2.0
            for _ in range(10):
                cs.update_ai(0.05, 0.0, 0.0, keep_room, player_alive=True)
            if cs.ai_phase == "approach":
                corner_halts += 1
            elif cs._flee_lock_dir is not None:
                corner_locks += 1
        self.assertGreater(corner_halts, 0)
        self.assertGreater(corner_locks, 0)
        self.assertEqual(corner_halts + corner_locks, 20)
        # Explosive bomb landing near the player emits an "explosion" CombatEvent
        exp_ctrl = CombatController()
        exp_ctrl.projectiles.append(bombs[0])
        saw_explosion = False
        for _ in range(45):
            evs = exp_ctrl.update(0.05, 8.0, 0.0, 0.0, [], keep_room)
            if any(e.kind == "explosion" for e in evs):
                saw_explosion = True
                break
        self.assertTrue(saw_explosion)

        hag = SeaHag("sh_1", 0.0, 0.0, seed=5)
        hag.engaged = True
        bolts = hag.try_cast_spell(0.016, 6.0, 0.0, 0.0, player_alive=True)
        self.assertEqual(len(bolts), 1)
        self.assertEqual(bolts[0].spell_id, "apprentice_tidal_bolt")
        debuffs = hag.try_cast_debuff(0.016, 6.0, 0.0, player_alive=True)
        self.assertEqual(len(debuffs), 1)
        self.assertEqual(debuffs[0].id, "adept_slow")

        # When a staff-bearing caster (Sea Hag) exhausts all spell charges, she closes in and engages in melee!
        hag.spell_slot.uses_remaining = 0
        hag.debuff_slot.uses_remaining = 0
        self.assertTrue(hag.should_engage_melee_fallback())
        hag_room = TombRoomWorldData(TombDungeon.generate(seed=42, theme="smugglers_grotto").get_room(0))
        hag_melee_dmg = 0
        for _ in range(60):
            hag_melee_dmg += hag.update_ai(0.05, 4.0, 0.0, hag_room, player_alive=True)
        self.assertGreater(hag.x, 1.5)
        self.assertGreater(hag_melee_dmg, 0)

        # 5. Smuggler's Grotto populates Barnacled Hulk, Sea Hag & Drowned Deckhand + rising/ebbing tidewater affects sample_ground()
        grotto = TombDungeon.generate(seed=42, theme="smugglers_grotto")
        grotto_species = {m.species_id for rm in grotto.rooms for m in rm.monsters}
        self.assertTrue({"barnacled_hulk", "sea_hag", "drowned_deckhand"}.issubset(grotto_species))

        g_world = TombRoomWorldData(grotto.get_room(0))
        g_world.update_tide(0.0)
        _, low_in_water = g_world.sample_ground(0.0, 0.0)
        self.assertFalse(low_in_water)
        g_world.update_tide(TombRoomWorldData.TIDE_PERIOD_S * 0.5)
        _, high_in_water = g_world.sample_ground(0.0, 0.0)
        self.assertTrue(high_in_water)

        # At high tide, ground monsters wade at 0.65x instead of stopping, while floating monsters/critters stay at 1.0x
        from assets.monsters import Butterfly, Overseer, Seer

        deckhand = DrownedDeckhand("dh_tide", -4.0, 0.0, seed=1)
        from assets.monsters import Pirate

        living_pirate = Pirate("p_cmp", 0.0, 0.0, seed=1)
        self.assertLess(deckhand.move_speed, living_pirate.move_speed - 0.8)
        self.assertGreater(
            sum(deckhand.attack_damage for _ in range(20)),
            sum(living_pirate.attack_damage for _ in range(20)),
        )
        deckhand.engaged = True
        self.assertAlmostEqual(deckhand.water_speed_multiplier(g_world, -4.0, 0.0), 0.65)
        start_x = deckhand.x
        for _ in range(15):
            deckhand.update_ai(0.05, 4.0, 0.0, g_world, player_alive=True)
        self.assertGreater(deckhand.x, start_x + 0.5)

        hulk = BarnacledHulk("bh_tide", -4.0, 0.0, seed=2)
        hulk.engaged = True
        self.assertAlmostEqual(hulk.water_speed_multiplier(g_world, -4.0, 0.0), 0.65)
        for _ in range(15):
            hulk.update_ai(0.05, 4.0, 0.0, g_world, player_alive=True)
        self.assertGreater(hulk.x, -3.6)

        for flt in (Seer("sr_f", 0.0, 0.0, seed=1), Overseer("ov_f", 0.0, 0.0, seed=2), Butterfly("bf_f", 0.0, 0.0, seed=3)):
            self.assertTrue(flt.floats)
            self.assertAlmostEqual(flt.water_speed_multiplier(g_world, 0.0, 0.0), 1.0)

        # 6. Shattered Keep populates Banner Shaman & Keep Sapper
        keep = TombDungeon.generate(seed=42, theme="shattered_keep")
        keep_species = {m.species_id for rm in keep.rooms for m in rm.monsters}
        self.assertTrue({"banner_shaman", "keep_sapper"}.issubset(keep_species))

    def test_dread_skull_and_archmage_entropic_decay(self) -> None:
        from assets.combat import CombatController
        from assets.magic import SPELL_CATALOG, SpellRank
        from assets.monsters import DreadSkull
        from world.overworld_data import CircleCollider

        # 1. Spell catalog entry & Dread Skull stats
        spell = SPELL_CATALOG["archmage_entropic_decay"]
        self.assertEqual(spell.name, "Archmage's Entropic Decay")
        self.assertEqual(spell.rank, SpellRank.ARCHMAGE)
        self.assertEqual(spell.damage_type, "shadow")

        skull = DreadSkull("ds_test", 0.0, -8.0, seed=7)
        self.assertTrue(skull.floats)
        self.assertEqual(skull.spell_slots[0].max_uses, 2)
        self.assertEqual(skull.spell_slots[0].uses_remaining, 2)
        skull.engaged = True

        # 2. Casting spawns slow 20s homing shadow orb with 50% current-HP hit & dissipation FX
        projs = skull.try_cast_spell(0.05, 0.0, 0.0, 0.0, player_alive=True)
        self.assertEqual(len(projs), 1)
        orb = projs[0]
        self.assertEqual(orb.spell_id, "archmage_entropic_decay")
        self.assertAlmostEqual(orb.max_age, 20.0)
        self.assertAlmostEqual(orb.current_hp_pct, 0.5)
        self.assertTrue(orb.dissipate_fx)
        self.assertGreater(orb.homing_speed, 0.0)
        self.assertLess(orb.homing_speed, 3.0)
        self.assertEqual(skull.spell_slots[0].uses_remaining, 1)

        # 3. Homing steers toward a displaced player & player hit halves current HP (rounded down) + dissipates
        class _OpenWorld:
            def __init__(self, colliders=()):
                self.colliders = list(colliders)

            def sample_ground(self, x: float, z: float):
                return 0.0, False

            def resolve_collisions(self, x: float, z: float, player_radius: float = 0.45):
                for c in self.colliders:
                    dx, dz = x - c.x, z - c.z
                    d = (dx * dx + dz * dz) ** 0.5
                    min_d = c.radius + player_radius
                    if d < min_d:
                        if d < 1e-6:
                            return c.x + min_d, c.z
                        return c.x + (dx / d) * min_d, c.z + (dz / d) * min_d
                return x, z

        combat = CombatController(max_hp=25)
        combat.hp = 21  # 50% rounded down = 10 dmg -> 11 HP remaining
        combat.projectiles.append(orb)
        ow = _OpenWorld()
        # Steer orb toward player moved off-axis to (3.0, 0.0, -7.5)
        evs = combat.update(0.05, 3.0, 0.0, -7.5, [], ow)
        self.assertGreater(orb.vx, 1.5, "Entropic Decay orb must home toward player's new X position")
        # Now place player right in the orb's path -> deals 10 dmg and dissipates
        orb.x, orb.y, orb.z = 3.0, 1.0, -7.5
        evs = combat.update(0.05, 3.0, 0.0, -7.5, [], ow)
        self.assertEqual(combat.hp, 11)
        self.assertTrue(any(e.kind == "entropic_dissipate" for e in evs))
        self.assertEqual(len(combat.projectiles), 0)

        # 4. Obstacle collision dissipates the orb without harming the player
        pillar_world = _OpenWorld(colliders=[CircleCollider(0.0, -4.0, 1.0)])
        orb2 = spell.cast("ds_test", "Dread Skull", (0.0, 1.0, -5.2), (0.0, 1.0, 0.0), seq=2)[0]
        combat.projectiles.append(orb2)
        hp_before = combat.hp
        evs2 = combat.update(0.05, 0.0, 0.0, 4.0, [], pillar_world)
        self.assertEqual(combat.hp, hp_before)
        self.assertTrue(any(e.kind == "entropic_dissipate" for e in evs2))
        self.assertEqual(len(combat.projectiles), 0)

        # 5. Duration expiry (20s) dissipates the orb cleanly without harming the player
        orb3 = spell.cast("ds_test", "Dread Skull", (0.0, 1.0, -10.0), (0.0, 1.0, 10.0), seq=3)[0]
        orb3.age = 19.98
        combat.projectiles.append(orb3)
        evs3 = combat.update(0.05, 0.0, 0.0, 10.0, [], ow)
        self.assertEqual(combat.hp, hp_before)
        self.assertTrue(any(e.kind == "entropic_dissipate" for e in evs3))
        self.assertEqual(len(combat.projectiles), 0)

    def test_inventory_get_equipped_for_item_ctrl_compare(self) -> None:
        from core.inventory import Inventory, InventoryItem

        inv = Inventory()
        # Equip a pair of pants (armor:legs) and a weapon
        eq_pants = InventoryItem(
            item_id="leather_greaves",
            name="Leather Greaves",
            category="armor",
            subtype="legs",
            stats={"Defense": "+2", "Slot": "Legs"},
            equipped=True,
        )
        inv.add_item(eq_pants)

        # Unequipped prospective pants (e.g. from backpack or merchant stock) match equipped pants
        shop_pants = InventoryItem(
            item_id="iron_greaves",
            name="Iron Greaves",
            category="armor",
            subtype="legs",
            stats={"Defense": "+4", "Slot": "Legs"},
            equipped=False,
        )
        self.assertIs(inv.get_equipped_for_item(shop_pants), eq_pants)

        # Already-equipped item returns None (no redundant self-comparison)
        self.assertIsNone(inv.get_equipped_for_item(eq_pants))

        # Different armor slot (head) with nothing equipped returns None
        shop_helm = InventoryItem(
            item_id="iron_helm",
            name="Iron Helm",
            category="armor",
            subtype="helm",
            stats={"Defense": "+3", "Slot": "Head"},
            equipped=False,
        )
        self.assertIsNone(inv.get_equipped_for_item(shop_helm))

        # Non-equippable consumable returns None
        potion = InventoryItem(
            item_id="health_potion",
            name="Health Potion",
            category="consumable",
            subtype="potion",
        )
        self.assertIsNone(inv.get_equipped_for_item(potion))

    def test_lantern_fen_expansion_and_bell_shrine(self) -> None:
        from assets.monsters import Critter, LanternTurtle
        from core.interactions import resolve_contextual_interaction
        from world.bell_shrine_data import (
            BELL_SHRINE_CEIL_Y,
            BELL_SHRINE_ENTRY_SPAWN,
            BELL_SHRINE_EXIT_POS,
            BELL_SHRINE_ROPE_POS,
            BellShrineWorldData,
        )
        from world.overworld_data import BELL_SHRINE_EXTERIOR_PORTAL

        # 1. All 3 new Lantern Fen landmarks exist in the fen biome
        fen_lm_ids = {lm.id for lm in self.world.landmarks if lm.biome == "fen"}
        for req_lm in ("fen_stilt_house", "fen_bell_shrine", "fen_witch_clearing"):
            self.assertIn(req_lm, fen_lm_ids)

        # 2. Old Wick (lamplighter) and Bog-Witch Maren (swamp_hag) exist in overworld_npcs
        by_npc = {n.npc_id: n for n in self.world.overworld_npcs}
        self.assertIn("lamplighter_wick", by_npc)
        self.assertEqual(by_npc["lamplighter_wick"].role, "lamplighter")
        self.assertIn("bog_witch_maren", by_npc)
        self.assertEqual(by_npc["bog_witch_maren"].role, "swamp_hag")

        # 3. Passive Lantern Turtles spawn in Lantern Fen
        turtles = [m for m in self.world.monsters if m.species_id == "lantern_turtle"]
        self.assertGreaterEqual(len(turtles), 2)
        for t in turtles:
            self.assertIsInstance(t, LanternTurtle)
            self.assertIsInstance(t, Critter)
            self.assertEqual(t.temperament, "passive")
            self.assertEqual(dominant_biome(t.x, t.z), "fen")

        # 4. Sunken Bell-Shrine exterior entrance & oversized interior data
        bx, bz, _ = BELL_SHRINE_EXTERIOR_PORTAL
        self.assertEqual(dominant_biome(bx, bz), "fen")
        self.assertTrue(self.world.is_near_bell_shrine_entrance(bx, bz))
        shrine = BellShrineWorldData()
        self.assertGreaterEqual(BELL_SHRINE_CEIL_Y, 12.0)
        _, dry_center = shrine.sample_ground(0.0, 0.0)
        self.assertFalse(dry_center)
        _, wet_corner = shrine.sample_ground(4.5, 4.5)
        self.assertTrue(wet_corner)
        self.assertTrue(shrine.is_near_exit(*BELL_SHRINE_EXIT_POS))
        self.assertTrue(shrine.is_near_bell_rope(*BELL_SHRINE_ROPE_POS))
        ix_ring = resolve_contextual_interaction(
            zone="bell_shrine",
            px=BELL_SHRINE_ROPE_POS[0],
            py=0.0,
            pz=BELL_SHRINE_ROPE_POS[1],
            facing_deg=0.0,
            world_data=self.world,
            bell_shrine_data=shrine,
        )
        self.assertIsNotNone(ix_ring)
        self.assertEqual(ix_ring.kind, "bell_shrine_ring")
        ix_exit = resolve_contextual_interaction(
            zone="bell_shrine",
            px=BELL_SHRINE_EXIT_POS[0],
            py=0.0,
            pz=BELL_SHRINE_EXIT_POS[1],
            facing_deg=0.0,
            world_data=self.world,
            bell_shrine_data=shrine,
        )
        self.assertIsNotNone(ix_exit)
        self.assertEqual(ix_exit.kind, "bell_shrine_exit")
        self.assertEqual(len(BELL_SHRINE_ENTRY_SPAWN), 3)

        # 5. Pulling the rope descends the bare stone elevator to the Sunken Undercroft and back up!
        self.assertEqual(shrine.level, "upper")
        self.assertEqual(shrine.start_elevator(), "descending")
        self.assertTrue(shrine.is_riding_elevator)
        self.assertFalse(shrine.is_near_exit(*BELL_SHRINE_EXIT_POS))
        # Mid-ride swaps to lower level; full 20s duration completes arrival
        shrine.tick_elevator(10.2)
        self.assertEqual(shrine.level, "lower")
        self.assertTrue(shrine.is_riding_elevator)
        arrived = shrine.tick_elevator(10.2)
        self.assertEqual(arrived, "arrived_lower")
        self.assertFalse(shrine.is_riding_elevator)
        # Ascend back to upper belfry
        self.assertEqual(shrine.start_elevator(), "ascending")
        shrine.tick_elevator(10.2)
        self.assertEqual(shrine.level, "upper")
        self.assertEqual(shrine.tick_elevator(10.2), "arrived_upper")
        self.assertFalse(shrine.is_riding_elevator)

        # 6. Desecrated Fane portal in Sunken Undercroft & 25-room monsterless dungeon generation
        from world.bell_shrine_data import BELL_SHRINE_FANE_PORTAL_POS
        shrine.level = "lower"
        self.assertTrue(shrine.is_near_fane_entrance(*BELL_SHRINE_FANE_PORTAL_POS))
        ix_fane = resolve_contextual_interaction(
            zone="bell_shrine",
            px=BELL_SHRINE_FANE_PORTAL_POS[0],
            py=0.0,
            pz=BELL_SHRINE_FANE_PORTAL_POS[1],
            facing_deg=0.0,
            world_data=self.world,
            bell_shrine_data=shrine,
        )
        self.assertIsNotNone(ix_fane)
        self.assertEqual(ix_fane.kind, "enter_dungeon")
        self.assertEqual(ix_fane.target, "desecrated_fane")

        fane = TombDungeon.generate(num_rooms=25, seed=77, theme="desecrated_fane")
        self.assertEqual(len(fane.rooms), 25)
        self.assertEqual(fane.display_name, "Desecrated Fane")
        self.assertEqual(fane.get_room(0).name, "Drowned Narthex")
        sanctum = next(r for r in fane.rooms if r.archetype == "sun_sanctum")
        self.assertEqual(sanctum.name, "Sanctum of the Drowned Star")
        # Elusive Machine Elves haunt the drowned chambers of Desecrated Fane (alongside loot chests)
        combat_monsters = [m for rm in fane.rooms for m in rm.monsters if m.species_id != "loot_chest"]
        self.assertGreater(len(combat_monsters), 0)
        self.assertEqual({m.species_id for m in combat_monsters}, {"machine_elf"})

    def test_candelabra_wraith_sconce_crawler_and_chapel_spawns(self) -> None:
        from assets.monsters import CandelabraWraith, SconceCrawler, spawn_monster
        from world.tomb_dungeon import TombDungeon

        # 1. Candelabra Wraith starts with 5 lit candles; each cast snuffs one out!
        wraith = spawn_monster("candelabra_wraith", "cw_test", 0.0, 0.0, seed=11)
        self.assertIsInstance(wraith, CandelabraWraith)
        self.assertEqual(wraith.lit_candle_count, 5)
        wraith.engaged = True
        # Tick at mid-range (hover-strafe band 5..9.5u), close (flee), and far (approach)
        wraith.update_ai(0.1, 0.0, 7.0, self.world, player_alive=True)
        wraith.update_ai(0.1, 0.0, 2.0, self.world, player_alive=True)
        wraith.update_ai(0.1, 0.0, 12.0, self.world, player_alive=True)
        projs = wraith.try_cast_spell(0.1, 0.0, 0.0, 7.0, player_alive=True)
        self.assertTrue(len(projs) > 0)
        self.assertEqual(wraith.lit_candle_count, 4)

        # 2. Sconce-Crawler starts disguised & motionless until player enters ambush range or attacks
        crawler = spawn_monster("sconce_crawler", "sc_test", 0.0, 0.0, seed=19)
        self.assertIsInstance(crawler, SconceCrawler)
        self.assertTrue(crawler.disguised)
        self.assertEqual(crawler.unfold_progress, 0.0)
        crawler.update_ai(0.2, 20.0, 20.0, self.world, player_alive=True)
        self.assertTrue(crawler.disguised)
        self.assertEqual(crawler.unfold_progress, 0.0)
        # Step inside ambush range (<= 6.2u): awakens and unfolds iron spider legs!
        crawler.update_ai(0.2, 0.0, 4.0, self.world, player_alive=True)
        self.assertFalse(crawler.disguised)
        self.assertTrue(crawler.engaged)
        self.assertGreater(crawler.unfold_progress, 0.0)

        # 3. Forsaken Chapel populates both Candelabra Wraiths and Sconce-Crawlers
        chapel = TombDungeon.generate(num_rooms=25, seed=77, theme="forsaken_chapel")
        species = {m.species_id for rm in chapel.rooms for m in rm.monsters}
        self.assertIn("candelabra_wraith", species)
        self.assertIn("sconce_crawler", species)

    def test_summoning_spell_taxonomy_and_inverted_combat(self) -> None:
        import random
        from assets.combat.controller import CombatController
        from core.player_effects import PlayerEffectManager
        from assets.magic import SPELL_CATALOG, SpellRank, SummonSpell
        from assets.monsters import Skeleton, UndeadCleric

        expected = {
            "apprentice_summon_skeleton": (SpellRank.APPRENTICE, "skeleton", 0.0),
            "apprentice_summon_zombie": (SpellRank.APPRENTICE, "zombie", 0.0),
            "adept_summon_werebear": (SpellRank.ADEPT, "brown_bear", 0.0),
            "adept_summon_gargoyle": (SpellRank.ADEPT, "chapel_guardian", 0.0),
            "archmage_summon_fiend": (SpellRank.ARCHMAGE, "brimstone_imp", 0.50),
            "archmage_summon_stone_golem": (SpellRank.ARCHMAGE, "petrified_golem", 0.0),
            "wizard_summon_undead_cleric": (SpellRank.WIZARD, "undead_cleric", 0.0),
        }
        for sp_id, (rank, species_id, h_chance) in expected.items():
            self.assertIn(sp_id, SPELL_CATALOG)
            sp = SPELL_CATALOG[sp_id]
            self.assertIsInstance(sp, SummonSpell)
            self.assertEqual(sp.rank, rank)
            self.assertEqual(sp.summon_species, species_id)
            self.assertAlmostEqual(sp.hostile_chance, h_chance, places=2)

        # 50/50 hostile backfire on Archmage's Summon Fiend
        fiend_sp = SPELL_CATALOG["archmage_summon_fiend"]
        rng = random.Random(42)
        friendly_count = 0
        hostile_count = 0
        for _ in range(40):
            m, is_hostile = fiend_sp.spawn_summon(0.0, 0.0, 0.0, rng=rng)
            if not is_hostile:
                friendly_count += 1
                self.assertTrue(m.is_player_ally)
            else:
                hostile_count += 1
                self.assertFalse(m.is_player_ally)
                self.assertEqual(m.temperament, "aggressive")
                self.assertTrue(m.engaged)
        self.assertGreater(friendly_count, 5)
        self.assertGreater(hostile_count, 5)

        # Summoned Undead Cleric inherits full base HP/stats, heals the PLAYER, and never gets hit by player melee
        cleric_sp = SPELL_CATALOG["wizard_summon_undead_cleric"]
        base_cleric = UndeadCleric("base_c", 0.0, 0.0)
        summoned_cleric, is_hostile_c = cleric_sp.spawn_summon(1.0, 1.0, 0.0, rng=random.Random(1))
        self.assertFalse(is_hostile_c)
        self.assertTrue(summoned_cleric.is_player_ally)
        self.assertEqual(summoned_cleric.max_hp, base_cleric.max_hp)

        cc = CombatController()
        cc.hp = max(1, cc.max_hp - 12)
        pe = PlayerEffectManager()
        enemy = Skeleton("hostile_sk", 3.0, 1.0, seed=5)
        enemy.temperament = "aggressive"
        monsters = [summoned_cleric, enemy]

        # Player melee swing toward summoned cleric does NOT damage player-friendly summon
        hp_before = summoned_cleric.hp
        cc.try_attack(0.0, 0.0, 0.0, 45.0, monsters, rng=random.Random(2))
        self.assertEqual(summoned_cleric.hp, hp_before)

        # Tick combat: summoned cleric heals player AND engages hostile skeleton
        hp_player_before = cc.hp
        events = cc.update(0.05, 0.0, 0.0, 0.0, monsters, self.world, player_effects=pe)
        self.assertGreater(cc.hp, hp_player_before)
        self.assertTrue(any(ev.kind == "buff" and ev.target_name == "player" for ev in events))

    def test_mercenaries_whirlwind_stealth_phase_hiring_inventory_and_permadeath(self) -> None:
        import random
        from assets.combat.controller import CombatController
        from assets.items import make_inventory_item
        from assets.monsters import Skeleton
        from assets.monsters.mercenary import BarbarianMercenary, Mercenary, RogueMercenary
        from assets.npcs.townsfolk import make_faire_merchants
        from assets.professions.core import PlayerProfile
        from core.currency import Currency
        from core.inventory import Inventory
        from ui.mercenary_ui import hire_mercenary, transfer_item_between_inventories

        # 1. Captain Vane is stationed at the Grand Merchant Faire
        merchants = make_faire_merchants(0.0, 0.0, lambda x, z: 0.0)
        vane = next((n for n in merchants if n.npc_id == "merchant_vane"), None)
        self.assertIsNotNone(vane)
        self.assertEqual(vane.shop_id, "faire_mercenaries")

        # 2. Hiring Barbarian deducts currency; equipping gear boosts stats; replacing returns gear
        purse = Currency(total_copper=600)
        player_inv = Inventory()
        sword = make_inventory_item("longsword", rng=random.Random(3))
        helm = make_inventory_item("rune_etched_barbute", rng=random.Random(4))
        player_inv.add_item(sword)
        player_inv.add_item(helm)

        ok, msg, barb, ov = hire_mercenary("merc_barbarian", purse, player_inv, None, 0.0, 0.0, 0.0)
        self.assertTrue(ok)
        self.assertIsInstance(barb, BarbarianMercenary)
        self.assertEqual(ov, [])
        self.assertEqual(purse.total_copper, 350)

        # Torvald starts with Tundra Gothic Axe (Common, Two-Handed) equipped in his inventory by default!
        from assets.weapons.base import weapon_from_inventory_item
        default_axe = barb.inventory.get_equipped("weapon")
        self.assertIsNotNone(default_axe)
        self.assertEqual(default_axe.item_id, "tundra_gothic_axe")
        self.assertEqual(default_axe.name, "Tundra Gothic Axe")
        self.assertTrue(weapon_from_inventory_item(default_axe).two_handed)

        # Transfer sword & helm from player inventory to Barbarian (slots 1 & 2, after default axe at slot 0)
        ok_t1, _ = transfer_item_between_inventories(player_inv, barb.inventory, 0)
        ok_t2, _ = transfer_item_between_inventories(player_inv, barb.inventory, 1)
        self.assertTrue(ok_t1 and ok_t2)
        base_def = barb.defense
        ok_eq1, _ = barb.inventory.equip_slot(1)
        ok_eq2, _ = barb.inventory.equip_slot(2)
        self.assertTrue(ok_eq1 and ok_eq2)
        barb.sync_gear_stats()
        self.assertGreater(barb.defense, base_def)

        # Save/load round-trip on PlayerProfile preserves mercenary + equipped gear
        prof = PlayerProfile()
        prof.mercenary_data = barb.to_save_dict()
        loaded = PlayerProfile.from_dict(prof.to_dict())
        self.assertIsInstance(loaded.mercenary_data, dict)
        restored = Mercenary.from_save_dict(loaded.mercenary_data, 0.0, 0.0, 0.0)
        self.assertIsInstance(restored, BarbarianMercenary)
        self.assertIsNotNone(restored.inventory.get_equipped("weapon"))
        self.assertIsNotNone(restored.inventory.get_equipped("armor", "head"))

        # Barbarian Whirlwind AoE cleaves multiple nearby enemies
        e1 = Skeleton("ww_sk1", 1.2, 0.0, seed=10)
        e2 = Skeleton("ww_sk2", -1.2, 0.5, seed=11)
        e1.temperament = "aggressive"
        e2.temperament = "aggressive"
        barb.whirlwind_cooldown_timer = 0.0
        ww_hits = barb.try_whirlwind(0.05, [e1, e2])
        self.assertEqual(len(ww_hits), 2)
        self.assertGreater(barb.whirlwind_timer, 0.0)

        # Replacing Barbarian with Rogue returns Barbarian's 2 items to player_inv
        ok_rep, _, rogue, ov2 = hire_mercenary("merc_rogue", purse, player_inv, barb, 0.0, 0.0, 0.0)
        self.assertTrue(ok_rep)
        self.assertIsInstance(rogue, RogueMercenary)
        self.assertEqual(ov2, [])
        self.assertEqual(purse.total_copper, 100)
        self.assertGreaterEqual(sum(1 for s in player_inv.active_bag.slots if s is not None), 2)

        # Rogue conditional stealth phase: starts solid, triggers on ambush (unengaged foe) or low HP
        self.assertFalse(rogue.stealth_active)
        unengaged_foe = Skeleton("ambush_sk", 4.0, 0.0, seed=19)
        unengaged_foe.engaged = False
        self.assertEqual(rogue.tick_stealth(0.05, target_enemy=unengaged_foe), "ambush")
        self.assertTrue(rogue.stealth_active)
        rng_r = random.Random(123)
        phased = 0
        for _ in range(120):
            rogue.hp = rogue.max_hp
            actual, _ = rogue.take_damage(4, 1.0, 0.0, rng=rng_r)
            if rogue.last_hit_phased:
                self.assertEqual(actual, 0)
                phased += 1
        self.assertGreater(phased, 12)
        self.assertLess(phased, 55)
        # Low-HP reflex also triggers stealth once cooldown expires
        rogue.stealth_active = False
        rogue.stealth_timer = 0.0
        rogue.stealth_cooldown = 0.0
        rogue.hp = max(1, int(rogue.max_hp * 0.40))
        self.assertEqual(rogue.tick_stealth(0.05, target_enemy=None), "low_hp")
        self.assertTrue(rogue.stealth_active)

        # Permadeath drops all equipped & bagged gear onto the ground permanently
        # First verify a living mercenary in a tomb vestibule NEVER seals the room's doors!
        from world.tomb_dungeon import TombDungeon
        chapel = TombDungeon.generate(num_rooms=5, seed=17, theme="forsaken_chapel")
        vestibule = chapel.rooms[0]
        self.assertEqual(vestibule.remaining_combat_monsters, 0)
        vestibule.monsters.append(rogue)
        self.assertEqual(vestibule.remaining_combat_monsters, 0)
        self.assertTrue(vestibule.combat_cleared)
        self.assertTrue(vestibule.is_solved)

        self.assertIsNotNone(rogue.inventory.get_equipped("weapon"))
        self.assertEqual(rogue.inventory.get_equipped("weapon").item_id, "twin_daggers")
        transfer_item_between_inventories(player_inv, rogue.inventory, 0)
        transfer_item_between_inventories(player_inv, rogue.inventory, 1)
        rogue.inventory.equip_slot(1)
        cc = CombatController()
        rogue.hp = 0
        events = cc.update(0.05, 0.0, 0.0, 0.0, [rogue], self.world)
        self.assertTrue(rogue.removed)
        self.assertEqual(len(cc.item_drops), 3)
        self.assertTrue(any(ev.kind == "merc_died" for ev in events))

    def test_chat_slash_commands_and_sit_emote(self) -> None:
        from assets.npcs.mmo_sim import MMOSimulator
        from core.chat_commands import EMOTE_REGISTRY, list_emote_commands, parse_chat_input

        self.assertIn("sit", EMOTE_REGISTRY)
        self.assertIn("/sit", list_emote_commands())

        # Empty / whitespace input
        self.assertEqual(parse_chat_input("").kind, "empty")
        self.assertEqual(parse_chat_input("   ").kind, "empty")

        # Arbitrary chat message
        chat_sub = parse_chat_input("Hello by the bonfire!")
        self.assertEqual(chat_sub.kind, "chat")
        self.assertEqual(chat_sub.text, "Hello by the bonfire!")
        self.assertIsNone(chat_sub.emote_id)

        # /sit emote (case-insensitive)
        for raw in ("/sit", "/SIT", "  /Sit  "):
            sub = parse_chat_input(raw)
            self.assertEqual(sub.kind, "emote")
            self.assertEqual(sub.emote_id, "sit")
            self.assertEqual(sub.command, "sit")
            self.assertIn("cross-legged", sub.text)

        # Unknown slash command returns helpful error listing available emotes
        err = parse_chat_input("/backflip")
        self.assertEqual(err.kind, "error")
        self.assertIn("/sit", err.text)

        # Player chat message flows into MMOSimulator All & Dialogue tabs
        sim = MMOSimulator(self.world)
        sim.push_dialogue("You", "Emerald Valley", "Warm fire tonight!", rgb=(162, 242, 186))
        self.assertTrue(any(m.sender == "You" and m.text == "Warm fire tonight!" for m in sim.all_messages("all")))
        self.assertTrue(any(m.sender == "You" and m.text == "Warm fire tonight!" for m in sim.all_messages("dialogue")))

    def test_expanded_emergent_dialogue_cross_zone_weather_and_encounters(self) -> None:
        from assets.npcs.mmo_sim import _IDLE_LINES, _PERSONALITY_LINES, MMOSimulator
        from core.dialogue_grammar import (
            BASE_RULES,
            build_biome_context,
            build_emergence_context,
            expand_grammar,
        )
        from core.emergence import WORLD_PULSE_CATALOG, EmergenceManager

        rng = random.Random(2026)

        # 1. All 8 live dungeons are represented and legacy placeholder dungeon names are gone
        dungeons = set(BASE_RULES["dungeon"])
        self.assertEqual(
            dungeons,
            {
                "Sunken Sun Tomb",
                "Echoing Caverns",
                "The Ossuary",
                "Shattered Keep",
                "Smuggler's Grotto",
                "Astral Realm",
                "Forsaken Chapel",
                "Desecrated Fane",
            },
        )
        for slot in ("zone_weather_report", "dungeon_sighting", "monster_quirk", "faire_chatter", "interior_note"):
            self.assertIn(slot, BASE_RULES)
            self.assertGreaterEqual(len(BASE_RULES[slot]), 8)
            for entry in BASE_RULES[slot]:
                self.assertNotIn("#", expand_grammar(entry, rng=rng))

        # 2. All 13 biomes have rich idle lines, World Pulses, and clean cross-zone exclusion
        pulse_biomes = {p.biome_id for p in WORLD_PULSE_CATALOG}
        self.assertEqual(pulse_biomes, set(BIOME_IDS))
        self.assertEqual(set(_IDLE_LINES.keys()), set(BIOME_IDS))
        for bid in BIOME_IDS:
            self.assertGreaterEqual(len(_IDLE_LINES[bid]), 10, f"Sparse idle lines for {bid}")
            for phase in ("DAWN", "DAY", "SUNSET", "NIGHT"):
                b_ctx = build_biome_context(bid, phase_name=phase)
                self.assertNotIn(b_ctx["biome_name"], b_ctx["other_biome"])
                for p_tpls in _PERSONALITY_LINES.values():
                    for tpl in p_tpls:
                        out = expand_grammar(tpl, rng=rng, context=b_ctx)
                        self.assertNotIn("#", out)

        # 3. Cross-zone weather, Notice Board rumors, and angler PB records flow cleanly into dialogue
        em = EmergenceManager(seed=314)
        em.record_fish_catch("trout_wizard", "Emerald Bass", 54.2)
        for bid in BIOME_IDS:
            ow = em.sample_other_biome_weather(exclude_biome=bid, rng=rng)
            self.assertIsNotNone(ow)
            b_ctx = build_biome_context(bid, phase_name="SUNSET")
            self.assertNotIn(str(b_ctx["biome_name"]), ow)
        self.assertIsNotNone(em.sample_notice_rumor(rng=rng))
        self.assertIn("trout_wizard", em.sample_fish_record_rumor(rng=rng) or "")

        em_ctx, reactive = build_emergence_context(em, "forest_rowan", rng=rng, biome_id="dark_forest")
        self.assertIn("other_biome_weather", em_ctx)
        self.assertIn("notice_rumor", em_ctx)
        self.assertIn("fish_record_rumor", em_ctx)
        for tpl in reactive:
            expanded = expand_grammar(tpl, rng=rng, context=em_ctx)
            self.assertNotIn("#", expanded)

        # 4. MMOSimulator cross-zone world chat & live explorer path-crossing pair tuples
        sim = MMOSimulator(self.world, seed=88)
        sim.emergence = em
        # Trigger remote cross-zone chat while local player stands in Red-Rock Mesa
        before_dlg = len(sim.all_messages("dialogue"))
        sim._remote_chat_cooldown = 0.01
        sim._pair_chat_cooldown = 99.0
        for sp in sim.players:
            sp.chat_cooldown = 99.0  # suppress local-radius chatter so remote chime-in is isolated
            sp.greet_cooldown = 99.0
        sim.update(0.05, 0.0, 0.0, "DAY")
        after_msgs = sim.all_messages("dialogue")
        self.assertEqual(len(after_msgs), before_dlg + 1)
        self.assertNotEqual(after_msgs[-1].biome, "Red-Rock")
        self.assertNotIn("#", after_msgs[-1].text)

        # Co-locate two active explorers near the player to trigger path-crossing greeting + pair tuple
        active_roamers = [p for p in sim.players if not p.in_tavern][:2]
        a, b = active_roamers[0], active_roamers[1]
        a.x, a.z = 4.0, 4.0
        b.x, b.z = 5.2, 4.2
        a.state = "roam"
        a.speech_until = 0.0
        a.greet_cooldown = 99.0
        b.greet_cooldown = 99.0
        sim._pair_chat_cooldown = 0.0
        sim._remote_chat_cooldown = 99.0
        pairs_before = list(em.pair_tuples)
        sim.update(0.05, 3.0, 3.0, "SUNSET")
        self.assertNotEqual(em.pair_tuples[-1], pairs_before[-1])
        self.assertEqual({em.pair_tuples[-1][0], em.pair_tuples[-1][1]}, {a.profile.handle, b.profile.handle})
        self.assertIn(b.profile.handle, a.speech_text)

    def test_time_magic_archmage_stop_wizard_unwind_and_machine_elf(self) -> None:
        import json
        import math
        import os
        import random
        from assets.combat.controller import CombatController
        from assets.items import MAGIC_ITEM_CATALOG
        from assets.items.rolls import NON_WEAPON_CHARGE_SPELL_POOL
        from assets.magic import ArchmageStop, SPELL_CATALOG, SpellRank, WizardUnwind
        from assets.monsters import Goblin, MONSTER_TYPES, MachineElf, Skeleton
        from assets.monsters.mercenary import BarbarianMercenary, RogueMercenary
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from assets.weapons.base import weapon_from_inventory_item
        from core.inventory import InventoryItem
        from core.player_effects import PlayerEffectManager
        from world.tomb_dungeon import OVERWORLD_EXIT_ID, TombDungeon

        # 1. Spell taxonomy & item pool integration
        self.assertIn("archmage_stop", SPELL_CATALOG)
        self.assertIn("wizard_unwind", SPELL_CATALOG)
        stop_sp = SPELL_CATALOG["archmage_stop"]
        unwind_sp = SPELL_CATALOG["wizard_unwind"]
        self.assertIsInstance(stop_sp, ArchmageStop)
        self.assertIsInstance(unwind_sp, WizardUnwind)
        self.assertEqual(stop_sp.rank, SpellRank.ARCHMAGE)
        self.assertEqual(stop_sp.school, "buff")
        self.assertEqual(stop_sp.effect_type, "debuff")
        self.assertEqual(stop_sp.target_type, "enemy")
        self.assertFalse(stop_sp.is_beneficial)
        self.assertFalse(stop_sp.is_restorative)
        self.assertAlmostEqual(stop_sp.buff_duration, 10.0)
        self.assertAlmostEqual(stop_sp.speed_multiplier, 0.0)
        self.assertEqual(stop_sp.max_uses, 5)
        self.assertIsNone(stop_sp.recharge_seconds)
        self.assertEqual(stop_sp.aura_style, "overhead_clock")
        self.assertEqual(stop_sp.icon_style, "analog_clock")
        self.assertTrue(getattr(stop_sp, "is_time_stop", False))

        self.assertEqual(unwind_sp.rank, SpellRank.WIZARD)
        self.assertEqual(unwind_sp.school, "buff")
        self.assertEqual(unwind_sp.effect_type, "unwind")
        self.assertFalse(unwind_sp.is_restorative)
        self.assertIn("wizard_unwind", {e.spell_id for e in NON_WEAPON_CHARGE_SPELL_POOL})
        qs_pool = {e.spell_id for e in MAGIC_ITEM_CATALOG["quicksilver_ferrule_staff"]._spec.spell_pool}
        iv_pool = {e.spell_id for e in MAGIC_ITEM_CATALOG["ivory_stave_of_dying_stars"]._spec.spell_pool}
        self.assertIn("archmage_stop", qs_pool)
        self.assertIn("archmage_stop", iv_pool)
        self.assertIn("wizard_unwind", iv_pool)

        # 2. Machine Elf stats, diminutive scale (~half Goblin), evasive AI, and 5-cast Stop cap
        self.assertIn("machine_elf", MONSTER_TYPES)
        self.assertIn("machine_elf", MONSTER_VISUAL_BUILDERS)
        gob = Goblin("gob_ref", 0.0, 0.0)
        elf = MachineElf("elf_1", 0.0, 4.0, seed=2)
        self.assertEqual(elf.family, "fiend")
        self.assertEqual(elf.max_hp, 4)
        self.assertEqual(elf.attack_damage, 0)
        self.assertLess(elf.collision_radius, gob.collision_radius * 0.65)
        self.assertLess(elf.overhead_fx_height, 1.1)
        self.assertEqual(elf.stop_slot.uses_remaining, 5)

        # Approaching within retreat_range makes Machine Elf actively retreat away from direct combat
        d0 = math.hypot(elf.x - 0.0, elf.z - 0.0)
        for _ in range(12):
            elf.update_ai(0.05, 0.0, 0.0, self.world, player_alive=True)
        d1 = math.hypot(elf.x - 0.0, elf.z - 0.0)
        self.assertGreater(d1, d0 + 0.35)

        # Casts Archmage's Stop up to 5 times and then depletes permanently
        cast_elf = MachineElf("elf_caster", 0.0, 6.0, seed=4)
        cast_elf.engaged = True
        for expected_rem in (4, 3, 2, 1, 0):
            cast_elf.stop_slot.cooldown_timer = 0.0
            res_cast = cast_elf.try_cast_stop(0.05, 0.0, 0.0, (), player_alive=True, player_is_stopped=False)
            self.assertIsNotNone(res_cast)
            self.assertEqual(res_cast[1], "player")
            self.assertEqual(cast_elf.stop_slot.uses_remaining, expected_rem)
        cast_elf.stop_slot.cooldown_timer = 0.0
        self.assertTrue(cast_elf.stop_slot.is_depleted)
        self.assertIsNone(cast_elf.try_cast_stop(0.05, 0.0, 0.0, (), player_alive=True, player_is_stopped=False))

        # 3. Placed in two dungeons (Astral Realm & Desecrated Fane) and absent from The Ossuary and overworld
        astral_d = TombDungeon.generate(num_rooms=25, seed=108, theme="astral_realm")
        fane_d = TombDungeon.generate(num_rooms=25, seed=108, theme="desecrated_fane")
        ossuary_d = TombDungeon.generate(num_rooms=25, seed=108, theme="the_ossuary")
        self.assertIn("machine_elf", {m.species_id for r in astral_d.rooms for m in r.monsters})
        self.assertIn("machine_elf", {m.species_id for r in fane_d.rooms for m in r.monsters})
        self.assertNotIn("machine_elf", {m.species_id for r in ossuary_d.rooms for m in r.monsters})
        self.assertNotIn("machine_elf", {m.species_id for m in self.world.monsters})

        # 4. Archmage's Stop combat & aggression schemas (monster -> ally/player, player/merc -> monster)
        cc = CombatController()
        pe = PlayerEffectManager()
        hostile_elf = MachineElf("hostile_elf", 0.0, 7.0, seed=7)
        rogue = RogueMercenary("merc_rogue_1", 0.0, 3.5, 0.0)
        rogue.stealth_active = True
        rogue.stealth_timer = 5.0
        monsters = [hostile_elf, rogue]

        # Closer mercenary is stopped first; then after cooldown, player is stopped!
        ev1 = cc.update(0.05, 0.0, 0.0, 0.0, monsters, self.world, player_effects=pe)
        self.assertTrue(rogue.is_stopped)
        self.assertAlmostEqual(rogue.stop_timer, 10.0, delta=0.15)
        self.assertFalse(pe.is_stopped)
        self.assertTrue(any(e.kind == "debuff" and rogue.name in e.target_name for e in ev1))

        # Stopped RogueMercenary cannot evade via stealth-phase, takes normal damage without knockback slide, and cannot self-counter
        rx_before, rz_before = rogue.x, rogue.z
        rng_hit = random.Random(99)
        for _ in range(25):
            rogue.hp = rogue.max_hp
            dmg_taken, _ = rogue.take_damage(3, 0.0, 0.0, knockback=5.0, rng=rng_hit)
            self.assertFalse(rogue.last_hit_phased)
            self.assertGreater(dmg_taken, 0)
            self.assertEqual((rogue.vx, rogue.vz), (0.0, 0.0))
        self.assertEqual((rogue.x, rogue.z), (rx_before, rz_before))
        self.assertFalse(rogue.clear_stop(caster_id="self"))
        self.assertFalse(rogue.clear_stop(caster_id=rogue.id))
        self.assertTrue(rogue.is_stopped)

        # Next Machine Elf cast targets the player (since Rogue is already stopped)
        hostile_elf.stop_slot.cooldown_timer = 0.0
        ev2 = cc.update(0.05, 0.0, 0.0, 0.0, monsters, self.world, player_effects=pe)
        self.assertTrue(pe.is_stopped)
        self.assertEqual(pe.total_speed_multiplier(), 0.0)
        self.assertTrue(any(e.kind == "debuff" and e.target_name == "player" for e in ev2))
        stop_eff = pe.active["archmage_stop"]
        self.assertFalse(stop_eff.can_cancel_by_click)
        self.assertIsNone(pe.cancel_buff("archmage_stop"))
        self.assertEqual(stop_eff.icon_style, "analog_clock")

        # Stopped player cannot attack and cannot self-cancel/self-counter, still takes normal damage,
        # and CAN be countered by someone else casting a counter on them!
        foe_sk = Skeleton("sk_hitter", 0.0, 0.95, seed=3)
        foe_sk.temperament = "aggressive"
        foe_sk.engaged = True
        foe_sk.attack_cooldown_timer = 0.0
        self.assertEqual(cc.try_attack(0.0, 0.0, 0.0, 0.0, [foe_sk], player_effects=pe), [])
        hp_p_before = cc.hp
        cc.hurt_grace_timer = 0.0
        for _ in range(15):
            cc.update(0.05, 0.0, 0.0, 0.0, [foe_sk], self.world, player_effects=pe)
            if cc.hp < hp_p_before:
                break
        self.assertLess(cc.hp, hp_p_before)
        self.assertEqual(pe.counter_time_stop("player"), [])
        self.assertEqual(pe.counter_time_stop("self"), [])
        self.assertTrue(pe.is_stopped)
        # External ally counter works; re-apply to verify natural 10s expiry too
        self.assertEqual(len(pe.counter_time_stop("ally_cleric")), 1)
        self.assertFalse(pe.is_stopped)
        pe.apply_spell(stop_sp, caster_name="Machine Elf")
        self.assertTrue(pe.is_stopped)
        for _ in range(42):
            pe.tick(0.25)
        self.assertFalse(pe.is_stopped)

        # Rogue stop also expires cleanly after 10 seconds (and external counter also works)
        for _ in range(205):
            rogue.tick_restorative_effects(0.05)
        self.assertFalse(rogue.is_stopped)
        rogue.apply_stop(10.0)
        self.assertTrue(rogue.clear_stop(caster_id="ally_cleric"))
        self.assertFalse(rogue.is_stopped)

        # Player wielding an Archmage's Stop staff freezes a hostile enemy for 10s while ignoring allies
        stop_staff_item = InventoryItem(
            item_id="test_stop_staff",
            name="Chronometer Staff",
            category="weapon",
            subtype="staff",
            rarity="renowned",
            icon_key="staff",
            spell_id="archmage_stop",
            max_charges=5,
            charges=5,
        )
        cc.equip(weapon_from_inventory_item(stop_staff_item))
        cc.cooldown_timer = 0.0
        target_enemy = Skeleton("sk_freeze_target", 0.0, 5.0, seed=11)
        target_enemy.temperament = "aggressive"
        ally_near = BarbarianMercenary("merc_barb_ally", 0.2, 2.5, 0.0)
        cast_evs = cc.try_attack(0.0, 0.0, 0.0, 0.0, [ally_near, target_enemy], player_effects=pe)
        self.assertTrue(target_enemy.is_stopped)
        self.assertAlmostEqual(target_enemy.stop_timer, 10.0, places=2)
        self.assertFalse(ally_near.is_stopped)
        self.assertEqual(stop_staff_item.charges, 4)
        self.assertTrue(any(e.kind == "debuff" and e.target_name == target_enemy.name for e in cast_evs))
        # Frozen enemy cannot move or deal damage while stopped, but takes normal damage
        tx0, tz0 = target_enemy.x, target_enemy.z
        self.assertEqual(target_enemy.update_ai(0.05, 0.0, 0.5, self.world), 0)
        self.assertEqual((target_enemy.x, target_enemy.z), (tx0, tz0))

        # Mercenary wielding an Archmage's Stop staff freezes hostile enemies (inverted aggression schema)
        merc_stop_staff = InventoryItem(
            item_id="merc_stop_staff",
            name="Mercenary Chronometer Staff",
            category="weapon",
            subtype="staff",
            rarity="renowned",
            icon_key="staff",
            spell_id="archmage_stop",
            max_charges=3,
            charges=3,
        )
        idx_ms = ally_near.inventory.add_item(merc_stop_staff)
        ally_near.inventory.equip_slot(idx_ms)
        ally_near.sync_gear_stats()
        ally_near.attack_cooldown_timer = 0.0
        second_enemy = Skeleton("sk_freeze_2", 0.4, 5.5, seed=12)
        second_enemy.temperament = "aggressive"
        ev_merc_stop = cc.update(0.05, 0.0, 0.0, 0.0, [ally_near, second_enemy], self.world, player_effects=pe)
        self.assertTrue(second_enemy.is_stopped)
        self.assertFalse(pe.is_stopped)
        self.assertTrue(any(e.kind == "debuff" and second_enemy.name in e.target_name for e in ev_merc_stop))

        # 5. Wizard's Unwind: rewinds player + mercs + friendly summons to previous room & resets unwound room!
        tomb = TombDungeon.generate(num_rooms=12, seed=77, theme="sun_tomb")
        unwind_staff_item = InventoryItem(
            item_id="test_unwind_staff",
            name="Hourglass Stave",
            category="weapon",
            subtype="staff",
            rarity="sacred",
            icon_key="staff",
            spell_id="wizard_unwind",
            max_charges=3,
            charges=3,
        )
        cc.equip(weapon_from_inventory_item(unwind_staff_item))
        cc.cooldown_timer = 0.0

        # Fizzles without consuming a charge when room_history is empty
        fizzle_evs = cc.try_attack(
            0.0, 0.0, 0.0, 0.0, tomb.rooms[0].monsters, player_effects=pe, tomb_dungeon=tomb, current_room_id=0
        )
        self.assertEqual(unwind_staff_item.charges, 3)
        self.assertTrue(any(e.kind == "alert" for e in fizzle_evs))

        # Find a room chain from room 0 into a room with >= 1 combat monster (or populate traversal to it)
        room0 = tomb.get_room(0)
        room0.visited = True
        step_dir, next_rid = next((d, tid) for d, tid in room0.doors.items() if tid != OVERWORLD_EXIT_ID)
        prev_rid = 0
        cur_rid = next_rid
        tomb.record_room_transition(prev_rid, step_dir, cur_rid)
        cur_room = tomb.get_room(cur_rid)
        # If the first adjacent room happened to have 0 combat mobs, step one room deeper so we test full monster revival + door re-seal!
        if len([m for m in cur_room.monsters if m.species_id != "loot_chest"]) == 0:
            cur_room.visited = True
            d2, rid2 = next(
                (d, tid) for d, tid in cur_room.doors.items() if tid != OVERWORLD_EXIT_ID and tid != prev_rid
            )
            prev_rid = cur_rid
            step_dir = d2
            cur_rid = rid2
            tomb.record_room_transition(prev_rid, step_dir, cur_rid)
            cur_room = tomb.get_room(cur_rid)

        cur_room.visited = True
        initial_ids_and_hp = [(m.id, m.species_id, m.max_hp, m.x, m.z) for m in cur_room.monsters]
        self.assertGreater(len(initial_ids_and_hp), 0)

        # Mutate the room: kill first monster, damage/displace any others, solve puzzles, and bring Mercenary + Summon inside
        cur_room.monsters[0].hp = 0
        cur_room.monsters[0].removed = True
        for extra_m in cur_room.monsters[1:]:
            extra_m.hp = max(1, extra_m.max_hp - 2)
            extra_m.x += 1.5
        for p in cur_room.puzzles:
            p.solved = True
        merc_companion = BarbarianMercenary("unwind_merc", 1.0, 1.0, 0.0)
        summon_sp = SPELL_CATALOG["apprentice_summon_skeleton"]
        friendly_summon, _ = summon_sp.spawn_summon(-1.0, 1.0, 0.0, rng=random.Random(5))
        # Also inject a temporary hostile clone/summon that was NOT part of initial spawns — must disappear on reset!
        rogue_clone = Skeleton("temp_clone_999", 2.0, 2.0, seed=55)
        cur_room.monsters.extend([merc_companion, friendly_summon, rogue_clone])

        cc.cooldown_timer = 0.0
        cc.last_unwind_result = None
        unwind_evs = cc.try_attack(
            0.0,
            0.0,
            0.0,
            0.0,
            cur_room.monsters,
            player_effects=pe,
            tomb_dungeon=tomb,
            current_room_id=cur_rid,
        )
        self.assertEqual(unwind_staff_item.charges, 2)
        self.assertTrue(any(e.kind == "unwind" for e in unwind_evs))
        uw_res = cc.last_unwind_result
        self.assertIsNotNone(uw_res)
        self.assertEqual(uw_res.from_room_id, cur_rid)
        self.assertEqual(uw_res.to_room_id, prev_rid)

        # Player spawn lands in previous room; both Mercenary and friendly Summon moved back to previous room!
        prev_room = tomb.get_room(prev_rid)
        prev_ally_ids = {m.id for m in prev_room.monsters if getattr(m, "is_player_ally", False)}
        self.assertIn(merc_companion.id, prev_ally_ids)
        self.assertIn(friendly_summon.id, prev_ally_ids)

        # Unwound room is completely reset: visited=False, temp clone gone, allies moved out, all initial monsters alive at full HP & home coords!
        self.assertFalse(cur_room.visited)
        reset_snapshot = [(m.id, m.species_id, m.hp, m.x, m.z) for m in cur_room.monsters]
        self.assertEqual(reset_snapshot, initial_ids_and_hp)
        self.assertTrue(all(not p.solved for p in cur_room.puzzles))
        # Door seals reset: if cur_room has an unexplored exit and live combat monsters, that door is sealed again
        unexplored_dirs = [
            d
            for d, tid in cur_room.doors.items()
            if tid != OVERWORLD_EXIT_ID and not tomb.get_room(tid).visited
        ]
        if cur_room.remaining_combat_monsters > 0 and unexplored_dirs:
            self.assertTrue(tomb.is_door_blocked(cur_rid, unexplored_dirs[0]))

        # 6. Wiki data.json includes Machine Elf + both new time magic spells
        wiki_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "wiki", "data.json")
        with open(wiki_path, "r", encoding="utf-8") as fh:
            wdata = json.load(fh)
        w_monsters = {m["id"]: m for m in wdata["monsters"]}
        w_spells = {s["id"]: s for s in wdata["spells"]}
        self.assertIn("machine_elf", w_monsters)
        self.assertGreater(w_monsters["machine_elf"]["part_count"], 15)
        self.assertIn("archmage_stop", w_spells)
        self.assertIn("wizard_unwind", w_spells)
        self.assertIsNotNone(w_spells["archmage_stop"]["model"])

    def test_twin_daggers_dual_wield_merc_3d_equipment_and_enemy_ally_targeting(self) -> None:
        """Verify Twin Daggers dual-wield equip rules, Vex default gear, dynamic 3D merc equipment & 2H axe grip, and enemy AI ignoring player allies."""
        from assets.combat import CombatController
        from assets.items import ITEM_CATALOG, TwinDaggersItem, make_inventory_item
        from assets.monsters import Hierophant, Seaweed, Skeleton, UndeadCleric
        from assets.monsters.mercenary import BarbarianMercenary, RogueMercenary
        from assets.weapons import weapon_from_inventory_item
        from core.inventory import Inventory, InventoryItem, is_dual_wield_item, is_two_handed_item
        from wiki.export import _ShimColor, _ShimEntity
        import assets.monsters.visuals as m_vis
        from unittest.mock import patch

        # 1. Twin Daggers item & weapon properties
        self.assertIn("twin_daggers", ITEM_CATALOG)
        td_cat = ITEM_CATALOG["twin_daggers"]
        self.assertIsInstance(td_cat, TwinDaggersItem)
        self.assertEqual(td_cat.category, "weapon")
        self.assertEqual(td_cat.subtype, "dagger")
        self.assertEqual(td_cat.handedness, "dual_wield")
        self.assertTrue(td_cat.is_dual_wield)
        self.assertTrue(td_cat.is_two_handed)

        td_item = make_inventory_item("twin_daggers")
        self.assertTrue(is_dual_wield_item(td_item))
        self.assertTrue(is_two_handed_item(td_item))
        td_wpn = weapon_from_inventory_item(td_item)
        self.assertTrue(td_wpn.two_handed)
        self.assertTrue(td_wpn.dual_wield)
        self.assertAlmostEqual(td_wpn.cooldown, 0.34, places=2)

        # 2. Dual-wield two-handed replacement rules (both player and merc inventories):
        #    - Equipping Twin Daggers unequips any 1H sword AND any shield.
        #    - Equipping a 1H sword while Twin Daggers is equipped unequips Twin Daggers (leaving only the 1H sword).
        #    - Equipping a shield while Twin Daggers is equipped unequips Twin Daggers (leaving only the shield).
        inv = Inventory()
        s_daggers = inv.add_item(make_inventory_item("twin_daggers"))
        s_sword = inv.add_item(make_inventory_item("short_sword"))
        s_shield = inv.add_item(
            InventoryItem(
                item_id="iron_rimmed_shield",
                name="Iron-Rimmed Shield",
                category="shield",
                subtype="shield",
                stats={"Armor": "+2"},
            )
        )
        inv.equip_slot(s_sword)
        inv.equip_slot(s_shield)
        self.assertTrue(inv.get_slot(s_sword).equipped)
        self.assertTrue(inv.get_slot(s_shield).equipped)

        # Equip Twin Daggers -> unequips both 1H sword and shield!
        inv.equip_slot(s_daggers)
        self.assertTrue(inv.get_slot(s_daggers).equipped)
        self.assertFalse(inv.get_slot(s_sword).equipped)
        self.assertFalse(inv.get_slot(s_shield).equipped)

        # Double-click 1H sword -> unequips Twin Daggers, equips only 1H sword!
        inv.equip_slot(s_sword)
        self.assertFalse(inv.get_slot(s_daggers).equipped)
        self.assertTrue(inv.get_slot(s_sword).equipped)
        self.assertFalse(inv.get_slot(s_shield).equipped)

        # Re-equip Twin Daggers, then double-click shield -> unequips Twin Daggers, equips only shield!
        inv.equip_slot(s_daggers)
        self.assertTrue(inv.get_slot(s_daggers).equipped)
        inv.equip_slot(s_shield)
        self.assertFalse(inv.get_slot(s_daggers).equipped)
        self.assertFalse(inv.get_slot(s_sword).equipped)
        self.assertTrue(inv.get_slot(s_shield).equipped)

        # 3. Rogue Mercenary Vex starts with Twin Daggers equipped; 3D models dynamically sync weapon & armor!
        barb = BarbarianMercenary("merc_b_vis", 0.0, 0.0)
        rogue = RogueMercenary("merc_r_vis", 2.0, 0.0)
        self.assertEqual(rogue.inventory.get_equipped("weapon").item_id, "twin_daggers")
        self.assertEqual(barb.inventory.get_equipped("weapon").item_id, "tundra_gothic_axe")

        def _shim_destroy(ent, *_a, **_kw) -> None:
            if isinstance(ent, _ShimEntity):
                ent.parent = None

        with patch.multiple(
            m_vis,
            Entity=_ShimEntity,
            Text=_ShimEntity,
            color=_ShimColor,
            destroy=_shim_destroy,
        ):
            w_root = _ShimEntity()
            u_root = _ShimEntity()
            b_vis = m_vis.BarbarianMercenaryVisual(barb, w_root, u_root)
            r_vis = m_vis.RogueMercenaryVisual(rogue, w_root, u_root)

            # Torvald holds Tundra Gothic Axe in two-handed grip (both arms clasping inward on weapon_2h_piv)
            self.assertEqual(b_vis._weapon_mode, "two_handed")
            self.assertGreater(len(b_vis.weapon_2h_piv.children), 10)
            self.assertEqual(len(b_vis.weapon_r_piv.children), 0)
            self.assertLess(b_vis.arm_l.rotation[2], -30.0)
            self.assertGreater(b_vis.arm_r.rotation[2], 30.0)

            # Vex holds Twin Daggers in dual-wield mode (one dagger in right hand, one dagger in left hand)
            self.assertEqual(r_vis._weapon_mode, "dual_wield")
            self.assertGreater(len(r_vis.weapon_r_piv.children), 4)
            self.assertGreater(len(r_vis.weapon_l_piv.children), 4)
            self.assertEqual(len(r_vis.weapon_2h_piv.children), 0)

            # Swapping Vex to a 1H sword updates his 3D model to one-handed (right hand only, left hand empty!)
            r_sw_idx = rogue.inventory.add_item(make_inventory_item("longsword"))
            rogue.inventory.equip_slot(r_sw_idx)
            r_vis.update(1.0, 0.0, 0.0, show_ui=False)
            self.assertEqual(r_vis._weapon_mode, "one_handed")
            self.assertGreater(len(r_vis.weapon_r_piv.children), 3)
            self.assertEqual(len(r_vis.weapon_l_piv.children), 0)

            # Swapping Vex to Tundra Gothic Axe updates his 3D model to two-handed both-arms grip!
            r_ax_idx = rogue.inventory.add_item(make_inventory_item("tundra_gothic_axe"))
            rogue.inventory.equip_slot(r_ax_idx)
            r_vis.update(1.2, 0.0, 0.0, show_ui=False)
            self.assertEqual(r_vis._weapon_mode, "two_handed")
            self.assertGreater(len(r_vis.weapon_2h_piv.children), 10)
            self.assertEqual(len(r_vis.weapon_r_piv.children), 0)

            # Equipping head & chest armor on Torvald hides default pelt/horned helm and builds 3D armor overlays
            b_helm_idx = barb.inventory.add_item(make_inventory_item("gothic_sallet"))
            b_chest_idx = barb.inventory.add_item(make_inventory_item("padded_gambeson"))
            barb.inventory.equip_slot(b_helm_idx)
            barb.inventory.equip_slot(b_chest_idx)
            b_vis.update(1.4, 0.0, 0.0, show_ui=False)
            self.assertTrue(all(not p.enabled for p in b_vis._default_head_parts))
            self.assertTrue(all(not p.enabled for p in b_vis._default_chest_parts))

        # 4. Enemies never cast restorative/buff spells on mercenaries, and Hierophant begs for mercy when only mercs remain
        merc = BarbarianMercenary("ally_merc", 1.5, 0.0)
        merc.hp = 8  # severely injured & unblessed — juicy bait if Undead Cleric/Seaweed mistakenly thought merc was a monster!
        merc.engaged = True

        cleric = UndeadCleric("enemy_cleric", 0.0, 0.0)
        cleric.engaged = True
        # Bless self first so Cleric would look for an unblessed ally next
        cleric.apply_bless(duration=600.0)
        casts_c = cleric.try_cast_restorative(0.05, [cleric, merc])
        self.assertEqual(casts_c, [])
        self.assertFalse(merc.is_blessed)
        self.assertFalse(merc.is_regenerating)
        self.assertEqual(merc.hp, 8)

        # With a real injured hostile Skeleton present, Cleric heals/buffs the Skeleton (never the merc!)
        ally_skel = Skeleton("enemy_skel", 2.0, 0.0)
        ally_skel.hp = 2
        ally_skel.engaged = True
        casts_c2 = cleric.try_cast_restorative(0.05, [cleric, merc, ally_skel])
        self.assertEqual(len(casts_c2), 1)
        self.assertIs(casts_c2[0][1], ally_skel)
        self.assertEqual(merc.hp, 8)

        seaweed = Seaweed("enemy_seaweed", 0.0, 0.0)
        seaweed.engaged = True
        seaweed.apply_water_ward(30.0)
        self.assertEqual(seaweed.try_cast_ward(0.05, [seaweed, merc]), [])
        self.assertEqual(seaweed.try_cast_restorative(0.05, [seaweed, merc]), [])
        self.assertFalse(merc.is_water_warded)
        self.assertFalse(merc.is_regenerating)

        # Hierophant with only a living mercenary nearby recognizes NO monster allies remain and kneels for mercy!
        hiero = Hierophant("enemy_hiero", 3.0, 0.0)
        self.assertFalse(hiero.has_living_combat_allies([hiero, merc]))
        self.assertEqual(hiero.try_cast_fervor(0.05, [hiero, merc]), [])
        self.assertFalse(hiero._has_allies)
        self.assertFalse(merc.is_fervor_inspired)

        cc = CombatController()
        evs = cc.update(0.05, 0.0, 0.0, 0.0, [hiero, merc], self.world)
        self.assertTrue(hiero.is_fleeing_combat)
        self.assertGreater(hiero.kneel_progress, 0.0)
        self.assertTrue(any(ev.kind == "flee" and "kneels and begs for mercy" in ev.message for ev in evs))


        # 5. Player cannot transfer equipped items to a mercenary (must unequip first!)
        from ui.mercenary_ui import transfer_item_between_inventories

        p_inv = Inventory()
        p_sw_slot = p_inv.add_item(make_inventory_item("longsword"))
        p_arm_slot = p_inv.add_item(make_inventory_item("padded_gambeson"))
        p_inv.equip_slot(p_sw_slot)
        p_inv.equip_slot(p_arm_slot)
        m_inv = Inventory()

        ok_eq_sw, msg_eq_sw = transfer_item_between_inventories(p_inv, m_inv, p_sw_slot, allow_equipped=False)
        self.assertFalse(ok_eq_sw)
        self.assertIn("Unequip", msg_eq_sw)
        self.assertIsNotNone(p_inv.get_slot(p_sw_slot))
        self.assertTrue(p_inv.get_slot(p_sw_slot).equipped)
        self.assertEqual(m_inv.used_slots, 0)

        ok_eq_arm, msg_eq_arm = transfer_item_between_inventories(p_inv, m_inv, p_arm_slot, allow_equipped=False)
        self.assertFalse(ok_eq_arm)
        self.assertIn("Unequip", msg_eq_arm)
        self.assertIsNotNone(p_inv.get_slot(p_arm_slot))
        self.assertTrue(p_inv.get_slot(p_arm_slot).equipped)
        self.assertEqual(m_inv.used_slots, 0)

        # Once unequipped, transferring to the mercenary succeeds cleanly!
        p_inv.equip_slot(p_sw_slot)
        self.assertFalse(p_inv.get_slot(p_sw_slot).equipped)
        ok_un_sw, _ = transfer_item_between_inventories(p_inv, m_inv, p_sw_slot, allow_equipped=False)
        self.assertTrue(ok_un_sw)
        self.assertIsNone(p_inv.get_slot(p_sw_slot))
        self.assertEqual(m_inv.used_slots, 1)

        # 6. Mercenary bonfire regeneration matches player campfire rate, stops when moving away / engaging, and resumes on return
        self.assertTrue(len(self.world.campfires) > 0)
        fx, fy, fz = self.world.campfires[0]
        camp_merc = BarbarianMercenary("camp_merc", fx + 1.2, fz + 0.8, y=fy)
        camp_merc.hp = camp_merc.max_hp - 4
        camp_cc = CombatController()
        camp_cc.hp = camp_cc.max_hp - 4

        # Tick 1.65s (33 x 0.05s) near campfire -> both player & mercenary heal +1 HP at the exact same rate!
        for _ in range(33):
            camp_cc.update(0.05, fx + 0.8, fy, fz + 0.6, [camp_merc], self.world, resting_near_campfire=True)
        self.assertEqual(camp_cc.hp, camp_cc.max_hp - 3)
        self.assertEqual(camp_merc.hp, camp_merc.max_hp - 3)

        # Move mercenary away from the bonfire (outside 4.0u radius) -> merc regen stops & timer resets!
        camp_merc.x, camp_merc.z = fx + 8.0, fz + 8.0
        hp_away = camp_merc.hp
        for _ in range(33):
            camp_merc.x, camp_merc.z = fx + 8.0, fz + 8.0
            camp_cc.update(0.05, fx + 0.8, fy, fz + 0.6, [camp_merc], self.world, resting_near_campfire=True)
        self.assertEqual(camp_merc.hp, hp_away)
        self.assertEqual(camp_merc.campfire_regen_timer, 0.0)
        self.assertEqual(camp_cc.hp, camp_cc.max_hp - 2)

        # Return mercenary within bonfire vicinity -> regeneration resumes at the same rate!
        camp_merc.x, camp_merc.z = fx + 1.2, fz + 0.8
        for _ in range(33):
            camp_cc.update(0.05, fx + 0.8, fy, fz + 0.6, [camp_merc], self.world, resting_near_campfire=True)
        self.assertEqual(camp_merc.hp, hp_away + 1)

    def test_stack_split_input_and_cross_inventory_placement(self) -> None:
        """Stack splitting validates 0..amount via typing or Up/Down arrows and places into player or merc slots."""
        from assets.items import make_inventory_item
        from core.inventory import Inventory, MAX_STACK_SIZE, SplitStackInput, split_stack_to_slot

        # 1. Text-field + Up/Down stepper for a stack of 6 potions (0..6 inclusive)
        sel = SplitStackInput(max_amount=6)
        self.assertEqual(sel.value, 3)
        self.assertFalse(sel.focused)

        # When text field is NOT focused, digit/letter keys are ignored; Up/Down arrows step cleanly
        self.assertEqual(sel.handle_key("2"), "ignored")
        self.assertEqual(sel.handle_key("a"), "ignored")
        self.assertEqual(sel.display_text, "3")

        # Down arrow clamps at 0; cannot go negative
        self.assertEqual(sel.handle_key("down arrow"), "changed")
        self.assertEqual(sel.display_text, "2")
        sel.handle_key("down arrow")
        sel.handle_key("down arrow")
        sel.handle_key("down arrow")
        self.assertEqual(sel.display_text, "0")

        # Up arrow clamps at max_amount (6); cannot exceed 6
        for expected in range(1, 7):
            self.assertEqual(sel.handle_key("up arrow"), "changed")
            self.assertEqual(sel.display_text, str(expected))
        sel.handle_key("up arrow")
        self.assertEqual(sel.display_text, "6")

        # Focusing the text field allows typing freely; validation happens on try_confirm()
        sel.focus()
        self.assertEqual(sel.handle_key("9"), "changed")
        self.assertEqual(sel.handle_key("9"), "changed")
        self.assertEqual(sel.display_text, "99")
        ok_bad, val_bad, err_bad = sel.try_confirm()
        self.assertFalse(ok_bad)
        self.assertIsNone(val_bad)
        self.assertIn("0 and 6", err_bad)

        # Clearing to empty is also rejected on confirm
        sel.handle_key("backspace")
        sel.handle_key("backspace")
        self.assertEqual(sel.display_text, "")
        ok_empty, _, err_empty = sel.try_confirm()
        self.assertFalse(ok_empty)
        self.assertIn("0 to 6", err_empty)

        # Negative number rejected on confirm
        sel.handle_key("-")
        sel.handle_key("2")
        self.assertEqual(sel.display_text, "-2")
        ok_neg_t, _, _ = sel.try_confirm()
        self.assertFalse(ok_neg_t)

        # Valid number (e.g. "4") confirms cleanly
        sel.focus()
        sel.handle_key("4")
        ok_good, val_good, err_good = sel.try_confirm()
        self.assertTrue(ok_good)
        self.assertEqual(val_good, 4)
        self.assertEqual(err_good, "")

        # Enter confirms, Escape cancels
        self.assertEqual(sel.handle_key("enter"), "confirm")
        self.assertEqual(sel.handle_key("escape"), "cancel")

        # 2. Splitting a stack of 6 potions within player inventory and into mercenary inventory
        player_inv = Inventory()
        merc_inv = Inventory()
        potions = make_inventory_item("healing_potion")
        potions.quantity = 6
        player_inv.active_bag.set(0, potions)
        sword = make_inventory_item("short_sword")
        player_inv.active_bag.set(1, sword)

        # Split 0 -> no-op
        ok0, _ = split_stack_to_slot(player_inv, 0, player_inv, 5, 0)
        self.assertFalse(ok0)
        self.assertEqual(player_inv.get_slot(0).quantity, 6)
        self.assertIsNone(player_inv.get_slot(5))

        # Out-of-range amounts rejected cleanly
        ok_neg, _ = split_stack_to_slot(player_inv, 0, player_inv, 5, -1)
        ok_hi, _ = split_stack_to_slot(player_inv, 0, player_inv, 5, 7)
        self.assertFalse(ok_neg)
        self.assertFalse(ok_hi)
        self.assertEqual(player_inv.get_slot(0).quantity, 6)

        # Partial split onto an occupied non-matching slot (sword in slot 1) is rejected
        ok_occ, _ = split_stack_to_slot(player_inv, 0, player_inv, 1, 2)
        self.assertFalse(ok_occ)
        self.assertEqual(player_inv.get_slot(0).quantity, 6)
        self.assertEqual(player_inv.get_slot(1).item_id, "short_sword")

        # Split 2 of 6 potions into empty player slot 5
        ok_p, _ = split_stack_to_slot(player_inv, 0, player_inv, 5, 2)
        self.assertTrue(ok_p)
        self.assertEqual(player_inv.get_slot(0).quantity, 4)
        self.assertEqual(player_inv.get_slot(5).quantity, 2)
        self.assertEqual(player_inv.get_slot(5).item_id, "healing_potion")

        # Split 3 of remaining 4 potions into empty mercenary slot 8
        ok_m, _ = split_stack_to_slot(player_inv, 0, merc_inv, 8, 3)
        self.assertTrue(ok_m)
        self.assertEqual(player_inv.get_slot(0).quantity, 1)
        self.assertEqual(merc_inv.get_slot(8).quantity, 3)

        # Split 1 from merc slot 8 onto matching player stack in slot 5 -> merges to 3
        ok_merge, _ = split_stack_to_slot(merc_inv, 8, player_inv, 5, 1)
        self.assertTrue(ok_merge)
        self.assertEqual(merc_inv.get_slot(8).quantity, 2)
        self.assertEqual(player_inv.get_slot(5).quantity, 3)

        # Split full remaining 2 from merc slot 8 into empty merc slot 12 -> source slot cleared
        ok_all, _ = split_stack_to_slot(merc_inv, 8, merc_inv, 12, 2)
        self.assertTrue(ok_all)
        self.assertIsNone(merc_inv.get_slot(8))
        self.assertEqual(merc_inv.get_slot(12).quantity, 2)

        # Respect MAX_STACK_SIZE cap when merging
        big_p = make_inventory_item("healing_potion")
        big_p.quantity = MAX_STACK_SIZE - 1
        player_inv.active_bag.set(10, big_p)
        ok_cap, _ = split_stack_to_slot(merc_inv, 12, player_inv, 10, 2)
        self.assertTrue(ok_cap)
        self.assertEqual(player_inv.get_slot(10).quantity, MAX_STACK_SIZE)
        self.assertEqual(merc_inv.get_slot(12).quantity, 1)

    def test_mercenary_situational_dialogue_and_town_lay_low_stealth(self) -> None:
        """Verify Torvald & Vex situational dialogue pools, occasional cooldown gating, town lay-low phase, and speech bubbles."""
        from unittest.mock import patch
        import assets.monsters.visuals as m_vis
        from assets.combat import CombatController
        from assets.monsters import MachineElf, Skeleton, Tesseract
        from assets.monsters.mercenary import (
            MERCENARY_CHAT_RGB,
            MERCENARY_DIALOGUE,
            BarbarianMercenary,
            RogueMercenary,
            is_fiend_or_alien_monster,
            merc_dialogue_key_for_biome,
            merc_dialogue_key_for_tomb,
        )
        from wiki.export import _ShimColor, _ShimEntity

        # 1. Both Torvald and Vex have >= 20 distinct persona-authentic lines across interiors, tombs, biomes, and combat behaviors
        barb_pools = MERCENARY_DIALOGUE["merc_barbarian"]
        rogue_pools = MERCENARY_DIALOGUE["merc_rogue"]
        barb_all = {ln for lines in barb_pools.values() for ln in lines}
        rogue_all = {ln for lines in rogue_pools.values() for ln in lines}
        self.assertGreaterEqual(len(barb_all), 20)
        self.assertGreaterEqual(len(rogue_all), 20)
        self.assertTrue(barb_all.isdisjoint(rogue_all))

        for required_key in (
            "enter_tavern",
            "enter_temple",
            "enter_library",
            "enter_fortress",
            "enter_bell_shrine",
            "enter_tomb_general",
            "enter_tomb_arcane",
            "biome_crownwatch",
            "notice_board",
            "loot_chest",
            "enemy_flee",
            "enemy_mercy",
            "spot_fiend_alien",
        ):
            self.assertTrue(barb_pools.get(required_key), f"Missing Torvald pool: {required_key}")
            self.assertTrue(rogue_pools.get(required_key), f"Missing Vex pool: {required_key}")

        # Torvald laughs when foes flee; Vex includes his signature town lay-low line
        self.assertTrue(all("ha" in ln.lower() for ln in barb_pools["enemy_flee"]))
        self.assertIn("I'm gonna lay low for a while.", rogue_pools["town_lay_low"])

        # Mercenary chat lines render in a distinct vivid orange (strong red, mid green, low blue)
        mr, mg, mb = MERCENARY_CHAT_RGB
        self.assertGreaterEqual(mr, 240)
        self.assertTrue(110 <= mg <= 180)
        self.assertLessEqual(mb, 80)

        # 2. Tomb, biome, and fiend/alien classifiers map accurately
        self.assertEqual(merc_dialogue_key_for_tomb("astral_realm"), "enter_tomb_arcane")
        self.assertEqual(merc_dialogue_key_for_tomb("forsaken_chapel"), "enter_tomb_arcane")
        self.assertEqual(merc_dialogue_key_for_tomb("desecrated_fane"), "enter_tomb_arcane")
        self.assertEqual(merc_dialogue_key_for_tomb("echoing_caverns"), "enter_tomb_caverns")
        self.assertEqual(merc_dialogue_key_for_tomb("smugglers_grotto"), "enter_tomb_grotto")
        self.assertEqual(merc_dialogue_key_for_tomb("sun_tomb"), "enter_tomb_general")
        self.assertEqual(merc_dialogue_key_for_biome("crownwatch"), "biome_crownwatch")
        self.assertEqual(merc_dialogue_key_for_biome("taiga"), "biome_cold")
        self.assertEqual(merc_dialogue_key_for_biome("mesa"), "biome_arid")
        self.assertEqual(merc_dialogue_key_for_biome("hollow"), "biome_hollow_fen")
        self.assertEqual(merc_dialogue_key_for_biome("fen"), "biome_hollow_fen")
        self.assertEqual(merc_dialogue_key_for_biome("coast"), "biome_coast")
        self.assertEqual(merc_dialogue_key_for_biome("dwarven"), "biome_dwarven")
        self.assertEqual(merc_dialogue_key_for_biome("valley"), "biome_wilds")
        self.assertEqual(merc_dialogue_key_for_biome("dark_forest"), "biome_wilds")
        for ln in barb_pools["biome_wilds"] + rogue_pools["biome_wilds"]:
            self.assertNotIn("mushroom", ln.lower())
            self.assertNotIn("bog", ln.lower())
        self.assertTrue(is_fiend_or_alien_monster(Tesseract("tess_1", 0.0, 0.0)))
        self.assertTrue(is_fiend_or_alien_monster(MachineElf("elf_1", 0.0, 0.0)))
        self.assertTrue(is_fiend_or_alien_monster("The Arch-Tesseract"))
        self.assertFalse(is_fiend_or_alien_monster(Skeleton("sk_1", 0.0, 0.0)))

        # 3. maybe_speak plays occasionally (not every time), enforces cooldowns, and avoids immediate repeats
        torvald = BarbarianMercenary("torvald_dlg", 0.0, 0.0, seed=7)
        rng = random.Random(42)
        fired = 0
        for step in range(40):
            now = step * 15.0  # past cooldown so only probability gates firing
            if torvald.maybe_speak("enter_tavern", now, chance=0.40, cooldown_s=10.0, rng=rng) is not None:
                fired += 1
        self.assertGreater(fired, 6)
        self.assertLess(fired, 30)

        # Cooldown blocks immediate second trigger unless ignore_cooldown=True (doorway transitions after fast-travel)
        l1 = torvald.maybe_speak("biome_wilds", 1000.0, chance=1.0, cooldown_s=12.0, rng=rng)
        self.assertIsNotNone(l1)
        self.assertIsNone(torvald.maybe_speak("biome_wilds", 1003.0, chance=1.0, cooldown_s=12.0, rng=rng))
        # Doorway transition 3s after fast-travel bypasses biome cooldown while still debouncing <1.5s double-taps
        l_door = torvald.maybe_speak("enter_tavern", 1003.0, chance=1.0, cooldown_s=8.0, rng=rng, ignore_cooldown=True)
        self.assertIsNotNone(l_door)
        self.assertIsNone(
            torvald.maybe_speak("enter_tavern", 1003.5, chance=1.0, cooldown_s=8.0, rng=rng, ignore_cooldown=True)
        )
        l2 = torvald.maybe_speak("enter_tavern", 1015.0, chance=1.0, cooldown_s=12.0, rng=rng)
        self.assertIsNotNone(l2)
        self.assertNotEqual(l_door, l2)

        # 4. Vex occasionally phases into shadow-stealth to lay low while in civilized towns/interiors
        vex = RogueMercenary("vex_town", 2.0, 2.0, seed=19)
        cc = CombatController()
        laid_low_events = 0
        for _ in range(12):
            vex.stealth_active = False
            vex.stealth_timer = 0.0
            vex.stealth_cooldown = 0.0
            vex.town_lay_low_cooldown = 0.01
            evs = cc.update(0.05, 0.0, 0.0, 0.0, [vex], self.world, biome_id="crownwatch")
            if any(ev.kind == "merc_lay_low" for ev in evs):
                laid_low_events += 1
                self.assertTrue(vex.stealth_active)
                self.assertGreaterEqual(vex.stealth_timer, 7.5)
        self.assertGreater(laid_low_events, 0)
        self.assertLess(laid_low_events, 12)

        # Outside town (e.g. Red-Rock Mesa), peaceful roaming never triggers town lay-low stealth
        vex.stealth_active = False
        vex.stealth_timer = 0.0
        vex.stealth_cooldown = 0.0
        vex.town_lay_low_cooldown = 0.01
        evs_wild = cc.update(0.05, 0.0, 0.0, 0.0, [vex], self.world, biome_id="mesa")
        self.assertFalse(any(ev.kind == "merc_lay_low" for ev in evs_wild))
        self.assertFalse(vex.stealth_active)

        # 5. Overhead speech bubbles render on both mercenary 3D visuals even when enemy HP bars (show_ui) are OFF
        def _shim_destroy(ent, *_a, **_kw) -> None:
            if isinstance(ent, _ShimEntity):
                ent.parent = None

        with patch.multiple(
            m_vis,
            Entity=_ShimEntity,
            Text=_ShimEntity,
            color=_ShimColor,
            destroy=_shim_destroy,
            _world_to_ui=lambda _v: (0.1, 0.2),
        ):
            w_root = _ShimEntity()
            u_root = _ShimEntity()
            b_vis = m_vis.BarbarianMercenaryVisual(torvald, w_root, u_root)
            r_vis = m_vis.RogueMercenaryVisual(vex, w_root, u_root)
            torvald.maybe_speak("enemy_flee", 50.0, force=True)
            vex.maybe_speak("town_lay_low", 50.0, force=True)
            b_vis.update(51.0, 0.0, 0.0, show_ui=False)
            r_vis.update(51.0, 2.0, 2.0, show_ui=False)
            self.assertTrue(b_vis.bubble_bg.enabled)
            self.assertTrue(b_vis.bubble_text.enabled)
            self.assertTrue(r_vis.bubble_bg.enabled)
            self.assertTrue(r_vis.bubble_text.enabled)
            # Once speech_until elapses, speech bubbles hide cleanly
            b_vis.update(60.0, 0.0, 0.0, show_ui=False)
            r_vis.update(60.0, 2.0, 2.0, show_ui=False)
            self.assertFalse(b_vis.bubble_bg.enabled)
            self.assertFalse(r_vis.bubble_bg.enabled)


if __name__ == "__main__":
    unittest.main()
