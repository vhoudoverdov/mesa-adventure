"""Ursina 3D visuals for The Pinecrest Inn's purchasable backyard refining stations.

Each station (`herb_rack`, `aging_cask`, `smelting_crucible`) is built from pure box
specifications (`*_boxes()`) so headless unit tests can verify zero same-normal coplanar
faces without booting Ursina. Stations stay hidden until unlocked from Bramwell.
"""
from __future__ import annotations

import math
from typing import Collection

from core.inn_stations_site import STATION_SITES, StationSite

# Pure box spec: (pos, scale, rgb, rot_xyz, emissive, fx_tag)
BoxSpec = tuple[
    tuple[float, float, float],
    tuple[float, float, float],
    tuple[int, int, int],
    tuple[float, float, float],
    bool,
    str,
]

# Shared Alpine stone, timber, iron, and glow palettes matching `_add_tavern_exterior`
STONE_DARK = (86, 90, 98)
STONE_MID = (114, 118, 126)
STONE_SOOT = (66, 64, 70)
TIMBER_DARK = (78, 50, 32)
TIMBER_MID = (118, 76, 46)
TIMBER_WARM = (146, 98, 58)
ROOF_SHINGLE = (84, 54, 40)
IRON_DARK = (46, 48, 56)
CRUCIBLE_IRON = (58, 60, 70)
BRASS = (196, 152, 68)
BRASS_BRIGHT = (228, 186, 86)
CASK_OAK = (128, 82, 46)
CASK_HEAD = (104, 66, 38)
WICKER = (164, 126, 76)
WICKER_DARK = (132, 96, 54)
TWINE = (188, 162, 114)
HERB_STEM = (88, 122, 62)
WAX_CRIMSON = (168, 44, 44)
ELIXIR_GLOW = (224, 148, 255)
GLASS_LIGHT = (194, 224, 232)
CORK = (158, 118, 74)
POT_RED = (204, 62, 68)
POT_VIOLET = (124, 78, 198)
EMBER_GLOW = (255, 116, 36)
FLAME_CORE = (255, 212, 84)
MOLTEN_GLOW = (255, 164, 48)
SHINY_GOLD = (238, 200, 92)
ORE_COPPER = (168, 102, 66)

_HERB_PALETTE: tuple[tuple[tuple[int, int, int], tuple[int, int, int]], ...] = (
    ((78, 146, 86), (126, 194, 118)),    # valley sage
    ((188, 154, 58), (242, 212, 96)),    # golden chamomile
    ((132, 88, 168), (188, 142, 224)),   # twilight lavender
    ((166, 62, 66), (220, 104, 98)),     # rosehip crimson
    ((74, 156, 148), (130, 214, 202)),   # frost-mint teal
)


def _spec(
    pos: tuple[float, float, float],
    scale: tuple[float, float, float],
    rgb: tuple[int, int, int],
    rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    emissive: bool = False,
    fx_tag: str = "",
) -> BoxSpec:
    return (pos, scale, rgb, rot, emissive, fx_tag)


