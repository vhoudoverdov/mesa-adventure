"""The Host's four strongholds on the Far Shore (`core/host_strongholds.py`), and the Crown's beachhead beside them.

Each is the raiders' tier 5 fort (`world/frontier_outposts_visuals.py`) with its own works behind the north wall:
ships at a pier, furnaces, beast cages or the warlord's spire. The works stand only while the fort does; the footprints
they collide with are `core.host_strongholds.works_rects`. Local axes: the gate looks along -Z.
"""
from __future__ import annotations

from typing import Any, Mapping

from core.crown_invasion import BEACHHEAD, BEACHHEAD_ID
from core.war_tide import CAIRN, CAIRN_ID
from core.host_strongholds import PIER, SHIP_BERTHS, STRONGHOLD_BY_ID, STRONGHOLDS
from world.farshore_data import STRONGHOLD_PADS
from world.frontier_outposts_visuals import (
    BONE_AGED,
    BONE_PALE,
    EMBER_BED,
    FLAME_CORE,
    FLAME_OUTER,
    IRON_DARK,
    IRON_MID,
    RAIDER_CRIMSON,
    SOOT_BLACK,
    STONE_CHAR,
    TIMBER_CHAR,
    TIMBER_DARK,
    TIMBER_MID,
    BoxSpec,
    FrontierOutpostsVisual,
    _spec,
    placed,
)
from world.host_fleet_visuals import ship_boxes

_BRICK = (112, 62, 50)
_BRICK_DARK = (86, 48, 42)
_SMOKE = (58, 52, 54)
_HIDE, _HIDE_DARK = (96, 112, 58), (62, 76, 42)


def _plume(x: float, y: float, z: float, width: float) -> list[BoxSpec]:
    return [_spec((x, y, z), (width, width * 0.8, width), _SMOKE, emissive=True, fx_tag=f"plume_{i}") for i in range(7)]


def _fire(x: float, y: float, z: float, k: float = 1.0) -> list[BoxSpec]:
    return [
        _spec((x, y, z), (0.70 * k, 0.60 * k, 0.70 * k), FLAME_OUTER, emissive=True, fx_tag="flame_outer"),
        _spec((x, y + 0.06, z), (0.40 * k, 0.80 * k, 0.40 * k), FLAME_CORE, emissive=True, fx_tag="flame_core"),
    ]


def _pier() -> list[BoxSpec]:
    cx, cz, hx, hz = PIER
    n = 13
    step = 2.0 * hz / n
    b = [_spec((cx, 0.0, cz - hz + step * (i + 0.5)), (2.0 * hx, 0.12, step - 0.06), TIMBER_MID if i % 2 else TIMBER_DARK)
         for i in range(n)]
    for side in (-1.0, 1.0):
        b += [_spec((cx + side * hx, -0.55, cz - hz + 0.8 + i * 2.7), (0.26, 2.3, 0.26), TIMBER_CHAR) for i in range(4)]
    return b


def _harbour() -> list[BoxSpec]:
    b: list[BoxSpec] = []
    water = -STRONGHOLD_PADS["hs_harbour"][2] - 0.06
    for x, z in SHIP_BERTHS:
        b += placed(ship_boxes(), x, water, z)
    for x, z, h in ((-4.6, 9.6, 0.9), (-3.5, 9.5, 0.7), (-4.2, 9.5, 1.6)):                   # cargo for the crossing
        b.append(_spec((x, h - 0.45, z), (0.95, 0.90, 0.95), TIMBER_MID))
        b.append(_spec((x, h - 0.45, z), (1.01, 0.16, 1.01), IRON_DARK))
    b.append(_spec((4.2, 2.1, 9.6), (0.36, 4.6, 0.36), TIMBER_CHAR))                          # loading crane
    b.append(_spec((4.2, 4.3, 10.6), (0.26, 0.26, 3.4), TIMBER_DARK))
    b.append(_spec((4.2, 3.3, 12.1), (0.07, 1.9, 0.07), BONE_AGED))
    b.append(_spec((4.2, 2.1, 12.1), (0.80, 0.70, 0.80), TIMBER_MID))
    return b


