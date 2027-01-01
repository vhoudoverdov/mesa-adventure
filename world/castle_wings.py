"""The wings the frontier forts build inside Crownwatch Castle (`core/crown_seat.py`), as plain data and boxes.

Each wing has a patch of floor in one of the castle's rooms and looks different in each state: nothing, a building site,
a working wing (lamps lit, its keeper present), a dark one (same furniture, no people or light) or burned. Envoys of
friendly forts stand along the Throne Gallery beside their fort's colours.

`CastleWorldData.apply_seat` takes `wing_npcs` and `wing_obstacles`; `CastleScene` calls `build_wings`. Furniture steps
at least 0.012u proud of whatever it touches, so nothing z-fights.
"""
from __future__ import annotations

from typing import Any, Callable

from assets.npcs.townsfolk import TownsfolkNPC

RGB = tuple[int, int, int]
SpanFn = Callable[..., None]                                  # (x0, x1, y0, y1, z0, z1, rgb, emissive=False)
FlameFn = Callable[[float, float, float, float], None]        # (x, y, z, size)
Box = tuple[float, float, float, float]

MAIN_Y, GALLERY_Y, UPPER_Y, LOWER_Y = 0.0, 2.0, 4.0, -4.0     # as in `world/castle_data.py`

OAK: RGB = (98, 64, 38)
OAK_DARK: RGB = (66, 42, 26)
PALE_WOOD: RGB = (166, 126, 78)
IRON: RGB = (40, 42, 48)
STEEL: RGB = (180, 184, 192)
GOLD: RGB = (226, 184, 72)
LINEN: RGB = (232, 228, 214)
CHAR: RGB = (34, 30, 30)
CHAR_LIGHT: RGB = (62, 54, 50)
ASH: RGB = (88, 84, 82)
PARCHMENT: RGB = (222, 204, 160)
LAMP: RGB = (255, 214, 130)

# wing_id -> (floor height, furniture boxes (x0, x1, z0, z1) that are solid, floor patch for a site or ruins)
PATCHES: dict[str, tuple[float, tuple[Box, ...], Box]] = {
    "feast": (MAIN_Y, ((13.9, 18.1, -17.4, -9.6),), (14.4, 17.6, -15.4, -11.6)),
    "infirmary": (MAIN_Y, ((-20.8, -18.4, -16.6, -15.3), (-20.8, -18.4, -13.8, -12.5), (-20.6, -18.8, -10.9, -9.9)),
                  (-20.8, -18.0, -15.0, -11.6)),
    "campaign": (UPPER_Y, ((-18.2, -14.8, 23.8, 26.0),), (-18.2, -14.8, 23.4, 26.4)),
    "rangers": (UPPER_Y, ((-34.4, -31.0, 17.0, 17.9),), (-34.4, -31.2, 17.2, 19.8)),
    "masons": (LOWER_Y, ((-40.6, -38.4, 6.2, 8.2), (-36.4, -34.2, 6.6, 8.2)), (-40.0, -35.0, 5.6, 8.2)),
    "stall": (LOWER_Y, ((43.4, 44.4, -5.6, -1.8),), (43.2, 46.2, -5.2, -2.0)),
}
GARDEN_DOOR: tuple[float, float] = (12.2, 7.4)                # where the player stands to go out to the Royal Garden
GARDEN_RETURN: tuple[float, float, float] = (12.2, 6.2, 180.0)
ENVOY_SPOTS: dict[str, tuple[float, float, float]] = {        # site_id -> (x, z, facing)
    "badlands_pass": (-6.3, 3.6, 90.0), "fen_causeway": (-6.3, 6.5, 90.0), "taiga_ridge": (-6.3, 9.6, 90.0),
    "dwarven_approach": (6.3, 3.6, -90.0), "cove_waypost": (6.3, 6.5, -90.0), "hollow_glade": (6.3, 9.6, -90.0),
}


def standing(state: str) -> bool:
    return state in ("working", "dark")


def wing_obstacles(wings: dict[str, str]) -> list[tuple[float, float, float, float, float]]:
    """Solid furniture of the wings as they are, in the format of `castle_data.OBSTACLES`."""
    out = []
    for wid, (fy, solid, patch) in PATCHES.items():
        state = wings.get(wid, "none")
        if state != "none":
            out += [(*b, fy) for b in (solid if standing(state) else (patch,))]
    return out