def herb_rack_boxes() -> list[BoxSpec]:
    """Alpine timber herb drying rack with pitched shingle rain-hood, hung bundles, and herb basket."""
    boxes: list[BoxSpec] = [
        # Sunk cut-stone sleepers & central flagstone pad (no slope gaps)
        _spec((-0.98, -0.09, 0.0), (0.26, 0.42, 0.96), STONE_DARK),
        _spec((0.98, -0.09, 0.0), (0.26, 0.42, 0.96), STONE_DARK),
        _spec((0.0, -0.11, 0.0), (1.66, 0.38, 0.72), STONE_MID),
        # Upright mortised timber posts resting flush on sleeper tops (y = 0.12..1.88)
        _spec((-0.98, 1.00, 0.0), (0.16, 1.76, 0.16), TIMBER_DARK),
        _spec((0.98, 1.00, 0.0), (0.16, 1.76, 0.16), TIMBER_DARK),
        # Stepped foot collars (y = 0.14..0.28, clearing y = 0.12 by 0.02u)
        _spec((-0.98, 0.21, 0.0), (0.22, 0.14, 0.44), TIMBER_MID),
        _spec((0.98, 0.21, 0.0), (0.22, 0.14, 0.44), TIMBER_MID),
        # Upper & lower horizontal drying cross-poles cleanly spanning between posts (x in [-0.90, +0.90])
        _spec((0.0, 1.64, 0.0), (1.80, 0.08, 0.08), TIMBER_WARM),
        _spec((0.0, 0.96, 0.0), (1.80, 0.08, 0.08), TIMBER_WARM),
        # Top header beam (y = 1.88..2.02) & pitched Alpine shingle rain-hood
        _spec((0.0, 1.95, 0.0), (2.30, 0.14, 0.18), TIMBER_DARK),
        _spec((0.0, 2.17, 0.0), (2.46, 0.14, 0.14), TIMBER_DARK),
        # Construct-buildings roof sign law: -Z slab rot_x = -pitch, +Z slab rot_x = +pitch
        _spec((0.0, 2.04, -0.34), (2.38, 0.09, 0.62), ROOF_SHINGLE, rot=(-24.0, 0.0, 0.0)),
        _spec((0.0, 2.04, 0.34), (2.38, 0.09, 0.62), ROOF_SHINGLE, rot=(24.0, 0.0, 0.0)),
        # Wicker harvest basket resting flush on stone pad (y = 0.08), stepped forward of hanging bundles
        _spec((-0.52, 0.22, -0.24), (0.38, 0.28, 0.28), WICKER),
        _spec((-0.52, 0.39, -0.24), (0.42, 0.06, 0.32), WICKER_DARK),
        _spec((-0.52, 0.46, -0.24), (0.30, 0.08, 0.22), _HERB_PALETTE[0][0]),
    ]
    # Hanging dried herb bundles: 5 on upper pole (bottom y=1.60), 4 staggered on lower pole (bottom y=0.92)
    upper_xs = (-0.68, -0.34, 0.0, 0.34, 0.68)
    lower_xs = (-0.51, -0.17, 0.17, 0.51)
    for row_idx, (pole_bottom, xs) in enumerate(((1.60, upper_xs), (0.92, lower_xs))):
        for idx, hx in enumerate(xs):
            leaf_rgb, tip_rgb = _HERB_PALETTE[(idx + row_idx * 2) % len(_HERB_PALETTE)]
            body_h = 0.24 + (idx % 2) * 0.04
            boxes.append(_spec((hx, pole_bottom - 0.03, 0.0), (0.04, 0.06, 0.04), TWINE))
            boxes.append(_spec((hx, pole_bottom - 0.12, 0.0), (0.07, 0.12, 0.07), HERB_STEM))
            boxes.append(_spec((hx, pole_bottom - 0.18 - body_h * 0.5, 0.0), (0.17, body_h, 0.15), leaf_rgb))
            boxes.append(_spec((hx, pole_bottom - 0.18 - body_h - 0.035, 0.0), (0.11, 0.07, 0.10), tip_rgb))
    return boxes


