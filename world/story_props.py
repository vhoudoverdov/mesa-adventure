"""Small 3D pickups for the story chain. Built only while the pickup exists; `main` destroys them."""
from __future__ import annotations

from ursina import Entity, color

_LEATHER = (126, 84, 48)
_LEATHER_DARK = (88, 56, 32)
_PARCHMENT = (226, 208, 164)
_INK = (74, 66, 92)


def build_story_prop(kind: str, rgb: tuple[int, int, int] = _PARCHMENT) -> Entity:
    """Return a root entity at the origin; its `glint` child is the bobbing marker."""
    root = Entity()

    def box(pos, scale, rgb, rot_y: float = 0.0, unlit: bool = False) -> Entity:
        e = Entity(parent=root, model="cube", position=pos, scale=scale, rotation_y=rot_y, color=color.rgb32(*rgb))
        if unlit:
            e.setLightOff(1)
        return e

    if kind == "satchel":
        box((0.0, 0.17, 0.0), (0.62, 0.34, 0.30), _LEATHER, 24)
        box((0.0, 0.35, 0.0), (0.66, 0.07, 0.34), _LEATHER_DARK, 24)
        box((0.0, 0.25, -0.17), (0.10, 0.14, 0.03), (214, 176, 82), 24)
        box((0.42, 0.03, 0.14), (0.46, 0.05, 0.08), _LEATHER_DARK, -18)  # the broken strap
    elif kind == "journal":
        box((0.0, 0.06, 0.0), (0.46, 0.09, 0.36), _LEATHER_DARK, -20)
        box((0.0, 0.12, 0.0), (0.40, 0.03, 0.31), _PARCHMENT, -20)
        box((0.0, 0.14, 0.0), (0.03, 0.02, 0.30), _INK, -20)
    elif kind == "shard":
        box((0.0, 0.22, 0.0), (0.16, 0.44, 0.16), rgb, 30, unlit=True).rotation_z = 14
        box((0.16, 0.11, 0.08), (0.11, 0.24, 0.11), rgb, 55, unlit=True).rotation_z = -28
        box((0.0, 0.02, 0.0), (0.44, 0.04, 0.36), (58, 50, 52), 20)
    elif kind == "page":
        box((0.0, 0.03, 0.0), (0.38, 0.02, 0.46), rgb, -16)
        for dz in (-0.12, 0.0, 0.12):
            box((0.0, 0.045, dz), (0.26, 0.008, 0.025), _INK, -16)
    elif kind == "reliquary":
        box((0.0, 0.14, 0.0), (0.44, 0.28, 0.30), _LEATHER_DARK, 18)
        box((0.0, 0.31, 0.0), (0.48, 0.07, 0.34), rgb, 18)
        box((0.0, 0.17, -0.16), (0.09, 0.12, 0.03), rgb, 18)
    elif kind == "heart":
        box((0.0, 0.26, 0.0), (0.28, 0.28, 0.28), rgb, 45, unlit=True).rotation_z = 45
        box((0.0, 0.05, 0.0), (0.46, 0.10, 0.46), (64, 68, 84), 45)
    else:  # torn chart halves
        box((0.0, 0.04, 0.0), (0.52, 0.03, 0.40), _PARCHMENT, 14)
        box((-0.27, 0.08, 0.0), (0.09, 0.09, 0.42), (196, 172, 126), 14)
        for dx, dz in ((-0.08, 0.06), (0.10, -0.09), (0.15, 0.10)):
            box((dx, 0.065, dz), (0.045, 0.015, 0.045), _INK, 45)

    root.glint = box((0.0, 0.85, 0.0), (0.11, 0.11, 0.11), (255, 226, 130), 45, unlit=True)
    return root
