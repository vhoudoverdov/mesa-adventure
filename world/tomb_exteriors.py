"""Shared engine-agnostic 3D exterior builders for all 7 tombs/dungeons.

Both `world.overworld_scene.OverworldScene` (live Ursina overworld) and
`wiki/export.py` (Three.js Explorer's Guide) invoke these exact builders via a
lightweight `add_box(pos, scale, rgb, *, rot_x=0.0, rot_y=0.0, rot_z=0.0, emissive=False)`
callback so the wiki always renders the literal in-game tomb structures.
"""
from __future__ import annotations

import math
from typing import Any, Callable


BoxEmitter = Callable[..., Any]


def emit_sun_tomb_exterior(add_box: BoxEmitter, *, include_flames: bool = True) -> None:
    """Sunken Sun Tomb: Petra / Indiana Jones carved sandstone temple facade in Red-Rock Mesa."""
    rock_red = (168, 78, 56)
    sand_dark = (146, 96, 62)
    sand_mid = (188, 128, 78)
    sand_light = (218, 162, 98)
    gold_carved = (242, 192, 62)

    # Red-rock mesa cliff mound backing & framing the carved sandstone facade
    add_box((0.0, 3.6, 2.2), (11.2, 8.2, 5.4), rock_red)
    add_box((-5.2, 2.4, 0.8), (3.4, 5.8, 4.4), (156, 72, 52), rot_y=14.0)
    add_box((5.2, 2.4, 0.8), (3.4, 5.8, 4.4), (156, 72, 52), rot_y=-14.0)
    add_box((0.0, 7.6, 2.4), (8.4, 1.4, 4.2), (192, 96, 64))

    # Stepped temple courtyard apron & sandstone stairs leading into the doorway
    add_box((0.0, 0.08, -2.5), (6.6, 0.28, 2.6), sand_dark)
    add_box((0.0, 0.26, -1.7), (5.2, 0.26, 1.4), sand_mid)

    # Monumental carved facade flanking walls + 4 fluted sandstone pillars
    add_box((-2.9, 2.6, -0.6), (2.4, 5.2, 1.4), sand_mid)
    add_box((2.9, 2.6, -0.6), (2.4, 5.2, 1.4), sand_mid)
    for px in (-3.6, -1.7, 1.7, 3.6):
        add_box((px, 0.42, -1.35), (0.86, 0.56, 0.86), sand_dark)
        add_box((px, 2.65, -1.35), (0.62, 4.1, 0.62), sand_light)
        add_box((px, 4.82, -1.35), (0.92, 0.42, 0.92), sand_dark)

    # Tiered ziggurat lintel & carved golden Sun-Disk frieze
    add_box((0.0, 5.15, -1.1), (8.6, 0.72, 1.8), sand_dark)
    add_box((0.0, 5.85, -0.95), (6.8, 0.78, 1.6), sand_mid)
    add_box((0.0, 6.55, -0.85), (4.6, 0.72, 1.4), sand_light)
    # Golden Sun-Disk emblem above the portal
    add_box((0.0, 5.85, -1.80), (1.35, 1.35, 0.22), gold_carved, rot_z=45.0, emissive=True)
    add_box((0.0, 5.85, -1.86), (0.64, 0.64, 0.24), sand_dark)
    add_box((0.0, 5.85, -1.90), (0.34, 0.34, 0.26), (255, 234, 128), emissive=True)

    # Deep shadowed temple doorway & faint warm interior torchlight beckoning from within
    add_box((0.0, 2.20, -0.78), (2.5, 4.0, 0.50), (18, 12, 14), emissive=True)
    add_box((0.0, 1.85, -0.52), (1.7, 2.8, 0.16), (92, 46, 22), emissive=True)

    # Twin stone entrance braziers (flames optional so OverworldScene can animate them live)
    for bx in (-2.35, 2.35):
        add_box((bx, 0.62, -2.35), (0.86, 1.18, 0.86), sand_dark)
        add_box((bx, 1.32, -2.35), (1.06, 0.24, 1.06), (78, 60, 48))
        if include_flames:
            add_box((bx, 1.72, -2.35), (0.42, 0.56, 0.42), (255, 138, 36), emissive=True)
            add_box((bx, 1.78, -2.35), (0.24, 0.36, 0.24), (255, 232, 124), emissive=True)


def emit_echoing_caverns_exterior(add_box: BoxEmitter) -> None:
    """Echoing Caverns: Ironpeak Minehead carved granite cliff, heavy oak timber frame & brass lanterns."""
    # Mountain cliff mound backing the mine portal
    add_box((0.0, 2.3, -1.8), (7.6, 5.2, 4.4), (92, 96, 106))
    add_box((-3.2, 1.8, -0.4), (2.4, 3.8, 2.8), (80, 84, 94), rot_y=12.0)
    add_box((3.2, 1.8, -0.4), (2.4, 3.8, 2.8), (80, 84, 94), rot_y=-12.0)
    add_box((0.0, 5.0, -2.0), (5.4, 1.2, 3.4), (112, 116, 126))
    # Heavy oak mine-shaft timber frame
    add_box((-1.55, 1.45, 0.55), (0.42, 2.95, 0.42), (108, 72, 44))
    add_box((1.55, 1.45, 0.55), (0.42, 2.95, 0.42), (108, 72, 44))
    add_box((0.0, 3.02, 0.55), (3.85, 0.44, 0.52), (124, 84, 52))
    # Recessed dark mine tunnel interior
    add_box((0.0, 1.40, 0.30), (2.65, 2.75, 0.45), (18, 16, 22), emissive=True)
    # Twin glowing brass mining lanterns hanging on the timber posts
    for side in (-1.55, 1.55):
        add_box((side, 2.35, 0.92), (0.28, 0.34, 0.28), (255, 212, 92), emissive=True)
        add_box((side, 2.58, 0.92), (0.34, 0.10, 0.34), (72, 62, 54))


