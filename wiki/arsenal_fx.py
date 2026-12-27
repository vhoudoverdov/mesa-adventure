"""Bespoke Spells-tab scenes for the elemental and support spells: a real target plus that spell's own effect.

A scene is `{spell_id: (kind, target species)}`. Offensive spells pick a monster suited to the element, friendly
spells show allies. Moving parts carry an `an` block that the single `anim` animator in `app.js` plays:
`cycle` seconds, visible `win` (start, end fractions), `from`/`to` with `arc` height, `s0`->`s1` scale,
`rise`, `bob`, `spin`, `flick`, `fade` opacity range.
"""
from __future__ import annotations

import copy
import math
from typing import Any

# spell id -> (effect kind, showcased species)
SCENES: dict[str, tuple[str, str]] = {
    "apprentice_ember_bolt": ("bolt_fire", "yeti"),
    "adept_fireball": ("burst_fire", "snow_wolf"),
    "archmage_flame_field": ("field_fire", "zombie"),
    "wizard_flame_wall": ("wall_fire", "ogre"),
    "apprentice_ice_shard": ("bolt_frost", "brimstone_imp"),
    "adept_frost_burst": ("burst_frost", "red_salamander"),
    "archmage_frost_field": ("field_frost", "cinder_flagellant"),
    "wizard_ice_wall": ("wall_frost", "orc"),
    "apprentice_stone_shard": ("bolt_earth", "crab"),
    "adept_boulder": ("burst_earth", "skeleton"),
    "archmage_quake": ("field_earth", "goblin"),
    "wizard_spike_wall": ("wall_earth", "barnacled_hulk"),
    "apprentice_shadow_bolt": ("bolt_shadow", "goblin"),
    "adept_shadow_burst": ("burst_shadow", "forestman"),
    "archmage_umbral_field": ("field_shadow", "pirate"),
    "wizard_shadow_wall": ("wall_shadow", "ogre_mage"),
    "adept_arcane_burst": ("burst_arcane", "orc"),
    "archmage_arcane_field": ("field_arcane", "bear"),
    "wizard_arcane_wall": ("shield", "mage"),
    "adept_life_drain": ("drain", "orc"),
    "adept_heal": ("heal", "crownwatch_guard"),
    "archmage_heal": ("big_heal", "merc_barbarian"),
    "adept_healing_circle": ("circle", "crownwatch_guard"),
    "archmage_chain_heal": ("chain", "crownwatch_guard"),
    "adept_barrier": ("barrier", "crownwatch_guard"),
    "archmage_barrier": ("big_barrier", "merc_barbarian"),
    "adept_stoneskin": ("stoneskin", "crownwatch_guard"),
    "adept_blink": ("blink", "merc_rogue"),
    "adept_leap": ("leap", "merc_rogue"),
    "apprentice_water_walking": ("water", "crownwatch_guard"),
    "adept_invisibility": ("invisible", "merc_rogue"),
    "apprentice_detect": ("detect", "loot_chest"),
    "adept_morph_cheetah": ("morph_cheetah", "crownwatch_guard"),
    "adept_morph_werebear": ("morph_werebear", "crownwatch_guard"),
    **{f"{rank}_ward_{el}": (f"ward_{el}", "crownwatch_guard")
       for rank in ("apprentice", "adept", "archmage") for el in ("lightning", "nature", "holy")},
}
_HOSTILE = ("bolt_", "burst_", "field_", "wall_", "drain", "shield")


def _rgba(rgb, alpha=0.92) -> list[float]:
    return [round(rgb[0] / 255.0, 3), round(rgb[1] / 255.0, 3), round(rgb[2] / 255.0, 3), alpha]


def _cube(p, s, c, r=(0, 0, 0), an=None, phase=0.0, mesh="cube") -> dict[str, Any]:
    p = (an or {}).get("from", p)  # rest where the flight starts, so the camera frames the path
    node = {"m": mesh, "p": [round(v, 3) for v in p], "r": list(r), "s": [round(v, 3) for v in s], "c": c, "u": True}
    if an:
        node["an"], node["phase"] = an, round(phase, 3)
    return node


