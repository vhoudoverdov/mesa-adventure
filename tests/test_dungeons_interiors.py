"""25-room roguelike tombs, door barriers, Pinecrest Inn minigames/lodging, Library, Temple, and Fortress."""
from __future__ import annotations

from tests._mesa_base import (
    MesaWorldTestCase,
    get_wiki_data,
    Beast,
    Butterfly,
    CAVERNS_EXTERIOR_PORTAL,
    CombatController,
    Critter,
    DIR_OFFSETS,
    DIR_OPPOSITE,
    Humanoid,
    LootChest,
    MONSTER_TYPES,
    OVERWORLD_EXIT_ID,
    Path,
    Pickaxe,
    PlayerProfile,
    ShortSword,
    Skeleton,
    TOMB_EXTERIOR_PORTAL,
    TombDungeon,
    TombRoomWorldData,
    Undead,
    ZombieDwarf,
    dominant_biome,
    format_overworld_coords,
    format_tomb_coords,
    spawn_monster,
    unittest,
)


class TestDungeonsAndInteriors(MesaWorldTestCase):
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

    def test_echoing_caverns_and_zombie_dwarf(self) -> None:
        # ZombieDwarf is an Undead, always aggressive, wielding a Pickaxe
        self.assertIn("zombie_dwarf", MONSTER_TYPES)
        self.assertTrue(issubclass(ZombieDwarf, Undead))
        self.assertFalse(issubclass(ZombieDwarf, Humanoid))
        zd = spawn_monster("zombie_dwarf", "zd_test", 0.0, 0.0, temperament="passive", seed=7)
        self.assertIsInstance(zd, ZombieDwarf)
        self.assertIsInstance(zd, Undead)
        self.assertEqual(zd.family, "undead")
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

    def test_echoing_caverns_runeforge_hold_and_sentinel(self) -> None:
        from assets.monsters import RuneforgeSentinel
        from core.elements import Element, elemental_multiplier

        caverns = TombDungeon.generate(num_rooms=25, seed=77, theme="echoing_caverns")
        self.assertEqual(caverns.get_room(0).name, "Ironpeak Haulage Gate")
        sanctum = next(r for r in caverns.rooms if r.archetype == "sun_sanctum")
        self.assertEqual(sanctum.name, "Vault of the Eternal Anvil")
        self.assertGreaterEqual(sanctum.ceil_y, 8.4)
        for rm in caverns.rooms:
            if rm.room_id > 0:
                self.assertGreaterEqual(rm.ceil_y, 7.8)

        # Sanctum is guarded by a Runeforge Sentinel + Zombie Dwarf honor-guards
        sanctum_species = [m.species_id for m in sanctum.monsters]
        self.assertIn("runeforge_sentinel", sanctum_species)
        self.assertIn("zombie_dwarf", sanctum_species)

        # Diverse Dwarven Deep-Hold roster across the 25 rooms
        all_species = {m.species_id for rm in caverns.rooms for m in rm.monsters}
        self.assertIn("runeforge_sentinel", all_species)
        self.assertIn("zombie_dwarf", all_species)
        self.assertTrue(all_species & {"sconce_crawler", "cobalt_demon", "keep_sapper"})
        self.assertNotIn("dwarven_miner", all_species)  # living dwarves are townsfolk, never foes

        # Runeforge Sentinel affinities & Runic Furnace Overdrive self-enrage at <= 50% HP
        sentinel = spawn_monster("runeforge_sentinel", "rs_test", 0.0, 0.0, seed=11)
        self.assertIsInstance(sentinel, RuneforgeSentinel)
        self.assertLess(elemental_multiplier(sentinel, Element.FIRE.value), 1.0)
        self.assertLess(elemental_multiplier(sentinel, Element.LIGHTNING.value), 1.0)
        self.assertGreater(elemental_multiplier(sentinel, Element.WATER.value), 1.0)
        self.assertGreater(elemental_multiplier(sentinel, Element.TIME.value), 1.0)
        self.assertFalse(sentinel.is_enraged)
        base_cd = sentinel.attack_cooldown
        sentinel.hp = sentinel.max_hp // 2
        sentinel.update_ai(0.05, 2.0, 2.0, self.world, player_alive=True)
        self.assertTrue(sentinel.is_enraged)
        self.assertLess(sentinel.attack_cooldown, base_cd)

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
        for req_sp in ("banner_shaman", "keep_sapper", "orc", "goblin", "magma", "loot_chest"):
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
        wiki_data = get_wiki_data()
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
        # Initial heavy lightning tick (4-5 damage)
        self.assertLessEqual(c_combat.hp, 26)
        self.assertGreaterEqual(c_combat.hp, 25)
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
        qs.cast_gcd = 0.0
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
        for _ in range(40):  # shared monster GCD may delay the ward by ~1.2s behind its first bolt
            ts_combat.update(0.05, 3.0, 0.0, 0.0, [ts], entry_world)
            if ts.is_shadow_warded:
                break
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
        y_mid, _ = tav.sample_ground_3d(stair_x, 2.0, FLOOR2_Y * 0.43)
        y_top, _ = tav.sample_ground_3d(stair_x, 6.2, FLOOR2_Y - 0.4)
        self.assertAlmostEqual(y_bot, FLOOR1_Y, places=2)
        self.assertTrue(FLOOR2_Y * 0.35 < y_mid < FLOOR2_Y * 0.65)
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
        cur = Currency(80)
        sess = TavernDiceSession(seed=7)
        sess.start("Maren", "tavern_patron_maren", cur)
        self.assertEqual(sess.state, TavernDiceSession.WAGER)
        self.assertEqual(sess.wager_copper, 20)
        ok_big, _ = sess.select_wager_index(3, cur)  # 200c > 80c -> rejected
        self.assertFalse(ok_big)
        ok_15, _ = sess.select_wager_index(2, cur)  # 60c <= 80c -> accepted
        self.assertTrue(ok_15)
        ok_roll, _ = sess.confirm_wager_and_roll(cur)
        self.assertTrue(ok_roll)
        self.assertEqual(cur.total_copper, 20)  # 60c staked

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
            self.assertEqual(cur.total_copper, 140)
        elif sess.outcome == "draw":
            self.assertEqual(cur.total_copper, 80)
        else:
            self.assertEqual(cur.total_copper, 20)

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
        self.assertEqual(ROOM_BUY_PERMANENT_COPPER, 25_000)

        tav = TavernWorldData(seed=11)
        cur = Currency(100)  # enough for nightly rental (60c), NOT enough for the 2g 50s permanent room

        # Nightly rental succeeds: bed allowed, stash chest NOT allowed!
        ok_rent, r_num, _ = tav.rent_room_for_night(cur)
        self.assertTrue(ok_rent)
        self.assertIsNotNone(r_num)
        self.assertEqual(cur.total_copper, 100 - ROOM_RENT_NIGHT_COPPER)
        self.assertAlmostEqual(tav.rented_room_hours_remaining, 24.0, places=2)
        rented_rm = next(r for r in tav.rooms if r.room_number == r_num)
        self.assertTrue(tav.can_sleep_in_room(rented_rm)[0])
        self.assertFalse(tav.can_use_stash_in_room(rented_rm)[0])

        # Rented room persists across partial ticks (and multiple rests) and expires after 24 in-game hours
        self.assertFalse(tav.tick_in_game_hours(10.0))
        self.assertEqual(tav.rented_room_number, r_num)
        self.assertAlmostEqual(tav.rented_room_hours_remaining, 14.0, places=2)
        self.assertTrue(tav.can_sleep_in_room(rented_rm)[0])
        prof_rent = PlayerProfile()
        prof_rent.rented_tavern_room = tav.rented_room_number
        prof_rent.rented_tavern_hours_remaining = tav.rented_room_hours_remaining
        restored_rent = PlayerProfile.from_dict(prof_rent.to_dict())
        self.assertEqual(restored_rent.rented_tavern_room, r_num)
        self.assertAlmostEqual(restored_rent.rented_tavern_hours_remaining, 14.0, places=2)
        tav.tick_in_game_hours(14.0)
        self.assertIsNone(tav.rented_room_number)
        self.assertAlmostEqual(tav.rented_room_hours_remaining, 0.0, places=2)
        self.assertFalse(tav.can_sleep_in_room(rented_rm)[0])
        # Re-rent for the permanent-purchase-failure check below
        cur.add(ROOM_RENT_NIGHT_COPPER)
        ok_rent2, r_num, _ = tav.rent_room_for_night(cur)
        self.assertTrue(ok_rent2)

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

        ok_rent_nv, _, msg_nv = tav_nv.rent_room_for_night(Currency(200))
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
        cur = Currency(120)
        sess = TavernDartsSession(seed=9)
        sess.start("Maren", cur)
        self.assertEqual(sess.state, TavernDartsSession.WAGER)
        self.assertTrue(sess.select_wager_index(2, cur)[0])  # 60c
        self.assertTrue(sess.trigger_action(cur)[0])        # confirm wager -> AIM_H
        self.assertEqual(cur.total_copper, 60)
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
        self.assertEqual(cur.total_copper, 180)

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

    def test_tavern_bar_patron_stays_at_north_bar_end_clear_of_bramwell_and_notice_board(self) -> None:
        from core.interactions import resolve_contextual_interaction
        from world.tavern_data import FLOOR1_Y, TavernWorldData, _PATRON_SPOTS

        # Bar-counter patron spot sits near the last barstool (6.25, 3.2) toward the north end of the bar
        bar_sx, bar_sz, _, bar_wps = _PATRON_SPOTS[1]
        self.assertGreater(bar_sx, 5.2)
        self.assertGreaterEqual(bar_sz, 3.2)
        for wx, wz in bar_wps:
            self.assertGreaterEqual(wz, 3.2)
            self.assertLessEqual(wz, 4.6)

        # Across seeds and patron patrol ticks, standing at the bar across from Bramwell always targets Bramwell,
        # and standing at the Notice Board always resolves to the Notice Board.
        for s in range(12):
            tav = TavernWorldData(seed=s)
            inn = next(n for n in tav.npcs if n.role == "innkeeper")
            for step in range(220):
                tav.update(0.05, sim_time=step * 0.05, px=6.2, py=FLOOR1_Y, pz=inn.z)
                if step % 20 != 0:
                    continue
                if abs(inn.z) <= 2.2:
                    for px_bar in (6.0, 6.35):
                        ix_bar = resolve_contextual_interaction(
                            zone="tavern",
                            px=px_bar,
                            py=FLOOR1_Y,
                            pz=inn.z,
                            facing_deg=90.0,
                            world_data=self.world,
                            tavern_data=tav,
                        )
                        self.assertIsNotNone(ix_bar)
                        self.assertEqual(ix_bar.kind, "tavern_npc")
                        self.assertEqual(ix_bar.target.role, "innkeeper")
                        self.assertEqual(ix_bar.target.name, "Bramwell")

                ix_board = resolve_contextual_interaction(
                    zone="tavern",
                    px=4.6,
                    py=FLOOR1_Y,
                    pz=8.6,
                    facing_deg=0.0,
                    world_data=self.world,
                    tavern_data=tav,
                )
                self.assertIsNotNone(ix_board)
                self.assertEqual(ix_board.kind, "tavern_notice_board")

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

    def test_crownwatch_throne_room_royals_have_no_z_fighting(self) -> None:
        """King, Queen, guards, thrones, dais and braziers: no coplanar same-facing overlapping faces."""
        from world.castle_data import BRAZIER_SPOTS, GUARD_SPOTS, KING_THRONE_X, OBSTACLES, QUEEN_THRONE_X
        from world.castle_royals import build_throne_room

        boxes: list[tuple[float, float, float, float, float, float, tuple[int, int, int]]] = []
        flames: list[tuple[float, float, float, float]] = []

        def span(x0, x1, y0, y1, z0, z1, rgb, emissive=False):
            self.assertLess(x0, x1)
            self.assertLess(y0, y1)
            self.assertLess(z0, z1)
            boxes.append((x0, x1, y0, y1, z0, z1, rgb))

        build_throne_room(span, 2.0, lambda x, y, z, size: flames.append((x, y, z, size)))
        self.assertGreater(len(boxes), 150)
        self.assertEqual(len(flames), 3 * len(BRAZIER_SPOTS))
        self.assertEqual(len(GUARD_SPOTS), 2)
        self.assertLess(KING_THRONE_X, 0.0)
        self.assertGreater(QUEEN_THRONE_X, 0.0)
        # Distinct colour stories: gold/crimson king, silver/violet queen
        cols = {b[6] for b in boxes}
        self.assertIn((226, 184, 72), cols)
        self.assertIn((168, 174, 190), cols)

        tol = 0.012  # closer than this reads as Z-fighting at the isometric camera distance
        for axis in range(3):
            lo_i, hi_i = axis * 2, axis * 2 + 1
            others = [i for i in range(3) if i != axis]
            for sign in (0, 1):  # 0: min face (faces -axis), 1: max face (faces +axis)
                faces = [(b[lo_i + sign], [(b[o * 2], b[o * 2 + 1]) for o in others], n) for n, b in enumerate(boxes)]
                if axis == 1 and sign == 0:
                    continue  # downward faces are never visible from the isometric camera
                for i in range(len(faces)):
                    for j in range(i + 1, len(faces)):
                        if abs(faces[i][0] - faces[j][0]) >= tol:
                            continue
                        ov = 1.0
                        for (a0, a1), (c0, c1) in zip(faces[i][1], faces[j][1]):
                            ov *= max(0.0, min(a1, c1) - max(a0, c0))
                        self.assertLess(ov, 1e-6, f"coplanar overlap axis={axis} sign={sign}: {boxes[i]} vs {boxes[j]}")

        # Footprints in OBSTACLES cover the dais, both braziers and both guards
        for bx, bz in BRAZIER_SPOTS:
            self.assertTrue(any(a < bx < b and c < bz < d for a, b, c, d, _fy in OBSTACLES))
        for gx, gz, _inward in GUARD_SPOTS:
            self.assertTrue(any(a < gx < b and c < gz < d for a, b, c, d, _fy in OBSTACLES))

    def test_crownwatch_castle_split_level_interior(self) -> None:
        from core.interactions import resolve_contextual_interaction
        from world.castle_data import (
            BAR_TAPS,
            CASTLE_DRINKS,
            CASTLE_ENTRY_SPAWN,
            GALLERY_Y,
            LOWER_Y,
            MAIN_Y,
            OBSTACLES,
            SEALED_DOOR_POS,
            UPPER_Y,
            CastleWorldData,
        )

        castle = CastleWorldData()

        def walk(route: list[tuple[float, float]]) -> tuple[float, float, float]:
            """Step a 0.36u-radius explorer along waypoints with the same 0.72u step-up rule as the player."""
            x, z = route[0]
            y = castle.sample_ground(x, z)[0]
            for tx, tz in route[1:]:
                for _ in range(600):
                    dx, dz = tx - x, tz - z
                    dist = (dx * dx + dz * dz) ** 0.5
                    if dist < 0.05:
                        break
                    step = min(0.1, dist)
                    nx, nz = castle.resolve_collisions_3d(x + dx / dist * step, z + dz / dist * step, y)
                    ny = castle.sample_ground(nx, nz)[0]
                    self.assertLessEqual(ny, y + 0.72, f"blocked climbing at {(nx, nz)}")
                    x, z, y = nx, nz, ny
            return x, z, y

        sx, sz, _ = CASTLE_ENTRY_SPAWN
        # 1. Each wing leads up and down to its own wing of the castle, all reachable on foot from the doors.
        routes = {
            "barracks": ([(sx, sz), (-17.5, -8.0), (-17.5, 6.0), (-17.5, 20.0), (-25.0, 24.0)], UPPER_Y),
            "undercroft": ([(sx, sz), (-16.0, -8.0), (-16.0, 0.5), (-35.0, 0.5), (-46.0, -2.0)], LOWER_Y),
            "tavern": ([(sx, sz), (17.5, -8.0), (17.5, 6.0), (17.5, 20.0), (17.0, 26.0)], UPPER_Y),
            "market": ([(sx, sz), (16.0, -8.0), (16.0, 0.5), (35.0, 0.5), (39.0, 3.0)], LOWER_Y),
            "gallery": ([(sx, sz), (0.0, -8.0), (0.0, 8.0), (0.0, 11.0)], GALLERY_Y),
        }
        for region, (route, floor_y) in routes.items():
            x, z, y = walk(route)
            self.assertEqual(castle.region_at(x, z), region)
            self.assertAlmostEqual(y, floor_y, places=3)
            # Camera stays inside the current room and below its ceiling
            min_x, max_x, min_z, max_z, max_y = castle.camera_bounds_for_pos(x, y, z)
            self.assertTrue(min_x < x < max_x and min_z < z < max_z)
            self.assertGreater(max_y, y + 8.0)

        # 2. Thick walls stop the explorer: no cutting across from the hall into the cellar or market.
        x, _z, _y = walk([(sx, sz), (0.0, -8.0), (-40.0, -8.0)])
        self.assertGreater(x, -22.0)
        x, _z, _y = walk([(sx, sz), (0.0, -8.0), (40.0, -8.0)])
        self.assertLess(x, 22.0)
        # Terrace balustrade blocks stepping off the gallery terrace into the stair well
        x, _z, y = walk([(sx, sz), (0.0, -8.0), (0.0, 4.0), (-6.0, 4.0), (-6.0, -3.0), (0.0, -3.0)])
        self.assertLess(x, -4.0)
        self.assertAlmostEqual(y, GALLERY_Y, places=3)

        # 3. Furniture only collides on its own level
        for mnx, mxx, mnz, mxz, fy in OBSTACLES:
            cx, cz = 0.5 * (mnx + mxx), 0.5 * (mnz + mxz)
            rx, rz = castle.resolve_collisions_3d(cx, cz, fy)
            self.assertFalse(mnx < rx < mxx and mnz < rz < mxz, f"inside obstacle {(mnx, mxx, mnz, mxz)}")

        # 4. Residents: 4 working merchants underground, a barkeep upstairs, guards in the barracks & hall
        self.assertEqual(len(castle.merchants), 4)
        self.assertEqual({n.shop_id for n in castle.merchants}, {"faire_armor", "faire_trinkets", "faire_apothecary", "faire_weapons"})
        for npc in castle.npcs:
            self.assertAlmostEqual(castle.sample_ground(npc.x, npc.z)[0], npc.y, places=3)
            self.assertEqual(npc.zone, "castle")
        for npc in castle.merchants:
            self.assertEqual(castle.region_at(npc.x, npc.z), "market")
            self.assertGreater(npc.purse.total_copper, 0)
        # Every merchant & resident can be spoken to from a walkable spot in front of them
        for npc in castle.npcs:
            front_z = npc.z + (-2.36 if npc.facing_deg == 180.0 else 2.36 if npc.facing_deg == 0.0 else 0.0)
            front_x = npc.x + (-2.0 if npc.facing_deg == -90.0 else 0.0)
            px, pz = castle.resolve_collisions_3d(front_x, front_z, npc.y)
            ix = resolve_contextual_interaction(
                zone="castle", px=px, py=npc.y, pz=pz, facing_deg=0.0, world_data=self.world, castle_data=castle
            )
            self.assertIsNotNone(ix, npc.name)
            self.assertIn(ix.kind, ("castle_npc", "castle_drink"))

        # 5. Drinks-only tavern: three taps along the bar, each a priced drink; no beds or lodging
        self.assertEqual(len(BAR_TAPS), 3)
        for drink_id, tx, tz in BAR_TAPS:
            drink = CASTLE_DRINKS[drink_id]
            self.assertGreater(drink.price_copper, 0)
            self.assertGreater(drink.heal_hp, 0)
            px, pz = castle.resolve_collisions_3d(tx, tz, UPPER_Y)
            ix = resolve_contextual_interaction(
                zone="castle", px=px, py=UPPER_Y, pz=pz, facing_deg=0.0, world_data=self.world, castle_data=castle
            )
            self.assertEqual(ix.kind, "castle_drink")
            self.assertIs(ix.target, drink)
            self.assertIn(f"({drink.price_copper}c)", ix.label)

        # 6. Dark cellar's sealed tomb door is reachable and inspectable
        px, pz = castle.resolve_collisions_3d(*SEALED_DOOR_POS, LOWER_Y)
        self.assertTrue(castle.is_near_sealed_door(px, pz))
        self.assertEqual(castle.light_profile(px, pz), "dark")
        ix = resolve_contextual_interaction(
            zone="castle", px=px, py=LOWER_Y, pz=pz, facing_deg=270.0, world_data=self.world, castle_data=castle
        )
        self.assertEqual(ix.kind, "enter_dungeon")
        self.assertEqual(ix.target, "crownwatch_catacombs")
        self.assertEqual(castle.light_profile(39.0, 3.0), "warm")
        self.assertEqual(castle.light_profile(sx, sz), "stone")
        self.assertEqual(castle.sample_ground(sx, sz)[0], MAIN_Y)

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
        self.assertAlmostEqual(mgr.total_speed_multiplier(), 1.05, places=2)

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

        # 3b. Lazy scene_factory + unload_on_exit + on_unload callback + release_static_mesh_buffers
        from world.mesh_utils import release_static_mesh_buffers
        from types import SimpleNamespace

        built_count = [0]
        destroyed_count = [0]
        unload_cb_count = [0]

        class _LazyDummyScene:
            def __init__(self) -> None:
                built_count[0] += 1
                self.active = False

            def set_active(self, flag: bool) -> None:
                self.active = flag

            def destroy(self) -> None:
                destroyed_count[0] += 1

        zr.register(
            ZoneSpec(
                "lazy_inn",
                fort,
                scene_factory=_LazyDummyScene,
                unload_on_exit=True,
                on_unload=lambda: unload_cb_count.__setitem__(0, unload_cb_count[0] + 1),
                is_safe_zone=True,
            )
        )
        self.assertFalse(zr.is_scene_loaded("lazy_inn"))
        self.assertEqual(built_count[0], 0)
        sc_inn = zr.set_only_active_scene("lazy_inn")
        self.assertTrue(zr.is_scene_loaded("lazy_inn"))
        self.assertEqual(built_count[0], 1)
        self.assertTrue(sc_inn.active)
        zr.set_only_active_scene("overworld")
        self.assertFalse(zr.is_scene_loaded("lazy_inn"))
        self.assertEqual(destroyed_count[0], 1)
        self.assertEqual(unload_cb_count[0], 1)
        self.assertTrue(s_ow.active)

        fake_mesh = SimpleNamespace(
            vertices=[1, 2, 3],
            normals=[1, 2, 3],
            colors=[1, 2, 3],
            uvs=[1, 2],
            triangles=[0, 1, 2],
            vertex_buffer=b"abc",
            _generated_vertices=[1],
        )
        release_static_mesh_buffers(fake_mesh)
        self.assertEqual(fake_mesh.vertices, [])
        self.assertEqual(fake_mesh.normals, [])
        self.assertEqual(fake_mesh.colors, [])
        self.assertEqual(fake_mesh.uvs, [])
        self.assertEqual(fake_mesh.triangles, [])
        self.assertIsNone(fake_mesh.vertex_buffer)
        self.assertIsNone(fake_mesh._generated_vertices)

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
        chapel_roster = ("acolyte", "hierophant", "censer_bearer", "brimstone_imp", "soot_imp", "seer", "chapel_guardian", "church_mouse", "candelabra_wraith", "sconce_crawler", "profaned_seraph")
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

        # Brimstone Imp: Monster -> Fiend taxonomy, always aggressive, 10x Apprentice's Ember Bolt
        self.assertIsInstance(imp, Fiend)
        self.assertEqual(imp.family, "fiend")
        self.assertEqual(imp.spell_slot.attack.id, "apprentice_ember_bolt")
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

    def test_every_tomb_sanctum_holds_one_boss_with_a_second_phase(self):
        from assets.monsters import spawn_monster
        from assets.monsters.tomb_bosses import TOMB_BOSS_BY_THEME, TOMB_BOSS_SPECIES
        from world.tomb_dungeon import TombDungeon, TombRoomWorldData

        for theme, species in TOMB_BOSS_BY_THEME.items():
            dungeon = TombDungeon.generate(seed=42, theme=theme)
            found = [(rm.archetype, m.species_id) for rm in dungeon.rooms for m in rm.monsters
                     if m.species_id in TOMB_BOSS_SPECIES]
            self.assertEqual(found, [("sun_sanctum", species)], theme)

            boss = spawn_monster(species, f"t_{species}", 0.0, 0.0, seed=1)
            self.assertEqual(boss.level_spec.rank, "boss")
            sanctum = next(r for r in dungeon.rooms if r.archetype == "sun_sanctum")
            guards = [m for m in sanctum.monsters if m.species_id not in (species, "loot_chest")]
            self.assertGreater(boss.max_hp, max(m.max_hp for m in guards), theme)

            world = TombRoomWorldData(sanctum)
            boss.update_ai(0.05, 30.0, 30.0, world)
            self.assertFalse(boss.is_enraged, theme)
            boss.hp = boss.max_hp // 2
            boss.update_ai(0.05, 30.0, 30.0, world)
            self.assertTrue(boss.is_enraged, theme)

        astral = TombDungeon.generate(seed=42, theme="astral_realm")
        self.assertFalse(any(m.species_id in TOMB_BOSS_SPECIES for rm in astral.rooms for m in rm.monsters))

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
        self.assertAlmostEqual(zwei_w.cooldown, 0.792, places=2)
        self.assertGreater(zwei_w.cooldown, clay_w.cooldown)
        self.assertGreater(zwei_w.swing_duration, clay_w.swing_duration)
        fast_2h = InventorySwordWeapon("fast_2h", "Fast 2H", 4, 8, cooldown=0.60, two_handed=True, heavy_two_handed_cadence=False)
        self.assertAlmostEqual(fast_2h.cooldown, 0.60, places=2)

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

    def test_no_dungeon_passive_regen_elevator_passenger_snap_temple_respawn_and_no_depth_text(self) -> None:
        """Verify #156 (no tomb Depth UI text), #158 (no passive regen in tombs; Regen spell still heals), #159 (elevator snaps player/merc/summons), #160 (Crownwatch Temple respawn facing Brother Aldric)."""
        import math
        from pathlib import Path
        from assets.combat import CombatController
        from assets.magic import ApprenticeRegen, ApprenticeSummonSkeleton
        from assets.monsters.mercenary import BarbarianMercenary
        from core.player_effects import PlayerEffectManager
        from world.bell_shrine_data import BellShrineWorldData
        from world.elevator import ElevatorPlatformSpec
        from world.temple_data import TEMPLE_RESPAWN_SPAWN, TempleWorldData
        from world.tomb_dungeon import TombDungeon, TombRoomWorldData

        # 1. (#158) Zero passive automatic health regen inside tombs for player & mercenary, while Regen spell still heals
        tomb = TombDungeon.generate(num_rooms=5, seed=31, theme="sun_tomb")
        r0_world = TombRoomWorldData(tomb.get_room(0))
        cc = CombatController(max_hp=20)
        cc.hp = 10
        merc = BarbarianMercenary("merc_no_tomb_regen", 0.0, -2.0)
        merc.hp = 10
        # Tick 10 seconds (200 x 0.05s) out of combat inside a tomb -> neither player nor mercenary regens passively!
        for _ in range(200):
            cc.update(0.05, 0.0, 0.0, 0.0, [merc], r0_world)
        self.assertEqual(cc.hp, 10)
        self.assertEqual(merc.hp, 10)

        # Casting Apprentice's Regen inside a tomb DOES replenish HP for both player and mercenary!
        regen_sp = ApprenticeRegen()
        pe = PlayerEffectManager()
        pe.apply_spell(regen_sp)
        merc.apply_regen(
            duration=regen_sp.buff_duration,
            tick_hp=regen_sp.regen_tick_hp,
            tick_interval=regen_sp.regen_tick_interval,
        )
        for _ in range(100):  # 5.0s > regen_tick_interval
            cc.update(0.05, 0.0, 0.0, 0.0, [merc], r0_world, player_effects=pe)
            gain_p, _ = pe.tick(0.05)
            cc.hp = min(cc.max_hp, cc.hp + gain_p)
        self.assertGreater(cc.hp, 10)
        self.assertGreater(merc.hp, 10)

        # 2. (#159) Generalized ElevatorPlatformSpec & BellShrineWorldData snap player, merc, and summons onto platform
        class _DummyPlayer:
            def __init__(self, x: float, z: float, facing_deg: float = 0.0) -> None:
                self.x = x
                self.y = 0.0
                self.z = z
                self.facing_deg = facing_deg
                self.radius = 0.36

            def teleport(self, x: float, z: float, facing_deg: float = 0.0) -> None:
                self.x = x
                self.z = z
                self.facing_deg = facing_deg

        shrine = BellShrineWorldData()
        player = _DummyPlayer(2.2, -2.1, facing_deg=15.0)
        merc_e = BarbarianMercenary("elev_merc", -6.5, -5.0)
        summon_e, _ = ApprenticeSummonSkeleton().spawn_summon(6.0, 4.5, 0.0)
        direction = shrine.start_elevator(player=player, companions=[merc_e, summon_e])
        self.assertEqual(direction, "descending")
        plat = shrine.elevator_platform
        self.assertIsInstance(plat, ElevatorPlatformSpec)
        for ent in (player, merc_e, summon_e):
            rad = float(getattr(ent, "radius", getattr(ent, "collision_radius", 0.36)))
            self.assertLessEqual(abs(ent.x - plat.center_x), plat.half_width - rad + 1e-5)
            self.assertLessEqual(abs(ent.z - plat.center_z), plat.half_depth - rad + 1e-5)

        # 3. (#160) TEMPLE_RESPAWN_SPAWN places player inside Crownwatch Temple facing Brother Aldric and back-wall statues
        temple = TempleWorldData()
        rx, rz, rf = TEMPLE_RESPAWN_SPAWN
        self.assertEqual((rx, rz), temple.resolve_collisions(rx, rz))
        self.assertLess(rz, temple.cleric.z)
        yaw_rad = math.radians(rf)
        fwd_x, fwd_z = math.sin(yaw_rad), math.cos(yaw_rad)
        to_aldric_x, to_aldric_z = temple.cleric.x - rx, temple.cleric.z - rz
        to_aldric_d = math.hypot(to_aldric_x, to_aldric_z)
        self.assertGreater((fwd_x * to_aldric_x + fwd_z * to_aldric_z) / to_aldric_d, 0.99)
        self.assertTrue(all(sz > temple.cleric.z for _sx, sz, *_ in temple.statues))

        # 4. (#156) No player-facing "(Depth ...)" strings remain in main.py or ui/map_ui.py
        repo_root = Path(__file__).resolve().parents[1]
        for rel in ("main.py", "ui/map_ui.py"):
            src = (repo_root / rel).read_text(encoding="utf-8")
            self.assertNotIn("(Depth ", src)

    def test_extensible_tomb_room_layouts_across_all_themes(self) -> None:
        import math
        from world.tomb_dungeon import TombDungeon, TombRoomSpec, TombRoomWorldData
        from world.tomb_layouts import (
            FocalFeatureSpec,
            LAYOUT_IDS,
            PillarSpec,
            SHAPE_PROFILES,
            THEME_LAYOUT_WEIGHTS,
            WALL_FEATURE_KINDS,
            collect_layout_colliders,
            verify_doors_connected,
        )

        all_themes = tuple(THEME_LAYOUT_WEIGHTS.keys())
        self.assertGreaterEqual(len(all_themes), 9)

        saw_toppled = False
        saw_stump = False
        saw_offcenter_focal = False
        saw_twin_focal = False
        saw_open_arena = False
        saw_wall_sconces = False
        saw_canal_bridge = False
        saw_sunken_arena = False
        saw_split_terrace = False
        seen_shapes: set[str] = set()
        seen_wall_feats: set[str] = set()
        seen_vignettes: set[str] = set()

        for idx, theme in enumerate(all_themes):
            dungeon = TombDungeon.generate(num_rooms=25, seed=101 + idx * 7, theme=theme)
            layout_ids = {rm.layout_id for rm in dungeon.rooms}
            self.assertTrue(layout_ids.issubset(set(LAYOUT_IDS)))
            self.assertGreaterEqual(
                len(layout_ids),
                5,
                f"Theme {theme!r} should exhibit diverse room layouts, got {layout_ids}",
            )

            for rm in dungeon.rooms:
                # 1. Cutaway parity: pillar_coords must match intact standing pillars only
                intact_coords = tuple((p.x, p.z) for p in rm.pillars if p.state == "intact")
                self.assertEqual(rm.pillar_coords, intact_coords)

                # 2. Door connectivity guarantee for every generated room
                cols = collect_layout_colliders(rm.pillars, rm.brazier_coords, rm.focal_features)
                self.assertTrue(
                    verify_doors_connected(rm.half_x, rm.half_z, rm.doors, cols),
                    f"Room {rm.room_id} ({rm.layout_id}) in {theme} failed door connectivity!",
                )

                # 3. Flame budget cap (<= 6 live flames per non-sanctum room; 0 in Astral Realm)
                live_flames = (
                    sum(1 for p in rm.pillars if p.state == "intact" and p.has_torch)
                    + len(rm.brazier_coords)
                    + sum(1 for sc in rm.wall_sconces if sc.lit)
                )
                if theme == "astral_realm":
                    self.assertEqual(live_flames, 0)
                elif rm.archetype != "sun_sanctum":
                    self.assertLessEqual(live_flames, 6)

                if any(p.state == "toppled" for p in rm.pillars):
                    saw_toppled = True
                if any(p.state == "stump" for p in rm.pillars):
                    saw_stump = True
                if any(abs(ff.x) > 0.5 or abs(ff.z) > 0.5 for ff in rm.focal_features):
                    saw_offcenter_focal = True
                if len(rm.focal_features) >= 2:
                    saw_twin_focal = True
                if rm.layout_id == "open_arena" and not rm.pillars:
                    saw_open_arena = True
                if rm.wall_sconces:
                    saw_wall_sconces = True
                self.assertIn(rm.shape_profile, SHAPE_PROFILES)
                seen_shapes.add(rm.shape_profile)
                for wf in rm.wall_features:
                    self.assertNotIn(
                        wf.wall_dir,
                        rm.doors,
                        f"WallFeature {wf} must only be placed on a doorless wall!",
                    )
                    self.assertIn(wf.kind, WALL_FEATURE_KINDS)
                    seen_wall_feats.add(wf.kind)
                for ff in rm.focal_features:
                    if ff.kind in ("fallen_statue", "explorer_camp", "ritual_sigil", "floor_grate"):
                        seen_vignettes.add(ff.kind)
                if rm.layout_id == "canal_bridge":
                    saw_canal_bridge = True
                    rm_w = TombRoomWorldData(rm)
                    bridge = next(z for z in rm.floor_zones if z.kind == "bridge")
                    bcx = 0.5 * (bridge.min_x + bridge.max_x)
                    bcz = 0.5 * (bridge.min_z + bridge.max_z)
                    by, bin_w = rm_w.sample_ground(bcx, bcz)
                    self.assertAlmostEqual(by, 0.06, places=2)
                    self.assertFalse(bin_w)
                elif rm.layout_id == "sunken_arena":
                    saw_sunken_arena = True
                    rm_w = TombRoomWorldData(rm)
                    py, _ = rm_w.sample_ground(0.0, 0.0)
                    self.assertAlmostEqual(py, -0.42, places=2)
                    # Outer doorway rim stays flush at y=0.0
                    ry, _ = rm_w.sample_ground(rm.half_x - 1.0, 0.0)
                    self.assertAlmostEqual(ry, 0.0, places=2)
                elif rm.layout_id == "split_terrace":
                    saw_split_terrace = True
                    rm_w = TombRoomWorldData(rm)
                    ter = next(z for z in rm.floor_zones if z.kind == "terrace")
                    tcx = 0.5 * (ter.min_x + ter.max_x)
                    tcz = 0.5 * (ter.min_z + ter.max_z)
                    ty, _ = rm_w.sample_ground(tcx, tcz)
                    self.assertAlmostEqual(ty, 0.48, places=2)
                    for m in rm.monsters:
                        ey, _ = rm_w.sample_ground(m.x, m.z)
                        self.assertAlmostEqual(m.y, ey, places=2)

        self.assertTrue(saw_toppled, "Expected at least one room with a toppled pillar barrier")
        self.assertTrue(saw_stump, "Expected at least one room with a shattered pillar stump")
        self.assertTrue(saw_offcenter_focal, "Expected at least one room with an off-center/wall-hugging focal piece")
        self.assertTrue(saw_twin_focal, "Expected at least one room with twin flanking focal features")
        self.assertTrue(saw_open_arena, "Expected at least one sparse open_arena room with 0 pillars")
        self.assertTrue(saw_wall_sconces, "Expected at least one room lit by perimeter wall sconces")
        self.assertTrue(saw_canal_bridge, "Expected at least one canal_bridge room")
        self.assertTrue(saw_sunken_arena, "Expected at least one sunken_arena room")
        self.assertTrue(saw_split_terrace, "Expected at least one split_terrace room")
        self.assertEqual(seen_shapes, set(SHAPE_PROFILES), f"Expected all room shape profiles, got {seen_shapes}")
        self.assertEqual(seen_wall_feats, set(WALL_FEATURE_KINDS), f"Expected all wall feature kinds, got {seen_wall_feats}")
        self.assertGreaterEqual(len(seen_vignettes), 3, f"Expected diverse static vignettes, got {seen_vignettes}")

        # 4. Toppled pillar fallen-shaft collision pushes player out, while off-center pool samples water at (fx, fz)
        fallen = PillarSpec(-4.0, -4.0, state="toppled", fall_deg=45.0, fall_len=3.8, has_torch=False)
        pool = FocalFeatureSpec("oasis_pool", x=4.5, z=0.0, scale=0.8)
        custom_spec = TombRoomSpec(
            room_id=99,
            grid_x=0,
            grid_z=0,
            name="Test Ruin",
            archetype="pillared_hall",
            depth=1,
            half_x=10.0,
            half_z=10.0,
            ceil_y=17.0,
            doors={"S": 0, "N": 1},
            palette=((80, 60, 40), (110, 90, 65), (140, 115, 80)),
            pillar_coords=(),
            brazier_coords=(),
            rubble_coords=(),
            center_feature="oasis_pool",
            puzzle_slot="none",
            layout_id="split_lane_ruin",
            pillars=(fallen,),
            focal_features=(pool,),
        )
        world = TombRoomWorldData(custom_spec)
        segs = fallen.fallen_segments()
        self.assertGreaterEqual(len(segs), 3)
        sx, sz, _sr = segs[1]
        rx, rz = world.resolve_collisions(sx + 0.05, sz, player_radius=0.35)
        self.assertGreater(math.hypot(rx - sx, rz - sz), 0.85)
        fy_pool, in_water_pool = world.sample_ground(4.5, 0.0)
        self.assertTrue(in_water_pool)
        self.assertAlmostEqual(fy_pool, -0.22, places=2)
        fy_center, in_water_center = world.sample_ground(0.0, 0.0)
        self.assertFalse(in_water_center)
        self.assertAlmostEqual(fy_center, 0.0, places=2)

    def test_tomb_room_interactives_and_minimap_landmarks(self) -> None:
        from core.interactions import resolve_contextual_interaction
        from ui.map_ui import tomb_room_landmark_tags
        from world.tomb_dungeon import TombDungeon, TombRoomWorldData
        from world.tomb_layouts import RoomInteractiveSpec

        dungeon = TombDungeon.generate(num_rooms=25, seed=202, theme="sun_tomb")
        sanctum = next(r for r in dungeon.rooms if r.archetype == "sun_sanctum")
        self.assertIn("portal", tomb_room_landmark_tags(sanctum))
        self.assertIn("chest", tomb_room_landmark_tags(sanctum))

        # Test all three interactive kinds deterministically on a room
        rm = dungeon.get_room(1)
        rm.light_mult = 0.78
        journal = RoomInteractiveSpec("camp_journal", 2.0, 2.0, "Read Explorer's Journal")
        shrine = RoomInteractiveSpec("cold_shrine", -3.0, 0.0, "Light Cold Shrine")
        lever = RoomInteractiveSpec("alcove_lever", 0.0, -3.0, "Pull Stone Lever")
        rm.interactives = [journal, shrine, lever]
        self.assertIn("interactive", tomb_room_landmark_tags(rm))

        rm_w = TombRoomWorldData(rm)
        ctx = resolve_contextual_interaction(
            zone="tomb",
            px=-3.0,
            py=0.0,
            pz=0.0,
            facing_deg=0.0,
            world_data=None,
            tomb_active_world=rm_w,
            tomb_dungeon=dungeon,
            include_professions=False,
        )
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.kind, "tomb_interactive")
        self.assertIs(ctx.target, shrine)

        # 1. Cold shrine brightens room and heals
        res_s = dungeon.activate_room_interactive(rm.room_id, shrine, player_max_hp=120)
        self.assertGreaterEqual(rm.light_mult, 1.04)
        self.assertGreater(res_s.get("heal", 0), 0)
        self.assertTrue(shrine.activated)

        # 2. Camp journal returns Sanctum direction & chamber count
        res_j = dungeon.activate_room_interactive(rm.room_id, journal)
        self.assertIn("Sanctum", res_j["message"])
        self.assertTrue(journal.activated)

        # 3. Alcove lever either unlocks a locked chest or raises a bonus loot_chest
        before_chests = sum(1 for m in rm.monsters if m.species_id == "loot_chest")
        res_l = dungeon.activate_room_interactive(rm.room_id, lever)
        self.assertTrue(lever.activated)
        after_chests = sum(1 for m in rm.monsters if m.species_id == "loot_chest")
        self.assertTrue(bool(res_l.get("unlocked_chest")) or after_chests == before_chests + 1)

        # Once all interactives are activated, minimap landmark clears "interactive"
        self.assertNotIn("interactive", tomb_room_landmark_tags(rm))

        # reset_room restores interactives to unactivated
        rm.reset_room()
        self.assertTrue(all(not ix.activated for ix in rm.interactives))

    def test_leap_blink_vaults_perched_side_rooms_and_mercenary_isolation(self) -> None:
        """Verify distinct Leap high ledges & Blink iron-grate vaults, side-room perched enemies,
        mercenary non-following, Vex unreachable refusal (requiring Fiddle/Disengage), and melee vs ranged rules."""
        from collections import deque
        from assets.combat.controller import CombatController, has_line_of_sight
        from assets.items import get_item
        from assets.monsters import DEFAULT_LOCKED_CHEST_TRAP, spawn_monster
        from assets.weapons import InventoryStaffWeapon, InventorySwordWeapon
        from world.tomb_dungeon import TombDungeon, TombRoomWorldData
        from world.tomb_layouts import HIGH_LEDGE_Y, build_mobility_feature

        # 1. Across generated tombs, perched-enemy rooms ONLY appear in side rooms (never on shortest path to Sanctum)
        dungeon = TombDungeon.generate(num_rooms=25, seed=77, theme="sun_tomb")
        sanctum = next(r for r in dungeon.rooms if r.archetype == "sun_sanctum")
        # Recompute shortest path from Room 0 to Sanctum independently
        q = deque([0])
        parent = {0: -1}
        while q:
            cur = q.popleft()
            if cur == sanctum.room_id:
                break
            for nxt in dungeon.get_room(cur).doors.values():
                if nxt >= 0 and nxt not in parent:
                    parent[nxt] = cur
                    q.append(nxt)
        main_path: set[int] = set()
        node = sanctum.room_id
        while node >= 0:
            main_path.add(node)
            node = parent[node]

        perch_rooms = [r for r in dungeon.rooms if r.mobility_feature_kind in ("leap_perch", "blink_perch")]
        vault_rooms = [r for r in dungeon.rooms if r.mobility_feature_kind in ("leap_vault", "blink_vault")]
        self.assertGreaterEqual(len(perch_rooms), 1, "Expected at least one perched-enemy side room")
        self.assertGreaterEqual(len(vault_rooms), 2, "Expected Leap and Blink optional treasure vaults")
        for r in perch_rooms:
            self.assertTrue(r.is_side_room)
            self.assertNotIn(r.room_id, main_path, f"Perched room {r.room_id} must not lie on the main path")

        # 2. Build controlled Leap ledge and Blink iron-grate rooms on a clean base room
        base_rm = dungeon.get_room(0)
        leap_feat = build_mobility_feature("N", "leap_ledge", base_rm.half_x, base_rm.half_z, barrier_id="g_leap")
        blink_feat = build_mobility_feature("S", "blink_grate", base_rm.half_x, base_rm.half_z, barrier_id="g_blink")
        base_rm.floor_zones = (leap_feat["floor_zone"],)
        base_rm.grate_barriers = (blink_feat["grate_barrier"],)
        base_rm.opened_grates.clear()
        latch_ix = blink_feat["interactive"]
        base_rm.interactives = [latch_ix]
        rm_w = TombRoomWorldData(base_rm)

        # 2a. Leap climbs the y=2.35 high ledge; Blink does NOT
        start_z = base_rm.half_z - 4.4
        leap_dest = CombatController._travel_destination(rm_w, 0.0, 0.0, start_z, facing_deg=0.0, reach=10.0, leap=True)
        blink_dest = CombatController._travel_destination(rm_w, 0.0, 0.0, start_z, facing_deg=0.0, reach=7.0, leap=False)
        self.assertAlmostEqual(rm_w.sample_ground(leap_dest[0], leap_dest[1])[0], HIGH_LEDGE_Y, places=2)
        self.assertAlmostEqual(rm_w.sample_ground(blink_dest[0], blink_dest[1])[0], 0.0, places=2)

        # 2b. Blink phases through the closed iron grate; Leap & walking stop outside it
        g_start_z = -base_rm.half_z + 4.2
        blink_g = CombatController._travel_destination(rm_w, 0.0, 0.0, g_start_z, facing_deg=180.0, reach=7.0, leap=False)
        leap_g = CombatController._travel_destination(rm_w, 0.0, 0.0, g_start_z, facing_deg=180.0, reach=10.0, leap=True)
        gb = blink_feat["grate_barrier"]
        self.assertTrue(gb.contains_cell(blink_g[0], blink_g[1]), "Blink should land inside the iron-grate alcove")
        self.assertFalse(gb.contains_cell(leap_g[0], leap_g[1]), "Leap must stop at the floor-to-ceiling iron grate")

        # 2c. Grate latch is inside-only; activating it opens the grate and reset_room re-closes it
        self.assertIsNone(rm_w.find_nearby_interactive(latch_ix.x, -base_rm.half_z + 4.0, trigger_radius=2.6))
        self.assertIs(rm_w.find_nearby_interactive(latch_ix.x, latch_ix.z, trigger_radius=2.6), latch_ix)
        res_open = dungeon.activate_room_interactive(base_rm.room_id, latch_ix)
        self.assertIn("g_blink", res_open.get("opened_grates", []))
        self.assertIn("g_blink", base_rm.opened_grates)
        base_rm.reset_room()
        self.assertNotIn("g_blink", base_rm.opened_grates)

        # 3. Mercenary does NOT follow onto the Leap ledge or through the closed Blink grate
        vex = spawn_monster("merc_rogue", "test_vex", x=0.0, z=0.0, y=0.0, temperament="ally")
        vex.is_player_ally = True
        ctrl = CombatController()
        ax, az, ay, _ = leap_feat["anchor"]
        for _ in range(30):
            ctrl.update(0.05, ax, ay, az, [vex], rm_w)
        self.assertLess(vex.y, 0.5, "Mercenary must not climb onto a Leap high ledge")
        bx, bz, by, _ = blink_feat["anchor"]
        for _ in range(30):
            ctrl.update(0.05, bx, by, bz, [vex], rm_w)
        self.assertFalse(gb.contains_cell(vex.x, vex.z), "Mercenary must not pass through a closed iron grate")

        # 4. Locked & trapped chest on Leap ledge: Vex refuses ("unreachable"), Fiddle unlocks it
        ledge_chest = spawn_monster(
            "loot_chest",
            "test_ledge_chest",
            x=ax,
            z=az,
            y=ay,
            temperament="passive",
            is_locked=True,
            trap=DEFAULT_LOCKED_CHEST_TRAP,
        )
        outcome, evs = ctrl.try_open_locked_chest(
            ledge_chest,
            mercenary=vex,
            px=ax,
            py=ay,
            pz=az - 0.8,
            monsters=[vex, ledge_chest],
            world=rm_w,
        )
        self.assertEqual(outcome, "unreachable")
        self.assertTrue(ledge_chest.is_locked)
        self.assertLess(vex.y, 0.5, "Vex must not teleport onto the ledge when refusing")

        # Adept's Fiddle / Wizard's Disengage works when player is on the ledge
        disengage_item = get_item("staff_disengage") or get_item("wand_fiddle")
        if disengage_item is not None:
            ctrl.weapon = InventoryStaffWeapon(disengage_item)
            ok_lock, _ = ctrl.try_cast_lockpick_spell(
                ax, ay, az - 0.8, 0.0, [ledge_chest], world=rm_w, target=ledge_chest
            )
            self.assertTrue(ok_lock)
            self.assertFalse(ledge_chest.is_locked)

        # 5. Combat verticality & grate LOS: melee blocked, ranged/spells allowed, perched mob stays on ledge
        perched_mob = spawn_monster("skeleton", "test_perch_skel", x=ax, z=az, y=ay, temperament="aggressive")
        perched_mob.perched_on_ledge = True
        caged_mob = spawn_monster("skeleton", "test_caged_skel", x=bx, z=bz, y=0.0, temperament="aggressive")
        ctrl_melee = CombatController()
        # Melee from floor directly below the ledge cannot hit perched_mob
        hp_before = perched_mob.hp
        ctrl_melee.try_attack(ax, 0.0, base_rm.half_z - 3.6, 0.0, [perched_mob], world=rm_w)
        self.assertEqual(perched_mob.hp, hp_before, "Floor melee must not hit a perched enemy 2.35u above")
        # Melee from outside the closed grate cannot hit caged_mob
        ctrl_melee.cooldown_timer = 0.0
        hp_caged = caged_mob.hp
        ctrl_melee.try_attack(bx, 0.0, -base_rm.half_z + 3.8, 180.0, [caged_mob], world=rm_w)
        self.assertEqual(caged_mob.hp, hp_caged, "Melee must not strike through a closed iron grate")
        # Ranged / spell LOS passes through the iron grate
        self.assertTrue(has_line_of_sight(rm_w, bx, -base_rm.half_z + 4.5, bx, bz, ignore_grates=True))
        self.assertFalse(has_line_of_sight(rm_w, bx, -base_rm.half_z + 4.5, bx, bz, ignore_grates=False))
        # Perched monster stays on its high ledge while chasing a floor-level player
        for _ in range(30):
            perched_mob.update_ai(0.05, 0.0, 0.0, rm_w, player_alive=True)
        self.assertAlmostEqual(perched_mob.y, HIGH_LEDGE_Y, places=2)


if __name__ == "__main__":
    unittest.main()