def _foundry() -> list[BoxSpec]:
    b: list[BoxSpec] = []
    for sx in (-1.0, 1.0):
        x, z = sx * 3.0, 9.7
        b.append(_spec((x, 1.1, z), (2.60, 2.8, 2.40), _BRICK_DARK))
        for i in range(4):                                                                     # courses stepping inward
            b.append(_spec((x, 0.25 + i * 0.66, z), (2.72 - i * 0.02, 0.30, 2.52 - i * 0.02), _BRICK))
        b.append(_spec((x, 2.7, z), (2.20, 0.50, 2.00), _BRICK))
        b.append(_spec((x, 5.2, z), (1.10, 4.8, 1.10), _BRICK_DARK))
        for y in (3.4, 4.8, 6.2):
            b.append(_spec((x, y, z), (1.22, 0.18, 1.22), IRON_DARK))
        b.append(_spec((x, 7.55, z), (1.36, 0.30, 1.36), SOOT_BLACK))
        b.append(_spec((x + sx * 1.33, 0.75, z), (0.10, 1.10, 1.10), EMBER_BED, emissive=True))   # mouths, out to the side
        b.append(_spec((x + sx * 1.37, 1.42, z), (0.12, 0.22, 1.40), IRON_MID))
        b += _plume(x, 7.9, z, 0.95)
    b.append(_spec((0.0, 0.30, 9.9), (1.70, 0.70, 1.50), SOOT_BLACK))                         # ore and ram heads
    b.append(_spec((0.15, 0.78, 9.8), (1.00, 0.50, 0.90), STONE_CHAR, (0.0, 24.0, 0.0)))
    b.append(_spec((0.0, 1.20, 9.7), (0.44, 0.44, 1.30), IRON_MID, (0.0, 35.0, 0.0)))
    return b


def _beast(x: float, z: float, flip: float) -> list[BoxSpec]:
    """A raptor crouched in its cage."""
    return [
        _spec((x, 0.85, z), (1.30, 0.56, 0.60), _HIDE),
        _spec((x - flip * 1.00, 0.95, z), (0.90, 0.26, 0.26), _HIDE_DARK),
        _spec((x + flip * 0.66, 1.28, z), (0.36, 0.60, 0.32), _HIDE),
        _spec((x + flip * 0.96, 1.52, z), (0.64, 0.28, 0.30), _HIDE),
        _spec((x + flip * 1.00, 1.60, z - 0.16), (0.10, 0.08, 0.03), (255, 206, 72), emissive=True),
        _spec((x, 1.17, z), (1.00, 0.10, 0.16), RAIDER_CRIMSON),
        _spec((x - 0.1, 0.36, z - 0.18), (0.20, 0.60, 0.18), _HIDE_DARK),
        _spec((x + 0.2, 0.36, z + 0.18), (0.20, 0.60, 0.18), _HIDE_DARK),
    ]


def _pens() -> list[BoxSpec]:
    b: list[BoxSpec] = []
    for i, cx in enumerate((-4.3, 0.0, 4.3)):
        cz, hx, hz, top = 9.8, 1.65, 1.35, 2.5
        b.append(_spec((cx, 0.0, cz), (2 * hx + 0.2, 0.16, 2 * hz + 0.2), TIMBER_CHAR))
        for sx in (-1.0, 1.0):
            for sz in (-1.0, 1.0):
                b.append(_spec((cx + sx * hx, 1.3, cz + sz * hz), (0.24, 2.9, 0.24), TIMBER_CHAR))
                b.append(_spec((cx + sx * hx, 2.92, cz + sz * hz), (0.16, 0.44, 0.16), BONE_PALE))
        for s in (-1.0, 1.0):
            b.append(_spec((cx, top, cz + s * hz), (2 * hx, 0.18, 0.18), TIMBER_DARK))
            b.append(_spec((cx + s * hx, top, cz), (0.18, 0.18, 2 * hz), TIMBER_DARK))
            b += [_spec((cx - 1.1 + k * 0.55, 1.28, cz + s * hz), (0.09, 2.4, 0.09), BONE_AGED) for k in range(5)]
            b += [_spec((cx + s * hx, 1.28, cz - 0.8 + k * 0.53), (0.09, 2.4, 0.09), BONE_AGED) for k in range(4)]
        b += [_spec((cx, top + 0.10, cz - 0.9 + k * 0.6), (2 * hx, 0.10, 0.10), BONE_AGED) for k in range(4)]
        b += _beast(cx, cz, 1.0 if i % 2 else -1.0)
    return b


def _seat() -> list[BoxSpec]:
    b: list[BoxSpec] = []
    x, z = 0.0, 9.8
    for w, y0, y1, rgb in ((3.2, -0.5, 1.6, SOOT_BLACK), (2.5, 1.6, 4.6, STONE_CHAR), (1.9, 4.6, 7.4, SOOT_BLACK), (1.3, 7.4, 9.4, STONE_CHAR)):
        b.append(_spec((x, (y0 + y1) * 0.5, z), (w, y1 - y0, w), rgb))
        b.append(_spec((x, y1, z), (w + 0.24, 0.20, w + 0.24), IRON_DARK))
    for sx in (-1.0, 1.0):
        b.append(_spec((x + sx * 1.27, 3.1, z), (0.05, 2.4, 1.10), RAIDER_CRIMSON))
        b.append(_spec((x + sx * 1.31, 3.4, z), (0.05, 0.60, 0.60), BONE_PALE))
        b.append(_spec((x + sx * 1.05, 8.6, z), (0.30, 1.9, 0.30), BONE_AGED, (0.0, 0.0, -sx * 24.0)))   # horns
        b.append(_spec((x + sx * 1.50, 9.9, z), (0.20, 1.1, 0.20), BONE_PALE, (0.0, 0.0, -sx * 8.0)))
        b.append(_spec((x + sx * 4.2, 1.6, z), (0.50, 3.8, 0.50), TIMBER_CHAR))                            # war drums
        b.append(_spec((x + sx * 4.2, 3.6, z), (0.90, 0.40, 0.90), IRON_DARK))
        b.append(_spec((x + sx * 2.9, 0.7, z), (1.10, 1.3, 1.10), RAIDER_CRIMSON))
        b.append(_spec((x + sx * 2.9, 1.40, z), (1.00, 0.12, 1.00), BONE_PALE))
        b += _fire(x + sx * 4.2, 4.05, z)
    b.append(_spec((x, 6.1, z - 0.98), (1.00, 0.90, 0.12), BONE_PALE))                                     # skull over the yard
    for sx in (-0.24, 0.24):
        b.append(_spec((x + sx, 6.2, z - 1.06), (0.24, 0.24, 0.06), EMBER_BED, emissive=True))
    b += _fire(x, 9.95, z, 1.5)
    return b


