"""Reachability audit: everything a player is meant to use can be walked to from the zone entrance.

Zones, spawns and prompt tests are discovered from the live world data, so new content is covered automatically:
  * monster / npc / ore / herb   spawn or node has a reachable standing spot within interaction range.
  * embedded                     nothing hostile spawns buried inside a solid collider.
  * sight                        every monster and chest can be struck: some spot in range has a clear line.
  * prompt                       every `is_near_*` test on a zone fires from at least one reachable spot.
  * door / interactive           every tomb doorway and prop, across several generated delves per theme.
"""
from __future__ import annotations

import inspect
import math
import sys

if __package__ in (None, ""):
    import pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.qa.common import Finding, main_for
from tools.qa.zones import Reach, Zone, cinder_cities, dungeon_themes, interiors, overworld, tomb_rooms

from assets.combat.controller import CombatController, has_line_of_sight

AUDIT = "reach"
MONSTER_RANGE = 2.6
NODE_RANGE = 2.6
NPC_RANGE = 2.8


def _pos(thing):
    """`(x, z)` of a spawn, node or NPC, however it stores them."""
    if hasattr(thing, "x"):
        return float(thing.x), float(thing.z)
    pos = getattr(thing, "pos", None) or getattr(thing, "position", None)
    if pos is None:
        return None
    return float(pos[0]), float(pos[-1])


def _label(thing) -> str:
    for attr in ("npc_id", "species_id", "deposit_type", "species", "herb_id", "kind", "id"):
        value = getattr(thing, attr, None)
        if isinstance(value, str) and value:
            return value
    return type(thing).__name__


def _things(zone: Zone):
    data = zone.data
    for monster in getattr(data, "monsters", None) or getattr(getattr(data, "spec", None), "monsters", ()) or ():
        yield "monster", monster, MONSTER_RANGE
    for attr in ("npcs", "overworld_npcs"):
        for npc in getattr(data, attr, ()) or ():
            yield "npc", npc, NPC_RANGE
    for attr, kind in (("ore_deposits", "ore"), ("herb_nodes", "herb")):
        for node in getattr(data, attr, ()) or ():
            yield kind, node, NODE_RANGE + 0.82 * float(getattr(node, "scale", 1.0)) - 0.82


# Prompts that depend on state: something placed during play, the other floor of the Bell Shrine, or a castle without wings
# (`castle_grown` covers its garden door).
RUNTIME_PROMPTS = {"overworld/is_near_campfire", "bell_shrine/is_near_fane_entrance", "bell_shrine_lower/is_near_exit",
                   "castle/is_near_garden_door"}


def _offers_npc(data, reach: Reach, npc) -> bool:
    """True when the zone's own NPC finder returns `npc` from some reachable spot; None-safe across signatures."""
    finder = getattr(data, "find_nearby_npc", None)
    pos = _pos(npc)
    if finder is None or pos is None:
        return False
    order = [p for p in inspect.signature(finder).parameters if p != "radius"]
    for x, y, z in reach.points:
        if (x - pos[0]) ** 2 + (z - pos[1]) ** 2 > 25.0:
            continue
        have = {"px": x, "x": x, "py": y, "pz": z, "z": z}
        if finder(*(have[p] for p in order)) is npc:
            return True
    return False


def _can_strike(zone: Zone, reach: Reach, pos) -> bool:
    """True when some reachable spot in weapon range also has a clear line to `pos`."""
    for x, _y, z in reach.points:
        if (x - pos[0]) ** 2 + (z - pos[1]) ** 2 <= MONSTER_RANGE ** 2 and has_line_of_sight(zone.data, x, z, *pos):
            return True
    return False


def _mobility_reaches(zone: Zone, reach: Reach, pos, target_y: float, radius: float) -> bool:
    """True when Leap or Blink from some walkable spot in `reach` lands within `radius` of `pos` (at `target_y`)."""
    r2 = radius * radius
    for x, y, z in reach.points:
        d = math.hypot(pos[0] - x, pos[1] - z)
        if d > 10.5 or d < 0.5:
            continue
        facing = math.degrees(math.atan2(pos[0] - x, pos[1] - z))
        for is_leap, spell_reach in ((True, 10.0), (False, 7.0)):
            lx, lz = CombatController._travel_destination(zone.data, x, y, z, facing, spell_reach, is_leap)
            if (lx - pos[0]) ** 2 + (lz - pos[1]) ** 2 <= r2:
                ly, _ = zone.data.sample_ground(lx, lz)
                if abs(ly - target_y) <= 0.72:
                    return True
    return False


