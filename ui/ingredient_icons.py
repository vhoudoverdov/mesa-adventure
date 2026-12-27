"""Per-species 2D icons for cooking ingredients (fish + herbs).

Icon keys look like `ingredient_fish:<species_id>` / `ingredient_herb:<species_id>`. Colors and silhouette
class come straight from the species catalogs (`body_rgb`/`belly_rgb`/`fin_rgb`/`body_shape` and
`stem_rgb`/`petal_rgb`/`accent_rgb`/`shape`) so the flat icon matches the 3D model's palette.
"""
from __future__ import annotations

from ursina import Entity, color


def split_ingredient_key(icon_key: str) -> tuple[str, str] | None:
    base, sep, sid = str(icon_key).partition(":")
    if sep and base in ("ingredient_fish", "ingredient_herb", "ingredient_mineral") and sid:
        return base, sid
    return None


def _c(rgb, k: float = 1.0):
    return color.rgb32(*(max(0, min(255, int(v * k))) for v in rgb))


def _q(root, layer, x, y, w, h, rgb, rz=0.0, model="quad"):
    from ui.inventory_ui import _ui_layer

    _ui_layer(Entity(parent=root, model=model, position=(x, y), scale=(w, h), rotation_z=rz, color=_c(rgb)), layer)


def build_ingredient_icon(root: Entity, icon_key: str, bin_base: int) -> bool:
    if str(icon_key).startswith("forge_"):
        return _forge_consumable(root, str(icon_key), bin_base)
    if str(icon_key).startswith("hide:"):
        return _hide(root, str(icon_key).partition(":")[2], bin_base)
    if str(icon_key).startswith("wood:"):
        return _wood(root, str(icon_key).partition(":")[2], bin_base)
    parts = split_ingredient_key(icon_key)
    if parts is None:
        return False
    base, sid = parts
    shiny = sid.endswith("_shiny")
    if shiny:
        sid = sid[: -len("_shiny")]
    if base == "ingredient_fish":
        from assets.professions.fishing import FISH_BY_ID

        spec = FISH_BY_ID.get(sid)
        if spec is None:
            return False
        _fish(root, spec, bin_base, shiny)
    elif base == "ingredient_mineral":
        from assets.professions.mining import MINERAL_BY_ID

        spec = MINERAL_BY_ID.get(sid)
        if spec is None:
            return False
        _mineral(root, spec, bin_base, shiny)
    else:
        from assets.professions.herbalism import HERB_BY_ID

        spec = HERB_BY_ID.get(sid)
        if spec is None:
            return False
        _herb(root, spec, bin_base, shiny)
    return True


def _hide(root, hide_id: str, b: int) -> bool:
    """A stretched pelt, one silhouette per hide (`HIDE_SHAPES`)."""
    from assets.items.hide_items import HIDE_BY_ID, HIDE_SHAPES, hide_shade

    spec = HIDE_BY_ID.get(hide_id)
    if spec is None:
        return False
    k = 0.032
    for x, y, w, h, rz, layer, shade in HIDE_SHAPES[hide_id]:
        _q(root, b + layer, x * k, y * k, w * k, h * k, hide_shade(spec.rgb, shade), rz)
    return True


def _wood(root, wood_id: str, b: int) -> bool:
    """A stacked bundle of timber, one silhouette per wood type (`WOOD_SHAPES`)."""
    from assets.items.wood_items import WOOD_BY_ID, WOOD_SHAPES, wood_shade

    spec = WOOD_BY_ID.get(wood_id)
    if spec is None:
        return False
    k = 0.032
    for x, y, w, h, rz, layer, shade in WOOD_SHAPES[wood_id]:
        _q(root, b + layer, x * k, y * k, w * k, h * k, wood_shade(spec.rgb, shade), rz)
    return True