def _group(children, p=(0.0, 0.0, 0.0), r=(0, 0, 0), an=None, phase=0.0) -> dict[str, Any]:
    p = (an or {}).get("from", p)
    node = {"p": [round(v, 3) for v in p], "r": list(r), "s": [1, 1, 1], "ch": list(children)}
    if an:
        node["an"], node["phase"] = an, round(phase, 3)
    return node


def _ring(radius, y, count, size, color, an=None, mesh="cube") -> list[dict[str, Any]]:
    out = []
    for i in range(count):
        a = i * math.tau / count
        out.append(_cube((math.cos(a) * radius, y, math.sin(a) * radius), size, color,
                         r=(0, round(90 - math.degrees(a), 1), 0), an=an, phase=i / count, mesh=mesh))
    return out


def _anchor(x, y, z) -> dict[str, Any]:
    """Unseen marker that widens the camera framing to where something will travel."""
    return _cube((x, y, z), (0.05, 0.05, 0.05), [0.0, 0.0, 0.0, 0.0])


def _missile(element, outer, inner) -> list[dict[str, Any]]:
    """The projectile itself, centred on the origin and pointing along +Z."""
    if element == "frost":
        return [_cube((0, 0, 0), (0.12, 0.12, 0.62), inner, r=(0, 0, 45)), _cube((0, 0, 0.36), (0.07, 0.07, 0.18), inner, r=(0, 0, 45)),
                _cube((0.09, 0.02, -0.14), (0.07, 0.07, 0.34), outer, r=(0, 16, 45)), _cube((-0.09, -0.02, -0.14), (0.07, 0.07, 0.34), outer, r=(0, -16, 45))]
    if element == "earth":
        spin = {"spin": 7.0}
        return [_group([_cube((0, 0, 0), (0.30, 0.24, 0.28), outer, r=(20, 35, 10)), _cube((0.12, 0.10, 0.02), (0.16, 0.16, 0.16), inner, r=(45, 20, 30)),
                        _cube((-0.11, -0.08, 0.08), (0.14, 0.12, 0.18), outer, r=(10, 55, 40))], an=spin)]
    if element == "shadow":
        parts = [_cube((0, 0, 0), (0.30, 0.30, 0.30), _rgba((24, 10, 40), 0.95), mesh="sphere"),
                 _cube((0, 0, 0), (0.46, 0.46, 0.46), outer[:3] + [0.45], mesh="sphere")]
        return parts + [_cube((0.05 * i, -0.04 * i, -0.22 * i), (0.16 - 0.03 * i,) * 3, inner[:3] + [0.7 - 0.12 * i], r=(20, 30, 40)) for i in (1, 2, 3)]
    if element == "arcane":
        return [_group([_cube((0, 0, 0), (0.52, 0.08, 0.08), outer), _cube((0, 0, 0), (0.08, 0.52, 0.08), outer),
                        _cube((0, 0, 0), (0.22, 0.22, 0.22), inner, r=(45, 45, 0))], an={"spin": 9.0})]
    parts = [_cube((0, 0, 0), (0.26, 0.26, 0.26), outer, mesh="sphere"), _cube((0, 0, 0.03), (0.16, 0.16, 0.16), inner, mesh="sphere")]
    return parts + [_cube((0.06 * (-1) ** i, 0.04 * i, -0.19 * i), (0.14 - 0.025 * i,) * 3, outer[:3] + [0.85 - 0.15 * i], r=(30, 40, 20),
                          an={"flick": 0.5}, phase=i / 4) for i in (1, 2, 3)]


def _splinters(element, outer, inner, at, window, cycle, reach) -> list[dict[str, Any]]:
    """Pieces flung outward from `at` during `window`."""
    out = []
    for i in range(10):
        a, lift = i * 2.399963, 0.15 + 0.5 * ((i * 37) % 10) / 10.0
        end = (at[0] + math.cos(a) * reach, at[1] + lift - 0.2, at[2] + math.sin(a) * reach)
        size = (0.07, 0.07, 0.22) if element == "frost" else (0.13, 0.13, 0.13)
        out.append(_cube(at, size, inner if i % 3 == 0 else outer, r=(20 * i % 90, 40 * i % 180, 45),
                         an={"cycle": cycle, "win": window, "from": list(at), "to": [round(v, 3) for v in end], "arc": 0.35,
                             "s0": 1.0, "s1": 0.25}))
    return out


