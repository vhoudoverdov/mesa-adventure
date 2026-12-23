"""Headless multi-run economy simulation for mesa-adventure.

Runs independent seeded simulations using the exact production pipeline:
`WorldHistory` + `EmergenceManager.tick_game_hours`, then renders Chronicle-style
price-index charts, aggregate p10-p90 bands, and index distribution histograms.

Usage (from the repo root):
    .venv\\Scripts\\python.exe tools\\sim_economy.py
    .venv\\Scripts\\python.exe tools\\sim_economy.py --runs 20 --days 100 --out-dir tools\\economy_output

Outputs (saved to --out-dir, default `tools/economy_output/`):
  - results.json
  - aggregate_chronicle_groups.png
  - aggregate_all_10_goods.png
  - all_20_runs_chronicle_groups.png
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = Path(__file__).resolve().parent / "economy_output"

HOURS_PER_DAY = 24
SAMPLE_EVERY_HOURS = 3  # matches core.history.PRICE_SAMPLE_HOURS

GROUP_COLORS = {
    "fish": (38, 98, 170),
    "herbs": (42, 120, 52),
    "hides": (150, 104, 64),
    "food": (196, 104, 28),
    "potions": (128, 52, 150),
    "ore": (110, 112, 120),
}

GOOD_COLORS = {
    "ore": (110, 112, 120),
    "herbs": (42, 120, 52),
    "fish": (38, 98, 170),
    "hides": (150, 104, 64),
    "steel": (70, 88, 105),
    "tonics": (158, 66, 140),
    "elixirs": (112, 42, 180),
    "meals": (196, 104, 28),
    "arms": (175, 48, 48),
    "armor": (140, 108, 48),
    "charms": (44, 148, 142),
}

SEASON_TINTS = {
    "spring": (232, 245, 228),
    "summer": (250, 244, 218),
    "autumn": (248, 232, 214),
    "winter": (228, 238, 248),
}


def _run_one(args: tuple[int, int]) -> dict:
    seed, days = args
    total_hours = days * HOURS_PER_DAY
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from core.emergence import EmergenceManager
    from core.history import PRICE_GROUPS, WorldHistory
    from core.market import GOODS

    em = EmergenceManager(seed=seed)
    hist = WorldHistory()
    em.history = hist

    groups = list(PRICE_GROUPS.keys())
    goods = list(GOODS)

    group_series = {g: [] for g in groups}
    good_series = {g: [] for g in goods}
    stock_series = {g: [] for g in goods}
    days_axis: list[float] = []
    seasons_axis: list[str] = []

    for h in range(total_hours):
        hist.advance_hours(1.0)
        em.tick_game_hours(1.0)
        if h % SAMPLE_EVERY_HOURS == 0:
            days_axis.append(round((h + 1) / HOURS_PER_DAY, 3))
            seasons_axis.append(hist.calendar.season)
            for grp, members in PRICE_GROUPS.items():
                vals = [float(em.market.index(m)) for m in members]
                group_series[grp].append(round(sum(vals) / len(vals), 4))
            for g in goods:
                good_series[g].append(round(float(em.market.index(g)), 4))
                stock_series[g].append(round(float(em.market.goods[g].stock), 2))

    econ_entries = len(hist.filtered("economy"))
    return {
        "seed": seed,
        "days": days_axis,
        "seasons": seasons_axis,
        "groups": group_series,
        "goods": good_series,
        "stocks": stock_series,
        "chronicle_tail": {k: [round(x, 4) for x in v] for k, v in hist.price_series.items()},
        "economy_shocks_in_tail": econ_entries,
        "final_indices": {g: round(float(em.market.index(g)), 4) for g in goods},
    }


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if os.path.exists(candidate):
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _val_to_y(v: float, y0: int, y1: int, vmin: float = 0.6, vmax: float = 1.9) -> float:
    frac = max(0.0, min(1.0, (v - vmin) / (vmax - vmin)))
    return y1 - frac * (y1 - y0)


def _draw_season_bands(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, days: int) -> None:
    span_x = x1 - x0
    seasons = ("spring", "summer", "autumn", "winter")
    for start in range(0, days, 25):
        end = min(days, start + 25)
        sname = seasons[(start // 25) % 4]
        sx0 = int(x0 + span_x * (start / days))
        sx1 = int(x0 + span_x * (end / days))
        draw.rectangle([sx0, y0, sx1, y1], fill=SEASON_TINTS[sname])


def _draw_polyline(draw: ImageDraw.ImageDraw, xs, ys, rgb, width: int = 2) -> None:
    pts = list(zip(xs, ys))
    if len(pts) >= 2:
        draw.line(pts, fill=rgb, width=width, joint="curve")


def render_runs_grid(runs: list[dict], days: int, out_path: Path) -> None:
    n_runs = len(runs)
    cols = min(4, n_runs)
    rows = (n_runs + cols - 1) // cols
    cell_w, cell_h = 380, 175
    pad = 12
    header_h = 54
    w = cols * cell_w + (cols + 1) * pad
    h = header_h + rows * cell_h + (rows + 1) * pad
    img = Image.new("RGB", (w, h), (242, 232, 212))
    draw = ImageDraw.Draw(img)

    f_title = _load_font(20)
    f_sub = _load_font(12)
    f_lbl = _load_font(11)

    draw.text(
        (pad, 10),
        f"Chronicle Price Histograms — {n_runs} Independent Runs ({days} Days Each)",
        fill=(52, 36, 24),
        font=f_title,
    )
    lx = pad
    for grp, rgb in GROUP_COLORS.items():
        draw.rectangle([lx, 36, lx + 14, 46], fill=rgb)
        draw.text((lx + 18, 34), grp.title(), fill=(52, 36, 24), font=f_sub)
        lx += 88
    draw.text(
        (lx + 12, 34),
        "Shading: Spring / Summer / Autumn / Winter   |   Dashed: 1.0x Fair Value   |   Y-axis: 0.6x–1.9x",
        fill=(96, 74, 54),
        font=f_sub,
    )

    for idx, r in enumerate(runs):
        rc, rr = idx % cols, idx // cols
        cx = pad + rc * (cell_w + pad)
        cy = header_h + pad + rr * (cell_h + pad)
        draw.rectangle([cx, cy, cx + cell_w, cy + cell_h], fill=(250, 244, 230), outline=(170, 146, 116), width=1)
        draw.text((cx + 8, cy + 5), f"Run {idx + 1} (seed={r['seed']})", fill=(52, 36, 24), font=f_sub)

        px0, py0, px1, py1 = cx + 34, cy + 24, cx + cell_w - 8, cy + cell_h - 18
        _draw_season_bands(draw, px0, py0, px1, py1, days)
        draw.rectangle([px0, py0, px1, py1], outline=(160, 138, 110), width=1)

        by = _val_to_y(1.0, py0, py1)
        for dx in range(px0, px1, 8):
            draw.line([(dx, by), (min(dx + 4, px1), by)], fill=(120, 100, 76), width=1)
        for tick in (0.6, 1.0, 1.5, 1.9):
            ty = _val_to_y(tick, py0, py1)
            draw.text((cx + 6, ty - 6), f"{tick:.1f}", fill=(100, 82, 62), font=f_lbl)

        n = len(r["days"])
        xs = [px0 + (px1 - px0) * i / max(1, n - 1) for i in range(n)]
        for grp, rgb in GROUP_COLORS.items():
            ys = [_val_to_y(v, py0, py1) for v in r["groups"][grp]]
            _draw_polyline(draw, xs, ys, rgb, width=2)

        for i in range(5):
            dmark = round(days * i / 4)
            dx = px0 + (px1 - px0) * (dmark / days)
            draw.text((dx - 6, py1 + 2), f"D{dmark}", fill=(100, 82, 62), font=f_lbl)

    img.save(out_path)


def render_aggregate_panel(
    runs: list[dict],
    days: int,
    key: str,
    names: list[str],
    colors: dict[str, tuple[int, int, int]],
    title: str,
    out_path: Path,
) -> None:
    row_h = 148
    pad = 16
    header_h = 56
    left_w = 880
    hist_w = 290
    w = pad + left_w + 18 + hist_w + pad
    h = header_h + len(names) * (row_h + 10) + pad

    img = Image.new("RGB", (w, h), (248, 243, 232))
    draw = ImageDraw.Draw(img)
    f_title = _load_font(20)
    f_sub = _load_font(12)
    f_lbl = _load_font(11)

    n_runs = len(runs)
    total_samples = n_runs * len(runs[0]["days"])
    draw.text((pad, 10), title, fill=(48, 34, 22), font=f_title)
    draw.text(
        (pad, 34),
        f"Left: all {n_runs} runs (faint) + p10–p90 band + bold mean   |   Right: distribution histogram of all sampled indices (0.6x–1.9x)",
        fill=(96, 74, 54),
        font=f_sub,
    )

    bins = np.linspace(0.6, 1.9, 27)  # 26 bins of width 0.05
    season_abbr = ("Spr", "Sum", "Aut", "Win")

    for idx, name in enumerate(names):
        arr = np.array([r[key][name] for r in runs], dtype=float)
        mean = arr.mean(axis=0)
        p10 = np.percentile(arr, 10, axis=0)
        p90 = np.percentile(arr, 90, axis=0)
        flat = arr.ravel()
        pin_lo = float(np.mean(flat <= 0.605) * 100.0)
        pin_hi = float(np.mean(flat >= 1.895) * 100.0)
        rgb = colors[name]
        rgb_light = tuple(min(255, int(c * 0.35 + 255 * 0.65)) for c in rgb)
        rgb_faint = tuple(min(255, int(c * 0.22 + 255 * 0.78)) for c in rgb)

        ry = header_h + idx * (row_h + 10)
        px0, py0, px1, py1 = pad + 42, ry + 22, pad + left_w, ry + row_h - 16
        _draw_season_bands(draw, px0, py0, px1, py1, days)
        draw.rectangle([px0, py0, px1, py1], outline=(160, 140, 114), width=1)

        label = (
            f"{name.title():9s}  mean={flat.mean():.2f}x  std={flat.std():.2f}  "
            f"p10={np.percentile(flat, 10):.2f}  p90={np.percentile(flat, 90):.2f}  "
            f"pinned@0.6={pin_lo:.1f}%  pinned@1.9={pin_hi:.1f}%"
        )
        draw.text((px0, ry + 4), label, fill=(48, 34, 22), font=f_sub)

        for tick in (0.6, 1.0, 1.5, 1.9):
            ty = _val_to_y(tick, py0, py1)
            draw.line([(px0 - 3, ty), (px0, ty)], fill=(120, 100, 76), width=1)
            draw.text((pad + 6, ty - 6), f"{tick:.1f}x", fill=(96, 74, 54), font=f_lbl)

        by = _val_to_y(1.0, py0, py1)
        for dx in range(px0, px1, 8):
            draw.line([(dx, by), (min(dx + 4, px1), by)], fill=(110, 92, 70), width=1)

        n = arr.shape[1]
        xs = [px0 + (px1 - px0) * i / max(1, n - 1) for i in range(n)]

        poly = [(xs[i], _val_to_y(p90[i], py0, py1)) for i in range(n)] + [
            (xs[i], _val_to_y(p10[i], py0, py1)) for i in range(n - 1, -1, -1)
        ]
        draw.polygon(poly, fill=rgb_light)

        for r_i in range(arr.shape[0]):
            ys = [_val_to_y(v, py0, py1) for v in arr[r_i]]
            _draw_polyline(draw, xs, ys, rgb_faint, width=1)

        ys_mean = [_val_to_y(v, py0, py1) for v in mean]
        _draw_polyline(draw, xs, ys_mean, rgb, width=3)

        for dmark in range(0, days, 25):
            dx = px0 + (px1 - px0) * (dmark / days)
            lbl = f"D{dmark} {season_abbr[(dmark // 25) % 4]}"
            draw.text((dx - 14, py1 + 2), lbl, fill=(96, 74, 54), font=f_lbl)
        draw.text((px1 - 14, py1 + 2), f"D{days}", fill=(96, 74, 54), font=f_lbl)

        hx0, hy0, hx1, hy1 = pad + left_w + 18, py0, w - pad, py1
        draw.rectangle([hx0, hy0, hx1, hy1], fill=(252, 249, 242), outline=(160, 140, 114), width=1)
        draw.text((hx0 + 4, ry + 4), f"Index Distribution ({total_samples:,} samples)", fill=(96, 74, 54), font=f_lbl)
        counts, _ = np.histogram(flat, bins=bins)
        cmax = max(1, int(counts.max()))
        bw = (hx1 - hx0) / len(counts)
        for b_i, c in enumerate(counts):
            bh = (c / cmax) * (hy1 - hy0 - 6)
            bx0 = hx0 + b_i * bw + 1
            bx1 = hx0 + (b_i + 1) * bw - 1
            if c > 0:
                draw.rectangle([bx0, hy1 - bh, bx1, hy1], fill=rgb)

        fx = hx0 + (1.0 - 0.6) / 1.3 * (hx1 - hx0)
        for dy in range(hy0, hy1, 6):
            draw.line([(fx, dy), (fx, min(dy + 3, hy1))], fill=(90, 72, 52), width=1)

        for tick in (0.6, 1.0, 1.4, 1.9):
            tx = hx0 + (tick - 0.6) / 1.3 * (hx1 - hx0)
            draw.text((tx - 9, hy1 + 2), f"{tick:.1f}", fill=(96, 74, 54), font=f_lbl)

    img.save(out_path)


def compute_stats(runs: list[dict], days: int) -> dict:
    groups = list(runs[0]["groups"].keys())
    goods = list(runs[0]["goods"].keys())
    seasons = runs[0]["seasons"]

    def _summarize(key: str, names: list[str]) -> dict:
        out = {}
        for name in names:
            arr = np.array([r[key][name] for r in runs], dtype=float)
            flat = arr.ravel()
            by_season = {}
            for sname in ("spring", "summer", "autumn", "winter"):
                mask = np.array([s == sname for s in seasons])
                by_season[sname] = round(float(arr[:, mask].mean()), 3) if mask.any() else None
            out[name] = {
                "mean": round(float(flat.mean()), 3),
                "std": round(float(flat.std()), 3),
                "min": round(float(flat.min()), 3),
                "p10": round(float(np.percentile(flat, 10)), 3),
                "median": round(float(np.median(flat)), 3),
                "p90": round(float(np.percentile(flat, 90)), 3),
                "max": round(float(flat.max()), 3),
                "pct_pinned_min": round(float(np.mean(flat <= 0.605) * 100.0), 1),
                "pct_pinned_max": round(float(np.mean(flat >= 1.895) * 100.0), 1),
                "final_mean": round(float(arr[:, -1].mean()), 3),
                "final_std": round(float(arr[:, -1].std()), 3),
                "by_season": by_season,
            }
        return out

    return {
        "n_runs": len(runs),
        "days_per_run": days,
        "sample_every_hours": SAMPLE_EVERY_HOURS,
        "samples_per_run": len(runs[0]["days"]),
        "groups": _summarize("groups", groups),
        "goods": _summarize("goods", goods),
    }


def _fmt_season(val: float | None) -> str:
    return f"{val:5.2f}" if val is not None else "   --"


def main() -> None:
    parser = argparse.ArgumentParser(description="Headless multi-run economy simulation for mesa-adventure.")
    parser.add_argument("--runs", type=int, default=20, help="Number of independent seeded runs (default: 20).")
    parser.add_argument("--days", type=int, default=100, help="In-game days per run (default: 100).")
    parser.add_argument("--workers", type=int, default=0, help="Worker processes (default: auto, up to 8).")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory.")
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    tasks = [(seed, args.days) for seed in range(1, args.runs + 1)]
    workers = args.workers or min(os.cpu_count() or 4, 8, args.runs)
    total_hours = args.days * HOURS_PER_DAY
    print(f"Running {args.runs} runs x {args.days} days ({total_hours}h each) across {workers} workers...")
    with ProcessPoolExecutor(max_workers=workers) as ex:
        runs = list(ex.map(_run_one, tasks))
    elapsed = time.perf_counter() - t0
    print(f"Completed {args.runs} runs in {elapsed:.2f}s ({elapsed / args.runs:.2f}s/run avg).")

    stats = compute_stats(runs, args.days)
    with open(out_dir / "results.json", "w", encoding="utf-8") as f:
        json.dump({"stats": stats, "runs": runs}, f)

    render_runs_grid(runs, args.days, out_dir / f"all_{args.runs}_runs_chronicle_groups.png")
    render_aggregate_panel(
        runs,
        args.days,
        "groups",
        list(GROUP_COLORS.keys()),
        GROUP_COLORS,
        f"Chronicle Price Groups — {args.runs} Runs x {args.days} Days",
        out_dir / "aggregate_chronicle_groups.png",
    )
    render_aggregate_panel(
        runs,
        args.days,
        "goods",
        list(GOOD_COLORS.keys()),
        GOOD_COLORS,
        f"All {len(GOOD_COLORS)} Market Goods — {args.runs} Runs x {args.days} Days",
        out_dir / "aggregate_all_10_goods.png",
    )

    print("\n=== CHRONICLE GROUPS SUMMARY ===")
    print(f"{'Group':10s} {'Mean':>6s} {'Std':>6s} {'P10':>6s} {'Med':>6s} {'P90':>6s} {'@0.6':>6s} {'@1.9':>6s} | {'Spr':>5s} {'Sum':>5s} {'Aut':>5s} {'Win':>5s}")
    for g, s in stats["groups"].items():
        bs = s["by_season"]
        print(
            f"{g:10s} {s['mean']:6.3f} {s['std']:6.3f} {s['p10']:6.3f} {s['median']:6.3f} {s['p90']:6.3f} "
            f"{s['pct_pinned_min']:5.1f}% {s['pct_pinned_max']:5.1f}% | "
            f"{_fmt_season(bs['spring'])} {_fmt_season(bs['summer'])} {_fmt_season(bs['autumn'])} {_fmt_season(bs['winter'])}"
        )

    print(f"\n=== ALL {len(stats['goods'])} GOODS SUMMARY ===")
    print(f"{'Good':10s} {'Mean':>6s} {'Std':>6s} {'P10':>6s} {'Med':>6s} {'P90':>6s} {'@0.6':>6s} {'@1.9':>6s} | {'Spr':>5s} {'Sum':>5s} {'Aut':>5s} {'Win':>5s}")
    for g, s in stats["goods"].items():
        bs = s["by_season"]
        print(
            f"{g:10s} {s['mean']:6.3f} {s['std']:6.3f} {s['p10']:6.3f} {s['median']:6.3f} {s['p90']:6.3f} "
            f"{s['pct_pinned_min']:5.1f}% {s['pct_pinned_max']:5.1f}% | "
            f"{_fmt_season(bs['spring'])} {_fmt_season(bs['summer'])} {_fmt_season(bs['autumn'])} {_fmt_season(bs['winter'])}"
        )
    print(f"\nSaved outputs to {out_dir}")


if __name__ == "__main__":
    main()
