"""Ursina 3D visuals for Mining: ore deposit outcrops, pickaxe swing animation, sparks, and 3D mineral specimens."""
from __future__ import annotations

import math

import numpy as np
from panda3d.core import NodePath
from ursina import Entity, Mesh, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.mining import DEPOSIT_TYPES, MineralSpec, MiningSession, OreDeposit


def _batch_node_parts(holder: Entity, emissive: bool = False) -> None:
    """Combine child primitives of an ore node into 1 batched GeomNode with NaN-safe flat normals."""
    if not holder.children:
        return
    mesh = holder.combine(auto_destroy=True)
    if mesh is None or not mesh.vertices:
        return
    if not emissive:
        verts = np.array([(v[0], v[1], v[2]) for v in mesh.vertices], dtype=np.float32)
        n_tris = len(verts) // 3
        tris = verts[: n_tris * 3].reshape(n_tris, 3, 3)
        n = np.cross(tris[:, 2] - tris[:, 0], tris[:, 1] - tris[:, 0])
        lens = np.linalg.norm(n, axis=1, keepdims=True)
        n = n / np.maximum(lens, 1e-6)
        norms = np.repeat(n, 3, axis=0)
        mesh.normals = [Vec3(float(nv[0]), float(nv[1]), float(nv[2])) for nv in norms]
        mesh.generate()
        holder.shader = lit_with_shadows_shader
    else:
        holder.shader = unlit_shader
        holder.unlit = True
    holder.double_sided = True


def _crystal_spire_mesh(sides: int = 6, radius: float = 0.28, body_h: float = 0.72, tip_h: float = 0.34) -> Mesh:
    """Create a fresh flat-shaded hexagonal crystal spire mesh (never shared across Entities)."""
    verts: list[Vec3] = []
    normals: list[Vec3] = []
    base = [
        Vec3(radius * math.cos(2.0 * math.pi * i / sides), 0.0, radius * math.sin(2.0 * math.pi * i / sides))
        for i in range(sides)
    ]
    mid = [Vec3(p.x * 0.92, body_h, p.z * 0.92) for p in base]
    tip = Vec3(0.0, body_h + tip_h, 0.0)

    def add_tri(a: Vec3, b: Vec3, c: Vec3) -> None:
        n = (b - a).cross(c - a)
        if n.length() < 1e-5:
            return
        n = n.normalized()
        center = (a + b + c) / 3.0
        if n.dot(Vec3(center.x, center.y - body_h * 0.4, center.z)) < 0:
            a, b, c = a, c, b
            n = -n
        verts.extend([a, b, c])
        normals.extend([n, n, n])

    for i in range(sides):
        ni = (i + 1) % sides
        add_tri(base[i], mid[i], base[ni])
        add_tri(base[ni], mid[i], mid[ni])
        add_tri(mid[i], tip, mid[ni])

    return Mesh(vertices=verts, normals=normals, mode="triangle")


