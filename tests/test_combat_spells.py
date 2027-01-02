"""Weapons, magic staves, spell ranks/casters, restoratives, summons, and time magic."""
from __future__ import annotations

import dataclasses

from tests._mesa_base import (
    MesaWorldTestCase,
    get_wiki_data,
    BIOME_IDS,
    CombatController,
    FISH_CATALOG,
    MAGIC_CATALOG,
    MMOSimulator,
    MONSTER_TYPES,
    Mage,
    MagicAttack,
    MagicBolt,
    MagicProjectile,
    Monster,
    OVERWORLD_EXIT_ID,
    Path,
    ShortSword,
    Skeleton,
    SpellSlot,
    TombDungeon,
    TombRoomWorldData,
    Undead,
    Zombie,
    dominant_biome,
    random,
    spawn_monster,
    unittest,
)


class TestCombatAndSpells(MesaWorldTestCase):
    def test_zombie_and_mage_monsters_and_magic_bolts(self) -> None:
        from world import farshore_data as farshore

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

        # Overworld monsters all spawn on dry land, tidal hunters aside; the Tomb spawns all three undead species (skeleton, zombie, mage)
        ow_species = {m.species_id for m in self.world.monsters}
        self.assertNotIn("zombie", ow_species)
        self.assertNotIn("skeleton", ow_species)
        self.assertNotIn("mage", ow_species)
        for m in self.world.monsters:
            if farshore.in_flats(m.x, m.z):
                continue  # the tide comes and goes over the Drowning Flats, and so do its hunters
            _, in_water = self.world.sample_ground(m.x, m.z)
            self.assertFalse(in_water, f"Overworld monster {m.id} spawned in water!")

        tomb_species = {m.species_id for rm in dungeon.rooms for m in rm.monsters}
        self.assertTrue({"skeleton", "zombie", "mage", "loot_chest"}.issubset(tomb_species))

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

        # 3. Every simulated player has a unique handle and together they cover every overworld biome
        self.assertEqual(len(mmo.players), 35)
        self.assertEqual(len({p.profile.handle for p in mmo.players}), 35)
        player_biomes = {sp.profile.home_biome for sp in mmo.players}
        self.assertEqual(player_biomes, set(BIOME_IDS))

        # 4. In Red-Rock Mesa, no outdoor skeletons or skeleton mages spawn (undead remain inside the Tomb)
        mesa_undead = [
            m for m in self.world.monsters
            if m.species_id in ("skeleton", "mage") and dominant_biome(m.x, m.z) == "mesa"
        ]
        self.assertEqual(mesa_undead, [])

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
        wiki_data = get_wiki_data()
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
        from wiki.arsenal_fx import SCENES

        def animated(node):
            return bool(node.get("an")) or any(animated(ch) for ch in node.get("ch", []))

        for s in spells:
            if s["id"] in SCENES:
                # Bespoke scene: a real target or ally, moving parts, and none of the generic bar aura
                self.assertTrue(animated(s["model"]), s["id"])
                self.assertRegex(s["showcase_badge"], "^(Target:|Preview on) ", s["id"])
                continue
            fx_tags = [ch.get("fx") for ch in s["model"].get("ch", []) if ch.get("fx")]
            if s.get("effect_type") in ("summon", "unlock"):
                # Summons show the summoned monster; lock spells show the locked chest (no FX overlay)
                self.assertEqual(len(fx_tags), 0)
                self.assertGreater(s.get("part_count", 0), 8)
            else:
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
        wiki_data = get_wiki_data()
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
        # Normal attack always swings physically and preserves staff charges
        skel_melee = Skeleton("sk_staff_melee", 0.0, 1.8, seed=1)
        evs_melee = ctrl_c.try_attack(0.0, 0.0, 0.0, 0.0, [skel_melee])
        self.assertTrue(any(ev.kind in ("hit", "kill") for ev in evs_melee))
        self.assertFalse(any(ev.kind == "cast" for ev in evs_melee))
        self.assertEqual(cantor_inv.charges, init_max_c)

        # Explicit target-cast (Ctrl + LMB) fires the spell at the clicked target
        ctrl_c.cooldown_timer = 0.0
        skel_far = Skeleton("sk_staff_cast", 0.0, 7.0, seed=2)
        hp0 = skel_far.hp
        evs_cast = ctrl_c.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [skel_far], target=skel_far)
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
        from ui.merchant_shop_ui import get_merchant_pool

        stock_ids = {it.item_id for it in get_merchant_pool("faire_magic_weapons")}
        self.assertIn("simple_wooden_staff", stock_ids)
        self.assertIn("cantors_apprentice_stave", stock_ids)
        self.assertEqual(len(stock_ids), 38)
        shelf_ids = {it.item_id for it in get_merchant_stock("faire_magic_weapons")}   # Orin's shelf is a subset
        self.assertLess(len(shelf_ids), 38)
        self.assertTrue({"simple_wooden_staff", "cantors_apprentice_stave"} <= shelf_ids)

        cur = Currency(total_copper=200)
        orin_purse = Currency(total_copper=orin.purse.total_copper)
        missing_c = init_max_c - 1
        ok_r, msg_r, restored = recharge_player_staves(inv, cur, merchant_purse=orin_purse, copper_per_charge=1)
        self.assertTrue(ok_r, msg_r)
        self.assertEqual(restored, missing_c)
        self.assertEqual(reloaded.charges, init_max_c)
        self.assertEqual(cur.total_copper, 200 - missing_c)
        self.assertEqual(orin_purse.total_copper, orin.purse.total_copper + missing_c)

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

    def test_summoning_spell_taxonomy_and_inverted_combat(self) -> None:
        import random
        from assets.combat.controller import CombatController
        from core.player_effects import PlayerEffectManager
        from assets.magic import SPELL_CATALOG, SpellRank, SummonSpell
        from assets.monsters import Skeleton, UndeadCleric

        expected = {
            "apprentice_summon_skeleton": (SpellRank.APPRENTICE, "skeleton", 0.0),
            "apprentice_summon_zombie": (SpellRank.APPRENTICE, "zombie", 0.0),
            "adept_summon_bear": (SpellRank.ADEPT, "bear", 0.0),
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

    def test_hurt_message_does_not_name_the_players_own_buffs(self) -> None:
        from assets.magic.spells import SPELL_CATALOG
        from core.player_effects import PlayerEffectManager

        pe = PlayerEffectManager()
        pe.apply_song(SPELL_CATALOG["apprentice_song_vigor"])
        cc = CombatController(max_hp=85)
        events: list = []
        cc._apply_player_damage(
            1, "Seaweed", 0.0, 0.0, 0.0, [], events, verb="blasted", damage_type="water", player_effects=pe
        )
        self.assertEqual([e.message for e in events], ["Seaweed blasted you for -1 HP (84/85)"])

    def test_cobalt_demon_reflects_magic_but_not_physical_damage(self) -> None:
        from assets.magic import ArchmageSummonFiend
        from assets.magic.spells import SPELL_CATALOG
        from assets.monsters import CobaltDemon

        def bolt(owner_id: str, x: float, from_player: bool, dmg: int = 4, dtype: str = "lightning", spell: str = "archmage_chain_lightning"):
            return MagicProjectile(
                projectile_id=f"t_{owner_id}", spell_id=spell, owner_id=owner_id, owner_name=owner_id,
                x=x, y=1.0, z=0.0, vx=0.0, vy=0.0, vz=0.0, damage=dmg, damage_type=dtype,
                max_age=5.0, from_player=from_player,
            )

        self.assertTrue(CobaltDemon("d0", 0.0, 0.0).reflects_magic)
        self.assertFalse(Skeleton("s0", 0.0, 0.0).reflects_magic)

        # 1. Hostile demon: the PLAYER's chain lightning bolt is reflected onto the player; the demon takes nothing
        demon = CobaltDemon("hostile_demon", 3.0, 0.0)
        demon.engaged = True
        cc = CombatController(max_hp=40)
        cc.projectiles.append(bolt("player", 3.0, True))
        evs = cc.update(0.01, -20.0, 0.0, 0.0, [demon], self.world)
        self.assertEqual(demon.hp, demon.max_hp)
        self.assertLess(cc.hp, cc.max_hp)
        self.assertTrue(any(e.kind == "player_hurt" for e in evs))
        self.assertTrue(any("reflects" in e.message for e in evs))

        # 2. Physical (arrow) projectile is NOT reflected
        demon2 = CobaltDemon("hostile_demon2", 3.0, 0.0)
        cc2 = CombatController(max_hp=40)
        cc2.projectiles.append(bolt("player", 3.0, True, dtype="piercing", spell="ranged_arrow"))
        cc2.update(0.01, -20.0, 0.0, 0.0, [demon2], self.world)
        self.assertLess(demon2.hp, demon2.max_hp)
        self.assertEqual(cc2.hp, cc2.max_hp)

        # 3. Hostile demon vs. a companion's bolt: damage lands on the companion who cast it
        merc_like, _ = SPELL_CATALOG["apprentice_summon_skeleton"].spawn_summon(-6.0, 0.0, 0.0, rng=random.Random(3))
        demon3 = CobaltDemon("hostile_demon3", 3.0, 0.0)
        cc3 = CombatController(max_hp=40)
        cc3.projectiles.append(bolt(merc_like.id, 3.0, True))
        ally_hp = merc_like.hp
        cc3.update(0.01, -20.0, 0.0, 0.0, [merc_like, demon3], self.world)
        self.assertEqual(demon3.hp, demon3.max_hp)
        self.assertLess(merc_like.hp, ally_hp)

        # 4. Summoned (friendly) demon: an ENEMY caster's bolt is reflected back onto that enemy
        class _FakeSummon(ArchmageSummonFiend):
            alt_summon_species = (("cobalt_demon", 1.0),)
            hostile_chance = 0.0

        friendly, is_h = _FakeSummon().spawn_summon(3.0, 0.0, 0.0, rng=random.Random(8))
        self.assertFalse(is_h)
        self.assertEqual(friendly.species_id, "cobalt_demon")
        self.assertTrue(friendly.is_player_ally)
        friendly.summon_materialize_timer = 0.0
        foe = Skeleton("foe_caster", 8.0, 0.0, seed=2)
        cc4 = CombatController(max_hp=40)
        cc4.projectiles.append(bolt(foe.id, 3.0, False, dtype="magic", spell="apprentice_magic_bolt"))
        foe_hp = foe.hp
        cc4.update(0.01, -20.0, 0.0, 0.0, [friendly, foe], self.world)
        self.assertEqual(friendly.hp, friendly.max_hp)
        self.assertLess(foe.hp, foe_hp)
        self.assertEqual(cc4.hp, cc4.max_hp)

        # 5. Summon Fiend can roll either species (seeded) and still honours the 50% hostile backfire
        species_seen = {ArchmageSummonFiend().spawn_summon(0.0, 0.0, 0.0, rng=random.Random(i))[0].species_id for i in range(40)}
        self.assertEqual(species_seen, {"brimstone_imp", "cobalt_demon"})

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
        self.assertAlmostEqual(stop_sp.buff_duration, 5.0)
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

        # Behavioral restraint: does not cast Stop immediately upon engaging (separate from spell cooldown)
        cast_elf = MachineElf("elf_caster", 0.0, 6.0, seed=4)
        cast_elf.engaged = True
        self.assertEqual(cast_elf.stop_spell.cooldown, 8.5)
        self.assertGreaterEqual(cast_elf.stop_decision_timer, MachineElf.STOP_INITIAL_DELAY_RANGE[0])
        self.assertIsNone(cast_elf.try_cast_stop(0.05, 0.0, 0.0, (), player_alive=True, player_is_stopped=False))

        # Casts Archmage's Stop up to 5 times and then depletes permanently
        class _AlwaysCastRng:
            def random(self) -> float:
                return 0.0

            def uniform(self, a: float, b: float) -> float:
                return a

        for expected_rem in (4, 3, 2, 1, 0):
            cast_elf.stop_slot.cooldown_timer = 0.0
            cast_elf.stop_decision_timer = 0.0
            res_cast = cast_elf.try_cast_stop(
                0.05, 0.0, 0.0, (), player_alive=True, player_is_stopped=False, rng=_AlwaysCastRng()
            )
            self.assertIsNotNone(res_cast)
            self.assertEqual(res_cast[1], "player")
            self.assertEqual(cast_elf.stop_slot.uses_remaining, expected_rem)
            self.assertGreaterEqual(cast_elf.stop_decision_timer, MachineElf.STOP_POST_CAST_RESTRAINT_RANGE[0])
        cast_elf.stop_slot.cooldown_timer = 0.0
        cast_elf.stop_decision_timer = 0.0
        self.assertTrue(cast_elf.stop_slot.is_depleted)
        self.assertIsNone(
            cast_elf.try_cast_stop(
                0.05, 0.0, 0.0, (), player_alive=True, player_is_stopped=False, rng=_AlwaysCastRng()
            )
        )

        # Over a 45-second engagement across multiple seeds, Stop is cast considerably more rarely than cooldown (5x)
        total_casts = 0
        for s in range(10):
            rare_elf = MachineElf(f"elf_rare_{s}", 0.0, 6.0, seed=s)
            rare_elf.engaged = True
            for _ in range(900):  # 45s at 0.05s steps
                if rare_elf.try_cast_stop(0.05, 0.0, 0.0, (), player_alive=True, player_is_stopped=False) is not None:
                    total_casts += 1
        self.assertLess(total_casts / 10.0, 2.5)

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

        # Closer mercenary is stopped first once the Machine Elf decides to cast; then player is stopped!
        hostile_elf.engaged = True
        hostile_elf._rng = _AlwaysCastRng()
        hostile_elf.stop_decision_timer = 0.0
        ev1 = cc.update(0.05, 0.0, 0.0, 0.0, monsters, self.world, player_effects=pe)
        self.assertTrue(rogue.is_stopped)
        self.assertAlmostEqual(rogue.stop_timer, 5.0, delta=0.15)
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
        hostile_elf.stop_decision_timer = 0.0
        hostile_elf.cast_gcd = 0.0  # bypass the shared monster GCD as well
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
        # External ally counter works; re-apply to verify natural 5s expiry too
        self.assertEqual(len(pe.counter_time_stop("ally_cleric")), 1)
        self.assertFalse(pe.is_stopped)
        pe.apply_spell(stop_sp, caster_name="Machine Elf")
        self.assertTrue(pe.is_stopped)
        for _ in range(22):
            pe.tick(0.25)
        self.assertFalse(pe.is_stopped)

        # Rogue stop also expires cleanly after 5 seconds (and external counter also works)
        for _ in range(105):
            rogue.tick_restorative_effects(0.05)
        self.assertFalse(rogue.is_stopped)
        rogue.apply_stop(5.0)
        self.assertTrue(rogue.clear_stop(caster_id="ally_cleric"))
        self.assertFalse(rogue.is_stopped)

        # Player wielding an Archmage's Stop staff stops a hostile enemy for 5s while ignoring allies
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
        cc.spell_cd_timer = 0.0
        target_enemy = Skeleton("sk_freeze_target", 0.0, 5.0, seed=11)
        target_enemy.temperament = "aggressive"
        ally_near = BarbarianMercenary("merc_barb_ally", 0.2, 2.5, 0.0)
        cast_evs = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [ally_near, target_enemy], target=target_enemy, player_effects=pe)
        self.assertTrue(target_enemy.is_stopped)
        self.assertAlmostEqual(target_enemy.stop_timer, 5.0, places=2)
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
        ally_near.set_char_level(30)  # Renowned Archmage staves demand high level + Magic
        ally_near.progress.allocated_stats["magic"] = 20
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
        cc.spell_cd_timer = 0.0

        # Fizzles without consuming a charge when room_history is empty
        fizzle_evs = cc.try_cast_staff_spell(
            0.0, 0.0, 0.0, 0.0, tomb.rooms[0].monsters, target="player", player_effects=pe, tomb_dungeon=tomb, current_room_id=0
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
        # Also inject a temporary hostile clone/summon that was NOT part of initial spawns â€” must disappear on reset!
        rogue_clone = Skeleton("temp_clone_999", 2.0, 2.0, seed=55)
        cur_room.monsters.extend([merc_companion, friendly_summon, rogue_clone])

        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        cc.last_unwind_result = None
        unwind_evs = cc.try_cast_staff_spell(
            0.0,
            0.0,
            0.0,
            0.0,
            cur_room.monsters,
            target="player",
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
        wdata = get_wiki_data()
        w_monsters = {m["id"]: m for m in wdata["monsters"]}
        w_spells = {s["id"]: s for s in wdata["spells"]}
        self.assertIn("machine_elf", w_monsters)
        self.assertGreater(w_monsters["machine_elf"]["part_count"], 15)
        self.assertIn("archmage_stop", w_spells)
        self.assertIn("wizard_unwind", w_spells)
        self.assertIsNotNone(w_spells["archmage_stop"]["model"])

        # (#153) Summon spells showcase the summoned monster 3D model itself (no placeholder aura FX),
        # and Wizard's Unwind showcases the upward-tapering blue spiral coil ('unwind_coil', no placeholder 'aura').
        for sp_id, mon_id in (
            ("archmage_summon_stone_golem", "petrified_golem"),
            ("archmage_summon_fiend", "brimstone_imp"),
            ("wizard_summon_undead_cleric", "undead_cleric"),
        ):
            s_entry = w_spells[sp_id]
            m_entry = w_monsters[mon_id]
            self.assertEqual(s_entry["part_count"], m_entry["part_count"])
            self.assertIn(m_entry["name"], s_entry.get("showcase_badge") or "")
            self.assertFalse(any(ch.get("fx") for ch in s_entry["model"].get("ch", ())))

        uw_children = w_spells["wizard_unwind"]["model"].get("ch", ())
        self.assertTrue(any(ch.get("fx") == "unwind_coil" for ch in uw_children))
        self.assertFalse(any(ch.get("fx") == "aura" for ch in uw_children))
        coil_grp = next(ch for ch in uw_children if ch.get("fx") == "unwind_coil")
        self.assertGreaterEqual(len(coil_grp.get("ch", ())), 40)

    def test_wizard_portal_spell_cast_event_pools_and_wiki(self) -> None:
        import json
        import os
        from assets.combat.controller import CombatController
        from assets.items.rolls import NON_WEAPON_CHARGE_SPELL_POOL
        from assets.magic import SPELL_CATALOG, SpellRank, WizardPortal
        from assets.weapons.base import weapon_from_inventory_item
        from core.inventory import InventoryItem
        from core.player_effects import PlayerEffectManager
        from world.temple_data import TEMPLE_PORTAL_SPAWN, TempleWorldData

        portal = SPELL_CATALOG["wizard_portal"]
        self.assertIsInstance(portal, WizardPortal)
        self.assertEqual(portal.name, "Wizard's Portal")
        self.assertEqual(portal.rank, SpellRank.WIZARD)
        self.assertEqual(portal.effect_type, "portal")
        self.assertEqual(portal.target_type, "self")
        self.assertFalse(portal.is_restorative)
        self.assertEqual(portal.aura_style, "portal_swirl")
        self.assertEqual(portal.wiki_showcase_mode, "target")
        self.assertNotIn("wizard_portal", {e.spell_id for e in NON_WEAPON_CHARGE_SPELL_POOL})
        from assets.items import MAGIC_ITEM_CATALOG

        iv_pool = {e.spell_id for e in MAGIC_ITEM_CATALOG["ivory_stave_of_dying_stars"]._spec.spell_pool}
        self.assertIn("wizard_portal", iv_pool)

        # The landing spot is walkable: inside the hall, clear of every pew/altar/statue box, and far from Aldric.
        temple = TempleWorldData()
        px, pz, _ = TEMPLE_PORTAL_SPAWN
        self.assertEqual(temple.resolve_collisions(px, pz), (px, pz))
        ax, az = temple.altar_pos
        self.assertGreater(((px - ax) ** 2 + (pz - az) ** 2) ** 0.5, 8.0)

        # Casting from an equipped staff spends one charge and emits a single `portal` event (no projectile).
        item = InventoryItem(
            item_id="test_portal_staff", name="Waystone Stave", category="weapon", subtype="staff",
            rarity="sacred", icon_key="staff", spell_id="wizard_portal", max_charges=2, charges=2,
        )
        cc = CombatController()
        cc.equip(weapon_from_inventory_item(item))
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        evs = cc.try_cast_staff_spell(1.0, 0.0, 2.0, 0.0, [], target="player", player_effects=PlayerEffectManager())
        self.assertEqual(item.charges, 1)
        self.assertEqual([e.kind for e in evs], ["portal"])
        self.assertEqual(len(cc.projectiles), 0)

        w_spells = {s["id"]: s for s in get_wiki_data()["spells"]}
        kids = w_spells["wizard_portal"]["model"].get("ch", ())
        swirl = next(ch for ch in kids if ch.get("fx") == "portal_swirl")
        self.assertFalse(any(ch.get("fx") == "aura" for ch in kids))
        self.assertGreaterEqual(len(swirl.get("ch", ())), 100)

    def test_summon_staff_charge_log_tomb_room_sync_and_materialize_scale(self) -> None:
        """Verify summoning staff charge text (#134), tomb room/zone ally syncing (#150), and reverse-Tesseract summon materialization (#157)."""
        from assets.combat import CombatController
        from assets.magic import AdeptSummonBear, ApprenticeSummonSkeleton
        from assets.monsters.base import SUMMON_DISSIPATE_DURATION, SUMMON_MATERIALIZE_DURATION, sync_player_allies_to_zone
        from assets.monsters.mercenary import BarbarianMercenary
        from assets.weapons import weapon_from_inventory_item
        from core.inventory import InventoryItem
        from world.tomb_dungeon import TombDungeon, TombRoomWorldData

        # 1. Summoning staff expends a charge and emits CombatEvent(kind='summon') with charge tally
        staff_item = InventoryItem(
            item_id="golem_summon_staff",
            name="Archmage's Golem Staff",
            category="weapon",
            subtype="staff",
            spell_id="archmage_summon_stone_golem",
            charges=4,
            max_charges=4,
            stats={"Damage": "3-5"},
        )
        cc = CombatController()
        cc.equip(weapon_from_inventory_item(staff_item))
        overworld_monsters = []
        evs = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, overworld_monsters, target="player", rng=random.Random(7))
        self.assertEqual(staff_item.charges, 3)
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0].kind, "summon")
        self.assertIn("[3/4 charges]", evs[0].message)
        self.assertEqual(len(overworld_monsters), 1)
        golem = overworld_monsters[0]
        self.assertEqual(golem.species_id, "petrified_golem")
        self.assertTrue(golem.is_summoned)
        self.assertTrue(golem.is_player_ally)

        # 2. Reverse-Tesseract summon materialization scale starts at 0.05 and grows smoothly to 1.0
        self.assertAlmostEqual(golem.summon_materialize_timer, SUMMON_MATERIALIZE_DURATION, places=4)
        self.assertAlmostEqual(golem.summon_materialize_scale, 0.05, places=3)
        for _ in range(5):
            cc.update(0.05, 0.0, 0.0, 0.0, overworld_monsters, self.world)
        mid_scale = golem.summon_materialize_scale
        self.assertGreater(mid_scale, 0.45)
        self.assertLess(mid_scale, 0.65)
        for _ in range(6):
            cc.update(0.05, 0.0, 0.0, 0.0, overworld_monsters, self.world)
        self.assertAlmostEqual(golem.summon_materialize_scale, 1.0, places=4)

        # 3. Petrified Golem, Bear, Skeleton summons and Mercenaries all zone into tomb rooms and move room-to-room
        bear, _ = AdeptSummonBear().spawn_summon(1.0, 1.0, 0.0, rng=random.Random(11))
        skel, _ = ApprenticeSummonSkeleton().spawn_summon(-1.0, 1.0, 0.0, rng=random.Random(12))
        merc = BarbarianMercenary("merc_tomb_sync", 0.5, -0.5)
        overworld_monsters.extend([bear, skel, merc])

        tomb = TombDungeon.generate(num_rooms=6, seed=99, theme="the_ossuary")
        r0 = tomb.get_room(0)
        r1 = tomb.get_room(1)
        all_sources = [overworld_monsters, *[rm.monsters for rm in tomb.rooms]]

        # Enter tomb room 0 from overworld: all 4 companions move out of overworld into room 0
        moved_in = sync_player_allies_to_zone(
            player_x=0.0,
            player_z=-4.0,
            player_facing_deg=0.0,
            dest_world=TombRoomWorldData(r0),
            dest_monsters=r0.monsters,
            source_monster_lists=all_sources,
            explicit_allies=(merc,),
        )
        self.assertEqual({m.id for m in moved_in}, {golem.id, bear.id, skel.id, merc.id})
        self.assertEqual(overworld_monsters, [])
        self.assertTrue({golem.id, bear.id, skel.id, merc.id}.issubset({m.id for m in r0.monsters}))

        # Move from room 0 to room 1: all 4 companions leave room 0 and arrive in room 1 (without blocking room clear!)
        moved_r1 = sync_player_allies_to_zone(
            player_x=0.0,
            player_z=-4.0,
            player_facing_deg=90.0,
            dest_world=TombRoomWorldData(r1),
            dest_monsters=r1.monsters,
            source_monster_lists=all_sources,
            explicit_allies=(merc,),
        )
        self.assertEqual({m.id for m in moved_r1}, {golem.id, bear.id, skel.id, merc.id})
        self.assertTrue({golem.id, bear.id, skel.id, merc.id}.isdisjoint({m.id for m in r0.monsters}))
        self.assertTrue({golem.id, bear.id, skel.id, merc.id}.issubset({m.id for m in r1.monsters}))

        # Exit tomb back to overworld: all 4 companions return to overworld cleanly
        sync_player_allies_to_zone(
            player_x=12.0,
            player_z=18.0,
            player_facing_deg=180.0,
            dest_world=self.world,
            dest_monsters=overworld_monsters,
            source_monster_lists=all_sources,
            explicit_allies=(merc,),
        )
        self.assertTrue({golem.id, bear.id, skel.id, merc.id}.isdisjoint({m.id for m in r1.monsters}))
        self.assertEqual({m.id for m in overworld_monsters}, {golem.id, bear.id, skel.id, merc.id})

        # 4. Aging-out summon dissipates via Tesseract-style shrink (1.0 -> 0.05) instead of vanishing abruptly,
        #    and a summon slain in combat (hp == 0) uses the same shrink-out before it is removed
        skel.summon_materialize_timer = 0.0
        skel.summon_lifetime = 0.03
        fade_evs = cc.update(0.05, 12.0, 0.0, 18.0, overworld_monsters, self.world)
        self.assertTrue(any("faded back to the ether" in e.message for e in fade_evs))
        self.assertTrue(skel.is_dissipating)
        self.assertTrue(skel.alive)
        self.assertFalse(skel.removed)
        self.assertAlmostEqual(skel.summon_dissipate_timer, SUMMON_DISSIPATE_DURATION, places=4)
        self.assertAlmostEqual(skel.summon_transition_scale, 1.0, places=3)
        for _ in range(5):
            cc.update(0.05, 12.0, 0.0, 18.0, overworld_monsters, self.world)
        self.assertTrue(skel.alive)
        self.assertFalse(skel.removed)
        self.assertGreater(skel.summon_transition_scale, 0.40)
        self.assertLess(skel.summon_transition_scale, 0.60)
        for _ in range(5):
            cc.update(0.05, 12.0, 0.0, 18.0, overworld_monsters, self.world)
        self.assertFalse(skel.alive)
        self.assertTrue(skel.removed)

        bear.summon_materialize_timer = 0.0
        bear.hp = 0
        cc.update(0.05, 12.0, 0.0, 18.0, overworld_monsters, self.world)
        self.assertTrue(bear.is_dissipating)
        self.assertFalse(bear.removed)
        for _ in range(30):
            cc.update(0.05, 12.0, 0.0, 18.0, overworld_monsters, self.world)
        self.assertTrue(bear.removed)

    def test_estoc_is_thrusting_with_roughly_one_strike_per_second(self) -> None:
        from assets.items import make_inventory_item
        from assets.weapons import weapon_from_inventory_item

        estoc = weapon_from_inventory_item(make_inventory_item("estoc"))
        self.assertTrue(estoc.is_thrusting)
        self.assertTrue(0.85 <= estoc.cooldown <= 1.1)
        self.assertLess(estoc.arc_half_deg, weapon_from_inventory_item(make_inventory_item("falchion")).arc_half_deg)
        self.assertFalse(weapon_from_inventory_item(make_inventory_item("falchion")).is_thrusting)
        self.assertFalse(weapon_from_inventory_item(make_inventory_item("short_sword")).is_thrusting)

    def test_thrust_pose_lunges_with_front_leg_and_recovers(self) -> None:
        from core.thrust_pose import compute_thrust_pose, thrust_hand_offset

        start, mid, end = compute_thrust_pose(0.0), compute_thrust_pose(0.55), compute_thrust_pose(1.0)
        self.assertAlmostEqual(start.body_fwd, 0.0, places=6)
        self.assertAlmostEqual(end.body_fwd, 0.0, places=6)
        self.assertGreater(mid.body_fwd, 0.25)                 # stepped forward
        self.assertLess(mid.leg_front_x, -30.0)                # front foot forward
        self.assertGreater(mid.leg_back_x, 20.0)               # rear leg extended behind
        self.assertLess(mid.arm_sword_x, -80.0)                # sword arm straight out
        self.assertGreater(thrust_hand_offset(mid)[2], thrust_hand_offset(start)[2] + 0.3)

    def test_slingshot_fires_pellets_for_less_damage_than_crossbow(self) -> None:
        import random as _rnd

        from assets.combat import CombatController
        from assets.items import ITEM_CATALOG, make_inventory_item
        from assets.monsters import Orc
        from assets.weapons import weapon_from_inventory_item
        from core.inventory import Inventory
        from ui.merchant_shop_ui import get_magic_weapon_merchant_stock, get_weapon_merchant_stock

        sling = weapon_from_inventory_item(make_inventory_item("slingshot"))
        xbow = weapon_from_inventory_item(make_inventory_item("crossbow"))
        self.assertEqual(sling.ammo_type, "pellets")
        self.assertLess(sling.max_damage, xbow.max_damage)
        self.assertEqual(ITEM_CATALOG["pellets"].ammo_type, "pellets")

        inv = Inventory()
        idx = inv.add_item(make_inventory_item("slingshot"))
        inv.equip_slot(idx)
        cc = CombatController(weapon=weapon_from_inventory_item(inv.get_equipped("weapon")), inventory=inv)
        target = Orc("sling_orc", 0.0, 8.0, y=0.0, temperament="passive", seed=3)
        cc.try_attack(0.0, 0.0, 0.0, 0.0, [target], rng=_rnd.Random(1), inventory=inv)
        self.assertEqual(len(cc.projectiles), 0)  # no pellets: cannot fire
        inv.add_item(make_inventory_item("pellets", quantity=3))
        cc.try_attack(0.0, 0.0, 0.0, 0.0, [target], rng=_rnd.Random(1), inventory=inv)
        self.assertEqual(len(cc.projectiles), 1)
        self.assertEqual(cc.projectiles[0].spell_id, "ranged_pellets")
        self.assertEqual(inv.count_ammo("pellets"), 2)

        weapons_ids = {it.item_id for it in get_weapon_merchant_stock()}
        self.assertTrue({"slingshot", "pellets"} <= weapons_ids)
        self.assertFalse({"slingshot", "pellets"} & {it.item_id for it in get_magic_weapon_merchant_stock()})

    def test_player_and_mercenary_crossbow_ammo_consumption_and_no_melee_fallback(self):
        """Verify player & mercenary Crossbow firing consumes Bolts from the wielder's own inventory and does nothing when out of ammo."""
        import random as _rnd

        from assets.combat import CombatController
        from assets.items import make_inventory_item
        from assets.monsters import BarbarianMercenary, Orc, RogueMercenary
        from assets.weapons import weapon_from_inventory_item
        from core.inventory import Inventory, InventoryItem, split_stack_to_slot
        from ui.mercenary_ui import transfer_item_between_inventories

        # 1. Player equipped with Crossbow + 0 Bolts (and mismatched Arrows in bag): cannot fire and does NOT fall back to melee!
        p_inv = Inventory()
        s_xbow = p_inv.add_item(make_inventory_item("crossbow"))
        p_inv.equip_slot(s_xbow)
        p_inv.add_item(
            InventoryItem(
                item_id="test_arrows",
                name="Arrows",
                category="ammo",
                subtype="arrows",
                ammo_type="arrows",
                quantity=25,
                stackable=True,
            )
        )

        cc = CombatController(weapon=weapon_from_inventory_item(p_inv.get_equipped("weapon")), inventory=p_inv)
        target = Orc("test_orc_1", 0.0, 1.2, y=0.0, temperament="passive", seed=7)  # point-blank melee distance!
        start_hp = target.hp

        evs_empty = cc.try_attack(0.0, 0.0, 0.0, 0.0, [target], rng=_rnd.Random(42), inventory=p_inv)
        self.assertEqual(len(cc.projectiles), 0)
        self.assertEqual(cc.swing_timer, 0.0)
        self.assertEqual(cc.cooldown_timer, 0.0)
        self.assertEqual(target.hp, start_hp)
        self.assertTrue(any(ev.kind == "alert" and "Out of Bolts" in ev.message for ev in evs_empty))
        self.assertEqual(p_inv.count_ammo("arrows"), 25)

        # 2. Give player 2 Bolts -> fires twice, decrements 2 -> 1 -> 0 (removing slot), hits target at range, then stops on shot 3!
        p_inv.add_item(make_inventory_item("bolts", quantity=2))
        ranged_orc = Orc("test_orc_ranged", 0.0, 8.0, y=0.0, temperament="passive", seed=8)
        ranged_orc.hp = 30
        evs_shot1 = cc.try_attack(0.0, 0.0, 0.0, 0.0, [ranged_orc], rng=_rnd.Random(10), inventory=p_inv)
        self.assertEqual(p_inv.count_ammo("bolts"), 1)
        self.assertEqual(len(cc.projectiles), 1)
        self.assertTrue(any(ev.kind == "ranged_shot" for ev in evs_shot1))

        # Advance projectile flight until it strikes ranged_orc
        hit_evs = []
        for _ in range(25):
            hit_evs.extend(cc.update(0.04, 0.0, 0.0, 0.0, [ranged_orc], self.world))
        self.assertLess(ranged_orc.hp, 30)
        self.assertTrue(any(ev.kind == "hit" and ev.damage_type == "physical" for ev in hit_evs))

        # Fire 2nd (last) bolt -> bolts reach 0 and stack slot is cleared
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        cc.try_attack(0.0, 0.0, 0.0, 0.0, [ranged_orc], rng=_rnd.Random(11), inventory=p_inv)
        self.assertEqual(p_inv.count_ammo("bolts"), 0)
        self.assertFalse(p_inv.has_item("bolts"))

        # 3rd attempt with 0 bolts -> nothing happens, no projectile, no melee fallback
        cc.projectiles.clear()
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        hp_after_two = ranged_orc.hp
        ranged_orc.x, ranged_orc.z = 0.0, 1.1
        evs_shot3 = cc.try_attack(0.0, 0.0, 0.0, 0.0, [ranged_orc], rng=_rnd.Random(12), inventory=p_inv)
        self.assertEqual(len(cc.projectiles), 0)
        self.assertEqual(ranged_orc.hp, hp_after_two)
        self.assertTrue(any("Out of Bolts" in ev.message for ev in evs_shot3))

        # 3. Mercenary equipped with Crossbow: player having Bolts is NOT enough â€” Bolts must be in the merc's own inventory!
        p_inv.add_item(make_inventory_item("bolts", quantity=50))
        for merc in (
            BarbarianMercenary("merc_b_xbow", 0.0, 0.5, y=0.0, seed=3),
            RogueMercenary("merc_r_xbow", 0.0, 0.5, y=0.0, seed=4),
        ):
            p_bolts_before = p_inv.count_ammo("bolts")
            merc.progress.allocated_stats["dexterity"] = 4  # Crossbow requires 12 DEX
            m_xbow_slot = merc.inventory.add_item(make_inventory_item("crossbow"))
            ok_meq, _ = merc.inventory.equip_slot(m_xbow_slot)
            self.assertTrue(ok_meq)
            # No carried melee weapon -> nothing to swap to when ammo runs out (swap covered by its own test)
            for s_i, s_it in enumerate(merc.inventory.active_bag.slots):
                if s_it is not None and not s_it.equipped and s_it.category == "weapon":
                    merc.inventory.remove_slot(s_i)
            merc.sync_gear_stats()
            self.assertTrue(merc.has_ranged_weapon_equipped)
            self.assertFalse(merc.has_ammo_for_equipped_weapon)
            self.assertAlmostEqual(merc.attack_range, 13.5, places=2)

            enemy = Orc(f"enemy_for_{merc.id}", 0.0, 2.0, y=0.0, temperament="aggressive", seed=9)
            enemy.hp = 40
            enemy.attack_cooldown_timer = 99.0  # isolate merc outgoing attacks
            mc = CombatController(inventory=p_inv)
            all_evs = []
            for _ in range(15):
                enemy.attack_cooldown_timer = 99.0
                all_evs.extend(mc.update(0.05, 0.0, 0.0, 0.0, [merc, enemy], self.world))
            # Mercenary had 0 bolts in merc.inventory -> 0 shots, 0 melee fallback, 0 whirlwind cleave, player's bolts untouched!
            self.assertEqual(enemy.hp, 40)
            self.assertEqual(len(mc.projectiles), 0)
            self.assertEqual(p_inv.count_ammo("bolts"), p_bolts_before)
            self.assertTrue(any("out of Bolts" in ev.message for ev in all_evs))

            # Now split 2 Bolts from player's inventory into merc.inventory!
            p_bolt_slot = next(
                i for i in range(p_inv.capacity) if (it := p_inv.get_slot(i)) is not None and it.item_id == "bolts"
            )
            empty_merc_slot = next(i for i in range(merc.inventory.capacity) if merc.inventory.get_slot(i) is None)
            ok_sp, _ = split_stack_to_slot(p_inv, p_bolt_slot, merc.inventory, empty_merc_slot, 2)
            self.assertTrue(ok_sp)
            self.assertTrue(merc.has_ammo_for_equipped_weapon)
            self.assertEqual(merc.inventory.count_ammo("bolts"), 2)

            # Position enemy at ranged distance (7.5u) -> merc fires bolts, expending all 2 from merc.inventory, then stops!
            enemy.x, enemy.z = 0.0, 7.5
            merc.x, merc.z = 0.0, 0.5
            merc.attack_cooldown_timer = 0.0
            shot_evs = []
            for _ in range(45):
                enemy.attack_cooldown_timer = 99.0
                shot_evs.extend(mc.update(0.05, 0.0, 0.0, 0.0, [merc, enemy], self.world))
            self.assertEqual(merc.inventory.count_ammo("bolts"), 0)
            self.assertLess(enemy.hp, 40)
            self.assertTrue(any(ev.kind == "ranged_shot" and merc.name in ev.message for ev in shot_evs))

            # Once merc.inventory bolts hit 0, even at close range merc deals zero further damage
            hp_post_bolts = enemy.hp
            enemy.x, enemy.z = merc.x, merc.z + 1.2
            mc.projectiles.clear()
            for _ in range(15):
                enemy.attack_cooldown_timer = 99.0
                mc.update(0.05, 0.0, 0.0, 0.0, [merc, enemy], self.world)
            self.assertEqual(enemy.hp, hp_post_bolts)

        # Also verify whole-stack right-click transfer of Bolts into a merc's inventory works cleanly
        merc_transfer = RogueMercenary("merc_transfer", 0.0, 0.0, seed=5)
        p_bolt_slot = next(
            i for i in range(p_inv.capacity) if (it := p_inv.get_slot(i)) is not None and it.item_id == "bolts"
        )
        rem_before = p_inv.count_ammo("bolts")
        ok_tr, _ = transfer_item_between_inventories(p_inv, merc_transfer.inventory, p_bolt_slot)
        self.assertTrue(ok_tr)
        self.assertEqual(merc_transfer.inventory.count_ammo("bolts"), rem_before)
        self.assertEqual(p_inv.count_ammo("bolts"), 0)


    def test_mercenary_ranged_standoff_and_melee_swap_when_out_of_ammo_or_charges(self) -> None:
        """Ranged/staff mercenaries keep their distance; spent ranged gear is sheathed for a carried melee weapon."""
        import math

        from assets.combat import CombatController
        from assets.items import make_inventory_item
        from assets.monsters import BarbarianMercenary, Orc, RogueMercenary

        def strip_weapons(m) -> None:
            for i, it in enumerate(m.inventory.active_bag.slots):
                if it is not None and not it.equipped and it.category == "weapon":
                    m.inventory.remove_slot(i)

        # 1. Crossbow + bolts: stays back (does not close to melee), shoots; when bolts run out swaps to sword.
        merc = BarbarianMercenary("merc_standoff", 0.0, 0.0, y=0.0, seed=3)
        merc.progress.allocated_stats["dexterity"] = 4  # Crossbow requires 12 DEX
        merc.inventory.equip_slot(merc.inventory.add_item(make_inventory_item("crossbow")))
        strip_weapons(merc)
        merc.inventory.add_item(make_inventory_item("bolts", quantity=1))
        sword_slot = merc.inventory.add_item(make_inventory_item("short_sword"))
        merc.sync_gear_stats()
        enemy = Orc("standoff_orc", 0.0, 9.0, y=0.0, temperament="aggressive", seed=9)
        enemy.hp = 60
        cc = CombatController()
        evs = []
        for _ in range(60):
            enemy.attack_cooldown_timer = 99.0
            evs.extend(cc.update(0.05, 0.0, 0.0, 0.0, [merc, enemy], self.world))
            if merc.inventory.count_ammo("bolts") == 0 and not merc.has_ranged_weapon_equipped:
                break
        self.assertGreater(math.hypot(enemy.x - merc.x, enemy.z - merc.z), 4.0)  # held position at range
        self.assertTrue(any(ev.kind == "ranged_shot" for ev in evs))
        self.assertFalse(merc.has_ranged_weapon_equipped)
        self.assertTrue(merc.inventory.get_slot(sword_slot).equipped)
        self.assertTrue(any("draws" in ev.message for ev in evs))
        # Melee behavior from now on: closes in and strikes
        hp_before = enemy.hp
        for _ in range(120):
            enemy.attack_cooldown_timer = 99.0
            cc.update(0.05, 0.0, 0.0, 0.0, [merc, enemy], self.world)
        self.assertLess(enemy.hp, hp_before)

        # Restock: bolts returned to the mercenary -> re-draws the crossbow automatically
        merc.inventory.add_item(make_inventory_item("bolts", quantity=3))
        resume_evs = cc.update(0.05, 0.0, 0.0, 0.0, [merc, enemy], self.world)
        self.assertTrue(merc.has_ranged_weapon_equipped)
        self.assertTrue(any("resupplied" in ev.message for ev in resume_evs))
        # 2. Magic staff with Apprentice's Magic Bolt charges: casts from range, then swaps to melee when spent.
        rogue = RogueMercenary("rogue_staff", 0.0, 0.0, y=0.0, seed=4)
        rogue.progress.allocated_stats["magic"] = 8  # Magic staves require Magic
        staff = make_inventory_item("cantors_apprentice_stave")
        staff.spell_id = "apprentice_magic_bolt"
        staff.max_charges = 2
        staff.charges = 2
        rogue.inventory.equip_slot(rogue.inventory.add_item(staff))
        strip_weapons(rogue)
        dagger_slot = rogue.inventory.add_item(make_inventory_item("short_sword"))
        rogue.sync_gear_stats()
        self.assertIsNotNone(rogue.get_equipped_staff_caster())
        self.assertGreater(rogue.attack_range, 8.0)
        enemy2 = Orc("staff_orc", 0.0, 9.0, y=0.0, temperament="aggressive", seed=10)
        enemy2.hp = 80
        cc2 = CombatController()
        evs2 = []
        for _ in range(120):
            enemy2.attack_cooldown_timer = 99.0
            evs2.extend(cc2.update(0.05, 0.0, 0.0, 0.0, [rogue, enemy2], self.world))
            if rogue.inventory.get_slot(dagger_slot).equipped:
                break
        self.assertEqual(sum(1 for ev in evs2 if ev.kind == "cast" and rogue.name in ev.message), 2)
        self.assertEqual(staff.charges, 0)
        self.assertTrue(rogue.inventory.get_slot(dagger_slot).equipped)
        self.assertFalse(staff.equipped)

        # Recharge: staff regains charges -> mercenary re-draws it
        staff.charges = 2
        cc2.update(0.05, 0.0, 0.0, 0.0, [rogue, enemy2], self.world)
        self.assertTrue(staff.equipped)
        self.assertFalse(rogue.inventory.get_slot(dagger_slot).equipped)
        # 3. Spent ranged gear and no melee weapon carried: stays equipped (no swap target).
        lone = BarbarianMercenary("lone_archer", 0.0, 0.0, y=0.0, seed=5)
        lone.progress.allocated_stats["dexterity"] = 4  # Crossbow requires 12 DEX
        lone.inventory.equip_slot(lone.inventory.add_item(make_inventory_item("crossbow")))
        strip_weapons(lone)
        self.assertIsNone(lone.swap_to_melee_weapon())
        self.assertTrue(lone.has_ranged_weapon_equipped)

    def test_entropic_decay_and_wards_respect_sides(self) -> None:
        from assets.magic import SPELL_CATALOG
        from core.spell_targeting import is_valid_beneficial_target

        decay = SPELL_CATALOG["archmage_entropic_decay"]
        boss = spawn_monster("ogre", "decay_boss", 0.0, 0.0, seed=1)
        boss.hp = 200
        combat = CombatController(max_hp=25)
        orb = decay.cast("player", "Staff", (0.0, 1.0, -1.0), (0.0, 1.0, 0.0))[0]
        orb.from_player = True
        orb.x, orb.z = boss.x, boss.z
        orb.y = boss.y + 1.0

        class _Flat:
            def sample_ground(self, x, z):
                return 0.0, False

            def resolve_collisions(self, x, z, player_radius=0.45):
                return x, z

        boss.stop_timer = 5.0
        combat.projectiles.append(orb)
        combat.update(0.01, 30.0, 0.0, 30.0, [boss], _Flat())
        self.assertEqual(boss.hp, 200 - decay.FOE_DAMAGE_CAP)

        ward = SPELL_CATALOG["apprentice_ward_fire"]
        self.assertFalse(is_valid_beneficial_target(ward, boss)[0])
        self.assertFalse(ward.can_cast_on("monster", "player"))
        self.assertTrue(is_valid_beneficial_target(SPELL_CATALOG["apprentice_dispel"], boss)[0])