def aging_cask_boxes() -> list[BoxSpec]:
    """Horizontal iron-hooped oak Elixir Aging Cask on timber cradle with brass spigot & elixir crate."""
    cx = -0.22
    boxes: list[BoxSpec] = [
        # Sunk cut-stone plinth (y in [-0.30, +0.14])
        _spec((0.0, -0.08, 0.0), (2.04, 0.44, 1.32), STONE_MID),
        # Timber cradle cross-chocks (y in [0.14, 0.54]) & side retaining rails (y in [0.54, 0.68])
        _spec((cx - 0.40, 0.34, 0.0), (0.16, 0.40, 0.92), TIMBER_DARK),
        _spec((cx + 0.40, 0.34, 0.0), (0.16, 0.40, 0.92), TIMBER_DARK),
        _spec((cx, 0.61, -0.48), (1.04, 0.14, 0.12), TIMBER_MID),
        _spec((cx, 0.61, 0.48), (1.04, 0.14, 0.12), TIMBER_MID),
        # Horizontal oak cask belly (y in [0.54, 1.38], x in [-0.85, +0.41], z in [-0.42, +0.42])
        _spec((cx, 0.96, 0.0), (1.26, 0.84, 0.84), CASK_OAK),
        # Flush-butted oak barrel heads outside belly ends
        _spec((cx - 0.66, 0.96, 0.0), (0.06, 0.72, 0.72), CASK_HEAD),
        _spec((cx + 0.66, 0.96, 0.0), (0.06, 0.72, 0.72), CASK_HEAD),
        # Four proud wrought-iron barrel hoops (+0.02u proud on all 4 sides of belly)
        _spec((cx - 0.50, 0.96, 0.0), (0.07, 0.88, 0.88), IRON_DARK),
        _spec((cx - 0.22, 0.96, 0.0), (0.07, 0.88, 0.88), IRON_DARK),
        _spec((cx + 0.22, 0.96, 0.0), (0.07, 0.88, 0.88), IRON_DARK),
        _spec((cx + 0.50, 0.96, 0.0), (0.07, 0.88, 0.88), IRON_DARK),
        # Brass tap spigot on South (-Z) front face (z <= -0.42, cleanly clear of belly)
        _spec((cx, 0.80, -0.46), (0.14, 0.14, 0.08), BRASS),
        _spec((cx, 0.80, -0.57), (0.07, 0.07, 0.14), BRASS),
        _spec((cx, 0.73, -0.61), (0.05, 0.07, 0.05), BRASS_BRIGHT),
        _spec((cx, 0.86, -0.56), (0.16, 0.04, 0.04), BRASS_BRIGHT),
        # Wax-sealed top bung & glowing elixir crystal stopper (y >= 1.38)
        _spec((cx, 1.42, 0.0), (0.20, 0.08, 0.20), WAX_CRIMSON),
        _spec((cx, 1.50, 0.0), (0.11, 0.08, 0.11), ELIXIR_GLOW, emissive=True),
        # Side wooden apothecary crate on East end of plinth (x in [0.50, 0.94], y in [0.14, 0.64])
        _spec((0.72, 0.39, 0.0), (0.44, 0.50, 0.62), TIMBER_WARM),
        # Stoppered crimson Draught & violet Elixir bottles standing on crate top (y = 0.64)
        _spec((0.64, 0.78, -0.12), (0.14, 0.28, 0.14), POT_RED),
        _spec((0.64, 0.96, -0.12), (0.08, 0.08, 0.08), GLASS_LIGHT),
        _spec((0.64, 1.025, -0.12), (0.06, 0.05, 0.06), CORK),
        _spec((0.80, 0.80, 0.12), (0.14, 0.32, 0.14), POT_VIOLET),
        _spec((0.80, 1.00, 0.12), (0.08, 0.08, 0.08), GLASS_LIGHT),
        _spec((0.80, 1.065, 0.12), (0.06, 0.05, 0.06), CORK),
    ]
    return boxes


def smelting_crucible_boxes() -> list[BoxSpec]:
    """Stone-and-iron backyard Smelting Crucible furnace with glowing embers, molten pot & ingot mold."""
    fx = -0.24
    boxes: list[BoxSpec] = [
        # Sunk granite hearth plinth (y in [-0.30, +0.16])
        _spec((0.0, -0.07, 0.0), (2.16, 0.46, 1.68), STONE_DARK),
        # Stone masonry furnace housing framing an open South (-Z) fire-box (y in [0.16, 1.04])
        _spec((fx, 0.60, 0.50), (1.12, 0.88, 0.28), STONE_SOOT),          # back wall (z in [0.36, 0.64])
        _spec((fx - 0.42, 0.60, -0.02), (0.28, 0.88, 0.76), STONE_SOOT),  # left pier (z in [-0.40, 0.36])
        _spec((fx + 0.42, 0.60, -0.02), (0.28, 0.88, 0.76), STONE_SOOT),  # right pier (z in [-0.40, 0.36])
        _spec((fx, 0.90, -0.27), (0.56, 0.28, 0.26), STONE_MID),          # front fire-arch lintel (y in [0.76, 1.04])
        # Glowing ember coal bed & flickering flame core inside fire-box
        _spec((fx, 0.25, -0.01), (0.50, 0.18, 0.68), EMBER_GLOW, emissive=True, fx_tag="ember"),
        _spec((fx, 0.48, -0.04), (0.24, 0.28, 0.24), FLAME_CORE, emissive=True, fx_tag="flame"),
        # Heavy iron hearth collar resting on top of furnace (y in [1.04, 1.16])
        _spec((fx, 1.10, 0.12), (1.20, 0.12, 1.12), IRON_DARK),
        # Tapered graphite-iron smelting crucible pot (y in [1.16, 1.68]) + pouring spout
        _spec((fx, 1.28, 0.04), (0.56, 0.24, 0.56), CRUCIBLE_IRON),
        _spec((fx, 1.54, 0.04), (0.72, 0.28, 0.72), CRUCIBLE_IRON),
        _spec((fx, 1.62, -0.37), (0.18, 0.12, 0.10), IRON_DARK),
        # Glowing molten metal surface atop crucible (y in [1.68, 1.73])
        _spec((fx, 1.705, 0.04), (0.54, 0.05, 0.54), MOLTEN_GLOW, emissive=True, fx_tag="molten"),
        # Short stone-and-iron exhaust flue behind crucible (z in [0.42, 0.68], 0.02u clear of crucible bowl)
        _spec((fx, 1.62, 0.55), (0.44, 0.92, 0.26), STONE_SOOT),
        _spec((fx, 2.16, 0.55), (0.54, 0.16, 0.36), IRON_DARK),
        # East casting pedestal with iron ingot mold, gleaming refined ingot & raw ore chunk
        _spec((0.70, 0.42, -0.06), (0.52, 0.52, 0.78), STONE_MID),
        _spec((0.70, 0.72, -0.14), (0.38, 0.08, 0.46), IRON_DARK),
        _spec((0.70, 0.805, -0.14), (0.22, 0.09, 0.32), SHINY_GOLD),
        _spec((0.70, 0.76, 0.20), (0.18, 0.16, 0.18), ORE_COPPER),
    ]
    return boxes