def create_mineral_entity(
    spec: MineralSpec,
    parent: Entity | None = None,
    scale: float = 1.0,
    is_shiny: bool = False,
    silhouette: bool = False,
) -> tuple[Entity, list[Entity]]:
    """Build a crisp 3D blocky mineral/crystal specimen for celebrations and the Catch Book showcase."""
    root = Entity(parent=parent, scale=scale)
    shiny_parts: list[Entity] = []

    if silhouette:
        b_col = color.rgb32(46, 52, 68)
        v_col = color.rgb32(68, 76, 98)
        v_shader = lit_with_shadows_shader
        v_unlit = False
    elif is_shiny:
        b_col = color.rgb32(*spec.base_rgb)
        v_col = color.rgb32(*spec.shiny_rgb)
        v_shader = unlit_shader
        v_unlit = True
    else:
        b_col = color.rgb32(*spec.base_rgb)
        v_col = color.rgb32(*spec.vein_rgb)
        v_shader = unlit_shader if spec.shape in ("crystal", "geode", "prism") else lit_with_shadows_shader
        v_unlit = spec.shape in ("crystal", "geode", "prism")

    def box(pos, sc, col, rot=(0, 0, 0), sh=lit_with_shadows_shader, unl=False, track=False) -> Entity:
        e = Entity(
            parent=root,
            model="cube",
            position=pos,
            scale=sc,
            rotation=rot,
            color=col,
            shader=sh,
            unlit=unl,
        )
        if track:
            shiny_parts.append(e)
        return e

    mid = spec.id
    if mid == "bismuth_hopper":
        # Iconic stepped rainbow hopper-crystal staircase (concentric geometric tiers)
        tier_cols = (
            (b_col, v_col, v_col)
            if silhouette
            else (
                color.rgb32(198, 92, 236),
                color.rgb32(72, 224, 242),
                color.rgb32(252, 206, 84),
            )
        )
        for idx, (sc, ty) in enumerate(((0.94, -0.26), (0.72, -0.02), (0.50, 0.20), (0.30, 0.38))):
            c_t = tier_cols[idx % len(tier_cols)]
            box((0.0, ty, 0.0), (sc, 0.22, sc), c_t, rot=(0, 18 * idx, 0), sh=v_shader, unl=v_unlit, track=True)
    elif mid == "fools_pyrite":
        # Interlocking sharp cubic golden pyrite crystals jutting from dark slate
        box((0.0, -0.24, 0.0), (0.96, 0.34, 0.84), b_col, rot=(4, 10, -4))
        box((-0.14, 0.10, -0.08), (0.48, 0.48, 0.48), v_col, rot=(14, 24, 10), sh=v_shader, unl=v_unlit, track=True)
        box((0.24, 0.04, 0.14), (0.38, 0.38, 0.38), v_col, rot=(-16, -28, -12), sh=v_shader, unl=v_unlit, track=True)
        box((0.08, 0.26, -0.18), (0.30, 0.30, 0.30), v_col, rot=(22, 8, -18), sh=v_shader, unl=v_unlit, track=True)
    elif mid == "volcanic_obsidian":
        # Razor-sharp fractured glassy obsidian blades
        box((0.0, -0.30, 0.0), (0.86, 0.28, 0.72), b_col, rot=(6, 12, -4))
        box((0.0, 0.12, 0.0), (0.14, 0.92, 0.52), v_col, rot=(8, 18, -14), sh=v_shader, unl=v_unlit, track=True)
        box((-0.24, 0.02, 0.10), (0.12, 0.68, 0.38), v_col, rot=(-12, 34, 24), sh=v_shader, unl=v_unlit, track=True)
        box((0.24, -0.02, -0.10), (0.12, 0.62, 0.34), v_col, rot=(14, -22, -26), sh=v_shader, unl=v_unlit, track=True)
    elif mid == "banded_malachite":
        # Smooth botryoidal stacked green banded domes
        band_a = b_col
        band_b = v_col
        box((0.0, -0.22, 0.0), (0.98, 0.24, 0.86), band_a, rot=(0, 12, 0))
        box((0.0, -0.02, 0.0), (0.84, 0.20, 0.74), band_b, rot=(0, 12, 0), sh=v_shader, unl=v_unlit, track=True)
        box((0.0, 0.16, 0.0), (0.64, 0.18, 0.56), band_a, rot=(0, 12, 0))
        box((0.0, 0.32, 0.0), (0.42, 0.16, 0.38), band_b, rot=(0, 12, 0), sh=v_shader, unl=v_unlit, track=True)
    elif mid == "lapis_lazuli":
        # Deep royal-blue faceted slab inlaid with golden pyrite flecks
        box((0.0, -0.04, 0.0), (0.92, 0.56, 0.66), v_col, rot=(8, 20, -6), sh=v_shader, unl=v_unlit, track=True)
        box((0.0, 0.20, 0.0), (0.68, 0.24, 0.48), b_col, rot=(8, 20, -6))
        gold_c = color.rgb32(246, 204, 78) if not silhouette else v_col
        for fx, fy, fz in ((-0.22, 0.18, 0.24), (0.24, 0.06, -0.22), (0.06, 0.32, 0.12), (-0.16, -0.08, -0.26)):
            box((fx, fy, fz), (0.11, 0.11, 0.11), gold_c, rot=(14, 30, 10), sh=unlit_shader if not silhouette else v_shader, unl=not silhouette)
    elif mid == "boreal_jadeite":
        # Smooth polished translucent chamfered jade boulder
        box((0.0, -0.04, 0.0), (0.96, 0.54, 0.72), v_col, rot=(4, 16, -4), sh=v_shader, unl=v_unlit, track=True)
        box((0.0, 0.20, 0.0), (0.74, 0.24, 0.54), v_col, rot=(4, 16, -4), sh=v_shader, unl=v_unlit, track=True)
        box((0.0, -0.28, 0.0), (0.76, 0.18, 0.56), b_col, rot=(4, 16, -4))
    elif mid == "desert_turquoise":
        # Rounded sky-blue cabochon nodules nestled in warm sandstone matrix
        box((0.0, -0.18, 0.0), (1.02, 0.42, 0.84), b_col, rot=(4, 10, -4))
        for nx, ny, nz, sc in ((-0.20, 0.10, 0.12, 0.44), (0.22, 0.08, -0.10, 0.38), (0.02, 0.16, -0.18, 0.32)):
            box((nx, ny, nz), (sc, sc * 0.62, sc), v_col, rot=(8, 28, -8), sh=v_shader, unl=v_unlit, track=True)
    elif mid == "pharaoh_gold":
        # Stepped ancient gold bullion bars & sun-medallion cluster
        box((0.0, -0.22, 0.0), (0.96, 0.28, 0.78), b_col, rot=(0, 14, 0))
        box((-0.18, 0.04, 0.08), (0.56, 0.24, 0.32), v_col, rot=(0, 18, 0), sh=v_shader, unl=v_unlit, track=True)
        box((0.16, 0.06, -0.14), (0.52, 0.24, 0.30), v_col, rot=(0, -24, 0), sh=v_shader, unl=v_unlit, track=True)
        box((0.0, 0.26, 0.0), (0.34, 0.34, 0.12), v_col, rot=(0, 45, 0), sh=v_shader, unl=v_unlit, track=True)
    elif spec.shape == "crystal":
        # Host rock base + cluster of 5 hexagonal crystal spires
        box((0.0, -0.26, 0.0), (0.92, 0.34, 0.78), b_col, rot=(4, 14, -5))
        spires = [
            ((0.0, -0.14, 0.0), (0.95, 1.15, 0.95), (2, 10, -4)),
            ((-0.26, -0.16, 0.12), (0.72, 0.84, 0.72), (14, 35, 22)),
            ((0.28, -0.15, -0.08), (0.68, 0.90, 0.68), (-12, -20, -24)),
            ((0.06, -0.18, 0.24), (0.58, 0.66, 0.58), (24, 5, -8)),
            ((-0.14, -0.18, -0.22), (0.55, 0.62, 0.55), (-22, 18, 14)),
        ]
        for pos, sc, rot in spires:
            sp = Entity(
                parent=root,
                model=_crystal_spire_mesh(),
                position=pos,
                scale=sc,
                rotation=rot,
                color=v_col,
                shader=v_shader,
                unlit=v_unlit,
                double_sided=True,
            )
            shiny_parts.append(sp)
    elif spec.shape == "geode":
        # Split half-geode shell with glowing crystal heart
        box((0.0, 0.0, 0.16), (1.02, 0.88, 0.52), b_col, rot=(4, 0, 6))
        box((0.0, 0.0, -0.02), (0.82, 0.68, 0.30), color.rgb32(42, 36, 56), rot=(4, 0, 6))
        for cx, cy, rz, sc in (
            (0.0, -0.12, 0, 0.72),
            (-0.22, -0.08, 22, 0.54),
            (0.22, -0.06, -24, 0.56),
            (0.08, 0.10, -14, 0.48),
            (-0.14, 0.12, 18, 0.45),
        ):
            sp = Entity(
                parent=root,
                model=_crystal_spire_mesh(sides=6, radius=0.22, body_h=0.45, tip_h=0.24),
                position=(cx, cy, -0.14),
                scale=sc,
                rotation=(-72, 0, rz),
                color=v_col,
                shader=v_shader,
                unlit=v_unlit,
                double_sided=True,
            )
            shiny_parts.append(sp)
    elif spec.shape == "prism":
        # Ancient Sun-God Relic Prism: stepped golden obsidian core + floating crown shards
        box((0.0, -0.30, 0.0), (0.86, 0.24, 0.86), b_col, rot=(0, 22, 0))
        sp_main = Entity(
            parent=root,
            model=_crystal_spire_mesh(sides=6, radius=0.38, body_h=0.68, tip_h=0.46),
            position=(0.0, -0.20, 0.0),
            color=v_col,
            shader=v_shader,
            unlit=v_unlit,
            double_sided=True,
        )
        shiny_parts.append(sp_main)
        for ang_deg in (0, 90, 180, 270):
            rad = math.radians(ang_deg)
            box(
                (math.cos(rad) * 0.44, 0.12, math.sin(rad) * 0.44),
                (0.20, 0.42, 0.20),
                v_col,
                rot=(12, ang_deg, -18),
                sh=v_shader,
                unl=v_unlit,
                track=True,
            )
    elif spec.shape == "nugget":
        # Rich metallic ore nugget (gold / silver)
        box((0.0, -0.06, 0.0), (0.94, 0.62, 0.72), b_col, rot=(8, 18, -6))
        box((-0.18, 0.16, -0.14), (0.56, 0.44, 0.48), v_col, rot=(14, 32, 12), sh=v_shader, unl=v_unlit, track=True)
        box((0.24, 0.10, 0.12), (0.48, 0.42, 0.42), v_col, rot=(-10, -24, -14), sh=v_shader, unl=v_unlit, track=True)
        box((0.02, 0.28, -0.02), (0.36, 0.30, 0.34), v_col, rot=(20, 12, 8), sh=v_shader, unl=v_unlit, track=True)
        box((-0.26, -0.12, 0.22), (0.34, 0.26, 0.28), v_col, rot=(6, -15, 10), sh=v_shader, unl=v_unlit, track=True)
    else:
        # Chunky raw ore block (copper etc.) with bright protruding seams
        box((0.0, -0.04, 0.0), (0.98, 0.68, 0.80), b_col, rot=(6, 12, -8))
        box((0.22, 0.18, -0.18), (0.44, 0.38, 0.42), v_col, rot=(16, 28, -10), sh=v_shader, unl=v_unlit, track=True)
        box((-0.26, 0.08, 0.20), (0.40, 0.34, 0.36), v_col, rot=(-12, 18, 14), sh=v_shader, unl=v_unlit, track=True)
        box((0.04, -0.14, -0.32), (0.42, 0.24, 0.28), v_col, rot=(8, -20, 6), sh=v_shader, unl=v_unlit, track=True)

    return root, shiny_parts


