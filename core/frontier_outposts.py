"""Zero-GPU Frontier Outposts & Contested Roads simulation (`core/frontier_outposts.py`).

Connects `VirtualExplorerSim`, `GuildSim`, `CaravanSim`, `EcologySim`, `LivingDungeonsSim`, and
`WeatherFrontsSim` to 6 persistent roadside crossroads (`core/frontier_outposts_site.py`).

Features a continuous frontline tug-of-war (`control: -100..+100`) with a day/night pendulum,
overextension rubber-banding (so the realm never stagnates at 6-0 or 0-6), and spaced-out
contested flashpoints (`10-18h` realm cadence, `20h` per-site quiet window) that resolve
off-screen when away or switch to unscripted real-time 3D combat (`core/frontier_skirmish.py`)
when the player rides up.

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
    OUTPOST_SITE_BY_ID,
    OUTPOST_SITES,
    OUTPOST_STAGES,
    STAGE_PRETTY,
    OutpostSiteSpec,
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
BOLSTER_DEEDS: float = 15.0
BOLSTER_STANDING: int = 3
BOLSTER_XP: int = 45
RECLAIM_DEEDS: float = 18.0
RECLAIM_STANDING: int = 4

_DEFAULT_STAGE_CONTROL: dict[str, float] = {
    "raider_camp": -62.0,
    "sacked": -26.0,
    "bivouac": 12.0,
    "waystation": 48.0,
    "thriving_post": 84.0,
}

# Preferred local named wanderers per biome corridor for realistic regional skirmish squads.
_BIOME_WANDERERS: dict[str, tuple[str, ...]] = {
    "badlands": ("badlands_kade", "cactus_jack", "mesa_milo", "sunset_sam"),
    "mesa": ("cactus_jack", "mesa_milo", "sunset_sam", "smith_toren"),
    "valley": ("trout_wizard", "shiny_hunter99", "pine_lofi", "prairie_wren"),
    "fen": ("fen_fiona", "trout_wizard", "briar_wren", "forest_rowan"),
    "dark_forest": ("forest_rowan", "briar_wren", "fen_fiona", "watch_garrick"),
    "prairie": ("prairie_wren", "prairie_finn", "sunset_sam", "taiga_astrid"),
    "taiga": ("taiga_astrid", "taiga_tor", "pine_lofi", "prairie_finn"),
    "alpine": ("frost_pip", "taiga_astrid", "taiga_tor", "watch_garrick"),
    "dwarven": ("iron_bram", "smith_toren", "caldera_nora", "cactus_jack"),
    "caldera": ("caldera_nora", "iron_bram", "badlands_kade", "wyrd_gideon"),
    "coast": ("coral_claire", "dock_gremlin", "mesa_milo", "spore_sylvie"),
    "hollow": ("spore_sylvie", "coral_claire", "briar_wren", "scribe_elara"),
}


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _control_to_prosperity(control: float) -> float:
    return round(max(0.0, min(100.0, (float(control) + 100.0) * 0.5)), 2)


@dataclass
class ActiveSkirmish:
    """An active contested frontline skirmish at one Frontier Outpost."""

    kind: str                              # "raid_assault" | "explorer_push"
    explorer_handles: tuple[str, ...]      # 2-3 named wanderers contesting the site
    hours_left: float = SKIRMISH_OFFSCREEN_HOURS
    serial: int = 1
    live_active: bool = False              # transient: True while playing out live near player

    def to_dict(self) -> dict[str, Any]:
        return {
            "k": self.kind,
            "ex": list(self.explorer_handles),
            "h": round(max(0.0, float(self.hours_left)), 2),
            "s": int(self.serial),
        }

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
        return cls(kind=kind, explorer_handles=handles, hours_left=h_left, serial=serial)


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

    def sync_prosperity(self) -> None:
        self.control = round(max(-100.0, min(100.0, float(self.control))), 2)
        self.prosperity = _control_to_prosperity(self.control)

    def visual_key(self) -> tuple[str, str]:
        return (self.stage, self.sponsor_guild if self.stage in ("waystation", "thriving_post", "sacked") else "")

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
        }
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

    def _roll_flashpoint_wait(self, serial: int, *, initial: bool = False) -> float:
        span = FLASHPOINT_MAX_HOURS - FLASHPOINT_MIN_HOURS
        frac = (_crc(f"fp_wait|{self._seed}|{serial}") % 1000) / 1000.0
        wait = FLASHPOINT_MIN_HOURS + frac * span
        return round(wait * (0.65 if initial else 1.0), 2)

    def state_for(self, site_id: str) -> OutpostState:
        return self.states[site_id]

    def visual_snapshot(self) -> dict[str, tuple[str, str]]:
        """Compact `{site_id: (stage, visual_guild)}` snapshot for `WorldScene` & `WorldData` syncs."""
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

    # --- Caravan couplings -----------------------------------------------------------------------------------
    def caravan_risk_multiplier(self, route_id: str) -> float:
        """Scale caravan ambush probability along `route_id` from linked frontier outpost security."""
        mult = 1.0
        for site in OUTPOST_SITES:
            if route_id not in site.caravan_route_ids:
                continue
            ost = self.states[site.site_id]
            if ost.skirmish is not None:
                mult *= 1.18
            elif ost.stage == "thriving_post":
                mult *= 0.65
            elif ost.stage == "waystation":
                mult *= 0.80
            elif ost.stage in HOSTILE_OUTPOST_STAGES:
                mult *= 1.14
        return max(0.50, min(1.30, mult))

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
        return self._apply_skirmish_result(
            site, st, sk, explorers_won=explorers_won, player_helped=player_helped, guilds=guilds
        )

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
                st.flips += 1
                st.stage = "waystation" if st.control >= 34.0 else "bivouac"
                if st.stage == "waystation":
                    st.sponsor_guild = self._pick_sponsor_guild(site, st)
                else:
                    st.sponsor_guild = ""
                st.sync_prosperity()
                line = f"In a fierce skirmish, {who} drove the raiders from {site.name} and reclaimed the crossroads!"
                self._remember(f"{who} fought off the raiders and retook {site.name}")
                return line, 2
            st.sync_prosperity()
            gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "the frontier scouts"
            line = f"Defenders ({who}) repelled a raider assault at {site.name}, keeping {gname}'s post standing!"
            self._remember(f"{who} held {site.name} against a raider attack")
            return line, 1

        # Raiders won the skirmish!
        was_friendly = st.stage in FRIENDLY_OUTPOST_STAGES
        st.control = max(-100.0, min(-24.0, st.control - 32.0))
        st.raid_pressure = 12.0
        st.occupation_serial += 1
        st.garrison_cleared = False
        st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
        if was_friendly:
            st.flips += 1
            if st.stage in ESTABLISHED_OUTPOST_STAGES:
                prev_label = "stone post" if st.stage == "thriving_post" else "timber waystation"
                gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "the frontier wardens"
                st.stage = "sacked"
                st.sacked_hours_left = SACKED_DURATION_HOURS
                st.sync_prosperity()
                line = f"Raiders broke through {who} at {site.name}, leaving {gname}'s {prev_label} smoldering!"
                self._remember(f"raiders overran {site.name} after driving back {who}")
                return line, 2
            st.stage = "raider_camp"
            st.sponsor_guild = ""
            st.sacked_hours_left = 0.0
            st.sync_prosperity()
            line = f"Raiders routed {who} at {site.name} and erected spiked barricades across the road!"
            self._remember(f"raiders drove {who} out of {site.name}")
            return line, 2

        st.sync_prosperity()
        line = f"Raiders at {site.name} beat back an explorer push led by {who}."
        self._remember(f"raiders at {site.name} turned back {who}'s assault")
        return line, 1

    def note_player_reclaimed(self, site_id: str) -> str | None:
        """Reclaim a non-skirmish overrun or sacked outpost immediately when the player clears its garrison."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None or st.stage not in HOSTILE_OUTPOST_STAGES:
            return None
        was_sacked = st.stage == "sacked"
        st.skirmish = None
        st.garrison_cleared = True
        st.stage = "bivouac"
        st.control = 14.0
        st.raid_pressure = 8.0
        st.sacked_hours_left = 0.0
        st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
        st.skirmish_cooldown_h = max(st.skirmish_cooldown_h, 12.0)
        st.flips += 1
        if not was_sacked:
            st.sponsor_guild = ""
        st.sync_prosperity()
        verb = "drove the raiders out of the smoldering ruins at" if was_sacked else "cleared the raider camp at"
        line = f"You {verb} {site.name}, allowing surveyors to pitch a new frontier bivouac."
        self._remember(f"someone cleared the raiders out of {site.name} and raised a fresh bivouac")
        return line

    def can_bolster(self, site_id: str) -> bool:
        st = self.states.get(site_id)
        return (
            st is not None
            and st.skirmish is None
            and st.stage in ("bivouac", "waystation")
            and st.prosperity < 96.0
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
        st.control = min(100.0, st.control + BOLSTER_PROSPERITY * 1.4)
        st.raid_pressure = max(0.0, st.raid_pressure - 14.0)
        st.sync_prosperity()

        chronicle_line: str | None = None
        if st.stage == "bivouac" and st.control >= 30.0:
            st.sponsor_guild = self._pick_sponsor_guild(site, st)
            st.stage = "waystation"
            st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
            gname = GUILD_BY_ID[st.sponsor_guild].name
            chronicle_line = f"With fresh supplies delivered, {gname} raised a timber Waystation at {site.name}!"
            self._remember(f"{gname} just raised a timber Waystation out at {site.name}")
        elif st.stage == "waystation" and st.control >= 73.0:
            st.sponsor_guild = self._pick_sponsor_guild(site, st, incumbent=st.sponsor_guild)
            st.stage = "thriving_post"
            st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
            gname = GUILD_BY_ID[st.sponsor_guild].name
            chronicle_line = f"{site.name} blossomed into a stone-and-timber Thriving Post under {gname}!"
            self._remember(f"{site.name} has grown into a full stone post under {gname}")

        noun = {"ore": "raw ore", "herbs": "wild herbs", "wood": "cut timber"}[chosen_good]
        msg = f"Delivered {BOLSTER_QTY} {noun} to bolster {site.name} (Control {int(round(st.prosperity))}%)."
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
        active_storm_biomes: set[str] = set()
        if weather_fronts is not None:
            for fr in getattr(weather_fronts, "fronts", ()) or getattr(weather_fronts, "active_fronts", ()):
                if getattr(fr, "kind", "") in ("storm", "early_frost"):
                    fb = getattr(fr, "biome_id", "") or getattr(fr, "current_biome", "")
                    if fb:
                        active_storm_biomes.add(str(fb))

        champ_guild = (
            guilds.active_champion_guild()
            if (guilds is not None and hasattr(guilds, "active_champion_guild"))
            else ""
        )
        is_night = hour_of_day is not None and (hour_of_day >= 19.0 or hour_of_day < 5.5)
        friendly_count = sum(1 for st in self.states.values() if st.stage in FRIENDLY_OUTPOST_STAGES)
        # Overextension rubber-banding: holding >=4 posts stretches garrisons; <=2 rallies counter-pushes!
        balance_nudge = (3 - friendly_count) * 0.55

        site_push: dict[str, float] = {}
        site_infest: dict[str, float] = {}
        site_storm: dict[str, bool] = {}

        for site in OUTPOST_SITES:
            st = self.states[site.site_id]
            st.stage_cooldown_h = max(0.0, st.stage_cooldown_h - 1.0)
            st.skirmish_cooldown_h = max(0.0, st.skirmish_cooldown_h - 1.0)

            for gid in list(st.guild_contrib.keys()):
                st.guild_contrib[gid] *= 0.985
                if st.guild_contrib[gid] < 0.05:
                    del st.guild_contrib[gid]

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
                if not st.skirmish.live_active:
                    st.skirmish.hours_left = max(0.0, st.skirmish.hours_left - 1.0)
                    if st.skirmish.hours_left <= 0.0:
                        sk = st.skirmish
                        st.skirmish = None
                        st.skirmish_cooldown_h = SKIRMISH_SITE_COOLDOWN_HOURS
                        # Deterministic off-screen battle odds weighted by real frontier conditions
                        exp_odds = 0.44 + 0.16 * min(1.5, norm_push) + 0.05 * (3 - friendly_count)
                        if sk.kind == "raid_assault" and st.stage == "thriving_post":
                            exp_odds += 0.08
                        if is_night:
                            exp_odds -= 0.08
                        if in_storm:
                            exp_odds -= 0.08
                        if raider_ab >= 1.10:
                            exp_odds -= 0.07
                        exp_odds = max(0.22, min(0.76, exp_odds))
                        roll = (_crc(f"sk_res|{self._seed}|{site.site_id}|{sk.serial}") % 1000) / 1000.0
                        line, imp = self._apply_skirmish_result(
                            site, st, sk, explorers_won=(roll < exp_odds), player_helped=False, guilds=guilds
                        )
                        out.append((site.primary_biome, line, imp))
                continue

            # 2. Sacked smoldering decay timer -> settles into entrenched Raider Encampment if unreclaimed
            if st.stage == "sacked":
                st.sacked_hours_left = max(0.0, st.sacked_hours_left - 1.0)
                if st.sacked_hours_left <= 0.0:
                    st.stage = "raider_camp"
                    st.control = min(st.control, -48.0)
                    st.sponsor_guild = ""
                    st.stage_cooldown_h = STAGE_COOLDOWN_HOURS * 0.5
                    st.sync_prosperity()
                    line = f"Unreclaimed ruins at {site.name} hardened into an entrenched Raider Encampment."
                    self._remember(f"raiders have fortified the old ruins at {site.name}")
                    out.append((site.primary_biome, line, 1))
                continue

            # 3. Continuous frontline control drift (day/night pendulum + overextension + local activity)
            day_swing = -0.70 if is_night else 0.55
            raider_drag = max(0.0, raider_ab - 0.80) * 1.15 + infest * 0.65 + (0.55 if in_storm else 0.0)
            champ_boost = 0.22 if (st.sponsor_guild and st.sponsor_guild == champ_guild) else 0.0
            upkeep = 0.55 if st.stage == "thriving_post" else (0.28 if st.stage == "waystation" else 0.0)
            delta_c = (0.95 * min(1.8, norm_push) + day_swing + balance_nudge + champ_boost) - upkeep - raider_drag
            st.control = max(-100.0, min(100.0, st.control + delta_c))
            st.sync_prosperity()

            # 4. Smooth friendly tier promotions/demotions (between skirmishes)
            if st.stage_cooldown_h > 0.0:
                continue
            if st.stage == "bivouac" and st.control >= 30.0:
                st.sponsor_guild = self._pick_sponsor_guild(site, st)
                st.stage = "waystation"
                st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                gname = GUILD_BY_ID[st.sponsor_guild].name
                line = f"{gname.capitalize()} raised a fortified Guild Waystation at {site.name}!"
                self._remember(f"{gname} raised a timber Waystation with their banners at {site.name}")
                out.append((site.primary_biome, line, 2))
            elif st.stage == "waystation":
                if st.control >= 73.0:
                    new_g = self._pick_sponsor_guild(site, st, incumbent=st.sponsor_guild)
                    took_over = bool(st.sponsor_guild and new_g != st.sponsor_guild)
                    st.sponsor_guild = new_g
                    st.stage = "thriving_post"
                    st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                    gname = GUILD_BY_ID[new_g].name
                    if took_over:
                        line = f"{gname.capitalize()} took stewardship of {site.name}, expanding it into a Thriving Frontier Post!"
                    else:
                        line = f"{site.name} flourished into a stone-and-timber Thriving Frontier Post under {gname}!"
                    self._remember(f"{site.name} is booming — {gname} built a full stone post there")
                    out.append((site.primary_biome, line, 2))
                elif st.control < 14.0:
                    st.stage = "bivouac"
                    st.sponsor_guild = ""
                    st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                    line = f"Thin road traffic forced the wardens at {site.name} to scale back to a simple bivouac."
                    out.append((site.primary_biome, line, 1))
            elif st.stage == "thriving_post" and st.control < 56.0:
                st.stage = "waystation"
                st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                gname = GUILD_BY_ID.get(st.sponsor_guild, GUILD_SPECS[0]).name
                line = f"Lean trade along {site.name} trimmed {gname}'s post back to a timber Waystation."
                out.append((site.primary_biome, line, 1))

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

        return out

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
                candidates.append(f"smoke is still curling above {site.name} after raiders torched the post")
            elif st.stage == "raider_camp":
                candidates.append(f"raiders have spiked barricades across the crossroads at {site.name}")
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
            return f"{site.name} — CONTESTED ({kind_lbl})"
        pretty = STAGE_PRETTY.get(st.stage, st.stage)
        if st.stage in ("waystation", "thriving_post") and st.sponsor_guild in GUILD_BY_ID:
            gname = GUILD_BY_ID[st.sponsor_guild].name
            return f"{site.name} — {pretty} ({gname}, {int(round(st.prosperity))}% Control)"
        if st.stage == "sacked":
            gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "frontier"
            return f"{site.name} — {pretty} ({gname} ruins, {max(1, int(round(st.sacked_hours_left)))}h left)"
        if st.stage == "bivouac":
            return f"{site.name} — {pretty} ({int(round(st.prosperity))}% Control)"
        return f"{site.name} — {pretty} (Raider Controlled)"

    def to_dict(self) -> dict[str, Any]:
        return {
            "accum": round(self._hour_accum, 3),
            "fp_h": round(max(0.0, self.next_flashpoint_h), 2),
            "fp_s": int(self.flashpoint_serial),
            "sites": {sid: st.to_dict() for sid, st in self.states.items()},
            "rumors": list(self._recent_rumors[-8:]),
        }

    def load_dict(self, data: Any) -> None:
        self.states = {s.site_id: OutpostState.seeded_default(s, self._seed) for s in OUTPOST_SITES}
        self._hour_accum = 0.0
        self._recent_rumors = []
        self.flashpoint_serial = 0
        self.next_flashpoint_h = self._roll_flashpoint_wait(0, initial=True)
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