def _hit_scene(kind, element, outer, inner, height) -> list[dict[str, Any]]:
    """A missile flying in at the target, then its impact (bursts add a shockwave and splinters)."""
    burst = kind == "burst"
    start, hit = (-2.1, height * 0.75, 1.9), (-0.22, height * 0.55, 0.28)
    yaw = math.degrees(math.atan2(hit[0] - start[0], hit[2] - start[2]))
    size = 1.45 if burst else 1.0
    missile = _group(_missile(element, outer, inner), r=(0, round(yaw, 1), 0),
                     an={"cycle": 2.0, "win": [0.0, 0.55], "from": list(start), "to": list(hit), "s0": size, "s1": size,
                         "arc": 0.55 if element == "earth" else 0.0})
    parts = [missile]
    parts.append(_cube(hit, (0.5, 0.5, 0.5), inner[:3] + [0.85], mesh="sphere",
                       an={"cycle": 2.0, "win": [0.55, 0.80], "s0": 0.3, "s1": 2.6 if burst else 1.2, "fade": [1.0, 0.0]}))
    if burst:
        parts.append(_cube((0.0, 0.08, 0.0), (0.9, 0.05, 0.9), outer[:3] + [0.7], mesh="sphere",
                           an={"cycle": 2.0, "win": [0.55, 0.90], "s0": 0.4, "s1": 3.4, "fade": [1.0, 0.0]}))
    parts += _splinters(element, outer, inner, hit, [0.55, 0.95], 2.0, 1.5 if burst else 0.7)
    return parts


def _ground_pieces(element, outer, inner, spots) -> list[dict[str, Any]]:
    """The hazard's own furniture at each (x, z): flames, ice crystals, rocks, shadow tendrils or arcane motes."""
    out = []
    for i, (x, z) in enumerate(spots):
        k = ((i * 37) % 10) / 10.0
        color = (outer, inner, [round((a + b) / 2, 3) for a, b in zip(outer, inner)])[i % 3]
        if element == "fire":
            h = 0.35 + 0.45 * k
            out.append(_cube((x, h / 2, z), (0.15, h, 0.15), color, r=(0, i * 41 % 90, 0), an={"flick": 0.4}, phase=i / 7))
        elif element == "frost":
            h = 0.30 + 0.55 * k
            out.append(_cube((x, h / 2, z), (0.13, h, 0.13), color[:3] + [0.85], r=((k - 0.5) * 30, 45, (0.5 - k) * 30)))
            out.append(_cube((x, h, z), (0.09, 0.09, 0.09), inner, r=(45, 45, 0), an={"cycle": 1.6, "s0": 0.2, "s1": 1.4}, phase=k))
        elif element == "earth":
            out.append(_cube((x, 0.1, z), (0.16 + 0.1 * k, 0.16, 0.16 + 0.1 * k), color, r=(20 * i % 60, 33 * i % 90, 15),
                             an={"cycle": 0.9, "rise": 0.0, "bob": 0.22}, phase=k))
        elif element == "shadow":
            # Billowing low nebulous shadow cloud puffs + drifting twilight motes
            if i % 3 == 0:
                out.append(_cube((x, 0.14, z), (0.11, 0.11, 0.11), inner[:3] + [0.72], r=(25, i * 53 % 90, 20),
                                 an={"cycle": 2.2, "rise": 0.75, "s0": 1.1, "s1": 0.15}, phase=(i % 7) / 7))
            else:
                w = 0.42 + 0.18 * k
                out.append(_cube((x, 0.14 + 0.10 * k, z), (w, 0.16 + 0.08 * k, w * 0.86), color[:3] + [0.46],
                                 r=(8 - 16 * k, i * 53 % 90, 10 * (k - 0.5)),
                                 an={"cycle": 2.6, "bob": 0.08, "spin": 1.2 if i % 2 == 0 else -1.0, "s0": 0.9, "s1": 1.12},
                                 phase=(i % 9) / 9))
        else:
            out.append(_cube((x, 0.25 + 0.5 * k, z), (0.11, 0.11, 0.11), color, r=(45, 45, 0),
                             an={"cycle": 1.1, "bob": 0.18, "spin": 4.0, "s0": 0.5, "s1": 1.3}, phase=k))
    return out