def emit_ossuary_exterior(add_box: BoxEmitter) -> None:
    """The Ossuary: colossal curving fossilized rib-arches framing a skull-carved petrified-stone
    crypt portal inlaid with glowing amber resin veins and flanked by bone-fire braziers."""
    stone_dark = (104, 88, 72)
    stone_mid = (142, 122, 98)
    stone_pale = (176, 158, 132)
    bone_ivory = (224, 214, 190)
    bone_shade = (188, 176, 152)
    bone_bright = (242, 234, 214)
    amber_deep = (196, 114, 28)
    amber_glow = (255, 186, 56)
    amber_core = (255, 232, 126)

    # Rear petrified badlands crypt mound & stepped bone-sandstone dais
    add_box((0.0, 2.9, -2.8), (11.6, 6.2, 4.4), stone_dark)
    add_box((0.0, 5.9, -2.4), (8.8, 1.4, 3.4), stone_mid)
    add_box((0.0, 0.14, 2.6), (7.6, 0.30, 3.6), stone_mid)
    add_box((0.0, 0.32, 1.6), (5.8, 0.22, 2.2), stone_pale)

    # Flanking petrified-stone crypt pylons inlaid with vertical glowing amber fossil veins
    for sx in (-3.2, 3.2):
        add_box((sx, 2.6, 0.7), (2.2, 5.2, 2.2), stone_mid)
        add_box((sx, 5.35, 0.7), (2.5, 0.48, 2.5), stone_pale)
        add_box((sx, 2.4, 1.82), (0.34, 3.2, 0.16), amber_deep)
        add_box((sx, 2.4, 1.88), (0.16, 2.6, 0.10), amber_glow, emissive=True)
        # Carved fossil rib reliefs inset into the pylon sides
        for ry in (1.3, 2.3, 3.3, 4.3):
            add_box((sx, ry, 1.80), (1.35, 0.20, 0.18), bone_shade)

    # Heavy stone lintel & shadowed crypt threshold with warm amber depth glow
    add_box((0.0, 5.15, 0.8), (5.4, 1.15, 2.3), stone_pale)
    add_box((0.0, 2.35, 0.95), (3.4, 4.4, 0.65), (18, 14, 16), emissive=True)
    add_box((0.0, 2.05, 0.72), (2.3, 3.2, 0.18), (94, 52, 20), emissive=True)

    # Colossal Beast-Skull Pediment crowning the gateway lintel
    add_box((0.0, 6.55, 1.45), (2.6, 1.85, 1.35), bone_ivory)  # Cranium
    add_box((0.0, 5.65, 1.72), (1.65, 0.85, 0.95), bone_bright)  # Snout / upper jaw
    for tx in (-0.52, -0.18, 0.18, 0.52):
        add_box((tx, 5.14, 2.08), (0.20, 0.42, 0.20), bone_bright)  # Fangs overhanging gateway
    for ex in (-0.62, 0.62):
        add_box((ex, 6.45, 2.12), (0.58, 0.48, 0.16), (26, 18, 16))
        add_box((ex, 6.45, 2.18), (0.34, 0.24, 0.10), amber_glow, emissive=True)
        # Sweeping fossil horns curving outward and up from skull temples
        sgn = -1.0 if ex < 0 else 1.0
        add_box((sgn * 1.65, 7.15, 1.45), (0.95, 0.42, 0.42), bone_shade, rot_z=sgn * 26.0)
        add_box((sgn * 2.45, 7.85, 1.45), (0.85, 0.34, 0.34), bone_ivory, rot_z=sgn * 54.0)
        add_box((sgn * 2.85, 8.65, 1.45), (0.48, 0.26, 0.26), bone_bright, rot_z=sgn * 74.0)

    # 3 Pairs of Colossal Curving Fossilized Rib-Arches framing the outer sanctum approach
    for rz, r_span, r_h in ((3.1, 4.5, 6.8), (1.7, 4.9, 7.6), (0.2, 5.1, 8.2)):
        for sgn in (-1.0, 1.0):
            # Lower rib segment rising out of the badlands sandstone
            add_box((sgn * r_span, 1.45, rz), (0.58, 2.9, 0.56), bone_shade, rot_z=sgn * 12.0)
            # Mid rib curving strongly inward
            add_box((sgn * (r_span - 0.85), 3.95, rz), (0.52, 2.6, 0.50), bone_ivory, rot_z=sgn * -24.0)
            # Upper rib arching over the gateway toward the crest
            add_box((sgn * (r_span - 2.35), r_h - 1.05, rz), (0.44, 2.3, 0.44), bone_bright, rot_z=sgn * -56.0)
        # Dorsal vertebra keystone linking each rib pair overhead
        add_box((0.0, r_h + 0.15, rz), (0.88, 0.72, 0.78), bone_ivory)
        add_box((0.0, r_h + 0.72, rz), (0.28, 0.62, 0.48), bone_shade)

    # Twin bone-cairn braziers with glowing amber bone-fire flanking the entrance steps
    for bx in (-2.5, 2.5):
        add_box((bx, 0.55, 3.65), (1.05, 1.05, 1.05), stone_dark)
        add_box((bx, 1.24, 3.65), (1.16, 0.30, 1.16), bone_shade)
        add_box((bx, 1.62, 3.65), (0.54, 0.56, 0.54), amber_glow, emissive=True)
        add_box((bx, 1.84, 3.65), (0.28, 0.36, 0.28), amber_core, emissive=True)
        # Flanking bone cairn & amber shard beside each brazier
        sgn = -1.0 if bx < 0 else 1.0
        add_box((bx + sgn * 1.35, 0.36, 4.15), (0.72, 0.72, 0.72), bone_ivory, rot_y=sgn * 22.0)
        add_box((bx + sgn * 1.95, 0.48, 3.75), (0.34, 0.96, 0.34), amber_glow, rot_z=sgn * -16.0, emissive=True)