# One combined, flat-shaded unit-scale rock mesh and vein mesh per deposit type, instanced into every deposit of that
# type (deposit.scale is applied as an entity scale). Ursina's Entity.model setter reparents a Mesh, so templates live
# under detached NodePaths and each deposit attaches them with Panda3D's instanceTo (shared Geom, no copy).
_ORE_TEMPLATES: dict[str, tuple[NodePath, NodePath]] = {}


def _template_from_group(group: Entity, emissive: bool, tag: str) -> NodePath:
    _batch_node_parts(group, emissive=emissive)
    tpl = group.model.copyTo(NodePath(tag))  # copyTo shares the underlying Geom (copy-on-write)
    destroy(group)
    return tpl


def _shared_ore_meshes(deposit_type: str) -> tuple[NodePath, NodePath]:
    cached = _ORE_TEMPLATES.get(deposit_type)
    if cached is not None:
        return cached
    info = DEPOSIT_TYPES[deposit_type]

    rock_group = Entity()
    r0 = info.rock_rgb
    r_dark = (max(20, r0[0] - 18), max(20, r0[1] - 18), max(20, r0[2] - 18))
    for pos, bsc, rot, rgb in (
        ((0.0, 0.38, 0.0), (1.28, 0.82, 1.12), (4, 12, -5), r0),
        ((0.46, 0.24, 0.22), (0.72, 0.54, 0.68), (-8, 35, 10), r_dark),
        ((-0.44, 0.22, -0.18), (0.68, 0.50, 0.64), (10, -24, -12), r_dark),
    ):
        Entity(parent=rock_group, model="cube", position=pos, scale=bsc, rotation=rot, color=color.rgb32(*rgb))
    rock_tpl = _template_from_group(rock_group, False, f"ore_rock_{deposit_type}")

    vein_group = Entity()
    if info.crystal_style in ("spire", "geode", "relic"):
        parts = (
            ((0.0, 0.62, 0.0), (0.95, 1.05, 0.95), (4, 15, -6)),
            ((0.36, 0.52, 0.18), (0.68, 0.76, 0.68), (18, 42, -26)),
            ((-0.34, 0.48, -0.14), (0.64, 0.72, 0.64), (-16, -30, 24)),
            ((0.08, 0.46, -0.34), (0.56, 0.62, 0.56), (-24, 12, -10)),
            ((-0.18, 0.42, 0.34), (0.52, 0.58, 0.52), (22, -18, 16)),
        )
        spire = True
    else:
        parts = (
            ((0.04, 0.78, 0.02), (0.46, 0.30, 0.42), (12, 24, -10)),
            ((0.52, 0.48, 0.16), (0.36, 0.32, 0.34), (18, 40, -16)),
            ((-0.48, 0.50, -0.12), (0.38, 0.28, 0.34), (-14, -22, 18)),
            ((0.12, 0.44, 0.52), (0.34, 0.26, 0.28), (22, 8, -12)),
            ((-0.16, 0.42, -0.50), (0.32, 0.26, 0.30), (-18, -15, 14)),
        )
        spire = False
    for pos, psc, rot in parts:
        # a Mesh can only have one parent, so each spire part needs its own (tiny, build-time only) mesh
        model = _crystal_spire_mesh(sides=6, radius=0.22, body_h=0.56, tip_h=0.28) if spire else "cube"
        Entity(parent=vein_group, model=model, position=pos, scale=psc, rotation=rot, color=color.white)
    vein_tpl = _template_from_group(vein_group, info.emissive_vein, f"ore_vein_{deposit_type}")

    _ORE_TEMPLATES[deposit_type] = (rock_tpl, vein_tpl)
    return rock_tpl, vein_tpl