def _zone_scene(kind, element, outer, inner) -> list[dict[str, Any]]:
    floor = [round(v / 3, 3) for v in outer[:3]] + [0.8]
    if kind == "field":
        spots = [(math.cos(i * 2.399963) * 1.5 * math.sqrt((i + 0.5) / 30), math.sin(i * 2.399963) * 1.5 * math.sqrt((i + 0.5) / 30))
                 for i in range(30)]
        parts = [_cube((0, 0.015 + a * 0.0001, 0), (2.3, 0.02, 2.3), floor, r=(0, a, 0)) for a in (0, 30, 60)]
        return parts + _ground_pieces(element, outer, inner, spots)
    spots = [(-1.5 + 3.0 * i / 19, 0.55 + 0.12 * math.sin(i * 2.4)) for i in range(20)]
    parts = [_cube((0, 0.015, 0.55), (3.2, 0.02, 0.55), floor)]
    if element == "earth":  # Spike Wall: stone spikes that punch up and settle
        for i, (x, z) in enumerate(spots):
            h = 0.5 + 0.45 * ((i * 37) % 10) / 10.0
            parts.append(_cube((x, h / 2, z), (0.14, h, 0.14), outer if i % 2 else inner, r=(0, 45, (i % 3 - 1) * 9),
                               an={"cycle": 2.4, "bob": 0.10}, phase=i / 40))
        return parts
    tall = _ground_pieces(element, outer, inner, spots) + _ground_pieces(element, outer, inner, [(x + 0.07, z - 0.08) for x, z in spots])
    return parts + [_group(tall, an={"s0": 1.0, "s1": 1.0})]


def _cross(x, y, z, color, size, an, phase) -> dict[str, Any]:
    return _group([_cube((0, 0, 0), (size, size * 3, size), color), _cube((0, 0, 0), (size * 3, size, size), color)],
                  p=(x, y, z), an=an, phase=phase)


def _heal_motes(color, core, height, count, radius) -> list[dict[str, Any]]:
    out = []
    for i in range(count):
        a = i * 2.399963
        out.append(_cross(math.cos(a) * radius, 0.15, math.sin(a) * radius, core if i % 3 == 0 else color, 0.06,
                          {"cycle": 1.8, "rise": height * 0.9, "s0": 1.3, "s1": 0.3}, i / count))
    return out


def _bolt_arc(a, b, color, window) -> list[dict[str, Any]]:
    """A dotted arc of light from `a` to `b` that lights up during `window`."""
    out = []
    for i in range(11):
        t = i / 10.0
        p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t + 0.55 * math.sin(math.pi * t), a[2] + (b[2] - a[2]) * t)
        start = window[0] + (window[1] - window[0]) * t * 0.6
        out.append(_cube(p, (0.11, 0.11, 0.11), color, r=(45, 45, 0),
                         an={"cycle": 2.6, "win": [round(start, 3), round(min(1.0, start + 0.3), 3)], "s0": 1.3, "s1": 0.4}))
    return out


