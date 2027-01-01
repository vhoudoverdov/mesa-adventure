"""Flat 2D emblems for the frontier-fort troops, workers and works (`core/fort_garrison.py`, `core/fort_works.py`).

`build_troop_icon(parent, unit_id, x, y, size, order)` returns a root `Entity` scaled to `size` whose children are
flat `quad` / `circle` / `diamond` pieces laid out in a unit tile (-0.5..0.5). Every piece goes through
`ui_layer(ent, order + k)` with a strictly increasing `k`, so stacked pieces never Z-fight. Locked troops are
greyed with `set_troop_icon_dimmed` (a colour scale on the root; no rebuild).
"""
from __future__ import annotations

from typing import Callable

from ursina import Entity, color

from core.fort_garrison import TOWER_UPGRADE_BY_ID, TROOP_BY_ID, TROOP_SPECS, WORKER_BY_ID
from core.fort_works import WORK_BY_ID
from ui.theme import ui_layer as _ui_layer

RGB = tuple[int, int, int]

_STEEL: RGB = (214, 220, 228)
_STEEL_DARK: RGB = (128, 136, 150)
_WOOD: RGB = (128, 86, 48)
_WOOD_DARK: RGB = (86, 56, 30)
_INK: RGB = (26, 22, 20)


def _shade(c: RGB, k: float) -> RGB:
    return tuple(max(0, min(255, int(v * k))) for v in c)  # type: ignore[return-value]


def troop_icon_ids() -> tuple[str, ...]:
    """Unit ids that have a dedicated emblem (all `TROOP_SPECS`, in display order)."""
    return tuple(t.unit_id for t in TROOP_SPECS)


class _Painter:
    """Adds layered flat pieces to an icon root, bumping the render-bin order for every piece."""

    def __init__(self, root: Entity, order: int) -> None:
        self.root = root
        self.order = order
        self.k = 0

    def __call__(self, x: float, y: float, w: float, h: float, c: RGB, rot: float = 0.0, model: str = "quad") -> Entity:
        ent = Entity(parent=self.root, model=model, position=(x, y, 0), scale=(w, h), rotation_z=rot,
                     color=color.rgb32(*c))
        _ui_layer(ent, self.order + self.k)
        self.k += 1
        return ent

    def rounded(self, w: float, h: float, r: float, c: RGB) -> None:
        """Rounded rectangle: a plus of two quads with a circle in each corner."""
        self(0.0, 0.0, w - 2 * r, h, c)
        self(0.0, 0.0, w, h - 2 * r, c)
        for sx in (-1, 1):
            for sy in (-1, 1):
                self(sx * (w / 2 - r), sy * (h / 2 - r), 2 * r, 2 * r, c, model="circle")


# --- emblems (unit tile coordinates; +y up, rotation_z positive = clockwise) ------------------------------
def _militia(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.20, -0.02, 0.055, 0.78, _WOOD)                              # spear shaft
    p(0.20, 0.36, 0.13, 0.22, _STEEL, model="diamond")              # spearhead
    p(0.20, 0.25, 0.12, 0.035, _STEEL_DARK)                         # socket collar
    p(-0.07, -0.06, 0.62, 0.62, ac, model="circle")                 # shield rim
    p(-0.07, -0.06, 0.52, 0.52, ic, model="circle")                 # shield face
    p(-0.07, -0.06, 0.52, 0.06, _shade(ic, 0.7))                    # plank seam
    p(-0.07, -0.06, 0.17, 0.17, _STEEL, model="circle")             # boss


def _crossbowman(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.06, 0.11, 0.70, _WOOD)                                # stock
    p(0.0, -0.36, 0.15, 0.10, _WOOD_DARK)                           # butt
    p(-0.20, 0.17, 0.42, 0.075, ac, rot=12)                         # left limb (tips sweep back)
    p(0.20, 0.17, 0.42, 0.075, ac, rot=-12)                         # right limb
    p(-0.19, 0.07, 0.40, 0.022, _INK, rot=-14)                      # string halves
    p(0.19, 0.07, 0.40, 0.022, _INK, rot=14)
    p(0.0, 0.17, 0.12, 0.12, _STEEL_DARK)                           # prod mount
    p(0.0, 0.14, 0.035, 0.36, _STEEL)                               # bolt
    p(0.0, 0.36, 0.10, 0.14, _STEEL, model="diamond")               # bolt head
    p(0.0, -0.06, 0.05, 0.08, ic)                                   # trigger


