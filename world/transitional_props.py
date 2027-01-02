"""Unmarked Taiga <-> Hollow transitional sub-biome (`Spore-Draped Pinewood / Nurse-Log Glade`).

Uses its own isolated `np.random.default_rng` stream so existing biome placements never shift, batches all
geometry into the overworld's existing `34x34` static prop chunks (zero extra draw calls or lights), and
respects outpost/garden/pond clearings, gathering nodes, monsters, landmarks, and existing colliders.
"""
from __future__ import annotations

import math

import numpy as np
from ursina import Entity

from core.frontier_outposts_site import in_outpost_clearing
from core.pond_site import in_clearing as in_pond_clearing
from world.garden_fence import in_clearing as in_garden_clearing
from world.mushroom_props import emit_giant_toadstool, emit_small_mushroom, giant_shape
from world.overworld_data import (
    FAIRE_CENTER,
    FAST_TRAVEL_SPOTS,
    sample_terrain_height,
    sample_water_level,
)

Rgb = tuple[int, int, int]

# Glowing Mushroom Hollow cap/shelf accents (reused in the Taiga <-> Hollow glade)
_GLOW_CAPS: tuple[tuple[Rgb, Rgb], ...] = (
    ((74, 212, 204), (164, 248, 240)),   # bioluminescent teal
    ((168, 108, 236), (232, 188, 255)),  # spore violet
    ((96, 224, 152), (186, 252, 208)),   # lichen emerald
    ((92, 164, 244), (182, 224, 255)),   # moonlit azure
)


def populate_transitional_sub_biomes(scene) -> None:
    """Populate the unmarked Taiga <-> Hollow transitional sub-biome."""
    keep_open = _build_keep_open(scene)
    _populate_taiga_hollow_glade(scene, keep_open)


def _build_keep_open(scene) -> list[tuple[float, float, float]]:
    """Collect world points that transitional props must stay clear of."""
    pts: list[tuple[float, float, float]] = [
        (FAIRE_CENTER[0], FAIRE_CENTER[1], 24.0),
        *((spot.x, spot.z, 6.0) for spot in FAST_TRAVEL_SPOTS.values()),
        *((lm.x, lm.z, 7.5) for lm in scene.data.landmarks),
        *((h.x, h.z, 2.8) for h in scene.data.herb_nodes),
        *((o.x, o.z, 3.2) for o in scene.data.ore_deposits),
        *((m.x, m.z, 3.2) for m in scene.data.monsters),
    ]
    return pts


def _is_spot_clear(
    scene,
    x: float,
    z: float,
    *,
    keep_open: list[tuple[float, float, float]],
    planted: list[tuple[float, float]],
    min_planted_gap: float,
    min_col_gap: float = 3.2,
    max_slope: float = 0.36,
    min_above_water: float = 0.22,
) -> float | None:
    """Return terrain Y if `(x, z)` is dry, gentle, and clear of all obstacles; else `None`."""
    if in_outpost_clearing(x, z) or in_garden_clearing(x, z) or in_pond_clearing(x, z):
        return None
    y = float(sample_terrain_height(x, z))
    if y < float(sample_water_level(x, z)) + min_above_water:
        return None
    yx = float(sample_terrain_height(x + 1.0, z))
    yz = float(sample_terrain_height(x, z + 1.0))
    if math.hypot(yx - y, yz - y) > max_slope:
        return None
    if any(math.hypot(x - px, z - pz) < min_planted_gap for px, pz in planted):
        return None
    if any(math.hypot(x - cx, z - cz) < rad for cx, cz, rad in keep_open):
        return None
    if any(math.hypot(x - c.x, z - c.z) < c.radius + min_col_gap for c in scene.data.colliders):
        return None
    for b in scene.data.box_colliders:
        rad = math.hypot(b.half_x, b.half_z) + min_col_gap
        if abs(x - b.x) < rad and abs(z - b.z) < rad:
            return None
    return y


# =============================================================================
# TAIGA <-> HOLLOW: Spore-Draped Pinewood / Nurse-Log Glade
# =============================================================================