if __name__ == "__main__":
    unittest.main()


class TestPlayerChainLightning(MesaWorldTestCase):
    def test_learned_cast_channels_a_tether_instead_of_a_bolt(self) -> None:
        from assets.monsters.ogre import Ogre
        from core.spellbook import Spellbook

        book = Spellbook()
        book.learn("archmage_chain_lightning")
        combat = CombatController()
        combat.player_stats = dataclasses.replace(combat.player_stats, magic=999)
        foe = Ogre("ogre_tether", 0.0, 6.0, 0.0)
        foe.hp = start_hp = 500

        combat.cast_learned_spell(book.entries["archmage_chain_lightning"], 0.0, 0.0, 0.0, 0.0, [foe], target=foe)

        self.assertEqual(combat.projectiles, [])
        self.assertEqual([(b.from_player, b.target_id) for b in combat.beams], [(True, foe.id)])
        self.assertTrue(combat.is_channeling)

        events: list = []
        combat._tick_player_beam(combat.beams[0], 0.1, 0.0, 0.0, 0.0, [foe], events)
        self.assertLess(foe.hp, start_hp)
        self.assertIn("hit", [e.kind for e in events])

        combat._tick_player_beam(combat.beams[0], 10.0, 0.0, 0.0, 0.0, [foe], events)
        self.assertFalse(combat.is_channeling)

    def test_chain_lightning_jumps_to_nearby_enemies_up_to_three_total(self) -> None:
        from assets.monsters import LootChest
        from assets.monsters.ogre import Ogre
        from core.spellbook import Spellbook

        book = Spellbook()
        book.learn("archmage_chain_lightning")
        combat = CombatController()
        combat.player_stats = dataclasses.replace(combat.player_stats, magic=999)

        foe1 = Ogre("ogre_1", 0.0, 6.0, 0.0)
        foe2 = Ogre("ogre_2", 3.0, 6.0, 0.0)   # 3u from foe1 -> jump 1
        foe3 = Ogre("ogre_3", 6.0, 6.0, 0.0)   # 3u from foe2 -> jump 2 (3rd total)
        foe4 = Ogre("ogre_4", 9.0, 6.0, 0.0)   # 3u from foe3 -> capped at 3, must NOT be hit
        far = Ogre("ogre_far", 0.0, 20.0, 0.0) # out of chain range
        ally = Ogre("ally_1", 1.5, 6.0, 0.0)
        ally.is_player_ally = True
        chest = LootChest("chest_1", 1.0, 6.0, 0.0)
        for m in (foe1, foe2, foe3, foe4, far, ally):
            m.hp = 500
        monsters = [foe1, foe2, foe3, foe4, far, ally, chest]

        combat.cast_learned_spell(book.entries["archmage_chain_lightning"], 0.0, 0.0, 0.0, 0.0, monsters, target=foe1)
        bm = combat.beams[0]
        events: list = []
        combat._tick_player_beam(bm, 0.1, 0.0, 0.0, 0.0, monsters, events)

        self.assertEqual(bm.chain_target_ids, ["ogre_1", "ogre_2", "ogre_3"])
        self.assertEqual(len(bm.chain_points), 2)
        self.assertLess(foe1.hp, 500)
        self.assertLess(foe2.hp, 500)
        self.assertLess(foe3.hp, 500)
        self.assertEqual(foe4.hp, 500)
        self.assertEqual(far.hp, 500)
        self.assertEqual(ally.hp, 500)
        self.assertTrue(chest.alive)

    def test_monster_chain_lightning_jumps_to_nearby_party_allies_up_to_three_total(self) -> None:
        from assets.monsters.ogre import Ogre
        from assets.monsters.overseer import Overseer

        combat = CombatController()
        combat.hp = combat.max_hp = 200
        combat.hurt_grace_timer = 0.0
        caster = Overseer("ov_1", 0.0, 8.0, 0.0)
        ally1 = Ogre("ally_1", 2.0, 0.0, 0.0)
        ally2 = Ogre("ally_2", 4.0, 0.0, 0.0)
        ally3 = Ogre("ally_3", 6.0, 0.0, 0.0)  # 4th party member -> must NOT be hit
        for a in (ally1, ally2, ally3):
            a.is_player_ally = True
            a.hp = 200
        monsters = [caster, ally1, ally2, ally3]
        monster_by_id = {m.id: m for m in monsters}

        bm = caster.channel_spell.spawn_beam(caster.id, caster.name, (0.0, 1.38, 8.0), (0.0, 1.05, 0.0), seq=1)
        combat.beams.append(bm)
        alive_beams: list = []
        events: list = []
        combat._update_beams(None, 0.1, monsters, None, 0.0, 0.0, 0.0, None, alive_beams, events, monster_by_id)

        self.assertEqual(bm.chain_target_ids, ["player", "ally_1", "ally_2"])
        self.assertEqual(len(bm.chain_points), 2)
        self.assertLess(combat.hp, 200)
        self.assertLess(ally1.hp, 200)
        self.assertLess(ally2.hp, 200)
        self.assertEqual(ally3.hp, 200)


