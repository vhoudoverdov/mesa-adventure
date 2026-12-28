"""Guilds, Moots and the Realm Leaders: the standings layer of the single-player MMO illusion.

Every one of the ~300 virtual explorers (`core/virtual_explorers.py`) belongs to one of six guilds (stable
`hash_stable(handle)`, so membership never needs saving). Each game hour the sim scores what members are
actually doing right now: gathering earns `skill` points (x`FOCUS_BONUS` in the guild's own trade), trading a
little less, idling almost nothing. Because explorers migrate away from depleted ecology pools and chase market
prices, guild fortunes rise and fall with the living world instead of with a dice roll.

* **Moots:** every `MOOT_HOURS` (5 in-game days) the guilds are ranked, renown is awarded (3/2/1 for the podium),
  a title is banked for the winner and a line goes to the Chronicle. Mid-moot lead changes are announced too
  (`LEAD_CHANGE_COOLDOWN_HOURS`), so the board is never static.
* **Realm Leaders:** per-explorer lifetime *deeds* (the same points, kept for individuals). The top ten are shown
  in the Library Chronicle's **Standings** tab beside the guild table; overtaking a rival is chronicled.
* **You:** `note_player_deed` (called from gathering/hunting hooks in `main.py`) scores the player on the same
  scale, so the player can see where they would sit among the Realm Leaders (`player_rank`). The player joins no
  guild; explorers occasionally remark on where they stand.
* Output is Chronicle lines (`world` category) and dialogue rumors only (`#guild_rumor#`); never toasted.

Zero GPU, one pass over the roster per in-game hour, compact persistence (`to_dict` / `load_dict`).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from core.virtual_explorers import BIOME_PRETTY, hash_stable, rhythm_factor

MOOT_HOURS: float = 120.0
FOCUS_BONUS: float = 1.5
FOCUS_REF_SHARE: float = 0.38  # share of a guild on-trade at which the focus bonus is exactly FOCUS_BONUS
LEAD_CHANGE_COOLDOWN_HOURS: float = 12.0
# Lead changes are only announced once enough of the moot has elapsed and the new leader is clearly ahead.
LEAD_CHANGE_MIN_HOURS: float = 24.0
LEAD_CHANGE_MARGIN: float = 0.04
MAX_STEPS_PER_TICK: int = 240
LEADERS_SHOWN: int = 10
ACTIVITY_WEIGHT: dict[str, float] = {"mine": 1.0, "fish": 1.005, "herb": 1.01, "trade": 0.975, "idle": 0.15, "hunt": 1.005, "chop": 1.005}
# An explorer on an off-screen delve crew (`VirtualExplorer.away_hours`) scores as this, with no focus bonus.
DELVE_WEIGHT: float = 1.1
PODIUM_RENOWN: tuple[int, ...] = (3, 2, 1)
MAX_RECENT_RUMORS: int = 6
# Rivals gang up on a dynasty: each consecutive Moot win trims the champion's next-Moot score by this much (max 3).
STREAK_HANDICAP: float = 0.07


@dataclass(frozen=True, slots=True)
class GuildSpec:
    guild_id: str
    name: str
    focus: str  # activity key from `virtual_explorers.ACTIVITY_KEYS`
    motto: str
    hall_biome: str  # key into `virtual_explorers.BIOME_PRETTY`
    rgb: tuple[int, int, int]


GUILD_SPECS: tuple[GuildSpec, ...] = (
    GuildSpec("deepdelvers", "the Deepdelvers' Lodge", "mine", "Strike true, strike deep", "mesa", (120, 84, 56)),
    GuildSpec("ironvein", "the Ironvein Compact", "mine", "Every seam has a price", "alpine", (92, 98, 116)),
    GuildSpec("tidecallers", "the Tidecaller Wardens", "fish", "The lines hold", "coast", (40, 96, 138)),
    GuildSpec("lanternreed", "the Lanternreed Anglers", "fish", "Still water, sharp eyes", "valley", (62, 116, 98)),
    GuildSpec("greenhand", "the Greenhand Circle", "herb", "Leave the root, take the leaf", "valley", (58, 114, 52)),
    GuildSpec("wayfarers", "the Wayfarers' Exchange", "trade", "A fair road for every cart", "valley", (136, 98, 40)),
)
GUILD_BY_ID: dict[str, GuildSpec] = {g.guild_id: g for g in GUILD_SPECS}

_FOCUS_WORD: dict[str, str] = {"mine": "prospecting", "fish": "angling", "herb": "foraging", "trade": "hauling"}

_ACTIVE_GUILDS: "GuildSim | None" = None


def set_active_guilds(sim: "GuildSim | None") -> None:
    global _ACTIVE_GUILDS
    _ACTIVE_GUILDS = sim


def active_guilds() -> "GuildSim | None":
    return _ACTIVE_GUILDS


CHAMPION_PERK_DESC: dict[str, str] = {
    "deepdelvers": "faster delve crews and higher supply consignment demand",
    "ironvein": "faster ore and forge work orders across the realm",
    "tidecallers": "richer coastal and river fishing pulses",
    "lanternreed": "richer inland angling pulses",
    "greenhand": "lush wild-herb bloom pulses",
    "wayfarers": "10% lower Trade Caravan backing stake",
}


@dataclass(slots=True)
class GuildState:
    renown: int = 0
    titles: int = 0
    period_points: float = 0.0


@dataclass(slots=True)
class LeaderRow:
    rank: int
    handle: str
    guild_id: str
    deeds: int
    is_player: bool = False


@dataclass(slots=True)
class GuildSim:
    rng: random.Random = field(default_factory=random.Random)
    ve: Any = None  # bound `VirtualExplorerSim` (roster owner); see `bind`
    states: dict[str, GuildState] = field(default_factory=lambda: {g.guild_id: GuildState() for g in GUILD_SPECS})
    deeds: list[float] = field(default_factory=list)
    player_deeds: float = 0.0
    # Lifetime deeds of the 24 *named wanderers* (they are not in the virtual roster): earned from world events
    # (`core/world_events.py`), listed on the Realm Leaders board next to the virtual explorers and the player.
    named_deeds: dict[str, float] = field(default_factory=dict)
    moot_no: int = 0
    hours_in_moot: float = 0.0
    _hour_accum: float = 0.0
    lead_guild: str = ""
    lead_cooldown: float = 0.0
    leader_handle: str = ""
    last_winner: str = ""
    win_streak: int = 0
    recent_rumors: list[str] = field(default_factory=list)
    _member_idx: list[int] = field(default_factory=list)

    # --- membership ------------------------------------------------------------------------------------------
    def bind(self, ve: Any) -> None:
        """Attach the virtual explorer roster whose members the guilds score."""
        self.ve = ve
        self._member_idx = []
        # Guild loyalty: virtual explorers drift toward their guild's focus trade when choosing work.
        if ve is not None and hasattr(ve, "loyalty_focus"):
            ve.loyalty_focus = lambda ex: self.guild_of(ex.handle).focus
        n = len(getattr(ve, "explorers", ()) or ())
        if len(self.deeds) != n:
            self.deeds = (self.deeds + [0.0] * n)[:n]

    def _ensure_members(self) -> list[int]:
        exs = getattr(self.ve, "explorers", None) or []
        if len(self._member_idx) != len(exs):
            self._member_idx = [hash_stable("guild:" + ex.handle) % len(GUILD_SPECS) for ex in exs]
            if len(self.deeds) != len(exs):
                self.deeds = (self.deeds + [0.0] * len(exs))[: len(exs)]
        return self._member_idx

    def guild_of(self, handle: str) -> GuildSpec:
        return GUILD_SPECS[hash_stable("guild:" + handle) % len(GUILD_SPECS)]

    def active_champion_guild(self) -> str:
        """Return the reigning Moot champion guild_id (or current leader before the first Moot)."""
        return self.last_winner or self.lead_guild or ""

    def champion_perk_summary(self) -> str:
        """Short human-readable summary of the reigning Moot champion's world footprint."""
        gid = self.active_champion_guild()
        if not gid or gid not in GUILD_BY_ID:
            return ""
        desc = CHAMPION_PERK_DESC.get(gid, "")
        return f"{GUILD_BY_ID[gid].name} holds the Moot ({desc})" if desc else ""

    def member_count(self, guild_id: str) -> int:
        idx = self._ensure_members()
        gi = next(i for i, g in enumerate(GUILD_SPECS) if g.guild_id == guild_id)
        return sum(1 for m in idx if m == gi)

    # --- standings -------------------------------------------------------------------------------------------
    def standing_score(self, guild_id: str) -> float:
        """Moot score: the guild's period points per member, so roster-size luck never decides a Moot."""
        score = self.states[guild_id].period_points / max(1, self.member_count(guild_id))
        if guild_id == self.last_winner and self.win_streak > 0:
            score *= 1.0 - STREAK_HANDICAP * min(3, self.win_streak)
        return score

    def ranked_guilds(self) -> list[tuple[GuildSpec, GuildState]]:
        return sorted(
            ((g, self.states[g.guild_id]) for g in GUILD_SPECS),
            key=lambda gs: (-self.standing_score(gs[0].guild_id), -gs[1].renown, gs[0].guild_id),
        )

    def leaders(self, n: int = LEADERS_SHOWN) -> list[LeaderRow]:
        """Top `n` individuals by lifetime deeds, the player included on the same scale."""
        exs = getattr(self.ve, "explorers", None) or []
        rows: list[tuple[float, str, str, bool]] = []
        for i, d in enumerate(self.deeds[: len(exs)]):
            if d >= 1.0:
                rows.append((d, exs[i].handle, self.guild_of(exs[i].handle).guild_id, False))
        for handle, d in self.named_deeds.items():
            if d >= 1.0:
                rows.append((d, handle, self.guild_of(handle).guild_id, False))
        if self.player_deeds >= 1.0:
            rows.append((self.player_deeds, "You", "", True))
        rows.sort(key=lambda r: (-int(r[0]), r[1]))
        return [LeaderRow(k + 1, h, gid, int(d), ip) for k, (d, h, gid, ip) in enumerate(rows[:n])]

    def player_rank(self) -> int | None:
        if self.player_deeds < 1.0:
            return None
        exs = getattr(self.ve, "explorers", None) or []
        ahead = sum(1 for d in self.deeds[: len(exs)] if d > self.player_deeds)
        ahead += sum(1 for d in self.named_deeds.values() if d > self.player_deeds)
        return ahead + 1

    def note_player_deed(self, points: float) -> None:
        if points > 0.0:
            self.player_deeds += float(points)

    def note_named_deed(self, handle: str, points: float) -> None:
        """Credit a named wanderer (and their guild's Moot score) with deeds, e.g. for a world-event victory."""
        if points <= 0.0 or not handle:
            return
        self.named_deeds[handle] = self.named_deeds.get(handle, 0.0) + float(points)
        self.states[self.guild_of(handle).guild_id].period_points += float(points)

    # --- simulation ------------------------------------------------------------------------------------------
    def tick_hours(self, dt_game_hours: float, calendar: Any = None) -> list[tuple[str, str]]:
        """Advance whole in-game hours; returns `(history_category, text)` lines for the Chronicle."""
        out: list[tuple[str, str]] = []
        if dt_game_hours <= 0.0 or self.ve is None:
            return out
        hour_end = getattr(calendar, "hour", None)
        self._hour_accum += dt_game_hours
        steps = min(MAX_STEPS_PER_TICK, int(self._hour_accum))
        if steps <= 0:
            return out
        self._hour_accum = 0.0 if steps >= MAX_STEPS_PER_TICK else self._hour_accum - steps
        for _i in range(steps):
            self._score_hour(None if hour_end is None else hour_end - (steps - 1 - _i))
            self.hours_in_moot += 1.0
            self.lead_cooldown = max(0.0, self.lead_cooldown - 1.0)
            out.extend(self._check_leaders())
            out.extend(self._check_lead_change())
            if self.hours_in_moot >= MOOT_HOURS:
                out.extend(self._close_moot())
        return out

    def _score_hour(self, hour_of_day: float | None = None) -> None:
        members = self._ensure_members()
        exs = self.ve.explorers
        gain = [0.0] * len(GUILD_SPECS)
        # Shared focus credit: the bonus is a guild-wide credit spread over the members who are on-trade this
        # hour, so a guild that happens to be mostly on-trade (a popular focus) earns less per head. The
        # square root keeps some reward for loyalty (more members on-trade still pays the guild more overall).
        size = [0] * len(GUILD_SPECS)
        on_focus = [0] * len(GUILD_SPECS)
        skill_sum = [0.0] * len(GUILD_SPECS)
        for i, ex in enumerate(exs):
            gi = members[i]
            size[gi] += 1
            skill_sum[gi] += float(ex.skill)
            if GUILD_SPECS[gi].focus == ex.activity:
                on_focus[gi] += 1
        avg_skill = [max(0.5, skill_sum[g] / max(1, size[g])) for g in range(len(GUILD_SPECS))]
        focus_mult = [
            1.0 + (FOCUS_BONUS - 1.0) * max(0.6, min(1.6, (FOCUS_REF_SHARE / max(0.02, on_focus[g] / max(1, size[g]))) ** 1.0))
            for g in range(len(GUILD_SPECS))
        ]
        for i, ex in enumerate(exs):
            gi = members[i]
            bonus = float(getattr(ex, "bonus_deeds", 0.0))
            if bonus > 0.0:
                ex.bonus_deeds = 0.0
            delving = float(getattr(ex, "away_hours", 0.0)) > 0.0
            w = DELVE_WEIGHT if delving else ACTIVITY_WEIGHT.get(ex.activity, 0.15)
            if w <= 0.0 and bonus <= 0.0:
                continue
            pts = w * float(ex.skill)
            if hour_of_day is not None:
                pts *= rhythm_factor(hour_of_day, ex.phase_slot)
            if not delving and GUILD_SPECS[gi].focus == ex.activity:
                pts *= focus_mult[gi]
            pts += bonus
            # Normalize guild Moot points by roster mean skill so random skill draws never create a
            # permanent guild dynasty, while individual Realm Leaders deeds still reward personal skill.
            gain[gi] += pts / avg_skill[gi]
            self.deeds[i] += pts
        for gi, g in enumerate(GUILD_SPECS):
            self.states[g.guild_id].period_points += gain[gi]

    def _check_leaders(self) -> list[tuple[str, str]]:
        top = self.leaders(2)
        if not top:
            return []
        lead = top[0]
        if lead.is_player:
            new = "You"
        else:
            new = lead.handle
        if new == self.leader_handle:
            return []
        old, self.leader_handle = self.leader_handle, new
        if not old or len(top) < 2:
            return []
        if new == "You":
            line = f"You now top the Realm Leaders, ahead of {top[1].handle}."
        else:
            g = GUILD_BY_ID.get(lead.guild_id)
            gname = g.name if g else "no guild"
            line = f"{new} of {gname} has overtaken {old} atop the Realm Leaders."
        self._remember(line[0].lower() + line[1:])
        return [("world", line)]

    def _check_lead_change(self) -> list[tuple[str, str]]:
        ranked = self.ranked_guilds()
        top, second = ranked[0], ranked[1]
        if top[1].period_points <= 0.0:
            return []
        gid = top[0].guild_id
        if not self.lead_guild:
            self.lead_guild = gid
            return []
        if self.hours_in_moot < LEAD_CHANGE_MIN_HOURS:
            self.lead_guild = gid  # early-moot churn is tracked silently
            return []
        if gid == self.lead_guild or self.lead_cooldown > 0.0:
            return []
        if self.standing_score(gid) < self.standing_score(self.lead_guild) * (1.0 + LEAD_CHANGE_MARGIN):
            return []
        old = GUILD_BY_ID[self.lead_guild]
        self.lead_guild = gid
        self.lead_cooldown = LEAD_CHANGE_COOLDOWN_HOURS
        line = f"{top[0].name.capitalize()} has pulled ahead of {old.name} in the Moot standings."
        self._remember(f"{top[0].name} has pulled ahead of {old.name} in the Moot")
        return [("world", line)]

    def _close_moot(self) -> list[tuple[str, str]]:
        ranked = self.ranked_guilds()
        self.moot_no += 1
        win, wst = ranked[0]
        sec = ranked[1]
        for k, (g, st) in enumerate(ranked[: len(PODIUM_RENOWN)]):
            st.renown += PODIUM_RENOWN[k]
        wst.titles += 1
        win_score = self.standing_score(win.guild_id)
        margin = win_score - self.standing_score(sec[0].guild_id)
        close = margin <= 0.06 * max(1.0, win_score)
        for _, st in ranked:
            st.period_points = 0.0
        self.hours_in_moot = 0.0
        self.lead_guild = ""
        self.win_streak = self.win_streak + 1 if win.guild_id == self.last_winner else 1
        self.last_winner = win.guild_id
        word = _FOCUS_WORD.get(win.focus, "work")
        if close:
            line = (
                f"The {_ordinal(self.moot_no)} Moot ended in a close finish: {win.name} edged out "
                f"{sec[0].name} on {word}."
            )
        else:
            line = f"{win.name.capitalize()} won the {_ordinal(self.moot_no)} Moot, carried by their {word}."
        if self.win_streak >= 3:
            line += f" It is their {_ordinal(self.win_streak)} straight title."
        self._remember(f"{win.name} won the {_ordinal(self.moot_no)} Moot")
        return [("world", line)]

    def _remember(self, text: str) -> None:
        self.recent_rumors.append(text)
        del self.recent_rumors[:-MAX_RECENT_RUMORS]

    # --- dialogue --------------------------------------------------------------------------------------------
    def busiest_biome(self, guild_id: str) -> str:
        """Biome where most of a guild's explorers are at the moment ("" when it has none out)."""
        tally: dict[str, int] = {}
        for ex in getattr(self.ve, "explorers", ()):
            if self.guild_of(ex.handle).guild_id == guild_id:
                tally[ex.current_biome] = tally.get(ex.current_biome, 0) + 1
        return max(sorted(tally), key=lambda b: tally[b]) if tally else ""

    def sample_rumor(self, rng: random.Random | None = None) -> str | None:
        r = rng or self.rng
        cands = list(self.recent_rumors)
        ranked = self.ranked_guilds()
        top, second = ranked[0], ranked[1]
        if top[1].period_points > 50.0:
            gap = top[1].period_points - second[1].period_points
            if gap <= 0.05 * top[1].period_points:
                cands.append(f"{top[0].name} and {second[0].name} are neck and neck for the Moot")
            else:
                cands.append(f"{top[0].name} lead this Moot, and {second[0].name} are scrambling to catch up")
            where = self.busiest_biome(top[0].guild_id)
            if where:
                cands.append(f"half of {top[0].name} seem to be out in {BIOME_PRETTY.get(where, where)} just now")
        leaders = self.leaders(3)
        if leaders:
            lead = leaders[0]
            if lead.is_player:
                cands.append("everybody is asking who the newcomer atop the Realm Leaders is")
            else:
                cands.append(f"{lead.handle} is the name atop the Realm Leaders these days")
        rank = self.player_rank()
        if rank is not None and rank <= 25:
            cands.append(f"folk say you are number {rank} on the Realm Leaders now")
        if self.last_winner:
            w = GUILD_BY_ID[self.last_winner]
            cands.append(f"{w.name} are still toasting their last Moot win; {w.motto.lower()}, they keep saying")
        return r.choice(cands) if cands else None

    # --- persistence -----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "st": {gid: [s.renown, s.titles, round(s.period_points, 2)] for gid, s in self.states.items()},
            "d": [int(d) for d in self.deeds],
            "pd": round(self.player_deeds, 2),
            "nd": {h: round(v, 2) for h, v in self.named_deeds.items() if v > 0.0},
            "moot": self.moot_no,
            "h": round(self.hours_in_moot, 2),
            "lead": self.lead_guild,
            "lcd": round(self.lead_cooldown, 2),
            "lh": self.leader_handle,
            "win": self.last_winner,
            "ws": self.win_streak,
            "rum": list(self.recent_rumors[-MAX_RECENT_RUMORS:]),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        raw = data.get("st")
        if isinstance(raw, dict):
            for gid, row in raw.items():
                if gid in self.states and isinstance(row, (list, tuple)) and len(row) >= 3:
                    try:
                        self.states[gid] = GuildState(max(0, int(row[0])), max(0, int(row[1])), max(0.0, float(row[2])))
                    except (TypeError, ValueError):
                        pass
        n = len(getattr(self.ve, "explorers", ()) or ())
        d = data.get("d")
        if isinstance(d, list):
            vals: list[float] = []
            for v in d[: n or len(d)]:
                try:
                    vals.append(max(0.0, float(v)))
                except (TypeError, ValueError):
                    vals.append(0.0)
            self.deeds = vals + [0.0] * max(0, n - len(vals))
        nd = data.get("nd")
        self.named_deeds = {}
        if isinstance(nd, dict):
            for h, v in nd.items():
                try:
                    if float(v) > 0.0:
                        self.named_deeds[str(h)] = float(v)
                except (TypeError, ValueError):
                    pass
        try:
            self.player_deeds = max(0.0, float(data.get("pd", 0.0)))
            self.moot_no = max(0, int(data.get("moot", 0)))
            self.hours_in_moot = max(0.0, min(MOOT_HOURS, float(data.get("h", 0.0))))
            self.lead_cooldown = max(0.0, float(data.get("lcd", 0.0)))
        except (TypeError, ValueError):
            pass
        lead = str(data.get("lead", "") or "")
        self.lead_guild = lead if lead in GUILD_BY_ID else ""
        self.leader_handle = str(data.get("lh", "") or "")
        win = str(data.get("win", "") or "")
        self.last_winner = win if win in GUILD_BY_ID else ""
        try:
            self.win_streak = max(0, int(data.get("ws", 1 if self.last_winner else 0))) if self.last_winner else 0
        except (TypeError, ValueError):
            self.win_streak = 1 if self.last_winner else 0
        rum = data.get("rum")
        if isinstance(rum, list):
            self.recent_rumors = [str(x) for x in rum][-MAX_RECENT_RUMORS:]
        self._member_idx = []


def _ordinal(n: int) -> str:
    if 10 <= n % 100 <= 20:
        suf = "th"
    else:
        suf = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"