_WORKS = {"hs_harbour": _harbour, "hs_foundry": _foundry, "hs_pens": _pens, "hs_seat": _seat}


def works_boxes(sid: str, standing: bool) -> list[BoxSpec]:
    """What stands behind the north wall of `sid`. The harbour's pier outlives the harbour."""
    b = _pier() if sid == "hs_harbour" else []
    if standing:
        b += _WORKS[sid]()
        if sid != "hs_foundry":
            b += _plume(-0.45, 8.0, 4.15, 0.80)          # smoke off the bastion's fire
    return b


_CLOTHS = ((128, 32, 34), (190, 92, 30), (78, 108, 46), (92, 62, 122), (64, 74, 96))


def cairn_boxes(banners: int) -> list[BoxSpec]:
    """The Warlords' Cairn: piled stones, with the captured banner of each warlord who fell leaning on it."""
    if banners <= 0:
        return []
    b: list[BoxSpec] = []
    for i, (w, y, turn, rgb) in enumerate(((2.10, 0.20, 0.0, (112, 108, 104)), (1.66, 0.62, 17.0, (130, 126, 120)),
                                           (1.24, 1.00, -12.0, (104, 100, 98)), (0.84, 1.36, 24.0, (138, 132, 124)))):
        b.append(_spec((0.0, y - (0.35 if i == 0 else 0.0), 0.0), (w, 1.10 if i == 0 else 0.44, w), rgb, (0.0, turn, 0.0)))
    b.append(_spec((0.0, 1.72, 0.0), (0.46, 0.36, 0.42), BONE_PALE))                                    # the first warlord's helm
    for sx in (-1.0, 1.0):
        b.append(_spec((sx * 0.34, 1.94, 0.0), (0.12, 0.52, 0.12), BONE_AGED, (0.0, 0.0, sx * 24.0)))
        b.append(_spec((sx * 0.11, 1.74, -0.22), (0.09, 0.09, 0.03), SOOT_BLACK))
    for i in range(min(banners, len(_CLOTHS))):                                                        # the first looks down the beach
        x, z, face = ((0.0, -1.0, 0.0), (1.0, -0.35, -72.0), (-1.0, -0.35, 72.0), (0.62, 0.86, -144.0), (-0.62, 0.86, 144.0))[i]
        out = 1.02
        b.append(_spec((x * out, 1.35, z * out), (0.11, 3.5, 0.11), TIMBER_CHAR))
        b.append(_spec((x * out, 2.96, z * out), (1.00, 0.10, 0.10), TIMBER_DARK, (0.0, face, 0.0)))
        b.append(_spec((x * (out + 0.07), 2.30, z * (out + 0.07)), (0.84, 1.24, 0.05), _CLOTHS[i], (0.0, face, 0.0)))
        b.append(_spec((x * (out + 0.11), 2.38, z * (out + 0.11)), (0.34, 0.34, 0.05), BONE_PALE, (0.0, face, 0.0)))
    return b


class HostStrongholdsVisual(FrontierOutpostsVisual):
    def __init__(self, parent: Any, height_fn: Any) -> None:
        super().__init__(parent, height_fn, sites=[*(s.site for s in STRONGHOLDS), BEACHHEAD, CAIRN])
        self._works_up: dict[str, bool] = {}
        self._cairn: int = 0

    def sync(self, snapshot: Mapping[str, tuple[Any, ...]]) -> None:
        super().sync({BEACHHEAD_ID: ("none", "", 1), CAIRN_ID: ("none", "", 0), **snapshot})
        banners = int(snapshot[CAIRN_ID][2]) if CAIRN_ID in snapshot else 0
        if banners != self._cairn:
            self._cairn = banners
            self._build_part(CAIRN_ID, "works", cairn_boxes(banners))
        for sid in STRONGHOLD_BY_ID:
            up = snapshot[sid][:3] == ("raider_camp", "", 5)
            if self._works_up.get(sid) != up:
                self._works_up[sid] = up
                self._build_part(sid, "works", works_boxes(sid, up))