def _scene_parts(kind, outer, inner, height, model, ally) -> list[dict[str, Any]]:
    """Every node of the scene, the showcased `model` included. `ally(species, x, z, yaw)` adds another actor."""
    base, _, element = kind.partition("_")
    if base in ("bolt", "burst"):
        parts = [model, *_hit_scene(base, element, outer, inner, height)]
        if base == "burst":
            parts.append(ally(None, 1.15, -0.35, -20))
        return parts
    if base in ("field", "wall"):
        return [model, *_zone_scene(base, element, outer, inner)]
    if kind == "shield":
        pane = [_cube((0, 0.85, 1.0), (2.51, 1.52, 0.06), outer[:3] + [0.28])]
        pane += [_cube((x, 0.85, 1.0), (0.09, 1.52, 0.12), inner) for x in (-1.3, 1.3)]
        pane += [_cube((0, y, 1.0), (2.69, 0.09, 0.12), inner) for y in (0.045, 1.655)]
        fire = _rgba((244, 122, 26))
        attack = _group(_missile("fire", fire, _rgba((255, 220, 110))), r=(0, 180, 0),
                        an={"cycle": 1.8, "win": [0.0, 0.55], "from": [0.2, 1.0, 3.0], "to": [0.1, 0.95, 1.15]})
        flash = _cube((0.1, 0.95, 1.08), (0.6, 0.6, 0.1), inner, mesh="sphere",
                      an={"cycle": 1.8, "win": [0.55, 0.85], "s0": 0.4, "s1": 1.9, "fade": [1.0, 0.0]})
        return [model, *pane, attack, flash, *_splinters("fire", fire, fire, (0.1, 0.95, 1.15), [0.55, 0.9], 1.8, 0.7)]
    if kind == "drain":
        dark = _rgba((24, 10, 40))
        parts = [model, ally("lich", -2.2, 1.1, 110)]
        for i in range(9):
            parts.append(_cube((0, height * 0.55, 0), (0.13, 0.13, 0.13), dark if i % 3 == 0 else inner, mesh="sphere",
                               an={"cycle": 1.7, "from": [0.0, round(height * 0.55, 3), 0.1], "to": [-2.05, 1.25, 1.05], "arc": 0.5,
                                   "s0": 1.5, "s1": 0.5}, phase=i / 9))
        parts.append(_cube((0, height * 0.55, 0), (0.7, 0.7, 0.7), outer[:3] + [0.35], mesh="sphere", an={"cycle": 0.85, "s0": 1.2, "s1": 0.5}))
        return parts
    if kind in ("heal", "big_heal"):
        big = kind == "big_heal"
        parts = [model, *_heal_motes(outer, inner, height, 18 if big else 9, 0.65),
                 *_ring(0.8, 0.05, 16, (0.24, 0.04, 0.08), outer, an={"cycle": 1.8, "s0": 0.6, "s1": 1.15})]
        if big:
            parts.append(_cube((0, height * 1.4, 0), (0.45, height * 2.8, 0.45), inner[:3] + [0.22], an={"cycle": 2.4, "s0": 0.2, "s1": 2.0, "fade": [1.0, 0.1]}))
        return parts
    if kind == "circle":
        parts = [_group([model], p=(0, 0, -0.55)), ally("merc_rogue", -1.15, 0.6, 25), ally("merc_hedge_mage", 1.15, 0.6, -25),
                 *_ring(1.9, 0.05, 36, (0.3, 0.05, 0.09), outer), *_ring(1.9, 0.2, 18, (0.1, 0.28, 0.1), inner, an={"cycle": 1.6, "rise": 0.9, "s0": 1.0, "s1": 0.1})]
        for x, z in ((0.0, -0.55), (-1.15, 0.6), (1.15, 0.6)):
            parts += [_group(_heal_motes(outer, inner, height, 5, 0.45), p=(x, 0, z))]
        return parts
    if kind == "chain":
        spots = ((-1.5, 0.3), (0.0, -0.5), (1.5, 0.3))
        chest = [(x, height * 0.6, z) for x, z in spots]
        parts = [_group([model], p=(spots[0][0], 0, spots[0][1])), ally("merc_rogue", *spots[1], 0), ally("merc_hedge_mage", *spots[2], -20)]
        parts += _bolt_arc((-1.9, height * 1.25, 1.2), chest[0], inner, (0.0, 0.28))
        parts += _bolt_arc(chest[0], chest[1], outer, (0.25, 0.53)) + _bolt_arc(chest[1], chest[2], inner, (0.5, 0.78))
        for i, (x, z) in enumerate(spots):
            parts += [_cross(x, height * 1.12, z, outer, 0.09 - 0.02 * i,
                             {"cycle": 2.6, "win": [0.18 + 0.25 * i, 0.60 + 0.25 * i], "s0": 0.5, "s1": 1.4}, 0.0)]
        return parts
    if kind in ("barrier", "big_barrier"):
        big = kind == "big_barrier"
        r = height * (1.25 if big else 1.1)
        shells = [_cube((0, height * 0.52, 0), (r, r * 1.12, r), outer[:3] + [0.22], mesh="sphere", an={"cycle": 1.5, "bob": 0.0, "s0": 0.97, "s1": 1.04})]
        shells += _ring(r * 0.5, height * 0.52, 14, (0.14, 0.14, 0.03), inner, an={"cycle": 2.0, "s0": 0.5, "s1": 1.2})
        if big:
            shells.append(_cube((0, height * 0.52, 0), (r * 1.2, r * 1.3, r * 1.2), inner[:3] + [0.12], mesh="sphere", an={"cycle": 2.1, "s0": 1.03, "s1": 0.96}))
        arrow = _group([_cube((0, 0, 0), (0.05, 0.05, 0.55), _rgba((150, 110, 70))), _cube((0, 0, 0.3), (0.11, 0.11, 0.12), _rgba((200, 204, 214)), r=(0, 0, 45))],
                       r=(0, 180, 0), an={"cycle": 1.8, "win": [0.0, 0.5], "from": [0.0, height * 0.6, 3.0], "to": [0.0, height * 0.6, r * 0.5 + 0.3]})
        ping = _cube((0, height * 0.6, r * 0.5), (0.45, 0.45, 0.08), inner, mesh="sphere", an={"cycle": 1.8, "win": [0.5, 0.75], "s0": 0.4, "s1": 1.8, "fade": [1.0, 0.0]})
        return [model, *shells, arrow, ping]
    if kind == "stoneskin":
        plates = []
        for i in range(14):
            a = i * 2.399963
            y = 0.15 + height * 0.82 * i / 14
            plates.append(_cube((math.cos(a) * 0.42, y, math.sin(a) * 0.42), (0.24, 0.20, 0.08), outer if i % 3 else inner,
                                r=(0, round(90 - math.degrees(a), 1), 8 * (i % 3 - 1)),
                                an={"cycle": 3.2, "from": [round(math.cos(a) * 1.5, 3), 0.05, round(math.sin(a) * 1.5, 3)],
                                    "to": [round(math.cos(a) * 0.42, 3), round(y, 3), round(math.sin(a) * 0.42, 3)], "settle": 0.3}, phase=i / 90))
        return [model, *plates]
    if kind == "blink":
        ghost = [_cube((0, height * 0.55, 0), (0.55, height, 0.4), outer[:3] + [0.45], an={"cycle": 2.4, "win": [0.45, 0.75], "s0": 1.0, "s1": 0.05, "fade": [1.0, 0.0]})]
        hop = [_group([model], an={"cycle": 2.4, "from": [-1.2, 0.0, 0.0], "to": [1.2, 0.0, 0.0], "jump": 0.5})]
        for x, win in ((-1.2, [0.45, 0.8]), (1.2, [0.5, 0.85])):
            hop += _splinters("arcane", outer, inner, (x, height * 0.55, 0.0), win, 2.4, 0.8)
        return [*hop, _group(ghost, p=(-1.2, 0, 0)), _anchor(1.6, height, 0.0)]
    if kind == "leap":
        jumper = _group([model], an={"cycle": 2.2, "from": [-1.6, 0.0, 0.0], "to": [1.6, 0.0, 0.0], "arc": 1.5, "settle": 0.65})
        water = _cube((0, 0.02, 0), (1.3, 0.03, 1.4), _rgba((52, 110, 226), 0.7))
        dust = []
        for x, win in ((-1.6, [0.0, 0.3]), (1.6, [0.65, 0.95])):
            dust += _splinters("earth", outer, inner, (x, 0.1, 0.0), win, 2.2, 0.6)
        return [jumper, water, *dust, _anchor(2.0, height + 1.5, 0.0)]
    if kind == "water":
        parts = [_cube((0, -0.09, 0), (3.6, 0.14, 3.6), _rgba((40, 96, 190), 0.75))]
        parts.append(_group([model], an={"cycle": 1.6, "bob": 0.05}))
        for i in range(3):
            parts.append(_group(_ring(0.55, 0.02, 20, (0.17, 0.02, 0.05), inner), an={"cycle": 2.1, "s0": 0.5, "s1": 2.6, "fade": [1.0, 0.0]}, phase=i / 3))
        return parts
    if kind == "invisible":
        parts = [_group([model], an={"cycle": 3.6, "fade": [1.0, 0.08], "pingpong": 1})]
        for i in range(10):
            a = i * 2.399963
            parts.append(_cube((math.cos(a) * 0.55, 0.1, math.sin(a) * 0.55), (0.09, 0.09, 0.09), inner if i % 2 else outer, r=(45, 45, 0),
                               an={"cycle": 2.2, "rise": height, "s0": 1.2, "s1": 0.1, "spin": 3.0}, phase=i / 10))
        return parts
    if kind == "detect":
        parts = [model]
        for i in range(3):
            parts.append(_group(_ring(0.75, 0.05, 24, (0.18, 0.03, 0.06), outer), an={"cycle": 2.4, "s0": 0.3, "s1": 2.6, "fade": [1.0, 0.0]}, phase=i / 3))
        mark = [_cube((0, 0.14, 0), (0.12, 0.32, 0.12), inner), _cube((0, -0.14, 0), (0.12, 0.12, 0.12), inner)]
        parts.append(_group(mark, p=(0, height + 0.55, 0), an={"cycle": 1.2, "bob": 0.12, "spin": 2.0}))
        return parts
    if kind.startswith("morph_"):
        form = kind.split("_", 1)[1]
        beast = _extract_morph_model(form)
        if beast is None:
            return [model]
        # Humanoid stands briefly, shifts behind a quick burst of motes, then holds the clean beast form
        # (no persistent aura around the transformed Werebear or Cheetah).
        cycle = 5.0
        human_node = _group([model], an={"cycle": cycle, "win": [0.0, 0.30]})
        beast_node = _group([beast], an={"cycle": cycle, "win": [0.30, 0.96], "s0": 0.45, "s1": 1.0, "settle": 0.14})
        shift_ring = _group(
            _ring(0.72, height * 0.48, 20, (0.16, 0.05, 0.06), inner),
            an={"cycle": cycle, "win": [0.24, 0.44], "s0": 0.45, "s1": 1.45, "spin": 3.0, "fade": [0.95, 0.0]},
        )
        motes = []
        for i in range(10):
            a = i * math.tau / 10
            r0 = 0.25 + (i % 2) * 0.12
            r1 = 0.82 + (i % 3) * 0.14
            y0 = 0.30 + (i % 4) * 0.32
            motes.append(_cube(
                (math.cos(a) * r0, y0, math.sin(a) * r0),
                (0.11, 0.11, 0.11),
                inner if i % 2 else outer,
                r=(35, round(math.degrees(a), 1), 35),
                an={
                    "cycle": cycle,
                    "win": [0.24, 0.44],
                    "from": [round(math.cos(a) * r0, 3), round(y0, 3), round(math.sin(a) * r0, 3)],
                    "to": [round(math.cos(a) * r1, 3), round(y0 + 0.55, 3), round(math.sin(a) * r1, 3)],
                    "s0": 1.1,
                    "s1": 0.1,
                    "fade": [0.95, 0.0],
                },
            ))
        revert_ring = _group(
            _ring(0.68, height * 0.45, 16, (0.14, 0.04, 0.05), outer),
            an={"cycle": cycle, "win": [0.92, 1.0], "s0": 1.1, "s1": 0.4, "fade": [0.85, 0.0]},
        )
        return [human_node, beast_node, shift_ring, *motes, revert_ring]
    # New wards: the in-game rising rings, carrying a motif of the element they turn aside
    parts = [model]
    rings = {"apprentice": 1, "adept": 2, "archmage": 3}
    for tier in range(rings.get(ally.rank, 1)):
        parts.append(_group(_ring(0.72 + 0.14 * tier, 0.0, 24, (0.19, 0.045, 0.06), outer if tier % 2 == 0 else inner),
                            p=(0, 0.1, 0), an={"cycle": 2.0, "rise": height, "s0": 1.0, "s1": 0.75, "fade": [1.0, 0.15]}, phase=tier / 3))
    for i in range(6):
        a = i * math.tau / 6
        if element == "lightning":
            shape = [_cube((0.04, 0.11, 0), (0.06, 0.18, 0.06), inner, r=(0, 0, 30)), _cube((0, 0, 0), (0.16, 0.05, 0.05), inner),
                     _cube((-0.04, -0.11, 0), (0.06, 0.18, 0.06), outer, r=(0, 0, 30))]
        elif element == "nature":
            shape = [_cube((0, 0, 0), (0.16, 0.26, 0.04), outer, r=(0, 0, 45)), _cube((0, -0.14, 0), (0.03, 0.14, 0.03), inner, r=(0, 0, 45))]
        else:
            shape = [_cube((0, 0, 0), (0.07, 0.30, 0.07), inner), _cube((0, 0.04, 0), (0.22, 0.07, 0.07), inner)]
        parts.append(_group([_group(shape, p=(math.cos(a) * 0.9, height * 0.6, math.sin(a) * 0.9), an={"cycle": 1.4, "bob": 0.12}, phase=i / 6)],
                            an={"spin": 1.3}))
    return parts


