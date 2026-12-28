"""World Events: rare, announced, realm-wide happenings the named explorers react to (zero-GPU hourly sim).

A `WorldEventSpec` is pure data (what spawns, where, how hard, what is said); `WorldEventSim` runs the shared
lifecycle for any spec, so a second event type is just another registry entry. The first one is the weekly
**Ogre Warlord** world boss in Petrified Badlands.

Lifecycle (all hours are game hours)::

    dormant --(timer)--> recruiting --> mustering --> engaged --> dormant
                              |  (nobody answers / party reconsiders) ----------^

* **dormant**   a countdown (spec interval +- jitter) runs only while no boss is up.
* **recruiting** the boss spawns and a global announcement goes out. Each hour every free explorer of the 24
  named wanderers may show interest (skill-weighted). The first to bite is the leader, then others join until
  `max_party` or the window closes. Joiners are marked away (their rigs vanish).
* **closing**   fewer than `min_party` -> "unanswered", everyone released. Otherwise `ratio = power/power_needed`.
  A party that is at full strength goes; an under-powered one flips `UNDERPOWERED_GO_CHANCE` (50/50): it either
  goes anyway (probably wiping) or reconsiders and disbands.
* **mustering** the party agrees to meet at `meet` after `muster_hours`.
* **engaged**   the fight outcome is pre-rolled (seeded, so reloads cannot re-roll it). If the player is near, the
  game plays it live (`begin_live_fight` / `advance_live_fight`); otherwise it resolves off-screen after
  `fight_hours`. A win chronicles the kill and banks guild deeds; a wipe sends the party away to recover and the
  boss lingers for `linger_hours` before withdrawing. The player slaying the boss first ends the event for everyone.

Everything is deterministic from the seed + a per-event serial (crc32, never `hash()`), persisted as a few hundred
bytes, and owned by `EmergenceManager.world_events`. The 3D boss and the party's rigs are streamed by `main.py`.
"""
from __future__ import annotations

import math
import random
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable

from core.explorer_roster import WANDERER_HANDLES
UNDERPOWERED_GO_CHANCE: float = 0.5   # an under-strength party: 50% goes anyway (likely wipes), 50% reconsiders
MAX_STEPS_PER_TICK: int = 72
LIVE_FIGHT_SECONDS: float = 55.0      # real seconds a live (player-near) fight takes
WIPE_BOSS_FLOOR: float = 0.6          # a wiping party still chips the boss down to this fraction
JOIN_CHAT_RGB: tuple[int, int, int] = (255, 196, 120)
ANNOUNCE_RGB: tuple[int, int, int] = (255, 140, 96)

# `world.overworld_data.BADLANDS_CENTER` & `ALPINE_CENTER` (not imported: `core` stays free of `world`; tests pin equality).
_BX, _BZ = -126.0, 8.0
_AX, _AZ = 118.0, 108.0


@dataclass(frozen=True)
class WorldEventSpec:
    """Pure data describing one reusable world event (boss spawn + recruit + muster + resolve)."""

    event_id: str
    title: str                      # "Ogre Warlord"
    boss_species: str               # key in MONSTER_TYPES
    boss_id: str                    # stable overworld monster id
    zone_label: str                 # chat/chronicle place name
    meet: tuple[float, float]       # where the party gathers
    meet_label: str                 # "by the two chests ..."
    boss_pos: tuple[float, float]   # where the boss spawns / lairs
    interval_hours: float = 168.0   # ~weekly
    jitter_hours: float = 24.0
    recruit_hours: int = 6
    muster_hours: int = 3
    fight_hours: int = 1
    linger_hours: int = 30          # an unbeaten boss withdraws this long after the fight/recruiting ends
    min_party: int = 3
    max_party: int = 6
    power_needed: float = 4.2       # sum of party skill the boss demands at ratio 1.0 (~4 average explorers)
    lead_interest: float = 0.014    # per explorer-hour chance a free explorer volunteers to lead (x skill)
    join_interest: float = 0.034    # per explorer-hour chance once a leader exists (x skill)
    # --- rewards & deeds (see `compute_player_reward` and `WorldEventSim._award_party_deeds`) ---
    boss_hp_ref: int = 5200         # boss max HP: a player's damage share is measured against this
    party_deed_points: float = 60.0     # guild deeds each named party member banks for a victory (x skill)
    leader_deed_bonus: float = 1.25
    wipe_deed_fraction: float = 0.15    # a brave failure still earns a little
    player_deed_points: float = 150.0   # the player's Realm Leaders deeds at full contribution
    qualify_share: float = 0.02         # the player needs >= this share of the boss's HP in real damage for anything
    xp_mult: float = 6.0                # x the boss's base kill XP, scaled by contribution
    copper_pot: int = 900               # legacy-scale copper (the caller applies `scale_income`)
    hoard_renowned: int = 3             # guaranteed Renowned drops for a qualifying winner
    top_share: float = 0.25             # a contribution at/above this earns one extra drop
    sacred_chance: float = 0.08         # + `sacred_share_bonus` x share
    sacred_share_bonus: float = 0.5
    announce: str = "A colossal {title} has risen in the {zone}!"
    leader_lines: tuple[str, ...] = (
        "The {title} is up in the {zone}. I'm going after it - who's with me?",
        "Word is the {title} is loose in the {zone}. Gathering a party, meet {meet}.",
    )
    join_lines: tuple[str, ...] = ("Count me in.", "I'll come. Save me a spot.", "I'm in - see you there.")
    muster_lines: tuple[str, ...] = ("We muster {meet} in {hours} hours.",)
    win_lines: tuple[str, ...] = ("It's down! The {title} is down!", "Ha! Did you see that swing?")
    wipe_lines: tuple[str, ...] = ("Fall back! It's too strong!", "Run! We can't hold it!")

    def fmt(self, text: str, **extra: Any) -> str:
        return text.format(title=self.title, zone=self.zone_label, meet=self.meet_label, **extra)


