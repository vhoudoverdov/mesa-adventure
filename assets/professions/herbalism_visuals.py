"""Ursina 3D visuals for Herbalism: 5 distinct blocky botanical shapes + sporadic world herb nodes."""
from __future__ import annotations

import math

from ursina import Entity, color
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.herbalism import HerbNode, HerbSpec


def create_herb_entity(
    spec: HerbSpec,
    parent: Entity | None = None,
    scale: float = 1.0,
    is_shiny: bool = False,
    silhouette: bool = False,
) -> tuple[Entity, list[Entity]]:
    """Build a crisp 3D blocky botanical model for world nodes, Catch Book, and Explorer's Guide."""
    root = Entity(parent=parent, scale=scale)
    shiny_parts: list[Entity] = []

    if silhouette:
        stem_c = color.rgb32(36, 44, 58)
        petal_c = color.rgb32(58, 68, 88)
        accent_c = color.rgb32(76, 86, 108)
        p_unlit = False
    elif is_shiny:
        stem_c = color.rgb32(*spec.stem_rgb)
        petal_c = color.rgb32(*spec.shiny_petal_rgb)
        accent_c = color.rgb32(*spec.shiny_accent_rgb)
        p_unlit = True
    else:
        stem_c = color.rgb32(*spec.stem_rgb)
        petal_c = color.rgb32(*spec.petal_rgb)
        accent_c = color.rgb32(*spec.accent_rgb)
        p_unlit = spec.rarity == "mythic"

    def box(pos, sc, col, rot=(0.0, 0.0, 0.0), emissive: bool = False, track: bool = False) -> Entity:
        e = Entity(
            parent=root,
            model="cube",
            position=pos,
            scale=sc,
            rotation=rot,
            color=col,
            shader=unlit_shader if emissive else lit_with_shadows_shader,
            unlit=emissive,
        )
        if track:
            shiny_parts.append(e)
        return e

    if spec.shape == "bloom":
        # Leafy basal rosette + central stem + 4-petal blocky flower head + contrasting center
        box((0.0, 0.08, 0.0), (0.58, 0.10, 0.22), stem_c, rot=(0, 20, 0))
        box((0.0, 0.08, 0.0), (0.22, 0.10, 0.58), stem_c, rot=(0, 20, 0))
        box((0.0, 0.36, 0.0), (0.10, 0.62, 0.10), stem_c)
        box((0.0, 0.68, 0.0), (0.48, 0.16, 0.22), petal_c, rot=(0, 0, 0), emissive=p_unlit, track=True)
        box((0.0, 0.68, 0.0), (0.22, 0.16, 0.48), petal_c, rot=(0, 0, 0), emissive=p_unlit, track=True)
        box((0.0, 0.72, 0.0), (0.20, 0.16, 0.20), accent_c, rot=(0, 45, 0), emissive=p_unlit, track=True)
        # Secondary side bud
        box((0.18, 0.34, 0.12), (0.08, 0.36, 0.08), stem_c, rot=(14, 0, -18))
        box((0.24, 0.50, 0.16), (0.22, 0.14, 0.22), petal_c, rot=(0, 30, 0), emissive=p_unlit, track=True)

    elif spec.shape == "fern":
        # Arching symmetrical fern fronds radiating from a dark root crown
        box((0.0, 0.10, 0.0), (0.28, 0.20, 0.28), stem_c)
        for ang in (0.0, 60.0, 120.0, 180.0, 240.0, 300.0):
            rad = math.radians(ang)
            fx, fz = math.sin(rad) * 0.28, math.cos(rad) * 0.28
            box((fx, 0.28, fz), (0.16, 0.08, 0.54), petal_c, rot=(-28, ang, 0), emissive=p_unlit, track=True)
            box((fx * 1.55, 0.38, fz * 1.55), (0.12, 0.07, 0.28), accent_c, rot=(-12, ang, 0), emissive=p_unlit, track=True)

    elif spec.shape == "berry":
        # Compact leafy shrub dotted with vibrant berry clusters
        box((0.0, 0.24, 0.0), (0.62, 0.46, 0.62), stem_c, rot=(0, 15, 0))
        box((0.0, 0.46, 0.0), (0.46, 0.24, 0.46), stem_c, rot=(0, -20, 0))
        for bx, by, bz in (
            (0.26, 0.34, 0.20),
            (-0.24, 0.38, 0.22),
            (0.18, 0.50, -0.20),
            (-0.22, 0.26, -0.22),
            (0.04, 0.58, 0.06),
        ):
            box((bx, by, bz), (0.14, 0.14, 0.14), petal_c, emissive=p_unlit, track=True)
        box((-0.08, 0.56, -0.10), (0.11, 0.11, 0.11), accent_c, emissive=p_unlit, track=True)

    elif spec.shape == "lotus":
        # Flat floating pad + layered star-petal marsh rosette
        box((0.0, 0.05, 0.0), (0.76, 0.08, 0.76), stem_c, rot=(0, 18, 0))
        box((0.0, 0.14, 0.0), (0.50, 0.12, 0.26), petal_c, rot=(0, 0, 0), emissive=p_unlit, track=True)
        box((0.0, 0.14, 0.0), (0.26, 0.12, 0.50), petal_c, rot=(0, 0, 0), emissive=p_unlit, track=True)
        box((0.0, 0.22, 0.0), (0.34, 0.12, 0.34), petal_c, rot=(0, 45, 0), emissive=p_unlit, track=True)
        box((0.0, 0.30, 0.0), (0.18, 0.12, 0.18), accent_c, emissive=p_unlit, track=True)

    else:  # "herb" (sprigs & aromatic flower spikes)
        box((0.0, 0.10, 0.0), (0.46, 0.16, 0.46), stem_c, rot=(0, 22, 0))
        for sx, sz, h, rz in ((-0.16, 0.08, 0.54, 14), (0.0, -0.06, 0.68, -4), (0.16, 0.06, 0.50, -16)):
            box((sx, 0.12 + h * 0.45, sz), (0.10, h, 0.10), stem_c, rot=(0, 0, rz))
            box((sx, 0.16 + h * 0.88, sz), (0.18, 0.24, 0.18), petal_c, rot=(0, 35, rz), emissive=p_unlit, track=True)
        box((0.0, 0.24, 0.16), (0.22, 0.12, 0.22), accent_c, rot=(0, 45, 0), emissive=p_unlit, track=True)

    return root, shiny_parts


class HerbNodeVisual:
    """In-world sporadic herb visual that hides while depleted and regrows cleanly."""

    def __init__(self, node: HerbNode, parent: Entity) -> None:
        self.node = node
        self.root = Entity(
            parent=parent,
            position=(node.x, node.y, node.z),
            rotation_y=node.rot_deg,
        )
        self._herb_ent, _ = create_herb_entity(node.spec, parent=self.root, scale=node.scale, is_shiny=False)

    def sync(self, in_range: bool) -> None:
        vis = in_range and (not self.node.depleted)
        if self.root.enabled != vis:
            self.root.enabled = vis