HIVE_CREAM = (218, 194, 134)
HIVE_HONEY = (232, 178, 54)
BEE_GOLD = (244, 206, 52)


def apiary_hive_boxes() -> list[BoxSpec]:
    """Wooden Langstroth beehive on a stone pad with pitched shingle cap, honey landing board & buzzing bees."""
    return [
        # Sunk flagstone pad (y in [-0.28, +0.12])
        _spec((0.0, -0.08, 0.0), (1.36, 0.40, 1.12), STONE_MID),
        # Four timber legs resting on stone pad (y = 0.12..0.44)
        _spec((-0.40, 0.28, -0.30), (0.12, 0.32, 0.12), TIMBER_DARK),
        _spec((0.40, 0.28, -0.30), (0.12, 0.32, 0.12), TIMBER_DARK),
        _spec((-0.40, 0.28, 0.30), (0.12, 0.32, 0.12), TIMBER_DARK),
        _spec((0.40, 0.28, 0.30), (0.12, 0.32, 0.12), TIMBER_DARK),
        # Stand deck (y = 0.44..0.54)
        _spec((0.0, 0.49, 0.0), (1.02, 0.10, 0.82), TIMBER_MID),
        # Lower brood box (y = 0.54..0.94)
        _spec((0.0, 0.74, 0.0), (0.82, 0.40, 0.68), HIVE_CREAM),
        # Front landing board & dark entrance slot (clear of front face z=-0.34)
        _spec((0.0, 0.57, -0.40), (0.56, 0.05, 0.12), TIMBER_WARM),
        _spec((0.0, 0.62, -0.355), (0.36, 0.05, 0.03), IRON_DARK),
        # Upper honey super (stepped slightly narrower so no coplanar faces; y = 0.94..1.28)
        _spec((0.0, 1.11, 0.0), (0.76, 0.34, 0.62), HIVE_HONEY),
        # Overhanging pitched shingle roof cap (y = 1.28..1.38 + sloped eaves)
        _spec((0.0, 1.33, 0.0), (0.98, 0.10, 0.84), TIMBER_DARK),
        _spec((0.0, 1.44, -0.22), (1.02, 0.08, 0.48), ROOF_SHINGLE, rot=(-18.0, 0.0, 0.0)),
        _spec((0.0, 1.44, 0.22), (1.02, 0.08, 0.48), ROOF_SHINGLE, rot=(18.0, 0.0, 0.0)),
        _spec((0.0, 1.54, 0.0), (1.06, 0.08, 0.12), TIMBER_DARK),
        # Side wax-pot resting on the flagstone pad (sunk 0.02u into pad to avoid coplanar bottom with legs)
        _spec((0.52, 0.22, -0.22), (0.20, 0.24, 0.20), WICKER),
        _spec((0.52, 0.365, -0.22), (0.16, 0.05, 0.16), HIVE_HONEY),
        # Two tiny animated bees hovering near the landing board
        _spec((-0.24, 0.82, -0.58), (0.05, 0.04, 0.07), BEE_GOLD, emissive=True, fx_tag="bee1"),
        _spec((0.22, 0.94, -0.54), (0.05, 0.04, 0.07), BEE_GOLD, emissive=True, fx_tag="bee2"),
    ]