OGRE_WARLORD_SPEC = WorldEventSpec(
    event_id="ogre_warlord",
    title="Ogre Warlord",
    boss_species="ogre_warlord",
    boss_id="world_boss_ogre_warlord",
    zone_label="Petrified Badlands",
    meet=(_BX - 30.0, _BZ + 22.0),       # beside the two chests by the fast-travel ridge
    meet_label="beside the two chests on the Badlands ridge",
    boss_pos=(_BX - 16.0, _BZ + 22.0),
)

YETI_PATRIARCH_SPEC = WorldEventSpec(
    event_id="yeti_patriarch",
    title="Yeti Patriarch",
    boss_species="yeti_patriarch",
    boss_id="world_boss_yeti_patriarch",
    zone_label="Alpine Snow Peaks",
    meet=(_AX - 12.0, _AZ + 14.5),       # snow ridge approach south-east of the Yeti Lair
    meet_label="on the snow ridge below the Yeti Lair",
    boss_pos=(_AX - 24.0, _AZ + 28.5),   # high glacial shelf behind the Yeti Lair
    power_needed=4.5,                    # slightly fiercer than the Warlord
    boss_hp_ref=5600,
    party_deed_points=65.0,
    player_deed_points=165.0,
    copper_pot=960,
    announce="A towering {title} has descended upon the {zone}!",
    leader_lines=(
        "The {title} is rampaging across the {zone}. Who's braving the cold with me?",
        "A {title} was spotted in the {zone}. Gathering a party, meet {meet}.",
    ),
    win_lines=("The {title} is down! The peaks are quiet again!", "We brought the glacier giant down!"),
    wipe_lines=("Fall back! The {title} is crushing us!", "Retreat down the ridge! We can't hold it!"),
)

EVENT_SPECS: dict[str, WorldEventSpec] = {
    OGRE_WARLORD_SPEC.event_id: OGRE_WARLORD_SPEC,
    YETI_PATRIARCH_SPEC.event_id: YETI_PATRIARCH_SPEC,
}


# `lead_interest` / `join_interest` are tuned for a pool of this many explorers. A larger roster rolls more often per hour,
# so each roll is scaled down to keep how quickly parties form (and how often they win) unchanged.
INTEREST_REF_ROSTER: int = 25


def explorer_skill(handle: str) -> float:
    """Stable 0.70..1.40 combat strength for a named explorer (no saved state)."""
    return 0.70 + (zlib.crc32(f"wev|{handle}".encode()) % 71) / 100.0


def _seeded(*parts: Any) -> random.Random:
    return random.Random(zlib.crc32("|".join(str(p) for p in parts).encode()))


@dataclass(frozen=True)
class PlayerClaim:
    """Queued when an event ends so the game can pay the player (`WorldEventSim.pop_player_claim`)."""

    serial: int
    win: bool
    boss_xy: tuple[float, float]
    player_damage: int
    by_player: bool          # the player's own blows (or a party fight they joined) felled the boss
    live: bool = False       # the fight played out in front of the player; off-screen results pay the player nothing
    spec_id: str = ""        # `WorldEventSpec.event_id` that produced this claim (survives spec rotation)


@dataclass(frozen=True)
class EventResult:
    """A finished fight. Snapshotted because the sim clears the party and rotates `spec` as it resolves."""

    spec: WorldEventSpec
    win: bool
    party: tuple[str, ...]   # named explorers who fought (empty when the player slew the boss alone)


@dataclass(frozen=True)
class PlayerReward:
    """What a contributing player is owed. `items` are catalog ids (Renowned, maybe one Sacred)."""

    share: float
    win: bool
    xp_factor: float         # multiply the boss's base kill XP
    copper_legacy: int       # pass through `core.economy.scale_income`
    items: tuple[str, ...]
    deed_points: float


def contribution_share(spec: WorldEventSpec, player_damage: int) -> float:
    """The player's share (0..1) of the boss's HP dealt in real damage."""
    return max(0.0, min(1.0, float(player_damage) / max(1, spec.boss_hp_ref)))


