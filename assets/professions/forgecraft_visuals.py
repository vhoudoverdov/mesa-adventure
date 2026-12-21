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
        hi = (28, 34, 46)
        trim = (30, 36, 48)
        wrap_leather = (20, 24, 34)
        brass = (28, 34, 46)
        shaft_w = (22, 26, 36)
        fletch_arrow = (26, 30, 42)
        fletch_bolt = (26, 30, 42)
        nock_c = (20, 24, 34)
        cuff_leather = (24, 28, 38)
    else:
        base = recipe.color_rgb
        dark = tuple(max(18, int(v * 0.62)) for v in base)
        hi = tuple(min(255, int(v * 1.22) + 12) for v in base)
        trim = (255, 214, 88) if is_shiny else (196, 206, 220)
        wrap_leather = (96, 58, 36)
        brass = (255, 214, 88) if is_shiny else (222, 178, 68)
        shaft_w = (170, 128, 76)
        fletch_arrow = (232, 228, 214)
        fletch_bolt = (168, 48, 44)
        nock_c = (126, 136, 152)
        cuff_leather = (255, 214, 88) if is_shiny else (150, 100, 62)

    def _part(model_name, pos, scl, rgb, rot=(0, 0, 0), unlit=False):
        e = Entity(
            parent=root,
            model=model_name,
            position=pos,
            scale=scl,
            rotation=rot,
            color=_rgb(rgb),
            unlit=(False if silhouette else unlit),
        )
        parts.append(e)
        return e

    def _box(pos, scl, rgb, rot=(0, 0, 0), unlit=False):
        return _part("cube", pos, scl, rgb, rot=rot, unlit=unlit)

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
    elif recipe.kind == "gem":
        # Low-poly singular faceted brilliant-cut gemstone
        top_rgb = trim if is_shiny else hi
        _box((0.0, 0.02, 0.0), (0.34, 0.20, 0.34), base, rot=(0, 45, 0))
        _box((0.0, 0.16, 0.0), (0.24, 0.12, 0.24), hi, rot=(0, 45, 0), unlit=is_shiny)
        _box((0.0, 0.24, 0.0), (0.13, 0.06, 0.13), top_rgb, rot=(0, 45, 0), unlit=True)
        _box((0.0, -0.14, 0.0), (0.22, 0.16, 0.22), dark, rot=(0, 45, 0))
        _box((0.0, -0.25, 0.0), (0.10, 0.10, 0.10), dark, rot=(0, 45, 0))
    else:  # ammo: differentiate arrows, bolts, and sling pellets matching Items > ammo
        ammo_id = (recipe.ammo_item_id or recipe.id).lower()
        bundle_offsets = (
            (0.0, 0.0, 0.030),
            (-0.068, 0.034, 0.000),
            (0.068, 0.034, 0.014),
            (-0.046, -0.040, -0.026),
            (0.050, -0.040, -0.012),
        )
        if "arrow" in ammo_id:
            # Leather-bound quiver bundle of 5 fletched arrows
            _box((0.0, -0.06, 0.0), (0.24, 0.14, 0.18), wrap_leather)
            _box((0.0, -0.06, 0.095), (0.08, 0.08, 0.024), brass, unlit=is_shiny)
            for bx, bz, y_sh in bundle_offsets:
                _box((bx, 0.00 + y_sh, bz), (0.028, 0.72, 0.028), shaft_w)
                _box((bx, 0.37 + y_sh, bz), (0.050, 0.11, 0.046), base, unlit=is_shiny)
                _box((bx, -0.29 + y_sh, bz), (0.066, 0.11, 0.014), fletch_arrow)
        elif "pellet" in ammo_id:
            # Leather pouch heaped with round cast sling pellets
            _box((0.0, -0.10, 0.0), (0.38, 0.24, 0.24), wrap_leather)
            _box((0.0, 0.03, 0.0), (0.41, 0.05, 0.27), cuff_leather, unlit=is_shiny)
            for bx, by, bz in (
                (-0.10, 0.12, 0.04),
                (0.10, 0.12, -0.02),
                (0.0, 0.12, -0.07),
                (-0.03, 0.24, 0.0),
                (0.07, 0.23, 0.05),
            ):
                _part("sphere", (bx, by, bz), (0.17, 0.17, 0.17), base)
                _part("sphere", (bx - 0.03, by + 0.035, bz + 0.05), (0.055, 0.055, 0.055), hi, unlit=is_shiny)
        else:
            # Leather-bound bundle of 5 iron/elemental-tipped fletched crossbow bolts
            _box((0.0, -0.05, 0.0), (0.24, 0.14, 0.18), wrap_leather)
            _box((0.0, -0.05, 0.095), (0.08, 0.08, 0.024), brass, unlit=is_shiny)
            for bx, bz, y_sh in bundle_offsets:
                _box((bx, -0.02 + y_sh, bz), (0.030, 0.58, 0.030), shaft_w)
                _box((bx, 0.29 + y_sh, bz), (0.054, 0.11, 0.048), base)
                _box((bx, 0.36 + y_sh, bz), (0.030, 0.06, 0.028), hi, unlit=is_shiny)
                _box((bx, -0.23 + y_sh, bz), (0.066, 0.10, 0.014), fletch_bolt)
                _box((bx, -0.32 + y_sh, bz), (0.044, 0.046, 0.044), nock_c)

    return root, parts
