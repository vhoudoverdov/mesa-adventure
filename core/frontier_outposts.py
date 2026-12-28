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

All deterministic rolls use `zlib.crc32` (never `hash()`). Persisted under `"frontier_outposts"`.
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field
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
    PLAYER_CONTRIB_BOLSTER,
    PLAYER_CONTRIB_DEFEND,
    PLAYER_CONTRIB_RECLAIM,
    FortHoldings,
    charter_cap,
    charter_fee,
)
from core.guilds import GUILD_BY_ID, GUILD_SPECS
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
BOLSTER_DEEDS: float = 15.0
BOLSTER_STANDING: int = 3
BOLSTER_XP: int = 45
RECLAIM_DEEDS: float = 18.0
RECLAIM_STANDING: int = 4
SABOTAGE_XP: int = 65
SABOTAGE_DEEDS: float = 16.0
SABOTAGE_STANDING: int = 3


def war_spoils_bounty(razed_tier: int) -> tuple[int, int, float, int]:
    """Return `(copper, xp, deeds, standing)` bounty for razing a Monster fort of `razed_tier` (1..5)."""
    t = max(1, min(MAX_FORT_TIER, int(razed_tier)))
    table: dict[int, tuple[int, int, float, int]] = {
        1: (0, 0, 0.0, 0),
        2: (65, 55, 8.0, 2),
        3: (140, 110, 14.0, 3),
        4: (260, 190, 22.0, 5),
        5: (450, 320, 35.0, 8),
    }
    return table[t]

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
    """Outcome of a commanded raid."""

    won: bool
    retreated: bool
    line: str                                # Chronicle line
    importance: int
    notes: tuple[str, ...] = ()              # what it cost, for the result screen


