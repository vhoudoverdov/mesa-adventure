"""Ursina 3D visuals for Herbalism: 5 distinct blocky botanical shapes + sporadic world herb nodes."""
from __future__ import annotations

import math

import numpy as np
from panda3d.core import NodePath
from ursina import Entity, Vec3, color, destroy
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

    hid = spec.id

    # --- Distinct botanical silhouettes for standout herb species ---
    if hid == "prairie_sunflower":
        # Tall thick stalk + broad opposite leaves + giant tilted radial sunflower disc
        box((0.0, 0.44, 0.0), (0.12, 0.88, 0.12), stem_c)
        box((-0.24, 0.34, 0.04), (0.34, 0.08, 0.22), stem_c, rot=(0, 12, 18))
        box((0.24, 0.50, -0.04), (0.34, 0.08, 0.22), stem_c, rot=(0, -14, -18))
        box((0.0, 0.88, 0.08), (0.64, 0.64, 0.10), petal_c, rot=(-22, 0, 0), emissive=p_unlit, track=True)
        box((0.0, 0.88, 0.08), (0.56, 0.56, 0.11), petal_c, rot=(-22, 0, 45), emissive=p_unlit, track=True)
        box((0.0, 0.89, 0.12), (0.30, 0.30, 0.12), accent_c, rot=(-22, 0, 0), emissive=p_unlit, track=True)

    elif hid == "canyon_poppy":
        # Slender arching stem + upward-flaring 4-petal cup bowl + dark seed pod
        box((0.0, 0.10, 0.0), (0.44, 0.08, 0.18), stem_c, rot=(0, 28, 0))
        box((0.0, 0.36, 0.0), (0.07, 0.58, 0.07), stem_c, rot=(8, 0, -6))
        for ang in (0.0, 90.0, 180.0, 270.0):
            rad = math.radians(ang)
            box((math.sin(rad) * 0.18, 0.68, math.cos(rad) * 0.18), (0.26, 0.24, 0.07), petal_c, rot=(-26, ang, 0), emissive=p_unlit, track=True)
        box((0.0, 0.64, 0.0), (0.14, 0.16, 0.14), accent_c, emissive=p_unlit, track=True)

    elif hid == "black_eyed_susan":
        # Twin slender stalks with wide flat golden daisy rays & tall dark dome center
        box((0.0, 0.08, 0.0), (0.46, 0.08, 0.46), stem_c, rot=(0, 22, 0))
        for sx, sz, h, sc in ((0.0, 0.0, 0.62, 1.0), (-0.22, 0.14, 0.44, 0.72)):
            box((sx, h * 0.5, sz), (0.08, h, 0.08), stem_c)
            box((sx, h + 0.02, sz), (0.56 * sc, 0.08, 0.16 * sc), petal_c, emissive=p_unlit, track=True)
            box((sx, h + 0.02, sz), (0.16 * sc, 0.08, 0.56 * sc), petal_c, emissive=p_unlit, track=True)
            box((sx, h + 0.09, sz), (0.18 * sc, 0.18 * sc, 0.18 * sc), accent_c, rot=(0, 45, 0), emissive=p_unlit, track=True)

    elif hid in ("orange_milkweed", "swamp_milkweed"):
        # Upright leafy stalk topped with a domed umbel cluster of 6 tiny star florets
        box((0.0, 0.36, 0.0), (0.10, 0.72, 0.10), stem_c)
        for ly, ang in ((0.22, 20), (0.38, 140), (0.50, 260)):
            rad = math.radians(ang)
            box((math.sin(rad) * 0.18, ly, math.cos(rad) * 0.18), (0.12, 0.06, 0.30), stem_c, rot=(-16, ang, 0))
        for fx, fy, fz in ((0.0, 0.78, 0.0), (0.16, 0.72, 0.08), (-0.16, 0.72, 0.10), (0.10, 0.70, -0.15), (-0.12, 0.70, -0.14), (0.0, 0.66, 0.18)):
            box((fx, fy, fz), (0.14, 0.12, 0.14), petal_c, rot=(0, 30, 0), emissive=p_unlit, track=True)
        box((0.0, 0.84, 0.0), (0.10, 0.08, 0.10), accent_c, emissive=p_unlit, track=True)

    elif hid == "western_thistle":
        # Spiky bulbous purple-tufted thistle crown sitting on a thorny green cup
        box((0.0, 0.30, 0.0), (0.11, 0.60, 0.11), stem_c)
        for ang in (0, 72, 144, 216, 288):
            rad = math.radians(ang)
            box((math.sin(rad) * 0.20, 0.24, math.cos(rad) * 0.20), (0.08, 0.06, 0.34), stem_c, rot=(-25, ang, 0))
        box((0.0, 0.58, 0.0), (0.28, 0.24, 0.28), stem_c, rot=(0, 45, 0))
        for bx, bz in ((0.0, 0.0), (0.11, 0.06), (-0.11, 0.06), (0.0, -0.12)):
            box((bx, 0.76, bz), (0.12, 0.22, 0.12), petal_c, rot=(0, 22, 0), emissive=p_unlit, track=True)
        box((0.0, 0.86, 0.0), (0.16, 0.10, 0.16), accent_c, emissive=p_unlit, track=True)

    elif hid == "blue_of_the_heavens":
        # Arching alpine bluebell stalk with 3 drooping bell-shaped blossoms
        box((0.0, 0.10, 0.0), (0.42, 0.10, 0.42), stem_c, rot=(0, 30, 0))
        box((-0.06, 0.34, 0.0), (0.08, 0.56, 0.08), stem_c, rot=(0, 0, -14))
        box((0.10, 0.62, 0.0), (0.34, 0.07, 0.07), stem_c, rot=(0, 0, -24))
        for bx, by, bz in ((0.04, 0.56, 0.06), (0.18, 0.52, -0.06), (0.28, 0.44, 0.04)):
            box((bx, by, bz), (0.16, 0.20, 0.16), petal_c, rot=(0, 20, 12), emissive=p_unlit, track=True)
            box((bx, by - 0.10, bz), (0.10, 0.06, 0.10), accent_c, emissive=p_unlit, track=True)

    elif hid == "woodland_feverfew":
        # Dense branching bouquet of 6 petite white-and-gold button daisies
        box((0.0, 0.14, 0.0), (0.48, 0.22, 0.48), stem_c, rot=(0, 15, 0))
        for bx, by, bz in ((0.0, 0.58, 0.0), (0.22, 0.48, 0.12), (-0.22, 0.50, 0.10), (0.16, 0.44, -0.20), (-0.18, 0.46, -0.18), (0.04, 0.40, 0.24)):
            box((bx * 0.6, by * 0.55, bz * 0.6), (0.06, by, 0.06), stem_c)
            box((bx, by, bz), (0.20, 0.08, 0.20), petal_c, rot=(0, 45, 0), emissive=p_unlit, track=True)
            box((bx, by + 0.05, bz), (0.10, 0.08, 0.10), accent_c, emissive=p_unlit, track=True)

    elif hid == "trailing_violet_nightshade":
        # Low creeping vine arching sideways with hanging violet star blossoms & golden anthers
        box((-0.26, 0.10, 0.0), (0.46, 0.09, 0.14), stem_c, rot=(0, 12, 16))
        box((0.18, 0.22, 0.08), (0.56, 0.09, 0.12), stem_c, rot=(0, -18, -14))
        for bx, by, bz in ((-0.16, 0.22, 0.12), (0.08, 0.30, -0.08), (0.34, 0.18, 0.14)):
            box((bx, by, bz), (0.24, 0.10, 0.24), petal_c, rot=(18, 45, 0), emissive=p_unlit, track=True)
            box((bx, by + 0.06, bz), (0.08, 0.12, 0.08), accent_c, emissive=p_unlit, track=True)

    elif hid == "extinguisher_moss":
        # Plush velvety cushion mound of layered moss tufts + tiny upright spore capsules
        box((0.0, 0.12, 0.0), (0.76, 0.22, 0.72), stem_c, rot=(0, 14, 0))
        box((-0.14, 0.24, 0.10), (0.46, 0.18, 0.44), petal_c, rot=(0, 28, 0), emissive=p_unlit, track=True)
        box((0.18, 0.22, -0.10), (0.42, 0.16, 0.40), petal_c, rot=(0, -18, 0), emissive=p_unlit, track=True)
        for sx, sz in ((-0.18, 0.08), (0.04, -0.06), (0.20, 0.12), (-0.06, -0.18)):
            box((sx, 0.38, sz), (0.04, 0.18, 0.04), stem_c)
            box((sx, 0.48, sz), (0.08, 0.08, 0.08), accent_c, emissive=p_unlit, track=True)

    elif hid == "wild_clover":
        # Low ground-hugging clusters of 3-leaf shamrock trefoils + pink-white pom-pom blossom
        for cx, cz, rot_y in ((-0.20, 0.12, 10), (0.18, -0.14, 55), (0.04, 0.20, 110)):
            box((cx, 0.12, cz), (0.05, 0.22, 0.05), stem_c)
            for ang in (0, 120, 240):
                rad = math.radians(ang + rot_y)
                box((cx + math.sin(rad) * 0.10, 0.24, cz + math.cos(rad) * 0.10), (0.14, 0.05, 0.14), stem_c, rot=(0, ang + rot_y, 0))
        box((0.0, 0.26, 0.0), (0.06, 0.46, 0.06), stem_c)
        box((0.0, 0.50, 0.0), (0.20, 0.20, 0.20), petal_c, rot=(0, 45, 0), emissive=p_unlit, track=True)
        box((0.0, 0.58, 0.0), (0.12, 0.08, 0.12), accent_c, emissive=p_unlit, track=True)

    elif hid == "common_lavender":
        # Tall slender tiered purple flower wands rising from a silvery-green woody cushion
        box((0.0, 0.12, 0.0), (0.50, 0.20, 0.50), stem_c, rot=(0, 18, 0))
        for sx, sz, h, rz in ((-0.16, 0.08, 0.72, 12), (0.0, 0.0, 0.86, 0), (0.16, -0.06, 0.76, -12), (-0.06, -0.14, 0.68, 8)):
            box((sx, h * 0.45, sz), (0.06, h, 0.06), stem_c, rot=(0, 0, rz))
            for tier in (0.68, 0.82, 0.96):
                box((sx, h * tier, sz), (0.13, 0.10, 0.13), petal_c if tier < 0.95 else accent_c, rot=(0, 45, rz), emissive=p_unlit, track=True)

    elif hid == "scurvy_cress":
        # Low coastal succulent rosette of thick fleshy spoon-leaves + tiny white blossoms
        for ang in (0, 45, 90, 135, 180, 225, 270, 315):
            rad = math.radians(ang)
            box((math.sin(rad) * 0.22, 0.14, math.cos(rad) * 0.22), (0.18, 0.09, 0.28), stem_c, rot=(-16, ang, 0))
        for fx, fz in ((0.0, 0.0), (0.14, 0.10), (-0.14, -0.08)):
            box((fx, 0.28, fz), (0.12, 0.10, 0.12), petal_c, rot=(0, 30, 0), emissive=p_unlit, track=True)
        box((0.0, 0.34, 0.0), (0.08, 0.08, 0.08), accent_c, emissive=p_unlit, track=True)

    elif hid == "wild_blackberry":
        # Arching thorny bramble canes with hanging dark compound berry clusters
        box((-0.18, 0.30, 0.0), (0.12, 0.58, 0.12), stem_c, rot=(0, 0, -24))
        box((0.14, 0.44, 0.0), (0.56, 0.12, 0.14), stem_c, rot=(0, 10, -16))
        box((0.0, 0.16, 0.0), (0.54, 0.24, 0.48), stem_c, rot=(0, 20, 0))
        for bx, by, bz in ((0.18, 0.34, 0.14), (-0.12, 0.48, -0.10), (0.32, 0.30, -0.06), (0.0, 0.56, 0.06)):
            box((bx, by, bz), (0.15, 0.18, 0.15), petal_c, emissive=p_unlit, track=True)
        box((0.04, 0.46, 0.18), (0.12, 0.10, 0.12), accent_c, emissive=p_unlit, track=True)

    elif hid == "boreal_juniper":
        # Upright conical evergreen miniature bough studded with dusty-blue juniper cones
        box((0.0, 0.20, 0.0), (0.56, 0.30, 0.56), stem_c, rot=(0, 15, 0))
        box((0.0, 0.44, 0.0), (0.40, 0.28, 0.40), stem_c, rot=(0, 45, 0))
        box((0.0, 0.64, 0.0), (0.24, 0.24, 0.24), stem_c, rot=(0, 20, 0))
        for bx, by, bz in ((0.22, 0.26, 0.16), (-0.20, 0.32, -0.14), (0.14, 0.48, -0.12), (-0.12, 0.52, 0.12), (0.0, 0.72, 0.0)):
            box((bx, by, bz), (0.11, 0.11, 0.11), petal_c, emissive=p_unlit, track=True)

    elif hid == "fern_leaf_corydalis":
        # Feathery fern base with a tall upright golden tubular blossom spire in the center
        box((0.0, 0.10, 0.0), (0.26, 0.16, 0.26), stem_c)
        for ang in (0.0, 72.0, 144.0, 216.0, 288.0):
            rad = math.radians(ang)
            box((math.sin(rad) * 0.26, 0.22, math.cos(rad) * 0.26), (0.14, 0.07, 0.46), stem_c, rot=(-24, ang, 0))
        box((0.0, 0.46, 0.0), (0.08, 0.72, 0.08), stem_c)
        for ty, sc in ((0.52, 0.22), (0.68, 0.18), (0.82, 0.14)):
            box((0.0, ty, 0.0), (sc, 0.14, sc), petal_c, rot=(0, 45, 0), emissive=p_unlit, track=True)
        box((0.0, 0.90, 0.0), (0.10, 0.10, 0.10), accent_c, emissive=p_unlit, track=True)

    elif spec.shape == "bloom":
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