def _is_mobility_isolated(zone: Zone, pos, target_y: float) -> bool:
    """True when `pos` sits on an intentional Leap high ledge or inside a closed Blink iron-grate alcove."""
    iso = getattr(zone.data, "is_isolated_location", None)
    if iso is None:
        return False
    return bool(iso(pos[0], pos[1], target_y, 0.0, 0.0, 0.0))


def check_zone(zone: Zone, reach: Reach, prefix: str) -> list[Finding]:
    out: list[Finding] = []
    counts: dict[str, int] = {}
    for kind, thing, radius in _things(zone):
        pos = _pos(thing)
        if pos is None:
            continue
        label = f"{prefix}/{_label(thing)}"
        my = float(getattr(thing, "y", 0.0))
        if kind == "monster" and _is_mobility_isolated(zone, pos, my):
            if not _mobility_reaches(zone, reach, pos, my, radius):
                counts[f"{kind}|{label}"] = counts.get(f"{kind}|{label}", 0) + 1
            elif not getattr(thing, "floats", False):
                rx, rz = zone.resolve(pos[0], pos[1], my)
                if math.hypot(rx - pos[0], rz - pos[1]) > 0.75:
                    counts[f"embedded|{label}"] = counts.get(f"embedded|{label}", 0) + 1
            continue
        # Stationary perches (wall sconces, rafters) are fought from below, so height is ignored for monsters.
        y = None if kind == "monster" else getattr(thing, "y", None)
        if not (reach.near(pos[0], pos[1], radius, y) or (kind == "npc" and _offers_npc(zone.data, reach, thing))):
            counts[f"{kind}|{label}"] = counts.get(f"{kind}|{label}", 0) + 1
        elif kind == "monster" and not _can_strike(zone, reach, pos):
            counts[f"sight|{label}"] = counts.get(f"sight|{label}", 0) + 1
        if kind == "monster" and not getattr(thing, "floats", False):
            rx, rz = zone.resolve(pos[0], pos[1], float(getattr(thing, "y", 0.0)))
            if math.hypot(rx - pos[0], rz - pos[1]) > 0.75:
                counts[f"embedded|{label}"] = counts.get(f"embedded|{label}", 0) + 1
    for key, n in counts.items():
        code, label = key.split("|", 1)
        what = {"embedded": "inside a collider", "sight": "walled off from every blow"}.get(code, "unreachable")
        out.append(Finding(AUDIT, code, label, f"{n} {what}"))
    for name, method in inspect.getmembers(zone.data, inspect.ismethod):
        if not name.startswith("is_near_") or prefix.startswith("tomb"):
            continue
        params = [p for p in inspect.signature(method).parameters.values() if p.default is inspect.Parameter.empty]
        if len(params) != 2 or f"{prefix}/{name}" in RUNTIME_PROMPTS:
            continue
        if not any(method(x, z) for x, _y, z in reach.points):
            out.append(Finding(AUDIT, "prompt", f"{prefix}/{name}", "never true from a reachable spot"))
    return out


def check_tombs(seeds) -> list[Finding]:
    found: dict[str, Finding] = {}
    for theme in dungeon_themes():
        for seed in seeds:
            for _dungeon, zone in tomb_rooms(theme, seed):
                reach = Reach(zone)
                spec = zone.data.spec
                prefix = f"tomb:{theme}"
                results = check_zone(zone, reach, prefix)
                for direction in spec.doors:
                    dx, dz = spec.door_world_pos(direction)
                    if not reach.near(dx, dz, 2.4):
                        results.append(Finding(AUDIT, "door", f"{prefix}/{direction}", f"cut off in {zone.name}"))
                for prop in getattr(spec, "interactives", ()):
                    if prop.kind == "grate_latch":
                        if not _mobility_reaches(zone, reach, (prop.x, prop.z), 0.0, 2.4):
                            results.append(Finding(AUDIT, "interactive", f"{prefix}/{prop.kind}", f"in {zone.name}"))
                    elif not reach.near(prop.x, prop.z, 2.4):
                        results.append(Finding(AUDIT, "interactive", f"{prefix}/{prop.kind}", f"in {zone.name}"))
                for finding in results:
                    found.setdefault(finding.key, Finding(finding.audit, finding.code, finding.subject,
                                                          f"{finding.detail} (first seen {zone.name})"))
    return list(found.values())


def run(quick: bool = False) -> list[Finding]:
    out: list[Finding] = []
    for zone in [*interiors(), *cinder_cities()]:
        out += check_zone(zone, Reach(zone), zone.name)
    zone = overworld()
    out += check_zone(zone, Reach(zone), "overworld")
    out += check_tombs((7,) if quick else (7, 11, 23, 101, 977))
    return out


if __name__ == "__main__":
    sys.exit(main_for(AUDIT, run))