def _fish(root, f, b, shiny=False):
    body, belly, fin = (f.shiny_body_rgb, f.belly_rgb, f.shiny_fin_rgb) if shiny else (f.body_rgb, f.belly_rgb, f.fin_rgb)
    shape = f.body_shape
    dark = tuple(int(v * 0.35) for v in body)
    if shape == "sleek":
        bw, bh, bx, tail = 0.056, 0.020, -0.004, 0.030
    elif shape == "whisker":
        bw, bh, bx, tail = 0.050, 0.022, -0.002, 0.030
    elif shape == "titan":
        bw, bh, bx, tail = 0.052, 0.036, -0.006, 0.032
    else:  # plump
        bw, bh, bx, tail = 0.040, 0.034, -0.002, 0.028
    # tail + dorsal/pelvic fins in the fin colour
    _q(root, b, bx + bw / 2 + 0.004, 0.0, 0.016 if shape != "titan" else 0.022, 0.016 if shape != "titan" else 0.024, fin, 45)
    _q(root, b, bx + 0.002, bh / 2 + 0.002, bw * 0.42, 0.010 if shape != "titan" else 0.016, fin, 0)
    _q(root, b, bx + 0.006, -bh / 2 - 0.001, bw * 0.24, 0.008, fin, 0)
    # body, belly stripe, eye
    _q(root, b + 1, bx, 0.0, bw, bh, body, model="circle")
    _q(root, b + 2, bx, -bh * 0.22, bw * 0.78, bh * 0.34, belly)
    _q(root, b + 2, bx - bw * 0.15, bh * 0.12, 0.006, bh * 0.45, tuple(int(v * 0.8) for v in body))  # gill mark
    _q(root, b + 3, bx - bw * 0.34, bh * 0.14, 0.006, 0.006, (20, 24, 34))
    if shape == "whisker":
        _q(root, b + 3, bx - bw / 2 - 0.004, -0.004, 0.012, 0.0022, dark, 15)
        _q(root, b + 3, bx - bw / 2 - 0.004, 0.003, 0.012, 0.0022, dark, -15)
    if shape == "titan":
        _q(root, b + 3, bx + bw * 0.1, bh * 0.1, 0.020, 0.0035, dark)
        _q(root, b + 3, bx + bw * 0.22, -bh * 0.05, 0.016, 0.0035, dark)
    if f.rarity in ("rare", "mythic"):
        _q(root, b + 4, 0.022, 0.022, 0.006, 0.006, f.shiny_fin_rgb, 45)
    if f.rarity == "mythic":
        _q(root, b + 4, -0.024, 0.020, 0.005, 0.005, f.shiny_body_rgb, 45)


def _herb(root, h, b, shiny=False):
    stem, petal, accent = (h.stem_rgb, h.shiny_petal_rgb, h.shiny_accent_rgb) if shiny else (h.stem_rgb, h.petal_rgb, h.accent_rgb)
    shape = h.shape
    if shape == "bloom":
        _q(root, b, 0.0, -0.010, 0.005, 0.036, stem)
        _q(root, b, -0.010, -0.014, 0.016, 0.008, stem, 35, "circle")
        for dx, dy in ((0, 0.016), (0.014, 0.004), (-0.014, 0.004), (0.009, -0.002), (-0.009, -0.002)):
            _q(root, b + 1, dx, dy + 0.010, 0.016, 0.016, petal, model="circle")
        _q(root, b + 2, 0.0, 0.012, 0.010, 0.010, accent, model="circle")
    elif shape == "fern":
        _q(root, b, 0.0, -0.002, 0.004, 0.048, stem, 8)
        for i, y in enumerate((-0.016, -0.007, 0.002, 0.011, 0.020)):
            w = 0.020 - i * 0.002
            _q(root, b + 1, -w / 2 - 0.001, y, w, 0.006, petal, 25, "circle")
            _q(root, b + 1, w / 2 + 0.001, y, w, 0.006, petal, -25, "circle")
        _q(root, b + 2, 0.0, 0.026, 0.006, 0.008, accent, model="circle")
    elif shape == "berry":
        _q(root, b, 0.0, -0.004, 0.004, 0.040, stem)
        _q(root, b, -0.010, 0.010, 0.004, 0.026, stem, 40)
        _q(root, b, 0.010, 0.010, 0.004, 0.026, stem, -40)
        _q(root, b + 1, -0.015, -0.002, 0.020, 0.010, stem, 30, "circle")
        for bx, by in ((-0.014, 0.018), (0.014, 0.018), (0.0, 0.010), (-0.008, 0.026), (0.010, 0.027)):
            _q(root, b + 2, bx, by, 0.014, 0.014, petal, model="circle")
            _q(root, b + 3, bx - 0.003, by + 0.003, 0.004, 0.004, accent, model="circle")
    elif shape == "lotus":
        _q(root, b, 0.0, -0.014, 0.050, 0.014, stem, model="circle")  # lily pad
        _q(root, b + 1, -0.012, 0.0, 0.016, 0.026, petal, 25, "circle")
        _q(root, b + 1, 0.012, 0.0, 0.016, 0.026, petal, -25, "circle")
        _q(root, b + 2, 0.0, 0.004, 0.018, 0.030, petal, model="circle")
        _q(root, b + 3, 0.0, 0.002, 0.008, 0.012, accent, model="circle")
    else:  # "herb": leafy sprig topped with small blossoms
        _q(root, b, 0.0, -0.004, 0.005, 0.048, stem)
        for ly, lx, rz in ((0.008, -0.013, 40), (0.008, 0.013, -40), (-0.010, -0.013, 40), (-0.010, 0.013, -40)):
            _q(root, b + 1, lx, ly, 0.020, 0.010, stem, rz, "circle")
        for bx, by in ((0.0, 0.026), (-0.007, 0.020), (0.007, 0.020)):
            _q(root, b + 2, bx, by, 0.010, 0.010, petal, model="circle")
        _q(root, b + 3, 0.0, 0.026, 0.004, 0.004, accent, model="circle")
    if h.rarity == "mythic":
        _q(root, b + 4, 0.022, 0.022, 0.006, 0.006, h.shiny_accent_rgb, 45)
    if shiny:
        _q(root, b + 5, -0.024, 0.024, 0.007, 0.007, (255, 250, 200), 45)  # sparkle
        _q(root, b + 5, -0.024, 0.024, 0.002, 0.014, (255, 250, 200))


