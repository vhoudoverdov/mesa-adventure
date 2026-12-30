"""Static prehistoric flora & canopy props for the Primeval Jungle, batched into the overworld's prop chunks."""
from __future__ import annotations

import math

from world import farshore_data as far

_BARK = (86, 62, 44)
_BARK_DARK = (62, 44, 32)
_PALM_A = (128, 94, 62)
_PALM_B = (106, 76, 48)
_MOSS = (54, 114, 52)
_VINE = (44, 102, 48)
_CANOPY_DARK = (28, 86, 42)
_CANOPY_MID = (44, 116, 52)
_CANOPY_BRIGHT = (68, 146, 60)
_FERN_RGB = ((48, 132, 54), (66, 156, 62), (36, 110, 48))
_PALM_FROND_A = (54, 136, 56)
_PALM_FROND_B = (74, 158, 66)
_BUSH_DARK = (32, 94, 46)
_BUSH_MID = (48, 126, 56)
_BUSH_BRIGHT = (74, 154, 64)
_BLOSSOMS = ((232, 74, 88), (246, 168, 46), (218, 72, 156), (246, 212, 62))
_BONE_MOSS = (194, 196, 174)
_FUNGUS = (212, 156, 64)


def _place(scene, x: float, y: float, z: float, yaw: float, local, size, rgb, rot_z: float = 0.0, rot_x: float = 0.0):
    s, c = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    lx, ly, lz = local
    pos = (x + lx * c + lz * s, y + ly, z - lx * s + lz * c)
    scene._box(pos, size, rgb, rot_y=yaw, rot_z=rot_z, rot_x=rot_x)


def populate_jungle_trees(scene) -> None:
    """Build towering emergent jungle canopy trees with buttress roots, forked boughs, vines, and full crowns."""
    for i, (x, z, k, yaw) in enumerate(far.JUNGLE_TREES):
        y = float(far.terrain_height(x, z))
        _canopy_tree(scene, i, x, y, z, k, yaw)


def _canopy_tree(scene, i: int, x: float, y: float, z: float, k: float, yaw: float) -> None:
    """Emergent old-growth jungle giant: flared mossy buttresses, forked boughs, vines, and a full 8-puff crown."""
    from ursina import Entity, color
    from ursina.shaders import lit_with_shadows_shader

    from world.overworld_scene import _unit_ellipsoid_model

    parent = scene._static_parent(x, z, emissive=False)
    if getattr(parent, "_is_skip_static", False):
        return
    piv = Entity(parent=parent, position=(x, y, z), rotation_y=yaw)

    # Flared mossy buttress roots & furrowed trunk
    scene._box((0.0, 0.34 * k, 0.0), (1.42 * k, 0.68 * k, 1.42 * k), _BARK_DARK, rot_y=30.0, parent=piv)
    scene._box((0.0, 0.28 * k, 0.0), (1.74 * k, 0.50 * k, 0.66 * k), _BARK_DARK, rot_y=52.0, parent=piv)
    scene._box((0.0, 0.42 * k, 0.0), (1.28 * k, 0.46 * k, 1.28 * k), _MOSS, rot_y=15.0, parent=piv)
    scene._box((0.0, 2.55 * k, 0.0), (0.86 * k, 4.70 * k, 0.86 * k), _BARK, parent=piv)
    scene._box((0.0, 2.45 * k, 0.0), (0.94 * k, 4.10 * k, 0.32 * k), _BARK_DARK, parent=piv)

    # Forked upper boughs + hanging liana vines
    for byaw, tilt, base_y, length, bark in (
        (85, 50, 3.8, 1.9, _BARK),
        (260, 48, 4.0, 1.8, _BARK_DARK),
        (10, 42, 4.2, 1.7, _BARK_DARK),
        (185, 54, 3.6, 1.6, _BARK),
    ):
        end = scene._bone_beam(piv, (0.0, base_y * k, 0.0), byaw, tilt, length * k, 0.32 * k, bark)
        vine_len = (1.8 + ((i + byaw) % 3) * 0.55) * k
        scene._box(
            (end[0] * 0.92, end[1] - vine_len * 0.5, end[2] * 0.92),
            (0.08 * k, vine_len, 0.08 * k),
            _VINE,
            parent=piv,
        )

    # Full, lush 8-puff faceted ellipsoid canopy crown
    ell_8_4 = _unit_ellipsoid_model(segs=8, rings=4)
    ell_7_4 = _unit_ellipsoid_model(segs=7, rings=4)
    for model, pos, size, rgb in (
        (ell_8_4, (0.00, 5.10, 0.00), (1.92, 1.24, 1.84), _CANOPY_MID),
        (ell_7_4, (1.55, 4.72, 0.52), (1.38, 0.94, 1.32), _CANOPY_DARK),
        (ell_7_4, (-1.52, 4.92, -0.58), (1.34, 0.94, 1.28), _CANOPY_DARK),
        (ell_7_4, (-0.46, 4.58, 1.38), (1.22, 0.84, 1.18), _CANOPY_MID),
        (ell_7_4, (0.58, 4.86, -1.44), (1.22, 0.86, 1.16), _CANOPY_DARK),
        (ell_7_4, (0.64, 6.02, 0.36), (1.32, 0.90, 1.26), _CANOPY_BRIGHT),
        (ell_7_4, (-0.70, 6.20, -0.24), (1.14, 0.80, 1.08), _CANOPY_MID),
        (ell_7_4, (0.06, 6.82, 0.06), (0.90, 0.64, 0.86), _CANOPY_BRIGHT),
    ):
        Entity(
            parent=piv,
            model=model,
            position=(pos[0] * k, pos[1] * k, pos[2] * k),
            scale=(size[0] * k, size[1] * k, size[2] * k),
            color=color.rgb32(*rgb),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )


