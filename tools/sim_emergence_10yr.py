"""Headless 10-year (1,000-day / 24,000-hour) adversarial emergence & save-bloat stress test.

Pushes EmergenceManager, MarketSim, ItemMarket, AuctionHouse, EcologySim, GuildSim,
LivingDungeonsSim, VirtualExplorerSim, and BloodMoonSim over a 10-year horizon under
6 regimes (Baseline + 5 adversarial player stress tests) and outputs JSON + Chronicle chart.

Usage (from mesa-adventure repo root):
    .venv\\Scripts\\python.exe tools\\sim_emergence_10yr.py --out-dir C:\\Users\\sysop\\Downloads\\mesa_overnight_audit_assets
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import random
import statistics
import sys
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PARCHMENT_BG = (246, 239, 224)
CARD_BG = (252, 248, 238)
BORDER_COL = (172, 150, 120)
GRID_COL = (218, 206, 184)
INK_DARK = (48, 34, 22)
INK_MID = (96, 76, 56)

SCENARIO_COLORS: dict[str, tuple[int, int, int]] = {
    "baseline": (56, 98, 168),
    "ore_hoarder": (196, 104, 34),
    "biome_extinction": (48, 138, 74),
    "caravan_boycott_flood": (132, 66, 158),
    "uncollected_auction_spam": (184, 48, 44),
    "blood_moon_dusk_reload": (116, 96, 76),
}

SCENARIO_LABELS: dict[str, str] = {
    "baseline": "Baseline Organic World",
    "ore_hoarder": "Adversarial Ore/Steel Hoarder",
    "biome_extinction": "Over-Hunting & Year-9 Pause",
    "caravan_boycott_flood": "Potion Dump & Caravan Boycott",
    "uncollected_auction_spam": "Uncollected Auction Spam",
    "blood_moon_dusk_reload": "Daily 17.5h Save/Reload Loop",
}

GUILD_COLORS: dict[str, tuple[int, int, int]] = {
    "greenhand": (58, 124, 52),
    "tidecallers": (40, 102, 154),
    "lanternreed": (52, 146, 122),
    "ironvein": (98, 106, 126),
    "wayfarers": (184, 122, 40),
    "deepdelvers": (150, 72, 54),
}


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\consolab.ttf",
    ):
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return _load_font(size)


def _run_scenario(args: tuple[str, int, int]) -> dict[str, Any]:
    """Run one 1,000-day (24,000-hour) simulation for (scenario, seed, days)."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    scenario, seed, days = args
    from assets.items import make_inventory_item
    from assets.professions.core import PlayerProfile
    from core.ecology import set_active_ecology
    from core.economy import set_price_index_provider
    from core.emergence import EmergenceManager
    from core.history import WorldHistory
    from core.living_dungeons import set_active_living_dungeons
    from core.market import GOODS

    rng = random.Random(seed)
    profile = PlayerProfile()
    profile.emergence = EmergenceManager(seed=seed)
    em = profile.emergence
    hist = WorldHistory(start_hour=17.5)
    em.history = hist
    set_price_index_provider(em.item_market.price_multiplier_for_item)
    set_active_ecology(em.ecology)
    set_active_living_dungeons(em.living_dungeons)

    # Pre-build representative trade items
    ore_item = make_inventory_item("min_raw_copper", 10, rng=rng)
    sword_item = make_inventory_item("longsword", 1, rng=rng)
    potion_item = make_inventory_item("pot_minor_healing_d", 10, rng=rng)
    meal_item = make_inventory_item("dish_campfire_trout", 5, rng=rng) if False else None
    from assets.professions.cooking import DISH_CATALOG
    meal_item = make_inventory_item(DISH_CATALOG[0].id, 5, rng=rng)

    sample_stride_days = 10  # 100 sample points across 1,000 days
    sampled_days: list[int] = []
    ore_index_series: list[float] = []
    good_index_series: dict[str, list[float]] = {g: [] for g in GOODS}
    mean_index_series: list[float] = []
    mesa_ecology_series: list[float] = []
    min_ecology_series: list[float] = []
    save_kb_series: list[float] = []
    guild_share_series: dict[str, list[float]] = {}

    index_sum = {g: 0.0 for g in GOODS}
    ceiling_hours = {g: 0 for g in GOODS}
    floor_hours = {g: 0 for g in GOODS}
    min_pool_ever = 1.0
    max_record_price = 0

    for day in range(1, days + 1):
        # Daily adversarial actions
        if scenario == "ore_hoarder":
            # Buy out massive ore & arms daily
            em.market.note_player_trade(ore_item, 35, sold_by_player=False)
            em.market.note_player_trade(sword_item, 8, sold_by_player=False)
            for dep in ("copper", "silver", "gold"):
                em.ecology.note_harvest("mineral", dep, amount=6.0, rarity="rare")
        elif scenario == "biome_extinction":
            # Years 1-8 (days 1..800): relentless over-hunting & harvesting in mesa & fen;
            # Years 9-10 (days 801..1000): complete moratorium to measure natural recovery!
            if day <= int(days * 0.8):
                for _ in range(14):
                    em.ecology.note_harvest("herb", "mesa", amount=3.5, rarity="rare")
                    em.ecology.note_harvest("fish", "fen", amount=3.5, rarity="rare")
                    em.ecology.note_harvest("mineral", "copper", amount=3.5, rarity="rare")
                    em.ecology.note_monster_kill("goblin", f"g_{day}", 0.0, 0.0)
                    em.ecology.note_monster_kill("skeleton", f"s_{day}", 2.0, 2.0)
        elif scenario == "caravan_boycott_flood":
            # Dump huge batches of potions & cooked meals onto vendors daily
            em.market.note_player_trade(potion_item, 45, sold_by_player=True)
            em.market.note_player_trade(meal_item, 35, sold_by_player=True)
        elif scenario == "uncollected_auction_spam":
            # List expiring high-price items & supply lots daily without EVER calling auction.collect()!
            ah = em.item_market.auction
            for _ in range(4):
                junk = make_inventory_item("falchion", 1, rng=rng)
                ah.list_item(junk, start_bid=999_999, buyout=1_500_000, hours=12)
            sup = make_inventory_item("min_raw_copper", 20, rng=rng)
            ah.consign_supply(sup, qty=10, unit_price=99_999, hours=12)
            # Also bid small amounts on active NPC listings so outbid refunds pile into claims
            for lst in list(ah.listings)[:3]:
                if not lst.is_player_listing:
                    bid_amt = max(lst.start_bid, lst.current_bid + 10)
                    ah.place_bid(lst.uid, bid_amt, wallet=10_000_000)

        for hr in range(24):
            # In blood_moon_dusk_reload, round-trip PlayerProfile at 17.5h every single day before dusk!
            cur_tod = hist.calendar.hour % 24.0
            if scenario == "blood_moon_dusk_reload" and abs(cur_tod - 17.5) < 0.01:
                saved = profile.to_dict()
                profile = PlayerProfile.from_dict(saved)
                em = profile.emergence
                em.history = hist

            hist.advance_hours(1.0)
            em.tick_game_hours(1.0, inn_stash=profile.inn_stash)
            base_tod = (hist.calendar.hour - 1.0) % 24.0
            for q in range(4):
                reqs = em.blood_moon.update((base_tod + q * 0.25) % 24.0, 0.25)
                if reqs:
                    em.blood_moon.note_spawned(len(reqs))
            em.blood_moon.pop_chronicle()
            em.blood_moon.pop_chat()

            for g in GOODS:
                idx_v = em.market.index(g)
                index_sum[g] += idx_v
                if idx_v >= 1.895:
                    ceiling_hours[g] += 1
                elif idx_v <= 0.605:
                    floor_hours[g] += 1

        # Sample every 10 days (or final day)
        if day == 1 or day % sample_stride_days == 0 or day == days:
            sampled_days.append(day)
            ore_index_series.append(round(em.market.index("ore"), 4))
            for g in GOODS:
                good_index_series[g].append(round(em.market.index(g), 4))
            mean_index_series.append(round(statistics.mean(em.market.index(g) for g in GOODS), 4))

            mesa_herb = em.ecology.abundance("herb", "mesa")
            fen_fish = em.ecology.abundance("fish", "fen")
            cop_min = em.ecology.abundance("mineral", "copper")
            kind_mins = [em.ecology.kind_abundance(k) for k in ("monster", "fish", "herb", "mineral")]
            cur_min_pool = min([mesa_herb, fen_fish, cop_min] + kind_mins)
            if cur_min_pool < min_pool_ever:
                min_pool_ever = cur_min_pool
            mesa_ecology_series.append(round(mesa_herb, 4))
            min_ecology_series.append(round(cur_min_pool, 4))

            ranked = em.guilds.ranked_guilds()
            tot_pts = max(
                1.0,
                sum(
                    max(0.0, float(getattr(st, "renown", 0)) + float(getattr(st, "period_points", 0.0)) * 0.02) + 0.5
                    for _sp, st in ranked
                ),
            )
            for gspec, gst in ranked:
                gid = gspec.guild_id if hasattr(gspec, "guild_id") else getattr(gspec, "id", str(gspec))
                pts = max(0.0, float(getattr(gst, "renown", 0)) + float(getattr(gst, "period_points", 0.0)) * 0.02) + 0.5
                guild_share_series.setdefault(gid, []).append(round(100.0 * pts / tot_pts, 2))

            raw_json = json.dumps(profile.to_dict())
            save_kb_series.append(round(len(raw_json.encode("utf-8")) / 1024.0, 2))
            max_record_price = max(max_record_price, int(em.item_market.auction.record_price))

    hours = max(1, days * 24)
    goods = {
        g: {
            "mean_index": round(index_sum[g] / hours, 4),
            "ceiling_pct": round(100.0 * ceiling_hours[g] / hours, 2),
            "floor_pct": round(100.0 * floor_hours[g] / hours, 2),
        }
        for g in GOODS
    }

    return {
        "scenario": scenario,
        "seed": seed,
        "days": days,
        "sampled_days": sampled_days,
        "ore_index_series": ore_index_series,
        "good_index_series": good_index_series,
        "goods": goods,
        "mean_index_series": mean_index_series,
        "mesa_ecology_series": mesa_ecology_series,
        "min_ecology_series": min_ecology_series,
        "guild_share_series": guild_share_series,
        "save_kb_series": save_kb_series,
        "final_save_kb": save_kb_series[-1] if save_kb_series else 0.0,
        "start_save_kb": save_kb_series[0] if save_kb_series else 0.0,
        "auction_uncollected_claims": len(em.item_market.auction.claims),
        "blood_moon_total_nights": int(em.blood_moon.total_nights),
        "blood_moon_total_packs": int(em.blood_moon.total_packs),
        "pinned_ceiling_pct": round(100.0 * sum(ceiling_hours.values()) / (hours * len(GOODS)), 2),
        "pinned_floor_pct": round(100.0 * sum(floor_hours.values()) / (hours * len(GOODS)), 2),
        "min_ecology_abundance_ever": round(min_pool_ever, 4),
        "year10_mesa_herb_abundance": mesa_ecology_series[-1] if mesa_ecology_series else 1.0,
        "max_auction_record_copper": max_record_price,
    }