def _npc(npc_id: str, name: str, title: str, at: tuple[float, float, float, float], robe: RGB, accent: RGB, hair: RGB,
         style: str, lines: tuple[str, ...], **more: Any) -> TownsfolkNPC:
    x, y, z, facing = at
    return TownsfolkNPC(npc_id=npc_id, name=name, title=title, role=more.pop("role", "artisan"), zone="castle", x=x, y=y, z=z,
                        facing_deg=facing, robe_primary_rgb=robe, robe_accent_rgb=accent, hair_rgb=hair, hair_style=style,
                        dialogue_lines=lines, **more)


KEEPERS: dict[str, Callable[[], TownsfolkNPC]] = {
    "campaign": lambda: _npc(
        "castle_keeper_campaign", "Scout Ferran", "Mapkeeper from Sunscorch Pass", (-16.5, UPPER_Y, 27.0, 180.0), (150, 84, 48),
        (224, 196, 140), (58, 40, 28), "parted",
        ("Raiders draw poor maps, but they do draw them. Look here.", "Every pin is a stronghold. I would like fewer pins.")),
    "rangers": lambda: _npc(
        "castle_keeper_rangers", "Warden Isolde", "Ranger from Briarwatch Gate", (-32.6, UPPER_Y, 19.0, 0.0), (48, 84, 52),
        (168, 148, 96), (96, 58, 34), "braid",
        ("Tracks, smoke, silence. Any of them tells you where they strike next.", "We ride out before dawn and report by noon.")),
    "feast": lambda: _npc(
        "castle_keeper_feast", "Hostess Runa", "Table warden from Frostpine Watch", (19.6, MAIN_Y, -12.4, -90.0), (96, 120, 150),
        (236, 232, 224), (226, 206, 160), "bun",
        ("Whoever holds a fort eats here for free. That is the whole law of this table.",
         "Fill a fighter's plate and the next march is half won.")),
    "masons": lambda: _npc(
        "castle_keeper_masons", "Borin Flint", "Master mason from Ashgate Redoubt", (-37.4, LOWER_Y, 5.4, 180.0), (112, 92, 72),
        (196, 160, 82), (140, 74, 38), "parted",
        ("Your walls were built by people in a hurry. Mine will not be.", "Good ore, dry timber and no poets. Then we finish on time."),
        role="dwarf_miner"),
    "stall": lambda: _npc(
        "castle_keeper_stall", "Nerys Tidewell", "Trader from Saltwind Waypost", (45.5, LOWER_Y, -3.7, -90.0), (38, 104, 116),
        (236, 214, 150), (46, 34, 30), "shoulder",
        ("Whatever the last wagon carried, I have it. Whatever it did not carry, I have not.",
         "Salt air keeps a ledger honest. I miss it down here.")),
    "infirmary": lambda: _npc(
        "castle_keeper_infirmary", "Sister Maelle", "Healer from Sporelight Reach", (-17.3, MAIN_Y, -11.4, 90.0), (224, 222, 210),
        (88, 150, 128), (122, 66, 44), "bun",
        ("Two beds, and both are for those who would not walk home otherwise.", "Glowcap on the wound, sleep, and no visitors with swords.")),
}
_ENVOYS: dict[str, tuple[str, RGB, RGB, RGB, str]] = {
    "badlands_pass": ("Envoy Tamsin", (168, 92, 54), (236, 206, 142), (40, 30, 26), "shoulder"),
    "fen_causeway": ("Envoy Corwin", (54, 74, 62), (150, 168, 120), (92, 70, 48), "parted"),
    "taiga_ridge": ("Envoy Sigrun", (110, 136, 168), (238, 238, 240), (232, 214, 170), "braid"),
    "dwarven_approach": ("Envoy Dagna", (96, 78, 64), (214, 150, 62), (156, 82, 40), "braid"),
    "cove_waypost": ("Envoy Marlo", (36, 96, 120), (244, 222, 160), (30, 26, 28), "parted"),
    "hollow_glade": ("Envoy Ilse", (104, 72, 132), (150, 230, 200), (196, 190, 210), "bun"),
}
_ENVOY_LINES: tuple[str, ...] = (
    "I speak for {fort}. Our roads are open to the throne.",
    "Send a wagon here from a fort and it will be put to use the same day.",
    "{fort} gives what it can. We only ask to be heard when our turn comes.",
)


