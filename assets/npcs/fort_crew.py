"""The visible crew of the player's nearest fort: workers walk out to the grove, quarry or herb bed, gather, carry it back
and hammer at the building site.

Pure show: the goods are counted by `FortHoldings.work_hour`, and nothing here is saved. The rigs live in
`MMOSimulator.crew` (never `players` or `troops`), so chat, careers, roaming and skirmishes never see them. They stay
indoors at night and while raiders are at the gate.
"""
from __future__ import annotations

import math
import zlib
from typing import Any

from core.fort_works import CREW_NODE_HALF, CREW_NODE_LOCALS, plot_place
from core.frontier_outposts_site import (
    ALL_OUTPOST_SITES, FRIENDLY_OUTPOST_STAGES, OutpostSiteSpec, local_to_world,
)
from core.steering import face_detour, nav_of, steer_step

MAX_RIGS: int = 4
SHOW_RANGE: float = 70.0
HIDE_RANGE: float = 90.0
WORK_HOURS: tuple[float, float] = (6.0, 20.0)
_SPEED = 2.0
_LEG_TIMEOUT_S = 40.0
_DOOR = (0.0, -1.6)                  # local spot in the yard where workers come and go
_NAMES = ("Alder", "Bess", "Colm", "Dorrit", "Eamon", "Freda", "Garrick", "Hesper", "Ingram", "Joss", "Keziah", "Lorcan")
CREW_NODE_BY_WORKER = dict(zip(("woodcutter", "miner", "herbalist"), CREW_NODE_LOCALS))
_AXE = (("weapon", "tundra_gothic_axe"),)


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8"))


