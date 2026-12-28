"""Headless tests for the War Table rules, AI and pixel art (`core/war_table.py`, `ui/war_table_art.py`)."""
from __future__ import annotations

import unittest

from core.card_catalog import CARD_CATALOG
from core.fort_garrison import TROOP_BY_ID
from core.frontier_outposts_site import OUTPOST_SITES
from core.war_table import (
    DIFFICULTIES,
    GARRISON,
    GARRISON_CLASSES,
    KEEP_CELLS,
    MAX_ROUNDS,
    MAX_STRENGTH,
    RAIDER_CLASSES,
    RAIDERS,
    SPECIES_CLASS,
    ArmyEntry,
    WarTableAI,
    WarTableBattle,
    army_points,
    garrison_army,
    practice_battle,
)


def _battle(ours: list[str], foes: list[str], tier: int = 1) -> WarTableBattle:
    b = WarTableBattle([ArmyEntry(k, k, GARRISON_CLASSES[k]) for k in ours],
                       [ArmyEntry(k, k, RAIDER_CLASSES[SPECIES_CLASS[k]]) for k in foes], tier=tier)
    b.forest.clear()
    return b


class TestWarTableRules(unittest.TestCase):
    def test_every_troop_and_raider_species_has_a_class(self) -> None:
        self.assertEqual(set(TROOP_BY_ID) | {"hero"}, set(GARRISON_CLASSES))
        species = {s for site in OUTPOST_SITES for band in site.garrison_bands for s in band.species}
        self.assertEqual(species - set(SPECIES_CLASS), set())
        self.assertEqual(set(SPECIES_CLASS) - set(CARD_CATALOG), set())
        self.assertLessEqual(set(SPECIES_CLASS.values()), set(RAIDER_CLASSES))

    def test_armies_scale_and_fill_with_volunteers(self) -> None:
        self.assertEqual([e.kind for e in garrison_army({}, ("A", "B"))], ["hero", "hero", "militia", "militia", "militia"])
        big = garrison_army({"shieldwall": 12, "captain": 1}, ("A", "B"))
        self.assertEqual(len(big), 10)
        self.assertIn("captain", [e.kind for e in big])
        sizes = [army_points([ArmyEntry(u.kind, u.name, u.cls) for u in
                              practice_battle("badlands_pass", tier=3, troops={"militia": 4}, difficulty=d).alive(RAIDERS)])
                 for d in DIFFICULTIES]
        self.assertEqual(sizes, sorted(sizes))
        for site in OUTPOST_SITES:                      # no one-note armies, whatever band the region sends
            for serial in range(8):
                foes = practice_battle(site.site_id, tier=3, troops={"militia": 4}, serial=serial).alive(RAIDERS)
                self.assertGreaterEqual(len({u.cls.class_id for u in foes}), 3)
        self.assertLess(sizes[0], sizes[-1])

    def test_facing_decides_damage_and_preview_is_exact(self) -> None:
        b = _battle(["militia"], ["orc"])
        a, d = b.units
        d.cell, d.facing = (5, 3), 2                    # faces west
        got = {name: b.preview_attack(a, d, cell=cell, steps=0) for name, cell in
               (("front", (4, 3)), ("flank", (5, 2)), ("rear", (6, 3)))}
        self.assertEqual([p.angle for p in got.values()], ["front", "flank", "rear"])
        self.assertLess(got["front"].damage, got["flank"].damage)
        self.assertLess(got["flank"].damage, got["rear"].damage)
        self.assertEqual(got["rear"].counter, 0)
        a.cell = (4, 3)
        pv = b.preview_attack(a, d)
        self.assertTrue(b.attack(a.uid, d.uid))
        self.assertEqual((MAX_STRENGTH - d.strength, d.cls.nerve - d.nerve, MAX_STRENGTH - a.strength),
                         (pv.damage, pv.nerve_loss, pv.counter))

    def test_moving_stops_in_front_of_an_enemy_and_can_be_undone(self) -> None:
        b = _battle(["outrider"], ["orc"])
        u, e = b.units
        u.cell, e.cell, e.facing = (3, 3), (6, 3), 2
        cells = b.reachable(u)
        self.assertIn((5, 3), cells)
        self.assertNotIn(e.cell, cells)
        self.assertTrue(all((5, 3) not in p[:-1] for p in cells.values()))
        self.assertTrue(b.move(u.uid, (5, 3)))
        self.assertEqual(b.ready(), [u])
        self.assertTrue(b.undo_move())
        self.assertEqual((u.cell, b.active), ((3, 3), -1))
        # A charge after 2+ squares hits harder than standing still
        self.assertGreater(b.preview_attack(u, e, cell=(5, 3), steps=2).damage, b.preview_attack(u, e, cell=(5, 3), steps=0).damage)

    def test_shooting_rules(self) -> None:
        b = _battle(["crossbowman", "ballista"], ["orc", "orc"])
        x, bal, o1, o2 = b.units
        x.cell, bal.cell, o1.cell, o2.cell = (3, 0), (1, 4), (6, 0), (6, 4)
        self.assertEqual(b.shot_targets(x), [o1])
        self.assertEqual(b.shot_targets(bal), [o2])
        self.assertEqual(b.shot_targets(bal, steps=1), [])
        o1.cell = (4, 0)
        self.assertEqual(b.shot_targets(x), [])         # pinned in melee

    def test_specials(self) -> None:
        b = _battle(["medic", "militia", "sapper", "captain"], ["orc"])
        med, mil, sap, cap, orc = b.units
        med.cell, mil.cell, sap.cell, cap.cell, orc.cell = (3, 1), (3, 2), (4, 4), (3, 3), (8, 4)
        mil.strength, mil.nerve = 4, 1
        self.assertTrue(b.heal(med.uid, mil.uid))
        self.assertEqual(mil.strength, 7)
        b.side = GARRISON
        self.assertTrue(b.rally(cap.uid))
        self.assertEqual(mil.nerve, mil.cls.nerve)
        b.side = GARRISON
        self.assertTrue(b.lay_trap(sap.uid, (5, 4)))
        b.side, orc.acted = RAIDERS, False
        self.assertNotIn((4, 4), b.reachable(orc))
        self.assertTrue(b.move(orc.uid, (5, 4)))
        self.assertEqual((orc.strength, b.traps), (MAX_STRENGTH - 2, set()))

    def test_walls_block_and_break(self) -> None:
        b = _battle(["militia"], ["ogre", "orc"], tier=3)
        ogre, orc = b.units[1], b.units[2]
        wall = (2, 1)
        ogre.cell, orc.cell = (3, 1), (3, 0)
        self.assertNotIn(wall, b.reachable(ogre))
        b.side = RAIDERS
        self.assertTrue(b.batter_wall(ogre.uid, wall))
        self.assertNotIn(wall, b.walls)

    def test_endings(self) -> None:
        b = _battle(["militia"], ["orc"])
        mil, orc = b.units
        mil.cell, orc.cell = (1, 0), KEEP_CELLS[0]
        b.hold(mil.uid)
        b.hold(orc.uid)
        self.assertEqual(b.winner, RAIDERS)
        b = _battle(["militia"], ["orc"])
        for _ in range(MAX_ROUNDS):
            for _side in range(2):
                b.hold(b.ready()[0].uid)
        self.assertEqual((b.winner, b.finished), (GARRISON, True))
        self.assertFalse(b.hold(0))


