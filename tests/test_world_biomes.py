"""Overworld biomes, terrain/water blending, sky/atmosphere, camps, camera, and landmarks."""
from __future__ import annotations

from tests._mesa_base import (
    MesaWorldTestCase,
    get_wiki_data,
    ALPINE_CENTER,
    BADLANDS_CENTER,
    BIOME_IDS,
    Bear,
    Beast,
    CALDERA_CENTER,
    COAST_CENTER,
    CombatController,
    Crab,
    Critter,
    DWARVEN_CENTER,
    FAST_TRAVEL_SPOTS,
    FEN_CENTER,
    Frog,
    GlowMoth,
    HOLLOW_CENTER,
    Lizard,
    Rattlesnake,
    LootChest,
    MAGIC_CATALOG,
    MESA_CENTER,
    MONSTER_TYPES,
    MagicBolt,
    Mushroom,
    PRAIRIE_CENTER,
    Path,
    PlayerProfile,
    ShortSword,
    Snake,
    SporeBolt,
    TAIGA_CENTER,
    TombDungeon,
    TombRoomWorldData,
    VALLEY_CENTER,
    atmosphere,
    biome_weight_map,
    biome_weights,
    compass_dir,
    cycle_overworld_map_mode,
    dominant_biome,
    heading_arrow_rotation_z,
    indoor_isometric_pose,
    load_profile,
    sample_sky_state,
    save_profile,
    spawn_monster,
    tempfile,
    unittest,
)


