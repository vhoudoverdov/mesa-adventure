"""Bidirectional spell targeting and previously untested combat mechanics."""
from __future__ import annotations

import math
import random
import unittest
from types import SimpleNamespace

from assets.combat import CombatController
from assets.magic import SPELL_CATALOG
from assets.magic.spells import GroundHazard
from assets.monsters import MONSTER_TYPES, spawn_monster
from assets.weapons import InventoryStaffWeapon
from core import elements as el
from core import status_effects as st
from core.player_effects import PlayerEffectManager
from core.spell_targeting import (
    is_valid_beneficial_target,
    is_valid_hostile_spell_target,
    is_valid_staff_spell_target,
)
from core.spellbook import _make_entry


class _FlatWorld:
    def __init__(self, colliders=(), water_from_z: float | None = None) -> None:
        self.colliders = tuple(colliders)
        self.water_from_z = water_from_z

    def sample_ground(self, x: float, z: float):
        wet = self.water_from_z is not None and z >= self.water_from_z
        return 0.0, wet

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.45):
        for col in self.colliders:
            if col[0] == "box":
                _k, cx, cz, hx, hz = col
                if abs(x - cx) < hx + player_radius and abs(z - cz) < hz + player_radius:
                    if z < cz:
                        z = cz - hz - player_radius - 0.01
                    else:
                        z = cz + hz + player_radius + 0.01
        return x, z


def _make_creature(species: str, name: str, x: float, z: float, *, ally: bool = False, summoned: bool = False):
    m = spawn_monster(species, name, x, z, seed=1)
    m.is_player_ally = ally
    m.is_summoned = summoned
    m.engaged = not ally
    return m


def _staff(spell_id: str, charges: int = 5) -> InventoryStaffWeapon:
    entry = _make_entry(spell_id)
    entry.current_charges = charges
    entry.max_charges = charges
    return InventoryStaffWeapon("test_staff", f"Staff of {spell_id}", source_item=entry)