def jungle_palm(scene, i: int, x: float, y: float, z: float, k: float, yaw: float) -> None:
    """Curved prehistoric palm tree with ringed trunk, coconuts, and a full 7-frond arched crown attached at the top."""
    from ursina import Entity

    parent = scene._static_parent(x, z, emissive=False)
    if getattr(parent, "_is_skip_static", False):
        return
    piv = Entity(parent=parent, position=(x, y, z), rotation_y=yaw)

    lean_deg = 10.0 + (i % 4) * 2.5
    cur_y = 0.0
    cur_z = 0.0
    for seg in range(5):
        h_seg = 0.88 * k
        tilt = lean_deg * (0.45 + seg * 0.20)
        rad = math.radians(tilt)
        seg_w = (0.40 - seg * 0.032) * k
        scene._box(
            (0.0, cur_y + h_seg * 0.5, cur_z + math.sin(rad) * h_seg * 0.4),
            (seg_w, h_seg * 1.08, seg_w),
            _PALM_A if seg % 2 == 0 else _PALM_B,
            rot_x=tilt,
            parent=piv,
        )
        scene._box(
            (0.0, cur_y + h_seg * 0.84, cur_z + math.sin(rad) * h_seg * 0.72),
            (seg_w + 0.05 * k, 0.10 * k, seg_w + 0.05 * k),
            _BARK_DARK,
            rot_x=tilt,
            rot_y=45.0,
            parent=piv,
        )
        cur_y += math.cos(rad) * h_seg
        cur_z += math.sin(rad) * h_seg

    # Crown heart & coconuts anchored directly at (0, cur_y, cur_z)
    scene._box((0.0, cur_y + 0.04 * k, cur_z), (0.34 * k, 0.26 * k, 0.34 * k), _MOSS, parent=piv)
    scene._box((0.18 * k, cur_y - 0.14 * k, cur_z + 0.14 * k), (0.22 * k, 0.22 * k, 0.22 * k), _BARK_DARK, parent=piv)
    scene._box((-0.16 * k, cur_y - 0.16 * k, cur_z - 0.10 * k), (0.20 * k, 0.20 * k, 0.20 * k), _BARK, parent=piv)

    # Seven two-segment arched tropical palm fronds anchored to the trunk top
    for fi in range(7):
        ang = fi * (360.0 / 7.0) + (i % 5) * 11.0
        rad_f = math.radians(ang)
        fx = math.sin(rad_f) * 1.22 * k
        fz = math.cos(rad_f) * 1.22 * k
        f_col = _PALM_FROND_A if fi % 2 == 0 else _PALM_FROND_B
        scene._box(
            (fx * 0.46, cur_y + 0.18 * k, cur_z + fz * 0.46),
            (0.46 * k, 0.10 * k, 1.30 * k),
            f_col,
            rot_x=14.0,
            rot_y=ang,
            parent=piv,
        )
        scene._box(
            (fx * 1.06, cur_y - 0.10 * k, cur_z + fz * 1.06),
            (0.32 * k, 0.08 * k, 0.96 * k),
            _PALM_FROND_B if fi % 2 == 0 else _PALM_FROND_A,
            rot_x=40.0,
            rot_y=ang,
            parent=piv,
        )