class TestLockSpells(MesaWorldTestCase):
    def _chest(self):
        from assets.monsters import DEFAULT_LOCKED_CHEST_TRAP, LootChest

        return LootChest(
            monster_id="lk_chest", x=0.0, z=2.0, y=0.0, is_locked=True, trap=DEFAULT_LOCKED_CHEST_TRAP
        )

    def test_lock_spells_registered(self) -> None:
        from assets.magic import AdeptFiddle, SPELL_CATALOG, SpellRank, WizardDisengage

        fid, dis = SPELL_CATALOG["adept_fiddle"], SPELL_CATALOG["wizard_disengage"]
        self.assertIsInstance(fid, AdeptFiddle)
        self.assertIsInstance(dis, WizardDisengage)
        self.assertEqual((fid.rank, fid.max_uses, fid.unlock_chance), (SpellRank.ADEPT, 3, 0.10))
        self.assertEqual((dis.rank, dis.max_uses, dis.unlock_chance), (SpellRank.WIZARD, 1, 1.0))
        self.assertFalse(fid.can_cast_on("player", "monster", is_manual_player=True))

    def test_disengage_unlocks_and_springs_trap_fiddle_fail_keeps_lock(self) -> None:
        from assets.magic import SPELL_CATALOG

        ctrl = CombatController()
        chest = self._chest()
        charges = []
        evs = ctrl.cast_lock_spell(
            SPELL_CATALOG["wizard_disengage"], px=0.0, py=0.0, pz=0.0, facing_deg=0.0,
            monsters=[chest], consume_charge=lambda: charges.append(1) or True, rng=random.Random(1),
        )
        self.assertEqual(charges, [1])
        self.assertFalse(chest.is_locked)
        self.assertEqual(chest.trap_sprung_count, 1)
        self.assertTrue(any(e.kind == "kill" for e in evs))

        class _Fail(random.Random):
            def random(self):
                return 0.99

        chest2 = self._chest()
        ctrl.cast_lock_spell(
            SPELL_CATALOG["adept_fiddle"], px=0.0, py=0.0, pz=0.0, facing_deg=0.0,
            monsters=[chest2], rng=_Fail(),
        )
        self.assertTrue(chest2.is_locked)
        self.assertEqual(chest2.trap_sprung_count, 1)

    def test_lock_spell_ignores_monsters_and_spends_no_charge(self) -> None:
        from assets.magic import SPELL_CATALOG

        ctrl = CombatController()
        mob = spawn_monster("skeleton", "lk_skel", 0.0, 2.0, temperament="passive", seed=1)
        charges = []
        evs = ctrl.cast_lock_spell(
            SPELL_CATALOG["wizard_disengage"], px=0.0, py=0.0, pz=0.0, facing_deg=0.0,
            monsters=[mob], consume_charge=lambda: charges.append(1) or True,
        )
        self.assertEqual(charges, [])
        self.assertTrue(any(e.kind == "alert" for e in evs))