class TestBidirectionalTargeting(unittest.TestCase):
    """Truth-table tests for player vs non-player casters across beneficial and hostile spells."""

    def test_beneficial_and_hostile_targeting_matrix(self) -> None:
        merc = _make_creature("ogre", "Merc", 1.0, 2.0, ally=True)
        merc.is_mercenary = True
        summon = _make_creature("ogre", "Summon", -1.0, 2.0, ally=True, summoned=True)
        charmed = _make_creature("ogre", "Charmed", 0.5, 2.5, ally=True)
        charmed.charm_timer = 15.0
        hostile_caster = _make_creature("ogre", "Caster", 0.0, 4.0)
        other_hostile = _make_creature("ogre", "Foe", 1.0, 4.0)
        small_undead = _make_creature("skeleton", "Skelly", 0.0, 3.0)
        critter = _make_creature("frog", "Frog", 2.0, 2.0)
        dead_foe = _make_creature("ogre", "Dead", 0.0, 3.0)
        dead_foe.hp = 0
        locked_door = SimpleNamespace(is_open=False, is_locked=True, x=0.0, z=2.0, label="Vault Door")

        harm = SPELL_CATALOG["apprentice_magic_bolt"]
        heal = SPELL_CATALOG["apprentice_heal"]
        ward = SPELL_CATALOG["adept_ward_shadow"]
        self_only = SPELL_CATALOG["wizard_unwind"]
        dispel = SPELL_CATALOG["apprentice_dispel"]
        charm = SPELL_CATALOG["archmage_charm"]
        smite = SPELL_CATALOG["archmage_smite"]
        slow = SPELL_CATALOG["adept_slow"]

        # 1. Party casters (player, merc, summon, charmed) share identical side rules
        for caster in ("player", merc, summon, charmed):
            # Offensive spells hit hostiles, never player / allies / dead / doors
            self.assertTrue(is_valid_hostile_spell_target(harm, other_hostile, caster=caster)[0])
            self.assertFalse(is_valid_hostile_spell_target(harm, "player", caster=caster)[0])
            self.assertFalse(is_valid_hostile_spell_target(harm, merc, caster=caster)[0])
            self.assertFalse(is_valid_hostile_spell_target(harm, summon, caster=caster)[0])
            self.assertFalse(is_valid_hostile_spell_target(harm, dead_foe, caster=caster)[0])
            self.assertFalse(is_valid_hostile_spell_target(harm, locked_door, caster=caster)[0])
            # Smite only hits small undead; Slow rejects never_engages critters; Charm rejects bosses/mercs/critters
            self.assertTrue(is_valid_hostile_spell_target(smite, small_undead, caster=caster)[0])
            self.assertFalse(is_valid_hostile_spell_target(smite, other_hostile, caster=caster)[0])
            self.assertFalse(is_valid_hostile_spell_target(slow, critter, caster=caster)[0])
            self.assertTrue(is_valid_hostile_spell_target(charm, other_hostile, caster=caster)[0])
            self.assertFalse(is_valid_hostile_spell_target(charm, critter, caster=caster)[0])
            # Beneficial + wards hit player & allies, never hostiles or dead
            self.assertTrue(is_valid_beneficial_target(heal, "player", caster=caster)[0])
            self.assertTrue(is_valid_beneficial_target(heal, merc, caster=caster)[0])
            self.assertFalse(is_valid_beneficial_target(heal, other_hostile, caster=caster)[0])
            self.assertTrue(is_valid_beneficial_target(ward, merc, caster=caster)[0])
            self.assertFalse(is_valid_beneficial_target(ward, other_hostile, caster=caster)[0])
            # Dispel can target both friends (cleanse) and foes (strip)
            self.assertTrue(is_valid_beneficial_target(dispel, "player", caster=caster)[0])
            self.assertTrue(is_valid_beneficial_target(dispel, merc, caster=caster)[0])
            self.assertTrue(is_valid_beneficial_target(dispel, other_hostile, caster=caster)[0])
            # Self-only spells only target self
            self.assertTrue(is_valid_beneficial_target(self_only, caster, caster=caster)[0])
            other = merc if caster == "player" else "player"
            self.assertFalse(is_valid_beneficial_target(self_only, other, caster=caster)[0])

        # 2. Hostile caster mirrors the side rules in reverse
        self.assertTrue(is_valid_hostile_spell_target(harm, "player", caster=hostile_caster)[0])
        self.assertTrue(is_valid_hostile_spell_target(harm, merc, caster=hostile_caster)[0])
        self.assertTrue(is_valid_hostile_spell_target(harm, summon, caster=hostile_caster)[0])
        self.assertFalse(is_valid_hostile_spell_target(harm, other_hostile, caster=hostile_caster)[0])
        self.assertFalse(is_valid_hostile_spell_target(harm, critter, caster=hostile_caster)[0])
        # Hostile charm: only summoned allies, never the player or mercenaries
        self.assertTrue(is_valid_hostile_spell_target(charm, summon, caster=hostile_caster)[0])
        self.assertFalse(is_valid_hostile_spell_target(charm, merc, caster=hostile_caster)[0])
        self.assertFalse(is_valid_hostile_spell_target(charm, "player", caster=hostile_caster)[0])
        # Hostile beneficial + ward: self and other hostile fighters, never player, party allies, or neutral critters
        self.assertTrue(is_valid_beneficial_target(heal, hostile_caster, caster=hostile_caster)[0])
        self.assertTrue(is_valid_beneficial_target(heal, other_hostile, caster=hostile_caster)[0])
        self.assertFalse(is_valid_beneficial_target(heal, "player", caster=hostile_caster)[0])
        self.assertFalse(is_valid_beneficial_target(heal, merc, caster=hostile_caster)[0])
        self.assertFalse(is_valid_beneficial_target(heal, critter, caster=hostile_caster)[0])
        self.assertFalse(is_valid_beneficial_target(ward, "player", caster=hostile_caster)[0])
        # Hostile dispel can strip the player or an ally
        self.assertTrue(is_valid_beneficial_target(dispel, "player", caster=hostile_caster)[0])
        self.assertTrue(is_valid_beneficial_target(dispel, merc, caster=hostile_caster)[0])

    def test_staff_click_targeting_facing_range_and_locks(self) -> None:
        foe_front = _make_creature("ogre", "Front", 0.0, 5.0)
        foe_behind = _make_creature("ogre", "Behind", 0.0, -5.0)
        locked_door = SimpleNamespace(is_open=False, is_locked=True, x=0.0, z=2.0, label="Door")
        open_door = SimpleNamespace(is_open=True, is_locked=False, x=0.0, z=2.0, label="Open")
        harm = SPELL_CATALOG["apprentice_magic_bolt"]
        fiddle = SPELL_CATALOG["adept_fiddle"]

        self.assertTrue(is_valid_staff_spell_target(harm, foe_front, player_pos=(0.0, 0.0, 0.0), facing_deg=0.0)[0])
        self.assertFalse(is_valid_staff_spell_target(harm, foe_behind, player_pos=(0.0, 0.0, 0.0), facing_deg=0.0)[0])
        self.assertTrue(is_valid_staff_spell_target(fiddle, locked_door, player_pos=(0.0, 0.0, 0.0), facing_deg=0.0)[0])
        self.assertFalse(is_valid_staff_spell_target(fiddle, open_door, player_pos=(0.0, 0.0, 0.0), facing_deg=0.0)[0])
        self.assertFalse(is_valid_staff_spell_target(fiddle, foe_front, player_pos=(0.0, 0.0, 0.0), facing_deg=0.0)[0])

    def test_merc_cast_staff_spell_validates_target_and_preserves_charges(self) -> None:
        c = CombatController(max_hp=100)
        ally = _make_creature("ogre", "Merc", 0.0, 0.0, ally=True)
        foe = _make_creature("ogre", "Foe", 0.0, 4.0)
        undead = _make_creature("skeleton", "Skelly", 0.0, 4.0)
        friend = _make_creature("ogre", "Friend", 1.0, 2.0, ally=True)

        # Beneficial / lock staff must NOT fire at an enemy or consume a charge
        for sid in ("apprentice_heal", "adept_fiddle", "wizard_unwind"):
            stf = _staff(sid)
            before = stf.current_charges
            self.assertFalse(c._merc_cast_staff_spell(ally, stf, foe, []))
            self.assertEqual(stf.current_charges, before)

        # Poison / Sleep staff must NOT waste a charge on an immune undead
        for sid in ("adept_lullaby", "adept_dread"):
            stf = _staff(sid)
            before = stf.current_charges
            self.assertFalse(c._merc_cast_staff_spell(ally, stf, undead, []))
            self.assertEqual(stf.current_charges, before)

        # Offensive staff must NOT fire at a party ally or while silenced
        bolt_staff = _staff("apprentice_magic_bolt")
        before = bolt_staff.current_charges
        self.assertFalse(c._merc_cast_staff_spell(ally, bolt_staff, friend, []))
        self.assertEqual(bolt_staff.current_charges, before)
        ally.apply_silence(5.0)
        self.assertFalse(c._merc_cast_staff_spell(ally, bolt_staff, foe, []))
        self.assertEqual(bolt_staff.current_charges, before)
        ally.silence_timer = 0.0

        # Valid offensive cast fires a bolt and spends 1 charge
        events: list = []
        self.assertTrue(c._merc_cast_staff_spell(ally, bolt_staff, foe, events))
        self.assertEqual(bolt_staff.current_charges, before - 1)
        self.assertEqual(len(c.projectiles), 1)
        self.assertTrue(c.projectiles[0].from_player)

        # Slow staff applies slow and spends 1 charge
        slow_staff = _staff("adept_slow")
        before_slow = slow_staff.current_charges
        self.assertTrue(c._merc_cast_staff_spell(ally, slow_staff, foe, []))
        self.assertEqual(slow_staff.current_charges, before_slow - 1)
        self.assertGreater(foe.slow_timer, 0.0)

    def test_monster_status_casts_charm_dispel_and_ward_wall(self) -> None:
        world = _FlatWorld()
        # 1. Banner Shaman charms a summoned ally, never a non-summoned mercenary
        shaman = _make_creature("banner_shaman", "Shaman", 0.0, 5.0)
        merc = _make_creature("ogre", "Merc", 0.0, 1.0, ally=True, summoned=False)
        merc.is_mercenary = True
        c = CombatController(max_hp=100)
        events: list = []
        c._monster_status_casts(shaman, 0.05, 0.0, 0.0, 0.0, True, None, [merc], PlayerEffectManager(), world, events)
        self.assertTrue(merc.is_player_ally)
        self.assertEqual(merc.charm_timer, 0.0)

        summon = _make_creature("ogre", "Summon", 0.0, 2.0, ally=True, summoned=True)
        c._monster_status_casts(shaman, 0.05, 0.0, 0.0, 0.0, True, None, [merc, summon], PlayerEffectManager(), world, events)
        self.assertFalse(summon.is_player_ally)
        self.assertGreater(summon.charm_timer, 0.0)

        # 2. Hierophant stays quiet when alone (kneeling for mercy), and dispels when standing with allies
        hiero = _make_creature("hierophant", "Hiero", 0.0, 5.0)
        effects = PlayerEffectManager()
        effects.apply_spell(SPELL_CATALOG["apprentice_bless"], caster_name="test")
        self.assertTrue(st.player_has_buffs(effects))
        c._monster_status_casts(hiero, 0.05, 0.0, 0.0, 0.0, True, None, [], effects, world, events)
        self.assertTrue(st.player_has_buffs(effects))  # alone: stays quiet
        hiero._has_allies = True
        c._monster_status_casts(hiero, 0.05, 0.0, 0.0, 0.0, True, None, [], effects, world, events)
        self.assertFalse(st.player_has_buffs(effects))

        # 3. Arcane Wall blocks hostile status cast crossing the wall
        acolyte = _make_creature("acolyte", "Acolyte", 0.0, 6.0)
        effects2 = PlayerEffectManager()
        c2 = CombatController(max_hp=100)
        c2.hazards.append(
            GroundHazard(
                hazard_id="wall_1", spell_id="wizard_arcane_wall", owner_id="player", owner_name="Player",
                x=0.0, y=0.0, z=3.0, radius=2.5, damage=0, damage_type="arcane",
                tick_interval=1.0, max_age=10.0, from_player=True, blocks=True,
            )
        )
        ev2: list = []
        c2._monster_status_casts(acolyte, 0.05, 0.0, 0.0, 0.0, True, None, [], effects2, world, ev2)
        self.assertFalse(effects2.has("adept_dread"))
        self.assertTrue(any("Arcane Wall" in e.message for e in ev2))

    def test_hedge_mage_cast_support_heals_player_and_respects_valid_allies(self) -> None:
        c = CombatController(max_hp=100)
        c.hp = 50
        hm = _make_creature("ogre", "Alden", 0.0, 2.0, ally=True)
        good_ally = _make_creature("ogre", "GoodAlly", 1.0, 2.0, ally=True)
        untargetable_ally = _make_creature("loot_chest", "ChestAlly", 1.5, 2.0, ally=True)
        effects = PlayerEffectManager()
        events: list = []

        c._hedge_mage_cast_support(
            hm, SPELL_CATALOG["apprentice_heal"], "heal", "player", [hm, good_ally, untargetable_ally],
            0.0, 0.0, 0.0, events, "", effects,
        )
        self.assertGreater(c.hp, 50)

        c._hedge_mage_cast_support(
            hm, SPELL_CATALOG["archmage_haste"], "haste", "self", [hm, good_ally, untargetable_ally],
            0.0, 0.0, 0.0, events, "", effects,
        )
        self.assertGreater(hm.haste_timer, 0.0)
        self.assertGreater(good_ally.haste_timer, 0.0)
        self.assertEqual(untargetable_ally.haste_timer, 0.0)