def _outrider(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.33, 0.0, 0.04, 0.84, _WOOD)                                 # lance
    p(0.25, 0.32, 0.18, 0.12, ac, model="diamond")                  # pennant
    p(0.24, 0.32, 0.14, 0.05, ac)
    p(-0.12, -0.16, 0.30, 0.52, ic, rot=18)                         # neck
    p(-0.24, -0.12, 0.08, 0.50, ac, rot=18)                         # mane
    p(0.00, 0.12, 0.40, 0.22, ic, rot=32)                           # head, angled down-right
    p(0.13, 0.03, 0.17, 0.17, _shade(ic, 0.85), model="circle")     # muzzle
    p(-0.12, 0.30, 0.08, 0.16, ic, rot=-12)                         # ear
    p(-0.04, 0.16, 0.06, 0.06, _INK, model="circle")                # eye
    p(0.12, 0.03, 0.04, 0.04, _INK, model="circle")                 # nostril


def _medic(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, 0.0, 0.62, 0.62, _shade(ic, 0.86), model="circle")       # soft halo
    p(0.0, 0.0, 0.20, 0.64, ac)                                     # cross
    p(0.0, 0.0, 0.64, 0.20, ac)
    p(0.0, 0.0, 0.12, 0.12, _shade(ac, 1.25), model="circle")


def _shieldwall(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, 0.17, 0.66, 0.34, ac)                                    # rim: upper block
    p(0.0, -0.06, 0.66, 0.78, ac, model="diamond")                  # rim: point
    p(0.0, 0.17, 0.56, 0.27, ic)                                    # face
    p(0.0, -0.06, 0.56, 0.66, ic, model="diamond")
    p(0.0, 0.0, 0.08, 0.66, _shade(ac, 0.85))                       # vertical band
    p(0.0, 0.10, 0.56, 0.06, _shade(ac, 0.85))                      # horizontal band
    p(0.0, 0.08, 0.20, 0.20, _STEEL, model="circle")                # boss
    p(0.0, 0.08, 0.09, 0.09, _STEEL_DARK, model="circle")


def _sapper(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.24, -0.25, 0.30, 0.26, ic)                                  # powder keg
    p(0.24, -0.25, 0.30, 0.04, _shade(ic, 0.6))                     # hoops
    p(0.24, -0.17, 0.30, 0.03, _shade(ic, 0.6))
    p(0.24, -0.33, 0.30, 0.03, _shade(ic, 0.6))
    p(0.30, -0.06, 0.025, 0.14, _INK, rot=20)                       # fuse
    p(0.34, 0.02, 0.16, 0.16, ac, model="diamond")                  # spark
    p(0.34, 0.02, 0.16, 0.16, ac, rot=45, model="diamond")
    p(0.34, 0.02, 0.06, 0.06, (255, 246, 200), model="circle")
    p(-0.10, -0.04, 0.07, 0.74, _WOOD, rot=-32)                     # hammer haft
    p(-0.27, -0.33, 0.10, 0.10, _WOOD_DARK, model="circle")         # pommel
    p(0.06, 0.21, 0.42, 0.17, _STEEL, rot=-32)                      # hammer head
    p(0.06, 0.21, 0.10, 0.19, _STEEL_DARK, rot=-32)                 # eye band


