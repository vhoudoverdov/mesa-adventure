"""Crownwatch Castle's walled Royal Garden: an enclosed formal garden behind the castle's rear (+X) facade.

The garden starts sealed: castle rear plus three ashlar walls, no gate. Once the infirmary's fort has opened it
(`core/crown_seat.py`), the postern leads in and `garden_open_colliders` replace the solid blocks. While it is sealed,
the player can look into it from the isometric camera - over the low walls and through the wrought-iron
grille windows in the side walls - but never walk in. One solid `BoxCollider` (see `garden_collider`)
covers the whole footprint, with `garden_core_collider` keeping it from fighting the castle's own box.
A small oak postern door in the rear of the keep is the way in from the castle's main hall.

Layout (all offsets in world units from `CASTLE_EXTERIOR_CENTER`; u = +X away from the castle,
v = +Z measured from the garden axis, which runs through the keep's postern door at dz = +0.42):

    u 3.05-3.55   short return walls tucked against the castle's rear corner towers
    u 4.3-5.5     gravel terrace below the postern door, flanked by potted topiary cones
    u ~7.0        rose arbour spanning the central gravel walk
    u 11.0        fountain plaza: two-tier fountain, benches & lamp posts; cross walk to two single-tier
                  fountains framed by the side-wall iron grilles
    u 13.8-15.9   rear parterres, each centred on a green ornamental tree; locked treasure chest on the walk
                  between the central fountain plaza and the wall fountain
    u 16.2-17.1   tall clipped yew hedges either side of a lion-mask wall fountain
    u 17.1-17.6   rear (east) wall

`emit_castle_garden(box, ...)` only emits static geometry through a `box(pos, scale, rgb, ...)`
callback (baked with the overworld's static chunks); it returns the animated fountain specs so the scene
can spawn and cull water rigs via `world/fountain_props.py`. Same-normal faces of distinct boxes are
kept >= 0.012u apart and overlapping runs are split, per the add-game-content Z-fighting rules.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

RGB = tuple[int, int, int]
BoxFn = Callable[..., object]
HeightFn = Callable[[float, float], float]

# --- Footprint (offsets from the castle centre) ---------------------------------------------------------
GARDEN_AXIS_DZ: float = 0.42  # keep centre line (local kx = 0.42 maps to world +Z) -> postern door axis
GARDEN_U0: float = 3.05  # outer face of the short return walls against the castle's rear towers
GARDEN_U1: float = 17.6  # outer face of the rear (east) wall
GARDEN_HALF_V: float = 9.2  # outer faces of the north / south walls
WALL_T: float = 0.5
WALL_H: float = 2.05  # wall height above the garden floor (low enough to see into from the iso camera)
CASTLE_REAR_U: float = 4.30  # rear face of the castle's corner towers
CASTLE_SIDE_DZ: float = 5.30  # return walls start inside the rear towers' outer side faces (|dz| <= 5.47)
KEEP_REAR_U: float = 4.05  # keep's rear wall plane (postern door sits on it)

FOUNTAIN_U: float = 11.0
SIDE_FOUNTAIN_V: float = 6.4
GRILLE_HALF_U: float = 1.0  # iron grille window half-width in the side walls, centred on FOUNTAIN_U

STONE_CORE = (98, 104, 114)
ASHLAR = ((166, 172, 180), (176, 182, 190), (152, 158, 168), (142, 148, 158))
STONE_LIGHT = (194, 200, 208)
STONE_MID = (134, 140, 150)
INNER_WALL = (186, 180, 166)
LAWN = (74, 142, 58)
GRAVEL = (196, 184, 156)
GRAVEL_EDGE = (150, 146, 136)
SOIL = (92, 64, 42)
BOX_HEDGE = (36, 104, 44)
YEW = (28, 86, 40)
YEW_LIGHT = (40, 112, 50)
IVY = (46, 116, 48)
OAK = (88, 54, 32)
IRON = (38, 42, 48)
GOLD = (228, 188, 72)
LANTERN = (255, 214, 120)
WATER = (68, 168, 224)
WATER_FALL = (190, 230, 250)
BARK = (96, 64, 40)
CANOPY = ((52, 134, 58), (74, 156, 70), (38, 108, 48))
CHEST_WOOD = (124, 72, 38)
GOLD_DARK = (184, 142, 46)
FLOWERS = ((214, 44, 60), (246, 206, 72), (150, 110, 214), (246, 240, 232), (236, 120, 160))


@dataclass(frozen=True)
class GardenFountain:
    """Animated fountain placement for the scene to spawn (world coordinates, ground y)."""

    x: float
    y: float
    z: float
    tiers: int
    scale: float
    phase: float


def garden_axis(cx: float, cz: float) -> float:
    """World z of the garden's central axis (through the keep's postern door)."""
    return cz + GARDEN_AXIS_DZ


def garden_collider(cx: float, cz: float) -> tuple[float, float, float, float]:
    """(centre_x, centre_z, half_x, half_z) of the solid box sealing off the whole walled garden."""
    az = garden_axis(cx, cz)
    return (cx + 0.5 * (GARDEN_U0 + GARDEN_U1), az, 0.5 * (GARDEN_U1 - GARDEN_U0), GARDEN_HALF_V)


def garden_core_collider(
    cx: float, cz: float, castle_box: tuple[float, float, float, float]
) -> tuple[float, float, float, float]:
    """Box spanning the castle's own footprint *and* the garden's middle band, as one rectangle.

    `BoxCollider.push_out` ejects through the nearest face, so two merely adjacent boxes (castle body,
    garden) would bounce a point between them. Registered after the castle box and before the garden
    box, this core turns every castle-east exit into a sideways one that the garden box then finishes
    outward, so nothing is ever left inside the castle + garden union. It adds no blocked ground: west of
    the castle's rear face it *is* the castle box, east of it it lies wholly inside the garden.
    """
    bx, bz, bhx, bhz = castle_box
    x0, x1 = bx - bhx, cx + GARDEN_U1
    return (0.5 * (x0 + x1), bz, 0.5 * (x1 - x0), bhz)


def garden_open_colliders(cx: float, cz: float) -> list[tuple[float, float, float, float]]:
    """Walls, hedges, fountains and chest as separate boxes `(x, z, half_x, half_z)`: the garden once it can be entered
    (they replace `garden_collider` and `garden_core_collider`)."""
    u0, u1, hv, iv = GARDEN_U0, GARDEN_U1, GARDEN_HALF_V, GARDEN_HALF_V - WALL_T
    spans = [(u1 - WALL_T, u1, -hv, hv)]                                              # (u0, u1, v0, v1)
    for s in (-1.0, 1.0):
        def side(ua: float, ub: float, va: float, vb: float, s: float = s) -> None:
            spans.append((ua, ub, min(s * va, s * vb), max(s * va, s * vb)))

        side(u0, u1, iv, hv)
        side(u0, u0 + WALL_T, CASTLE_SIDE_DZ - s * GARDEN_AXIS_DZ, hv)
        side(5.75, FOUNTAIN_U - 2.9, 1.15, iv - 0.25)                                 # parterres
        side(FOUNTAIN_U + 2.9, 15.9, 1.15, iv - 0.25)
        side(16.1, u1, 1.95, hv)                                                      # yew hedge
        side(6.6, 7.4, 0.88, 1.15)                                                    # rose arbour
        side(FOUNTAIN_U - 1.19, FOUNTAIN_U + 1.19, SIDE_FOUNTAIN_V - 1.19, SIDE_FOUNTAIN_V + 1.19)
    spans.append((FOUNTAIN_U - 1.8, FOUNTAIN_U + 1.8, -1.8, 1.8))
    spans += [(14.35, 15.25, -0.62, 0.62), (u1 - WALL_T - 1.16, u1, -1.1, 1.1)]       # chest, wall fountain
    az = garden_axis(cx, cz)
    return [(cx + 0.5 * (a + b), az + 0.5 * (c + d), 0.5 * (b - a), 0.5 * (d - c)) for a, b, c, d in spans]


GARDEN_ENTRY: tuple[float, float, float] = (5.35, 0.0, 90.0)     # (u, v, facing) in front of the postern steps
GARDEN_HERB_BEDS: tuple[tuple[str, float, float], ...] = (       # (herb_id, u, v) on the lawns beside the cross walk
    ("crownwatch_sage", 9.2, 4.4), ("common_lavender", 12.8, 4.4), ("common_lavender", 9.2, -4.4), ("crownwatch_sage", 12.8, -4.4),
)


def near_postern(px: float, pz: float, cx: float, cz: float) -> bool:
    """Inside the garden, by the door back into the castle."""
    u, v = px - cx, pz - garden_axis(cx, cz)
    return 4.4 <= u <= 6.4 and abs(v) <= 1.5


def in_garden_footprint(x: float, z: float, cx: float, cz: float, margin: float = 0.0) -> bool:
    """True when world (x, z) lies within the walled garden (optionally grown by `margin`)."""
    gx, gz, hx, hz = garden_collider(cx, cz)
    return abs(x - gx) <= hx + margin and abs(z - gz) <= hz + margin


def garden_floor_height(cx: float, cz: float, height_fn: HeightFn) -> float:
    """Flat lawn height: just above the highest terrain sample inside the walls (terrain never pokes through)."""
    az = garden_axis(cx, cz)
    top = max(
        float(height_fn(cx + u, az + v))
        for u in (GARDEN_U0, 6.0, 9.0, 12.0, 15.0, GARDEN_U1)
        for v in (-GARDEN_HALF_V, -4.6, 0.0, 4.6, GARDEN_HALF_V)
    )
    return top + 0.05


def garden_fountains(cx: float, cz: float, height_fn: HeightFn) -> list[GardenFountain]:
    """Return the three animated fountain placements inside the walled Royal Garden."""
    az = garden_axis(cx, cz)
    gy = garden_floor_height(cx, cz, height_fn)
    return [
        GardenFountain(cx + FOUNTAIN_U, gy + 0.045, az, tiers=2, scale=1.1, phase=0.0),
        GardenFountain(cx + FOUNTAIN_U, gy + 0.03, az + SIDE_FOUNTAIN_V, tiers=1, scale=0.72, phase=1.7),
        GardenFountain(cx + FOUNTAIN_U, gy + 0.03, az - SIDE_FOUNTAIN_V, tiers=1, scale=0.72, phase=3.1),
    ]


def emit_castle_garden(box: BoxFn, cx: float, cz: float, height_fn: HeightFn) -> list[GardenFountain]:
    """Emit the walled Royal Garden behind Crownwatch Castle; return the animated fountain placements."""
    az = garden_axis(cx, cz)
    gy = garden_floor_height(cx, cz, height_fn)
    low = min(
        float(height_fn(cx + u, az + v))
        for u in (GARDEN_U0, 10.0, GARDEN_U1)
        for v in (-GARDEN_HALF_V, 0.0, GARDEN_HALF_V)
    ) - 0.35
    top = gy + WALL_H
    in0, in1 = GARDEN_U0 + WALL_T, GARDEN_U1 - WALL_T  # inner faces of west returns / east wall
    iv = GARDEN_HALF_V - WALL_T  # inner faces of the side walls

    def b(u: float, y: float, v: float, su: float, sy: float, sv: float, rgb: RGB, **kw) -> None:
        box((cx + u, y, az + v), (su, sy, sv), rgb, **kw)

    def b_span(u0: float, u1: float, y0: float, y1: float, v0: float, v1: float, rgb: RGB, **kw) -> None:
        b(0.5 * (u0 + u1), 0.5 * (y0 + y1), 0.5 * (v0 + v1), u1 - u0, y1 - y0, v1 - v0, rgb, **kw)

    # ---- 1. Lawn slab, gravel walks & fountain plaza ----------------------------------------------------
    b_span(in0, in1, gy - 0.55, gy, -iv, iv, LAWN, ground=True)
    gw = 0.75  # half-width of the gravel walks
    pz_half = 2.6  # plaza half-size
    pu0, pu1 = FOUNTAIN_U - pz_half, FOUNTAIN_U + pz_half
    gt = gy + 0.03
    # Terrace along the castle rear, then the central walk broken around the plaza (no overlapping runs)
    b_span(CASTLE_REAR_U - 0.2, 5.5, gy - 0.02, gt, -iv + 0.02, iv - 0.02, GRAVEL)
    b_span(5.5, pu0, gy - 0.02, gt, -gw, gw, GRAVEL)
    b_span(pu1, 16.2, gy - 0.02, gt, -gw, gw, GRAVEL)
    for s in (-1.0, 1.0):
        v_a, v_b = sorted((s * pz_half, s * (iv - 0.02)))
        b_span(FOUNTAIN_U - gw, FOUNTAIN_U + gw, gy - 0.02, gt, v_a, v_b, GRAVEL)
    b_span(pu0 + 0.03, pu1 - 0.03, gy - 0.02, gy + 0.045, -pz_half + 0.03, pz_half - 0.03, (204, 196, 176))
    # Cut-stone curb framing the plaza (four separate non-overlapping strips, gaps for the walks)
    for s in (-1.0, 1.0):
        for v_a, v_b in ((-pz_half, -gw), (gw, pz_half)):
            b_span(FOUNTAIN_U + s * pz_half - 0.09, FOUNTAIN_U + s * pz_half + 0.09, gy, gy + 0.09, v_a, v_b, GRAVEL_EDGE)
        for u_a, u_b in ((pu0 + 0.09, FOUNTAIN_U - gw), (FOUNTAIN_U + gw, pu1 - 0.09)):
            b_span(u_a, u_b, gy, gy + 0.09, s * pz_half - 0.09, s * pz_half + 0.09, GRAVEL_EDGE)

    # ---- 2. Perimeter walls: mortar core, staggered ashlar outer face, coping, piers & finials ----------
    def ashlar(axis: str, plane: float, out: float, a0: float, a1: float, y0: float, y1: float, seed: int) -> None:
        """Running-bond ashlar blocks proud of the wall's outer face (axis = wall normal axis)."""
        rows = max(2, int(round((y1 - y0) / 0.34)))
        pitch_y = (y1 - y0) / rows
        span = a1 - a0
        n = max(1, int(round(span / 0.92)))
        pitch = span / n
        for r in range(rows):
            yc = y0 + (r + 0.5) * pitch_y
            weights = [0.5] + [1.0] * (n - 1) + [0.5] if (r % 2 and n > 1) else [1.0] * n
            cur = a0
            for i, w in enumerate(weights):
                seg = w * pitch
                mid = cur + 0.5 * seg
                cur += seg
                k = (seed * 13 + r * 7 + i * 11) % 4
                proud = 0.036 if (seed + r * 3 + i * 5) % 4 == 1 else 0.024
                d = plane + out * (proud - 0.03)  # 0.06-deep block embedded in the core
                size_a = max(0.08, seg - 0.032)
                if axis == "x":
                    b(d, yc, mid, 0.06, pitch_y - 0.032, size_a, ASHLAR[k])
                else:
                    b(mid, yc, d, size_a, pitch_y - 0.032, 0.06, ASHLAR[k])

    def wall_run(axis: str, plane_out: float, out: float, a0: float, a1: float, y_top: float, seed: int) -> None:
        """One straight wall run; `plane_out` is the outer face, `a0..a1` its extent along the wall."""
        p0, p1 = sorted((plane_out, plane_out - out * WALL_T))
        if axis == "x":
            b_span(p0, p1, low, y_top, a0, a1, STONE_CORE)
            b_span(p0 - 0.08, p1 + 0.08, y_top, y_top + 0.12, a0, a1, STONE_LIGHT)
            inner = plane_out - out * WALL_T
            b_span(inner - out * 0.02 - 0.01, inner - out * 0.02 + 0.01, gy + 0.05, y_top - 0.06, a0 + 0.04, a1 - 0.04, INNER_WALL)
        else:
            b_span(a0, a1, low, y_top, p0, p1, STONE_CORE)
            b_span(a0, a1, y_top, y_top + 0.12, p0 - 0.08, p1 + 0.08, STONE_LIGHT)
            inner = plane_out - out * WALL_T
            b_span(a0 + 0.04, a1 - 0.04, gy + 0.05, y_top - 0.06, inner - out * 0.02 - 0.01, inner - out * 0.02 + 0.01, INNER_WALL)
        ashlar(axis, plane_out, out, a0 + 0.04, a1 - 0.04, low + 0.1, y_top - 0.04, seed)

    def pier(u: float, v: float, h_extra: float = 0.40) -> None:
        y_t = top + h_extra
        b_span(u - 0.36, u + 0.36, low - 0.04, y_t, v - 0.36, v + 0.36, STONE_MID)
        b_span(u - 0.44, u + 0.44, y_t, y_t + 0.12, v - 0.44, v + 0.44, STONE_LIGHT)
        b(u, y_t + 0.26, v, 0.30, 0.16, 0.30, STONE_MID)
        b(u, y_t + 0.48, v, 0.38, 0.30, 0.38, STONE_LIGHT)  # blocky stone ball finial
        b(u, y_t + 0.68, v, 0.16, 0.10, 0.16, STONE_MID)

    # East (rear) wall across the full width
    wall_run("x", GARDEN_U1, 1.0, -GARDEN_HALF_V + WALL_T, GARDEN_HALF_V - WALL_T, top, 1)
    # North & South walls, each split around a wrought-iron grille window facing the side fountains
    g0, g1 = FOUNTAIN_U - GRILLE_HALF_U, FOUNTAIN_U + GRILLE_HALF_U
    for s, seed in ((1.0, 2), (-1.0, 3)):
        plane = s * GARDEN_HALF_V
        wall_run("z", plane, s, GARDEN_U0, g0, top, seed)
        wall_run("z", plane, s, g1, GARDEN_U1, top, seed + 10)
        # Low parapet under the grille + iron bars with spear-tip finials and a top rail
        v_a, v_b = sorted((plane, plane - s * WALL_T))
        b_span(g0, g1, low, gy + 0.55, v_a, v_b, STONE_CORE)
        b_span(g0, g1, gy + 0.55, gy + 0.67, v_a - 0.06, v_b + 0.06, STONE_LIGHT)
        vm = plane - s * 0.5 * WALL_T
        for i in range(9):
            ub = g0 + 0.16 + i * (g1 - g0 - 0.32) / 8.0
            b(ub, 0.5 * (gy + 0.67 + top + 0.1), vm, 0.05, top + 0.1 - gy - 0.67, 0.05, IRON)
            b(ub, top + 0.17, vm, 0.09, 0.12, 0.09, GOLD)
        b_span(g0, g1, top - 0.30, top - 0.24, vm - 0.04, vm + 0.04, IRON)
        b_span(g0, g1, gy + 1.05, gy + 1.11, vm - 0.04, vm + 0.04, IRON)
        # West return wall tucked into the castle's rear corner tower
        dz_in = s * CASTLE_SIDE_DZ - GARDEN_AXIS_DZ
        v_a, v_b = sorted((dz_in, s * (GARDEN_HALF_V - WALL_T)))
        wall_run("x", GARDEN_U0, -1.0, v_a, v_b, top, seed + 20)
    # Piers: corners, grille jambs and intermediate buttresses along each run
    for s in (-1.0, 1.0):
        pv = s * (GARDEN_HALF_V - 0.25)
        for pu in (GARDEN_U0 + 0.25, 7.0, g0 - 0.1, g1 + 0.1, 14.4, GARDEN_U1 - 0.25):
            pier(pu, pv)
        pier(GARDEN_U1 - 0.25, s * 4.6)
    pier(GARDEN_U1 - 0.25, -1.55, 0.25)
    pier(GARDEN_U1 - 0.25, 1.55, 0.25)

    # Ivy trailing over the inner wall faces (distinct proud depths so nothing is coplanar)
    for k, (u_i, v_i, w_i, h_i) in enumerate(((6.2, 1, 1.4, 1.3), (12.9, 1, 1.1, 1.6), (8.6, -1, 1.6, 1.1), (15.4, -1, 1.2, 1.5))):
        vin = v_i * (iv - 0.05 - 0.012 * (k % 2))
        b(u_i, gy + 2.05 - 0.5 * h_i, vin, w_i, h_i, 0.06, IVY)
        b(u_i + 0.3, top + 0.10, v_i * (GARDEN_HALF_V - 0.25), 0.6, 0.14, 0.78, IVY)  # spilling over the coping

    # ---- 3. Postern door in the keep's rear wall (the garden's only way in, from the castle) ------------
    # The castle's craggy foundation rock ends at u = 4.25 with its top at cy + 0.46, so the door sill sits on
    # the rock and the whole door assembly stands proud of the rock's rear face (no coplanar faces).
    sill = max(gy + 0.12, float(height_fn(cx, cz)) + 0.48)
    du = KEEP_REAR_U + 0.04  # just proud of the keep's ashlar (blocks reach +0.036)
    sf = 4.47  # surround front face
    b_span(du, sf, sill, sill + 2.45, -0.86, 0.86, STONE_LIGHT)  # stepped "arched" surround
    b_span(du, sf - 0.04, sill + 2.45, sill + 2.75, -0.58, 0.58, STONE_LIGHT)
    b_span(du, sf - 0.08, sill + 2.75, sill + 2.90, -0.30, 0.30, STONE_LIGHT)
    b_span(sf, sf + 0.03, sill + 0.04, sill + 2.25, -0.56, 0.56, OAK)
    b(sf + 0.015, sill + 2.36, 0.0, 0.03, 0.22, 0.80, OAK)
    for yb in (0.5, 1.35, 2.05):
        b(sf + 0.045, sill + yb, 0.0, 0.03, 0.08, 1.06, IRON)
    b(sf + 0.08, sill + 1.05, 0.32, 0.05, 0.14, 0.10, GOLD)  # ring handle
    rise = sill - gy
    for i, (u_end, frac) in enumerate(((5.25, 1.0 / 3.0), (4.85, 2.0 / 3.0))):  # two broad steps down
        b_span(sf, u_end, gy, gy + rise * frac + 0.012 * i, -0.95 + 0.1 * i, 0.95 - 0.1 * i, STONE_MID)
    for s in (-1.0, 1.0):  # wall lanterns either side of the door
        b(0.5 * (du + sf), sill + 2.10, s * 1.15, sf - du, 0.06, 0.10, IRON)  # bracket back to the keep
        b(sf - 0.06, sill + 1.93, s * 1.15, 0.16, 0.26, 0.16, LANTERN, emissive=True)
        b(sf - 0.06, sill + 1.75, s * 1.15, 0.20, 0.06, 0.20, IRON)

    # ---- 4. Potted topiary cones on the terrace & clipped spheres at the walk junctions ----------------
    def topiary_cone(u: float, v: float, h: float = 1.7) -> None:
        b(u, gy + 0.22, v, 0.56, 0.44, 0.56, (168, 96, 64))  # terracotta planter
        b(u, gy + 0.46, v, 0.64, 0.06, 0.64, (186, 112, 74))
        tiers = 4
        for t in range(tiers):
            w = 0.62 * (1.0 - t / (tiers + 0.6))
            b(u, gy + 0.49 + (t + 0.5) * h / tiers, v, w, h / tiers + 0.02, w, BOX_HEDGE if t % 2 else YEW_LIGHT, rot_y=45.0 * (t % 2))
        b(u, gy + 0.53 + h, v, 0.12, 0.10, 0.12, YEW_LIGHT)

    for s in (-1.0, 1.0):
        topiary_cone(5.0, s * 1.45)
        topiary_cone(5.0, s * 7.6, 1.4)

    # ---- 5. Boxwood parterres with flowerbeds (four quadrants, non-overlapping hedge borders) ----------
    def parterre(u0: float, u1: float, v0: float, v1: float, seed: int, tree: bool) -> None:
        hh, ht = 0.46, 0.34
        b_span(u0 + ht, u1 - ht, gy, gy + 0.05, v0 + ht, v1 - ht, SOIL)
        b_span(u0, u1, gy, gy + hh, v0, v0 + ht, BOX_HEDGE)
        b_span(u0, u1, gy, gy + hh, v1 - ht, v1, BOX_HEDGE)
        b_span(u0, u0 + ht, gy, gy + hh, v0 + ht, v1 - ht, BOX_HEDGE)
        b_span(u1 - ht, u1, gy, gy + hh, v0 + ht, v1 - ht, BOX_HEDGE)
        # Rows of flowering clumps (staggered colours) inside the hedge border
        iu0, iu1, iv0, iv1 = u0 + ht + 0.2, u1 - ht - 0.2, v0 + ht + 0.2, v1 - ht - 0.2
        nu = max(1, int((iu1 - iu0) / 0.42))
        nv = max(1, int((iv1 - iv0) / 0.42))
        tu, tv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
        for i in range(nu + 1):
            for j in range(nv + 1):
                fu = iu0 + i * (iu1 - iu0) / max(1, nu)
                fv = iv0 + j * (iv1 - iv0) / max(1, nv)
                if abs(fu - tu) < (0.75 if tree else 0.5) and abs(fv - tv) < (0.75 if tree else 0.5):
                    continue
                col = FLOWERS[(seed + i + 2 * j) % len(FLOWERS)] if (i + j) % 2 == 0 else BOX_HEDGE
                hgt = 0.20 + 0.06 * ((i * 3 + j + seed) % 3)
                b(fu, gy + 0.05 + 0.5 * hgt, fv, 0.26, hgt, 0.26, col)
        if tree:
            # Small ornamental tree: slim trunk, stepped canopy of lush green foliage pads
            b(tu, gy + 0.85, tv, 0.22, 1.6, 0.22, BARK)
            b(tu + 0.22, gy + 1.35, tv, 0.40, 0.10, 0.10, BARK, rot_z=-35.0)
            for k, (cy_off, w) in enumerate(((1.75, 1.55), (2.12, 1.25), (2.44, 0.80))):
                b(tu, gy + cy_off, tv, w, 0.36, w, CANOPY[(k + seed) % 3], rot_y=20.0 * k)
            for k, (ou, ov) in enumerate(((0.55, 0.45), (-0.6, 0.25), (0.1, -0.62))):
                b(tu + ou, gy + 1.92 - 0.08 * k, tv + ov, 0.48, 0.30, 0.48, CANOPY[(k + seed + 1) % 3])
        else:
            # Clipped boxwood sphere at the bed's centre
            b(tu, gy + 0.32, tv, 0.62, 0.54, 0.62, BOX_HEDGE)
            b(tu, gy + 0.34, tv, 0.48, 0.66, 0.48, YEW_LIGHT, rot_y=45.0)

    for s, seed in ((1.0, 0), (-1.0, 2)):
        a, c = sorted((s * 1.15, s * (iv - 0.25)))
        parterre(5.75, FOUNTAIN_U - pz_half - 0.3, a, c, seed, tree=False)
        a, c = sorted((s * 1.15, s * (iv - 0.25)))
        parterre(FOUNTAIN_U + pz_half + 0.3, 15.9, a, c, seed + 1, tree=True)

    # ---- 6. Rose arbour across the central walk ----------------------------------------------------------
    ar_u = 7.0
    for s in (-1.0, 1.0):
        for du_p in (-0.35, 0.35):
            b(ar_u + du_p, gy + 1.15, s * 0.95, 0.12, 2.3, 0.12, (236, 232, 222))
        b(ar_u, gy + 2.36, s * 0.95, 0.94, 0.12, 0.16, (236, 232, 222))
    for k in range(5):
        b(ar_u, gy + 2.50 + 0.012 * (k % 2), -1.0 + k * 0.5, 1.08, 0.08, 0.10, (236, 232, 222))
    b(ar_u, gy + 2.62, 0.0, 0.86, 0.16, 2.2, IVY)
    for k, (rv, ry) in enumerate(((-0.95, 1.4), (-0.95, 2.0), (0.95, 1.7), (0.95, 0.9), (-0.5, 2.72), (0.45, 2.72))):
        b(ar_u + (0.13 if k % 2 else -0.13), gy + ry, rv, 0.16, 0.16, 0.16, FLOWERS[0] if k % 3 else FLOWERS[4])
    for s in (-1.0, 1.0):
        b(ar_u, gy + 1.2, s * 0.95, 0.30, 1.6, 0.18, IVY)

    # ---- 7. Fountain plaza: benches & lamp posts ---------------------------------------------------------
    for s in (-1.0, 1.0):
        for bu in (FOUNTAIN_U - 2.15, FOUNTAIN_U + 2.15):
            for lv in (1.35, 2.15):
                b(bu, gy + 0.21, s * lv, 0.34, 0.33, 0.16, STONE_MID)
            b(bu, gy + 0.425, s * 1.75, 0.50, 0.09, 1.12, STONE_LIGHT)
        for lu in (pu0 + 0.3, pu1 - 0.3):
            lv = s * (pz_half - 0.3)
            b(lu, gy + 0.08, lv, 0.32, 0.12, 0.32, STONE_MID)
            b(lu, gy + 1.05, lv, 0.10, 1.84, 0.10, IRON)
            b(lu, gy + 2.04, lv, 0.30, 0.06, 0.30, IRON)
            b(lu, gy + 2.21, lv, 0.22, 0.28, 0.22, LANTERN, emissive=True)
            b(lu, gy + 2.39, lv, 0.30, 0.06, 0.30, IRON)
            b(lu, gy + 2.47, lv, 0.12, 0.10, 0.12, GOLD)

    # ---- 8. Tall clipped yew hedges along the rear wall, framing a lion-mask wall fountain -------------
    hu0, hu1 = 16.25, in1 - 0.03
    for s in (-1.0, 1.0):
        v_a, v_b = sorted((s * 1.95, s * (iv - 0.03)))
        b_span(hu0, hu1, gy, gy + 1.55, v_a, v_b, YEW)
        b_span(hu0 + 0.06, hu1 - 0.06, gy + 1.55, gy + 1.68, v_a + 0.06, v_b - 0.06, YEW_LIGHT)
        # Rhythmic clipped buttress blocks on the hedge's garden face
        for k in range(4):
            vc = s * (2.6 + k * 1.75)
            b(hu0 - 0.09, gy + 0.72, vc, 0.18, 1.44, 0.6, YEW_LIGHT)
    # Wall fountain: stone back-panel, mask spout, falling sheet of water, trough
    b_span(in1 - 0.18, in1 - 0.02, gy, gy + 2.33, -1.15, 1.15, STONE_LIGHT)
    b_span(in1 - 0.24, in1 - 0.18, gy + 2.33, gy + 2.48, -1.25, 1.25, STONE_MID)
    b(in1 - 0.26, gy + 1.55, 0.0, 0.16, 0.42, 0.42, GOLD)  # gilded lion mask
    b(in1 - 0.36, gy + 1.45, 0.0, 0.14, 0.08, 0.10, (190, 150, 56))
    b(in1 - 0.40, gy + 1.0, 0.0, 0.03, 0.84, 0.12, WATER_FALL, emissive=True)
    b_span(in1 - 1.10, in1 - 0.18, gy, gy + 0.55, -1.0, 1.0, STONE_MID)
    b_span(in1 - 1.02, in1 - 0.26, gy + 0.55, gy + 0.56, -0.92, 0.92, WATER, emissive=True)
    b_span(in1 - 1.16, in1 - 0.18, gy + 0.55, gy + 0.62, -1.06, -0.92, STONE_LIGHT)
    b_span(in1 - 1.16, in1 - 0.18, gy + 0.55, gy + 0.62, 0.92, 1.06, STONE_LIGHT)
    b_span(in1 - 1.16, in1 - 1.02, gy + 0.55, gy + 0.62, -0.92, 0.92, STONE_LIGHT)

    # Prominent locked royal treasure chest centred between the central fountain plaza and the wall fountain
    cu, cv = 14.80, 0.0
    cy0 = gt  # rests directly on the gravel walk
    cw_u, cw_v = 0.78, 1.14  # depth (along u) x width (along v)
    hu_c, hv_c = 0.5 * cw_u, 0.5 * cw_v
    # Low iron plinth feet (four non-overlapping corner feet lifting the body slightly)
    for su in (-1.0, 1.0):
        for sv in (-1.0, 1.0):
            b(cu + su * (hu_c - 0.08), cy0 + 0.035, cv + sv * (hv_c - 0.08), 0.18, 0.07, 0.18, IRON)
    # Main oak chest body
    body_y0, body_y1 = cy0 + 0.07, cy0 + 0.55
    b_span(cu - hu_c, cu + hu_c, body_y0, body_y1, cv - hv_c, cv + hv_c, OAK)
    # Lower and upper iron perimeter bands proud of all four body faces (distinct Y from body_y0/body_y1)
    b_span(cu - hu_c - 0.025, cu + hu_c + 0.025, body_y0 + 0.02, body_y0 + 0.09, cv - hv_c - 0.025, cv + hv_c + 0.025, IRON)
    b_span(cu - hu_c - 0.025, cu + hu_c + 0.025, body_y1 - 0.085, body_y1 - 0.015, cv - hv_c - 0.025, cv + hv_c + 0.025, IRON)
    # Vertical iron reinforcing straps wrapping the front, back, and sides of the body
    for sv_s in (-0.42, 0.42):
        b_span(cu - hu_c - 0.04, cu + hu_c + 0.04, body_y0 + 0.105, body_y1 - 0.10, cv + sv_s - 0.05, cv + sv_s + 0.05, IRON)
    # Side iron carry handles on ±v faces
    for sv in (-1.0, 1.0):
        b(cu, body_y0 + 0.25, cv + sv * (hv_c + 0.035), 0.24, 0.06, 0.04, GOLD_DARK)
        b(cu, body_y0 + 0.18, cv + sv * (hv_c + 0.045), 0.18, 0.06, 0.03, GOLD)
    # Stepped vaulted hardwood lid with proud gold-trimmed arch straps (distinct Y at every tier seam)
    lid_tiers = (
        (body_y1, body_y1 + 0.12, hu_c + 0.02, hv_c + 0.02, CHEST_WOOD),
        (body_y1 + 0.12, body_y1 + 0.22, hu_c - 0.07, hv_c, CHEST_WOOD),
        (body_y1 + 0.22, body_y1 + 0.30, hu_c - 0.18, hv_c - 0.02, OAK),
    )
    for ly0, ly1, lhu, lhv, lcol in lid_tiers:
        b_span(cu - lhu, cu + lhu, ly0, ly1, cv - lhv, cv + lhv, lcol)
        for sv_s in (-0.42, 0.42):
            b_span(cu - lhu - 0.03, cu + lhu + 0.03, ly0 + 0.015, ly1 + 0.018, cv + sv_s - 0.05, cv + sv_s + 0.05, GOLD_DARK)
    # Central gold ridge clasp along the crown of the lid
    b_span(cu - 0.08, cu + 0.08, body_y1 + 0.30, body_y1 + 0.35, cv - 0.12, cv + 0.12, GOLD)
    # Prominent front (-u face) gold lockplate, hasp, shackle & oversized brass padlock facing the fountain
    front_u = cu - hu_c
    b(front_u - 0.055, body_y1 - 0.03, cv, 0.05, 0.20, 0.26, GOLD)  # escutcheon plate
    b(front_u - 0.085, body_y1 + 0.03, cv, 0.04, 0.14, 0.08, GOLD_DARK)  # hinged hasp bar
    # Padlock U-shackle
    for sv in (-0.065, 0.065):
        b(front_u - 0.105, body_y0 + 0.35, cv + sv, 0.04, 0.12, 0.04, IRON)
    b(front_u - 0.105, body_y0 + 0.415, cv, 0.04, 0.04, 0.17, IRON)
    # Padlock body & dark keyhole recess
    b(front_u - 0.105, body_y0 + 0.22, cv, 0.075, 0.20, 0.22, GOLD)
    b(front_u - 0.150, body_y0 + 0.215, cv, 0.02, 0.065, 0.045, IRON)  # keyhole slot
    b(front_u - 0.150, body_y0 + 0.275, cv, 0.02, 0.045, 0.07, IRON)  # keyhole circle

    # ---- 9. Animated fountains (masonry is emitted by the scene via fountain_props) -------------------
    return garden_fountains(cx, cz, height_fn)