class OreDepositNodeVisual:
    """2-draw-call batched 3D rock outcrop + glistening ore veins/crystals representing one OreDeposit.

    Geometry is shared per deposit type (``_shared_ore_meshes``); ``deposit.scale`` is a plain entity scale.
    """

    def __init__(self, deposit: OreDeposit, parent: Entity) -> None:
        self.deposit = deposit
        info = DEPOSIT_TYPES[deposit.deposit_type]
        rock_tpl, vein_tpl = _shared_ore_meshes(deposit.deposit_type)

        self.root = Entity(parent=parent, position=(deposit.x, deposit.y, deposit.z), rotation_y=deposit.rot_deg)
        body = Entity(parent=self.root, scale=deposit.scale)

        # 1. Host rock boulder cluster (shared mesh)
        self.rock_group = Entity(parent=body)
        rock_tpl.instanceTo(self.rock_group)
        self.rock_group.shader = lit_with_shadows_shader
        self.rock_group.double_sided = True

        # 2. Protruding ore veins / crystal spires (shared mesh, hidden while depleted)
        self.vein_group = Entity(parent=body)
        vein_tpl.instanceTo(self.vein_group)
        if info.emissive_vein:
            self.vein_group.shader = unlit_shader
            self.vein_group.unlit = True
        else:
            self.vein_group.shader = lit_with_shadows_shader
        self.vein_group.double_sided = True
        self._base_vein_rgb = info.vein_rgb
        self._glow_rgb = info.glow_rgb
        self._was_striking: bool = False
        self.vein_group.color = color.rgb32(*info.vein_rgb)

    def sync(self, time_s: float, is_striking_target: bool = False) -> None:
        dep = self.deposit
        show_veins = not dep.is_depleted
        if self.vein_group.enabled != show_veins:
            self.vein_group.enabled = show_veins
        if not show_veins:
            return

        if is_striking_target:
            self._was_striking = True
            pulse = 0.5 + 0.5 * math.sin(time_s * 18.0)
            self.vein_group.scale = 1.0 + 0.08 * pulse
            self.vein_group.color = color.rgb32(
                int(self._base_vein_rgb[0] * (1.0 - pulse) + 255 * pulse),
                int(self._base_vein_rgb[1] * (1.0 - pulse) + 246 * pulse),
                int(self._base_vein_rgb[2] * (1.0 - pulse) + 172 * pulse),
            )
        elif self._was_striking:
            self._was_striking = False
            self.vein_group.scale = 1.0
            self.vein_group.color = color.rgb32(*self._base_vein_rgb)