def _batch_herb_entity(bucket: Entity, emissive: bool = False) -> None:
    """Combine a wild herb's static cubes into 1 GPU draw call with crisp flat face normals."""
    if not bucket.children:
        return
    mesh = bucket.combine(auto_destroy=True)
    if mesh is None or not mesh.vertices:
        return
    if not emissive:
        verts = np.array([(v[0], v[1], v[2]) for v in mesh.vertices], dtype=np.float32)
        n_tris = len(verts) // 3
        if n_tris > 0:
            tris = verts[: n_tris * 3].reshape(n_tris, 3, 3)
            n = np.cross(tris[:, 2] - tris[:, 0], tris[:, 1] - tris[:, 0])
            lens = np.linalg.norm(n, axis=1, keepdims=True)
            safe = lens > 1e-6
            n = np.where(safe, n / np.where(safe, lens, 1.0), np.array([0.0, 1.0, 0.0], dtype=np.float32))
            norms_flat = np.repeat(n, 3, axis=0)
            mesh.normals = [Vec3(float(nv[0]), float(nv[1]), float(nv[2])) for nv in norms_flat]
            mesh.generate()
    bucket.shader = unlit_shader if emissive else lit_with_shadows_shader
    bucket.unlit = emissive


# One combined, flat-shaded unit-scale mesh per herb species, instanced into every wild node of that species.
# Ursina's Entity.model setter reparents a Mesh, so a Mesh can't be handed to two Entities; instead the template
# lives under a detached NodePath and each node attaches it with Panda3D's instanceTo (shared Geom, no copy).
_HERB_NODE_TEMPLATES: dict[str, NodePath] = {}


