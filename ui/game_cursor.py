"""Custom pixel-art OS hardware cursors (armored steel gauntlet & spell-target reticle).

Generates deterministic 32x32 Windows `.cur` files (32-bit BGRA DIB + 1-bit AND mask) in a
per-user temp cache and applies them to the Panda3D window via `WindowProperties.setCursorFilename`.
Using native OS hardware cursors keeps frame cost at zero (0 draw calls, 0 CPU per frame) and
automatically restores the system cursor whenever the pointer leaves the game window or the
window loses focus.
"""
from __future__ import annotations

import struct
import tempfile
from pathlib import Path

CURSOR_SIZE: int = 32
GAUNTLET_HOTSPOT: tuple[int, int] = (3, 2)
TARGET_HOTSPOT: tuple[int, int] = (16, 16)

# Palette matching a classic retro RPG armored steel gauntlet (dark iron outline,
# cool slate-steel midtones, and crisp silver-white specular highlights).
_GAUNTLET_PALETTE: dict[str, tuple[int, int, int, int]] = {
    ".": (0, 0, 0, 0),
    "k": (18, 22, 28, 255),      # iron-black outline / cuff shadow
    "d": (44, 53, 66, 255),      # deep steel shadow
    "s": (74, 88, 105, 255),     # slate steel
    "m": (112, 128, 148, 255),   # mid steel
    "l": (162, 178, 196, 255),   # light brushed steel
    "h": (212, 224, 236, 255),   # bright highlight
    "w": (244, 249, 255, 255),   # specular white-silver gleam
}

# 32x32 pixel-art armored steel gauntlet pointing up-left (tip at x=3, y=2).
_GAUNTLET_ART: tuple[str, ...] = (
    "................................",
    "..kkk...........................",
    ".kdlhk..........................",
    ".kslwhk.........................",
    "..kslwhk..kkk...................",
    "..kdslwhkkdsmkk.................",
    "...kdslwhksmhlskk...............",
    "...kdsmlwhklhlmskk..............",
    "....kdsmllwhksmhlskk............",
    "...kkdksmlwwhksmlmskk...........",
    "..kdmhkkdsmwwhkdsmmlkk..........",
    "..kslwhkdsmhwwlkkdsmlsk.........",
    "..kslmhkksmlhwwlskkdsmk.........",
    "..kdsmlskkmmlhwwhlskkdk.........",
    "...kdsmlsksmmlhhwhlskdk.........",
    "...kddsmllsmmmllhwwhlsk.........",
    "....kddsmlssmmlhwwhlmsk.........",
    ".....kddsmlssmlhhwhlmssk........",
    "......kddsmllsmllhwhlmssk.......",
    ".......kddsmlssmlhwwhlmsdk......",
    ".......kddsmllsmllhwwhlmdk......",
    "........kddsmlssmlhhwhlmsdk.....",
    "........kddsmllsmmlhwhlmssk.....",
    ".........kddsmllsmllhhllmsdk....",
    ".........kdddsmlssmmllllmsdk....",
    "..........kdddsmllsmmllmsddk....",
    "..........kkdddsmllssmmsddk.....",
    "...........kkddddsllllsddk......",
    "............kkkddddssdddk.......",
    "..............kkkddkkddk........",
    "................kkkkkkk.........",
    "................................",
)

# Palette for the matching spell-targeting reticle cursor (steel + arcane cyan/gold).
_TARGET_PALETTE: dict[str, tuple[int, int, int, int]] = {
    ".": (0, 0, 0, 0),
    "k": (16, 20, 28, 255),      # crisp dark outline
    "s": (82, 96, 114, 255),     # steel prong shadow
    "l": (184, 198, 214, 255),   # bright steel prong
    "c": (76, 214, 244, 255),    # arcane cyan ring
    "w": (228, 252, 255, 255),   # bright arcane core
    "g": (250, 214, 102, 255),   # gold compass accents
}

