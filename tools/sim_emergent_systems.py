"""Headless multi-system emergent simulation & report generator for mesa-adventure.

Runs N independent multi-day simulations (default: 16 runs x 100 days / 1 full year)
using the production EmergenceManager + WorldHistory + BloodMoonSim pipeline without
modifying the game, captures a complete event timeline for the first seed across
8 emergent systems, and outputs:
  - 4 Chronicle-parchment PNG charts
  - emergent_sim_summary.json (raw timelines + per-run summaries)
  - emergent_systems_year_timeline.md (Markdown report embedding the 4 charts)

Usage (from mesa-adventure repo root):
    .venv\\Scripts\\python.exe tools\\sim_emergent_systems.py
    .venv\\Scripts\\python.exe tools\\sim_emergent_systems.py --runs 16 --days 100 --out-dir tools\\emergent_output
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

DEFAULT_REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = Path(__file__).resolve().parent / "emergent_output"

HOURS_PER_DAY = 24
DEFAULT_DAYS = 100
DEFAULT_RUNS = 16

SEASON_TINTS = {
    "spring": (232, 245, 228),
    "summer": (250, 244, 218),
    "autumn": (248, 232, 214),
    "winter": (228, 238, 248),
}

PARCHMENT_BG = (246, 239, 224)
CARD_BG = (252, 248, 238)
BORDER_COL = (172, 150, 120)
INK_DARK = (48, 34, 22)
INK_MID = (96, 76, 56)
INK_LIGHT = (140, 120, 96)

GUILD_COLORS = {
    "greenhand": (58, 124, 52),
    "tidecallers": (40, 102, 154),
    "lanternreed": (52, 146, 122),
    "ironvein": (98, 106, 126),
    "wayfarers": (184, 122, 40),
    "deepdelvers": (150, 72, 54),
}

FRONT_COLORS = {
    "storm": (56, 98, 168),
    "heatwave": (204, 104, 38),
    "coastal_fog": (118, 134, 140),
    "early_frost": (82, 152, 196),
}

TIDE_COLORS = {
    "nature": (52, 138, 62),
    "fire": (198, 72, 42),
    "water": (44, 112, 178),
    "shadow": (112, 62, 148),
}


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if os.path.exists(candidate):
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\consolab.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
    ):
        if os.path.exists(candidate):
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                pass
    return _load_font(size)


def _run_one(args: tuple[int, int, bool, str]) -> dict:
    seed, days, capture_timeline, repo_root = args
    total_hours = days * HOURS_PER_DAY
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    from core.emergence import EmergenceManager
    from core.history import WorldHistory
    from core.item_market import PATRONS
    import core.living_dungeons as ld

    patron_names = {p.name for p in PATRONS} | {p.patron_id for p in PATRONS}

    em = EmergenceManager(seed=seed)
    hist = WorldHistory()
    em.history = hist

    # Tracking state for deltas
    prev_darts_score = em.records.darts_best_score
    prev_dice_streak = em.records.dice_best_streak
    prev_record_price = em.item_market.auction.record_price
    prev_listings_by_uid: dict[int, dict] = {}
    prev_moot_no = em.guilds.moot_no
    prev_we_phase = em.world_event_sim.phase
    prev_we_wins = em.world_event_sim.total_victories
    prev_we_wipes = em.world_event_sim.total_wipes
    prev_we_serial = em.world_event_sim.state.serial if em.world_event_sim.state else 0
    prev_bm_active = em.blood_moon.active
    prev_conjunction = ""
    prev_hist_len = len(hist.entries)
    prev_dungeon_delves = em.living_dungeons.total_delves

    # Time series (sampled every 6h -> 400 points per 100 days)
    sample_days: list[float] = []
    darts_series: list[int] = []
    dice_series: list[int] = []
    auction_record_series: list[int] = []
    auction_active_series: list[int] = []
    front_counts_series: dict[str, list[int]] = {k: [] for k in FRONT_COLORS}
    rain_soak_series: list[float] = []
    tide_series: list[str] = []
    lunar_series: list[float] = []
    eco_series: dict[str, list[float]] = {
        "herb": [],
        "fish": [],
        "mineral": [],
        "predators": [],
        "grazers": [],
        "small_game": [],
    }
    dungeon_infest_series: list[float] = []
    dungeon_loot_series: list[float] = []

    # Event logs & counters
    timeline: dict[str, list[dict]] = defaultdict(list)
    auction_sales_count = 0
    auction_patron_wins = 0
    auction_explorer_wins = 0
    auction_ratios: list[float] = []
    auction_rarity_counts: Counter = Counter()

    tavern_rounds_bought = 0
    tavern_bust_notices = 0
    tavern_bust_pawns = 0
    darts_breaks = 0
    dice_breaks = 0

    bm_nights = 0
    bm_packs_total = 0
    bm_current_packs = 0
    bm_start_day = 0.0

    conjunctions_count = 0
    we_outcomes: Counter = Counter()
    dungeon_outcomes_by_id: dict[str, Counter] = defaultdict(Counter)
    dungeon_wipes_total = 0
    dungeon_clears_total = 0
    dungeon_retreats_total = 0

    moot_winners: list[str] = []
    we_campaigns: list[dict] = []
    active_we_info: dict = {}

    for h in range(total_hours):
        hist.advance_hours(1.0)
        day_f = (h + 1) / HOURS_PER_DAY
        season = hist.calendar.season

        # Snapshot active auction listings BEFORE ticking so we know fair value of any that close
        for lst in em.item_market.auction.listings:
            prev_listings_by_uid[lst.uid] = {
                "name": lst.name,
                "rarity": lst.rarity,
                "category": lst.category,
                "fair": lst.fair,
                "current_bid": lst.current_bid,
                "bidder": lst.bidder,
                "bids": lst.bids,
            }

        ev_list = em.tick_game_hours(1.0)

        # Tick BloodMoon at 0.25h resolution (matches production 15-min spawn roll cadence)
        base_tod = (hist.calendar.hour - 1.0) % 24.0
        hour_packs = 0
        for q in range(4):
            reqs = em.blood_moon.update((base_tod + q * 0.25) % 24.0, 0.25)
            hour_packs += len(reqs)

        if em.blood_moon.active and not prev_bm_active:
            bm_nights += 1
            bm_current_packs = hour_packs
            bm_start_day = day_f
        elif em.blood_moon.active:
            bm_current_packs += hour_packs
        elif not em.blood_moon.active and prev_bm_active:
            bm_packs_total += bm_current_packs
            if capture_timeline:
                timeline["blood_moon"].append({
                    "day": round(bm_start_day, 2),
                    "season": season,
                    "serial": em.blood_moon.serial,
                    "packs": bm_current_packs,
                    "text": f"Blood Moon #{bm_nights} rose at dusk ({bm_current_packs} undead packs spawned overnight)",
                })
        prev_bm_active = em.blood_moon.active

        # 1. Tavern events & record breaks
        for ev in ev_list:
            if "bought a round for The Pinecrest Inn" in ev:
                tavern_rounds_bought += 1
                if capture_timeline and len(timeline["tavern_drama"]) < 40:
                    timeline["tavern_drama"].append({"day": round(day_f, 2), "season": season, "kind": "round", "text": ev})
            elif "tab-recovery favor" in ev:
                tavern_bust_notices += 1
                if capture_timeline and len(timeline["tavern_drama"]) < 40:
                    timeline["tavern_drama"].append({"day": round(day_f, 2), "season": season, "kind": "notice", "text": ev})
            elif "pawned a keepsake" in ev:
                tavern_bust_pawns += 1
                if capture_timeline and len(timeline["tavern_drama"]) < 40:
                    timeline["tavern_drama"].append({"day": round(day_f, 2), "season": season, "kind": "pawn", "text": ev})

        if em.records.darts_best_score > prev_darts_score:
            darts_breaks += 1
            if capture_timeline:
                timeline["tavern_records"].append({
                    "day": round(day_f, 2),
                    "season": season,
                    "game": "Darts",
                    "holder": em.records.darts_holder,
                    "value": em.records.darts_best_score,
                    "text": f"{em.records.darts_holder} set a new Pinecrest Darts record: {em.records.darts_best_score} pts",
                })
            prev_darts_score = em.records.darts_best_score

        if em.records.dice_best_streak > prev_dice_streak:
            dice_breaks += 1
            if capture_timeline:
                timeline["tavern_records"].append({
                    "day": round(day_f, 2),
                    "season": season,
                    "game": "Poker Dice",
                    "holder": em.records.dice_holder,
                    "value": em.records.dice_best_streak,
                    "text": f"{em.records.dice_holder} set a new Poker Dice streak record: {em.records.dice_best_streak} wins",
                })
            prev_dice_streak = em.records.dice_best_streak

        # 2. Closed auction listings
        current_uids = {lst.uid for lst in em.item_market.auction.listings}
        closed_uids = [uid for uid in list(prev_listings_by_uid.keys()) if uid not in current_uids]
        for uid in closed_uids:
            info = prev_listings_by_uid.pop(uid)
            if info["bids"] > 0 and info["bidder"]:
                auction_sales_count += 1
                auction_rarity_counts[info["rarity"]] += 1
                if info["fair"] > 0:
                    auction_ratios.append(info["current_bid"] / info["fair"])
                is_patron = info["bidder"] in patron_names
                if is_patron:
                    auction_patron_wins += 1
                else:
                    auction_explorer_wins += 1

        if em.item_market.auction.record_price > prev_record_price:
            prev_record_price = em.item_market.auction.record_price
            # Find matching entry in auction.history
            rec_item = em.item_market.auction.history[0] if em.item_market.auction.history else {}
            if capture_timeline:
                timeline["auction_records"].append({
                    "day": round(day_f, 2),
                    "season": season,
                    "price": prev_record_price,
                    "name": rec_item.get("name", "Lot"),
                    "rarity": rec_item.get("rarity", ""),
                    "to": rec_item.get("to", ""),
                    "text": f"New Auction House record: {rec_item.get('to', '?')} claimed {rec_item.get('name', 'Lot')} ({rec_item.get('rarity', '')}) for {prev_record_price:,}c",
                })

        # 3. Astral conjunctions
        snap = em.astral.current()
        if snap.conjunction and snap.conjunction != prev_conjunction:
            conjunctions_count += 1
            if capture_timeline:
                timeline["astral"].append({
                    "day": round(day_f, 2),
                    "season": season,
                    "conjunction": snap.conjunction,
                    "tide": snap.dominant_element,
                    "lunar": snap.lunar_name,
                    "text": f"Astral Conjunction: {snap.conjunction} (Tide: {snap.dominant_element.title()}, {snap.lunar_name})",
                })
        prev_conjunction = snap.conjunction

        # 4. Guild Moots
        if em.guilds.moot_no > prev_moot_no:
            prev_moot_no = em.guilds.moot_no
            winner = em.guilds.last_winner
            moot_winners.append(winner)
            if capture_timeline:
                ranked = em.guilds.ranked_guilds()
                top3 = [(s.name, st.renown, st.titles) for s, st in ranked[:3]]
                timeline["guilds"].append({
                    "day": round(day_f, 2),
                    "season": season,
                    "moot": prev_moot_no,
                    "winner": winner,
                    "top3": top3,
                    "text": f"Moot #{prev_moot_no} won by {winner} (Standings: {top3[0][0]} {top3[0][1]}r, {top3[1][0]} {top3[1][1]}r)",
                })

        # 5. World Events (Ogre Warlord)
        we_state = em.world_event_sim.state
        we_phase = em.world_event_sim.phase
        if we_phase != prev_we_phase:
            if we_phase == "recruiting":
                active_we_info = {
                    "serial": we_state.serial,
                    "start_day": round(day_f, 2),
                    "season": season,
                }
            elif we_phase == "mustering":
                active_we_info["leader"] = we_state.leader
                active_we_info["party_size"] = len(we_state.party)
                active_we_info["power"] = round(we_state.power, 2)
                active_we_info["ratio"] = round(we_state.ratio, 2)
            elif we_phase == "dormant" and prev_we_phase in ("recruiting", "mustering", "engaged"):
                if em.world_event_sim.total_victories > prev_we_wins:
                    outcome = "victory"
                elif em.world_event_sim.total_wipes > prev_we_wipes:
                    outcome = "wipe"
                else:
                    outcome = "unanswered"
                prev_we_wins = em.world_event_sim.total_victories
                prev_we_wipes = em.world_event_sim.total_wipes
                we_outcomes[outcome] += 1
                active_we_info["end_day"] = round(day_f, 2)
                active_we_info["outcome"] = outcome
                active_we_info.setdefault("party_size", len(we_state.party))
                active_we_info.setdefault("leader", we_state.leader)
                we_campaigns.append(dict(active_we_info))
                if capture_timeline:
                    ldr = active_we_info.get("leader") or "nobody"
                    psz = active_we_info.get("party_size", 0)
                    timeline["world_events"].append({
                        "day": active_we_info.get("start_day", round(day_f, 2)),
                        "end_day": round(day_f, 2),
                        "season": season,
                        "outcome": outcome,
                        "leader": ldr,
                        "party_size": psz,
                        "power": active_we_info.get("power", 0.0),
                        "text": f"Ogre Warlord #{active_we_info.get('serial', 0)}: {outcome.upper()} (leader: {ldr}, party: {psz}, power: {active_we_info.get('power', 0.0):.2f})",
                    })
                active_we_info = {}
            prev_we_phase = we_phase

        # 6. Living Dungeons & Chronicle capture
        if em.living_dungeons.total_delves > prev_dungeon_delves:
            prev_dungeon_delves = em.living_dungeons.total_delves
            for did, dst in em.living_dungeons.states.items():
                if dst.hours_since_delve <= 1.01 and dst.last_outcome:
                    dungeon_outcomes_by_id[did][dst.last_outcome] += 1
                    if dst.last_outcome == "wiped":
                        dungeon_wipes_total += 1
                    elif dst.last_outcome == "cleared":
                        dungeon_clears_total += 1
                    elif dst.last_outcome == "retreated":
                        dungeon_retreats_total += 1

        # Capture notable chronicle lines (newly added this hour)
        if capture_timeline and len(hist.entries) > prev_hist_len:
            new_entries = hist.entries[prev_hist_len:]
            for e in new_entries:
                txt = e.text
                if any(w in txt for w in ("wiped", "lost", "recovered", "relic", "Sun Tomb", "Catacombs", "Ossuary", "Astral Realm", "Desecrated Fane", "Shattered Keep", "Forsaken Chapel")):
                    if "auction" not in txt.lower():
                        timeline["dungeons"].append({"day": round(day_f, 2), "season": season, "text": txt})
                elif any(w in txt for w in ("bloom", "deplet", "scarce", "abundant", "overhunt", "flush", "thriving", "dwindl")):
                    timeline["ecology"].append({"day": round(day_f, 2), "season": season, "text": txt})
        prev_hist_len = len(hist.entries)

        # Periodic 6-hour series sampling
        if h % 6 == 0:
            sample_days.append(round(day_f, 2))
            darts_series.append(em.records.darts_best_score)
            dice_series.append(em.records.dice_best_streak)
            auction_record_series.append(em.item_market.auction.record_price)
            auction_active_series.append(len(em.item_market.auction.listings))

            f_cnt = Counter(f.kind for f in em.weather_fronts.fronts)
            for k in FRONT_COLORS:
                front_counts_series[k].append(f_cnt.get(k, 0))
            soaks = list(em.weather_fronts.rain_soak.values())
            rain_soak_series.append(round(sum(soaks) / max(1, len(soaks)), 4))

            tide_series.append(snap.dominant_element)
            lunar_series.append(round(snap.lunar_phase, 3))

            eco_series["herb"].append(round(em.ecology.kind_abundance("herb"), 4))
            eco_series["fish"].append(round(em.ecology.kind_abundance("fish"), 4))
            eco_series["mineral"].append(round(em.ecology.kind_abundance("mineral"), 4))
            for pk, name in (("monster:predators", "predators"), ("monster:grazers", "grazers"), ("monster:small_game", "small_game")):
                if pk in em.ecology.pools:
                    p = em.ecology.pools[pk]
                    val = float(p.pop) / max(1e-6, float(p.spec.cap))
                else:
                    val = 1.0
                eco_series[name].append(round(val, 4))

            dsts = list(em.living_dungeons.states.values())
            dungeon_infest_series.append(round(sum(d.infestation for d in dsts) / len(dsts), 4))
            dungeon_loot_series.append(round(sum(d.loot_saturation for d in dsts) / len(dsts), 4))

    # Capture weather highlights for primary seed
    if capture_timeline:
        seasons = ("spring", "summer", "autumn", "winter")
        n_seasons = max(1, (days + 24) // 25)
        for s_idx in range(n_seasons):
            sname = seasons[s_idx % 4]
            i0, i1 = s_idx * 100, (s_idx + 1) * 100
            soak_slice = rain_soak_series[i0:i1]
            if not soak_slice:
                continue
            dom_counts = {k: sum(front_counts_series[k][i0:i1]) for k in FRONT_COLORS}
            avg_soak = sum(soak_slice) / len(soak_slice)
            max_soak = max(soak_slice)
            top_front = max(dom_counts, key=dom_counts.get)
            timeline["weather"].append({
                "day": s_idx * 25,
                "season": sname,
                "dominant_front": top_front,
                "counts": dom_counts,
                "avg_soak": round(avg_soak, 3),
                "max_soak": round(max_soak, 3),
            })

    guild_final = {
        s.guild_id: {"name": s.name, "renown": st.renown, "titles": st.titles}
        for s, st in em.guilds.ranked_guilds()
    }
    realm_leaders = [
        {"rank": r.rank, "handle": r.handle, "guild": r.guild_id, "deeds": r.deeds}
        for r in em.guilds.leaders(6)
    ]
    top_treasures = [
        {
            "name": lot.name,
            "rarity": lot.rarity,
            "value": int(round(lot.value)),
            "fair": int(round(lot.fair)),
            "holder": lot.holder,
            "trades": int(lot.trades),
            "lost_in": lot.lost_in,
        }
        for lot in em.item_market.top_lots(8)
    ]

    return {
        "seed": seed,
        "days": sample_days,
        "darts_series": darts_series,
        "dice_series": dice_series,
        "auction_record_series": auction_record_series,
        "auction_active_series": auction_active_series,
        "front_counts": front_counts_series,
        "rain_soak": rain_soak_series,
        "tide_series": tide_series,
        "lunar_series": lunar_series,
        "eco": eco_series,
        "dungeon_infest": dungeon_infest_series,
        "dungeon_loot": dungeon_loot_series,
        "summary": {
            "auction_sales": auction_sales_count,
            "auction_patron_wins": auction_patron_wins,
            "auction_explorer_wins": auction_explorer_wins,
            "auction_record_price": em.item_market.auction.record_price,
            "auction_mean_ratio": round(float(np.mean(auction_ratios)), 3) if auction_ratios else 0.0,
            "auction_p90_ratio": round(float(np.percentile(auction_ratios, 90)), 3) if auction_ratios else 0.0,
            "auction_rarities": dict(auction_rarity_counts),
            "top_treasures": top_treasures,
            "darts_final": em.records.darts_best_score,
            "darts_holder": em.records.darts_holder,
            "darts_breaks": darts_breaks,
            "dice_final": em.records.dice_best_streak,
            "dice_holder": em.records.dice_holder,
            "dice_breaks": dice_breaks,
            "tavern_rounds_bought": tavern_rounds_bought,
            "tavern_bust_notices": tavern_bust_notices,
            "tavern_bust_pawns": tavern_bust_pawns,
            "bm_nights": bm_nights,
            "bm_packs": bm_packs_total,
            "conjunctions": conjunctions_count,
            "guilds": guild_final,
            "moot_winners": moot_winners,
            "realm_leaders": realm_leaders,
            "we_total": em.world_event_sim.total_events,
            "we_outcomes": dict(we_outcomes),
            "we_campaigns": we_campaigns,
            "dungeon_delves": em.living_dungeons.total_delves,
            "dungeon_wipes": em.living_dungeons.total_wipes,
            "dungeon_recoveries": em.living_dungeons.total_recoveries,
            "dungeon_by_id": {k: dict(v) for k, v in dungeon_outcomes_by_id.items()},
        },
        "timeline": dict(timeline) if capture_timeline else {},
    }


def _draw_season_bands(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, days: int = 100) -> None:
    span = x1 - x0
    seasons = ("spring", "summer", "autumn", "winter")
    n_bands = max(1, (days + 24) // 25)
    for i in range(n_bands):
        sname = seasons[i % 4]
        sx0 = int(x0 + span * (i * 25 / days))
        sx1 = int(x0 + span * min(1.0, ((i + 1) * 25 / days)))
        draw.rectangle([sx0, y0, sx1, y1], fill=SEASON_TINTS[sname])


def _draw_polyline(draw: ImageDraw.ImageDraw, xs, ys, rgb, width: int = 2) -> None:
    pts = list(zip(xs, ys))
    if len(pts) >= 2:
        draw.line(pts, fill=rgb, width=width, joint="curve")


def _draw_band(img: Image.Image, xs, y_lo, y_hi, rgb, alpha: int = 55) -> None:
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    poly = list(zip(xs, y_hi)) + list(reversed(list(zip(xs, y_lo))))
    if len(poly) >= 3:
        od.polygon(poly, fill=(rgb[0], rgb[1], rgb[2], alpha))
    img.paste(Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB"))


def render_master_timeline(run1: dict, out_path: Path, days: int = DEFAULT_DAYS) -> None:
    """Render a unified multi-track swimlane timeline for the primary seed."""
    W, H = 1520, 980
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(22)
    f_sub = _load_font(13)
    f_lane = _load_bold_font(13)
    f_lbl = _load_font(11)
    f_tiny = _load_font(10)

    seed_id = run1.get("seed", 1)
    draw.text((22, 14), f"Emergent Systems Master Timeline (Seed {seed_id}, Days 0–{days})", fill=INK_DARK, font=f_title)
    draw.text((22, 42), f"All 8 headless subsystems running in lockstep across {days} days ({days * HOURS_PER_DAY:,} game hours)", fill=INK_MID, font=f_sub)

    x0, x1 = 215, W - 26
    lanes = [
        ("Astral Tides &\nBlood Moons", "astral"),
        ("Weather Fronts &\nRain Soak", "weather"),
        ("Ogre Warlord\nCampaigns", "world_events"),
        ("Auction House\nRecord Sales", "auction"),
        ("Pinecrest Inn\nRecords & Drama", "tavern"),
        ("Guild Moots\n(Every 5 Days)", "guilds"),
        ("Living Dungeons\nInfestation & Wipes", "dungeons"),
        ("Realm Ecology\nFood Web", "ecology"),
    ]
    top_y = 78
    lane_h = 98
    gap = 10

    if days <= 100:
        for i, sname in enumerate(("SPRING", "SUMMER", "AUTUMN", "WINTER")):
            d_start = i * 25
            if d_start >= days:
                break
            d_end = min(days, (i + 1) * 25)
            sx = int(x0 + (x1 - x0) * (((d_start + d_end) / 2.0) / days))
            draw.text((sx - 44, 60), f"{sname} (D{d_start}–{d_end})", fill=INK_MID, font=f_lbl)
    else:
        for yr in range((days + 99) // 100):
            d_start = yr * 100
            d_end = min(days, (yr + 1) * 100)
            sx = int(x0 + (x1 - x0) * (((d_start + d_end) / 2.0) / days))
            draw.text((sx - 38, 60), f"YEAR {yr + 1} (D{d_start}–{d_end})", fill=INK_MID, font=f_lbl)

    days_arr = run1["days"]
    tl = run1["timeline"]

    def dx(day: float) -> float:
        return x0 + (x1 - x0) * max(0.0, min(1.0, day / float(days)))

    for idx, (label, key) in enumerate(lanes):
        y0 = top_y + idx * (lane_h + gap)
        y1 = y0 + lane_h
        # Label box
        draw.rectangle([20, y0, x0 - 10, y1], fill=CARD_BG, outline=BORDER_COL, width=1)
        draw.text((30, y0 + 28), label, fill=INK_DARK, font=f_lane)
        # Plot box with season bands
        _draw_season_bands(draw, x0, y0, x1, y1, days)
        draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)
        # Vertical gridlines
        step = max(10, (days // 10 // 5) * 5 or 10)
        for d in range(step, days, step):
            gx = dx(d)
            draw.line([(gx, y0), (gx, y1)], fill=(208, 194, 170), width=1)

        if key == "astral":
            # Bottom ribbon: elemental tide
            tides = run1["tide_series"]
            for i in range(len(days_arr) - 1):
                c = TIDE_COLORS.get(tides[i], (120, 120, 120))
                draw.rectangle([dx(days_arr[i]), y1 - 18, dx(days_arr[i + 1]) + 1, y1 - 3], fill=c)
            # Legend
            lx = x0 + 8
            for tn, tc in TIDE_COLORS.items():
                draw.rectangle([lx, y0 + 6, lx + 10, y0 + 16], fill=tc)
                draw.text((lx + 14, y0 + 4), tn.title(), fill=INK_DARK, font=f_tiny)
                lx += 66
            draw.ellipse([lx + 10, y0 + 6, lx + 20, y0 + 16], fill=(176, 32, 42))
            draw.text((lx + 24, y0 + 4), "Blood Moon", fill=(150, 24, 34), font=f_tiny)
            draw.polygon([(lx + 105, y0 + 5), (lx + 111, y0 + 11), (lx + 105, y0 + 17), (lx + 99, y0 + 11)], fill=(96, 48, 168))
            draw.text((lx + 116, y0 + 4), "Conjunction", fill=(86, 40, 150), font=f_tiny)

            # Blood moons (red circles + pack count)
            for bm in tl.get("blood_moon", []):
                bx = dx(bm["day"])
                by = y0 + 42
                draw.ellipse([bx - 7, by - 7, bx + 7, by + 7], fill=(176, 32, 42), outline=(90, 12, 18), width=1)
                draw.text((bx - 6, by + 9), f"{bm['packs']}p", fill=(140, 20, 30), font=f_tiny)
            # Conjunctions (purple diamonds)
            for cj in tl.get("astral", []):
                cx = dx(cj["day"])
                cy = y0 + 65
                draw.polygon([(cx, cy - 6), (cx + 6, cy), (cx, cy + 6), (cx - 6, cy)], fill=(108, 52, 178))

        elif key == "weather":
            # Stacked active front dots + rain soak curve
            soak = run1["rain_soak"]
            smax = max(0.5, max(soak))
            xs = [dx(d) for d in days_arr]
            ys = [y1 - 8 - (v / smax) * (lane_h - 32) for v in soak]
            _draw_polyline(draw, xs, ys, (38, 108, 172), width=2)
            # Top strips showing active front kinds
            for fi, (fk, fc) in enumerate(FRONT_COLORS.items()):
                fy = y0 + 6 + fi * 6
                cnts = run1["front_counts"][fk]
                for i in range(len(days_arr) - 1):
                    if cnts[i] > 0:
                        draw.rectangle([dx(days_arr[i]), fy, dx(days_arr[i + 1]) + 1, fy + 4], fill=fc)
            draw.text((x0 + 8, y0 + 32), f"Blue curve: Avg Biome Rain Soak (max {max(soak):.2f})   |   Top bars: Storm / Heatwave / Fog / Frost", fill=INK_MID, font=f_tiny)

        elif key == "world_events":
            # Ogre Warlord campaigns
            cy = y0 + 50
            draw.line([(x0 + 8, cy), (x1 - 8, cy)], fill=(180, 162, 136), width=2)
            cols = {"victory": (42, 136, 58), "wipe": (182, 44, 44), "unanswered": (136, 128, 118)}
            for i, we in enumerate(tl.get("world_events", [])):
                wx = dx(we["day"])
                out = we["outcome"]
                col = cols.get(out, (120, 120, 120))
                draw.ellipse([wx - 8, cy - 8, wx + 8, cy + 8], fill=col, outline=INK_DARK, width=1)
                tag = f"{out[0].upper()} ({we['party_size']})"
                ty = cy - 24 if i % 2 == 0 else cy + 12
                draw.text((wx - 16, ty), tag, fill=col, font=f_tiny)
            draw.text((x0 + 8, y0 + 5), "Green = Victory (party size)   |   Red = Wipe   |   Gray = Unanswered", fill=INK_MID, font=f_tiny)

        elif key == "auction":
            # Record price step curve + record break markers
            recs = run1["auction_record_series"]
            rmax = max(1, max(recs))
            xs = [dx(d) for d in days_arr]
            ys = [y1 - 10 - (v / rmax) * (lane_h - 32) for v in recs]
            _draw_polyline(draw, xs, ys, (172, 118, 28), width=2)
            for ar in tl.get("auction_records", []):
                ax = dx(ar["day"])
                ay = y1 - 10 - (ar["price"] / rmax) * (lane_h - 32)
                draw.ellipse([ax - 4, ay - 4, ax + 4, ay + 4], fill=(196, 56, 36), outline=INK_DARK)
            draw.text((x0 + 8, y0 + 5), f"Auction Record Price Climb: 0c -> {rmax:,}c ({len(tl.get('auction_records', []))} records broken, {run1['summary']['auction_sales']} total sales)", fill=INK_MID, font=f_tiny)

        elif key == "tavern":
            # Darts (blue) and Poker Dice (orange) normalized to their caps (120 and 6)
            xs = [dx(d) for d in days_arr]
            yd = [y1 - 10 - ((v - 70) / 55.0) * (lane_h - 30) for v in run1["darts_series"]]
            yp = [y1 - 10 - ((v - 1) / 5.5) * (lane_h - 30) for v in run1["dice_series"]]
            _draw_polyline(draw, xs, yd, (44, 102, 168), width=2)
            _draw_polyline(draw, xs, yp, (196, 98, 28), width=2)
            for tr in tl.get("tavern_records", []):
                tx = dx(tr["day"])
                c = (44, 102, 168) if tr["game"] == "Darts" else (196, 98, 28)
                draw.ellipse([tx - 4, y0 + 24, tx + 4, y0 + 32], fill=c)
            draw.text((x0 + 8, y0 + 5), f"Blue: Darts Record (75 -> {run1['summary']['darts_final']} by {run1['summary']['darts_holder']})   |   Orange: Poker Dice Streak (2 -> {run1['summary']['dice_final']} by {run1['summary']['dice_holder']})", fill=INK_MID, font=f_tiny)

        elif key == "guilds":
            # 20 Moot blocks colored by winning guild
            moots = tl.get("guilds", [])
            for m in moots:
                mx0 = dx(max(0.0, m["day"] - 5.0)) + 2
                mx1 = dx(m["day"]) - 2
                gc = GUILD_COLORS.get(m["winner"], (120, 120, 120))
                draw.rectangle([mx0, y0 + 28, mx1, y1 - 12], fill=gc, outline=INK_DARK, width=1)
                abbr = m["winner"][:3].upper()
                draw.text((mx0 + 6, y0 + 46), abbr, fill=(255, 250, 240), font=f_tiny)
            lx = x0 + 8
            for gid, gc in GUILD_COLORS.items():
                draw.rectangle([lx, y0 + 6, lx + 10, y0 + 16], fill=gc)
                draw.text((lx + 14, y0 + 4), gid, fill=INK_DARK, font=f_tiny)
                lx += 94

        elif key == "dungeons":
            # Mean infestation (red) & loot saturation (gold)
            xs = [dx(d) for d in days_arr]
            inf = run1["dungeon_infest"]
            loot = run1["dungeon_loot"]
            yi = [y1 - 10 - max(0.0, min(1.0, (v - 0.6) / 1.2)) * (lane_h - 30) for v in inf]
            yl = [y1 - 10 - max(0.0, min(1.0, (v - 0.6) / 1.2)) * (lane_h - 30) for v in loot]
            _draw_polyline(draw, xs, yi, (176, 52, 48), width=2)
            _draw_polyline(draw, xs, yl, (186, 134, 34), width=2)
            s = run1["summary"]
            draw.text((x0 + 8, y0 + 5), f"Red: Mean Infestation   |   Gold: Loot Saturation   |   {s['dungeon_delves']} Delves, {s['dungeon_wipes']} Wipes, {s['dungeon_recoveries']} Relic Recoveries", fill=INK_MID, font=f_tiny)

        elif key == "ecology":
            xs = [dx(d) for d in days_arr]
            eco_cols = {
                "herb": (46, 134, 56),
                "fish": (42, 104, 174),
                "mineral": (110, 112, 122),
                "predators": (178, 52, 46),
                "grazers": (196, 132, 38),
            }
            for ek, ec in eco_cols.items():
                ys = [y1 - 10 - max(0.0, min(1.0, (v - 0.3) / 1.3)) * (lane_h - 30) for v in run1["eco"][ek]]
                _draw_polyline(draw, xs, ys, ec, width=2)
            lx = x0 + 8
            for ek, ec in eco_cols.items():
                draw.rectangle([lx, y0 + 6, lx + 10, y0 + 16], fill=ec)
                draw.text((lx + 14, y0 + 4), ek.title(), fill=INK_DARK, font=f_tiny)
                lx += 82

    # Bottom day axis
    by = top_y + len(lanes) * (lane_h + gap) + 4
    step = max(5, (days // 10 // 5) * 5 or 5)
    for d in range(0, days + 1, step):
        draw.text((dx(d) - 10, by), f"D{d}", fill=INK_MID, font=f_lbl)

    img.save(out_path)


def render_auctions_tavern_chart(runs: list[dict], out_path: Path, days: int = DEFAULT_DAYS) -> None:
    """Ensemble chart for Auction House & Tavern Records."""
    W, H = 1440, 780
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(20)
    f_sub = _load_font(12)
    f_h2 = _load_bold_font(14)
    f_lbl = _load_font(11)

    draw.text((20, 12), f"Auction House & Pinecrest Inn Records — {len(runs)} Independent {days}-Day Runs", fill=INK_DARK, font=f_title)
    draw.text((20, 38), "Faint lines = individual seeds, shaded band = p10–p90, bold line = ensemble mean", fill=INK_MID, font=f_sub)

    days_arr = runs[0]["days"]
    x_ticks = [int(round(days * f)) for f in (0.0, 0.25, 0.5, 0.75, 1.0)]

    def plot_ensemble(box, series_list, color, title, ymin, ymax, yfmt):
        x0, y0, x1, y1 = box
        draw.rectangle([x0 - 46, y0 - 28, x1 + 12, y1 + 26], fill=CARD_BG, outline=BORDER_COL, width=1)
        draw.text((x0 - 38, y0 - 22), title, fill=INK_DARK, font=f_h2)
        _draw_season_bands(draw, x0, y0, x1, y1, days)
        draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)

        arr = np.array(series_list, dtype=float)
        xs = [x0 + (x1 - x0) * (d / float(days)) for d in days_arr]

        def vy(v):
            frac = max(0.0, min(1.0, (v - ymin) / max(1e-6, ymax - ymin)))
            return y1 - frac * (y1 - y0)

        p10 = [vy(v) for v in np.percentile(arr, 10, axis=0)]
        p90 = [vy(v) for v in np.percentile(arr, 90, axis=0)]
        mean = [vy(v) for v in np.mean(arr, axis=0)]
        _draw_band(img, xs, p10, p90, color, alpha=50)
        draw2 = ImageDraw.Draw(img)
        faint = (min(255, color[0] + 90), min(255, color[1] + 90), min(255, color[2] + 90))
        for row in arr:
            _draw_polyline(draw2, xs, [vy(v) for v in row], faint, width=1)
        _draw_polyline(draw2, xs, mean, color, width=3)

        for frac in (0.0, 0.5, 1.0):
            val = ymin + frac * (ymax - ymin)
            ty = vy(val)
            draw2.text((x0 - 42, ty - 6), yfmt(val), fill=INK_MID, font=f_lbl)
        for d in x_ticks:
            tx = x0 + (x1 - x0) * (d / float(days))
            draw2.text((tx - 8, y1 + 5), f"D{d}", fill=INK_MID, font=f_lbl)

    # Top-left: Auction Record Price climb
    max_rec = max(max(r["auction_record_series"]) for r in runs)
    plot_ensemble(
        (68, 96, 700, 380),
        [r["auction_record_series"] for r in runs],
        (178, 114, 24),
        "Auction House Record Price Trajectory (copper)",
        0, max_rec * 1.05,
        lambda v: f"{int(v/1000)}k",
    )

    # Top-right: Active Auction Listings
    plot_ensemble(
        (788, 96, 1410, 380),
        [r["auction_active_series"] for r in runs],
        (124, 62, 152),
        "Active Auction House Listings Over Time",
        0, 22,
        lambda v: f"{int(v)}",
    )

    # Bottom-left: Tavern Darts Record Climb
    plot_ensemble(
        (68, 456, 700, 736),
        [r["darts_series"] for r in runs],
        (42, 104, 174),
        "Pinecrest Darts High-Score Record Climb (Start 75 -> Cap 120)",
        72, 122,
        lambda v: f"{int(v)}",
    )

    # Bottom-right: Tavern Poker Dice Streak Climb
    plot_ensemble(
        (788, 456, 1410, 736),
        [r["dice_series"] for r in runs],
        (196, 98, 28),
        "Pinecrest Poker Dice Win-Streak Record Climb (Start 2 -> Cap 9)",
        1.8, 9.2,
        lambda v: f"{v:.1f}",
    )

    img.save(out_path)


def render_weather_astral_ecology_chart(runs: list[dict], out_path: Path, days: int = DEFAULT_DAYS) -> None:
    """Ensemble chart for Weather Fronts, Rain Soak & Ecology Food Web."""
    W, H = 1440, 820
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(20)
    f_sub = _load_font(12)
    f_h2 = _load_bold_font(14)
    f_lbl = _load_font(11)

    draw.text((20, 12), f"Weather Fronts, Hydrology & Realm Ecology — {len(runs)} Independent {days}-Day Runs", fill=INK_DARK, font=f_title)
    draw.text((20, 38), "Mean active weather fronts by season, post-rain biome soak, and food-web guild pool levels (p10–p90 bands)", fill=INK_MID, font=f_sub)

    days_arr = runs[0]["days"]
    x_ticks = [int(round(days * f)) for f in (0.0, 0.25, 0.5, 0.75, 1.0)]

    # Top-left: Seasonal Weather Front prevalence (mean active fronts of each kind)
    x0, y0, x1, y1 = 68, 96, 700, 390
    draw.rectangle([x0 - 46, y0 - 28, x1 + 12, y1 + 26], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 - 38, y0 - 22), f"Mean Active Weather Fronts by Kind ({len(runs)}-Run Average)", fill=INK_DARK, font=f_h2)
    _draw_season_bands(draw, x0, y0, x1, y1, days)
    draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)
    xs = [x0 + (x1 - x0) * (d / float(days)) for d in days_arr]
    for fk, fc in FRONT_COLORS.items():
        arr = np.array([r["front_counts"][fk] for r in runs], dtype=float)
        mean = np.mean(arr, axis=0)
        kernel = np.ones(7) / 7.0
        sm = np.convolve(mean, kernel, mode="same")
        ys = [y1 - min(1.0, v / 1.8) * (y1 - y0) for v in sm]
        _draw_polyline(draw, xs, ys, fc, width=3)
    lx = x0 + 8
    for fk, fc in FRONT_COLORS.items():
        draw.rectangle([lx, y0 + 6, lx + 12, y0 + 16], fill=fc)
        draw.text((lx + 16, y0 + 4), fk.replace("_", " ").title(), fill=INK_DARK, font=f_lbl)
        lx += 116
    for v in (0.0, 0.9, 1.8):
        ty = y1 - (v / 1.8) * (y1 - y0)
        draw.text((x0 - 36, ty - 6), f"{v:.1f}", fill=INK_MID, font=f_lbl)
    for d in x_ticks:
        draw.text((x0 + (x1 - x0) * (d / float(days)) - 8, y1 + 5), f"D{d}", fill=INK_MID, font=f_lbl)

    # Top-right: Mean Biome Rain Soak
    x0, y0, x1, y1 = 788, 96, 1410, 390
    draw.rectangle([x0 - 46, y0 - 28, x1 + 12, y1 + 26], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 - 38, y0 - 22), "Average Biome Rain Soak (Feeds Herb Flushes)", fill=INK_DARK, font=f_h2)
    _draw_season_bands(draw, x0, y0, x1, y1, days)
    draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)
    xs = [x0 + (x1 - x0) * (d / float(days)) for d in days_arr]
    arr = np.array([r["rain_soak"] for r in runs], dtype=float)
    def vy_s(v):
        return y1 - max(0.0, min(1.0, v / 0.55)) * (y1 - y0)
    _draw_band(img, xs, [vy_s(v) for v in np.percentile(arr, 10, axis=0)], [vy_s(v) for v in np.percentile(arr, 90, axis=0)], (44, 114, 182), alpha=55)
    draw = ImageDraw.Draw(img)
    _draw_polyline(draw, xs, [vy_s(v) for v in np.mean(arr, axis=0)], (36, 98, 168), width=3)
    for v in (0.0, 0.25, 0.50):
        draw.text((x0 - 38, vy_s(v) - 6), f"{v:.2f}", fill=INK_MID, font=f_lbl)
    for d in x_ticks:
        draw.text((x0 + (x1 - x0) * (d / float(days)) - 8, y1 + 5), f"D{d}", fill=INK_MID, font=f_lbl)

    # Bottom full-width: Ecology Guild Pools (Herb, Fish, Mineral, Predators, Grazers, Small Game)
    x0, y0, x1, y1 = 68, 466, 1410, 770
    draw.rectangle([x0 - 46, y0 - 28, x1 + 12, y1 + 26], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 - 38, y0 - 22), f"Realm Ecology Guild Pools Across the 4 Seasons ({len(runs)}-Run Mean + p10–p90 Bands)", fill=INK_DARK, font=f_h2)
    _draw_season_bands(draw, x0, y0, x1, y1, days)
    draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)
    xs = [x0 + (x1 - x0) * (d / float(days)) for d in days_arr]
    def vy_e(v):
        return y1 - max(0.0, min(1.0, (v - 0.4) / 1.1)) * (y1 - y0)
    # 1.0 baseline
    by = vy_e(1.0)
    for gx in range(x0, x1, 10):
        draw.line([(gx, by), (min(gx + 5, x1), by)], fill=INK_LIGHT, width=1)

    eco_cols = {
        "herb": (42, 134, 54),
        "fish": (38, 104, 174),
        "mineral": (108, 110, 120),
        "predators": (178, 48, 44),
        "grazers": (196, 124, 34),
        "small_game": (132, 72, 158),
    }
    for ek, ec in eco_cols.items():
        arr = np.array([r["eco"][ek] for r in runs], dtype=float)
        _draw_band(img, xs, [vy_e(v) for v in np.percentile(arr, 10, axis=0)], [vy_e(v) for v in np.percentile(arr, 90, axis=0)], ec, alpha=28)
    draw = ImageDraw.Draw(img)
    for ek, ec in eco_cols.items():
        arr = np.array([r["eco"][ek] for r in runs], dtype=float)
        _draw_polyline(draw, xs, [vy_e(v) for v in np.mean(arr, axis=0)], ec, width=3)
    lx = x0 + 10
    for ek, ec in eco_cols.items():
        draw.rectangle([lx, y0 + 8, lx + 12, y0 + 18], fill=ec)
        draw.text((lx + 16, y0 + 6), ek.replace("_", " ").title(), fill=INK_DARK, font=f_lbl)
        lx += 116
    for v in (0.5, 1.0, 1.4):
        draw.text((x0 - 38, vy_e(v) - 6), f"{v:.1f}x", fill=INK_MID, font=f_lbl)
    for d in x_ticks:
        draw.text((x0 + (x1 - x0) * (d / float(days)) - 8, y1 + 5), f"D{d}", fill=INK_MID, font=f_lbl)

    img.save(out_path)


def render_guilds_dungeons_bosses_chart(runs: list[dict], out_path: Path) -> None:
    """Ensemble chart (16 runs) for Guild Moots, Living Dungeons & Ogre Warlord Campaigns."""
    W, H = 1440, 800
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(20)
    f_sub = _load_font(12)
    f_h2 = _load_bold_font(14)
    f_lbl = _load_font(11)

    total_moots = sum(len(r["summary"]["moot_winners"]) for r in runs)
    total_we = sum(len(r["summary"]["we_campaigns"]) for r in runs)
    draw.text((20, 12), f"Guild Moots, Living Dungeons & Ogre Warlord — {len(runs)} Independent 1-Year Runs", fill=INK_DARK, font=f_title)
    draw.text((20, 38), f"Aggregated across {total_moots} Guild Moots, {sum(r['summary']['dungeon_delves'] for r in runs):,} Dungeon Delves, and {total_we} Ogre Warlord Campaigns", fill=INK_MID, font=f_sub)

    # Top-left: Guild Moot Title Share (horizontal bar chart)
    x0, y0, x1, y1 = 28, 72, 700, 396
    draw.rectangle([x0, y0, x1, y1], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 + 12, y0 + 10), f"Guild Moot Championships Won (Out of {total_moots} Moots)", fill=INK_DARK, font=f_h2)
    g_titles = Counter()
    g_renown = Counter()
    for r in runs:
        for gid, info in r["summary"]["guilds"].items():
            g_titles[gid] += info["titles"]
            g_renown[gid] += info["renown"]
    ordered_g = sorted(GUILD_COLORS.keys(), key=lambda g: g_titles[g], reverse=True)
    max_t = max(1, max(g_titles.values()))
    for i, gid in enumerate(ordered_g):
        by = y0 + 46 + i * 44
        bx0 = x0 + 140
        bw = int((x1 - bx0 - 165) * (g_titles[gid] / max_t))
        draw.text((x0 + 14, by + 6), gid.title(), fill=INK_DARK, font=f_lbl)
        draw.rectangle([bx0, by, bx0 + max(2, bw), by + 26], fill=GUILD_COLORS[gid], outline=INK_DARK, width=1)
        pct = 100.0 * g_titles[gid] / max(1, total_moots)
        avg_r = g_renown[gid] / len(runs)
        draw.text((bx0 + bw + 8, by + 6), f"{g_titles[gid]} ({pct:.1f}%) | avg {avg_r:.1f}r", fill=INK_MID, font=f_lbl)

    # Top-right: Ogre Warlord Outcomes across 16 runs (stacked bar per outcome + summary)
    x0, y0, x1, y1 = 724, 72, 1412, 396
    draw.rectangle([x0, y0, x1, y1], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 + 12, y0 + 10), f"Ogre Warlord Campaign Outcomes ({total_we} Campaigns)", fill=INK_DARK, font=f_h2)
    we_tot = Counter()
    for r in runs:
        for k, v in r["summary"]["we_outcomes"].items():
            we_tot[k] += v
    cats = [
        ("victory", "Party Victory", (46, 138, 62)),
        ("wipe", "Party Wipe", (184, 48, 44)),
        ("unanswered", "Unanswered Call", (134, 126, 116)),
    ]
    max_we = max(1, max(we_tot.values()))
    for i, (ck, clbl, cc) in enumerate(cats):
        by = y0 + 52 + i * 54
        bx0 = x0 + 145
        bw = int((x1 - bx0 - 110) * (we_tot[ck] / max_we))
        draw.text((x0 + 14, by + 8), clbl, fill=INK_DARK, font=f_lbl)
        draw.rectangle([bx0, by, bx0 + max(2, bw), by + 32], fill=cc, outline=INK_DARK, width=1)
        pct = 100.0 * we_tot[ck] / max(1, total_we)
        draw.text((bx0 + bw + 8, by + 8), f"{we_tot[ck]} ({pct:.1f}%)", fill=INK_MID, font=f_lbl)
    avg_bm = np.mean([r["summary"]["bm_nights"] for r in runs])
    avg_pk = np.mean([r["summary"]["bm_packs"] for r in runs])
    avg_cj = np.mean([r["summary"]["conjunctions"] for r in runs])
    draw.text((x0 + 14, y0 + 236), f"Blood Moons / Year:  avg {avg_bm:.1f} nights, {avg_pk:.1f} undead packs rolled", fill=(156, 28, 38), font=f_lbl)
    draw.text((x0 + 14, y0 + 260), f"Astral Conjunctions / Year:  avg {avg_cj:.1f} alignments (18h each)", fill=(96, 48, 168), font=f_lbl)
    avg_au = np.mean([r["summary"]["auction_sales"] for r in runs])
    p_win = sum(r["summary"]["auction_patron_wins"] for r in runs)
    e_win = sum(r["summary"]["auction_explorer_wins"] for r in runs)
    draw.text((x0 + 14, y0 + 284), f"Auction Sales / Year:  avg {avg_au:.0f} closed lots ({100*p_win/max(1,p_win+e_win):.1f}% Patrons vs {100*e_win/max(1,p_win+e_win):.1f}% Explorers)", fill=INK_MID, font=f_lbl)

    # Bottom: Living Dungeon outcomes by dungeon (stacked Cleared / Retreated / Wiped)
    x0, y0, x1, y1 = 28, 420, 1412, 774
    draw.rectangle([x0, y0, x1, y1], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 + 12, y0 + 10), "Living Dungeons — Delve Outcomes Across All 10 Dungeons (16-Year Aggregate)", fill=INK_DARK, font=f_h2)
    d_agg: dict[str, Counter] = defaultdict(Counter)
    for r in runs:
        for did, cnts in r["summary"]["dungeon_by_id"].items():
            for ok, ov in cnts.items():
                d_agg[did][ok] += ov
    d_order = [
        "sun_tomb", "echoing_caverns", "smugglers_grotto", "the_ossuary",
        "forsaken_chapel", "shattered_keep", "desecrated_fane", "astral_realm", "crownwatch_catacombs", "cinder_city"
    ]
    d_order = [d for d in d_order if d in d_agg] + [d for d in d_agg if d not in d_order]
    max_d = max(1, max(sum(d_agg[d].values()) for d in d_order))
    col_clr, col_ret, col_wip = (52, 138, 68), (206, 152, 44), (182, 48, 44)
    # Legend
    draw.rectangle([x0 + 620, y0 + 12, x0 + 634, y0 + 24], fill=col_clr); draw.text((x0 + 638, y0 + 10), "Cleared", fill=INK_DARK, font=f_lbl)
    draw.rectangle([x0 + 710, y0 + 12, x0 + 724, y0 + 24], fill=col_ret); draw.text((x0 + 728, y0 + 10), "Retreated", fill=INK_DARK, font=f_lbl)
    draw.rectangle([x0 + 812, y0 + 12, x0 + 826, y0 + 24], fill=col_wip); draw.text((x0 + 830, y0 + 10), "Wiped (Drops Lost Relic)", fill=INK_DARK, font=f_lbl)

    for i, did in enumerate(d_order):
        by = y0 + 44 + i * 30
        bx0 = x0 + 185
        bar_max = x1 - bx0 - 190
        c_clr = d_agg[did].get("cleared", 0)
        c_ret = d_agg[did].get("retreated", 0)
        c_wip = d_agg[did].get("wiped", 0)
        tot = max(1, c_clr + c_ret + c_wip)
        w_clr = int(bar_max * (c_clr / max_d))
        w_ret = int(bar_max * (c_ret / max_d))
        w_wip = int(bar_max * (c_wip / max_d))
        draw.text((x0 + 16, by + 4), did.replace("_", " ").title(), fill=INK_DARK, font=f_lbl)
        cx = bx0
        if w_clr > 0:
            draw.rectangle([cx, by, cx + w_clr, by + 22], fill=col_clr); cx += w_clr
        if w_ret > 0:
            draw.rectangle([cx, by, cx + w_ret, by + 22], fill=col_ret); cx += w_ret
        if w_wip > 0:
            draw.rectangle([cx, by, cx + w_wip, by + 22], fill=col_wip); cx += w_wip
        draw.rectangle([bx0, by, cx, by + 22], outline=INK_DARK, width=1)
        draw.text((cx + 8, by + 4), f"{tot} delves ({100*c_clr/tot:.0f}% clr / {100*c_wip/tot:.0f}% wipe)", fill=INK_MID, font=f_lbl)

    img.save(out_path)


def _season_for_day(day: float) -> str:
    return ("Spring", "Summer", "Autumn", "Winter")[int(day // 25) % 4]


def render_markdown_report(runs: list[dict], days: int, out_dir: Path, elapsed_s: float) -> Path:
    """Generate a self-contained Markdown report embedding the 4 charts & timelines."""
    n = len(runs)
    r0 = runs[0]
    seed0 = r0.get("seed", 1)
    tl = r0.get("timeline", {})

    avg_sales = float(np.mean([r["summary"]["auction_sales"] for r in runs]))
    p_wins = sum(r["summary"]["auction_patron_wins"] for r in runs)
    e_wins = sum(r["summary"]["auction_explorer_wins"] for r in runs)
    tot_pe = max(1, p_wins + e_wins)
    ratios = [r["summary"]["auction_mean_ratio"] for r in runs if r["summary"]["auction_mean_ratio"] > 0]
    p90s = [r["summary"]["auction_p90_ratio"] for r in runs if r["summary"]["auction_p90_ratio"] > 0]
    recs = [r["summary"]["auction_record_price"] for r in runs]

    darts_cap_hits = sum(1 for r in runs if r["summary"]["darts_final"] >= 120)
    dice_cap_hits = sum(1 for r in runs if r["summary"]["dice_final"] >= 9)
    avg_rounds = float(np.mean([r["summary"]["tavern_rounds_bought"] for r in runs]))
    avg_tabs = float(np.mean([r["summary"]["tavern_bust_notices"] for r in runs]))
    avg_pawns = float(np.mean([r["summary"]["tavern_bust_pawns"] for r in runs]))

    avg_conj = float(np.mean([r["summary"]["conjunctions"] for r in runs]))
    avg_bm_nights = float(np.mean([r["summary"]["bm_nights"] for r in runs]))
    avg_bm_packs = float(np.mean([r["summary"]["bm_packs"] for r in runs]))

    g_titles: Counter = Counter()
    g_renown: Counter = Counter()
    for r in runs:
        for gid, info in r["summary"]["guilds"].items():
            g_titles[gid] += info["titles"]
            g_renown[gid] += info["renown"]
    total_moots = max(1, sum(g_titles.values()))
    ordered_guilds = sorted(GUILD_COLORS.keys(), key=lambda g: g_titles[g], reverse=True)

    d_agg: dict[str, Counter] = defaultdict(Counter)
    for r in runs:
        for did, cnts in r["summary"]["dungeon_by_id"].items():
            for ok, ov in cnts.items():
                d_agg[did][ok] += ov
    total_delves = sum(sum(c.values()) for c in d_agg.values())

    we_tot: Counter = Counter()
    for r in runs:
        for k, v in r["summary"]["we_outcomes"].items():
            we_tot[k] += v
    total_we = max(1, sum(we_tot.values()))

    lines: list[str] = [
        f"# Emergent Systems Simulation Report ({n} Runs × {days} Days)",
        "",
        f"Generated headlessly in **{elapsed_s:.1f}s** using `mesa-adventure`'s production "
        f"`WorldHistory` + `EmergenceManager.tick_game_hours(1.0)` + `BloodMoonSim.update` pipeline "
        f"({days * HOURS_PER_DAY:,} game hours per run).",
        "",
        "---",
        "",
        f"## Master Timeline — All 8 Systems in Lockstep (Seed {seed0}, Days 0–{days})",
        "",
        "![Emergent Systems Master Timeline](timeline_master_year1.png)",
        "",
        "---",
        "",
        "## 1. Auction House & Pinecrest Inn Records",
        "",
        "![Auction House & Pinecrest Inn Records](sim_auctions_tavern.png)",
        "",
        f"- **Auction Volume:** avg **{avg_sales:.1f}** closed sales/run "
        f"(**{100 * p_wins / tot_pe:.1f}%** Patrons vs. **{100 * e_wins / tot_pe:.1f}%** Explorers)",
        f"- **Price Discipline:** mean **{np.mean(ratios) if ratios else 0:.2f}×** fair value "
        f"(p90 **{np.mean(p90s) if p90s else 0:.2f}×**); record sales ranged "
        f"**{min(recs):,}c – {max(recs):,}c** (mean **{int(np.mean(recs)):,}c**)",
        f"- **Tavern Records:** **{darts_cap_hits}/{n}** runs hit the 120-pt Darts cap; "
        f"**{dice_cap_hits}/{n}** runs hit the 9-win Poker Dice cap",
        f"- **Tavern Activity:** avg **{avg_rounds:.1f}** rounds bought, **{avg_tabs:.1f}** tab notices, "
        f"**{avg_pawns:.1f}** pawned keepsakes per run",
        "",
        f"### Seed {seed0} — Auction House Record Breaks",
        "| Day | Season | Buyer | Item | Price |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for ev in tl.get("auction_records", []):
        lines.append(
            f"| **D{ev['day']:.2f}** | {_season_for_day(ev['day'])} | `{ev.get('to', '?')}` "
            f"| {ev.get('name', '?')} ({ev.get('rarity', '')}) | **{ev.get('price', 0):,}c** |"
        )

    lines += [
        "",
        f"### Seed {seed0} — Tavern Record Progression",
        "| Day | Season | Game | Event |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for ev in sorted(tl.get("tavern_records", []), key=lambda x: x["day"]):
        game = ev.get("game", "?")
        unit = "pts" if game == "Darts" else "win streak"
        lines.append(
            f"| **D{ev['day']:.2f}** | {_season_for_day(ev['day'])} | {game} "
            f"| {ev.get('holder', '?')} sets **{ev.get('value', '?')} {unit}** |"
        )

    lines += [
        "",
        "---",
        "",
        "## 2. Weather Fronts, Astral Tides, Blood Moons & Realm Ecology",
        "",
        "![Weather Fronts, Hydrology & Realm Ecology](sim_weather_astral_ecology.png)",
        "",
        f"- **Astral Conjunctions:** avg **{avg_conj:.1f}** rare alignments/run (18h each)",
        f"- **Blood Moons:** avg **{avg_bm_nights:.1f}** red nights/run rolling **{avg_bm_packs:.1f}** undead packs/run",
        "",
        f"### Seed {seed0} — Astral Conjunctions & Blood Moons",
        "| Day | Season | Type | Event |",
        "| :--- | :--- | :--- | :--- |",
    ]
    sky_evs = sorted(
        [(e["day"], "Conjunction", f"**{e.get('conjunction', '?')}** ({e.get('tide', '')} tide, {e.get('lunar', '')})") for e in tl.get("astral", [])]
        + [(e["day"], "Blood Moon", f"**Blood Moon** — {e.get('packs', 0)} undead packs rolled") for e in tl.get("blood_moon", [])],
        key=lambda x: x[0],
    )
    for day, kind, desc in sky_evs:
        lines.append(f"| **D{day:.2f}** | {_season_for_day(day)} | {kind} | {desc} |")

    lines += [
        "",
        "---",
        "",
        "## 3. Guild Moots, Living Dungeons & Ogre Warlord Campaigns",
        "",
        "![Guild Moots, Living Dungeons & Ogre Warlord Campaigns](sim_guilds_dungeons_bosses.png)",
        "",
        f"### Guild Championship Distribution ({total_moots} Moots Across {n} Runs)",
        "| Guild | Titles | Share | Avg Renown |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for gid in ordered_guilds:
        t = g_titles[gid]
        lines.append(f"| **{gid.title()}** | {t} | {100 * t / total_moots:.1f}% | {g_renown[gid] / n:.1f} |")

    lines += [
        "",
        f"### Living Dungeons ({total_delves:,} Total Delves Across {n} Runs)",
        "| Dungeon | Delves | Cleared | Retreated | Wiped |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for did, cnts in sorted(d_agg.items(), key=lambda kv: kv[1].get("cleared", 0) / max(1, sum(kv[1].values())), reverse=True):
        tot = max(1, sum(cnts.values()))
        c, rt, w = cnts.get("cleared", 0), cnts.get("retreated", 0), cnts.get("wiped", 0)
        lines.append(
            f"| **{did.replace('_', ' ').title()}** | {tot} | {100 * c / tot:.0f}% | {100 * rt / tot:.0f}% | {100 * w / tot:.0f}% |"
        )

    lines += [
        "",
        f"### Ogre Warlord Campaigns ({total_we} Total Across {n} Runs)",
        f"- **Party Victory:** {we_tot.get('victory', 0)} ({100 * we_tot.get('victory', 0) / total_we:.1f}%)",
        f"- **Party Wipe:** {we_tot.get('wipe', 0)} ({100 * we_tot.get('wipe', 0) / total_we:.1f}%)",
        f"- **Unanswered:** {we_tot.get('unanswered', 0)} ({100 * we_tot.get('unanswered', 0) / total_we:.1f}%)",
        "",
        f"#### Seed {seed0} — Ogre Warlord Campaigns",
        "| Day | Season | Outcome | Details |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for ev in tl.get("world_events", []):
        out = str(ev.get("outcome", "?")).upper()
        leader = ev.get("leader") or "—"
        n_mem = ev.get("party_size", 0)
        pwr = ev.get("power", 0.0)
        detail = f"{leader} ({n_mem} wanderers, power {pwr:.2f})" if n_mem else "0 volunteers"
        lines.append(f"| **D{ev['day']:.2f}** | {_season_for_day(ev['day'])} | **{out}** | {detail} |")

    report_path = out_dir / "emergent_systems_year_timeline.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Run headless multi-system emergent simulations for mesa-adventure and render charts + Markdown report."
    )
    ap.add_argument("--runs", type=int, default=DEFAULT_RUNS, help=f"Number of independent seeded runs (default: {DEFAULT_RUNS})")
    ap.add_argument("--days", type=int, default=DEFAULT_DAYS, help=f"Game days per run (default: {DEFAULT_DAYS}, 1 year = 100)")
    ap.add_argument("--seed-start", type=int, default=1, help="Starting RNG seed (default: 1)")
    ap.add_argument("--workers", type=int, default=0, help="Worker processes (0 = auto)")
    ap.add_argument("--repo-root", type=Path, default=DEFAULT_REPO_ROOT, help=f"Path to mesa-adventure repo (default: {DEFAULT_REPO_ROOT})")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help=f"Output directory for charts, JSON & report (default: {DEFAULT_OUT_DIR})")
    return ap.parse_args()


def main() -> None:
    args = parse_args()
    out_dir: Path = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    repo_root = str(args.repo_root.resolve())

    t0 = time.time()
    seeds = list(range(args.seed_start, args.seed_start + args.runs))
    tasks = [(seed, args.days, idx == 0, repo_root) for idx, seed in enumerate(seeds)]
    workers = args.workers if args.workers > 0 else min(os.cpu_count() or 4, args.runs)
    print(f"Running {args.runs} independent {args.days}-day emergent simulations across {workers} workers...")
    with ProcessPoolExecutor(max_workers=workers) as ex:
        runs = list(ex.map(_run_one, tasks))
    elapsed = time.time() - t0
    print(f"Simulations finished in {elapsed:.1f}s")

    out_json = out_dir / "emergent_sim_summary.json"
    compact = {
        "n_runs": args.runs,
        "days": args.days,
        "seed_start": args.seed_start,
        "elapsed_s": round(elapsed, 2),
        "seed1_timeline": runs[0]["timeline"],
        "summaries": [r["summary"] for r in runs],
    }
    out_json.write_text(json.dumps(compact, indent=2), encoding="utf-8")

    render_master_timeline(runs[0], out_dir / "timeline_master_year1.png", days=args.days)
    render_auctions_tavern_chart(runs, out_dir / "sim_auctions_tavern.png", days=args.days)
    render_weather_astral_ecology_chart(runs, out_dir / "sim_weather_astral_ecology.png", days=args.days)
    render_guilds_dungeons_bosses_chart(runs, out_dir / "sim_guilds_dungeons_bosses.png")
    report_path = render_markdown_report(runs, args.days, out_dir, elapsed)

    print("Outputs written to:", out_dir)
    print("  Report:", report_path)
    print("  JSON:  ", out_json)


if __name__ == "__main__":
    main()