def _add_shelf_fungi(scene, x: float, y: float, z: float, sc: float, idx: int, *, trunk_r: float = 0.16) -> None:
    """Attach 3 glowing shelf-fungus brackets onto a standing trunk."""
    cap_rgb, rim_rgb = _GLOW_CAPS[idx % len(_GLOW_CAPS)]
    glow = scene._static_parent(x, z, emissive=True)
    lit = scene._static_parent(x, z, emissive=False)
    for ang_deg, h_frac, w in ((25.0, 0.34, 0.32), (145.0, 0.52, 0.26), (265.0, 0.68, 0.22)):
        ang = math.radians(ang_deg + (idx * 53) % 360)
        off = trunk_r * sc + w * 0.32 * sc
        bx = x + math.cos(ang) * off
        bz = z + math.sin(ang) * off
        by = y + h_frac * sc
        yaw = -math.degrees(ang)
        scene._box((bx, by + 0.02 * sc, bz), (w * sc, 0.055 * sc, w * 0.78 * sc), cap_rgb, rot_y=yaw, parent=lit)
        scene._box((bx, by - 0.015 * sc, bz), (w * 0.92 * sc, 0.032 * sc, w * 0.70 * sc), rim_rgb, rot_y=yaw, parent=glow, emissive=True)


def _add_nurse_log(scene, x: float, y: float, z: float, sc: float, yaw: float, idx: int) -> None:
    """Fallen mossy pine trunk sprouting tiny glowing mushrooms along its bark."""
    lit = scene._static_parent(x, z, emissive=False)
    glow = scene._static_parent(x, z, emissive=True)
    piv = Entity(parent=lit, position=(x, y - 0.06, z), rotation_y=yaw)
    length = 2.8 * sc
    rad = 0.28 * sc
    bark_a = (84, 58, 40) if idx % 2 == 0 else (72, 52, 38)
    bark_b = (62, 42, 28)
    moss_a = (56, 102, 54)
    moss_b = (74, 122, 66)
    # Main trunk + slightly narrower upper end + root stub
    scene._box((0.0, rad * 0.78, 0.0), (rad * 1.9, rad * 1.6, length), bark_a, parent=piv)
    scene._box((0.0, rad * 0.80, -length * 0.44), (rad * 2.25, rad * 1.75, 0.46 * sc), bark_b, rot_z=8.0, parent=piv)
    scene._box((0.0, rad * 0.74, length * 0.46), (rad * 1.45, rad * 1.32, 0.42 * sc), bark_b, parent=piv)
    # Moss blankets draped over the upper ridge
    scene._box((0.0, rad * 1.56, -0.35 * sc), (rad * 1.55, 0.10 * sc, length * 0.42), moss_a, parent=piv, catches_snow=True)
    scene._box((0.04 * sc, rad * 1.54, 0.55 * sc), (rad * 1.30, 0.09 * sc, length * 0.34), moss_b, parent=piv, catches_snow=True)
    # Sprouting glowing miniature mushrooms along the top ridge
    cap_rgb, _ = _GLOW_CAPS[idx % len(_GLOW_CAPS)]
    s, c = math.sin(math.radians(yaw)), math.cos(math.radians(yaw))
    for m_off, m_side, m_h, m_w in ((-0.82, 0.06, 0.24, 0.22), (-0.18, -0.08, 0.32, 0.28), (0.46, 0.05, 0.22, 0.20), (0.94, -0.04, 0.18, 0.17)):
        lx, lz = m_side * sc, m_off * sc
        mx = x + lx * c + lz * s
        mz = z - lx * s + lz * c
        my = y - 0.06 + rad * 1.56
        emit_small_mushroom(lit, glow, (mx, my, mz), m_h * sc, 0.08 * sc, m_w * sc, cap_rgb)
    # Two compact circle colliders along the log so players walk cleanly around it
    for end_s in (-0.65 * sc, 0.65 * sc):
        scene.data.add_collider(x + end_s * s, z + end_s * c, 0.42 * sc)


