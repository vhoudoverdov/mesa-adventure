"""2D inventory icons for Alchemy potions and reagents (keys `alch_potion:<hex>:<n|q>` / `alch_reagent:<hex>:<kind>`)."""
from __future__ import annotations

from ursina import Entity, color



from ui.theme import ui_layer as _ui_layer


def _rgb(hexstr: str) -> tuple[int, int, int]:
    try:
        return int(hexstr[0:2], 16), int(hexstr[2:4], 16), int(hexstr[4:6], 16)
    except (ValueError, IndexError):
        return 200, 60, 60


def _shade(c: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(v * k))) for v in c)  # type: ignore[return-value]


def _q(root, b, x, y, w, h, c, rot=0.0, model="quad"):
    _ui_layer(Entity(parent=root, model=model, position=(x, y), scale=(w, h), rotation_z=rot, color=color.rgb32(*c)), b)


# Deterministic grain scatter (x, y) so granular reagents read as sand / filings, not a smooth blob.
_GRAINS = ((-0.016, -0.014), (-0.006, -0.018), (0.006, -0.016), (0.017, -0.013), (-0.021, -0.007), (-0.011, -0.008),
           (0.0, -0.009), (0.010, -0.007), (0.020, -0.005), (-0.014, -0.0), (-0.004, 0.001), (0.007, 0.002),
           (-0.008, 0.009), (0.002, 0.011), (-0.001, 0.018))


def _pile(root, rgb, b, grain=0.0065, light=1.0):
    """Mound of granules: dark base mound, then individually shaded square grains."""
    _q(root, b, 0.0, -0.015, 0.052, 0.014, _shade(rgb, 0.55), model="circle")
    for n, (gx, gy) in enumerate(_GRAINS):
        k = (0.8, 1.0, 1.2, 0.9, 1.1)[n % 5] * light
        _q(root, b + 1, gx, gy, grain, grain, _shade(rgb, k), rot=(0, 20, 45, 10)[n % 4])
    _q(root, b + 2, -0.004, 0.012, 0.0045, 0.0045, (255, 255, 255), rot=45)


def _dust(root, rgb, b):
    _pile(root, rgb, b, 0.0055)


def _filings(root, rgb, b):
    """Thin metallic slivers scattered on the ground with bright glints."""
    for n, (gx, gy) in enumerate(_GRAINS):
        _q(root, b, gx * 1.2, gy * 1.3 + 0.002, 0.012, 0.0035, _shade(rgb, (0.75, 1.0, 1.25)[n % 3]), rot=(-35, 20, 70, 0, 50)[n % 5])
    for gx, gy in ((-0.012, 0.004), (0.012, -0.004), (0.002, -0.015)):
        _q(root, b + 1, gx, gy, 0.006, 0.006, (255, 255, 255), rot=45)


def _salt(root, rgb, b):
    """Coarse cubic salt crystals with lit tops."""
    for gx, gy, s in ((-0.014, -0.012, 0.014), (0.012, -0.011, 0.016), (-0.002, -0.001, 0.015), (-0.016, 0.008, 0.009), (0.014, 0.009, 0.010)):
        _q(root, b, gx, gy, s, s, _shade(rgb, 0.78), rot=8)
        _q(root, b + 1, gx - s * 0.1, gy + s * 0.12, s * 0.7, s * 0.6, _shade(rgb, 1.05), rot=8)
        _q(root, b + 2, gx - s * 0.2, gy + s * 0.25, s * 0.2, s * 0.2, (255, 255, 255), rot=45)


def _moonstone(root, rgb, b):
    _pile(root, rgb, b, 0.005, 0.95)
    _q(root, b + 3, 0.0, 0.012, 0.022, 0.016, _shade(rgb, 0.7), model="circle")  # polished cabochon on top
    _q(root, b + 4, 0.0, 0.013, 0.017, 0.011, (236, 232, 255), model="circle")
    _q(root, b + 5, -0.004, 0.015, 0.006, 0.004, (255, 255, 255), model="circle")


