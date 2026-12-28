"""Headless "Live Realm" prototype: advance a persistent spectator world and publish what happens in it.

No Ursina or Panda3D. The world is the game's own `EmergenceManager`, `WorldHistory` and `MMOSimulator`, saved to
`out/state.json` between runs; `out/feed.json` is what `wiki/realm.html` shows. Online, the hourly
`.github/workflows/live-realm.yml` job runs this and keeps `out/` on the `realm-data` branch.

Usage (from the repo root):
    .venv\\Scripts\\python.exe tools\\live_realm\\run_realm.py --serve     # tick and view at http://127.0.0.1:8765
    .venv\\Scripts\\python.exe tools\\live_realm\\run_realm.py             # catch up to now, once, and exit
    .venv\\Scripts\\python.exe tools\\live_realm\\run_realm.py --hours 240 # advance exactly 240 game hours
"""
from __future__ import annotations

import argparse
import functools
import json
import random
import re
import shutil
import sys
import threading
import time
from dataclasses import asdict
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from assets.npcs.mmo_sim import MMOSimulator  # noqa: E402
from core.currency import format_copper  # noqa: E402
from core.emergence import EmergenceManager  # noqa: E402
from core.guilds import GUILD_SPECS  # noqa: E402
from core.history import HISTORY_CATEGORIES, PRICE_GROUPS, HistoryEntry, WorldHistory, format_hour_hm  # noqa: E402
from world.overworld_data import BIOME_DISPLAY_NAMES, WorldData, dominant_biome  # noqa: E402

STATE_VERSION = 1
SEED = 7
# Same pace as the game's LIVE clock: 0.015 game hours per real second.
GAME_HOURS_PER_REAL_HOUR = 54.0
WARMUP_HOURS = 24 * 30
MAX_CATCH_UP_HOURS = 24 * 90
MAX_CHAT = 120
BACKUPS_KEPT = 7  # one saved state per real day
CHAT_MEMORY = 40  # a line is skipped while its wording is among this many recent ones
VIRTUAL_CHAT_EVERY = 3  # background explorers are repetitive, so they speak less often
MAX_FEED_ENTRIES = 80
TREND_MARK = {1: "(+)", 0: "(=)", -1: "(-)"}  # as in `ui/history_book_ui.py`, which needs Ursina to import


def _rngs(obj: object, path: str, seen: set[int], depth: int = 0):
    """Yield `(path, Random)` for every generator reachable from a simulation object."""
    if isinstance(obj, random.Random):
        yield path, obj
        return
    if depth > 3 or id(obj) in seen or not type(obj).__module__.startswith(("core.", "assets.")):
        return
    seen.add(id(obj))
    for name, value in getattr(obj, "__dict__", {}).items():
        yield from _rngs(value, f"{path}.{name}", seen, depth + 1)