def _add_spore_snag(scene, x: float, y: float, z: float, sc: float, yaw: float, idx: int) -> None:
    """Dead standing pine snag colonized by glowing shelf-fungi."""
    lit = scene._static_parent(x, z, emissive=False)
    piv = Entity(parent=lit, position=(x, y - 0.08, z), rotation_y=yaw)
    bark = (86, 68, 56)
    bark_dk = (64, 50, 42)
    scene._box((0.0, 0.14 * sc, 0.0), (0.48 * sc, 0.30 * sc, 0.48 * sc), bark_dk, rot_y=24.0, parent=piv)
    scene._box((0.0, 1.05 * sc, 0.0), (0.28 * sc, 2.10 * sc, 0.28 * sc), bark, rot_z=5.0, parent=piv)
    scene._box((0.28 * sc, 1.48 * sc, 0.06 * sc), (0.64 * sc, 0.13 * sc, 0.14 * sc), bark_dk, rot_z=28.0, parent=piv, catches_snow=True)
    scene._box((-0.24 * sc, 1.18 * sc, -0.10 * sc), (0.52 * sc, 0.12 * sc, 0.12 * sc), bark, rot_z=-34.0, parent=piv)
    _add_shelf_fungi(scene, x, y, z, sc * 1.15, idx, trunk_r=0.17)
    scene.data.add_collider(x, z, 0.34 * sc)


def _add_woodcutter_stump_vignette(scene, x: float, y: float, z: float) -> None:
    """Abandoned mossy woodcutter's stump with stacked logs & glowing caps."""
    lit = scene._static_parent(x, z, emissive=False)
    glow = scene._static_parent(x, z, emissive=True)
    piv = Entity(parent=lit, position=(x, y - 0.06, z), rotation_y=22.0)
    # Broad flat-topped felled pine stump
    scene._box((0.0, 0.34, 0.0), (0.86, 0.68, 0.86), (92, 62, 42), parent=piv)
    scene._box((0.0, 0.69, 0.0), (0.76, 0.06, 0.76), (176, 144, 102), parent=piv, catches_snow=True)
    # Embedded iron hatchet blade + ash handle
    scene._box((0.08, 0.78, 0.04), (0.05, 0.22, 0.26), (118, 124, 132), rot_z=-18.0, parent=piv)
    scene._box((0.26, 0.96, 0.04), (0.54, 0.06, 0.07), (154, 114, 72), rot_z=38.0, parent=piv)
    # Small moss-draped stack of split firewood beside it
    for row, count in ((0.14, 3), (0.34, 2)):
        for k in range(count):
            ox = 1.05 + (k - (count - 1) * 0.5) * 0.24
            scene._box((ox, row, -0.20), (0.20, 0.18, 0.76), (108, 76, 48) if k % 2 == 0 else (92, 64, 40), parent=piv, catches_snow=(row > 0.2))
    # Glowing mushrooms reclaiming the stump base
    cap_rgb, _ = _GLOW_CAPS[0]
    for ox, oz, mh, mw in ((-0.54, 0.26, 0.26, 0.24), (-0.42, -0.44, 0.20, 0.18), (0.48, 0.44, 0.22, 0.20)):
        emit_small_mushroom(lit, glow, (x + ox, y, z + oz), mh, 0.07, mw, cap_rgb)
    scene.data.add_collider(x, z, 0.65)


