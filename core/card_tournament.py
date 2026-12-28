"""Seasonal Pinecrest Inn Card Tournament simulation (zero-GPU, engine-independent).

Runs an 8-entrant 1v1 single-elimination tournament once per season (every 25 in-game days,
offset from the four seasonal festivals on days 10/35/60/85):
  - Days 20 (Spring), 45 (Summer), 70 (Autumn), 95 (Winter), starting at 14:00.
  - Registration opens 3 in-game days before each cup and closes at start time (14:00).
  - Entry fee: `ENTRY_FEE_COPPER` (100c). Withdrawing before start refunds `WITHDRAW_REFUND_COPPER` (50c).
    Missing a scheduled round forfeits the match and entry fee; the opponent advances by walkover.
  - Without the player: 8 explorers from `WANDERER_HANDLES` compete at The Pinecrest Inn and
    resolve naturally over 3 rounds (~2 in-game hours per round, 14:00 -> 20:00).
  - With the player: player + 7 explorers compete. Winning a match advances the player and settles
    the parallel NPC tables immediately; losing disqualifies the player while the remaining rounds
    finish naturally over in-game hours. A draw is replayed; walking out or quitting mid-match concedes it. Cards claimed during individual matches are kept as usual.
  - First place wins `CHAMPION_PRIZE_COPPER` (600c) plus (for the player) a guaranteed Holographic
    rare Bestiary Card added to their Card Binder.

Emergence silence rule: unregistered tournaments never toast; they surface via Chronicle entries,
NPC remarks, Notice Board, and visible Pinecrest Inn crowd/decor. Player-facing notices are only
queued when the player is registered (`drain_player_notices`).

Persisted by `EmergenceManager` under `"card_tournament"`.
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field
from typing import Any, Iterable

from core.card_catalog import CARD_CATALOG
from core.explorer_roster import WANDERER_HANDLES
from core.history import DAYS_PER_SEASON, DAYS_PER_YEAR, HOURS_PER_DAY, SEASONS

# Centralized naming constants (easy to rename once a final game title is chosen).
CARD_GAME_TITLE: str = "Bestiary Cards"
TOURNAMENT_NAME: str = "The Pinecrest Card Cup"
TOURNAMENT_SHORT_NAME: str = TOURNAMENT_NAME.removeprefix("The ")  # after an article or a season

# Schedule: once per 25-day season, offset from seasonal festivals (days 10, 35, 60, 85).
TOURNAMENT_DAYS: tuple[int, ...] = (20, 45, 70, 95)
START_HOUR: float = 14.0
REGISTRATION_LEAD_DAYS: int = 3

# Bracket & timing
BRACKET_SIZE: int = 8
ROUND_NAMES: tuple[str, ...] = ("Quarterfinals", "Semifinals", "Final")
ROUND_DURATION_HOURS: float = 2.0
PLAYER_ROUND_WINDOW_HOURS: float = 3.0
REPLAY_WINDOW_HOURS: float = 1.0  # least time left to replay a drawn match
COOLDOWN_HOURS: float = 3.0

# Economy
ENTRY_FEE_COPPER: int = 100
WITHDRAW_REFUND_COPPER: int = 50
CHAMPION_PRIZE_COPPER: int = 600
PRIZE_CARD_MIN_POWER: int = 6
PRIZE_CARD_MAX_POWER: int = 8

PLAYER_TOKEN: str = "__player__"


def _stable_rng(*parts: Any) -> random.Random:
    raw = ":".join(str(p) for p in parts).encode("utf-8")
    return random.Random(zlib.crc32(raw) & 0xFFFFFFFF)


def _display_name(token: str) -> str:
    return "You" if token == PLAYER_TOKEN else token


def _calendar_total_hours(calendar: Any) -> float:
    if calendar is None:
        return 0.0
    th = getattr(calendar, "total_hours", None)
    if th is not None:
        return float(th)
    yr = int(getattr(calendar, "year", 0))
    day = int(getattr(calendar, "day", 0))
    hr = float(getattr(calendar, "hour", 0.0))
    return (yr * DAYS_PER_YEAR + day) * HOURS_PER_DAY + hr


def edition_start_hours(edition: int) -> float:
    """Absolute calendar hours when 1-indexed `edition` begins."""
    idx = max(0, int(edition) - 1)
    year = idx // len(TOURNAMENT_DAYS)
    season_idx = idx % len(TOURNAMENT_DAYS)
    day = TOURNAMENT_DAYS[season_idx]
    return (year * DAYS_PER_YEAR + day) * HOURS_PER_DAY + START_HOUR


def edition_reg_open_hours(edition: int) -> float:
    """Absolute calendar hours when registration opens for 1-indexed `edition`."""
    return max(0.0, edition_start_hours(edition) - REGISTRATION_LEAD_DAYS * HOURS_PER_DAY)


def edition_label(edition: int) -> str:
    """Human-readable label like 'Spring Pinecrest Card Cup (Year 1, Day 21)' (put "the" before it)."""
    idx = max(0, int(edition) - 1)
    year = idx // len(TOURNAMENT_DAYS) + 1
    season_idx = idx % len(TOURNAMENT_DAYS)
    season = SEASONS[season_idx] if season_idx < len(SEASONS) else "Seasonal"
    day_1 = TOURNAMENT_DAYS[season_idx] + 1
    return f"{season.title()} {TOURNAMENT_SHORT_NAME} (Year {year}, Day {day_1})"


def next_edition_after(total_hours: float) -> int:
    """Return the first 1-indexed edition whose start time is strictly after `total_hours`."""
    yr = int(max(0.0, total_hours) // (DAYS_PER_YEAR * HOURS_PER_DAY))
    base_ed = yr * len(TOURNAMENT_DAYS) + 1
    for offset in range(len(TOURNAMENT_DAYS) + 1):
        ed = base_ed + offset
        if edition_start_hours(ed) > total_hours:
            return ed
    return base_ed + len(TOURNAMENT_DAYS)


def prize_card_for_edition(edition: int) -> tuple[str, bool]:
    """Deterministic Holographic rare Bestiary Card awarded to the player for winning `edition`."""
    pool = sorted(
        sid
        for sid, spec in CARD_CATALOG.items()
        if PRIZE_CARD_MIN_POWER <= spec.power <= PRIZE_CARD_MAX_POWER
    )
    if not pool:
        pool = sorted(CARD_CATALOG.keys())
    rng = _stable_rng("card_tourney_prize", edition)
    return rng.choice(pool), True


@dataclass
class TournamentMatch:
    """One 1v1 pairing inside a tournament round."""

    round_idx: int
    match_idx: int
    player_a: str
    player_b: str
    winner: str = ""
    forfeit: bool = False

    @property
    def is_decided(self) -> bool:
        return bool(self.winner)

    def involves_player(self) -> bool:
        return self.player_a == PLAYER_TOKEN or self.player_b == PLAYER_TOKEN

    def opponent_of(self, token: str) -> str:
        if self.player_a == token:
            return self.player_b
        if self.player_b == token:
            return self.player_a
        return ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "r": self.round_idx,
            "m": self.match_idx,
            "a": self.player_a,
            "b": self.player_b,
            "w": self.winner,
            "f": bool(self.forfeit),
        }

    @classmethod
    def from_dict(cls, data: Any) -> TournamentMatch | None:
        if not isinstance(data, dict):
            return None
        try:
            return cls(
                round_idx=int(data["r"]),
                match_idx=int(data["m"]),
                player_a=str(data["a"]),
                player_b=str(data["b"]),
                winner=str(data.get("w", "")),
                forfeit=bool(data.get("f", False)),
            )
        except (KeyError, TypeError, ValueError):
            return None


@dataclass(frozen=True)
class ChampionReward:
    """Reward package returned when the player wins the Final."""

    edition: int
    copper: int
    card_species_id: str
    card_holo: bool


@dataclass
class PastChampion:
    edition: int
    champion: str
    runner_up: str
    player_entered: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "ed": self.edition,
            "champ": self.champion,
            "ru": self.runner_up,
            "pe": bool(self.player_entered),
        }

    @classmethod
    def from_dict(cls, data: Any) -> PastChampion | None:
        if not isinstance(data, dict):
            return None
        try:
            return cls(
                edition=int(data["ed"]),
                champion=str(data["champ"]),
                runner_up=str(data.get("ru", "")),
                player_entered=bool(data.get("pe", False)),
            )
        except (KeyError, TypeError, ValueError):
            return None


class CardTournamentSim:
    """Manages seasonal Pinecrest Inn card tournaments. Owned by `EmergenceManager`."""

    def __init__(self) -> None:
        self.phase: str = "idle"  # "idle" | "registering" | "active" | "cooldown"
        self.edition: int = 0
        self.last_completed_edition: int = 0
        self.player_registered: bool = False
        self.player_status: str = "none"  # "none" | "registered" | "active" | "eliminated" | "forfeited" | "champion"
        self.entrants: list[str] = []
        self.rounds: list[list[TournamentMatch]] = []
        self.current_round: int = 0
        self.round_deadline_hours: float = 0.0
        self.cooldown_until_hours: float = 0.0
        self.champion: str = ""
        self.runner_up: str = ""
        self.history: list[PastChampion] = []
        self.roster_version: int = 0  # bumped whenever inn presence/pairings change
        self._player_notices: list[str] = []
        self.player_seated: bool = False  # at the cup table now (not saved): the round clock waits
        self.player_match_started: bool = False  # a card is down (saved): quitting the game concedes the match

    # --- Queries --------------------------------------------------------------

    def is_inn_active(self) -> bool:
        """True while competitors and tournament decor should appear inside The Pinecrest Inn."""
        return self.phase in ("active", "cooldown") and bool(self.entrants)

    def active_explorer_handles(self) -> frozenset[str]:
        """Named explorer handles currently gathered at The Pinecrest Inn for the cup."""
        if not self.is_inn_active():
            return frozenset()
        return frozenset(e for e in self.entrants if e != PLAYER_TOKEN)

    def current_matches(self) -> list[TournamentMatch]:
        if self.phase != "active" or not (0 <= self.current_round < len(self.rounds)):
            return []
        return list(self.rounds[self.current_round])

    def player_pending_match(self) -> TournamentMatch | None:
        """Return the player's undecided match in the current round, or None."""
        if self.phase != "active" or self.player_status != "active":
            return None
        for m in self.current_matches():
            if m.involves_player() and not m.is_decided:
                return m
        return None

    def player_current_opponent(self) -> str | None:
        m = self.player_pending_match()
        return m.opponent_of(PLAYER_TOKEN) if m is not None else None

    def round_name(self, round_idx: int | None = None) -> str:
        idx = self.current_round if round_idx is None else int(round_idx)
        if 0 <= idx < len(ROUND_NAMES):
            return ROUND_NAMES[idx]
        return f"Round {idx + 1}"

    def drain_player_notices(self) -> list[str]:
        """Drain registered-player notifications (e.g. cup started, forfeit). Empty when unregistered."""
        out = list(self._player_notices)
        self._player_notices.clear()
        return out

    def upcoming_edition(self, calendar: Any | None) -> int:
        if self.phase in ("registering", "active", "cooldown") and self.edition > 0:
            return self.edition
        now = _calendar_total_hours(calendar)
        ed = next_edition_after(now)
        if ed <= self.last_completed_edition:
            ed = self.last_completed_edition + 1
        return ed

    def hours_until_start(self, calendar: Any | None) -> float:
        now = _calendar_total_hours(calendar)
        ed = self.upcoming_edition(calendar)
        return max(0.0, edition_start_hours(ed) - now)

    def status_summary(self, calendar: Any | None = None) -> str:
        """Concise human-readable status for Bramwell / Notice Board / chat."""
        if self.phase == "registering":
            hrs = self.hours_until_start(calendar)
            reg_note = "You are registered!" if self.player_registered else f"Entry fee: {ENTRY_FEE_COPPER}c."
            return (
                f"The {edition_label(self.edition)} opens in ~{max(1, int(round(hrs)))}h. {reg_note}"
            )
        if self.phase == "active":
            rname = self.round_name()
            pm = self.player_pending_match()
            if pm is not None:
                opp = pm.opponent_of(PLAYER_TOKEN)
                return f"{TOURNAMENT_NAME} — {rname} underway! Your opponent is {opp}."
            if self.player_status == "eliminated":
                return f"{TOURNAMENT_NAME} — {rname} underway (you were eliminated earlier)."
            if self.player_status == "forfeited":
                return f"{TOURNAMENT_NAME} — {rname} underway (you forfeited your match)."
            return f"{TOURNAMENT_NAME} — {rname} underway at The Pinecrest Inn!"
        if self.phase == "cooldown" and self.champion:
            return f"{TOURNAMENT_NAME} just concluded! Champion: {_display_name(self.champion)}."
        ed = self.upcoming_edition(calendar)
        hrs = self.hours_until_start(calendar)
        days = hrs / HOURS_PER_DAY
        last = f" Last champion: {_display_name(self.history[-1].champion)}." if self.history else ""
        return f"Next up: the {edition_label(ed)}, ~{days:.1f} days away.{last}"

    def bracket_lines(self) -> list[str]:
        """Readable multi-line bracket summary for chat or inspection."""
        if not self.rounds:
            return [f"{TOURNAMENT_NAME}: no active bracket yet."]
        lines: list[str] = [f"=== {edition_label(self.edition)} ==="]
        for r_idx, matches in enumerate(self.rounds):
            rname = self.round_name(r_idx)
            parts: list[str] = []
            for m in matches:
                a = _display_name(m.player_a)
                b = _display_name(m.player_b)
                if m.is_decided:
                    w = _display_name(m.winner)
                    tag = " (forfeit)" if m.forfeit else ""
                    parts.append(f"{a} vs {b} -> {w}{tag}")
                else:
                    parts.append(f"{a} vs {b} (playing)")
            lines.append(f"{rname}: " + " | ".join(parts))
        if self.champion:
            lines.append(f"Champion: {_display_name(self.champion)}")
        return lines

    def sample_rumor(self, rng: random.Random | None = None, *, calendar: Any | None = None) -> str | None:
        """Return an optional rumor line for tavern patrons and overworld explorers."""
        r = rng or random
        if self.phase == "registering":
            hrs = int(round(self.hours_until_start(calendar)))
            return r.choice((
                f"Bramwell is taking sign-ups for {TOURNAMENT_NAME} — starts in about {max(1, hrs)} hours",
                f"explorers are tuning their {CARD_GAME_TITLE} decks for {TOURNAMENT_NAME} at Pinecrest Inn",
            ))
        if self.phase == "active":
            return f"the {self.round_name()} of {TOURNAMENT_NAME} are packed at The Pinecrest Inn right now"
        if self.phase == "cooldown" and self.champion:
            champ = _display_name(self.champion)
            return f"{champ} just took the crown at {TOURNAMENT_NAME} — drinks are flowing at Pinecrest"
        return None

    # --- Player Registration / Withdrawal ------------------------------------

    def register_player(self, currency: Any, calendar: Any | None = None) -> tuple[bool, str]:
        """Register the player for the upcoming tournament, charging `ENTRY_FEE_COPPER`."""
        if self.phase != "registering":
            if self.phase == "active":
                return False, f"Registration for {TOURNAMENT_NAME} has already closed."
            return False, f"Registration isn't open yet. {self.status_summary(calendar)}"
        if self.player_registered:
            return False, f"You are already registered for {TOURNAMENT_NAME}!"
        if not currency.can_afford(ENTRY_FEE_COPPER):
            return False, f"Entry into {TOURNAMENT_NAME} costs {ENTRY_FEE_COPPER}c."
        currency.spend(ENTRY_FEE_COPPER)
        self.player_registered = True
        self.player_status = "registered"
        return True, (
            f"Registered for the {edition_label(self.edition)} ({ENTRY_FEE_COPPER}c)! "
            f"Be at The Pinecrest Inn when play begins."
        )

    def withdraw_player(self, currency: Any) -> tuple[bool, str]:
        """Withdraw before the cup starts for a partial refund (`WITHDRAW_REFUND_COPPER`)."""
        if self.phase != "registering" or not self.player_registered:
            return False, "You can only withdraw while registration is open."
        self.player_registered = False
        self.player_status = "none"
        if WITHDRAW_REFUND_COPPER > 0 and currency is not None:
            currency.add(WITHDRAW_REFUND_COPPER)
        return True, (
            f"Withdrew from {TOURNAMENT_NAME}. Bramwell refunded {WITHDRAW_REFUND_COPPER}c of your entry fee."
        )

    # --- Hourly Simulation Tick ----------------------------------------------

    def tick_hours(
        self,
        em: Any,
        dt_game_hours: float,
        *,
        calendar: Any | None = None,
        busy: Iterable[str] = (),
    ) -> list[str]:
        """Advance tournament lifecycle from `calendar`. Returns Chronicle lines (zero toasts)."""
        if dt_game_hours <= 0.0 or calendar is None:
            return []
        now = _calendar_total_hours(calendar)
        chronicle: list[str] = []

        # 1. Idle -> Registering (when within 3 days of next edition)
        if self.phase == "idle":
            ed = self.upcoming_edition(calendar)
            if now >= edition_reg_open_hours(ed):
                self.edition = ed
                self.phase = "registering"
                self.player_registered = False
                self.player_status = "none"
                self.entrants = []
                self.rounds = []
                self.current_round = 0
                self.champion = ""
                self.runner_up = ""
                chronicle.append(
                    f"Registration opened at The Pinecrest Inn for the {edition_label(ed)} "
                    f"({ENTRY_FEE_COPPER}c entry)."
                )

        # 2. Registering -> Active (when start time is reached)
        if self.phase == "registering" and now >= edition_start_hours(self.edition):
            self._begin_tournament(em, now, busy=busy)
            chronicle.append(
                f"The {edition_label(self.edition)} began at The Pinecrest Inn with {len(self.entrants)} competitors."
            )
            if self.player_registered:
                opp = self.player_current_opponent() or "your opponent"
                self._player_notices.append(
                    f"{TOURNAMENT_NAME} has started at The Pinecrest Inn! Round 1 opponent: {opp}."
                )

        # The round clock waits while the player is at the table for their match
        if self.player_seated and self.player_pending_match() is not None:
            self.round_deadline_hours += dt_game_hours

        # 3. Active -> resolve rounds whose deadline has elapsed
        if self.phase == "active":
            guard = 0
            while self.phase == "active" and now >= self.round_deadline_hours and guard < 4:
                guard += 1
                chronicle.extend(self._resolve_current_round_on_clock(em, now))

        # 4. Cooldown -> Idle (competitors disperse back to the overworld)
        if self.phase == "cooldown" and now >= self.cooldown_until_hours:
            self.phase = "idle"
            self.entrants = []
            self.player_registered = False
            self.player_status = "none"
            self.roster_version += 1

        return chronicle

    # --- Player Interactive Match Resolution ---------------------------------

    def report_player_match(
        self, em: Any, *, won: bool, drawn: bool = False, calendar: Any | None = None
    ) -> tuple[str, ChampionReward | None]:
        """Record the outcome of the player's live `BestiaryMatch` in the current round.

        A draw settles nothing: the match stays pending and is played again.
        Returns `(status_message, ChampionReward | None)`.
        """
        pm = self.player_pending_match()
        if pm is None:
            return "You do not have an active tournament match right now.", None

        self.player_match_started = False
        opp = pm.opponent_of(PLAYER_TOKEN)
        now = _calendar_total_hours(calendar) if calendar is not None else self.round_deadline_hours

        if drawn:
            self.round_deadline_hours = max(self.round_deadline_hours, now + REPLAY_WINDOW_HOURS)
            return f"A draw with {opp}! The {self.round_name()} match must be replayed: see Bramwell to sit down again.", None

        if won:
            pm.winner = PLAYER_TOKEN
            if em is not None:
                st_o = em.get_npc_state(opp)
                st_o.remember(f"lost to the traveler in {TOURNAMENT_NAME}", mood_delta=-0.08)
            # Settle the other parallel tables in this round immediately so the player can keep playing
            self._settle_npc_matches_in_current_round(em)
            if self.current_round + 1 >= len(ROUND_NAMES):
                # Player won the Final!
                self._finish_tournament(em, now, champion=PLAYER_TOKEN, runner_up=opp)
                sid, is_holo = prize_card_for_edition(self.edition)
                reward = ChampionReward(
                    edition=self.edition,
                    copper=CHAMPION_PRIZE_COPPER,
                    card_species_id=sid,
                    card_holo=is_holo,
                )
                return (
                    f"Champion! You defeated {opp} to win the {edition_label(self.edition)}!",
                    reward,
                )
            rname_won = self.round_name()
            self._advance_to_next_round(now)
            next_opp = self.player_current_opponent() or "your next opponent"
            if em is not None and getattr(em, "history", None) is not None:
                em.history.record(
                    f"The traveler defeated {opp} in the {rname_won} of {TOURNAMENT_NAME}.",
                    category="inn",
                    importance=1,
                )
            return (
                f"Victory over {opp}! You advance to the {self.round_name()} against {next_opp}.",
                None,
            )

        # Player lost -> disqualified, opponent advances, remaining rounds continue naturally
        pm.winner = opp
        self.player_status = "eliminated"
        if em is not None:
            st_o = em.get_npc_state(opp)
            st_o.remember(f"knocked the traveler out of {TOURNAMENT_NAME}", mood_delta=0.14)
            if getattr(em, "history", None) is not None:
                em.history.record(
                    f"{opp} eliminated the traveler in the {self.round_name()} of {TOURNAMENT_NAME}.",
                    category="inn",
                    importance=1,
                )
            for line in em.careers.note_card_win(opp):
                if em.history is not None:
                    em.history.record(line, category="inn", importance=1)
        # Keep the round moving naturally (shorten remaining wait slightly if long)
        self.round_deadline_hours = min(self.round_deadline_hours, now + 0.5)
        self.roster_version += 1
        return (
            f"Defeated by {opp} in the {self.round_name()}. You are disqualified from {TOURNAMENT_NAME}.",
            None,
        )

    # --- Internal Bracket Machinery ------------------------------------------

    def _begin_tournament(self, em: Any, now: float, *, busy: Iterable[str] = ()) -> None:
        rng = _stable_rng("card_tourney_entrants", self.edition)
        busy_set = set(busy)
        avail = [h for h in WANDERER_HANDLES if h not in busy_set]
        fallback = [h for h in WANDERER_HANDLES if h in busy_set]
        rng.shuffle(avail)
        rng.shuffle(fallback)
        pool = avail + fallback

        if self.player_registered:
            npcs = pool[: BRACKET_SIZE - 1]
            self.entrants = [PLAYER_TOKEN] + npcs
            rng.shuffle(self.entrants)
            self.player_status = "active"
        else:
            self.entrants = pool[:BRACKET_SIZE]
            self.player_status = "none"

        round0 = [
            TournamentMatch(0, idx, self.entrants[idx * 2], self.entrants[idx * 2 + 1])
            for idx in range(BRACKET_SIZE // 2)
        ]
        self.rounds = [round0]
        self.current_round = 0
        self.phase = "active"
        window = PLAYER_ROUND_WINDOW_HOURS if self.player_status == "active" else ROUND_DURATION_HOURS
        self.round_deadline_hours = max(now, edition_start_hours(self.edition)) + window
        self.roster_version += 1

    def _settle_npc_pair(self, em: Any, match: TournamentMatch) -> None:
        if match.is_decided:
            return
        a, b = match.player_a, match.player_b
        rng = _stable_rng("card_tourney_match", self.edition, match.round_idx, match.match_idx, a, b)
        edge = 0.5
        if em is not None:
            st_a, st_b = em.get_npc_state(a), em.get_npc_state(b)
            edge += max(-0.08, min(0.08, (st_a.mood - st_b.mood) * 0.06))
        winner, loser = (a, b) if rng.random() < edge else (b, a)
        match.winner = winner
        if em is not None:
            st_w, st_l = em.get_npc_state(winner), em.get_npc_state(loser)
            rname = self.round_name(match.round_idx)
            st_w.remember(f"beat {loser} in the {rname} of {TOURNAMENT_NAME}", mood_delta=0.10)
            st_l.remember(f"fell to {winner} in the {rname} of {TOURNAMENT_NAME}", mood_delta=-0.06)
            em.adjust_relationship(
                winner,
                loser,
                0.04,
                note=f"{winner} and {loser} clashed in the {rname} of {TOURNAMENT_NAME}",
            )
            for line in em.careers.note_card_win(winner):
                if em.history is not None:
                    em.history.record(line, category="inn", importance=1)

    def _settle_npc_matches_in_current_round(self, em: Any) -> None:
        for m in self.rounds[self.current_round]:
            if not m.is_decided and not m.involves_player():
                self._settle_npc_pair(em, m)

    def _resolve_current_round_on_clock(self, em: Any, now: float) -> list[str]:
        chronicle: list[str] = []
        matches = self.rounds[self.current_round]
        for m in matches:
            if m.is_decided:
                continue
            if m.involves_player():
                # Player missed their round deadline -> forfeit!
                opp = m.opponent_of(PLAYER_TOKEN)
                m.winner = opp
                m.forfeit = True
                self.player_status = "forfeited"
                self._player_notices.append(
                    f"You missed your {self.round_name()} match in {TOURNAMENT_NAME} and forfeited your entry fee."
                )
                chronicle.append(
                    f"{opp} advanced by walkover in the {self.round_name()} of {TOURNAMENT_NAME}."
                )
            else:
                self._settle_npc_pair(em, m)

        if self.current_round + 1 >= len(ROUND_NAMES):
            final = matches[0]
            champ = final.winner
            ru = final.opponent_of(champ)
            self._finish_tournament(em, now, champion=champ, runner_up=ru)
        else:
            self._advance_to_next_round(self.round_deadline_hours)
        return chronicle

    def _advance_to_next_round(self, base_hours: float) -> None:
        winners = [m.winner for m in self.rounds[self.current_round]]
        next_r = self.current_round + 1
        next_matches = [
            TournamentMatch(next_r, idx, winners[idx * 2], winners[idx * 2 + 1])
            for idx in range(len(winners) // 2)
        ]
        self.rounds.append(next_matches)
        self.current_round = next_r
        window = PLAYER_ROUND_WINDOW_HOURS if self.player_status == "active" else ROUND_DURATION_HOURS
        self.round_deadline_hours = base_hours + window
        self.roster_version += 1

    def _finish_tournament(self, em: Any, now: float, *, champion: str, runner_up: str) -> None:
        self.champion = champion
        self.runner_up = runner_up
        self.phase = "cooldown"
        self.cooldown_until_hours = now + COOLDOWN_HOURS
        self.last_completed_edition = max(self.last_completed_edition, self.edition)
        if champion == PLAYER_TOKEN:
            self.player_status = "champion"
        elif em is not None:
            st_c = em.get_npc_state(champion)
            st_c.adjust_purse(CHAMPION_PRIZE_COPPER)
            st_c.remember(
                f"won {TOURNAMENT_NAME} and took home the {CHAMPION_PRIZE_COPPER}c prize",
                mood_delta=0.25,
            )
            if getattr(em, "history", None) is not None:
                em.history.record(
                    f"{champion} won {TOURNAMENT_NAME}, defeating {_display_name(runner_up)} in the Final!",
                    category="inn",
                    importance=2,
                )
            for line in em.careers.note_card_win(champion):
                if em.history is not None:
                    em.history.record(line, category="inn", importance=1)
        self.history.append(
            PastChampion(
                edition=self.edition,
                champion=champion,
                runner_up=runner_up,
                player_entered=self.player_registered,
            )
        )
        if len(self.history) > 12:
            self.history = self.history[-12:]
        self.roster_version += 1

    # --- Persistence ----------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase,
            "edition": self.edition,
            "last_ed": self.last_completed_edition,
            "preg": bool(self.player_registered),
            "pstat": self.player_status,
            "entrants": list(self.entrants),
            "rounds": [[m.to_dict() for m in rnd] for rnd in self.rounds],
            "cur_r": self.current_round,
            "pmid": bool(self.player_match_started),
            "r_dl": round(self.round_deadline_hours, 3),
            "cd_at": round(self.cooldown_until_hours, 3),
            "champ": self.champion,
            "ru": self.runner_up,
            "hist": [h.to_dict() for h in self.history],
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        try:
            phase = str(data.get("phase", "idle"))
            self.phase = phase if phase in ("idle", "registering", "active", "cooldown") else "idle"
            self.edition = max(0, int(data.get("edition", 0)))
            self.last_completed_edition = max(0, int(data.get("last_ed", 0)))
            self.player_registered = bool(data.get("preg", False))
            pstat = str(data.get("pstat", "none"))
            self.player_status = (
                pstat if pstat in ("none", "registered", "active", "eliminated", "forfeited", "champion") else "none"
            )
            self.entrants = [str(e) for e in (data.get("entrants") or [])]
            rounds: list[list[TournamentMatch]] = []
            for raw_r in data.get("rounds") or []:
                if isinstance(raw_r, list):
                    parsed = [m for m in (TournamentMatch.from_dict(x) for x in raw_r) if m is not None]
                    if parsed:
                        rounds.append(parsed)
            self.rounds = rounds
            self.current_round = max(0, int(data.get("cur_r", 0)))
            self.round_deadline_hours = max(0.0, float(data.get("r_dl", 0.0)))
            self.cooldown_until_hours = max(0.0, float(data.get("cd_at", 0.0)))
            self.champion = str(data.get("champ", ""))
            self.runner_up = str(data.get("ru", ""))
            self.history = [h for h in (PastChampion.from_dict(x) for x in (data.get("hist") or [])) if h is not None]
            self.roster_version += 1
            self.player_match_started = False
            pm = self.player_pending_match()
            if pm is not None and data.get("pmid"):  # the game was closed mid-match
                opp = pm.opponent_of(PLAYER_TOKEN)
                pm.winner = opp
                pm.forfeit = True
                self.player_status = "forfeited"
                self._player_notices.append(
                    f"You left your {self.round_name()} match against {opp} unfinished and forfeited it."
                )
        except (TypeError, ValueError):
            pass
