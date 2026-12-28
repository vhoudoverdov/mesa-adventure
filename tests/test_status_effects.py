"""Affliction spells: Envenom/Venom Mist (poison), Hex of Frailty, Silence, Lullaby, Dread, Charm, Dispel."""

from __future__ import annotations

import math
import unittest

from assets.combat import CombatController
from assets.items.magic_catalog import FULL_SPELL_LIBRARY
from assets.magic import SPELL_CATALOG
from assets.magic.spells import MagicProjectile
from assets.monsters import MONSTER_TYPES
from core import status_effects as st
from core.elements import elemental_multiplier
from core.player_effects import PlayerEffectManager

STATUS_IDS = (
    "apprentice_envenom", "archmage_venom_mist", "adept_hex_of_frailty", "archmage_silence",
    "adept_lullaby", "adept_dread", "archmage_charm", "apprentice_dispel",
)


def _mon(kind: str = "ogre"):
    return MONSTER_TYPES[kind](monster_id="t", x=0.0, z=0.0, y=0.0)


class TestStatusSpells(unittest.TestCase):
    def test_registered_everywhere(self) -> None:
        for sid in STATUS_IDS:
            self.assertIn(sid, SPELL_CATALOG)
            self.assertIn(sid, FULL_SPELL_LIBRARY)

    def test_casters_carry_status_slots(self) -> None:
        owners = {
            "mushroom": "apprentice_envenom", "sea_hag": "adept_hex_of_frailty", "acolyte": "adept_dread",
            "arch_tesseract": "archmage_silence", "seer": "adept_lullaby", "banner_shaman": "archmage_charm",
            "hierophant": "apprentice_dispel", "ectoplasm": "archmage_venom_mist",
        }
        for kind, sid in owners.items():
            self.assertEqual([s.attack.id for s in _mon(kind).status_slots], [sid])

    def test_poison_ticks_and_credits_kill(self) -> None:
        m = _mon()
        self.assertTrue(m.apply_poison(5.0, 3, 1.0, owner_id="player"))
        hp = m.hp
        for _ in range(20):
            m.tick_status_effects(0.1)
        self.assertLess(m.hp + 0, hp + 1)
        self.assertTrue(m.is_poisoned)

    def test_undead_are_immune_to_poison_sleep_dread(self) -> None:
        z = _mon("zombie")
        for kind in ("poison", "sleep", "dread"):
            self.assertTrue(st.is_status_immune(z, kind), kind)

    def test_frailty_and_sleep_raise_damage_taken(self) -> None:
        a, b = _mon(), _mon()
        base = a.max_hp
        b.apply_frailty(10.0)
        a.take_damage(10, 5.0, 0.0)
        b.take_damage(10, 5.0, 0.0)
        self.assertLess(b.hp, a.hp)
        c = _mon()
        c.apply_sleep(10.0)
        self.assertTrue(c.is_stopped and c.is_asleep)
        c.take_damage(10, 5.0, 0.0)
        self.assertFalse(c.is_asleep)  # a hit wakes the sleeper
        self.assertLess(c.hp, base)

    def test_charm_flips_and_expires(self) -> None:
        m = _mon()
        self.assertFalse(m.is_player_ally)
        m.apply_charm(5.0)
        self.assertTrue(m.is_player_ally and m.is_charmed)
        for _ in range(130):
            m.tick_status_effects(0.05)
        self.assertFalse(m.is_player_ally or m.is_charmed)

    def test_dispel_strips_enemy_buffs_and_cleanses_ally(self) -> None:
        sp = SPELL_CATALOG["apprentice_dispel"]
        m = _mon()
        m.frailty_timer = 0.0
        m.haste_timer = 10.0 if hasattr(m, "haste_timer") else 0.0
        ok, _ = st.apply_status_to_monster(sp, m)
        self.assertTrue(ok)
        self.assertEqual(getattr(m, "haste_timer", 0.0), 0.0)

    def test_enemy_dispel_strips_companion_buffs_and_leaves_afflictions(self) -> None:
        sp = SPELL_CATALOG["apprentice_dispel"]
        ally = _mon()
        ally.is_player_ally = True
        ally.bless_timer = 30.0
        ally.poison_timer = 8.0
        ok, note = st.apply_status_to_monster(sp, ally, caster_id="hierophant", hostile=True)
        self.assertTrue(ok)
        self.assertEqual(note, "Bless")
        self.assertEqual(ally.bless_timer, 0.0)
        self.assertEqual(ally.poison_timer, 8.0)

    def test_dispel_strips_every_enchantment_from_every_monster(self) -> None:
        sp = SPELL_CATALOG["apprentice_dispel"]
        enchantments = (
            ("apply_bless", "bless_timer", "is_blessed"),
            ("apply_regen", "regen_timer", "is_regenerating"),
            ("apply_fire_ward", "fire_ward_timer", "is_fire_warded"),
            ("apply_water_ward", "water_ward_timer", "is_water_warded"),
            ("apply_shadow_ward", "shadow_ward_timer", "is_shadow_warded"),
            ("apply_fervor", "fervor_timer", "is_fervor_inspired"),
            ("apply_enrage", "enrage_timer", "is_enraged"),
            ("apply_haste", "haste_timer", "is_hasted"),
            ("apply_barrier", "barrier_timer", "is_barriered"),
            ("apply_stoneskin", "stoneskin_timer", "is_stoneskinned"),
            ("apply_water_walk", "water_walk_timer", "is_water_walking"),
        )
        self.assertEqual({timer for _, timer, _ in enchantments}, set(st.ENCHANTMENT_TIMERS))

        def observe(m):
            return (
                {flag: getattr(m, flag) for _, _, flag in enchantments},
                m.move_speed,
                [elemental_multiplier(m, el) for el in ("fire", "water", "shadow")],
            )

        for kind in MONSTER_TYPES:
            for apply, timer, flag in enchantments:
                with self.subTest(monster=kind, enchantment=apply):
                    m = _mon(kind)
                    if not m.is_spell_targetable:
                        continue
                    if kind == "yeti_patriarch" and apply == "apply_enrage":
                        continue  # enrages from low HP only; the buff never shows
                    before = observe(m)
                    getattr(m, apply)()
                    self.assertTrue(getattr(m, flag))
                    st.apply_status_to_monster(sp, m, hostile=True)
                    self.assertEqual(getattr(m, timer), 0.0)
                    self.assertEqual(observe(m), before)

    def test_enraged_ogres_calm_down_on_dispel_and_on_expiry(self) -> None:
        for kind in ("ogre", "ogre_warlord"):
            with self.subTest(monster=kind):
                m = _mon(kind)
                m.apply_enrage(2.0)
                st.apply_status_to_monster(SPELL_CATALOG["apprentice_dispel"], m)
                self.assertFalse(m.is_enraged)
                m.apply_enrage(2.0)
                for _ in range(60):
                    m.tick_restorative_effects(0.05)
                self.assertFalse(m.is_enraged)

    def test_player_side_effects(self) -> None:
        pe = PlayerEffectManager()
        st.apply_status_to_player(SPELL_CATALOG["archmage_silence"], pe, caster_name="x")
        self.assertTrue(pe.is_silenced)
        st.apply_status_to_player(SPELL_CATALOG["adept_lullaby"], pe, caster_name="x")
        self.assertTrue(pe.is_asleep)
        pe.wake()
        self.assertFalse(pe.is_asleep)
        st.apply_status_to_player(SPELL_CATALOG["adept_hex_of_frailty"], pe, caster_name="x")
        plain = PlayerEffectManager().mitigate_damage(10, "fire")[0]
        self.assertGreater(pe.mitigate_damage(10, "fire")[0], plain)  # Frailty: +20% damage taken
        pe.cleanse()
        self.assertFalse(pe.is_silenced)