class FortCrew:
    def __init__(self, sim: Any, world: Any) -> None:
        self.sim, self.world = sim, world
        self.site: OutpostSiteSpec | None = None
        self._jobs: dict[int, dict[str, Any]] = {}
        self._roster: tuple[str, ...] = ()

    # --- who is out ---------------------------------------------------------------------------------------------
    def clear(self) -> None:
        self.sim.crew.clear()
        self._jobs.clear()
        self.site, self._roster = None, ()

    def _pick_site(self, fo: Any, px: float, pz: float) -> OutpostSiteSpec | None:
        best, best_d = None, SHOW_RANGE
        for site in ALL_OUTPOST_SITES:
            h, st = fo.holdings.get(site.site_id), fo.states[site.site_id]
            if h is None or h.total_workers <= 0 or st.skirmish is not None or st.stage not in FRIENDLY_OUTPOST_STAGES:
                continue
            d = math.hypot(site.x - px, site.z - pz)
            if d <= (HIDE_RANGE if self.site is site else best_d) and (best is None or d < best_d):
                best, best_d = site, d
        return best

    def update(self, dt: float, fo: Any, px: float, pz: float, hour: float) -> None:
        site = self._pick_site(fo, px, pz)
        if site is None:
            if self._roster or self.sim.crew:
                self.clear()
            return
        h = fo.holdings.get(site.site_id)
        counts = {u: h.worker_count(u) for u in CREW_NODE_BY_WORKER}
        roster: list[str] = []
        while len(roster) < MAX_RIGS and any(counts.values()):      # one of each trade first
            for u in counts:
                if counts[u] > 0 and len(roster) < MAX_RIGS:
                    counts[u] -= 1
                    roster.append(u)
        day = WORK_HOURS[0] <= hour < WORK_HOURS[1]
        if site is not self.site or tuple(roster) != self._roster:
            self.clear()
            self.site, self._roster = site, tuple(roster)
            if day:
                for i, unit in enumerate(roster):
                    self._spawn(site, unit, i, midway=True)
        elif day and not self.sim.crew:
            for i, unit in enumerate(roster):
                self._spawn(site, unit, i, midway=False)
        dt = min(dt, 0.05)
        project = next((p for p in h.plots() if p[1] == h.project), None)
        for sp in list(self.sim.crew):
            self._step(sp, self._jobs[id(sp)], site, project, day, dt)

    def _spawn(self, site: OutpostSiteSpec, unit: str, idx: int, *, midway: bool) -> None:
        from assets.npcs.explorer_gear import build_troop_gear
        from assets.npcs.mmo_sim import SimulatedPlayer, WandererProfile
        from core.fort_garrison import WORKER_BY_ID

        spec = WORKER_BY_ID[unit]
        seed = _crc(f"crew|{site.site_id}|{unit}|{idx}")
        lx, lz = _DOOR
        if midway and idx % 2 == 0:                                 # some are already out at work
            nx, nz = CREW_NODE_BY_WORKER[unit]
            lx, lz = nx * 0.82, nz - CREW_NODE_HALF - 1.2
        x, z = self.world.resolve_collisions(*local_to_world(site, lx + 0.7 * (idx - 1.5), lz), player_radius=0.35)
        y, _wet = self.world.sample_ground(x, z)
        handle = f"{_NAMES[(seed + idx) % len(_NAMES)]} the {spec.name}"
        prof = WandererProfile(
            handle=handle, home_biome=site.primary_biome, fishing_level=1, cloak_rgb=spec.icon_rgb, scarf_rgb=spec.accent_rgb,
            pack_rgb=(112, 84, 54), hat_rgb=spec.accent_rgb, role="camper", waypoints=((x, z),),
            gender="female" if seed % 2 else "male", pants_rgb=(74, 60, 48),
            hat_style="wide_brim" if unit == "herbalist" else "bandana", outfit_style="vest",
            pack_style={"miner": "mining_pack", "herbalist": "herb_basket"}.get(unit, "rucksack"),
        )
        gear = build_troop_gear("crew_woodcutter", "fighter", _AXE) if unit == "woodcutter" else None
        sp = SimulatedPlayer(profile=prof, gear=gear, x=x, y=y, z=z, ground_y=y, facing_deg=site.rot_deg + 180.0, state="idle")
        self.sim.crew.append(sp)
        self._jobs[id(sp)] = {"unit": unit, "idx": idx, "leg": "out", "left": 0.0, "clock": 0.4 * idx, "rounds": 0}

    # --- the round: out -> gather -> back -> build ----------------------------------------------------------------
    def _spot(self, site: OutpostSiteSpec, job: dict[str, Any], project: tuple | None) -> tuple[tuple[float, float], tuple[float, float]]:
        """`(where to stand, what to face)` in world space for the current leg."""
        idx = job["idx"]
        if job["leg"] in ("out", "gather"):
            nx, nz = CREW_NODE_BY_WORKER[job["unit"]]
            stand, face = (nx + (-0.55 if idx % 2 else 0.55), nz - CREW_NODE_HALF - 0.55), (nx, nz)
        elif job["leg"] != "home" and project is not None:
            (bx, bz), (_hx, hz) = plot_place(project[0])
            stand, face = (bx - 0.6 + 0.4 * idx, bz - hz - 0.50), (bx, bz)
        else:
            stand, face = (_DOOR[0] + 0.7 * (idx - 1.5), _DOOR[1]), (0.0, 0.0)
        return local_to_world(site, *stand), local_to_world(site, *face)

    def _step(self, sp: Any, job: dict[str, Any], site: OutpostSiteSpec, project: tuple | None, day: bool, dt: float) -> None:
        if not day and job["leg"] != "home":
            job["leg"], job["clock"] = "home", 0.0
        sp.fight_swing = sp.outpost_hold = False
        job["clock"] += dt
        stand, face = self._spot(site, job, project)
        if job["leg"] in ("gather", "build"):
            job["left"] -= dt
            sp.facing_deg = math.degrees(math.atan2(face[0] - sp.x, face[1] - sp.z))
            sp.speed_ratio = 0.0
            sp.walk_phase += dt * (3.2 if job["unit"] == "herbalist" else 6.0)
            if job["unit"] == "woodcutter":                         # the axe arm chops (the skirmish swing)
                sp.state, sp.fight_swing, sp.outpost_hold = "idle", True, True
            elif job["unit"] == "herbalist" and job["leg"] == "gather":
                sp.state = "herb_gather"
            else:
                sp.state = "mine_swing"
            if job["left"] <= 0.0:
                job["leg"], job["clock"] = ("back" if job["leg"] == "gather" else "out"), 0.0
            return
        if self._walk(sp, stand, dt) or job["clock"] > _LEG_TIMEOUT_S:
            job["rounds"] += 1
            leg = job["leg"]
            if leg == "home":
                self.sim.crew.remove(sp)
                self._jobs.pop(id(sp), None)
                return
            if math.dist((sp.x, sp.z), stand) > 2.5:                # boxed in on the way: turn round instead
                job["leg"], job["clock"] = ("back" if leg == "out" else "out"), 0.0
                return
            spread = _crc(f"{sp.profile.handle}|{job['rounds']}") % 5
            job["left"] = (9.0 if leg == "out" else 6.0 if project is not None else 1.5) + spread
            job["leg"], job["clock"] = ("gather" if leg == "out" else "build" if project is not None else "out"), 0.0

    def _walk(self, sp: Any, goal: tuple[float, float], dt: float) -> bool:
        """One step toward `goal`, through the gates and round obstacles. True on arrival."""
        if math.dist((sp.x, sp.z), goal) <= 0.45:
            sp.state, sp.speed_ratio = "idle", 0.0
            return True
        vx, vz = self.world.fort_waypoint(sp.x, sp.z, *goal)
        dx, dz = vx - sp.x, vz - sp.z
        d = max(1e-3, math.hypot(dx, dz))
        step = min(d, _SPEED * dt)
        nx, nz = steer_step(sp, self.world, sp.x + dx / d * step, sp.z + dz / d * step, dt, 0.35)
        nav = nav_of(sp)
        if nav.rest_s > 0.0:
            nav.rest_s, nav.fails, nav.side = 0.0, 0, 0
        gy, wet = self.world.sample_ground(nx, nz)
        if not wet:
            sp.x, sp.z = nx, nz
            sp.y = sp.ground_y = gy
        sp.facing_deg = math.degrees(math.atan2(dx, dz))
        face_detour(sp)
        sp.state = "walk"
        sp.speed_ratio = 0.52 * nav.pace
        sp.walk_phase += dt * (2.5 + _SPEED * 1.9)
        return False