STATION_BOX_BUILDERS = {
    "herb_rack": herb_rack_boxes,
    "aging_cask": aging_cask_boxes,
    "smelting_crucible": smelting_crucible_boxes,
    "apiary_hive": apiary_hive_boxes,
}


def site_ground_y(site: StationSite, height_fn) -> float:
    """Highest ground under a station footprint so its plinth never sits buried on a slope."""
    return max(
        float(height_fn(site.x + sx * site.half_x, site.z + sz * site.half_z))
        for sx in (-1.0, 0.0, 1.0)
        for sz in (-1.0, 0.0, 1.0)
    )


class InnStationsVisual:
    """Live Ursina props behind The Pinecrest Inn; each station is hidden until purchased."""

    def __init__(self, parent, height_fn) -> None:
        from ursina import Entity, color
        from ursina.shaders import lit_with_shadows_shader, unlit_shader

        self._roots: dict[str, Entity] = {}
        self._sites: dict[str, StationSite] = {}
        self._unlocked: frozenset[str] = frozenset()
        self._in_range: dict[str, bool] = {}
        self._flame_ent: Entity | None = None
        self._molten_ent: Entity | None = None
        self._bee_ents: list[Entity] = []

        for site in STATION_SITES:
            gy = site_ground_y(site, height_fn)
            root = Entity(parent=parent, position=(site.x, gy, site.z), rotation_y=site.rot_deg, enabled=False)
            for pos, scale, rgb, rot, emissive, fx_tag in STATION_BOX_BUILDERS[site.station_id]():
                ent = Entity(
                    parent=root,
                    model="cube",
                    position=pos,
                    scale=scale,
                    rotation=rot,
                    color=color.rgb32(*rgb),
                    shader=unlit_shader if emissive else lit_with_shadows_shader,
                    unlit=emissive,
                )
                if fx_tag == "flame":
                    self._flame_ent = ent
                elif fx_tag == "molten":
                    self._molten_ent = ent
                elif fx_tag in ("bee1", "bee2"):
                    self._bee_ents.append(ent)
            self._roots[site.station_id] = root
            self._sites[site.station_id] = site
            self._in_range[site.station_id] = True

    def sync(self, unlocked: Collection[str]) -> None:
        """Show only the stations currently purchased from Bramwell."""
        key = frozenset(sid for sid in unlocked if sid in self._roots)
        if key == self._unlocked:
            return
        self._unlocked = key
        for sid, root in self._roots.items():
            root.enabled = (sid in self._unlocked) and self._in_range.get(sid, True)

    def set_cull(self, px: float, pz: float, prop_r2: float) -> None:
        """Distance-cull unlocked station roots at 10 Hz alongside other overworld fixtures."""
        for sid, root in self._roots.items():
            site = self._sites[sid]
            near = ((site.x - px) ** 2 + (site.z - pz) ** 2) <= prop_r2
            self._in_range[sid] = near
            want = near and (sid in self._unlocked)
            if root.enabled != want:
                root.enabled = want

    def update(self, time_s: float) -> None:
        """Gentle ember & molten metal pulse on the Smelting Crucible and buzzing bees on the Apiary."""
        crucible = self._roots.get("smelting_crucible")
        if crucible is not None and crucible.enabled:
            if self._flame_ent is not None:
                f = 0.90 + 0.16 * math.sin(time_s * 7.5)
                self._flame_ent.scale_y = 0.28 * f
                self._flame_ent.y = 0.34 + 0.14 * f
            if self._molten_ent is not None:
                self._molten_ent.y = 1.705 + 0.008 * math.sin(time_s * 3.2)
        hive = self._roots.get("apiary_hive")
        if hive is not None and hive.enabled and self._bee_ents:
            for i, bee in enumerate(self._bee_ents):
                phase = time_s * (3.4 + i * 0.9) + i * 2.1
                bee.x = (-0.22 if i == 0 else 0.20) + 0.14 * math.sin(phase)
                bee.y = (0.82 if i == 0 else 0.94) + 0.08 * math.cos(phase * 1.4)
                bee.z = -0.56 + 0.08 * math.cos(phase * 0.8)