def _draw_card(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, title: str, f_h2: Any) -> None:
    draw.rectangle([x0 - 48, y0 - 32, x1 + 16, y1 + 32], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 - 38, y0 - 26), title, fill=INK_DARK, font=f_h2)
    draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)


def _render_chart_10yr(summary: dict[str, Any], out_path: Path) -> None:
    W, H = 1480, 860
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(21)
    f_sub = _load_font(13)
    f_h2 = _load_bold_font(14)
    f_tiny = _load_font(10)

    draw.text(
        (28, 16),
        "10-Year (1,000-Day / 24,000-Hour) Emergence & Save-Bloat Stress Test",
        fill=INK_DARK,
        font=f_title,
    )
    draw.text(
        (28, 44),
        "Baseline vs 5 adversarial player regimes (Ore Hoarder, Biome Extinction, Potion Dump, Uncollected Auction Spam, Dusk Reload)",
        fill=INK_MID,
        font=f_sub,
    )

    scen = summary["scenarios"]
    days_axis = scen["baseline"]["sampled_days"]
    max_day = max(days_axis) if days_axis else 1000

    # Panel 1 (Top-Left): Market Index Stability Under Hoarding vs Flooding (0.60 - 1.90)
    x0, y0, x1, y1 = 76, 108, 700, 412
    _draw_card(draw, x0, y0, x1, y1, "1. 10-Year Commodity Index Bounds (Hoarder vs Dump vs Baseline)", f_h2)
    y_lo, y_hi = 0.50, 2.05
    for v_tick in (0.60, 1.00, 1.50, 1.90):
        yy = int(y1 - ((v_tick - y_lo) / (y_hi - y_lo)) * (y1 - y0))
        draw.line([(x0, yy), (x1, yy)], fill=GRID_COL, width=1)
        draw.text((x0 - 40, yy - 6), f"{v_tick:.2f}x", fill=INK_MID, font=f_tiny)
    for yr in range(0, 11, 2):
        xx = int(x0 + (yr * 100 / max_day) * (x1 - x0))
        draw.text((xx - 10, y1 + 5), f"Y{yr}", fill=INK_MID, font=f_tiny)

    p1_lines = [
        ("Ore Index (Ore Hoarder)", scen["ore_hoarder"]["ore_index_series"], SCENARIO_COLORS["ore_hoarder"]),
        ("Mean Index (Baseline)", scen["baseline"]["mean_index_series"], SCENARIO_COLORS["baseline"]),
        ("Elixirs (Potion Dump)", scen["caravan_boycott_flood"]["good_index_series"]["elixirs"], SCENARIO_COLORS["caravan_boycott_flood"]),
    ]
    for idx_l, (lbl, vals, col) in enumerate(p1_lines):
        pts = [
            (
                int(x0 + (days_axis[i] / max_day) * (x1 - x0)),
                int(y1 - ((v - y_lo) / (y_hi - y_lo)) * (y1 - y0)),
            )
            for i, v in enumerate(vals)
        ]
        draw.line(pts, fill=col, width=2)
        lx = x0 + 12 + idx_l * 204
        draw.rectangle([lx, y0 + 8, lx + 12, y0 + 16], fill=col)
        draw.text((lx + 16, y0 + 5), lbl[:25], fill=INK_DARK, font=f_tiny)

    # Panel 2 (Top-Right): Biome Extinction Stress & Year 9-10 Moratorium Recovery
    x0, y0, x1, y1 = 804, 108, 1442, 412
    _draw_card(draw, x0, y0, x1, y1, "2. Ecological Over-Harvest Floor (Y1-Y8) & Natural Recovery (Y9-Y10)", f_h2)
    for v_tick in (0.0, 0.25, 0.50, 0.75, 1.00, 1.25):
        yy = int(y1 - (v_tick / 1.35) * (y1 - y0))
        draw.line([(x0, yy), (x1, yy)], fill=GRID_COL, width=1)
        draw.text((x0 - 38, yy - 6), f"{v_tick:.2f}", fill=INK_MID, font=f_tiny)
    # Mark Y8 moratorium vertical line
    x_mor = int(x0 + (800 / max_day) * (x1 - x0))
    draw.line([(x_mor, y0), (x_mor, y1)], fill=(184, 72, 44), width=1)
    draw.text((x_mor + 4, y0 + 24), "Y8 Moratorium", fill=(184, 72, 44), font=f_tiny)
    for yr in range(0, 11, 2):
        xx = int(x0 + (yr * 100 / max_day) * (x1 - x0))
        draw.text((xx - 10, y1 + 5), f"Y{yr}", fill=INK_MID, font=f_tiny)

    p2_lines = [
        ("Baseline Mesa Abundance", scen["baseline"]["mesa_ecology_series"], SCENARIO_COLORS["baseline"]),
        ("Over-Harvested Mesa Herb", scen["biome_extinction"]["mesa_ecology_series"], SCENARIO_COLORS["biome_extinction"]),
        ("Worst Pool Minimum", scen["biome_extinction"]["min_ecology_series"], (184, 48, 44)),
    ]
    for idx_l, (lbl, vals, col) in enumerate(p2_lines):
        pts = [
            (
                int(x0 + (days_axis[i] / max_day) * (x1 - x0)),
                int(y1 - (min(1.35, max(0.0, v)) / 1.35) * (y1 - y0)),
            )
            for i, v in enumerate(vals)
        ]
        draw.line(pts, fill=col, width=2)
        lx = x0 + 12 + idx_l * 206
        draw.rectangle([lx, y0 + 8, lx + 12, y0 + 16], fill=col)
        draw.text((lx + 16, y0 + 5), lbl[:26], fill=INK_DARK, font=f_tiny)

    # Panel 3 (Bottom-Left): 10-Year Guild Share Balance Across 6 Realm Guilds
    x0, y0, x1, y1 = 76, 508, 700, 812
    _draw_card(draw, x0, y0, x1, y1, "3. 10-Year Guild Prestige Share Competition (6 Guilds, % Share)", f_h2)
    g_series = scen["baseline"]["guild_share_series"]
    max_g_sh = max(35.0, max((max(v) for v in g_series.values()), default=30.0) * 1.15)
    for frac in (0.25, 0.5, 0.75, 1.0):
        yy = int(y1 - frac * (y1 - y0))
        draw.line([(x0, yy), (x1, yy)], fill=GRID_COL, width=1)
        draw.text((x0 - 38, yy - 6), f"{max_g_sh * frac:.0f}%", fill=INK_MID, font=f_tiny)
    for yr in range(0, 11, 2):
        xx = int(x0 + (yr * 100 / max_day) * (x1 - x0))
        draw.text((xx - 10, y1 + 5), f"Y{yr}", fill=INK_MID, font=f_tiny)
    for idx_g, (gid, vals) in enumerate(g_series.items()):
        col = GUILD_COLORS.get(gid, (96, 96, 96))
        pts = [
            (
                int(x0 + (days_axis[i] / max_day) * (x1 - x0)),
                int(y1 - (v / max_g_sh) * (y1 - y0)),
            )
            for i, v in enumerate(vals)
        ]
        draw.line(pts, fill=col, width=2)
        lx = x0 + 12 + (idx_g % 3) * 195
        ly = y0 + 6 + (idx_g // 3) * 16
        draw.rectangle([lx, ly + 3, lx + 11, ly + 11], fill=col)
        draw.text((lx + 15, ly), gid.capitalize(), fill=INK_DARK, font=f_tiny)

    # Panel 4 (Bottom-Right): Serialized save.json Byte Growth Over 10 Years (KB)
    x0, y0, x1, y1 = 804, 508, 1442, 812
    _draw_card(draw, x0, y0, x1, y1, "4. Serialized save.json Size Trajectory Over 1,000 Days (KB)", f_h2)
    max_kb = max(40.0, max(max(s["save_kb_series"]) for s in scen.values()) * 1.12)
    for frac in (0.25, 0.5, 0.75, 1.0):
        yy = int(y1 - frac * (y1 - y0))
        draw.line([(x0, yy), (x1, yy)], fill=GRID_COL, width=1)
        draw.text((x0 - 44, yy - 6), f"{max_kb * frac:.0f}KB", fill=INK_MID, font=f_tiny)
    for yr in range(0, 11, 2):
        xx = int(x0 + (yr * 100 / max_day) * (x1 - x0))
        draw.text((xx - 10, y1 + 5), f"Y{yr}", fill=INK_MID, font=f_tiny)

    for idx_s, (skey, sdata) in enumerate(scen.items()):
        col = SCENARIO_COLORS[skey]
        vals = sdata["save_kb_series"]
        pts = [
            (
                int(x0 + (days_axis[i] / max_day) * (x1 - x0)),
                int(y1 - (v / max_kb) * (y1 - y0)),
            )
            for i, v in enumerate(vals)
        ]
        draw.line(pts, fill=col, width=2)
        lx = x0 + 12 + (idx_s % 2) * 305
        ly = y0 + 6 + (idx_s // 2) * 16
        draw.rectangle([lx, ly + 3, lx + 11, ly + 11], fill=col)
        draw.text((lx + 15, ly), f"{SCENARIO_LABELS[skey][:24]} ({sdata['final_save_kb']:.0f}KB)", fill=INK_DARK, font=f_tiny)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def run_stress_test(out_dir: Path, days: int = 1000, baseline_seeds: int = 4, workers: int = 8) -> dict[str, Any]:
    t0 = time.perf_counter()
    jobs: list[tuple[str, int, int]] = []
    for s in range(baseline_seeds):
        jobs.append(("baseline", 202600 + s * 17, days))
    for idx, sc in enumerate(
        ("ore_hoarder", "biome_extinction", "caravan_boycott_flood", "uncollected_auction_spam", "blood_moon_dusk_reload")
    ):
        jobs.append((sc, 203000 + idx * 31, days))

    raw_runs: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(_run_scenario, jobs):
            raw_runs.append(res)

    base_runs = [r for r in raw_runs if r["scenario"] == "baseline"]
    scenarios_out: dict[str, Any] = {"baseline": base_runs[0]}
    for r in raw_runs:
        if r["scenario"] != "baseline":
            scenarios_out[r["scenario"]] = r

    baseline_ensemble = {
        "runs": len(base_runs),
        "mean_final_save_kb": round(statistics.mean(r["final_save_kb"] for r in base_runs), 2),
        "mean_blood_moon_nights": round(statistics.mean(r["blood_moon_total_nights"] for r in base_runs), 1),
        "min_ecology_ever": min(r["min_ecology_abundance_ever"] for r in base_runs),
        "mean_pinned_ceiling_pct": round(statistics.mean(r["pinned_ceiling_pct"] for r in base_runs), 2),
        "mean_pinned_floor_pct": round(statistics.mean(r["pinned_floor_pct"] for r in base_runs), 2),
        "goods": {
            g: {k: round(statistics.mean(r["goods"][g][k] for r in base_runs), 4) for k in vals}
            for g, vals in base_runs[0]["goods"].items()
        },
    }

    summary = {
        "days": days,
        "hours_per_run": days * 24,
        "total_simulated_years": round(len(raw_runs) * (days / 100.0), 1),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "baseline_ensemble": baseline_ensemble,
        "scenarios": scenarios_out,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "emergence_10yr_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _render_chart_10yr(summary, out_dir / "chart_05_emergence_10yr_stability.png")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="10-year (1,000-day) adversarial emergence & save-bloat stress test.")
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "tools" / "emergence_10yr_output",
        help="Output directory for JSON summary and PNG chart.",
    )
    ap.add_argument("--days", type=int, default=1000, help="Days per simulation run (100 days = 1 realm year).")
    ap.add_argument("--baseline-seeds", type=int, default=2, help="Number of independent baseline seeds.")
    ap.add_argument("--workers", type=int, default=max(2, min(10, (os.cpu_count() or 4) - 2)))
    args = ap.parse_args()

    summary = run_stress_test(args.out_dir, days=args.days, baseline_seeds=args.baseline_seeds, workers=args.workers)
    print(
        f"[sim_emergence_10yr] Simulated {summary['total_simulated_years']:.0f} realm-years "
        f"({summary['hours_per_run']:,}h/run) in {summary['elapsed_seconds']:.1f}s"
    )
    for sk, sd in summary["scenarios"].items():
        print(
            f"  {sk:26s}: save {sd['start_save_kb']:6.1f}KB -> {sd['final_save_kb']:7.1f}KB | "
            f"BloodMoons={sd['blood_moon_total_nights']:3d} | minEco={sd['min_ecology_abundance_ever']:.3f}"
        )
    _print_goods(summary)


def _print_goods(summary: dict[str, Any]) -> None:
    """Per-good price table: mean index, with hours pinned at the ceiling (^) or floor (v) when any."""
    columns = {"baseline": summary["baseline_ensemble"]["goods"]}
    columns.update({k: v["goods"] for k, v in summary["scenarios"].items() if k != "baseline"})
    print("\nMean price index per good (1.00 = normal; ^ / v = % of hours at ceiling / floor)")
    for i, name in enumerate(columns, 1):
        print(f"  [{i}] {name}" + (" (mean of all baseline seeds)" if name == "baseline" else ""))
    print("  " + "good".ljust(9) + "".join(f"[{i}]".rjust(13) for i in range(1, len(columns) + 1)))
    for good in columns["baseline"]:
        cells = []
        for goods in columns.values():
            d = goods[good]
            mark = f" ^{d['ceiling_pct']:.0f}" if d["ceiling_pct"] >= 0.5 else (
                f" v{d['floor_pct']:.0f}" if d["floor_pct"] >= 0.5 else "")
            cells.append(f"{d['mean_index']:.2f}{mark}".rjust(13))
        print("  " + good.ljust(9) + "".join(cells))


if __name__ == "__main__":
    main()
