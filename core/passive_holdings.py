"""Passive income beyond the Auction House: trade charters, guild stakes, deposits, sponsorships and a kitchen contract.

Five standing investments the player sets up once and collects from later. They run on the hourly world
clock owned by `EmergenceManager` and follow the silence rule (Chronicle lines only, never a toast):

- **Trade Charters** (Captain Vane): shares in the six `core.caravans.CARAVAN_ROUTES`. Each weekly payday
  pays a dividend per share that falls as the route gets riskier (`FrontierOutpostsSim.caravan_risk_multiplier`,
  so friendly forts and chartered Outriders raise returns) and follows the route good's market index. Every
  week a charter convoy may be ambushed (risk-scaled crc32 roll) and pay only a quarter.
- **Guild Stakes** (Counting House): stakes in a `core.guilds.GUILD_SPECS` guild; dividends follow the guild's
  current rank, +25% for the Moot champion, +10% when the guild sponsors one of the player's chartered forts.
- **Counting House deposits**: coin held at the Crownwatch Counting House earns weekly interest whose rate
  follows the realm frontline (`FrontlineEffects.tier`): safe roads pay more than a frontier crisis.
- **Sponsored Explorers**: fund a named wanderer's kit for `SPONSOR_WEEKS`; each payday they send a cut of
  their takings plus a bonus for every new career milestone (`core.explorer_careers`) and Realm Deed.
- **Kitchen Contract** (Bramwell, per season): his kitchen hands harvest a ripe garden bed (selling the yield
  and replanting one herb) and net a ripe inn pond (selling ordinary fish; hybrids and shinies stay for the
  player), restocking the Inn Pantry. Prices rise when the pantry runs low.

Shares and stakes sell back at `SELLBACK_FRACTION`; deposits withdraw at face value; contract fees and
sponsorship fees are not refunded. All income lands in claimable ledgers (`pending`) collected through
`claim()`. Pure logic (no Ursina). Persisted under the `"holdings"` key of the emergence save.
"""
from __future__ import annotations

import zlib
from typing import Any

from core.caravans import CARAVAN_ROUTES, ROUTE_BY_ID
from core.explorer_roster import WANDERER_HANDLES
from core.guilds import GUILD_BY_ID, GUILD_SPECS
from core.season_lease import SEASON_HOURS, season_number

PAYOUT_PERIOD_HOURS: float = 168.0
SELLBACK_FRACTION: float = 0.80
MAX_HISTORY: int = 8

TRADE_SHARE_PRICE: int = 2000
TRADE_SHARE_MAX_PER_ROUTE: int = 3
TRADE_SHARE_BASE_DIVIDEND: int = 110     # per share per week on an average-risk route (~5%/week)
CONVOY_AMBUSH_BASE: float = 0.10         # x route risk multiplier, clamped to 3%..20%

GUILD_STAKE_PRICE: int = 1500
GUILD_STAKE_MAX: int = 4
GUILD_STAKE_BASE_DIVIDEND: int = 55
GUILD_RANK_FACTOR: tuple[float, ...] = (1.60, 1.25, 1.00, 0.80, 0.60, 0.50)
GUILD_CHAMPION_BONUS: float = 0.25
GUILD_FORT_SPONSOR_BONUS: float = 0.10

DEPOSIT_MAX: int = 50_000
DEPOSIT_WEEKLY_RATE: dict[str, float] = {
    "realm_secured": 0.015,
    "explorer_advantage": 0.012,
    "stalemate": 0.010,
    "raider_ascendancy": 0.006,
    "frontier_crisis": 0.003,
}

SPONSOR_FEE: int = 1000
SPONSOR_WEEKS: int = 4
SPONSOR_MAX: int = 2
SPONSOR_MILESTONE_BONUS: int = 175
SPONSOR_DEED_BONUS: float = 2.0

KITCHEN_FEE: int = 150                   # per 25-day season
HERB_SALE_COPPER: dict[str, int] = {"common": 14, "uncommon": 28, "rare": 55}
FISH_SALE_COPPER: dict[str, int] = {"common": 16, "uncommon": 30, "rare": 60, "epic": 90, "legendary": 120}

