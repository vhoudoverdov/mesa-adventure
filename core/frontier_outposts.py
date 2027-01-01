"""Zero-GPU Frontier Outposts & Contested Roads simulation (`core/frontier_outposts.py`).

Connects `VirtualExplorerSim`, `GuildSim`, `CaravanSim`, `EcologySim`, `LivingDungeonsSim`, and
`WeatherFrontsSim` to 6 persistent roadside crossroads (`core/frontier_outposts_site.py`).

Features a continuous frontline tug-of-war (`control: -100..+100`) with a day/night pendulum,
overextension rubber-banding (so the realm never stagnates at 6-0 or 0-6), and spaced-out
contested flashpoints (`10-18h` realm cadence, `20h` per-site quiet window) that resolve
off-screen when away or switch to unscripted real-time 3D combat (`core/frontier_skirmish.py`)
when the player rides up. A raid on a fort the player has chartered can also be commanded on the War Table
(`begin_command` / `settle_command`, rules in `core/war_table.py`); the battle is kept on `ActiveSkirmish.battle`
and saved with it, so a battle cut short by quitting is finished by the AI from where it stood.

Hired crews raise buildings and Great Works, raider strongholds raise their own (`core/fort_works.py`), and forts send
goods along the roads on supply wagons (`core/supply_wagons.py`). The forts also build, staff and endanger Crownwatch
Castle (`core/crown_seat.py`, `self.crown`); all of it is stepped here once an hour. Raids on friendly forts are sent by
the Host across the sea and arrive by fleet (`core/host_war.py`, `self.host`).

All deterministic rolls use `zlib.crc32` (never `hash()`). Persisted under `"frontier_outposts"`.
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field, replace
from typing import Any, Collection

from core.explorer_roster import WANDERER_HANDLES
from core.frontier_outposts_site import (
    ESTABLISHED_OUTPOST_STAGES,
    FRIENDLY_OUTPOST_STAGES,
    HOSTILE_OUTPOST_STAGES,
    MAX_FORT_TIER,
    OUTPOST_ADJACENCY,
    OUTPOST_SITE_BY_ID,
    OUTPOST_SITES,
    OUTPOST_STAGES,
    STAGE_PRETTY,
    TIER_BUILD_HOURS,
    GarrisonBand,
    OutpostSiteSpec,
    next_building_label,
    next_tier_progress,
    outpost_tier_title,
    pick_garrison_band,
    pick_skirmish_raiders,
    tier_for_build_hours,
)
from core.fort_garrison import (
    CHARTER_MIN_CONTRIB,
    CORRIDOR_TOLL_CAP,
    CORRIDOR_TOLL_STEP,
    PLAYER_CONTRIB_BOLSTER,
    PLAYER_CONTRIB_DEFEND,
    PLAYER_CONTRIB_RECLAIM,
    RELAY_ESCORT_BONUS,
    TOWER_LEVEL_RAID_MULT,
    WORKER_LOAD_BUILD_HOURS,
    WORKER_LOAD_CONTROL,
    WORKER_BY_ID,
    WORKER_LOAD_RELIEF,
    FortHoldings,
    charter_cap,
    charter_fee,
    rich_good,
)
from core.fort_works import (
    ARCHER_TOWER_RAID_MULT,
    BALLISTA_BASTION_RAID_MULT,
    BEACON_DEFENSE,
    BEACON_PUSH,
    HERB_BED,
    DITCH_ASSAULT_MULT,
    DITCH_ODDS,
    DRUMS_PUSH,
    KENNELS_RISK_MULT,
    MAST_RAID_MULT,
    PHASES,
    RAIDER_BY_ID,
    ROAD_RISK_MULT,
    SCOUT_HOURS,
    SIEGE_ODDS,
    SIEGE_RAID_MULT,
    PlotView,
    RaiderWorks,
    phase_for,
)
from core.crown_seat import CrownSeat
from core.guilds import GUILD_BY_ID, GUILD_SPECS
from core.host_strongholds import war_beasts
from core import war_tide
from core.host_war import MIN_LEAD_HOURS, PLAN_HOURS, STRENGTH_ODDS, HostWar
from core.supply_wagons import (
    AMBUSH_HOURS,
    CASTLE_ID,
    MARKET_COPPER_PER_GOOD,
    MARKET_ID,
    WAGON_LOAD,
    SupplyWagon,
    SupplyWagons,
    ambush_risk,
    can_link,
    nearest_landmark,
    stop_name,
)
from core.virtual_explorers import rhythm_factor

STAGE_COOLDOWN_HOURS: float = 10.0
SACKED_DURATION_HOURS: float = 30.0
SKIRMISH_OFFSCREEN_HOURS: float = 3.5
SKIRMISH_SITE_COOLDOWN_HOURS: float = 20.0
FLASHPOINT_MIN_HOURS: float = 10.0
FLASHPOINT_MAX_HOURS: float = 18.0
MAX_STEPS_PER_TICK: int = 120

BOLSTER_QTY: int = 2
BOLSTER_PROSPERITY: float = 18.0
BOLSTER_BUILD_HOURS: float = 48.0
BOLSTER_STANDING: int = 3
BOLSTER_XP: int = 45
RECLAIM_STANDING: int = 4
SABOTAGE_XP: int = 65
SABOTAGE_STANDING: int = 3


GRAND_SIEGE_COOLDOWN_HOURS: float = 120.0
GRAND_SIEGE_BOUNTY: tuple[int, int, int] = (1200, 600, 12)


def war_spoils_bounty(razed_tier: int, *, dread_hegemony: bool = False) -> tuple[int, int, int]:
    """Return `(copper, xp, standing)` bounty for razing a Monster fort of `razed_tier` (1..5).
    Pays a +50% crusade bonus when shattering a Dread Hegemony (4+ unsabotaged Monster T5 Bastions)."""
    t = max(1, min(MAX_FORT_TIER, int(razed_tier)))
    table: dict[int, tuple[int, int, int]] = {
        1: (0, 0, 0),
        2: (65, 55, 2),
        3: (140, 110, 3),
        4: (260, 190, 5),
        5: (450, 320, 8),
    }
    c, xp, stand = table[t]
    if dread_hegemony and t >= 4:
        return (int(round(c * 1.5)), int(round(xp * 1.5)), int(round(stand * 1.5)))
    return (c, xp, stand)

_DEFAULT_STAGE_CONTROL: dict[str, float] = {
    "raider_camp": -62.0,
    "sacked": -26.0,
    "bivouac": 12.0,
    "waystation": 48.0,
    "thriving_post": 84.0,
}

# Preferred local named wanderers per biome corridor for realistic regional skirmish squads.
_BIOME_WANDERERS: dict[str, tuple[str, ...]] = {
    "badlands": ("badlands_kade", "cactus_jack", "mesa_milo", "sunset_sam", "dusty_marisol"),
    "mesa": ("cactus_jack", "mesa_milo", "sunset_sam", "smith_toren", "canyon_yara"),
    "valley": ("trout_wizard", "shiny_hunter99", "pine_lofi", "prairie_wren"),
    "fen": ("fen_fiona", "trout_wizard", "briar_wren", "forest_rowan", "bog_barnaby"),
    "dark_forest": ("forest_rowan", "briar_wren", "fen_fiona", "watch_garrick", "thornwood_maeve"),
    "prairie": ("prairie_wren", "prairie_finn", "sunset_sam", "taiga_astrid"),
    "taiga": ("taiga_astrid", "taiga_tor", "pine_lofi", "prairie_finn"),
    "alpine": ("frost_pip", "taiga_astrid", "taiga_tor", "watch_garrick", "summit_kofi"),
    "dwarven": ("iron_bram", "smith_toren", "caldera_nora", "cactus_jack", "copper_dagna"),
    "caldera": ("caldera_nora", "iron_bram", "badlands_kade", "wyrd_gideon", "ember_idris", "ashen_tobias"),
    "coast": ("coral_claire", "dock_gremlin", "mesa_milo", "spore_sylvie", "tidepool_remy"),
    "hollow": ("spore_sylvie", "coral_claire", "briar_wren", "scribe_elara", "glimmer_odette"),
}


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _control_to_prosperity(control: float) -> float:
    return round(max(0.0, min(100.0, (float(control) + 100.0) * 0.5)), 2)


# Conditions that swell a real War Table raid: (label, extra raider strength).
RAID_NIGHT: tuple[str, float] = ("Night attack", 0.08)
RAID_STORM: tuple[str, float] = ("Storm", 0.08)
RAID_PLENTY: tuple[str, float] = ("Raiders abound", 0.07)
RAID_BLOOD_MOON: tuple[str, float] = ("Blood Moon", 0.12)


@dataclass(frozen=True)
class RaidReport:
    """Outcome of a commanded raid, Grand Siege, or offensive assault."""

    won: bool
    retreated: bool
    line: str                                # Chronicle line
    importance: int
    notes: tuple[str, ...] = ()              # what it cost, for the result screen
    grand_siege_won: bool = False
    razed_tier: int = 0
    dread_hegemony: bool = False


@dataclass
class ActiveSkirmish:
    """An active contested frontline skirmish at one Frontier Outpost."""

    kind: str                              # "raid_assault" | "explorer_push"
    explorer_handles: tuple[str, ...]      # 2-3 named wanderers contesting the site
    hours_left: float = SKIRMISH_OFFSCREEN_HOURS
    serial: int = 1
    live_active: bool = False              # transient: True while playing out live near player
    battle: Any | None = None              # `WarTableBattle` once the player has taken command
    grand_siege: bool = False              # True for a Raider Coalition Grand Siege
    relief: list[tuple[str, int, int]] = field(default_factory=list)  # [(unit_id, strength, vet_wins), ...]
    strength: float = 1.0                  # raiders left after the player met them on the road
    by_sea: bool = False                   # sent by the Host (`core/host_war.py`)
    beasts: bool = False                   # with war-beasts from its pens (`core/host_strongholds.py`)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "k": self.kind,
            "ex": list(self.explorer_handles),
            "h": round(max(0.0, float(self.hours_left)), 2),
            "s": int(self.serial),
        }
        if self.battle is not None:
            out["wt"] = self.battle.to_dict()
        if self.grand_siege:
            out["gs"] = True
        if self.relief:
            out["rl"] = [[u, int(s), int(w)] for u, s, w in self.relief]
        if self.strength < 1.0:
            out["str"] = round(self.strength, 3)
        if self.by_sea:
            out["sea"] = True
        if self.beasts:
            out["be"] = True
        return out

    @classmethod
    def from_dict(cls, data: Any) -> "ActiveSkirmish | None":
        if not isinstance(data, dict):
            return None
        kind = str(data.get("k", ""))
        if kind not in ("raid_assault", "explorer_push"):
            return None
        raw_ex = data.get("ex")
        if not isinstance(raw_ex, list):
            return None
        handles = tuple(str(h) for h in raw_ex if str(h) in WANDERER_HANDLES)
        if not handles:
            return None
        try:
            h_left = max(0.25, float(data.get("h", SKIRMISH_OFFSCREEN_HOURS)))
            serial = max(1, int(data.get("s", 1)))
            strength = max(0.25, min(1.0, float(data.get("str", 1.0))))
        except (TypeError, ValueError):
            return None
        battle = None
        if data.get("wt") is not None:
            from core.war_table import WarTableBattle

            battle = WarTableBattle.from_dict(data["wt"])
        relief: list[tuple[str, int, int]] = []
        raw_rl = data.get("rl")
        if isinstance(raw_rl, list):
            for item in raw_rl:
                if isinstance(item, list) and len(item) >= 3:
                    relief.append((str(item[0]), max(1, int(item[1])), max(0, int(item[2]))))
        return cls(
            kind=kind, explorer_handles=handles, hours_left=h_left, serial=serial, battle=battle,
            grand_siege=bool(data.get("gs", False)), relief=relief, strength=strength, by_sea=bool(data.get("sea", False)),
            beasts=bool(data.get("be", False)),
        )


@dataclass(frozen=True)
class FrontlineEffects:
    """Realm-wide consequences of the Frontier Outposts faction tug-of-war."""

    tier: str                    # "realm_secured" | "explorer_advantage" | "stalemate" | "raider_ascendancy" | "frontier_crisis"
    label: str
    explorers_held: int
    contested: int
    raiders_held: int
    caravan_risk_mult: float
    vendor_price_mult: float
    hearth_buff_seconds: float
    summary: str


@dataclass
class OutpostState:
    site_id: str
    stage: str = "bivouac"
    control: float = 12.0                  # -100 (entrenched raiders) .. +100 (thriving explorer fort)
    prosperity: float = 56.0               # 0..100 compatibility mirror of `(control + 100) / 2`
    raid_pressure: float = 15.0
    sponsor_guild: str = ""
    guild_contrib: dict[str, float] = field(default_factory=dict)
    stage_cooldown_h: float = 6.0
    sacked_hours_left: float = 0.0
    occupation_serial: int = 1
    garrison_cleared: bool = False
    siege_serial: int = 0
    ration_claimed_day: int = -1
    skirmish: ActiveSkirmish | None = None
    skirmish_cooldown_h: float = 0.0
    flips: int = 0
    held_hours: float = 0.0
    tier: int = 1                          # 1..5 linear Warcraft-style faction building progression
    build_hours: float = 0.0               # cumulative construction/entrenchment hours in current ownership
    sabotaged: bool = False                # True when player sabotaged a T3-T5 Monster altar/pen
    razed_from_tier: int = 0               # tier burned down on last flip (for ruins, spoils, Chronicle)
    player_contrib: float = 0.0            # the player's personal support (bolster/reclaim/defend); gates charters
    raider_works: RaiderWorks | None = None   # read it through `raiders`, which knows whether it still applies
    breached: bool = False                 # True when a chartered T4-T5 fort lost a raid once and awaits repair

    @property
    def raiders(self) -> RaiderWorks | None:
        """What the raiders now holding this fort have built, or None."""
        rw = self.raider_works
        return rw if rw is not None and self.stage == "raider_camp" and rw.serial == self.occupation_serial else None

    def raider_has(self, work_id: str) -> bool:
        """True while `work_id` stands here and works (sabotage silences a stronghold's buildings)."""
        rw = self.raiders
        return rw is not None and not self.sabotaged and work_id in rw.built

    def sync_prosperity(self) -> None:
        self.control = round(max(-100.0, min(100.0, float(self.control))), 2)
        self.prosperity = _control_to_prosperity(self.control)
        self.tier = max(1, min(MAX_FORT_TIER, int(self.tier)))
        self.build_hours = round(max(0.0, float(self.build_hours)), 2)

    def visual_key(self) -> tuple[str, str, int]:
        guild = self.sponsor_guild if self.stage in ("waystation", "thriving_post", "sacked") else ""
        t = 1 if self.stage == "sacked" else max(1, min(MAX_FORT_TIER, int(self.tier)))
        return (self.stage, guild, t)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "st": self.stage,
            "ct": round(self.control, 2),
            "pr": round(self.prosperity, 2),
            "rp": round(self.raid_pressure, 2),
            "sg": self.sponsor_guild,
            "gc": {k: round(v, 2) for k, v in self.guild_contrib.items() if v >= 0.05},
            "cd": round(max(0.0, self.stage_cooldown_h), 2),
            "sh": round(max(0.0, self.sacked_hours_left), 2),
            "os": int(self.occupation_serial),
            "cl": bool(self.garrison_cleared),
            "ss": int(self.siege_serial),
            "rd": int(self.ration_claimed_day),
            "scd": round(max(0.0, self.skirmish_cooldown_h), 2),
            "fl": int(self.flips),
            "hh": round(max(0.0, self.held_hours), 2),
            "tr": int(max(1, min(MAX_FORT_TIER, self.tier))),
            "bh": round(max(0.0, self.build_hours), 2),
        }
        if self.sabotaged:
            out["sb"] = True
        if self.razed_from_tier > 0:
            out["rt"] = int(self.razed_from_tier)
        if self.player_contrib >= 0.05:
            out["pc"] = round(self.player_contrib, 2)
        if self.skirmish is not None:
            out["sk"] = self.skirmish.to_dict()
        if self.raiders is not None:
            out["rw"] = self.raiders.to_dict()
        if self.breached:
            out["br"] = True
        return out

    @classmethod
    def from_dict(cls, site: OutpostSiteSpec, data: Any) -> "OutpostState":
        if not isinstance(data, dict):
            return cls.seeded_default(site)
        st = str(data.get("st", site.default_stage))
        if st not in OUTPOST_STAGES:
            st = site.default_stage
        sg = str(data.get("sg", site.default_guild))
        if sg and sg not in GUILD_BY_ID:
            sg = ""
        raw_gc = data.get("gc")
        gc: dict[str, float] = {}
        if isinstance(raw_gc, dict):
            for k, v in raw_gc.items():
                if str(k) in GUILD_BY_ID and isinstance(v, (int, float)) and not isinstance(v, bool):
                    gc[str(k)] = max(0.0, float(v))
        if "ct" in data:
            ctrl = max(-100.0, min(100.0, float(data.get("ct", _DEFAULT_STAGE_CONTROL[st]))))
        else:
            # Backwards compatibility for pre-control saves
            old_pr = max(0.0, min(100.0, float(data.get("pr", 50.0))))
            ctrl = max(-100.0, min(100.0, old_pr * 2.0 - 100.0))
        hh = max(0.0, float(data.get("hh", 0.0)))
        if "tr" in data:
            tier = max(1, min(MAX_FORT_TIER, int(data.get("tr", 1))))
        else:
            tier = 4 if st == "thriving_post" else (2 if st == "waystation" else 1)
        if "bh" in data:
            bh = max(0.0, float(data.get("bh", 0.0)))
        else:
            bh = max(hh, TIER_BUILD_HOURS[tier - 1])
        obj = cls(
            site_id=site.site_id,
            stage=st,
            control=ctrl,
            prosperity=_control_to_prosperity(ctrl),
            raid_pressure=max(0.0, min(100.0, float(data.get("rp", 15.0)))),
            sponsor_guild=sg,
            guild_contrib=gc,
            stage_cooldown_h=max(0.0, float(data.get("cd", 0.0))),
            sacked_hours_left=max(0.0, float(data.get("sh", 0.0))),
            occupation_serial=max(1, int(data.get("os", 1))),
            garrison_cleared=bool(data.get("cl", False)),
            siege_serial=max(0, int(data.get("ss", 0))),
            ration_claimed_day=int(data.get("rd", -1)),
            skirmish=ActiveSkirmish.from_dict(data.get("sk")),
            skirmish_cooldown_h=max(0.0, float(data.get("scd", 0.0))),
            flips=max(0, int(data.get("fl", 0))),
            held_hours=hh,
            tier=tier,
            build_hours=bh,
            sabotaged=bool(data.get("sb", False)),
            razed_from_tier=max(0, min(MAX_FORT_TIER, int(data.get("rt", 0)))),
            player_contrib=max(0.0, float(data.get("pc", 0.0))),
            raider_works=RaiderWorks.from_dict(data.get("rw")),
            breached=bool(data.get("br", False)),
        )
        obj.sync_prosperity()
        return obj

    @classmethod
    def seeded_default(cls, site: OutpostSiteSpec, seed: int = 0) -> "OutpostState":
        st = site.default_stage
        sg = site.default_guild if site.default_guild in GUILD_BY_ID else ""
        gc: dict[str, float] = {}
        if sg:
            gc[sg] = 32.0
        jitter = ((_crc(f"init|{seed}|{site.site_id}") % 9) - 4) * 2.0
        ctrl = max(-92.0, min(92.0, _DEFAULT_STAGE_CONTROL[st] + jitter))
        init_tier = 4 if st == "thriving_post" else (2 if st == "waystation" else 1)
        init_hh = float(24 + (_crc(f"hh|{seed}|{site.site_id}") % 72)) if st in ESTABLISHED_OUTPOST_STAGES else 0.0
        init_bh = max(init_hh, TIER_BUILD_HOURS[init_tier - 1])
        return cls(
            site_id=site.site_id,
            stage=st,
            control=round(ctrl, 2),
            prosperity=_control_to_prosperity(ctrl),
            raid_pressure=24.0 if st in ESTABLISHED_OUTPOST_STAGES else 10.0,
            sponsor_guild=sg,
            guild_contrib=gc,
            stage_cooldown_h=float(3 + (_crc(f"cd|{seed}|{site.site_id}") % 6)),
            occupation_serial=1,
            garrison_cleared=(st not in HOSTILE_OUTPOST_STAGES),
            skirmish_cooldown_h=float(_crc(f"scd|{seed}|{site.site_id}") % 6),
            held_hours=init_hh,
            tier=init_tier,
            build_hours=init_bh,
        )