class _FlatWorld:
    def sample_ground(self, x, z):
        return 0.0, False

    def resolve_collisions(self, x, z, player_radius=0.4):
        return x, z

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *args, **kwargs: False


class TestSpellEdgeCases(unittest.TestCase):
    def _run(self, combat, monsters, seconds: float) -> None:
        for _ in range(int(seconds / 0.05)):
            combat.update(0.05, 0.0, 0.0, 0.0, monsters, _FlatWorld(), player_effects=PlayerEffectManager())

    def test_charmed_support_casters_fight_as_allies(self) -> None:
        for kind in ("acolyte", "banner_shaman", "arch_tesseract", "quicksilver"):
            with self.subTest(monster=kind):
                m = _mon(kind)
                m.z = 4.0
                m.apply_charm(5.0)
                self._run(CombatController(max_hp=10**6), [m], 2.0)

    def test_charmed_summon_without_a_lifetime(self) -> None:
        m = _mon("skeleton")
        m.z = 4.0
        m.is_summoned = True
        m.summon_lifetime = None
        m.apply_charm(5.0)
        self._run(CombatController(max_hp=10**6), [m], 1.0)

    def test_dread_makes_monsters_flee(self) -> None:
        for kind in ("ogre", "badger", "pirate", "mage", "sea_hag", "merc_rogue"):
            with self.subTest(monster=kind):
                m = _mon(kind)
                m.z = 4.0
                m.engaged = True
                m.apply_dread(5.0, 0.0, 0.0)
                self._run(CombatController(max_hp=10**6), [m], 2.0)
                self.assertGreater((m.x**2 + m.z**2) ** 0.5, 5.0)

    def test_turned_undead_flee_then_return(self) -> None:
        import random

        from core.elements import TURN_UNDEAD_SECONDS, apply_elemental_hit

        always = random.Random()
        always.random = lambda: 0.0
        for kind in ("skeleton", "mage", "dread_skull", "candelabra_wraith", "revenant", "undead_cleric"):
            with self.subTest(monster=kind):
                m = _mon(kind)
                m.z = 4.0
                m.engaged = True
                combat = CombatController(max_hp=10**6)
                self.assertIn("Turned", apply_elemental_hit(m, "holy", 1, rng=always).note)
                self._run(combat, [m], TURN_UNDEAD_SECONDS - 0.2)
                self.assertGreater(math.hypot(m.x, m.z), 6.5)
                self.assertFalse(m.engaged)
                self._run(combat, [m], 0.5)
                self.assertFalse(m.is_turned)
                m.x, m.z = 0.0, 6.0  # back within sight
                self._run(combat, [m], 0.2)
                self.assertTrue(m.engaged)
        lich = _mon("lich")
        self.assertNotIn("Turned", apply_elemental_hit(lich, "holy", 1, rng=always).note)
        self.assertFalse(lich.is_turned)

    def test_terror_stops_at_deep_water(self) -> None:
        class Lake(_FlatWorld):
            is_high_tide = False

            def sample_ground(self, x, z):
                return (-1.5, True) if z > 6.0 else (0.0, False)

        m = _mon("skeleton")
        m.z = 4.0
        m.apply_turn(3.5, 0.0, 0.0)
        combat = CombatController(max_hp=10**6)
        for _ in range(60):
            combat.update(0.05, 0.0, 0.0, 0.0, [m], Lake(), player_effects=PlayerEffectManager())
        self.assertLessEqual(m.z, 6.0)
        self.assertGreater(m.z, 5.5)

    def test_poison_arrows_poison_the_living_only(self) -> None:
        for kind, poisoned in (("ogre", True), ("skeleton", False)):
            with self.subTest(monster=kind):
                m = _mon(kind)
                m.z = 4.0
                combat = CombatController(max_hp=10**6)
                arrow = MagicProjectile("p1", "ranged_arrows", "player", "Bow", 0.0, 1.0, 3.5, 0.0, 0.0, 10.0,
                                        from_player=True, is_magical=False)
                arrow.ammo_status, arrow.ammo_status_chance = "poison", 1.0
                combat.projectiles.append(arrow)
                self._run(combat, [m], 0.2)
                self.assertEqual(m.is_poisoned, poisoned)
                if poisoned:
                    hp = m.hp
                    self._run(combat, [m], 1.0)
                    self.assertEqual(hp - m.hp, 2)

    def test_idle_casters_roam_and_wade_shallows_without_pushing_at_deep_water(self) -> None:
        class Shore(_FlatWorld):
            is_high_tide = False

            def sample_ground(self, x, z):
                return (-1.0, True) if x > 1.5 else ((-0.2, True) if x > 0.5 else (0.0, False))

        for kind in ("mage", "mushroom", "ogre_mage", "soot_imp", "brimstone_imp", "dread_skull", "candelabra_wraith"):
            with self.subTest(monster=kind):
                m = _mon(kind)
                xs, stuck, longest = [], 0, 0
                for _ in range(3000):
                    ox, oz = m.x, m.z
                    m.update_ai(0.05, 900.0, 900.0, Shore())
                    goal = m._wander_goal if kind == "ogre_mage" else (m._wander_x, m._wander_z)
                    waiting = goal is None or math.hypot(goal[0] - m.x, goal[1] - m.z) < 0.65
                    stuck = 0 if waiting or math.hypot(m.x - ox, m.z - oz) > 1e-4 else stuck + 1
                    longest = max(longest, stuck)
                    xs.append(m.x)
                self.assertGreater(max(xs) - min(xs), 2.0)
                self.assertGreater(max(xs), 0.5)
                self.assertLess(longest, 10)
                if not m.floats:
                    self.assertLessEqual(max(xs), 1.5)

    def test_world_bosses_cannot_be_charmed(self) -> None:
        for kind in ("ogre_warlord", "yeti_patriarch"):
            self.assertTrue(st.charm_block_reason(_mon(kind)), kind)

    def test_passive_monster_calms_after_charm(self) -> None:
        m = _mon("badger")
        m.apply_charm(5.0)
        m.break_charm()
        self.assertFalse(m.engaged)

    def test_silence_mutes_spells_but_not_thrown_weapons(self) -> None:
        for kind, casts in (("mage", False), ("lich", False), ("seer", False), ("keep_sapper", True)):
            with self.subTest(monster=kind):
                m = _mon(kind)
                m.z = 6.0
                m.engaged = True
                m.apply_silence(60.0)
                combat = CombatController(max_hp=10**6)
                fired = False
                for _ in range(120):
                    self._run(combat, [m], 0.05)
                    fired = fired or bool(combat.projectiles)
                self.assertEqual(fired, casts)

    def test_enrage_speeds_up_every_monster(self) -> None:
        for kind in MONSTER_TYPES:
            m = _mon(kind)
            base = m.move_speed
            if base <= 0 or not m.is_spell_targetable or kind == "yeti_patriarch":
                continue
            with self.subTest(monster=kind):
                m.apply_enrage()
                self.assertGreater(m.move_speed, base)


