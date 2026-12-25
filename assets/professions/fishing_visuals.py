"""Ursina 3D blocky fish builder and in-world fishing rod, line, bobber, splash, and leap visuals."""
from __future__ import annotations

import math

from ursina import Entity, Vec3, color, destroy
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from assets.professions.fishing import FishSpecies, FishingSession


def make_line_segments(parent: Entity, count: int = 8, width: float = 0.022, entity_cls=None) -> list[Entity]:
    """Thin cube segments that, stretched end to end, read as one continuous fishing line."""
    ent = entity_cls or Entity
    return [
        ent(parent=parent, model="cube", scale=(width, width, 0.1), color=color.rgb32(236, 244, 252), shader=unlit_shader, unlit=True)
        for _ in range(count)
    ]


def layout_line_segments(segs: list[Entity], start: Vec3, end: Vec3, sag: float = 0.24) -> None:
    """Stretch/orient each segment along a gently sagging curve from ``start`` (rod tip) to ``end`` (bobber)."""
    n = len(segs)
    pts = []
    for k in range(n + 1):
        t = k / n
        pts.append(Vec3(
            start.x + (end.x - start.x) * t,
            start.y + (end.y - start.y) * t - sag * t * (1.0 - t),
            start.z + (end.z - start.z) * t,
        ))
    for k, seg in enumerate(segs):
        a, b = pts[k], pts[k + 1]
        d = b - a
        length = d.length()
        if length < 1e-4:
            seg.enabled = False
            continue
        seg.position = (a + b) * 0.5
        seg.look_at(b)
        seg.scale_z = length + 0.012  # slight overlap hides joints between segments