class TestShieldBlocking(unittest.TestCase):
    """Right-click shield raise: Dexterity-scaled block chance and raised-only mitigation."""

    def test_block_chance_scales_with_dexterity_and_clamps(self) -> None:
        from core.blocking import block_chance

        self.assertAlmostEqual(block_chance(10), 0.25)
        self.assertGreater(block_chance(20), block_chance(10))
        self.assertLess(block_chance(5), block_chance(10))
        self.assertEqual(block_chance(1000), 0.85)
        self.assertEqual(block_chance(-1000), 0.10)

    def test_step_raise_is_gradual(self) -> None:
        from core.blocking import step_raise

        a = step_raise(0.0, True, 0.05)
        self.assertTrue(0.0 < a < 1.0)
        self.assertEqual(step_raise(a, True, 1.0), 1.0)
        self.assertEqual(step_raise(1.0, False, 1.0), 0.0)

    def test_player_block_requires_raised_shield(self) -> None:
        from core.stats import CharacterStats
        import core.blocking as blk

        orig = blk.roll_block
        import assets.combat.controller as ctl

        ctl_orig = ctl.roll_block
        ctl.roll_block = lambda *_a, **_k: True
        try:
            results = {}
            for raised in (False, True):
                c = CombatController()
                c.player_stats = CharacterStats(shield_block_reduction=1)
                c.shield_raised = raised
                hp0 = c.hp
                c._apply_player_damage(4, "Wolf", 0.0, 0.0, 0.0, [], [])
                results[raised] = hp0 - c.hp
            self.assertEqual(results[False], 4)
            self.assertEqual(results[True], 3)
        finally:
            ctl.roll_block = ctl_orig
            blk.roll_block = orig

    def test_monster_guard_raises_when_engaged(self) -> None:
        from assets.monsters.forestman import Forestman
        fm = Forestman("fm_guard", 0.0, 0.0, seed=3)
        self.assertEqual(fm.shield_raise, 0.0)
        fm.engaged = True
        for _ in range(20):
            fm.tick_shield_guard(0.05)
        self.assertTrue(fm.shield_is_raised)
        fm.engaged = False
        for _ in range(20):
            fm.tick_shield_guard(0.05)
        self.assertFalse(fm.shield_is_raised)


    def test_shield_bearers_raise_about_75_percent_and_crownwatch_guard_has_shield(self) -> None:
        from assets.monsters.crownwatch_guard import CrownwatchGuard
        from assets.monsters.forestman import Forestman

        g = CrownwatchGuard("cg_guard", 0.0, 0.0, seed=5)
        self.assertTrue(g.has_shield_equipped)
        for mon_cls in (Forestman, CrownwatchGuard):
            raised_fights = 0
            trials = 400
            for s in range(trials):
                m = mon_cls(f"t{s}", 0.0, 0.0, seed=s)
                m.engaged = True
                for _ in range(10):
                    m.tick_shield_guard(0.05)
                raised_fights += 1 if m.shield_is_raised else 0
            self.assertTrue(0.62 < raised_fights / trials < 0.88, raised_fights / trials)
        # Out of combat the decision timer resets and the shield stays lowered.
        g.engaged = False
        for _ in range(20):
            g.tick_shield_guard(0.05)
        self.assertFalse(g.shield_is_raised)

    def test_beneficial_spell_target_selection_classification(self) -> None:
        from assets.magic import SPELL_CATALOG
        from core.spell_targeting import spell_requires_target_selection

        for sp_id in (
            "apprentice_bless",
            "apprentice_heal",
            "apprentice_regen",
            "apprentice_haste",
            "adept_enrage",
            "adept_fervor",
            "apprentice_ward_fire",
            "adept_ward_water",
            "archmage_ward_shadow",
            "apprentice_water_walking",
        ):
            self.assertTrue(
                spell_requires_target_selection(SPELL_CATALOG[sp_id]),
                f"{sp_id} should require target selection",
            )
        for sp_id in (
            "apprentice_summon_skeleton",
            "wizard_unwind",
            "archmage_haste",
            "archmage_enrage",
            "apprentice_magic_bolt",
            "adept_slow",
            "archmage_stop",
        ):
            self.assertFalse(
                spell_requires_target_selection(SPELL_CATALOG[sp_id]),
                f"{sp_id} should not require single-target beneficial selection",
            )

    def test_beneficial_spell_validation_and_application_on_companions(self) -> None:
        import random
        from assets.magic import SPELL_CATALOG
        from assets.monsters.mercenary import BarbarianMercenary
        from assets.monsters.forestman import Forestman
        from core.spell_targeting import (
            apply_beneficial_spell_to_monster,
            is_valid_beneficial_target,
            pick_screen_target,
        )
        from ui.buff_bar_ui import build_mercenary_effect_manager

        merc = BarbarianMercenary("merc_test", 2.0, 0.0, y=0.0)
        hostile = Forestman("fm_hostile", 3.0, 0.0, seed=11)
        bless = SPELL_CATALOG["apprentice_bless"]
        heal = SPELL_CATALOG["apprentice_heal"]
        regen = SPELL_CATALOG["apprentice_regen"]
        haste = SPELL_CATALOG["apprentice_haste"]
        enrage = SPELL_CATALOG["adept_enrage"]
        fervor = SPELL_CATALOG["adept_fervor"]
        ward_fire = SPELL_CATALOG["apprentice_ward_fire"]
        ward_water = SPELL_CATALOG["apprentice_ward_water"]
        ward_shadow = SPELL_CATALOG["apprentice_ward_shadow"]
        water_walk = SPELL_CATALOG["apprentice_water_walking"]

        # Bless can target player or merc, but not a hostile monster or out-of-range merc
        self.assertTrue(is_valid_beneficial_target(bless, "player", player_pos=(0.0, 0.0, 0.0))[0])
        self.assertTrue(is_valid_beneficial_target(bless, merc, player_pos=(0.0, 0.0, 0.0))[0])
        self.assertFalse(is_valid_beneficial_target(bless, hostile, player_pos=(0.0, 0.0, 0.0))[0])
        self.assertFalse(is_valid_beneficial_target(bless, merc, player_pos=(50.0, 0.0, 0.0))[0])
        # Ward ('any') can target player, merc, or hostile
        self.assertFalse(is_valid_beneficial_target(ward_fire, hostile, player_pos=(0.0, 0.0, 0.0))[0])

        # Apply healing and buffs to merc
        merc.hp = max(1, merc.max_hp - 8)
        kind, detail = apply_beneficial_spell_to_monster(heal, merc, rng=random.Random(1))
        self.assertEqual(kind, "heal")
        self.assertIn("HP", detail)
        self.assertGreater(merc.hp, merc.max_hp - 8)

        for sp in (bless, regen, haste, enrage, fervor, ward_fire, ward_water, ward_shadow, water_walk):
            apply_beneficial_spell_to_monster(sp, merc)
        self.assertTrue(merc.is_blessed)
        self.assertTrue(merc.is_regenerating)
        self.assertTrue(merc.is_hasted)
        self.assertTrue(merc.is_enraged)
        self.assertTrue(merc.is_fervor_inspired)
        self.assertTrue(merc.is_fire_warded)
        self.assertTrue(merc.is_water_warded)
        self.assertTrue(merc.is_shadow_warded)
        self.assertTrue(merc.is_water_walking)

        # Mercenary buff bar snapshot reflects newly applied wards, fervor, and water walking
        mgr = build_mercenary_effect_manager(merc)
        for key in ("merc_bless", "merc_regen", "merc_haste", "merc_enrage", "merc_fervor", "merc_ward_fire", "merc_ward_water", "merc_ward_shadow", "merc_water_walking"):
            self.assertIn(key, mgr.active)

        # Screen-space target picker returns closest-to-camera hit and None on miss
        hit = pick_screen_target(
            [
                ("far", 0.0, -0.1, 0.1, 0.05, 8.0),
                ("near", 0.0, -0.1, 0.1, 0.05, 3.0),
            ],
            0.01,
            0.0,
        )
        self.assertEqual(hit, "near")
        self.assertIsNone(pick_screen_target([("near", 0.0, -0.1, 0.1, 0.05, 3.0)], 0.5, 0.5))

    def test_custom_game_cursor_files_and_controller(self) -> None:
        import struct
        import sys
        import tempfile
        from pathlib import Path
        from ui.game_cursor import (
            GAUNTLET_HOTSPOT,
            TARGET_HOTSPOT,
            GameCursorController,
            ensure_cursor_files,
        )

        with tempfile.TemporaryDirectory() as tmp:
            g_path, t_path = ensure_cursor_files(Path(tmp))
            for p, expected_hs in ((g_path, GAUNTLET_HOTSPOT), (t_path, TARGET_HOTSPOT)):
                raw = p.read_bytes()
                reserved, kind, count = struct.unpack_from("<HHH", raw, 0)
                self.assertEqual((reserved, kind, count), (0, 2, 1))
                w, h, _cc, _res, hx, hy, size, offset = struct.unpack_from("<BBBBHHII", raw, 6)
                self.assertEqual((w, h), (32, 32))
                self.assertEqual((hx, hy), expected_hs)
                self.assertEqual(offset + size, len(raw))
                if sys.platform == "win32":
                    import ctypes
                    u32 = ctypes.windll.user32
                    hcur = u32.LoadImageW(None, str(p), 2, 0, 0, 0x10)
                    self.assertTrue(bool(hcur), f"Windows LoadImageW failed for {p.name}")
                    u32.DestroyCursor(hcur)

            ctrl = GameCursorController(cache_dir=Path(tmp))
            self.assertEqual(ctrl.mode, "default")
            ctrl.set_mode("target")
            self.assertEqual(ctrl.mode, "target")
            ctrl.set_mode("default")
            self.assertEqual(ctrl.mode, "default")

    def test_equipment_page_right_click_invokes_item_spell_charge(self) -> None:
        from types import SimpleNamespace
        from core.inventory import Inventory, InventoryItem
        from ui.inventory_ui import InventoryUI

        inv = Inventory()
        ring = InventoryItem(
            item_id="ring_of_bless",
            name="Ring of Blessing",
            category="trinket",
            subtype="ring",
            spell_id="apprentice_bless",
            max_charges=5,
            charges=5,
        )
        slot_idx = inv.add_item(ring)
        self.assertIsNotNone(slot_idx)
        ok, _ = inv.equip_slot(slot_idx)
        self.assertTrue(ok)

        invoked: list[int] = []
        fake_ui = SimpleNamespace(
            pending_split=None,
            _drag_src=None,
            _drag_started=False,
            is_open=True,
            _tab="equipment",
            inventory=inv,
            equipment_page=SimpleNamespace(hovered_item=lambda: ring),
            _on_use_charge=lambda idx: invoked.append(idx),
            _slot_at_cursor=lambda: None,
            selected_slot=None,
        )
        InventoryUI.handle_right_click(fake_ui)
        self.assertEqual(invoked, [slot_idx])