def emit_shattered_keep_exterior(add_box: BoxEmitter) -> None:
    """Shattered Keep: ruined castle-in-shambles gatehouse with broken spires, portcullis & tattered banners."""
    stone_dark = (68, 66, 64)
    stone_mid = (98, 94, 88)
    stone_light = (128, 122, 114)
    iron_rust = (52, 54, 60)
    banner_red = (176, 36, 38)
    # Flagstone approach steps & crumbling rear keep curtain wall
    add_box((0.0, 0.14, 3.0), (7.6, 0.34, 3.0), stone_dark)
    add_box((0.0, 3.2, -3.2), (12.8, 6.6, 3.2), stone_dark)
    # Missing / uneven broken crenellations along rear wall
    for mx in (-5.0, -2.4, 2.2, 4.8):
        add_box((mx, 6.9, -2.1), (1.2, 1.1, 1.0), stone_mid)
    # Gatehouse flanking walls + arched lintel + half-raised rusted iron portcullis
    add_box((-2.8, 3.0, 1.2), (2.4, 6.0, 2.2), stone_mid)
    add_box((2.8, 3.0, 1.2), (2.4, 6.0, 2.2), stone_mid)
    add_box((0.0, 5.5, 1.2), (4.6, 1.35, 2.4), stone_light)
    add_box((-1.1, 6.55, 1.6), (1.1, 0.9, 1.0), stone_mid)
    add_box((1.4, 6.45, 1.6), (1.0, 0.7, 1.0), stone_mid, rot_z=-8.0)
    # Shadowed castle gateway + faint warm interior torch glow
    add_box((0.0, 2.4, 1.35), (3.2, 4.6, 0.60), (16, 14, 18), emissive=True)
    add_box((0.0, 2.0, 1.08), (2.2, 3.4, 0.18), (88, 42, 22), emissive=True)
    # Rusted iron portcullis bars hanging unevenly from top of archway
    for pbx, pbh in ((-1.1, 1.45), (-0.4, 1.20), (0.35, 1.55), (1.05, 1.10)):
        add_box((pbx, 4.7 - pbh * 0.5, 1.92), (0.14, pbh, 0.14), iron_rust)
    add_box((0.0, 4.25, 1.92), (3.1, 0.14, 0.16), iron_rust)
    # Tattered crimson banners flanking the castle archway
    for bx_s in (-2.5, 2.5):
        add_box((bx_s, 4.85, 2.38), (1.1, 0.14, 0.14), iron_rust)
        add_box((bx_s, 3.65, 2.40), (0.86, 2.2, 0.08), banner_red)
        add_box((bx_s - 0.16, 2.35, 2.42), (0.36, 0.55, 0.08), (124, 24, 28), rot_z=8.0)
    # WEST TOWER: Tall castle turret with a jagged, broken leaning spire
    add_box((-5.4, 4.8, 0.4), (3.8, 9.6, 3.8), stone_mid)
    add_box((-5.4, 9.9, 0.4), (4.2, 0.85, 4.2), stone_dark)
    add_box((-6.4, 10.9, 1.4), (1.2, 1.2, 1.2), stone_light)
    add_box((-4.4, 10.7, -0.6), (1.1, 0.9, 1.1), stone_light)
    add_box((-5.5, 11.8, 0.3), (2.4, 2.6, 2.4), (58, 62, 72), rot_z=6.0)
    add_box((-5.8, 13.6, 0.2), (1.2, 1.8, 1.2), (48, 52, 62), rot_z=14.0)
    # EAST TOWER: Half-collapsed shattered spire sheared off diagonally + tumbled rubble pile
    add_box((5.4, 3.4, 0.4), (3.8, 6.8, 3.8), stone_mid)
    add_box((4.6, 7.2, -0.2), (2.2, 1.8, 2.4), stone_dark, rot_z=-12.0)
    add_box((6.2, 6.9, 1.2), (1.3, 1.1, 1.3), stone_light, rot_z=-18.0)
    add_box((8.4, 0.95, 2.6), (2.1, 1.8, 2.1), (56, 60, 70), rot_y=28.0, rot_z=-52.0)
    add_box((7.2, 0.55, 3.8), (1.4, 1.1, 1.3), stone_dark, rot_y=42.0, rot_z=16.0)
    add_box((6.4, 0.42, 4.9), (1.0, 0.8, 1.1), stone_light, rot_y=-18.0)
    # Twin glowing iron entrance braziers
    for bx_f in (-2.4, 2.4):
        add_box((bx_f, 0.72, 3.4), (0.84, 1.25, 0.84), stone_dark)
        add_box((bx_f, 1.48, 3.4), (0.98, 0.22, 0.98), iron_rust)
        add_box((bx_f, 1.88, 3.4), (0.44, 0.56, 0.44), (255, 132, 38), emissive=True)
        add_box((bx_f, 1.98, 3.4), (0.24, 0.34, 0.24), (255, 232, 120), emissive=True)


