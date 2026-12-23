"""Zero-GPU unified pool of ~300 virtual explorers (LOD 2+) with staggered phase-wheel ticks.

Gives mesa-adventure a persistent latent-MMO atmosphere — shifting markets, thinning fishing holes,
clearing stale notice-board postings, and occasionally chiming into general chat — with zero
Ursina/Panda3D entities, zero VRAM cost, and zero top-of-the-hour frame-time spikes.
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field
from typing import Any

from core.explorer_roster import TOWNSFOLK_NAMES, WANDERER_HANDLES
from core.market import GOOD_BASE_COPPER, PURSE_CAP_MULT, PURSE_RECOVERY
from core.weather_fronts import active_weather_fronts

SLOTS_PER_HOUR: int = 60
DEFAULT_POOL_SIZE: int = 300
# Explorer savings (auction funds), in copper.
SAVINGS_START_MIN = 1_500
SAVINGS_START_SPAN = 6_000
SAVINGS_PER_HOUR = 25           # x skill, while gathering or trading
SAVINGS_CAP = 20_000            # wages stop here; auction sales may carry an explorer past it
DEFAULT_CHAT_ELIGIBLE: int = 100
MAX_SLOTS_PER_TICK: int = 72 * SLOTS_PER_HOUR
MAX_PENDING_CHATS: int = 12

# Share of the calibrated ~15.1 raw units/hr baseline supply routed through virtual explorers
# when active; the remaining 20% stays on the 20 LOD 1 handles in `core.market.GATHERERS`.
TARGET_RAW_SUPPLY_PER_HOUR: float = 15.1
VIRTUAL_SUPPLY_SHARE: float = 0.80

STALE_NOTICE_HOURS: float = 72.0

# Guild loyalty: explorers lean toward their guild's focus trade (see `core.guilds.GuildSim.bind`).
GUILD_LOYALTY_BIAS: float = 1.18


# Night / dusk-dawn activity levels. Kept gentle: supply is price-sensitive, so a deep night trough would put a
# predictable (exploitable) daily cycle into vendor prices.
NIGHT_REST: float = 0.55
TWILIGHT_REST: float = 0.85


def day_rhythm(hour_of_day: float) -> float:
    """Raw activity level by clock hour: busy by day, slower at dusk/dawn, mostly resting at night."""
    h = float(hour_of_day) % 24.0
    if 7.0 <= h < 19.0:
        return 1.0
    if 22.0 <= h or h < 5.0:
        return NIGHT_REST
    return TWILIGHT_REST


# Mean of `day_rhythm` over a day, so `rhythm_factor` averages exactly 1.0 and supply stays calibrated.
_RHYTHM_MEAN: float = sum(day_rhythm(i + 0.5) for i in range(24)) / 24.0


def rhythm_factor(hour_of_day: float, phase_slot: int = 0) -> float:
    """Normalised (mean 1.0) day/night activity multiplier; `phase_slot` staggers early birds / night owls."""
    offset = ((int(phase_slot) % 9) - 4) * 0.4
    return day_rhythm(hour_of_day + offset) / _RHYTHM_MEAN

BIOME_KEYS: tuple[str, ...] = (
    "valley",
    "mesa",
    "coast",
    "alpine",
    "taiga",
    "badlands",
    "fen",
    "hollow",
    "caldera",
    "dwarven",
    "prairie",
    "dark_forest",
    "crownwatch",
)
_BIOME_TO_IDX: dict[str, int] = {b: i for i, b in enumerate(BIOME_KEYS)}

BIOME_PRETTY: dict[str, str] = {
    "valley": "Emerald Valley",
    "mesa": "Red-Rock Mesa",
    "coast": "Coral Cove",
    "alpine": "Alpine Peaks",
    "taiga": "Boreal Taiga",
    "badlands": "Petrified Badlands",
    "fen": "Lantern Fen",
    "hollow": "Mushroom Hollow",
    "caldera": "Obsidian Caldera",
    "dwarven": "Dwarven Mountains",
    "prairie": "Golden Prairie",
    "dark_forest": "Dark Forest",
    "crownwatch": "Crownwatch Village",
}

ACTIVITY_KEYS: tuple[str, ...] = ("mine", "fish", "herb", "trade", "idle", "hunt")   # saved by index: append only
_ACTIVITY_TO_IDX: dict[str, int] = {a: i for i, a in enumerate(ACTIVITY_KEYS)}

ACTIVITY_TO_GOOD: dict[str, str] = {"mine": "ore", "fish": "fish", "herb": "herbs", "hunt": "hides"}
GOOD_TO_ACTIVITY: dict[str, str] = {"ore": "mine", "fish": "fish", "herbs": "herb", "hides": "hunt"}

# Biomes naturally strong in each raw resource (used for initial affinity & migration targets).
GOOD_BIOMES: dict[str, tuple[str, ...]] = {
    "ore": ("dwarven", "mesa", "caldera", "badlands", "alpine"),
    "herbs": ("fen", "hollow", "prairie", "dark_forest", "valley", "taiga", "mesa", "badlands"),
    "fish": ("coast", "valley", "taiga", "alpine", "fen", "mesa"),
    "hides": ("taiga", "alpine", "dark_forest", "valley"),
}

_BIOME_PRIMARY_GOOD: dict[str, str] = {
    "dwarven": "ore",
    "mesa": "ore",
    "caldera": "ore",
    "badlands": "ore",
    "fen": "herbs",
    "hollow": "herbs",
    "prairie": "herbs",
    "dark_forest": "herbs",
    "coast": "fish",
    "valley": "fish",
    "taiga": "fish",
    "alpine": "fish",
    "crownwatch": "herbs",
}

PERSONALITIES: tuple[str, ...] = ("chill", "hype", "zen")

# Reserved handles/names from LOD 1 `_RAW_WANDERER_ROSTER`, `GATHERERS`, and `TownsfolkNPC`
# so virtual explorer handles never collide with rendered characters.
RESERVED_HANDLES: frozenset[str] = frozenset(WANDERER_HANDLES) | frozenset(TOWNSFOLK_NAMES)

_HANDLE_PREFIXES: tuple[str, ...] = (
    "amber", "ash", "aspen", "birch", "bramble", "brook", "cedar", "cinder",
    "cliff", "cloud", "clover", "cobalt", "copper", "creek", "crest", "crisp",
    "dawn", "dew", "drift", "dune", "dusk", "ember", "fern", "flint",
    "gale", "glade", "glen", "granite", "hazel", "heath", "hollow", "ivy",
    "jade", "juniper", "kelp", "kestrel", "larch", "lichen", "linden", "loam",
    "maple", "marsh", "meadow", "mist", "moss", "nettle", "oak", "ochre",
    "pebble", "quartz", "reed", "ridge", "river", "rock", "rush", "sage",
    "shale", "silt", "slate", "sorrel", "spruce", "stone", "stream", "thistle",
    "timber", "vale", "willow", "yarrow",
)

_HANDLE_SUFFIXES: tuple[str, ...] = (
    "alder", "arlo", "bren", "cairn", "callum", "cove", "dale", "darcy",
    "eddie", "ellis", "enid", "faye", "fern", "flint", "gale", "garth",
    "hale", "harlow", "hart", "hollis", "jules", "keir", "kit", "lark",
    "len", "lin", "lowell", "lyra", "maren", "marlo", "milo", "mira",
    "nell", "nico", "nolan", "orla", "owen", "pax", "perry", "quinn",
    "rae", "remy", "ren", "rory", "row", "rue", "soren", "tate",
    "tess", "theo", "toby", "vera", "wade", "wynn",
)


def hash_stable(text: str) -> int:
    """Deterministic 32-bit unsigned hash (independent of PYTHONHASHSEED)."""
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


@dataclass(slots=True)
class VirtualExplorer:
    """Compact background explorer record (~200 bytes, zero 3D/GPU state)."""

    # Immutable identity (reconstructed deterministically from seed + index)
    handle: str
    home_biome: str
    personality: str
    phase_slot: int
    affinity_good: str
    chat_eligible: bool

    # Mutable state (persisted compactly)
    current_biome: str
    activity: str
    skill: float
    purse_copper: int
    chat_cooldown_hours: float = 0.0
    # Transient (not saved): hours left on an off-screen delve (see `core.living_dungeons`), and deed points
    # earned by it that `core.guilds` consumes on its next scoring hour.
    away_hours: float = 0.0
    bonus_deeds: float = 0.0
    # Banked coin: the real balance behind auction bids, buyouts, listing fees and sales (`core.auction_house`).
    savings_copper: int = 0


@dataclass(slots=True)
class VirtualChatCandidate:
    """Event-grounded chat candidate emitted by a chat-eligible virtual explorer."""

    handle: str
    biome: str
    biome_pretty: str
    text: str
    trigger: str  # "notice" | "ecology" | "market" | "rare"
    reply_hint: str = ""


@dataclass(slots=True)
class VirtualTickResult:
    """Summary returned by `VirtualExplorerSim.tick_hours`."""

    slots_processed: int = 0
    explorers_processed: int = 0
    claimed_notices: list[tuple[str, str]] = field(default_factory=list)
    history_lines: list[tuple[str, str]] = field(default_factory=list)


def _generate_roster(
    seed: int,
    pool_size: int = DEFAULT_POOL_SIZE,
    chat_eligible_count: int = DEFAULT_CHAT_ELIGIBLE,
) -> list[VirtualExplorer]:
    """Deterministically build the unified LOD 2+ virtual explorer pool."""
    rng = random.Random(int(seed) ^ 0x5A17C3)
    used_handles: set[str] = set(RESERVED_HANDLES)
    explorers: list[VirtualExplorer] = []

    # Target initial affinity distribution calibrated to MarketSim's raw demand ratios:
    # ore ~27%, herbs ~39%, fish ~29%, hides ~4.5%
    good_weights = ("ore", "herbs", "fish", "hides")
    good_probs = (0.272, 0.392, 0.291, 0.045)

    n_chat = max(0, min(pool_size, int(chat_eligible_count)))

    for idx in range(pool_size):
        # Generate a unique handle with zero collision against LOD 1 / townsfolk
        handle = ""
        for attempt in range(40):
            p = _HANDLE_PREFIXES[rng.randrange(len(_HANDLE_PREFIXES))]
            s = _HANDLE_SUFFIXES[rng.randrange(len(_HANDLE_SUFFIXES))]
            cand = f"{p}_{s}" if attempt < 20 else f"{p}_{s}{rng.randrange(10, 99)}"
            if cand not in used_handles and p != s:
                handle = cand
                break
        if not handle:
            handle = f"wanderer_{idx + 100}"
        used_handles.add(handle)

        affinity = rng.choices(good_weights, weights=good_probs, k=1)[0]
        home_choices = GOOD_BIOMES[affinity]
        home_biome = rng.choice(home_choices)
        personality = rng.choice(PERSONALITIES)
        phase_slot = hash_stable(handle) % SLOTS_PER_HOUR
        chat_eligible = idx < n_chat

        # ~82% active gatherers, ~10% trade, ~8% idle
        roll = rng.random()
        if roll < 0.82:
            activity = GOOD_TO_ACTIVITY[affinity]
        elif roll < 0.92:
            activity = "trade"
        else:
            activity = "idle"

        # Skill centered at 1.0 (0.75..1.25) so mean throughput stays calibrated
        skill = round(rng.uniform(0.75, 1.25), 3)
        purse = rng.randint(320, 620)
        explorers.append(
            VirtualExplorer(
                handle=handle,
                home_biome=home_biome,
                personality=personality,
                phase_slot=phase_slot,
                affinity_good=affinity,
                chat_eligible=chat_eligible,
                current_biome=home_biome,
                activity=activity,
                skill=skill,
                purse_copper=purse,
                # Derived from the handle (not `rng`) so existing rosters stay identical.
                savings_copper=int((SAVINGS_START_MIN + hash_stable(f"savings:{handle}") % SAVINGS_START_SPAN) * skill),
                chat_cooldown_hours=rng.uniform(0.0, 3.0),
            )
        )
    return explorers


class VirtualExplorerSim:
    """Unified LOD 2+ virtual explorer simulation with 60-slot staggered phase-wheel ticks."""

    def __init__(
        self,
        seed: int | None = None,
        pool_size: int = DEFAULT_POOL_SIZE,
        chat_eligible_count: int = DEFAULT_CHAT_ELIGIBLE,
    ) -> None:
        self.seed: int = int(seed) if seed is not None else random.randint(1, 2_147_483_647)
        self.pool_size: int = max(1, int(pool_size))
        self.chat_eligible_count: int = max(0, min(self.pool_size, int(chat_eligible_count)))
        self.rng: random.Random = random.Random(self.seed + 31337)
        self.explorers: list[VirtualExplorer] = _generate_roster(
            self.seed, self.pool_size, self.chat_eligible_count
        )
        self._buckets: tuple[list[int], ...] = self._build_buckets()
        self._current_slot: int = 0
        self._slot_accum: float = 0.0
        self.pending_chats: list[VirtualChatCandidate] = []
        self._last_migration_biome: str = ""
        self._migration_history_cd_hours: float = 0.0
        # Optional `callable(explorer) -> activity key`: the explorer's guild focus (set by `GuildSim.bind`).
        self.loyalty_focus: Any = None

    def _build_buckets(self) -> tuple[list[int], ...]:
        buckets: list[list[int]] = [[] for _ in range(SLOTS_PER_HOUR)]
        for i, ex in enumerate(self.explorers):
            buckets[ex.phase_slot % SLOTS_PER_HOUR].append(i)
        return tuple(buckets)

    def active_gatherer_count(self) -> int:
        return sum(1 for ex in self.explorers if ex.activity in ACTIVITY_TO_GOOD)

    def biome_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for ex in self.explorers:
            counts[ex.current_biome] = counts.get(ex.current_biome, 0) + 1
        return counts

    def crowd_summary(self) -> tuple[str, int, str] | None:
        """Return `(most_crowded_biome, count, dominant_activity)` or None if empty."""
        if not self.explorers:
            return None
        counts = self.biome_counts()
        top_biome, top_n = max(counts.items(), key=lambda kv: kv[1])
        act_counts: dict[str, int] = {}
        for ex in self.explorers:
            if ex.current_biome == top_biome and ex.activity in ACTIVITY_TO_GOOD:
                act_counts[ex.activity] = act_counts.get(ex.activity, 0) + 1
        dom_act = max(act_counts.items(), key=lambda kv: kv[1])[0] if act_counts else "trade"
        return top_biome, top_n, dom_act

    def sample_crowd_rumor(self, rng: random.Random | None = None) -> str | None:
        """Short rumor summarizing where the realm's virtual explorers are gathering."""
        summary = self.crowd_summary()
        if summary is None:
            return None
        biome, count, dom_act = summary
        if count < max(6, self.pool_size // 12):
            return None
        pretty = BIOME_PRETTY.get(biome, biome.replace("_", " ").title())
        r = rng or self.rng
        role_word = {
            "mine": "prospectors",
            "fish": "anglers",
            "herb": "foragers",
            "hunt": "hunters",
            "trade": "traders",
        }.get(dom_act, "explorers")
        frac = count / max(1, len(self.explorers))
        share_word = "half" if frac >= 0.45 else ("a third of" if frac >= 0.28 else "a good many of")
        templates = (
            f"word is {share_word} the {role_word} in the realm are out in {pretty} right now",
            f"travelers say {pretty} is packed with {role_word} today",
            f"saw a steady stream of {role_word} heading toward {pretty} since dawn",
        )
        return r.choice(templates)

    def pop_chat_candidate(self) -> VirtualChatCandidate | None:
        if not self.pending_chats:
            return None
        return self.pending_chats.pop(0)

    def pick_reply_peer(
        self,
        exclude_handle: str,
        biome: str,
        rng: random.Random | None = None,
    ) -> VirtualExplorer | None:
        """Pick a second chat-eligible virtual explorer for a brief 2-beat micro-exchange."""
        r = rng or self.rng
        same_biome = [
            ex for ex in self.explorers
            if ex.chat_eligible and ex.handle != exclude_handle and ex.current_biome == biome
        ]
        if same_biome:
            return r.choice(same_biome)
        others = [
            ex for ex in self.explorers
            if ex.chat_eligible and ex.handle != exclude_handle
        ]
        return r.choice(others) if others else None

    def tick_hours(
        self,
        dt_game_hours: float,
        market: Any = None,
        ecology: Any = None,
        emergence: Any = None,
        hour_of_day: float | None = None,
    ) -> VirtualTickResult:
        """Advance the 60-slot phase wheel by `dt_game_hours`, processing only crossed slots."""
        res = VirtualTickResult()
        if dt_game_hours <= 0.0 or not self.explorers:
            return res

        self._slot_accum += float(dt_game_hours) * SLOTS_PER_HOUR
        steps = min(MAX_SLOTS_PER_TICK, int(self._slot_accum))
        if steps <= 0:
            return res
        self._slot_accum = 0.0 if steps >= MAX_SLOTS_PER_TICK else (self._slot_accum - steps)

        if self._migration_history_cd_hours > 0.0:
            self._migration_history_cd_hours = max(0.0, self._migration_history_cd_hours - dt_game_hours)

        active_gatherers = max(1, self.active_gatherer_count())
        base_per_gatherer = (TARGET_RAW_SUPPLY_PER_HOUR * VIRTUAL_SUPPLY_SHARE) / active_gatherers
        rng = self.rng

        for step_i in range(steps):
            # Clock hour of this slot: `hour_of_day` is the end of the tick, slots are 1/60 h apart.
            hod = None if hour_of_day is None else hour_of_day - (steps - 1 - step_i) / SLOTS_PER_HOUR
            slot = self._current_slot
            self._current_slot = (self._current_slot + 1) % SLOTS_PER_HOUR
            bucket = self._buckets[slot]
            res.slots_processed += 1

            for ex_idx in bucket:
                ex = self.explorers[ex_idx]
                res.explorers_processed += 1
                if ex.chat_cooldown_hours > 0.0:
                    ex.chat_cooldown_hours = max(0.0, ex.chat_cooldown_hours - 1.0)

                self._step_explorer(ex, base_per_gatherer, market, ecology, emergence, rng, res, hod)

            # Once per full rotation (slot 59 -> 0), check for a notable migration wave to log
            if self._current_slot == 0 and self._migration_history_cd_hours <= 0.0:
                self._check_migration_wave(res)

        return res

    def _step_explorer(
        self,
        ex: VirtualExplorer,
        base_per_gatherer: float,
        market: Any,
        ecology: Any,
        emergence: Any,
        rng: random.Random,
        res: VirtualTickResult,
        hod: float | None = None,
    ) -> None:
        if ex.away_hours > 0.0:
            # Underground on a delve crew: no gathering, migrating or chatting until they return.
            ex.away_hours = max(0.0, ex.away_hours - 1.0)
            return
        good = ACTIVITY_TO_GOOD.get(ex.activity)
        # Working hours are banked toward auction funds (hauls sold, odd jobs); idle hours save nothing.
        if ex.activity != "idle" and ex.savings_copper < SAVINGS_CAP:
            ex.savings_copper = min(SAVINGS_CAP, ex.savings_copper + int(round(SAVINGS_PER_HOUR * ex.skill)))
        # 1. Gather / trade contribution
        if good is not None and market is not None:
            rhythm = 1.0 if hod is None else rhythm_factor(hod, ex.phase_slot)
            raw_units = base_per_gatherer * ex.skill * rng.uniform(0.75, 1.25) * rhythm
            out = market.receive_virtual_gather(good, raw_units, biome=ex.current_biome)
            idx = market.index(good)
            earned = out * GOOD_BASE_COPPER.get(good, 32) * idx * 0.35 - 1.5
            cap = int(450 * PURSE_CAP_MULT)
            purse = ex.purse_copper + int(round(earned))
            purse += int(round((450 - purse) * PURSE_RECOVERY))
            ex.purse_copper = max(0, min(cap, purse))
        else:
            # Gentle purse mean reversion for trading/idle explorers
            gap = 450 - ex.purse_copper
            if gap:
                ex.purse_copper = max(0, ex.purse_copper + int(round(gap * 0.015)))

        # 2. Stale notice-board turnover (chat-eligible regulars only)
        claimed_title: str | None = None
        if ex.chat_eligible and emergence is not None and hasattr(emergence, "try_virtual_claim_stale_notice"):
            claimed = emergence.try_virtual_claim_stale_notice(ex)
            if claimed is not None:
                claimed_title = claimed.title
                res.claimed_notices.append((ex.handle, claimed.title))

        # 3. Probabilistic biome / activity migration (~15% per hour)
        migrated_from: str | None = None
        depleted_biome: bool = False
        if rng.random() < 0.15:
            old_biome = ex.current_biome
            depleted_biome = self._is_biome_pool_depleted(ex.current_biome, good, ecology)
            self._maybe_migrate(ex, market, ecology, rng)
            if ex.current_biome != old_biome:
                migrated_from = old_biome

        # 4. Event-grounded chat candidate (chat_eligible, cooldown elapsed, bounded queue)
        if ex.chat_eligible and ex.chat_cooldown_hours <= 0.0 and len(self.pending_chats) < MAX_PENDING_CHATS:
            cand = self._maybe_build_chat_candidate(
                ex, good, market, ecology, claimed_title, migrated_from, depleted_biome, rng
            )
            if cand is not None:
                self.pending_chats.append(cand)
                ex.chat_cooldown_hours = rng.uniform(4.0, 8.0)

    def _biome_abundance(self, biome: str, good: str | None, ecology: Any) -> float:
        wf = active_weather_fronts()
        comfort = wf.biome_comfort_mult(biome) if wf is not None else 1.0
        if ecology is None or good is None:
            return comfort
        kind = {"ore": "mineral", "herbs": "herb", "fish": "fish"}.get(good)
        if kind is None:
            return comfort
        key = f"{kind}:{biome}"
        pool = getattr(ecology, "pools", {}).get(key)
        if pool is not None and pool.spec.cap > 0.0:
            return (pool.pop / pool.spec.cap) * comfort
        return float(ecology.kind_abundance(kind)) * comfort

    def _is_biome_pool_depleted(self, biome: str, good: str | None, ecology: Any) -> bool:
        if ecology is None or good is None:
            return False
        return self._biome_abundance(biome, good, ecology) < 0.45

    def _maybe_migrate(
        self,
        ex: VirtualExplorer,
        market: Any,
        ecology: Any,
        rng: random.Random,
    ) -> None:
        focus = self.loyalty_focus(ex) if self.loyalty_focus is not None else None
        hauler = focus == "trade"
        # Small chance to take a break trading/idling, or return from idle to gathering
        if ex.activity in ("trade", "idle"):
            if rng.random() < (0.25 if hauler else 0.45):
                ex.activity = GOOD_TO_ACTIVITY[ex.affinity_good]
            return
        if rng.random() < (0.2 if hauler else 0.08):
            ex.activity = "trade" if rng.random() < (0.9 if hauler else 0.6) else "idle"
            return

        # Evaluate 3 candidate (good, biome) options: stay/home, affinity, or market-driven
        best_score = -1.0
        best_choice = (ex.current_biome, ex.activity)

        # Only born hunters consider hunting: the hide market is too small to absorb a price-chasing crowd.
        goods = ("ore", "herbs", "fish", "hides") if ex.affinity_good == "hides" else ("ore", "herbs", "fish")
        for good in goods:
            price = market.index(good) if market is not None else 1.0
            eco_mult = ecology.supply_mult(good) if ecology is not None else 1.0
            biome = rng.choice(GOOD_BIOMES[good])
            biome_ab = self._biome_abundance(biome, good, ecology)
            score = price * eco_mult * (0.6 + 0.4 * biome_ab) * rng.uniform(0.85, 1.15)
            if good == ex.affinity_good:
                score *= 1.25
            if focus is not None and GOOD_TO_ACTIVITY[good] == focus:
                score *= GUILD_LOYALTY_BIAS
            if biome == ex.home_biome:
                score *= 1.35
            if biome == ex.current_biome and GOOD_TO_ACTIVITY[good] == ex.activity:
                score *= 1.20
            if score > best_score:
                best_score = score
                best_choice = (biome, GOOD_TO_ACTIVITY[good])

        ex.current_biome, ex.activity = best_choice

    def _maybe_build_chat_candidate(
        self,
        ex: VirtualExplorer,
        good: str | None,
        market: Any,
        ecology: Any,
        claimed_title: str | None,
        migrated_from: str | None,
        depleted_biome: bool,
        rng: random.Random,
    ) -> VirtualChatCandidate | None:
        pretty_cur = BIOME_PRETTY.get(ex.current_biome, ex.current_biome.replace("_", " ").title())

        # Priority 1: Just claimed a stale Pinecrest Notice Board posting
        if claimed_title:
            text = rng.choice((
                f"nobody grabbed '{claimed_title}' off the Pinecrest board so I took it",
                f"just turned in '{claimed_title}' at the inn—easy copper!",
                f"cleared '{claimed_title}' off the Pinecrest notice board",
            ))
            return VirtualChatCandidate(
                handle=ex.handle,
                biome=ex.current_biome,
                biome_pretty=pretty_cur,
                text=text,
                trigger="notice",
            )

        # Priority 2: Migrated away from a depleted ecology pool
        if depleted_biome and migrated_from and good is not None:
            pretty_old = BIOME_PRETTY.get(migrated_from, migrated_from.replace("_", " ").title())
            verb_adj = {"fish": "fished out", "herbs": "picked clean", "ore": "mined dry", "hides": "hunted out"}.get(good, "thin")
            text = f"{pretty_old} feels {verb_adj} today, heading up to {pretty_cur}"
            return VirtualChatCandidate(
                handle=ex.handle,
                biome=ex.current_biome,
                biome_pretty=pretty_cur,
                text=text,
                trigger="ecology",
            )

        # Priority 3: Real market price drift or shock (|index - 1.0| >= 0.12)
        if market is not None and good is not None:
            idx = market.index(good)
            if abs(idx - 1.0) >= 0.12 and rng.random() < 0.25:
                from core.market import GOOD_LABEL

                label = GOOD_LABEL.get(good, good)
                pct = int(round(abs(idx - 1.0) * 100.0))
                if idx > 1.0:
                    text = rng.choice((
                        f"{label} is up ~{pct}% at the Faire, good time to haul",
                        f"vendors are paying top coin for {label} right now",
                    ))
                else:
                    text = rng.choice((
                        f"{label} prices dipped ~{pct}%, might switch spots soon",
                        f"market's flooded with {label} today",
                    ))
                return VirtualChatCandidate(
                    handle=ex.handle,
                    biome=ex.current_biome,
                    biome_pretty=pretty_cur,
                    text=text,
                    trigger="market",
                )

        return None

    def _check_migration_wave(self, res: VirtualTickResult) -> None:
        summary = self.crowd_summary()
        if summary is None:
            return
        top_biome, top_n, dom_act = summary
        if top_biome != self._last_migration_biome and top_n >= max(24, int(self.pool_size * 0.16)):
            self._last_migration_biome = top_biome
            self._migration_history_cd_hours = 18.0
            pretty = BIOME_PRETTY.get(top_biome, top_biome.replace("_", " ").title())
            role_word = {
                "mine": "prospectors",
                "fish": "anglers",
                "herb": "foragers",
                "hunt": "hunters",
            }.get(dom_act, "travelers")
            res.history_lines.append(
                ("world", f"A wave of {role_word} converged on {pretty} following shifting yields and Faire prices.")
            )

    # --- compact persistence --------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "n": self.pool_size,
            "ce": self.chat_eligible_count,
            "slot": self._current_slot,
            "acc": round(self._slot_accum, 4),
            "last_mig": self._last_migration_biome,
            "sv": [int(ex.savings_copper) for ex in self.explorers],
            "st": [
                (
                    [
                        _BIOME_TO_IDX.get(ex.current_biome, 0),
                        _ACTIVITY_TO_IDX.get(ex.activity, 0),
                        int(ex.purse_copper),
                        round(ex.chat_cooldown_hours, 2),
                        round(ex.away_hours, 2),
                        round(ex.bonus_deeds, 3),
                    ]
                    if (ex.away_hours > 0.0 or ex.bonus_deeds > 0.0)
                    else [
                        _BIOME_TO_IDX.get(ex.current_biome, 0),
                        _ACTIVITY_TO_IDX.get(ex.activity, 0),
                        int(ex.purse_copper),
                        round(ex.chat_cooldown_hours, 2),
                    ]
                )
                for ex in self.explorers
            ],
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        try:
            seed = int(data.get("seed", self.seed))
            pool_size = max(1, min(2000, int(data.get("n", self.pool_size))))
            ce = max(0, min(pool_size, int(data.get("ce", self.chat_eligible_count))))
        except (TypeError, ValueError):
            return
        self.seed = seed
        self.pool_size = pool_size
        self.chat_eligible_count = ce
        self.rng = random.Random(self.seed + 31337)
        self.explorers = _generate_roster(self.seed, self.pool_size, self.chat_eligible_count)
        self._buckets = self._build_buckets()
        self._current_slot = int(data.get("slot", 0)) % SLOTS_PER_HOUR
        self._slot_accum = max(0.0, float(data.get("acc", 0.0)))
        self._last_migration_biome = str(data.get("last_mig", "") or "")
        self.pending_chats.clear()

        raw_sv = data.get("sv")                  # absent in older saves: keep the seeded starting savings
        if isinstance(raw_sv, list):
            for ex, v in zip(self.explorers, raw_sv):
                if isinstance(v, (int, float)):
                    ex.savings_copper = max(0, int(v))

        raw_st = data.get("st")
        if isinstance(raw_st, list):
            for i, row in enumerate(raw_st):
                if i >= len(self.explorers):
                    break
                if isinstance(row, (list, tuple)) and len(row) >= 4:
                    try:
                        b_idx = int(row[0])
                        a_idx = int(row[1])
                        purse = max(0, int(row[2]))
                        cd = max(0.0, float(row[3]))
                        ex = self.explorers[i]
                        if 0 <= b_idx < len(BIOME_KEYS):
                            ex.current_biome = BIOME_KEYS[b_idx]
                        if 0 <= a_idx < len(ACTIVITY_KEYS):
                            ex.activity = ACTIVITY_KEYS[a_idx]
                        ex.purse_copper = purse
                        ex.chat_cooldown_hours = cd
                        if len(row) >= 6:
                            ex.away_hours = max(0.0, float(row[4]))
                            ex.bonus_deeds = max(0.0, float(row[5]))
                    except (TypeError, ValueError):
                        pass