def hoard_item_ids(spec: WorldEventSpec, serial: int, share: float, count_hint: int | None = None) -> tuple[str, ...]:
    """Seeded loot for a victory: `hoard_renowned` Renowned pieces, +1 for a top contribution, and a small chance
    of one Sacred piece that grows with contribution. Same (event, serial, share) -> same drops (no reload re-rolls)."""
    from assets.items import ITEM_CATALOG
    from assets.items.base import ItemRarity

    renowned = sorted(k for k, it in ITEM_CATALOG.items() if getattr(it, "rarity", None) == ItemRarity.RENOWNED)
    sacred = sorted(k for k, it in ITEM_CATALOG.items() if getattr(it, "rarity", None) == ItemRarity.SACRED)
    rng = _seeded(spec.event_id, serial, "hoard", round(share, 2))
    n = spec.hoard_renowned + (1 if share >= spec.top_share else 0) if count_hint is None else count_hint
    picks: list[str] = []
    pool = list(renowned)
    for _ in range(min(n, len(pool))):
        picks.append(pool.pop(rng.randrange(len(pool))))
    if sacred and rng.random() < spec.sacred_chance + spec.sacred_share_bonus * share:
        picks.append(rng.choice(sacred))
    return tuple(picks)


def compute_player_reward(spec: WorldEventSpec, serial: int, share: float, win: bool) -> PlayerReward | None:
    """Pure reward table. None when the player did not contribute enough (standing nearby earns nothing)."""
    if share < spec.qualify_share:
        return None
    scale = 0.4 + 0.6 * min(1.0, share / spec.top_share)  # 40% for a token effort .. 100% at a top contribution
    if not win:
        return PlayerReward(share, False, 0.0, 0, (), round(spec.player_deed_points * spec.wipe_deed_fraction * scale, 1))
    return PlayerReward(
        share=share,
        win=True,
        xp_factor=round(spec.xp_mult * scale, 3),
        copper_legacy=int(round(spec.copper_pot * scale)),
        items=hoard_item_ids(spec, serial, share),
        deed_points=round(spec.player_deed_points * scale, 1),
    )


@dataclass
class WorldEventState:
    """Everything that persists for the one event slot."""

    spec_id: str = OGRE_WARLORD_SPEC.event_id
    phase: str = "dormant"          # dormant | recruiting | mustering | engaged
    serial: int = 0                 # events started so far (seeds every roll)
    spawn_countdown: float = 0.0
    phase_hour: int = 0             # whole hours elapsed in recruiting
    muster_left: float = 0.0
    fight_left: float = 0.0
    leader: str = ""
    party: list[str] = field(default_factory=list)
    power: float = 0.0
    ratio: float = 0.0
    outcome: str = ""               # pre-rolled at engagement: "win" | "wipe"
    boss_alive: bool = False
    boss_hours_left: float = 0.0
    boss_hp_frac: float = 1.0
    player_damage: int = 0          # real damage the player side has dealt to this event's boss


