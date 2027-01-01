"""2D art for learned spells: an outlined glyph for the spellbook and a tan scroll for Spell Page items.

Glyphs come from `ui.status_icons.ICONS`; spells that already have a buff/debuff icon reuse it, the rest map
to the spellbook-only art in `SPELL_ICON_ART`. Pure data until a `*_texture` function is called.
"""
from __future__ import annotations

from types import SimpleNamespace

from assets.magic import SPELL_CATALOG
from ui.status_icons import ICONS, PALETTE, icon_pixels, resolve_icon_art

Pixel = tuple[int, int, int, int]

SPELL_ICON_ART: dict[str, str] = {
    "apprentice_magic_bolt": "magic_star",
    "adept_magic_bolt": "magic_star",
    "apprentice_ember_bolt": "ember_spark",
    "adept_fireball": "fireball",
    "archmage_flame_field": "flame_field",
    "wizard_flame_wall": "flame_wall",
    "apprentice_ice_shard": "ice_shard",
    "adept_frost_burst": "frost_fireball",
    "archmage_frost_field": "frost_flame_field",
    "wizard_ice_wall": "frost_flame_wall",
    "apprentice_stone_shard": "stone_shard",
    "adept_boulder": "earth_fireball",
    "archmage_quake": "earth_flame_field",
    "wizard_spike_wall": "earth_flame_wall",
    "apprentice_shadow_bolt": "shadow_ember_bolt",
    "adept_shadow_burst": "shadow_fireball",
    "archmage_umbral_field": "shadow_flame_field",
    "wizard_shadow_wall": "shadow_flame_wall",
    "adept_arcane_burst": "arcane_fireball",
    "archmage_arcane_field": "arcane_flame_field",
    "wizard_arcane_wall": "arcane_ward",
    "adept_heal": "heal",
    "archmage_heal": "heal",
    "adept_healing_circle": "healing_circle",
    "archmage_chain_heal": "chain_heal",
    "adept_life_drain": "decay",
    "adept_blink": "portal",
    "adept_leap": "rewind",
    "adept_invisibility": "ghost",
    "apprentice_detect": "detect",
    "apprentice_tidal_bolt": "tidal_bolt",
    "apprentice_holy_bolt": "holy_bolt",
    "adept_holy_bolt": "holy_bolt",
    "archmage_smite": "smite",
    "adept_bolt": "sky_bolt",
    "adept_void": "void",
    "archmage_chain_lightning": "chain_lightning",
    "archmage_nova": "nova",
    "archmage_entropic_decay": "decay",
    "apprentice_heal": "heal",
    "apprentice_summon_skeleton": "skeleton",
    "apprentice_summon_zombie": "zombie",
    "adept_summon_bear": "werebear",
    "adept_morph_werebear": "morph_werebear",
    "adept_morph_cheetah": "morph_cheetah",
    "adept_summon_gargoyle": "gargoyle",
    "archmage_summon_fiend": "fiend",
    "archmage_summon_stone_golem": "golem",
    "archmage_totem_flame": "flame_totem",
    "adept_fiddle": "lockpick",
    "archmage_stop": "time_stop",
    "adept_bone_stir": "skeleton",
    "archmage_shambling_wake": "zombie",
    "wizard_summon_undead_cleric": "cleric",
    "wizard_portal": "portal",
    "wizard_disengage": "gear",
    "archmage_venom_mist": "venom_cloud",
    "wizard_unwind": "rewind",
}

# Spellbook-only 16x16 glyphs for shapes the 10x10 icon grid cannot hold (pages keep the small `ICONS` art).
FINE_ART: dict[str, tuple[str, ...]] = {
    "healing_circle": (
        "......RRRR......",
        "....RRRRRRRR....",
        "...RR......RR...",
        "..R..........R..",
        ".RR..RR..RR..RR.",
        ".R..RRRRRRRR..R.",
        "RR..RRRWWRRR..RR",
        "RR..RRWWWWRR..RR",
        "RR..RRRWWRRR..RR",
        "RR...RRRRRR...RR",
        ".R....RRRR....R.",
        ".RR....RR....RR.",
        "..R..........R..",
        "...RR......RR...",
        "....RRRRRRRR....",
        "......RRRR......",
    ),
    "chain_heal": (
        "................",
        "................",
        ".....RR..RR.....",
        "....RRRRRRRR....",
        "...RRRRRRRRRR...",
        ".MMRRRRWWRRRRMM.",
        "MMMRRRRWWRRRRMMM",
        "MMMRRWWWWWWRRMMM",
        "MMMRRRRWWRRRRMMM",
        ".MM.RRRWWRRR.MM.",
        "..M..RRRRRR..M..",
        "......RRRR......",
        ".......RR.......",
        "................",
        "................",
        "................",
    ),
    "chain_lightning": (
        "..........YY....",
        ".........YWY....",
        "........YWWY....",
        ".......YWWY..CW.",
        "......YWWY...WC.",
        ".....YWWY.......",
        "....YWWWWYYYY...",
        "...YWWWWWWWY....",
        "....YYYYWWY.....",
        ".......YWWY.....",
        ".CW...YWWY......",
        ".WC..YWWY.......",
        "....YWWY........",
        "...YWYy.........",
        "..YYy...........",
        "..y.............",
    ),
}

