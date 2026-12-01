"""24-bit TrueColor ANSI terminal presenter (2x2 Unicode Quadrant Sub-Cells & Half-Blocks)
and crisp pure-Python PNG snapshot exporter.
"""
from __future__ import annotations

import os
import shutil
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

HALF_UPPER = "\u2580"  # ▀ : fg = top pixel, bg = bottom pixel

# 16 Unicode 2x2 quadrant glyphs indexed by 4-bit mask:
# bit 0 (1): TL, bit 1 (2): TR, bit 2 (4): BL, bit 3 (8): BR
QUADRANT_CHARS = np.array(
    [
        " ",       # 0000
        "\u2598",  # 0001 ▘
        "\u259d",  # 0010 ▝
        "\u2580",  # 0011 ▀
        "\u2596",  # 0100 ▖
        "\u258c",  # 0101 ▌
        "\u259e",  # 0110 ▞
        "\u259b",  # 0111 ▛
        "\u2597",  # 1000 ▗
        "\u259a",  # 1001 ▚
        "\u2590",  # 1010 ▐
        "\u259c",  # 1011 ▜
        "\u2584",  # 1100 ▄
        "\u2599",  # 1101 ▙
        "\u259f",  # 1110 ▟
        "\u2588",  # 1111 █
    ],
    dtype=object,
)

_CHAR_TO_MASK = {str(ch): idx for idx, ch in enumerate(QUADRANT_CHARS)}


