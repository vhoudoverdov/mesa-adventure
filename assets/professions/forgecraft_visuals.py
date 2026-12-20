"""Procedural blocky 3D visuals for Forgecraft items (Wiki viewer & previews)."""
from __future__ import annotations

from ursina import Entity, color

from assets.professions.forgecraft import ForgeRecipe


def _rgb(rgb: tuple[int, int, int], k: float = 1.0):
    return color.rgb32(*(max(0, min(255, int(v * k))) for v in rgb))


def create_forge_entity(
    recipe: ForgeRecipe,
    parent: Entity | None = None,
    scale: float = 1.0,
    is_shiny: bool = False,
    silhouette: bool = False,
) -> tuple[Entity, list[Entity]]:
    """Build a connected blocky 3D model for a Forgecraft recipe (`is_shiny=True` = Masterwork gold trim)."""
    root = Entity(parent=parent, scale=scale)
    parts: list[Entity] = []
    if silhouette:
        base = (24, 28, 38)
        dark = (18, 22, 30)
        trim = (30, 36, 48)
    else:
        base = recipe.color_rgb
        dark = tuple(int(v * 0.62) for v in base)
        trim = (255, 214, 88) if is_shiny else (196, 206, 220)

    def _box(pos, scl, rgb, rot=(0, 0, 0), unlit=False):
        e = Entity(
            parent=root,
            model="cube",
            position=pos,
            scale=scl,
            rotation=rot,
            color=_rgb(rgb),
            unlit=(False if silhouette else unlit),
        )
        parts.append(e)
        return e

    if recipe.kind == "whetstone":
        _box((0, 0.0, 0), (0.68, 0.22, 0.34), dark)
        _box((0, 0.14, 0), (0.62, 0.08, 0.28), base)
        _box((0, 0.19, 0), (0.42, 0.04, 0.10), trim, unlit=is_shiny)
    elif recipe.kind == "plating":
        _box((0, 0.0, 0), (0.56, 0.56, 0.12), dark)
        _box((0, 0.0, 0.07), (0.44, 0.44, 0.06), base)
        for rx in (-0.16, 0.16):
            for ry in (-0.16, 0.16):
                _box((rx, ry, 0.11), (0.07, 0.07, 0.05), trim, unlit=is_shiny)
    elif recipe.kind == "crystal":
        _box((0, -0.18, 0), (0.30, 0.14, 0.30), trim)
        _box((0, 0.06, 0), (0.24, 0.44, 0.24), base, rot=(0, 45, 0), unlit=True)
        _box((0.12, -0.02, 0.06), (0.12, 0.26, 0.12), dark, rot=(0, 20, -18), unlit=True)
        _box((-0.12, -0.04, -0.04), (0.12, 0.22, 0.12), trim, rot=(0, -25, 16), unlit=True)
    else:  # ammo (forged bolts / pellets bundle)
        _box((0, -0.02, 0), (0.46, 0.14, 0.20), (118, 86, 58))
        for dx in (-0.14, 0.0, 0.14):
            _box((dx, 0.10, 0), (0.08, 0.32, 0.08), base)
            _box((dx, 0.28, 0), (0.10, 0.10, 0.10), trim, rot=(0, 45, 0), unlit=is_shiny)

    return root, parts