class MiningVisuals:
    """Renders the explorer's 3D pickaxe, strike sparks, and floating extracted mineral celebration."""

    def __init__(self) -> None:
        self.root = Entity(enabled=False)

        # Articulated blocky explorer pickaxe
        self.pick_pivot = Entity(parent=self.root)
        # Wooden handle
        Entity(
            parent=self.pick_pivot,
            model="cube",
            position=(0.0, 0.48, 0.0),
            scale=(0.08, 1.08, 0.08),
            color=color.rgb32(142, 92, 48),
            shader=lit_with_shadows_shader,
        )
        # Forged iron/steel curved pick head
        Entity(
            parent=self.pick_pivot,
            model="cube",
            position=(0.0, 0.98, 0.0),
            scale=(0.14, 0.14, 0.62),
            color=color.rgb32(198, 212, 228),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self.pick_pivot,
            model="cube",
            position=(0.0, 0.90, 0.34),
            scale=(0.10, 0.10, 0.24),
            rotation=(28, 0, 0),
            color=color.rgb32(226, 236, 248),
            shader=lit_with_shadows_shader,
        )
        Entity(
            parent=self.pick_pivot,
            model="cube",
            position=(0.0, 0.90, -0.34),
            scale=(0.10, 0.10, 0.24),
            rotation=(-28, 0, 0),
            color=color.rgb32(178, 192, 210),
            shader=lit_with_shadows_shader,
        )

        # Spark burst cubes when chipping or extracting
        self.sparks = [
            Entity(
                parent=self.root,
                model="cube",
                scale=0.10,
                color=color.rgb32(255, 224, 108),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            for _ in range(10)
        ]

        # Floating 3D extracted mineral showcase
        self.showcase_holder = Entity(parent=self.root, enabled=False)
        self._showcase_model: Entity | None = None
        self._showcase_key: tuple[str, bool] | None = None

    def update(self, session: MiningSession, px: float, py: float, pz: float, time_s: float) -> None:
        if not session.is_active or session.target_deposit is None:
            self.root.enabled = False
            return

        self.root.enabled = True
        dep = session.target_deposit
        rad = math.radians(session.mine_deg)
        hand_x = px + math.sin(rad) * 0.34 + math.cos(rad) * 0.26
        hand_y = py + 0.96
        hand_z = pz + math.cos(rad) * 0.34 - math.sin(rad) * 0.26

        self.pick_pivot.position = Vec3(hand_x, hand_y, hand_z)
        self.pick_pivot.rotation_y = session.mine_deg

        if session.state == MiningSession.CHIPPING:
            self.pick_pivot.enabled = True
            self.showcase_holder.enabled = False
            # Rhythmic overhead pickaxe swings striking the ore node
            cyc = (time_s * 2.6) % 1.0
            swing_x = -48.0 + 115.0 * (cyc * cyc) if cyc < 0.72 else 67.0 - 115.0 * ((cyc - 0.72) / 0.28)
            self.pick_pivot.rotation_x = swing_x
            hit_burst = 0.64 <= cyc <= 0.86
            info = DEPOSIT_TYPES[dep.deposit_type]
            for i, sp in enumerate(self.sparks):
                sp.enabled = hit_burst
                if hit_burst:
                    ang = i * (2.0 * math.pi / len(self.sparks)) + time_s * 3.0
                    t_b = (cyc - 0.64) / 0.22
                    sp.position = Vec3(
                        dep.x + math.cos(ang) * (0.25 + t_b * 0.75),
                        dep.y + 0.62 + t_b * 0.65 - t_b * t_b * 0.45,
                        dep.z + math.sin(ang) * (0.25 + t_b * 0.75),
                    )
                    sp.color = color.rgb32(*(info.glow_rgb if i % 2 == 0 else (255, 232, 132)))
        elif session.state == MiningSession.STRIKE:
            self.pick_pivot.enabled = True
            self.showcase_holder.enabled = False
            # Pickaxe raised high and quivering — ready for the finishing blow!
            self.pick_pivot.rotation_x = -62.0 + math.sin(time_s * 26.0) * 6.0
            for i, sp in enumerate(self.sparks):
                sp.enabled = True
                ang = time_s * 4.5 + i * (2.0 * math.pi / len(self.sparks))
                r = 0.75 + 0.16 * math.sin(time_s * 9.0 + i)
                sp.position = Vec3(
                    dep.x + math.cos(ang) * r,
                    dep.y + 0.75 + 0.35 * math.sin(ang * 2.0),
                    dep.z + math.sin(ang) * r,
                )
                sp.color = color.rgb32(255, 238, 108)
        elif session.state == MiningSession.EXTRACTED and session.last_result is not None:
            self.pick_pivot.enabled = False
            self.showcase_holder.enabled = True
            res = session.last_result
            key = (res.mineral.id, res.is_shiny)
            if self._showcase_key != key:
                if self._showcase_model is not None:
                    destroy(self._showcase_model)
                self._showcase_model, _ = create_mineral_entity(
                    res.mineral,
                    parent=self.showcase_holder,
                    scale=0.68,
                    is_shiny=res.is_shiny,
                )
                self._showcase_key = key

            t_pop = min(1.0, session.timer / 0.45)
            arc = math.sin(t_pop * math.pi * 0.5)
            self.showcase_holder.position = Vec3(
                dep.x,
                dep.y + 0.95 + arc * 1.15 + math.sin(time_s * 4.0) * 0.08,
                dep.z,
            )
            self.showcase_holder.rotation_y = time_s * 140.0

            for i, sp in enumerate(self.sparks):
                sp.enabled = True
                ang = time_s * 3.8 + i * (2.0 * math.pi / len(self.sparks))
                rad_s = 0.65 + 0.25 * math.sin(time_s * 6.0 + i)
                sp.position = Vec3(
                    dep.x + math.cos(ang) * rad_s,
                    self.showcase_holder.y + math.sin(ang * 1.5) * 0.35,
                    dep.z + math.sin(ang) * rad_s,
                )
                sp.color = color.rgb32(*(res.mineral.shiny_accent_rgb if res.is_shiny else res.mineral.vein_rgb))