class TestWarTableAI(unittest.TestCase):
    def test_ai_finishes_every_region_with_sane_state_and_is_deterministic(self) -> None:
        troops = {"militia": 2, "crossbowman": 2, "medic": 1, "sapper": 1}
        for i, site in enumerate(OUTPOST_SITES):
            b = practice_battle(site.site_id, tier=1 + i % 5, troops=troops, serial=i)
            while WarTableAI.step(b):
                cells = [u.cell for u in b.alive()]
                self.assertEqual(len(cells), len(set(cells)))
                self.assertFalse(set(cells) & set(b.walls))
            self.assertIn(b.winner, (GARRISON, RAIDERS))
            self.assertLessEqual(b.round, MAX_ROUNDS)
        runs = []
        for _ in range(2):
            b = practice_battle("taiga_ridge", tier=2, troops=troops, serial=7)
            WarTableAI.play_out(b)
            runs.append((b.winner, b.round, [(u.strength, u.cell) for u in b.units]))
        self.assertEqual(runs[0], runs[1])


class TestWarTableArt(unittest.TestCase):
    def test_sprites_badges_and_board(self) -> None:
        from core.card_sprites import PALETTE
        from ui.war_table_art import (CLASS_GLYPH, GARRISON_SPRITES, TILE, TOKEN, _BADGE_RGB, _GLYPHS, render_board,
                                      render_token)

        self.assertEqual(set(GARRISON_SPRITES), set(GARRISON_CLASSES))
        for k, grid in GARRISON_SPRITES.items():
            self.assertEqual({len(grid)} | {len(r) for r in grid}, {20}, k)
            self.assertLessEqual(set("".join(grid)) - {"."}, set(PALETTE), k)
        for name, g in _GLYPHS.items():
            self.assertEqual({len(g)} | {len(r) for r in g}, {7}, name)
        self.assertEqual(set(CLASS_GLYPH), set(GARRISON_CLASSES) | set(RAIDER_CLASSES))
        self.assertLessEqual(set(CLASS_GLYPH.values()), set(_BADGE_RGB))
        full = render_token("militia", "militia", garrison=True, strength=10, facing=0)
        thin = render_token("militia", "militia", garrison=True, strength=2, facing=0)
        self.assertEqual(full.shape, (TOKEN, TOKEN, 4))
        self.assertTrue((full != thin).any())
        self.assertEqual(render_board(practice_battle("cove_waypost", tier=5, troops={})).shape, (8 * TILE, 10 * TILE, 4))


if __name__ == "__main__":
    unittest.main()
