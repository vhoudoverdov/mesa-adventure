"""Living Dungeons & Off-Screen Delving Pressure (zero-GPU hourly simulation).

Tracks per-dungeon disturbance, loot saturation, and infestation across all roguelike dungeons,
and simulates off-screen delving squads drawn from the explorer roster.

- Untouched dungeons slowly build `loot_saturation` (extra chest drops) and `infestation`.
- Off-screen delves either clear a dungeon (reducing loot/infestation and occasionally recovering
  an old lost relic), retreat (generating tavern/explorer rumors), or wipe (marking a high-tier
  `ItemMarket` lot as `lost_in = dungeon_id` so the player can find and recover that exact piece
  from a deep `LootChest` inside that dungeon!).
- About a third of the crews are led by one of the 24 named explorers, who leave the overworld while they
  are down there and build their careers on the clears (`away_handles`, `pop_named_clears`).
- Infestation is what the player walks into: `world/tomb_dungeon.py` adds guardians to the rooms by `infestation_band`.
- Persisted by `EmergenceManager` under `"living_dungeons"`.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from core.explorer_roster import WANDERER_HANDLES

MAX_LOST_LOTS = 3
NPC_RECOVERY_MIN_HOURS = 48.0
CLEAR_DEED_PER_TIER = 3.0   # guild deed points each crew member banks for a cleared dungeon (x tier)
RETREAT_DEED = 1.0
DELVE_INTERVAL_HOURS = 5.5
MAX_STEPS_PER_TICK = 72
INFESTATION_SPILLOVER_THRESHOLD = 1.35
INFESTATION_STIRRING_THRESHOLD = 1.18   # a few extra guardians; past the spillover threshold there are many
INFESTATION_GROWTH_PER_HOUR = 0.0030
CLEAR_INFESTATION_RELIEF = 0.26
PURGE_RELIEF_PER_KILL = 0.03
NAMED_LEADER_CHANCE = 0.35


@dataclass(frozen=True)
class DungeonSpec:
    dungeon_id: str
    name: str
    adjacent_biome: str
    tier: int  # 1 (entry) .. 5 (endgame Catacombs)
    seed_offset: int = 0
    landmark_id: str = "sun_tomb"
    return_zone: str = "overworld"
    exit_label: str = "Red-Rock Mesa"
    exit_toast: str = ""
    outdoor_sky: bool = False


DUNGEON_SPECS: tuple[DungeonSpec, ...] = (
    DungeonSpec(
        "sun_tomb",
        "Sunken Sun Tomb",
        "mesa",
        1,
        seed_offset=0,
        landmark_id="sun_tomb",
        return_zone="overworld",
        exit_label="Red-Rock Mesa",
        exit_toast="Emerged into Red-Rock Mesa",
    ),
    DungeonSpec(
        "echoing_caverns",
        "Echoing Caverns",
        "dwarven",
        2,
        seed_offset=1000,
        landmark_id="dwarven_minehead",
        return_zone="overworld",
        exit_label="Dwarven Mountains",
        exit_toast="Emerged into Dwarven Mountains",
    ),
    DungeonSpec(
        "smugglers_grotto",
        "Smuggler's Grotto",
        "coast",
        2,
        seed_offset=4000,
        landmark_id="coast_grotto",
        return_zone="overworld",
        exit_label="Coral Cove",
        exit_toast="Emerged into Coral Cove",
    ),
    DungeonSpec(
        "the_ossuary",
        "The Ossuary",
        "badlands",
        3,
        seed_offset=2000,
        landmark_id="badlands_ossuary",
        return_zone="overworld",
        exit_label="Petrified Badlands",
        exit_toast="Emerged into Petrified Badlands",
    ),
    DungeonSpec(
        "forsaken_chapel",
        "Forsaken Chapel",
        "dark_forest",
        3,
        seed_offset=6000,
        landmark_id="dark_forest_chapel",
        return_zone="overworld",
        exit_label="Dark Forest",
        exit_toast="Emerged into Dark Forest",
    ),
    DungeonSpec(
        "shattered_keep",
        "Shattered Keep",
        "caldera",
        4,
        seed_offset=3000,
        landmark_id="caldera_keep",
        return_zone="overworld",
        exit_label="Obsidian Caldera",
        exit_toast="Emerged into Obsidian Caldera",
        outdoor_sky=True,
    ),
    DungeonSpec(
        "desecrated_fane",
        "Desecrated Fane",
        "fen",
        4,
        seed_offset=7000,
        landmark_id="fen_bell_shrine",
        return_zone="bell_shrine",
        exit_label="Sunken Undercroft",
        exit_toast="Stepped back into the Sunken Undercroft",
    ),
    DungeonSpec(
        "astral_realm",
        "Astral Realm",
        "hollow",
        4,
        seed_offset=5000,
        landmark_id="hollow_astral",
        return_zone="overworld",
        exit_label="Mushroom Hollow",
        exit_toast="Emerged into Mushroom Hollow",
    ),
    DungeonSpec(
        "crownwatch_catacombs",
        "Crownwatch Catacombs",
        "crownwatch",
        5,
        seed_offset=8000,
        landmark_id="crownwatch_castle",
        return_zone="castle",
        exit_label="Castle Undercroft",
        exit_toast="Climbed back into the Castle Undercroft",
    ),
)

DUNGEON_BY_ID: dict[str, DungeonSpec] = {d.dungeon_id: d for d in DUNGEON_SPECS}

_DELVER_HANDLES: tuple[str, ...] = WANDERER_HANDLES


def dungeon_display_name(dungeon_id: str) -> str:
    spec = DUNGEON_BY_ID.get(str(dungeon_id))
    return spec.name if spec is not None else str(dungeon_id).replace("_", " ").title()


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


@dataclass
class DungeonState:
    dungeon_id: str
    disturbance: float = 0.15       # 0.0 (quiet) .. 1.0 (freshly raided)
    loot_saturation: float = 1.0    # 0.55 (picked over) .. 1.60 (brimming)
    infestation: float = 1.0        # 0.55 (cleared) .. 1.50 (overrun)
    last_delver: str = ""
    last_outcome: str = ""          # "cleared" | "retreated" | "wiped" | "player" | ""
    hours_since_delve: float = 12.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "disturbance": round(self.disturbance, 3),
            "loot_saturation": round(self.loot_saturation, 3),
            "infestation": round(self.infestation, 3),
            "last_delver": self.last_delver,
            "last_outcome": self.last_outcome,
            "hours_since_delve": round(self.hours_since_delve, 2),
        }

    @classmethod
    def from_dict(cls, dungeon_id: str, data: Any) -> "DungeonState":
        if not isinstance(data, dict):
            return cls(dungeon_id=dungeon_id)
        return cls(
            dungeon_id=dungeon_id,
            disturbance=_clamp(float(data.get("disturbance", 0.15)), 0.0, 1.0),
            loot_saturation=_clamp(float(data.get("loot_saturation", 1.0)), 0.55, 1.60),
            infestation=_clamp(float(data.get("infestation", 1.0)), 0.55, 1.50),
            last_delver=str(data.get("last_delver", "")),
            last_outcome=str(data.get("last_outcome", "")),
            hours_since_delve=max(0.0, float(data.get("hours_since_delve", 12.0))),
        )


# Module-level active provider (mirrors core/ecology.py `active_ecology()`).
_ACTIVE_LIVING_DUNGEONS: "LivingDungeonsSim | None" = None


def set_active_living_dungeons(sim: "LivingDungeonsSim | None") -> None:
    global _ACTIVE_LIVING_DUNGEONS
    _ACTIVE_LIVING_DUNGEONS = sim


def active_living_dungeons() -> "LivingDungeonsSim | None":
    return _ACTIVE_LIVING_DUNGEONS


class LivingDungeonsSim:
    """Hourly off-screen delving and dungeon pressure simulator."""

    def __init__(self, *, rng: random.Random | None = None) -> None:
        self.rng: random.Random = rng if rng is not None else random.Random(271828)
        self.states: dict[str, DungeonState] = {
            spec.dungeon_id: DungeonState(dungeon_id=spec.dungeon_id)
            for spec in DUNGEON_SPECS
        }
        self._delve_accum: float = 0.0
        self.recent_rumors: list[str] = []
        self.total_delves: int = 0
        self.total_wipes: int = 0
        self.total_recoveries: int = 0
        self.total_supplied_delves: int = 0
        self._chests_opened_in_run: dict[str, int] = {}
        self.named_away: dict[str, float] = {}                 # named explorer -> hours left underground
        self._named_clears: list[tuple[str, str]] = []         # (handle, dungeon name) for the careers sim

    def away_handles(self) -> set[str]:
        """Named explorers currently down a dungeon (their overworld rigs are hidden)."""
        return set(self.named_away)

    def pop_named_clears(self) -> list[tuple[str, str]]:
        out, self._named_clears = self._named_clears, []
        return out

    def state(self, dungeon_id: str) -> DungeonState:
        st = self.states.get(dungeon_id)
        if st is None:
            st = DungeonState(dungeon_id=dungeon_id)
            self.states[dungeon_id] = st
        return st

    # --- Player coupling ------------------------------------------------------------------------------------
    def note_player_enter(self, dungeon_id: str) -> None:
        st = self.state(dungeon_id)
        st.disturbance = _clamp(st.disturbance + 0.12, 0.0, 1.0)
        st.hours_since_delve = 0.0
        self._chests_opened_in_run[dungeon_id] = 0

    def note_player_room_clear(self, dungeon_id: str) -> None:
        st = self.state(dungeon_id)
        st.disturbance = _clamp(st.disturbance + 0.08, 0.0, 1.0)
        st.infestation = _clamp(st.infestation - 0.07, 0.55, 1.50)
        st.last_delver = "You"
        st.last_outcome = "player"
        st.hours_since_delve = 0.0

    def note_purge(self, dungeon_id: str, kills: int, *, by: str) -> None:
        """A finished Purge bounty: `kills` guardians fewer."""
        if dungeon_id not in DUNGEON_BY_ID:
            return
        st = self.state(dungeon_id)
        st.infestation = _clamp(st.infestation - PURGE_RELIEF_PER_KILL * max(0, int(kills)), 0.55, 1.50)
        self._push_rumor(f"{'you' if by == 'You' else by} thinned out {dungeon_display_name(dungeon_id)} for the bounty")

    def infestation_band(self, dungeon_id: str) -> int:
        """How crowded the dungeon is right now: 0 (as built), 1 (stirring) or 2 (infested)."""
        v = self.state(dungeon_id).infestation
        return 2 if v >= INFESTATION_SPILLOVER_THRESHOLD else (1 if v >= INFESTATION_STIRRING_THRESHOLD else 0)

    def chest_drop_bonus(self, dungeon_id: str) -> int:
        """Extra (or fewer) items rolled from a LootChest based on dungeon loot saturation."""
        sat = self.state(dungeon_id).loot_saturation
        if sat >= 1.25:
            return 1
        if sat <= 0.72:
            return -1
        return 0

    def claim_lost_relic_for_chest(
        self,
        dungeon_id: str,
        item_market: Any | None,
        *,
        rng: random.Random | None = None,
    ) -> tuple[Any | None, str | None]:
        """When the player breaks a chest in `dungeon_id`, possibly recover a lost `ItemMarket` relic.

        Returns `(InventoryItem | None, chronicle_line | None)`.
        """
        st = self.state(dungeon_id)
        st.loot_saturation = _clamp(st.loot_saturation - 0.06, 0.55, 1.60)
        if item_market is None or not hasattr(item_market, "lost_lots"):
            return None, None
        lost = item_market.lost_lots(dungeon_id)
        if not lost:
            return None, None
        opened = self._chests_opened_in_run.get(dungeon_id, 0) + 1
        self._chests_opened_in_run[dungeon_id] = opened
        r = rng or self.rng
        # 55% on the first chest in the run, guaranteed by the second chest so it never feels unfair.
        if opened < 2 and r.random() > 0.55:
            return None, None
        lot = lost[0]
        inv_item = self._materialize_lost_lot(lot, rng=r)
        if inv_item is None:
            return None, None
        item_market.recover_lost_lot(lot.uid, by="player")
        self.total_recoveries += 1
        dname = dungeon_display_name(dungeon_id)
        line = f"Recovered the lost {lot.name} from a chest in {dname}."
        self._push_rumor(f"someone pulled the lost {lot.name} back out of {dname}")
        return inv_item, line

    @staticmethod
    def _materialize_lost_lot(lot: Any, *, rng: random.Random | None = None) -> Any | None:
        """Reconstruct a concrete `InventoryItem` from a lost `Lot`."""
        try:
            from core.inventory import InventoryItem
            from assets.items.catalog import make_inventory_item

            payload = getattr(lot, "lost_item", None)
            if isinstance(payload, dict) and payload.get("item_id"):
                return InventoryItem.from_dict(payload)
            return make_inventory_item(str(lot.item_id), rng=rng)
        except Exception:
            return None

    def infested_dungeons(self, threshold: float = INFESTATION_SPILLOVER_THRESHOLD) -> list[DungeonSpec]:
        """Return all dungeons whose infestation has crossed the spillover threshold."""
        out: list[DungeonSpec] = []
        for spec in DUNGEON_SPECS:
            st = self.states.get(spec.dungeon_id)
            if st is not None and st.infestation >= threshold:
                out.append(spec)
        out.sort(key=lambda sp: -self.states[sp.dungeon_id].infestation)
        return out

    def biome_infestation_pressure(self, biome_id: str) -> float:
        """Return spillover danger (`0.0..1.0`) from infested dungeons adjacent to `biome_id`."""
        peak = 0.0
        for spec in DUNGEON_SPECS:
            if spec.adjacent_biome != biome_id:
                continue
            st = self.states.get(spec.dungeon_id)
            if st is not None and st.infestation >= INFESTATION_SPILLOVER_THRESHOLD:
                span = max(0.01, 1.50 - INFESTATION_SPILLOVER_THRESHOLD)
                peak = max(peak, _clamp((st.infestation - INFESTATION_SPILLOVER_THRESHOLD) / span, 0.15, 1.0))
        return peak

    # --- Hourly simulation ----------------------------------------------------------------------------------
    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        item_market: Any | None = None,
        virtual_explorers: Any | None = None,
        ecology: Any | None = None,
        guilds: Any | None = None,
        busy_handles: set[str] | frozenset[str] = frozenset(),
        safety_bonus: float = 0.0,
    ) -> list[tuple[str, str]]:
        """Advance dungeon pressure and run occasional off-screen delving expeditions.

        Returns `(history_category, text)` tuples for the Chronicle (never toasted).
        """
        if dt_game_hours <= 0.0:
            return []
        steps = min(MAX_STEPS_PER_TICK, max(1, int(dt_game_hours))) if dt_game_hours >= 1.0 else 0
        # Always advance continuous accumulators smoothly
        h = min(float(MAX_STEPS_PER_TICK), float(dt_game_hours))
        self.named_away = {k: v - h for k, v in self.named_away.items() if v > h}
        for st in self.states.values():
            st.hours_since_delve += h
            st.disturbance = _clamp(st.disturbance - 0.015 * h, 0.0, 1.0)
            # Undisturbed dungeons slowly accumulate loot and guardians
            quiet_factor = 1.0 - 0.6 * st.disturbance
            st.loot_saturation = _clamp(st.loot_saturation + 0.007 * quiet_factor * h, 0.55, 1.60)
            st.infestation = _clamp(st.infestation + INFESTATION_GROWTH_PER_HOUR * quiet_factor * h, 0.55, 1.50)

        # Infestation spillover: severely infested dungeons push raider pressure into the overworld ecology.
        if ecology is not None and hasattr(ecology, "pools"):
            infested = self.infested_dungeons()
            if infested:
                raider_pool = ecology.pools.get("monster:raiders")
                if raider_pool is not None:
                    spill = min(0.03 * len(infested) * h, 0.4)
                    ceiling = raider_pool.spec.cap * 1.15
                    if raider_pool.pop < ceiling:  # never trims a pool the seasons already pushed higher
                        raider_pool.pop = min(ceiling, raider_pool.pop + spill)

        events: list[tuple[str, str]] = []
        delve_interval = DELVE_INTERVAL_HOURS
        if guilds is not None and hasattr(guilds, "active_champion_guild"):
            if guilds.active_champion_guild() == "deepdelvers":
                delve_interval *= 0.88
        self._delve_accum += h
        delve_budget = max(1, steps) if steps > 0 else 1
        runs = 0
        while self._delve_accum >= delve_interval and runs < delve_budget:
            self._delve_accum -= delve_interval
            runs += 1
            ev = self._run_offscreen_delve(
                item_market=item_market, virtual_explorers=virtual_explorers,
                busy_handles=busy_handles, safety_bonus=safety_bonus,
            )
            if ev is not None:
                events.append(ev)
        return events

    def _pick_crew(self, virtual_explorers: Any | None, spec: DungeonSpec) -> list[Any]:
        """Pick a 2-4 explorer delve crew (leader first) from those who are home; the more skilled go down."""
        pool = getattr(virtual_explorers, "explorers", None) if virtual_explorers is not None else None
        if not pool:
            return []
        home = [ex for ex in pool if getattr(ex, "away_hours", 0.0) <= 0.0]
        size = min(len(home), self.rng.randint(2, 4))
        if size <= 0:
            return []
        picks = self.rng.sample(home, min(len(home), size * 3))
        picks.sort(key=lambda ex: -float(getattr(ex, "skill", 1.0)))
        return picks[:size]

    def _apply_crew(self, crew: list[Any], spec: DungeonSpec, outcome: str) -> None:
        """Take the crew off the gathering pool for a few hours and bank guild deeds / wipe consequences."""
        for ex in crew:
            if outcome == "wiped":
                ex.away_hours = float(self.rng.randint(8, 12))  # recovering
                ex.purse_copper = int(ex.purse_copper * 0.75)
            elif outcome == "cleared":
                ex.away_hours = float(self.rng.randint(4, 7))
                ex.bonus_deeds += CLEAR_DEED_PER_TIER * spec.tier
            else:
                ex.away_hours = float(self.rng.randint(3, 5))
                ex.bonus_deeds += RETREAT_DEED

    def _run_offscreen_delve(
        self,
        *,
        item_market: Any | None = None,
        virtual_explorers: Any | None = None,
        busy_handles: set[str] | frozenset[str] = frozenset(),
        safety_bonus: float = 0.0,
    ) -> tuple[str, str] | None:
        r = self.rng
        # Prefer dungeons with richer loot, a worse infestation (bounties) and lower recent disturbance
        weights = []
        for spec in DUNGEON_SPECS:
            st = self.state(spec.dungeon_id)
            weights.append(max(0.1, st.loot_saturation * st.infestation ** 2 * (1.25 - 0.6 * st.disturbance)))
        spec = r.choices(DUNGEON_SPECS, weights=weights, k=1)[0]
        crew = self._pick_crew(virtual_explorers, spec)
        leader = str(crew[0].handle) if crew else r.choice(_DELVER_HANDLES)
        named = [] if r.random() >= NAMED_LEADER_CHANCE else [
            h for h in WANDERER_HANDLES if h not in busy_handles and h not in self.named_away
        ]
        if named:
            leader = r.choice(named)
        supply_bonus = max(0.0, float(safety_bonus))
        if item_market is not None and getattr(item_market, "auction", None) is not None:
            ah = item_market.auction
            if hasattr(ah, "purchase_delve_supplies"):
                bought, bonus, bought_names = ah.purchase_delve_supplies(crew, spec, r)
                if bought > 0:
                    supply_bonus += bonus
                    self.total_supplied_delves += 1
                    self._push_rumor(f"{leader}'s crew stocked up on {bought_names[0]} before delving {spec.name}")
        ev = self._resolve_delve(spec, leader, item_market=item_market, supply_bonus=supply_bonus)
        outcome = self.state(spec.dungeon_id).last_outcome
        self._apply_crew(crew, spec, outcome)
        if named:
            self.named_away[leader] = float(r.randint(4, 7))
            if outcome == "cleared":
                self._named_clears.append((leader, spec.name))
        return ev

    def _resolve_delve(
        self,
        spec: DungeonSpec,
        leader: str,
        *,
        item_market: Any | None = None,
        supply_bonus: float = 0.0,
    ) -> tuple[str, str] | None:
        """Resolve one off-screen delve as a retreat, wipe or clear and apply its effect on the dungeon."""
        r = self.rng
        st = self.state(spec.dungeon_id)
        self.total_delves += 1
        st.last_delver = leader
        st.hours_since_delve = 0.0

        # Higher tier & infestation increase wipe/retreat risk; player-consigned supplies reduce it
        danger = _clamp(0.14 + 0.075 * spec.tier + 0.14 * (st.infestation - 1.0) - float(supply_bonus), 0.08, 0.65)
        roll = r.random()
        if roll < danger * 0.48:
            # Wipe!
            st.last_outcome = "wiped"
            st.disturbance = _clamp(st.disturbance + 0.20, 0.0, 1.0)
            st.infestation = _clamp(st.infestation + 0.08, 0.55, 1.50)
            self.total_wipes += 1
            lost_lot = None
            if item_market is not None and hasattr(item_market, "lost_lots"):
                if len(item_market.lost_lots()) < MAX_LOST_LOTS:
                    lost_lot = item_market.mark_lot_lost(spec.dungeon_id, rng=r)
            if lost_lot is not None:
                self._push_rumor(f"{leader}'s crew lost the {lost_lot.name} down in {spec.name}")
                return (
                    "world",
                    f"{leader}'s delving party was routed in {spec.name}, leaving behind the {lost_lot.name}.",
                )
            self._push_rumor(f"{leader}'s squad barely escaped {spec.name} empty-handed")
            return ("world", f"{leader}'s delving party was forced out of {spec.name}.")

        if roll < danger:
            # Tactical retreat
            st.last_outcome = "retreated"
            st.disturbance = _clamp(st.disturbance + 0.16, 0.0, 1.0)
            self._push_rumor(f"{leader} turned back from {spec.name}—said the halls were crawling")
            return None

        # Cleared!
        st.last_outcome = "cleared"
        st.disturbance = _clamp(st.disturbance + 0.32, 0.0, 1.0)
        st.loot_saturation = _clamp(st.loot_saturation - 0.24, 0.55, 1.60)
        st.infestation = _clamp(st.infestation - CLEAR_INFESTATION_RELIEF, 0.55, 1.50)

        # Small chance to recover an old lost lot so lost lots never stagnate forever
        if item_market is not None and hasattr(item_market, "lost_lots"):
            old_lost = [
                lot for lot in item_market.lost_lots(spec.dungeon_id)
                if getattr(lot, "lost_hours", 0.0) >= NPC_RECOVERY_MIN_HOURS
            ]
            if old_lost and r.random() < 0.28:
                rec = item_market.recover_lost_lot(old_lost[0].uid, by="npc", rng=r)
                if rec is not None:
                    self.total_recoveries += 1
                    holder = item_market.holder_name(rec)
                    self._push_rumor(f"{leader} hauled the lost {rec.name} out of {spec.name} and sold it to {holder}")
                    return (
                        "world",
                        f"{leader} recovered the lost {rec.name} from {spec.name} and sold it to {holder}.",
                    )

        self._push_rumor(f"{leader}'s crew raided {spec.name} and hauled out fresh salvage")
        return ("world", f"{leader}'s delving party raided {spec.name}.")

    def _push_rumor(self, text: str) -> None:
        self.recent_rumors.append(text)
        if len(self.recent_rumors) > 10:
            self.recent_rumors = self.recent_rumors[-10:]

    def sample_rumor(self, *, item_market: Any | None = None, rng: random.Random | None = None) -> str | None:
        r = rng or self.rng
        candidates: list[str] = list(self.recent_rumors)
        if item_market is not None and hasattr(item_market, "lost_lots"):
            for lot in item_market.lost_lots():
                dname = dungeon_display_name(lot.lost_in)
                candidates.append(f"the {lot.name} is still down in {dname} waiting for someone bold enough")
        # Also mention a brimming or freshly raided dungeon
        brimming = [s for s in DUNGEON_SPECS if self.state(s.dungeon_id).loot_saturation >= 1.28]
        if brimming:
            sp = r.choice(brimming)
            candidates.append(f"the chests down in {sp.name} must be brimming by now")
        infested = self.infested_dungeons()
        if infested:
            candidates.append(f"{r.choice(infested).name} is crawling, with more guardians in there than anyone remembers")
        if not candidates:
            return None
        return r.choice(candidates)

    # --- Persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "states": {did: st.to_dict() for did, st in self.states.items()},
            "delve_accum": round(self._delve_accum, 3),
            "recent_rumors": list(self.recent_rumors[-10:]),
            "total_delves": self.total_delves,
            "total_wipes": self.total_wipes,
            "total_recoveries": self.total_recoveries,
            "total_supplied_delves": self.total_supplied_delves,
            "named_away": {h: round(v, 2) for h, v in self.named_away.items()},
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        raw_states = data.get("states")
        if isinstance(raw_states, dict):
            for spec in DUNGEON_SPECS:
                if spec.dungeon_id in raw_states:
                    self.states[spec.dungeon_id] = DungeonState.from_dict(
                        spec.dungeon_id, raw_states[spec.dungeon_id]
                    )
        self._delve_accum = max(0.0, float(data.get("delve_accum", 0.0)))
        raw_rumors = data.get("recent_rumors")
        if isinstance(raw_rumors, list):
            self.recent_rumors = [str(x) for x in raw_rumors[-10:]]
        self.total_delves = max(0, int(data.get("total_delves", 0)))
        self.total_wipes = max(0, int(data.get("total_wipes", 0)))
        self.total_recoveries = max(0, int(data.get("total_recoveries", 0)))
        self.total_supplied_delves = max(0, int(data.get("total_supplied_delves", 0)))
        raw_away = data.get("named_away")
        self.named_away = (
            {str(h): float(v) for h, v in raw_away.items() if h in WANDERER_HANDLES and float(v) > 0.0}
            if isinstance(raw_away, dict) else {}
        )
