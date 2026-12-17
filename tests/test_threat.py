"""Threat / aggro: accumulation, decay, stickiness, taunt, stealth/flee purges, ally picks, nearest-first fallback."""
from __future__ import annotations

import random
import unittest
from types import SimpleNamespace

from core import threat as T


def _mon(i="m1", x=0.0, z=0.0):
    return SimpleNamespace(id=i, x=x, z=z, alive=True, removed=False, attack_range=2.0)


def _ally(i, x, z, **kw):
    return SimpleNamespace(id=i, x=x, z=z, alive=True, removed=False, **kw)


class TestThreat(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(7)

    def test_empty_table_prefers_nearest(self):
        m = _mon()
        near, far = _ally("a", 2, 0), _ally("b", 8, 0)
        for _ in range(20):
            m2 = _mon()
            self.assertIs(T.choose_party_target(m2, [near, far], 30, 30, True, 0.05, self.rng), near)

    def test_player_default_when_no_allies_close(self):
        m = _mon()
        self.assertIsNone(T.choose_party_target(m, [_ally("a", 9, 0)], 1, 0, True, 0.05, self.rng))

    def test_damage_threat_pulls_target(self):
        m = _mon()
        a = _ally("a", 3, 0)
        T.note_damage(m, "a", 500, a)
        picks = {T.choose_party_target(_clone(m), [a], 2, 0, True, 0.05, random.Random(s)) is a for s in range(30)}
        self.assertEqual(picks, {True})

    def test_stickiness_blocks_small_lead(self):
        m = _mon()
        a, b = _ally("a", 2, 0), _ally("b", 2, 0.1)
        m._tid, m._tt, m._tl = "a", 0.0, 0.0
        T.add(m, "a", 100)
        T.add(m, "b", 105)
        stays = sum(
            T.choose_party_target(_clone(m, tid="a"), [a, b], 50, 50, True, 0.05, random.Random(s)) is a
            for s in range(200)
        )
        self.assertGreater(stays, 125)  # ~70%: sticky but noise can still flip close calls

    def test_taunt_breaks_lock_and_forces_eval(self):
        m = _mon()
        a, b = _ally("a", 2, 0), _ally("b", 2, 0.1)
        m._tid, m._tt, m._tl = "a", 5.0, 5.0
        T.taunt([m], "b")
        self.assertEqual((m._tt, m._tl), (0.0, 0.0))
        self.assertIs(T.choose_party_target(m, [a, b], 50, 50, True, 0.05, self.rng), b)

    def test_decay_prunes(self):
        m = _mon()
        T.add(m, "a", 10)
        T.decay(m, 60.0)
        self.assertEqual(m._threat, {})

    def test_table_cap(self):
        m = _mon()
        for i in range(T.MAX_ENTRIES + 6):
            T.add(m, f"x{i}", 10 + i)
        self.assertLessEqual(len(m._threat), T.MAX_ENTRIES)

    def test_stealth_purges_and_untargetable(self):
        m = _mon()
        a = _ally("a", 2, 0, stealth_active=True)
        T.add(m, "a", 400)
        self.assertIsNone(T.choose_party_target(m, [a], 3, 0, True, 0.05, self.rng))
        self.assertNotIn("a", m._threat)
        T.add(m, "a", 50)
        T.forget("a", [m])
        self.assertNotIn("a", m._threat)

    def test_flee_clear_and_player_forget(self):
        m = _mon()
        T.add(m, T.PLAYER_ID, 50)
        m._tid = T.PLAYER_ID
        T.forget(T.PLAYER_ID, [m])
        self.assertEqual((m._threat, m._tid), ({}, None))
        T.add(m, "a", 5)
        T.clear(m)
        self.assertEqual(m._threat, {})

    def test_heal_threat_on_engaged_only(self):
        m1, m2 = _mon("m1"), _mon("m2")
        T.add(m1, "tank", 100)
        T.note_heal("cleric", 40, "tank", [m1, m2])
        self.assertAlmostEqual(m1._threat["cleric"], 20.0)
        self.assertNotIn("cleric", getattr(m2, "_threat", {}))

    def test_summon_shares_threat_with_owner(self):
        m = _mon()
        pet = _ally("pet", 1, 0, summoner_id="player")
        T.note_damage(m, "pet", 100, pet)
        self.assertAlmostEqual(m._threat["player"], 50.0)

    def test_dead_target_forces_reselect(self):
        m = _mon()
        a, b = _ally("a", 2, 0), _ally("b", 4, 0)
        m._tid, m._tt = "a", 99.0
        a.alive = False
        self.assertIs(T.choose_party_target(m, [a, b], 50, 50, True, 0.05, self.rng), b)

    def test_channel_freezes_target(self):
        m = _mon()
        a, b = _ally("a", 2, 0), _ally("b", 2, 0.1)
        m._tid, m._tt, m._channeling = "a", 0.0, True
        T.add(m, "b", 5000)
        self.assertIs(T.choose_party_target(m, [a, b], 50, 50, True, 0.05, self.rng), a)

    def test_rng_can_switch_or_not(self):
        a, b = _ally("a", 2, 0), _ally("b", 2, 0.1)
        results = set()
        for s in range(300):
            m = _mon()
            m._tid, m._tt, m._tl = "a", 0.0, 0.0
            T.add(m, "a", 100)
            T.add(m, "b", 130)  # near the stick threshold: noise flips close calls
            results.add(T.choose_party_target(m, [a, b], 50, 50, True, 0.05, random.Random(s)).id)
        self.assertEqual(results, {"a", "b"})

    def test_support_role_attracts_caster_bias(self):
        healer = _ally("h", 4, 0, heal_spell=object())
        melee = _ally("f", 4, 0.1)
        m = _mon()
        picks = [
            T.choose_party_target(_mon(), [healer, melee], 50, 50, True, 0.05, random.Random(s)).id for s in range(100)
        ]
        self.assertGreater(picks.count("h"), 60)

    def test_ally_enemy_pick_nearest_and_sticky(self):
        ally = _ally("a", 0, 0)
        h1 = SimpleNamespace(id="h1", x=2, z=0, alive=True, removed=False, level=1, attack_damage=2)
        h2 = SimpleNamespace(id="h2", x=9, z=0, alive=True, removed=False, level=1, attack_damage=2)
        self.assertIs(T.choose_enemy(ally, [h1, h2], 0.05, self.rng), h1)
        h1.alive = False
        self.assertIs(T.choose_enemy(ally, [h2], 0.05, self.rng), h2)
        self.assertIsNone(T.choose_enemy(ally, [], 0.05, self.rng))


def _clone(m, tid=None):
    c = SimpleNamespace(**{k: v for k, v in vars(m).items() if k != "_threat"})
    c._threat = dict(getattr(m, "_threat", {}))
    c._tid, c._tt, c._tl = tid, 0.0, 0.0
    return c


if __name__ == "__main__":
    unittest.main()


class TestDamagePartyAllyThreat(unittest.TestCase):
    def _ctl(self):
        from assets.combat.controller import CombatController
        return CombatController.__new__(CombatController)

    def _victim(self):
        v = _ally("a", 1, 0, hp=50, max_hp=50, last_hit_phased=False, name="Merc", is_player_ally=True, y=0.0)
        v.take_damage = lambda d, x, z, knockback=0.0: (d, False)
        return v

    def test_src_entity_and_id_feed_hit_back(self):
        ctl, victim, events = self._ctl(), self._victim(), []
        m = _mon("m9")
        m.is_player_ally = False
        ctl._damage_party_ally(victim, 5, "magic", "Nova", 0, 0, events, src=m)
        self.assertGreater(m._threat.get("a", 0.0), 0.0)
        m2 = _mon("m10")
        m2.is_player_ally = False
        ctl._damage_party_ally(victim, 5, "magic", "Bolt", 0, 0, events, src="m10", hostiles=[m2])
        self.assertGreater(m2._threat.get("a", 0.0), 0.0)

    def test_unknown_or_dead_source_ignored(self):
        ctl, victim, events = self._ctl(), self._victim(), []
        dead = _mon("d")
        dead.alive = False
        ctl._damage_party_ally(victim, 5, "magic", "x", 0, 0, events, src=dead)
        ctl._damage_party_ally(victim, 5, "magic", "x", 0, 0, events, src="nobody", hostiles=[])
        self.assertFalse(getattr(dead, "_threat", {}))