class TestHolyMaceSpells(MesaWorldTestCase):
    """Apprentice's / Adept's Holy Bolt and Archwizard's Smite: mace-only holy offense spells."""

    def _mace_cc(self, spell_id: str, charges: int = 3):
        import random as _rnd

        from assets.combat.controller import CombatController
        from assets.items import make_inventory_item
        from assets.weapons import weapon_from_inventory_item

        item = make_inventory_item("sharur", rng=_rnd.Random(42))
        item.spell_id = spell_id
        item.max_charges = charges
        item.charges = charges
        return item, CombatController(weapon=weapon_from_inventory_item(item))

    def test_catalog_definitions_and_mace_pool(self) -> None:
        from assets.items.rolls import MACE_BENEFICIAL_CHARGE_SPELL_POOL, MACE_ONLY_SPELL_IDS
        from assets.magic import SPELL_CATALOG, SpellRank

        app = SPELL_CATALOG["apprentice_holy_bolt"]
        adept = SPELL_CATALOG["adept_holy_bolt"]
        smite = SPELL_CATALOG["archmage_smite"]
        self.assertEqual((app.rank, adept.rank, smite.rank), (SpellRank.APPRENTICE, SpellRank.ADEPT, SpellRank.ARCHMAGE))
        for sp in (app, adept, smite):
            self.assertEqual(sp.damage_type, "holy")
            self.assertEqual(sp.target_type, "enemy")
        self.assertLess(app.max_damage, adept.max_damage)
        self.assertGreater(adept.projectile_speed, app.projectile_speed)
        self.assertGreater(app.projectile_speed, 12.5)  # faster than the 9.5 u/s arcane bolt
        self.assertEqual(app.projectile_style, "spear")
        self.assertEqual(smite.KO_CHANCE, 0.5)
        self.assertEqual(set(MACE_ONLY_SPELL_IDS), {"apprentice_holy_bolt", "adept_holy_bolt", "archmage_smite"})
        pool_ids = {e.spell_id for e in MACE_BENEFICIAL_CHARGE_SPELL_POOL}
        self.assertTrue(MACE_ONLY_SPELL_IDS.issubset(pool_ids))

    def test_holy_spells_are_mace_only(self) -> None:
        from assets.items.magic_catalog import MAGIC_STAFF_CATALOG
        from assets.items.rolls import NON_WEAPON_CHARGE_SPELL_POOL, MACE_ONLY_SPELL_IDS

        self.assertFalse(MACE_ONLY_SPELL_IDS & {e.spell_id for e in NON_WEAPON_CHARGE_SPELL_POOL})
        for staff in MAGIC_STAFF_CATALOG.values():
            pool = getattr(getattr(staff, "_spec", None), "spell_pool", ())
            self.assertFalse(MACE_ONLY_SPELL_IDS & {e.spell_id for e in pool}, staff.id)

    def test_mace_rolls_holy_spells(self) -> None:
        import random as _rnd

        from assets.items import make_inventory_item
        from assets.items.rolls import MACE_ONLY_SPELL_IDS

        seen: set[str] = set()
        rng = _rnd.Random(11)
        for _ in range(900):
            for mid in ("sharur", "sanctified_flanged_mace", "cathedral_ecclesiastical_mace", "shishpar"):
                inst = make_inventory_item(mid, rng=rng)
                if inst.max_charges > 0 and inst.spell_id in MACE_ONLY_SPELL_IDS:
                    seen.add(inst.spell_id)
        self.assertIn("apprentice_holy_bolt", seen)
        self.assertIn("adept_holy_bolt", seen)

    def test_holy_bolt_flies_straight_at_target(self) -> None:
        import random as _rnd

        from assets.monsters import Skeleton

        item, cc = self._mace_cc("adept_holy_bolt", charges=2)
        skel = Skeleton("sk_holy", 0.0, 6.0)
        evs = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [skel], target=skel, rng=_rnd.Random(3))
        self.assertEqual([e.kind for e in evs], ["cast"])
        self.assertEqual(item.charges, 1)
        self.assertEqual(len(cc.projectiles), 1)
        p = cc.projectiles[0]
        self.assertEqual(p.damage_type, "holy")
        self.assertTrue(p.from_player)
        self.assertAlmostEqual(p.vx, 0.0, places=3)
        self.assertGreater(p.vz, 15.0)
        self.assertEqual(p.homing_speed, 0.0)
        self.assertEqual(p.gravity, 0.0)
        hp0 = skel.hp
        for _ in range(60):
            cc.update(0.05, 0.0, 0.0, 0.0, [skel], self.world)
            if skel.hp < hp0:
                break
        self.assertLess(skel.hp, hp0)

    def test_smite_ko_and_resist(self) -> None:
        import random as _rnd

        from assets.monsters import DreadSkull, Skeleton

        class _Rng(_rnd.Random):
            def __init__(self, v: float) -> None:
                super().__init__(1)
                self._v = v

            def random(self) -> float:  # type: ignore[override]
                return self._v

        # 50% chance: roll below 0.5 KOs
        item, cc = self._mace_cc("archmage_smite", charges=3)
        skel = Skeleton("sk_smite", 0.0, 4.0)
        evs = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [skel], target=skel, rng=_Rng(0.25))
        kinds = [e.kind for e in evs]
        self.assertIn("smite", kinds)
        self.assertIn("kill", kinds)
        self.assertEqual(next(e for e in evs if e.kind == "smite").damage, 1)
        self.assertFalse(skel.alive)
        self.assertEqual(item.charges, 2)

        # Roll >= 0.5 is resisted: target survives (and is provoked) but the charge is spent
        skel2 = Skeleton("sk_smite2", 0.0, 4.0)
        cc.cooldown_timer = cc.spell_cd_timer = 0.0
        evs = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [skel2], target=skel2, rng=_Rng(0.75))
        self.assertEqual(next(e for e in evs if e.kind == "smite").damage, 0)
        self.assertNotIn("kill", [e.kind for e in evs])
        self.assertTrue(skel2.alive)
        self.assertEqual(item.charges, 1)

        # Big undead (Dread Skull) is never a valid target: no charge spent, alert only
        skull = DreadSkull("dread_smite", 0.0, 4.0)
        cc.cooldown_timer = cc.spell_cd_timer = 0.0
        evs = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [skull], target=skull, rng=_Rng(0.0))
        self.assertEqual([e.kind for e in evs], ["alert"])
        self.assertTrue(skull.alive)
        self.assertEqual(item.charges, 1)

    def test_smite_ignores_allied_and_out_of_range_undead(self) -> None:
        from assets.magic import ArchmageSmite
        from assets.monsters import Skeleton, Zombie

        ally = Skeleton("sk_ally", 0.0, 3.0)
        ally.is_player_ally = True
        far = Zombie("z_far", 0.0, 40.0)
        item, cc = self._mace_cc("archmage_smite", charges=2)
        for target in (ally, far):
            evs = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [ally, far], target=target)
            self.assertEqual([e.kind for e in evs], ["alert"])
        self.assertEqual(item.charges, 2)
        self.assertFalse(ArchmageSmite.is_valid_target(ally))

    def test_wiki_exports_holy_spells_with_undead_targets(self) -> None:
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        data = get_wiki_data()
        by_id = {s["id"]: s for s in data["spells"]}
        for sid in ("apprentice_holy_bolt", "adept_holy_bolt", "archmage_smite"):
            self.assertIn(sid, by_id)
            self.assertEqual(by_id[sid]["stats"]["damage_type"], "holy")
            self.assertTrue(by_id[sid]["showcase_caster"] in ("Skeleton", "Zombie", "Mummy"), sid)

        def fx_names(spell: dict) -> set[str]:
            return {ch.get("fx") for ch in spell["model"]["ch"] if ch.get("fx")}

        self.assertIn("holy_spear", fx_names(by_id["apprentice_holy_bolt"]))
        self.assertIn("holy_spear", fx_names(by_id["adept_holy_bolt"]))
        self.assertNotIn("projectile", fx_names(by_id["adept_holy_bolt"]))
        self.assertTrue({"smite_cross", "smite_glow"}.issubset(fx_names(by_id["archmage_smite"])))
        self.assertEqual(by_id["archmage_smite"]["stats"]["ko_chance"], 50)

    def test_wiki_spell_known_casters_match_actual_monsters_and_omit_targets(self) -> None:
        import json
        from pathlib import Path
        from assets.magic import MagicAttack, SPELL_CATALOG, SpellSlot
        from assets.monsters import MONSTER_TYPES
        from assets.monsters.mercenary import HEDGE_MAGE_SPELL_IDS

        root = Path(__file__).resolve().parent.parent
        data = get_wiki_data()
        by_id = {s["id"]: s for s in data["spells"]}

        actual_casters: dict[str, set[str]] = {sid: set() for sid in SPELL_CATALOG}
        for mid, cls in MONSTER_TYPES.items():
            try:
                inst = cls(monster_id=f"test_{mid}", x=0.0, z=0.0, y=0.0, temperament="passive", facing_deg=0.0, seed=42)
            except TypeError:
                inst = cls(monster_id=f"test_{mid}", x=0.0, z=0.0, y=0.0)
            inst.loadout_slots  # built on first use
            for val in vars(inst).values():
                if isinstance(val, SpellSlot) and hasattr(val, "attack"):
                    sid = getattr(val.attack, "id", "")
                    if sid in actual_casters:
                        actual_casters[sid].add(mid)
                elif isinstance(val, (list, tuple)):
                    for item in val:
                        if isinstance(item, SpellSlot) and hasattr(item, "attack"):
                            sid = getattr(item.attack, "id", "")
                            if sid in actual_casters:
                                actual_casters[sid].add(mid)
                elif isinstance(val, dict):
                    for item in val.values():
                        if isinstance(item, SpellSlot) and hasattr(item, "attack"):
                            sid = getattr(item.attack, "id", "")
                            if sid in actual_casters:
                                actual_casters[sid].add(mid)
                elif isinstance(val, MagicAttack):
                    sid = getattr(val, "id", "")
                    if sid in actual_casters:
                        actual_casters[sid].add(mid)

        for sid, sp in SPELL_CATALOG.items():
            self.assertIn(sid, by_id)
            entry = by_id[sid]
            self.assertNotIn("targets", entry, f"{sid} should not export targets")
            expected = set(sp.casters)
            if sid in HEDGE_MAGE_SPELL_IDS:
                expected.add("merc_hedge_mage")
            self.assertEqual(
                actual_casters[sid],
                expected,
                f"SPELL_CATALOG[{sid!r}].casters out of sync with monster instances",
            )
            exported_ids = {c["id"] for c in entry["casters"]}
            self.assertEqual(exported_ids, expected, f"wiki/data.json casters mismatch for {sid}")
            self.assertNotIn("callout", entry, sid)
            display_stats = entry.get("display_stats", [])
            self.assertTrue(display_stats, f"{sid} missing display_stats")
            for row in display_stats:
                self.assertNotIn(row["label"], {"Cast Bars", "Aura Animation", "Bolt Speed"}, sid)
                self.assertNotIn(row["val"], {"+0", "1x", "1.0x"}, f"{sid} filler stat {row}")


class TestMonsterPartyTargeting(MesaWorldTestCase):
    """Hostile ranged attacks aim at any party member (merc/companion/summon), not only the player."""

    def test_embalmed_vials_target_and_hurt_a_party_ally_not_the_far_player(self) -> None:
        from assets.monsters import Embalmed, Skeleton

        em = Embalmed("em_party", 0.0, 0.0, seed=5)
        em.engaged = True
        em.vial_cooldown_timer = 0.0
        ally = Skeleton("sk_party", 8.0, 0.0)
        ally.is_player_ally = True
        ally.hp = ally.max_hp * 5  # soak up the volley; compared against the original max below
        cc = CombatController(max_hp=40)
        seen: list = []
        for _ in range(140):  # ~7 s
            # Beyond vial range, yet near enough that the ally is not called back from its fight.
            cc.update(0.05, -20.0, 0.0, 0.0, [em, ally], self.world)
            seen.extend(p for p in cc.projectiles if p.spell_id.startswith("embalmed_vial_") and p.projectile_id not in {q.projectile_id for q in seen})
            if not ally.alive:
                break
        self.assertTrue(seen, "the Embalmed threw at the ally even though the player was out of range")
        self.assertTrue(all(p.vx > 0.0 for p in seen), "vials flew toward the ally (+x), not the player (-x)")
        self.assertLess(ally.hp, ally.max_hp * 5)
        self.assertEqual(cc.hp, cc.max_hp)

    def test_explosive_splash_hits_nearby_allies(self) -> None:
        from assets.monsters import Skeleton

        ally = Skeleton("sk_splash", 0.0, 0.0)
        ally.is_player_ally = True
        ally.hp = ally.max_hp * 5
        cc = CombatController(max_hp=40)
        cc.update(0.01, 0.5, 0.0, 0.0, [ally], self.world)  # let the ally settle on the ground next to the player
        gy = self.world.sample_ground(ally.x + 0.5, ally.z)[0]
        hp0 = ally.hp
        cc.projectiles.append(
            MagicProjectile(
                projectile_id="splash_t", spell_id="embalmed_vial_green", owner_id="enemy", owner_name="Embalmed",
                x=ally.x + 0.5, y=gy + 0.02, z=ally.z, vx=0.0, vy=-6.0, vz=0.0, damage=52, damage_type="nature",
                radius=0.3, max_age=3.0, gravity=14.0, splash_radius=2.1, is_explosive=True,
            )
        )
        cc.update(0.001, ally.x + 0.5, gy, ally.z, [ally], self.world)
        self.assertLess(ally.hp, hp0)