def tree_fern(scene, i: int, x: float, y: float, z: float, k: float, yaw: float) -> None:
    """Jurassic tree fern: slender mossy trunk crowned with two lush tiers of curved tapered fern blades."""
    from ursina import Entity, color
    from ursina.shaders import lit_with_shadows_shader

    from world.overworld_scene import _unit_grass_blade_model

    parent = scene._static_parent(x, z, emissive=False)
    if getattr(parent, "_is_skip_static", False):
        return
    piv = Entity(parent=parent, position=(x, y, z), rotation_y=yaw)
    h = 1.65 * k
    scene._box((0.0, h * 0.5, 0.0), (0.28 * k, h, 0.28 * k), _BARK_DARK, parent=piv)
    scene._box((0.0, 0.20 * k, 0.0), (0.44 * k, 0.40 * k, 0.44 * k), _MOSS, parent=piv)

    blade = _unit_grass_blade_model()
    # Two staggered tiers of curved drooping fronds (tapered, airy, distinct from palms)
    for tier, (count, lift_y, blade_h, spread, rot_off) in enumerate(
        ((7, h - 0.08 * k, 1.45 * k, 0.22 * k, 0.0), (5, h + 0.06 * k, 1.05 * k, 0.14 * k, 36.0))
    ):
        for f in range(count):
            ang = f * (360.0 / count) + rot_off + (i % 3) * 13.0
            rad = math.radians(ang)
            Entity(
                parent=piv,
                model=blade,
                position=(math.sin(rad) * spread, lift_y, math.cos(rad) * spread),
                scale=(0.24 * k, blade_h * 0.72, blade_h * 1.18),
                rotation=(24.0 + tier * -10.0, ang, 0.0),
                color=color.rgb32(*_FERN_RGB[(i + f + tier) % 3]),
                shader=lit_with_shadows_shader,
                double_sided=True,
            )


def cycad(scene, i: int, x: float, y: float, z: float, k: float, yaw: float) -> None:
    """Low ground bromeliad & fern rosette: mossy cushion, arching curved blades, and a vivid tropical flower core."""
    from ursina import Entity, color
    from ursina.shaders import lit_with_shadows_shader

    from world.overworld_scene import _unit_ellipsoid_model, _unit_grass_blade_model

    parent = scene._static_parent(x, z, emissive=False)
    if getattr(parent, "_is_skip_static", False):
        return
    piv = Entity(parent=parent, position=(x, y, z), rotation_y=yaw)

    # Low mossy hummock (no palm-like trunk!)
    ell = _unit_ellipsoid_model(segs=7, rings=4)
    Entity(
        parent=piv,
        model=ell,
        position=(0.0, 0.18 * k, 0.0),
        scale=(0.56 * k, 0.26 * k, 0.56 * k),
        color=color.rgb32(*_BUSH_DARK),
        shader=lit_with_shadows_shader,
        double_sided=True,
    )
    # Bright tropical bromeliad rosette in the heart
    blossom_rgb = _BLOSSOMS[i % len(_BLOSSOMS)]
    Entity(
        parent=piv,
        model=ell,
        position=(0.0, 0.42 * k, 0.0),
        scale=(0.22 * k, 0.24 * k, 0.22 * k),
        color=color.rgb32(*blossom_rgb),
        shader=lit_with_shadows_shader,
        double_sided=True,
    )
    # Two rings of curved, tapered arching fern blades
    blade = _unit_grass_blade_model()
    for ring, (count, r_off, h_sc, tilt, w_sc) in enumerate(
        ((8, 0.16 * k, 0.96 * k, 22.0, 0.20 * k), (6, 0.08 * k, 0.78 * k, 8.0, 0.16 * k))
    ):
        for f in range(count):
            ang = f * (360.0 / count) + ring * 25.0 + (i % 4) * 9.0
            rad = math.radians(ang)
            Entity(
                parent=piv,
                model=blade,
                position=(math.sin(rad) * r_off, 0.14 * k, math.cos(rad) * r_off),
                scale=(w_sc, h_sc, h_sc * 1.05),
                rotation=(tilt, ang, 0.0),
                color=color.rgb32(*_FERN_RGB[(i + f + ring) % 3]),
                shader=lit_with_shadows_shader,
                double_sided=True,
            )