def wing_npcs(wings: dict[str, str], envoys: dict[str, str]) -> list[TownsfolkNPC]:
    """Keepers of the wings at work and the envoys of friendly forts (`envoys`: site_id -> fort name)."""
    out = [KEEPERS[w]() for w, state in wings.items() if state == "working" and w in KEEPERS]
    for sid, fort in envoys.items():
        name, robe, accent, hair, style = _ENVOYS[sid]
        x, z, facing = ENVOY_SPOTS[sid]
        out.append(_npc(f"castle_envoy_{sid}", name, f"Envoy of {fort}", (x, GALLERY_Y, z, facing), robe, accent, hair, style,
                        tuple(line.format(fort=fort) for line in _ENVOY_LINES), held_item="book",
                        book_rgb=accent))
    return out


# --- Boxes ------------------------------------------------------------------------------------------------------
def _table(s: SpanFn, x0: float, x1: float, z0: float, z1: float, fy: float, h: float, rgb: RGB = OAK) -> float:
    """A trestle table. Returns the height of its top."""
    s(x0, x1, fy + h - 0.10, fy + h, z0, z1, rgb)
    for px in (x0 + 0.12, x1 - 0.26):
        for pz in (z0 + 0.12, z1 - 0.26):
            s(px, px + 0.14, fy, fy + h - 0.10, pz, pz + 0.14, OAK_DARK)
    return fy + h


def _candle(s: SpanFn, flame: FlameFn, x: float, y: float, z: float, lit: bool) -> None:
    s(x - 0.09, x + 0.09, y, y + 0.03, z - 0.09, z + 0.09, GOLD)
    s(x - 0.035, x + 0.035, y + 0.03, y + 0.24, z - 0.035, z + 0.035, (236, 226, 200))
    if lit:
        flame(x, y + 0.24, z, 1.5)


def _feast(s: SpanFn, flame: FlameFn, lit: bool) -> None:
    fy = MAIN_Y
    s(13.5, 18.5, fy, fy + 0.03, -17.8, -9.2, (40, 58, 104))
    s(13.7, 18.3, fy + 0.03, fy + 0.045, -17.6, -9.4, (58, 80, 134))
    f = fy + 0.045
    top = _table(s, 15.0, 17.0, -17.2, -9.8, f, 0.92)
    s(15.55, 16.45, top, top + 0.015, -17.0, -10.0, (196, 206, 220))
    for x0, x1 in ((13.95, 14.50), (17.50, 18.05)):
        s(x0, x1, f + 0.38, f + 0.48, -17.0, -10.0, OAK)
        for z in (-16.7, -13.6, -10.5):
            s(x0 + 0.08, x1 - 0.08, f, f + 0.38, z - 0.10, z + 0.10, OAK_DARK)
    for i in range(5):                                      # a place laid on either side
        z = -16.3 + i * 1.4
        for x in (15.28, 16.72):
            s(x - 0.17, x + 0.17, top, top + 0.03, z - 0.17, z + 0.17, STEEL)
            s(x - 0.06, x + 0.06, top, top + 0.18, z + 0.26, z + 0.38, GOLD)
            if lit:
                s(x - 0.09, x + 0.09, top + 0.03, top + 0.11, z - 0.09, z + 0.09, (172, 104, 52))
    t = top + 0.015
    if lit:                                                 # a roast, bread and a bowl of apples
        s(15.72, 16.28, t, t + 0.04, -14.0, -13.2, STEEL)
        s(15.82, 16.18, t + 0.04, t + 0.28, -13.9, -13.3, (150, 82, 40))
        s(15.80, 16.20, t, t + 0.16, -11.9, -11.4, (206, 158, 88))
        s(15.78, 16.22, t, t + 0.10, -15.8, -15.36, OAK_DARK)
        for dx, dz in ((-0.1, -0.1), (0.1, -0.08), (-0.02, 0.1)):
            s(16.0 + dx - 0.07, 16.0 + dx + 0.07, t + 0.10, t + 0.23, -15.58 + dz - 0.07, -15.58 + dz + 0.07, (190, 44, 40))
    for z in (-14.8, -12.5, -10.6):
        _candle(s, flame, 16.0, t, z, lit)