def _shared_herb_node_mesh(spec: HerbSpec) -> NodePath:
    tpl = _HERB_NODE_TEMPLATES.get(spec.id)
    if tpl is not None:
        return tpl
    builder, _ = create_herb_entity(spec, parent=None, scale=1.0, is_shiny=False)
    _batch_herb_entity(builder, emissive=(spec.rarity == "mythic"))
    holder = NodePath(f"herb_tpl_{spec.id}")
    tpl = builder.model.copyTo(holder)  # copyTo shares the underlying Geom (copy-on-write)
    destroy(builder)
    _HERB_NODE_TEMPLATES[spec.id] = tpl
    return tpl


class HerbNodeVisual:
    """1-draw-call batched in-world sporadic herb visual that hides while depleted and regrows cleanly.

    All nodes of one species share a single mesh (see ``_shared_herb_node_mesh``); only the node transform differs.
    """

    def __init__(self, node: HerbNode, parent: Entity) -> None:
        self.node = node
        self.root = Entity(
            parent=parent,
            position=(node.x, node.y, node.z),
            rotation_y=node.rot_deg,
        )
        emissive = node.spec.rarity == "mythic"
        self._herb_ent = Entity(parent=self.root, scale=node.scale)
        _shared_herb_node_mesh(node.spec).instanceTo(self._herb_ent)
        self._herb_ent.shader = unlit_shader if emissive else lit_with_shadows_shader
        self._herb_ent.unlit = emissive

    def sync(self, in_range: bool) -> None:
        vis = in_range and (not self.node.depleted)
        if self.root.enabled != vis:
            self.root.enabled = vis