class TestElements(MesaWorldTestCase):
    """Spell elements and monster elemental weaknesses/resistances (`core/elements.py`)."""

    def _hit(self, monster, dtype: str, dmg: int = 10, spell: str = "apprentice_magic_bolt"):
        bolt = MagicProjectile(
            projectile_id="elem_t", spell_id=spell, owner_id="player", owner_name="player",
            x=monster.x, y=monster.y + 1.0, z=monster.z, vx=0.0, vy=0.0, vz=0.0, damage=dmg,
            damage_type=dtype, max_age=5.0, from_player=True,
        )
        monster.hp = 200
        cc = CombatController(max_hp=40)
        cc.projectiles.append(bolt)
        hp0 = monster.hp
        evs = cc.update(0.01, -20.0, 0.0, 0.0, [monster], self.world)
        return hp0 - monster.hp, evs

    def test_spell_elements(self) -> None:
        el = {sid: sp.element for sid, sp in MAGIC_CATALOG.items()}
        for sid in ("apprentice_tidal_bolt",):
            self.assertEqual(el[sid], "water")
        for sid in ("apprentice_holy_bolt", "adept_holy_bolt", "archmage_smite"):
            self.assertEqual(el[sid], "holy")
        for sid in ("archmage_chain_lightning", "archmage_nova", "adept_bolt"):
            self.assertEqual(el[sid], "lightning")
            self.assertEqual(MAGIC_CATALOG[sid].damage_type, "lightning")
        for sid in ("archmage_entropic_decay", "adept_void"):
            self.assertEqual(el[sid], "shadow")
        self.assertEqual(el["apprentice_magic_bolt"], "arcane")
        self.assertEqual(el["archmage_stop"], "time")
        self.assertEqual(el["adept_ward_fire"], "fire")
        self.assertEqual(el["apprentice_regen"], "nature")
        valid = {e.value for e in __import__("core.elements", fromlist=["Element"]).Element}
        self.assertTrue(set(el.values()) <= valid)

    def test_family_weaknesses(self) -> None:
        from core.elements import Element, elemental_multiplier
        from assets.monsters import BarnacledHulk, BrimstoneImp, Ozone, Quicksilver, CosmicTear, Skeleton

        self.assertGreater(elemental_multiplier(Skeleton("s", 0, 0), "holy"), 1.0)
        self.assertGreater(elemental_multiplier(BrimstoneImp("i", 0, 0), "holy"), elemental_multiplier(Skeleton("s", 0, 0), "holy"))
        self.assertGreater(elemental_multiplier(BarnacledHulk("h", 0, 0), "lightning"), 1.0)
        self.assertGreater(elemental_multiplier(Quicksilver("q", 0, 0), "lightning"), 1.0)
        # Ooze variety: not every ooze is weak to lightning
        self.assertLess(elemental_multiplier(Ozone("o", 0, 0), "lightning"), 1.0)
        self.assertEqual(elemental_multiplier(CosmicTear("c", 0, 0), "lightning"), 1.0)
        # Physical and arcane damage are never scaled
        self.assertEqual(elemental_multiplier(Skeleton("s", 0, 0), "physical"), 1.0)
        self.assertEqual(elemental_multiplier(Skeleton("s", 0, 0), "magic"), 1.0)
        self.assertIs(Element("holy"), Element.HOLY)

    def test_every_species_affinity_is_valid(self) -> None:
        from core.elements import SPECIES_AFFINITY, Element

        for sid, table in SPECIES_AFFINITY.items():
            self.assertIn(sid, MONSTER_TYPES, sid)
            for el, mult in table.items():
                self.assertIsInstance(el, Element)
                self.assertGreater(mult, 0.0)

    def test_bolt_damage_scaled_by_weakness(self) -> None:
        mage_neutral = Skeleton("elem_neutral", 3.0, 0.0)
        d_neutral, _ = self._hit(mage_neutral, "magic")
        zombie_holy = Zombie("elem_holy", 3.0, 0.0)
        d_holy, evs = self._hit(zombie_holy, "holy", spell="apprentice_holy_bolt")
        self.assertEqual(d_neutral, 10)
        self.assertEqual(d_holy, 15)
        self.assertTrue(any("weak to Holy" in e.message for e in evs))

    def test_holy_turns_undead_and_banishes_fiends(self) -> None:
        import random as _rnd
        from assets.monsters import BrimstoneImp
        from core.elements import apply_elemental_hit

        class _Always(_rnd.Random):
            def random(self) -> float:  # type: ignore[override]
                return 0.0

        sk = Skeleton("turn_sk", 0.0, 0.0)
        hit = apply_elemental_hit(sk, "holy", 10, rng=_Always())
        self.assertEqual(hit.damage, 15)
        self.assertGreater(sk.flee_timer, 0.0)
        self.assertIn("Turned", hit.note)

        imp = BrimstoneImp("ban_imp", 0.0, 0.0)
        imp.apply_enrage(duration=9.0)
        hit = apply_elemental_hit(imp, "holy", 10, rng=_Always())
        self.assertGreater(hit.damage, 15)
        self.assertFalse(imp.is_enraged)
        self.assertGreater(imp.slow_timer, 0.0)
        self.assertEqual(imp.flee_timer, 0.0)  # fiends are staggered, not frightened
        self.assertIn("Banished", hit.note)

    def test_trap_nova_and_reflected_magic_respect_elemental_affinity(self) -> None:
        from assets.monsters import BrimstoneImp, CobaltDemon, Zombie

        cc = CombatController()
        events: list = []
        zombie = Zombie("aff_z", 0.0, 0.0)
        imp = BrimstoneImp("aff_i", 0.0, 0.0)
        # Hostile hits (chest-trap Nova / trap hazard ticks) use the full weakness/resist hook
        self.assertGreater(cc._scale_hit_on(zombie, 10, "fire", 0.0, 0.0, events), 10)
        self.assertLess(cc._scale_hit_on(imp, 10, "fire", 0.0, 0.0, events), 10)
        self.assertEqual(cc._scale_hit_on(zombie, 10, "physical", 0.0, 0.0, events), 10)
        # Party allies use incoming affinity (same table) instead
        ally_zombie = Zombie("aff_az", 0.0, 0.0)
        ally_zombie.is_player_ally = True
        self.assertGreater(cc._scale_hit_on(ally_zombie, 10, "fire", 0.0, 0.0, events), 10)

        # A reflecting allied demon bounces a hostile caster's fire spell back: the caster's own weakness applies
        demon = CobaltDemon("aff_demon", 3.0, 0.0)
        demon.is_player_ally = True
        caster = Zombie("aff_caster", 0.0, 0.0)
        caster.hp = before = 100  # damage must not be capped by the zombie's own HP pool
        ok = cc._try_reflect_magic(
            demon, caster_id=caster.id, damage=10, damage_type="fire", spell_label="Fire Bolt",
            px=0.0, py=0.0, pz=0.0, monsters=[demon, caster], events=events,
        )
        self.assertTrue(ok)
        self.assertGreater(before - caster.hp, 10)

    def test_time_weakness_scales_stop_and_slow(self) -> None:
        from assets.monsters import CosmicTear

        sk = Skeleton("t_neutral", 0.0, 0.0)
        tear = CosmicTear("t_weak", 0.0, 0.0)
        self.assertEqual(sk.time_affinity, 1.0)
        self.assertGreater(tear.time_affinity, 1.0)
        sk.apply_stop(4.0)
        tear.apply_stop(4.0)
        self.assertAlmostEqual(sk.stop_timer, 4.0)
        self.assertAlmostEqual(tear.stop_timer, 4.0 * tear.time_affinity)
        sk.apply_slow(4.0, 0.5)
        tear.apply_slow(4.0, 0.5)
        self.assertAlmostEqual(sk.slow_timer, 4.0)
        self.assertAlmostEqual(sk.slow_speed_multiplier, 0.5)
        self.assertGreater(tear.slow_timer, 4.0)
        self.assertLess(tear.slow_speed_multiplier, 0.5)

    def test_wiki_exports_elements(self) -> None:
        data = get_wiki_data()
        spells = {s["id"]: s for s in data["spells"]}
        self.assertEqual(spells["apprentice_tidal_bolt"]["element"], "water")
        monsters = {m["id"]: m for m in data["monsters"]}
        self.assertIn("holy", {w["element"] for w in monsters["skeleton"]["weaknesses"]})

    def test_staff_and_wand_tip_palettes_and_animation(self) -> None:
        from types import SimpleNamespace
        from assets.items import ITEM_CATALOG
        from assets.monsters.visuals.equipment import (
            StaffTipFx,
            animate_staff_tip_fx,
            is_staff_weapon_id,
            resolve_staff_tip_palette,
        )

        staves = [wid for wid in ITEM_CATALOG if is_staff_weapon_id(wid)]
        self.assertGreaterEqual(len(staves), 36)

        dot_palettes = set()
        for wid in staves:
            pal = resolve_staff_tip_palette(wid)
            self.assertEqual(len(pal.dot_rgbs), 4)
            for rgb in pal.dot_rgbs:
                self.assertEqual(len(rgb), 3)
                self.assertTrue(all(0 <= c <= 255 for c in rgb))
            dot_palettes.add(pal.dot_rgbs)
            if wid == "simple_wooden_staff":
                self.assertFalse(pal.has_crystal)
            else:
                self.assertTrue(pal.has_crystal, f"{wid} should have a glowing crystal sphere tip")
                cat_it = ITEM_CATALOG[wid]
                if hasattr(cat_it, "crystal_rgb"):
                    self.assertEqual(pal.crystal_rgb, tuple(cat_it.crystal_rgb))
                # Glow core must be at least as bright as the base crystal
                self.assertGreaterEqual(sum(pal.glow_core_rgb), sum(pal.crystal_rgb))

        # Every staff/wand gets its own distinct orbiting dot coloration
        self.assertEqual(len(dot_palettes), len(staves))

        # Verify Fennick-style orbital dot & crystal pulse animation updates positions, scales, and colors cleanly
        pal = resolve_staff_tip_palette("emberthorn_wand")
        c_outer = SimpleNamespace(scale=(0.16, 0.16, 0.18), color=None)
        c_inner = SimpleNamespace(scale=(0.095, 0.095, 0.105), color=None)
        halo = SimpleNamespace(scale=(0.23, 0.23, 0.25), color=None)
        sparks = [SimpleNamespace(position=(0.0, 0.0, 0.0), color=None) for _ in range(4)]
        fx = StaffTipFx(
            weapon_id="emberthorn_wand",
            tip_z=1.54,
            crystal_ents=[
                (c_outer, (0.16, 0.16, 0.18), pal.crystal_rgb, pal.glow_core_rgb),
                (c_inner, (0.095, 0.095, 0.105), pal.glow_core_rgb, (255, 255, 255)),
            ],
            halo_ent=(halo, (0.23, 0.23, 0.25), pal.glow_halo_rgb),
            spark_ents=[(sparks[i], pal.dot_rgbs[i]) for i in range(4)],
        )
        animate_staff_tip_fx(fx, 0.5, phase=0.2, cast_t=0.0)
        pos_t0 = [s.position for s in sparks]
        sc_t0 = c_outer.scale
        animate_staff_tip_fx(fx, 1.8, phase=0.2, cast_t=0.8)
        pos_t1 = [s.position for s in sparks]
        sc_t1 = c_outer.scale
        self.assertNotEqual(pos_t0, pos_t1)
        self.assertGreater(sc_t1[0], sc_t0[0])
        self.assertIsNotNone(halo.color)
        self.assertTrue(all(s.color is not None for s in sparks))

    def test_staff_wand_ctrl_shift_target_cast_and_fizzle(self) -> None:
        """Magic staves/wands always melee on normal attack; Ctrl target-click casts or fizzles by spell rules."""
        from assets.combat import CombatController
        from assets.items import make_inventory_item
        from assets.monsters import LootChest, Orc, Skeleton
        from assets.monsters.mercenary import BarbarianMercenary
        from assets.weapons import weapon_from_inventory_item
        from core.inventory import InventoryItem
        from core.player_effects import PlayerEffectManager

        # 1. Offensive bolt staff: melee on try_attack; target-gated + directionality-gated on try_cast_staff_spell
        bolt_item = make_inventory_item("emberthorn_wand", rng=random.Random(11))
        bolt_item.spell_id = "apprentice_magic_bolt"
        bolt_item.max_charges = 5
        bolt_item.charges = 5
        cc = CombatController(weapon=weapon_from_inventory_item(bolt_item))

        enemy_front = Skeleton("sk_front", 0.0, 5.0, seed=1)
        enemy_behind = Skeleton("sk_behind", 0.0, -5.0, seed=2)
        enemy_far = Skeleton("sk_far", 0.0, 30.0, seed=3)
        enemy_close = Skeleton("sk_close", 0.0, 1.5, seed=4)
        ally = BarbarianMercenary("merc_t", 0.0, 3.0, 0.0)

        # Normal attack deals physical melee damage and does NOT consume a charge
        melee_evs = cc.try_attack(0.0, 0.0, 0.0, 0.0, [enemy_close])
        self.assertTrue(any(e.kind in ("hit", "kill") for e in melee_evs))
        self.assertEqual(bolt_item.charges, 5)
        self.assertEqual(len(cc.projectiles), 0)

        # Invalid targets for enemy spell -> fizzle without consuming a charge
        for bad_target in (None, "player", ally, enemy_behind, enemy_far):
            cc.cooldown_timer = 0.0
            cc.spell_cd_timer = 0.0
            f_evs = cc.try_cast_staff_spell(
                0.0, 0.0, 0.0, 0.0, [enemy_front, enemy_behind, enemy_far, ally], target=bad_target
            )
            self.assertEqual(len(f_evs), 1)
            self.assertEqual(f_evs[0].kind, "alert")
            self.assertIn("fizzles", f_evs[0].message.lower())
            self.assertEqual(bolt_item.charges, 5)
            self.assertEqual(len(cc.projectiles), 0)

        # Valid enemy in front & in range -> casts and consumes 1 charge
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        ok_evs = cc.try_cast_staff_spell(
            0.0, 0.0, 0.0, 0.0, [enemy_front, ally], target=enemy_front
        )
        self.assertTrue(any(e.kind == "cast" for e in ok_evs))
        self.assertEqual(bolt_item.charges, 4)
        self.assertEqual(len(cc.projectiles), 1)

        # 2. Beneficial Heal staff: valid on player or ally, fizzles on enemy
        heal_item = InventoryItem(
            item_id="test_heal_staff",
            name="Mending Staff",
            category="weapon",
            subtype="staff",
            spell_id="apprentice_heal",
            charges=4,
            max_charges=4,
            stats={"Damage": "2-4"},
        )
        cc.equip(weapon_from_inventory_item(heal_item))
        pe = PlayerEffectManager()
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        bad_heal = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [enemy_front, ally], target=enemy_front, player_effects=pe)
        self.assertEqual(bad_heal[0].kind, "alert")
        self.assertIn("fizzles", bad_heal[0].message.lower())
        self.assertEqual(heal_item.charges, 4)

        ally.hp = max(1, ally.max_hp - 5)
        ally_hp0 = ally.hp
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        good_heal = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [enemy_front, ally], target=ally, player_effects=pe, rng=random.Random(3))
        self.assertTrue(any(e.kind == "cast" for e in good_heal))
        self.assertGreater(ally.hp, ally_hp0)
        self.assertTrue(ally.is_heal_flashing)
        self.assertEqual(heal_item.charges, 3)

        # Self-heal must also trigger the transient cast-FX aura on the player (matching ally heal FX),
        # take visual priority over existing buffs, and expire silently without a "worn off" toast.
        from assets.magic.spells import SPELL_CATALOG
        from ui.buff_bar_ui import PlayerSpellAuraVisual
        pe.apply_spell(SPELL_CATALOG["apprentice_bless"], caster_name="Test")
        cc.hp = max(1, cc.max_hp - 5)
        cc_hp0 = cc.hp
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        self_heal = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [enemy_front, ally], target="player", player_effects=pe, rng=random.Random(4))
        self.assertTrue(any(e.kind == "cast" for e in self_heal))
        self.assertGreater(cc.hp, cc_hp0)
        self.assertEqual(heal_item.charges, 2)
        heal_eff = pe.get("apprentice_heal")
        self.assertIsNotNone(heal_eff)
        self.assertTrue(heal_eff.is_cast_fx)
        self.assertFalse(heal_eff.dispellable)
        self.assertEqual(PlayerSpellAuraVisual._classify_aura(heal_eff), "heal")
        chosen_eff, _ = PlayerSpellAuraVisual.select_active_buff(pe.active_list(), 0.0)
        self.assertEqual(chosen_eff.spell_id, "apprentice_heal")
        expired_all: list[str] = []
        for _ in range(10):
            _, exp = pe.tick(0.25)
            expired_all.extend(exp)
        self.assertNotIn("apprentice_heal", pe.active)
        self.assertNotIn("Apprentice's Heal", expired_all)
        self.assertIn("apprentice_bless", pe.active)

        # 3. Party buff (all_allies): valid on player/ally, fizzles on enemy
        party_item = InventoryItem(
            item_id="test_party_haste_staff",
            name="Tempest Staff",
            category="weapon",
            subtype="staff",
            spell_id="archmage_haste",
            charges=3,
            max_charges=3,
            stats={"Damage": "2-4"},
        )
        cc.equip(weapon_from_inventory_item(party_item))
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        bad_party = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [enemy_front, ally], target=enemy_front, player_effects=pe)
        self.assertEqual(bad_party[0].kind, "alert")
        self.assertEqual(party_item.charges, 3)
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        good_party = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [enemy_front, ally], target="player", player_effects=pe)
        self.assertTrue(any(e.kind == "cast" for e in good_party))
        self.assertIn("archmage_haste", pe.active)
        self.assertGreater(ally.haste_timer, 0.0)
        self.assertEqual(party_item.charges, 2)

        # 4. Lock spell staff (adept_fiddle): valid on locked chest in front, fizzles on behind/unlocked/enemy
        lock_item = InventoryItem(
            item_id="test_lock_staff",
            name="Keysmith Wand",
            category="weapon",
            subtype="staff",
            spell_id="adept_fiddle",
            charges=3,
            max_charges=3,
            stats={"Damage": "1-3"},
        )
        cc.equip(weapon_from_inventory_item(lock_item))
        locked_front = LootChest("ch_front", 0.0, 3.0, is_locked=True)
        locked_behind = LootChest("ch_behind", 0.0, -3.0, is_locked=True)
        unlocked_front = LootChest("ch_open", 0.5, 3.0, is_locked=False)
        for bad_lock in (locked_behind, unlocked_front, enemy_front, "player"):
            cc.cooldown_timer = 0.0
            cc.spell_cd_timer = 0.0
            lf = cc.try_cast_staff_spell(
                0.0, 0.0, 0.0, 0.0, [locked_front, locked_behind, unlocked_front, enemy_front], target=bad_lock
            )
            self.assertEqual(lf[0].kind, "alert")
            self.assertIn("fizzles", lf[0].message.lower())
            self.assertEqual(lock_item.charges, 3)
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        good_lock = cc.try_cast_staff_spell(
            0.0, 0.0, 0.0, 0.0, [locked_front], target=locked_front, rng=random.Random(2)
        )
        self.assertEqual(lock_item.charges, 2)
        self.assertTrue(len(good_lock) >= 1)

        # 5. Archmage's Smite staff: valid on small undead, fizzles on non-undead Orc
        smite_item = InventoryItem(
            item_id="test_smite_staff",
            name="Sunburst Staff",
            category="weapon",
            subtype="staff",
            spell_id="archmage_smite",
            charges=3,
            max_charges=3,
            stats={"Damage": "2-5"},
        )
        cc.equip(weapon_from_inventory_item(smite_item))
        orc_front = Orc("orc_smite", 0.0, 4.0, seed=9)
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        bad_smite = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [orc_front, enemy_front], target=orc_front)
        self.assertEqual(bad_smite[0].kind, "alert")
        self.assertIn("fizzles", bad_smite[0].message.lower())
        self.assertEqual(smite_item.charges, 3)
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        good_smite = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [enemy_front], target=enemy_front, rng=random.Random(1))
        self.assertTrue(any(e.kind == "smite" for e in good_smite))
        self.assertEqual(smite_item.charges, 2)