def _infirmary(s: SpanFn, flame: FlameFn, lit: bool) -> None:
    fy = MAIN_Y
    for z0, blanket in ((-16.5, (88, 150, 128)), (-13.7, (120, 166, 190))):
        z1 = z0 + 1.1
        s(-20.7, -18.5, fy + 0.30, fy + 0.42, z0, z1, OAK)
        for px in (-20.66, -18.68):
            for pz in (z0 + 0.04, z1 - 0.18):
                s(px, px + 0.14, fy, fy + 0.30, pz, pz + 0.14, OAK_DARK)
        s(-20.82, -20.7, fy, fy + 1.05, z0 + 0.02, z1 - 0.02, OAK_DARK)
        s(-20.62, -18.58, fy + 0.42, fy + 0.58, z0 + 0.06, z1 - 0.06, LINEN)
        s(-20.50, -20.02, fy + 0.58, fy + 0.72, z0 + 0.20, z1 - 0.20, (246, 244, 238))
        s(-19.75, -18.55, fy + 0.58, fy + 0.64, z0 + 0.03, z1 - 0.03, blanket)
    for z in (-14.9, -14.3):                                # folding screen between the beds
        s(-20.6, -19.4, fy + 0.10, fy + 1.70, z - 0.03, z + 0.03, LINEN)
        for px in (-20.68, -19.40):
            s(px, px + 0.08, fy, fy + 1.78, z - 0.05, z + 0.05, OAK)
    top = _table(s, -20.6, -18.8, -10.9, -9.9, fy, 0.86)
    for i, rgb in enumerate(((70, 190, 120), (200, 60, 70), (90, 120, 220), (226, 190, 80))):
        x = -20.35 + i * 0.26
        s(x - 0.07, x + 0.07, top, top + 0.20, -10.72, -10.58, rgb)
        s(x - 0.03, x + 0.03, top + 0.20, top + 0.28, -10.68, -10.62, PALE_WOOD)
    s(-20.3, -19.7, top, top + 0.12, -10.35, -10.05, LINEN)
    _candle(s, flame, -19.05, top, -10.4, lit)


def _campaign(s: SpanFn, flame: FlameFn, lit: bool) -> None:
    fy = UPPER_Y
    top = _table(s, -18.2, -14.8, 23.8, 26.0, fy, 0.95, OAK_DARK)
    s(-18.0, -15.0, top, top + 0.02, 24.0, 25.8, PARCHMENT)
    m = top + 0.02
    for x0, x1, z0, z1, rgb in ((-17.8, -16.9, 24.2, 24.8, (176, 110, 70)), (-16.6, -15.6, 24.3, 24.9, (110, 146, 92)),
                                (-17.5, -16.6, 25.1, 25.6, (128, 150, 170)), (-16.3, -15.3, 25.15, 25.6, (84, 122, 84))):
        s(x0, x1, m, m + 0.014, z0, z1, rgb)
    for x, z, rgb in ((-17.4, 24.5, (190, 40, 40)), (-16.1, 24.6, (60, 90, 200)), (-17.0, 25.35, (190, 40, 40)),
                      (-15.7, 25.4, (60, 90, 200)), (-16.5, 24.98, GOLD)):
        s(x - 0.018, x + 0.018, m + 0.014, m + 0.34, z - 0.018, z + 0.018, IRON)
        s(x + 0.018, x + 0.20, m + 0.22, m + 0.33, z - 0.012, z + 0.012, rgb)
    for i, (x, rgb) in enumerate(((-18.05, PARCHMENT), (-17.88, (206, 186, 140)))):     # spare maps, rolled
        s(x - 0.06, x + 0.06, fy + 0.02, fy + 0.95 + 0.14 * i, 26.10, 26.22, rgb)
    _candle(s, flame, -15.15, m, 24.12, lit)