def _verdigris(root, rgb, b):
    """Flaky crust: irregular angular chips with a darker pitted edge."""
    for gx, gy, w, h, r in ((-0.014, -0.010, 0.020, 0.010, 15), (0.010, -0.012, 0.018, 0.009, -20), (-0.004, 0.0, 0.022, 0.011, 5),
                            (-0.012, 0.011, 0.014, 0.008, -30), (0.013, 0.006, 0.016, 0.009, 40)):
        _q(root, b, gx, gy, w + 0.003, h + 0.003, _shade(rgb, 0.55), rot=r)
        _q(root, b + 1, gx, gy, w, h, _shade(rgb, 1.0), rot=r)
        _q(root, b + 2, gx - 0.002, gy + 0.001, w * 0.35, h * 0.3, _shade(rgb, 1.35), rot=r)


def _honeycomb(root, rgb, b):
    """Wedge of hexagonal wax cells, dripping honey."""
    _q(root, b, 0.0, 0.0, 0.050, 0.040, _shade(rgb, 0.6), rot=0)
    for row, y in enumerate((0.012, -0.002, -0.016)):
        for col in range(3 if row != 1 else 2):
            x = (col - (1 if row != 1 else 0.5)) * 0.016
            _q(root, b + 1, x, y, 0.013, 0.013, _shade(rgb, 1.05), rot=45, model="circle")
            _q(root, b + 2, x, y, 0.008, 0.008, _shade(rgb, 0.7), rot=45, model="circle")
    _q(root, b + 3, 0.014, -0.027, 0.006, 0.012, _shade(rgb, 1.15))  # honey drip
    _q(root, b + 3, 0.014, -0.034, 0.008, 0.008, _shade(rgb, 1.15), model="circle")


def _amber(root, rgb, b):
    """Translucent resin chunk with a trapped leaf and a bright rim."""
    _q(root, b, 0.0, -0.002, 0.040, 0.036, _shade(rgb, 0.65), rot=12, model="circle")
    _q(root, b + 1, 0.0, 0.0, 0.034, 0.030, rgb, rot=12, model="circle")
    _q(root, b + 2, 0.002, 0.0, 0.016, 0.007, (92, 140, 50), rot=-35, model="circle")  # trapped leaf
    _q(root, b + 2, -0.004, -0.004, 0.008, 0.002, (70, 108, 40), rot=-35)
    _q(root, b + 3, -0.009, 0.009, 0.008, 0.005, (255, 240, 190), rot=30, model="circle")


def _spring_water(root, rgb, b):
    """Teardrop of clear water over a ripple."""
    _q(root, b, 0.0, -0.016, 0.046, 0.012, _shade(rgb, 0.8), model="circle")
    _q(root, b + 1, 0.0, -0.016, 0.030, 0.007, _shade(rgb, 1.15), model="circle")
    _q(root, b + 1, 0.0, 0.0, 0.026, 0.026, rgb, model="circle")
    _q(root, b + 1, 0.0, 0.014, 0.018, 0.018, rgb, rot=45)
    _q(root, b + 2, -0.005, 0.0, 0.006, 0.010, (255, 255, 255), rot=15)


def _spirit(root, rgb, b):
    """Squat dark-glass bottle of pale spirit with a small flame above the cork."""
    _q(root, b, 0.0, -0.008, 0.034, 0.032, (120, 90, 50), model="circle")
    _q(root, b + 1, 0.0, -0.010, 0.028, 0.022, rgb, model="circle")
    _q(root, b, 0.0, 0.014, 0.012, 0.014, (120, 90, 50))
    _q(root, b + 1, 0.0, 0.024, 0.014, 0.007, (164, 112, 64))
    _q(root, b + 2, 0.0, 0.034, 0.008, 0.012, (255, 150, 50), model="circle")
    _q(root, b + 3, 0.0, 0.033, 0.004, 0.007, (255, 230, 120), model="circle")
    _q(root, b + 3, -0.007, -0.006, 0.004, 0.012, (255, 255, 255), rot=15)


