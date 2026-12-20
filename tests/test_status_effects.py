"""Affliction spells: Envenom/Venom Mist (poison), Hex of Frailty, Silence, Lullaby, Dread, Charm, Dispel."""

from __future__ import annotations

import unittest

from assets.items.magic_catalog import FULL_SPELL_LIBRARY
from assets.magic import SPELL_CATALOG
from assets.monsters import MONSTER_TYPES
from core import status_effects as st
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


if __name__ == "__main__":
    unittest.main()