def enable_vt_mode() -> None:
    """Enable 24-bit ANSI TrueColor & UTF-8 stdout on Windows Terminal and POSIX shells."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if k.GetConsoleMode(h, ctypes.byref(mode)):
                k.SetConsoleMode(h, mode.value | 0x0004)
        except Exception:
            pass


def solve_quadrant_cells(rgb_2x: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized 2x2 quadrant partition solver for (2*Rows, 2*Cols, 3) pixel buffer.

    Splits each 2x2 sub-pixel block into the optimal 2-color partition (fg, bg, glyph)
    along the luminance axis, doubling horizontal and vertical detail inside a terminal.
    Low-contrast cells smoothly fall back to standard half-blocks for clean sky gradients.
    """
    h2 = (rgb_2x.shape[0] // 2) * 2
    w2 = (rgb_2x.shape[1] // 2) * 2
    rows = h2 // 2
    cols = w2 // 2

    blocks = (
        rgb_2x[:h2, :w2]
        .reshape(rows, 2, cols, 2, 3)
        .transpose(0, 2, 1, 3, 4)
        .reshape(rows, cols, 4, 3)
        .astype(np.float32)
    )

    luma = blocks[..., 0] * 0.299 + blocks[..., 1] * 0.587 + blocks[..., 2] * 0.114
    l_min = luma.min(axis=2, keepdims=True)
    l_max = luma.max(axis=2, keepdims=True)
    mid = (l_min + l_max) * 0.5

    contrast = (l_max - l_min).squeeze(axis=2)
    use_quad = contrast > 14.0

    mask_bool = luma > mid
    fg_count = mask_bool.sum(axis=2, keepdims=True)
    all_zero = fg_count == 0
    if np.any(all_zero):
        mask_bool = np.where(all_zero, np.array([True, True, False, False])[None, None, :], mask_bool)
        fg_count = mask_bool.sum(axis=2, keepdims=True)

    bg_mask = ~mask_bool
    fg_rgb = (blocks * mask_bool[..., None]).sum(axis=2) / np.maximum(1, fg_count)
    bg_rgb = (blocks * bg_mask[..., None]).sum(axis=2) / np.maximum(1, 4 - fg_count)

    bit_weights = np.array([1, 2, 4, 8], dtype=np.int32)
    bitmask = (mask_bool.astype(np.int32) * bit_weights[None, None, :]).sum(axis=2)

    top_avg = (blocks[:, :, 0, :] + blocks[:, :, 1, :]) * 0.5
    bot_avg = (blocks[:, :, 2, :] + blocks[:, :, 3, :]) * 0.5

    final_fg = np.where(use_quad[..., None], fg_rgb, top_avg).clip(0, 255).astype(np.uint8)
    final_bg = np.where(use_quad[..., None], bg_rgb, bot_avg).clip(0, 255).astype(np.uint8)
    final_mask = np.where(use_quad, bitmask, 3)

    chars = QUADRANT_CHARS[final_mask]
    return chars, final_fg, final_bg


def compose_terminal_frame(
    rgb: np.ndarray,
    quadrant_mode: bool = True,
    row_offset: int = 2,
) -> str:
    """Convert an RGB frame buffer into a run-length-compressed 24-bit TrueColor ANSI string."""
    if quadrant_mode:
        chars, fg, bg = solve_quadrant_cells(rgb)
        rows, cols = chars.shape
    else:
        h2 = (rgb.shape[0] // 2) * 2
        rows = h2 // 2
        cols = rgb.shape[1]
        fg = rgb[0:h2:2]
        bg = rgb[1:h2:2]
        chars = None

    out_lines: list[str] = []
    # Quantize to step-2 RGB for ANSI emission to boost run-length compression without visible banding
    fg_q = fg & 0xFE
    bg_q = bg & 0xFE

    for r in range(rows):
        parts: list[str] = [f"\x1b[{row_offset + r};1H"]
        prev_fg = (-1, -1, -1)
        prev_bg = (-1, -1, -1)
        row_fg = fg_q[r]
        row_bg = bg_q[r]
        row_ch = chars[r] if chars is not None else None

        for c in range(cols):
            fr, fg_c, fb = int(row_fg[c, 0]), int(row_fg[c, 1]), int(row_fg[c, 2])
            br, bg_c, bb = int(row_bg[c, 0]), int(row_bg[c, 1]), int(row_bg[c, 2])
            cur_fg = (fr, fg_c, fb)
            cur_bg = (br, bg_c, bb)
            if cur_fg != prev_fg:
                parts.append(f"\x1b[38;2;{fr};{fg_c};{fb}m")
                prev_fg = cur_fg
            if cur_bg != prev_bg:
                parts.append(f"\x1b[48;2;{br};{bg_c};{bb}m")
                prev_bg = cur_bg
            parts.append(str(row_ch[c]) if row_ch is not None else HALF_UPPER)
        out_lines.append("".join(parts))

    out_lines.append("\x1b[0m")
    return "".join(out_lines)


def render_quadrant_preview_rgb(rgb: np.ndarray, quadrant_mode: bool = True, scale_x: int = 4, scale_y: int = 7) -> np.ndarray:
    """Reconstruct pixel-exact terminal output as an upscaled RGB image for PNG snapshots."""
    if quadrant_mode:
        chars, fg, bg = solve_quadrant_cells(rgb)
        rows, cols = chars.shape
        masks = np.vectorize(_CHAR_TO_MASK.get)(chars)
        out = np.zeros((rows * 2, cols * 2, 3), dtype=np.uint8)
        out[0::2, 0::2] = np.where(((masks & 1) != 0)[..., None], fg, bg)
        out[0::2, 1::2] = np.where(((masks & 2) != 0)[..., None], fg, bg)
        out[1::2, 0::2] = np.where(((masks & 4) != 0)[..., None], fg, bg)
        out[1::2, 1::2] = np.where(((masks & 8) != 0)[..., None], fg, bg)
        return np.repeat(np.repeat(out, scale_y, axis=0), scale_x, axis=1)
    return np.repeat(np.repeat(rgb, scale_y, axis=0), scale_x * 2, axis=1)


def save_png(path: str | Path, rgb: np.ndarray, quadrant_mode: bool = True) -> Path:
    """Export the terminal-quantized frame as a crisp zero-dependency PNG file."""
    target = Path(path)
    img = render_quadrant_preview_rgb(rgb, quadrant_mode=quadrant_mode, scale_x=4, scale_y=7)
    h, w, _ = img.shape
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    target.write_bytes(png)
    return target


def terminal_size() -> tuple[int, int]:
    s = shutil.get_terminal_size((120, 38))
    return max(50, s.columns), max(18, s.lines)


class TerminalScreen:
    """Alternate-screen context manager that cleanly restores cursor & colors on exit."""

    def __enter__(self) -> TerminalScreen:
        enable_vt_mode()
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[2J\x1b[H")
        sys.stdout.flush()
        return self

    def __exit__(self, *exc) -> None:
        sys.stdout.write("\x1b[0m\x1b[2J\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()

    @staticmethod
    def write(text: str) -> None:
        sys.stdout.write(text)
        sys.stdout.flush()