def mossy_log(scene, i: int, x: float, y: float, z: float, k: float, yaw: float) -> None:
    """Fallen ancient jungle log draped in emerald moss and golden shelf fungi."""
    length = 4.2 * k
    _place(scene, x, y, z, yaw, (0.0, 0.34 * k, 0.0), (0.76 * k, 0.68 * k, length), _BARK_DARK)
    _place(scene, x, y, z, yaw, (0.0, 0.66 * k, 0.2 * k), (0.64 * k, 0.14 * k, length * 0.72), _MOSS)
    for j, off in enumerate((-1.1, 0.3, 1.3)):
        side = 1.0 if (i + j) % 2 == 0 else -1.0
        _place(scene, x, y, z, yaw, (side * 0.44 * k, 0.42 * k, off * k), (0.28 * k, 0.08 * k, 0.34 * k), _FUNGUS)


def jungle_bones(scene, i: int, x: float, y: float, z: float, k: float, yaw: float) -> None:
    """Half-buried, moss-draped prehistoric dinosaur ribcage."""
    _place(scene, x, y, z, yaw, (0.0, 0.14 * k, 0.0), (0.26 * k, 0.22 * k, 3.8 * k), _BONE_MOSS)
    for j in range(5):
        off = (j - 2) * 0.68 * k
        tall = (1.75 - 0.18 * abs(j - 2)) * k
        for side in (-1.0, 1.0):
            _place(scene, x, y, z, yaw, (side * 0.62 * k, 0.44 * tall, off), (0.14 * k, tall, 0.14 * k), _BONE_MOSS, rot_z=side * 30.0)
    _place(scene, x, y, z, yaw, (0.0, 0.26 * k, 0.2 * k), (0.85 * k, 0.28 * k, 1.8 * k), _MOSS)


def jungle_fern(scene, i: int, x: float, y: float, z: float, k: float, yaw: float) -> None:
    """Dense emerald ground fern clump using the shared grass blade mesh."""
    from ursina import Entity, color
    from ursina.shaders import lit_with_shadows_shader

    from world.overworld_scene import _unit_grass_blade_model

    parent = scene._static_parent(x, z)
    if getattr(parent, "_is_skip_static", False):
        return
    blade = _unit_grass_blade_model()
    s, c = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    clump = ((0.0, 0.0, 0.92), (0.18, 0.10, 0.74), (-0.16, -0.12, 0.80), (0.08, -0.20, 0.68), (-0.10, 0.18, 0.76))
    for b, (ox, oz, h) in enumerate(clump):
        lx, lz = ox * k, oz * k
        Entity(
            parent=parent,
            model=blade,
            position=(x + lx * c + lz * s, y, z - lx * s + lz * c),
            scale=(0.14 * k, h * k, h * k * 0.72),
            rotation=(0.0, yaw + b * 72.0, 0.0),
            color=color.rgb32(*_FERN_RGB[(i + b) % 3]),
            shader=lit_with_shadows_shader,
            double_sided=True,
        )


JUNGLE_BUILDERS = {
    "jungle_palm": jungle_palm,
    "tree_fern": tree_fern,
    "cycad": cycad,
    "mossy_log": mossy_log,
    "jungle_bones": jungle_bones,
    "jungle_fern": jungle_fern,
}
