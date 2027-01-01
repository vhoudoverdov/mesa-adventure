"""The painted realm map (`ui/pixel_map.py`): every place is shown, names sit in their own land, and props stay sparse."""
from __future__ import annotations

import unittest

import numpy as np

from core.frontier_outposts_site import OUTPOST_SITES
from ui import pixel_map as pm
from world import farshore_data as far
from world.overworld_data import BIOME_IDS, WORLD_BOUND, WorldData, dominant_biome


class TestPixelMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.world = WorldData()
        cls.over = pm.overworld_region()
        cls.far = pm.farshore_region()

    def test_every_region_has_ground_props_and_a_name_inside_its_own_land(self) -> None:
        self.assertEqual(set(pm.OVERWORLD_LABELS), set(BIOME_IDS))
        self.assertEqual(set(pm.farshore_labels()), set(far.BIOME_IDS))
        for bid in (*BIOME_IDS, *far.BIOME_IDS):
            self.assertIn(bid, pm.GROUND)
            if bid != "crownwatch":                          # the town has houses round its castle instead
                self.assertIn(pm.PROP_GROUPS[bid][0], pm.SPRITES)
        for bid, (_text, x, z) in pm.OVERWORLD_LABELS.items():
            self.assertEqual(dominant_biome(x, z), bid)
        for bid, (_text, x, z) in pm.farshore_labels().items():
            self.assertEqual(far.biome_at(x, z), bid)

    def test_every_landmark_is_drawn_or_hidden_on_purpose(self) -> None:
        names = {lm.name for lm in self.world.landmarks}
        self.assertEqual(names, set(pm.LANDMARK_ICONS) | set(pm.HIDDEN_LANDMARKS))
        for icon in pm.LANDMARK_ICONS.values():
            self.assertIn(icon.sprite, pm.SPRITES)

    def test_sprites_only_use_known_colours(self) -> None:
        pal = pm._palette("", 0.0)
        for name, rows in {**pm.SPRITES, "fort": pm._FORT}.items():
            self.assertLessEqual(set("".join(rows)) - {"."}, set(pal), name)

    def test_play_area_is_never_drawn_as_outer_sea(self) -> None:
        for reg in (self.over, self.far):
            x0, x1 = int(pm.INSET_X) + 1, int(pm.ART_W - pm.INSET_X) - 1
            y0, y1 = int(pm.INSET_Y) + 1, int(pm.ART_H - pm.INSET_Y) - 1
            _gx, _gz, off = pm._warped_grid(reg.frame, 0.0)
            self.assertFalse(pm._outer_sea(off)[y0:y1, x0:x1].any())

    def test_places_map_to_the_right_spot(self) -> None:
        frame = self.over.frame
        self.assertEqual(frame.to_art(-WORLD_BOUND, WORLD_BOUND), (pm.INSET_X, pm.INSET_Y))
        self.assertEqual(frame.to_art(0.0, 0.0), (pm.ART_W / 2, pm.ART_H / 2))
        self.assertEqual(frame.to_art(1e6, -1e6), (pm.ART_W - pm.INSET_X, pm.ART_H - pm.INSET_Y))
        # Terrain agrees with pins: the land under each fort is the biome it guards (borders wander a little)
        for site in OUTPOST_SITES:
            ax, ay = frame.to_art(site.x, site.z)
            near = self.over.index[int(ay) - 4:int(ay) + 5, int(ax) - 4:int(ax) + 5]
            self.assertIn(BIOME_IDS.index(dominant_biome(site.x, site.z)), near)

    def test_props_are_sparse_and_clear_of_forts_and_water(self) -> None:
        reg = self.over
        forts = [reg.frame.to_art(s.x, s.z) for s in OUTPOST_SITES]
        labels = [(t, *reg.frame.to_art(x, z)) for t, x, z in pm.OVERWORLD_LABELS.values()]
        road = pm._road_mask(reg.frame, pm.supply_roads(self.world), 2)
        props = pm._place_props(reg, road, [], forts, labels)
        self.assertLessEqual(len(props), sum(g * n for s, g, n in pm.PROP_GROUPS.values()))
        self.assertEqual({p[1] for p in props}, set(BIOME_IDS) - {"crownwatch"})      # no biome is left bare
        for _sprite, region, _var, x, y in props:
            self.assertFalse(reg.water[int(y), int(x)])
            self.assertEqual(reg.ids[reg.index[int(y), int(x)]], region)
            for fx, fy in forts:
                self.assertFalse(abs(x - fx) < 18 and -20 < y - fy < 22)

    def test_painting_is_repeatable_and_full_size(self) -> None:
        a, b = pm.paint_overworld(self.world), pm.paint_overworld(self.world)
        self.assertEqual(a.size, (pm.OUT_W, pm.OUT_H))
        self.assertTrue(np.array_equal(np.asarray(a), np.asarray(b)))
        self.assertEqual(pm.paint_farshore(self.world).size, (pm.OUT_W, pm.OUT_H))

    def test_fort_sprites_differ_by_state_and_fit_every_name(self) -> None:
        def px(**kw) -> bytes:
            return pm.fort_sprite("Sporelight", kw.pop("rgb", pm.HELD_RGB), kw.pop("tier", 2), **kw).tobytes()

        looks = [px(), px(tier=3), px(travel=True), px(ruined=True), px(flip=True), px(mark_rgb=pm.INK),
                 px(rgb=pm.FIGHT_RGB), px(tier=1), px(tier=4), px(tier=5), px(tier=None)]
        self.assertEqual(len(set(looks)), len(looks))
        for site in OUTPOST_SITES:
            plate = pm.text_mask(site.name.split()[0], 3).width + 42
            self.assertLessEqual(plate, pm.FORT_W * pm.SCALE, site.name)
        self.assertLessEqual(pm.FLAG_LEFT, {s.site_id for s in OUTPOST_SITES})

    def test_region_biome_at_art_resolves_land_and_ignores_outer_sea(self) -> None:
        frame = self.over.frame
        for bid, (_text, x, z) in pm.OVERWORLD_LABELS.items():
            ax, ay = frame.to_art(x, z)
            self.assertEqual(pm.region_biome_at_art(self.over, ax, ay), bid)
        # Corners and out-of-bounds pixels lie in the outer sea / border frame
        self.assertIsNone(pm.region_biome_at_art(self.over, 0.0, 0.0))
        self.assertIsNone(pm.region_biome_at_art(self.over, pm.ART_W - 1.0, pm.ART_H - 1.0))
        self.assertIsNone(pm.region_biome_at_art(self.over, -5.0, 50.0))
        self.assertIsNone(pm.region_biome_at_art(self.over, pm.ART_W + 5.0, 50.0))


if __name__ == "__main__":
    unittest.main()
