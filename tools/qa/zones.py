"""Every walkable zone, built from the engine-agnostic world data, plus a flood fill over its collision maps."""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable

from tools.qa import common  # noqa: F401  (puts the repo root on sys.path)

from core.cinder_wards import CULTISTS, FLAGELLANTS, HOME_SEAT, SCAVENGERS, WARDS, WardSnapshot
from core.interactions import DUNGEON_EXIT_BIOME_LABELS
from world.auction_hall_data import HALL_ENTRY_SPAWN as AUCTION_SPAWN, AuctionHallWorldData
from world.bell_shrine_data import BellShrineWorldData
from world.castle_data import CastleWorldData
from world.cinder_city_data import CITY_ENTRY_SPAWN, CinderCityWorldData
from world.cinder_marks_data import INFIRMARY_POS, camp_colliders
from world.fortress_data import FortressWorldData
from world.library_data import LibraryWorldData
from core.crown_seat import WING_SPECS
from core.frontier_outposts_site import OUTPOST_SITES
from world.overworld_data import FAST_TRAVEL_SPOTS, VOYAGE_SPOTS, WorldData
from world.shop_hall_data import ShopHallWorldData
from world.shop_sites import SHOP_SITES
from world.tavern_data import TAVERN_ENTRY_SPAWN, TavernWorldData
from world.temple_data import TempleWorldData
from world.tomb_dungeon import TombDungeon, TombRoomWorldData

SEED = 7


@dataclass
class Zone:
    name: str
    data: Any
    start: tuple[float, float, float]                     # (x, z, y)
    resolve: Callable[[float, float, float], tuple]       # (x, z, y) -> (x, z)
    ground: Callable[[float, float, float], float]        # (x, z, y) -> y
    step: float = 0.35
    also_from: tuple = ()  # further entrances, as (x, z, y): places reached without walking


def _interior(name: str, data: Any, spawn) -> Zone:
    for door in getattr(data, "doors", ()) or ():
        if hasattr(door, "is_open"):
            door.is_open = True  # closed room doors open on use, so they never cut anything off
    if hasattr(type(data), "resolve_collisions_3d"):
        resolve = lambda x, z, y: data.resolve_collisions_3d(x, z, y)  # noqa: E731
    else:
        def resolve(x, z, y):
            try:
                return data.resolve_collisions(x, z, y=y)
            except TypeError:
                return data.resolve_collisions(x, z)
    if hasattr(type(data), "sample_ground_3d"):
        ground = lambda x, z, y: data.sample_ground_3d(x, z, y)[0]  # noqa: E731
    else:
        def ground(x, z, y):
            try:
                return data.sample_ground(x, z, y)[0]
            except TypeError:
                return data.sample_ground(x, z)[0]
    return Zone(name, data, (spawn[0], spawn[1], 0.0), resolve, ground)


def _grown_castle() -> CastleWorldData:
    """Crownwatch Castle with every wing at work and every envoy at court (`core/crown_seat.py`)."""
    data = CastleWorldData()
    data.apply_seat({w.wing_id: "working" for w in WING_SPECS}, {s.site_id: (s.name, (200, 200, 200)) for s in OUTPOST_SITES}, "", terrace=True)
    return data


def interiors() -> list[Zone]:
    out = [
        _interior("tavern", TavernWorldData(seed=SEED), TAVERN_ENTRY_SPAWN),
        _interior("auction_hall", AuctionHallWorldData(), AUCTION_SPAWN),
    ]
    for name, data in (("library", LibraryWorldData()), ("temple", TempleWorldData()),
                       ("fortress", FortressWorldData()), ("bell_shrine", BellShrineWorldData()),
                       ("castle", CastleWorldData()), ("castle_grown", _grown_castle())):
        out.append(_interior(name, data, data.exit_pos))
    shrine = BellShrineWorldData()
    shrine.level = "lower"  # the belfry floor reached by the elevator
    out.append(_interior("bell_shrine_lower", shrine, (0.0, 0.0, 0.0)))
    from assets.npcs.townsfolk import make_shop_keepers

    keepers = make_shop_keepers()
    for site in SHOP_SITES:
        data = ShopHallWorldData(site, keepers[site.key])
        out.append(_interior(site.zone_id, data, data.exit_pos))
    return out


def cinder_cities() -> list[Zone]:
    """Old Cinderstead at each comet tide, each time under another ruler, with wyrd_gideon in and the gate raised."""
    out = []
    for tide, level, fac in (("slack", 0.5, FLAGELLANTS), ("low", 0.0, SCAVENGERS), ("high", 1.0, CULTISTS)):
        data = CinderCityWorldData()
        data.configure(WardSnapshot(holders={w: fac for w in WARDS}, champions=dict(HOME_SEAT), lord=fac, reign=1,
                                    tide=tide, tide_level=level, tide_serial=1, gideon=("tanners_row", "camp"),
                                    gideon_serial=1, infestation=2))
        data.south_gate_open = True
        out.append(_interior(f"cinder_city_{tide}", data, CITY_ENTRY_SPAWN))
    return out