class TestWorldAndBiomes(MesaWorldTestCase):
    def test_fish_biomes_have_castable_water(self) -> None:
        """Every biome with native catch-book fish must have a visible pond within casting reach."""
        import numpy as np

        from assets.professions.fishing import FISH_CATALOG
        from world import overworld_data as od

        for biome in sorted({f.biome for f in FISH_CATALOG} - {"savannah"}):  # see test_far_shore
            cx, cz = getattr(od, f"{biome.upper()}_CENTER")
            xs, zs = np.meshgrid(np.arange(cx - 45, cx + 45.1, 1.0), np.arange(cz - 45, cz + 45.1, 1.0))
            depth = od.sample_water_level(xs, zs) - od.sample_terrain_height(xs, zs)
            near = np.hypot(xs - cx, zs - cz) < 32.0
            self.assertGreaterEqual(int(((depth > 0.05) & near).sum()), 40, f"{biome} lacks a fishing pond")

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
            "cinderstead": (-188.0, -60.0),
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

    def test_shadow_anchor_moves_in_whole_light_space_texels(self) -> None:
        import math

        from world.atmosphere import SHADOW_FILM_SIZE, SHADOW_MAP_SIZE, snap_to_shadow_texels

        texel = SHADOW_FILM_SIZE / SHADOW_MAP_SIZE
        lx, ly, lz = sample_sky_state(23.0).sun_dir
        flat = math.hypot(lx, lz)
        right = (lz / flat, 0.0, -lx / flat)
        up = (ly * right[2], lz * right[0] - lx * right[2], -ly * right[0])
        for step in range(20):
            anchor = (16.0 + 0.17 * step, 1.0 + 0.03 * step, 138.0 + 0.11 * step)
            snapped = snap_to_shadow_texels(anchor, (lx, ly, lz))
            self.assertLess(math.dist(anchor, snapped), texel)
            for axis in (right, up):
                texels = sum(a * b for a, b in zip(snapped, axis)) / texel
                self.assertAlmostEqual(texels, round(texels), places=6)

    def test_shadow_light_holds_still_between_small_steps(self) -> None:
        import math

        from world.atmosphere import SHADOW_SUN_STEP_DEG, quantize_light_dir

        # Ten seconds of LIVE clock at 60 fps: the shadow light may only move a handful of times.
        dirs = [quantize_light_dir(sample_sky_state(10.0 + i * 0.015 / 60.0).sun_dir) for i in range(600)]
        self.assertLessEqual(len(set(dirs)), 5)
        for i in range(600):
            raw = sample_sky_state(10.0 + i * 0.015 / 60.0).sun_dir
            self.assertAlmostEqual(math.hypot(*dirs[i]), 1.0, places=6)
            self.assertLess(math.degrees(math.dist(raw, dirs[i])), SHADOW_SUN_STEP_DEG)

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

    def test_crisp_hd_only_no_pixel_presets(self) -> None:
        self.assertFalse(hasattr(atmosphere, "PIXEL_MODES"))
        self.assertFalse(hasattr(atmosphere, "create_retro_pixel_shader"))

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

    def test_room_entry_framing_clear_view_for_every_tomb_room(self) -> None:
        from core.player import CameraRig, room_entry_framing

        for theme in ("sunken_sun_tomb", "echoing_caverns", "the_ossuary"):
            dungeon = TombDungeon.generate(num_rooms=25, seed=7, theme=theme) if "theme" in TombDungeon.generate.__code__.co_varnames else TombDungeon.generate(num_rooms=25, seed=7)
            for rid in range(len(dungeon.rooms)):
                spec = dungeon.get_room(rid)
                rw = TombRoomWorldData(spec)
                for entry in ("N", "S", "E", "W"):
                    _sx, _sz, sf = spec.spawn_for_entry(entry)
                    yaw, pitch, zoom = room_entry_framing(sf, rw.camera_bounds)
                    self.assertAlmostEqual(yaw - sf, 28.0)
                    self.assertGreaterEqual(pitch, 22.0)
                    self.assertLessEqual(pitch, 56.0)
                    self.assertGreaterEqual(zoom, 0.85)
                    self.assertLessEqual(zoom, 1.0)
                    # Framed camera pose stays inside the room
                    (cx, cy, cz), _lp, _ly = indoor_isometric_pose((0.0, 0.0, 0.0), yaw, pitch, zoom, rw.camera_bounds)
                    min_x, max_x, min_z, max_z, max_y = rw.camera_bounds
                    self.assertTrue(min_x <= cx <= max_x and min_z <= cz <= max_z and cy <= max_y)

        # snap_to on an indoor world frames + eases in; outdoors it leaves the default view alone
        class _P:
            x = z = y = 0.0
            facing_deg = 0.0

        p = _P()
        p.world = TombRoomWorldData(TombDungeon.generate(num_rooms=25, seed=7).get_room(0))
        rig = CameraRig()
        rig.snap_to(p, yaw_deg=90.0)
        self.assertAlmostEqual(rig.target_yaw_deg, 118.0)
        self.assertLess(rig.yaw_deg, rig.target_yaw_deg)  # sweeping in
        rig.snap_to(p, yaw_deg=90.0, frame_room=False)
        self.assertAlmostEqual(rig.target_yaw_deg, 90.0)
    def test_camera_reframe_is_smooth_shortest_arc(self) -> None:
        from core.player import CameraRig

        class _P:
            x = z = y = 0.0
            facing_deg = 0.0
            world = None

        p = _P()
        rig = CameraRig()
        rig.snap_to(p, yaw_deg=170.0)
        p.facing_deg = -170.0  # 20 degrees away via the short arc (wrap), 340 the long way
        rig.reframe(p)
        self.assertAlmostEqual(rig.yaw_deg, 170.0)  # no sudden jump
        self.assertAlmostEqual(rig.target_yaw_deg, 190.0)  # shortest arc
        self.assertGreater(rig._reframe_timer, 0.0)

        # A 180 degree turn eases over many frames instead of cutting
        p.facing_deg = 350.0
        rig.snap_to(p, yaw_deg=170.0)
        rig.reframe(p)
        self.assertAlmostEqual(abs(rig.target_yaw_deg - rig.yaw_deg), 180.0)
        self.assertAlmostEqual(rig.yaw_deg, 170.0)

    def test_front_facing_cam_yaw_places_camera_in_front_of_player(self) -> None:
        import math

        from core.player import front_facing_cam_yaw

        # CameraRig places camera at focus - horiz * (sin(cam_yaw), cos(cam_yaw)).
        # Front-facing exit camera must therefore sit along +forward = (sin(facing), cos(facing)).
        for facing in (0.0, 36.0, 90.0, 180.0, -90.0, -135.0):
            cam_yaw = front_facing_cam_yaw(facing)
            self.assertGreaterEqual(cam_yaw, -180.0)
            self.assertLess(cam_yaw, 180.0)
            fwd_x, fwd_z = math.sin(math.radians(facing)), math.cos(math.radians(facing))
            cam_dir_x, cam_dir_z = -math.sin(math.radians(cam_yaw)), -math.cos(math.radians(cam_yaw))
            dot = fwd_x * cam_dir_x + fwd_z * cam_dir_z
            self.assertAlmostEqual(dot, 1.0, places=6)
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

        # Overworld [M] map cycle: off -> minimap -> full -> off
        self.assertEqual(cycle_overworld_map_mode("off"), "minimap")
        self.assertEqual(cycle_overworld_map_mode("full"), "off")
        self.assertEqual(cycle_overworld_map_mode("minimap"), "full")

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

    def test_five_new_expansion_biomes_and_critters(self) -> None:
        for bid in ("fen", "badlands", "coast", "hollow", "caldera"):
            self.assertIn(bid, FAST_TRAVEL_SPOTS)
            self.assertIn(bid, BIOME_IDS)

        for sp_id, cls, expected_biome in (
            ("frog", Frog, "fen"),
            ("snake", Snake, "fen"),
            ("lizard", Lizard, "badlands"),
            ("rattlesnake", Rattlesnake, "mesa"),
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
        wiki_data = get_wiki_data()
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
        self.assertEqual(
            {lm.id for lm in cw_lms},
            {"crownwatch_library", "crownwatch_temple", "crownwatch_faire", "crownwatch_castle", "crownwatch_tailor", "crownwatch_tanner"},
        )
        # All landmarks must strictly be enterable tombs/dungeons or buildings (24 total: +Cinderstead Crater & Outskirts)
        self.assertEqual(len(self.world.landmarks), 26)
        self.assertTrue(all(lm.kind in ("tomb", "building") for lm in self.world.landmarks))

    def test_campfire_accelerated_health_regeneration(self):
        from assets.combat import CombatController

        # 1. Decorative overworld fires do NOT trigger explorer campfire rest/regen; only explorer-placed campfires do!
        self.assertGreater(len(self.world.campfires), 0)
        fx, fy, fz = self.world.campfires[0]
        self.assertFalse(self.world.is_near_campfire(fx + 1.5, fz, radius=4.0))
        ex_x, ex_z = 24.0, 24.0
        self.world.register_explorer_campfire(ex_x, fy, ex_z)
        try:
            self.assertTrue(self.world.is_near_campfire(ex_x + 1.5, ex_z, radius=4.0))
            self.assertFalse(self.world.is_near_campfire(ex_x + 12.0, ex_z + 12.0, radius=4.0))

            # 2. Resting near an explorer campfire regenerates HP faster than default out-of-combat regen
            c_default = CombatController(max_hp=20)
            c_camp = CombatController(max_hp=20)
            c_default.hp = 10
            c_camp.hp = 10
            # Tick 3.3s (66 frames @ 0.05s): default (3.5s/HP) hasn't ticked yet; campfire (1.6s/HP) has healed +2 HP!
            for _ in range(66):
                c_default.update(0.05, 0.0, 0.0, 0.0, [], self.world, resting_near_campfire=False)
                c_camp.update(0.05, ex_x + 1.5, 0.0, ex_z, [], self.world, resting_near_campfire=True)
            self.assertEqual(c_default.hp, 10)
            self.assertEqual(c_camp.hp, 12)
            self.assertGreater(c_camp.hp, c_default.hp)
        finally:
            self.world.unregister_explorer_campfire(ex_x, ex_z)
            self.assertFalse(self.world.is_near_campfire(ex_x + 1.5, ex_z, radius=4.0))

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
        self.assertAlmostEqual(astrid.x, 148.0, places=2)
        self.assertEqual(round(astrid.y), 11)
        self.assertAlmostEqual(astrid.z, 131.0, places=2)
        self.assertAlmostEqual(astrid.facing_deg, -45.0, places=2)
        self.assertEqual(halvar.shop_id, "alpine_hermit")
        self.assertIn("pot_minor_healing_d", {it.item_id for it in get_merchant_stock("alpine_hermit")})
        # Old Halvar's cabin fire is a decorative visual/light fire in world.campfires, NOT a healing explorer campfire
        self.assertTrue(any(math.hypot(halvar.x - fx, halvar.z - fz) <= 5.0 for fx, _fy, fz in self.world.campfires))
        self.assertFalse(self.world.is_near_campfire(halvar.x, halvar.z, radius=5.0))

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
        wiki_data = get_wiki_data()
        by_mid = {m["id"]: m for m in wiki_data["monsters"]}
        self.assertIn("yeti", by_mid)
        self.assertIn("snow_wolf", by_mid)
        self.assertEqual(by_mid["yeti"]["family"], "beast")
        self.assertEqual(by_mid["snow_wolf"]["family"], "beast")
        self.assertGreaterEqual(by_mid["yeti"]["part_count"], 18)
        self.assertGreaterEqual(by_mid["snow_wolf"]["part_count"], 15)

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
        # Machine Elves, Cobalt Demons and Revenants haunt Desecrated Fane (alongside loot chests)
        combat_monsters = [m for rm in fane.rooms for m in rm.monsters if m.species_id != "loot_chest"]
        self.assertGreater(len(combat_monsters), 0)
        self.assertEqual({m.species_id for m in combat_monsters}, {"machine_elf", "cobalt_demon", "revenant", "drowned_abbot"})
        # Pudgy magic-reflecting Cobalt Demons guard the Sanctum but never the entry narthex
        self.assertTrue(any(m.species_id == "cobalt_demon" for m in sanctum.monsters))
        self.assertFalse(any(m.species_id == "cobalt_demon" for m in fane.get_room(0).monsters))

    def test_refined_overworld_props_and_coral_cove_pirate_flotsam(self) -> None:
        import ast
        from pathlib import Path

        src = (Path(__file__).resolve().parent.parent / "world" / "overworld_scene.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        fn_names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        self.assertIn("_add_heraldic_ship_banner", fn_names)
        self.assertIn("_add_floating_pirate_flotsam", fn_names)
        self.assertIn("_add_giant_bioluminescent_toadstool", fn_names)
        # Coral Cove gray cube rocks (126, 132, 138) removed completely (#162)
        self.assertNotIn("(126, 132, 138)", src)
        # Pinecrest Inn mullioned tavern windows, Crownwatch leaded windows & Star Sanctum grand refractor telescope present
        self.assertIn("_add_leaded_window", fn_names)
        self.assertIn("_tavern_window_z", src)
        self.assertNotIn("(3.45, 4.35, 2.15)", src)
        self.assertIn("variant=h_idx", src)
        self.assertIn("tele_piv", src)

    def _assert_zero_coplanar_boxes(
        self,
        recorded: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]],
    ) -> None:
        import math

        by_rot: dict[tuple[float, float, float], list[tuple[tuple[int, int, int], float, float, float, float, float, float]]] = {}
        trig_cache: dict[float, tuple[float, float]] = {}
        for p1, s1, c1, r1 in recorded:
            rx, ry, rz = r1
            if ry != 0.0 or (rx != 0.0 and rz != 0.0):
                continue
            if rx != 0.0:
                cs = trig_cache.get(rx)
                if cs is None:
                    rad = math.radians(rx)
                    cs = (math.cos(rad), math.sin(rad))
                    trig_cache[rx] = cs
                c_a, s_a = cs
                qx, qy, qz = p1[0], p1[1] * c_a + p1[2] * s_a, -p1[1] * s_a + p1[2] * c_a
            elif rz != 0.0:
                cs = trig_cache.get(rz)
                if cs is None:
                    rad = math.radians(rz)
                    cs = (math.cos(rad), math.sin(rad))
                    trig_cache[rz] = cs
                c_a, s_a = cs
                qx, qy, qz = p1[0] * c_a - p1[1] * s_a, p1[0] * s_a + p1[1] * c_a, p1[2]
            else:
                qx, qy, qz = p1
            hx, hy, hz = s1[0] * 0.5, s1[1] * 0.5, s1[2] * 0.5
            by_rot.setdefault(r1, []).append((c1, qx - hx, qy - hy, qz - hz, qx + hx, qy + hy, qz + hz))

        for bucket in by_rot.values():
            nb = len(bucket)
            for i in range(nb):
                c1, a0x, a0y, a0z, a1x, a1y, a1z = bucket[i]
                for j in range(i + 1, nb):
                    c2, b0x, b0y, b0z, b1x, b1y, b1z = bucket[j]
                    if c1 == c2:
                        continue
                    ov_x = min(a1x, b1x) - max(a0x, b0x) > 0.004
                    ov_y = min(a1y, b1y) - max(a0y, b0y) > 0.004
                    if ov_y and (min(a1z, b1z) - max(a0z, b0z) > 0.004):
                        self.assertGreaterEqual(abs(a0x - b0x), 0.006)
                        self.assertGreaterEqual(abs(a1x - b1x), 0.006)
                    if ov_x and (min(a1z, b1z) - max(a0z, b0z) > 0.004):
                        self.assertGreaterEqual(abs(a0y - b0y), 0.006)
                        self.assertGreaterEqual(abs(a1y - b1y), 0.006)
                    if ov_x and ov_y:
                        self.assertGreaterEqual(abs(a0z - b0z), 0.006)
                        self.assertGreaterEqual(abs(a1z - b1z), 0.006)

    def test_crownwatch_and_faire_pitched_roof_orientations(self) -> None:
        import ast
        import json
        import math
        from pathlib import Path

        def _slab_edge_heights(cy: float, cz: float, sz: float, rot_x_deg: float, ridge_z: float) -> tuple[float, float]:
            """Return (y_inner_ridge, y_outer_eave) under Ursina/Three.js X-pitch (dy = -z_local * sin(rot_x))."""
            rad = math.radians(rot_x_deg)
            pts = [
                (cy - z_loc * math.sin(rad), cz + z_loc * math.cos(rad))
                for z_loc in (-0.5 * sz, 0.5 * sz)
            ]
            pts.sort(key=lambda yz: abs(yz[1] - ridge_z))
            return pts[0][0], pts[1][0]

        root = Path(__file__).resolve().parent.parent
        src = (root / "world" / "overworld_scene.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        fns = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}

        # 1. _add_medieval_townhouse (all 5 Crownwatch houses + Crownwatch Library):
        #    verify staggered running-bond block tiles on both -Z (rot_x=-38) and +Z (rot_x=+38) halves slope UP
        #    toward z=0, gable tiers stay strictly below the roof surface, and zero coplanar Z-fighting occurs
        #    on both axis-aligned façade/chimney tiers and tilted roof-slope planes across all 6 variants.
        import unittest.mock as mock
        import world.overworld_scene as ows

        _assert_zero_coplanar_boxes = self._assert_zero_coplanar_boxes

        base_roof = (132, 98, 76)
        for v_idx, (width, depth, pen) in enumerate(
            (
                (5.2, 4.4, "red"),
                (5.4, 4.5, "blue"),
                (5.6, 4.6, "red"),
                (5.2, 4.4, "red"),
                (5.2, 4.4, "blue"),
                (6.8, 5.2, "both"),
            )
        ):
            th_boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]] = []

            roof_and_chimney_boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]] = []

            class _THRec:
                _in_roof = False

                def _add_staggered_gable_roof(self, *a, **k):
                    self._in_roof = True
                    try:
                        return ows.WorldScene._add_staggered_gable_roof(self, *a, **k)
                    finally:
                        self._in_roof = False

                def _add_stepped_roof_chimney(self, *a, **k):
                    self._in_roof = True
                    try:
                        return ows.WorldScene._add_stepped_roof_chimney(self, *a, **k)
                    finally:
                        self._in_roof = False

                _add_leaded_window = ows.WorldScene._add_leaded_window
                _add_staggered_wall_panel = ows.WorldScene._add_staggered_wall_panel
                _add_interlocking_quoins = ows.WorldScene._add_interlocking_quoins

                def _static_parent(self, *a, **k):
                    return None

                def _box(self, pos, scale, rgb, rot_x=0.0, rot_y=0.0, rot_z=0.0, **k):
                    entry = (pos, scale, rgb, (float(rot_x), float(rot_y), float(rot_z)))
                    th_boxes.append(entry)
                    if self._in_roof:
                        roof_and_chimney_boxes.append(entry)

            with mock.patch.object(ows, "Entity", side_effect=lambda **k: object()):
                ows.WorldScene._add_medieval_townhouse(
                    _THRec(), 128.0, 200.0, 90.0, base_roof, width=width, depth=depth, pennant=pen, variant=v_idx
                )

            pitched = [b for b in th_boxes if abs(abs(b[3][0]) - 38.0) < 1e-6]
            self.assertGreaterEqual(len(pitched), 72)
            tile_rgbs = {b[2] for b in pitched if b[2] != (66, 46, 30)}
            self.assertGreaterEqual(len(tile_rgbs), 3)
            for pos, scale, _rgb, (rx_val, _ry, _rz) in pitched:
                self.assertEqual(rx_val, -38.0 if pos[2] < 0.0 else 38.0)
                y_in, y_out = _slab_edge_heights(pos[1], pos[2], scale[2], rx_val, ridge_z=0.0)
                self.assertGreater(y_in, y_out + 0.25)

            d2 = depth + 0.44
            tan38 = math.tan(math.radians(38.0))
            roof_cy = 5.02 + 0.24 * d2 * tan38
            sin38, cos38 = math.sin(math.radians(38.0)), math.cos(math.radians(38.0))
            for frac, top_coeff in ((0.36, 0.14), (0.23, 0.27), (0.11, 0.39)):
                gable_top = 5.02 + top_coeff * d2 * tan38
                roof_top_at_corner = roof_cy + (0.13 - (d2 * frac - d2 * 0.26) * sin38) / cos38
                self.assertLess(gable_top, roof_top_at_corner)

            self.assertGreaterEqual(len(roof_and_chimney_boxes), 80)
            self.assertGreaterEqual(len(th_boxes), 700)
            _assert_zero_coplanar_boxes(th_boxes)

        # 1b. Pinecrest Inn (_add_tavern_exterior) & Forsaken Chapel (emit_forsaken_chapel_exterior):
        #     verify staggered running-bond wall/foundation surface relief and zero coplanar Z-fighting.
        from world.tomb_exteriors import emit_forsaken_chapel_exterior

        inn_boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]] = []

        class _InnRec:
            _add_leaded_window = ows.WorldScene._add_leaded_window
            _add_staggered_wall_panel = ows.WorldScene._add_staggered_wall_panel
            _add_interlocking_quoins = ows.WorldScene._add_interlocking_quoins

            def _static_parent(self, *a, **k):
                return None

            def _box(self, pos, scale, rgb, rot_x=0.0, rot_y=0.0, rot_z=0.0, **k):
                inn_boxes.append((pos, scale, rgb, (float(rot_x), float(rot_y), float(rot_z))))

        with mock.patch.object(ows, "Entity", side_effect=lambda **k: object()):
            ows.WorldScene._add_tavern_exterior(_InnRec(), 0.0, 0.0)
        self.assertGreaterEqual(len(inn_boxes), 800)
        _assert_zero_coplanar_boxes(inn_boxes)

        from world.tomb_exteriors import TOMB_EXTERIOR_BUILDERS

        for tomb_id, tomb_fn in TOMB_EXTERIOR_BUILDERS.items():
            tomb_boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]] = []
            tomb_fn(
                lambda pos, scale, rgb, rot_x=0.0, rot_y=0.0, rot_z=0.0, **k: tomb_boxes.append(
                    (pos, scale, rgb, (float(rot_x), float(rot_y), float(rot_z)))
                )
            )
            self.assertGreaterEqual(len(tomb_boxes), 120, tomb_id)
            _assert_zero_coplanar_boxes(tomb_boxes)

        # 1c. Lantern Fen (boardwalk, Old Wick's Stilt-House, Sunken Bell-Shrine) & Crownwatch gray stone walkways:
        from world.overworld_data import (
            BELL_SHRINE_EXTERIOR_CENTER,
            CASTLE_EXTERIOR_CENTER,
            CROWNWATCH_CENTER,
            FEN_CENTER,
            FEN_STILT_HOUSE_CENTER,
            WATER_LEVEL_FEN,
        )

        class _SurfRec:
            _add_staggered_gable_roof = ows.WorldScene._add_staggered_gable_roof
            _add_stepped_roof_chimney = ows.WorldScene._add_stepped_roof_chimney
            _add_leaded_window = ows.WorldScene._add_leaded_window
            _add_staggered_wall_panel = ows.WorldScene._add_staggered_wall_panel
            _add_interlocking_quoins = ows.WorldScene._add_interlocking_quoins

            def __init__(self) -> None:
                self.boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]] = []

            def _static_parent(self, *a, **k):
                return None

            def _box(self, pos, scale, rgb, rot_x=0.0, rot_y=0.0, rot_z=0.0, **k):
                self.boxes.append((pos, scale, rgb, (float(rot_x), float(rot_y), float(rot_z))))

        with mock.patch.object(ows, "Entity", side_effect=lambda **k: object()):
            fen_bw = _SurfRec()
            ows.WorldScene._add_fen_boardwalk(fen_bw, *FEN_CENTER, WATER_LEVEL_FEN + 0.44)
            self.assertGreaterEqual(len(fen_bw.boxes), 380)
            _assert_zero_coplanar_boxes(fen_bw.boxes)

            fen_sh = _SurfRec()
            ows.WorldScene._add_fen_stilt_house(fen_sh, *FEN_STILT_HOUSE_CENTER, WATER_LEVEL_FEN + 0.44)
            self.assertGreaterEqual(len(fen_sh.boxes), 350)
            _assert_zero_coplanar_boxes(fen_sh.boxes)

            fen_bs = _SurfRec()
            ows.WorldScene._add_sunken_bell_shrine_exterior(fen_bs, *BELL_SHRINE_EXTERIOR_CENTER)
            self.assertGreaterEqual(len(fen_bs.boxes), 400)
            _assert_zero_coplanar_boxes(fen_bs.boxes)

            cw_wk = _SurfRec()
            ows.WorldScene._add_crownwatch_stone_walkways(cw_wk, *CROWNWATCH_CENTER, *CASTLE_EXTERIOR_CENTER)
            self.assertGreaterEqual(len(cw_wk.boxes), 460)
            _assert_zero_coplanar_boxes(cw_wk.boxes)

            for snow_flag in (False, True):
                cab = _SurfRec()
                ows.WorldScene._add_cabin(cab, 0.0, 0.0, 0.0, snow_roof=snow_flag)
                self.assertGreaterEqual(len(cab.boxes), 180)
                _assert_zero_coplanar_boxes(cab.boxes)

            for upended_flag in (False, True):
                skf = _SurfRec()
                ows.WorldScene._add_coastal_skiff(skf, 0.0, 0.0, 0.0, upended=upended_flag, has_sail=(not upended_flag))
                self.assertGreaterEqual(len(skf.boxes), 28)
                _assert_zero_coplanar_boxes(skf.boxes)

        # 2. _build_medieval_faire (Toren's Armor Vendor Pavilion pitched marquee roof):
        faire_pitched: list[tuple[int, float]] = []
        for call in ast.walk(fns["_build_medieval_faire"]):
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "_box"
                and len(call.args) >= 2
                and isinstance(call.args[0], ast.Tuple)
            ):
                kw = {k.arg: k.value for k in call.keywords if k.arg}
                if "rot_x" in kw:
                    rx_val = float(ast.literal_eval(kw["rot_x"]))
                    if abs(abs(rx_val) - 22.0) < 1e-6:
                        z_expr = ast.unparse(call.args[0].elts[2])
                        z_sign = -1 if "-" in z_expr else 1
                        faire_pitched.append((z_sign, rx_val))
        self.assertEqual(faire_pitched, [(-1, -22.0), (1, 22.0)])
        for z_sign, rx_val in faire_pitched:
            y_in, y_out = _slab_edge_heights(3.05 + 0.48, z_sign * 4.2 * 0.25, 4.2 * 0.64, rx_val, ridge_z=0.0)
            self.assertGreater(y_in, y_out + 0.8)

        # 3. Explorer's Guide Crownwatch biome diorama miniature Tudor house roof (house center z = -0.10):
        wiki_data = get_wiki_data()
        cw_biome = next(b for b in wiki_data["biomes"] if b["id"] == "crownwatch")
        cw_slabs = [ch for ch in cw_biome["model"]["ch"] if abs(ch.get("r", [0, 0, 0])[0]) > 1.0]
        self.assertEqual(len(cw_slabs), 2)
        for slab in cw_slabs:
            y_in, y_out = _slab_edge_heights(slab["p"][1], slab["p"][2], slab["s"][2], slab["r"][0], ridge_z=-0.10)
            self.assertGreater(y_in, y_out + 0.3)

    def test_entrance_prompts_fire_before_player_reaches_doorframe(self) -> None:
        """Walking straight at any overworld entrance, [F] Enter appears well before the player is
        stopped, and the stop point stays clear of the doorframe / glowing threshold (no 'premature entry')."""
        import math

        import world.overworld_data as od
        from world import tomb_exteriors as te

        world = self.world
        pr = 0.35

        def walk_in(portal: tuple[float, float], outside: tuple[float, float], is_near) -> tuple[float, float, float]:
            dx, dz = portal[0] - outside[0], portal[1] - outside[1]
            length = math.hypot(dx, dz)
            ax, az = dx / length, dz / length
            x, z = outside[0] - ax * 3.0, outside[1] - az * 3.0
            trig = None
            for _ in range(800):
                nx, nz = world.resolve_collisions(x + ax * 0.02, z + az * 0.02, pr)
                if trig is None and is_near(nx, nz):
                    trig = (nx, nz)
                if math.hypot(nx - x, nz - z) < 0.004:
                    break
                x, z = nx, nz
            self.assertIsNotNone(trig)
            return x, z, math.hypot(trig[0] - x, trig[1] - z)

        lib_x, lib_z = od.LIBRARY_EXTERIOR_CENTER
        tmp_x, tmp_z = od.TEMPLE_EXTERIOR_CENTER
        fx, fz = od.FORTRESS_EXTERIOR_CENTER
        ch_x, ch_z = od.CHAPEL_EXTERIOR_CENTER
        entrances = {
            "tavern": (od.TAVERN_EXTERIOR_PORTAL, od.TAVERN_RETURN_SPAWN, world.is_near_tavern_entrance),
            "bell_shrine": (od.BELL_SHRINE_EXTERIOR_PORTAL, od.BELL_SHRINE_RETURN_SPAWN, world.is_near_bell_shrine_entrance),
            "castle": (od.CASTLE_EXTERIOR_PORTAL, od.CASTLE_RETURN_SPAWN, world.is_near_castle_entrance),
            "library": ((lib_x, lib_z - 2.9), world.library_exit_pos(), world.is_near_library_entrance),
            "temple": ((tmp_x + 2.6, tmp_z), world.temple_exit_pos(), world.is_near_temple_entrance),
            "fortress": ((fx, fz - 1.2), world.fortress_exit_pos(), world.is_near_fortress_entrance),
            "tomb": (od.TOMB_EXTERIOR_PORTAL, od.TOMB_RETURN_SPAWN, world.is_near_tomb_entrance),
            "caverns": (od.CAVERNS_EXTERIOR_PORTAL, od.CAVERNS_RETURN_SPAWN, world.is_near_caverns_entrance),
            "ossuary": (od.OSSUARY_EXTERIOR_PORTAL, od.OSSUARY_RETURN_SPAWN, world.is_near_ossuary_entrance),
            "keep": (od.KEEP_EXTERIOR_PORTAL, od.KEEP_RETURN_SPAWN, world.is_near_keep_entrance),
            "grotto": (od.GROTTO_EXTERIOR_PORTAL, od.GROTTO_RETURN_SPAWN, world.is_near_grotto_entrance),
            "chapel": ((ch_x + 2.8, ch_z), od.CHAPEL_RETURN_SPAWN, world.is_near_chapel_entrance),
        }
        stops: dict[str, tuple[float, float]] = {}
        for name, (portal, outside, is_near) in entrances.items():
            # Return spawn is walkable and already inside the prompt radius.
            self.assertEqual(world.resolve_collisions(outside[0], outside[1], pr), (outside[0], outside[1]), name)
            self.assertTrue(is_near(outside[0], outside[1]), name)
            sx, sz, lead = walk_in(portal[:2], outside[:2], is_near)
            self.assertGreaterEqual(lead, 1.0, f"{name}: prompt must appear before the doorway stop")
            stops[name] = (sx, sz)

        # Shared dungeon exteriors: the stop point keeps the player's body clear of every emitted
        # body-height box, glowing door voids included.
        exteriors = {
            "tomb": (te.emit_sun_tomb_exterior, {"include_flames": False}, od.TOMB_EXTERIOR_CENTER, 0.0),
            "caverns": (te.emit_echoing_caverns_exterior, {}, od.CAVERNS_EXTERIOR_CENTER, od.CAVERNS_EXTERIOR_ROT),
            "ossuary": (te.emit_ossuary_exterior, {}, od.OSSUARY_EXTERIOR_CENTER, 0.0),
            "keep": (te.emit_shattered_keep_exterior, {}, od.KEEP_EXTERIOR_CENTER, 0.0),
            "grotto": (te.emit_smugglers_grotto_exterior, {}, od.GROTTO_EXTERIOR_CENTER, od.GROTTO_EXTERIOR_ROT),
            "chapel": (te.emit_forsaken_chapel_exterior, {}, od.CHAPEL_EXTERIOR_CENTER, 0.0),
        }
        for name, (emit, kwargs, (px, pz), piv_rot) in exteriors.items():
            emitted: list[tuple] = []
            emit(lambda pos, scale, rgb, **kw: emitted.append((pos, scale, kw)), **kwargs)
            sx, sz = stops[name]
            rp = math.radians(piv_rot)
            dx, dz = sx - px, sz - pz
            lx = dx * math.cos(rp) - dz * math.sin(rp)
            lz = dx * math.sin(rp) + dz * math.cos(rp)
            for (bx, by, bz), (bsx, bsy, bsz), kw in emitted:
                if abs(kw.get("rot_x", 0.0)) > 20.0 or abs(kw.get("rot_z", 0.0)) > 20.0:
                    continue
                if bsy < 0.3 or by + bsy * 0.5 < 0.5 or by - bsy * 0.5 > 1.9:
                    continue  # steps/floor slabs underfoot, or overhead lintels
                rb = math.radians(kw.get("rot_y", 0.0))
                ux, uz = lx - bx, lz - bz
                qx = abs(ux * math.cos(rb) - uz * math.sin(rb)) - bsx * 0.5
                qz = abs(ux * math.sin(rb) + uz * math.cos(rb)) - bsz * 0.5
                gap = math.hypot(max(qx, 0.0), max(qz, 0.0)) if max(qx, qz) > 0.0 else max(qx, qz)
                self.assertGreater(gap, pr + 0.05, f"{name}: player stops inside box at {(bx, by, bz)}")

        # Scene-built buildings: Library door slab, Bell-Shrine portal plinth, Pinecrest porch & posts.
        self.assertLessEqual(stops["library"][1] + pr, lib_z - 2.805 - 0.05)
        bs_x, bs_z = od.BELL_SHRINE_EXTERIOR_CENTER
        self.assertLessEqual(stops["bell_shrine"][1] + pr, bs_z - 1.925 - 0.05)
        tvx, tvz = od.TAVERN_EXTERIOR_CENTER
        tvy = float(od.sample_terrain_height(tvx, tvz))
        porch_y, _ = world.sample_ground(*stops["tavern"])
        self.assertAlmostEqual(porch_y, tvy + 0.40, places=3)  # standing on the porch, not sunk into it
        for post_x in (-2.05, -1.05, 1.05, 2.05):
            rx, rz = world.resolve_collisions(tvx + post_x, tvz - 4.0, pr)
            self.assertGreater(math.hypot(rx - (tvx + post_x), rz - (tvz - 3.96)), 0.4)

        # Stairs, stoops, daises & boardwalks preceding doors lift the player onto their top tread
        # instead of letting the player clip knee-deep through them.
        rot_deck = od.BridgeDeck(10.0, 20.0, half_x=1.0, half_z=0.4, base_y=5.0, curve_amp=0.0, rot_deg=90.0)
        self.assertAlmostEqual(rot_deck.height_at(10.0, 20.8), 5.0, places=3)
        self.assertIsNone(rot_deck.height_at(10.8, 20.0))

        lib_y = float(od.sample_terrain_height(lib_x, lib_z))
        self.assertAlmostEqual(world.sample_ground(*stops["library"])[0], lib_y + 0.416, places=3)
        tmp_y = float(od.sample_terrain_height(tmp_x, tmp_z))
        self.assertAlmostEqual(world.sample_ground(*stops["temple"])[0], tmp_y + 0.38, places=3)
        self.assertAlmostEqual(world.sample_ground(tmp_x + 3.55, tmp_z)[0], tmp_y + 0.17, places=3)
        tomb_piv_y = float(od.sample_terrain_height(od.TOMB_EXTERIOR_CENTER[0], od.TOMB_EXTERIOR_CENTER[1] - 1.8)) - 0.12
        self.assertAlmostEqual(world.sample_ground(*stops["tomb"])[0], tomb_piv_y + 0.388, places=3)
        os_piv_y = float(od.sample_terrain_height(od.OSSUARY_EXTERIOR_CENTER[0], od.OSSUARY_EXTERIOR_CENTER[1] + 2.0)) - 0.15
        self.assertAlmostEqual(world.sample_ground(*stops["ossuary"])[0], os_piv_y + 0.418, places=3)
        kp_piv_y = float(od.sample_terrain_height(od.KEEP_EXTERIOR_CENTER[0], od.KEEP_EXTERIOR_CENTER[1] + 2.0)) - 0.15
        self.assertAlmostEqual(world.sample_ground(*stops["keep"])[0], kp_piv_y + 0.288, places=3)
        ch_piv_y = float(od.sample_terrain_height(ch_x, ch_z))
        self.assertAlmostEqual(world.sample_ground(*stops["chapel"])[0], ch_piv_y + 0.51, places=3)
        self.assertAlmostEqual(world.sample_ground(ch_x + 3.28, ch_z)[0], ch_piv_y + 0.38, places=3)
        self.assertAlmostEqual(world.sample_ground(ch_x + 3.84, ch_z)[0], ch_piv_y + 0.17, places=3)
        gr_x, gr_z = od.GROTTO_EXTERIOR_CENTER
        gr_piv_y = float(od.sample_terrain_height(gr_x + 3.2, gr_z)) - 0.10
        self.assertAlmostEqual(world.sample_ground(gr_x + 4.1, gr_z)[0], gr_piv_y + 0.124, places=3)

    def test_building_footprints_and_fences_block_walking_through_walls(self) -> None:
        import math

        from world.overworld_data import (
            CASTLE_EXTERIOR_CENTER,
            CROWNWATCH_CENTER,
            LIBRARY_EXTERIOR_CENTER,
            TAVERN_EXTERIOR_CENTER,
            TAVERN_EXTERIOR_PORTAL,
            TOMB_EXTERIOR_CENTER,
            TOMB_EXTERIOR_PORTAL,
            BoxCollider,
        )

        # Rotated-box maths: a point deep inside is ejected outside; a clear point is untouched.
        box = BoxCollider(10.0, 10.0, 2.0, 1.0, 90.0)
        self.assertEqual(box.push_out(20.0, 20.0, 0.35), (20.0, 20.0))
        ox, oz = box.push_out(10.0, 10.0, 0.35)
        self.assertGreater(math.hypot(ox - 10.0, oz - 10.0), 1.0)

        # Every point inside any building footprint (corners included) resolves outside every wall box.
        world = self.world
        boxes = list(world.box_colliders)
        self.assertGreaterEqual(len(boxes), 12)
        checked = 0
        for b in boxes:
            if b.half_x < 1.5 or b.half_z < 1.5:
                continue  # fences are covered separately
            r = math.radians(b.rot_deg)
            s, c = math.sin(r), math.cos(r)
            for fx in (-1.0, -0.6, 0.0, 0.6, 1.0):
                for fz in (-1.0, -0.6, 0.0, 0.6, 1.0):
                    lx, lz = fx * b.half_x, fz * b.half_z
                    px = b.x + lx * c + lz * s
                    pz = b.z - lx * s + lz * c
                    rx, rz = world.resolve_collisions(px, pz, 0.35)
                    for other in boxes:
                        dx, dz = rx - other.x, rz - other.z
                        orx = math.radians(other.rot_deg)
                        olx = dx * math.cos(orx) - dz * math.sin(orx)
                        olz = dx * math.sin(orx) + dz * math.cos(orx)
                        inside = abs(olx) < other.half_x - 0.01 and abs(olz) < other.half_z - 0.01
                        self.assertFalse(inside, f"({px:.2f},{pz:.2f}) left inside box at ({other.x},{other.z})")
                    checked += 1
        self.assertGreater(checked, 100)

        # The four corners of a Crownwatch townhouse and the library are solid, not just their middles.
        cw_x, cw_z = CROWNWATCH_CENTER
        for hx_o, hz_o, w, d, rot in ((-8.5, -10.0, 5.2, 4.4, 90.0), (0.0, 15.5, 6.8, 5.2, 180.0)):
            r = math.radians(rot)
            s, c = math.sin(r), math.cos(r)
            for sx in (-1.0, 1.0):
                for sz in (-1.0, 1.0):
                    lx, lz = sx * (w * 0.5 - 0.05), sz * (d * 0.5 - 0.05)
                    px = cw_x + hx_o + lx * c + lz * s
                    pz = cw_z + hz_o - lx * s + lz * c
                    rx, rz = world.resolve_collisions(px, pz, 0.35)
                    self.assertGreater(math.hypot(rx - px, rz - pz), 0.3)

        # Doors stay reachable: just outside the library / inn front, entrance triggers still fire.
        lx, lz = LIBRARY_EXTERIOR_CENTER
        fx_, fz_ = world.resolve_collisions(lx, lz - 5.5, 0.35)
        self.assertEqual((fx_, fz_), (lx, lz - 5.5))
        self.assertTrue(world.is_near_library_entrance(*world.resolve_collisions(lx, lz - 1.0, 0.35)))
        px, pz, _ = TAVERN_EXTERIOR_PORTAL
        self.assertTrue(world.is_near_tavern_entrance(*world.resolve_collisions(px, pz + 2.0, 0.35)))
        tx, tz, _ = TOMB_EXTERIOR_PORTAL
        self.assertTrue(world.is_near_tomb_entrance(*world.resolve_collisions(tx, tz + 2.0, 0.35)))
        # Inn, tomb cliff & castle corners are solid too
        for (cx_, cz_) in (
            (TAVERN_EXTERIOR_CENTER[0] + 4.0, TAVERN_EXTERIOR_CENTER[1] + 3.0),
            (TOMB_EXTERIOR_CENTER[0] - 5.2, TOMB_EXTERIOR_CENTER[1] + 4.5),
            (CASTLE_EXTERIOR_CENTER[0] - 4.4, CASTLE_EXTERIOR_CENTER[1] - 5.4),
        ):
            rx, rz = world.resolve_collisions(cx_, cz_, 0.35)
            self.assertGreater(math.hypot(rx - cx_, rz - cz_), 0.3)

        # Crownwatch lane fences and pennant poles can't be walked through.
        for side_x in (-3.2, 3.2):
            rx, _ = world.resolve_collisions(cw_x + side_x, cw_z - 12.0, 0.35)
            self.assertGreater(abs(rx - (cw_x + side_x)), 0.4)
        rx, rz = world.resolve_collisions(cw_x + 3.9, cw_z - 19.5, 0.35)
        self.assertGreater(math.hypot(rx - (cw_x + 3.8), rz - (cw_z - 19.5)), 0.5)

    def test_crownwatch_castle_walled_royal_garden_is_sealed_and_zfight_free(self) -> None:
        import math

        from world.castle_garden import (
            GARDEN_HALF_V,
            GARDEN_U0,
            GARDEN_U1,
            emit_castle_garden,
            garden_axis,
            garden_collider,
            in_garden_footprint,
        )
        from world.fountain_props import emit_fountain_stone
        from world.overworld_data import CASTLE_EXTERIOR_CENTER, dominant_biome, sample_terrain_height

        cx, cz = CASTLE_EXTERIOR_CENTER
        az = garden_axis(cx, cz)
        # 1. Garden sits directly behind the castle's rear (+X) facade, inside Crownwatch, and is fully sealed
        gx, gz, hx, hz = garden_collider(cx, cz)
        self.assertAlmostEqual(gx - hx, cx + GARDEN_U0)
        self.assertLess(gx - hx, cx + 4.3)  # tucks into the castle's rear towers: no gap to slip through
        self.assertEqual(dominant_biome(gx, gz), "crownwatch")
        for u, v in ((11.0, 0.0), (11.0, 6.4), (16.5, -7.5), (GARDEN_U1 - 0.6, 8.5)):
            px, pz = self.world.resolve_collisions(cx + u, az + v)
            self.assertFalse(in_garden_footprint(px, pz, cx, cz), (u, v, px, pz))
        # Walking straight at the walls / grilles from every open side never gets the explorer inside
        for sx, sz, tx, tz in (
            (cx + 11.0, az - 13.0, cx + 11.0, az),  # south grille
            (cx + 11.0, az + 13.0, cx + 11.0, az),  # north grille
            (cx + 22.0, az, cx + 11.0, az),  # rear (east) wall
            (cx + 1.5, az + 12.0, cx + 5.0, az + 4.0),  # north return wall corner by the castle towers
            (cx + 1.5, az - 12.0, cx + 5.0, az - 4.0),  # south return wall corner
        ):
            px, pz = sx, sz
            for k in range(1, 121):
                t = k / 120.0
                px, pz = self.world.resolve_collisions(px + (tx - sx) / 120.0, pz + (tz - sz) / 120.0)
                self.assertFalse(in_garden_footprint(px, pz, cx, cz, margin=-0.05), (sx, sz, t, px, pz))
        # Walking along the outside of the walls stays unobstructed by the garden
        self.assertFalse(in_garden_footprint(cx + 11.0, az + GARDEN_HALF_V + 1.0, cx, cz))
        self.assertFalse(in_garden_footprint(cx + GARDEN_U1 + 1.0, az, cx, cz))
        self.assertFalse(any(in_garden_footprint(lm.x, lm.z, cx, cz) for lm in self.world.landmarks))

        # 2. Hedges, three animated fountains and zero coplanar Z-fighting between distinct-colour boxes
        boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]] = []

        def _rec(pos, scale, rgb, rot_x=0.0, rot_y=0.0, rot_z=0.0, **_k):
            boxes.append((tuple(pos), tuple(scale), tuple(rgb), (float(rot_x), float(rot_y), float(rot_z))))

        fountains = emit_castle_garden(_rec, cx, cz, lambda x, z: float(sample_terrain_height(x, z)))
        self.assertEqual(len(fountains), 3)
        self.assertEqual(sorted(f.tiers for f in fountains), [1, 1, 2])
        for f in fountains:
            self.assertTrue(in_garden_footprint(f.x, f.z, cx, cz))
            emit_fountain_stone(_rec, f.x, f.y, f.z, scale=f.scale, tiers=f.tiers)
        self.assertGreater(len(boxes), 700)
        rgbs = {b[2] for b in boxes}
        for hedge_rgb in ((36, 104, 44), (28, 86, 40)):  # boxwood parterre borders & tall yew hedges
            self.assertIn(hedge_rgb, rgbs)
        axis_aligned = [b for b in boxes if b[3] == (0.0, 0.0, 0.0)]
        for i in range(len(axis_aligned)):
            p1, s1, c1, _ = axis_aligned[i]
            a0 = [p1[k] - s1[k] * 0.5 for k in range(3)]
            a1 = [p1[k] + s1[k] * 0.5 for k in range(3)]
            for j in range(i + 1, len(axis_aligned)):
                p2, s2, c2, _ = axis_aligned[j]
                if c1 == c2:
                    continue
                b0 = [p2[k] - s2[k] * 0.5 for k in range(3)]
                b1 = [p2[k] + s2[k] * 0.5 for k in range(3)]
                for ax in range(3):
                    o1, o2 = (ax + 1) % 3, (ax + 2) % 3
                    if (
                        min(a1[o1], b1[o1]) - max(a0[o1], b0[o1]) > 0.004
                        and min(a1[o2], b1[o2]) - max(a0[o2], b0[o2]) > 0.004
                    ):
                        msg = (p1, s1, c1, p2, s2, c2)
                        self.assertGreaterEqual(abs(a0[ax] - b0[ax]), 0.006, msg)
                        self.assertGreaterEqual(abs(a1[ax] - b1[ax]), 0.006, msg)
        self.assertTrue(all(math.isfinite(v) for b in boxes for v in (*b[0], *b[1])))

    def test_crownwatch_castle_exterior_clearing_and_blank_interior_zoning(self) -> None:
        import unittest.mock as mock

        from core.interactions import resolve_contextual_interaction
        from world.castle_data import (
            CASTLE_CEIL_Y,
            CASTLE_ENTRY_SPAWN,
            CASTLE_EXIT_POS,
            CASTLE_HALF_X,
            CASTLE_HALF_Z,
            CastleWorldData,
        )
        import world.overworld_scene as ows
        from world.overworld_data import (
            CASTLE_EXTERIOR_CENTER,
            CASTLE_EXTERIOR_PORTAL,
            dominant_biome,
            sample_terrain_height,
        )

        # 1. Clearing location, level dry highland elevation, colliders & walkable stone causeway
        self.assertEqual(CASTLE_EXTERIOR_CENTER, (158.0, 200.0))
        self.assertEqual(dominant_biome(*CASTLE_EXTERIOR_CENTER), "crownwatch")
        cy, in_water = self.world.sample_ground(*CASTLE_EXTERIOR_CENTER)
        self.assertFalse(in_water)
        self.assertAlmostEqual(float(sample_terrain_height(*CASTLE_EXTERIOR_CENTER)), 0.74, places=2)
        self.assertGreater(cy, 0.5)

        px, pz, _ = CASTLE_EXTERIOR_PORTAL
        self.assertTrue(self.world.is_near_castle_entrance(px, pz))
        ex, ez, ef = self.world.castle_exit_pos()
        self.assertEqual(ef, -90.0)
        self.assertTrue(self.world.is_near_castle_entrance(ex, ez))
        # Bridge approach and return spawn remain unobstructed by castle masonry colliders
        self.assertEqual(self.world.resolve_collisions(ex, ez), (ex, ez))
        self.assertEqual(self.world.resolve_collisions(152.6, 200.0), (152.6, 200.0))
        # Walking past the portcullis into the castle center is blocked solidly
        pushed_x, _ = self.world.resolve_collisions(156.0, 200.0)
        self.assertNotEqual(pushed_x, 156.0)

        # 2. Contextual [F] prompts on overworld gatehouse & inside blank castle room
        ix_enter = resolve_contextual_interaction(
            zone="overworld",
            px=px,
            py=cy,
            pz=pz,
            facing_deg=90.0,
            world_data=self.world,
        )
        self.assertIsNotNone(ix_enter)
        self.assertEqual(ix_enter.kind, "enter_zone")
        self.assertEqual(ix_enter.target, "castle")
        self.assertIn("Crownwatch Castle", ix_enter.label)

        castle = CastleWorldData()
        self.assertGreater(CASTLE_HALF_X, 12.0)
        self.assertGreater(CASTLE_HALF_Z, 12.0)
        self.assertGreater(CASTLE_CEIL_Y, 8.0)
        self.assertFalse(castle.is_near_exit(CASTLE_ENTRY_SPAWN[0], CASTLE_ENTRY_SPAWN[1]))
        self.assertTrue(castle.is_near_exit(*CASTLE_EXIT_POS))
        ix_exit = resolve_contextual_interaction(
            zone="castle",
            px=CASTLE_EXIT_POS[0],
            py=0.0,
            pz=CASTLE_EXIT_POS[1],
            facing_deg=180.0,
            world_data=self.world,
            castle_data=castle,
        )
        self.assertIsNotNone(ix_exit)
        self.assertEqual(ix_exit.kind, "castle_exit")
        self.assertIsNone(
            resolve_contextual_interaction(
                zone="castle",
                px=0.0,
                py=0.0,
                pz=0.0,
                facing_deg=0.0,
                world_data=self.world,
                castle_data=castle,
            )
        )

        # 3. Zero coplanar Z-fighting across Crownwatch Castle exterior (~2x townhouse footprint)
        boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]] = []

        class _Recorder:
            _add_staggered_gable_roof = ows.WorldScene._add_staggered_gable_roof
            _add_stepped_roof_chimney = ows.WorldScene._add_stepped_roof_chimney

            def _static_parent(self, *a, **k):
                return None

            def _box(self, pos, scale, rgb, rot_x=0.0, rot_y=0.0, rot_z=0.0, **k):
                boxes.append((pos, scale, rgb, (float(rot_x), float(rot_y), float(rot_z))))

        with mock.patch.object(ows, "Entity", side_effect=lambda **k: object()):
            ows.WorldScene._add_crownwatch_castle_exterior(_Recorder(), *CASTLE_EXTERIOR_CENTER)

        self.assertGreater(len(boxes), 600)
        # Crownwatch royal blue & crimson red banners/pennants/spires + staggered ashlar masonry, quoins & Tudor chimney
        rgbs = {b[2] for b in boxes}
        self.assertIn((34, 96, 198), rgbs)
        self.assertIn((206, 44, 44), rgbs)
        self.assertIn((44, 78, 142), rgbs)
        self.assertIn((176, 86, 58), rgbs)
        self.assertIn((98, 104, 114), rgbs)
        self.assertIn((198, 204, 212), rgbs)
        self.assertIn((152, 158, 168), rgbs)

        import math
        tudor_pitched = [b for b in boxes if abs(abs(b[3][2]) - 35.0) < 1e-6]
        self.assertGreaterEqual(len(tudor_pitched), 50)
        for pos, scale, _rgb, (_rx, _ry, rz_val) in tudor_pitched:
            self.assertEqual(rz_val, -35.0 if pos[0] < -3.92 else 35.0)

        self._assert_zero_coplanar_boxes([b for b in boxes if b[3][0] == 0.0])

        # 4. Zero coplanar Z-fighting & staggered limestone/slate surfaces on Crownwatch Temple exterior & interior
        import world.temple_scene as ts
        from world.overworld_data import TEMPLE_EXTERIOR_CENTER
        from world.temple_data import TempleWorldData

        temple_ext_boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]] = []

        class _TempleExtRec:
            _add_staggered_gable_roof = ows.WorldScene._add_staggered_gable_roof

            def _static_parent(self, *a, **k):
                return None

            def _box(self, pos, scale, rgb, rot_x=0.0, rot_y=0.0, rot_z=0.0, **k):
                temple_ext_boxes.append((pos, scale, rgb, (float(rot_x), float(rot_y), float(rot_z))))

        with mock.patch.object(ows, "Entity", side_effect=lambda **k: object()):
            ows.WorldScene._add_crownwatch_temple_exterior(_TempleExtRec(), *TEMPLE_EXTERIOR_CENTER)

        self.assertGreater(len(temple_ext_boxes), 350)
        temple_pitched = [b for b in temple_ext_boxes if abs(abs(b[3][0]) - 34.0) < 1e-6]
        self.assertGreaterEqual(len(temple_pitched), 80)
        for pos, _scale, _rgb, (rx_val, _ry, _rz) in temple_pitched:
            self.assertEqual(rx_val, -34.0 if pos[2] < 0.0 else 34.0)

        temple_int_boxes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[int, int, int], tuple[float, float, float]]] = []

        class _TempleIntRec:
            data = TempleWorldData()
            _candle_flame_specs: list = []
            _add_stained_glass_window = ts.TempleScene._add_stained_glass_window

            def _box(self, _par, pos, scale, rgb, rot=(0.0, 0.0, 0.0), **k):
                temple_int_boxes.append((pos, scale, rgb, (float(rot[0]), float(rot[1]), float(rot[2]))))

        with (
            mock.patch.object(ts, "Entity", side_effect=lambda **k: object()),
            mock.patch.object(ts, "add_votive_candle_cluster", lambda *a, **k: None),
            mock.patch.object(ts, "add_orthodox_statue", lambda *a, **k: None),
        ):
            ts.TempleScene._build_architecture(_TempleIntRec(), object(), object())

        self.assertGreater(len(temple_int_boxes), 900)

        for grp in (temple_ext_boxes, temple_int_boxes):
            self._assert_zero_coplanar_boxes([b for b in grp if b[3][2] == 0.0])