class Realm:
    def __init__(self) -> None:
        self.history = WorldHistory()
        self.emergence = EmergenceManager(seed=SEED)
        self.emergence.history = self.history
        self.mmo = MMOSimulator(WorldData(), seed=SEED)
        self.mmo.emergence = self.emergence
        self.chat: list[dict] = []
        self.recent: list[str] = []
        self.hours_run = 0
        self.pending_hours = 0.0
        self.updated_at = 0.0

    def _all_rngs(self) -> dict[str, random.Random]:
        seen: set[int] = set()
        return {**dict(_rngs(self.emergence, "emergence", seen)), "mmo": self.mmo.rng}

    # --- simulation -----------------------------------------------------------------------------------------
    def _say(self, who: str, where: str, text: str) -> None:
        wording = re.sub(r"\d+", "#", text.lower())
        if wording in self.recent:
            return
        self.recent = (self.recent + [wording])[-CHAT_MEMORY:]
        cal = self.history.calendar
        self.chat.append({"day": cal.day, "year": cal.year, "time": format_hour_hm(cal.hour),
                          "who": who, "where": where, "text": text})
        del self.chat[:-MAX_CHAT]

    def step(self) -> None:
        """Advance one game hour, in the same order as the game loop."""
        self.history.advance_hours(1.0)
        hour = self.history.calendar.hour
        self.emergence.tick_game_hours(1.0)
        self.emergence.blood_moon.update(hour, 1.0)
        self.emergence.item_market.auction.pop_events()  # nobody is playing, so nobody gets toasts
        self.hours_run += 1

        rng = self.mmo.rng
        speaker = rng.choice(self.mmo.players)
        phase = "Day" if 6.0 <= hour < 19.0 else "Night"
        line, _ = self.mmo._generate_explorer_chat(speaker, phase)
        self._say(speaker.profile.handle, BIOME_DISPLAY_NAMES[dominant_biome(speaker.x, speaker.z)].title(), line)

        pool = self.emergence.virtual_explorers
        if pool.pending_chats and self.hours_run % VIRTUAL_CHAT_EVERY == 0:
            cand = rng.choice(pool.pending_chats)
            self._say(cand.handle, cand.biome_pretty, cand.text)
        pool.pending_chats.clear()

    def advance(self, hours: int) -> None:
        for _ in range(hours):
            self.step()

    def catch_up(self, rate: float) -> int:
        now = time.time()
        self.pending_hours += max(0.0, now - self.updated_at) / 3600.0 * rate
        self.pending_hours = min(self.pending_hours, MAX_CATCH_UP_HOURS)
        whole = int(self.pending_hours)
        self.advance(whole)
        self.pending_hours -= whole
        self.updated_at = now
        return whole

    # --- persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        h = self.history
        return {
            "version": STATE_VERSION,
            "emergence": self.emergence.to_dict(),
            "history": {**h.to_dict(), "entries": [asdict(e) for e in h.entries],
                        "major": [asdict(e) for e in h.major], "prices": h.price_series,
                        "price_accum": h._price_accum},
            "rng": {k: r.getstate() for k, r in self._all_rngs().items()},
            "chat": self.chat,
            "recent": self.recent,
            "idle_recent": self.mmo._recent_idle,
            "hours_run": self.hours_run,
            "pending_hours": self.pending_hours,
            "updated_at": self.updated_at,
        }

    def load_dict(self, data: dict) -> None:
        if data.get("version") != STATE_VERSION:
            raise SystemExit("state.json was written by a different prototype version; rerun with --fresh")
        saved = data["history"]
        self.history.load_dict(saved)
        self.history.entries = [HistoryEntry(**e) for e in saved["entries"]]
        self.history.major = [HistoryEntry(**e) for e in saved["major"]]
        # Saves can predate a good, so start from the current groups.
        self.history.price_series = {g: saved["prices"].get(g, []) for g in PRICE_GROUPS}
        self.history._price_accum = saved["price_accum"]
        self.emergence.load_dict(data["emergence"])
        rngs = self._all_rngs()  # after load_dict, which can rebuild generators
        for key, (version, internal, gauss) in data["rng"].items():
            if key in rngs:
                rngs[key].setstate((version, tuple(internal), gauss))
        self.chat = data["chat"]
        self.recent = data["recent"]
        self.mmo._recent_idle = data["idle_recent"]
        self.hours_run = data["hours_run"]
        self.pending_hours = data["pending_hours"]
        self.updated_at = data["updated_at"]

    # --- output ---------------------------------------------------------------------------------------------
    def _entries(self, category: str) -> list[dict]:
        """The newest Chronicle entries of one category, newest first."""
        return [{"day": e.day, "year": e.year, "time": format_hour_hm(e.hour), "category": e.category, "text": e.text}
                for e in self.history.filtered(category)[::-1][:MAX_FEED_ENTRIES]]

    def _treasures(self) -> dict:
        """The Treasure Ledger as the library book shows it: the twenty dearest pieces."""
        im = self.emergence.item_market
        on_block = im.auction.lot_uids()
        lots = []
        for lot in im.top_lots(20):
            mods = ", ".join(lot.tags) if lot.tags else "no enchantments"
            sales = f"{lot.trades} sale{'s' if lot.trades != 1 else ''}"
            lots.append({"name": lot.name, "rarity": lot.rarity, "value": format_copper(int(lot.value)),
                         "trend": TREND_MARK[lot.trend], "on_block": lot.uid in on_block,
                         "detail": f"{mods}; {im.status_clause(lot)}, {sales}"})
        return {"fashion": im.current_fashion(), "lots": lots}

    def feed(self, rate: float) -> dict:
        em, cal = self.emergence, self.history.calendar
        guilds = em.guilds.to_dict()
        records = em.records.to_dict()
        return {
            "generated_at": self.updated_at,
            "hours_per_real_hour": rate,
            "date": {"year": cal.year, "day": cal.day, "time": format_hour_hm(cal.hour), "season": cal.season},
            "days_run": self.hours_run // 24,
            "prices": self.history.price_series,
            "chat": self.chat[::-1],
            "categories": {c: self._entries(c) for c in HISTORY_CATEGORIES if c not in ("all", "gathering")},
            "treasures": self._treasures(),
            "guilds": sorted(([g.name, int(guilds["st"][g.guild_id][1])] for g in GUILD_SPECS),
                             key=lambda row: -row[1]),
            "moots": int(guilds.get("moot", 0)),
            "deeds": sorted(([k, round(v)] for k, v in guilds.get("nd", {}).items()), key=lambda row: -row[1])[:8],
            "tavern": [[f"Best darts score · {records['darts_holder']}", records["darts_best_score"]],
                       [f"Longest dice streak · {records['dice_holder']}", records["dice_best_streak"]]],
        }


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def _back_up(out: Path) -> None:
    """Copy the previous save aside once a day (UTC), keeping the newest `BACKUPS_KEPT`."""
    state = out / "state.json"
    if not state.exists():
        return
    folder = out / "backups"
    folder.mkdir(exist_ok=True)
    today = folder / f"state-{time.strftime('%Y-%m-%d', time.gmtime())}.json"
    if not today.exists():
        shutil.copyfile(state, today)
    for old in sorted(folder.glob("state-*.json"))[:-BACKUPS_KEPT]:
        old.unlink()