def _venom(root, rgb, b):
    """Swollen translucent gland with a dark vein and a dripping fang-drop."""
    _q(root, b, 0.0, 0.002, 0.040, 0.036, _shade(rgb, 0.6), model="circle")
    _q(root, b + 1, 0.0, 0.003, 0.034, 0.030, rgb, model="circle")
    _q(root, b + 2, 0.004, 0.0, 0.003, 0.022, _shade(rgb, 0.55), rot=20)
    _q(root, b + 2, -0.006, 0.004, 0.003, 0.015, _shade(rgb, 0.55), rot=-25)
    _q(root, b + 2, 0.0, 0.020, 0.010, 0.006, _shade(rgb, 0.5), model="circle")  # stalk
    _q(root, b + 2, 0.0, -0.022, 0.005, 0.009, _shade(rgb, 1.3), rot=45)  # drip
    _q(root, b + 3, -0.009, 0.010, 0.007, 0.005, (240, 255, 220), rot=30, model="circle")


def _ectoplasm(root, rgb, b):
    """Translucent slime puddle with dripping tendrils, bubbles and a wisp rising from it."""
    _q(root, b, 0.0, -0.014, 0.052, 0.020, _shade(rgb, 0.7), model="circle")
    _q(root, b + 1, 0.0, -0.010, 0.044, 0.018, rgb, model="circle")
    _q(root, b + 1, -0.004, 0.002, 0.026, 0.022, rgb, model="circle")
    for dx in (-0.016, 0.012):  # drips running down the sides
        _q(root, b + 1, dx, -0.022, 0.006, 0.012, rgb)
        _q(root, b + 1, dx, -0.029, 0.008, 0.008, rgb, model="circle")
    for bx, by, bs in ((0.010, -0.004, 0.007), (-0.012, -0.012, 0.005), (0.002, 0.008, 0.005)):
        _q(root, b + 2, bx, by, bs, bs, _shade(rgb, 1.35), model="circle")
        _q(root, b + 3, bx - bs * 0.2, by + bs * 0.2, bs * 0.3, bs * 0.3, (255, 255, 255), model="circle")
    _q(root, b + 2, 0.010, 0.016, 0.008, 0.016, (*_shade(rgb, 1.25),), rot=-15, model="circle")  # rising wisp
    _q(root, b + 2, 0.014, 0.027, 0.005, 0.010, _shade(rgb, 1.4), rot=-25, model="circle")


def _ichor(root, rgb, b):
    """Thick black-violet droplet with a glowing core and rune-like sparks."""
    _q(root, b, 0.0, -0.008, 0.036, 0.036, _shade(rgb, 0.45), model="circle")
    _q(root, b, 0.0, 0.012, 0.022, 0.022, _shade(rgb, 0.45), rot=45)
    _q(root, b + 1, 0.0, -0.008, 0.028, 0.028, rgb, model="circle")
    _q(root, b + 1, 0.0, 0.010, 0.016, 0.016, rgb, rot=45)
    _q(root, b + 2, 0.002, -0.010, 0.013, 0.013, (196, 110, 255), model="circle")
    _q(root, b + 3, 0.002, -0.010, 0.006, 0.006, (245, 220, 255), model="circle")
    for sx, sy in ((-0.022, 0.016), (0.022, 0.004), (0.018, -0.024)):
        _q(root, b + 3, sx, sy, 0.005, 0.005, (170, 90, 230), rot=45)


def _mote(root, rgb, b):
    """A dim spark: soft halo around a bright pinpoint."""
    _q(root, b, 0.0, 0.0, 0.040, 0.040, _shade(rgb, 0.45), model="circle")
    _q(root, b + 1, 0.0, 0.0, 0.024, 0.024, rgb, model="circle")
    _q(root, b + 2, 0.0, 0.0, 0.010, 0.010, (236, 246, 255), model="circle")
    for sx, sy in ((-0.022, 0.014), (0.020, -0.018), (0.016, 0.022)):
        _q(root, b + 3, sx, sy, 0.005, 0.005, _shade(rgb, 1.3), rot=45)


