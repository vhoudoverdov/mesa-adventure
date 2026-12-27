"""The Frost / Earth / Shadow / Arcane spell lines and the support spells (`assets/magic/arsenal.py`)."""
from __future__ import annotations

import unittest

from assets.magic import SPELL_CATALOG
from assets.magic.arsenal import ARSENAL
from assets.monsters import Skeleton, Yeti
from assets.monsters.loadouts import LOADOUTS
from core.player_effects import PlayerEffectManager
from tests.test_fire_spells import _cast, _caster, _FlatWorld, _tick


class TestElementLines(unittest.TestCase):
    def test_every_line_casts_and_hurts(self):
        lines = {
            "frost": ("apprentice_ice_shard", "adept_frost_burst", "archmage_frost_field", "wizard_ice_wall"),
            "earth": ("apprentice_stone_shard", "adept_boulder", "archmage_quake", "wizard_spike_wall"),
            "shadow": ("apprentice_shadow_bolt", "adept_shadow_burst", "archmage_umbral_field", "wizard_shadow_wall"),
            "arcane": ("adept_arcane_burst", "archmage_arcane_field"),
        }
        for element, ids in lines.items():
            for sid in ids:
                with self.subTest(spell=sid):
                    self.assertEqual(SPELL_CATALOG[sid].element, element)
                    ctrl, foe = _caster(sid), Skeleton("s", 0.0, 6.0)
                    before = foe.hp
                    _cast(ctrl, foe, [foe])
                    _tick(ctrl, [foe], 1.5)
                    self.assertLess(foe.hp, before)

    def test_every_loadout_names_a_spell_that_lists_that_species(self):
        for species, entries in LOADOUTS.items():
            for spell_id, _charges in entries:
                self.assertIn(species, SPELL_CATALOG[spell_id].casters, spell_id)

    def test_loadout_caster_spends_its_charges(self):
        yeti = Yeti("y", 0.0, 0.0)
        yeti.engaged = True
        fired = sum(len(yeti.try_cast_loadout(5.0, 0.0, 0.0, 8.0)[0]) for _ in range(6))
        self.assertEqual(fired, 2)

    def test_umbral_field_delays_damage_until_warmup_elapses(self):
        spell = SPELL_CATALOG["archmage_umbral_field"]
        self.assertEqual(spell.aura_style, "umbral_field")
        self.assertGreater(spell.warmup, 0.0)

        # Enemy-cast Umbral Field: standing in it during warmup deals 0 damage, then ticks after warmup
        ctrl = _caster("apprentice_ember_bolt")
        ctrl.hp = ctrl.max_hp = 30
        hz = spell.spawn_hazard("boss", "Last Dweller", (0.0, 0.0, 0.0))
        ctrl.hazards.append(hz)
        _tick(ctrl, [], spell.warmup - 0.15, px=0.0, pz=0.0)
        self.assertEqual(ctrl.hp, 30)
        _tick(ctrl, [], 0.35, px=0.0, pz=0.0)
        self.assertLess(ctrl.hp, 30)

        # Player-cast Umbral Field also respects warmup before hurting monsters
        pctrl, foe = _caster("archmage_umbral_field"), Skeleton("s", 0.0, 6.0)
        before = foe.hp
        _cast(pctrl, foe, [foe])
        _tick(pctrl, [foe], spell.warmup - 0.15)
        self.assertEqual(foe.hp, before)
        _tick(pctrl, [foe], 0.35)
        self.assertLess(foe.hp, before)


class TestArcaneWall(unittest.TestCase):
    def test_it_stops_enemy_magic_and_hurts_nothing(self):
        ctrl, foe = _caster("wizard_arcane_wall"), Skeleton("s", 0.0, 8.0)
        _cast(ctrl, foe, [foe])
        wall = ctrl.hazards[-1]
        self.assertTrue(wall.blocks)
        self.assertAlmostEqual(wall.z, 2.5)
        bolt = SPELL_CATALOG["apprentice_ember_bolt"].cast("s", "s", (0.0, 1.2, 6.0), (0.0, 1.0, 0.0))[0]
        ctrl.projectiles.append(bolt)
        hp, foe_hp = ctrl.hp, foe.hp
        _tick(ctrl, [foe], 1.5)
        self.assertFalse(bolt.alive)
        self.assertEqual((ctrl.hp, foe.hp), (hp, foe_hp))
        self.assertTrue(wall.crosses(0.0, 6.0, 0.0, 0.0))
        self.assertFalse(wall.crosses(9.0, 6.0, 9.0, 0.0))