class _Phase3FlatWorld:
    """Minimal collision-free flat world stub for headless AI & projectile step tests."""

    @staticmethod
    def resolve_collisions(x: float, z: float, player_radius: float = 0.45) -> tuple[float, float]:
        return x, z

    @staticmethod
    def sample_ground(x: float, z: float) -> tuple[float, bool]:
        return 0.0, False

    @staticmethod
    def has_line_of_sight(x0: float, z0: float, x1: float, z1: float) -> bool:
        return True


class TestPhase3BugFixesAndSchemas(unittest.TestCase):
    def test_physical_thrown_projectiles_are_not_spell_reflected_by_cobalt_demon(self) -> None:
        from assets.monsters import CobaltDemon, Embalmed, Gravestepper, KeepSapper

        world = _Phase3FlatWorld()
        embalmed = Embalmed("emb_1", 0.0, 0.0)
        embalmed.engaged = True
        embalmed.vial_cooldown_timer = 0.0
        vials = embalmed.try_ranged_attack(0.05, 6.0, 0.0, 0.0, player_alive=True)
        self.assertEqual(len(vials), 1)
        self.assertFalse(vials[0].is_magical)

        stepper = Gravestepper("gs_1", 0.0, 0.0)
        stepper.engaged = True
        stepper.star_cooldown_timer = 0.0
        stars = stepper.try_ranged_attack(0.05, 9.0, 0.0, 0.0, player_alive=True)
        self.assertEqual(len(stars), 1)
        self.assertFalse(stars[0].is_magical)

        sapper = KeepSapper("sap_1", 0.0, 0.0)
        sapper.engaged = True
        sapper.bomb_cooldown_timer = 0.0
        bombs = sapper.try_ranged_attack(0.05, 6.0, 0.0, 0.0, player_alive=True)
        self.assertEqual(len(bombs), 1)
        self.assertFalse(bombs[0].is_magical)

        combat = CombatController()
        demon = CobaltDemon("ally_cd", 4.0, 0.0)
        demon.is_player_ally = True
        start_hp = demon.hp
        star = MagicProjectile(
            projectile_id="test_star",
            spell_id="gravestepper_star",
            owner_id=stepper.id,
            owner_name=stepper.name,
            x=4.0,
            y=1.0,
            z=0.0,
            vx=1.0,
            vy=0.0,
            vz=0.0,
            damage=5,
            damage_type="nature",
            is_magical=False,
        )
        combat.projectiles.append(star)
        events = combat.update(0.02, 20.0, 0.0, 20.0, [stepper, demon], world)
        self.assertLess(demon.hp, start_hp)
        self.assertFalse(any("reflect" in ev.message.lower() for ev in events))

        demon_hp_before_magic = demon.hp
        stepper_hp_before = stepper.hp
        mbolt = MagicProjectile(
            projectile_id="test_mbolt",
            spell_id="adept_magic_bolt",
            owner_id=stepper.id,
            owner_name=stepper.name,
            x=4.0,
            y=1.0,
            z=0.0,
            vx=1.0,
            vy=0.0,
            vz=0.0,
            damage=6,
            damage_type="arcane",
            is_magical=True,
        )
        combat.projectiles.append(mbolt)
        m_events = combat.update(0.02, 20.0, 0.0, 20.0, [stepper, demon], world)
        self.assertEqual(demon.hp, demon_hp_before_magic)
        self.assertLess(stepper.hp, stepper_hp_before)
        self.assertTrue(any("reflect" in ev.message.lower() for ev in m_events))

    def test_candelabra_wraith_and_dread_skull_retreat_when_player_closes_in(self) -> None:
        import math
        from assets.monsters import CandelabraWraith, DreadSkull

        world = _Phase3FlatWorld()
        for cls in (CandelabraWraith, DreadSkull):
            mob = cls("mob_1", 10.0, 10.0)
            mob.engaged = True
            px, pz = 12.0, 10.0
            d0 = math.hypot(mob.x - px, mob.z - pz)
            mob.update_ai(0.25, px, pz, world, player_alive=True)
            d1 = math.hypot(mob.x - px, mob.z - pz)
            self.assertGreater(d1, d0 + 0.15, f"{cls.__name__} failed to retreat away from close player")

    def test_explorer_gear_supports_all_five_armor_slots(self) -> None:
        from assets.items import all_items_catalog
        from assets.npcs.explorer_gear import ARMOR_SLOTS, build_explorer_gear

        self.assertEqual(ARMOR_SLOTS, ("head", "chest", "legs", "hands", "feet"))
        gear = build_explorer_gear("sunset_sam")
        self.assertIsNotNone(gear)
        assert gear is not None
        self.assertEqual(len(gear.snapshot()), 7)
        gear.set_char_level(40)
        hands_item = next(
            it for it in all_items_catalog().values() if getattr(it, "armor_slot", "") == "hands" and getattr(it, "armor_class", "") == "fighter"
        )
        feet_item = next(
            it for it in all_items_catalog().values() if getattr(it, "armor_slot", "") == "feet" and getattr(it, "armor_class", "") == "fighter"
        )
        self.assertTrue(gear.equip_item_id(hands_item.id))
        self.assertTrue(gear.equip_item_id(feet_item.id))
        self.assertEqual(gear.snapshot()[5], hands_item.id)
        self.assertEqual(gear.snapshot()[6], feet_item.id)

    def test_normalized_dungeon_modal_profession_item_and_shim_schemas(self) -> None:
        import types
        from assets.items import all_items_catalog, get_item
        from assets.professions.core import PROFESSION_IDS, PROFESSION_REGISTRY, PROFESSION_SPECS
        from core.interactions import DUNGEON_EXIT_BIOME_LABELS, INTERIOR_EXIT_KINDS
        from core.living_dungeons import DUNGEON_SPECS, ROGUELIKE_DUNGEONS
        from core.quests import QuestLog
        from core.ursina_headless_shim import ShimEntity, patch_ursina
        from ui.modal_manager import ModalManager

        self.assertEqual(len(ROGUELIKE_DUNGEONS), 10)
        self.assertEqual([d.dungeon_id for d in DUNGEON_SPECS if not d.roguelike], ["cinder_city"])
        self.assertEqual(len({d.seed_offset for d in DUNGEON_SPECS}), 11)
        self.assertNotIn("cinder_city", DUNGEON_EXIT_BIOME_LABELS)
        for d in ROGUELIKE_DUNGEONS:
            self.assertEqual(DUNGEON_EXIT_BIOME_LABELS[d.dungeon_id], d.exit_label)
        self.assertEqual(len(INTERIOR_EXIT_KINDS), 9)

        class _DummyModal:
            def __init__(self) -> None:
                self.visible = True
                self.pointer = True

            def is_pointer_over(self) -> bool:
                return self.pointer

            def hide(self) -> None:
                self.visible = False

        mm = ModalManager()
        dm = _DummyModal()
        mm.register("dummy", dm, close_on_zone_change=False, is_item_window=True)
        self.assertTrue(mm.any_open())
        self.assertTrue(mm.is_pointer_over_item_window())
        mm.close_all()
        self.assertFalse(mm.any_open())

        self.assertEqual(PROFESSION_IDS, ("fishing", "mining", "herbalism", "cooking", "alchemy"))
        self.assertEqual(len(PROFESSION_SPECS), 5)
        self.assertEqual(set(PROFESSION_REGISTRY), set(PROFESSION_IDS))
        ql = QuestLog()
        ql.record_craft("cooking", item_id="dish_canyon_fish_stew", item_name="Canyon Fish Stew", amount=2)

        all_cat = all_items_catalog()
        self.assertIn("short_sword", all_cat)
        any_ing = next(k for k in all_cat if k.startswith("ing_"))
        any_pot = next(k for k in all_cat if k.startswith("pot_"))
        self.assertIsNotNone(get_item(any_ing))
        self.assertIsNotNone(get_item(any_pot))

        dummy_mod = types.SimpleNamespace(Entity=object)
        with patch_ursina(dummy_mod) as shim_cls:
            self.assertIs(dummy_mod.Entity, ShimEntity)
            self.assertIs(shim_cls, ShimEntity)
        self.assertIs(dummy_mod.Entity, object)


class TestApprenticesCandlelight(MesaWorldTestCase):
    """Apprentice's Candlelight and Adept's Illuminate: 5-minute self lights on staves, wands and trinkets."""

    def test_illuminate_is_the_stronger_light_and_replaces_candlelight(self) -> None:
        from assets.items.magic_catalog import FULL_SPELL_LIBRARY
        from assets.magic import SPELL_CATALOG
        from core.player_effects import PlayerEffectManager
        from ui.candlelight import LIGHTS
        from ui.status_icons import resolve_icon_art

        weak, strong = SPELL_CATALOG["apprentice_candlelight"], SPELL_CATALOG["adept_illuminate"]
        self.assertEqual((strong.name, strong.rank.tier, strong.buff_duration), ("Adept's Illuminate", 2, 300.0))
        self.assertIn(strong.id, FULL_SPELL_LIBRARY)
        radius_s, rgb_s, _ = LIGHTS[strong.id]
        radius_w, rgb_w, _ = LIGHTS[weak.id]
        self.assertGreater(radius_s, radius_w)
        self.assertTrue(all(a > b for a, b in zip(rgb_s, rgb_w)))

        effects = PlayerEffectManager()
        effects.apply_spell(weak)
        eff = effects.apply_spell(strong)
        self.assertEqual(list(effects.active), [strong.id])
        self.assertEqual(resolve_icon_art(eff), "illuminate")
        effects.apply_spell(weak)
        self.assertEqual(list(effects.active), [weak.id])

    def test_spell_effect_icon_and_shoulder_orb(self) -> None:
        from assets.magic import SPELL_CATALOG
        from core.player_effects import PlayerEffectManager
        from core.spell_targeting import spell_requires_target_selection
        from ui.candlelight import shoulder_position
        from ui.status_icons import resolve_icon_art

        spell = SPELL_CATALOG["apprentice_candlelight"]
        self.assertEqual(spell.name, "Apprentice's Candlelight")
        self.assertEqual((spell.rank.tier, spell.target_type, spell.buff_duration), (1, "self", 300.0))
        self.assertFalse(spell_requires_target_selection(spell))

        effects = PlayerEffectManager()
        effects.apply_spell(spell)
        effects.tick(0.25)
        eff = effects.apply_spell(spell)  # a recast refreshes, never stacks
        self.assertEqual((len(effects.active), eff.remaining_s), (1, 300.0))
        self.assertEqual(resolve_icon_art(eff), "candlelight")

        # facing +z, the right shoulder is +x and the orb floats over head height
        x, y, _z = shoulder_position(0.0, 0.0, 0.0, 0.0)
        self.assertGreater(x, 0.3)
        self.assertGreater(y, 1.8)

    def test_rolls_on_staves_wands_and_trinkets_but_not_armor(self) -> None:
        from assets.items.base import ItemRarity
        from assets.items.magic_catalog import FULL_SPELL_LIBRARY, MAGIC_STAFF_CATALOG
        from assets.items.rolls import roll_rarity_affixes

        sid = "apprentice_candlelight"
        self.assertIn(sid, FULL_SPELL_LIBRARY)
        for staff_id in ("litany_ash_stave", "rowan_ward_staff", "willow_spark_wand"):
            self.assertIn(sid, {e.spell_id for e in MAGIC_STAFF_CATALOG[staff_id].spell_pool})

        for rarity in (ItemRarity.MAGIC, ItemRarity.RENOWNED, ItemRarity.SACRED):
            def rolled(category: str) -> set[str]:
                grants = (roll_rarity_affixes(rarity, category, rng=random.Random(i))[3] for i in range(400))
                return {g[0] for g in grants if g is not None}

            self.assertIn(sid, rolled("trinket"), rarity)
            self.assertNotIn(sid, rolled("armor"), rarity)