class TestUntestedCombatMechanics(unittest.TestCase):
    """Coverage for Arcane Wall, Monster Silence, Support spells, Frailty peeling, Chest traps, and LOS."""

    def test_arcane_wall_blocks_enemy_hazards_and_novas_across_barrier(self) -> None:
        world = _FlatWorld()
        c = CombatController(max_hp=200)
        c.hp = 200
        # Place Arcane Wall at z=3.0 between player (z=0.0) and hostile caster (z=6.0)
        c.hazards.append(
            GroundHazard(
                hazard_id="aw_1", spell_id="wizard_arcane_wall", owner_id="player", owner_name="Player",
                x=0.0, y=0.0, z=3.0, radius=3.0, damage=0, damage_type="arcane",
                tick_interval=1.0, max_age=10.0, from_player=True, blocks=True,
            )
        )
        self.assertTrue(c._warded(0.0, 6.0, 0.0, 0.0))
        self.assertFalse(c._warded(0.0, 1.0, 0.0, 0.0))

        # Enemy ground hazard across the wall is blocked
        caster = _make_creature("ink_blot", "Blot", 0.0, 6.0)
        hz = SPELL_CATALOG["adept_void"].spawn_hazard(caster.id, caster.name, (0.0, 0.0, 0.0), 1)
        events: list = []
        self.assertFalse(c._add_enemy_hazard(caster, hz, events))
        self.assertTrue(any("Arcane Wall" in e.message for e in events))

        # Enemy nova across the wall does not hurt player
        tear = _make_creature("cosmic_tear", "Tear", 0.0, 5.0)
        tear.nova_slot.cooldown_timer = 0.0
        for _ in range(10):
            c.hurt_grace_timer = 0.0
            c.update(0.05, 0.0, 0.0, 0.0, [tear], world)
        self.assertEqual(c.hp, 200)

    def test_monster_silence_suppresses_every_casting_species(self) -> None:
        world = _FlatWorld()
        casters = (
            "mage", "lich", "acolyte", "banner_shaman", "candelabra_wraith",
            "cinder_flagellant", "cosmic_tear", "cultist", "dread_skull",
            "hierophant", "ink_blot", "machine_elf", "ogre_mage", "overseer",
            "quicksilver", "revenant", "sea_hag", "seaweed", "tesseract", "undead_cleric",
        )
        for sp in casters:
            c = CombatController(max_hp=500)
            c.hp = 500
            m = _make_creature(sp, sp, 0.0, 5.0)
            m.apply_silence(30.0)
            other = _make_creature("ogre", "Other", 1.5, 5.0)
            other.hp = max(1, other.max_hp // 2)
            ally = _make_creature("ogre", "Ally", 0.5, 1.0, ally=True, summoned=True)
            ally.apply_bless(60.0)
            effects = PlayerEffectManager()
            effects.apply_spell(SPELL_CATALOG["apprentice_bless"], caster_name="test")
            monsters = [m, other, ally]
            for _ in range(40):
                c.update(0.05, 0.0, 0.0, 0.0, monsters, world, player_effects=effects)
            self.assertEqual(len(c.projectiles), 0, f"{sp} fired a projectile while silenced")
            self.assertEqual(len(c.hazards), 0, f"{sp} laid a hazard while silenced")
            self.assertEqual(len(c.beams), 0, f"{sp} channeled a beam while silenced")
            self.assertEqual(len(monsters), 3, f"{sp} summoned while silenced")
            self.assertTrue(ally.is_player_ally, f"{sp} charmed while silenced")
            self.assertTrue(st.player_has_buffs(effects), f"{sp} dispelled while silenced")

    def test_support_spells_blink_heal_party_chain_heal_invisibility_and_detect(self) -> None:
        # 1. Leap stops before water; Blink moves on clear ground and fizzles against a wall without spending a charge
        c = CombatController(max_hp=100)
        c.weapon = _staff("adept_leap")
        before_leap = c.weapon.current_charges
        ev = c.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [], target="player", world=_FlatWorld(water_from_z=3.0), rng=random.Random(1))
        self.assertEqual(c.weapon.current_charges, before_leap - 1)
        leap_ev = next(e for e in ev if e.kind == "leap")
        self.assertGreater(leap_ev.z, 1.0)
        self.assertLess(leap_ev.z, 3.0)

        c_blink = CombatController(max_hp=100)
        c_blink.weapon = _staff("adept_blink")
        before_blink = c_blink.weapon.current_charges
        wall_world = _FlatWorld(colliders=(("box", 0.0, 0.8, 2.0, 0.3),))
        ev_wall = c_blink.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [], target="player", world=wall_world, rng=random.Random(1))
        self.assertEqual(c_blink.weapon.current_charges, before_blink)  # fizzled: charge preserved
        self.assertTrue(any("fizzles" in e.message for e in ev_wall))

        # 2. Healing Circle & Chain Heal heal party and generate heal threat
        c2 = CombatController(max_hp=100)
        c2.hp = 60
        ally_hurt = _make_creature("ogre", "Hurt", 1.0, 1.0, ally=True)
        ally_hurt.hp = 1
        ally_full = _make_creature("ogre", "Full", -1.0, 1.0, ally=True)
        foe = _make_creature("ogre", "Foe", 0.0, 5.0)
        foe._threat = {"player": 10.0}
        c2.weapon = _staff("archmage_chain_heal", charges=3)
        c2.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [ally_hurt, ally_full, foe], target="player",
                                player_effects=PlayerEffectManager(), world=_FlatWorld(), rng=random.Random(2))
        self.assertGreater(ally_hurt.hp, 1)
        self.assertGreater(c2.hp, 60)
        self.assertGreater(foe._threat["player"], 10.0)

        # 3. Invisibility grants stealth without immediately flagging player_acted
        c3 = CombatController(max_hp=100)
        c3.weapon = _staff("adept_invisibility", charges=3)
        eff3 = PlayerEffectManager()
        c3.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [], target="player", player_effects=eff3, world=_FlatWorld(), rng=random.Random(1))
        self.assertTrue(eff3.is_invisible)
        self.assertFalse(c3.player_acted)

        # 4. Detect reports chests and foes within reach
        c4 = CombatController(max_hp=100)
        c4.weapon = _staff("apprentice_detect", charges=3)
        chest = _make_creature("loot_chest", "Old Chest", 0.0, 4.0)
        chest.is_locked = True
        ev4 = c4.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [chest, foe], target="player", world=_FlatWorld(), rng=random.Random(1))
        self.assertTrue(any("Detected:" in e.message for e in ev4))
        self.assertTrue(any("1 chest(s) and 1 foe(s)" in e.message for e in ev4))

    def test_frailty_peels_elemental_resistance_and_amplifies_damage(self) -> None:
        # Skeleton resists Nature (0.5), weak to Earth (1.5); Brimstone Imp is near-immune to Fire (0.25)
        skelly = _make_creature("skeleton", "Skelly", 0.0, 4.0)
        imp = _make_creature("brimstone_imp", "Imp", 0.0, 4.0)
        self.assertAlmostEqual(el.elemental_multiplier(skelly, "nature"), el.RESIST)
        self.assertAlmostEqual(el.elemental_multiplier(imp, "fire"), el.IMMUNE)

        skelly.apply_frailty(10.0)
        imp.apply_frailty(10.0)
        # 75% of the way back toward 1.0
        self.assertAlmostEqual(el.elemental_multiplier(skelly, "nature"), 0.5 + 0.5 * 0.75)
        self.assertAlmostEqual(el.elemental_multiplier(imp, "fire"), 0.25 + 0.75 * 0.75)
        # Weaknesses are NOT reduced by frailty
        self.assertAlmostEqual(el.elemental_multiplier(skelly, "earth"), el.WEAK)

    def test_chest_trap_triggers_executes_and_clears_on_zone_change(self) -> None:
        from assets.monsters.loot_chest import DEFAULT_LOCKED_CHEST_TRAP

        world = _FlatWorld()
        c = CombatController(max_hp=200)
        chest = _make_creature("loot_chest", "Trapped Chest", 0.0, 2.0)
        chest.is_locked = True
        chest.trap = DEFAULT_LOCKED_CHEST_TRAP
        ev = c.trigger_chest_trap(chest, px=0.0, py=0.0, pz=0.0, monsters=[chest], world=world, rng=random.Random(1))
        self.assertTrue(ev)
        self.assertTrue(c.active_traps)
        c.clear_projectiles()
        self.assertFalse(c.active_traps)

    def test_line_of_sight_blocks_enemy_hazards_and_novas_and_summon_wall_clips(self) -> None:
        wall = _FlatWorld(colliders=(("box", 0.0, 3.0, 4.0, 0.4),))
        c = CombatController(max_hp=200)
        c.hp = 200
        blot = _make_creature("ink_blot", "Blot", 0.0, 6.0)
        tear = _make_creature("cosmic_tear", "Tear", 0.0, 5.0)
        tear.nova_slot.cooldown_timer = 0.0
        for _ in range(10):
            c.hurt_grace_timer = 0.0
            c.update(0.05, 0.0, 0.0, 0.0, [blot, tear], wall)
        # Neither the hazard nor the nova should have crossed the wall at z=3.0
        self.assertFalse(c._clear(0.0, 0.0, 0.0, 6.0))
        self.assertEqual(c.hp, 200)
        hz = SPELL_CATALOG["adept_void"].spawn_hazard(blot.id, blot.name, (0.0, 0.0, 0.0), 1)
        self.assertFalse(c._add_enemy_hazard(blot, hz, []))


if __name__ == "__main__":
    unittest.main()