def _mineral(root, m, b, shiny=False):
    base, vein = (m.shiny_rgb, m.shiny_accent_rgb) if shiny else (m.base_rgb, m.vein_rgb)
    dark = tuple(int(v * 0.55) for v in base)
    shape = m.shape
    if shape in ("crystal", "prism"):
        _q(root, b, -0.010, -0.004, 0.014, 0.034, dark, 18)
        _q(root, b + 1, 0.002, 0.002, 0.016, 0.044, base, -6)
        _q(root, b + 2, 0.014, -0.006, 0.012, 0.026, vein, -24)
        _q(root, b + 3, 0.002, 0.010, 0.008, 0.018, vein, -6)
    elif shape == "geode":
        _q(root, b, 0.0, 0.0, 0.044, 0.040, dark, model="circle")
        _q(root, b + 1, 0.0, 0.0, 0.032, 0.028, base, model="circle")
        _q(root, b + 2, 0.0, 0.0, 0.018, 0.016, vein, model="circle")
    elif shape == "nugget":
        _q(root, b, -0.006, -0.004, 0.032, 0.026, dark, 12, "circle")
        _q(root, b + 1, 0.006, 0.004, 0.030, 0.024, base, -15, "circle")
        _q(root, b + 2, 0.002, 0.004, 0.016, 0.010, vein, 20)
    else:  # "chunk"
        _q(root, b, 0.0, -0.002, 0.042, 0.034, dark, 8)
        _q(root, b + 1, -0.002, 0.002, 0.034, 0.026, base, -10)
        _q(root, b + 2, -0.006, 0.004, 0.014, 0.008, vein, 25)
        _q(root, b + 2, 0.008, -0.004, 0.012, 0.007, vein, -20)
    if m.rarity in ("rare", "mythic"):
        _q(root, b + 4, 0.022, 0.022, 0.006, 0.006, m.shiny_accent_rgb, 45)
    if shiny:
        _q(root, b + 5, -0.024, 0.024, 0.007, 0.007, (255, 250, 200), 45)
        _q(root, b + 5, -0.024, 0.024, 0.002, 0.014, (255, 250, 200))


def _forge_consumable(root, icon_key: str, b: int) -> bool:
    mw = icon_key.endswith("_mw")
    kind = icon_key[len("forge_") : (-3 if mw else None)]
    trim = (255, 214, 84) if mw else (188, 198, 212)
    if kind == "whetstone":
        _q(root, b, 0.0, -0.002, 0.048, 0.022, (112, 108, 118), 22)
        _q(root, b + 1, 0.0, 0.004, 0.044, 0.014, (172, 168, 178), 22)
        _q(root, b + 2, 0.006, 0.008, 0.024, 0.005, trim, 22)
    elif kind == "plating":
        _q(root, b, 0.0, 0.0, 0.038, 0.042, (98, 108, 124))
        _q(root, b + 1, 0.0, 0.0, 0.030, 0.034, (154, 166, 184))
        for rx, ry in ((-0.011, 0.012), (0.011, 0.012), (-0.011, -0.012), (0.011, -0.012)):
            _q(root, b + 2, rx, ry, 0.005, 0.005, trim, model="circle")
    elif kind == "crystal":
        _q(root, b, 0.0, 0.0, 0.026, 0.044, (118, 92, 198), 0)
        _q(root, b + 1, 0.0, 0.002, 0.020, 0.036, (186, 152, 255), 45)
        _q(root, b + 2, 0.0, 0.004, 0.010, 0.018, trim, 45)
    elif kind == "gem" or kind.startswith("gem:"):
        hex_c = kind.split(":", 1)[1] if ":" in kind else "70c8ff"
        try:
            g_rgb = (int(hex_c[0:2], 16), int(hex_c[2:4], 16), int(hex_c[4:6], 16))
        except Exception:
            g_rgb = (112, 200, 255)
        g_dk = tuple(max(12, int(c * 0.62)) for c in g_rgb)
        g_hi = tuple(min(255, int(c * 1.25 + 20)) for c in g_rgb)
        _q(root, b, 0.0, 0.0, 0.038, 0.038, g_dk, 45)
        _q(root, b + 1, 0.0, 0.002, 0.028, 0.028, g_rgb, 45)
        _q(root, b + 2, -0.004, 0.006, 0.012, 0.012, g_hi, 45)
    else:
        return False
    if mw:
        _q(root, b + 4, -0.022, 0.022, 0.007, 0.007, (255, 240, 146), 45)
    return True