class FrontierOutpostsSim:
    """Hourly zero-GPU director for the 6 contested roadside frontier outposts."""

    def __init__(self, seed: int | None = None, rng: random.Random | None = None) -> None:
        self._seed: int = 0 if seed is None else int(seed)
        self.rng: random.Random = rng or random.Random(seed)
        self.states: dict[str, OutpostState] = {
            s.site_id: OutpostState.seeded_default(s, self._seed) for s in OUTPOST_SITES
        }
        self._hour_accum: float = 0.0
        self._recent_rumors: list[str] = []
        self.flashpoint_serial: int = 0
        self.next_flashpoint_h: float = self._roll_flashpoint_wait(0, initial=True)
        # The player's Warden's Charters: fort treasuries, garrison troops and road tolls (`core/fort_garrison.py`).
        self.holdings: FortHoldings = FortHoldings()
        self.wagons: SupplyWagons = SupplyWagons()
        self.wagons_held: set[int] = set()   # serials being fought over in front of the player (never saved)
        self.crown: CrownSeat = CrownSeat(self._seed)     # what the forts build at Crownwatch Castle
        self.host: HostWar = HostWar()       # the enemy across the sea, and the fleet it has sent
        self._tension_args: tuple[dict[str, float], dict[str, float], dict[str, bool]] = ({}, {}, {})   # last hour's
        self.grand_sieges_won: int = 0
        self.grand_siege_cooldown_h: float = 0.0

    def _roll_flashpoint_wait(self, serial: int, *, initial: bool = False) -> float:
        span = FLASHPOINT_MAX_HOURS - FLASHPOINT_MIN_HOURS
        frac = (_crc(f"fp_wait|{self._seed}|{serial}") % 1000) / 1000.0
        wait = FLASHPOINT_MIN_HOURS + frac * span
        return round(wait * (0.65 if initial else 1.0), 2)

    def state_for(self, site_id: str) -> OutpostState:
        return self.states[site_id]

    def visual_snapshot(self) -> dict[str, tuple[str, str, int, tuple[PlotView, ...]]]:
        """Compact `{site_id: (stage, visual_guild, tier, plots)}` snapshot for `WorldScene` & `WorldData` syncs."""
        return {sid: (*st.visual_key(), self.plots_at(sid)) for sid, st in self.states.items()}

    def plots_at(self, site_id: str) -> tuple[PlotView, ...]:
        """Works standing or going up at `site_id`, whoever holds it."""
        st, h = self.states[site_id], self.holdings.get(site_id)
        if st.stage in FRIENDLY_OUTPOST_STAGES:
            if h is None:
                return ()
            mine = rich_good(OUTPOST_SITE_BY_ID[site_id].primary_biome) == "ore"
            bed = ((-2, HERB_BED, PHASES),) if h.worker_count("herbalist") > 0 else ()
            return tuple((i, "deep_mine" if mine and w == "workshop" else w, phase) for i, w, phase in h.plots()) + bed
        rw = st.raiders
        if rw is None:
            return ()
        out = [(i, w, PHASES) for i, w in enumerate(rw.built)]
        if rw.project:
            out.append((len(rw.built), rw.project, phase_for(rw.progress)))
        return tuple(out)

    def active_skirmish_sites(self) -> list[tuple[OutpostSiteSpec, OutpostState]]:
        """Return `[(site, state), ...]` for every outpost with an active contested skirmish."""
        return [
            (s, self.states[s.site_id])
            for s in OUTPOST_SITES
            if self.states[s.site_id].skirmish is not None
        ]

    def frontline_counts(self) -> tuple[int, int, int]:
        """Return `(explorers_held, contested, raiders_held)` across the 6 frontier outposts."""
        exp_n = 0
        con_n = 0
        rai_n = 0
        for s in OUTPOST_SITES:
            st = self.states[s.site_id]
            if st.skirmish is not None:
                con_n += 1
            elif st.stage in FRIENDLY_OUTPOST_STAGES:
                exp_n += 1
            else:
                rai_n += 1
        return exp_n, con_n, rai_n

    # --- T5 Corridors, Symmetrical Hostile Mirrors & Marshal's Commission ------------------------------------
    def linked_t5_corridors(self) -> list[tuple[str, str]]:
        """Unique adjacent pairs of friendly T5 Citadels along `OUTPOST_ADJACENCY`."""
        pairs: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for sid, st in self.states.items():
            if st.stage not in FRIENDLY_OUTPOST_STAGES or st.tier < 5:
                continue
            for adj_id in OUTPOST_ADJACENCY.get(sid, ()):
                ast = self.states.get(adj_id)
                if ast is None or ast.stage not in FRIENDLY_OUTPOST_STAGES or ast.tier < 5:
                    continue
                edge = (sid, adj_id) if sid < adj_id else (adj_id, sid)
                if edge not in seen:
                    seen.add(edge)
                    pairs.append(edge)
        return pairs

    def corridor_neighbors(self, site_id: str) -> list[str]:
        """Adjacent friendly T5 Citadels linked to `site_id` (empty unless `site_id` is itself a friendly T5)."""
        st = self.states.get(site_id)
        if st is None or st.stage not in FRIENDLY_OUTPOST_STAGES or st.tier < 5:
            return []
        return [
            adj for adj in OUTPOST_ADJACENCY.get(site_id, ())
            if adj in self.states and self.states[adj].stage in FRIENDLY_OUTPOST_STAGES and self.states[adj].tier >= 5
        ]

    def linked_hostile_t5_corridors(self) -> list[tuple[str, str]]:
        """Unique adjacent pairs of unsabotaged Monster T5 Warlord's Bastions (Raider Gauntlets)."""
        pairs: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for sid, st in self.states.items():
            if st.stage != "raider_camp" or st.tier < 5 or st.sabotaged:
                continue
            for adj_id in OUTPOST_ADJACENCY.get(sid, ()):
                ast = self.states.get(adj_id)
                if ast is None or ast.stage != "raider_camp" or ast.tier < 5 or ast.sabotaged:
                    continue
                edge = (sid, adj_id) if sid < adj_id else (adj_id, sid)
                if edge not in seen:
                    seen.add(edge)
                    pairs.append(edge)
        return pairs

    def hostile_corridor_neighbors(self, site_id: str) -> list[str]:
        """Adjacent unsabotaged Monster T5 Bastions linked to `site_id`."""
        st = self.states.get(site_id)
        if st is None or st.stage != "raider_camp" or st.tier < 5 or st.sabotaged:
            return []
        return [
            adj for adj in OUTPOST_ADJACENCY.get(site_id, ())
            if adj in self.states and self.states[adj].stage == "raider_camp"
            and self.states[adj].tier >= 5 and not self.states[adj].sabotaged
        ]

    def hostile_bastion_projection(self, site_id: str) -> str:
        """Biome-matched passive threat for an unsabotaged Monster T5 Bastion:
        `'plunder'` (badlands/coast), `'hex'` (dark_forest/hollow), `'war_forge'` (dwarven/taiga)."""
        st = self.states.get(site_id)
        site = OUTPOST_SITE_BY_ID.get(site_id)
        if st is None or site is None or st.stage != "raider_camp" or st.tier < 5 or st.sabotaged:
            return ""
        return {
            "badlands": "plunder",
            "coast": "plunder",
            "dark_forest": "hex",
            "hollow": "hex",
            "dwarven": "war_forge",
            "taiga": "war_forge",
        }.get(site.primary_biome, "")

    def dread_hegemony_active(self) -> bool:
        """True when raiders hold 4+ unsabotaged T5 Warlord's Bastions."""
        n = sum(
            1 for s in OUTPOST_SITES
            if self.states[s.site_id].stage == "raider_camp"
            and self.states[s.site_id].tier >= 5
            and not self.states[s.site_id].sabotaged
        )
        return n >= 4

    def has_marshal_commission(self) -> bool:
        """True once the player has won a Grand Siege OR holds 2+ friendly T5 Citadels."""
        if self.grand_sieges_won > 0:
            return True
        t5_friendly = sum(
            1 for s in OUTPOST_SITES
            if self.states[s.site_id].stage in FRIENDLY_OUTPOST_STAGES and self.states[s.site_id].tier >= 5
        )
        return t5_friendly >= 2

    def has_relay_coverage(self, site_id: str) -> bool:
        """True when `site_id` or an adjacent friendly fort is a dedicated Signal & Relay Keep."""
        if self.holdings.specialization_of(site_id) == "relay":
            return True
        for adj in OUTPOST_ADJACENCY.get(site_id, ()):
            ast = self.states.get(adj)
            if ast is not None and ast.stage in FRIENDLY_OUTPOST_STAGES and self.holdings.specialization_of(adj) == "relay":
                return True
        return False

    def has_apothecary_aura(self, site_id: str) -> bool:
        """True when `site_id` or an adjacent friendly fort is a dedicated Apothecary Bastion."""
        if self.holdings.specialization_of(site_id) == "apothecary":
            return True
        for adj in OUTPOST_ADJACENCY.get(site_id, ()):
            ast = self.states.get(adj)
            if ast is not None and ast.stage in FRIENDLY_OUTPOST_STAGES and self.holdings.specialization_of(adj) == "apothecary":
                return True
        return False

    def dungeon_infestation_deltas(self) -> dict[str, float]:
        """Hourly infestation delta per biome from Delver's Staging Keeps (-0.015), Raider Gauntlets (+0.015),
        Hex/Spore Bastions (+0.012), and Dread Hegemony (+0.010 realm-wide)."""
        deltas: dict[str, float] = {}
        dread = self.dread_hegemony_active()
        for site in OUTPOST_SITES:
            st = self.states[site.site_id]
            d = 0.010 if dread else 0.0
            if st.stage in FRIENDLY_OUTPOST_STAGES and self.holdings.specialization_of(site.site_id) == "staging":
                d -= 0.015
            if self.hostile_corridor_neighbors(site.site_id):
                d += 0.015
            if self.hostile_bastion_projection(site.site_id) == "hex":
                d += 0.012
            if d != 0.0:
                for b in site.linked_biomes:
                    deltas[b] = deltas.get(b, 0.0) + d
        return deltas

    def frontline_effects(self) -> FrontlineEffects:
        """Compute realm-wide trade, caravan, and hearth-buff effects from current fort control."""
        exp_n, con_n, rai_n = self.frontline_counts()
        total = max(1, exp_n + con_n + rai_n)
        if exp_n >= 5:
            return FrontlineEffects(
                tier="realm_secured",
                label=f"Realm Secured ({exp_n}/{total})",
                explorers_held=exp_n,
                contested=con_n,
                raiders_held=rai_n,
                caravan_risk_mult=0.80,
                vendor_price_mult=0.92,
                hearth_buff_seconds=180.0,
                summary="Safe roads (-20% ambush risk) · Town vendors -8% · Extended Hearth Vigor",
            )
        if exp_n == 4:
            return FrontlineEffects(
                tier="explorer_advantage",
                label=f"Explorer Advantage ({exp_n}/{total})",
                explorers_held=exp_n,
                contested=con_n,
                raiders_held=rai_n,
                caravan_risk_mult=0.92,
                vendor_price_mult=0.96,
                hearth_buff_seconds=150.0,
                summary="Steady trade corridors (-8% ambush risk) · Town vendors -4%",
            )
        if rai_n >= 5:
            return FrontlineEffects(
                tier="frontier_crisis",
                label=f"Frontier Crisis ({rai_n}/{total} Raiders)",
                explorers_held=exp_n,
                contested=con_n,
                raiders_held=rai_n,
                caravan_risk_mult=1.32,
                vendor_price_mult=1.12,
                hearth_buff_seconds=120.0,
                summary="Roads perilous (+32% ambush risk) · Wartime scarcity (+12% vendor prices)",
            )
        if rai_n == 4:
            return FrontlineEffects(
                tier="raider_ascendancy",
                label=f"Raider Ascendancy ({rai_n}/{total})",
                explorers_held=exp_n,
                contested=con_n,
                raiders_held=rai_n,
                caravan_risk_mult=1.18,
                vendor_price_mult=1.06,
                hearth_buff_seconds=120.0,
                summary="Raiders emboldened (+18% ambush risk) · Supply surcharge (+6% vendor prices)",
            )
        return FrontlineEffects(
            tier="stalemate",
            label="Frontline Contested" if con_n > 0 else f"Frontier Stalemate ({exp_n}-{rai_n})",
            explorers_held=exp_n,
            contested=con_n,
            raiders_held=rai_n,
            caravan_risk_mult=1.0,
            vendor_price_mult=1.0,
            hearth_buff_seconds=120.0,
            summary="Even tug-of-war · Every fort held or lost shifts realm trade",
        )

    def can_travel_to(self, site_id: str) -> tuple[bool, str]:
        """True when `site_id` is an uncontested established fort (`waystation` / `thriving_post`) usable as a map waypoint,
        or the player's own chartered fort while raiders assault it (the Warden rides to its defence)."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None:
            return False, "Unknown frontier outpost."
        if self.can_command(site_id):
            return True, ""
        if st.skirmish is not None:
            return False, f"{site.name} is under attack — ride out to join the skirmish!"
        if st.stage in HOSTILE_OUTPOST_STAGES:
            return False, f"{site.name} is held by raiders — reclaim it to unlock its map waypoint."
        if st.stage not in ESTABLISHED_OUTPOST_STAGES:
            return False, f"{site.name} is only a bivouac — bolster it into a Waystation to unlock its map waypoint."
        return True, ""

    def tenure_days(self, site_id: str) -> int:
        st = self.states.get(site_id)
        return int(max(0.0, st.held_hours) // 24.0) if st is not None else 0

    def established_sites_near(self, x: float, z: float, radius: float = 55.0) -> list[OutpostSiteSpec]:
        """Return established (`waystation` / `thriving_post`) outposts within `radius` of `(x, z)`."""
        r2 = float(radius) * float(radius)
        return [
            s
            for s in OUTPOST_SITES
            if self.states[s.site_id].stage in ESTABLISHED_OUTPOST_STAGES
            and self.states[s.site_id].skirmish is None
            and ((s.x - x) ** 2 + (s.z - z) ** 2) <= r2
        ]

    def needs_raider_garrison(self, site_id: str) -> bool:
        """True when `site_id` is overrun/sacked (not in a live skirmish) and its garrison has not been slain."""
        st = self.states.get(site_id)
        return (
            st is not None
            and st.skirmish is None
            and st.stage in HOSTILE_OUTPOST_STAGES
            and not st.garrison_cleared
        )

    def garrison_band_for(self, site_id: str) -> GarrisonBand | None:
        """Return the deterministic regional occupying band (1..4 foes) for a hostile `site_id`, or None."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None or st.stage not in HOSTILE_OUTPOST_STAGES:
            return None
        return pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed, tier=st.tier)

    def skirmish_band_for(self, site_id: str) -> GarrisonBand | None:
        """Return the deterministic regional raiding party (2..4 foes) for an active skirmish at `site_id`."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None or st.skirmish is None:
            return None
        band = pick_skirmish_raiders(
            site,
            serial=st.skirmish.serial,
            n_explorers=len(st.skirmish.explorer_handles),
            seed=self._seed,
            tier=st.tier,
        )
        return replace(band, species=war_beasts(band.species)) if st.skirmish.beasts else band

    # --- Caravan couplings -----------------------------------------------------------------------------------
    def caravan_risk_multiplier(self, route_id: str) -> float:
        """Scale caravan ambush probability along `route_id` from linked frontier outposts, corridors,
        Signal & Relay Keeps, Raider Gauntlets, Plunder Bastions, and Dread Hegemony."""
        mult = self.frontline_effects().caravan_risk_mult
        if self.holdings.has_great("royal_road"):
            mult *= ROAD_RISK_MULT
        if self.dread_hegemony_active():
            mult *= 1.10
        for site in OUTPOST_SITES:
            if route_id not in site.caravan_route_ids:
                continue
            ost = self.states[site.site_id]
            if ost.skirmish is not None:
                mult *= 1.18
            elif ost.stage in FRIENDLY_OUTPOST_STAGES:
                mult *= self.holdings.escort_multiplier(site.site_id)  # chartered Outriders escort the road
                if self.has_relay_coverage(site.site_id):
                    mult *= (1.0 - RELAY_ESCORT_BONUS)
                c_links = len(self.corridor_neighbors(site.site_id))
                if c_links > 0:
                    mult *= max(0.85, 1.0 - 0.05 * c_links)
                if ost.tier >= 5:
                    mult *= 0.58
                elif ost.tier == 4 or ost.stage == "thriving_post":
                    mult *= 0.65
                elif ost.tier == 3:
                    mult *= 0.74
                elif ost.tier == 2 or ost.stage == "waystation":
                    mult *= 0.80
            elif ost.stage in HOSTILE_OUTPOST_STAGES:
                if ost.raider_has("kennels"):
                    mult *= KENNELS_RISK_MULT
                if ost.tier >= 5 and not ost.sabotaged:
                    mult *= 1.28
                    if self.hostile_bastion_projection(site.site_id) == "plunder":
                        mult *= 1.10
                    h_links = len(self.hostile_corridor_neighbors(site.site_id))
                    if h_links > 0:
                        mult *= 1.0 + 0.12 * min(2, h_links)
                elif ost.tier >= 4 and not ost.sabotaged:
                    mult *= 1.22
                else:
                    mult *= 1.18
        return max(0.38, min(1.55, mult))

    def note_caravan_outcome(self, route_id: str, *, ambushed: bool) -> list[tuple[str, str, int]]:
        """Feed a completed or ambushed Trade Caravan back into linked frontier outposts."""
        events: list[tuple[str, str, int]] = []
        for site in OUTPOST_SITES:
            if route_id not in site.caravan_route_ids:
                continue
            st = self.states[site.site_id]
            if ambushed:
                st.control -= 10.0
                st.raid_pressure = min(100.0, st.raid_pressure + 25.0)
                # Ambushes on a Raider Gauntlet corridor feed plunder back into the linked T5 Bastions.
                if self.hostile_corridor_neighbors(site.site_id):
                    st.control -= 3.0
                    st.raid_pressure = min(100.0, st.raid_pressure + 8.0)
            else:
                st.control += 11.0
                st.raid_pressure = max(0.0, st.raid_pressure - 8.0)
                st.guild_contrib["wayfarers"] = st.guild_contrib.get("wayfarers", 0.0) + 12.0
            st.sync_prosperity()
        return events

    # --- Live Skirmish Resolution & Player Reclamation / Bolster / Rest --------------------------------------
    def skirmish_window_hours(self, site_id: str, *, grand_siege: bool = False) -> float:
        """Off-screen resolution window (in-game hours). Chartered walled forts get a longer warning window."""
        st = self.states.get(site_id)
        tier = st.tier if st is not None else 1
        if self.holdings.is_chartered(site_id):
            return SKIRMISH_OFFSCREEN_HOURS + 1.0 * max(0, tier - 1) + (2.5 if grand_siege else 0.0)
        return SKIRMISH_OFFSCREEN_HOURS + (1.5 if grand_siege else 0.0)

    def resolve_live_skirmish(
        self,
        site_id: str,
        *,
        explorers_won: bool,
        player_helped: bool = False,
        guilds: Any | None = None,
        allow_breach: bool = True,
        breach_from_war_table: bool = False,
    ) -> tuple[str, int] | None:
        """Commit the outcome of an unscripted live 3D skirmish at `site_id`.

        Returns `(chronicle_line, importance)` or None if no skirmish was active.
        """
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None or st.skirmish is None:
            return None
        sk = st.skirmish
        st.skirmish = None
        st.skirmish_cooldown_h = SKIRMISH_SITE_COOLDOWN_HOURS
        res = self._apply_skirmish_result(
            site, st, sk, explorers_won=explorers_won, player_helped=player_helped, guilds=guilds,
            allow_breach=allow_breach, breach_from_war_table=breach_from_war_table,
        )
        if explorers_won and player_helped and st.stage in FRIENDLY_OUTPOST_STAGES:
            st.player_contrib += PLAYER_CONTRIB_DEFEND
        self._sync_holdings()
        return res

    # --- Commanding a raid on the War Table (`core/war_table.py`) --------------------------------------------
    def can_command(self, site_id: str) -> bool:
        """True while raiders assault a fort the player has chartered and nobody commands the defence yet."""
        st = self.states.get(site_id)
        return (st is not None and st.skirmish is not None and st.skirmish.kind == "raid_assault"
                and st.skirmish.battle is None and self.holdings.is_chartered(site_id))

    def raid_conditions(self, site_id: str, *, hour: float | None = None, weather_fronts: Any | None = None,
                        ecology: Any | None = None, blood_moon_active: bool = False) -> list[tuple[str, float]]:
        """What swells the raiders right now, mirroring the off-screen odds: `[(label, extra strength), ...]`."""
        site = OUTPOST_SITE_BY_ID[site_id]
        out: list[tuple[str, float]] = []
        if hour is not None and (hour >= 19.0 or hour < 5.5):
            out.append(RAID_NIGHT)
        harsh = weather_fronts.harsh_biomes() if weather_fronts is not None else set()
        if any(b in harsh for b in site.linked_biomes):
            out.append(RAID_STORM)
        if ecology is not None and float(ecology.abundance("monster", "raiders")) >= 1.10:
            out.append(RAID_PLENTY)
        if blood_moon_active:
            out.append(RAID_BLOOD_MOON)
        return out

    def raid_battle(self, site_id: str, conditions: Collection[tuple[str, float]] = (), *, raiders_left: float = 1.0,
                    explorer_strengths: tuple[int, ...] = (), troop_strengths: dict[str, list[int]] | None = None) -> Any:
        """Build (without starting) the War Table battle for the raid (or Grand Siege) at `site_id`."""
        from core.war_table import raid_battle

        st = self.states[site_id]
        sk, h, band = st.skirmish, self.holdings.get(site_id), self.skirmish_band_for(site_id)
        assert sk is not None and h is not None and band is not None
        strengths = {u: h.strengths(u) for u in h.troops}
        veterancies = {u: h.veterancies(u) for u in h.troops}
        for u, vals in (troop_strengths or {}).items():
            strengths[u] = [min(s, vals[i]) if i < len(vals) else s for i, s in enumerate(strengths.get(u, []))]
        scale = (1.0 + sum(add for _label, add in conditions)) * max(0.0, min(1.0, raiders_left)) * sk.strength
        if "mast" in h.works:
            scale *= MAST_RAID_MULT
        if "archer_tower" in h.works:
            scale *= ARCHER_TOWER_RAID_MULT
        if "ballista_bastion" in h.works:
            scale *= BALLISTA_BASTION_RAID_MULT
        if h.tower_level > 0:
            scale *= TOWER_LEVEL_RAID_MULT[min(len(TOWER_LEVEL_RAID_MULT) - 1, max(0, int(h.tower_level)))]
        if self.holdings.has_great("beacon"):
            scale *= 1.0 - BEACON_DEFENSE
        if self.siege_yard_near(site_id):
            scale *= SIEGE_RAID_MULT
        return raid_battle(
            site_id, tier=st.tier, troops=dict(h.troops), strengths=strengths, heroes=sk.explorer_handles,
            hero_strengths=explorer_strengths, band_label=band.label, species=band.species,
            seed=_crc(f"raid|{self._seed}|{site_id}|{sk.serial}"),
            raider_scale=scale,
            veterancies=veterancies, specialization=h.specialization, relief=list(sk.relief),
            grand_siege=bool(sk.grand_siege),
            tower_level=int(h.tower_level), fort_works=tuple(h.works),
        )

    def begin_command(self, site_id: str, battle: Any) -> bool:
        """The player commits to `battle`. From here the raid is decided on the War Table and nowhere else."""
        if not self.can_command(site_id):
            return False
        sk = self.states[site_id].skirmish
        assert sk is not None
        sk.battle, sk.live_active = battle, True
        return True

    def refuge_names(self, site_id: str) -> list[str]:
        """The player's other forts with barracks room, for a retreat."""
        return [OUTPOST_SITE_BY_ID[sid].name for sid, _n in self.holdings.refuges(site_id, self._fort_tiers())]

    def _fort_tiers(self) -> dict[str, int]:
        """Tier of every chartered fort that is not itself under attack."""
        return {sid: self.states[sid].tier for sid in self.holdings.forts if self.states[sid].skirmish is None}

    def settle_command(self, site_id: str, guilds: Any | None = None) -> RaidReport | None:
        """Apply a commanded raid or Grand Siege. The AI first finishes the battle if it was cut short."""
        from core.war_table import GARRISON, WarTableAI

        st = self.states.get(site_id)
        if st is None or st.skirmish is None or st.skirmish.battle is None:
            return None
        sk, b, site = st.skirmish, st.skirmish.battle, OUTPOST_SITE_BY_ID[site_id]
        was_grand_siege = bool(sk.grand_siege)
        if not b.finished:
            WarTableAI.play_out(b)
        won = b.winner == GARRISON
        notes: list[str] = []
        h = self.holdings.get(site_id)
        finals = b.fielded_troops()
        will_breach = (
            not won and not b.retreated and h is not None
            and st.stage in FRIENDLY_OUTPOST_STAGES and st.tier >= 4 and not st.breached
        )
        if h is not None and won:
            fled = sum(u.source == "troop" and u.routed and u.strength > 0 for u in b.units)
            if fled:
                notes.append(f"{fled} regiment{'s' if fled != 1 else ''} that fled came back.")
            notes += self.holdings.apply_battle(site_id, site.name, finals, str(sk.serial), award_veterancy=True)
            if was_grand_siege:
                self.grand_sieges_won += 1
                self.grand_siege_cooldown_h = GRAND_SIEGE_COOLDOWN_HOURS
                notes.append("Grand Siege broken! Marshal's Commission earned (charter cap raised & Far Shore unlocked).")
                self._remember(f"the Raider Coalition's Grand Siege was shattered at {site.name}")
        elif will_breach and h is not None:
            notes += self.holdings.apply_battle(site_id, site.name, finals, str(sk.serial), award_veterancy=False)
            looted = int(round(h.treasury * 0.25))
            h.treasury = max(0, h.treasury - looted)
            if looted > 0:
                notes.append(f"Raiders looted {looted}c from the outer ward.")
            notes.append(f"Outer walls breached: {site.name} fell back to Tier {max(3, st.tier - 1)}, but your charter holds! Repair it before the next raid.")
            h.note(f"Outer walls breached ({looted}c looted).")
        elif h is not None:
            saved = 0
            if b.retreated:
                reserves = {u: h.strengths(u)[len(finals.get(u, ())):] for u in h.troops}
                survivors = {u: sorted((s for s in finals.get(u, []) + reserves[u] if s > 0), reverse=True) for u in h.troops}
                for sid, n in self.holdings.evacuate(site_id, survivors, self._fort_tiers()).items():
                    saved += n
                    notes.append(f"{n} regiment{'s' if n != 1 else ''} fell back to {OUTPOST_SITE_BY_ID[sid].name}.")
            if h.total_troops:
                notes.append(f"{h.total_troops} regiment{'s' if h.total_troops != 1 else ''} lost with the fort.")
            notes.append(f"The charter is void and the treasury ({h.treasury}c) is gone.")
            if saved:
                self._remember(f"the garrison of {site.name} fell back in good order")
        res = self.resolve_live_skirmish(
            site_id, explorers_won=won, player_helped=True, guilds=guilds,
            allow_breach=not b.retreated, breach_from_war_table=will_breach,
        )
        assert res is not None
        return RaidReport(won, b.retreated, res[0], res[1], tuple(notes), grand_siege_won=(won and was_grand_siege))

    # --- Offensive Campaigns, Relief Columns, Specializations & Maritime Shipping ----------------------------
    def can_assault(self, origin_site_id: str, target_site_id: str) -> tuple[bool, str]:
        """Whether a chartered T5 Citadel can launch an offensive War Table siege on an adjacent hostile fort."""
        ost = self.states.get(origin_site_id)
        tst = self.states.get(target_site_id)
        h = self.holdings.get(origin_site_id)
        if ost is None or tst is None or h is None:
            return False, "You must hold a charter for the launching Citadel."
        if ost.stage not in FRIENDLY_OUTPOST_STAGES or ost.tier < 5:
            return False, "Offensive campaigns require a Tier 5 Regional Citadel."
        if ost.skirmish is not None:
            return False, "Cannot launch an assault while this Citadel is under attack."
        if h.total_troops <= 0:
            return False, "Hire at least one regiment before marching out."
        if target_site_id not in OUTPOST_ADJACENCY.get(origin_site_id, ()):
            return False, "Target stronghold must be adjacent along the road network."
        if tst.stage not in HOSTILE_OUTPOST_STAGES:
            return False, "Target crossroads is already in friendly hands."
        if tst.skirmish is not None:
            return False, "A skirmish is already underway at that stronghold."
        return True, ""

    def assault_targets(self, origin_site_id: str) -> list[str]:
        """Adjacent hostile site IDs eligible for a War Table siege from `origin_site_id`."""
        return [adj for adj in OUTPOST_ADJACENCY.get(origin_site_id, ()) if self.can_assault(origin_site_id, adj)[0]]

    def build_assault_battle(self, origin_site_id: str, target_site_id: str) -> Any | None:
        """Build an offensive War Table battle from `origin_site_id` against `target_site_id`."""
        from core.war_table import assault_battle

        ok, _why = self.can_assault(origin_site_id, target_site_id)
        if not ok:
            return None
        tst = self.states[target_site_id]
        h = self.holdings.forts[origin_site_id]
        origin_site = OUTPOST_SITE_BY_ID[origin_site_id]
        target_site = OUTPOST_SITE_BY_ID[target_site_id]
        squad = self._pick_skirmish_squad(origin_site, frozenset())
        heroes = squad[:2 if h.count("captain") > 0 else 1]
        guest = self.crown.feast_guest(self, heroes)
        if guest:
            heroes += (guest,)
        # Hostile mirror: unsabotaged Raider Gauntlet reinforces defenders (+15%); biome projection shapes roster.
        scale = 1.15 if self.hostile_corridor_neighbors(target_site_id) else 1.0
        if tst.raider_has("ditch"):
            scale *= DITCH_ASSAULT_MULT
        proj = self.hostile_bastion_projection(target_site_id)
        extra_species: tuple[str, ...] = ()
        if proj == "hex":
            extra_species = ("cultist", "ghost")
        elif proj == "war_forge":
            extra_species = ("ogre", "keep_sapper")
        seed = _crc(f"assault|{self._seed}|{origin_site_id}|{target_site_id}|{tst.occupation_serial}|{tst.siege_serial}")
        return assault_battle(
            origin_site_id, target_site_id, target_tier=tst.tier, troops=dict(h.troops),
            strengths={u: h.strengths(u) for u in h.troops}, heroes=heroes, seed=seed,
            veterancies={u: h.veterancies(u) for u in h.troops}, specialization=h.specialization,
            sabotaged=tst.sabotaged, raider_scale=scale, extra_species=extra_species,
        )

    def settle_assault(self, origin_site_id: str, target_site_id: str, battle: Any,
                       guilds: Any | None = None) -> RaidReport | None:
        """Apply the outcome of an offensive War Table assault. Origin fort is never lost on defeat;
        only the expeditionary column takes casualties. Victory razes the target stronghold."""
        from core.war_table import GARRISON, WarTableAI

        ost = self.states.get(origin_site_id)
        tst = self.states.get(target_site_id)
        h = self.holdings.get(origin_site_id)
        if ost is None or tst is None or h is None or battle is None:
            return None
        origin_site = OUTPOST_SITE_BY_ID[origin_site_id]
        target_site = OUTPOST_SITE_BY_ID[target_site_id]
        if not battle.finished:
            WarTableAI.play_out(battle)
        won = battle.winner == GARRISON
        finals = battle.fielded_troops()
        tst.siege_serial += 1
        was_dread = self.dread_hegemony_active()
        notes = self.holdings.apply_battle(
            origin_site_id, origin_site.name, finals, f"assault|{target_site_id}|{tst.siege_serial}",
            award_veterancy=won,
        )
        razed_tier = 0
        if won:
            razed_tier = max(1, int(tst.tier))
            tst.razed_from_tier = razed_tier
            tst.stage = "bivouac"
            tst.tier = 1
            tst.build_hours = 0.0
            tst.control = 22.0
            tst.raid_pressure = 8.0
            tst.sacked_hours_left = 0.0
            tst.sabotaged = False
            tst.garrison_cleared = True
            tst.occupation_serial += 1
            tst.flips += 1
            tst.held_hours = 0.0
            tst.player_contrib += PLAYER_CONTRIB_RECLAIM
            tst.sync_prosperity()
            line = (
                f"Campaign victory! Your garrison from {origin_site.name} stormed {target_site.name} "
                f"and razed its Tier {razed_tier} stronghold!"
            )
            notes.insert(0, f"{target_site.name} (T{razed_tier}) was razed and reclaimed for the Explorers!")
            h.note(f"Stormed and razed {target_site.name} (T{razed_tier}).")
            self._remember(f"an expedition from {origin_site.name} stormed and razed {target_site.name}")
            return RaidReport(True, False, line, 2, tuple(notes), razed_tier=razed_tier, dread_hegemony=was_dread)
        line = f"Your assault from {origin_site.name} on {target_site.name} was repulsed; the column fell back."
        h.note(f"Assault on {target_site.name} repulsed.")
        return RaidReport(False, bool(battle.retreated), line, 1, tuple(notes))

    def can_send_relief(self, origin_site_id: str, target_site_id: str) -> tuple[bool, str]:
        """Whether a chartered T5 fort can march a relief column to an adjacent raided friendly fort."""
        ost = self.states.get(origin_site_id)
        tst = self.states.get(target_site_id)
        h = self.holdings.get(origin_site_id)
        if ost is None or tst is None or h is None:
            return False, "Origin must be a chartered fort."
        if ost.stage not in FRIENDLY_OUTPOST_STAGES or ost.tier < 5:
            return False, "Relief columns march from Tier 5 Citadels."
        if ost.skirmish is not None:
            return False, "Cannot send relief while this fort is under attack."
        if h.total_troops < 2:
            return False, "Keep at least 2 regiments before dispatching relief."
        if target_site_id not in OUTPOST_ADJACENCY.get(origin_site_id, ()):
            return False, "Target fort must be adjacent."
        if tst.skirmish is None or tst.skirmish.kind != "raid_assault":
            return False, "Target fort is not under raider assault."
        if tst.skirmish.battle is not None:
            return False, "Battle is already joined at the target fort."
        if tst.skirmish.relief:
            return False, "A relief column is already on the way there."
        return True, ""

    def relief_targets(self, origin_site_id: str) -> list[str]:
        return [adj for adj in OUTPOST_ADJACENCY.get(origin_site_id, ()) if self.can_send_relief(origin_site_id, adj)[0]]

    def send_relief(self, origin_site_id: str, target_site_id: str, max_regiments: int = 2) -> tuple[bool, str]:
        """Dispatch up to `max_regiments` strongest regiments to reinforce an adjacent raided fort."""
        from core.fort_garrison import LIVE_PRIORITY

        ok, why = self.can_send_relief(origin_site_id, target_site_id)
        if not ok:
            return False, why
        h = self.holdings.forts[origin_site_id]
        sk = self.states[target_site_id].skirmish
        assert sk is not None
        sent: list[tuple[str, int, int]] = []
        for u in LIVE_PRIORITY:
            if len(sent) >= max_regiments:
                break
            if h.count(u) > 0:
                s = h.strengths(u)[0]
                w = h.veterancies(u)[0]
                sent.append((u, s, w))
        if not sent:
            return False, "No regiments available."
        sk.relief = sent
        origin_name = OUTPOST_SITE_BY_ID[origin_site_id].name
        target_name = OUTPOST_SITE_BY_ID[target_site_id].name
        h.note(f"Dispatched {len(sent)} relief regiment{'s' if len(sent) != 1 else ''} to {target_name}.")
        self._remember(f"a relief column from {origin_name} marched to reinforce {target_name}")
        return True, f"Dispatched {len(sent)} relief regiment{'s' if len(sent) != 1 else ''} to {target_name}!"

    def dedicate_citadel(self, site_id: str, spec_id: str) -> tuple[bool, str]:
        """Dedicate a chartered T5 Citadel to a specialization wing."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None:
            return False, "Unknown frontier post."
        if st.stage not in FRIENDLY_OUTPOST_STAGES or st.skirmish is not None:
            return False, "The Citadel must be peaceful and in friendly hands."
        return self.holdings.set_specialization(site_id, spec_id, st.tier, site.name)

    def upgrade_tower(self, site_id: str, level: int) -> tuple[bool, str]:
        """Upgrade a chartered fort's defensive towers (paid from the fort treasury)."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None:
            return False, "Unknown frontier post."
        if st.stage not in FRIENDLY_OUTPOST_STAGES or st.skirmish is not None:
            return False, "The fort must be peaceful and in friendly hands."
        return self.holdings.upgrade_tower(site_id, level, st.tier, site.name)

    def _apply_skirmish_result(
        self,
        site: OutpostSiteSpec,
        st: OutpostState,
        sk: ActiveSkirmish,
        *,
        explorers_won: bool,
        player_helped: bool = False,
        guilds: Any | None = None,
        allow_breach: bool = True,
        breach_from_war_table: bool = False,
    ) -> tuple[str, int]:
        who = ", ".join(sk.explorer_handles[:2])
        if player_helped:
            who = f"you and {who}" if who else "you"

        if sk.by_sea:
            self.host.tide.move((war_tide.RAID_HELD if explorers_won else war_tide.RAID_LOST) * (2.0 if sk.grand_siege else 1.0))
        if explorers_won:
            self.host.beaten += sk.by_sea
            was_hostile = st.stage in HOSTILE_OUTPOST_STAGES
            prev_tier = st.tier
            prev_title = outpost_tier_title(st.stage, prev_tier, site.primary_biome)
            st.control = min(100.0, max(14.0, st.control + 32.0))
            st.raid_pressure = 8.0
            st.garrison_cleared = True
            st.sacked_hours_left = 0.0
            st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
            st.breached = False
            # Credit participating explorers' guilds locally
            for h in sk.explorer_handles:
                gid = (
                    guilds.guild_of(h).guild_id
                    if (guilds is not None and hasattr(guilds, "guild_of"))
                    else GUILD_SPECS[_crc("guild:" + h) % len(GUILD_SPECS)].guild_id
                )
                st.guild_contrib[gid] = st.guild_contrib.get(gid, 0.0) + 18.0
            if was_hostile:
                # Burn down the monster stronghold and restart Explorer progression at Tier 1 Bivouac!
                st.flips += 1
                st.razed_from_tier = prev_tier
                st.tier = 1
                st.build_hours = 0.0
                st.held_hours = 0.0
                st.sabotaged = False
                st.stage = "bivouac"
                st.sponsor_guild = ""
                st.sync_prosperity()
                if prev_tier >= 2:
                    line = (
                        f"In a fierce skirmish, {who} put the Tier {prev_tier} {prev_title} at {site.name} "
                        f"to the torch and pitched a fresh Explorer bivouac!"
                    )
                    self._remember(f"{who} burned down the Tier {prev_tier} {prev_title} at {site.name}")
                else:
                    line = f"In a fierce skirmish, {who} drove the raiders from {site.name} and reclaimed the crossroads!"
                    self._remember(f"{who} fought off the raiders and retook {site.name}")
                return line, 2
            st.sync_prosperity()
            self.crown.note_defence(sk.explorer_handles)
            gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "the frontier scouts"
            line = f"Defenders ({who}) repelled a raider assault at {site.name}, keeping {gname}'s {prev_title} standing!"
            self._remember(f"{who} held {site.name} against a raider attack")
            return line, 1

        # Raiders won the skirmish!
        was_friendly = st.stage in FRIENDLY_OUTPOST_STAGES
        prev_tier = st.tier
        prev_title = outpost_tier_title(st.stage, prev_tier, site.primary_biome)

        # Two-stage fall for chartered T4-T5 forts: first lost raid breaches & downgrades instead of sacking.
        if (
            was_friendly
            and allow_breach
            and self.holdings.is_chartered(site.site_id)
            and prev_tier >= 4
            and not st.breached
        ):
            st.breached = True
            st.tier = max(3, prev_tier - 1)
            st.build_hours = TIER_BUILD_HOURS[st.tier - 1]
            st.stage = "waystation" if st.tier < 4 else "thriving_post"
            st.control = max(15.0, min(40.0, st.control - 28.0))
            st.raid_pressure = 12.0
            st.garrison_cleared = True
            st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
            st.sync_prosperity()
            if not breach_from_war_table:
                self.holdings.apply_breach_losses(site.site_id, site.name, f"{sk.serial}")
            line = (
                f"Raiders breached the outer walls of {site.name}! The Tier {prev_tier} {prev_title} fell back "
                f"to Tier {st.tier}, but the inner keep held — repair it before the next raid!"
            )
            self.holdings.events.append({
                "kind": "raid",
                "site_id": site.site_id,
                "text": f"{site.name}'s walls were breached (now Tier {st.tier})! Bolster or let workers repair it before the next raid.",
            })
            self._remember(f"raiders breached the outer walls of {site.name}, forcing the garrison into the inner keep")
            return line, 2

        st.control = max(-100.0, min(-24.0, st.control - 32.0))
        st.raid_pressure = 12.0
        st.occupation_serial += 1
        st.garrison_cleared = False
        st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
        st.breached = False
        if was_friendly:
            prev_days = int(max(0.0, st.held_hours) // 24.0)
            st.flips += 1
            st.razed_from_tier = prev_tier
            st.tier = 1
            st.build_hours = 0.0
            st.held_hours = 0.0
            st.sabotaged = False
            if st.stage in ESTABLISHED_OUTPOST_STAGES or prev_tier >= 2:
                gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "the frontier wardens"
                st.stage = "sacked"
                st.sacked_hours_left = SACKED_DURATION_HOURS
                st.sync_prosperity()
                gband = pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed, tier=1)
                tenure_prefix = f"After {prev_days} days under {gname}, r" if prev_days >= 2 else "R"
                line = (
                    f"{tenure_prefix}aiders ({gband.label}) broke through {who} at {site.name}, "
                    f"burning {gname}'s Tier {prev_tier} {prev_title} to the ground!"
                )
                self._remember(f"{gband.label} burned down the Tier {prev_tier} {prev_title} at {site.name}")
                return line, 2
            st.stage = "raider_camp"
            st.sponsor_guild = ""
            st.sacked_hours_left = 0.0
            st.sync_prosperity()
            gband = pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed, tier=1)
            line = f"Raiders ({gband.label}) routed {who} at {site.name} and erected spiked barricades across the road!"
            self._remember(f"{gband.label} drove {who} out of {site.name}")
            return line, 2

        st.sync_prosperity()
        line = f"Raiders at {site.name} beat back an explorer push led by {who}."
        self._remember(f"raiders at {site.name} turned back {who}'s assault")
        return line, 1

    def note_player_reclaimed(self, site_id: str) -> str | None:
        """Reclaim a non-skirmish overrun or sacked outpost immediately when the player clears its garrison.

        Burns down any Monster Tier 1-5 structures (`razed_from_tier = prev_tier`) and resets to Explorer Tier 1.
        """
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None or st.stage not in HOSTILE_OUTPOST_STAGES:
            return None
        was_sacked = st.stage == "sacked"
        prev_tier = st.tier
        prev_title = outpost_tier_title(st.stage, prev_tier, site.primary_biome)
        gband = pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed, tier=prev_tier)
        st.skirmish = None
        st.garrison_cleared = True
        st.stage = "bivouac"
        st.control = 14.0
        st.raid_pressure = 8.0
        st.sacked_hours_left = 0.0
        st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
        st.skirmish_cooldown_h = max(st.skirmish_cooldown_h, 12.0)
        st.flips += 1
        st.razed_from_tier = prev_tier
        st.tier = 1
        st.build_hours = 0.0
        st.held_hours = 0.0
        st.sabotaged = False
        st.player_contrib = max(st.player_contrib, PLAYER_CONTRIB_RECLAIM)
        if not was_sacked:
            st.sponsor_guild = ""
        st.sync_prosperity()
        if not was_sacked and prev_tier >= 2:
            line = (
                f"You razed the Tier {prev_tier} {prev_title} ({gband.label}) at {site.name}, "
                f"clearing the ashes for a fresh Explorer bivouac!"
            )
            self._remember(f"someone burned down the Tier {prev_tier} {prev_title} at {site.name}")
        else:
            verb = f"drove {gband.label} out of the smoldering ruins at" if was_sacked else f"cleared {gband.label} from the camp at"
            line = f"You {verb} {site.name}, allowing surveyors to pitch a new frontier bivouac."
            self._remember(f"someone drove {gband.label} out of {site.name} and raised a fresh bivouac")
        return line

    def can_sabotage(self, site_id: str) -> bool:
        """True when a hostile Tier 3-5 Monster stronghold can be sabotaged to weaken its garrison & aura."""
        st = self.states.get(site_id)
        return (
            st is not None
            and st.skirmish is None
            and st.stage == "raider_camp"
            and st.tier >= 3
            and not st.sabotaged
        )

    def sabotage_outpost(self, site_id: str) -> tuple[bool, str, str | None]:
        """Sabotage a Monster T3-T5 Beast Pen / Shaman Altar, stripping its skirmish aura and slowing construction."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None:
            return False, "Unknown frontier post.", None
        if not self.can_sabotage(site_id):
            return False, f"Nothing left to sabotage at {site.name}.", None
        st.sabotaged = True
        st.build_hours = max(TIER_BUILD_HOURS[st.tier - 1], st.build_hours - 36.0)
        st.control = min(0.0, st.control + 12.0)
        st.sync_prosperity()
        target_name = "Shaman Altar" if st.tier >= 4 else "Beast Pen"
        title = outpost_tier_title(st.stage, st.tier, site.primary_biome)
        c_line = f"You sabotaged the {target_name} at {site.name}'s Tier {st.tier} {title}, weakening its garrison!"
        lost = st.raiders.wreck() if st.raiders is not None else ""
        if lost:
            c_line += f" The {RAIDER_BY_ID[lost].name} they were building burned with it."
        self._remember(f"someone sabotaged the {target_name} inside {site.name}")
        return True, f"Sabotaged the {target_name} at {site.name} — enemy garrison aura disrupted!", c_line

    # --- Raider works: scouting and wrecking (`core/fort_works.py`) ------------------------------------------
    def siege_yard_near(self, site_id: str) -> bool:
        """True when a neighbouring stronghold's Siege Yard feeds raids on `site_id`."""
        return any(self.states[adj].raider_has("siege_yard") for adj in OUTPOST_ADJACENCY.get(site_id, ()))

    def scout(self, site_id: str) -> str:
        """The player looks over a raider stronghold. Returns the report ("" when there is nothing to report)."""
        rw = self.states[site_id].raiders
        if rw is None:
            return ""
        rw.scouted_h = SCOUT_HOURS
        return self.raider_report(site_id)

    def raider_report(self, site_id: str) -> str:
        """What scouts know about a stronghold's buildings ("" without a fresh report)."""
        rw = self.states[site_id].raiders
        if rw is None or rw.scouted_h <= 0.0:
            return ""
        parts = []
        if rw.built:
            parts.append("Built: " + ", ".join(RAIDER_BY_ID[w].name for w in rw.built) + ".")
        if rw.project:
            spec = RAIDER_BY_ID[rw.project]
            parts.append(f"Building: {spec.name} ({int(rw.progress * 100)}%). When it is done, {spec.threat}.")
        return " ".join(parts)

    def can_wreck(self, site_id: str) -> bool:
        """True when a raider building site here can be wrecked."""
        st = self.states.get(site_id)
        return st is not None and st.skirmish is None and st.raiders is not None and bool(st.raiders.project)

    def wreck_works(self, site_id: str) -> tuple[bool, str]:
        """The player pulls a raider building site apart. Returns `(ok, chronicle line or refusal)`."""
        if not self.can_wreck(site_id):
            return False, "There is no building site to wreck here."
        site, rw = OUTPOST_SITE_BY_ID[site_id], self.states[site_id].raiders
        name = RAIDER_BY_ID[rw.wreck()].name
        self._remember(f"someone wrecked the raiders' half-built {name} at {site.name}")
        return True, f"You wrecked the {name} the raiders were building at {site.name}."

    def _step_raider_works(self, site: OutpostSiteSpec, st: OutpostState, rate: float) -> list[tuple[str, str, int]]:
        """One hour of raider building. Works the player's forts can see are reported."""
        if st.raider_works is None or st.raider_works.serial != st.occupation_serial:
            st.raider_works = RaiderWorks(st.occupation_serial)
        rw = st.raider_works
        before = rw.project
        done = rw.step(st.tier, rate, f"{self._seed}|{site.site_id}")
        for adj in OUTPOST_ADJACENCY.get(site.site_id, ()):
            h = self.holdings.get(adj)
            if h is not None and (
                "mast" in h.works
                or "archer_tower" in h.works
                or "ballista_bastion" in h.works
                or h.tower_level >= 2
                or h.count("outrider") > 0
            ):
                rw.scouted_h = max(rw.scouted_h, 24.0)
                if rw.project and rw.project != before:
                    spec = RAIDER_BY_ID[rw.project]
                    self.holdings.report("scout", site.site_id, (
                        f"Scouts from {OUTPOST_SITE_BY_ID[adj].name}: raiders at {site.name} are building "
                        f"{spec.name}. When it is done, {spec.threat}."))
                break
        if not done:
            return []
        self._remember(f"the raiders at {site.name} have finished their {RAIDER_BY_ID[done].name}")
        return [(site.primary_biome, f"Raiders at {site.name} finished building {RAIDER_BY_ID[done].name}.", 1)]

    @property
    def hour_fraction(self) -> float:
        """How far the running in-game hour is, so wagons roll smoothly between the hourly steps."""
        return max(0.0, min(1.0, self._hour_accum))

    # --- Works and supply lines of the player's forts --------------------------------------------------------
    def queue_work(self, site_id: str, work_id: str) -> tuple[bool, str]:
        st = self.states.get(site_id)
        if st is None or st.stage not in FRIENDLY_OUTPOST_STAGES:
            return False, "This fort is not in friendly hands."
        return self.holdings.queue_work(site_id, work_id, st.tier, rich=rich_good(OUTPOST_SITE_BY_ID[site_id].primary_biome))

    def rich_good_at(self, site_id: str) -> str:
        return rich_good(OUTPOST_SITE_BY_ID[site_id].primary_biome)

    def line_options(self, site_id: str) -> list[str]:
        """Where `site_id` can send wagons: nowhere, the market, the castle, or the player's other forts on the same shore."""
        return [""] + [d for d in (MARKET_ID, CASTLE_ID, *self.holdings.forts) if can_link(site_id, d)]

    def cycle_line(self, site_id: str) -> tuple[bool, str]:
        h = self.holdings.get(site_id)
        if h is None:
            return False, "You hold no charter here."
        opts = self.line_options(site_id)
        h.line = opts[(opts.index(h.line) + 1) % len(opts)] if h.line in opts else ""
        if not h.line:
            return True, "Supply line closed." if len(opts) > 1 else "Charter another fort on this shore first."
        return True, f"Goods not used on works now go to {stop_name(h.line)}, {WAGON_LOAD} to a wagon."

    def wagon_risk(self, origin: str, dest: str) -> float:
        """Chance that raiders stop a wagon between two stops."""
        ends = [sid for sid in (origin, dest) if sid in self.states]
        near = {adj for sid in ends for adj in OUTPOST_ADJACENCY.get(sid, ())}
        camps = [self.states[sid] for sid in near if self.states[sid].stage == "raider_camp"]
        base_risk = ambush_risk(
            self.frontline_effects().caravan_risk_mult,
            sum(c.tier >= 3 and not c.sabotaged for c in camps),
            sum(self.holdings.count(sid, "outrider") for sid in ends),
            kennels=KENNELS_RISK_MULT if any(c.raider_has("kennels") for c in camps) else 1.0,
            road_mult=ROAD_RISK_MULT if self.holdings.has_great("royal_road") else 1.0,
        )
        tower_mult = 1.0
        for sid in ends:
            tower_mult *= self.holdings.tower_ambush_multiplier(sid)
        return max(0.02, base_risk * max(0.50, tower_mult))

    def _load_wagon(self, site_id: str) -> None:
        """Send a full load on its way down the fort's supply line."""
        h = self.holdings.forts[site_id]
        if h.line and h.line not in self.line_options(site_id):
            h.note(f"Supply line to {stop_name(h.line)} closed.")
            h.line = ""
        if not h.line or sum(h.stores.values()) < WAGON_LOAD - 1e-6:
            return
        dest_out = self.holdings.count(h.line, "outrider")
        goods = self.holdings.take_goods(h, float(WAGON_LOAD))
        if self.wagons.dispatch(site_id, h.line, goods, risk=self.wagon_risk(site_id, h.line),
                                escort=h.count("outrider") + dest_out, seed=self._seed) is None:
            for good, amount in goods.items():   # every wagon is out already
                h.store(good, amount)

    def rescue_wagon(self, serial: int) -> str | None:
        """The player beat the raiders round a stopped wagon. Returns the Chronicle line."""
        w = self.wagons.rescue(serial)
        self.wagons_held.discard(serial)
        if w is None:
            return None
        return f"You drove off the raiders who had stopped the supply wagon from {stop_name(w.origin)}."

    def _step_wagons(self, market: Any | None) -> None:
        for what, w in self.wagons.step_hour(self._seed, self.wagons_held):
            home = self.holdings.get(w.origin)
            road = f"supply wagon from {stop_name(w.origin)} to {stop_name(w.dest)}"
            if what == "ambush":
                x, z = w.x_z
                self.holdings.report("wagon", w.origin, (
                    f"Raiders have stopped the {road}, near {nearest_landmark(x, z).name}. Drive them off within "
                    f"about {int(AMBUSH_HOURS)} hours, or its escort must fight alone. The map marks the spot."))
            elif what == "saved":
                self.holdings.report("wagon", w.origin, f"The escort beat the raiders off. The {road} rolls on.")
            elif what == "lost":
                self.holdings.report("wagon", w.origin, f"The {road} was lost to raiders with {w.cargo:g} goods.")
                if home is not None:
                    home.note("A supply wagon was lost.")
            else:
                self._unload_wagon(w, home, market)

    def _unload_wagon(self, w: SupplyWagon, home: Any | None, market: Any | None) -> None:
        if w.dest == CASTLE_ID:
            self.crown.receive(self, w.goods)
            self.crown.stock_stall(self, w.goods)
            if home is not None:
                home.note(f"{w.cargo:g} goods reached the castle.")
            return
        if w.dest == MARKET_ID:
            self.crown.stock_stall(self, w.goods)
            if home is None:
                return
            pay = 0
            for good, amount in w.goods.items():
                pay += int(round(amount * MARKET_COPPER_PER_GOOD * (market.index(good) if market is not None else 1.0)))
                if market is not None:
                    market.add_stock(good, amount)
            pay = self.holdings.pay_in(w.origin, pay)
            home.note(f"Goods sold at market for {pay}c.")
            return
        for sid in (w.dest, w.origin):   # the fort it was meant for has fallen: turn back
            if self.holdings.is_chartered(sid):
                site = OUTPOST_SITE_BY_ID[sid]
                self.holdings.forts[sid].note(f"A wagon brought {w.cargo:g} goods.")
                self.holdings.receive_goods(sid, w.goods, site.name, site.primary_biome)
                return

    def can_bolster(self, site_id: str) -> bool:
        st = self.states.get(site_id)
        return (
            st is not None
            and st.skirmish is None
            and st.stage in FRIENDLY_OUTPOST_STAGES
            and (st.tier < MAX_FORT_TIER or st.prosperity < 96.0)
        )

    def find_bolster_supply(
        self,
        site_id: str,
        inventory: Any,
    ) -> tuple[str, list[tuple[Any, int]], dict[str, int]]:
        """Inspect all bags in `inventory` and choose the raw resource (`'ore'`, `'herbs'`, or `'wood'`) to spend.

        Returns `(chosen_good, bag_slot_pairs, counts)` where `chosen_good == ""` when the player lacks `BOLSTER_QTY`
        of every eligible resource.
        """
        from core.work_orders import raw_good_of_item

        site = OUTPOST_SITE_BY_ID.get(site_id)
        bags = tuple(getattr(inventory, "bags", ()) or ())
        if not bags:
            active_bag = getattr(inventory, "active_bag", None)
            if active_bag is not None:
                bags = (active_bag,)

        matches: dict[str, list[tuple[Any, int]]] = {"ore": [], "herbs": [], "wood": []}
        counts: dict[str, int] = {"ore": 0, "herbs": 0, "wood": 0}
        for bag in bags:
            slots = getattr(bag, "slots", ()) or ()
            for idx, item in enumerate(slots):
                good = raw_good_of_item(item)
                if good in ("ore", "herbs", "wood"):
                    qty = max(0, int(getattr(item, "quantity", 0)))
                    if qty > 0:
                        matches[good].append((bag, idx))
                        counts[good] += qty

        biome = site.primary_biome if site is not None else ""
        chosen_good = ""
        if biome in ("dark_forest", "taiga", "valley", "hollow") and counts["wood"] >= BOLSTER_QTY:
            chosen_good = "wood"
        elif counts["ore"] >= BOLSTER_QTY and counts["herbs"] >= BOLSTER_QTY:
            chosen_good = "ore" if biome in ("dwarven", "badlands", "mesa") else "herbs"
        elif counts["wood"] >= BOLSTER_QTY:
            chosen_good = "wood"
        elif counts["ore"] >= BOLSTER_QTY:
            chosen_good = "ore"
        elif counts["herbs"] >= BOLSTER_QTY:
            chosen_good = "herbs"

        return chosen_good, (matches[chosen_good] if chosen_good else []), counts

    def has_bolster_supplies(self, site_id: str, inventory: Any) -> bool:
        """True when `site_id` can be bolstered and `inventory` holds at least `BOLSTER_QTY` of an eligible good."""
        if not self.can_bolster(site_id):
            return False
        chosen_good, _, _ = self.find_bolster_supply(site_id, inventory)
        return bool(chosen_good)

    def bolster_from_inventory(
        self,
        site_id: str,
        inventory: Any,
        *,
        guilds: Any | None = None,
    ) -> tuple[bool, str, str | None]:
        """Consume `BOLSTER_QTY` raw `ore`, `herbs`, or `wood` from `inventory` to fortify a friendly outpost."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None:
            return False, "Unknown frontier post.", None
        if st.skirmish is not None:
            return False, f"{site.name} is under attack — help clear the raiders first!", None
        if not self.can_bolster(site_id):
            return False, f"{site.name} is already fully fortified.", None

        chosen_good, slot_refs, counts = self.find_bolster_supply(site_id, inventory)
        if not chosen_good:
            return (
                False,
                f"Need {BOLSTER_QTY} raw ore, wild herbs, or cut timber in your pack to bolster {site.name} "
                f"(have {counts['ore']} ore, {counts['herbs']} herbs, {counts['wood']} timber).",
                None,
            )

        need = BOLSTER_QTY
        consumed = 0
        for bag, idx in reversed(slot_refs):
            slots = getattr(bag, "slots", ())
            if idx < 0 or idx >= len(slots):
                continue
            it = slots[idx]
            if it is None or need <= 0:
                continue
            avail = max(0, int(getattr(it, "quantity", 0)))
            if avail <= 0:
                continue
            take = min(need, avail)
            it.quantity -= take
            need -= take
            consumed += take
            if it.quantity <= 0:
                if hasattr(bag, "remove"):
                    bag.remove(idx)
                elif bag is getattr(inventory, "active_bag", None) and hasattr(inventory, "remove_slot"):
                    inventory.remove_slot(idx)
        if consumed < BOLSTER_QTY:
            return (
                False,
                f"Need {BOLSTER_QTY} raw ore, wild herbs, or cut timber in your pack to bolster {site.name}.",
                None,
            )

        credit_guild = "ironvein" if chosen_good == "ore" else "greenhand"
        if guilds is not None and hasattr(guilds, "active_champion_guild"):
            champ = guilds.active_champion_guild()
            if champ in GUILD_BY_ID:
                if (chosen_good == "ore" and champ in ("ironvein", "deepdelvers")) or (
                    chosen_good in ("herbs", "wood") and champ == "greenhand"
                ):
                    credit_guild = champ
        st.guild_contrib[credit_guild] = st.guild_contrib.get(credit_guild, 0.0) + 22.0
        st.player_contrib += PLAYER_CONTRIB_BOLSTER
        st.control = min(100.0, st.control + BOLSTER_PROSPERITY * 1.4)
        st.raid_pressure = max(0.0, st.raid_pressure - 14.0)
        st.build_hours += BOLSTER_BUILD_HOURS
        st.breached = False
        st.sync_prosperity()

        chronicle_line: str | None = None
        new_tier = max(st.tier, tier_for_build_hours(st.build_hours))
        # Also allow high control from active supply deliveries to lift T1->T2 (30+) and T2/T3->T4 (73+) cleanly
        if st.tier == 1 and st.control >= 30.0:
            new_tier = max(new_tier, 2)
            st.build_hours = max(st.build_hours, TIER_BUILD_HOURS[1])
        elif st.tier in (2, 3) and st.control >= 73.0:
            new_tier = max(new_tier, 4)
            st.build_hours = max(st.build_hours, TIER_BUILD_HOURS[3])
        if new_tier > st.tier:
            st.tier = min(MAX_FORT_TIER, new_tier)
            st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
            if st.tier >= 4:
                st.sponsor_guild = self._pick_sponsor_guild(site, st, incumbent=st.sponsor_guild)
                st.stage = "thriving_post"
            elif st.tier >= 2:
                st.sponsor_guild = self._pick_sponsor_guild(site, st, incumbent=st.sponsor_guild)
                st.stage = "waystation"
            gname = GUILD_BY_ID.get(st.sponsor_guild, GUILD_SPECS[0]).name
            t_title = outpost_tier_title(st.stage, st.tier, site.primary_biome)
            chronicle_line = f"With fresh supplies delivered, {gname} expanded {site.name} into a Tier {st.tier} {t_title}!"
            self._remember(f"{gname} just upgraded {site.name} into a Tier {st.tier} {t_title}")
            st.sync_prosperity()

        noun = {"ore": "raw ore", "herbs": "wild herbs", "wood": "cut timber"}[chosen_good]
        nxt_t, nxt_frac = next_tier_progress(st.tier, st.build_hours)
        if nxt_t is not None:
            nxt_lbl = next_building_label(st.stage, st.tier, site.primary_biome)
            prog_txt = f" · T{nxt_t} {nxt_lbl}: {int(round(nxt_frac * 100))}%"
        else:
            prog_txt = " · Max Tier 5 Citadel!"
        msg = f"Delivered {BOLSTER_QTY} {noun} to {site.name} (Tier {st.tier}{prog_txt})."
        return True, msg, chronicle_line

    def can_claim_rest(self, site_id: str, calendar_stamp: int) -> bool:
        st = self.states.get(site_id)
        return (
            st is not None
            and st.skirmish is None
            and st.stage == "thriving_post"
            and st.ration_claimed_day != int(calendar_stamp)
        )

    def claim_rest(self, site_id: str, calendar_stamp: int) -> tuple[bool, str]:
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None or st.stage != "thriving_post":
            return False, "Only a Thriving Frontier Post keeps a full hearth table."
        if st.skirmish is not None:
            return False, f"{site.name} is under attack — help clear the raiders first!"
        if st.ration_claimed_day == int(calendar_stamp):
            return False, f"You already rested at {site.name}'s hearth today."
        st.ration_claimed_day = int(calendar_stamp)
        gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "the frontier wardens"
        return True, f"Warmed up at {site.name}'s hearth ({gname}) — vitality and spirit restored!"

    # --- Hourly simulation -----------------------------------------------------------------------------------
    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        virtual_explorers: Any | None = None,
        guilds: Any | None = None,
        ecology: Any | None = None,
        living_dungeons: Any | None = None,
        weather_fronts: Any | None = None,
        calendar: Any | None = None,
        blood_moon_active: bool = False,
        busy_handles: Collection[str] = (),
        market: Any | None = None,
    ) -> list[tuple[str, str, int]]:
        """Advance frontier outposts in whole in-game hours. Returns `[(origin_biome, line, importance), ...]`."""
        if dt_game_hours <= 0.0:
            return []
        self._hour_accum += float(dt_game_hours)
        steps = min(MAX_STEPS_PER_TICK, int(self._hour_accum))
        if steps <= 0:
            return []
        self._hour_accum = 0.0 if steps >= MAX_STEPS_PER_TICK else self._hour_accum - steps

        hour_end = getattr(calendar, "hour", None)
        busy = frozenset(busy_handles)
        events: list[tuple[str, str, int]] = []
        for step_i in range(steps):
            hr = None if hour_end is None else (float(hour_end) - (steps - 1 - step_i)) % 24.0
            events.extend(
                self._step_one_hour(
                    hour_of_day=hr,
                    virtual_explorers=virtual_explorers,
                    guilds=guilds,
                    ecology=ecology,
                    living_dungeons=living_dungeons,
                    weather_fronts=weather_fronts,
                    blood_moon_active=blood_moon_active,
                    busy_handles=busy,
                    market=market,
                )
            )
        return events

    def _step_one_hour(
        self,
        *,
        hour_of_day: float | None,
        virtual_explorers: Any | None,
        guilds: Any | None,
        ecology: Any | None,
        living_dungeons: Any | None,
        weather_fronts: Any | None,
        blood_moon_active: bool,
        busy_handles: frozenset[str],
        market: Any | None = None,
    ) -> list[tuple[str, str, int]]:
        out: list[tuple[str, str, int]] = []
        self.grand_siege_cooldown_h = max(0.0, self.grand_siege_cooldown_h - 1.0)

        # Apply hourly dungeon infestation nudges from Delver's Staging Keeps (-), Raider Gauntlets (+),
        # Hex/Spore Bastions (+), and Dread Hegemony (+).
        if living_dungeons is not None and hasattr(living_dungeons, "states"):
            inf_deltas = self.dungeon_infestation_deltas()
            if inf_deltas:
                from core.living_dungeons import DUNGEON_SPECS
                for dspec in DUNGEON_SPECS:
                    dst = living_dungeons.states.get(dspec.dungeon_id)
                    if dst is not None and dspec.adjacent_biome in inf_deltas:
                        dst.infestation = max(0.55, min(1.50, float(dst.infestation) + inf_deltas[dspec.adjacent_biome]))

        # Aggregate active virtual explorer effort by biome & guild in one O(N) pass
        biome_effort: dict[str, float] = {}
        biome_guild_effort: dict[str, dict[str, float]] = {}
        exs = getattr(virtual_explorers, "explorers", None) or ()
        total_exs = max(1, len(exs))
        for ex in exs:
            if float(getattr(ex, "away_hours", 0.0)) > 0.0 or getattr(ex, "activity", "idle") == "idle":
                continue
            b = str(getattr(ex, "current_biome", ""))
            if not b:
                continue
            rf = rhythm_factor(hour_of_day, getattr(ex, "phase_slot", 0)) if hour_of_day is not None else 1.0
            eff = float(getattr(ex, "skill", 1.0)) * rf
            biome_effort[b] = biome_effort.get(b, 0.0) + eff
            gid = (
                guilds.guild_of(ex.handle).guild_id
                if (guilds is not None and hasattr(guilds, "guild_of"))
                else GUILD_SPECS[_crc("guild:" + ex.handle) % len(GUILD_SPECS)].guild_id
            )
            gmap = biome_guild_effort.setdefault(b, {})
            gmap[gid] = gmap.get(gid, 0.0) + eff

        raider_ab = (
            float(ecology.abundance("monster", "raiders"))
            if (ecology is not None and hasattr(ecology, "abundance"))
            else 1.0
        )
        active_storm_biomes: set[str] = weather_fronts.harsh_biomes() if weather_fronts is not None else set()

        champ_guild = (
            guilds.active_champion_guild()
            if (guilds is not None and hasattr(guilds, "active_champion_guild"))
            else ""
        )
        is_night = hour_of_day is not None and (hour_of_day >= 19.0 or hour_of_day < 5.5)
        friendly_count = sum(1 for s in OUTPOST_SITES if self.states[s.site_id].stage in FRIENDLY_OUTPOST_STAGES)
        # Overextension rubber-banding: holding >=4 posts stretches garrisons; <=2 rallies counter-pushes!
        balance_nudge = (3 - friendly_count) * 0.55
        fx_tier = self.frontline_effects().tier if self.holdings.forts else "stalemate"

        site_push: dict[str, float] = {}
        site_infest: dict[str, float] = {}
        site_storm: dict[str, bool] = {}

        # Precompute cross-fort road pressure from Tier 4-5 citadels & bastions onto adjacent crossroads
        neighbor_pressure: dict[str, float] = {s.site_id: 0.0 for s in OUTPOST_SITES}
        war_forge_drag: dict[str, float] = {s.site_id: 0.0 for s in OUTPOST_SITES}
        plunder_toll_drag: dict[str, float] = {s.site_id: 1.0 for s in OUTPOST_SITES}
        for site in OUTPOST_SITES:
            ost = self.states[site.site_id]
            if ost.skirmish is not None or ost.tier < 4:
                continue
            if ost.stage in FRIENDLY_OUTPOST_STAGES:
                push_val = 0.26 if ost.tier >= 5 else 0.12
            elif ost.stage == "raider_camp" and not ost.sabotaged:
                push_val = -0.26 if ost.tier >= 5 else -0.12
            else:
                push_val = 0.0
            proj = self.hostile_bastion_projection(site.site_id)
            for adj_id in OUTPOST_ADJACENCY.get(site.site_id, ()):
                if push_val != 0.0 and adj_id in neighbor_pressure:
                    neighbor_pressure[adj_id] += push_val
                if proj == "war_forge" and adj_id in war_forge_drag:
                    war_forge_drag[adj_id] += 1.2
                elif proj == "plunder" and adj_id in plunder_toll_drag:
                    plunder_toll_drag[adj_id] *= 0.88
        beacon = self.holdings.has_great("beacon")
        for site in OUTPOST_SITES:
            ost = self.states[site.site_id]
            if beacon and ost.stage in FRIENDLY_OUTPOST_STAGES:
                neighbor_pressure[site.site_id] += BEACON_PUSH
            if ost.raider_has("drums"):
                for adj_id in OUTPOST_ADJACENCY.get(site.site_id, ()):
                    if self.states[adj_id].stage in FRIENDLY_OUTPOST_STAGES:
                        neighbor_pressure[adj_id] += DRUMS_PUSH

        for site in OUTPOST_SITES:
            st = self.states[site.site_id]
            st.stage_cooldown_h = max(0.0, st.stage_cooldown_h - 1.0)
            st.skirmish_cooldown_h = max(0.0, st.skirmish_cooldown_h - 1.0)
            st.held_hours += 1.0

            for gid in list(st.guild_contrib.keys()):
                st.guild_contrib[gid] *= 0.985
                if st.guild_contrib[gid] < 0.05:
                    del st.guild_contrib[gid]
            st.player_contrib = st.player_contrib * 0.985 if st.player_contrib >= 0.05 else 0.0

            # Chartered fort: tolls into the treasury, weekly wages out, corridor relief, sappers raid once a day.
            if self.holdings.is_chartered(site.site_id) and st.stage in FRIENDLY_OUTPOST_STAGES:
                c_nbrs = self.corridor_neighbors(site.site_id)
                c_bonus = min(CORRIDOR_TOLL_CAP, CORRIDOR_TOLL_STEP * len(c_nbrs))
                self.holdings.tick_hour(
                    site.site_id, tier=st.tier, prosperity=st.prosperity, frontline_tier=fx_tier, site_name=site.name,
                    under_attack=st.skirmish is not None, corridor_bonus=c_bonus,
                    relay_bonus=self.has_relay_coverage(site.site_id),
                    apothecary_aura=self.has_apothecary_aura(site.site_id),
                    toll_mult=plunder_toll_drag.get(site.site_id, 1.0), sister_site_ids=tuple(c_nbrs),
                )
                st.raid_pressure = max(0.0, st.raid_pressure - self.holdings.raid_relief(site.site_id))
                if war_forge_drag.get(site.site_id, 0.0) > 0.0:
                    st.raid_pressure = min(100.0, st.raid_pressure + war_forge_drag[site.site_id])
                n_sap = self.holdings.take_sapper_turn(site.site_id)
                if n_sap:
                    sap_line = self._sapper_raid(site, n_sap)
                    if sap_line:
                        out.append((site.primary_biome, sap_line, 1))

            local_eff = 0.0
            for lb in site.linked_biomes:
                local_eff += biome_effort.get(lb, 0.0)
                for gid, geff in biome_guild_effort.get(lb, {}).items():
                    st.guild_contrib[gid] = st.guild_contrib.get(gid, 0.0) + geff * 0.35

            norm_push = local_eff / max(8.0, total_exs * 0.078)
            infest = (
                max((float(living_dungeons.biome_infestation_pressure(b)) for b in site.linked_biomes), default=0.0)
                if (living_dungeons is not None and hasattr(living_dungeons, "biome_infestation_pressure"))
                else 0.0
            )
            in_storm = any(b in active_storm_biomes for b in site.linked_biomes)
            site_push[site.site_id] = norm_push
            site_infest[site.site_id] = infest
            site_storm[site.site_id] = in_storm

            # 1. Tick active off-screen skirmish (paused while live near player!)
            if st.skirmish is not None:
                if st.skirmish.battle is not None:
                    if not st.skirmish.live_active:   # the player quit mid-battle: their captains finish it
                        report = self.settle_command(site.site_id, guilds)
                        if report is not None:
                            out.append((site.primary_biome, report.line, report.importance))
                elif not st.skirmish.live_active:
                    st.skirmish.hours_left = max(0.0, st.skirmish.hours_left - 1.0)
                    if st.skirmish.hours_left <= 0.0:
                        sk = st.skirmish
                        st.skirmish = None
                        st.skirmish_cooldown_h = SKIRMISH_SITE_COOLDOWN_HOURS
                        # Deterministic off-screen battle odds weighted by real frontier conditions & fort tier
                        is_chartered_citadel = (
                            sk.kind == "raid_assault"
                            and st.stage in FRIENDLY_OUTPOST_STAGES
                            and self.holdings.is_chartered(site.site_id)
                            and st.tier >= 4
                        )
                        overext = 0.05 * (3 - friendly_count)
                        if is_chartered_citadel and overext < 0.0:
                            overext *= 0.5
                        exp_odds = 0.44 + 0.16 * min(1.5, norm_push) + overext
                        exp_odds += neighbor_pressure.get(site.site_id, 0.0) * 0.25
                        if sk.kind == "raid_assault" and st.stage in FRIENDLY_OUTPOST_STAGES:
                            exp_odds += 0.045 * max(0, st.tier - 1)  # watchtowers, barracks & citadel walls defend!
                            garrison_def = self.holdings.defense_bonus(site.site_id, tier=st.tier) + (0.12 if sk.relief else 0.0)
                            if beacon:
                                garrison_def += BEACON_DEFENSE
                            if st.breached:
                                exp_odds -= 0.10
                            if sk.grand_siege:
                                exp_odds -= 0.12
                            exp_odds += STRENGTH_ODDS * (1.0 - sk.strength)
                            if self.siege_yard_near(site.site_id):
                                exp_odds -= SIEGE_ODDS
                        elif sk.kind == "explorer_push" and st.stage == "raider_camp":
                            exp_odds -= (0.015 if st.sabotaged else 0.035) * max(0, st.tier - 1)
                            exp_odds -= DITCH_ODDS if st.raider_has("ditch") else 0.0
                            garrison_def = 0.0
                        else:
                            garrison_def = 0.0
                        if is_night:
                            exp_odds -= 0.08
                        if in_storm:
                            exp_odds -= 0.08
                        if raider_ab >= 1.10:
                            exp_odds -= 0.07
                        exp_odds = max(0.18, min(0.80, exp_odds)) + garrison_def  # a garrison lifts the cap too
                        roll = (_crc(f"sk_res|{self._seed}|{site.site_id}|{sk.serial}") % 1000) / 1000.0
                        defended = sk.kind == "raid_assault" and roll < exp_odds
                        line, imp = self._apply_skirmish_result(
                            site, st, sk, explorers_won=(roll < exp_odds), player_helped=False, guilds=guilds
                        )
                        out.append((site.primary_biome, line, imp))
                        if defended and self.holdings.is_chartered(site.site_id):
                            self.holdings.offscreen_attrition(site.site_id, site.name, f"{sk.serial}")
                continue

            # 2. Sacked smoldering decay timer -> settles into Monster Tier 1 Raider Encampment if unreclaimed
            if st.stage == "sacked":
                st.sacked_hours_left = max(0.0, st.sacked_hours_left - 1.0)
                if st.sacked_hours_left <= 0.0:
                    st.stage = "raider_camp"
                    st.tier = 1
                    st.build_hours = 0.0
                    st.sabotaged = False
                    st.occupation_serial += 1
                    st.garrison_cleared = False
                    st.control = min(st.control, -48.0)
                    st.sponsor_guild = ""
                    st.stage_cooldown_h = STAGE_COOLDOWN_HOURS * 0.5
                    st.sync_prosperity()
                    gband = pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed, tier=1)
                    line = f"Unreclaimed ruins at {site.name} hardened into a Tier 1 Raider Encampment held by {gband.label}."
                    self._remember(f"{gband.label} have fortified the old ruins at {site.name}")
                    out.append((site.primary_biome, line, 1))
                continue

            # 3. Continuous frontline control drift (day/night + overextension + neighbor pressure + local activity)
            day_swing = -0.70 if is_night else 0.55
            raider_drag = max(0.0, raider_ab - 0.80) * 1.15 + infest * 0.65 + (0.55 if in_storm else 0.0)
            champ_boost = 0.22 if (st.sponsor_guild and st.sponsor_guild == champ_guild) else 0.0
            upkeep = 0.55 if st.stage == "thriving_post" else (0.28 if st.stage == "waystation" else 0.0)
            adj_nudge = neighbor_pressure.get(site.site_id, 0.0)
            garrison_push = self.holdings.push_bonus(site.site_id) if st.stage in FRIENDLY_OUTPOST_STAGES else 0.0
            delta_c = (0.95 * min(1.8, norm_push) + day_swing + balance_nudge + champ_boost + adj_nudge + garrison_push) - upkeep - raider_drag
            st.control = max(-100.0, min(100.0, st.control + delta_c))

            # 4. Linear 5-Tier Faction Building Progression (Warcraft-style expansion over unbroken tenure!)
            if st.stage in FRIENDLY_OUTPOST_STAGES:
                st.build_hours += 1.0 + 0.35 * min(1.5, norm_push)
                # Hired workers bring in goods; nobody gathers while the fort is raided (skirmishes `continue` above).
                loads = self.holdings.work_hour(
                    site.site_id, site.primary_biome, needs_supplies=self.can_bolster(site.site_id),
                    tier=st.tier, site_name=site.name)
                if self.holdings.is_chartered(site.site_id):
                    self._load_wagon(site.site_id)
                if loads:
                    st.build_hours += WORKER_LOAD_BUILD_HOURS * loads
                    st.control = min(100.0, st.control + WORKER_LOAD_CONTROL * loads)
                    st.raid_pressure = max(0.0, st.raid_pressure - WORKER_LOAD_RELIEF * loads)
                    st.breached = False
                st.sync_prosperity()
                if st.stage_cooldown_h <= 0.0:
                    target_tier = tier_for_build_hours(st.build_hours)
                    # Also allow high control to lift T1 -> T2 smoothly
                    if st.tier == 1 and st.control >= 30.0:
                        target_tier = max(target_tier, 2)
                        st.build_hours = max(st.build_hours, TIER_BUILD_HOURS[1])
                    if target_tier > st.tier:
                        st.tier = min(MAX_FORT_TIER, st.tier + 1)
                        st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                        if st.tier >= 4:
                            new_g = self._pick_sponsor_guild(site, st, incumbent=st.sponsor_guild)
                            st.sponsor_guild = new_g
                            st.stage = "thriving_post"
                        elif st.tier >= 2:
                            st.sponsor_guild = self._pick_sponsor_guild(site, st, incumbent=st.sponsor_guild)
                            st.stage = "waystation"
                        gname = GUILD_BY_ID.get(st.sponsor_guild, GUILD_SPECS[0]).name
                        t_title = outpost_tier_title(st.stage, st.tier, site.primary_biome)
                        line = f"{gname.capitalize()} expanded {site.name} into a Tier {st.tier} {t_title}!"
                        self._remember(f"{gname} completed a Tier {st.tier} {t_title} at {site.name}")
                        out.append((site.primary_biome, line, 2))
            elif st.stage == "raider_camp":
                rate = 1.0 + 0.30 * max(0.0, raider_ab - 0.85) + 0.25 * infest
                if st.sabotaged:
                    rate *= 0.45
                st.build_hours += rate
                out.extend(self._step_raider_works(site, st, rate))
                st.sync_prosperity()
                if st.stage_cooldown_h <= 0.0:
                    target_tier = tier_for_build_hours(st.build_hours)
                    if target_tier > st.tier:
                        st.tier = min(MAX_FORT_TIER, st.tier + 1)
                        st.sabotaged = False  # new construction repairs prior sabotage
                        st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                        t_title = outpost_tier_title(st.stage, st.tier, site.primary_biome)
                        gband = pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed, tier=st.tier)
                        line = f"Raiders ({gband.label}) fortified {site.name} into a barbaric Tier {st.tier} {t_title}!"
                        self._remember(f"monsters expanded {site.name} into a Tier {st.tier} {t_title}")
                        out.append((site.primary_biome, line, 2))
            else:
                st.sync_prosperity()

        self._step_wagons(market)
        self.crown.step_hour(self)
        self._tension_args = (site_push, site_infest, site_storm)

        # 5. Spaced-out Realm Flashpoint Director (`10-18h` between new skirmishes; <= 1 active unless Blood Moon)
        self.next_flashpoint_h = max(0.0, self.next_flashpoint_h - 1.0)
        active_n = sum(1 for st in self.states.values() if st.skirmish is not None)
        max_concurrent = 2 if blood_moon_active else 1
        self.host.invasion.step_hour(self)
        out.extend(("coast", line, 1) for line in self.host.strongholds.step_hour())
        out.extend(("coast", line, 2) for line in self.host.step_tide(self))
        out.extend(self._step_fleet())
        fleet = self.host.fleet
        if fleet is None and not self.host.push_planned and MIN_LEAD_HOURS <= self.next_flashpoint_h <= PLAN_HOURS:
            sighting = self._plan_flashpoint(hour_of_day, friendly_count, site_push, site_infest, site_storm)
            if sighting is not None:
                out.append(sighting)
        elif (self.next_flashpoint_h <= 0.0 if fleet is None else fleet.arrived) and active_n < max_concurrent:
            started = self._maybe_start_flashpoint(
                is_night=is_night,
                friendly_count=friendly_count,
                site_push=site_push,
                site_infest=site_infest,
                site_storm=site_storm,
                busy_handles=busy_handles,
            )
            self._next_flashpoint()
            if started is not None:
                out.append(started)

        self._sync_holdings()
        return out

    # --- Warden's Charters, treasuries & garrisons (`core/fort_garrison.py`) ------------------------------
    def _sync_holdings(self) -> None:
        """Void any charter whose fort is no longer friendly or changed hands (treasury and troops are lost)."""
        for sid in list(self.holdings.forts.keys()):
            st = self.states.get(sid)
            h = self.holdings.forts[sid]
            if st is None or st.stage not in FRIENDLY_OUTPOST_STAGES or st.occupation_serial != h.serial:
                site = OUTPOST_SITE_BY_ID.get(sid)
                self.holdings.forfeit(sid, site.name if site is not None else sid)

    def _sapper_raid(self, site: OutpostSiteSpec, n_sappers: int) -> str | None:
        """Once a day a chartered fort's Sappers may sabotage one adjacent Tier 3+ raider stronghold."""
        chance = min(0.60, 0.30 * max(1, int(n_sappers)))
        for adj_id in OUTPOST_ADJACENCY.get(site.site_id, ()):
            if not self.can_sabotage(adj_id):
                continue
            if (_crc(f"sap|{self._seed}|{site.site_id}|{adj_id}|{self.states[adj_id].build_hours:.1f}") % 1000) / 1000.0 >= chance:
                continue
            adj_site = OUTPOST_SITE_BY_ID[adj_id]
            ast = self.states[adj_id]
            ast.sabotaged = True
            ast.build_hours = max(TIER_BUILD_HOURS[ast.tier - 1], ast.build_hours - 36.0)
            ast.control = min(0.0, ast.control + 8.0)
            ast.sync_prosperity()
            target = "Shaman Altar" if ast.tier >= 4 else "Beast Pen"
            self._remember(f"sappers from {site.name} wrecked the {target} at {adj_site.name}")
            return f"Sappers from your garrison at {site.name} slipped out and wrecked the {target} at {adj_site.name}!"
        return None

    def can_charter(self, site_id: str) -> tuple[bool, str]:
        """Whether the Quartermaster at `site_id` will sell the player a Warden's Charter right now."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None:
            return False, "Unknown frontier post."
        if self.holdings.is_chartered(site_id):
            return False, f"You already hold the charter for {site.name}."
        if st.stage not in FRIENDLY_OUTPOST_STAGES:
            return False, f"{site.name} must be in friendly hands before it can be chartered."
        if st.skirmish is not None:
            return False, f"{site.name} is under attack. No charters during a battle."
        marshal = self.has_marshal_commission()
        cap = charter_cap(marshal_commission=marshal)
        if len(self.holdings.forts) >= cap:
            return False, (
                f"You hold the maximum {cap} charters without a Marshal's Commission. "
                "Hold 2+ Tier 5 Citadels or break a Grand Siege to unlock all 6."
            )
        if st.player_contrib < CHARTER_MIN_CONTRIB:
            return False, (
                f"The Quartermaster wants proof of support first (yours: {int(st.player_contrib)}/{int(CHARTER_MIN_CONTRIB)}). "
                "Bolster, reclaim or defend this fort."
            )
        return True, ""

    def buy_charter(self, site_id: str, currency: Any) -> tuple[bool, str, str | None]:
        """Pay the tier-scaled fee from the purse and become patron of `site_id`. Returns `(ok, msg, chronicle)`."""
        ok, why = self.can_charter(site_id)
        if not ok:
            return False, why, None
        site = OUTPOST_SITE_BY_ID[site_id]
        st = self.states[site_id]
        fee = charter_fee(st.tier)
        if not currency.spend(fee):
            return False, f"A Tier {st.tier} charter costs {fee}c.", None
        self.holdings.add_charter(site_id, st.occupation_serial)
        self.holdings.forts[site_id].note(f"Charter granted ({fee}c).")
        self._remember(f"a new Warden holds the charter for {site.name}")
        return True, f"You are now Warden of {site.name}. Fund its treasury to raise a garrison.", (
            f"You bought the Warden's Charter for {site.name} (Tier {st.tier}) for {fee}c."
        )

    def hire_troop(self, site_id: str, unit_id: str) -> tuple[bool, str]:
        st = self.states.get(site_id)
        if st is None:
            return False, "Unknown frontier post."
        if st.stage not in FRIENDLY_OUTPOST_STAGES:
            return False, "This fort is not in friendly hands."
        return self.holdings.hire(site_id, unit_id, st.tier)

    def hire_worker(self, site_id: str, unit_id: str) -> tuple[bool, str]:
        st = self.states.get(site_id)
        if st is None:
            return False, "Unknown frontier post."
        if st.stage not in FRIENDLY_OUTPOST_STAGES:
            return False, "This fort is not in friendly hands."
        return self.holdings.hire_worker(site_id, unit_id, st.tier)

    def charter_status(self, site_id: str) -> dict[str, Any]:
        """Read-only numbers for the Fort Command window."""
        st = self.states.get(site_id)
        h = self.holdings.get(site_id)
        fx_tier = self.frontline_effects().tier
        tier = st.tier if st is not None else 1
        pros = st.prosperity if st is not None else 50.0
        c_nbrs = self.corridor_neighbors(site_id)
        c_bonus = min(CORRIDOR_TOLL_CAP, CORRIDOR_TOLL_STEP * len(c_nbrs))
        toll_hr = self.holdings.toll_estimate(
            site_id, tier, pros, fx_tier, corridor_bonus=c_bonus, relay_bonus=self.has_relay_coverage(site_id),
        )
        return {
            "chartered": h is not None,
            "treasury": h.treasury if h is not None else 0,
            "wage_bill": h.wage_bill() if h is not None else 0,
            "payday_hours": int(round(h.wage_hours_left)) if h is not None else 0,
            "toll_per_day": int(round(toll_hr * 24.0)),
            "withdrawable": self.holdings.withdrawable(site_id),
            "troops": h.total_troops if h is not None else 0,
            "workers": h.total_workers if h is not None else 0,
            "player_contrib": st.player_contrib if st is not None else 0.0,
            "fee": charter_fee(tier),
            "log": list(h.log) if h is not None else [],
            "lifetime_tolls": h.lifetime_tolls if h is not None else 0,
            "lifetime_wages": h.lifetime_wages if h is not None else 0,
            "specialization": h.specialization if h is not None else "",
            "corridor_neighbors": c_nbrs,
            "assault_targets": self.assault_targets(site_id),
            "relief_targets": self.relief_targets(site_id),
            "marshal_commission": self.has_marshal_commission(),
            "grand_sieges_won": int(self.grand_sieges_won),
            "breached": bool(st.breached) if st is not None else False,
        }

    def _next_flashpoint(self) -> None:
        """This flashpoint is over and done with; roll the wait for the next one."""
        self.host.fleet, self.host.push_planned = None, False
        self.flashpoint_serial += 1
        self.next_flashpoint_h = self._roll_flashpoint_wait(self.flashpoint_serial)

    def _plan_flashpoint(self, hour: float | None, friendly_count: int, site_push: dict[str, float],
                         site_infest: dict[str, float], site_storm: dict[str, bool]) -> tuple[str, str, int] | None:
        """Settle where the coming flashpoint strikes. A raid on a friendly fort puts to sea now; a push needs no ships."""
        lead = self.next_flashpoint_h
        then = None if hour is None else (hour + lead) % 24.0
        night = then is not None and (then >= 19.0 or then < 5.5)
        picked = self._pick_flashpoint(night, friendly_count, site_push, site_infest, site_storm, lead=lead)
        if picked is None:
            return None
        site, grand = picked
        if self.states[site.site_id].stage not in FRIENDLY_OUTPOST_STAGES:
            self.host.push_planned = True
            return None
        key = f"{self._seed}|{self.flashpoint_serial}"
        if self.host.strongholds.raid_lapses(key) or self.host.invasion.draws_off(key) or self.host.tide.lapses(key):
            self._next_flashpoint()              # no harbour to send it from, needed against the beachhead, or there is peace
            self.next_flashpoint_h += lead       # the hours it would have taken stay quiet
            return None
        if self.host.tide.peace:
            return None                          # raiders from the hills: they need no ships, and give no warning
        line = self.host.launch(site.site_id, lead, grand=grand)
        return "coast", line, 2 if grand else 1

    def _step_fleet(self) -> list[tuple[str, str, int]]:
        """Move the fleet on by an hour. It gives up if its fort fell, or is already being fought over, before it arrives."""
        f = self.host.fleet
        if f is None:
            return []
        st, name = self.states[f.target], OUTPOST_SITE_BY_ID[f.target].name
        if st.stage not in FRIENDLY_OUTPOST_STAGES or st.skirmish is not None:
            f.held = False
            self._next_flashpoint()
            return [("coast", f"The force sent against {name} came too late and went back to its ships.", 1)]
        if not f.advance():
            return []
        line = self.host.landed_line()
        self._remember(f"raiders came ashore by Coral Cove and are marching on {name}")
        if self.holdings.is_chartered(f.target):
            self.holdings.report("landing", f.target, line)
            return []
        return [("coast", line, 1)]

    def beat_host_wave(self) -> list[str]:
        """The player beat a wave of the landed force (`main._update_host_fleet`). Returns the Chronicle lines."""
        f = self.host.fleet
        if f is None:
            return []
        lines, turned = self.host.beat_wave()
        if turned:
            st = self.states[f.target]
            st.player_contrib += PLAYER_CONTRIB_DEFEND
            st.raid_pressure = min(st.raid_pressure, 8.0)
            self._next_flashpoint()
        if lines:
            self._remember(lines[0].replace("You ", "someone ", 1).rstrip(".").split(". ")[0])
        return lines

    def _pick_flashpoint(self, is_night: bool, friendly_count: int, site_push: dict[str, float], site_infest: dict[str, float],
                         site_storm: dict[str, bool], *, lead: float = 0.0) -> tuple[OutpostSiteSpec, bool] | None:
        """`(site, grand siege)` for a flashpoint `lead` hours from now, or None when every crossroads is at rest."""
        # Grand Siege trigger: holding >= 4 T5 Citadels (or all 6 forts with 2+ T5s) provokes the Raider Coalition.
        t5 = [s for s in OUTPOST_SITES
              if self.states[s.site_id].stage in FRIENDLY_OUTPOST_STAGES and self.states[s.site_id].tier >= 5]
        if not self.host.push_planned and not self.host.tide.peace and self.grand_siege_cooldown_h <= lead and (len(t5) >= 4 or (friendly_count >= 6 and len(t5) >= 2)):
            quiet = [s for s in t5 if self.states[s.site_id].skirmish is None]
            cands = [s for s in quiet if self.holdings.is_chartered(s.site_id)] or quiet
            if cands:
                return cands[_crc(f"gs|{self._seed}|{self.flashpoint_serial}") % len(cands)], True
        eligible = [s for s in OUTPOST_SITES
                    if self.states[s.site_id].skirmish is None and self.states[s.site_id].skirmish_cooldown_h <= lead
                    and not (self.host.push_planned and self.states[s.site_id].stage in FRIENDLY_OUTPOST_STAGES)]
        if not eligible:
            return None
        return max(eligible, key=lambda s: self._tension(s, is_night, friendly_count, site_push, site_infest, site_storm)), False

    def _maybe_start_flashpoint(
        self,
        *,
        is_night: bool,
        friendly_count: int,
        site_push: dict[str, float],
        site_infest: dict[str, float],
        site_storm: dict[str, bool],
        busy_handles: frozenset[str],
    ) -> tuple[str, str, int] | None:
        fleet = self.host.fleet
        if fleet is not None:
            chosen, grand = OUTPOST_SITE_BY_ID[fleet.target], fleet.grand
        else:
            picked = self._pick_flashpoint(is_night, friendly_count, site_push, site_infest, site_storm)
            if picked is None:
                return None
            chosen, grand = picked
        st = self.states[chosen.site_id]
        squad = self._pick_skirmish_squad(chosen, busy_handles)
        if not squad:
            return None

        kind = "raid_assault" if st.stage in FRIENDLY_OUTPOST_STAGES else "explorer_push"
        st.siege_serial += 1
        st.skirmish = ActiveSkirmish(
            kind=kind,
            explorer_handles=squad,
            hours_left=self.skirmish_window_hours(chosen.site_id, grand_siege=grand),
            serial=st.siege_serial,
            grand_siege=grand,
            strength=1.0 if fleet is None else fleet.strength,
            by_sea=fleet is not None,
            beasts=fleet is not None and fleet.beasts,
        )
        if grand:
            self.grand_siege_cooldown_h = GRAND_SIEGE_COOLDOWN_HOURS
            line = (
                f"GRAND SIEGE at {chosen.name}! A united Raider Coalition is marching on the Tier 5 Citadel "
                f"under a Coalition Warlord!"
            )
            if self.holdings.is_chartered(chosen.site_id):
                self.holdings.events.append({
                    "kind": "raid",
                    "site_id": chosen.site_id,
                    "text": f"GRAND SIEGE at {chosen.name}! A Raider Coalition is storming your Citadel! Fast travel there to command the War Table.",
                })
            self._remember(f"a Raider Coalition launched a Grand Siege on {chosen.name}")
            return (chosen.primary_biome, line, 2)
        who = ", ".join(squad[:2])
        if kind == "raid_assault":
            line = f"Skirmish erupting at {chosen.name}: raiders are assaulting the post while {who} rally to defend it!"
            self.holdings.raid_alert(chosen.site_id, chosen.name, st.skirmish.hours_left)
            self._remember(f"raiders are attacking {chosen.name} right now — {who} are holding the line")
        else:
            line = f"Frontier push at {chosen.name}: {who} are clashing with raiders to reclaim the crossroads!"
            self._remember(f"{who} are fighting raiders right now to retake {chosen.name}")
        return (chosen.primary_biome, line, 1)

    def _tension(self, s: OutpostSiteSpec, is_night: bool, friendly_count: int, site_push: dict[str, float],
                 site_infest: dict[str, float], site_storm: dict[str, bool]) -> float:
        """How ripe a crossroads is for the next flashpoint, so that they hit contested borders."""
        st = self.states[s.site_id]
        base = 1.0 + ((_crc(f"ten|{self._seed}|{self.flashpoint_serial}|{s.site_id}") % 100) / 100.0) * 0.45
        if st.stage in FRIENDLY_OUTPOST_STAGES:
            # Favor raider assaults at night, in storms, or when explorers are overextended
            if is_night:
                base += 0.55
            if site_storm.get(s.site_id):
                base += 0.45
            base += site_infest.get(s.site_id, 0.0) * 0.40
            if friendly_count >= 4:
                is_citadel = self.holdings.is_chartered(s.site_id) and st.tier >= 4
                base += 0.30 if is_citadel else 0.65
            elif friendly_count <= 2:
                base -= 0.45
        else:
            # Favor explorer pushes by day or when raiders hold most of the frontier
            if not is_night:
                base += 0.55
            base += site_push.get(s.site_id, 0.5) * 0.40
            if friendly_count <= 2:
                base += 0.70
            elif friendly_count >= 4:
                base -= 0.40
        return base

    def raid_forecast(self, *, hour: float | None = None) -> tuple[str, int] | None:
        """`(site_id, hours)` of the friendly fort most likely to be raided next, as the castle's rangers judge it."""
        if self.host.fleet is not None:
            return self.host.fleet.target, max(1, self.host.fleet.hours_left)
        if self.host.push_planned:
            return None                        # the next fight is the explorers' own
        wait = self.next_flashpoint_h
        ready = [s for s in OUTPOST_SITES if self.states[s.site_id].stage in FRIENDLY_OUTPOST_STAGES
                 and self.states[s.site_id].skirmish is None and self.states[s.site_id].skirmish_cooldown_h <= wait]
        if not ready:
            return None
        then = None if hour is None else (float(hour) + wait) % 24.0
        night = then is not None and (then >= 19.0 or then < 5.5)
        friendly = sum(st.stage in FRIENDLY_OUTPOST_STAGES for st in self.states.values())
        best = max(ready, key=lambda s: self._tension(s, night, friendly, *self._tension_args))
        return best.site_id, max(1, int(round(wait)))

    def _pick_skirmish_squad(self, site: OutpostSiteSpec, busy_handles: frozenset[str]) -> tuple[str, ...]:
        """Select 2-3 free named wanderers (preferring local corridor handles with mixed combat roles)."""
        in_other = {
            h
            for st in self.states.values()
            if st.skirmish is not None
            for h in st.skirmish.explorer_handles
        }
        blocked = busy_handles | in_other
        preferred: list[str] = []
        for lb in site.linked_biomes:
            for h in _BIOME_WANDERERS.get(lb, ()):
                if h in WANDERER_HANDLES and h not in blocked and h not in preferred:
                    preferred.append(h)
        others = [h for h in WANDERER_HANDLES if h not in blocked and h not in preferred]
        # Deterministic shuffle using crc32
        preferred.sort(key=lambda h: _crc(f"sq|{self._seed}|{self.flashpoint_serial}|{site.site_id}|{h}"))
        others.sort(key=lambda h: _crc(f"sq2|{self._seed}|{self.flashpoint_serial}|{site.site_id}|{h}"))
        pool = preferred + others
        if len(pool) < 2:
            return tuple(pool)
        count = 3 if (_crc(f"sqn|{self._seed}|{self.flashpoint_serial}|{site.site_id}") % 3 == 0 and len(pool) >= 3) else 2
        return tuple(pool[:count])

    def _pick_sponsor_guild(self, site: OutpostSiteSpec, st: OutpostState, incumbent: str = "") -> str:
        """Select the leading local guild (requiring a 25% margin to unseat an active `incumbent`)."""
        if st.guild_contrib:
            best_gid = max(
                GUILD_SPECS,
                key=lambda g: (st.guild_contrib.get(g.guild_id, 0.0), -_crc(f"{site.site_id}|{g.guild_id}")),
            ).guild_id
            if incumbent and incumbent in GUILD_BY_ID:
                inc_val = st.guild_contrib.get(incumbent, 0.0)
                if st.guild_contrib.get(best_gid, 0.0) < inc_val * 1.25:
                    return incumbent
            if st.guild_contrib.get(best_gid, 0.0) > 0.1:
                return best_gid
        if incumbent and incumbent in GUILD_BY_ID:
            return incumbent
        if site.default_guild in GUILD_BY_ID:
            return site.default_guild
        return GUILD_SPECS[_crc(f"fallback_guild|{site.site_id}") % len(GUILD_SPECS)].guild_id

    def _remember(self, text: str) -> None:
        if not text:
            return
        self._recent_rumors.append(text)
        if len(self._recent_rumors) > 8:
            self._recent_rumors = self._recent_rumors[-8:]

    def sample_rumor(self, rng: random.Random | None = None, *, biome_id: str | None = None) -> str | None:
        r = rng or self.rng
        fx = self.frontline_effects()
        if fx.tier == "frontier_crisis" and r.random() < 0.30:
            return f"raiders hold {fx.raiders_held} of the 6 frontier forts — caravans are being picked off and prices are climbing"
        if fx.tier == "raider_ascendancy" and r.random() < 0.22:
            return f"with raiders holding {fx.raiders_held} frontier posts, merchants are charging extra for borderland supplies"
        if fx.tier == "realm_secured" and r.random() < 0.25:
            return f"explorers hold {fx.explorers_held} of the 6 frontier forts — trade roads are safer and town stalls are well-stocked"
        if self.host.fleet is not None and r.random() < (0.60 if biome_id == "coast" else 0.30):
            return self.host.rumor()
        if self.host.known and r.random() < (0.20 if biome_id == "coast" else 0.06):
            pick = r.random()
            news = self.host.tide.rumor() if pick < 0.35 or self.host.tide.peace else self.host.invasion.rumor() if pick < 0.65 else ""
            return news or self.host.strongholds.rumor(r.randrange(1 << 16))
        active = self.active_skirmish_sites()
        if active and r.random() < 0.55:
            site, st = r.choice(active)
            who = ", ".join(st.skirmish.explorer_handles[:2]) if st.skirmish else "explorers"
            if st.skirmish and st.skirmish.kind == "raid_assault":
                return f"raiders are clashing with {who} at {site.name} right now"
            return f"{who} are fighting to retake {site.name} from the raiders"
        if self._recent_rumors and r.random() < 0.55:
            return r.choice(self._recent_rumors)
        candidates: list[str] = []
        for site in OUTPOST_SITES:
            if biome_id and biome_id not in site.linked_biomes and r.random() < 0.65:
                continue
            st = self.states[site.site_id]
            if st.stage == "sacked":
                gband = pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed)
                candidates.append(f"smoke is still curling above {site.name} — {gband.label} took over the ruins")
            elif st.stage == "raider_camp":
                gband = pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed)
                candidates.append(f"{gband.label} have barricaded the crossroads at {site.name}")
            elif st.stage == "thriving_post" and st.sponsor_guild in GUILD_BY_ID:
                g = GUILD_BY_ID[st.sponsor_guild]
                candidates.append(f"{g.name} has a thriving stone post flying their banners out at {site.name}")
            elif st.stage == "waystation" and st.sponsor_guild in GUILD_BY_ID:
                g = GUILD_BY_ID[st.sponsor_guild]
                candidates.append(f"wardens of {g.name} are keeping a watchfire lit at {site.name}")
            elif st.stage == "bivouac":
                candidates.append(f"surveyors have canvas tents pitched at {site.name}, looking for ore and herb bundles")
        return r.choice(candidates) if candidates else None

    def status_banner_text(self, site_id: str) -> str:
        """Human-readable status summary for `[F]` charter post inspection and map tooltips."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None:
            return ""
        if st.skirmish is not None:
            kind_lbl = "Under Raider Assault" if st.skirmish.kind == "raid_assault" else "Explorer Reclamation Push"
            return f"{site.name} — CONTESTED ({kind_lbl}, T{st.tier})"
        title = outpost_tier_title(st.stage, st.tier, site.primary_biome)
        nxt_t, nxt_frac = next_tier_progress(st.tier, st.build_hours)
        if st.stage in FRIENDLY_OUTPOST_STAGES:
            gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "Explorers"
            days = self.tenure_days(site_id)
            ten = f", {days}d" if days >= 1 else ""
            prog = f" · Next T{nxt_t}: {int(round(nxt_frac * 100))}%" if nxt_t is not None else " · Max Citadel"
            return f"{site.name} — T{st.tier} {title} ({gname}{ten}{prog})"
        if st.stage == "sacked":
            gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "frontier"
            gband = pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed, tier=1)
            return f"{site.name} — {title} ({gname} ruins, held by {gband.label}, {max(1, int(round(st.sacked_hours_left)))}h left)"
        gband = pick_garrison_band(site, stage=st.stage, serial=st.occupation_serial, seed=self._seed, tier=st.tier)
        sab = ", Sabotaged" if st.sabotaged else ""
        return f"{site.name} — T{st.tier} {title} (Held by {gband.label}{sab})"

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "accum": round(self._hour_accum, 3),
            "fp_h": round(max(0.0, self.next_flashpoint_h), 2),
            "fp_s": int(self.flashpoint_serial),
            "sites": {sid: st.to_dict() for sid, st in self.states.items()},
            "rumors": list(self._recent_rumors[-8:]),
            "gar": self.holdings.to_dict(),
            "crown": self.crown.to_dict(),
        }
        host = self.host.to_dict()
        if host:
            out["host"] = host
        if self.grand_sieges_won > 0:
            out["gsw"] = int(self.grand_sieges_won)
        if self.grand_siege_cooldown_h > 0.0:
            out["gsc"] = round(self.grand_siege_cooldown_h, 2)
        if self.wagons.wagons or self.wagons.serial:
            out["wag"] = self.wagons.to_dict()
        return out

    def load_dict(self, data: Any) -> None:
        self.states = {s.site_id: OutpostState.seeded_default(s, self._seed) for s in OUTPOST_SITES}
        self._hour_accum = 0.0
        self._recent_rumors = []
        self.flashpoint_serial = 0
        self.next_flashpoint_h = self._roll_flashpoint_wait(0, initial=True)
        self.holdings = FortHoldings()
        self.wagons = SupplyWagons()
        self.wagons_held = set()
        self.crown = CrownSeat(self._seed)
        self.host = HostWar()
        self._tension_args = ({}, {}, {})
        self.grand_sieges_won = 0
        self.grand_siege_cooldown_h = 0.0
        if not isinstance(data, dict):
            return
        try:
            self._hour_accum = max(0.0, float(data.get("accum", 0.0)))
            if "fp_h" in data:
                self.next_flashpoint_h = max(0.0, float(data.get("fp_h", self.next_flashpoint_h)))
            if "fp_s" in data:
                self.flashpoint_serial = max(0, int(data.get("fp_s", 0)))
            self.grand_sieges_won = max(0, int(data.get("gsw", 0)))
            self.grand_siege_cooldown_h = max(0.0, float(data.get("gsc", 0.0)))
        except (TypeError, ValueError):
            pass
        raw_sites = data.get("sites")
        if isinstance(raw_sites, dict):
            for site in OUTPOST_SITES:
                if site.site_id in raw_sites:
                    self.states[site.site_id] = OutpostState.from_dict(site, raw_sites[site.site_id])
        raw_r = data.get("rumors")
        if isinstance(raw_r, list):
            self._recent_rumors = [str(x) for x in raw_r][-8:]
        self.holdings.load_dict(data.get("gar"), valid_sites=frozenset(OUTPOST_SITE_BY_ID))
        self.wagons.load_dict(data.get("wag"))
        self.crown = CrownSeat.from_dict(data.get("crown"), self._seed)
        self.host = HostWar.from_dict(data.get("host"))
        for sid, st in self.states.items():             # remind the Warden of a raid that was under way when saved
            if st.skirmish is not None and self.can_command(sid):
                self.holdings.raid_alert(sid, OUTPOST_SITE_BY_ID[sid].name, st.skirmish.hours_left)