def _populate_taiga_hollow_glade(scene, keep_open: list[tuple[float, float, float]]) -> None:
    """Spore-Draped Pinewood / Nurse-Log Glade across `X=[56..196], Z=[-54..-6]`."""
    rng = np.random.default_rng(70113)
    x_lo, x_hi = 56.0, 196.0
    z_lo, z_hi = -54.0, -6.0
    planted: list[tuple[float, float]] = []

    # 1. Overgrown woodcutter's stump vignette near the heart of the glade
    for vx, vz in ((124.0, -26.0), (118.0, -28.0), (132.0, -24.0), (110.0, -22.0)):
        vy = _is_spot_clear(scene, vx, vz, keep_open=keep_open, planted=planted, min_planted_gap=4.0, min_col_gap=4.0)
        if vy is not None:
            _add_woodcutter_stump_vignette(scene, vx, vy, vz)
            planted.append((vx, vz))
            break

    # 2. Fungal pines (north & middle belt), fading into spore snags & medium toadstools (south)
    n_trees = 0
    for _ in range(1400):
        if n_trees >= 40:
            break
        px = float(rng.uniform(x_lo, x_hi))
        pz = float(rng.uniform(z_lo, z_hi))
        py = _is_spot_clear(scene, px, pz, keep_open=keep_open, planted=planted, min_planted_gap=6.2, min_col_gap=3.8)
        if py is None:
            continue
        t_south = (z_hi - pz) / (z_hi - z_lo) + float(rng.uniform(-0.14, 0.14))
        sc = float(rng.uniform(0.85, 1.72))
        # Keep the western clearing around (60, -39) free of trees/snags without shifting later draws
        skip_tree = math.hypot(px - 60.0, pz + 39.0) < 10.0
        if t_south < 0.64:
            if not skip_tree:
                scene._add_pine(px, pz, sc=sc, snow=False, palette_idx=n_trees, tall_tiers=(sc > 1.38))
                if t_south > 0.22:
                    _add_shelf_fungi(scene, px, py, pz, sc, n_trees)
        elif t_south < 0.84 or (n_trees % 2 == 0):
            yaw = float(rng.uniform(0, 360))
            if not skip_tree:
                _add_spore_snag(scene, px, py, pz, sc * 0.92, yaw, n_trees)
        else:
            cap_rgb, spot_rgb = _GLOW_CAPS[n_trees % len(_GLOW_CAPS)]
            msc = float(rng.uniform(0.68, 1.08))
            yaw = float(rng.uniform(0, 360))
            if not skip_tree:
                lit_piv = Entity(parent=scene._static_parent(px, pz, emissive=False), position=(px, py - 0.04, pz), rotation_y=yaw)
                glow_piv = Entity(parent=scene._static_parent(px, pz, emissive=True), position=(px, py - 0.04, pz), rotation_y=yaw)
                emit_giant_toadstool(lit_piv, glow_piv, msc, cap_rgb, spot_rgb, giant_shape(n_trees))
                scene.data.add_collider(px, pz, 0.34 * msc)
        planted.append((px, pz))
        n_trees += 1

    # 3. Fallen mossy nurse logs
    n_logs = 0
    for _ in range(700):
        if n_logs >= 14:
            break
        lx = float(rng.uniform(x_lo + 4.0, x_hi - 4.0))
        lz = float(rng.uniform(z_lo + 4.0, z_hi - 6.0))
        ly = _is_spot_clear(scene, lx, lz, keep_open=keep_open, planted=planted, min_planted_gap=6.5, min_col_gap=4.2)
        if ly is None:
            continue
        _add_nurse_log(scene, lx, ly, lz, float(rng.uniform(0.88, 1.28)), float(rng.uniform(0, 360)), n_logs)
        planted.append((lx, lz))
        n_logs += 1

    # 4. Small glowing fairy-ring mushroom clusters (no colliders)
    n_rings = 0
    for _ in range(400):
        if n_rings >= 12:
            break
        fx = float(rng.uniform(x_lo + 6.0, x_hi - 6.0))
        fz = float(rng.uniform(z_lo + 2.0, z_hi - 12.0))
        fy = _is_spot_clear(scene, fx, fz, keep_open=keep_open, planted=planted, min_planted_gap=4.0, min_col_gap=2.2)
        if fy is None:
            continue
        lit = scene._static_parent(fx, fz, emissive=False)
        glow = scene._static_parent(fx, fz, emissive=True)
        cap_rgb, _ = _GLOW_CAPS[n_rings % len(_GLOW_CAPS)]
        ring_r = float(rng.uniform(0.9, 1.6))
        for j in range(5):
            a = (j / 5.0) * math.tau + float(rng.uniform(-0.25, 0.25))
            mx, mz = fx + math.cos(a) * ring_r, fz + math.sin(a) * ring_r
            my = float(sample_terrain_height(mx, mz))
            emit_small_mushroom(lit, glow, (mx, my, mz), float(rng.uniform(0.18, 0.34)), 0.08, float(rng.uniform(0.18, 0.30)), cap_rgb)
        planted.append((fx, fz))
        n_rings += 1