def emit_smugglers_grotto_exterior(add_box: BoxEmitter) -> None:
    """Smuggler's Grotto: dramatic coastal sea-cliff cavern framed by shipwreck ribs, timber shoring,
    twin ship's lanterns, barnacle-and-kelp ledges, a skull warning crest, and smuggler cargo pier."""
    hill_sand = (174, 156, 128)
    hill_rock = (114, 112, 108)
    hill_dark = (76, 80, 86)
    cliff_wet = (62, 74, 78)
    drift_dark = (84, 58, 38)
    drift_mid = (122, 86, 54)
    drift_light = (154, 114, 76)
    iron = (52, 56, 64)
    kelp = (42, 114, 74)
    barnacle = (206, 200, 180)
    coral = (232, 104, 102)
    bone = (232, 224, 204)
    crimson = (176, 42, 44)

    # 1. Towering tiered sea-cliff arch & jagged coastal bluff cheeks
    add_box((-2.85, 2.35, 1.0), (2.4, 4.9, 4.0), hill_rock, rot_y=-12.0)
    add_box((2.85, 2.35, 1.0), (2.4, 4.9, 4.0), hill_rock, rot_y=12.0)
    add_box((-2.25, 0.75, 2.1), (1.8, 1.6, 2.0), cliff_wet, rot_y=-8.0)
    add_box((2.25, 0.75, 2.1), (1.8, 1.6, 2.0), cliff_wet, rot_y=8.0)
    add_box((0.0, 5.05, 0.4), (8.6, 2.0, 5.6), hill_rock, rot_x=12.0)
    add_box((-1.6, 6.25, -0.4), (5.2, 1.5, 4.4), hill_sand, rot_x=16.0, rot_z=6.0)
    add_box((2.0, 6.05, -0.7), (4.8, 1.4, 4.0), hill_sand, rot_x=18.0, rot_z=-7.0)
    add_box((-5.0, 1.45, 0.5), (3.2, 3.2, 4.4), hill_sand, rot_y=-16.0, rot_z=20.0)
    add_box((5.0, 1.45, 0.5), (3.2, 3.2, 4.4), hill_sand, rot_y=16.0, rot_z=-20.0)

    # Hanging sea-kelp drapes, calcareous barnacles & reef coral clinging to the wet cliff face
    for kx, ky, kh in ((-2.1, 4.1, 1.8), (-1.4, 4.3, 1.2), (1.5, 4.2, 1.5), (2.3, 3.9, 1.9)):
        add_box((kx, ky - kh * 0.45, 2.78), (0.28, kh, 0.14), kelp, rot_z=kx * 2.5)
    for bx, by, bz in ((-2.4, 1.25, 2.95), (2.3, 1.45, 2.92), (-3.1, 2.6, 2.55), (3.0, 2.4, 2.58)):
        add_box((bx, by, bz), (0.38, 0.34, 0.34), barnacle, rot_y=22.0)
    add_box((-3.2, 0.55, 3.35), (0.52, 0.64, 0.48), coral, rot_y=18.0)
    add_box((3.25, 0.48, 3.30), (0.44, 0.52, 0.42), (244, 168, 74), rot_y=-24.0)

    # 2. Shattered shipwreck prow & curved hull ribs wedged into the left cliff bluff!
    add_box((-4.2, 2.65, 2.45), (0.34, 3.4, 0.34), drift_dark, rot_x=18.0, rot_z=-28.0)
    add_box((-3.6, 2.95, 2.25), (0.28, 2.8, 0.28), drift_mid, rot_x=14.0, rot_z=-20.0)
    add_box((-4.7, 2.25, 2.75), (0.30, 2.5, 0.30), drift_dark, rot_x=22.0, rot_z=-34.0)
    add_box((-4.2, 3.55, 2.85), (1.85, 0.32, 0.24), drift_mid, rot_y=16.0, rot_z=-18.0)
    # Tattered crimson pirate pennant fluttering from the snapped prow spar
    add_box((-4.85, 4.15, 3.05), (1.05, 0.42, 0.08), crimson, rot_y=14.0, rot_z=-10.0)

    # 3. Heavy cross-braced timber mine-shoring archway & pirate skull crest over the cavern mouth
    add_box((-1.82, 2.05, 2.68), (0.48, 4.2, 0.48), drift_mid, rot_z=-4.0)
    add_box((1.82, 2.05, 2.68), (0.48, 4.2, 0.48), drift_mid, rot_z=4.0)
    add_box((0.0, 4.15, 2.68), (4.85, 0.54, 0.62), drift_dark)
    add_box((-1.35, 3.55, 2.68), (0.28, 1.15, 0.34), drift_dark, rot_z=-42.0)
    add_box((1.35, 3.55, 2.68), (0.28, 1.15, 0.34), drift_dark, rot_z=42.0)
    # Iron corner straps & weathered skull-and-cutlass crest nailed to the lintel
    add_box((-1.78, 4.15, 2.98), (0.54, 0.58, 0.08), iron)
    add_box((1.78, 4.15, 2.98), (0.54, 0.58, 0.08), iron)
    add_box((0.0, 4.24, 3.04), (1.28, 0.16, 0.10), (186, 194, 204), rot_z=24.0)
    add_box((0.0, 4.24, 3.04), (1.28, 0.16, 0.10), (186, 194, 204), rot_z=-24.0)
    add_box((0.0, 4.30, 3.12), (0.46, 0.48, 0.28), bone)
    add_box((-0.10, 4.32, 3.26), (0.09, 0.09, 0.05), iron)
    add_box((0.10, 4.32, 3.26), (0.09, 0.09, 0.05), iron)

    # Twin hanging golden ship's lanterns dangling from iron hooks on both sides
    for lx in (-1.22, 1.22):
        add_box((lx, 3.64, 2.96), (0.08, 0.52, 0.08), iron)
        add_box((lx, 3.36, 2.96), (0.42, 0.08, 0.42), iron)
        add_box((lx, 3.10, 2.96), (0.34, 0.44, 0.34), (255, 212, 92), emissive=True)
        add_box((lx, 2.86, 2.96), (0.38, 0.08, 0.38), iron)

    # 4. Deep shadowed sea-cave maw with luminous turquoise-teal tidal shimmer inside!
    add_box((0.0, 1.98, 2.24), (3.35, 4.0, 0.68), (10, 16, 22), emissive=True)
    add_box((0.0, 1.65, 1.90), (2.35, 3.05, 0.18), (22, 108, 126), emissive=True)
    add_box((0.0, 0.14, 2.65), (3.15, 0.12, 1.25), (34, 162, 178), emissive=True)

    # 5. Planked smuggler landing boardwalk, rum barrels, contraband crates & rusted ship's anchor
    for pk in range(4):
        add_box((0.0, 0.08, 3.35 + pk * 0.52), (2.65, 0.12, 0.42), drift_light if pk % 2 == 0 else drift_mid)
    # Rum barrel stack (left)
    add_box((-2.55, 0.48, 3.35), (0.78, 0.96, 0.78), drift_mid, rot_y=20.0)
    add_box((-2.55, 0.30, 3.35), (0.84, 0.11, 0.84), iron, rot_y=20.0)
    add_box((-2.55, 0.68, 3.35), (0.84, 0.11, 0.84), iron, rot_y=20.0)
    add_box((-3.25, 0.44, 3.85), (0.72, 0.88, 0.72), drift_dark, rot_y=-14.0)
    # Contraband crate stack + rusted anchor leaning on right
    add_box((2.55, 0.42, 3.35), (0.90, 0.84, 0.90), drift_dark, rot_y=-22.0)
    add_box((2.65, 1.12, 3.25), (0.64, 0.58, 0.64), drift_light, rot_y=12.0)
    add_box((3.55, 1.05, 3.55), (0.14, 1.85, 0.14), iron, rot_z=18.0)
    add_box((3.72, 1.68, 3.55), (0.62, 0.14, 0.14), iron, rot_z=18.0)
    add_box((3.35, 0.28, 3.55), (0.88, 0.18, 0.16), iron, rot_z=18.0)