_CLEAR: Pixel = (0, 0, 0, 0)
_INK: Pixel = (22, 18, 30, 255)
_PAPER: Pixel = (232, 208, 160, 255)
_PAPER_SHADE: Pixel = (196, 164, 112, 255)
_PAPER_EDGE: Pixel = (110, 78, 44, 255)


def spell_icon_name(spell_id: str) -> str:
    """The `ICONS` entry that depicts `spell_id`."""
    art = SPELL_ICON_ART.get(spell_id)
    if art is not None:
        return art
    spell = SPELL_CATALOG[spell_id]
    effect = SimpleNamespace(spell_id=spell_id, name=spell.name, is_debuff=not getattr(spell, "is_beneficial", True))
    resolved = resolve_icon_art(effect)
    return resolved if resolved in ICONS else "generic_buff"


def outlined_pixels(spell_id: str, *, fine: bool = True) -> list[list[Pixel]]:
    """The spell's glyph with a one-pixel ink outline so pale art stays legible on parchment."""
    name = spell_icon_name(spell_id)
    if fine and name in FINE_ART:
        src = [[(*PALETTE[ch], 255) if ch != "." else _CLEAR for ch in line] for line in FINE_ART[name]]
    else:
        src = icon_pixels(name)
    size = len(src) + 2
    out = [[_CLEAR] * size for _ in range(size)]
    opaque = {(x, y) for y, row in enumerate(src) for x, px in enumerate(row) if px[3]}
    for x, y in opaque:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            out[y + 1 + dy][x + 1 + dx] = _INK
    for x, y in opaque:
        out[y + 1][x + 1] = src[y][x]
    return out


def page_pixels(spell_id: str) -> list[list[Pixel]]:
    """18x18 scroll (rolled ends top and bottom) with the spell's glyph on it and rank pips on the lower roll."""
    size = 18
    out = [[_CLEAR] * size for _ in range(size)]
    for y in range(size):
        roll = y < 3 or y >= size - 3
        x0, x1 = (0, size) if roll else (2, size - 2)
        for x in range(x0, x1):
            edge = x in (x0, x1 - 1) or y in (0, 2, size - 3, size - 1)
            out[y][x] = _PAPER_EDGE if edge else (_PAPER_SHADE if roll else _PAPER)
    for y, row in enumerate(outlined_pixels(spell_id, fine=False)):
        for x, px in enumerate(row):
            if px[3]:
                out[y + 3][x + 3] = px
    tier = SPELL_CATALOG[spell_id].rank.tier
    start = size // 2 - (2 * tier - 1) // 2
    for i in range(tier):
        out[size - 2][start + 2 * i] = _INK
    return out


_TEX_CACHE: dict[str, object] = {}


def _texture(key: str, rows: list[list[Pixel]]):
    """Nearest-filtered Ursina `Texture` from top-row-first RGBA rows (needs Panda3D)."""
    tex = _TEX_CACHE.get(key)
    if tex is None:
        import numpy as np
        from panda3d.core import Texture as PandaTexture
        from ursina import Texture

        h, w = len(rows), len(rows[0])
        arr = np.array(rows[::-1], dtype=np.uint8).reshape(h, w, 4)
        ptex = PandaTexture(key)
        ptex.setup2dTexture(w, h, PandaTexture.T_unsigned_byte, PandaTexture.F_rgba8)
        ptex.setRamImageAs(arr.tobytes(), "RGBA")
        ptex.setWrapU(PandaTexture.WM_clamp)
        ptex.setWrapV(PandaTexture.WM_clamp)
        ptex.setMagfilter(PandaTexture.FT_nearest)
        ptex.setMinfilter(PandaTexture.FT_nearest)
        tex = _TEX_CACHE[key] = Texture(ptex)
    return tex


def spell_texture(spell_id: str):
    return _texture(f"spell_art_{spell_id}", outlined_pixels(spell_id))


def page_texture(spell_id: str):
    return _texture(f"spell_page_{spell_id}", page_pixels(spell_id))