def create_fish_entity(
    species: FishSpecies,
    parent: Entity | None = None,
    scale: float = 1.0,
    is_shiny: bool = False,
    silhouette: bool = False,
) -> tuple[Entity, Entity, list[Entity]]:
    """Construct a tapered, scale-textured, fin-rayed 3D Ursina fish model.

    Returns `(root_entity, tail_pivot, shiny_body_parts)` so callers can animate tail
    wiggle and iridescent shimmer smoothly every frame. All overlapping distinct-colored
    boxes maintain `>= 0.012u` face separation (zero coplanar Z-fighting).
    """
    root = Entity(parent=parent, scale=scale)
    shiny_parts: list[Entity] = []

    def _shift(rgb: tuple[int, int, int], dr: int, dg: int, db: int) -> tuple[int, int, int]:
        return (
            max(12, min(252, rgb[0] + dr)),
            max(12, min(252, rgb[1] + dg)),
            max(12, min(252, rgb[2] + db)),
        )

    if silhouette:
        body_c = (28, 34, 48)
        dorsal_c = (20, 25, 36)
        scale_hi = (36, 44, 60)
        belly_c = (22, 27, 40)
        fin_c = (38, 46, 64)
        fin_web = (31, 38, 54)
        gill_c = (15, 19, 28)
        iris_c = (46, 56, 78)
        pupil_c = (60, 72, 96)
        use_unlit = False
    elif is_shiny:
        body_c = species.shiny_body_rgb
        dorsal_c = _shift(body_c, -26, -24, -18)
        scale_hi = _shift(body_c, 22, 22, 18)
        belly_c = (248, 246, 224)
        fin_c = species.shiny_fin_rgb
        fin_web = _shift(fin_c, 20, 18, 16)
        gill_c = _shift(body_c, -44, -40, -32)
        iris_c = (255, 248, 176)
        pupil_c = (20, 24, 36)
        use_unlit = True
    else:
        body_c = species.body_rgb
        dorsal_c = _shift(body_c, -26, -24, -20)
        scale_hi = _shift(body_c, 20, 18, 14)
        belly_c = species.belly_rgb
        fin_c = species.fin_rgb
        fin_web = _shift(fin_c, 18, 16, 14)
        gill_c = _shift(body_c, -42, -38, -32)
        iris_c = (246, 214, 96)
        pupil_c = (16, 20, 30)
        use_unlit = species.rarity == "mythic"

    def box(
        pos: tuple[float, float, float],
        sc: tuple[float, float, float],
        rgb: tuple[int, int, int],
        par: Entity = root,
        emissive: bool = False,
        rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> Entity:
        sh = unlit_shader if (emissive or use_unlit) else lit_with_shadows_shader
        return Entity(
            parent=par,
            model="cube",
            position=pos,
            scale=sc,
            rotation=rot,
            color=color.rgb32(*rgb),
            shader=sh,
            unlit=(emissive or use_unlit),
        )

    if species.body_shape == "plump":
        bl, bh, bw = 1.06, 0.62, 0.34
    elif species.body_shape == "sleek":
        bl, bh, bw = 1.46, 0.38, 0.27
    elif species.body_shape == "whisker":
        bl, bh, bw = 1.28, 0.42, 0.38
    else:  # "titan"
        bl, bh, bw = 1.72, 0.48, 0.36

    sid = species.id

    # 1. Multi-segment fusiform body (head at +X, tail at -X; strictly stepped widths prevent Z-fighting)
    w_trunk = bw
    w_shldr = max(0.15, bw - 0.026)
    w_belly = max(0.13, bw - 0.052)
    w_head = max(0.11, bw - 0.068)
    w_rear = max(0.11, bw - 0.078)
    w_dorsal = max(0.10, bw - 0.106)
    w_snout = max(0.08, bw - 0.112)
    w_ped = max(0.07, bw - 0.132)
    w_jaw = max(0.06, bw - 0.146)

    b_trunk = box((-0.02 * bl, 0.02 * bh, 0.0), (0.44 * bl, 0.68 * bh, w_trunk), body_c)
    b_dorsal = box((-0.01 * bl, 0.33 * bh, 0.0), (0.60 * bl, 0.24 * bh, w_dorsal), dorsal_c)
    box((0.03 * bl, -0.30 * bh, 0.0), (0.58 * bl, 0.24 * bh, w_belly), belly_c)
    b_shldr = box((0.27 * bl, 0.02 * bh, 0.0), (0.20 * bl, 0.60 * bh, w_shldr), body_c)
    b_rear = box((-0.27 * bl, 0.02 * bh, 0.0), (0.22 * bl, 0.50 * bh, w_rear), body_c)
    b_ped = box((-0.41 * bl, 0.01 * bh, 0.0), (0.16 * bl, 0.32 * bh, w_ped), dorsal_c)
    shiny_parts.extend([b_trunk, b_dorsal, b_shldr, b_rear, b_ped])

    # 2. Staggered 3D diamond/running-bond flank scale plates & lateral-line shimmer
    scale_rows = (
        (0.14 * bh, (-0.17 * bl, -0.04 * bl, 0.09 * bl), 0.016),
        (0.00 * bh, (-0.20 * bl, -0.07 * bl, 0.06 * bl), 0.028),
        (-0.14 * bh, (-0.16 * bl, -0.03 * bl, 0.10 * bl), 0.016),
    )
    sc_w = 0.092 * bl
    sc_h = 0.108 * bh
    for r_i, (sy_sc, xs_row, z_proud) in enumerate(scale_rows):
        for c_i, sx_sc in enumerate(xs_row):
            s_col = scale_hi if ((r_i + c_i) % 2 == 0) else body_c
            sc_part = box((sx_sc, sy_sc, 0.0), (sc_w, sc_h, w_trunk + z_proud * 2.0), s_col)
            shiny_parts.append(sc_part)

    # 3. Sculpted head, operculum gill plates, dark gill-slit crease, snout & open lower jaw
    b_head = box((0.40 * bl, 0.04 * bh, 0.0), (0.20 * bl, 0.46 * bh, w_head), dorsal_c)
    b_snout = box((0.52 * bl, 0.03 * bh, 0.0), (0.15 * bl, 0.23 * bh, w_snout), body_c, rot=(0.0, 0.0, -9.0))
    box((0.49 * bl, -0.13 * bh, 0.0), (0.16 * bl, 0.13 * bh, w_jaw), belly_c, rot=(0.0, 0.0, 11.0))
    shiny_parts.extend([b_head, b_snout])

    # Proud curved operculum (gill cover) & dark gill crease on both cheeks
    box((0.24 * bl, 0.02 * bh, 0.0), (0.034, 0.40 * bh, w_shldr + 0.024), gill_c)
    operc = box((0.30 * bl, 0.02 * bh, 0.0), (0.082 * bl, 0.34 * bh, w_shldr + 0.046), scale_hi)
    shiny_parts.append(operc)

    # 3-tier layered 3D eyes on ±Z cheeks (golden iris -> dark pupil -> specular catchlight)
    z_cheek = 0.5 * w_head
    ex_pos = 0.42 * bl
    ey_pos = 0.11 * bh
    for sgn in (1.0, -1.0):
        box((ex_pos, ey_pos, sgn * (z_cheek + 0.014)), (0.108, 0.108, 0.024), iris_c, emissive=is_shiny)
        box((ex_pos + 0.006, ey_pos, sgn * (z_cheek + 0.031)), (0.064, 0.064, 0.016), pupil_c)
        if not silhouette:
            box((ex_pos + 0.018, ey_pos + 0.018, sgn * (z_cheek + 0.043)), (0.026, 0.026, 0.010), (248, 252, 255), emissive=True)

    # 4. Rayed dorsal fin, swept pectoral fins, paired pelvic fins & anal fin
    box((-0.05 * bl, 0.52 * bh, 0.0), (0.38 * bl, 0.24 * bh, 0.030), fin_web)
    for r_idx, (rx_f, rh_f, rz_f) in enumerate(((0.10 * bl, 0.32 * bh, 18.0), (-0.03 * bl, 0.30 * bh, 22.0), (-0.16 * bl, 0.24 * bh, 26.0))):
        box((rx_f, 0.54 * bh, 0.0), (0.048, rh_f, 0.054), fin_c, rot=(0.0, 0.0, rz_f))
    for sgn in (1.0, -1.0):
        z_pec = sgn * (0.5 * w_shldr + 0.075)
        box(
            (0.18 * bl, -0.14 * bh, z_pec),
            (0.24 * bl, 0.10 * bh, 0.18),
            fin_c,
            rot=(sgn * 16.0, sgn * -28.0, 12.0),
        )
        box(
            (0.15 * bl, -0.17 * bh, z_pec + sgn * 0.048),
            (0.14 * bl, 0.055 * bh, 0.12),
            fin_web,
            rot=(sgn * 16.0, sgn * -28.0, 12.0),
        )
        # Paired ventral pelvic fins
        box(
            (0.02 * bl, -0.43 * bh, sgn * (0.24 * w_belly)),
            (0.15 * bl, 0.13 * bh, 0.034),
            fin_c,
            rot=(sgn * 14.0, 0.0, 26.0),
        )
    # Swept anal fin beneath posterior flank
    box((-0.26 * bl, -0.32 * bh, 0.0), (0.18 * bl, 0.18 * bh, 0.028), fin_web, rot=(0.0, 0.0, -24.0))
    box((-0.22 * bl, -0.33 * bh, 0.0), (0.042, 0.22 * bh, 0.048), fin_c, rot=(0.0, 0.0, -24.0))

    # 5. Articulated V-forked rayed caudal tail pivot at rear of peduncle
    tail_piv = Entity(parent=root, position=(-0.48 * bl, 0.01 * bh, 0.0))
    t_base = box((-0.08, 0.0, 0.0), (0.17, 0.24 * bh, max(0.06, w_ped - 0.028)), body_c, par=tail_piv)
    shiny_parts.append(t_base)
    for sgn_t in (1.0, -1.0):
        box((-0.25, sgn_t * 0.20 * bh, 0.0), (0.30, 0.13 * bh, 0.052), fin_c, par=tail_piv, rot=(0.0, 0.0, sgn_t * -26.0))
        box((-0.22, sgn_t * 0.09 * bh, 0.0), (0.23, 0.14 * bh, 0.028), fin_web, par=tail_piv, rot=(0.0, 0.0, sgn_t * -12.0))

    # 6. Species-specific biological 3D silhouettes & markings across all 24 catalog species
    if species.body_shape == "whisker":
        for sgn in (1.0, -1.0):
            box((0.56 * bl, -0.08 * bh, sgn * (0.5 * w_snout + 0.07)), (0.24, 0.035, 0.035), fin_c, rot=(0.0, sgn * -24.0, 18.0))
            box((0.50 * bl, -0.17 * bh, sgn * (0.5 * w_jaw + 0.05)), (0.16, 0.030, 0.030), fin_web, rot=(0.0, sgn * -18.0, 26.0))
    elif species.body_shape == "titan":
        for k_sc in (-0.32 * bl, -0.14 * bl, 0.04 * bl, 0.22 * bl):
            box((k_sc, 0.47 * bh, 0.0), (0.11, 0.11, 0.085), fin_c, rot=(0.0, 0.0, 35.0), emissive=(not silhouette and species.rarity == "mythic"))

    if sid == "mesa_sunfish":
        # Iconic dark sunfish opercular ear-flap tipped with bright tangerine-orange
        ear_dark = (28, 24, 34) if not silhouette else gill_c
        ear_tip = (252, 118, 42) if not silhouette else fin_c
        box((0.30 * bl, 0.06 * bh, 0.0), (0.062, 0.11, w_shldr + 0.072), ear_dark)
        box((0.30 * bl, 0.06 * bh, 0.0), (0.034, 0.082, w_shldr + 0.096), ear_tip)
    elif sid == "copper_catfish":
        # Broad flat catfish head + rear adipose finlet
        box((-0.31 * bl, 0.30 * bh, 0.0), (0.11, 0.10, 0.036), fin_c, rot=(0.0, 0.0, 24.0))
    elif sid == "sunburst_gar":
        # Elongated toothed crocodilian gar beak & dark-spotted rear fin rays
        box((0.74 * bl, 0.055 * bh, 0.0), (0.44, 0.056, 0.092), dorsal_c)
        box((0.72 * bl, -0.090 * bh, 0.0), (0.40, 0.050, 0.074), belly_c)
        if not silhouette:
            for tx_g in (0.62 * bl, 0.72 * bl, 0.82 * bl):
                box((tx_g, -0.035 * bh, 0.0), (0.024, 0.026, 0.056), (246, 244, 232))
    elif sid in ("mirage_koi", "moonlight_carp"):
        # Flowing veil-tail comet streamers, corner barbels & calico dorsal saddle blotches
        for sgn_k in (1.0, -1.0):
            box((-0.44, sgn_k * 0.27 * bh, 0.0), (0.36, 0.11 * bh, 0.036), fin_c, par=tail_piv, rot=(0.0, 0.0, sgn_k * -18.0))
            box((-0.52, sgn_k * 0.14 * bh, 0.0), (0.32, 0.08 * bh, 0.024), fin_web, par=tail_piv, rot=(0.0, 0.0, sgn_k * -8.0))
            box((0.55 * bl, -0.08 * bh, sgn_k * (0.5 * w_snout + 0.03)), (0.10, 0.028, 0.028), fin_c, rot=(0.0, 0.0, 24.0))
        box((0.06 * bl, 0.39 * bh, 0.0), (0.22 * bl, 0.14 * bh, w_trunk + 0.048), fin_c)
        box((-0.20 * bl, 0.33 * bh, 0.0), (0.15 * bl, 0.12 * bh, w_trunk + 0.048), fin_web)
    elif sid in ("brook_trout", "silver_salmon", "glacial_char"):
        # Salmonid adipose fin + species-distinctive speckle spots / spawning kype jaw
        box((-0.32 * bl, 0.28 * bh, 0.0), (0.09, 0.09, 0.034), fin_c, rot=(0.0, 0.0, 24.0))
        spot_c = ((228, 68, 64) if sid == "brook_trout" else ((248, 174, 152) if sid == "glacial_char" else (58, 86, 122)))
        if silhouette:
            spot_c = fin_c
        for sx_sp, sy_sp in ((-0.25 * bl, 0.08 * bh), (0.00 * bl, 0.05 * bh), (0.14 * bl, 0.07 * bh)):
            box((sx_sp, sy_sp, 0.0), (0.046, 0.046, w_trunk + 0.076), spot_c)
        if sid == "silver_salmon":
            box((0.58 * bl, -0.09 * bh, 0.0), (0.07, 0.09, w_jaw - 0.016), belly_c, rot=(0.0, 0.0, -24.0))
    elif sid in ("emerald_bass", "peacock_bass"):
        # Spiny anterior dorsal crown + lateral hunter bar / golden-ringed peacock ocellus eye-spot at tail base!
        box((0.18 * bl, 0.50 * bh, 0.0), (0.18 * bl, 0.18 * bh, 0.044), dorsal_c, rot=(0.0, 0.0, 12.0))
        bar_c = (28, 72, 44) if not silhouette else gill_c
        if sid == "peacock_bass":
            for bx_pb in (-0.14 * bl, 0.00 * bl, 0.15 * bl):
                box((bx_pb, 0.11 * bh, 0.0), (0.054, 0.28 * bh, w_trunk + 0.080), bar_c)
            ring_c = (252, 206, 62) if not silhouette else fin_c
            core_c = (18, 20, 28) if not silhouette else gill_c
            box((-0.30 * bl, 0.06 * bh, 0.0), (0.104, 0.104, w_rear + 0.040), ring_c)
            box((-0.30 * bl, 0.06 * bh, 0.0), (0.060, 0.060, w_rear + 0.064), core_c)
        else:
            box((-0.05 * bl, 0.03 * bh, 0.0), (0.44 * bl, 0.062, w_trunk + 0.080), bar_c)
    elif sid == "frost_pike":
        # Elongated duck-bill ambush snout & horizontal pale ice-fleck flank dashes
        box((0.62 * bl, 0.00, 0.0), (0.24, 0.11, w_snout - 0.016), dorsal_c)
        fleck_c = (224, 248, 255) if not silhouette else scale_hi
        for fx_p, fy_p in ((-0.26 * bl, 0.07 * bh), (-0.12 * bl, -0.07 * bh), (0.13 * bl, 0.07 * bh)):
            box((fx_p, fy_p, 0.0), (0.10, 0.038, w_trunk + 0.078), fleck_c)
    elif sid == "crystal_loach":
        # Translucent glowing frost-crystal dorsal facets along its spine
        for cx_l in (-0.22 * bl, -0.04 * bl, 0.14 * bl):
            box((cx_l, 0.48 * bh, 0.0), (0.08, 0.16, 0.068), scale_hi, rot=(0.0, 45.0, 14.0), emissive=not silhouette)
    elif sid == "aurora_sturgeon":
        # Pointed wedge rostrum, lateral bony scute rows & shark-like heterocercal upper tail lobe
        box((0.64 * bl, -0.01 * bh, 0.0), (0.28, 0.11, w_snout - 0.014), dorsal_c)
        for lx_s in (-0.29 * bl, -0.13 * bl, 0.00 * bl, 0.15 * bl):
            box((lx_s, -0.07 * bh, 0.0), (0.082, 0.072, w_trunk + 0.080), fin_c, emissive=not silhouette)
        box((-0.38, 0.32 * bh, 0.0), (0.34, 0.12 * bh, 0.046), fin_c, par=tail_piv, rot=(0.0, 0.0, -30.0))
    elif sid == "channel_paddlefish":
        # Iconic broad spatulate paddle rostrum with raised median sensory rib
        box((0.82 * bl, 0.00, 0.0), (0.64, 0.046, 0.24), fin_c)
        box((0.82 * bl, 0.00, 0.0), (0.52, 0.074, 0.08), dorsal_c)
    elif sid == "swamp_bowfin":
        # Long continuous undulating ribbon dorsal fin spanning the back + gold-rimmed tail eyespot
        box((-0.10 * bl, 0.48 * bh, 0.0), (0.66 * bl, 0.22 * bh, 0.044), fin_c)
        if not silhouette:
            box((-0.30 * bl, 0.07 * bh, 0.0), (0.092, 0.092, w_rear + 0.040), (238, 192, 68))
            box((-0.30 * bl, 0.07 * bh, 0.0), (0.054, 0.054, w_rear + 0.064), (20, 24, 22))
    elif sid == "red_bellied_piranha":
        # Jutting bulldog underbite jaw, interlocking white razor teeth & deep crimson belly keel
        box((0.54 * bl, -0.16 * bh, 0.0), (0.20, 0.15, w_jaw + 0.024), belly_c, rot=(0.0, 0.0, -8.0))
        box((0.02 * bl, -0.39 * bh, 0.0), (0.62 * bl, 0.16, w_belly - 0.024), belly_c)
        if not silhouette:
            for tx_p in (0.48 * bl, 0.53 * bl, 0.58 * bl):
                box((tx_p, -0.06 * bh, 0.0), (0.026, 0.048, w_jaw - 0.014), (248, 248, 242))
    elif sid == "electric_knifefish":
        # Full-length glowing bioelectric ventral ribbon fin + glowing lateral electro-receptor nodes
        box((-0.06 * bl, -0.45 * bh, 0.0), (0.88 * bl, 0.14, 0.046), fin_c, emissive=not silhouette)
        for nx_e in (-0.28 * bl, -0.13 * bl, 0.00 * bl, 0.15 * bl):
            box((nx_e, -0.07 * bh, 0.0), (0.054, 0.054, w_trunk + 0.080), fin_c, emissive=not silhouette)
    elif sid == "arapaima_giant":
        # Flattened bony head + blazing flame-crimson rear scale plates & rounded fan-paddle tail
        for ax_r, ay_r in ((-0.33 * bl, 0.06 * bh), (-0.25 * bl, -0.07 * bh), (-0.17 * bl, 0.08 * bh)):
            box((ax_r, ay_r, 0.0), (0.105, 0.072, w_trunk + 0.080), fin_c)
        box((-0.24, 0.0, 0.0), (0.28, 0.36 * bh, 0.042), fin_c, par=tail_piv)
    elif sid == "coral_clownfish":
        # Three crisp white clownfish saddle bands framed by thin black borders (strictly stepped in X & Z)
        band_w = (248, 250, 254) if not silhouette else scale_hi
        rim_b = (22, 20, 28) if not silhouette else gill_c
        for bx_c, rw_c, bw_c, bh_c, bz_c in (
            (-0.31 * bl, 0.120, 0.084, 0.46 * bh, w_rear + 0.048),
            (0.02 * bl, 0.138, 0.096, 0.78 * bh, w_trunk + 0.080),
            (0.30 * bl, 0.116, 0.062, 0.70 * bh, w_shldr + 0.076),
        ):
            box((bx_c, 0.02 * bh, 0.0), (rw_c, bh_c, bz_c), rim_b)
            box((bx_c, 0.02 * bh, 0.0), (bw_c, bh_c - 0.032, bz_c + 0.024), band_w)
    elif sid == "crimson_lionfish":
        # Cream vertical zebra stripes + dramatic radiating crown of venomous dorsal & pectoral fan spines
        stripe_c = (244, 236, 218) if not silhouette else scale_hi
        for zx_l in (-0.16 * bl, 0.015 * bl, 0.22 * bl):
            box((zx_l, 0.04 * bh, 0.0), (0.050, 0.62 * bh, w_trunk + 0.082), stripe_c)
        for sx_sp, ang_sp in ((-0.24 * bl, 32.0), (-0.10 * bl, 18.0), (0.04 * bl, 4.0), (0.18 * bl, -10.0)):
            box((sx_sp, 0.74 * bh, 0.0), (0.050, 0.48, 0.048), fin_c, rot=(0.0, 0.0, ang_sp), emissive=not silhouette)
            box((sx_sp, 0.74 * bh, 0.0), (0.074, 0.08, 0.072), stripe_c, rot=(0.0, 0.0, ang_sp))
        for sgn_l in (1.0, -1.0):
            # Fan blades share an X-axis tilt, so their ±X faces would stay parallel; fan them out along the body
            # axis (0.04u apart, 0.045u thick) so no two blades ever share a coplanar face.
            for p_i, p_ang in enumerate((-18.0, 0.0, 18.0)):
                box(
                    (0.14 * bl + (p_i - 1) * 0.04, -0.06 * bh, sgn_l * (0.5 * w_shldr + 0.15)),
                    (0.045 if p_ang != 0.0 else 0.055, 0.14, 0.34),
                    fin_c if p_ang != 0.0 else stripe_c,
                    rot=(sgn_l * (22.0 + p_ang), sgn_l * -24.0, 0.0),
                )
    elif sid == "blue_marlin":
        # Long round spear bill, towering cobalt dorsal sail, sickle pectorals & deeply lunate tail
        box((0.82 * bl, 0.04 * bh, 0.0), (0.66, 0.058, 0.058), dorsal_c)
        box((0.12 * bl, 0.78 * bh, 0.0), (0.44 * bl, 0.46, 0.036), fin_c, rot=(0.0, 0.0, 16.0))
        box((0.28 * bl, 0.84 * bh, 0.0), (0.06, 0.56, 0.056), dorsal_c, rot=(0.0, 0.0, 22.0))
        for sgn_m in (1.0, -1.0):
            box((-0.32, sgn_m * 0.34 * bh, 0.0), (0.36, 0.10 * bh, 0.048), fin_c, par=tail_piv, rot=(0.0, 0.0, sgn_m * -38.0))
    elif sid == "coelacanth_ancient":
        # Prehistoric fleshy stalked lobe-fins, pale rock-camouflage flecks & iconic 3-lobed diphycercal tail!
        box((-0.28 * bl, 0.45 * bh, 0.0), (0.14, 0.20, 0.088), body_c, rot=(0.0, 0.0, 26.0))
        box((-0.33 * bl, 0.59 * bh, 0.0), (0.18, 0.18, 0.048), fin_c, rot=(0.0, 0.0, 26.0))
        box((-0.18, 0.0, 0.0), (0.24, 0.16 * bh, 0.068), body_c, par=tail_piv)
        box((-0.34, 0.0, 0.0), (0.18, 0.10 * bh, 0.040), fin_c, par=tail_piv)
        if not silhouette:
            for fx_c, fy_c in ((-0.30 * bl, 0.08 * bh), (-0.12 * bl, -0.07 * bh), (0.14 * bl, 0.07 * bh)):
                box((fx_c, fy_c, 0.0), (0.065, 0.052, w_trunk + 0.080), (212, 226, 238))
    elif sid == "boreal_grayling":
        # Towering iridescent violet-spotted sail dorsal fin ("Lady of the Stream")
        box((-0.02 * bl, 0.72 * bh, 0.0), (0.48 * bl, 0.44, 0.036), fin_c, rot=(0.0, 0.0, 10.0))
        if not silhouette:
            for gx_s in (-0.16 * bl, 0.00, 0.16 * bl):
                box((gx_s, 0.76 * bh, 0.0), (0.06, 0.06, 0.054), (92, 224, 246))
    elif sid == "sporefin_axolotl":
        # Wide smiling amphibian cheeks, 3 pairs of feathery external gill stalks, 4 legs & tadpole tail crest
        for side in (1.0, -1.0):
            for g_i, (gy, gz_ang) in enumerate(((-0.07, -18.0), (0.07, 4.0), (0.21, 24.0))):
                box(
                    (0.32 * bl, gy, side * (0.5 * w_shldr + 0.12)),
                    (0.065, 0.065, 0.26),
                    fin_c,
                    rot=(side * -gz_ang, side * -20.0, 0.0),
                    emissive=not silhouette,
                )
            box((0.16 * bl, -0.44 * bh, side * (0.5 * w_belly + 0.04)), (0.11, 0.18, 0.09), body_c, rot=(side * 16.0, 0.0, 14.0))
            box((-0.22 * bl, -0.44 * bh, side * (0.5 * w_rear + 0.04)), (0.11, 0.18, 0.09), body_c, rot=(side * 16.0, 0.0, -14.0))
        box((-0.24, 0.0, 0.0), (0.34, 0.42 * bh, 0.034), fin_web, par=tail_piv)

    return root, tail_piv, shiny_parts


class FishingVisuals:
    """Manages live 3D Ursina entities for the explorer's rod, bobber, splash, bite alert, and caught fish."""

    def __init__(self) -> None:
        """Build the rod, line segments, bobber, bite alert and ripple cubes, all hidden until a cast."""
        self.root = Entity(enabled=False)

        # Connected staff-like wooden fishing rod (handle grip, brass ferrule/reel, straight shaft & slightly crooked tapered tip)
        self.rod_pivot = Entity(parent=self.root)
        rod_grip = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, 0.0, 0.14),
            scale=(0.072, 0.072, 0.28),
            color=color.rgb32(94, 58, 36),
            shader=lit_with_shadows_shader,
        )
        rod_ferrule = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, 0.0, 0.29),
            scale=(0.084, 0.084, 0.052),
            color=color.rgb32(198, 164, 78),
            shader=lit_with_shadows_shader,
        )
        rod_reel = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, -0.058, 0.27),
            scale=(0.052, 0.072, 0.072),
            color=color.rgb32(168, 138, 68),
            shader=lit_with_shadows_shader,
        )
        rod_shaft = Entity(
            parent=self.rod_pivot,
            model="cube",
            position=(0.0, 0.0, 0.77),
            scale=(0.054, 0.054, 0.94),
            color=color.rgb32(156, 104, 58),
            shader=lit_with_shadows_shader,
        )
        self.rod_tip_piv = Entity(parent=self.rod_pivot, position=(0.0, 0.0, 1.22), rotation_x=6.5)
        rod_tip = Entity(
            parent=self.rod_tip_piv,
            model="cube",
            position=(0.0, 0.0, 0.20),
            scale=(0.038, 0.038, 0.44),
            color=color.rgb32(174, 120, 68),
            shader=lit_with_shadows_shader,
        )
        self.rod_eyelet = Entity(
            parent=self.rod_tip_piv,
            model="cube",
            position=(0.0, -0.026, 0.41),
            scale=(0.028, 0.028, 0.028),
            color=color.rgb32(212, 178, 86),
            shader=lit_with_shadows_shader,
        )
        self.rod_segs = [rod_grip, rod_ferrule, rod_reel, rod_shaft, rod_tip, self.rod_eyelet]
        # Arching fishing line segments
        self.line_dots = make_line_segments(self.root, 8)

        # Iconic red-top / white-bottom blocky bobber
        self.bobber_piv = Entity(parent=self.root)
        Entity(parent=self.bobber_piv, model="cube", position=(0, 0.07, 0), scale=(0.18, 0.12, 0.18), color=color.rgb32(242, 66, 66), shader=unlit_shader, unlit=True)
        Entity(parent=self.bobber_piv, model="cube", position=(0, -0.04, 0), scale=(0.18, 0.10, 0.18), color=color.rgb32(246, 248, 252), shader=unlit_shader, unlit=True)

        # Gentle waiting ripple + dramatic bite splash cubes
        self.ripples = [
            Entity(parent=self.root, model="cube", scale=(0.12, 0.03, 0.12), color=color.rgb32(172, 236, 255), shader=unlit_shader, unlit=True)
            for _ in range(6)
        ]
        # Floating golden "!" beacon above bobber on BITE
        self.bite_alert = Entity(parent=self.root, enabled=False)
        Entity(parent=self.bite_alert, model="cube", position=(0, 0.96, 0), scale=(0.14, 0.42, 0.14), color=color.rgb32(255, 224, 68), shader=unlit_shader, unlit=True)
        Entity(parent=self.bite_alert, model="cube", position=(0, 0.58, 0), scale=(0.14, 0.14, 0.14), color=color.rgb32(255, 224, 68), shader=unlit_shader, unlit=True)

        # Celebratory caught fish entity (created on catch)
        self._caught_fish_root: Entity | None = None
        self._caught_fish_tail: Entity | None = None
        self._caught_result_id: int = -1
        self.sparkles = [
            Entity(
                parent=self.root,
                model="cube",
                scale=0.11,
                color=color.rgb32(255, 226, 88) if i % 2 == 0 else color.rgb32(238, 128, 255),
                shader=unlit_shader,
                unlit=True,
                enabled=False,
            )
            for i in range(6)
        ]

    def _clear_caught_fish(self) -> None:
        if self._caught_fish_root is not None:
            destroy(self._caught_fish_root)
            self._caught_fish_root = None
            self._caught_fish_tail = None
        self._caught_result_id = -1
        for sp in self.sparkles:
            sp.enabled = False

    def update(self, session: FishingSession, px: float, py: float, pz: float, time_s: float) -> None:
        """Pose the rod, line, bobber and catch to match the fishing session's state."""
        if not session.is_active:
            self.root.enabled = False
            self._clear_caught_fish()
            return

        self.root.enabled = True
        yaw_rad = math.radians(session.cast_deg)
        s, c = math.sin(yaw_rad), math.cos(yaw_rad)

        # Rod handle at explorer's right hand -> continuous staff-like shaft aimed forward & upward
        rx0 = px + 0.34 * c + 0.25 * s
        ry0 = py + 0.88
        rz0 = pz - 0.34 * s + 0.25 * c
        bend = 0.22 if session.state == FishingSession.BITE else 0.0
        aim_pt = Vec3(rx0 + 1.18 * s, ry0 + 1.06 - bend, rz0 + 1.18 * c)
        self.rod_pivot.position = Vec3(rx0, ry0, rz0)
        self.rod_pivot.look_at(aim_pt)
        self.rod_tip_piv.rotation_x = 16.0 if session.state == FishingSession.BITE else 6.5
        tip = Vec3(self.rod_eyelet.world_position)

        show_bobber = session.state in (FishingSession.WAITING, FishingSession.BITE)
        self.bobber_piv.enabled = show_bobber
        for d in self.line_dots:
            d.enabled = show_bobber
        for rp in self.ripples:
            rp.enabled = show_bobber
        self.bite_alert.enabled = session.state == FishingSession.BITE

        if show_bobber:
            self._clear_caught_fish()
            dip = (-0.18 - 0.10 * abs(math.sin(time_s * 18.0))) if session.state == FishingSession.BITE else (0.04 * math.sin(time_s * 3.6))
            bpos = Vec3(session.bobber_x, session.bobber_y + 0.08 + dip, session.bobber_z)
            self.bobber_piv.position = bpos
            self.bite_alert.position = Vec3(session.bobber_x, session.bobber_y, session.bobber_z)

            layout_line_segments(self.line_dots, tip, bpos, 0.24)

            if session.state == FishingSession.BITE:
                for i, rp in enumerate(self.ripples):
                    ang = i * (math.pi / 3.0) + time_s * 5.0
                    rad = 0.32 + 0.26 * ((time_s * 3.5 + i * 0.2) % 1.0)
                    sh = 0.18 + 0.36 * math.sin(((time_s * 6.0 + i) % 1.0) * math.pi)
                    rp.scale = (0.12, 0.12, 0.12)
                    rp.position = Vec3(session.bobber_x + math.cos(ang) * rad, session.bobber_y + sh, session.bobber_z + math.sin(ang) * rad)
            else:
                ring_r = 0.28 + 0.45 * ((time_s * 0.65) % 1.0)
                for i, rp in enumerate(self.ripples):
                    ang = i * (math.pi / 3.0) + time_s * 0.4
                    rp.scale = (0.12, 0.03, 0.12)
                    rp.position = Vec3(session.bobber_x + math.cos(ang) * ring_r, session.bobber_y + 0.03, session.bobber_z + math.sin(ang) * ring_r)

        elif session.state == FishingSession.CAUGHT and session.last_result is not None:
            res = session.last_result
            if self._caught_result_id != id(res):
                self._clear_caught_fish()
                sc = 0.48 + 0.28 * min(1.0, (res.size_cm - 14.0) / 90.0)
                self._caught_fish_root, self._caught_fish_tail, _ = create_fish_entity(
                    res.species,
                    parent=self.root,
                    scale=sc,
                    is_shiny=res.is_shiny,
                )
                self._caught_result_id = id(res)

            t = min(1.0, session.timer / 1.45)
            fx = session.bobber_x + (px - session.bobber_x) * (t * 0.65)
            fz = session.bobber_z + (pz - session.bobber_z) * (t * 0.65)
            fy = session.bobber_y + 0.40 + math.sin(t * math.pi) * 2.15
            if self._caught_fish_root is not None:
                self._caught_fish_root.position = Vec3(fx, fy, fz)
                self._caught_fish_root.rotation_y = session.cast_deg + time_s * 220.0
                self._caught_fish_root.rotation_z = math.degrees(0.35 * math.cos(t * math.pi))
            if self._caught_fish_tail is not None:
                self._caught_fish_tail.rotation_y = math.sin(time_s * 14.0) * 24.0

            for i, sp in enumerate(self.sparkles):
                sp.enabled = res.is_shiny
                if res.is_shiny:
                    ang = time_s * 5.0 + i * (math.pi / 3.0)
                    sp.position = Vec3(
                        fx + math.cos(ang) * 0.65,
                        fy + 0.28 * math.sin(time_s * 7.0 + i),
                        fz + math.sin(ang) * 0.65,
                    )
