"""Fire spells: instant Ember Bolt and Fireball, and the burning ground of Flame Field and Flame Wall."""
from __future__ import annotations

import random
import unittest

from assets.combat.controller import CombatController
from assets.items.catalog import make_inventory_item
from assets.magic import SPELL_CATALOG
from assets.monsters import BrimstoneImp, CandelabraWraith, CinderFlagellant, Skeleton
from assets.weapons.base import weapon_from_inventory_item


class _FlatWorld:
    def resolve_collisions(self, x, z, player_radius=0.45):
        return x, z

    def sample_ground(self, x, z):
        return 0.0, False


def _caster(spell_id: str) -> CombatController:
    staff = make_inventory_item("ivory_stave_of_dying_stars", rng=random.Random(7))
    staff.spell_id, staff.charges, staff.max_charges = spell_id, 6, 6
    ctrl = CombatController()
    ctrl.set_equipped_weapon(weapon_from_inventory_item(staff))
    return ctrl


def _cast(ctrl: CombatController, target, monsters) -> list:
    return ctrl.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, monsters, target=target, rng=random.Random(3))


def _tick(ctrl: CombatController, monsters, seconds: float, px: float = 0.0, pz: float = 0.0) -> list:
    """Advance only the projectile and hazard simulation: monsters hold still."""
    events: list = []
    for m in monsters:
        m.update_ai = lambda *a, **k: 0
        m.try_cast_spell = m.try_cast_ground_hazard = lambda *a, **k: []
    for _ in range(int(seconds / 0.05)):
        events.extend(ctrl.update(0.05, px, 0.0, pz, monsters, _FlatWorld()))
    return events


class TestFireSpells(unittest.TestCase):
    def test_no_fire_spell_leaves_a_burn_behind(self):
        for sid in ("apprentice_ember_bolt", "adept_fireball"):
            spell = SPELL_CATALOG[sid]
            self.assertEqual((spell.element, spell.school, spell.buff_duration), ("fire", "projectile", 0.0))

    def test_fireball_hits_the_target_and_splashes_bystanders_once(self):
        ctrl = _caster("adept_fireball")
        target, near, far = Skeleton("t", 0.0, 6.0), Skeleton("n", 1.5, 6.0), Skeleton("f", 6.0, 6.0)
        mobs = [target, near, far]
        for m in mobs:
            m.hp_bonus = 0
        before = [m.hp for m in mobs]
        _cast(ctrl, target, mobs)
        events = _tick(ctrl, mobs, 1.5)
        self.assertGreaterEqual(before[0] - target.hp, 4)
        self.assertEqual(before[1] - near.hp, 2)
        self.assertEqual(far.hp, before[2])
        self.assertTrue(any(e.kind == "explosion" for e in events))

    def test_flame_wall_runs_across_the_line_of_sight_and_burns_only_those_inside(self):
        ctrl = _caster("wizard_flame_wall")
        inside, beside, behind = Skeleton("in", 0.0, 6.0), Skeleton("side", 3.0, 6.0), Skeleton("back", 0.0, 8.0)
        mobs = [inside, beside, behind]
        before = [m.hp for m in mobs]
        _cast(ctrl, inside, mobs)
        self.assertEqual(len(ctrl.hazards), 1)
        _tick(ctrl, mobs, 0.1)
        self.assertLess(inside.hp, before[0])
        self.assertLess(beside.hp, before[1])
        self.assertEqual(behind.hp, before[2])

    def test_flame_wall_burns_on_entry_then_once_per_interval(self):
        ctrl = _caster("wizard_flame_wall")
        anchor, walker = Skeleton("a", 0.0, 6.0), Skeleton("w", 0.0, 9.0)
        _cast(ctrl, anchor, [anchor, walker])
        anchor.x = 20.0
        _tick(ctrl, [walker], 0.4)
        start = walker.hp
        walker.z = 6.0
        _tick(ctrl, [walker], 0.1)
        first = start - walker.hp
        self.assertGreater(first, 0)
        _tick(ctrl, [walker], 0.5)
        self.assertEqual(start - walker.hp, first)
        walker.z = 9.0
        _tick(ctrl, [walker], 2.0)
        self.assertEqual(start - walker.hp, first)

    def test_flame_field_is_a_circle(self):
        hazard = SPELL_CATALOG["archmage_flame_field"].spawn_hazard("m", "Wraith", (0.0, 0.0, 0.0))
        self.assertTrue(hazard.covers(0.0, 2.7))
        self.assertFalse(hazard.covers(2.2, 2.2))

    def test_enemy_casters_use_the_fire_spells(self):
        self.assertEqual(BrimstoneImp("i", 0.0, 0.0).spell_slot.attack.id, "apprentice_ember_bolt")
        zealot = CinderFlagellant("c", 0.0, 0.0)
        zealot.engaged = True
        self.assertEqual(zealot.try_cast_spell(0.05, 0.0, 0.0, 2.0), [])
        bolts = zealot.try_cast_spell(0.05, 0.0, 0.0, 8.0)
        self.assertEqual((bolts[0].spell_id, bolts[0].splash_damage), ("adept_fireball", 2))
        wraith = CandelabraWraith("w", 0.0, 0.0)
        wraith.engaged = True
        fields = wraith.try_cast_ground_hazard(0.05, 0.0, 0.0, 6.0)
        self.assertEqual(fields[0].spell_id, "archmage_flame_field")
        self.assertEqual(wraith.try_cast_ground_hazard(20.0, 0.0, 0.0, 6.0), [])


if __name__ == "__main__":
    unittest.main()