def _shard(root, rgb, b):
    """Faceted violet splinter."""
    _q(root, b, 0.0, 0.0, 0.024, 0.052, _shade(rgb, 0.55), rot=22)
    _q(root, b + 1, 0.0, 0.0, 0.017, 0.044, rgb, rot=22)
    _q(root, b + 2, -0.003, 0.002, 0.005, 0.034, _shade(rgb, 1.45), rot=22)
    _q(root, b + 1, 0.017, -0.014, 0.010, 0.022, _shade(rgb, 0.8), rot=-30)


def _ember(root, rgb, b):
    """Golden coal with a flame tongue."""
    _q(root, b, 0.0, -0.008, 0.040, 0.034, _shade(rgb, 0.6), model="circle")
    _q(root, b + 1, 0.0, -0.008, 0.030, 0.025, rgb, model="circle")
    _q(root, b + 1, 0.0, 0.012, 0.018, 0.018, rgb, rot=45)
    _q(root, b + 2, 0.0, -0.008, 0.014, 0.013, (255, 244, 200), model="circle")
    _q(root, b + 3, 0.0, 0.030, 0.006, 0.006, (255, 232, 140), rot=45)


_MOTIFS = {
    "faded_mote": _mote, "storied_shard": _shard, "hallowed_ember": _ember,
    "spring_water": _spring_water, "distilled_spirit": _spirit, "honeycomb": _honeycomb, "copper_filings": _filings,
    "cinnabar_dust": _dust, "brine_salt": _salt, "silver_filings": _filings, "moonstone_dust": _moonstone,
    "verdigris_powder": _verdigris, "amber_resin": _amber, "spider_venom": _venom, "ectoplasm": _ectoplasm,
    "dweller_ichor": _ichor, "fen_dew": _spring_water, "wyrd_dust": _moonstone,
}


def build_alchemy_icon(root: Entity, icon_key: str, b: int) -> bool:
    parts = icon_key.split(":")
    if len(parts) < 3 or parts[0] not in ("alch_potion", "alch_reagent"):
        return False
    rgb = _rgb(parts[1])
    if parts[0] == "alch_potion":
        quint = parts[2] == "q"
        tier_ch = parts[3] if len(parts) > 3 else "e"
        glass = (236, 244, 252) if not quint else (255, 240, 176)
        if tier_ch == "d":
            # Compact slender vial
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.008), scale=(0.030, 0.040), color=color.rgb32(*glass)), b)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, -0.012), scale=(0.022, 0.028), color=color.rgb32(*rgb)), b + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.016), scale=(0.012, 0.012), color=color.rgb32(*glass)), b + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.026), scale=(0.014, 0.008), color=color.rgb32(164, 112, 64)), b + 2)
        elif tier_ch == "t":
            # Collared wide decanter
            _ui_layer(Entity(parent=root, model="circle", position=(0.0, -0.010), scale=(0.050, 0.044), color=color.rgb32(*glass)), b)
            _ui_layer(Entity(parent=root, model="circle", position=(0.0, -0.012), scale=(0.042, 0.036), color=color.rgb32(*rgb)), b + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.015), scale=(0.020, 0.008), color=color.rgb32(226, 184, 72)), b + 2)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.022), scale=(0.013, 0.012), color=color.rgb32(*glass)), b + 1)
            _ui_layer(Entity(parent=root, model="quad", position=(0.0, 0.031), scale=(0.016, 0.008), color=color.rgb32(164, 112, 64)), b + 2)
        else:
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
    motif = parts[3] if len(parts) > 3 else ""
    fn = _MOTIFS.get(motif)
    if fn is not None:
        fn(root, rgb, b)
        return True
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
