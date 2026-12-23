"""Realm ecology: shared populations for monsters, fish, herbs and minerals, driven by the season.

Zero GPU / entity cost. The whole realm is ~40 float populations ("pools") advanced continuously in-game by
`EmergenceManager.tick_game_hours` (a few hundred arithmetic ops per hour), plus a
~1 Hz kill reconciler that never touches meshes. Nothing here is drawn.

Pools (`PoolSpec`) are guilds, not single species, so a few kills never zero a whole species by accident:

    monster:pollinators / small_game / grazers / predators / raiders / shorelife   (wild species -> pool, `MONSTER_POOL`)
    fish:<biome>      herb:<biome>      mineral:<deposit_type>                      (one pool per catalog group)

Each pool follows logistic growth toward a carrying capacity ``K = cap * season_multiplier * web_multiplier``. The
food web supplies ``web_multiplier``: predators need game, game and grazers need herbs (and are released when predators
are scarce), herbs need pollinators and are overgrazed when herbivores boom, shore life needs fish, raiders need
livestock. So overhunting wolves lets game boom and thins the herbs; killing butterflies starves the flower patches.

What reads the ecology (all via cheap lookups, nothing is pushed):

    nodes        `regrowth_mult(kind, ident)` stretches herb-node regrowth / ore-vein reform time when the pool is thin;
    rolls        `rarity_weight` makes rare fish/minerals rarer from a depleted pool, `bite_mult` slows bites;
    spawn tables `spawn_weights()` (season x abundance) gate how fast killed wild monsters come back (`SpawnTicket`s;
                 hibernators such as frogs and fireflies do not return in winter);
                 a hunted-out pool still trickles back. Kills persist across sessions (`bind_roster`), and roster
                 monsters outside any pool respawn on a flat `WILD_RESPAWN_HOURS` timer;
    market       `supply_mult(good)` / `demand_mult(good)` (ore/herbs/fish pools, game for meals, roads for tonics and
                 steel; winter hearths, autumn muster, spring festivals). NPC gatherers draw from the same pools.

Writers: `note_harvest` (player fish/herb/ore), `note_monster_kill`, `note_npc_harvest` (market gatherers).
Professions reach the live instance through `active_ecology()` (installed in `main.py`, like the price index
provider); with none installed every query is neutral, so tests and tools are unaffected.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Any

from core.history import DAYS_PER_YEAR, SEASONS, season_index_for_day

KINDS: tuple[str, ...] = ("monster", "fish", "herb", "mineral")

MAX_STEPS_PER_TICK = 72
MAX_TICKETS = 256               # one per fallen overworld monster; must exceed the authored roster
WILD_RESPAWN_HOURS = 48.0       # base wait for roster monsters outside any population pool (raiders of note, townsguard...)
MIN_SPAWN_HEALTH = 0.25         # a hunted-out pool still trickles back at this fraction of the seasonal rate
RESPAWN_CLEARANCE = 30.0        # a due monster waits while the player stands this close to its home
NEVER_RESPAWNS: frozenset[str] = frozenset({"loot_chest"})   # containers, not creatures: restored on restart
IMMIGRATION = 0.003            # default recolonisation (fraction of cap per hour); slow breeders override it
POP_CEILING = 1.6              # population may overshoot capacity by this much
BAND_DEPLETED = 0.35
BAND_RECOVERED = 0.6
NPC_DRAW: dict[str, float] = {"ore": 0.04, "herbs": 0.10, "fish": 0.10, "hides": 0.005}   # pool units per market unit gathered

_GOOD_KIND: dict[str, str] = {"ore": "mineral", "herbs": "herb", "fish": "fish"}
_RARITY_EXP: dict[str, float] = {"common": 0.0, "uncommon": 0.4, "rare": 0.8, "mythic": 1.2}
_RARITY_COST: dict[str, float] = {"common": 1.0, "uncommon": 1.3, "rare": 1.8, "mythic": 2.6}


@dataclass(frozen=True)
class PoolSpec:
    kind: str
    ident: str
    label: str
    cap: float
    growth: float                                   # intrinsic hourly growth rate
    season: tuple[float, float, float, float]       # capacity multiplier: spring, summer, autumn, winter
    respawn_hours: float = 0.0                      # monsters: base wait before a kill is replaced
    immigration: float = IMMIGRATION                # fraction of cap recolonising per hour while below capacity

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.ident}"


def _monster_pools() -> list[PoolSpec]:
    return [
        PoolSpec("monster", "pollinators", "butterflies and moths", 30.0, 0.05, (0.9, 1.35, 0.8, 0.15), 12.0),
        PoolSpec("monster", "small_game", "small game", 40.0, 0.035, (1.25, 1.0, 0.9, 0.55), 24.0),
        PoolSpec("monster", "grazers", "grazing herds", 14.0, 0.02, (1.1, 1.2, 1.0, 0.65), 72.0, 0.0008),
        PoolSpec("monster", "predators", "wolves and bears", 16.0, 0.012, (1.0, 0.95, 1.15, 0.85), 96.0, 0.0004),
        PoolSpec("monster", "raiders", "raiding bands", 18.0, 0.015, (0.85, 0.9, 1.15, 1.25), 60.0, 0.0006),
        PoolSpec("monster", "shorelife", "shore creatures", 20.0, 0.03, (1.0, 1.1, 0.9, 0.6), 36.0),
    ]


_COLD = ("alpine", "taiga")
_HOT = ("mesa", "badlands", "caldera")
FISH_BIOMES: tuple[str, ...] = ("mesa", "valley", "alpine", "fen", "coast", "prairie", "taiga", "hollow", "cinderstead")
HERB_BIOMES: tuple[str, ...] = (
    "mesa", "prairie", "valley", "alpine", "fen", "taiga", "dwarven", "hollow",
    "badlands", "coast", "caldera", "dark_forest", "crownwatch", "cinderstead",
)
# deposit_type -> (cap, growth): rarer metals hold fewer veins and reform more slowly.
MINERAL_TYPES: dict[str, tuple[float, float]] = {
    "copper": (16.0, 0.022), "quartz": (14.0, 0.022), "silver": (10.0, 0.016),
    "amethyst": (9.0, 0.016), "gold": (7.0, 0.012), "sunstone": (7.0, 0.012),
    "wyrdstone": (9.0, 0.016),
}


def _fish_pools() -> list[PoolSpec]:
    out = []
    for b in FISH_BIOMES:
        winter = 0.35 if b in _COLD else 0.65
        out.append(PoolSpec("fish", b, f"{b.replace('_', ' ')} fish", 28.0, 0.025, (1.1, 1.0, 1.1, winter)))
    return out


def _herb_pools() -> list[PoolSpec]:
    out = []
    for b in HERB_BIOMES:
        if b in _COLD:
            seas = (1.1, 1.0, 0.7, 0.35)
        elif b in _HOT:
            seas = (1.2, 0.85, 0.95, 0.9)
        else:
            seas = (1.2, 1.05, 0.85, 0.58)
        out.append(PoolSpec("herb", b, f"{b.replace('_', ' ')} herbs", 16.0, 0.03, seas))
    return out


def _mineral_pools() -> list[PoolSpec]:
    out = []
    for t, (cap, growth) in MINERAL_TYPES.items():
        out.append(PoolSpec("mineral", t, f"{t} veins", cap, growth, (1.0, 1.0, 1.0, 0.8)))
    return out


POOL_SPECS: dict[str, PoolSpec] = {p.key: p for p in (*_monster_pools(), *_fish_pools(), *_herb_pools(), *_mineral_pools())}

# Wild overworld species -> monster pool. Anything absent (dungeon undead, guards, chests, ...) is not ecological.
MONSTER_POOL: dict[str, str] = {
    "butterfly": "pollinators", "firefly": "pollinators", "glow_moth": "pollinators",
    "frog": "small_game", "squirrel": "small_game", "lizard": "small_game", "stoat": "small_game",
    "brown_horse": "grazers",
    "badger": "predators", "hedgehog": "predators", "bear": "predators", "brown_bear": "predators", "snow_wolf": "predators",
    "red_salamander": "predators", "snake": "predators", "rattlesnake": "predators", "yeti": "predators",
    "goblin": "raiders", "orc": "raiders", "ogre": "raiders", "ogre_mage": "raiders",
    "crab": "shorelife", "penguin": "shorelife", "lantern_turtle": "shorelife", "pirate": "shorelife",
}
# Population units one kill removes (default 1.0).
MONSTER_BODY: dict[str, float] = {
    "bear": 1.5, "brown_bear": 1.5, "snow_wolf": 1.2, "yeti": 2.0, "ogre": 1.5, "ogre_mage": 1.8, "brown_horse": 1.2,
}
# Hibernators / seasonal species: spawn-table weight per season (spring, summer, autumn, winter).
SPAWN_SEASON: dict[str, tuple[float, float, float, float]] = {
    "frog": (1.4, 1.1, 0.6, 0.0), "lizard": (0.9, 1.3, 0.7, 0.0), "snake": (0.8, 1.3, 0.6, 0.0), "rattlesnake": (0.9, 1.3, 0.7, 0.0),
    "butterfly": (1.2, 1.5, 0.5, 0.0), "firefly": (0.6, 1.6, 0.9, 0.0), "glow_moth": (0.6, 1.2, 1.0, 0.2),
    "red_salamander": (1.0, 1.2, 0.8, 0.3), "squirrel": (1.2, 1.0, 1.3, 0.5),
    "snow_wolf": (0.8, 0.6, 1.1, 1.5), "yeti": (0.5, 0.3, 0.9, 1.6), "penguin": (0.8, 0.7, 1.0, 1.4),
    "goblin": (0.8, 0.9, 1.2, 1.2), "orc": (0.8, 0.9, 1.2, 1.2),
}

# Seasonal demand multipliers on the market's finished goods (spring, summer, autumn, winter).
SEASON_DEMAND: dict[str, tuple[float, float, float, float]] = {
    "meals": (0.95, 0.9, 1.05, 1.22),
    "tonics": (0.95, 0.9, 1.05, 1.12),
    "elixirs": (0.95, 0.95, 1.05, 1.14),
    "arms": (1.0, 1.0, 1.15, 0.95),
    "armor": (1.0, 0.95, 1.1, 1.1),
    "charms": (1.15, 1.15, 0.95, 0.85),
}

SEASON_LINES: dict[str, str] = {
    "spring": "Spring thaw: herbs bloom, small game breeds and the first butterflies take wing.",
    "summer": "High summer: fireflies and pollinators fill the meadows and the herds fatten.",
    "autumn": "Autumn settles in: harvests thin, predators fatten and raiding bands grow bold.",
    "winter": "Winter closes in: herbs wither, streams slow, and frogs and fireflies vanish until spring.",
}


@dataclass
class SpawnTicket:
    """A killed wild monster waiting to be replaced; progress accrues at the species' seasonal spawn rate."""

    species: str
    mid: str
    x: float
    z: float
    temperament: str
    facing: float
    seed: int
    hours_left: float
    serial: int = 0

    def to_list(self) -> list[Any]:
        return [self.species, self.mid, round(self.x, 2), round(self.z, 2), self.temperament,
                round(self.facing, 1), self.seed, round(self.hours_left, 2), self.serial]


