"""Headless tests for the Catch Book's 2D specimen sprites (`ui/specimen_icons.py`): no window or GPU needed."""
from __future__ import annotations

import unittest

import numpy as np


class _Model:
    name = "cube"
    vertices = ()


class _Ent:
    """Minimal stand-in for an Ursina entity (position / rotation / scale / color / model / children)."""

    def __init__(self, pos=(0, 0, 0), scale=(1, 1, 1), rot=(0, 0, 0), color=(1.0, 0.0, 0.0, 1.0), model=True, enabled=True):
        self.position, self.rotation, self.scale, self.color = pos, rot, scale, color
        self.model = _Model() if model else None
        self.enabled = enabled
        self.children: list[_Ent] = []


class SpecimenIconTests(unittest.TestCase):
    def test_collects_nested_boxes_and_skips_disabled_or_invisible(self) -> None:
        from ui.specimen_icons import collect_boxes

        holder = _Ent(model=False)
        body = _Ent(scale=(2, 1, 1))
        body.children.append(_Ent(pos=(1, 0, 0), scale=(0.5, 0.5, 0.5)))
        holder.children += [body, _Ent(enabled=False), _Ent(color=(1, 1, 1, 0.0)), _Ent(model=False)]
        boxes = collect_boxes(holder)
        self.assertEqual(len(boxes), 2)  # the body and its child only (a bare container does not count either)
        corners, rgba = boxes[0]
        self.assertEqual(corners.shape, (8, 3))
        self.assertEqual(rgba, (255, 0, 0, 255))
        # child is positioned in the (scaled) parent space: x = 1 * parent scale 2
        self.assertAlmostEqual(float(boxes[1][0][:, 0].mean()), 2.0, places=5)

    def test_render_icon_fits_size_and_draws_shaded_faces(self) -> None:
        from ui.specimen_icons import ICON_H, ICON_W, collect_boxes, render_icon

        holder = _Ent(model=False)
        holder.children.append(_Ent(scale=(3, 1, 1), color=(0.2, 0.7, 0.3, 1.0)))
        img = render_icon(collect_boxes(holder))
        self.assertEqual(img.size, (ICON_W, ICON_H))
        px = np.array(img)
        self.assertGreater(int((px[..., 3] > 200).sum()), 200)
        self.assertEqual(int(px[0, 0, 3]), 0)  # transparent corner
        # more than one shade => per-face lighting is applied
        self.assertGreater(len({tuple(p[:3]) for p in px.reshape(-1, 4) if p[3] > 250}), 3)

    def test_silhouette_is_one_flat_colour_and_empty_input_is_transparent(self) -> None:
        from ui.specimen_icons import SILHOUETTE_RGB, collect_boxes, render_icon

        holder = _Ent(model=False)
        holder.children.append(_Ent(scale=(2, 1, 1), rot=(0, 25, 0)))
        sil = render_icon(collect_boxes(holder), silhouette=True)
        px = np.array(sil).reshape(-1, 4)
        solid = px[px[:, 3] > 250][:, :3].astype(int)
        self.assertGreater(len(solid), 100)
        # flat cut-out: every opaque pixel is the silhouette colour (give or take resampling blur)
        self.assertLessEqual(int(np.abs(solid - np.array(SILHOUETTE_RGB)).max()), 14)
        self.assertEqual(int(np.array(render_icon([]))[..., 3].max()), 0)


if __name__ == "__main__":
    unittest.main()