def _collect_fountain_boxes(tiers: int):
    from world.fountain_props import emit_fountain_stone

    boxes = []

    def box(pos, scl, rgb, rot_y=0.0):
        boxes.append((pos, scl, rgb, rot_y))

    emit_fountain_stone(box, 10.0, 2.0, -5.0, scale=1.0, tiers=tiers)
    return boxes


class TestFountainProps(unittest.TestCase):
    def test_static_masonry_has_no_coplanar_distinct_color_faces(self) -> None:
        for tiers in (1, 2):
            boxes = [b for b in _collect_fountain_boxes(tiers) if not b[3]]
            ext = [
                (
                    tuple(p[i] - s[i] / 2 for i in range(3)),
                    tuple(p[i] + s[i] / 2 for i in range(3)),
                    rgb,
                )
                for p, s, rgb, _ in boxes
            ]
            for i, (a0, a1, ca) in enumerate(ext):
                for b0, b1, cb in ext[i + 1 :]:
                    if ca == cb:
                        continue
                    for ax in range(3):
                        o1, o2 = (ax + 1) % 3, (ax + 2) % 3
                        if all(min(a1[o], b1[o]) - max(a0[o], b0[o]) > 0.004 for o in (o1, o2)):
                            for fa, fb in ((a0[ax], b0[ax]), (a1[ax], b1[ax])):
                                self.assertGreaterEqual(abs(fa - fb), 0.006, (tiers, a0, a1, b0, b1))

    def test_two_tier_is_taller_and_richer_than_one_tier(self) -> None:
        one, two = _collect_fountain_boxes(1), _collect_fountain_boxes(2)
        self.assertGreater(len(two), len(one))
        self.assertGreater(max(p[1] + s[1] / 2 for p, s, *_ in two), max(p[1] + s[1] / 2 for p, s, *_ in one))

    def test_water_animation_moves_and_stays_in_bounds(self) -> None:
        from ursina import Entity
        from world.fountain_props import FountainWater, animate_fountain_water, spawn_fountain_water

        for tiers in (1, 2):
            fw = spawn_fountain_water(Entity(), 0.0, 0.0, 0.0, tiers=tiers)
            self.assertIsInstance(fw, FountainWater)
            self.assertEqual(len(fw.droplets), 8)
            self.assertEqual(bool(fw.sheets), tiers == 2)
            animate_fountain_water(fw, 0.0)
            before = [tuple(e.position) for e, *_ in fw.droplets]
            animate_fountain_water(fw, 0.37)
            after = [tuple(e.position) for e, *_ in fw.droplets]
            self.assertNotEqual(before, after)
            for e, *_ in fw.droplets:
                self.assertLessEqual(abs(e.x), 1.0)
                self.assertLessEqual(abs(e.z), 1.0)
                self.assertGreater(e.y, 0.5)