@dataclass
class _Pool:
    spec: PoolSpec
    pop: float
    band: str = "ok"        # "ok" | "depleted"


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


_ACTIVE: "EcologySim | None" = None


def set_active_ecology(sim: "EcologySim | None") -> None:
    """Install the live ecology the profession modules consult (None = neutral)."""
    global _ACTIVE
    _ACTIVE = sim


def active_ecology() -> "EcologySim | None":
    return _ACTIVE


class EcologySim:
    """Hourly population dynamics. Owned by `EmergenceManager` (`emergence.ecology`) and persisted with it."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.pools: dict[str, _Pool] = {k: _Pool(s, s.cap) for k, s in POOL_SPECS.items()}
        self.season_idx: int = 0
        self._clock_hours: float = 0.0          # fallback clock when no WorldCalendar season is supplied
        self._hour_accum: float = 0.0
        self.tickets: list[SpawnTicket] = []
        self.ready: list[SpawnTicket] = []
        self._serial: int = 0
        self._seen_dead: set[str] = set()
        self.kills_total: int = 0
        self.roster: frozenset[str] = frozenset()   # authored overworld monster ids (`bind_roster`)

    # --- identity -------------------------------------------------------------------------------------------
    @property
    def season(self) -> str:
        return SEASONS[self.season_idx]

    @staticmethod
    def pool_key(kind: str, ident: str) -> str | None:
        key = f"{kind}:{MONSTER_POOL.get(ident, ident) if kind == 'monster' else ident}"
        return key if key in POOL_SPECS else None

    def abundance(self, kind: str, ident: str) -> float:
        """Population / base capacity of the pool `ident` belongs to (1.0 = nominal; unknown ids are neutral)."""
        key = self.pool_key(kind, ident)
        if key is None:
            return 1.0
        p = self.pools[key]
        return p.pop / p.spec.cap

    def kind_abundance(self, kind: str) -> float:
        pop = cap = 0.0
        for p in self.pools.values():
            if p.spec.kind == kind:
                pop += p.pop
                cap += p.spec.cap
        return pop / cap if cap > 0.0 else 1.0

    def _ab(self, kind: str, ident: str) -> float:
        return self.abundance(kind, ident)

    # --- queries read by nodes / rolls / spawns / market ----------------------------------------------------
    def regrowth_mult(self, kind: str, ident: str) -> float:
        """Multiplier on a node's regrowth time: thin pools (and winter) make herbs and veins slower to come back."""
        return 1.0 / _clamp(self.abundance(kind, ident), 0.2, 1.4)

    def rarity_weight(self, kind: str, ident: str, rarity: str) -> float:
        """Roll-weight multiplier: a depleted pool loses its rare members first (relative weights only matter)."""
        a = _clamp(self.abundance(kind, ident), 0.1, 1.5)
        return a ** _RARITY_EXP.get(rarity, 0.0)

    def bite_mult(self, biome: str) -> float:
        """Multiplier on a fishing bite wait: fished-out waters bite slower."""
        return 1.0 / math.sqrt(_clamp(self.abundance("fish", biome), 0.3, 1.4))

    def harvest_cost(self, rarity: str) -> float:
        return _RARITY_COST.get(rarity, 1.0)

    def _roads(self) -> float:
        """Road safety: raiding bands thin the caravans (tonics, steel); culling them frees the roads."""
        return _clamp(1.0 + 0.25 * (1.0 - self._ab("monster", "goblin")), 0.8, 1.15)

    def supply_mult(self, good: str) -> float:
        """Ecological multiplier on how much of `good` the realm's gatherers/crafters can produce per hour."""
        kind = _GOOD_KIND.get(good)
        if kind is not None:
            return _clamp(self.kind_abundance(kind), 0.15, 1.6) ** 0.52
        if good == "hides":
            stock = (self._ab("monster", "frog") + self._ab("monster", "bear")) * 0.5
            return _clamp(stock, 0.15, 1.6) ** 0.52
        if good == "meals":
            game = (self._ab("monster", "frog") + self._ab("monster", "brown_horse")) * 0.5
            return 0.85 + 0.15 * _clamp(game, 0.0, 1.3)
        if good in ("tonics", "steel", "elixirs"):
            return self._roads()
        return 1.0

    def demand_mult(self, good: str) -> float:
        row = SEASON_DEMAND.get(good)
        return row[self.season_idx] if row is not None else 1.0

    def spawn_weight(self, species_id: str) -> float:
        """Seasonal spawn-table weight for a wild species, scaled by how healthy its pool is (0 = out of season)."""
        key = self.pool_key("monster", species_id)
        if key is None:
            return 1.0
        spec = self.pools[key].spec
        row = SPAWN_SEASON.get(species_id, spec.season)
        a = self.pools[key].pop / spec.cap
        return row[self.season_idx] * _clamp(a / 0.5, MIN_SPAWN_HEALTH, 1.2)

    def spawn_weights(self) -> dict[str, float]:
        """The current season's spawn table: every ecological wild species and its weight."""
        return {sp: round(self.spawn_weight(sp), 3) for sp in MONSTER_POOL}

    # --- writers --------------------------------------------------------------------------------------------
    def _draw(self, key: str, amount: float) -> None:
        p = self.pools[key]
        p.pop = max(0.0, p.pop - max(0.0, amount))

    def note_harvest(self, kind: str, ident: str, amount: float = 1.0, rarity: str = "common") -> None:
        """The player (or anyone) took `amount` from a fish/herb/mineral pool; rarer catches cost more."""
        key = self.pool_key(kind, ident)
        if key is not None:
            self._draw(key, amount * self.harvest_cost(rarity))

    def note_npc_harvest(self, good: str, units: float, biome: str | None = None) -> None:
        """Market/virtual gatherers drew `units` of ore/herbs/fish; draw from biome pool + realm pools."""
        if good == "hides" and units > 0.0:
            # Hunters draw very lightly: predators breed slowly and must keep respawning for the player.
            for key in ("monster:small_game", "monster:predators"):
                self._draw(key, units * NPC_DRAW["hides"] * 0.5)
            return
        kind = _GOOD_KIND.get(good)
        if kind is None or units <= 0.0:
            return
        draw = units * NPC_DRAW.get(good, 0.0)
        pools = [p for p in self.pools.values() if p.spec.kind == kind]
        if not pools:
            return
        if biome:
            b_pool = self.pools.get(f"{kind}:{biome}")
            if b_pool is not None:
                local_draw = draw * 0.60
                b_pool.pop = max(0.0, b_pool.pop - local_draw)
                draw -= local_draw
        total = sum(p.spec.cap for p in pools)
        if total <= 0.0:
            return
        for p in pools:
            p.pop = max(0.0, p.pop - draw * p.spec.cap / total)

    def note_monster_kill(
        self, species: str, mid: str, x: float, z: float, temperament: str = "passive",
        facing: float = 0.0, seed: int = 0,
    ) -> bool:
        """A wild monster died: shrink its pool (if it has one) and queue a replacement.

        Returns False for monsters that are neither ecological nor part of the overworld roster.
        """
        key = self.pool_key("monster", species)
        base = mid.split("~", 1)[0]
        if species in NEVER_RESPAWNS or (key is None and base not in self.roster):
            return False
        self.kills_total += 1
        if key is not None:
            self._draw(key, MONSTER_BODY.get(species, 1.0))
        if len(self.tickets) < MAX_TICKETS:
            self._serial += 1
            wait = self.pools[key].spec.respawn_hours if key is not None else WILD_RESPAWN_HOURS
            self.tickets.append(SpawnTicket(
                species, base, x, z, temperament, facing, seed, wait * self.rng.uniform(0.8, 1.25), self._serial,
            ))
        return True

    def sync_kills(self, monsters: Any) -> int:
        """Cheap reconciler (call ~1 Hz): count newly dead wild monsters. Returns kills recorded."""
        n = 0
        for m in monsters:
            if m.alive or getattr(m, "is_player_ally", False) or getattr(m, "is_summoned", False):
                continue
            if getattr(m, "WORLD_BOSS", False):
                continue
            mid = m.id
            if mid in self._seen_dead:
                continue
            if mid.startswith("bloodmoon~"):  # ephemeral Blood Moon undead never earn a respawn ticket
                continue
            self._seen_dead.add(mid)
            if self.note_monster_kill(
                m.species_id, mid, getattr(m, "home_x", m.x), getattr(m, "home_z", m.z),
                getattr(m, "temperament", "passive"), getattr(m, "_initial_facing_deg", 0.0),
                getattr(m, "_spawn_seed", 0),
            ):
                n += 1
        if len(self._seen_dead) > 512:
            self._seen_dead = {m.id for m in monsters if not m.alive}
        return n

    def bind_roster(self, monsters: list[Any]) -> None:
        """Register the freshly built overworld roster and remove those still awaiting respawn from a saved kill."""
        self.roster = frozenset(m.id for m in monsters)
        fallen = {t.mid for t in (*self.tickets, *self.ready)}
        if fallen:
            monsters[:] = [m for m in monsters if m.id not in fallen]

    def pop_ready_spawns(self, avoid: tuple[float, float] | None = None) -> list[SpawnTicket]:
        """Due tickets; those whose home is within `RESPAWN_CLEARANCE` of `avoid` stay queued."""
        out: list[SpawnTicket] = []
        held: list[SpawnTicket] = []
        for t in self.ready:
            near = avoid is not None and math.hypot(t.x - avoid[0], t.z - avoid[1]) < RESPAWN_CLEARANCE
            (held if near else out).append(t)
        self.ready = held
        return out

    # --- simulation -----------------------------------------------------------------------------------------
    def tick_hours(self, dt_game_hours: float, season: str | None = None) -> list[str]:
        """Advance the ecology; returns chronicle lines (season changes, collapses, recoveries). Never toast them."""
        if dt_game_hours <= 0.0:
            return []
        self._clock_hours += dt_game_hours
        lines: list[str] = []
        new_idx = SEASONS.index(season) if season in SEASONS else season_index_for_day(
            int(self._clock_hours // 24.0) % DAYS_PER_YEAR
        )
        if new_idx != self.season_idx:
            self.season_idx = new_idx
            lines.append(SEASON_LINES[SEASONS[new_idx]])
        self._hour_accum += dt_game_hours
        steps = min(MAX_STEPS_PER_TICK, int(self._hour_accum))
        if steps <= 0:
            return lines
        self._hour_accum = 0.0 if steps >= MAX_STEPS_PER_TICK else self._hour_accum - steps
        for _ in range(steps):
            self._step_hour()
        lines.extend(self._band_lines())
        return lines

    def _web(self) -> dict[str, float]:
        """Per-pool capacity multipliers from the food web (neutral at nominal populations)."""
        ab = self._ab
        herb = _clamp(self.kind_abundance("herb"), 0.0, 1.3)
        fish = _clamp(self.kind_abundance("fish"), 0.0, 1.3)
        pred = ab("monster", "bear")
        game = (ab("monster", "frog") + ab("monster", "brown_horse")) * 0.5
        graz = ab("monster", "brown_horse")
        small = ab("monster", "frog")
        herbivory = (graz + small) * 0.5
        release = _clamp(1.0 + 0.3 * (1.0 - pred), 0.8, 1.3)
        web = {
            "monster:small_game": release * (0.6 + 0.4 * herb),
            "monster:grazers": release * (0.55 + 0.45 * herb),
            "monster:predators": 0.35 + 0.65 * _clamp(game, 0.0, 1.3),
            "monster:raiders": 0.6 + 0.4 * _clamp(graz, 0.0, 1.3),
            "monster:shorelife": 0.5 + 0.5 * fish,
            "monster:pollinators": 0.6 + 0.4 * herb,
        }
        herb_mult = (0.75 + 0.25 * _clamp(ab("monster", "butterfly"), 0.0, 1.3)) * max(0.5, 1.0 - 0.5 * max(0.0, herbivory - 1.0))
        for b in HERB_BIOMES:
            web[f"herb:{b}"] = herb_mult
        web["fish:coast"] = 1.0 - 0.3 * max(0.0, ab("monster", "crab") - 1.0)
        return web

    def _step_hour(self) -> None:
        web = self._web()
        s = self.season_idx
        for key, p in self.pools.items():
            spec = p.spec
            k = spec.cap * spec.season[s] * web.get(key, 1.0)
            if k > 0.0:
                growth = spec.growth * p.pop * (1.0 - p.pop / k)
            else:
                growth = -spec.growth * p.pop
            if p.pop < k:
                growth += spec.immigration * spec.cap
            p.pop = _clamp(p.pop + growth, 0.0, spec.cap * POP_CEILING)
        # Killed wild monsters come back at the seasonal, abundance-scaled spawn rate.
        if self.tickets:
            still: list[SpawnTicket] = []
            for t in self.tickets:
                t.hours_left -= self.spawn_weight(t.species)
                (self.ready if t.hours_left <= 0.0 else still).append(t)
            self.tickets = still

    def _band_lines(self) -> list[str]:
        lines: list[str] = []
        for p in self.pools.values():
            a = p.pop / p.spec.cap
            if p.band == "ok" and a < BAND_DEPLETED:
                p.band = "depleted"
                lines.append(f"Foragers and hunters report the {p.spec.label} have grown scarce.")
            elif p.band == "depleted" and a >= BAND_RECOVERED:
                p.band = "ok"
                lines.append(f"The {p.spec.label} are returning in numbers again.")
        return lines

    # --- talk -----------------------------------------------------------------------------------------------
    def depleted_labels(self) -> list[str]:
        return [p.spec.label for p in self.pools.values() if p.pop / p.spec.cap < BAND_DEPLETED]

    def sample_rumor(self, rng: random.Random | None = None) -> str | None:
        """One passing ecology remark (None while the realm is in a quiet, nominal state)."""
        r = rng or self.rng
        opts: list[str] = []
        for p in self.pools.values():
            a = p.pop / p.spec.cap
            if a < BAND_DEPLETED:
                opts.append(f"the {p.spec.label} have grown scarce lately, so everything that depends on them is thin too")
            elif a > 1.25 and p.spec.kind == "monster":
                opts.append(f"there are far too many {p.spec.label} about this {self.season}")
        if self.season_idx == 3 and self.kind_abundance("herb") < 0.7:
            opts.append("the winter has stripped the herb patches bare")
        elif self.season_idx == 0 and self.kind_abundance("herb") > 1.05:
            opts.append("the spring bloom has the herb patches heavy with blossom")
        return r.choice(opts) if opts else None

    def describe(self) -> list[str]:
        """Plain-text status lines (chat command / debugging)."""
        lines = [f"Season: {self.season}"]
        for kind in KINDS:
            parts = [
                f"{p.spec.ident}={p.pop / p.spec.cap:.2f}" for p in self.pools.values() if p.spec.kind == kind
            ]
            lines.append(f"{kind}: " + " ".join(parts))
        return lines

    # --- persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "pools": {k: round(p.pop, 3) for k, p in self.pools.items()},
            "season_idx": self.season_idx,
            "clock": round(self._clock_hours, 2),
            "hour_accum": round(self._hour_accum, 3),
            "tickets": [t.to_list() for t in (*self.tickets, *self.ready)],
            "serial": self._serial,
            "kills": self.kills_total,
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        raw = data.get("pools")
        if isinstance(raw, dict):
            for k, v in raw.items():
                p = self.pools.get(k)
                if p is None:
                    continue
                try:
                    p.pop = _clamp(float(v), 0.0, p.spec.cap * POP_CEILING)
                except (TypeError, ValueError):
                    continue
                p.band = "depleted" if p.pop / p.spec.cap < BAND_DEPLETED else "ok"
        try:
            self.season_idx = int(data.get("season_idx", 0)) % len(SEASONS)
            self._clock_hours = max(0.0, float(data.get("clock", 0.0)))
            self._hour_accum = max(0.0, float(data.get("hour_accum", 0.0)))
            self._serial = int(data.get("serial", 0))
            self.kills_total = int(data.get("kills", 0))
        except (TypeError, ValueError):
            self.season_idx, self._clock_hours, self._hour_accum = 0, 0.0, 0.0
        self.tickets = []
        self.ready = []
        by_mid: dict[str, SpawnTicket] = {}          # older saves could queue one monster twice
        for row in data.get("tickets") or []:
            try:
                sp, mid, x, z, temp, fac, seed, left, ser = row
                if temp in ("passive", "aggressive"):
                    by_mid[str(mid)] = SpawnTicket(str(sp), str(mid), float(x), float(z), str(temp),
                                                   float(fac), int(seed), float(left), int(ser))
            except (TypeError, ValueError):
                continue
        self.tickets = list(by_mid.values())[:MAX_TICKETS]