@dataclass
class ActiveSkirmish:
    """An active contested frontline skirmish at one Frontier Outpost."""

    kind: str                              # "raid_assault" | "explorer_push"
    explorer_handles: tuple[str, ...]      # 2-3 named wanderers contesting the site
    hours_left: float = SKIRMISH_OFFSCREEN_HOURS
    serial: int = 1
    live_active: bool = False              # transient: True while playing out live near player
    battle: Any | None = None              # `WarTableBattle` once the player has taken command

    def to_dict(self) -> dict[str, Any]:
        out = {
            "k": self.kind,
            "ex": list(self.explorer_handles),
            "h": round(max(0.0, float(self.hours_left)), 2),
            "s": int(self.serial),
        }
        if self.battle is not None:
            out["wt"] = self.battle.to_dict()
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
        except (TypeError, ValueError):
            return None
        battle = None
        if data.get("wt") is not None:
            from core.war_table import WarTableBattle

            battle = WarTableBattle.from_dict(data["wt"])
        return cls(kind=kind, explorer_handles=handles, hours_left=h_left, serial=serial, battle=battle)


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

    def _roll_flashpoint_wait(self, serial: int, *, initial: bool = False) -> float:
        span = FLASHPOINT_MAX_HOURS - FLASHPOINT_MIN_HOURS
        frac = (_crc(f"fp_wait|{self._seed}|{serial}") % 1000) / 1000.0
        wait = FLASHPOINT_MIN_HOURS + frac * span
        return round(wait * (0.65 if initial else 1.0), 2)

    def state_for(self, site_id: str) -> OutpostState:
        return self.states[site_id]

    def visual_snapshot(self) -> dict[str, tuple[str, str, int]]:
        """Compact `{site_id: (stage, visual_guild, tier)}` snapshot for `WorldScene` & `WorldData` syncs."""
        return {sid: st.visual_key() for sid, st in self.states.items()}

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
        for st in self.states.values():
            if st.skirmish is not None:
                con_n += 1
            elif st.stage in FRIENDLY_OUTPOST_STAGES:
                exp_n += 1
            else:
                rai_n += 1
        return exp_n, con_n, rai_n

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

    def active_campfires(self, height_fn: Any) -> list[tuple[float, float, float]]:
        """World `(x, y, z)` hearth campfires for all currently friendly (`bivouac`/`waystation`/`thriving_post`) sites."""
        from core.frontier_outposts_site import campfire_world_pos

        fires: list[tuple[float, float, float]] = []
        for site in OUTPOST_SITES:
            st = self.states[site.site_id]
            if st.stage not in FRIENDLY_OUTPOST_STAGES:
                continue
            fx, fz = campfire_world_pos(site)
            fy = float(height_fn(fx, fz)) if callable(height_fn) else 0.0
            fires.append((fx, fy, fz))
        return fires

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
        return pick_skirmish_raiders(
            site,
            serial=st.skirmish.serial,
            n_explorers=len(st.skirmish.explorer_handles),
            seed=self._seed,
            tier=st.tier,
        )

    # --- Caravan couplings -----------------------------------------------------------------------------------
    def caravan_risk_multiplier(self, route_id: str) -> float:
        """Scale caravan ambush probability along `route_id` from linked frontier outposts and realm-wide balance."""
        mult = self.frontline_effects().caravan_risk_mult
        for site in OUTPOST_SITES:
            if route_id not in site.caravan_route_ids:
                continue
            ost = self.states[site.site_id]
            if ost.skirmish is not None:
                mult *= 1.18
            elif ost.stage in FRIENDLY_OUTPOST_STAGES:
                mult *= self.holdings.escort_multiplier(site.site_id)  # chartered Outriders escort the road
                if ost.tier >= 5:
                    mult *= 0.58
                elif ost.tier == 4 or ost.stage == "thriving_post":
                    mult *= 0.65
                elif ost.tier == 3:
                    mult *= 0.74
                elif ost.tier == 2 or ost.stage == "waystation":
                    mult *= 0.80
            elif ost.stage in HOSTILE_OUTPOST_STAGES:
                if ost.tier >= 5 and not ost.sabotaged:
                    mult *= 1.28
                elif ost.tier >= 4 and not ost.sabotaged:
                    mult *= 1.22
                else:
                    mult *= 1.18
        return max(0.45, min(1.45, mult))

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
            else:
                st.control += 11.0
                st.raid_pressure = max(0.0, st.raid_pressure - 8.0)
                st.guild_contrib["wayfarers"] = st.guild_contrib.get("wayfarers", 0.0) + 12.0
            st.sync_prosperity()
        return events

    # --- Live Skirmish Resolution & Player Reclamation / Bolster / Rest --------------------------------------
    def resolve_live_skirmish(
        self,
        site_id: str,
        *,
        explorers_won: bool,
        player_helped: bool = False,
        guilds: Any | None = None,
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
            site, st, sk, explorers_won=explorers_won, player_helped=player_helped, guilds=guilds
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
        """Build (without starting) the War Table battle for the raid at `site_id`. The last three arguments carry
        over losses from a 3D skirmish already under way."""
        from core.war_table import raid_battle

        st = self.states[site_id]
        sk, h, band = st.skirmish, self.holdings.get(site_id), self.skirmish_band_for(site_id)
        assert sk is not None and h is not None and band is not None
        strengths = {u: h.strengths(u) for u in h.troops}
        for u, vals in (troop_strengths or {}).items():
            strengths[u] = [min(s, vals[i]) if i < len(vals) else s for i, s in enumerate(strengths.get(u, []))]
        return raid_battle(
            site_id, tier=st.tier, troops=dict(h.troops), strengths=strengths, heroes=sk.explorer_handles,
            hero_strengths=explorer_strengths, band_label=band.label, species=band.species,
            seed=_crc(f"raid|{self._seed}|{site_id}|{sk.serial}"),
            raider_scale=(1.0 + sum(add for _label, add in conditions)) * max(0.0, min(1.0, raiders_left)),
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
        """Apply a commanded raid. The AI first finishes the battle if it was cut short."""
        from core.war_table import GARRISON, WarTableAI

        st = self.states.get(site_id)
        if st is None or st.skirmish is None or st.skirmish.battle is None:
            return None
        sk, b, site = st.skirmish, st.skirmish.battle, OUTPOST_SITE_BY_ID[site_id]
        if not b.finished:
            WarTableAI.play_out(b)
        won = b.winner == GARRISON
        notes: list[str] = []
        h = self.holdings.get(site_id)
        finals = b.fielded_troops()
        if h is not None and won:
            fled = sum(u.source == "troop" and u.routed and u.strength > 0 for u in b.units)
            if fled:
                notes.append(f"{fled} regiment{'s' if fled != 1 else ''} that fled came back.")
            notes += self.holdings.apply_battle(site_id, site.name, finals, str(sk.serial))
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
        res = self.resolve_live_skirmish(site_id, explorers_won=won, player_helped=True, guilds=guilds)
        assert res is not None
        return RaidReport(won, b.retreated, res[0], res[1], tuple(notes))

    def _apply_skirmish_result(
        self,
        site: OutpostSiteSpec,
        st: OutpostState,
        sk: ActiveSkirmish,
        *,
        explorers_won: bool,
        player_helped: bool = False,
        guilds: Any | None = None,
    ) -> tuple[str, int]:
        who = ", ".join(sk.explorer_handles[:2])
        if player_helped:
            who = f"you and {who}" if who else "you"

        if explorers_won:
            was_hostile = st.stage in HOSTILE_OUTPOST_STAGES
            prev_tier = st.tier
            prev_title = outpost_tier_title(st.stage, prev_tier, site.primary_biome)
            st.control = min(100.0, max(14.0, st.control + 32.0))
            st.raid_pressure = 8.0
            st.garrison_cleared = True
            st.sacked_hours_left = 0.0
            st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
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
            gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "the frontier scouts"
            line = f"Defenders ({who}) repelled a raider assault at {site.name}, keeping {gname}'s {prev_title} standing!"
            self._remember(f"{who} held {site.name} against a raider attack")
            return line, 1

        # Raiders won the skirmish!
        was_friendly = st.stage in FRIENDLY_OUTPOST_STAGES
        prev_tier = st.tier
        prev_title = outpost_tier_title(st.stage, prev_tier, site.primary_biome)
        st.control = max(-100.0, min(-24.0, st.control - 32.0))
        st.raid_pressure = 12.0
        st.occupation_serial += 1
        st.garrison_cleared = False
        st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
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
        self._remember(f"someone sabotaged the {target_name} inside {site.name}")
        return True, f"Sabotaged the {target_name} at {site.name} — enemy garrison aura disrupted!", c_line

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
    ) -> list[tuple[str, str, int]]:
        out: list[tuple[str, str, int]] = []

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
        friendly_count = sum(1 for st in self.states.values() if st.stage in FRIENDLY_OUTPOST_STAGES)
        # Overextension rubber-banding: holding >=4 posts stretches garrisons; <=2 rallies counter-pushes!
        balance_nudge = (3 - friendly_count) * 0.55
        fx_tier = self.frontline_effects().tier if self.holdings.forts else "stalemate"

        site_push: dict[str, float] = {}
        site_infest: dict[str, float] = {}
        site_storm: dict[str, bool] = {}

        # Precompute cross-fort road pressure from Tier 4-5 citadels & bastions onto adjacent crossroads
        neighbor_pressure: dict[str, float] = {s.site_id: 0.0 for s in OUTPOST_SITES}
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
            if push_val != 0.0:
                for adj_id in OUTPOST_ADJACENCY.get(site.site_id, ()):
                    if adj_id in neighbor_pressure:
                        neighbor_pressure[adj_id] += push_val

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

            # Chartered fort: tolls into the treasury, weekly wages out, sappers raid a neighbour once a day.
            if self.holdings.is_chartered(site.site_id) and st.stage in FRIENDLY_OUTPOST_STAGES:
                self.holdings.tick_hour(
                    site.site_id, tier=st.tier, prosperity=st.prosperity, frontline_tier=fx_tier, site_name=site.name,
                    under_attack=st.skirmish is not None,
                )
                st.raid_pressure = max(0.0, st.raid_pressure - self.holdings.raid_relief(site.site_id))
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
                        exp_odds = 0.44 + 0.16 * min(1.5, norm_push) + 0.05 * (3 - friendly_count)
                        exp_odds += neighbor_pressure.get(site.site_id, 0.0) * 0.25
                        if sk.kind == "raid_assault" and st.stage in FRIENDLY_OUTPOST_STAGES:
                            exp_odds += 0.03 * max(0, st.tier - 1)  # watchtowers, barracks & citadel walls defend!
                            garrison_def = self.holdings.defense_bonus(site.site_id)
                        elif sk.kind == "explorer_push" and st.stage == "raider_camp":
                            exp_odds -= (0.015 if st.sabotaged else 0.035) * max(0, st.tier - 1)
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

        # 5. Spaced-out Realm Flashpoint Director (`10-18h` between new skirmishes; <= 1 active unless Blood Moon)
        self.next_flashpoint_h = max(0.0, self.next_flashpoint_h - 1.0)
        active_n = sum(1 for st in self.states.values() if st.skirmish is not None)
        max_concurrent = 2 if blood_moon_active else 1
        if self.next_flashpoint_h <= 0.0 and active_n < max_concurrent:
            started = self._maybe_start_flashpoint(
                is_night=is_night,
                friendly_count=friendly_count,
                site_push=site_push,
                site_infest=site_infest,
                site_storm=site_storm,
                busy_handles=busy_handles,
            )
            self.flashpoint_serial += 1
            self.next_flashpoint_h = self._roll_flashpoint_wait(self.flashpoint_serial)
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

    def can_charter(self, site_id: str, player_deeds: float = 0.0) -> tuple[bool, str]:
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
        cap = charter_cap(player_deeds)
        if len(self.holdings.forts) >= cap:
            return False, f"You can hold {cap} charter{'s' if cap != 1 else ''} at your Realm Deeds. Earn more Deeds for another."
        if st.player_contrib < CHARTER_MIN_CONTRIB:
            return False, (
                f"The Quartermaster wants proof of support first (yours: {int(st.player_contrib)}/{int(CHARTER_MIN_CONTRIB)}). "
                "Bolster, reclaim or defend this fort."
            )
        return True, ""

    def buy_charter(self, site_id: str, currency: Any, player_deeds: float = 0.0) -> tuple[bool, str, str | None]:
        """Pay the tier-scaled fee from the purse and become patron of `site_id`. Returns `(ok, msg, chronicle)`."""
        ok, why = self.can_charter(site_id, player_deeds)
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

    def charter_status(self, site_id: str) -> dict[str, Any]:
        """Read-only numbers for the Fort Command window."""
        st = self.states.get(site_id)
        h = self.holdings.get(site_id)
        fx_tier = self.frontline_effects().tier
        tier = st.tier if st is not None else 1
        pros = st.prosperity if st is not None else 50.0
        return {
            "chartered": h is not None,
            "treasury": h.treasury if h is not None else 0,
            "wage_bill": h.wage_bill() if h is not None else 0,
            "payday_hours": int(round(h.wage_hours_left)) if h is not None else 0,
            "toll_per_day": int(round(self.holdings.toll_estimate(site_id, tier, pros, fx_tier) * 24.0)),
            "withdrawable": self.holdings.withdrawable(site_id),
            "troops": h.total_troops if h is not None else 0,
            "player_contrib": st.player_contrib if st is not None else 0.0,
            "fee": charter_fee(tier),
            "log": list(h.log) if h is not None else [],
            "lifetime_tolls": h.lifetime_tolls if h is not None else 0,
            "lifetime_wages": h.lifetime_wages if h is not None else 0,
        }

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
        eligible = [
            s
            for s in OUTPOST_SITES
            if self.states[s.site_id].skirmish is None and self.states[s.site_id].skirmish_cooldown_h <= 0.0
        ]
        if not eligible:
            return None

        # Score each eligible crossroads by tension so flashpoints naturally hit contested borders
        def _tension(s: OutpostSiteSpec) -> float:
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
                    base += 0.65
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

        chosen = max(eligible, key=_tension)
        st = self.states[chosen.site_id]
        squad = self._pick_skirmish_squad(chosen, busy_handles)
        if not squad:
            return None

        kind = "raid_assault" if st.stage in FRIENDLY_OUTPOST_STAGES else "explorer_push"
        st.siege_serial += 1
        st.skirmish = ActiveSkirmish(
            kind=kind,
            explorer_handles=squad,
            hours_left=SKIRMISH_OFFSCREEN_HOURS,
            serial=st.siege_serial,
        )
        who = ", ".join(squad[:2])
        if kind == "raid_assault":
            line = f"Skirmish erupting at {chosen.name}: raiders are assaulting the post while {who} rally to defend it!"
            self.holdings.raid_alert(chosen.site_id, chosen.name, st.skirmish.hours_left)
            self._remember(f"raiders are attacking {chosen.name} right now — {who} are holding the line")
        else:
            line = f"Frontier push at {chosen.name}: {who} are clashing with raiders to reclaim the crossroads!"
            self._remember(f"{who} are fighting raiders right now to retake {chosen.name}")
        return (chosen.primary_biome, line, 1)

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
        return {
            "accum": round(self._hour_accum, 3),
            "fp_h": round(max(0.0, self.next_flashpoint_h), 2),
            "fp_s": int(self.flashpoint_serial),
            "sites": {sid: st.to_dict() for sid, st in self.states.items()},
            "rumors": list(self._recent_rumors[-8:]),
            "gar": self.holdings.to_dict(),
        }

    def load_dict(self, data: Any) -> None:
        self.states = {s.site_id: OutpostState.seeded_default(s, self._seed) for s in OUTPOST_SITES}
        self._hour_accum = 0.0
        self._recent_rumors = []
        self.flashpoint_serial = 0
        self.next_flashpoint_h = self._roll_flashpoint_wait(0, initial=True)
        self.holdings = FortHoldings()
        if not isinstance(data, dict):
            return
        try:
            self._hour_accum = max(0.0, float(data.get("accum", 0.0)))
            if "fp_h" in data:
                self.next_flashpoint_h = max(0.0, float(data.get("fp_h", self.next_flashpoint_h)))
            if "fp_s" in data:
                self.flashpoint_serial = max(0, int(data.get("fp_s", 0)))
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
        for sid, st in self.states.items():             # remind the Warden of a raid that was under way when saved
            if st.skirmish is not None and self.can_command(sid):
                self.holdings.raid_alert(sid, OUTPOST_SITE_BY_ID[sid].name, st.skirmish.hours_left)