def _extract_morph_model(form: str) -> dict[str, Any] | None:
    """Serialize the player's Werebear or Cheetah morph rig for the Wiki 3D viewer."""
    from core.player import ExplorerController
    from core.ursina_headless_shim import _ShimEntity
    from wiki.export import _serialize_entity

    dummy = type("_MorphPreviewDummy", (), {"root": _ShimEntity(name=f"morph_{form}_root")})()
    if form == "werebear":
        ExplorerController._build_werebear_rig(dummy)
        rig_root = dummy._werebear_root
    elif form == "cheetah":
        ExplorerController._build_cheetah_rig(dummy)
        rig_root = dummy._cheetah_root
    else:
        return None
    rig_root.enabled = True
    node, _ = _serialize_entity(rig_root, set())
    return node


def _height(node: dict[str, Any], y: float = 0.0, scale: float = 1.0) -> float:
    """Approximate top of a model tree (rotations ignored)."""
    y += node.get("p", (0, 0, 0))[1] * scale
    sy = node.get("s", (1, 1, 1))[1] * scale
    top = y + abs(sy) / 2 if node.get("m") else y
    return max([top, *(_height(ch, y, scale if node.get("m") else sy) for ch in node.get("ch", ()))])


def _count(node: dict[str, Any]) -> int:
    return (1 if node.get("m") else 0) + sum(_count(ch) for ch in node.get("ch", ()))


class _Cast:
    """Adds extra actors to a scene; also carries the spell's rank for the ward rings."""

    def __init__(self, monster_by_id, species, rank) -> None:
        self.monsters, self.species, self.rank = monster_by_id, species, rank

    def __call__(self, species, x, z, yaw):
        model = copy.deepcopy(self.monsters[species or self.species]["model"])
        return _group([model], p=(x, 0.0, z), r=(0, yaw, 0))


def build_scene(sp: Any, monster_by_id: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], int, str, str] | None:
    """`(model tree, part count, showcased name, badge)` for a spell with a bespoke scene, else None."""
    entry = SCENES.get(sp.id)
    if entry is None or entry[1] not in monster_by_id:
        return None
    kind, species = entry
    model = copy.deepcopy(monster_by_id[species]["model"])
    height = min(2.6, max(0.6, _height(model)))
    parts = _scene_parts(kind, _rgba(sp.color_rgb), _rgba(sp.core_rgb), height, model, _Cast(monster_by_id, species, sp.rank.id))
    tree = _group(parts)
    name = monster_by_id[species]["name"]
    badge = f"Target: {name}" if kind.startswith(_HOSTILE) else f"Preview on {name}"
    return tree, _count(tree), name, badge
