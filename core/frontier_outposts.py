"""Zero-GPU Frontier Outposts & Contested Roads simulation (`core/frontier_outposts.py`).

Connects `VirtualExplorerSim`, `GuildSim`, `CaravanSim`, `EcologySim`, `LivingDungeonsSim`, and
`WeatherFrontsSim` to 6 persistent roadside crossroads (`core/frontier_outposts_site.py`).

Over multi-hour / overnight runs, outposts organically construct, claim Guild sponsorship, upgrade to
stone-and-timber thriving posts, repel or suffer raider sieges under storm/infestation pressure, and
shift caravan safety and explorer patrol stops — obeying the emergence silence rule (zero popup toasts;
major events surface via `WorldHistory` Chronicle, spatial `RumorNetwork`, NPC `#outpost_rumor#`, `[M]`
Full Map icons, and batched 3D world architecture).

All deterministic rolls use `zlib.crc32` (never `hash()`). Persisted under `"frontier_outposts"`.
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field
from typing import Any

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

STAGE_COOLDOWN_HOURS: float = 18.0
SACKED_DURATION_HOURS: float = 36.0
MAX_STEPS_PER_TICK: int = 120
BOLSTER_QTY: int = 2
BOLSTER_PROSPERITY: float = 18.0
BOLSTER_DEEDS: float = 15.0
BOLSTER_STANDING: int = 3
BOLSTER_XP: int = 45
RECLAIM_DEEDS: float = 18.0
RECLAIM_STANDING: int = 4

_DEFAULT_STAGE_PROSPERITY: dict[str, float] = {
    "raider_camp": 12.0,
    "bivouac": 38.0,
    "waystation": 66.0,
    "thriving_post": 90.0,
    "sacked": 20.0,
}


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


@dataclass
class OutpostState:
    site_id: str
    stage: str = "bivouac"
    prosperity: float = 38.0
    raid_pressure: float = 15.0
    sponsor_guild: str = ""
    guild_contrib: dict[str, float] = field(default_factory=dict)
    stage_cooldown_h: float = 6.0
    sacked_hours_left: float = 0.0
    occupation_serial: int = 1
    garrison_cleared: bool = False
    siege_serial: int = 0
    ration_claimed_day: int = -1

    def visual_key(self) -> tuple[str, str]:
        return (self.stage, self.sponsor_guild if self.stage in ("waystation", "thriving_post", "sacked") else "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "st": self.stage,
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
        }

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
        return cls(
            site_id=site.site_id,
            stage=st,
            prosperity=max(0.0, min(100.0, float(data.get("pr", _DEFAULT_STAGE_PROSPERITY[st])))),
            raid_pressure=max(0.0, min(100.0, float(data.get("rp", 15.0)))),
            sponsor_guild=sg,
            guild_contrib=gc,
            stage_cooldown_h=max(0.0, float(data.get("cd", 0.0))),
            sacked_hours_left=max(0.0, float(data.get("sh", 0.0))),
            occupation_serial=max(1, int(data.get("os", 1))),
            garrison_cleared=bool(data.get("cl", False)),
            siege_serial=max(0, int(data.get("ss", 0))),
            ration_claimed_day=int(data.get("rd", -1)),
        )

    @classmethod
    def seeded_default(cls, site: OutpostSiteSpec, seed: int = 0) -> "OutpostState":
        st = site.default_stage
        sg = site.default_guild if site.default_guild in GUILD_BY_ID else ""
        gc: dict[str, float] = {}
        if sg:
            gc[sg] = 32.0
        jitter = ((_crc(f"init|{seed}|{site.site_id}") % 9) - 4) * 1.25
        base_pr = max(4.0, min(95.0, _DEFAULT_STAGE_PROSPERITY[st] + jitter))
        base_rp = 24.0 if st in ESTABLISHED_OUTPOST_STAGES else 10.0
        return cls(
            site_id=site.site_id,
            stage=st,
            prosperity=round(base_pr, 2),
            raid_pressure=base_rp,
            sponsor_guild=sg,
            guild_contrib=gc,
            stage_cooldown_h=float(4 + (_crc(f"cd|{seed}|{site.site_id}") % 8)),
            occupation_serial=1,
            garrison_cleared=(st not in HOSTILE_OUTPOST_STAGES),
        )


class FrontierOutpostsSim:
    """Hourly zero-GPU director for the 6 roadside frontier outposts."""

    def __init__(self, seed: int | None = None, rng: random.Random | None = None) -> None:
        self._seed: int = 0 if seed is None else int(seed)
        self.rng: random.Random = rng or random.Random(seed)
        self.states: dict[str, OutpostState] = {
            s.site_id: OutpostState.seeded_default(s, self._seed) for s in OUTPOST_SITES
        }
        self._hour_accum: float = 0.0
        self._recent_rumors: list[str] = []

    def state_for(self, site_id: str) -> OutpostState:
        return self.states[site_id]

    def visual_snapshot(self) -> dict[str, tuple[str, str]]:
        """Compact `{site_id: (stage, visual_guild)}` snapshot for `WorldScene` & `WorldData` syncs."""
        return {sid: st.visual_key() for sid, st in self.states.items()}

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
            and ((s.x - x) ** 2 + (s.z - z) ** 2) <= r2
        ]

    def needs_raider_garrison(self, site_id: str) -> bool:
        """True when `site_id` is overrun/sacked and its current occupation garrison has not yet been slain."""
        st = self.states.get(site_id)
        return st is not None and st.stage in HOSTILE_OUTPOST_STAGES and not st.garrison_cleared

    # --- Caravan couplings -----------------------------------------------------------------------------------
    def caravan_risk_multiplier(self, route_id: str) -> float:
        """Scale caravan ambush probability along `route_id` from linked frontier outpost security."""
        mult = 1.0
        for site in OUTPOST_SITES:
            if route_id not in site.caravan_route_ids:
                continue
            st = self.states[site.site_id].stage
            if st == "thriving_post":
                mult *= 0.65
            elif st == "waystation":
                mult *= 0.80
            elif st in HOSTILE_OUTPOST_STAGES:
                mult *= 1.14
        return max(0.50, min(1.25, mult))

    def note_caravan_outcome(self, route_id: str, *, ambushed: bool) -> list[tuple[str, str, int]]:
        """Feed a completed or ambushed Trade Caravan back into linked frontier outposts.

        Returns `[(origin_biome, chronicle_line, importance), ...]`.
        """
        events: list[tuple[str, str, int]] = []
        for site in OUTPOST_SITES:
            if route_id not in site.caravan_route_ids:
                continue
            st = self.states[site.site_id]
            if ambushed:
                st.raid_pressure = min(100.0, st.raid_pressure + 30.0)
                st.prosperity = max(0.0, st.prosperity - 6.0)
            else:
                st.prosperity = min(100.0, st.prosperity + 7.5)
                st.raid_pressure = max(0.0, st.raid_pressure - 8.0)
                st.guild_contrib["wayfarers"] = st.guild_contrib.get("wayfarers", 0.0) + 12.0
        return events

    # --- Player reclamation, bolster & rest actions ----------------------------------------------------------
    def note_player_reclaimed(self, site_id: str) -> str | None:
        """Reclaim an overrun or sacked outpost immediately when the player clears its raider garrison."""
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None or st.stage not in HOSTILE_OUTPOST_STAGES:
            return None
        was_sacked = st.stage == "sacked"
        st.garrison_cleared = True
        st.stage = "bivouac"
        st.prosperity = 36.0
        st.raid_pressure = 8.0
        st.sacked_hours_left = 0.0
        st.stage_cooldown_h = 12.0
        if not was_sacked:
            st.sponsor_guild = ""
        verb = "drove the raiders out of the smoldering ruins at" if was_sacked else "cleared the raider camp at"
        line = f"You {verb} {site.name}, allowing surveyors to pitch a new frontier bivouac."
        self._remember(f"someone cleared the raiders out of {site.name} and raised a fresh bivouac")
        return line

    def can_bolster(self, site_id: str) -> bool:
        st = self.states.get(site_id)
        return st is not None and st.stage in ("bivouac", "waystation") and st.prosperity < 96.0

    def bolster_from_inventory(
        self,
        site_id: str,
        inventory: Any,
        *,
        guilds: Any | None = None,
    ) -> tuple[bool, str, str | None]:
        """Consume `BOLSTER_QTY` raw `ore` or `herbs` from `inventory` to fortify a friendly outpost.

        Returns `(ok, toast_msg, chronicle_line | None)`. Consumes materials for prosperity/deeds/XP
        (zero copper minted -> zero arbitrage loop).
        """
        from core.work_orders import raw_good_of_item

        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None:
            return False, "Unknown frontier post.", None
        if not self.can_bolster(site_id):
            return False, f"{site.name} is already fully fortified.", None

        bag = getattr(inventory, "active_bag", None)
        slots = getattr(bag, "slots", ()) if bag is not None else ()
        matches: dict[str, list[int]] = {"ore": [], "herbs": []}
        counts: dict[str, int] = {"ore": 0, "herbs": 0}
        for idx, item in enumerate(slots):
            good = raw_good_of_item(item)
            if good in ("ore", "herbs"):
                qty = max(0, int(getattr(item, "quantity", 0)))
                if qty > 0:
                    matches[good].append(idx)
                    counts[good] += qty

        chosen_good = ""
        if counts["ore"] >= BOLSTER_QTY and counts["herbs"] >= BOLSTER_QTY:
            chosen_good = "ore" if site.primary_biome in ("dwarven", "badlands", "mesa") else "herbs"
        elif counts["ore"] >= BOLSTER_QTY:
            chosen_good = "ore"
        elif counts["herbs"] >= BOLSTER_QTY:
            chosen_good = "herbs"
        else:
            return False, f"Need {BOLSTER_QTY} raw ore or {BOLSTER_QTY} wild herbs in your pack to bolster {site.name}.", None

        need = BOLSTER_QTY
        for idx in reversed(matches[chosen_good]):
            it = slots[idx]
            if it is None or need <= 0:
                continue
            take = min(need, int(it.quantity))
            it.quantity -= take
            need -= take
            if it.quantity <= 0:
                inventory.remove_slot(idx)

        # Credit the matching trade guild locally so player deliveries help steer sponsorship!
        credit_guild = "ironvein" if chosen_good == "ore" else "greenhand"
        if guilds is not None and hasattr(guilds, "active_champion_guild"):
            champ = guilds.active_champion_guild()
            if champ in GUILD_BY_ID:
                credit_guild = champ if (chosen_good == "ore" and champ in ("ironvein", "deepdelvers")) or (
                    chosen_good == "herbs" and champ == "greenhand"
                ) else credit_guild
        st.guild_contrib[credit_guild] = st.guild_contrib.get(credit_guild, 0.0) + 22.0
        st.prosperity = min(100.0, st.prosperity + BOLSTER_PROSPERITY)
        st.raid_pressure = max(0.0, st.raid_pressure - 14.0)

        chronicle_line: str | None = None
        if st.stage == "bivouac" and st.prosperity >= 55.0:
            st.sponsor_guild = self._pick_sponsor_guild(site, st)
            st.stage = "waystation"
            st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
            gname = GUILD_BY_ID[st.sponsor_guild].name
            chronicle_line = f"With fresh supplies delivered, {gname} raised a timber Waystation at {site.name}!"
            self._remember(f"{gname} just raised a timber Waystation out at {site.name}")
        elif st.stage == "waystation" and st.prosperity >= 85.0:
            st.sponsor_guild = self._pick_sponsor_guild(site, st, incumbent=st.sponsor_guild)
            st.stage = "thriving_post"
            st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
            gname = GUILD_BY_ID[st.sponsor_guild].name
            chronicle_line = f"{site.name} blossomed into a stone-and-timber Thriving Post under {gname}!"
            self._remember(f"{site.name} has grown into a full stone post under {gname}")

        noun = "raw ore" if chosen_good == "ore" else "wild herbs"
        msg = f"Delivered {BOLSTER_QTY} {noun} to bolster {site.name} (Prosperity {int(round(st.prosperity))}%)."
        return True, msg, chronicle_line

    def can_claim_rest(self, site_id: str, calendar_stamp: int) -> bool:
        st = self.states.get(site_id)
        return st is not None and st.stage == "thriving_post" and st.ration_claimed_day != int(calendar_stamp)

    def claim_rest(self, site_id: str, calendar_stamp: int) -> tuple[bool, str]:
        site = OUTPOST_SITE_BY_ID.get(site_id)
        st = self.states.get(site_id)
        if site is None or st is None or st.stage != "thriving_post":
            return False, "Only a Thriving Frontier Post keeps a full hearth table."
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
    ) -> list[tuple[str, str, int]]:
        """Advance frontier outposts in whole in-game hours.

        Returns `[(origin_biome, chronicle_line, importance), ...]`. Never toasts.
        """
        if dt_game_hours <= 0.0:
            return []
        self._hour_accum += float(dt_game_hours)
        steps = min(MAX_STEPS_PER_TICK, int(self._hour_accum))
        if steps <= 0:
            return []
        self._hour_accum = 0.0 if steps >= MAX_STEPS_PER_TICK else self._hour_accum - steps

        hour_end = getattr(calendar, "hour", None)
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
    ) -> list[tuple[str, str, int]]:
        out: list[tuple[str, str, int]] = []

        # Pre-aggregate active virtual explorer effort by biome & guild in one O(N_explorers) pass!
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
            if guilds is not None and hasattr(guilds, "guild_of"):
                gid = guilds.guild_of(ex.handle).guild_id
            else:
                gid = GUILD_SPECS[_crc("guild:" + ex.handle) % len(GUILD_SPECS)].guild_id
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

        for site in OUTPOST_SITES:
            st = self.states[site.site_id]
            st.stage_cooldown_h = max(0.0, st.stage_cooldown_h - 1.0)

            # Decay rolling guild contributions gently (`~46h` half-life) and add new local deeds
            for gid in list(st.guild_contrib.keys()):
                st.guild_contrib[gid] *= 0.985
                if st.guild_contrib[gid] < 0.05:
                    del st.guild_contrib[gid]

            local_eff = 0.0
            for lb in site.linked_biomes:
                local_eff += biome_effort.get(lb, 0.0)
                for gid, geff in biome_guild_effort.get(lb, {}).items():
                    st.guild_contrib[gid] = st.guild_contrib.get(gid, 0.0) + geff * 0.35

            # Normalize local explorer effort relative to expected share (~22 active explorers per corridor)
            norm_push = local_eff / max(8.0, total_exs * 0.078)

            infest = 0.0
            if living_dungeons is not None and hasattr(living_dungeons, "biome_infestation_pressure"):
                infest = max(
                    (float(living_dungeons.biome_infestation_pressure(b)) for b in site.linked_biomes),
                    default=0.0,
                )
            in_storm = any(b in active_storm_biomes for b in site.linked_biomes)

            # 1. Sacked smoldering countdown: either explorer relief reclaims it, or it decays into a Raider Camp
            if st.stage == "sacked":
                st.sacked_hours_left = max(0.0, st.sacked_hours_left - 1.0)
                # Strong local explorer presence can rally a relief party after at least 14h of smoldering
                if st.sacked_hours_left <= (SACKED_DURATION_HOURS - 14.0) and norm_push >= 1.12:
                    roll = (_crc(f"relief|{site.site_id}|{st.occupation_serial}|{int(st.sacked_hours_left)}") % 1000) / 1000.0
                    if roll < 0.085 * norm_push:
                        st.stage = "bivouac"
                        st.prosperity = 34.0
                        st.raid_pressure = 12.0
                        st.sacked_hours_left = 0.0
                        st.garrison_cleared = True
                        st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                        lead_g = self._pick_sponsor_guild(site, st)
                        gname = GUILD_BY_ID[lead_g].name
                        line = f"A relief patrol from {gname} drove the raiders from {site.name} and pitched a recovery bivouac."
                        self._remember(f"{gname} retook the burned post at {site.name}")
                        out.append((site.primary_biome, line, 1))
                        continue
                if st.sacked_hours_left <= 0.0:
                    st.stage = "raider_camp"
                    st.prosperity = 14.0
                    st.sponsor_guild = ""
                    st.stage_cooldown_h = STAGE_COOLDOWN_HOURS * 0.5
                    line = f"Unreclaimed ruins at {site.name} hardened into an entrenched Raider Encampment."
                    self._remember(f"raiders have fortified the old ruins at {site.name}")
                    out.append((site.primary_biome, line, 1))
                continue

            # 2. Prosperity drift: explorer harvest/trade pushes upward; raiders, storms & high-tier upkeep pull back
            upkeep = 0.42 if st.stage == "thriving_post" else (0.24 if st.stage == "waystation" else 0.10)
            raider_drag = max(0.0, raider_ab - 0.82) * 0.62 + infest * 0.35 + (0.28 if in_storm else 0.0)
            champ_boost = 0.12 if (st.sponsor_guild and st.sponsor_guild == champ_guild) else 0.0
            delta_pr = (0.58 * min(1.85, norm_push) + champ_boost) - upkeep - raider_drag
            st.prosperity = max(0.0, min(100.0, st.prosperity + delta_pr))

            # 3. Raid siege pressure on established outposts (`waystation` / `thriving_post`)
            if st.stage in ESTABLISHED_OUTPOST_STAGES:
                site_jitter = ((_crc(f"rp|{site.site_id}|{st.siege_serial}") % 7) - 3) * 0.08
                guard_mit = 0.55 * min(1.5, norm_push) + (0.35 if st.stage == "thriving_post" else 0.0)
                rp_delta = (
                    max(0.15, (raider_ab - 0.72) * 2.35)
                    + infest * 1.85
                    + (1.95 if in_storm else 0.0)
                    + site_jitter
                    - guard_mit
                )
                st.raid_pressure = max(0.0, min(100.0, st.raid_pressure + rp_delta))

                if st.raid_pressure >= 100.0 and st.stage_cooldown_h <= 0.0:
                    st.siege_serial += 1
                    def_score = 0.34 + 0.22 * min(1.5, norm_push) + (0.14 if st.stage == "thriving_post" else 0.0)
                    if in_storm:
                        def_score -= 0.12
                    if raider_ab >= 1.12:
                        def_score -= 0.10
                    roll = (_crc(f"siege|{site.site_id}|{st.siege_serial}") % 1000) / 1000.0
                    gname = GUILD_BY_ID.get(st.sponsor_guild, GUILD_SPECS[0]).name
                    if roll < max(0.18, min(0.76, def_score)):
                        # Siege repelled!
                        st.raid_pressure = 28.0
                        st.prosperity = max(46.0, st.prosperity - 7.0)
                        st.stage_cooldown_h = 14.0
                        line = f"Wardens of {gname} repelled a fierce raider assault at {site.name}!"
                        self._remember(f"wardens of {gname} held {site.name} against a raider attack")
                        out.append((site.primary_biome, line, 1))
                    else:
                        # Outpost sacked overnight!
                        prev_label = "stone post" if st.stage == "thriving_post" else "timber waystation"
                        st.stage = "sacked"
                        st.sacked_hours_left = SACKED_DURATION_HOURS
                        st.prosperity = 22.0
                        st.raid_pressure = 0.0
                        st.occupation_serial += 1
                        st.garrison_cleared = False
                        st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                        weather_tail = " under cover of storm" if in_storm else ""
                        line = (
                            f"Raiders overran {site.name}{weather_tail}, leaving {gname}'s {prev_label} smoldering!"
                        )
                        self._remember(f"raiders torched {site.name}{weather_tail} — smoke is still rising")
                        out.append((site.primary_biome, line, 2))
                    continue
            else:
                st.raid_pressure = max(0.0, st.raid_pressure - 0.6)

            # 4. Organic stage promotions & peaceful demotions (gated by `stage_cooldown_h`)
            if st.stage_cooldown_h > 0.0:
                continue

            if st.stage == "raider_camp" and st.prosperity >= 26.0:
                st.stage = "bivouac"
                st.garrison_cleared = True
                st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                lead_g = self._pick_sponsor_guild(site, st)
                gname = GUILD_BY_ID[lead_g].name
                line = f"Scouts backed by {gname} cleared {site.name} and pitched a Surveyor's Bivouac."
                self._remember(f"scouts cleared {site.name} and pitched survey tents along the road")
                out.append((site.primary_biome, line, 1))
            elif st.stage == "bivouac":
                if st.prosperity >= 55.0:
                    st.sponsor_guild = self._pick_sponsor_guild(site, st)
                    st.stage = "waystation"
                    st.raid_pressure = 22.0
                    st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                    gname = GUILD_BY_ID[st.sponsor_guild].name
                    line = f"{gname.capitalize()} raised a fortified Guild Waystation at {site.name}!"
                    self._remember(f"{gname} raised a timber Waystation with their banners at {site.name}")
                    out.append((site.primary_biome, line, 2))
                elif st.prosperity < 15.0:
                    st.stage = "raider_camp"
                    st.sponsor_guild = ""
                    st.occupation_serial += 1
                    st.garrison_cleared = False
                    st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                    line = f"Raiders crept back into {site.name} after the lightly held bivouac was abandoned."
                    self._remember(f"raiders drove off the surveyors at {site.name}")
                    out.append((site.primary_biome, line, 1))
            elif st.stage == "waystation":
                if st.prosperity >= 85.0:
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
                elif st.prosperity < 40.0:
                    st.stage = "bivouac"
                    st.sponsor_guild = ""
                    st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                    line = f"Thin road traffic forced the wardens at {site.name} to scale back to a simple bivouac."
                    self._remember(f"{site.name} scaled back to a surveyor camp after traffic thinned")
                    out.append((site.primary_biome, line, 1))
            elif st.stage == "thriving_post" and st.prosperity < 70.0:
                st.stage = "waystation"
                st.stage_cooldown_h = STAGE_COOLDOWN_HOURS
                gname = GUILD_BY_ID.get(st.sponsor_guild, GUILD_SPECS[0]).name
                line = f"Lean trade along {site.name} trimmed {gname}'s post back to a timber Waystation."
                out.append((site.primary_biome, line, 1))

        return out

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
        if self._recent_rumors and r.random() < 0.58:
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
        pretty = STAGE_PRETTY.get(st.stage, st.stage)
        if st.stage in ("waystation", "thriving_post") and st.sponsor_guild in GUILD_BY_ID:
            gname = GUILD_BY_ID[st.sponsor_guild].name
            return f"{site.name} — {pretty} ({gname}, {int(round(st.prosperity))}% Prosperity)"
        if st.stage == "sacked":
            gname = GUILD_BY_ID[st.sponsor_guild].name if st.sponsor_guild in GUILD_BY_ID else "frontier"
            return f"{site.name} — {pretty} ({gname} ruins, {max(1, int(round(st.sacked_hours_left)))}h left to reclaim)"
        if st.stage == "bivouac":
            return f"{site.name} — {pretty} ({int(round(st.prosperity))}% toward Waystation)"
        return f"{site.name} — {pretty} (Overrun)"

    def to_dict(self) -> dict[str, Any]:
        return {
            "accum": round(self._hour_accum, 3),
            "sites": {sid: st.to_dict() for sid, st in self.states.items()},
            "rumors": list(self._recent_rumors[-8:]),
        }

    def load_dict(self, data: Any) -> None:
        self.states = {s.site_id: OutpostState.seeded_default(s, self._seed) for s in OUTPOST_SITES}
        self._hour_accum = 0.0
        self._recent_rumors = []
        if not isinstance(data, dict):
            return
        try:
            self._hour_accum = max(0.0, float(data.get("accum", 0.0)))
        except (TypeError, ValueError):
            self._hour_accum = 0.0
        raw_sites = data.get("sites")
        if isinstance(raw_sites, dict):
            for site in OUTPOST_SITES:
                if site.site_id in raw_sites:
                    self.states[site.site_id] = OutpostState.from_dict(site, raw_sites[site.site_id])
        raw_r = data.get("rumors")
        if isinstance(raw_r, list):
            self._recent_rumors = [str(x) for x in raw_r][-8:]
