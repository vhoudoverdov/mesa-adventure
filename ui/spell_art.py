"""2D art for learned spells: an outlined glyph for the spellbook and a tan scroll for Spell Page items.

Glyphs come from `ui.status_icons.ICONS`; spells that already have a buff/debuff icon reuse it, the rest map
to the spellbook-only art in `SPELL_ICON_ART`. Pure data until a `*_texture` function is called.
"""
from __future__ import annotations

from types import SimpleNamespace

from assets.magic import SPELL_CATALOG
from ui.status_icons import ICON_PX, ICONS, icon_pixels, resolve_icon_art

Pixel = tuple[int, int, int, int]

SPELL_ICON_ART: dict[str, str] = {
    "apprentice_magic_bolt": "arcane_bolt",
    "adept_magic_bolt": "arcane_bolt",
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
    "adept_summon_werebear": "werebear",
    "adept_summon_gargoyle": "gargoyle",
    "archmage_summon_fiend": "fiend",
    "archmage_summon_stone_golem": "golem",
    "adept_fiddle": "lockpick",
    "archmage_stop": "time_stop",
    "adept_bone_stir": "skeleton",
    "archmage_shambling_wake": "zombie",
    "wizard_summon_undead_cleric": "cleric",
    "wizard_portal": "portal",
    "wizard_unwind": "rewind",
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


def outlined_pixels(spell_id: str) -> list[list[Pixel]]:
    """The spell's glyph with a one-pixel ink outline so pale art stays legible on parchment."""
    src = icon_pixels(spell_icon_name(spell_id))
    size = ICON_PX + 2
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
    for y, row in enumerate(outlined_pixels(spell_id)):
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