def _rangers(s: SpanFn, flame: FlameFn, lit: bool) -> None:
    fy = UPPER_Y
    s(-34.5, -30.9, fy, fy + 0.03, 16.9, 19.9, (62, 88, 58))
    f = fy + 0.03
    s(-34.4, -31.0, f, f + 0.90, 17.0, 17.8, OAK)
    s(-34.46, -30.94, f + 0.90, f + 0.98, 16.96, 17.86, OAK_DARK)
    for i in range(3):
        x0 = -34.3 + i * 1.12
        s(x0, x0 + 0.96, f + 0.12, f + 0.78, 17.8, 17.83, PALE_WOOD)
        s(x0 + 0.40, x0 + 0.56, f + 0.42, f + 0.50, 17.83, 17.87, IRON)
    t = f + 0.98
    s(-34.1, -33.1, t, t + 0.02, 17.1, 17.7, PARCHMENT)
    s(-33.9, -33.3, t + 0.02, t + 0.035, 17.2, 17.6, (110, 146, 92))
    for i in range(6):                                      # arrows in a quiver, a horn and a folded cloak
        ax = -32.58 + 0.07 * (i % 3)
        az = 17.28 + 0.12 * (i // 3)
        s(ax - 0.012, ax + 0.012, t + 0.40, t + 0.78, az - 0.012, az + 0.012, PALE_WOOD)
        s(ax - 0.03, ax + 0.03, t + 0.78, t + 0.90, az - 0.03, az + 0.03, (214, 60, 50) if i % 2 else LINEN)
    s(-32.66, -32.36, t, t + 0.42, 17.18, 17.50, (120, 76, 44))
    s(-32.0, -31.5, t, t + 0.12, 17.2, 17.65, (48, 84, 52))
    _candle(s, flame, -31.2, t, 17.4, lit)


def _masons(s: SpanFn, flame: FlameFn, lit: bool) -> None:
    fy = LOWER_Y
    top = _table(s, -40.6, -38.4, 6.2, 8.2, fy, 0.80)                       # a block on the bench, half dressed
    s(-40.1, -39.1, top, top + 0.62, 6.7, 7.7, (156, 162, 172))
    s(-40.13, -39.6, top + 0.10, top + 0.56, 6.67, 7.2, (182, 188, 196))
    s(-38.95, -38.55, top, top + 0.07, 6.5, 6.57, OAK)
    s(-38.72, -38.52, top, top + 0.15, 6.44, 6.64, IRON)
    for x, z, y, rgb in ((-36.35, 6.65, 0.0, (142, 148, 158)), (-35.25, 6.65, 0.0, (166, 172, 180)),
                         (-36.35, 7.45, 0.0, (152, 158, 168)), (-35.25, 7.45, 0.0, (142, 148, 158)),
                         (-35.85, 7.0, 0.62, (176, 182, 190))):
        s(x, x + 1.02, fy + y, fy + y + 0.62, z, z + 0.72, rgb)
    if lit:
        s(-38.0, -37.92, fy, fy + 2.0, 8.5, 8.58, IRON)
        s(-38.10, -37.82, fy + 2.0, fy + 2.34, 8.40, 8.68, LAMP, emissive=True)
        s(-38.14, -37.78, fy + 2.34, fy + 2.40, 8.36, 8.72, IRON)


def _stall(s: SpanFn, flame: FlameFn, lit: bool) -> None:
    fy = LOWER_Y
    s(43.4, 44.4, fy, fy + 1.0, -5.6, -1.8, OAK)
    s(43.34, 44.46, fy + 1.0, fy + 1.1, -5.66, -1.74, PALE_WOOD)
    for x in (43.2, 46.5):
        for z in (-5.8, -1.72):
            s(x, x + 0.12, fy, fy + 3.2, z, z + 0.12, OAK_DARK)
    for i in range(8):
        z0 = -5.90 + i * 0.54
        s(42.95, 46.72, fy + 3.2, fy + 3.3, z0, z0 + 0.54, (38, 128, 140) if i % 2 == 0 else (236, 228, 206))
    t = fy + 1.1
    for z, rgb in ((-5.1, (126, 84, 50)), (-4.3, (116, 116, 126)), (-3.0, (84, 140, 76)), (-2.3, (206, 190, 150))):
        s(43.62, 44.16, t, t + 0.10, z - 0.26, z + 0.26, OAK_DARK)
        s(43.68, 44.10, t + 0.10, t + 0.30, z - 0.20, z + 0.20, rgb)
    if lit:
        s(44.88, 44.92, fy + 2.62, fy + 3.2, -3.78, -3.74, IRON)
        s(44.74, 45.06, fy + 2.30, fy + 2.62, -3.92, -3.60, LAMP, emissive=True)


_BUILDERS: dict[str, Callable[[SpanFn, FlameFn, bool], None]] = {
    "feast": _feast, "infirmary": _infirmary, "campaign": _campaign, "rangers": _rangers, "masons": _masons, "stall": _stall,
}


def _site(s: SpanFn, fy: float, patch: Box) -> None:
    """Stacked timber, a crate of fittings and cut stone, waiting for the builders."""
    x0, _x1, z0, _z1 = patch
    for row in range(3):
        for i in range(4 - row):
            z = z0 + 0.10 + row * 0.17 + i * 0.34
            s(x0 + 0.1 + 0.05 * row, x0 + 2.5 - 0.07 * row, fy + row * 0.24, fy + row * 0.24 + 0.23, z, z + 0.30,
              (PALE_WOOD, (150, 112, 68), (176, 138, 90))[(row + i) % 3])
    s(x0 + 0.2, x0 + 1.1, fy, fy + 0.78, z0 + 1.8, z0 + 2.5, OAK)
    s(x0 + 0.17, x0 + 1.13, fy + 0.34, fy + 0.44, z0 + 1.77, z0 + 2.53, OAK_DARK)
    s(x0 + 1.5, x0 + 2.3, fy, fy + 0.5, z0 + 1.85, z0 + 2.45, (142, 148, 158))


def _ruin(s: SpanFn, fy: float, patch: Box) -> None:
    """Burned-out wing: scorched floor, fallen beams and ash."""
    x0, x1, z0, z1 = patch
    s(x0, x1, fy, fy + 0.02, z0, z1, (46, 42, 42))
    s(x0 + 0.5, x1 - 0.6, fy + 0.02, fy + 0.035, z0 + 0.4, z1 - 0.5, CHAR)
    f = fy + 0.035
    cx, cz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
    s(cx - 1.2, cx + 1.1, f, f + 0.22, cz - 0.62, cz - 0.38, CHAR)
    s(cx - 0.3, cx - 0.04, f, f + 0.19, cz - 0.30, cz + 1.05, CHAR_LIGHT)
    s(cx + 0.35, cx + 0.58, f, f + 1.15, cz + 0.10, cz + 0.33, CHAR)
    s(cx - 1.0, cx - 0.45, f, f + 0.16, cz + 0.15, cz + 0.72, ASH)
    s(cx + 0.72, cx + 1.20, f, f + 0.11, cz - 0.12, cz + 0.45, ASH)


def _garden_door(s: SpanFn) -> None:
    """Postern to the Royal Garden in the East wing's north wall (the wall's face is at z = 8)."""
    x = GARDEN_DOOR[0]
    s(x - 1.05, x + 1.05, 0.0, 2.75, 7.86, 8.0, (150, 146, 140))
    s(x - 0.72, x + 0.72, 2.75, 3.00, 7.88, 8.0, (150, 146, 140))
    s(x - 0.78, x + 0.78, 0.02, 2.48, 7.80, 7.86, (78, 104, 60))
    for i in range(1, 4):
        xb = x - 0.78 + i * 0.39
        s(xb - 0.015, xb + 0.015, 0.05, 2.45, 7.785, 7.80, (52, 72, 42))
    for y in (0.5, 1.9):
        s(x - 0.74, x + 0.74, y, y + 0.10, 7.765, 7.785, IRON)
    s(x + 0.48, x + 0.60, 1.10, 1.24, 7.74, 7.785, GOLD)
    for dx in (-1.35, 1.35):                                # potted box trees
        s(x + dx - 0.24, x + dx + 0.24, 0.0, 0.42, 7.30, 7.78, (168, 96, 64))
        s(x + dx - 0.30, x + dx + 0.30, 0.42, 1.02, 7.24, 7.84, (40, 112, 50))
        s(x + dx - 0.19, x + dx + 0.19, 1.02, 1.42, 7.35, 7.73, (52, 134, 58))


def build_wings(s: SpanFn, flame: FlameFn, wings: dict[str, str], envoys: dict[str, RGB]) -> None:
    """Emit every wing in its state, and each envoy's standard (`envoys`: site_id -> colour)."""
    for wid, (fy, _solid, patch) in PATCHES.items():
        state = wings.get(wid, "none")
        if standing(state):
            _BUILDERS[wid](s, flame, state == "working")
        elif state == "site":
            _site(s, fy, patch)
        elif state == "burned":
            _ruin(s, fy, patch)
    if standing(wings.get("garden", "none")):
        _garden_door(s)
    for sid, rgb in envoys.items():
        x, z, _f = ENVOY_SPOTS[sid]
        side = 1.0 if x > 0 else -1.0
        px, pz = x + side * 0.55, z - 0.85
        y = GALLERY_Y
        s(px - 0.18, px + 0.18, y, y + 0.08, pz - 0.18, pz + 0.18, IRON)
        s(px - 0.035, px + 0.035, y + 0.08, y + 2.7, pz - 0.035, pz + 0.035, OAK_DARK)
        s(px - 0.07, px + 0.07, y + 2.7, y + 2.84, pz - 0.07, pz + 0.07, GOLD)
        xa, xb = sorted((px - side * 0.035, px - side * 0.065))
        s(xa, xb, y + 1.35, y + 2.60, pz - 0.36, pz + 0.36, rgb)
        xa, xb = sorted((px - side * 0.065, px - side * 0.085))
        s(xa, xb, y + 1.85, y + 2.15, pz - 0.14, pz + 0.14, GOLD)