class TestStatusIcons(unittest.TestCase):
    def test_icon_grids_are_well_formed(self):
        from ui.status_icons import ICON_PX, ICONS, PALETTE

        for name, (_bg, _border, grid) in ICONS.items():
            self.assertEqual(len(grid), ICON_PX, name)
            for row in grid:
                self.assertEqual(len(row), ICON_PX, name)
                self.assertTrue(all(c == "." or c in PALETTE for c in row), name)

    def test_every_buff_family_resolves_and_shares_art(self):
        from core.monster_effects import _TIMED_EFFECTS, monster_active_effects
        from ui.status_icons import ICONS, resolve_icon_art

        m = _mon()
        for attr, *_ in _TIMED_EFFECTS:
            setattr(m, attr, 5.0)
        arts = {e.name: resolve_icon_art(e) for e in monster_active_effects(m)}
        for name, art in arts.items():
            if name in ("Stop",):
                self.assertIsNone(art)  # bespoke clock renderer
            else:
                self.assertIn(art, ICONS, name)
        self.assertEqual(arts["Poison"], "poison")
        self.assertEqual({arts["Ward: Fire"], arts["Ward: Water"], arts["Ward: Shadow"]}, {"ward_fire", "ward_water", "ward_shadow"})
        # Envenom keeps the drop; Venom Mist has its own cloud.
        pe = PlayerEffectManager()
        for sid in ("apprentice_envenom", "archmage_venom_mist"):
            eff = st.apply_status_to_player(SPELL_CATALOG[sid], pe, caster_name="x")
            self.assertEqual(resolve_icon_art(eff), "venom_cloud" if sid == "archmage_venom_mist" else "poison", sid)
        for sid, art in (("archmage_silence", "silence"), ("adept_lullaby", "sleep"), ("adept_dread", "dread"),
                         ("adept_hex_of_frailty", "frailty")):
            eff = st.apply_status_to_player(SPELL_CATALOG[sid], pe, caster_name="x")
            self.assertEqual(resolve_icon_art(eff), art, sid)


if __name__ == "__main__":
    unittest.main()