def emit_astral_realm_exterior(add_box: BoxEmitter, *, include_dynamic: bool = True) -> None:
    """Astral Realm: octagonal rune pedestal, phantom purple-gold fog gate & floating glyph monoliths."""
    stone_dark = (68, 72, 86)
    stone_mid = (98, 104, 120)
    stone_light = (132, 138, 156)
    # Stepped octagonal-feel stone pedestal with glowing gold astral inlay
    add_box((0.0, 0.18, 0.0), (3.4, 0.36, 3.4), stone_dark)
    add_box((0.0, 0.18, 0.0), (3.4, 0.34, 3.4), stone_dark, rot_y=45.0)
    add_box((0.0, 0.54, 0.0), (2.5, 0.38, 2.5), stone_mid)
    add_box((0.0, 0.90, 0.0), (1.85, 0.34, 1.85), stone_light)
    add_box((0.0, 1.09, 0.0), (1.55, 0.06, 1.55), (250, 208, 86), emissive=True)
    # Four low carved rune corner bollards framing the pedestal
    for bi, (bx_p, bz_p) in enumerate(((-1.35, -1.35), (1.35, -1.35), (-1.35, 1.35), (1.35, 1.35))):
        add_box((bx_p, 0.62, bz_p), (0.34, 0.92, 0.34), stone_mid)
        gem_c = (182, 92, 255) if bi % 2 == 0 else (255, 214, 88)
        add_box((bx_p, 1.12, bz_p), (0.20, 0.16, 0.20), gem_c, emissive=True)

    if include_dynamic:
        # Static wiki snapshot of the purple-and-gold phantom fog gate + 5 floating obsidian glyph monoliths
        add_box((0.0, 2.66, 0.08), (2.28, 3.12, 0.12), (192, 124, 255), emissive=True)
        add_box((0.0, 2.66, -0.08), (2.14, 2.98, 0.10), (252, 214, 96), emissive=True)
        add_box((0.0, 2.66, 0.0), (0.14, 2.92, 1.86), (218, 168, 255), emissive=True)
        for m_i, (m_ang_deg, m_rad, m_h, m_tilt) in enumerate((
            (-135.0, 4.4, 1.95, 11.0),
            (-72.0, 4.0, 2.35, -9.0),
            (-12.0, 4.6, 1.75, 13.0),
            (62.0, 4.2, 2.20, -12.0),
            (132.0, 4.5, 1.85, 8.0),
        )):
            mrad = math.radians(m_ang_deg)
            mx_m = math.cos(mrad) * m_rad
            mz_m = math.sin(mrad) * m_rad
            add_box((mx_m, m_h, mz_m), (0.64, 1.68, 0.56), (26, 24, 38), rot_x=m_tilt, rot_y=m_ang_deg, rot_z=-m_tilt * 0.6)
            add_box((mx_m, m_h + 0.88, mz_m), (0.44, 0.42, 0.40), (48, 40, 68), rot_y=m_ang_deg + 35.0)
            add_box((mx_m, m_h - 0.82, mz_m), (0.36, 0.34, 0.34), (28, 22, 42), rot_y=m_ang_deg - 25.0)
            vein_rgb = (188, 102, 255) if m_i % 2 == 0 else (250, 206, 78)
            add_box((mx_m, m_h + 0.08, mz_m), (0.68, 0.10, 0.60), vein_rgb, rot_x=m_tilt, rot_y=m_ang_deg, rot_z=-m_tilt * 0.6, emissive=True)
            add_box((mx_m, m_h - 0.34, mz_m), (0.66, 0.06, 0.58), (250, 206, 78), rot_x=m_tilt, rot_y=m_ang_deg, rot_z=-m_tilt * 0.6, emissive=True)
            add_box((mx_m, m_h + 0.36, mz_m), (0.66, 0.05, 0.58), (238, 244, 255), rot_x=m_tilt, rot_y=m_ang_deg, rot_z=-m_tilt * 0.6, emissive=True)