class WorldEventSim:
    """Hourly world-event director. Chronicle/chat output is queued and drained by the owner."""

    def __init__(
        self,
        rng: random.Random | None = None,
        specs: dict[str, WorldEventSpec] | None = None,
        roster: tuple[str, ...] = WANDERER_HANDLES,
    ) -> None:
        self.rng: random.Random = rng if rng is not None else random.Random(1618033)
        self.specs: dict[str, WorldEventSpec] = dict(specs or EVENT_SPECS)
        self.roster: tuple[str, ...] = tuple(roster)
        self.state = WorldEventState()
        self.state.spawn_countdown = self._first_countdown(self.spec)
        self._accum: float = 0.0
        self.revision: int = 0                       # bumps whenever party/boss presence changes (render sync)
        self.live: bool = False                      # a player-near real-time fight is running (not saved)
        self.live_elapsed: float = 0.0
        self.total_events: int = 0
        self.total_victories: int = 0
        self.total_wipes: int = 0
        self._chronicle: list[tuple[str, str]] = []
        self._chat: list[tuple[str, str, str]] = []  # (kind "system"|"say", handle, text)
        self._victors: list[str] = []                 # handles who won the last fight (see `pop_victors`)
        self._results: list[EventResult] = []         # finished fights awaiting `EmergenceManager.settle_world_events`
        self.deed_sink: Callable[[str, float], None] | None = None  # `GuildSim.note_named_deed`, set by the owner
        self.boss_xy: tuple[float, float] | None = None  # live boss position, mirrored by the game each second
        self._claims: list[PlayerClaim] = []
        self.total_party_deeds: float = 0.0

    # ------------------------------------------------------------------ helpers
    @property
    def spec(self) -> WorldEventSpec:
        return self.specs.get(self.state.spec_id) or next(iter(self.specs.values()))

    def _first_countdown(self, spec: WorldEventSpec) -> float:
        return self.rng.uniform(spec.interval_hours * 0.25, spec.interval_hours)

    def _next_countdown(self, spec: WorldEventSpec) -> float:
        return max(24.0, spec.interval_hours + self.rng.uniform(-spec.jitter_hours, spec.jitter_hours))

    def _advance_next_spec(self) -> WorldEventSpec:
        """Rotate `state.spec_id` to the next registered world event once the current boss is gone."""
        keys = list(self.specs)
        if len(keys) > 1:
            try:
                idx = keys.index(self.state.spec_id)
            except ValueError:
                idx = -1
            self.state.spec_id = keys[(idx + 1) % len(keys)]
        return self.spec

    def _bump(self) -> None:
        self.revision += 1

    def _log(self, text: str, cat: str = "world") -> None:
        self._chronicle.append((cat, text))

    def _say(self, handle: str, text: str) -> None:
        self._chat.append(("say", handle, text))

    def _system(self, text: str) -> None:
        self._chat.append(("system", "", text))

    def pop_chronicle(self) -> list[tuple[str, str]]:
        out, self._chronicle = self._chronicle, []
        return out

    def pop_chat(self) -> list[tuple[str, str, str]]:
        out, self._chat = self._chat, []
        return out

    @property
    def phase(self) -> str:
        return self.state.phase

    @property
    def boss_alive(self) -> bool:
        return self.state.boss_alive

    def party_handles(self) -> list[str]:
        return list(self.state.party)

    def away_handles(self) -> set[str]:
        """Party members whose wanderer rigs must be hidden (off on the quest, not standing at the meet)."""
        if self.state.phase in ("recruiting", "mustering") or (self.state.phase == "engaged" and not self.live):
            return set(self.state.party)
        return set()

    def present_handles(self) -> list[str]:
        """Party members standing at the meet right now (live fight only)."""
        return list(self.state.party) if (self.live and self.state.phase == "engaged") else []

    def party_stand_positions(self) -> dict[str, tuple[float, float, float]]:
        """Arc around the meet point facing the boss: handle -> (x, z, facing_deg)."""
        spec = self.spec
        mx, mz = spec.meet
        face = math.degrees(math.atan2(spec.boss_pos[0] - mx, spec.boss_pos[1] - mz))
        party = self.state.party
        out: dict[str, tuple[float, float, float]] = {}
        n = max(1, len(party))
        for i, h in enumerate(party):
            off = (i - (n - 1) / 2.0) * 2.1
            out[h] = (mx + math.cos(math.radians(face)) * off, mz - math.sin(math.radians(face)) * off, face)
        return out

    # ------------------------------------------------------------------ hourly sim
    def tick_hours(self, dt_game_hours: float) -> list[tuple[str, str]]:
        """Advance the director; returns Chronicle `(category, text)` pairs (also queued chat via `pop_chat`)."""
        if dt_game_hours <= 0.0:
            return []
        self._accum += min(float(MAX_STEPS_PER_TICK), float(dt_game_hours))
        steps = 0
        while self._accum >= 1.0 and steps < MAX_STEPS_PER_TICK:
            self._accum -= 1.0
            steps += 1
            self._step_hour()
        return self.pop_chronicle()

    def _step_hour(self) -> None:
        st = self.state
        spec = self.spec
        if st.boss_alive and st.phase == "dormant":
            st.boss_hours_left -= 1.0
            if st.boss_hours_left <= 0.0:
                self._boss_withdraws(spec)
        if st.phase == "dormant":
            if not st.boss_alive:
                st.spawn_countdown -= 1.0
                if st.spawn_countdown <= 0.0:
                    self._start_event(spec)
        elif st.phase == "recruiting":
            self._recruit_hour(spec)
        elif st.phase == "mustering":
            st.muster_left -= 1.0
            if st.muster_left <= 0.0:
                self._engage(spec)
        elif st.phase == "engaged":
            if not self.live:
                st.fight_left -= 1.0
                if st.fight_left <= 0.0:
                    self._resolve(spec)

    def _start_event(self, spec: WorldEventSpec) -> None:
        st = self.state
        st.serial += 1
        self.total_events += 1
        st.phase = "recruiting"
        st.phase_hour = 0
        st.leader = ""
        st.party = []
        st.power = st.ratio = 0.0
        st.outcome = ""
        st.boss_alive = True
        st.boss_hp_frac = 1.0
        st.player_damage = 0
        st.boss_hours_left = float(spec.recruit_hours + spec.muster_hours + spec.fight_hours + spec.linger_hours)
        text = spec.fmt(spec.announce)
        self._system(text)
        self._log(text)
        self._bump()

    def _recruit_hour(self, spec: WorldEventSpec) -> None:
        st = self.state
        st.phase_hour += 1
        rng = _seeded(spec.event_id, st.serial, "recruit", st.phase_hour)
        free = [h for h in self.roster if h not in st.party]
        rng.shuffle(free)
        crowd = min(1.0, INTEREST_REF_ROSTER / max(1, len(self.roster)))
        for h in free:
            if len(st.party) >= spec.max_party:
                break
            skill = explorer_skill(h)
            if not st.leader:
                if rng.random() < spec.lead_interest * skill * crowd:
                    st.leader = h
                    st.party.append(h)
                    self._say(h, spec.fmt(rng.choice(spec.leader_lines)))
                    self._log(f"{h} rallied explorers to hunt the {spec.title} in the {spec.zone_label}.")
                    self._bump()
            elif rng.random() < spec.join_interest * skill * crowd:
                st.party.append(h)
                self._say(h, spec.fmt(rng.choice(spec.join_lines)))
                self._bump()
        if len(st.party) >= spec.max_party or st.phase_hour >= spec.recruit_hours:
            self._close_recruiting(spec)

    def _party_power(self) -> float:
        return sum(explorer_skill(h) for h in self.state.party)

    def _disband(self, spec: WorldEventSpec, why: str) -> None:
        st = self.state
        st.phase = "dormant"
        st.party = []
        st.leader = ""
        st.spawn_countdown = self._next_countdown(spec)
        st.boss_hours_left = float(spec.linger_hours)
        self._log(why)
        self._bump()

    def _close_recruiting(self, spec: WorldEventSpec) -> None:
        st = self.state
        n = len(st.party)
        if n < spec.min_party:
            who = f"{st.leader} " if st.leader else ""
            self._disband(spec, (
                f"{who}could not raise a party for the {spec.title}; the {spec.zone_label} stayed quiet."
                if who else f"No one answered the call against the {spec.title} in the {spec.zone_label}."
            ))
            return
        st.power = self._party_power()
        st.ratio = st.power / max(0.1, spec.power_needed)
        if st.ratio < 1.0:
            go = _seeded(spec.event_id, st.serial, "nerve").random() < UNDERPOWERED_GO_CHANCE
            if not go:
                names = ", ".join(st.party[:3])
                self._say(st.leader, f"We're too few for the {spec.title}. Let's think this over.")
                self._disband(spec, f"{names} weighed the {spec.title} and reconsidered; the hunt was called off.")
                return
            self._say(st.leader, f"It's a gamble, but we go anyway. Meet {spec.meet_label}.")
        st.phase = "mustering"
        st.muster_left = float(spec.muster_hours)
        names = ", ".join(st.party)
        self._say(st.leader, spec.fmt(spec.muster_lines[0], hours=spec.muster_hours))
        self._log(f"A party of {n} ({names}) set out to meet {spec.meet_label} and face the {spec.title}.")
        self._bump()

    def win_chance(self) -> float:
        return max(0.03, min(0.92, 0.7 * self.state.ratio ** 2))

    def _engage(self, spec: WorldEventSpec) -> None:
        st = self.state
        st.phase = "engaged"
        st.fight_left = float(spec.fight_hours)
        roll = _seeded(spec.event_id, st.serial, "fight").random()
        st.outcome = "win" if roll < self.win_chance() else "wipe"
        self.live = False
        self.live_elapsed = 0.0
        self._bump()

    # ------------------------------------------------------------------ live (player-near) fight
    def _live_profile(self) -> tuple[float, float, float, float, int]:
        """Seeded per-event live fight pacing: `(duration_s, wipe_floor, curve_exp, wave_amp, wave_cycles)`.

        Deterministic per `(event_id, serial, outcome)` so reloads match, yet varied across attempts and party ratios.
        """
        st = self.state
        spec = self.spec
        ratio = max(0.25, st.ratio if st.ratio > 0.0 else 1.0)
        rng = _seeded(spec.event_id, st.serial, "live_profile", st.outcome or "win")
        if st.outcome == "wipe":
            pace = max(0.58, min(1.08, 0.56 + 0.34 * ratio))
            dur = max(26.0, min(66.0, (LIVE_FIGHT_SECONDS * pace) * rng.uniform(0.76, 1.16)))
        else:
            pace = max(0.80, min(1.38, 0.78 + 0.24 * ratio))
            dur = max(32.0, min(74.0, (LIVE_FIGHT_SECONDS / pace) * rng.uniform(0.74, 1.18)))
        base_floor = max(0.28, min(0.76, 0.86 - 0.30 * ratio))
        wipe_floor = max(0.22, min(0.84, base_floor + rng.uniform(-0.10, 0.10)))
        curve_exp = rng.uniform(0.72, 1.38)
        wave_amp = rng.uniform(0.02, 0.14)
        wave_cycles = rng.choice((2, 3, 4))
        return dur, wipe_floor, curve_exp, wave_amp, wave_cycles

    @property
    def live_duration(self) -> float:
        """Real-time duration (seconds) for the current live fight (varies by party strength and event serial)."""
        return self._live_profile()[0]

    @property
    def live_wipe_floor(self) -> float:
        """Lowest boss HP fraction a wiping party reaches on this attempt (varies by party strength and serial)."""
        return self._live_profile()[1]

    def retreated_handles(self) -> set[str]:
        """Party members currently pulling back toward the meet point during a live fight.

        On a wipe, members break one by one in the second half of the fight; on a win, at most one explorer may
        briefly disengage to catch their breath before rejoining.
        """
        st = self.state
        if not self.live or st.phase != "engaged" or not st.party:
            return set()
        u = max(0.0, min(1.0, self.live_elapsed / max(1.0, self.live_duration)))
        rng = _seeded(self.spec.event_id, st.serial, "live_retreat", st.outcome or "win")
        if st.outcome == "wipe":
            # Lower-skill explorers tend to break first, staggered across u in [0.38, 0.92].
            order = sorted(st.party, key=lambda h: explorer_skill(h) + rng.uniform(-0.25, 0.25))
            n = len(order)
            out: set[str] = set()
            for i, h in enumerate(order):
                thresh = 0.38 + (0.54 * i / max(1, n - 1)) if n > 1 else 0.72
                if u >= thresh:
                    out.add(h)
            return out
        if len(st.party) >= 4 and rng.random() < 0.45:
            who = rng.choice(st.party)
            t0 = rng.uniform(0.32, 0.58)
            if t0 <= u <= t0 + 0.16:
                return {who}
        return set()

    def begin_live_fight(self) -> bool:
        """The player is close: stage the fight on screen. Returns False when no fight is staged."""
        if self.state.phase != "engaged" or self.live:
            return False
        self.live = True
        self.live_elapsed = 0.0
        spec = self.spec
        if self.state.party:
            self._say(self.state.party[0], spec.fmt("For the realm! Take down the {title}!"))
        self._bump()
        return True

    def abort_live_fight(self) -> None:
        if self.live:
            self.live = False
            self._bump()

    def live_boss_hp_frac(self) -> float:
        """Scripted boss HP fraction at the current live-fight progress (the party's contribution)."""
        dur, wipe_floor, curve_exp, wave_amp, wave_cycles = self._live_profile()
        u = max(0.0, min(1.0, self.live_elapsed / max(1.0, dur)))
        # Monotonically non-decreasing wave-modulated progress in [0, 1] (wave_amp < 1 keeps derivative > 0).
        two_pi_k = 2.0 * math.pi * wave_cycles
        w_lin = max(0.0, min(1.0, u - (wave_amp / two_pi_k) * math.sin(two_pi_k * u)))
        w = w_lin ** curve_exp
        if self.state.outcome == "win":
            return 1.0 - w
        return 1.0 - (1.0 - wipe_floor) * w

    def advance_live_fight(self, dt_real: float) -> float | None:
        """Advance the real-time fight; returns the scripted HP fraction, or None once it resolves."""
        if not self.live:
            return None
        self.live_elapsed += max(0.0, dt_real)
        if self.live_elapsed >= self.live_duration:
            self.live = False
            self._resolve(self.spec, live=True)
            return None
        return self.live_boss_hp_frac()

    # ------------------------------------------------------------------ resolution
    def _resolve(self, spec: WorldEventSpec, live: bool = False) -> None:
        st = self.state
        party = list(st.party)
        names = ", ".join(party)
        lead = st.leader or (party[0] if party else "")
        if st.outcome == "win":
            self.total_victories += 1
            self._log(f"{lead}'s party of {len(party)} ({names}) felled the {spec.title} in the {spec.zone_label}!")
            self._say(lead, spec.fmt(self.rng.choice(spec.win_lines)))
            self._system(f"The {spec.title} has been slain in the {spec.zone_label}!")
            st.boss_alive = False
            st.boss_hours_left = 0.0
            st.boss_hp_frac = 0.0
        else:
            self.total_wipes += 1
            self._log(f"{lead}'s party was routed by the {spec.title} in the {spec.zone_label}.")
            self._say(lead, spec.fmt(self.rng.choice(spec.wipe_lines)))
            st.boss_hours_left = float(spec.linger_hours)
            st.boss_hp_frac = min(st.boss_hp_frac, self.live_wipe_floor if live else WIPE_BOSS_FLOOR)  # the party at least chipped it
        self._victors = list(party) if st.outcome == "win" else []
        self._finish(spec, win=(st.outcome == "win"), party=party, leader=lead, by_player=False, live=live)
        st.phase = "dormant"
        st.party = []
        st.leader = ""
        st.outcome = ""
        next_spec = self._advance_next_spec() if not st.boss_alive else spec
        st.spawn_countdown = self._next_countdown(next_spec)
        self._bump()

    def pop_victors(self) -> list[str]:
        out, self._victors = list(self._victors), []
        return out

    def pop_results(self) -> list[EventResult]:
        out, self._results = self._results, []
        return out

    # ------------------------------------------------------------------ rewards & deeds
    def _finish(
        self, spec: WorldEventSpec, *, win: bool, party: list[str], leader: str, by_player: bool, live: bool = False
    ) -> None:
        """An event just ended: pay the named party's guild deeds now and queue a claim for the player."""
        if party:
            self._award_party_deeds(spec, party, leader, win)
        self._results.append(EventResult(spec, win, tuple(party)))
        st = self.state
        self._claims.append(
            PlayerClaim(
                st.serial, win, self.boss_xy or spec.boss_pos, int(st.player_damage), by_player,
                live or by_player, spec.event_id,
            )
        )
        del self._claims[:-4]

    def _award_party_deeds(self, spec: WorldEventSpec, party: list[str], leader: str, win: bool) -> float:
        """Realm Leaders deeds (and the member's guild Moot points) for the named explorers who fought.

        A victory pays `party_deed_points` x the member's skill (the leader a bonus); a wipe pays a small fraction.
        """
        total = 0.0
        frac = 1.0 if win else spec.wipe_deed_fraction
        for h in party:
            pts = spec.party_deed_points * explorer_skill(h) * frac * (spec.leader_deed_bonus if h == leader else 1.0)
            if self.deed_sink is not None:
                self.deed_sink(h, pts)
            total += pts
        self.total_party_deeds += total
        if win:
            self._log(f"The guild halls tallied {total:.0f} deeds for {leader or party[0]}'s party.", "world")
        return total

    def pop_player_claim(self) -> PlayerClaim | None:
        """Oldest unpaid claim for the player (win or wipe), or None."""
        return self._claims.pop(0) if self._claims else None

    def _boss_withdraws(self, spec: WorldEventSpec) -> None:
        st = self.state
        st.boss_alive = False
        st.boss_hours_left = 0.0
        self._log(f"The {spec.title} withdrew from the {spec.zone_label}, unbeaten.")
        next_spec = self._advance_next_spec()
        st.spawn_countdown = self._next_countdown(next_spec)
        self._bump()

    def note_boss_slain(self, by_player: bool = True) -> None:
        """The 3D boss died outside the scripted party result (the player, or the player joining a live fight)."""
        st = self.state
        if not st.boss_alive:
            return
        spec = self.spec
        party = list(st.party)
        in_fight = st.phase == "engaged" and self.live
        lead = st.leader or (party[0] if party else "")
        if by_player and in_fight and party:
            self._log(f"You and {', '.join(party)} brought down the {spec.title} in the {spec.zone_label}.")
            self.total_victories += 1
            self._victors = list(party)
            self._finish(spec, win=True, party=party, leader=lead, by_player=True)
        elif by_player:
            self._log(f"You slew the {spec.title} in the {spec.zone_label}.")
            self.total_victories += 1
            if party:
                self._say(party[0], spec.fmt("The {title} is already dead? Someone beat us to it."))
            self._finish(spec, win=True, party=[], leader="", by_player=True)
        st.boss_alive = False
        st.boss_hours_left = 0.0
        st.boss_hp_frac = 0.0
        st.phase = "dormant"
        st.party = []
        st.leader = ""
        st.outcome = ""
        next_spec = self._advance_next_spec()
        st.spawn_countdown = self._next_countdown(next_spec)
        self.live = False
        self._bump()

    # ------------------------------------------------------------------ debug / testing (`/worldevent`)
    DEBUG_USAGE = "Usage: /worldevent [spawn [event_id] | list | party | status | skip | win | wipe | clear]"

    def debug_command(self, arg: str = "") -> str:
        """Drive the director by hand for testing; returns a one-line report for the chat log."""
        st = self.state
        spec = self.spec
        parts = (arg or "spawn").strip().lower().split(None, 1)
        cmd = parts[0] if parts else "spawn"
        extra = parts[1].strip() if len(parts) > 1 else ""
        if cmd == "list":
            listing = ", ".join(f"{sid} ({sp.title})" for sid, sp in self.specs.items())
            return f"World events: {listing}."
        if cmd in ("status", "?"):
            return (
                f"World event '{spec.event_id}': phase={st.phase}, boss={'up' if st.boss_alive else 'down'}, "
                f"party={len(st.party)} ({', '.join(st.party) or '-'}), ratio={st.ratio:.2f}, "
                f"outcome={st.outcome or '-'}, next in {max(0.0, st.spawn_countdown):.0f}h."
            )
        if cmd == "spawn":
            if st.phase != "dormant":
                return f"A {spec.title} event is already under way (phase: {st.phase}). Try /worldevent skip."
            if extra:
                if extra not in self.specs:
                    valid = ", ".join(self.specs)
                    return f"Unknown world event '{extra}'. Available: {valid}."
                st.spec_id = extra
                spec = self.spec
            if st.boss_alive:
                st.boss_alive = False  # let a lingering boss be replaced by a fresh announcement
            self._start_event(spec)
            return f"Triggered the {spec.title} world event."
        if cmd == "party":
            if st.phase != "recruiting":
                return "Only a recruiting event can be filled; use /worldevent spawn first."
            free = [h for h in self.roster if h not in st.party]
            _seeded(spec.event_id, st.serial, "debug-party").shuffle(free)
            for h in free[: max(0, spec.max_party - len(st.party))]:
                st.party.append(h)
            st.leader = st.leader or st.party[0]
            self._close_recruiting(spec)
            return f"Filled the party ({len(st.party)}); phase is now {st.phase}."
        if cmd == "skip":
            if st.phase == "dormant":
                return "Nothing to skip; use /worldevent spawn."
            phase = st.phase
            if phase == "engaged" and self.live:
                self.live_elapsed = self.live_duration
                self.advance_live_fight(0.0)
            else:
                for _ in range(24):
                    self._step_hour()
                    if self.state.phase != phase:
                        break
            return f"Skipped ahead: {phase} -> {self.state.phase}."
        if cmd in ("win", "wipe"):
            if st.phase != "engaged":
                return "Only an engaged fight can be forced; use /worldevent skip until the party musters."
            st.outcome = cmd
            return f"The coming fight will end in a {cmd}."
        if cmd == "clear":
            st.phase = "dormant"
            st.party = []
            st.leader = ""
            st.boss_alive = False
            st.boss_hours_left = 0.0
            st.spawn_countdown = self._next_countdown(spec)
            self.live = False
            self._bump()
            return f"Cleared the {spec.title} event."
        return self.DEBUG_USAGE

    # ------------------------------------------------------------------ flavor
    def sample_rumor(self, rng: random.Random | None = None) -> str | None:
        """A line NPCs can drop in passing about the current event (None when nothing is happening)."""
        st = self.state
        spec = self.spec
        if not st.boss_alive and st.phase == "dormant":
            return None
        article = "an" if spec.title[:1].lower() in "aeiou" else "a"
        if st.phase == "recruiting":
            return f"folk say {article} {spec.title} stalks the {spec.zone_label} and explorers are gathering a party"
        if st.phase in ("mustering", "engaged"):
            return f"a party is heading for the {spec.title} in the {spec.zone_label}"
        return f"the {spec.title} still prowls the {spec.zone_label}"

    # ------------------------------------------------------------------ persistence
    def to_dict(self) -> dict[str, Any]:
        st = self.state
        return {
            "spec_id": st.spec_id,
            "phase": st.phase,
            "serial": st.serial,
            "spawn_countdown": round(st.spawn_countdown, 3),
            "phase_hour": st.phase_hour,
            "muster_left": round(st.muster_left, 3),
            "fight_left": round(st.fight_left, 3),
            "leader": st.leader,
            "party": list(st.party),
            "power": round(st.power, 3),
            "ratio": round(st.ratio, 3),
            "outcome": st.outcome,
            "boss_alive": bool(st.boss_alive),
            "boss_hours_left": round(st.boss_hours_left, 3),
            "boss_hp_frac": round(st.boss_hp_frac, 3),
            "player_damage": int(st.player_damage),
            "accum": round(self._accum, 3),
            "totals": [self.total_events, self.total_victories, self.total_wipes],
            "party_deeds": round(self.total_party_deeds, 1),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        st = WorldEventState()
        sid = str(data.get("spec_id", st.spec_id))
        st.spec_id = sid if sid in self.specs else next(iter(self.specs))
        phase = str(data.get("phase", "dormant"))
        st.phase = phase if phase in ("dormant", "recruiting", "mustering", "engaged") else "dormant"
        st.serial = max(0, int(data.get("serial", 0) or 0))
        st.spawn_countdown = float(data.get("spawn_countdown", self.state.spawn_countdown) or 0.0)
        st.phase_hour = max(0, int(data.get("phase_hour", 0) or 0))
        st.muster_left = float(data.get("muster_left", 0.0) or 0.0)
        st.fight_left = float(data.get("fight_left", 0.0) or 0.0)
        st.leader = str(data.get("leader", "") or "")
        st.party = [str(h) for h in (data.get("party") or []) if str(h) in self.roster][:12]
        st.power = float(data.get("power", 0.0) or 0.0)
        st.ratio = float(data.get("ratio", 0.0) or 0.0)
        st.outcome = str(data.get("outcome", "") or "")
        st.boss_alive = bool(data.get("boss_alive", False))
        st.boss_hours_left = float(data.get("boss_hours_left", 0.0) or 0.0)
        st.boss_hp_frac = max(0.05, min(1.0, float(data.get("boss_hp_frac", 1.0) or 1.0)))
        st.player_damage = max(0, int(data.get("player_damage", 0) or 0))
        if st.phase != "dormant" and not st.boss_alive:
            st.phase = "dormant"
            st.party = []
        self.state = st
        self._accum = max(0.0, min(0.99, float(data.get("accum", 0.0) or 0.0)))
        totals = data.get("totals") or [0, 0, 0]
        try:
            self.total_events, self.total_victories, self.total_wipes = (int(totals[0]), int(totals[1]), int(totals[2]))
        except (TypeError, ValueError, IndexError):
            pass
        try:
            self.total_party_deeds = max(0.0, float(data.get("party_deeds", 0.0) or 0.0))
        except (TypeError, ValueError):
            self.total_party_deeds = 0.0
        self.live = False
        self.live_elapsed = 0.0
        self._bump()
