"""2D inventory icons for Alchemy potions and reagents (keys `alch_potion:<hex>:<n|q>` / `alch_reagent:<hex>:<kind>`)."""
from __future__ import annotations

from ursina import Entity, color



def _ui_layer(ent, order):
    from ui.inventory_ui import _ui_layer as impl

    return impl(ent, order)


def _rgb(hexstr: str) -> tuple[int, int, int]:
    try:
        return int(hexstr[0:2], 16), int(hexstr[2:4], 16), int(hexstr[4:6], 16)
    except (ValueError, IndexError):
        return 200, 60, 60


def _shade(c: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(v * k))) for v in c)  # type: ignore[return-value]


def build_alchemy_icon(root: Entity, icon_key: str, b: int) -> bool:
    parts = icon_key.split(":")
    if len(parts) < 3 or parts[0] not in ("alch_potion", "alch_reagent"):
        return False
    rgb = _rgb(parts[1])
    if parts[0] == "alch_potion":
        quint = parts[2] == "q"
        glass = (236, 244, 252) if not quint else (255, 240, 176)
        # Round glass flask: glass rim, liquid, glint, neck, cork
        _ui_layer(Entity(parent=root, model="circle", position=(0.0, -0.009), scale=(0.046, 0.046), color=color.rgb32(*glass)), b)
        _ui_layer(Entity(parent=root, model="circle", position=(0.0, -0.011), scale=(0.038, 0.038), color=color.rgb32(*rgb)), b + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.030, 0.010), color=color.rgb32(*_shade(rgb, 1.25))), b + 2)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.010, -0.002), scale=(0.007, 0.014), rotation_z=22, color=color.rgb32(255, 255, 255)), b + 3)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.018), scale=(0.013, 0.014), color=color.rgb32(*glass)), b + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.029), scale=(0.015, 0.009), color=color.rgb32(164, 112, 64)), b + 2)
        if quint:  # golden sparkle marks the Quintessence (shiny) version
            for sx, sy, sz in ((0.024, 0.024, 0.009), (-0.025, 0.012, 0.006), (0.022, -0.026, 0.006)):
                _ui_layer(Entity(parent=root, model="quad", position=(sx, sy), scale=(sz, sz), rotation_z=45, color=color.rgb32(255, 232, 120)), b + 4)
        return True
    kind = parts[2]
    if kind == "vial":
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.004), scale=(0.024, 0.040), color=color.rgb32(*rgb)), b)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.006), scale=(0.016, 0.030), color=color.rgb32(120, 140, 160)), b + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.022), scale=(0.014, 0.010), color=color.rgb32(164, 112, 64)), b + 2)
    elif kind == "solvent":
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.008), scale=(0.040, 0.034), color=color.rgb32(220, 232, 244)), b)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.012), scale=(0.032, 0.024), color=color.rgb32(*rgb)), b + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.016), scale=(0.014, 0.016), color=color.rgb32(220, 232, 244)), b)
        _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.027), scale=(0.016, 0.008), color=color.rgb32(164, 112, 64)), b + 2)
    elif kind in ("catalyst", "drop"):
        # Little heap of powder / filings with a bright speck
        _ui_layer(Entity(parent=root, model="circle", position=(0.0, -0.010), scale=(0.050, 0.030), color=color.rgb32(*_shade(rgb, 0.7))), b)
        _ui_layer(Entity(parent=root, model="circle", position=(0.0, -0.002), scale=(0.034, 0.026), color=color.rgb32(*rgb)), b + 1)
        _ui_layer(Entity(parent=root, model="quad", position=(-0.006, 0.004), scale=(0.008, 0.008), rotation_z=45, color=color.rgb32(*_shade(rgb, 1.4))), b + 2)
    else:  # sludge
        _ui_layer(Entity(parent=root, model="circle", position=(0.0, -0.006), scale=(0.040, 0.028), color=color.rgb32(*rgb)), b)
        _ui_layer(Entity(parent=root, model="circle", position=(0.008, 0.004), scale=(0.014, 0.014), color=color.rgb32(*_shade(rgb, 1.3))), b + 1)
    return True