class StrayPuddleTests(unittest.TestCase):
    def test_no_tiny_bodies_of_water(self):
        import numpy as np

        from world.overworld_data import PUDDLE_MAX_AREA, sample_terrain_height, sample_water_level

        step = 0.5
        # Offset from the puddle-fill grid so this samples between its points
        axis = np.arange(-233.75, 234.0, step, dtype=np.float32)
        X, Z = np.meshgrid(axis, axis)
        wet = (sample_water_level(X, Z) - sample_terrain_height(X, Z)) > 0.03
        unseen = set(zip(*(i.tolist() for i in np.nonzero(wet))))
        tiny = []
        while unseen:
            body = [unseen.pop()]
            for j, i in body:
                for dj in (-1, 0, 1):
                    for di in (-1, 0, 1):
                        if (j + dj, i + di) in unseen:
                            unseen.remove((j + dj, i + di))
                            body.append((j + dj, i + di))
            if len(body) * step * step < PUDDLE_MAX_AREA:
                j, i = body[0]
                tiny.append((float(axis[i]), float(axis[j]), len(body) * step * step))
        self.assertEqual(tiny, [], "stray puddles (x, z, area)")

    def test_reported_seep_is_dry(self):
        from world.overworld_data import sample_ground_fast

        ty, wy = sample_ground_fast(-71.0, 92.0)
        self.assertGreater(ty, wy)