SOURCES: tuple[str, ...] = ("trade", "guild", "bank", "sponsor", "kitchen")
SOURCE_LABEL: dict[str, str] = {
    "trade": "Trade Charters",
    "guild": "Guild Stakes",
    "bank": "Counting House",
    "sponsor": "Sponsorships",
    "kitchen": "Kitchen Contract",
}


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _roll(text: str) -> float:
    return (_crc(text) % 10000) / 10000.0


def _milestones(careers: Any, handle: str) -> int:
    c = careers.careers.get(handle) if careers is not None and hasattr(careers, "careers") else None
    if c is None:
        return 0
    return int(c.world_boss_kills) + int(c.delves_cleared) + int(c.fish_records) + int(c.card_wins)


def _named_deeds(guilds: Any, handle: str) -> float:
    nd = getattr(guilds, "named_deeds", None)
    return float(nd.get(handle, 0.0)) if isinstance(nd, dict) else 0.0


def sponsor_base_cut(handle: str) -> int:
    """Weekly base cut a sponsored wanderer sends home (80..140c, stable per handle)."""
    return 80 + _crc(f"sponsor_base|{handle}") % 61


class PassiveHoldingsSim:
    """The player's standing investments and their claimable ledgers."""

    def __init__(self) -> None:
        self.trade_shares: dict[str, int] = {}
        self.guild_stakes: dict[str, int] = {}
        self.deposit: int = 0
        # handle -> {"h": hours left, "m": milestone snapshot, "d": named-deed snapshot}
        self.sponsorships: dict[str, dict[str, float]] = {}
        self.kitchen_season: int = -1           # season number paid for (-1 = no contract)
        self.pending: dict[str, int] = {s: 0 for s in SOURCES}
        self.lifetime: dict[str, int] = {s: 0 for s in SOURCES}
        self.payout_hours_left: float = PAYOUT_PERIOD_HOURS
        self.payday_serial: int = 0
        self.history: list[str] = []
        self._hour_accum: float = 0.0
        self._kitchen_accum: float = 0.0

    # --- helpers ------------------------------------------------------------------------------------------
    def _credit(self, source: str, amount: int) -> None:
        amt = max(0, int(amount))
        if amt <= 0:
            return
        self.pending[source] = self.pending.get(source, 0) + amt
        self.lifetime[source] = self.lifetime.get(source, 0) + amt

    def _note(self, line: str) -> None:
        self.history.append(line)
        if len(self.history) > MAX_HISTORY:
            self.history = self.history[-MAX_HISTORY:]

    def total_pending(self) -> int:
        return sum(max(0, int(v)) for v in self.pending.values())

    def has_any(self) -> bool:
        return bool(self.trade_shares or self.guild_stakes or self.deposit or self.sponsorships or self.kitchen_season >= 0)

    # --- estimates (UI) -----------------------------------------------------------------------------------
    @staticmethod
    def trade_dividend_per_share(route_id: str, frontier_outposts: Any = None, market: Any = None) -> int:
        route = ROUTE_BY_ID.get(route_id)
        if route is None:
            return 0
        risk = 1.0
        if frontier_outposts is not None and hasattr(frontier_outposts, "caravan_risk_multiplier"):
            risk = float(frontier_outposts.caravan_risk_multiplier(route_id))
        mkt = 1.0
        if market is not None and hasattr(market, "index"):
            try:
                mkt = max(0.80, min(1.25, float(market.index(route.good))))
            except (KeyError, TypeError, ValueError):
                mkt = 1.0
        return max(0, int(round(TRADE_SHARE_BASE_DIVIDEND * (1.35 - 0.5 * risk) * mkt)))

    @staticmethod
    def convoy_ambush_chance(route_id: str, frontier_outposts: Any = None) -> float:
        risk = 1.0
        if frontier_outposts is not None and hasattr(frontier_outposts, "caravan_risk_multiplier"):
            risk = float(frontier_outposts.caravan_risk_multiplier(route_id))
        return max(0.03, min(0.20, CONVOY_AMBUSH_BASE * risk))

    @staticmethod
    def guild_dividend_per_stake(guild_id: str, guilds: Any = None, frontier_outposts: Any = None) -> int:
        if guild_id not in GUILD_BY_ID:
            return 0
        rank = len(GUILD_SPECS) - 1
        champ = ""
        if guilds is not None and hasattr(guilds, "ranked_guilds"):
            ranked = [spec.guild_id for spec, _st in guilds.ranked_guilds()]
            if guild_id in ranked:
                rank = ranked.index(guild_id)
            champ = guilds.active_champion_guild() if hasattr(guilds, "active_champion_guild") else ""
        mult = GUILD_RANK_FACTOR[min(rank, len(GUILD_RANK_FACTOR) - 1)]
        if champ == guild_id:
            mult += GUILD_CHAMPION_BONUS
        if frontier_outposts is not None:
            hold = getattr(frontier_outposts, "holdings", None)
            for sid in (getattr(hold, "forts", None) or {}):
                st = frontier_outposts.states.get(sid)
                if st is not None and st.sponsor_guild == guild_id:
                    mult += GUILD_FORT_SPONSOR_BONUS
                    break
        return max(0, int(round(GUILD_STAKE_BASE_DIVIDEND * mult)))

    @staticmethod
    def deposit_rate(frontier_outposts: Any = None) -> float:
        tier = "stalemate"
        if frontier_outposts is not None and hasattr(frontier_outposts, "frontline_effects"):
            tier = frontier_outposts.frontline_effects().tier
        return DEPOSIT_WEEKLY_RATE.get(tier, 0.010)

    # --- player actions -----------------------------------------------------------------------------------
    def buy_trade_share(self, route_id: str, currency: Any) -> tuple[bool, str]:
        route = ROUTE_BY_ID.get(route_id)
        if route is None:
            return False, "Unknown trade route."
        if self.trade_shares.get(route_id, 0) >= TRADE_SHARE_MAX_PER_ROUTE:
            return False, f"Vane sells at most {TRADE_SHARE_MAX_PER_ROUTE} shares in the {route.name}."
        if not currency.spend(TRADE_SHARE_PRICE):
            return False, f"A share costs {TRADE_SHARE_PRICE}c."
        self.trade_shares[route_id] = self.trade_shares.get(route_id, 0) + 1
        self._note(f"Bought a share in the {route.name}.")
        return True, f"Bought a share in the {route.name} ({TRADE_SHARE_PRICE}c)."

    def sell_trade_share(self, route_id: str, currency: Any) -> tuple[bool, str]:
        route = ROUTE_BY_ID.get(route_id)
        if route is None or self.trade_shares.get(route_id, 0) <= 0:
            return False, "You hold no share in that route."
        self.trade_shares[route_id] -= 1
        if self.trade_shares[route_id] <= 0:
            del self.trade_shares[route_id]
        back = int(TRADE_SHARE_PRICE * SELLBACK_FRACTION)
        currency.add(back)
        self._note(f"Sold a share in the {route.name}.")
        return True, f"Sold a share in the {route.name} back to Vane for {back}c."

    def buy_guild_stake(self, guild_id: str, currency: Any) -> tuple[bool, str]:
        spec = GUILD_BY_ID.get(guild_id)
        if spec is None:
            return False, "Unknown guild."
        if self.guild_stakes.get(guild_id, 0) >= GUILD_STAKE_MAX:
            return False, f"The Counting House caps stakes in {spec.name} at {GUILD_STAKE_MAX}."
        if not currency.spend(GUILD_STAKE_PRICE):
            return False, f"A stake costs {GUILD_STAKE_PRICE}c."
        self.guild_stakes[guild_id] = self.guild_stakes.get(guild_id, 0) + 1
        self._note(f"Bought a stake in {spec.name}.")
        return True, f"Bought a stake in {spec.name} ({GUILD_STAKE_PRICE}c)."

    def sell_guild_stake(self, guild_id: str, currency: Any) -> tuple[bool, str]:
        spec = GUILD_BY_ID.get(guild_id)
        if spec is None or self.guild_stakes.get(guild_id, 0) <= 0:
            return False, "You hold no stake in that guild."
        self.guild_stakes[guild_id] -= 1
        if self.guild_stakes[guild_id] <= 0:
            del self.guild_stakes[guild_id]
        back = int(GUILD_STAKE_PRICE * SELLBACK_FRACTION)
        currency.add(back)
        self._note(f"Sold a stake in {spec.name}.")
        return True, f"Sold a stake in {spec.name} for {back}c."

    def deposit_coin(self, amount: int, currency: Any) -> tuple[bool, str]:
        amt = min(int(amount), DEPOSIT_MAX - self.deposit, int(getattr(currency, "total_copper", 0)))
        if amt <= 0:
            return False, "The Counting House holds at most 50,000c for you." if self.deposit >= DEPOSIT_MAX else "Nothing to deposit."
        if not currency.spend(amt):
            return False, "You can't afford that."
        self.deposit += amt
        self._note(f"Deposited {amt}c.")
        return True, f"Deposited {amt}c at the Counting House."

    def withdraw_coin(self, amount: int, currency: Any) -> tuple[bool, str]:
        amt = min(int(amount), self.deposit)
        if amt <= 0:
            return False, "You have nothing on deposit."
        self.deposit -= amt
        currency.add(amt)
        self._note(f"Withdrew {amt}c.")
        return True, f"Withdrew {amt}c from the Counting House."

    def sponsor(self, handle: str, currency: Any, *, careers: Any = None, guilds: Any = None) -> tuple[bool, str]:
        if handle not in WANDERER_HANDLES:
            return False, "Unknown explorer."
        if handle in self.sponsorships:
            return False, f"You already sponsor {handle}."
        if len(self.sponsorships) >= SPONSOR_MAX:
            return False, f"You can sponsor at most {SPONSOR_MAX} explorers at once."
        if not currency.spend(SPONSOR_FEE):
            return False, f"Kitting out an explorer costs {SPONSOR_FEE}c."
        self.sponsorships[handle] = {
            "h": float(SPONSOR_WEEKS * PAYOUT_PERIOD_HOURS),
            "m": float(_milestones(careers, handle)),
            "d": _named_deeds(guilds, handle),
        }
        self._note(f"Sponsored {handle} for {SPONSOR_WEEKS} weeks.")
        return True, f"You kitted out {handle} for {SPONSOR_WEEKS} weeks ({SPONSOR_FEE}c). Their cut arrives each payday."

    def kitchen_active(self, now: float) -> bool:
        return self.kitchen_season >= 0 and self.kitchen_season == season_number(now)

    def kitchen_hours_left(self, now: float) -> int:
        if not self.kitchen_active(now):
            return 0
        return max(0, int((self.kitchen_season + 1) * SEASON_HOURS - float(now)))

    def sign_kitchen(self, now: float, currency: Any) -> tuple[bool, str]:
        if self.kitchen_active(now):
            return False, "Bramwell's kitchen already tends your plot this season."
        if not currency.spend(KITCHEN_FEE):
            return False, f"The kitchen contract costs {KITCHEN_FEE}c a season."
        self.kitchen_season = season_number(now)
        self._note("Signed Bramwell's kitchen contract for the season.")
        return True, f"Bramwell's kitchen hands will tend your garden bed and inn pond this season ({KITCHEN_FEE}c)."

    def claim(self, currency: Any, sources: tuple[str, ...] | None = None) -> int:
        """Move pending income for `sources` (default: all) into the purse; returns copper collected."""
        total = 0
        for s in sources or SOURCES:
            amt = max(0, int(self.pending.get(s, 0)))
            if amt:
                self.pending[s] = 0
                total += amt
        if total:
            currency.add(total)
        return total

    # --- simulation ---------------------------------------------------------------------------------------
    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        frontier_outposts: Any = None,
        guilds: Any = None,
        careers: Any = None,
        market: Any = None,
    ) -> list[str]:
        """Advance whole in-game hours: sponsorship clocks and the weekly payday. Returns Chronicle lines."""
        if dt_game_hours <= 0.0:
            return []
        self._hour_accum += float(dt_game_hours)
        steps = min(240, int(self._hour_accum))
        if steps <= 0:
            return []
        self._hour_accum -= steps
        out: list[str] = []
        for _ in range(steps):
            self.payout_hours_left -= 1.0
            if self.payout_hours_left <= 0.0:
                self.payout_hours_left = PAYOUT_PERIOD_HOURS
                out.extend(self._payday(frontier_outposts=frontier_outposts, guilds=guilds, careers=careers, market=market))
        return out

    def _payday(self, *, frontier_outposts: Any, guilds: Any, careers: Any, market: Any) -> list[str]:
        self.payday_serial += 1
        lines: list[str] = []
        parts: list[str] = []

        trade_total = 0
        for route in CARAVAN_ROUTES:
            n = self.trade_shares.get(route.route_id, 0)
            if n <= 0:
                continue
            div = self.trade_dividend_per_share(route.route_id, frontier_outposts, market) * n
            chance = self.convoy_ambush_chance(route.route_id, frontier_outposts)
            if _roll(f"convoy|{route.route_id}|{self.payday_serial}") < chance:
                div = div // 4
                lines.append(f"Raiders hit the charter convoy on the {route.name}; your shares paid only {div}c this week.")
            trade_total += div
        if trade_total:
            self._credit("trade", trade_total)
            parts.append(f"{trade_total}c trade")

        guild_total = sum(
            self.guild_dividend_per_stake(gid, guilds, frontier_outposts) * n for gid, n in self.guild_stakes.items()
        )
        if guild_total:
            self._credit("guild", guild_total)
            parts.append(f"{guild_total}c guild")

        if self.deposit > 0:
            interest = int(self.deposit * self.deposit_rate(frontier_outposts))
            if interest:
                self._credit("bank", interest)
                parts.append(f"{interest}c interest")

        sponsor_total = 0
        for handle, rec in list(self.sponsorships.items()):
            m_now = _milestones(careers, handle)
            d_now = _named_deeds(guilds, handle)
            new_m = max(0, m_now - int(rec.get("m", 0)))
            new_d = max(0.0, d_now - float(rec.get("d", 0.0)))
            cut = sponsor_base_cut(handle) + SPONSOR_MILESTONE_BONUS * new_m + int(SPONSOR_DEED_BONUS * new_d)
            rec["m"], rec["d"] = float(m_now), d_now
            sponsor_total += cut
            if new_m:
                lines.append(f"{handle}, whom you sponsor, sent a bonus home for {new_m} new career milestone{'s' if new_m != 1 else ''}.")
            rec["h"] = float(rec.get("h", 0.0)) - PAYOUT_PERIOD_HOURS
            if rec["h"] <= 0.0:
                del self.sponsorships[handle]
                lines.append(f"Your sponsorship of {handle} has ended. Renew it at the Counting House.")
        if sponsor_total:
            self._credit("sponsor", sponsor_total)
            parts.append(f"{sponsor_total}c sponsorships")

        if parts:
            summary = "Payday: " + ", ".join(parts) + " waiting at the Counting House ledger."
            self._note(summary)
            lines.insert(0, summary)
        return lines

    def settle_kitchen(self, garden: Any, pond: Any, now: float, pantry: Any = None) -> list[str]:
        """Bramwell's hands tend ripe beds and net a ripe pond while the contract runs. Returns Chronicle lines."""
        if not self.kitchen_active(now):
            return []
        lines: list[str] = []
        earned = 0
        if garden is not None and getattr(garden, "unlocked", False):
            from assets.professions.herbalism import HERB_BY_ID
            from core.garden_plot import GardenBed

            for idx, bed in enumerate(list(garden.beds)):
                if bed.empty or bed.stage(now) != 3:
                    continue
                herb = HERB_BY_ID.get(bed.herb_id)
                if herb is None:
                    continue
                qty = 2 + zlib.crc32(f"{herb.id}:{bed.planted_at:.2f}".encode()) % 2
                can_replant = not garden.rent_due(now)
                sold = qty - 1 if can_replant else qty
                price = HERB_SALE_COPPER.get(herb.rarity, 14)
                pay = int(round(sold * price * self._pantry_mult(pantry, "herbs")))
                earned += pay
                if pantry is not None and hasattr(pantry, "restock"):
                    pantry.restock("herbs", sold * 0.5)
                garden.beds[idx] = GardenBed(herb.id, float(now)) if can_replant else GardenBed()
                again = " and replanted one" if can_replant else ""
                lines.append(f"Bramwell's kitchen hands harvested your {herb.name}, sold {sold}{again} ({pay}c).")
        if pond is not None and getattr(pond, "unlocked", False) and pond.ripe(now):
            from assets.professions.fishing import FISH_BY_ID
            from core.fish_pond import HYBRID_RECIPES

            kept: list[tuple[str, float, bool]] = []
            n_sold = 0
            pay = 0
            for fid, size, shiny in pond.batch:
                spec = FISH_BY_ID.get(fid)
                if shiny or fid in HYBRID_RECIPES or spec is None:
                    kept.append((fid, size, shiny))
                    continue
                n_sold += 1
                pay += FISH_SALE_COPPER.get(str(getattr(spec, "rarity", "common")), 20)
            if n_sold:
                pay = int(round(pay * self._pantry_mult(pantry, "fish")))
                pond.batch = kept
                earned += pay
                if pantry is not None and hasattr(pantry, "restock"):
                    pantry.restock("fish", n_sold * 0.5)
                left = f"; {len(kept)} special fish left for you to catch" if kept else ""
                lines.append(f"Bramwell's kitchen netted {n_sold} fish from your pond ({pay}c){left}.")
        if earned:
            self._credit("kitchen", earned)
            self._note(f"Kitchen contract earned {earned}c.")
        return lines

    @staticmethod
    def _pantry_mult(pantry: Any, kind: str) -> float:
        if pantry is None or not hasattr(pantry, "level_for"):
            return 1.0
        lvl = float(pantry.level_for(kind))
        return 1.5 if lvl < 25.0 else (1.2 if lvl < 50.0 else 1.0)

    # --- persistence --------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "ts": {k: int(v) for k, v in self.trade_shares.items() if int(v) > 0},
            "gs": {k: int(v) for k, v in self.guild_stakes.items() if int(v) > 0},
            "dp": int(self.deposit),
            "sp": {h: {k: round(float(v), 2) for k, v in rec.items()} for h, rec in self.sponsorships.items()},
            "ks": int(self.kitchen_season),
            "pe": {k: int(v) for k, v in self.pending.items() if int(v) > 0},
            "lt": {k: int(v) for k, v in self.lifetime.items() if int(v) > 0},
            "ph": round(max(0.0, self.payout_hours_left), 2),
            "ps": int(self.payday_serial),
            "hi": list(self.history[-MAX_HISTORY:]),
            "ac": round(max(0.0, self._hour_accum), 3),
        }

    def load_dict(self, data: Any) -> None:
        self.__init__()
        if not isinstance(data, dict):
            return
        try:
            for k, v in (data.get("ts") or {}).items():
                if k in ROUTE_BY_ID and int(v) > 0:
                    self.trade_shares[k] = min(TRADE_SHARE_MAX_PER_ROUTE, int(v))
            for k, v in (data.get("gs") or {}).items():
                if k in GUILD_BY_ID and int(v) > 0:
                    self.guild_stakes[k] = min(GUILD_STAKE_MAX, int(v))
            self.deposit = max(0, min(DEPOSIT_MAX, int(data.get("dp", 0))))
            for h, rec in (data.get("sp") or {}).items():
                if h in WANDERER_HANDLES and isinstance(rec, dict) and len(self.sponsorships) < SPONSOR_MAX:
                    self.sponsorships[h] = {
                        "h": max(0.0, float(rec.get("h", 0.0))),
                        "m": max(0.0, float(rec.get("m", 0.0))),
                        "d": max(0.0, float(rec.get("d", 0.0))),
                    }
            self.kitchen_season = int(data.get("ks", -1))
            for k, v in (data.get("pe") or {}).items():
                if k in SOURCES:
                    self.pending[k] = max(0, int(v))
            for k, v in (data.get("lt") or {}).items():
                if k in SOURCES:
                    self.lifetime[k] = max(0, int(v))
            self.payout_hours_left = max(0.0, min(PAYOUT_PERIOD_HOURS, float(data.get("ph", PAYOUT_PERIOD_HOURS))))
            self.payday_serial = max(0, int(data.get("ps", 0)))
            raw_hi = data.get("hi")
            if isinstance(raw_hi, list):
                self.history = [str(x) for x in raw_hi][-MAX_HISTORY:]
            self._hour_accum = max(0.0, float(data.get("ac", 0.0)))
        except (TypeError, ValueError, AttributeError):
            self.__init__()