# 32x32 pixel-art spell-targeting reticle (center hotspot at x=16, y=16).
_TARGET_ART: tuple[str, ...] = (
    "...............kkk..............",
    "...............klk..............",
    "...............klk..............",
    "...............ksk..............",
    "..............kkskk.............",
    "...........kkkkkgkkkk...........",
    ".........kkkccckckcckkk.........",
    "........kkcwcck.k.kccwkk........",
    ".......kkcwkk..k.k..kkwkk.......",
    "......kkcwkk.........kkwkk......",
    "......kcwkk...........kkck......",
    ".....kkwkk.............kkwk.....",
    ".....kckk...............kkck....",
    ".....kck.................kck....",
    "....kkck.......kkk.......kckk...",
    "kkkkksgk......kkwkk......kgskkkk",
    "klllssgk......kwwwk......kgssllk",
    "kkkkksgk......kkwkk......kgskkkk",
    "....kkck.......kkk.......kckk...",
    ".....kck.................kck....",
    ".....kckk...............kkck....",
    ".....kkwkk.............kkwk.....",
    "......kcwkk...........kkck......",
    "......kkcwkk.........kkwkk......",
    ".......kkcwkk..k.k..kkwkk.......",
    "........kkcwcck.k.kccwkk........",
    ".........kkkccckckcckkk.........",
    "...........kkkkkgkkkk...........",
    "..............kkskk.............",
    "...............ksk..............",
    "...............klk..............",
    "...............kkk..............",
)


def _rasterize(art: tuple[str, ...], palette: dict[str, tuple[int, int, int, int]]) -> list[list[tuple[int, int, int, int]]]:
    if len(art) != CURSOR_SIZE:
        raise ValueError(f"Expected {CURSOR_SIZE} rows, got {len(art)}")
    rows: list[list[tuple[int, int, int, int]]] = []
    for r_idx, row in enumerate(art):
        if len(row) != CURSOR_SIZE:
            raise ValueError(f"Row {r_idx} expected length {CURSOR_SIZE}, got {len(row)}")
        rows.append([palette[ch] for ch in row])
    return rows


def build_gauntlet_pixels() -> list[list[tuple[int, int, int, int]]]:
    """Return the 32x32 RGBA pixel matrix for the default armored gauntlet cursor."""
    return _rasterize(_GAUNTLET_ART, _GAUNTLET_PALETTE)


def build_target_pixels() -> list[list[tuple[int, int, int, int]]]:
    """Return the 32x32 RGBA pixel matrix for the spell-targeting reticle cursor."""
    return _rasterize(_TARGET_ART, _TARGET_PALETTE)