class FullMapBiomeRegionTests(unittest.TestCase):
    def test_overworld_and_farshore_region_maps_cover_all_biomes(self) -> None:
        import numpy as np

        from core.frontier_outposts_site import OUTPOST_SITES
        from ui.map_ui import OVERWORLD_MAP_BIOME_STYLE, _farshore_region_rgba, _overworld_region_rgba
        from world import farshore_data as farshore
        from world.overworld_data import BIOME_IDS, WORLD_BOUND, WorldData, dominant_biome

        # Every biome in BIOME_IDS has a dedicated style entry
        for bid in BIOME_IDS:
            self.assertIn(bid, OVERWORLD_MAP_BIOME_STYLE)

        world = WorldData()
        avoid = [
            (float(lm.x), float(lm.z)) for lm in world.landmarks if not farshore.is_far(lm.x)
        ] + [(float(s.x), float(s.z)) for s in OUTPOST_SITES]
        rgba, labels = _overworld_region_rgba(size=128, avoid_points=avoid)
        self.assertEqual(rgba.shape, (128, 128, 4))
        self.assertEqual(rgba.dtype, np.uint8)
        self.assertEqual(set(labels.keys()), set(BIOME_IDS))
        for bid, (lx, lz) in labels.items():
            self.assertGreaterEqual(lx, -WORLD_BOUND)
            self.assertLessEqual(lx, WORLD_BOUND)
            self.assertGreaterEqual(lz, -WORLD_BOUND)
            self.assertLessEqual(lz, WORLD_BOUND)
            self.assertEqual(dominant_biome(lx, lz), bid, f"Label for {bid} landed outside its biome")

        far_rgba = _farshore_region_rgba(size=96)
        self.assertEqual(far_rgba.shape, (96, 96, 4))
        self.assertEqual(far_rgba.dtype, np.uint8)
        # Southern Sea (south row) differs from Ember Savannah (north-west) and Hearthwind Camp
        self.assertFalse(np.array_equal(far_rgba[4, 48, :3], far_rgba[70, 24, :3]))


if __name__ == "__main__":
    unittest.main()