class TestSupportSpells(unittest.TestCase):
    def _self_cast(self, sid, monsters=None, effects=None, ctrl=None):
        ctrl = ctrl or _caster(sid)
        effects = effects if effects is not None else PlayerEffectManager()
        events = ctrl.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, monsters or [], target="player",
                                           player_effects=effects, world=_FlatWorld())
        return ctrl, effects, events

    def test_party_and_chain_heals_mend_the_player_and_companions(self):
        for sid in ("adept_healing_circle", "archmage_chain_heal"):
            with self.subTest(spell=sid):
                ally = Skeleton("a", 1.0, 1.0)
                ally.is_player_ally, ally.hp = True, 1
                ctrl = _caster(sid)
                ctrl.hp = 1
                self._self_cast(sid, [ally], ctrl=ctrl)
                self.assertGreater(ctrl.hp, 1)
                self.assertGreater(ally.hp, 1)

    def test_life_drain_heals_by_the_damage_dealt(self):
        ctrl, foe = _caster("adept_life_drain"), Skeleton("s", 0.0, 6.0)
        ctrl.hp, before = 1, foe.hp
        _cast(ctrl, foe, [foe])
        _tick(ctrl, [foe], 1.5)
        self.assertEqual(ctrl.hp - 1, before - foe.hp)

    def test_barrier_soaks_then_breaks(self):
        effects = PlayerEffectManager()
        effects.apply_spell(SPELL_CATALOG["adept_barrier"])
        self.assertEqual(effects.mitigate_damage(6, "physical")[0], 0)
        self.assertEqual(effects.mitigate_damage(6, "fire")[0], 2)
        self.assertNotIn("adept_barrier", effects.active)

    def test_stoneskin_and_new_wards(self):
        effects = PlayerEffectManager()
        effects.apply_spell(SPELL_CATALOG["adept_stoneskin"])
        self.assertEqual(effects.mitigate_damage(5, "physical")[0], 3)
        self.assertEqual(effects.mitigate_damage(5, "fire")[0], 5)
        effects.apply_spell(SPELL_CATALOG["adept_ward_lightning"])
        self.assertEqual(effects.mitigate_damage(8, "lightning")[0], 4)

    def test_blink_and_leap_report_a_destination_ahead(self):
        for sid, reach in (("adept_blink", 7.0), ("adept_leap", 10.0)):
            _, _, events = self._self_cast(sid)
            moved = [e for e in events if e.kind in ("blink", "leap")]
            self.assertAlmostEqual(moved[0].z, reach)

    def test_invisibility_survives_its_own_casting(self):
        ctrl, effects, _ = self._self_cast("adept_invisibility")
        ctrl.update(0.05, 0.0, 0.0, 0.0, [], _FlatWorld(), player_effects=effects)
        self.assertTrue(effects.is_invisible)

    def test_water_walking_and_detect(self):
        _, effects, _ = self._self_cast("apprentice_water_walking")
        self.assertTrue(effects.is_water_walking)
        _, _, events = self._self_cast("apprentice_detect", [Skeleton("s", 0.0, 5.0)])
        self.assertIn("1 foe(s)", events[-1].message)

    def test_water_walking_targeting_matches_beneficial_and_ward_rules(self):
        from core.spell_targeting import (
            is_valid_beneficial_target,
            is_valid_staff_spell_target,
            spell_requires_target_selection,
        )
        from ui.buff_bar_ui import build_mercenary_effect_manager

        ww = SPELL_CATALOG["apprentice_water_walking"]
        self.assertEqual(ww.target_type, "self_or_allies")
        self.assertTrue(spell_requires_target_selection(ww))
        self.assertTrue(ww.can_cast_on("monster", "monster"))
        self.assertFalse(ww.can_cast_on("monster", "player"))
        self.assertFalse(ww.can_cast_on("monster", "explorer"))
        self.assertTrue(ww.can_cast_on("explorer", "explorer"))
        self.assertFalse(ww.can_cast_on("explorer", "monster"))

        ally = Skeleton("ally_skel", 0.0, 3.0)
        ally.is_player_ally = True
        hostile_a = Skeleton("foe_a", 0.0, 4.0)
        hostile_b = Skeleton("foe_b", 2.0, 4.0)

        # Player / friendly caster: can target self or companion/merc/summon, never a hostile monster
        self.assertTrue(is_valid_beneficial_target(ww, "player", player_pos=(0.0, 0.0, 0.0))[0])
        self.assertTrue(is_valid_beneficial_target(ww, ally, player_pos=(0.0, 0.0, 0.0))[0])
        self.assertFalse(is_valid_beneficial_target(ww, hostile_a, player_pos=(0.0, 0.0, 0.0))[0])
        self.assertTrue(is_valid_staff_spell_target(ww, ally, player_pos=(0.0, 0.0, 0.0), facing_deg=0.0)[0])
        self.assertFalse(is_valid_staff_spell_target(ww, hostile_a, player_pos=(0.0, 0.0, 0.0), facing_deg=0.0)[0])

        # Hostile monster caster: can target itself or another hostile monster, never the player or a player ally
        self.assertTrue(is_valid_beneficial_target(ww, hostile_a, caster=hostile_a)[0])
        self.assertTrue(is_valid_beneficial_target(ww, hostile_b, caster=hostile_a)[0])
        self.assertFalse(is_valid_beneficial_target(ww, "player", caster=hostile_a)[0])
        self.assertFalse(is_valid_beneficial_target(ww, ally, caster=hostile_a)[0])

        # Casting Water Walking on a companion applies the buff, avoids wading slowdown, and appears in the buff bar
        ctrl = _caster("apprentice_water_walking")
        effects = PlayerEffectManager()
        ctrl.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [ally, hostile_a], target=ally,
                                  player_effects=effects, world=_FlatWorld())
        self.assertTrue(ally.is_water_walking)
        self.assertFalse(effects.is_water_walking)

        class _WetWorld:
            def sample_ground(self, x, z):
                return -0.34, True

        self.assertEqual(ally.water_speed_multiplier(_WetWorld(), 0.0, 0.0), 1.0)
        self.assertLess(hostile_a.water_speed_multiplier(_WetWorld(), 0.0, 0.0), 1.0)
        self.assertIn("merc_water_walking", build_mercenary_effect_manager(ally).active)

        # Casting on a hostile monster fizzles without spending a charge or buffing the foe
        charges_before = ctrl.weapon.current_charges
        ctrl.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [ally, hostile_a], target=hostile_a,
                                  player_effects=effects, world=_FlatWorld())
        self.assertEqual(ctrl.weapon.current_charges, charges_before)
        self.assertFalse(hostile_a.is_water_walking)

    def test_new_spells_sit_on_items_and_disenchant_into_pages(self):
        import random
        from types import SimpleNamespace

        from assets.items.magic_catalog import MAGIC_STAFF_SPECS, THEMED_SPELLS
        from core.spellbook import Spellbook, is_learnable, roll_pages

        themed = {p.split()[0] for v in THEMED_SPELLS.values() for p in v.split(", ")}
        self.assertTrue(set(ARSENAL) <= themed, set(ARSENAL) - themed)
        self.assertTrue({s.id for s in MAGIC_STAFF_SPECS} >= set(THEMED_SPELLS))
        for sid in filter(is_learnable, ARSENAL):
            gear = SimpleNamespace(spell_id=sid, roll_quality=0.0)
            book = Spellbook()
            book.page_misses[sid] = 50  # bad-luck protection guarantees the page
            self.assertEqual(roll_pages([gear], book, random.Random(1))[0], [sid])

    def test_arsenal_is_in_the_catalog(self):
        self.assertTrue(set(ARSENAL) <= set(SPELL_CATALOG))


if __name__ == "__main__":
    unittest.main()