def encode_cur_bytes(
    pixels: list[list[tuple[int, int, int, int]]],
    hotspot_x: int,
    hotspot_y: int,
) -> bytes:
    """Encode an RGBA pixel grid into a standard Windows `.cur` file (32-bit BGRA DIB + AND mask)."""
    h = len(pixels)
    w = len(pixels[0]) if h else 0
    if w != CURSOR_SIZE or h != CURSOR_SIZE:
        raise ValueError(f"Cursor must be {CURSOR_SIZE}x{CURSOR_SIZE}, got {w}x{h}")

    # BITMAPINFOHEADER (40 bytes); height is 2*h because DIB holds XOR + AND masks.
    dib_header = struct.pack(
        "<IiiHHIIiiII",
        40,              # biSize
        w,               # biWidth
        h * 2,           # biHeight (XOR + AND)
        1,               # biPlanes
        32,              # biBitCount (BGRA)
        0,               # biCompression (BI_RGB)
        w * h * 4,       # biSizeImage
        0,               # biXPelsPerMeter
        0,               # biYPelsPerMeter
        0,               # biClrUsed
        0,               # biClrImportant
    )

    # DIB rows are stored bottom-up (y = h-1 down to 0).
    xor_buf = bytearray()
    and_row_stride = ((w + 31) // 32) * 4
    and_buf = bytearray()
    for y in range(h - 1, -1, -1):
        row = pixels[y]
        and_row = bytearray(and_row_stride)
        for x, (r, g, b, a) in enumerate(row):
            xor_buf.extend((b, g, r, a))
            if a == 0:
                and_row[x // 8] |= 1 << (7 - (x % 8))
        and_buf.extend(and_row)

    image_data = dib_header + bytes(xor_buf) + bytes(and_buf)

    # ICONDIR (6 bytes): reserved=0, type=2 (.CUR), count=1
    icon_dir = struct.pack("<HHH", 0, 2, 1)
    # ICONDIRENTRY (16 bytes): w, h, colorCount, reserved, hotspotX, hotspotY, bytesInRes, imageOffset
    entry = struct.pack(
        "<BBBBHHII",
        w if w < 256 else 0,
        h if h < 256 else 0,
        0,
        0,
        int(hotspot_x),
        int(hotspot_y),
        len(image_data),
        6 + 16,
    )
    return icon_dir + entry + image_data


def ensure_cursor_files(cache_dir: Path | None = None) -> tuple[Path, Path]:
    """Ensure the gauntlet and spell-target `.cur` files exist on disk and return their paths."""
    root = Path(cache_dir) if cache_dir is not None else Path(tempfile.gettempdir()) / "mesa_adventure_cursors"
    root.mkdir(parents=True, exist_ok=True)
    gauntlet_path = root / "mesa_gauntlet_v1.cur"
    target_path = root / "mesa_spell_target_v1.cur"

    gauntlet_bytes = encode_cur_bytes(build_gauntlet_pixels(), *GAUNTLET_HOTSPOT)
    if not gauntlet_path.exists() or gauntlet_path.read_bytes() != gauntlet_bytes:
        gauntlet_path.write_bytes(gauntlet_bytes)

    target_bytes = encode_cur_bytes(build_target_pixels(), *TARGET_HOTSPOT)
    if not target_path.exists() or target_path.read_bytes() != target_bytes:
        target_path.write_bytes(target_bytes)

    return gauntlet_path, target_path


class GameCursorController:
    """Manages the game's native OS cursor (default steel gauntlet vs. spell-targeting reticle)."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        self._mode: str = "default"
        self._applied_mode: str | None = None
        self._gauntlet_path: Path | None = None
        self._target_path: Path | None = None
        self._gauntlet_ok: bool = False
        self._target_ok: bool = False
        try:
            self._gauntlet_path, self._target_path = ensure_cursor_files(cache_dir)
            self._gauntlet_ok = self._gauntlet_path is not None and self._gauntlet_path.exists()
            self._target_ok = self._target_path is not None and self._target_path.exists()
        except Exception:
            self._gauntlet_path = None
            self._target_path = None

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def gauntlet_path(self) -> Path | None:
        return self._gauntlet_path

    @property
    def target_path(self) -> Path | None:
        return self._target_path

    def set_mode(self, mode: str, *, force: bool = False) -> bool:
        """Switch cursor mode to `'default'` (gauntlet) or `'target'` (spell reticle)."""
        norm = "target" if str(mode).strip().lower() == "target" else "default"
        self._mode = norm
        if not force and self._applied_mode == norm:
            return False
        path = self._target_path if norm == "target" else self._gauntlet_path
        path_ok = self._target_ok if norm == "target" else self._gauntlet_ok
        if path is None or not path_ok:
            self._applied_mode = norm
            return False
        applied = self._apply_window_cursor(path)
        self._applied_mode = norm
        return applied

    @staticmethod
    def _apply_window_cursor(path: Path) -> bool:
        """Apply a `.cur` file to the active Panda3D window if present (no-op in headless/offscreen mode)."""
        try:
            from panda3d.core import Filename, WindowProperties
            from ursina import application

            base = getattr(application, "base", None)
            win = getattr(base, "win", None) if base is not None else None
            if win is None or not hasattr(win, "requestProperties"):
                return False
            # Skip offscreen buffers used by headless OpenGL smoke tests
            if hasattr(win, "isOfType"):
                from panda3d.core import GraphicsWindow

                if not win.isOfType(GraphicsWindow.getClassType()):
                    return False
            wp = WindowProperties()
            wp.setCursorFilename(Filename.from_os_specific(str(path)))
            win.requestProperties(wp)
            return True
        except Exception:
            return False