def emit_forsaken_chapel_exterior(add_box: BoxEmitter) -> None:
    """Forsaken Chapel: desecrated white-limestone church with staggered weathered ashlar, quoins & leaning cross."""
    limestone = (196, 198, 206)
    limestone_light = (218, 220, 228)
    limestone_mortar = (116, 118, 130)
    stone_trim = (132, 136, 148)
    stone_base = (96, 100, 112)
    plinth_mortar = (58, 60, 70)
    soot_crack = (42, 40, 48)
    dark_vine = (34, 62, 38)
    roof_slate = (36, 56, 104)
    roof_dark = (26, 38, 74)
    tarnished_gold = (176, 148, 66)
    oak_door = (58, 38, 28)
    lead = (22, 24, 32)
    shattered_void = (14, 14, 22)
    sg_sapphire = (42, 92, 192)
    sg_violet = (128, 56, 196)
    sg_ruby = (172, 42, 62)
    sg_amber = (198, 134, 48)
    dim_candle = (214, 178, 126)

    def _emit_ashlar_panel(
        axis: str,
        wall_plane: float,
        out_s: float,
        u0: float,
        u1: float,
        y0: float,
        y1: float,
        n_rows: int,
        n_cols: int,
        shades: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]],
        seed_tag: int,
        *,
        gap_u: float = 0.028,
        gap_y: float = 0.028,
        d_out_std: float = 0.022,
        d_out_boss: float = 0.034,
        in_l_ev: float = 0.0,
        in_l_od: float = 0.0,
        in_r_ev: float = 0.0,
        in_r_od: float = 0.0,
    ) -> None:
        row_pitch = (y1 - y0) / float(n_rows)
        blk_h = max(0.06, row_pitch - gap_y)
        for r in range(n_rows):
            yc = y0 + (r + 0.5) * row_pitch
            is_odd = (r % 2 == 1)
            ra0 = u0 + (in_l_od if is_odd else in_l_ev)
            ra1 = u1 - (in_r_od if is_odd else in_r_ev)
            span_u = ra1 - ra0
            if span_u <= 0.12:
                continue
            eff_cols = max(1, min(n_cols, int(max(1.0, round(span_u / 0.26)))))
            weights = ([0.5] + [1.0] * (eff_cols - 1) + [0.5]) if (is_odd and eff_cols > 1) else ([1.0] * eff_cols)
            pitch_u = span_u / float(eff_cols)
            u_cur = ra0
            prev_sh = -1
            for c_idx, w_col in enumerate(weights):
                seg_w = w_col * pitch_u
                blk_u = max(0.07, seg_w - gap_u)
                uc = u_cur + 0.5 * seg_w
                u_cur += seg_w
                sh_idx = (seed_tag * 13 + r * 7 + c_idx * 11) % 4
                if c_idx > 0 and sh_idx == prev_sh:
                    sh_idx = (sh_idx + 1 + ((r + c_idx) % 2)) % 4
                prev_sh = sh_idx
                bossed = ((seed_tag * 5 + r * 3 + c_idx * 7) % 4 == 2)
                d_in = 0.020 if bossed else 0.012
                d_out = d_out_boss if bossed else d_out_std
                thick = d_in + d_out
                nc = wall_plane + out_s * (0.5 * (d_out - d_in))
                if axis == "z":
                    add_box((uc, yc, nc), (blk_u, blk_h, thick), shades[sh_idx])
                else:
                    add_box((nc, yc, uc), (thick, blk_h, blk_u), shades[sh_idx])

    def _emit_quoins(
        cx_q: float,
        cz_q: float,
        sx_s: float,
        sz_s: float,
        y0: float,
        y1: float,
        n_rows: int,
        q_shades: tuple[tuple[int, int, int], ...],
        seed_tag: int = 0,
        arm_long: float = 0.34,
        arm_short: float = 0.20,
        proud: float = 0.048,
        gap_y: float = 0.028,
    ) -> None:
        row_pitch = (y1 - y0) / float(n_rows)
        qh = max(0.06, row_pitch - gap_y)
        for r in range(n_rows):
            yc = y0 + (r + 0.5) * row_pitch
            even = (r % 2 == 0)
            reach_x = arm_long if even else arm_short
            reach_z = arm_short if even else arm_long
            qx_len = reach_x + proud
            qz_len = reach_z + proud
            px = cx_q + sx_s * (proud - 0.5 * qx_len)
            pz = cz_q + sz_s * (proud - 0.5 * qz_len)
            sh_i = 2 if ((seed_tag * 7 + r * 5) % 9 == 4 and len(q_shades) > 2) else ((r + seed_tag) % 2)
            add_box((px, yc, pz), (qx_len, qh, qz_len), q_shades[sh_i])

    plinth_shades = (
        stone_base,
        (108, 112, 124),
        (84, 88, 100),
        (76, 78, 90),
    )
    nave_shades = (
        limestone,
        (210, 212, 220),
        (180, 182, 192),
        (160, 162, 174),
    )
    gable_shades = (
        limestone_light,
        (228, 230, 238),
        (202, 204, 214),
        (186, 188, 198),
    )
    nave_quoin_shades = (limestone_light, (176, 180, 190), (124, 126, 138))

    # 1. Weathered staggered cut-stone foundation plinth & cracked East-facing steps
    hx_f, hz_f = 2.90, 2.70
    add_box((0.0, 0.105, 0.0), (hx_f * 2.0, 0.53, hz_f * 2.0), plinth_mortar)
    fq_long, fq_short, fq_gap = 0.28, 0.18, 0.026
    for q_i, (sx_s, sz_s) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
        _emit_quoins(
            sx_s * hx_f, sz_s * hz_f, sx_s, sz_s, -0.08, 0.34, n_rows=2,
            q_shades=((106, 110, 122), (84, 88, 100)), seed_tag=q_i,
            arm_long=fq_long, arm_short=fq_short, proud=0.038, gap_y=fq_gap,
        )
    for z_idx, sz_s in enumerate((-1.0, 1.0)):
        _emit_ashlar_panel(
            "z", sz_s * hz_f, sz_s, -hx_f, hx_f, -0.08, 0.34, n_rows=2, n_cols=6,
            shades=plinth_shades, seed_tag=10 + z_idx, gap_u=fq_gap, gap_y=fq_gap,
            d_out_std=0.018, d_out_boss=0.028,
            in_l_ev=fq_long + fq_gap, in_l_od=fq_short + fq_gap,
            in_r_ev=fq_long + fq_gap, in_r_od=fq_short + fq_gap,
        )
    _emit_ashlar_panel(
        "x", -hx_f, -1.0, -hz_f, hz_f, -0.08, 0.34, n_rows=2, n_cols=5,
        shades=plinth_shades, seed_tag=12, gap_u=fq_gap, gap_y=fq_gap,
        d_out_std=0.018, d_out_boss=0.028,
        in_l_ev=fq_short + fq_gap, in_l_od=fq_long + fq_gap,
        in_r_ev=fq_short + fq_gap, in_r_od=fq_long + fq_gap,
    )
    _emit_ashlar_panel(
        "x", hx_f, 1.0, -hz_f, -1.64, -0.08, 0.34, n_rows=2, n_cols=2,
        shades=plinth_shades, seed_tag=13, gap_u=fq_gap, gap_y=fq_gap,
        d_out_std=0.018, d_out_boss=0.028, in_l_ev=fq_short + fq_gap, in_l_od=fq_long + fq_gap,
    )
    _emit_ashlar_panel(
        "x", hx_f, 1.0, 1.64, hz_f, -0.08, 0.34, n_rows=2, n_cols=2,
        shades=plinth_shades, seed_tag=14, gap_u=fq_gap, gap_y=fq_gap,
        d_out_std=0.018, d_out_boss=0.028, in_r_ev=fq_short + fq_gap, in_r_od=fq_long + fq_gap,
    )
    add_box((0.0, 0.44, 0.0), (5.44, 0.14, 5.04), stone_trim)
    add_box((3.28, 0.22, 0.0), (0.68, 0.32, 3.00), stone_trim)
    add_box((3.84, 0.08, 0.0), (0.44, 0.18, 3.20), limestone)

    # 2. Pale weathered limestone nave (x in [-2.40, +1.80], z in [-2.25, +2.25]) with staggered ashlar & corner quoins
    add_box((-0.30, 1.925, 0.0), (4.20, 2.83, 4.50), limestone_mortar)
    nq_long, nq_short, nq_gap = 0.34, 0.20, 0.028
    for q_idx, (px_q, sx_s) in enumerate(((-2.40, -1.0), (1.80, 1.0))):
        for z_idx, (pz_q, sz_s) in enumerate(((-2.25, -1.0), (2.25, 1.0))):
            _emit_quoins(
                px_q, pz_q, sx_s, sz_s, 0.55, 3.30, n_rows=6,
                q_shades=nave_quoin_shades, seed_tag=q_idx * 2 + z_idx + 3,
                arm_long=nq_long, arm_short=nq_short, proud=0.048, gap_y=nq_gap,
            )
    _emit_ashlar_panel(
        "z", 2.25, 1.0, -2.40, 1.80, 0.55, 3.30, n_rows=6, n_cols=5,
        shades=nave_shades, seed_tag=21, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036,
        in_l_ev=nq_long + nq_gap, in_l_od=nq_short + nq_gap,
        in_r_ev=nq_long + nq_gap, in_r_od=nq_short + nq_gap,
    )
    _emit_ashlar_panel(
        "z", -2.25, -1.0, -2.40, 1.80, 0.55, 3.30, n_rows=6, n_cols=5,
        shades=nave_shades, seed_tag=22, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036,
        in_l_ev=nq_long + nq_gap, in_l_od=nq_short + nq_gap,
        in_r_ev=nq_long + nq_gap, in_r_od=nq_short + nq_gap,
    )
    _emit_ashlar_panel(
        "x", -2.40, -1.0, -2.25, 2.25, 0.55, 3.30, n_rows=6, n_cols=5,
        shades=nave_shades, seed_tag=23, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036,
        in_l_ev=nq_short + nq_gap, in_l_od=nq_long + nq_gap,
        in_r_ev=nq_short + nq_gap, in_r_od=nq_long + nq_gap,
    )
    # East sanctuary front wall (+X = 1.80) flanking & topping the ajar oak double doors
    _emit_ashlar_panel(
        "x", 1.80, 1.0, -2.25, -0.82, 0.55, 3.30, n_rows=6, n_cols=2,
        shades=nave_shades, seed_tag=24, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036, in_l_ev=nq_short + nq_gap, in_l_od=nq_long + nq_gap,
    )
    _emit_ashlar_panel(
        "x", 1.80, 1.0, 0.82, 2.25, 0.55, 3.30, n_rows=6, n_cols=2,
        shades=nave_shades, seed_tag=25, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036, in_r_ev=nq_short + nq_gap, in_r_od=nq_long + nq_gap,
    )
    _emit_ashlar_panel(
        "x", 1.80, 1.0, -0.76, 0.76, 2.66, 3.30, n_rows=1, n_cols=2,
        shades=nave_shades, seed_tag=26, gap_u=nq_gap, gap_y=nq_gap,
        d_out_std=0.024, d_out_boss=0.036,
    )
    add_box((0.25, 3.46, 0.0), (5.55, 0.24, 4.95), stone_trim)

    # Dark creeping vines & scorch marks stepped cleanly proud of the ashlar relief
    add_box((-1.65, 0.90, 2.325), (1.28, 0.72, 0.06), dark_vine)
    add_box((1.05, 0.84, -2.325), (1.12, 0.62, 0.06), dark_vine)
    add_box((-2.475, 0.96, 1.15), (0.06, 0.82, 1.04), dark_vine)
    add_box((0.40, 1.62, 2.316), (0.14, 1.38, 0.044), soot_crack, rot_z=14.0)

    # 3. East Colonnade Portico (one column cracked/chipped)
    for idx_c, pz in enumerate((-1.95, -0.78, 0.78, 1.95)):
        add_box((2.58, 0.62, pz), (0.44, 0.20, 0.44), stone_trim)
        col_h = 2.08 if idx_c == 0 else 2.40
        add_box((2.58, 0.72 + col_h * 0.5, pz), (0.28, col_h, 0.28), limestone_light)
        if idx_c != 0:
            add_box((2.58, 3.23, pz), (0.46, 0.20, 0.46), stone_trim)

    # Heavy ajar sanctuary doors + one flickering lantern & one toppled lantern on the steps
    add_box((1.886, 1.56, 0.0), (0.084, 2.02, 1.56), stone_trim)
    add_box((1.950, 1.52, -0.34), (0.036, 1.92, 0.62), oak_door)
    add_box((1.995, 1.52, 0.36), (0.060, 1.92, 0.62), oak_door, rot_y=18.0)
    add_box((2.08, 2.18, 1.18), (0.22, 0.30, 0.22), dim_candle, emissive=True)
    add_box((3.36, 0.50, -1.16), (0.30, 0.20, 0.22), soot_crack, rot_y=28.0, rot_z=78.0)

    # 4. Cracked exterior stained-glass lancets stepped cleanly proud (+0.044..+0.184u) of the limestone ashlar
    cracked_grid = [
        [sg_sapphire, shattered_void, sg_violet],
        [shattered_void, sg_amber, sg_sapphire],
        [sg_ruby, shattered_void, shattered_void],
        [sg_violet, sg_ruby, sg_sapphire],
    ]
    for side_z in (-2.25, 2.25):
        out_s = -1.0 if side_z < 0 else 1.0
        for wx in (-1.35, 0.45):
            add_box((wx, 2.02, side_z + out_s * 0.080), (0.92, 1.52, 0.072), stone_trim)
            add_box((wx, 2.02, side_z + out_s * 0.138), (0.72, 1.32, 0.028), lead)
            for r_i, row in enumerate(cracked_grid):
                py = 2.02 + 0.46 - r_i * 0.31
                for c_i, rgb in enumerate(row):
                    px_l = wx - 0.21 + c_i * 0.21
                    z_p = side_z + out_s * 0.168
                    if rgb == shattered_void:
                        add_box((px_l, py, z_p), (0.17, 0.26, 0.020), shattered_void)
                    else:
                        add_box((px_l, py, z_p), (0.17, 0.26, 0.020), rgb, emissive=True)

    # Shattered West rear sanctuary window matching the desecrated altar end
    add_box((-2.480, 2.04, 0.0), (0.072, 1.56, 1.12), stone_trim)
    add_box((-2.538, 2.04, 0.0), (0.028, 1.36, 0.90), lead)
    for r_i, row in enumerate(cracked_grid):
        py = 2.04 + 0.46 - r_i * 0.31
        for c_i, rgb in enumerate(row):
            pz_l = -0.26 + c_i * 0.26
            if rgb == shattered_void:
                add_box((-2.568, py, pz_l), (0.020, 0.26, 0.21), shattered_void)
            else:
                add_box((-2.568, py, pz_l), (0.020, 0.26, 0.21), rgb, emissive=True)

    # 5. Darkened slate gable roof + textured East/West pediment gables + quoined bell-spire & leaning cross
    roof_tiers = [
        (3.74, 5.9, 0.36, 5.3, roof_dark),
        (4.08, 5.8, 0.36, 4.3, roof_slate),
        (4.42, 5.7, 0.36, 3.2, roof_dark),
        (4.76, 5.6, 0.34, 2.1, roof_slate),
        (5.06, 5.5, 0.30, 1.0, roof_dark),
    ]
    for ry, rx, rh, rz, rcol in roof_tiers:
        add_box((0.20, ry, 0.0), (rx, rh, rz), rcol)
    for g_idx, (gx_p, dir_gx) in enumerate(((2.76, 1.0), (-2.36, -1.0))):
        w_pl_g = gx_p + dir_gx * 0.08
        for t_i, (gy0, gy1, gz_span, g_cols) in enumerate((
            (3.62, 4.24, 3.56, 4),
            (4.26, 4.82, 2.00, 3),
        )):
            add_box((gx_p, (gy0 + gy1) * 0.5, 0.0), (0.16, gy1 - gy0, gz_span), limestone_mortar)
            _emit_ashlar_panel(
                "x", w_pl_g, dir_gx, -gz_span * 0.5 + 0.04, gz_span * 0.5 - 0.04, gy0 + 0.02, gy1 - 0.02,
                n_rows=1, n_cols=g_cols, shades=gable_shades, seed_tag=40 + g_idx * 3 + t_i,
                gap_u=0.024, gap_y=0.018, d_out_std=0.016, d_out_boss=0.024,
            )

    # Quoined weathered-limestone bell-spire + leaning tarnished cross
    add_box((0.20, 5.74, 0.0), (1.12, 1.12, 1.12), limestone_mortar)
    for q_idx, (sx_b, sz_b) in enumerate(((-1.0, -1.0), (-1.0, 1.0), (1.0, -1.0), (1.0, 1.0))):
        _emit_quoins(
            0.20 + sx_b * 0.56, sz_b * 0.56, sx_b, sz_b, 5.22, 6.26, n_rows=3,
            q_shades=nave_quoin_shades, seed_tag=50 + q_idx,
            arm_long=0.22, arm_short=0.15, proud=0.036, gap_y=0.024,
        )
    add_box((0.20, 5.74, 0.0), (1.22, 0.48, 0.48), lead)
    add_box((0.20, 5.74, 0.0), (0.48, 0.48, 1.22), lead)
    add_box((0.20, 6.36, 0.0), (1.24, 0.12, 1.24), stone_trim)
    add_box((0.20, 6.68, 0.0), (0.88, 0.52, 0.88), roof_slate)
    add_box((0.20, 7.18, 0.0), (0.48, 0.54, 0.48), roof_dark)
    add_box((0.26, 7.72, 0.0), (0.12, 0.78, 0.12), tarnished_gold, rot_z=-20.0)
    add_box((0.30, 7.82, 0.0), (0.12, 0.12, 0.52), tarnished_gold, rot_z=-20.0)


TOMB_EXTERIOR_BUILDERS: dict[str, Callable[..., None]] = {
    "sun_tomb": emit_sun_tomb_exterior,
    "echoing_caverns": emit_echoing_caverns_exterior,
    "the_ossuary": emit_ossuary_exterior,
    "shattered_keep": emit_shattered_keep_exterior,
    "smugglers_grotto": emit_smugglers_grotto_exterior,
    "astral_realm": emit_astral_realm_exterior,
    "forsaken_chapel": emit_forsaken_chapel_exterior,
}