def overworld() -> Zone:
    data = WorldData(seed=SEED)
    for x, z, r in camp_colliders(3):  # the Cinderstead Outskirts at their largest, infirmary and all
        data.add_collider(x, z, r)
    data.cinder_infirmary = lambda x, z: math.hypot(x - INFIRMARY_POS[0], z - INFIRMARY_POS[1]) <= 2.4
    data.set_castle((3, False, tuple((s.site_id, (200, 200, 200)) for s in OUTPOST_SITES), True, True), True)  # walls and garden
    gx, gz, _facing = data.royal_garden_entry()
    tx, tz, _facing = data.castle_terrace_entry()         # reached through the castle's tavern, one floor up
    spot = next(iter(FAST_TRAVEL_SPOTS.values()))
    ashore = VOYAGE_SPOTS["farshore"]
    return Zone("overworld", data, (spot.x, spot.z, 0.0), data.resolve_collisions_3d,
                lambda x, z, y: data.sample_ground(x, z)[0], step=0.6,
                also_from=((ashore.x, ashore.z, 0.0), (gx, gz, 0.0), (tx, tz, 0.0)))


def dungeon_themes() -> list[str]:
    return sorted(DUNGEON_EXIT_BIOME_LABELS)


def tomb_rooms(theme: str, seed: int):
    """`(dungeon, Zone)` for every room of one generated delve, entered through its first door."""
    dungeon = TombDungeon.generate(seed=seed, theme=theme)
    rooms = dungeon.rooms.values() if isinstance(dungeon.rooms, dict) else dungeon.rooms
    for spec in rooms:
        data = TombRoomWorldData(spec)
        direction = "S" if "S" in spec.doors else next(iter(spec.doors))
        dx, dz = spec.door_world_pos(direction)
        start = data.resolve_collisions(dx * 0.86, dz * 0.86)
        yield dungeon, Zone(f"{theme}#{seed}/room{spec.room_id}", data, (start[0], start[1], 0.0),
                            lambda x, z, y, d=data: d.resolve_collisions(x, z),
                            lambda x, z, y, d=data: d.sample_ground(x, z)[0])


class Reach:
    """Every standing point reachable from a zone's entrance."""

    def __init__(self, zone: Zone, limit: int = 2_000_000) -> None:
        step = self.step = zone.step
        sx, sz, sy = zone.start
        sy = zone.ground(sx, sz, sy)
        self.points: list[tuple[float, float, float]] = [(sx, sy, sz)]
        self.cells: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
        self.cells.setdefault((round(sx / step), round(sz / step)), []).append(self.points[0])
        seen = {(round(sx / step), round(sz / step), round(sy))}
        queue = deque([(sx, sz, sy)])
        for ax, az, ay in zone.also_from:
            ay = zone.ground(ax, az, ay)
            self.points.append((ax, ay, az))
            self.cells.setdefault((round(ax / step), round(az / step)), []).append(self.points[-1])
            seen.add((round(ax / step), round(az / step), round(ay)))
            queue.append((ax, az, ay))
        moves = ((step, 0), (-step, 0), (0, step), (0, -step), (step, step), (-step, -step), (step, -step), (-step, step))
        while queue and len(self.points) < limit:
            x, z, y = queue.popleft()
            for dx, dz in moves:
                nx, nz = x + dx, z + dz
                gx, gz = round(nx / step), round(nz / step)
                # Flat ground: a column already visited at this height needs no collision query.
                if (gx, gz, round(y)) in seen:
                    continue
                rx, rz = zone.resolve(nx, nz, y)
                if abs(rx - nx) > 0.12 or abs(rz - nz) > 0.12:
                    continue
                ny = zone.ground(nx, nz, y)
                key = (gx, gz, round(ny))
                if key in seen:
                    continue
                seen.add(key)
                point = (nx, ny, nz)
                self.points.append(point)
                self.cells.setdefault((gx, gz), []).append(point)
                queue.append((nx, nz, ny))

    def points_within(self, x: float, z: float, radius: float):
        """Yield reachable `(px, py, pz)` points within `radius` of `(x, z)` using the spatial grid."""
        span = int(math.ceil(radius / self.step)) + 1
        cx, cz = round(x / self.step), round(z / self.step)
        r2 = radius * radius
        for ix in range(cx - span, cx + span + 1):
            for iz in range(cz - span, cz + span + 1):
                for px, py, pz in self.cells.get((ix, iz), ()):
                    if (px - x) ** 2 + (pz - z) ** 2 <= r2:
                        yield px, py, pz

    def near(self, x: float, z: float, radius: float, y: float | None = None) -> bool:
        for _px, py, _pz in self.points_within(x, z, radius):
            if y is None or abs(py - y) <= 2.0:
                return True
        return False