def _ballista(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.37, 0.70, 0.07, _WOOD_DARK)                           # base beam
    p(-0.13, -0.20, 0.06, 0.40, _WOOD, rot=-20)                     # legs
    p(0.13, -0.20, 0.06, 0.40, _WOOD, rot=20)
    p(0.0, 0.05, 0.66, 0.11, ic)                                    # carriage
    p(-0.12, 0.05, 0.07, 0.66, _WOOD)                               # bow arms (vertical)
    p(-0.12, 0.38, 0.09, 0.05, ac)
    p(-0.12, -0.28, 0.09, 0.05, ac)
    p(0.04, 0.05, 0.72, 0.05, ac)                                   # big bolt
    p(0.40, 0.05, 0.14, 0.14, ac, model="diamond")
    p(-0.29, 0.10, 0.08, 0.05, _shade(ac, 0.8), rot=-30)            # fletching
    p(-0.29, 0.00, 0.08, 0.05, _shade(ac, 0.8), rot=30)


def _captain(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(-0.10, 0.27, 0.24, 0.18, ic, model="circle")                  # plume
    p(-0.24, 0.22, 0.20, 0.14, ic, rot=-20, model="circle")
    p(0.03, 0.30, 0.18, 0.14, _shade(ic, 1.2), model="circle")
    p(0.0, -0.04, 0.52, 0.52, _STEEL, model="circle")               # helm dome
    p(0.0, -0.20, 0.52, 0.24, _STEEL)                               # cheek plates
    p(0.0, -0.08, 0.40, 0.06, _INK)                                 # visor slit
    p(0.0, -0.17, 0.06, 0.16, _STEEL_DARK)                          # nasal
    p(0.0, 0.08, 0.16, 0.16, ac, model="diamond")                   # brow star
    p(0.0, 0.08, 0.16, 0.16, ac, rot=45, model="diamond")
    for dx in (-0.12, 0.0, 0.12):                                   # little crown band
        p(dx, -0.33, 0.07, 0.09, ac, model="diamond")
    p(0.0, -0.36, 0.34, 0.04, ac)


def _woodcutter(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.30, 0.66, 0.20, ac)                                   # log
    p(0.33, -0.30, 0.20, 0.20, _shade(ac, 1.35), model="circle")    # cut end
    p(0.33, -0.30, 0.09, 0.09, _shade(ac, 0.8), model="circle")
    p(-0.04, 0.06, 0.07, 0.68, _WOOD, rot=28)                       # axe haft
    p(0.05, 0.26, 0.30, 0.20, _STEEL_DARK, rot=28)                  # axe head
    p(-0.10, 0.34, 0.10, 0.30, _STEEL, rot=28)                      # bit


def _miner(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(-0.22, -0.28, 0.34, 0.26, ic, model="diamond")                # ore heap
    p(0.02, -0.30, 0.36, 0.28, _shade(ic, 0.8), model="diamond")
    p(0.02, -0.28, 0.12, 0.12, ac, model="diamond")                 # vein
    p(-0.22, -0.26, 0.09, 0.09, ac, model="diamond")
    p(0.08, 0.04, 0.07, 0.72, _WOOD, rot=-35)                       # pick haft
    p(0.12, 0.33, 0.30, 0.09, _STEEL, rot=-52 + 90)                 # pick arms
    p(0.33, 0.14, 0.30, 0.09, _STEEL, rot=72)
    p(0.25, 0.27, 0.13, 0.13, _STEEL_DARK, model="circle")          # eye


def _herbalist(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.05, 0.045, 0.66, _shade(ic, 0.75))                    # stem
    for y, w in ((-0.12, 0.34), (0.06, 0.28)):                      # paired leaves
        p(-0.16, y, w, 0.15, ic, rot=28, model="circle")
        p(0.16, y, w, 0.15, _shade(ic, 1.2), rot=-28, model="circle")
    for dx, dy in ((-0.09, 0.27), (0.09, 0.27), (0.0, 0.36), (0.0, 0.19)):   # flower
        p(dx, dy, 0.16, 0.16, ac, model="circle")
    p(0.0, 0.27, 0.10, 0.10, _WOOD, model="circle")
    p(0.0, -0.36, 0.34, 0.08, _WOOD)                                # basket rim


# --- Works ------------------------------------------------------------------------------------------------------
def _house(p: _Painter, x: float, w: float, h: float, wall: RGB, roof: RGB) -> None:
    p(x, -0.30 + h * 0.5, w, h, wall)
    for i in range(4):                                                  # stepped gable
        p(x, -0.27 + h + i * 0.06, (w + 0.12) * (1.0 - i * 0.24), 0.07, _shade(roof, 1.0 + 0.08 * i))


def _storehouse(p: _Painter, ic: RGB, ac: RGB) -> None:
    _house(p, 0.0, 0.58, 0.32, ic, ac)
    p(0.0, -0.19, 0.24, 0.24, _WOOD_DARK)
    p(0.0, -0.19, 0.03, 0.24, _shade(ic, 1.3))


def _cottages(p: _Painter, ic: RGB, ac: RGB) -> None:
    _house(p, 0.17, 0.32, 0.26, _shade(ic, 0.85), _shade(ac, 0.8))
    _house(p, -0.15, 0.36, 0.30, ic, ac)
    p(-0.15, -0.22, 0.10, 0.17, _WOOD_DARK)
    p(0.20, -0.18, 0.08, 0.08, (255, 218, 130))


def _market(p: _Painter, ic: RGB, ac: RGB) -> None:
    for x in (-0.28, 0.28):
        p(x, -0.06, 0.05, 0.50, _WOOD_DARK)
    for i in range(5):
        p(-0.28 + i * 0.14, 0.20, 0.14, 0.20, ic if i % 2 == 0 else (240, 230, 206))
    p(0.0, -0.18, 0.60, 0.12, _WOOD)
    for x, rgb in ((-0.18, (206, 74, 52)), (0.0, ac), (0.18, (94, 152, 82))):
        p(x, -0.08, 0.14, 0.09, rgb)


def _mast(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.02, 0.06, 0.66, _WOOD)
    p(0.0, -0.32, 0.30, 0.08, _STEEL_DARK)
    p(0.0, 0.18, 0.56, 0.05, _WOOD_DARK)
    p(-0.19, 0.06, 0.17, 0.18, ic)
    p(0.19, 0.06, 0.17, 0.18, ac)
    p(0.0, 0.33, 0.12, 0.10, (255, 222, 120))


def _infirmary(p: _Painter, ic: RGB, ac: RGB) -> None:
    _house(p, 0.0, 0.58, 0.32, (232, 224, 204), ic)
    p(0.0, -0.14, 0.09, 0.26, ac)
    p(0.0, -0.14, 0.26, 0.09, ac)


def _drill_yard(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.06, 0.06, 0.58, _WOOD_DARK)
    p(0.0, 0.05, 0.52, 0.06, _WOOD)
    p(0.0, 0.00, 0.26, 0.34, ac)
    p(0.0, 0.27, 0.18, 0.18, _shade(ac, 1.12))
    p(0.0, 0.01, 0.13, 0.13, (196, 62, 52))


def _workshop(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.20, 0.64, 0.12, _WOOD)
    for rot in (0, 30, 60):
        p(0.0, 0.05, 0.42, 0.42, _shade(_STEEL, 0.86 + rot * 0.002), rot=rot)
    p(0.0, 0.05, 0.12, 0.12, ac)


def _beacon(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.14, 0.32, 0.40, _STEEL_DARK)
    p(0.0, 0.07, 0.44, 0.07, _STEEL)
    p(0.0, 0.20, 0.28, 0.24, (240, 122, 42))
    p(0.0, 0.20, 0.15, 0.32, (255, 222, 120))


def _royal_road(p: _Painter, ic: RGB, ac: RGB) -> None:
    for i, w in enumerate((0.62, 0.50, 0.38, 0.26)):
        p(0.0, -0.28 + i * 0.13, w, 0.12, _shade(ic, 1.0 + 0.10 * (i % 2)))
    p(0.0, 0.27, 0.20, 0.20, ac, rot=45)


def _war_college(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, 0.02, 0.46, 0.46, ic)
    p(0.0, -0.26, 0.26, 0.14, ic)
    for rot in (45, -45):
        p(0.0, 0.02, 0.07, 0.60, _STEEL, rot=rot)
    p(0.0, 0.02, 0.14, 0.14, ac, rot=45)


def _archer_tower(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.10, 0.36, 0.48, ic)
    for dx in (-0.16, 0.0, 0.16):
        p(dx, 0.20, 0.10, 0.14, _shade(ic, 1.15))
    p(0.0, -0.06, 0.07, 0.20, _INK)
    p(0.24, 0.10, 0.05, 0.56, ac, rot=-35)
    p(0.36, 0.27, 0.11, 0.11, _STEEL, rot=-35, model="diamond")


def _ballista_bastion(p: _Painter, ic: RGB, ac: RGB) -> None:
    p(0.0, -0.24, 0.56, 0.24, ic)
    for dx in (-0.22, 0.0, 0.22):
        p(dx, -0.08, 0.12, 0.10, _shade(ic, 1.15))
    p(0.0, 0.12, 0.56, 0.09, _WOOD)
    p(0.0, 0.16, 0.08, 0.46, _STEEL)
    p(0.0, 0.36, 0.16, 0.14, ac, model="diamond")


def _tower_upgrade(p: _Painter, ic: RGB, ac: RGB, *, tier: int = 1) -> None:
    p(0.0, -0.10, 0.42, 0.52, ic)
    for dx in (-0.18, 0.0, 0.18):
        p(dx, 0.22, 0.11, 0.14, _shade(ic, 1.2))
    p(0.0, -0.08, 0.07, 0.22, _INK)
    if tier >= 2:
        p(0.0, 0.08, 0.22, 0.06, _INK)
    if tier >= 3:
        p(0.0, 0.32, 0.46, 0.07, _STEEL)
        p(0.0, 0.34, 0.07, 0.24, ac)


_EMBLEMS: dict[str, Callable[[_Painter, RGB, RGB], None]] = {
    "militia": _militia, "crossbowman": _crossbowman, "outrider": _outrider, "medic": _medic,
    "shieldwall": _shieldwall, "sapper": _sapper, "ballista": _ballista, "captain": _captain,
    "woodcutter": _woodcutter, "miner": _miner, "herbalist": _herbalist,
    "storehouse": _storehouse, "cottages": _cottages, "market": _market, "mast": _mast, "infirmary": _infirmary,
    "drill_yard": _drill_yard, "workshop": _workshop, "archer_tower": _archer_tower,
    "ballista_bastion": _ballista_bastion, "beacon": _beacon, "royal_road": _royal_road,
    "war_college": _war_college,
    "tower_lv1": lambda p, ic, ac: _tower_upgrade(p, ic, ac, tier=1),
    "tower_lv2": lambda p, ic, ac: _tower_upgrade(p, ic, ac, tier=2),
    "tower_lv3": lambda p, ic, ac: _tower_upgrade(p, ic, ac, tier=3),
}


def build_troop_icon(parent: Entity, unit_id: str, x: float, y: float, size: float = 0.06, order: int = 150) -> Entity:
    """Build the emblem for `unit_id` centred at (x, y) under `parent`; returns its root entity."""
    spec = TROOP_BY_ID.get(unit_id) or WORKER_BY_ID.get(unit_id) or WORK_BY_ID.get(unit_id) or TOWER_UPGRADE_BY_ID.get(unit_id)
    ic: RGB = spec.icon_rgb if spec else (150, 140, 120)
    ac: RGB = spec.accent_rgb if spec else (230, 220, 190)
    root = Entity(parent=parent, position=(x, y, 0), scale=(size, size, 1))
    p = _Painter(root, order)
    p.rounded(1.0, 1.0, 0.16, (30, 24, 20))                         # dark border
    tile = ic if unit_id == "medic" else _shade(ic, 0.42)
    p.rounded(0.90, 0.90, 0.12, tile)
    p(0.0, 0.30, 0.66, 0.16, _shade(tile, 1.18))                    # soft top sheen
    _EMBLEMS.get(unit_id, _militia)(p, ic, ac)
    return root


def set_troop_icon_dimmed(icon_root: Entity, dimmed: bool) -> None:
    """Grey-and-fade the whole emblem (locked unit) or restore full colour."""
    if dimmed:
        icon_root.setColorScale(0.42, 0.42, 0.44, 0.62)
    else:
        icon_root.clearColorScale()