def load_realm(out: Path, fresh: bool = False) -> Realm:
    realm = Realm()
    state = out / "state.json"
    if state.exists() and not fresh:
        realm.load_dict(json.loads(state.read_text(encoding="utf-8")))
    else:
        realm.advance(WARMUP_HOURS)  # so a new realm already has something to show
        realm.updated_at = time.time()
    return realm


def save_realm(realm: Realm, out: Path, rate: float) -> None:
    out.mkdir(parents=True, exist_ok=True)
    _back_up(out)
    _write_json(out / "state.json", realm.to_dict())
    _write_json(out / "feed.json", realm.feed(rate))


class _QuietHandler(SimpleHTTPRequestHandler):
    """Serves the wiki folder, with `/out/` mapped to the local realm's output."""

    def __init__(self, *args: object, out: Path, **kwargs: object) -> None:
        self.out = out
        super().__init__(*args, directory=str(REPO_ROOT / "wiki"), **kwargs)

    def translate_path(self, path: str) -> str:
        route = path.split("?", 1)[0]
        if route == "/":
            return str(REPO_ROOT / "wiki" / "realm.html")
        if route == "/out/feed.json":
            return str(self.out / "feed.json")
        return super().translate_path(path)

    def log_message(self, *args: object) -> None:
        pass

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--hours", type=int, help="advance this many game hours instead of catching up to now")
    ap.add_argument("--rate", type=float, default=GAME_HOURS_PER_REAL_HOUR, help="game hours per real hour")
    ap.add_argument("--fresh", action="store_true", help="discard the saved realm and start a new one")
    ap.add_argument("--serve", action="store_true", help="keep ticking and serve the viewer")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--interval", type=float, default=20.0, help="seconds between ticks with --serve")
    ap.add_argument("--out", type=Path, default=HERE / "out")
    args = ap.parse_args()

    realm = load_realm(args.out, args.fresh)
    if args.hours is None:
        ran = realm.catch_up(args.rate)
    else:
        ran = args.hours
        realm.advance(ran)
        realm.updated_at = time.time()
    save_realm(realm, args.out, args.rate)
    cal = realm.history.calendar
    print(f"Advanced {ran} game hours; realm is at {cal.format_short()} ({cal.season}).")
    if not args.serve:
        return

    handler = functools.partial(_QuietHandler, out=args.out)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Viewer: http://127.0.0.1:{args.port}  (Ctrl+C to stop)")
    try:
        while True:
            time.sleep(args.interval)
            if realm.catch_up(args.rate):
                save_realm(realm, args.out, args.rate)
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