class TestMorphSpells(MesaWorldTestCase):
    """Tests for persistent shapeshifting Morph spells (Werebear & Cheetah)."""

    def test_morph_spells_registered_and_roll_on_staves(self) -> None:
        from assets.items.magic_catalog import FULL_SPELL_LIBRARY, MAGIC_STAFF_CATALOG
        from assets.magic import MORPH_SPELL_IDS, SPELL_CATALOG

        self.assertEqual(set(MORPH_SPELL_IDS), {"adept_morph_cheetah", "adept_morph_werebear"})
        bear = SPELL_CATALOG["adept_morph_werebear"]
        cheetah = SPELL_CATALOG["adept_morph_cheetah"]
        self.assertEqual(bear.name, "Adept's Morph: Werebear")
        self.assertEqual(cheetah.name, "Adept's Morph: Cheetah")
        self.assertEqual(cheetah.rank.id, "adept")
        self.assertEqual(bear.rank.tier, 2)
        self.assertEqual(cheetah.rank.tier, 2)
        self.assertTrue(bear.player_only)
        self.assertTrue(cheetah.player_only)

        for sid in MORPH_SPELL_IDS:
            self.assertIn(sid, FULL_SPELL_LIBRARY)
        self.assertIn("adept_morph_werebear", {e.spell_id for e in MAGIC_STAFF_CATALOG["rowan_ward_staff"].spell_pool})
        self.assertIn("adept_morph_werebear", {e.spell_id for e in MAGIC_STAFF_CATALOG["conjurer_ash_stave"].spell_pool})
        self.assertIn("adept_morph_cheetah", {e.spell_id for e in MAGIC_STAFF_CATALOG["quicksilver_ferrule_staff"].spell_pool})
        self.assertIn("adept_morph_cheetah", {e.spell_id for e in MAGIC_STAFF_CATALOG["conjurer_ash_stave"].spell_pool})

    def test_persistent_morph_lifecycle_right_click_cancel_and_exclusivity(self) -> None:
        from assets.magic import SPELL_CATALOG
        from core.player_effects import PlayerEffectManager
        from ui.status_icons import resolve_icon_art

        effects = PlayerEffectManager()
        bear = SPELL_CATALOG["adept_morph_werebear"]
        cheetah = SPELL_CATALOG["adept_morph_cheetah"]

        eff_b = effects.apply_spell(bear)
        self.assertTrue(effects.is_morphed)
        self.assertEqual(effects.morph_form, "werebear")
        self.assertTrue(eff_b.is_persistent)
        self.assertTrue(eff_b.can_cancel_by_click)
        self.assertEqual(eff_b.format_remaining(), "Morph")
        self.assertTrue(effects.cannot_cast_spells)
        self.assertEqual(resolve_icon_art(eff_b), "morph_werebear")

        # Never expires on timer and is not removed by debuff cleanse
        for _ in range(100):
            _, expired = effects.tick(0.25)
            self.assertEqual(expired, [])
        self.assertTrue(effects.is_morphed)
        self.assertEqual(effects.cleanse(), [])
        self.assertTrue(effects.is_morphed)

        # Mutually exclusive: shifting into Cheetah replaces Werebear
        eff_c = effects.apply_spell(cheetah)
        self.assertEqual(effects.morph_form, "cheetah")
        self.assertNotIn(bear.id, effects.active)
        self.assertEqual(resolve_icon_art(eff_c), "morph_cheetah")
        self.assertAlmostEqual(effects.total_speed_multiplier(), 1.45, places=2)

        # Right-click cancellation removes morph cleanly
        cancelled = effects.cancel_buff(cheetah.id)
        self.assertIsNotNone(cancelled)
        self.assertFalse(effects.is_morphed)
        self.assertFalse(effects.cannot_cast_spells)

    def test_werebear_forearm_blocking_stats_claws_and_spell_lockout(self) -> None:
        from assets.combat.controller import CombatController
        from assets.items.catalog import get_item
        from assets.magic import SPELL_CATALOG
        from assets.monsters.goblin import Goblin
        from core.inventory import Inventory
        from core.player_effects import PlayerEffectManager
        from core.stats import compute_character_stats

        inv = Inventory()
        effects = PlayerEffectManager()
        base_stats = compute_character_stats(inv, effects)

        effects.apply_spell(SPELL_CATALOG["adept_morph_werebear"])
        bear_stats = compute_character_stats(inv, effects)
        self.assertEqual(bear_stats.strength, base_stats.strength + 5)
        self.assertEqual(bear_stats.vitality, base_stats.vitality + 6)
        self.assertGreater(bear_stats.max_hp, base_stats.max_hp)
        # Forearm blocking grants block reduction even with no shield equipped
        self.assertEqual(bear_stats.shield_block_reduction, 5)
        # Thick hide shaves 3 off physical damage
        mitigated, _ = effects.mitigate_damage(10, "physical")
        self.assertEqual(mitigated, 7)

        # Cheetah has no blocking even if a shield is equipped in inventory
        effects.apply_spell(SPELL_CATALOG["adept_morph_cheetah"])
        cheetah_stats = compute_character_stats(inv, effects)
        self.assertEqual(cheetah_stats.dexterity, base_stats.dexterity + 4)
        self.assertEqual(cheetah_stats.shield_block_reduction, 0)

        # Natural claws work with no weapon equipped and spellcasting is blocked while morphed
        effects.apply_spell(SPELL_CATALOG["adept_morph_werebear"])
        combat = CombatController()
        combat.apply_character_stats(bear_stats)
        gob = Goblin("gob_morph_1", 0.0, 2.0, 0.0)
        events = combat.try_attack(0.0, 0.0, 0.0, 0.0, [gob], rng=random.Random(1), player_effects=effects)
        self.assertTrue(any(ev.kind in ("hit", "kill") for ev in events))
        self.assertLess(gob.hp, gob.max_hp)

        # Equipped staff cannot cast spells while morphed
        from assets.weapons import InventoryStaffWeapon
        from core.inventory import InventoryItem

        staff_inst = InventoryItem(
            item_id="rowan_ward_staff",
            name="Rowan Ward-Staff",
            category="weapon",
            subtype="staff",
            spell_id="apprentice_ward_fire",
            charges=5,
            max_charges=5,
        )
        combat.weapon = InventoryStaffWeapon(staff_inst.item_id, staff_inst.name, source_item=staff_inst)
        combat.cooldown_timer = 0.0
        cast_ev = combat.try_cast_staff_spell(
            0.0, 0.0, 0.0, 0.0, [gob], target="player", player_effects=effects
        )
        self.assertTrue(any(ev.kind == "alert" and "morphed" in ev.message.lower() for ev in cast_ev))

        # Potions can still be applied while morphed
        from core.player_effects import ActiveSpellEffect

        pot_fx = ActiveSpellEffect(
            spell_id="pot_test_vigor",
            name="Test Vigor Potion",
            effect_type="buff",
            remaining_s=30.0,
            duration_s=30.0,
            is_potion=True,
            stack_group="vigor",
            stat_deltas={"strength": 2},
        )
        effects.apply_potion(pot_fx)
        self.assertIn(pot_fx.spell_id, effects.active)
        self.assertTrue(effects.is_morphed)

    def test_morph_has_no_persistent_aura_vfx_and_has_wiki_scene(self) -> None:
        from assets.magic import SPELL_CATALOG
        from core.player_effects import PlayerEffectManager
        from core.ursina_headless_shim import patch_ursina
        import ui.buff_bar_ui as buff_bar_ui
        import ui.spell_fx_shapes as spell_fx_shapes
        from wiki.arsenal_fx import SCENES

        bear = SPELL_CATALOG["adept_morph_werebear"]
        cheetah = SPELL_CATALOG["adept_morph_cheetah"]
        self.assertFalse(bear.persistent_fx)
        self.assertFalse(cheetah.persistent_fx)
        self.assertIn("adept_morph_werebear", SCENES)
        self.assertIn("adept_morph_cheetah", SCENES)

        effects = PlayerEffectManager()
        with patch_ursina(buff_bar_ui, spell_fx_shapes):
            vis = buff_bar_ui.PlayerSpellAuraVisual()
            effects.apply_spell(bear)
            vis.update(effects, 0.0, 0.0, 0.0, 1.0, visible=True)
            self.assertFalse(vis.root.enabled)

            effects.apply_spell(cheetah)
            vis.update(effects, 0.0, 0.0, 0.0, 2.0, visible=True)
            self.assertFalse(vis.root.enabled)

            # A non-morph buff (e.g. Bless) alongside Morph still shows its own aura
            effects.apply_spell(SPELL_CATALOG["apprentice_bless"])
            vis.update(effects, 0.0, 0.0, 0.0, 3.0, visible=True)
            self.assertTrue(vis.root.enabled)

    def test_cheetah_gallop_uses_long_low_cadence_stride(self) -> None:
        import math
        import core.player as player_mod
        from core.ursina_headless_shim import _ShimEntity, patch_ursina

        # Cadence multiplier must stay well below 1.0 so the fast cheetah takes fewer, longer lopes
        self.assertLess(player_mod.ExplorerController.CHEETAH_STRIDE_PHASE_SCALE, 0.75)

        with patch_ursina(player_mod):
            dummy = object.__new__(player_mod.ExplorerController)
            dummy.root = _ShimEntity(name="root")
            dummy.contact_shadow = _ShimEntity(name="shadow")
            dummy.x = dummy.y = dummy.z = dummy.ground_y = 0.0
            dummy.facing_deg = 0.0
            dummy.grounded = True
            dummy.ko_style = ""
            dummy.ko_time = 0.0
            dummy.morph_form = "cheetah"
            dummy.morph_swing_t = 0.0
            dummy.morph_swing_side = 1
            dummy.shield_raise = 0.0
            dummy.walk_phase = 0.0
            dummy.speed_ratio = 0.0
            player_mod.ExplorerController._build_cheetah_rig(dummy)

            # Idle: legs vertical, body level on ground
            player_mod.ExplorerController._sync_morph_transforms(dummy)
            self.assertEqual(dummy._ch_leg_fl.rotation[0], 0.0)
            self.assertEqual(dummy._ch_body.position[1], 0.0)

            # Full extended bound (sin(stride_phase) == -1): strong forward reach & airborne lift
            scale = player_mod.ExplorerController.CHEETAH_STRIDE_PHASE_SCALE
            dummy.speed_ratio = 1.0
            dummy.walk_phase = (-math.pi / 2.0) / scale
            player_mod.ExplorerController._sync_morph_transforms(dummy)
            ext_fl = dummy._ch_leg_fl.rotation[0]
            ext_bob = dummy._ch_body.position[1]
            self.assertLessEqual(ext_fl, -45.0)
            self.assertGreater(ext_bob, 0.08)

            # Full gathered coil (sin(stride_phase) == +1): tighter tuck than extension, low body
            dummy.walk_phase = (math.pi / 2.0) / scale
            player_mod.ExplorerController._sync_morph_transforms(dummy)
            tuck_fl = dummy._ch_leg_fl.rotation[0]
            tuck_bob = dummy._ch_body.position[1]
            self.assertGreater(tuck_fl, 0.0)
            self.assertLess(tuck_fl, abs(ext_fl))
            self.assertAlmostEqual(tuck_bob, 0.0, places=5)


class TestArchmageTotemFlame(unittest.TestCase):
    """Tests for Archwizard's Totem: Flame spell, FlameTotem unit, 1-totem cap, and staff pools."""

    def test_spell_definition_and_staff_pools(self) -> None:
        from assets.items.magic_catalog import FULL_SPELL_LIBRARY, MAGIC_STAFF_CATALOG
        from assets.magic import ArchmageTotemFlame, MAGIC_CATALOG, SPELL_CATALOG, SpellRank
        from core.spellbook import LEARNABLE_SPELL_IDS

        self.assertIn("archmage_totem_flame", SPELL_CATALOG)
        self.assertIn("archmage_totem_flame", MAGIC_CATALOG)
        self.assertIn("archmage_totem_flame", LEARNABLE_SPELL_IDS)
        sp = SPELL_CATALOG["archmage_totem_flame"]
        self.assertIsInstance(sp, ArchmageTotemFlame)
        self.assertEqual(sp.name, "Archwizard's Totem: Flame")
        self.assertEqual(sp.rank, SpellRank.ARCHMAGE)
        self.assertEqual(sp.summon_species, "flame_totem")
        self.assertEqual(sp.summon_duration_s, 300.0)
        self.assertEqual(sp.element, "fire")
        self.assertEqual(sp.max_active_totems, 1)

        # Rolls on staves
        self.assertIn("archmage_totem_flame", FULL_SPELL_LIBRARY)
        for staff_id in ("sceptre_of_the_pact", "ivory_stave_of_dying_stars", "dragonbreath_blasting_rod"):
            pool_ids = {e.spell_id for e in MAGIC_STAFF_CATALOG[staff_id].spell_pool}
            self.assertIn("archmage_totem_flame", pool_ids, staff_id)

    def test_flame_totem_brittle_stationary_and_unlimited_fireballs(self) -> None:
        from assets.combat.controller import CombatController
        from assets.magic import SPELL_CATALOG
        from assets.monsters import FlameTotem, Skeleton
        from assets.monsters.base import sync_player_allies_to_zone
        from core.status_effects import charm_block_reason, is_status_immune

        class _FlatWorld:
            def sample_ground(self, x, z):
                return 0.0, "mesa"

            def resolve_collisions(self, x, z, player_radius=0.35):
                return x, z

            def has_line_of_sight(self, x0, z0, x1, z1):
                return True

        sp = SPELL_CATALOG["archmage_totem_flame"]
        totem, is_hostile = sp.spawn_summon(2.0, 2.0, 0.0)
        self.assertFalse(is_hostile)
        self.assertIsInstance(totem, FlameTotem)
        self.assertTrue(totem.is_player_ally)
        self.assertTrue(totem.is_totem)
        self.assertTrue(totem.is_stationary_summon)
        self.assertEqual(totem.max_hp, 6)
        self.assertEqual(totem.move_speed, 0.0)
        self.assertEqual(totem.summon_lifetime, 300.0)

        # Immune to poison/sleep/dread/charm
        for kind in ("poison", "sleep", "dread"):
            self.assertTrue(is_status_immune(totem, kind), kind)
        self.assertTrue(bool(charm_block_reason(totem)))

        # Knockback never moves the planted totem
        totem.take_damage(1, 0.0, 0.0, knockback=5.0)
        self.assertEqual((totem.vx, totem.vz), (0.0, 0.0))

        # Casts Adept's Fireball repeatedly on cooldown without running out of charges, and never moves
        cc = CombatController()
        world = _FlatWorld()
        foe = Skeleton("sk_1", x=8.0, z=2.0, y=0.0, temperament="aggressive")
        monsters = [totem, foe]
        events = []

        cc._update_player_ally(totem, 0.05, 50.0, 0.0, 50.0, monsters, world, events)
        self.assertEqual((totem.x, totem.z), (2.0, 2.0))  # did not regroup or walk toward player/foe
        self.assertEqual(len(cc.projectiles), 1)
        bolt = cc.projectiles[0]
        self.assertEqual(bolt.spell_id, "adept_fireball")
        self.assertTrue(bolt.from_player)
        self.assertTrue(bolt.is_explosive)
        self.assertEqual(bolt.splash_damage, 2)

        # Advance past cooldown -> casts again with effectively unlimited charges
        for _ in range(70):
            cc._update_player_ally(totem, 0.05, 50.0, 0.0, 50.0, monsters, world, events)
        self.assertGreaterEqual(len(cc.projectiles), 2)
        self.assertGreater(totem.fireball_slot.uses_remaining, 1000)

        # Stays planted in its zone rather than teleporting with the player on zone change
        dest: list = []
        sync_player_allies_to_zone(
            player_x=0.0,
            player_z=0.0,
            player_facing_deg=0.0,
            dest_world=world,
            dest_monsters=dest,
            source_monster_lists=[monsters],
        )
        self.assertNotIn(totem, dest)
        self.assertIn(totem, monsters)

    def test_single_totem_limit_replaces_oldest_and_is_extensible(self) -> None:
        from assets.combat.controller import CombatController
        from assets.magic import SPELL_CATALOG, enforce_totem_limit
        from assets.monsters import Skeleton
        from assets.weapons import weapon_from_inventory_item
        from core.inventory import InventoryItem
        from core.spell_targeting import GroundTarget

        class _FlatWorld:
            def sample_ground(self, x, z):
                return 0.0, "mesa"

            def resolve_collisions(self, x, z, player_radius=0.35):
                # Block x >= 8.0 to simulate a solid wall
                if x >= 8.0:
                    return 7.0, z
                return x, z

        staff_item = InventoryItem(
            item_id="sceptre_of_the_pact_stave",
            name="Sceptre of the Pact",
            category="weapon",
            subtype="staff",
            rarity="renowned",
            icon_key="staff",
            spell_id="archmage_totem_flame",
            charges=5,
            max_charges=5,
            stats={"Damage": "3-5"},
        )

        cc = CombatController()
        cc.equip(weapon_from_inventory_item(staff_item))
        world = _FlatWorld()
        monsters: list = []

        # Clicking a person ("player") fizzles without consuming a charge
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        ev_person = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, monsters, target="player", world=world)
        self.assertEqual([e.kind for e in ev_person], ["alert"])
        self.assertEqual(staff_item.charges, 5)

        # Clicking blocked ground fizzles without consuming a charge
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        ev_wall = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, monsters, target=GroundTarget(8.5, 0.0, 0.0), world=world)
        self.assertEqual([e.kind for e in ev_wall], ["alert"])
        self.assertEqual(staff_item.charges, 5)

        # Clicking occupied ground fizzles without consuming a charge
        blocker = Skeleton("sk_blk", x=4.0, z=0.0, y=0.0)
        monsters.append(blocker)
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        ev_occ = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, monsters, target=GroundTarget(4.0, 0.0, 0.0), world=world)
        self.assertEqual([e.kind for e in ev_occ], ["alert"])
        self.assertEqual(staff_item.charges, 5)
        monsters.clear()

        # Clicking open ground plants the totem right at the clicked spot
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        ev1 = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, monsters, target=GroundTarget(3.5, 0.0, 2.0), world=world)
        self.assertTrue(any(e.kind == "summon" for e in ev1))
        first = monsters[0]
        self.assertEqual(first.species_id, "flame_totem")
        self.assertAlmostEqual(first.x, 3.5)
        self.assertAlmostEqual(first.z, 2.0)
        self.assertFalse(first.is_dissipating)

        # Second cast on open ground replaces the first totem (limit = 1)
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        ev2 = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, monsters, target=GroundTarget(-2.5, 0.0, 1.5), world=world)
        self.assertTrue(any(e.kind == "summon" for e in ev2))
        self.assertTrue(first.is_dissipating)
        active = [m for m in monsters if getattr(m, "is_totem", False) and not m.is_dissipating]
        self.assertEqual(len(active), 1)
        self.assertAlmostEqual(active[0].x, -2.5)
        self.assertAlmostEqual(active[0].z, 1.5)

        # Extensibility: cap=2 allows two simultaneous totems before replacing the oldest
        sp = SPELL_CATALOG["archmage_totem_flame"]
        t1, _ = sp.spawn_summon(0.0, 0.0, 0.0)
        t1.summon_lifetime = 120.0
        t2, _ = sp.spawn_summon(2.0, 0.0, 0.0)
        t2.summon_lifetime = 250.0
        pool = [t1, t2]
        self.assertEqual(enforce_totem_limit(pool, summoner_id="player", max_totems=3), [])
        replaced = enforce_totem_limit(pool, summoner_id="player", max_totems=2)
        self.assertEqual(replaced, [t1])
        self.assertTrue(t1.is_dissipating)
        self.assertFalse(t2.is_dissipating)


if __name__ == "__main__":
    unittest.main()
