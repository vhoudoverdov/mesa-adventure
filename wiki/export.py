"""Zero-maintenance Bestiary & 3D model exporter for mesa-adventure.

Runs completely headless without Ursina/Panda3D or a GPU by injecting a lightweight
in-memory Ursina shim before importing `assets.monsters.visuals`.

Usage:
    python wiki/export.py
    python wiki/export.py --out wiki/data.json
"""
from __future__ import annotations

import argparse
import inspect
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.ursina_headless_shim import (
    _ShimColor,
    _ShimEntity,
    _ShimMesh,
    _ShimText,
    _ShimVec3,
    _install_ursina_shim,
    _to_rgba,
    _to_vec3,
)


# ---------------------------------------------------------------------------
# Serialization helpers
# ---------------------------------------------------------------------------

def _round_vec(vals: list[float] | tuple[float, ...]) -> list[float]:
    return [round(float(v), 4) for v in vals]


def _serialize_entity(
    ent: _ShimEntity,
    exclude_ids: set[int],
) -> tuple[dict[str, Any] | None, int]:
    """Serialize an entity subtree to JSON-ready dict; returns (node, mesh_count)."""
    if id(ent) in exclude_ids or not ent.enabled or isinstance(ent, _ShimText):
        return None, 0

    serialized_children: list[dict[str, Any]] = []
    mesh_count = 0
    for child in ent.children:
        c_node, c_count = _serialize_entity(child, exclude_ids)
        if c_node is not None:
            serialized_children.append(c_node)
            mesh_count += c_count

    is_custom_mesh = isinstance(ent.model, _ShimMesh)
    has_mesh = (isinstance(ent.model, str) and ent.model != "") or is_custom_mesh
    if not has_mesh and not serialized_children:
        return None, 0

    pos = list(ent._position)
    scl = list(ent._scale)
    if is_custom_mesh:
        cm: _ShimMesh = ent.model
        # Place a Three.js cone centered at the custom mesh's bounding box
        pos = [
            pos[0] + cm.center[0] * scl[0],
            pos[1] + cm.center[1] * scl[1],
            pos[2] + cm.center[2] * scl[2],
        ]
        scl = [scl[0] * cm.size[0], scl[1] * cm.size[1], scl[2] * cm.size[2]]

    node: dict[str, Any] = {
        "p": _round_vec(pos),
        "r": _round_vec(ent._rotation),
        "s": _round_vec(scl),
    }
    if has_mesh:
        node["m"] = "cone" if is_custom_mesh else ent.model
        node["c"] = _round_vec(ent.color)
        if ent.unlit:
            node["u"] = True
        mesh_count += 1
    if serialized_children:
        node["ch"] = serialized_children

    return node, mesh_count


def _extract_monster_model(species_id: str, monster: Any, visual_builders: dict[str, Any]) -> tuple[dict[str, Any] | None, int]:
    builder = visual_builders.get(species_id)
    if builder is None:
        return None, 0

    world_root = _ShimEntity(name="world_root")
    ui_root = _ShimEntity(name="ui_root")
    try:
        visual = builder(monster, world_root, ui_root)
    except Exception as exc:
        print(f"[wiki/export] Warning: failed to build 3D visual for {species_id!r}: {exc}", file=sys.stderr)
        return None, 0

    exclude_ids: set[int] = {id(ui_root)}
    shadow = getattr(visual, "shadow", None)
    if shadow is not None:
        exclude_ids.add(id(shadow))

    root = getattr(visual, "root", None)
    if not isinstance(root, _ShimEntity):
        return None, 0

    return _serialize_entity(root, exclude_ids)


def _extract_model_palette(model_tree: dict[str, Any] | None, max_colors: int = 4) -> list[dict[str, Any]]:
    """Extract the top model colors and resolve each to its nearest ``PaintColor``."""
    from assets.colors import paint_swatch_dict

    counts: dict[tuple[int, int, int], int] = {}

    def walk(node: dict[str, Any] | None) -> None:
        if not node:
            return
        if node.get("m") and isinstance(node.get("c"), list) and len(node["c"]) >= 3:
            r, g, b = node["c"][:3]
            key = (round(r * 255), round(g * 255), round(b * 255))
            counts[key] = counts.get(key, 0) + 1
        for ch in node.get("ch", ()):
            walk(ch)

    walk(model_tree)
    # Deduplicate by resolved PaintColor display name so no entry shows duplicate paint labels!
    swatches: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for rgb, _ in sorted(counts.items(), key=lambda item: -item[1]):
        sw = paint_swatch_dict(rgb)
        if sw["name"] in seen_names:
            continue
        seen_names.add(sw["name"])
        swatches.append(sw)
        if len(swatches) >= max_colors:
            break
    return swatches


def _extract_monster_entry(species_id: str, cls: type, visual_builders: dict[str, Any]) -> dict[str, Any]:
    sig = inspect.signature(cls.__init__)
    temp_param = sig.parameters.get("temperament")
    default_temp = (
        temp_param.default
        if temp_param is not None and temp_param.default is not inspect.Parameter.empty
        else "aggressive"
    )

    inst = cls(
        monster_id=f"wiki_{species_id}",
        x=0.0,
        z=0.0,
        y=0.0,
        temperament=default_temp,
        facing_deg=0.0,
        seed=42,
    )

    # Detect if temperament is locked (e.g. ZombieDwarf always aggressive, LootChest always passive)
    other_temp = "passive" if default_temp == "aggressive" else "aggressive"
    temperament_locked = False
    try:
        probe = cls(
            monster_id=f"wiki_probe_{species_id}",
            x=0.0,
            z=0.0,
            y=0.0,
            temperament=other_temp,
            facing_deg=0.0,
            seed=42,
        )
        temperament_locked = probe.temperament == inst.temperament
    except Exception:
        temperament_locked = True

    # Equipment & spells
    equipment: dict[str, Any] = {}
    weapon = getattr(inst, "weapon", None)
    if weapon is not None:
        equipment["weapon"] = {
            "id": getattr(weapon, "id", ""),
            "name": getattr(weapon, "name", type(weapon).__name__),
            "category": getattr(weapon, "category", "melee"),
            "damage_type": getattr(weapon, "damage_type", "physical"),
            "min_damage": int(getattr(weapon, "min_damage", 1)),
            "max_damage": int(getattr(weapon, "max_damage", 1)),
            "reach": round(float(getattr(weapon, "reach", 2.0)), 2),
        }

    shield = getattr(inst, "shield", None)
    if shield is not None:
        equipment["shield"] = {
            "name": getattr(shield, "name", type(shield).__name__),
            "block_reduction": int(getattr(shield, "block_reduction", 0)),
        }

    from assets.magic import SPELL_CATALOG, MagicAttack, SpellSlot

    def _pack_monster_spell(sp_obj: Any, slot_obj: Any = None) -> dict[str, Any]:
        charges = int(getattr(slot_obj, "max_uses", 0)) if slot_obj is not None else int(getattr(sp_obj, "max_charges", 0))
        return {
            "id": getattr(sp_obj, "id", ""),
            "name": getattr(sp_obj, "name", type(sp_obj).__name__),
            "school": getattr(sp_obj, "school", "projectile"),
            "effect_type": getattr(sp_obj, "effect_type", "damage"),
            "min_damage": int(getattr(sp_obj, "min_damage", getattr(sp_obj, "max_damage", 0))),
            "max_damage": int(getattr(sp_obj, "max_damage", 0)),
            "cast_range": round(float(getattr(sp_obj, "cast_range", 10.0)), 2),
            "cooldown": round(float(getattr(sp_obj, "cooldown", 1.5)), 2),
            "max_charges": charges,
            "buff_duration": round(float(getattr(sp_obj, "buff_duration", 0.0)), 1),
            "healing_min": int(getattr(sp_obj, "healing_min", 0)),
            "healing_max": int(getattr(sp_obj, "healing_max", 0)),
        }

    monster_spells: list[dict[str, Any]] = []
    seen_spell_ids: set[str] = set()
    spell_slot = getattr(inst, "spell_slot", None)
    if spell_slot is not None and hasattr(spell_slot, "attack"):
        packed = _pack_monster_spell(spell_slot.attack, slot_obj=spell_slot)
        equipment["spell"] = packed
        monster_spells.append(packed)
        seen_spell_ids.add(packed["id"])

    # Auto-discover all SpellSlot attributes on the monster instance (buff_slot, debuff_slot, hazard_slot, etc.)
    for val in vars(inst).values():
        if isinstance(val, SpellSlot) and hasattr(val, "attack"):
            packed = _pack_monster_spell(val.attack, slot_obj=val)
            if packed["id"] not in seen_spell_ids:
                monster_spells.append(packed)
                seen_spell_ids.add(packed["id"])

    # Auto-discover list/tuple/dict attributes of `SpellSlot`s (e.g. `status_slots`, Hedge-Mage `spell_slots`)
    for val in vars(inst).values():
        if isinstance(val, (list, tuple)) and val and all(isinstance(v, SpellSlot) for v in val):
            for slot_val in val:
                packed = _pack_monster_spell(slot_val.attack, slot_obj=slot_val)
                if packed["id"] not in seen_spell_ids:
                    monster_spells.append(packed)
                    seen_spell_ids.add(packed["id"])
        elif isinstance(val, dict) and val and all(isinstance(v, SpellSlot) for v in val.values()):
            for slot_val in val.values():
                packed = _pack_monster_spell(slot_val.attack, slot_obj=slot_val)
                if packed["id"] not in seen_spell_ids:
                    monster_spells.append(packed)
                    seen_spell_ids.add(packed["id"])

    # Auto-discover any standalone MagicAttack attributes (e.g. heal_spell, bless_spell, regen_spell)
    for val in vars(inst).values():
        if isinstance(val, MagicAttack):
            packed = _pack_monster_spell(val)
            if packed["id"] not in seen_spell_ids:
                monster_spells.append(packed)
                seen_spell_ids.add(packed["id"])

    # Final safety net: include any ranked spell in SPELL_CATALOG listing this species in `casters`
    for sp_cat in SPELL_CATALOG.values():
        if species_id in getattr(sp_cat, "casters", ()):
            packed = _pack_monster_spell(sp_cat)
            if packed["id"] not in seen_spell_ids and packed["name"] not in {s["name"] for s in monster_spells}:
                monster_spells.append(packed)
                seen_spell_ids.add(packed["id"])

    if monster_spells:
        equipment["spells"] = monster_spells

    # Determine deterministic damage display (range if weapon/spell has min != max)
    if "weapon" in equipment:
        dmg_min = equipment["weapon"]["min_damage"]
        dmg_max = equipment["weapon"]["max_damage"]
    elif "spell" in equipment:
        dmg_min = equipment["spell"]["min_damage"]
        dmg_max = equipment["spell"]["max_damage"]
    else:
        dmg_val = int(inst.attack_damage)
        dmg_min = dmg_val
        dmg_max = dmg_val

    stats: dict[str, Any] = {
        "max_hp": int(inst.max_hp),
        "damage_min": dmg_min,
        "damage_max": dmg_max,
        "move_speed": round(float(inst.move_speed), 2),
        "wander_speed": round(float(inst.wander_speed), 2),
        "sight_range": round(float(inst.sight_range), 2),
        "leash_range": round(float(inst.leash_range), 2),
        "attack_range": round(float(inst.attack_range), 2),
        "attack_cooldown": round(float(inst.attack_cooldown), 2),
        "collision_radius": round(float(inst.collision_radius), 2),
    }
    if hasattr(inst, "preferred_range"):
        stats["preferred_range"] = round(float(inst.preferred_range), 2)
    if hasattr(inst, "retreat_range"):
        stats["retreat_range"] = round(float(inst.retreat_range), 2)

    from core.elements import affinity_for  # deferred: REPO_ROOT is only on sys.path once main() runs
    from assets.monsters.lore import MONSTER_LORE

    # Taxonomy / traits
    family = str(getattr(inst, "family", "generic")).lower()
    biomes = [str(b) for b in getattr(inst, "native_biomes", ()) or ()]

    model_tree, part_count = _extract_monster_model(species_id, inst, visual_builders)
    palette = _extract_model_palette(model_tree)

    spec = inst.level_spec
    tier = inst.level_tier
    return {
        "id": species_id,
        "name": str(inst.name),
        "class_name": cls.__name__,
        "family": family,
        "level": int(inst.level),
        "level_range": [int(spec.level_range[0]), int(spec.level_range[1])],
        "tier": {"index": int(tier.index), "id": tier.id, "label": tier.label},
        "role": str(spec.role),
        "rank": str(spec.rank),
        "xp_reward": int(inst.xp_reward),
        "weaknesses": [
            {"element": el.value, "multiplier": mult}
            for el, mult in sorted(affinity_for(species_id, family).items(), key=lambda kv: -kv[1]) if mult > 1.0
        ],
        "resistances": [
            {"element": el.value, "multiplier": mult}
            for el, mult in sorted(affinity_for(species_id, family).items(), key=lambda kv: kv[1]) if mult < 1.0
        ],
        "description": (
            str(getattr(cls, "lore", "") or "").strip()
            or MONSTER_LORE.get(species_id, "").strip()
            or inspect.cleandoc(cls.__doc__ or "").strip()
        ),
        "default_temperament": str(inst.temperament),
        "temperament_locked": temperament_locked,
        "traits": {
            "indoor_allowed": bool(getattr(inst, "indoor_allowed", True)),
            "aquatic": bool(getattr(inst, "aquatic", False)),
            "can_cast_magic": bool(getattr(inst, "can_cast_magic", False)),
            "native_biomes": biomes,
        },
        "stats": stats,
        "equipment": equipment,
        "palette": palette,
        "part_count": part_count,
        "model": model_tree,
    }


# ---------------------------------------------------------------------------
# Biome metadata & miniature 3D diorama builders
# ---------------------------------------------------------------------------

_BIOME_META: dict[str, dict[str, Any]] = {
    "mesa": {
        "climate": "Arid Canyon",
        "region": "South-Central",
        "tagline": "Sun-baked red sandstone cliffs, turquoise canyon river, saguaro cacti, and the Sunken Sun Tomb.",
        "palette": [(224, 134, 78), (168, 76, 52), (54, 146, 80), (62, 182, 198)],
    },
    "valley": {
        "climate": "Temperate Forest",
        "region": "Far North",
        "tagline": "Lush emerald meadows, towering spruce and pine groves, winding streams, and cozy timber cabins.",
        "palette": [(72, 184, 108), (32, 124, 92), (194, 178, 134), (118, 198, 92)],
    },
    "alpine": {
        "climate": "Glacial Peaks",
        "region": "Far Northeast",
        "tagline": "Crisp snow-draped summits, frozen lake docks, blue frost-spruces, and the luminous Frostglow Shrine.",
        "palette": [(234, 244, 255), (114, 132, 160), (96, 212, 242), (34, 88, 104)],
    },
    "taiga": {
        "climate": "Subarctic Boreal",
        "region": "Far Southeast",
        "tagline": "Snow-dusted mossy forest floor, Frostpine Creek crossings, dense old-growth pines, and roaming bears.",
        "palette": [(220, 232, 240), (64, 124, 80), (30, 96, 78), (138, 96, 64)],
    },
    "prairie": {
        "climate": "Sunny Grassland",
        "region": "Central Borderlands",
        "tagline": "Wide rolling wheat-gold and sage hills dotted with wildflowers, autumn oaks, and pioneer covered wagons.",
        "palette": [(196, 184, 86), (154, 176, 82), (242, 182, 68), (244, 236, 218)],
    },
    "dwarven": {
        "climate": "Mountain Crags",
        "region": "Southwest Range",
        "tagline": "Terraced granite and ironstone ridges, timber mineheads, rail yards, and rich crystal ore veins.",
        "palette": [(122, 124, 132), (146, 126, 108), (76, 80, 90), (238, 178, 72)],
    },
    "fen": {
        "climate": "Misty Bog",
        "region": "Northwest Marsh",
        "tagline": "Boggy cypress marsh with raised wooden boardwalks, warm glowing marsh lanterns, lily pads, frogs, and red snakes.",
        "palette": [(58, 116, 76), (68, 76, 56), (72, 178, 174), (255, 214, 96)],
    },
    "badlands": {
        "climate": "Arid Steppes",
        "region": "Western Badlands",
        "tagline": "Pale fossilized tree stumps, bleached bones and ribcages, steaming turquoise geysers, and basking desert lizards.",
        "palette": [(196, 174, 140), (142, 114, 92), (72, 216, 224), (226, 236, 242)],
    },
    "coast": {
        "climate": "Sunny Coastline",
        "region": "Southern Bay",
        "tagline": "Warm sandy beaches, turquoise tidepools, a striped coastal lighthouse, wooden fishing pier, shipwreck, and beach crabs.",
        "palette": [(232, 212, 154), (56, 198, 224), (216, 68, 58), (246, 114, 128)],
    },
    "hollow": {
        "climate": "Twilight Moor",
        "region": "Southeast Grove",
        "tagline": "Indigo-violet mossy hills dotted with giant glowing toadstools, runed standing stones, and drifting will-o'-wisps.",
        "palette": [(68, 112, 118), (96, 78, 128), (68, 212, 216), (196, 112, 255)],
    },
    "caldera": {
        "climate": "Volcanic Crater",
        "region": "Far Southwest",
        "tagline": "Stepped obsidian basalt terraces, glowing magma fissures, ancient dwarven forge ruins, and high-tier volcanic veins.",
        "palette": [(48, 44, 54), (34, 28, 46), (248, 92, 28), (255, 206, 68)],
    },
    "dark_forest": {
        "climate": "Shaded Medieval Woodland",
        "region": "Far North (North of Emerald Valley & Lantern Fen)",
        "tagline": "Cozy shaded medieval forest of thick chocolate-brown trees, hollow-tree fortresses with royal-blue roofs and crimson pennants, and darker Brown Bears.",
        "palette": [(34, 138, 52), (94, 54, 28), (34, 96, 198), (206, 44, 44)],
    },
    "crownwatch": {
        "climate": "Highland Border Hamlet",
        "region": "Far Northeast (East of Dark Forest & North of Alpine Peaks)",
        "tagline": "Cobblestone medieval village of half-timbered Tudor townhouses, tall stone chimneys, market square, and red-and-blue heraldic pennants.",
        "palette": [(158, 164, 172), (212, 198, 168), (206, 44, 44), (34, 96, 198)],
    },
    "cinderstead": {
        "climate": "Comet-Struck Ruined Frontier Town",
        "region": "Far West (Elevated Shelf North of Obsidian Caldera)",
        "tagline": "Shattered half-timbered trade town blasted by a green Wyrdstone comet, with hovering crater rubble, blighted gardens, and rival scavengers.",
        "palette": [(76, 78, 82), (164, 158, 144), (44, 34, 28), (118, 246, 94)],
    },
}


def _diorama_part(
    model: str,
    pos: tuple[float, float, float],
    scale: tuple[float, float, float],
    rgb: tuple[int, int, int],
    rot: tuple[float, float, float] = (0.0, 0.0, 0.0),
    unlit: bool = False,
    alpha: float = 1.0,
) -> dict[str, Any]:
    node: dict[str, Any] = {
        "p": _round_vec(pos),
        "r": _round_vec(rot),
        "s": _round_vec(scale),
        "m": model,
        "c": [round(rgb[0] / 255.0, 4), round(rgb[1] / 255.0, 4), round(rgb[2] / 255.0, 4), round(alpha, 4)],
    }
    if unlit:
        node["u"] = True
    return node


def _add_pine(parts: list[dict[str, Any]], x: float, y: float, z: float, h: float, low_rgb: tuple[int, int, int], top_rgb: tuple[int, int, int]) -> None:
    parts.append(_diorama_part("cylinder", (x, y + h * 0.2, z), (0.14, h * 0.4, 0.14), (104, 72, 48)))
    parts.append(_diorama_part("cone", (x, y + h * 0.52, z), (h * 0.56, h * 0.52, h * 0.56), low_rgb))
    parts.append(_diorama_part("cone", (x, y + h * 0.80, z), (h * 0.42, h * 0.46, h * 0.42), top_rgb))
    parts.append(_diorama_part("cone", (x, y + h * 1.02, z), (h * 0.26, h * 0.34, h * 0.26), top_rgb))


def _add_campfire(parts: list[dict[str, Any]], x: float, y: float, z: float) -> None:
    parts.append(_diorama_part("cube", (x, y + 0.04, z), (0.34, 0.08, 0.10), (96, 62, 38), rot=(0, 28, 0)))
    parts.append(_diorama_part("cube", (x, y + 0.04, z), (0.34, 0.08, 0.10), (86, 54, 34), rot=(0, -32, 0)))
    parts.append(_diorama_part("cone", (x, y + 0.17, z), (0.18, 0.26, 0.18), (255, 138, 42), unlit=True))
    parts.append(_diorama_part("cone", (x, y + 0.15, z), (0.10, 0.18, 0.10), (255, 224, 96), unlit=True))


def _build_biome_diorama(biome_id: str) -> tuple[dict[str, Any], int]:
    """Construct a compact 3D diorama slice capturing each biome's signature palette & landmarks."""
    parts: list[dict[str, Any]] = []

    if biome_id == "mesa":
        # Layered red-rock island base + canyon riverbed
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (146, 66, 46)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.55, 0.16, 2.55), (210, 120, 68)))
        # Stepped mesa butte on back-left
        parts.append(_diorama_part("cube", (-0.62, 0.56, -0.58), (1.15, 0.40, 1.10), (186, 86, 56)))
        parts.append(_diorama_part("cube", (-0.68, 0.88, -0.64), (0.82, 0.28, 0.78), (206, 98, 64)))
        # Turquoise canyon river channel on front-right
        parts.append(_diorama_part("cube", (0.68, 0.36, 0.52), (0.95, 0.08, 1.45), (56, 178, 194), alpha=0.88))
        # Iconic Sandstone Arch
        parts.append(_diorama_part("cube", (-0.18, 0.72, 0.24), (0.24, 0.72, 0.26), (194, 94, 58)))
        parts.append(_diorama_part("cube", (0.56, 0.72, 0.02), (0.24, 0.72, 0.26), (194, 94, 58)))
        parts.append(_diorama_part("cube", (0.19, 1.12, 0.13), (1.06, 0.22, 0.28), (216, 118, 72), rot=(0, 16, 0)))
        # Saguaro cactus with blossoms
        parts.append(_diorama_part("cube", (-0.82, 0.68, 0.58), (0.14, 0.62, 0.14), (54, 146, 80)))
        parts.append(_diorama_part("cube", (-0.96, 0.70, 0.58), (0.18, 0.10, 0.08), (46, 130, 70)))
        parts.append(_diorama_part("cube", (-1.02, 0.82, 0.58), (0.10, 0.22, 0.10), (54, 146, 80)))
        parts.append(_diorama_part("cube", (-0.68, 0.76, 0.58), (0.16, 0.10, 0.08), (46, 130, 70)))
        parts.append(_diorama_part("cube", (-0.62, 0.86, 0.58), (0.10, 0.18, 0.10), (54, 146, 80)))
        parts.append(_diorama_part("cube", (-0.82, 1.02, 0.58), (0.10, 0.08, 0.10), (252, 116, 128), unlit=True))
        # Campfire + copper ore rock
        _add_campfire(parts, 0.14, 0.38, 0.76)
        parts.append(_diorama_part("cube", (0.86, 0.46, -0.72), (0.34, 0.24, 0.30), (144, 78, 56), rot=(0, 22, 0)))
        parts.append(_diorama_part("cube", (0.88, 0.56, -0.70), (0.16, 0.12, 0.16), (224, 134, 62), unlit=True))

    elif biome_id == "valley":
        # Emerald meadow base + gentle hill + stream
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (96, 78, 60)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (72, 184, 108)))
        parts.append(_diorama_part("cube", (-0.52, 0.44, -0.52), (1.32, 0.18, 1.24), (60, 166, 96)))
        # Winding stream + sandy bank
        parts.append(_diorama_part("cube", (0.62, 0.36, 0.22), (0.66, 0.08, 2.30), (66, 174, 214), rot=(0, -14, 0), alpha=0.88))
        # Pinewood Cabin
        parts.append(_diorama_part("cube", (-0.42, 0.76, -0.34), (0.76, 0.48, 0.64), (138, 92, 56)))
        parts.append(_diorama_part("cone", (-0.42, 1.18, -0.34), (1.02, 0.42, 0.90), (84, 52, 36), rot=(0, 45, 0)))
        parts.append(_diorama_part("cube", (-0.42, 0.72, -0.01), (0.18, 0.22, 0.04), (255, 206, 96), unlit=True))
        # Emerald pine grove
        _add_pine(parts, 0.86, 0.38, -0.76, 1.12, (26, 108, 68), (44, 148, 90))
        _add_pine(parts, -0.96, 0.38, 0.56, 0.96, (32, 124, 92), (58, 168, 122))
        _add_pine(parts, 0.08, 0.38, -0.96, 0.88, (20, 82, 56), (34, 118, 78))
        # Campfire + bright meadow flowers
        _add_campfire(parts, -0.22, 0.38, 0.56)
        for fx, fz, col in ((0.18, 0.82, (255, 214, 78)), (-0.72, 0.92, (246, 128, 152)), (0.98, 0.66, (162, 224, 255))):
            parts.append(_diorama_part("cube", (fx, 0.42, fz), (0.08, 0.08, 0.08), col, unlit=True))

    elif biome_id == "alpine":
        # Slate granite base + snowfield + frozen lake
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (96, 112, 138)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (234, 244, 255)))
        # Jagged alpine snow peak
        parts.append(_diorama_part("cone", (-0.64, 0.98, -0.64), (1.38, 1.24, 1.38), (114, 132, 160), rot=(0, 20, 0)))
        parts.append(_diorama_part("cone", (-0.64, 1.32, -0.64), (0.82, 0.64, 0.82), (240, 248, 255), rot=(0, 20, 0)))
        # Frozen lake corner + wooden dock
        parts.append(_diorama_part("cube", (0.58, 0.36, 0.58), (1.28, 0.08, 1.28), (124, 210, 242), alpha=0.90))
        parts.append(_diorama_part("cube", (0.14, 0.44, 0.64), (0.58, 0.07, 0.28), (126, 86, 56)))
        # Frostglow Shrine (stone pedestal + glowing cyan crystal)
        parts.append(_diorama_part("cube", (0.64, 0.48, -0.54), (0.48, 0.22, 0.48), (132, 148, 174)))
        parts.append(_diorama_part("cone", (0.64, 0.88, -0.54), (0.26, 0.60, 0.26), (92, 238, 255), unlit=True))
        # Snow-capped spruces
        _add_pine(parts, -0.88, 0.38, 0.52, 1.02, (30, 96, 78), (232, 244, 255))
        _add_pine(parts, 0.04, 0.38, -0.92, 0.86, (34, 88, 104), (218, 236, 252))

    elif biome_id == "taiga":
        # Patchwork snow & mossy forest ground
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (86, 102, 114)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (64, 124, 80)))
        parts.append(_diorama_part("cube", (-0.54, 0.34, -0.48), (1.36, 0.12, 1.38), (220, 232, 240)))
        parts.append(_diorama_part("cube", (0.68, 0.34, 0.68), (1.06, 0.12, 1.04), (200, 216, 228)))
        # Frostpine Creek + footbridge
        parts.append(_diorama_part("cube", (0.34, 0.38, 0.0), (0.48, 0.07, 2.48), (74, 152, 176), alpha=0.88))
        parts.append(_diorama_part("cube", (0.34, 0.46, 0.18), (0.76, 0.07, 0.34), (132, 92, 58)))
        # Trapper's Log Lodge
        parts.append(_diorama_part("cube", (-0.64, 0.64, -0.52), (0.74, 0.46, 0.58), (112, 76, 48)))
        parts.append(_diorama_part("cone", (-0.64, 1.04, -0.52), (0.98, 0.38, 0.84), (226, 238, 248), rot=(0, 45, 0)))
        parts.append(_diorama_part("cube", (-0.64, 0.62, -0.22), (0.16, 0.18, 0.04), (255, 192, 82), unlit=True))
        # Dense boreal pines
        _add_pine(parts, 0.92, 0.38, -0.78, 1.18, (24, 78, 64), (240, 248, 255))
        _add_pine(parts, 0.86, 0.38, 0.72, 0.92, (20, 82, 56), (44, 148, 90))
        _add_pine(parts, -0.92, 0.38, 0.66, 1.04, (30, 96, 78), (220, 232, 240))
        _add_campfire(parts, -0.34, 0.38, 0.52)

    elif biome_id == "prairie":
        # Rolling wheat-gold & sage swells
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (124, 96, 62)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (196, 184, 86)))
        parts.append(_diorama_part("cube", (-0.48, 0.38, -0.44), (1.36, 0.14, 1.32), (154, 176, 82)))
        parts.append(_diorama_part("cube", (0.64, 0.37, 0.56), (1.08, 0.10, 1.02), (182, 170, 76)))
        # Covered Wagon (Pioneer's Rest!)
        parts.append(_diorama_part("cube", (0.28, 0.58, -0.18), (0.86, 0.22, 0.48), (132, 86, 52), rot=(0, -18, 0)))
        parts.append(_diorama_part("cylinder", (0.28, 0.80, -0.18), (0.48, 0.82, 0.48), (244, 236, 218), rot=(0, -18, 90)))
        for wx, wz in ((0.02, 0.06), (0.54, -0.10), (-0.08, -0.34), (0.44, -0.50)):
            parts.append(_diorama_part("cylinder", (wx, 0.48, wz), (0.22, 0.06, 0.22), (88, 58, 36), rot=(90, -18, 0)))
        # Autumn golden oak / aspen trees
        parts.append(_diorama_part("cylinder", (-0.82, 0.64, -0.66), (0.14, 0.46, 0.14), (112, 76, 48)))
        parts.append(_diorama_part("sphere", (-0.82, 1.02, -0.66), (0.72, 0.56, 0.72), (218, 138, 46)))
        parts.append(_diorama_part("sphere", (-0.64, 1.14, -0.56), (0.46, 0.38, 0.46), (242, 182, 68)))
        _add_campfire(parts, -0.36, 0.38, 0.54)
        for fx, fz, col in ((0.84, 0.64, (255, 212, 74)), (-0.84, 0.74, (238, 124, 218)), (0.12, 0.88, (252, 116, 128))):
            parts.append(_diorama_part("cube", (fx, 0.42, fz), (0.09, 0.09, 0.09), col, unlit=True))

    elif biome_id == "dwarven":
        # Terraced granite-slate & ironstone crags
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (76, 80, 90)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (122, 124, 132)))
        parts.append(_diorama_part("cube", (-0.42, 0.52, -0.58), (1.56, 0.32, 1.24), (106, 110, 118)))
        parts.append(_diorama_part("cube", (0.64, 0.38, 0.46), (1.02, 0.14, 1.08), (146, 126, 108)))
        # Ironpeak Minehead Timber Arch + Dark Cavern Portal + Lantern
        parts.append(_diorama_part("cube", (-0.42, 0.94, -0.52), (0.72, 0.64, 0.42), (34, 36, 44)))
        parts.append(_diorama_part("cube", (-0.82, 0.96, -0.28), (0.16, 0.72, 0.16), (118, 78, 46)))
        parts.append(_diorama_part("cube", (-0.02, 0.96, -0.28), (0.16, 0.72, 0.16), (118, 78, 46)))
        parts.append(_diorama_part("cube", (-0.42, 1.32, -0.28), (1.04, 0.16, 0.20), (132, 88, 52)))
        parts.append(_diorama_part("cube", (-0.42, 1.18, -0.26), (0.12, 0.14, 0.12), (255, 198, 78), unlit=True))
        # Minecart rails leading out
        parts.append(_diorama_part("cube", (-0.58, 0.415, 0.46), (0.06, 0.04, 1.36), (156, 166, 178)))
        parts.append(_diorama_part("cube", (-0.26, 0.415, 0.46), (0.06, 0.04, 1.36), (156, 166, 178)))
        for rz in (0.05, 0.32, 0.59, 0.86):
            parts.append(_diorama_part("cube", (-0.42, 0.39, rz), (0.48, 0.03, 0.08), (104, 72, 46)))
        # Rich ore crystal clusters (Amethyst & Gold!)
        parts.append(_diorama_part("cube", (0.78, 0.56, -0.44), (0.34, 0.26, 0.30), (88, 92, 102)))
        parts.append(_diorama_part("cone", (0.78, 0.78, -0.44), (0.16, 0.34, 0.16), (194, 114, 248), unlit=True))
        parts.append(_diorama_part("cube", (0.64, 0.52, 0.68), (0.30, 0.22, 0.28), (94, 96, 106)))
        parts.append(_diorama_part("cube", (0.66, 0.64, 0.68), (0.14, 0.14, 0.14), (248, 202, 74), unlit=True))
        _add_campfire(parts, 0.14, 0.38, 0.56)

    elif biome_id == "fen":
        # Boggy peat & mossy marsh island with shallow channel
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (56, 64, 48)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (58, 116, 76)))
        parts.append(_diorama_part("cube", (0.0, 0.36, 0.0), (0.92, 0.07, 2.50), (64, 168, 162), alpha=0.88))
        # Raised wooden boardwalk crossing the bog + glowing marsh lanterns
        parts.append(_diorama_part("cube", (0.0, 0.48, 0.12), (2.10, 0.07, 0.54), (96, 74, 52)))
        for lx, lz in ((-0.68, -0.18), (0.68, 0.42)):
            parts.append(_diorama_part("cube", (lx, 0.80, lz), (0.08, 0.64, 0.08), (72, 56, 40)))
            parts.append(_diorama_part("cube", (lx, 1.02, lz + (0.12 if lz < 0 else -0.12)), (0.16, 0.20, 0.16), (255, 214, 96), unlit=True))
        # Moss-draped cypress swamp trees
        for cx, cz, ch in ((-0.88, -0.78, 1.05), (0.88, -0.68, 0.92)):
            parts.append(_diorama_part("cube", (cx, 0.38 + ch * 0.4, cz), (0.20, ch * 0.8, 0.20), (78, 62, 48)))
            parts.append(_diorama_part("cube", (cx, 0.38 + ch * 0.92, cz), (0.94, 0.30, 0.94), (54, 108, 68)))
            parts.append(_diorama_part("cube", (cx - 0.30, 0.38 + ch * 0.62, cz + 0.24), (0.08, 0.40, 0.08), (94, 148, 86)))
            parts.append(_diorama_part("cube", (cx + 0.28, 0.38 + ch * 0.60, cz - 0.22), (0.08, 0.36, 0.08), (94, 148, 86)))
        # Floating lily pads & marsh blossom
        parts.append(_diorama_part("cube", (0.14, 0.41, -0.76), (0.30, 0.03, 0.30), (62, 148, 76), rot=(0, 22, 0)))
        parts.append(_diorama_part("cube", (0.14, 0.45, -0.76), (0.10, 0.06, 0.10), (248, 178, 214), unlit=True))
        parts.append(_diorama_part("cube", (-0.12, 0.41, 0.84), (0.28, 0.03, 0.28), (62, 148, 76), rot=(0, -18, 0)))

    elif biome_id == "badlands":
        # Pale fossilized limestone base & stepped ridges
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (142, 114, 92)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (196, 174, 140)))
        parts.append(_diorama_part("cube", (-0.64, 0.50, -0.62), (1.12, 0.26, 1.06), (180, 158, 126)))
        # Steaming turquoise mineral geyser pool + rising steam puffs
        parts.append(_diorama_part("cube", (0.18, 0.43, 0.22), (1.02, 0.10, 0.92), (214, 198, 166)))
        parts.append(_diorama_part("cube", (0.18, 0.48, 0.22), (0.72, 0.06, 0.64), (72, 216, 224), unlit=True))
        parts.append(_diorama_part("cube", (0.12, 0.72, 0.24), (0.24, 0.20, 0.24), (226, 236, 242), rot=(0, 18, 0)))
        parts.append(_diorama_part("cube", (0.24, 0.98, 0.18), (0.32, 0.24, 0.32), (232, 240, 246), rot=(0, 42, 0)))
        # Pale petrified tree stumps & fallen fossilized log
        parts.append(_diorama_part("cube", (-0.72, 0.82, -0.58), (0.28, 0.48, 0.28), (196, 186, 166)))
        parts.append(_diorama_part("cube", (-0.72, 1.08, -0.58), (0.22, 0.06, 0.22), (162, 134, 114)))
        parts.append(_diorama_part("cube", (-0.76, 0.50, 0.62), (0.24, 0.22, 0.86), (186, 174, 154), rot=(0, 32, 0)))
        # Bleached horned skull, rib fragment & quartz crystal
        parts.append(_diorama_part("cube", (0.82, 0.50, -0.70), (0.48, 0.30, 0.44), (224, 214, 190), rot=(0, -24, 0)))
        parts.append(_diorama_part("cube", (0.74, 0.46, -0.44), (0.28, 0.18, 0.28), (242, 234, 214), rot=(0, -24, 0)))
        parts.append(_diorama_part("cube", (0.58, 0.62, -0.78), (0.24, 0.10, 0.10), (188, 176, 152), rot=(0, -24, 28)))
        parts.append(_diorama_part("cube", (1.06, 0.62, -0.62), (0.24, 0.10, 0.10), (188, 176, 152), rot=(0, -24, -28)))
        parts.append(_diorama_part("cone", (0.86, 0.58, 0.76), (0.18, 0.34, 0.18), (236, 244, 255), unlit=True))

    elif biome_id == "coast":
        # Sandy beach sloping into a shimmering turquoise bay
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (176, 156, 108)))
        parts.append(_diorama_part("cube", (0.0, 0.30, -0.42), (2.56, 0.16, 1.72), (232, 212, 154)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.78), (2.52, 0.12, 1.00), (56, 198, 224), alpha=0.88))
        # Red-and-white striped Coastal Lighthouse + glowing beacon
        parts.append(_diorama_part("cube", (0.64, 0.46, -0.58), (0.58, 0.18, 0.58), (132, 136, 146)))
        parts.append(_diorama_part("cube", (0.64, 0.72, -0.58), (0.44, 0.34, 0.44), (238, 240, 244)))
        parts.append(_diorama_part("cube", (0.64, 1.04, -0.58), (0.38, 0.30, 0.38), (216, 68, 58)))
        parts.append(_diorama_part("cube", (0.64, 1.32, -0.58), (0.32, 0.26, 0.32), (238, 240, 244)))
        parts.append(_diorama_part("cube", (0.64, 1.56, -0.58), (0.24, 0.22, 0.24), (255, 236, 132), unlit=True))
        parts.append(_diorama_part("cone", (0.64, 1.78, -0.58), (0.36, 0.24, 0.36), (196, 56, 48)))
        # Wooden Fishing Pier jutting into the bay
        parts.append(_diorama_part("cube", (0.58, 0.44, 0.52), (0.42, 0.06, 1.24), (148, 108, 68)))
        # Half-buried tilted wooden Shipwreck + snapped mast
        parts.append(_diorama_part("cube", (-0.72, 0.48, 0.32), (0.52, 0.28, 1.08), (108, 74, 46), rot=(8, 24, -14)))
        parts.append(_diorama_part("cube", (-0.74, 0.86, 0.28), (0.08, 0.68, 0.08), (94, 64, 40), rot=(0, 24, 10)))
        # Vibrant coral clusters
        for cx, cz, col in ((-0.26, 0.94, (246, 114, 128)), (1.02, 0.86, (248, 168, 72)), (-1.04, -0.44, (76, 214, 188))):
            parts.append(_diorama_part("cube", (cx, 0.44, cz), (0.18, 0.20, 0.18), col))

    elif biome_id == "hollow":
        # Twilight indigo-teal & violet mossy turf
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (56, 62, 82)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (68, 112, 118)))
        parts.append(_diorama_part("cube", (-0.52, 0.35, -0.48), (1.32, 0.10, 1.28), (96, 78, 128)))
        # Giant bioluminescent toadstools (teal, violet & magenta caps!)
        for mx, mz, mh, cap_rgb, spot_rgb in (
            (-0.62, -0.52, 0.92, (68, 212, 216), (174, 252, 250)),
            (0.68, -0.44, 1.08, (162, 92, 236), (236, 188, 255)),
            (-0.48, 0.68, 0.72, (224, 88, 174), (255, 198, 234)),
        ):
            parts.append(_diorama_part("cube", (mx, 0.38 + mh * 0.4, mz), (0.20, mh * 0.8, 0.20), (222, 216, 206)))
            parts.append(_diorama_part("cube", (mx, 0.38 + mh * 0.86, mz), (0.86, 0.22, 0.86), cap_rgb))
            parts.append(_diorama_part("cube", (mx, 0.38 + mh * 1.02, mz), (0.58, 0.14, 0.58), cap_rgb))
            parts.append(_diorama_part("cube", (mx + 0.18, 0.38 + mh * 1.02 + 0.075, mz + 0.14), (0.14, 0.05, 0.14), spot_rgb, unlit=True))
        # Ancient cyan-runed standing stones + floating Will-o'-Wisp orbs
        for sx, sz in ((0.64, 0.64), (0.04, 0.88)):
            parts.append(_diorama_part("cube", (sx, 0.72, sz), (0.22, 0.68, 0.16), (78, 86, 108)))
            parts.append(_diorama_part("cube", (sx, 0.82, sz), (0.24, 0.10, 0.18), (88, 242, 232), unlit=True))
        parts.append(_diorama_part("cube", (0.04, 1.04, 0.08), (0.14, 0.14, 0.14), (222, 255, 252), rot=(45, 45, 0), unlit=True))
        parts.append(_diorama_part("cube", (0.28, 0.92, -0.18), (0.12, 0.12, 0.12), (248, 224, 255), rot=(45, 45, 0), unlit=True))

    elif biome_id == "caldera":
        # Volcanic charcoal basalt base + stepped obsidian rim
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (34, 28, 42)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (48, 44, 54)))
        parts.append(_diorama_part("cube", (-0.54, 0.50, -0.58), (1.36, 0.28, 1.18), (62, 46, 52)))
        # Emberforge Caldera Ruins (volcanic forge hearth + obsidian anvil)
        parts.append(_diorama_part("cube", (-0.42, 0.84, -0.52), (0.82, 0.48, 0.42), (58, 52, 66)))
        parts.append(_diorama_part("cube", (-0.42, 0.80, -0.30), (0.46, 0.26, 0.12), (255, 116, 36), unlit=True))
        parts.append(_diorama_part("cube", (-0.42, 0.72, 0.08), (0.30, 0.22, 0.20), (34, 34, 42)))
        # Glowing molten magma fissures across the basalt floor
        parts.append(_diorama_part("cube", (0.44, 0.40, 0.34), (0.22, 0.05, 1.18), (248, 92, 28), rot=(0, 32, 0), unlit=True))
        parts.append(_diorama_part("cube", (0.44, 0.42, 0.34), (0.10, 0.04, 0.98), (255, 206, 68), rot=(0, 32, 0), unlit=True))
        parts.append(_diorama_part("cube", (-0.64, 0.40, 0.72), (0.88, 0.05, 0.18), (248, 92, 28), rot=(0, -18, 0), unlit=True))
        # Orc-held lava crag: stepped basalt peak with a molten crater and a lava spill
        for w, y, h, rgb in ((0.72, 0.53, 0.30, (46, 36, 38)), (0.52, 0.83, 0.30, (60, 46, 44)), (0.34, 1.13, 0.30, (74, 54, 46))):
            parts.append(_diorama_part("cube", (0.82, y, -0.74), (w, h, w), rgb))
            parts.append(_diorama_part("cube", (0.82, y, -0.74 + w * 0.5 + 0.02), (0.08, h, 0.03), (248, 92, 28), unlit=True))
        parts.append(_diorama_part("cube", (0.82, 1.31, -0.74), (0.20, 0.06, 0.20), (255, 160, 48), unlit=True))
    elif biome_id == "dark_forest":
        # Deep forest-green mossy base + thick brown hollow tree keep + blue roof + crimson flag + campfire
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (28, 84, 36)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (38, 108, 46)))
        # Thick brown hollow tree tower + grey stone battlements
        parts.append(_diorama_part("cube", (-0.52, 0.96, -0.35), (0.64, 1.15, 0.64), (94, 54, 28)))
        parts.append(_diorama_part("cube", (-0.52, 1.62, -0.35), (0.76, 0.34, 0.76), (158, 162, 168)))
        parts.append(_diorama_part("cube", (-0.98, 1.24, -0.35), (0.48, 0.12, 0.62), (34, 96, 198), rot=(0, 0, 32)))
        parts.append(_diorama_part("cube", (-0.06, 1.24, -0.35), (0.48, 0.12, 0.62), (34, 96, 198), rot=(0, 0, -32)))
        parts.append(_diorama_part("cube", (-0.72, 2.02, -0.58), (0.05, 0.48, 0.05), (70, 40, 22)))
        parts.append(_diorama_part("cube", (-0.54, 2.18, -0.58), (0.34, 0.14, 0.03), (206, 44, 44)))
        # Lush blocky woodland canopy pads
        parts.append(_diorama_part("cube", (0.62, 0.84, -0.45), (0.42, 0.95, 0.42), (74, 42, 22)))
        parts.append(_diorama_part("cube", (0.62, 1.44, -0.45), (1.05, 0.32, 1.00), (34, 138, 52)))
        parts.append(_diorama_part("cube", (0.62, 1.72, -0.45), (0.74, 0.26, 0.72), (50, 164, 64)))
        # Cozy glowing campfire in the clearing
        parts.append(_diorama_part("cube", (0.05, 0.46, 0.62), (0.28, 0.22, 0.28), (255, 168, 48), unlit=True))
    elif biome_id == "crownwatch":
        # Highland meadow base + pale cobblestone lane + half-timbered Tudor house + red & blue pennants
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (98, 124, 62)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (112, 138, 72)))
        parts.append(_diorama_part("cube", (0.0, 0.39, 0.0), (0.72, 0.04, 2.52), (158, 164, 172)))
        # Half-timbered Tudor house on left of lane
        parts.append(_diorama_part("cube", (-0.68, 0.72, -0.10), (0.82, 0.64, 0.88), (96, 102, 106)))
        parts.append(_diorama_part("cube", (-0.68, 1.32, -0.10), (0.94, 0.60, 0.98), (212, 198, 168)))
        parts.append(_diorama_part("cube", (-0.68, 1.84, -0.32), (1.02, 0.12, 0.68), (102, 122, 142), rot=(-36, 0, 0)))
        parts.append(_diorama_part("cube", (-0.68, 1.84, 0.12), (1.02, 0.12, 0.68), (102, 122, 142), rot=(36, 0, 0)))
        parts.append(_diorama_part("cube", (-0.42, 2.08, -0.26), (0.22, 0.62, 0.22), (72, 78, 84)))
        # Red & blue medieval heraldic pennants flanking the cobbled street
        parts.append(_diorama_part("cube", (0.58, 0.98, 0.42), (0.06, 1.18, 0.06), (76, 52, 34)))
        parts.append(_diorama_part("cube", (0.80, 1.42, 0.42), (0.44, 0.18, 0.03), (206, 44, 44)))
        parts.append(_diorama_part("cube", (0.58, 0.98, -0.52), (0.06, 1.18, 0.06), (76, 52, 34)))
        parts.append(_diorama_part("cube", (0.80, 1.42, -0.52), (0.44, 0.18, 0.03), (34, 96, 198)))
        parts.append(_diorama_part("cube", (0.96, 0.70, -0.58), (0.24, 0.64, 0.24), (54, 40, 74)))
        parts.append(_diorama_part("cone", (0.84, 0.60, 0.78), (0.18, 0.36, 0.18), (194, 114, 248), unlit=True))
        parts.append(_diorama_part("cube", (-1.02, 0.50, 0.48), (0.24, 0.20, 0.24), (248, 202, 74), unlit=True))
    elif biome_id == "cinderstead":
        # Charred ash-slate ground, sunken impact crater, leaning Wyrdstone comet spire, hovering rubble & ruined gable
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (54, 56, 60)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (76, 78, 82)))
        # Leaning dark meteorite spire + glowing green Wyrdstone veins
        parts.append(_diorama_part("cube", (0.10, 0.86, 0.05), (0.48, 1.05, 0.44), (38, 42, 40), rot=(12, 18, -10)))
        parts.append(_diorama_part("cube", (0.14, 1.48, 0.06), (0.20, 0.48, 0.20), (142, 255, 104), rot=(12, 18, -10), unlit=True))
        parts.append(_diorama_part("cube", (-0.18, 0.72, 0.28), (0.18, 0.42, 0.18), (86, 224, 78), rot=(-14, 12, 16), unlit=True))
        # Blast-tilted half-timbered ruined house shell
        parts.append(_diorama_part("cube", (-0.82, 0.68, -0.52), (0.78, 0.58, 0.76), (76, 78, 82), rot=(0, 12, 4)))
        parts.append(_diorama_part("cube", (-0.84, 1.18, -0.52), (0.72, 0.48, 0.70), (164, 158, 144), rot=(0, 12, 4)))
        parts.append(_diorama_part("cube", (-0.58, 1.38, -0.68), (0.18, 0.82, 0.18), (94, 84, 78), rot=(0, 12, 4)))
        # Hovering rubble chunk & green lantern post
        parts.append(_diorama_part("cube", (0.86, 1.24, -0.42), (0.24, 0.20, 0.22), (86, 88, 92), rot=(18, 28, -14)))
        parts.append(_diorama_part("cube", (0.84, 0.78, 0.64), (0.06, 0.78, 0.06), (44, 34, 28)))
        parts.append(_diorama_part("cube", (0.84, 1.24, 0.64), (0.16, 0.18, 0.16), (142, 255, 104), unlit=True))

    else:
        # Generic fallback diorama for any future biome added to FAST_TRAVEL_SPOTS
        parts.append(_diorama_part("cube", (0.0, 0.12, 0.0), (2.7, 0.24, 2.7), (100, 92, 84)))
        parts.append(_diorama_part("cube", (0.0, 0.30, 0.0), (2.56, 0.16, 2.56), (146, 164, 122)))
        _add_campfire(parts, 0.0, 0.38, 0.0)

    root = {
        "p": [0.0, 0.0, 0.0],
        "r": [0.0, 0.0, 0.0],
        "s": [1.0, 1.0, 1.0],
        "ch": parts,
    }
    return root, len(parts)


def _extract_biomes(monsters_payload: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Auto-discover all overworld biomes from `world.overworld_data` & `world.atmosphere`."""
    from assets.colors import paint_swatch_dict
    from world.atmosphere import _BIOME_MODS, sample_sky_state
    from world.overworld_data import FAST_TRAVEL_SPOTS, WorldData, dominant_biome

    world = WorldData(seed=42)

    # Map spawned monsters & native_biomes -> biome_id
    biome_monster_ids: dict[str, set[str]] = {bid: set() for bid in FAST_TRAVEL_SPOTS}
    for m in world.monsters:
        if getattr(m, "was_locked", False):
            continue
        bid = dominant_biome(m.x, m.z)
        if bid in biome_monster_ids:
            biome_monster_ids[bid].add(m.species_id)
    for m_entry in monsters_payload:
        for nb in m_entry.get("traits", {}).get("native_biomes", []):
            if nb in biome_monster_ids:
                biome_monster_ids[nb].add(m_entry["id"])

    # Map enterable landmarks (tombs/dungeons & enterable buildings) & ore deposits -> biome_id
    biome_landmarks: dict[str, list[dict[str, Any]]] = {bid: [] for bid in FAST_TRAVEL_SPOTS}
    for lm in world.landmarks:
        if lm.biome in biome_landmarks:
            biome_landmarks[lm.biome].append({"id": lm.id, "name": lm.name, "kind": getattr(lm, "kind", "building")})

    biome_ores: dict[str, list[str]] = {bid: [] for bid in FAST_TRAVEL_SPOTS}
    for dep in world.ore_deposits:
        if dep.biome in biome_ores and dep.deposit_type not in biome_ores[dep.biome]:
            biome_ores[dep.biome].append(dep.deposit_type)

    monster_name_map = {m["id"]: m["name"] for m in monsters_payload}

    biomes: list[dict[str, Any]] = []
    for biome_id, spot in FAST_TRAVEL_SPOTS.items():
        meta = _BIOME_META.get(biome_id, {})
        mod = _BIOME_MODS.get(biome_id, {})
        fog_range = mod.get("fog_range", (40.0, 130.0))

        # Sample midday sky state for this biome across all registered biomes
        sky = sample_sky_state(12.0, weights_by_biome={biome_id: 1.0})

        diorama_model, part_count = _build_biome_diorama(biome_id)
        palette = meta.get("palette", [(160, 150, 140)])

        native_monsters = [
            {"id": mid, "name": monster_name_map.get(mid, mid)}
            for mid in sorted(biome_monster_ids.get(biome_id, set()))
        ]

        biomes.append({
            "id": biome_id,
            "name": spot.label,
            "climate": meta.get("climate", "Overworld Zone"),
            "region": meta.get("region", "Overworld"),
            "description": meta.get("tagline", f"Explore the {spot.label} biome of Mesa Adventure."),
            "coordinates": {"x": round(spot.x, 1), "z": round(spot.z, 1)},
            "landmarks": biome_landmarks.get(biome_id, []),
            "ores": biome_ores.get(biome_id, []),
            "monsters": native_monsters,
            "atmosphere": {
                "sky_zenith": [round(c) for c in sky.zenith],
                "sky_horizon": [round(c) for c in sky.horizon],
                "sky_zenith_paint": paint_swatch_dict(sky.zenith)["name"],
                "sky_horizon_paint": paint_swatch_dict(sky.horizon)["name"],
                "fog_near": round(float(fog_range[0]), 1),
                "fog_far": round(float(fog_range[1]), 1),
            },
            "palette": list({sw["name"]: sw for sw in (paint_swatch_dict(rgb) for rgb in palette)}.values()),
            "part_count": part_count,
            "model": diorama_model,
        })

    return biomes


def _extract_professions() -> list[dict[str, Any]]:
    """Auto-discover Fishing, Mining, Herbalism, Cooking & Alchemy catalogs and build both Normal and Shiny 3D specimen models."""
    from assets.professions.core import RARITY_XP
    from assets.professions.fishing import FISH_CATALOG
    from assets.professions.fishing_visuals import create_fish_entity
    from assets.professions.herbalism import HERB_CATALOG
    from assets.professions.herbalism_visuals import create_herb_entity
    from assets.professions.mining import DEPOSIT_TYPES, MINERAL_CATALOG
    from assets.professions.mining_visuals import create_mineral_entity

    items: list[dict[str, Any]] = []

    for fish in FISH_CATALOG:
        n_root, _, _ = create_fish_entity(fish, parent=_ShimEntity(name="f_n"), scale=1.0, is_shiny=False)
        s_root, _, _ = create_fish_entity(fish, parent=_ShimEntity(name="f_s"), scale=1.0, is_shiny=True)
        n_tree, n_parts = _serialize_entity(n_root, set())
        s_tree, _ = _serialize_entity(s_root, set())
        items.append({
            "id": fish.id,
            "name": fish.name,
            "profession": "fishing",
            "rarity": fish.rarity,
            "xp": int(RARITY_XP.get(fish.rarity, 10)),
            "biome": fish.biome,
            "description": fish.lore,
            "measure_label": "Length",
            "measure_unit": "cm",
            "min_measure": round(float(fish.min_cm), 1),
            "max_measure": round(float(fish.max_cm), 1),
            "shape": fish.body_shape,
            "active_phases": list(fish.preferred_phases) if fish.preferred_phases else ["ANY"],
            "has_shiny": True,
            "palette": _extract_model_palette(n_tree),
            "shiny_palette": _extract_model_palette(s_tree),
            "part_count": n_parts,
            "model": n_tree,
            "shiny_model": s_tree,
        })

    for mineral in MINERAL_CATALOG:
        n_root, _ = create_mineral_entity(mineral, parent=_ShimEntity(name="m_n"), scale=1.0, is_shiny=False)
        s_root, _ = create_mineral_entity(mineral, parent=_ShimEntity(name="m_s"), scale=1.0, is_shiny=True)
        n_tree, n_parts = _serialize_entity(n_root, set())
        s_tree, _ = _serialize_entity(s_root, set())
        dep_info = DEPOSIT_TYPES.get(mineral.deposit_type)
        items.append({
            "id": mineral.id,
            "name": mineral.name,
            "profession": "mining",
            "rarity": mineral.rarity,
            "xp": int(RARITY_XP.get(mineral.rarity, 10)),
            "biome": mineral.biome,
            "description": mineral.lore,
            "measure_label": "Weight",
            "measure_unit": "ct",
            "min_measure": round(float(mineral.min_ct), 1),
            "max_measure": round(float(mineral.max_ct), 1),
            "shape": mineral.shape,
            "deposit_type": mineral.deposit_type,
            "deposit_label": dep_info.label if dep_info is not None else mineral.deposit_type.title(),
            "has_shiny": True,
            "palette": _extract_model_palette(n_tree),
            "shiny_palette": _extract_model_palette(s_tree),
            "part_count": n_parts,
            "model": n_tree,
            "shiny_model": s_tree,
        })

    for herb in HERB_CATALOG:
        n_root, _ = create_herb_entity(herb, parent=_ShimEntity(name="h_n"), scale=1.0, is_shiny=False)
        s_root, _ = create_herb_entity(herb, parent=_ShimEntity(name="h_s"), scale=1.0, is_shiny=True)
        n_tree, n_parts = _serialize_entity(n_root, set())
        s_tree, _ = _serialize_entity(s_root, set())
        items.append({
            "id": herb.id,
            "name": herb.name,
            "profession": "herbalism",
            "species": herb.species,
            "rarity": herb.rarity,
            "xp": int(RARITY_XP.get(herb.rarity, 10)),
            "biome": herb.biome,
            "description": herb.lore,
            "measure_label": "Weight",
            "measure_unit": "g",
            "min_measure": round(float(herb.min_g), 1),
            "max_measure": round(float(herb.max_g), 1),
            "shape": herb.shape,
            "has_shiny": True,
            "palette": _extract_model_palette(n_tree),
            "shiny_palette": _extract_model_palette(s_tree),
            "part_count": n_parts,
            "model": n_tree,
            "shiny_model": s_tree,
        })

    from assets.professions.cooking import DISH_CATALOG, ingredient_name
    from assets.professions.cooking_visuals import create_dish_entity

    for dish in DISH_CATALOG:
        n_root, _ = create_dish_entity(dish, parent=_ShimEntity(name="d_n"), scale=1.0, is_shiny=False)
        s_root, _ = create_dish_entity(dish, parent=_ShimEntity(name="d_s"), scale=1.0, is_shiny=True)
        n_tree, n_parts = _serialize_entity(n_root, set())
        s_tree, _ = _serialize_entity(s_root, set())
        items.append({
            "id": dish.id,
            "name": dish.name,
            "profession": "cooking",
            "rarity": dish.rarity,
            "xp": int(RARITY_XP.get(dish.rarity, 10)),
            "biome": dish.biome,
            "description": dish.lore,
            "measure_label": "Heals (Normal / Masterwork)",
            "measure_unit": "HP",
            "min_measure": int(dish.heal_hp),
            "max_measure": int(dish.masterwork_hp),
            "shape": "stew",
            "recipe": " + ".join(f"{q}x {ingredient_name(sid)}" for sid, q in dish.ingredients),
            "ingredients": [{"id": sid, "name": ingredient_name(sid), "count": q} for sid, q in dish.ingredients],
            "min_level": dish.min_level,
            "has_shiny": True,
            "palette": _extract_model_palette(n_tree),
            "shiny_palette": _extract_model_palette(s_tree),
            "part_count": n_parts,
            "model": n_tree,
            "shiny_model": s_tree,
        })

    from assets.professions.alchemy import POTION_CATALOG, potion_duration, potion_heal
    from assets.professions.alchemy_visuals import create_potion_entity

    for pot in POTION_CATALOG:
        n_root, _ = create_potion_entity(pot, parent=_ShimEntity(name="p_n"), scale=1.0, is_shiny=False)
        s_root, _ = create_potion_entity(pot, parent=_ShimEntity(name="p_s"), scale=1.0, is_shiny=True)
        n_tree, n_parts = _serialize_entity(n_root, set())
        s_tree, _ = _serialize_entity(s_root, set())
        dur = potion_duration(pot, 1, False)
        elixir = potion_duration(pot, 3, False)
        items.append({
            "id": pot.id,
            "name": pot.name,
            "profession": "alchemy",
            "rarity": pot.rarity,
            "xp": int(RARITY_XP.get(pot.rarity, 10)),
            "biome": pot.family,
            "description": pot.lore,
            "measure_label": "Restores (Draught / Elixir)" if pot.is_instant else "Lasts (Draught / Elixir)",
            "measure_unit": "HP" if pot.is_instant else "sec",
            "min_measure": int(potion_heal(pot, 1, False)) if pot.is_instant else int(dur),
            "max_measure": int(potion_heal(pot, 3, False)) if pot.is_instant else int(elixir),
            "shape": "potion",
            "recipe": pot.recipe_hint() + " (aspects)",
            "ingredients": [{"id": a, "name": a.title(), "count": n} for a, n in pot.reqs],
            "min_level": pot.min_level,
            "has_shiny": True,
            "palette": _extract_model_palette(n_tree),
            "shiny_palette": _extract_model_palette(s_tree),
            "part_count": n_parts,
            "model": n_tree,
            "shiny_model": s_tree,
        })

    from assets.professions.forgecraft import FORGE_RECIPES, catalyst_label
    from assets.professions.forgecraft_visuals import create_forge_entity

    for rec in FORGE_RECIPES:
        n_root, _ = create_forge_entity(rec, parent=_ShimEntity(name="fg_n"), scale=1.0, is_shiny=False)
        s_root, _ = create_forge_entity(rec, parent=_ShimEntity(name="fg_s"), scale=1.0, is_shiny=True)
        n_tree, n_parts = _serialize_entity(n_root, set())
        s_tree, _ = _serialize_entity(s_root, set())
        dep_parts = [f"{qty}x {DEPOSIT_TYPES[d].label if d in DEPOSIT_TYPES else d.title()}" for d, qty in rec.deposits]
        if rec.requires_catalyst:
            dep_parts.append(f"1x {catalyst_label(rec.requires_catalyst)}")
        if rec.kind in ("ammo", "gem"):
            m_label, m_unit = "Yield (Normal / Masterwork)", "pcs"
            m_min, m_max = int(rec.ammo_qty), int(rec.mw_ammo_qty)
        elif rec.kind == "crystal":
            m_label, m_unit = "Staff Recharge (Normal / MW)", "charges"
            m_min, m_max = int(rec.staff_recharge), int(rec.mw_staff_recharge)
        else:
            m_label, m_unit = "Duration (Normal / MW)", "sec"
            m_min, m_max = int(rec.duration_s), int(round(rec.duration_s * 1.5))
        items.append({
            "id": rec.id,
            "name": rec.name,
            "profession": "forging",
            "rarity": rec.rarity,
            "xp": int(RARITY_XP.get(rec.rarity, 10)),
            "biome": rec.kind,
            "description": rec.description,
            "measure_label": m_label,
            "measure_unit": m_unit,
            "min_measure": m_min,
            "max_measure": m_max,
            "shape": rec.kind,
            "recipe": " + ".join(dep_parts),
            "ingredients": [{"id": d, "name": DEPOSIT_TYPES[d].label if d in DEPOSIT_TYPES else d.title(), "count": qty} for d, qty in rec.deposits]
            + ([{"id": rec.requires_catalyst, "name": catalyst_label(rec.requires_catalyst), "count": 1}] if rec.requires_catalyst else []),
            "min_level": rec.min_level,
            "has_shiny": True,
            "palette": _extract_model_palette(n_tree),
            "shiny_palette": _extract_model_palette(s_tree),
            "part_count": n_parts,
            "model": n_tree,
            "shiny_model": s_tree,
        })

    return items


_STATUS_WIKI_TARGET_STYLES = ("frail_shards", "silence_seal", "sleep_zzz", "dread_eyes", "charm_hearts", "dispel_burst")


def _wiki_status_fx(style: str, base: tuple[int, int, int], hi: tuple[int, int, int], head_y: float = 2.34) -> tuple[dict[str, Any], int]:
    """Blocky animated FX tree (animated by wiki/app.js) for the affliction spells; returns `(group, part_count)`."""
    import math as _m

    def col(rgb: tuple[int, int, int], a: float = 0.95) -> list[float]:
        return [round(rgb[0] / 255.0, 4), round(rgb[1] / 255.0, 4), round(rgb[2] / 255.0, 4), a]

    def cube(p, sc, rgb, a=0.95, r=(0, 0, 0)) -> dict[str, Any]:
        return {"m": "cube", "p": [round(v, 4) for v in p], "r": list(r), "s": [round(v, 4) for v in sc], "c": col(rgb, a), "u": True}

    def group(p, ch, fx: str | None = None) -> dict[str, Any]:
        g: dict[str, Any] = {"p": [round(v, 4) for v in p], "r": [0, 0, 0], "s": [1, 1, 1], "ch": ch}
        if fx:
            g["fx"] = fx
        return g

    if style == "venom_bolt":  # toxic bubbles boiling up where the bolt lands
        ch = [cube((0, 0, 0), (0.17, 0.17, 0.17), base if i % 2 == 0 else hi, 0.9, (20 * i, 35 * i, 0)) for i in range(8)]
        return group((0.0, 0.0, 1.5), ch, "status_poison"), len(ch)
    if style == "venom_mist":  # rolling emerald bank: floor, 14 puffs, 9 bubbles
        ch = [cube((0, 0.01, 0), (3.6, 0.014, 3.6), base, 0.45)]
        for i in range(14):
            a = i * _m.tau / 14.0
            d = 0.35 + 1.15 * (((i * 37) % 10) / 10.0)
            ch.append(cube((_m.cos(a) * d, 0.3, _m.sin(a) * d), (0.9, 0.5, 0.9), base if i % 2 == 0 else hi, 0.42, (0, a * 57.0, 0)))
        for i in range(9):
            ch.append(cube((0, 0.2, 0), (0.15, 0.15, 0.15), hi, 0.9))
        return group((0.0, 0.02, 1.5), ch, "venom_mist"), len(ch)
    if style == "frail_shards":
        ch = [cube((0, 0, 0), (0.05, 0.34, 0.05), base if i % 2 == 0 else hi, 0.9, (0, 0, 28)) for i in range(6)]
        ch.append(cube((0, 0.03, 0), (1.25, 0.02, 0.075), hi, 0.6, (0, 45, 0)))
        ch.append(cube((0, 0.05, 0), (1.25, 0.02, 0.075), base, 0.6, (0, -45, 0)))
        return group((0, 0, 0), ch, "status_frailty"), len(ch)
    if style == "silence_seal":
        ch = [
            cube((_m.cos(j * _m.tau / 12) * 0.30, _m.sin(j * _m.tau / 12) * 0.30, 0.0), (0.085, 0.085, 0.06), base, 0.95, (0, 0, j * 30))
            for j in range(12)
        ]
        ch.append(cube((0, 0, 0.045), (0.78, 0.075, 0.05), hi, 0.98, (0, 0, -45)))
        return group((0, head_y, 0), ch, "status_silence"), len(ch)
    if style == "sleep_zzz":
        ch = [
            group(
                (0, 0, 0),
                [cube((0, 0.11, 0), (0.24, 0.05, 0.05), hi), cube((0, -0.11, 0), (0.24, 0.05, 0.05), hi), cube((0, 0, 0), (0.30, 0.05, 0.05), base, 0.95, (0, 0, -38))],
            )
            for _ in range(3)
        ]
        return group((0, 0, 0), ch, "status_sleep"), 9
    if style == "dread_eyes":
        eyes = group(
            (0, head_y, 0),
            [cube((sx, 0, 0), (0.19, 0.25, 0.05), hi) for sx in (-0.15, 0.15)] + [cube((sx, 0, 0.04), (0.06, 0.08, 0.04), (20, 14, 30)) for sx in (-0.15, 0.15)],
        )
        drops = [cube((0.4, head_y - 0.2, 0), (0.06, 0.12, 0.06), (120, 190, 255)) for _ in range(3)]
        return group((0, 0, 0), [eyes] + drops, "status_dread"), 7
    if style == "charm_hearts":
        def heart(hot):
            return group(
                (0, 0, 0),
                [cube((-0.065, 0.075, 0), (0.12, 0.12, 0.06), hot), cube((0.065, 0.075, 0), (0.12, 0.12, 0.06), hot),
                 cube((0, 0, 0), (0.26, 0.11, 0.06), hot), cube((0, -0.085, 0), (0.14, 0.08, 0.06), hot),
                 cube((0, -0.14, 0), (0.05, 0.05, 0.06), hot), cube((-0.07, 0.085, 0.04), (0.04, 0.04, 0.03), hi)],
            )

        return group((0, 0, 0), [heart(base), heart((255, 150, 196)), heart(base)], "status_charm"), 18
    if style == "dispel_burst":
        ch = [cube((0, 0, 0), (1.0, 0.04, 1.0), base if i % 2 == 0 else hi, 0.7, (0, 45 * i, 0)) for i in range(3)]
        ch += [cube((0, 0, 0), (0.1, 0.1, 0.1), hi, 0.95, (30 * i, 20 * i, 0)) for i in range(10)]
        return group((0, 1.0, 0), ch, "dispel_burst"), len(ch)
    return group((0, 0, 0), []), 0


class _SpellFxCtx:
    """Shared geometry & palette context passed to spell 3D FX builders."""

    __slots__ = ("cr", "cg", "cb", "kr", "kg", "kb", "is_tall", "cast_x", "cast_y", "cast_z", "aura_style")

    def __init__(
        self,
        cr: float, cg: float, cb: float,
        kr: float, kg: float, kb: float,
        is_tall: bool,
        cast_x: float, cast_y: float, cast_z: float,
        aura_style: str,
    ) -> None:
        self.cr, self.cg, self.cb = cr, cg, cb
        self.kr, self.kg, self.kb = kr, kg, kb
        self.is_tall = is_tall
        self.cast_x, self.cast_y, self.cast_z = cast_x, cast_y, cast_z
        self.aura_style = aura_style


def _fx_sky_bolt(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    bolt_group = {
        "p": [0, 2.2, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "sky_bolt",
        "ch": [
            {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 45, 0], "s": [0.13, 1.15, 0.13], "c": [ctx.kr, ctx.kg, ctx.kb, 0.98], "u": True},
            {"m": "cube", "p": [0.06, 0.92, -0.04], "r": [0, 22, 10], "s": [0.20, 1.05, 0.20], "c": [ctx.cr, ctx.cg, ctx.cb, 0.92], "u": True},
            {"m": "cube", "p": [-0.06, 1.78, 0.04], "r": [0, 35, -9], "s": [0.15, 0.95, 0.15], "c": [ctx.cr, ctx.cg, ctx.cb, 0.80], "u": True},
            {"m": "cube", "p": [0.0, -0.58, 0.0], "r": [45, 45, 0], "s": [0.28, 0.28, 0.28], "c": [ctx.kr, ctx.kg, ctx.kb, 0.96], "u": True},
        ],
    }
    flash_group = {
        "p": [0, 0.95, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "sky_bolt_flash",
        "ch": [
            {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 0, 0], "s": [1.02, 1.92, 1.02], "c": [ctx.kr, ctx.kg, ctx.kb, 0.55], "u": True},
            {"m": "cube", "p": [0.0, -0.88, 0.0], "r": [0, 45, 0], "s": [1.45, 0.06, 1.45], "c": [ctx.cr, ctx.cg, ctx.cb, 0.72], "u": True},
        ],
    }
    model_tree.setdefault("ch", []).extend((bolt_group, flash_group))
    return 6


def _fx_holy_spear(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    big = sp.rank.tier >= 2
    half = 0.58 if big else 0.42
    th = 0.085 if big else 0.06
    spear_group = {
        "p": [0, 1.15, 3.2], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "holy_spear",
        "ch": [
            {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 0, 0], "s": [th, th, round(half * 2, 3)], "c": [ctx.kr, ctx.kg, ctx.kb, 1.0], "u": True},
            {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 0, 0], "s": [round(th * 2.3, 3), round(th * 2.3, 3), round(half * 1.72, 3)], "c": [ctx.cr, ctx.cg, ctx.cb, 0.42], "u": True},
            {"m": "cube", "p": [0.0, 0.0, round(-half - 0.08, 3)], "r": [0, 0, 45], "s": [round(th * 2.0, 3), round(th * 2.0, 3), 0.26 if big else 0.20], "c": [ctx.kr, ctx.kg, ctx.kb, 1.0], "u": True},
            {"m": "cube", "p": [0.0, 0.0, round(half + 0.32, 3)], "r": [0, 0, 0], "s": [round(th * 0.8, 3), round(th * 0.8, 3), 0.62], "c": [ctx.cr, ctx.cg, ctx.cb, 0.40], "u": True},
        ],
    }
    holy_flash = {
        "p": [0, 1.05, 0.30], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "holy_flash",
        "ch": [
            {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 45, 0], "s": [0.42, 0.42, 0.42], "c": [ctx.kr, ctx.kg, ctx.kb, 0.80], "u": True},
            {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [45, 0, 45], "s": [0.62, 0.62, 0.62], "c": [ctx.cr, ctx.cg, ctx.cb, 0.40], "u": True},
        ],
    }
    model_tree.setdefault("ch", []).extend((spear_group, holy_flash))
    return 6


def _fx_smite(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    cross_group = {
        "p": [0, 2.75, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "smite_cross",
        "ch": [
            {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 0, 0], "s": [0.26, 1.50, 0.20], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
            {"m": "cube", "p": [0.0, 0.26, 0.0], "r": [0, 0, 0], "s": [0.92, 0.24, 0.17], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
        ],
    }
    glow_group = {
        "p": [0, 0.95, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "smite_glow",
        "ch": [
            {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 0, 0], "s": [1.10, 2.00, 1.10], "c": [ctx.cr, ctx.cg, ctx.cb, 0.60], "u": True},
            {"m": "cube", "p": [0.0, -0.87, 0.0], "r": [0, 45, 0], "s": [1.6, 0.06, 1.6], "c": [ctx.kr, ctx.kg, ctx.kb, 0.80], "u": True},
        ],
    }
    model_tree.setdefault("ch", []).extend((cross_group, glow_group))
    return 4


def _fx_status_overlay(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    fx_group, fx_parts = _wiki_status_fx(ctx.aura_style, sp.color_rgb, sp.core_rgb)
    model_tree.setdefault("ch", []).append(fx_group)
    return fx_parts


def _fx_projectile(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    caster_scale = 1.65 if ctx.is_tall else 1.0
    tier = sp.rank.tier
    if tier <= 1:
        bolt_s = 0.15 * caster_scale
        proj_children = [
            {"m": "cube", "p": [0, 0, 0], "r": [20, 35, 10], "s": [bolt_s, bolt_s, bolt_s], "c": [ctx.cr, ctx.cg, ctx.cb, 0.86], "u": True},
            {"m": "cube", "p": [0, 0, 0], "r": [0, 45, 0], "s": [bolt_s * 0.52, bolt_s * 0.52, bolt_s * 0.52], "c": [ctx.kr, ctx.kg, ctx.kb, 1.0], "u": True},
            {"m": "cube", "p": [0, 0.02, -0.24], "r": [10, 20, 0], "s": [bolt_s * 0.40, bolt_s * 0.40, bolt_s * 0.40], "c": [ctx.cr, ctx.cg, ctx.cb, 0.72], "u": True},
            {"m": "cube", "p": [-0.03, -0.02, -0.44], "r": [0, 25, 10], "s": [bolt_s * 0.26, bolt_s * 0.26, bolt_s * 0.26], "c": [ctx.kr, ctx.kg, ctx.kb, 0.64], "u": True},
        ]
    else:
        bolt_s = (0.28 + (tier - 2) * 0.07) * caster_scale
        ring_r = bolt_s * 0.85
        proj_children = [
            {"m": "cube", "p": [0, 0, 0], "r": [25, 35, 15], "s": [bolt_s, bolt_s, bolt_s], "c": [ctx.cr, ctx.cg, ctx.cb, 0.90], "u": True},
            {"m": "cube", "p": [0, 0, 0], "r": [45, 45, 0], "s": [bolt_s * 0.62, bolt_s * 0.62, bolt_s * 0.62], "c": [ctx.kr, ctx.kg, ctx.kb, 1.0], "u": True},
            {"m": "cube", "p": [ring_r, 0, 0], "r": [0, 0, 45], "s": [bolt_s * 0.28, bolt_s * 0.28, bolt_s * 0.55], "c": [ctx.kr, ctx.kg, ctx.kb, 0.88], "u": True},
            {"m": "cube", "p": [-ring_r, 0, 0], "r": [0, 0, 45], "s": [bolt_s * 0.28, bolt_s * 0.28, bolt_s * 0.55], "c": [ctx.kr, ctx.kg, ctx.kb, 0.88], "u": True},
            {"m": "cube", "p": [0, ring_r, 0], "r": [45, 0, 0], "s": [bolt_s * 0.28, bolt_s * 0.28, bolt_s * 0.55], "c": [ctx.cr, ctx.cg, ctx.cb, 0.86], "u": True},
            {"m": "cube", "p": [0, -ring_r, 0], "r": [45, 0, 0], "s": [bolt_s * 0.28, bolt_s * 0.28, bolt_s * 0.55], "c": [ctx.cr, ctx.cg, ctx.cb, 0.86], "u": True},
            {"m": "cube", "p": [0, 0.06, -0.46], "r": [15, 25, 0], "s": [bolt_s * 0.44, bolt_s * 0.44, bolt_s * 0.44], "c": [ctx.cr, ctx.cg, ctx.cb, 0.82], "u": True},
            {"m": "cube", "p": [-0.08, -0.06, -0.86], "r": [0, 35, 15], "s": [bolt_s * 0.34, bolt_s * 0.34, bolt_s * 0.34], "c": [ctx.kr, ctx.kg, ctx.kb, 0.76], "u": True},
            {"m": "cube", "p": [0.07, 0.08, -1.24], "r": [20, 0, 20], "s": [bolt_s * 0.24, bolt_s * 0.24, bolt_s * 0.24], "c": [ctx.cr, ctx.cg, ctx.cb, 0.68], "u": True},
        ]
    fx_group = {
        "p": [ctx.cast_x, ctx.cast_y, ctx.cast_z], "r": [0, 0, 0], "s": [1, 1, 1],
        "fx": "projectile", "ch": proj_children,
    }
    model_tree.setdefault("ch", []).append(fx_group)
    return len(proj_children)


def _fx_venom_bolt(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    return _fx_projectile(sp, model_tree, ctx) + _fx_status_overlay(sp, model_tree, ctx)


def _fx_overhead_cross(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    cross_y = 3.85 if ctx.is_tall else 2.28
    fx_group = {
        "p": [0, cross_y, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "overhead_cross",
        "ch": [
            {"m": "cube", "p": [0, 0, 0], "r": [0, 0, 0], "s": [0.11, 0.52, 0.11], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
            {"m": "cube", "p": [0, 0.08, 0], "r": [0, 0, 0], "s": [0.38, 0.11, 0.11], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
        ],
    }
    model_tree.setdefault("ch", []).append(fx_group)
    return 2


def _fx_overhead_clock(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    import math as _m

    clk_y = 3.85 if ctx.is_tall else 2.34
    blk_c = [0.0706, 0.0784, 0.102, 1.0]
    wht_c = [0.9804, 0.9882, 1.0, 1.0]
    clk_ch: list[dict[str, Any]] = [
        {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 0, 0], "s": [0.44, 0.44, 0.08], "c": blk_c, "u": True},
        {"m": "cube", "p": [0.0, 0.246, 0.0], "r": [0, 0, 0], "s": [0.10, 0.052, 0.056], "c": blk_c, "u": True},
        {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 0, 0], "s": [0.36, 0.36, 0.104], "c": wht_c, "u": True},
    ]
    num_bars = (
        (-0.022, 0.128, 0.011, 0.042), (0.014, 0.144, 0.026, 0.009), (0.022, 0.136, 0.009, 0.007),
        (0.014, 0.128, 0.026, 0.009), (0.006, 0.120, 0.009, 0.007), (0.014, 0.112, 0.026, 0.009),
        (0.128, 0.016, 0.024, 0.009), (0.130, 0.000, 0.020, 0.009), (0.128, -0.016, 0.024, 0.009),
        (0.136, 0.008, 0.009, 0.007), (0.136, -0.008, 0.009, 0.007),
        (0.000, -0.112, 0.024, 0.009), (0.000, -0.128, 0.024, 0.009), (0.000, -0.144, 0.024, 0.009),
        (-0.008, -0.120, 0.009, 0.007), (-0.008, -0.136, 0.009, 0.007), (0.008, -0.136, 0.009, 0.007),
        (-0.128, 0.016, 0.024, 0.009), (-0.128, 0.000, 0.024, 0.009), (-0.128, -0.016, 0.024, 0.009),
        (-0.136, 0.008, 0.009, 0.007), (-0.120, 0.008, 0.009, 0.007), (-0.120, -0.008, 0.009, 0.007),
    )
    for sgn in (1.0, -1.0):
        for bx, by, bw, bh in num_bars:
            clk_ch.append({"m": "cube", "p": [round(bx * sgn, 4), by, round(sgn * 0.050, 4)], "r": [0, 0, 0], "s": [bw, bh, 0.024], "c": blk_c, "u": True})
        for ang_d in (30, 60, 120, 150, 210, 240, 300, 330):
            ar = _m.radians(ang_d)
            clk_ch.append({"m": "cube", "p": [round(_m.sin(ar) * 0.134 * sgn, 4), round(_m.cos(ar) * 0.134, 4), round(sgn * 0.050, 4)], "r": [0, 0, 0], "s": [0.013, 0.013, 0.024], "c": blk_c, "u": True})
        clk_ch.append({"m": "cube", "p": [round(-0.036 * sgn, 4), 0.021, round(sgn * 0.056, 4)], "r": [0, 0, round(-30.0 * sgn, 1)], "s": [0.088, 0.021, 0.028], "c": blk_c, "u": True})
        clk_ch.append({"m": "cube", "p": [round(0.050 * sgn, 4), 0.029, round(sgn * 0.060, 4)], "r": [0, 0, round(30.0 * sgn, 1)], "s": [0.124, 0.014, 0.036], "c": blk_c, "u": True})
        clk_ch.append({"m": "cube", "p": [0.0, 0.0, round(sgn * 0.064, 4)], "r": [0, 0, 0], "s": [0.028, 0.028, 0.044], "c": blk_c, "u": True})
    model_tree.setdefault("ch", []).append({"p": [0, clk_y, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "overhead_clock", "ch": clk_ch})
    return len(clk_ch)


def _fx_falling_arrows(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    arrow_children = [
        {
            "p": [ax, 0.0, az], "r": [0, rot_y, 0], "s": [1, 1, 1],
            "ch": [
                {"m": "cube", "p": [0.0, 0.24, 0.0], "r": [0, 0, 0], "s": [0.09, 0.32, 0.09], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
                {"m": "cube", "p": [0.0, 0.05, 0.0], "r": [0, 0, 0], "s": [0.30, 0.08, 0.09], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
                {"m": "cube", "p": [0.0, -0.03, 0.0], "r": [0, 0, 0], "s": [0.20, 0.08, 0.09], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
                {"m": "cube", "p": [0.0, -0.11, 0.0], "r": [0, 0, 0], "s": [0.10, 0.08, 0.09], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
            ],
        }
        for ax, az, rot_y in ((0.88, 0.0, 90), (-0.88, 0.0, -90), (0.0, 0.88, 0), (0.0, -0.88, 180))
    ]
    model_tree.setdefault("ch", []).append({"p": [0, 1.92, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "falling_arrows", "ch": arrow_children})
    return 16


def _fx_rising_arrows(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    arrow_children = [
        {
            "p": [ax, 0.0, az], "r": [0, rot_y, 0], "s": [1, 1, 1],
            "ch": [
                {"m": "cube", "p": [0.0, -0.22, 0.0], "r": [0, 0, 0], "s": [0.085, 0.28, 0.085], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
                {"m": "cube", "p": [0.0, -0.04, 0.0], "r": [0, 0, 0], "s": [0.28, 0.075, 0.085], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True},
                {"m": "cube", "p": [0.0, 0.035, 0.0], "r": [0, 0, 0], "s": [0.18, 0.075, 0.085], "c": [ctx.kr, ctx.kg, ctx.kb, 0.98], "u": True},
                {"m": "cube", "p": [0.0, 0.11, 0.0], "r": [0, 0, 0], "s": [0.09, 0.075, 0.085], "c": [ctx.kr, ctx.kg, ctx.kb, 1.0], "u": True},
            ],
        }
        for ax, az, rot_y in ((0.88, 0.0, 90), (-0.88, 0.0, -90), (0.0, 0.88, 0), (0.0, -0.88, 180))
    ]
    model_tree.setdefault("ch", []).append({"p": [0, 0.20, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "rising_arrows", "ch": arrow_children})
    return 16


def _fx_cosmic_nova(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    import math as _m

    nova_children = [
        {"m": "torus", "p": [0, 0.22, 0], "r": [90, 0, 0], "s": [1.0, 1.0, 1.0], "c": [ctx.cr, ctx.cg, ctx.cb, 0.90], "u": True},
        {"m": "torus", "p": [0, 0.34, 0], "r": [90, 0, 0], "s": [0.76, 0.76, 1.0], "c": [ctx.kr, ctx.kg, ctx.kb, 0.94], "u": True},
    ]
    for s_idx in range(6):
        ang = s_idx * (_m.pi * 2.0 / 6.0)
        for seg_i in range(4):
            dist = 0.45 + seg_i * 0.38
            px_s, pz_s = round(_m.cos(ang) * dist, 3), round(_m.sin(ang) * dist, 3)
            nova_children.append({"m": "cube", "p": [px_s, 0.28, pz_s], "r": [0, round(_m.degrees(ang), 1), 0], "s": [0.09, 0.09, 0.38], "c": [ctx.cr, ctx.cg, ctx.cb, 0.94], "u": True})
            nova_children.append({"m": "cube", "p": [px_s, 0.28, pz_s], "r": [0, round(_m.degrees(ang), 1), 0], "s": [0.04, 0.04, 0.36], "c": [1.0, 0.88, 1.0, 0.98], "u": True})
        nova_children.append({"m": "cube", "p": [round(_m.cos(ang) * 1.9, 3), 0.26, round(_m.sin(ang) * 1.9, 3)], "r": [25, 35, 15], "s": [0.18, 0.18, 0.18], "c": [ctx.kr, ctx.kg, ctx.kb, 0.96], "u": True})
    model_tree.setdefault("ch", []).append({"p": [0, 0.0, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "cosmic_nova", "ch": nova_children})
    return len(nova_children)


def _fx_void_maw(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    import math as _m

    void_r = 1.15
    maw_children = [
        {"m": "cube", "p": [0.0, 0.012, 0.0], "r": [0, 0, 0], "s": [void_r * 1.38, 0.02, void_r * 1.38], "c": [0.012, 0.008, 0.024, 0.98], "u": True},
        {"m": "cube", "p": [0.0, 0.016, 0.0], "r": [0, 30, 0], "s": [void_r * 1.32, 0.02, void_r * 1.32], "c": [0.016, 0.010, 0.032, 0.97], "u": True},
        {"m": "cube", "p": [0.0, 0.020, 0.0], "r": [0, 60, 0], "s": [void_r * 1.24, 0.02, void_r * 1.24], "c": [0.024, 0.014, 0.048, 0.95], "u": True},
        {"m": "cube", "p": [0.0, 0.026, 0.0], "r": [0, 18, 0], "s": [void_r * 0.88, 0.016, void_r * 0.88], "c": [0.045, 0.020, 0.085, 0.92], "u": True},
    ]
    for i in range(8):
        ang = i * (_m.pi * 2.0 / 8.0)
        dist = void_r * (0.78 + (i % 2) * 0.16)
        ws = round(void_r * (0.36 if i % 2 == 0 else 0.26), 3)
        col = [0.065, 0.032, 0.115, 0.82] if i % 2 == 0 else [0.18, 0.065, 0.31, 0.72]
        maw_children.append({"m": "cube", "p": [round(_m.cos(ang) * dist, 3), 0.034, round(_m.sin(ang) * dist, 3)], "r": [0, round(_m.degrees(ang) + 25.0, 1), 0], "s": [ws, 0.032, round(ws * 0.78, 3)], "c": col, "u": True})
    for i in range(6):
        ang = i * (_m.pi * 2.0 / 6.0)
        dist = void_r * (0.45 + (i % 3) * 0.22)
        col = [ctx.kr, ctx.kg, ctx.kb, 0.90] if i % 2 == 0 else [0.34, 0.14, 0.58, 0.84]
        maw_children.append({"m": "cube", "p": [round(_m.cos(ang) * dist, 3), round(0.10 + (i % 3) * 0.06, 3), round(_m.sin(ang) * dist, 3)], "r": [25, round(i * 40.0, 1), 35], "s": [0.11, 0.11, 0.11], "c": col, "u": True})
    model_tree.setdefault("ch", []).append({"p": [0.0, 0.01, 1.55], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "void_maw", "ch": maw_children})
    return len(maw_children)


def _fx_chain_lightning(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    chain_children = [{"m": "cube", "p": [0.0, 0.0, 0.0], "r": [25, 35, 15], "s": [0.26, 0.26, 0.26], "c": [ctx.kr, ctx.kg, ctx.kb, 0.96], "u": True}]
    n_seg, total_len = 10, 2.85
    seg_len = total_len / n_seg
    for i in range(n_seg):
        zc = (i + 0.5) * seg_len
        zig_x = (0.14 if i % 2 == 0 else -0.14) * (1.0 - abs((i + 0.5) / n_seg - 0.5) * 1.4)
        zig_y = 0.09 if i % 3 == 0 else -0.07
        chain_children.append({"m": "cube", "p": [round(zig_x, 3), round(zig_y, 3), round(zc, 3)], "r": [0, 0, 0], "s": [0.10, 0.10, round(seg_len * 1.22, 3)], "c": [ctx.cr, ctx.cg, ctx.cb, 0.94], "u": True})
        chain_children.append({"m": "cube", "p": [round(zig_x, 3), round(zig_y, 3), round(zc, 3)], "r": [0, 0, 0], "s": [0.045, 0.045, round(seg_len * 1.18, 3)], "c": [ctx.kr, ctx.kg, ctx.kb, 1.0], "u": True})
    chain_children.append({"m": "cube", "p": [0.0, 0.0, total_len], "r": [15, 45, 30], "s": [0.30, 0.30, 0.30], "c": [ctx.cr, ctx.cg, ctx.cb, 0.96], "u": True})
    model_tree.setdefault("ch", []).append({"p": [0.0, 1.38, 0.45], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "chain_lightning", "ch": chain_children})
    return len(chain_children)


def _fx_rising_rings(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    ring_count = max(1, int(getattr(sp, "aura_ring_count", 1)))
    for r_idx in range(ring_count):
        model_tree.setdefault("ch", []).append({
            "p": [0, 0, 0], "r": [0, 0, 0], "s": [1, 1, 1],
            "fx": "rising_ring", "phase": round(r_idx / float(ring_count), 3),
            "ch": [{"m": "torus", "p": [0, 0, 0], "r": [90, 0, 0], "s": [1.0, 1.0, 1.0], "c": [ctx.cr, ctx.cg, ctx.cb, 0.90], "u": True}],
        })
    return ring_count


def _fx_unwind_coil(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    import math as _m

    n_coil, turns = 28, 3.0 * _m.tau
    coil_children: list[dict[str, Any]] = []
    for c_idx in range(n_coil):
        s0 = c_idx / float(n_coil)
        s1 = min(1.02, (c_idx + 1) / float(n_coil))
        r0, r1 = 0.86 * (1.0 - 0.81 * s0), 0.86 * (1.0 - 0.81 * min(1.0, s1))
        y0, y1 = 0.08 + s0 * 1.88, 0.08 + s1 * 1.88
        a0, a1 = s0 * turns, s1 * turns
        x0, z0, x1, z1 = _m.cos(a0) * r0, _m.sin(a0) * r0, _m.cos(a1) * r1, _m.sin(a1) * r1
        mx, my, mz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
        dx_c, dy_c, dz_c = x1 - x0, y1 - y0, z1 - z0
        seg_len = max(0.05, _m.sqrt(dx_c * dx_c + dy_c * dy_c + dz_c * dz_c))
        yaw_d = _m.degrees(_m.atan2(dx_c, dz_c))
        pitch_d = -_m.degrees(_m.atan2(dy_c, max(1e-4, _m.hypot(dx_c, dz_c))))
        th = 0.078 * (1.0 - 0.44 * s0)
        coil_children.append({"m": "cube", "p": [round(mx, 4), round(my, 4), round(mz, 4)], "r": [round(pitch_d, 2), round(yaw_d, 2), 0.0], "s": [round(th, 4), round(th * 0.78, 4), round(seg_len * 1.18, 4)], "c": [ctx.cr, ctx.cg, ctx.cb, 0.90], "u": True})
        coil_children.append({"m": "cube", "p": [round(mx, 4), round(my, 4), round(mz, 4)], "r": [round(pitch_d, 2), round(yaw_d, 2), 0.0], "s": [round(th * 0.44, 4), round(th * 0.38, 4), round(seg_len * 1.14, 4)], "c": [ctx.kr, ctx.kg, ctx.kb, 0.98], "u": True})
    model_tree.setdefault("ch", []).append({"p": [0, 0, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "unwind_coil", "ch": coil_children})
    return len(coil_children)


def _fx_portal_swirl(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    """Wizard's Portal: three interleaved, wider/taller coil strands (`wiki/app.js` animates `portal_swirl`)."""
    import math as _m

    n_steps, strands, turns = 22, 3, 3.5 * _m.tau
    kids: list[dict[str, Any]] = []
    for strand in range(strands):
        phase = strand * (_m.tau / strands)
        for c_idx in range(n_steps):
            s0 = c_idx / float(n_steps)
            s1 = min(1.02, (c_idx + 1) / float(n_steps))
            r0, r1 = 1.15 * (1.0 - 0.78 * s0), 1.15 * (1.0 - 0.78 * min(1.0, s1))
            y0, y1 = 0.05 + s0 * 2.7, 0.05 + s1 * 2.7
            a0, a1 = s0 * turns + phase, s1 * turns + phase
            x0, z0, x1, z1 = _m.cos(a0) * r0, _m.sin(a0) * r0, _m.cos(a1) * r1, _m.sin(a1) * r1
            mx, my, mz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5
            dx_c, dy_c, dz_c = x1 - x0, y1 - y0, z1 - z0
            seg_len = max(0.05, _m.sqrt(dx_c * dx_c + dy_c * dy_c + dz_c * dz_c))
            yaw_d = _m.degrees(_m.atan2(dx_c, dz_c))
            pitch_d = -_m.degrees(_m.atan2(dy_c, max(1e-4, _m.hypot(dx_c, dz_c))))
            th = 0.115 * (1.0 - 0.45 * s0)
            pos = [round(mx, 4), round(my, 4), round(mz, 4)]
            rot = [round(pitch_d, 2), round(yaw_d, 2), 0.0]
            kids.append({"m": "cube", "p": pos, "r": rot, "s": [round(th, 4), round(th * 0.78, 4), round(seg_len * 1.18, 4)], "c": [ctx.cr, ctx.cg, ctx.cb, 0.92], "u": True})
            kids.append({"m": "cube", "p": pos, "r": rot, "s": [round(th * 0.46, 4), round(th * 0.40, 4), round(seg_len * 1.14, 4)], "c": [ctx.kr, ctx.kg, ctx.kb, 0.99], "u": True})
    model_tree.setdefault("ch", []).append({"p": [0, 0, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "portal_swirl", "ch": kids})
    return len(kids)


def _fx_song_notes(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    """Two staggered floating eighth-notes drifting gently upward around the Bard (matches PlayerSpellAuraVisual)."""
    total = 0
    for idx, (sx, sz) in enumerate(((0.48, 0.18), (-0.48, -0.14))):
        col = [ctx.cr, ctx.cg, ctx.cb, 0.92] if idx == 0 else [ctx.kr, ctx.kg, ctx.kb, 0.95]
        note_parts = [
            {"m": "cube", "p": [0.0, 0.0, 0.0], "r": [0, 0, 0], "s": [0.10, 0.075, 0.036], "c": col, "u": True},
            {"m": "cube", "p": [0.038, 0.105, 0.0], "r": [0, 0, 0], "s": [0.024, 0.190, 0.026], "c": col, "u": True},
            {"m": "cube", "p": [0.070, 0.175, 0.0], "r": [0, 0, -20], "s": [0.064, 0.032, 0.026], "c": col, "u": True},
        ]
        model_tree.setdefault("ch", []).append({
            "p": [sx, 1.50, sz],
            "r": [0, 28 if idx == 0 else -28, 0],
            "s": [1, 1, 1],
            "fx": "song_note",
            "phase": 0.0 if idx == 0 else 0.5,
            "ch": note_parts,
        })
        total += len(note_parts)
    return total


def _fx_generic_aura(sp: Any, model_tree: dict[str, Any], ctx: _SpellFxCtx) -> int:
    import math as _m

    r_rad = 1.24 if ctx.is_tall else 0.78
    bar_w = 0.18 if ctx.is_tall else 0.10
    bar_h = 0.52 if ctx.is_tall else 0.36
    sq_s = 0.28 if ctx.is_tall else 0.17
    orb_s = 0.34 if ctx.is_tall else 0.22
    y_base = 0.45 if ctx.is_tall else 0.30
    y_step = 0.58 if ctx.is_tall else 0.34
    is_enrage = "enrage" in sp.id.lower()
    is_regen = sp.effect_type == "regen" or "regen" in sp.id.lower()
    is_heal = sp.effect_type == "healing" or "heal" in sp.id.lower()
    aura_children = []
    for i in range(8):
        ang = i * (_m.pi * 2.0 / 8.0)
        ax, az = round(_m.cos(ang) * r_rad, 3), round(_m.sin(ang) * r_rad, 3)
        ay = round(y_base + (i % 4) * y_step, 3)
        col = [ctx.cr, ctx.cg, ctx.cb, 0.88] if i % 2 == 0 else [ctx.kr, ctx.kg, ctx.kb, 0.94]
        if is_enrage:
            s_cur = orb_s if i % 2 == 0 else round(orb_s * 0.72, 3)
            aura_children.append({"m": "sphere", "p": [ax, ay, az], "r": [0, 0, 0], "s": [s_cur, s_cur, s_cur], "c": col, "u": True})
        elif is_regen:
            if i % 2 == 0:
                aura_children.append({"m": "cube", "p": [ax, ay, az], "r": [15, round(i * 22.5, 1), 45], "s": [sq_s, sq_s, round(sq_s * 0.36, 3)], "c": col, "u": True})
            else:
                aura_children.append({"m": "cube", "p": [ax, ay, az], "r": [0, round(i * 22.5, 1), 0], "s": [round(bar_w * 0.85, 3), round(bar_h * 0.75, 3), round(bar_w * 0.85, 3)], "c": col, "u": True})
        elif is_heal:
            if i % 2 == 0:
                aura_children.append({"m": "cube", "p": [ax, ay, az], "r": [0, round(i * 22.5, 1), 0], "s": [bar_w, round(bar_h * 1.08, 3), bar_w], "c": col, "u": True})
            else:
                aura_children.append({"m": "cube", "p": [ax, ay, az], "r": [35, round(i * 22.5, 1), 45], "s": [sq_s, sq_s, sq_s], "c": col, "u": True})
        else:
            if i % 2 == 0:
                aura_children.append({"m": "cube", "p": [ax, ay, az], "r": [0, round(i * 22.5, 1), 0], "s": [bar_w, bar_h, bar_w], "c": col, "u": True})
            else:
                aura_children.append({"m": "cube", "p": [ax, ay, az], "r": [30, round(i * 22.5, 1), 45], "s": [round(sq_s * 0.92, 3), round(sq_s * 0.92, 3), round(sq_s * 0.92, 3)], "c": col, "u": True})
    model_tree.setdefault("ch", []).append({"p": [0, 0, 0], "r": [0, 0, 0], "s": [1, 1, 1], "fx": "aura", "ch": aura_children})
    return len(aura_children)


_SPELL_FX_BUILDERS: dict[str, Any] = {
    "sky_bolt": _fx_sky_bolt,
    "holy_spear": _fx_holy_spear,
    "smite": _fx_smite,
    "venom_bolt": _fx_venom_bolt,
    "venom_mist": _fx_status_overlay,
    "overhead_cross": _fx_overhead_cross,
    "overhead_clock": _fx_overhead_clock,
    "falling_arrows": _fx_falling_arrows,
    "rising_arrows": _fx_rising_arrows,
    "cosmic_nova": _fx_cosmic_nova,
    "void_maw": _fx_void_maw,
    "chain_lightning": _fx_chain_lightning,
    "rising_rings": _fx_rising_rings,
    "unwind_coil": _fx_unwind_coil,
    "portal_swirl": _fx_portal_swirl,
    "song": _fx_song_notes,
    **{st: _fx_status_overlay for st in _STATUS_WIKI_TARGET_STYLES},
}

_SHOWCASE_BADGE_BY_STYLE: dict[str, str] = {
    "overhead_clock": "Target: Stopped {name}",
    "overhead_cross": "Target: Inspired {name}",
    "rising_rings": "Preview on {name}",
    "unwind_coil": "Preview on {name}",
    "portal_swirl": "Preview on {name}",
}

_SPELL_TARGET_LABELS: dict[str, str] = {
    "enemy": "Enemy",
    "allies": "Ally",
    "all_allies": "All Nearby Allies",
    "self": "Self",
    "self_or_allies": "Self or Ally",
    "any": "Any Creature",
    "lock": "Locked Chest or Door",
}

_SPELL_EFFECT_SUMMARIES: dict[str, tuple[str, str]] = {
    "frail_shards": ("Effect", "Frailty (Extra Damage Taken)"),
    "silence_seal": ("Effect", "Silences Spellcasting"),
    "sleep_zzz": ("Effect", "Sleep (Wakes on Hit)"),
    "dread_eyes": ("Effect", "Flee in Terror"),
    "charm_hearts": ("Effect", "Switches Sides"),
    "dispel_burst": ("Effect", "Strips Active Spells"),
    "overhead_cross": ("Effect", "Courage (Fear Immunity)"),
    "overhead_clock": ("Effect", "Freezes Target in Time"),
    "unwind_coil": ("Effect", "Rewinds Recent Time"),
    "portal_swirl": ("Effect", "Teleports Party to Crownwatch Temple"),
    "venom_bolt": ("Bonus Effect", "Poisons Target"),
    "unlock": ("Effect", "Opens Locked Chests & Doors"),
}


def _fmt_num(val: float) -> str:
    v = round(float(val), 2)
    return str(int(v)) if v == int(v) else f"{v:g}"


def _fmt_dur(sec: float) -> str:
    n = round(float(sec), 1)
    if n >= 60 and n % 60 == 0:
        return f"{int(round(n / 60))} min"
    return f"{_fmt_num(n)}s"


def _fmt_range(lo: int, hi: int) -> str:
    return f"{hi}" if lo == hi else f"{lo}–{hi}"


def _spell_showcase_badge(sp: Any, showcase_mode: str, showcase_name: str | None) -> str | None:
    if showcase_mode == "lock":
        return "Target: Locked Loot Chest"
    if not showcase_name:
        return None
    if showcase_mode == "summon":
        return f"Summons: {showcase_name}"
    aura_style = str(getattr(sp, "aura_style", ""))
    if aura_style in _SHOWCASE_BADGE_BY_STYLE:
        return _SHOWCASE_BADGE_BY_STYLE[aura_style].format(name=showcase_name)
    if showcase_mode == "target":
        if "enrage" in sp.id.lower():
            return f"Target: Enraged {showcase_name}"
        return f"Target: {showcase_name}"
    return f"Cast by {showcase_name}"


def _build_spell_display(sp: Any, monster_by_id: dict[str, dict[str, Any]]) -> tuple[str, dict[str, str] | None, list[dict[str, Any]]]:
    """Build game-object-oriented target label, headline callout, and stat rows for a spell."""
    aura_style = str(getattr(sp, "aura_style", ""))
    summon_sid = str(getattr(sp, "summon_species", "")) if sp.effect_type == "summon" else ""
    summon_name = monster_by_id[summon_sid]["name"] if summon_sid in monster_by_id else ""
    el_label = str(sp.element).capitalize() if sp.element else ""
    ko_chance = int(round(float(getattr(sp, "KO_CHANCE", 0.0)) * 100)) if aura_style == "smite" else 0
    dmg_min, dmg_max = int(sp.min_damage), int(sp.max_damage)
    heal_min, heal_max = int(sp.healing_min), int(sp.healing_max)
    regen_hp, regen_iv = int(sp.regen_tick_hp), float(sp.regen_tick_interval or 4.0)
    dmg_bonus = int(sp.damage_bonus)
    spd = round(float(sp.speed_multiplier), 2)
    dur = float(sp.buff_duration or 0.0)
    zone_r = float(getattr(sp, "zone_radius", 0.0) or 0.0)
    tick_iv = float(getattr(sp, "tick_interval", 0.0) or 1.0)
    cast_range = float(sp.cast_range or 0.0)
    cooldown = float(sp.cooldown or 0.0)
    max_uses = int(sp.max_uses or 0)

    if summon_name:
        target_label = "Summoned Ally"
    elif aura_style == "smite":
        target_label = "Small Undead"
    else:
        target_label = _SPELL_TARGET_LABELS.get(sp.target_type, "Enemy")

    # Headline callout shown in the top-right badge of the spell card
    callout: dict[str, str] | None = None
    if getattr(sp, "is_song", False):
        res_pct = int(round(float(getattr(sp, "song_resist_bonus", 0.0) or 0.0) * 100))
        callout = {"label": "SONG AURA", "value": f"+{res_pct}% Resist" if res_pct > 0 else "Party Buff"}
    elif sp.effect_type == "healing" and heal_max > 0:
        callout = {"label": "HEALS", "value": f"+{_fmt_range(heal_min, heal_max)} HP"}
    elif sp.effect_type == "regen" and regen_hp > 0:
        callout = {"label": "REGEN", "value": f"+{regen_hp} HP / {_fmt_num(regen_iv)}s"}
    elif summon_name:
        callout = {"label": "SUMMONS", "value": summon_name}
    elif sp.effect_type == "unlock":
        callout = {"label": "EFFECT", "value": "UNLOCK"}
    elif sp.effect_type == "unwind":
        callout = {"label": "EFFECT", "value": "REWIND"}
    elif sp.effect_type == "portal":
        callout = {"label": "EFFECT", "value": "TELEPORT"}
    elif sp.effect_type == "dispel":
        callout = {"label": "EFFECT", "value": "DISPEL"}
    elif ko_chance > 0:
        callout = {"label": "BANISH", "value": f"{ko_chance}%"}
    elif dmg_max > 0:
        if sp.school in ("hazard", "channeled") and dur > 0:
            callout = {"label": "DAMAGE", "value": f"{_fmt_range(dmg_min, dmg_max)} / {_fmt_num(tick_iv)}s"}
        else:
            callout = {"label": "DAMAGE", "value": _fmt_range(dmg_min, dmg_max)}
    elif dur > 0:
        callout = {"label": "DURATION", "value": _fmt_dur(dur)}

    # Game-object stat rows (only meaningful player-facing attributes)
    rows: list[dict[str, Any]] = []
    if el_label:
        rows.append({"label": "Element", "val": el_label, "pct": 100})

    dtype_raw = str(sp.damage_type or "")
    dtype_label = el_label if dtype_raw in ("", "magic") else dtype_raw.capitalize()
    if dmg_max > 0:
        dmg_txt = _fmt_range(dmg_min, dmg_max)
        if sp.school in ("hazard", "channeled") and dur > 0:
            rows.append({
                "label": "Damage / Tick",
                "val": f"{dmg_txt} {dtype_label} / {_fmt_num(tick_iv)}s",
                "pct": min(100, round((dmg_max / 6.0) * 100)),
            })
        elif sp.school == "hazard":
            rows.append({
                "label": "Blast Damage",
                "val": f"{dmg_txt} {dtype_label}",
                "pct": min(100, round((dmg_max / 10.0) * 100)),
            })
        else:
            rows.append({
                "label": "Damage",
                "val": f"{dmg_txt} {dtype_label}",
                "pct": min(100, round((dmg_max / 8.0) * 100)),
            })

    if zone_r > 0 and sp.school == "hazard":
        rows.append({"label": "Area", "val": f"{_fmt_num(zone_r)} u radius", "pct": min(100, round((zone_r / 5.0) * 100))})

    if ko_chance > 0:
        rows.append({"label": "Banish Chance", "val": f"{ko_chance}%", "pct": min(100, ko_chance)})

    if getattr(sp, "is_song", False):
        res_pct = int(round(float(getattr(sp, "song_resist_bonus", 0.0) or 0.0) * 100))
        if res_pct > 0:
            rows.append({"label": "Elemental Resist", "val": f"+{res_pct}%", "pct": min(100, res_pct * 2)})
        s_deltas = getattr(sp, "song_stat_deltas", {}) or {}
        if s_deltas:
            stat_txt = ", ".join(f"+{v} {k[:3].upper()}" for k, v in s_deltas.items())
            rows.append({"label": "Party Stats", "val": stat_txt, "pct": 75})
        imm = getattr(sp, "song_immunities", ()) or ()
        if imm:
            rows.append({"label": "Immunities", "val": ", ".join(s.capitalize() for s in imm), "pct": 90})
        rows.append({"label": "Duration", "val": "Persistent (while Bard lives)", "pct": 100})
    elif sp.effect_type == "healing" and heal_max > 0:
        rows.append({"label": "Healing", "val": f"+{_fmt_range(heal_min, heal_max)} HP", "pct": min(100, round((heal_max / 10.0) * 100))})

    if sp.effect_type == "regen" and regen_hp > 0:
        rows.append({"label": "Regeneration", "val": f"+{regen_hp} HP / {_fmt_num(regen_iv)}s", "pct": 65})

    if summon_name:
        rows.append({"label": "Companion", "val": summon_name, "pct": 100})

    if aura_style == "rising_rings" and el_label:
        rows.append({"label": "Protection", "val": f"{el_label} Ward", "pct": min(100, sp.rank.tier * 33)})

    if dmg_bonus > 0:
        rows.append({"label": "Attack Bonus", "val": f"+{dmg_bonus}", "pct": min(100, round((dmg_bonus / 6.0) * 100))})

    if spd > 1.0:
        pct_inc = round((spd - 1.0) * 100)
        rows.append({"label": "Move Speed", "val": f"+{pct_inc}%", "pct": min(100, round((pct_inc / 80.0) * 100))})
    elif 0.0 < spd < 1.0:
        pct_dec = round((1.0 - spd) * 100)
        rows.append({"label": "Move Speed", "val": f"-{pct_dec}%", "pct": min(100, pct_dec)})

    eff_summary = _SPELL_EFFECT_SUMMARIES.get(aura_style) or _SPELL_EFFECT_SUMMARIES.get(sp.effect_type)
    if eff_summary:
        rows.append({"label": eff_summary[0], "val": eff_summary[1], "pct": 100})

    if dur > 0:
        dur_label = "Channel" if sp.school == "channeled" else "Duration"
        dur_scale = 10.0 if sp.school == "channeled" else (600.0 if dur >= 60 else 20.0)
        rows.append({"label": dur_label, "val": _fmt_dur(dur), "pct": min(100, round((dur / dur_scale) * 100))})

    rows.append({
        "label": "Target",
        "val": target_label,
        "pct": 100 if sp.target_type in ("allies", "all_allies", "self_or_allies", "any") else 60,
    })
    if cast_range > 0:
        rows.append({"label": "Range", "val": f"{_fmt_num(cast_range)} u", "pct": min(100, round((cast_range / 20.0) * 100))})
    if cooldown > 0:
        rows.append({"label": "Cooldown", "val": f"{_fmt_num(cooldown)}s", "pct": min(100, round((cooldown / 12.0) * 100))})
    if max_uses > 0:
        rows.append({"label": "Charges", "val": str(max_uses), "pct": min(100, round((max_uses / 12.0) * 100))})

    return target_label, callout, rows


def _extract_spells(monsters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Export all ranked spells from `SPELL_CATALOG` with animated 3D caster models."""
    import copy
    from assets.colors import paint_swatch_dict
    from assets.magic import SPELL_CATALOG

    monster_by_id = {m["id"]: m for m in monsters}
    spells: list[dict[str, Any]] = []

    from assets.monsters.mercenary import HEDGE_MAGE_SPELL_IDS

    for spell_id, sp in SPELL_CATALOG.items():
        # Combine native declared casters, any monster whose exported equipment includes this spell,
        # and Fennick the Prodigy (hireable Hedge-Mage) listed last.
        discovered_cids = [
            m["id"]
            for m in monsters
            if m["id"] != "merc_hedge_mage"
            and any(ms.get("id") == spell_id for ms in m.get("equipment", {}).get("spells", ()))
        ]
        ordered_cids: list[str] = []
        for cid in (*sp.casters, *discovered_cids):
            if cid in monster_by_id and cid not in ordered_cids:
                ordered_cids.append(cid)
        if spell_id in HEDGE_MAGE_SPELL_IDS and "merc_hedge_mage" in monster_by_id and "merc_hedge_mage" not in ordered_cids:
            ordered_cids.append("merc_hedge_mage")
        all_caster_ids = tuple(ordered_cids)
        caster_refs = [
            {"id": cid, "name": monster_by_id[cid]["name"]}
            for cid in all_caster_ids
        ]

        showcase_mode = sp.wiki_showcase_mode
        aura_style = str(getattr(sp, "aura_style", ""))
        summon_sid = str(getattr(sp, "summon_species", "")) if showcase_mode == "summon" else ""
        default_target_id = "crownwatch_guard"

        if showcase_mode == "summon" and summon_sid in monster_by_id:
            showcase_id = summon_sid
        elif showcase_mode == "target":
            explicit_target = next((tid for tid in sp.target_monsters if tid in monster_by_id), None)
            showcase_id = explicit_target or (default_target_id if default_target_id in monster_by_id else None)
        elif showcase_mode == "caster":
            showcase_id = next((cid for cid in all_caster_ids if cid in monster_by_id), None)
        else:
            showcase_id = None
        base_monster = monster_by_id.get(showcase_id) if showcase_id else None

        cr, cg, cb = [c / 255.0 for c in sp.color_rgb]
        kr, kg, kb = [c / 255.0 for c in sp.core_rgb]

        if showcase_mode == "lock":
            from assets.monsters import MONSTER_TYPES
            from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS

            chest = MONSTER_TYPES["loot_chest"](
                monster_id="wiki_locked_chest", x=0.0, z=0.0, y=0.0, temperament="passive",
                facing_deg=0.0, seed=42, is_locked=True,
            )
            model_tree, locked_chest_parts = _extract_monster_model(
                "loot_chest", chest, MONSTER_VISUAL_BUILDERS
            )
            is_tall = False
            cast_x, cast_y, cast_z = 0.0, 1.0, 0.5
            part_count = int(locked_chest_parts)
        elif base_monster is not None and base_monster.get("model"):
            model_tree = copy.deepcopy(base_monster["model"])
            is_tall = False
            cast_y = 1.48 if showcase_id in ("ogre_mage", "ogre") else 1.28
            cast_x = 0.44 if showcase_id in ("ogre_mage", "ogre") else 0.36
            cast_z = 0.78 if showcase_id in ("ogre_mage", "ogre") else 0.68
            part_count = int(base_monster.get("part_count", 0))
            if showcase_mode == "target" and "enrage" in sp.id.lower():
                def _tint_enraged(node: dict[str, Any]) -> None:
                    c = node.get("c")
                    if isinstance(c, list) and len(c) >= 3:
                        node["c"] = [
                            min(1.0, c[0] * 1.32 + 0.18),
                            c[1] * 0.62,
                            c[2] * 0.58,
                            c[3] if len(c) > 3 else 1.0,
                        ]
                    for ch in node.get("ch", ()):
                        _tint_enraged(ch)

                _tint_enraged(model_tree)
        else:
            model_tree = {"p": [0, 0, 0], "r": [0, 0, 0], "s": [1, 1, 1], "ch": []}
            is_tall = False
            cast_x, cast_y, cast_z = 0.0, 1.0, 0.5
            part_count = 0

        fx_ctx = _SpellFxCtx(cr, cg, cb, kr, kg, kb, is_tall, cast_x, cast_y, cast_z, aura_style)
        if showcase_mode in ("summon", "lock"):
            pass
        elif fx_builder := _SPELL_FX_BUILDERS.get(aura_style):
            part_count += fx_builder(sp, model_tree, fx_ctx)
        elif sp.school == "projectile":
            part_count += _fx_projectile(sp, model_tree, fx_ctx)
        else:
            part_count += _fx_generic_aura(sp, model_tree, fx_ctx)

        if showcase_mode == "summon" and base_monster is not None and base_monster.get("palette"):
            palette = copy.deepcopy(base_monster["palette"])
        else:
            raw_pal = [sp.color_rgb, sp.core_rgb]
            palette = list({sw["name"]: sw for sw in (paint_swatch_dict(rgb) for rgb in raw_pal)}.values())
        showcase_name = monster_by_id[showcase_id]["name"] if showcase_id in monster_by_id else None
        showcase_badge = _spell_showcase_badge(sp, showcase_mode, showcase_name)
        target_label, callout, display_stats = _build_spell_display(sp, monster_by_id)

        spells.append({
            "id": spell_id,
            "name": sp.name,
            "element": str(sp.element),
            "rank": sp.rank.id,
            "rank_label": sp.rank.label,
            "rank_tier": sp.rank.tier,
            "school": sp.school,
            "effect_type": sp.effect_type,
            "target_type": sp.target_type,
            "target_label": target_label,
            "description": sp.description,
            "casters": caster_refs,
            "showcase_caster": showcase_name,
            "showcase_badge": showcase_badge,
            "callout": callout,
            "display_stats": display_stats,
            "stats": {
                "damage_min": int(sp.min_damage),
                "damage_max": int(sp.max_damage),
                "healing_min": int(sp.healing_min),
                "healing_max": int(sp.healing_max),
                "regen_tick_hp": int(sp.regen_tick_hp),
                "regen_tick_interval": round(float(sp.regen_tick_interval), 1),
                "damage_bonus": int(sp.damage_bonus),
                "speed_multiplier": round(float(sp.speed_multiplier), 2),
                "buff_duration": round(float(sp.buff_duration), 1),
                "cast_fx_duration": round(float(sp.cast_fx_duration), 1),
                "persistent_fx": bool(sp.persistent_fx),
                "zone_radius": round(float(getattr(sp, "zone_radius", 0.0)), 1),
                "tick_interval": round(float(getattr(sp, "tick_interval", 0.0)), 1),
                "damage_type": str(sp.damage_type),
                "cast_range": round(float(sp.cast_range), 1),
                "cooldown": round(float(sp.cooldown), 2),
                "projectile_speed": round(float(sp.projectile_speed), 1),
                "max_uses": int(sp.max_uses),
                "recharge_seconds": round(float(sp.recharge_seconds), 1) if sp.recharge_seconds is not None else 0.0,
                "ko_chance": int(round(float(getattr(sp, "KO_CHANCE", 0.0)) * 100)) if aura_style == "smite" else 0,
            },
            "palette": palette,
            "part_count": part_count,
            "model": model_tree,
        })

    return spells


def _build_item_3d_model(item_obj: Any) -> tuple[dict[str, Any], int]:
    """Build a crisp, solidly connected blocky 3D specimen model for any Item in `ITEM_CATALOG`."""
    import math as _m

    from assets.items.sword_catalog import get_sword_visual

    parts: list[dict[str, Any]] = []
    icon = getattr(item_obj, "icon_key", "") or getattr(item_obj, "id", "")
    sub = getattr(item_obj, "subtype", "")

    def _add_chain(
        pts: list[tuple[float, float]],
        widths: list[float],
        thickness: float,
        colors: list[tuple[int, int, int]],
        overlap: float = 0.04,
    ) -> None:
        """Connect consecutive 2D `(x, y)` control points with exact midpoints, angles, and overlap so segments never gap."""
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            dx, dy = x1 - x0, y1 - y0
            seg_len = max(0.04, _m.hypot(dx, dy)) + overlap
            # `wiki/app.js` converts Ursina rot_z to Three.js rotation.z = -rz * DEG2RAD,
            # so a +Y bar aligned with (dx, dy) requires rz = +degrees(atan2(dx, dy)).
            ang_deg = _m.degrees(_m.atan2(dx, dy))
            w = widths[min(i, len(widths) - 1)]
            rgb = colors[min(i, len(colors) - 1)]
            parts.append(
                _diorama_part("cube", ((x0 + x1) * 0.5, (y0 + y1) * 0.5, 0.0), (w, seg_len, thickness), rgb, rot=(0.0, 0.0, ang_deg))
            )

    if icon == "short_sword":
        # Leather hilt + golden pommel & crossguard + gleaming steel blade
        parts.extend([
            _diorama_part("cube", (0.0, 0.06, 0.0), (0.17, 0.12, 0.17), (238, 192, 68)),
            _diorama_part("cube", (0.0, 0.28, 0.0), (0.12, 0.42, 0.12), (118, 72, 42)),
            _diorama_part("cube", (0.0, 0.50, 0.0), (0.62, 0.13, 0.15), (242, 198, 72)),
            _diorama_part("cube", (0.0, 1.18, 0.0), (0.22, 1.32, 0.075), (218, 228, 242)),
            _diorama_part("cube", (0.0, 1.16, 0.0), (0.09, 1.22, 0.09), (186, 198, 214)),
            _diorama_part("cube", (0.0, 1.90, 0.0), (0.13, 0.24, 0.06), (240, 246, 255)),
        ])
    elif icon == "estoc":
        # Extended two-hand grip + crisp steel guard + long, rigid, ultra-narrow diamond-section spike blade
        parts.extend([
            _diorama_part("cube", (0.0, 0.06, 0.0), (0.14, 0.14, 0.14), (154, 164, 178), rot=(0, 45, 0)),
            _diorama_part("cube", (0.0, 0.36, 0.0), (0.095, 0.56, 0.095), (62, 52, 48)),
            _diorama_part("cube", (0.0, 0.65, 0.0), (0.58, 0.09, 0.11), (168, 178, 192)),
            _diorama_part("cube", (0.0, 1.54, 0.0), (0.09, 1.78, 0.09), (212, 224, 240), rot=(0, 45, 0)),
            _diorama_part("cube", (0.0, 2.50, 0.0), (0.052, 0.26, 0.052), (242, 248, 255), rot=(0, 45, 0)),
        ])
    elif icon == "falchion":
        # Single-edged chopping blade flaring smoothly toward a broad clipped cleaver tip
        parts.extend([
            _diorama_part("cube", (0.0, 0.06, 0.0), (0.16, 0.12, 0.14), (146, 152, 162)),
            _diorama_part("cube", (0.0, 0.28, 0.0), (0.11, 0.38, 0.11), (108, 68, 42)),
            _diorama_part("cube", (0.0, 0.49, 0.0), (0.50, 0.10, 0.13), (156, 164, 174)),
        ])
        _add_chain(
            [(0.0, 0.50), (0.02, 1.02), (0.08, 1.52), (0.11, 1.88), (0.04, 2.08)],
            [0.20, 0.28, 0.34, 0.22],
            0.068,
            [(202, 212, 226), (214, 224, 238), (226, 236, 248), (242, 248, 255)],
            overlap=0.06,
        )
        # Continuous dark spine along the back edge
        _add_chain(
            [(-0.08, 0.52), (-0.09, 1.02), (-0.07, 1.52), (-0.04, 1.92)],
            [0.055, 0.055, 0.052],
            0.082,
            [(118, 126, 140), (118, 126, 140), (128, 136, 150)],
            overlap=0.05,
        )
    elif icon == "tulwar":
        # Curved sabre with iconic flat disc pommel, knuckle-bow, and continuous curved blade
        parts.extend([
            _diorama_part("cube", (0.0, 0.06, 0.0), (0.28, 0.055, 0.28), (206, 170, 74)),
            _diorama_part("cube", (0.0, 0.06, 0.0), (0.28, 0.055, 0.28), (206, 170, 74), rot=(0, 45, 0)),
            _diorama_part("cube", (0.0, 0.00, 0.0), (0.06, 0.09, 0.06), (232, 198, 96)),
            _diorama_part("cube", (0.0, 0.27, 0.0), (0.11, 0.38, 0.10), (144, 128, 92)),
            _diorama_part("cube", (0.0, 0.46, 0.0), (0.44, 0.08, 0.13), (206, 170, 74)),
        ])
        # Connected knuckle-bow curving cleanly from guard to disc pommel
        _add_chain(
            [(0.18, 0.46), (0.24, 0.27), (0.12, 0.06)],
            [0.052, 0.052],
            0.068,
            [(206, 170, 74), (206, 170, 74)],
            overlap=0.04,
        )
        # Seamless 5-segment moderately curved sabre blade
        _add_chain(
            [(0.0, 0.48), (0.02, 0.88), (0.10, 1.28), (0.23, 1.66), (0.39, 1.98), (0.50, 2.16)],
            [0.20, 0.19, 0.175, 0.145, 0.095],
            0.062,
            [(210, 220, 234), (218, 228, 242), (226, 236, 248), (234, 242, 252), (246, 250, 255)],
            overlap=0.06,
        )
    elif icon == "shamshir":
        # Deeply curved scimitar with connected pistol-grip pommel and smooth crescent blade
        _add_chain(
            [(-0.20, 0.02), (-0.04, 0.11), (0.0, 0.46)],
            [0.092, 0.095],
            0.095,
            [(96, 62, 40), (96, 62, 40)],
            overlap=0.04,
        )
        parts.extend([
            _diorama_part("cube", (-0.21, 0.02, 0.0), (0.10, 0.10, 0.105), (224, 184, 72)),
            _diorama_part("cube", (0.0, 0.47, 0.0), (0.46, 0.075, 0.10), (228, 188, 76)),
        ])
        # Seamless 6-segment deeply curved crescent blade
        _add_chain(
            [
                (0.0, 0.48),
                (0.04, 0.82),
                (0.14, 1.16),
                (0.30, 1.48),
                (0.51, 1.76),
                (0.76, 1.98),
                (0.96, 2.10),
            ],
            [0.15, 0.145, 0.138, 0.125, 0.105, 0.072],
            0.056,
            [(214, 224, 238), (220, 230, 244), (226, 236, 248), (232, 242, 252), (238, 246, 255), (248, 252, 255)],
            overlap=0.06,
        )
    elif icon == "longsword":
        # Classic cruciform knightly sword
        parts.extend([
            _diorama_part("cube", (0.0, 0.06, 0.0), (0.19, 0.19, 0.12), (168, 178, 192), rot=(0, 0, 45)),
            _diorama_part("cube", (0.0, 0.38, 0.0), (0.11, 0.58, 0.11), (78, 52, 38)),
            _diorama_part("cube", (0.0, 0.68, 0.0), (0.78, 0.10, 0.14), (176, 186, 200)),
            _diorama_part("cube", (0.0, 1.66, 0.0), (0.21, 1.90, 0.072), (218, 228, 242)),
            _diorama_part("cube", (0.0, 1.62, 0.0), (0.075, 1.74, 0.088), (174, 186, 204)),
            _diorama_part("cube", (0.0, 2.70, 0.0), (0.12, 0.28, 0.058), (242, 248, 255)),
        ])
    elif icon == "claymore":
        # Broad-hilted greatsword with connected forward-sloping V-shaped quillons & quatrefoil tips
        parts.extend([
            _diorama_part("sphere", (0.0, 0.06, 0.0), (0.20, 0.20, 0.20), (164, 174, 188)),
            _diorama_part("cube", (0.0, 0.42, 0.0), (0.12, 0.66, 0.12), (92, 56, 36)),
            _diorama_part("cube", (0.0, 0.76, 0.0), (0.29, 0.15, 0.15), (164, 174, 188)),
        ])
        _add_chain([(0.0, 0.76), (-0.56, 1.04)], [0.095], 0.10, [(172, 182, 196)], overlap=0.04)
        _add_chain([(0.0, 0.76), (0.56, 1.04)], [0.095], 0.10, [(172, 182, 196)], overlap=0.04)
        parts.extend([
            _diorama_part("cube", (-0.58, 1.05, 0.0), (0.15, 0.15, 0.08), (204, 214, 228), rot=(0, 0, 45)),
            _diorama_part("cube", (0.58, 1.05, 0.0), (0.15, 0.15, 0.08), (204, 214, 228), rot=(0, 0, 45)),
            _diorama_part("cube", (0.0, 1.88, 0.0), (0.25, 2.16, 0.078), (218, 228, 242)),
            _diorama_part("cube", (0.0, 1.84, 0.0), (0.085, 1.96, 0.092), (172, 184, 202)),
            _diorama_part("cube", (0.0, 3.06, 0.0), (0.14, 0.30, 0.062), (242, 248, 255)),
        ])
    elif icon == "zweihander":
        # Colossal greatsword with wide guard, leather-wrapped ricasso, and Parierhaken parrying hooks
        parts.extend([
            _diorama_part("sphere", (0.0, 0.06, 0.0), (0.22, 0.24, 0.22), (168, 178, 194)),
            _diorama_part("cube", (0.0, 0.48, 0.0), (0.125, 0.78, 0.125), (84, 48, 34)),
            _diorama_part("cube", (0.0, 0.88, 0.0), (1.16, 0.11, 0.16), (176, 186, 202)),
            _diorama_part("cube", (-0.58, 0.90, 0.0), (0.14, 0.14, 0.14), (206, 216, 232), rot=(0, 0, 45)),
            _diorama_part("cube", (0.58, 0.90, 0.0), (0.14, 0.14, 0.14), (206, 216, 232), rot=(0, 0, 45)),
            _diorama_part("cube", (0.0, 1.18, 0.0), (0.19, 0.56, 0.120), (96, 58, 38)),
        ])
        # Connected Parierhaken parrying hooks jutting cleanly from the blade above the ricasso
        _add_chain([(0.0, 1.44), (-0.32, 1.58)], [0.085], 0.085, [(186, 196, 212)], overlap=0.04)
        _add_chain([(0.0, 1.44), (0.32, 1.58)], [0.085], 0.085, [(186, 196, 212)], overlap=0.04)
        parts.extend([
            _diorama_part("cube", (0.0, 2.48, 0.0), (0.27, 2.18, 0.082), (222, 232, 246)),
            _diorama_part("cube", (0.0, 2.44, 0.0), (0.09, 2.00, 0.096), (176, 188, 206)),
            _diorama_part("cube", (0.0, 3.68, 0.0), (0.15, 0.34, 0.065), (246, 250, 255)),
        ])
    elif icon == "twin_daggers":
        # Matched pair of rogue daggers crossed through a stitched leather twin-frog clasp (tinted per item)
        leather_d = (58, 44, 36)
        gunmetal = tuple(getattr(item_obj, "accent_rgb", (104, 112, 128)))
        fuller = (72, 78, 92)
        steel = tuple(getattr(item_obj, "primary_rgb", (214, 226, 240)))
        steel_tip = tuple(min(255, int(c * 1.12 + 12)) for c in steel)
        parts.extend([
            _diorama_part("cube", (0.0, 0.95, 0.0), (0.28, 0.16, 0.24), leather_d),
            _diorama_part("cube", (0.0, 0.95, 0.132), (0.11, 0.11, 0.032), gunmetal),
        ])
        for side, z_off, rz in ((-1, -0.09, -22.0), (1, 0.09, 22.0)):
            cx = side * 0.22
            # Helper to place tilted parts along the dagger's 2D axis (angle rz from +Y)
            rad = _m.radians(rz)
            ux, uy = _m.sin(rad), _m.cos(rad)
            def _dpt(along_y: float, lat_x: float = 0.0) -> tuple[float, float, float]:
                return (cx + ux * (along_y - 0.95) + uy * lat_x, 0.95 + uy * (along_y - 0.95) - ux * lat_x, z_off)
            parts.extend([
                _diorama_part("cube", _dpt(0.10), (0.14, 0.11, 0.12), gunmetal, rot=(0, 0, rz)),
                _diorama_part("cube", _dpt(0.34), (0.095, 0.38, 0.095), leather_d, rot=(0, 0, rz)),
                _diorama_part("cube", _dpt(0.56), (0.44, 0.085, 0.10), gunmetal, rot=(0, 0, rz)),
                _diorama_part("cube", _dpt(0.61, -0.20), (0.13, 0.075, 0.085), steel, rot=(0, 0, rz - 24.0)),
                _diorama_part("cube", _dpt(0.61, 0.20), (0.13, 0.075, 0.085), steel, rot=(0, 0, rz + 24.0)),
                _diorama_part("cube", _dpt(1.12), (0.16, 1.04, 0.058), steel, rot=(0, 0, rz)),
                _diorama_part("cube", _dpt(1.06), (0.055, 0.78, 0.076), fuller, rot=(0, 0, rz)),
                _diorama_part("cube", _dpt(1.74), (0.095, 0.24, 0.044), steel_tip, rot=(0, 0, rz)),
            ])
    elif icon == "crossbow":
        # Solidly connected one-handed crossbow / arbalest with bowed steel prod limbs, taut string & nocked bolt
        tiller_w = tuple(getattr(item_obj, "primary_rgb", (116, 74, 42)))
        leather_d = (76, 48, 32)
        brass = tuple(getattr(item_obj, "accent_rgb", (214, 170, 64)))
        steel_d = (146, 158, 178)
        steel = (206, 218, 236)
        steel_hi = (234, 242, 252)
        bolt_w = (166, 124, 74)
        string_c = (228, 218, 188)
        parts.extend([
            _diorama_part("cube", (0.0, 0.14, 0.0), (0.17, 0.14, 0.18), brass),
            _diorama_part("cube", (0.0, 0.88, 0.0), (0.15, 1.36, 0.16), tiller_w),
            _diorama_part("cube", (0.0, 0.40, -0.14), (0.12, 0.22, 0.24), leather_d, rot=(-18.0, 0.0, 0.0)),
            _diorama_part("cube", (0.0, 0.62, -0.10), (0.055, 0.14, 0.12), brass),
            _diorama_part("cube", (0.0, 1.02, 0.092), (0.075, 1.02, 0.044), steel_d),
            _diorama_part("cube", (0.0, 1.40, 0.0), (0.21, 0.16, 0.21), brass),
            # Loaded bolt resting along the flight groove
            _diorama_part("cube", (0.0, 1.18, 0.126), (0.044, 0.92, 0.044), bolt_w),
            _diorama_part("cube", (0.0, 1.70, 0.126), (0.078, 0.18, 0.060), steel_hi),
            _diorama_part("cube", (0.0, 0.78, 0.126), (0.096, 0.16, 0.020), (168, 52, 46)),
            # Front iron foot-stirrup loop
            _diorama_part("cube", (0.0, 1.56, 0.0), (0.26, 0.055, 0.055), steel_d),
            _diorama_part("cube", (-0.11, 1.70, 0.0), (0.048, 0.28, 0.048), steel_d),
            _diorama_part("cube", (0.11, 1.70, 0.0), (0.048, 0.28, 0.048), steel_d),
            _diorama_part("cube", (0.0, 1.83, 0.0), (0.26, 0.048, 0.048), steel_d),
        ])
        _add_chain(
            [(0.0, 1.42), (-0.42, 1.38), (-0.78, 1.22), (-1.02, 0.98)],
            [0.11, 0.095, 0.078],
            0.095,
            [steel, steel, steel_hi],
            overlap=0.05,
        )
        _add_chain(
            [(0.0, 1.42), (0.42, 1.38), (0.78, 1.22), (1.02, 0.98)],
            [0.11, 0.095, 0.078],
            0.095,
            [steel, steel, steel_hi],
            overlap=0.05,
        )
        _add_chain(
            [(-0.98, 1.00), (0.0, 0.72), (0.98, 1.00)],
            [0.036, 0.036],
            0.036,
            [string_c, string_c],
            overlap=0.04,
        )
    elif icon == "bolts":
        # Solidly connected leather-bound bundle of 5 iron-tipped fletched crossbow bolts
        wrap_leather = (96, 58, 36)
        brass = (222, 178, 68)
        shaft_w = (166, 124, 74)
        steel = tuple(getattr(item_obj, "projectile_rgb", (216, 228, 244)))
        steel_hi = tuple(min(255, int(c * 1.15) + 14) for c in steel)
        fletch_c = (168, 48, 44)
        nock_c = (126, 136, 152)
        parts.extend([
            _diorama_part("cube", (0.0, 0.78, 0.0), (0.44, 0.26, 0.34), wrap_leather),
            _diorama_part("cube", (0.0, 0.78, 0.175), (0.14, 0.14, 0.04), brass),
        ])
        for bx, bz, y_sh in (
            (0.0, 0.0, 0.06),
            (-0.12, 0.06, 0.0),
            (0.12, 0.06, 0.02),
            (-0.08, -0.07, -0.03),
            (0.09, -0.07, -0.01),
        ):
            parts.extend([
                _diorama_part("cube", (bx, 0.86 + y_sh, bz), (0.056, 1.38, 0.056), shaft_w),
                _diorama_part("cube", (bx, 1.62 + y_sh, bz), (0.096, 0.22, 0.076), steel),
                _diorama_part("cube", (bx, 1.76 + y_sh, bz), (0.054, 0.12, 0.046), steel_hi),
                _diorama_part("cube", (bx, 0.26 + y_sh, bz), (0.12, 0.22, 0.026), fletch_c),
                _diorama_part("cube", (bx, 0.14 + y_sh, bz), (0.068, 0.08, 0.068), nock_c),
            ])
    elif icon == "slingshot":
        # Forked ashwood slingshot: leather-wrapped grip, splayed prongs, V of bands to a pouch holding a clay pellet
        fork_w = (132, 92, 54)
        leather_d = (84, 54, 36)
        band_c = (186, 146, 94)
        clay = (198, 122, 86)
        parts.extend([
            _diorama_part("cube", (0.0, 0.66, 0.0), (0.15, 1.00, 0.16), fork_w),
            _diorama_part("cube", (0.0, 0.30, 0.0), (0.19, 0.46, 0.20), leather_d),
            _diorama_part("cube", (0.0, 1.28, 0.0), (0.21, 0.24, 0.19), fork_w),
            _diorama_part("cube", (-0.36, 1.86, 0.0), (0.20, 0.18, 0.20), leather_d),
            _diorama_part("cube", (0.36, 1.86, 0.0), (0.20, 0.18, 0.20), leather_d),
            _diorama_part("cube", (0.0, 1.50, 0.11), (0.24, 0.14, 0.12), leather_d),
            _diorama_part("sphere", (0.0, 1.58, 0.13), (0.15, 0.15, 0.15), clay),
        ])
        _add_chain([(0.0, 1.36), (-0.36, 1.84)], [0.12], 0.12, [fork_w], overlap=0.05)
        _add_chain([(0.0, 1.36), (0.36, 1.84)], [0.12], 0.12, [fork_w], overlap=0.05)
        _add_chain([(-0.36, 1.84), (0.0, 1.50), (0.36, 1.84)], [0.04, 0.04], 0.04, [band_c, band_c], overlap=0.03)
    elif icon == "pellets":
        # Leather pouch heaped with round fired-clay slingshot pellets
        clay = tuple(getattr(item_obj, "projectile_rgb", (198, 122, 86)))
        clay_hi = tuple(min(255, int(c * 1.18) + 18) for c in clay)
        parts.extend([
            _diorama_part("cube", (0.0, 0.78, 0.0), (0.74, 0.46, 0.46), (96, 58, 36)),
            _diorama_part("cube", (0.0, 1.00, 0.0), (0.78, 0.08, 0.50), (150, 100, 62)),
        ])
        for bx, by, bz in ((-0.20, 1.20, 0.08), (0.20, 1.20, -0.04), (0.0, 1.20, -0.14), (-0.06, 1.46, 0.0), (0.14, 1.44, 0.10)):
            parts.extend([
                _diorama_part("sphere", (bx, by, bz), (0.34, 0.34, 0.34), clay),
                _diorama_part("sphere", (bx - 0.06, by + 0.07, bz + 0.10), (0.11, 0.11, 0.11), clay_hi),
            ])
    elif icon == "bow" or sub == "bow":
        # Solidly connected curved bow stave + grip + horn nocks + taut bowstring
        wood_c = tuple(getattr(item_obj, "wood_rgb", (146, 94, 52)))
        trim_c = tuple(getattr(item_obj, "trim_rgb", (214, 186, 108)))
        grip_c = (84, 54, 34)
        str_c = (236, 232, 218)
        bow_pts = [(-0.28, 0.12), (0.14, 0.56), (0.24, 1.04), (0.14, 1.52), (-0.28, 1.96)]
        _add_chain(bow_pts, [0.09, 0.11, 0.11, 0.09], 0.10, [wood_c, wood_c, wood_c, wood_c], overlap=0.06)
        parts.extend([
            _diorama_part("cube", (0.24, 1.04, 0.0), (0.14, 0.30, 0.14), grip_c),
            _diorama_part("cube", (-0.28, 0.12, 0.0), (0.13, 0.13, 0.13), trim_c),
            _diorama_part("cube", (-0.28, 1.96, 0.0), (0.13, 0.13, 0.13), trim_c),
            _diorama_part("cube", (-0.28, 1.04, 0.0), (0.032, 1.86, 0.032), str_c, unlit=True),
        ])
    elif icon == "arrows" or sub == "arrows":
        # Solidly connected leather-bound quiver bundle of 5 fletched arrows
        wrap_leather = (96, 58, 36)
        brass = (222, 178, 68)
        shaft_w = (172, 130, 76)
        tip_c = tuple(getattr(item_obj, "projectile_rgb", (222, 232, 246)))
        fletch_c = (232, 228, 214)
        parts.extend([
            _diorama_part("cube", (0.0, 0.82, 0.0), (0.44, 0.28, 0.34), wrap_leather),
            _diorama_part("cube", (0.0, 0.82, 0.175), (0.14, 0.14, 0.04), brass),
        ])
        for bx, bz, y_sh in ((0.0, 0.0, 0.06), (-0.12, 0.06, 0.0), (0.12, 0.06, 0.02), (-0.08, -0.07, -0.03), (0.09, -0.07, -0.01)):
            parts.extend([
                _diorama_part("cube", (bx, 0.94 + y_sh, bz), (0.05, 1.56, 0.05), shaft_w),
                _diorama_part("cube", (bx, 1.76 + y_sh, bz), (0.09, 0.20, 0.07), tip_c),
                _diorama_part("cube", (bx, 0.26 + y_sh, bz), (0.12, 0.24, 0.026), fletch_c),
            ])
    elif icon == "dagger":
        # Single finesse dagger with guard, grip, and pommel
        blade_c = tuple(getattr(item_obj, "blade_rgb", (204, 216, 234)))
        hilt_c = tuple(getattr(item_obj, "hilt_rgb", (186, 152, 74)))
        parts.extend([
            _diorama_part("cube", (0.0, 0.30, 0.0), (0.13, 0.44, 0.13), (96, 62, 38)),
            _diorama_part("sphere", (0.0, 0.10, 0.0), (0.17, 0.17, 0.17), hilt_c),
            _diorama_part("cube", (0.0, 0.56, 0.0), (0.46, 0.10, 0.15), hilt_c),
            _diorama_part("cube", (0.0, 1.12, 0.0), (0.16, 1.06, 0.06), blade_c),
            _diorama_part("cube", (0.0, 1.70, 0.0), (0.09, 0.24, 0.05), blade_c),
        ])
    elif icon == "gem" or getattr(item_obj, "category", "") == "gem":
        # Brilliant-cut faceted socketable gemstone
        g_rgb = tuple(getattr(item_obj, "gem_rgb", (126, 184, 246)))
        g_hi = tuple(min(255, int(c * 1.25)) for c in g_rgb)
        g_dk = tuple(max(18, int(c * 0.72)) for c in g_rgb)
        parts.extend([
            _diorama_part("cube", (0.0, 0.96, 0.0), (0.64, 0.54, 0.64), g_rgb, rot=(0, 45, 0)),
            _diorama_part("cube", (0.0, 1.26, 0.0), (0.44, 0.26, 0.44), g_hi, rot=(0, 45, 0)),
            _diorama_part("cube", (0.0, 0.64, 0.0), (0.42, 0.28, 0.42), g_dk, rot=(0, 45, 0)),
        ])
    elif icon == "tundra_gothic_axe":
        # Oversized northern two-handed double-bitted gothic battle-axe
        haft_w = (112, 82, 54)
        leather_d = (78, 52, 34)
        brass = (218, 172, 54)
        etch = (88, 92, 104)
        mid_s = (144, 152, 166)
        steel = (218, 226, 238)
        parts.extend([
            _diorama_part("cube", (0.0, 1.38, 0.0), (0.16, 2.76, 0.16), haft_w),
            _diorama_part("cube", (0.0, 0.68, 0.0), (0.19, 0.92, 0.19), leather_d),
            _diorama_part("cube", (0.0, 0.12, 0.0), (0.24, 0.26, 0.24), etch),
            _diorama_part("cube", (0.0, 0.30, 0.0), (0.22, 0.09, 0.22), brass),
            _diorama_part("cube", (0.0, 1.16, 0.0), (0.22, 0.10, 0.22), brass),
            _diorama_part("cube", (0.0, 2.08, 0.0), (0.26, 0.10, 0.26), brass),
            _diorama_part("cube", (0.0, 2.44, 0.0), (0.34, 0.58, 0.34), mid_s),
            _diorama_part("cube", (0.0, 2.80, 0.0), (0.26, 0.11, 0.26), brass),
            _diorama_part("cube", (0.0, 2.95, 0.0), (0.15, 0.22, 0.15), brass),
        ])
        for side in (-1, 1):
            parts.extend([
                _diorama_part("cube", (side * 0.44, 2.44, 0.0), (0.56, 0.76, 0.11), etch),
                _diorama_part("cube", (side * 0.56, 2.86, 0.0), (0.48, 0.48, 0.095), etch, rot=(0, 0, side * 28)),
                _diorama_part("cube", (side * 0.56, 2.02, 0.0), (0.48, 0.48, 0.095), etch, rot=(0, 0, -side * 28)),
                _diorama_part("cube", (side * 0.80, 2.44, 0.0), (0.21, 0.92, 0.08), steel),
                _diorama_part("cube", (side * 0.72, 3.02, 0.0), (0.19, 0.56, 0.065), steel, rot=(0, 0, side * 24)),
                _diorama_part("cube", (side * 0.72, 1.86, 0.0), (0.19, 0.56, 0.065), steel, rot=(0, 0, -side * 24)),
            ])
    elif icon == "simple_wooden_staff":
        # One-handed seasoned ashwood staff with leather grip wrap & brass ferrules
        parts.extend([
            _diorama_part("cube", (0.0, 0.08, 0.0), (0.145, 0.14, 0.145), (196, 158, 72)),
            _diorama_part("cube", (0.0, 1.32, 0.0), (0.125, 2.42, 0.125), (146, 104, 62)),
            _diorama_part("cube", (0.0, 1.06, 0.0), (0.145, 0.52, 0.145), (94, 58, 36)),
            _diorama_part("cube", (0.0, 2.52, 0.0), (0.155, 0.16, 0.155), (196, 158, 72)),
            _diorama_part("sphere", (0.0, 2.66, 0.0), (0.16, 0.16, 0.16), (132, 92, 54)),
        ])
    elif icon == "cantors_apprentice_stave" or sub == "staff":
        # Carved arcane stave crowned with gilded collar, prongs & glowing focus crystal orb
        shaft_rgb = tuple(getattr(item_obj, "primary_rgb", (84, 54, 34)))
        wrap_rgb = tuple(getattr(item_obj, "accent_rgb", (36, 62, 128)))
        crys_rgb = tuple(getattr(item_obj, "crystal_rgb", (96, 214, 255)))
        parts.extend([
            _diorama_part("cube", (0.0, 0.08, 0.0), (0.15, 0.14, 0.15), (218, 178, 72)),
            _diorama_part("cube", (0.0, 1.26, 0.0), (0.125, 2.30, 0.125), shaft_rgb),
            _diorama_part("cube", (0.0, 1.02, 0.0), (0.148, 0.50, 0.148), wrap_rgb),
            _diorama_part("cube", (0.0, 2.42, 0.0), (0.24, 0.16, 0.24), (218, 178, 72)),
            _diorama_part("cube", (-0.11, 2.60, 0.0), (0.065, 0.30, 0.065), (232, 192, 82)),
            _diorama_part("cube", (0.11, 2.60, 0.0), (0.065, 0.30, 0.065), (232, 192, 82)),
            _diorama_part("sphere", (0.0, 2.68, 0.0), (0.28, 0.30, 0.28), crys_rgb, unlit=True),
        ])
    elif get_sword_visual(icon) is not None:
        # Spec-driven catalog sword: one connected stack pommel -> grip -> guard -> blade (+ fuller/tip)
        vis = get_sword_visual(icon)
        is_2h = bool(getattr(item_obj, "is_two_handed", False))
        blade_rgb, trim_rgb, grip_rgb = vis.blade_rgb, vis.trim_rgb, vis.grip_rgb
        pommel_rgb = vis.pommel_rgb if vis.pommel_rgb is not None else trim_rgb
        blade_hi = tuple(min(255, int(c * 1.12 + 14)) for c in blade_rgb)
        grip_h = 0.60 if is_2h else 0.44
        guard_y = 0.12 + grip_h + 0.065
        base_y = guard_y + 0.065
        blen = vis.blade_len * 1.62
        bw = max(0.12, vis.blade_w * 1.7)
        if vis.pommel == "disc":
            parts.append(_diorama_part("cube", (0.0, 0.07, 0.0), (0.26, 0.10, 0.26), pommel_rgb))
        elif vis.pommel == "wheel":
            parts.append(_diorama_part("cube", (0.0, 0.07, 0.0), (0.20, 0.16, 0.20), pommel_rgb))
            parts.append(_diorama_part("cube", (0.0, 0.07, 0.0), (0.26, 0.10, 0.26), pommel_rgb, rot=(0.0, 45.0, 0.0)))
        elif vis.pommel == "spike":
            parts.append(_diorama_part("cube", (0.0, 0.08, 0.0), (0.20, 0.16, 0.20), pommel_rgb))
            parts.append(_diorama_part("cube", (0.0, -0.02, 0.0), (0.09, 0.16, 0.09), pommel_rgb))
        else:
            parts.append(_diorama_part("sphere", (0.0, 0.08, 0.0), (0.22, 0.22, 0.22), pommel_rgb))
        parts.append(_diorama_part("cube", (0.0, 0.12 + grip_h * 0.5, 0.0), (0.12, grip_h, 0.12), grip_rgb))
        if vis.guard == "short":
            parts.append(_diorama_part("cube", (0.0, guard_y, 0.0), (0.34, 0.13, 0.15), trim_rgb))
        elif vis.guard == "wide":
            parts.append(_diorama_part("cube", (0.0, guard_y, 0.0), (0.92, 0.13, 0.15), trim_rgb))
            parts.append(_diorama_part("cube", (-0.46, guard_y + 0.05, 0.0), (0.12, 0.22, 0.17), trim_rgb))
            parts.append(_diorama_part("cube", (0.46, guard_y + 0.05, 0.0), (0.12, 0.22, 0.17), trim_rgb))
        elif vis.guard == "winged":
            parts.append(_diorama_part("cube", (0.0, guard_y, 0.0), (0.78, 0.13, 0.15), trim_rgb))
            parts.append(_diorama_part("cube", (-0.40, guard_y + 0.12, 0.0), (0.14, 0.30, 0.15), trim_rgb, rot=(0.0, 0.0, 14.0)))
            parts.append(_diorama_part("cube", (0.40, guard_y + 0.12, 0.0), (0.14, 0.30, 0.15), trim_rgb, rot=(0.0, 0.0, -14.0)))
        elif vis.guard == "disc":
            parts.append(_diorama_part("cube", (0.0, guard_y, 0.0), (0.52, 0.10, 0.52), trim_rgb))
        elif vis.guard == "basket":
            parts.append(_diorama_part("cube", (0.0, guard_y, 0.0), (0.58, 0.13, 0.15), trim_rgb))
            parts.append(_diorama_part("cube", (-0.27, guard_y + 0.18, 0.0), (0.07, 0.40, 0.115), trim_rgb))
            parts.append(_diorama_part("cube", (0.27, guard_y + 0.18, 0.0), (0.07, 0.40, 0.115), trim_rgb))
            parts.append(_diorama_part("cube", (0.0, guard_y + 0.34, 0.0), (0.55, 0.07, 0.115), trim_rgb))
            parts.append(_diorama_part("cube", (0.0, guard_y + 0.07, 0.09), (0.07, 0.07, 0.20), trim_rgb))
        else:
            parts.append(_diorama_part("cube", (0.0, guard_y, 0.0), (0.68, 0.13, 0.15), trim_rgb))
        if vis.curve > 0.0 or vis.wavy:
            pts_b: list[tuple[float, float]] = [(0.0, base_y - 0.02)]
            for i in range(1, 6):
                t = i / 5.0
                if vis.wavy:
                    dx = 0.07 * (1 if i % 2 else -1) if i < 5 else 0.0
                else:
                    dx = vis.curve * 0.55 * blen * t * t
                pts_b.append((dx, base_y + blen * t))
            _add_chain(
                pts_b,
                [bw * (1.0 - 0.10 * i) for i in range(5)],
                0.075,
                [blade_rgb] * 5,
                overlap=0.07,
            )
        else:
            parts.append(_diorama_part("cube", (0.0, base_y + blen * 0.5, 0.0), (bw, blen, 0.075), blade_rgb))
            parts.append(_diorama_part("cube", (0.0, base_y + blen + 0.12, 0.0), (bw * 0.55, 0.26, 0.06), blade_hi))
        if vis.glow_rgb is not None and not vis.wavy and vis.curve <= 0.0:
            parts.append(_diorama_part("cube", (0.0, base_y + blen * 0.48, 0.0), (bw * 0.30, blen * 0.78, 0.092), vis.glow_rgb, unlit=True))
        elif vis.glow_rgb is not None:
            parts.append(_diorama_part("sphere", (0.0, 0.07, 0.0), (0.14, 0.14, 0.14), vis.glow_rgb, unlit=True))
    elif icon in ("singing_steel_blade", "rune_etched_longsword", "starforged_claymore"):
        blade_rgb = tuple(getattr(item_obj, "primary_rgb", (196, 212, 236)))
        glow_rgb = tuple(getattr(item_obj, "accent_rgb", (112, 214, 255)))
        b_len = 2.08 if icon == "starforged_claymore" else (1.78 if icon == "rune_etched_longsword" else 1.54)
        parts.extend([
            _diorama_part("sphere", (0.0, 0.06, 0.0), (0.20, 0.20, 0.20), glow_rgb, unlit=True),
            _diorama_part("cube", (0.0, 0.38, 0.0), (0.12, 0.58, 0.12), (52, 42, 92)),
            _diorama_part("cube", (0.0, 0.70, 0.0), (0.86, 0.12, 0.14), (228, 188, 74)),
            _diorama_part("cube", (0.0, 0.72 + b_len * 0.5, 0.0), (0.24, b_len, 0.075), blade_rgb),
            _diorama_part("cube", (0.0, 0.72 + b_len * 0.48, 0.0), (0.08, b_len * 0.84, 0.092), glow_rgb, unlit=True),
            _diorama_part("cube", (0.0, 0.72 + b_len + 0.14, 0.0), (0.13, 0.28, 0.06), (242, 248, 255)),
        ])
    elif sub == "mace":
        # Cleric-derived 3D mace diorama model (5 silhouettes, 1H/2H proportions, single-connected)
        style = str(getattr(item_obj, "visual_style", "flanged") or "flanged")
        head_rgb = tuple(getattr(item_obj, "primary_rgb", (182, 192, 208)))
        haft_rgb = tuple(getattr(item_obj, "accent_rgb", (92, 58, 36)))
        gem_rgb = tuple(getattr(item_obj, "gem_rgb", (222, 184, 72)))
        head_hi = tuple(min(255, int(c * 1.18 + 14)) for c in head_rgb)
        head_dk = tuple(max(0, int(c * 0.68)) for c in head_rgb)
        is_2h = bool(getattr(item_obj, "is_two_handed", False))
        is_magic = getattr(item_obj, "rarity", None) is not None and getattr(item_obj.rarity, "id", "common") != "common"
        haft_len = 2.10 if is_2h else 1.48
        hs = 1.18 if is_2h else 1.0
        hy = 0.16 + haft_len + 0.14 * hs
        parts.extend([
            _diorama_part("cube", (0.0, 0.10, 0.0), (0.16 * hs, 0.14, 0.16 * hs), gem_rgb),
            _diorama_part("cube", (0.0, 0.16 + haft_len * 0.5, 0.0), (0.115 * hs, haft_len, 0.115 * hs), haft_rgb),
            _diorama_part("cube", (0.0, 0.46, 0.0), (0.14 * hs, 0.48 if is_2h else 0.34, 0.14 * hs), (78, 48, 30)),
            _diorama_part("cube", (0.0, hy - 0.22 * hs, 0.0), (0.21 * hs, 0.14 * hs, 0.21 * hs), gem_rgb),
        ])
        if style == "flanged":
            parts.extend([
                _diorama_part("cube", (0.0, hy, 0.0), (0.34 * hs, 0.34 * hs, 0.34 * hs), head_hi),
                _diorama_part("cube", (0.0, hy, 0.0), (0.52 * hs, 0.28 * hs, 0.10 * hs), head_rgb),
                _diorama_part("cube", (0.0, hy, 0.0), (0.10 * hs, 0.295 * hs, 0.52 * hs), head_rgb),
                _diorama_part("cube", (0.0, hy + 0.24 * hs, 0.0), (0.16 * hs, 0.18 * hs, 0.16 * hs), gem_rgb, unlit=is_magic),
            ])
        elif style == "knobbed":
            parts.extend([
                _diorama_part("sphere", (0.0, hy, 0.0), (0.42 * hs, 0.42 * hs, 0.42 * hs), head_rgb),
                _diorama_part("cube", (0.0, hy, 0.0), (0.56 * hs, 0.14 * hs, 0.14 * hs), head_hi),
                _diorama_part("cube", (0.0, hy, 0.0), (0.14 * hs, 0.155 * hs, 0.56 * hs), head_hi),
                _diorama_part("cube", (0.0, hy + 0.26 * hs, 0.0), (0.14 * hs, 0.22 * hs, 0.14 * hs), gem_rgb, unlit=is_magic),
            ])
        elif style == "hammer":
            parts.extend([
                _diorama_part("cube", (0.0, hy, 0.0), (0.32 * hs, 0.30 * hs, 0.30 * hs), head_dk),
                _diorama_part("cube", (0.26 * hs, hy, 0.0), (0.34 * hs, 0.36 * hs, 0.34 * hs), head_rgb),
                _diorama_part("cube", (0.44 * hs, hy, 0.0), (0.08 * hs, 0.40 * hs, 0.38 * hs), head_hi),
                _diorama_part("cube", (-0.28 * hs, hy, 0.0), (0.36 * hs, 0.16 * hs, 0.14 * hs), head_hi),
                _diorama_part("cube", (0.0, hy + 0.24 * hs, 0.0), (0.13 * hs, 0.22 * hs, 0.13 * hs), gem_rgb, unlit=is_magic),
            ])
        elif style == "ceremonial":
            parts.extend([
                _diorama_part("cube", (0.0, hy - 0.04 * hs, 0.0), (0.30 * hs, 0.26 * hs, 0.30 * hs), head_rgb),
                _diorama_part("cube", (0.0, hy + 0.12 * hs, 0.0), (0.44 * hs, 0.22 * hs, 0.44 * hs), head_hi),
                _diorama_part("cube", (0.0, hy + 0.12 * hs, 0.0), (0.49 * hs, 0.16 * hs, 0.11 * hs), gem_rgb),
                _diorama_part("cube", (0.0, hy + 0.12 * hs, 0.0), (0.11 * hs, 0.175 * hs, 0.49 * hs), gem_rgb),
                _diorama_part("sphere", (0.0, hy + 0.30 * hs, 0.0), (0.22 * hs, 0.22 * hs, 0.22 * hs), gem_rgb, unlit=is_magic),
            ])
        else:
            parts.extend([
                _diorama_part("cube", (0.0, hy - 0.08 * hs, 0.0), (0.16 * hs, 0.24 * hs, 0.16 * hs), head_dk),
                _diorama_part("sphere", (0.0, hy + 0.14 * hs, 0.0), (0.44 * hs, 0.44 * hs, 0.44 * hs), head_rgb),
                _diorama_part("cube", (0.0, hy + 0.14 * hs, 0.0), (0.47 * hs, 0.12 * hs, 0.45 * hs), gem_rgb, unlit=is_magic),
                _diorama_part("cube", (0.0, hy + 0.14 * hs, 0.0), (0.12 * hs, 0.45 * hs, 0.47 * hs), gem_rgb, unlit=is_magic),
            ])
    elif sub == "sword":
        parts.extend([
            _diorama_part("cube", (0.0, 0.24, 0.0), (0.12, 0.42, 0.12), (118, 72, 42)),
            _diorama_part("cube", (0.0, 0.48, 0.0), (0.62, 0.13, 0.15), (206, 214, 226)),
            _diorama_part("cube", (0.0, 1.18, 0.0), (0.22, 1.28, 0.075), (218, 228, 242)),
        ])
    elif icon == "sickle" or sub == "sickle":
        # Connected botanical crescent sickle with timber handle and arched blade
        p_rgb = tuple(getattr(item_obj, "primary_rgb", (206, 218, 234)))
        a_rgb = tuple(getattr(item_obj, "accent_rgb", (132, 88, 52)))
        parts.extend([
            _diorama_part("cube", (-0.18, 0.42, 0.0), (0.14, 0.72, 0.14), a_rgb),
            _diorama_part("cube", (-0.18, 0.80, 0.0), (0.18, 0.12, 0.18), (196, 162, 74)),
        ])
        _add_chain(
            [(-0.18, 0.84), (-0.22, 1.24), (0.06, 1.54), (0.48, 1.58), (0.76, 1.36)],
            [0.12, 0.11, 0.10, 0.08],
            0.06,
            [p_rgb, p_rgb, p_rgb, p_rgb],
            overlap=0.06,
        )
    elif icon == "pickaxe" or sub == "pickaxe":
        # Sturdy carved timber haft + iron collar + smoothly arched connected pickaxe head
        parts.extend([
            _diorama_part("cube", (0.0, 0.86, 0.0), (0.13, 1.68, 0.13), (132, 86, 50)),
            _diorama_part("cube", (0.0, 1.56, 0.0), (0.24, 0.22, 0.22), (96, 104, 116)),
        ])
        _add_chain(
            [(-0.84, 1.24), (-0.42, 1.52), (0.0, 1.60), (0.42, 1.52), (0.84, 1.24)],
            [0.10, 0.145, 0.145, 0.10],
            0.13,
            [(224, 232, 244), (186, 196, 210), (186, 196, 210), (224, 232, 244)],
            overlap=0.06,
        )
    elif icon == "fishing_rod" or sub == "fishing_rod":
        # Continuous gently curving timber rod + brass reel + line anchored at tip + red-and-white bobber
        rod_pts = [(-0.56, 0.08), (-0.36, 0.50), (-0.12, 1.04), (0.16, 1.54), (0.46, 1.92)]
        _add_chain(
            rod_pts,
            [0.105, 0.078, 0.058, 0.042],
            0.095,
            [(104, 66, 38), (146, 100, 58), (168, 120, 72), (192, 144, 92)],
            overlap=0.05,
        )
        tip_x, tip_y = rod_pts[-1]
        bob_y = 0.78
        line_len = tip_y - bob_y
        parts.extend([
            # Brass reel mounted cleanly on the lower grip
            _diorama_part("cube", (-0.34, 0.52, 0.09), (0.15, 0.15, 0.11), (228, 184, 68)),
            # Taut white fishing line anchored directly at the rod tip down to the bobber
            _diorama_part("cube", (tip_x, bob_y + line_len * 0.5, 0.0), (0.022, line_len, 0.022), (238, 246, 252), unlit=True),
            # Red-and-white bobber attached cleanly to the bottom of the line
            _diorama_part("sphere", (tip_x, bob_y, 0.0), (0.17, 0.10, 0.17), (232, 54, 48)),
            _diorama_part("sphere", (tip_x, bob_y - 0.06, 0.0), (0.17, 0.10, 0.17), (246, 248, 252)),
        ])
    elif getattr(item_obj, "category", "") == "armor":
        # Humanoid armor piece 3D models (inspired by Undead Cleric armor & Acolyte/Hierophant cloth)
        slot = getattr(item_obj, "armor_slot", "chest")
        acls = getattr(item_obj, "armor_class", "caster")
        shape = getattr(item_obj, "visual_shape", "robe")
        p_rgb = tuple(getattr(item_obj, "primary_rgb", (120, 130, 150)))
        a_rgb = tuple(getattr(item_obj, "accent_rgb", (206, 174, 78)))
        p_dark = tuple(max(12, int(c * 0.72)) for c in p_rgb)
        p_hi = tuple(min(255, int(c * 1.16)) for c in p_rgb)
        stand_wood = (92, 66, 44)
        shadow_in = (26, 28, 36)

        if slot == "head":
            # Subtle dark interior head form so hoods/helms/crowns read cleanly as wearable headwear
            if acls == "caster":
                if shape in ("circlet", "chaplet", "tiara"):
                    # Open browband / filigree crown / tiara (no fighter faceplate!)
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.72, 0.34), (0.68, 0.12, 0.08), p_rgb),
                        _diorama_part("cube", (0.0, 0.72, -0.34), (0.68, 0.12, 0.08), p_rgb),
                        _diorama_part("cube", (-0.34, 0.72, 0.0), (0.08, 0.12, 0.68), p_rgb),
                        _diorama_part("cube", (0.34, 0.72, 0.0), (0.08, 0.12, 0.68), p_rgb),
                        _diorama_part("cube", (0.0, 0.86, 0.34), (0.24, 0.18, 0.11), p_hi),
                        _diorama_part("cube", (0.0, 0.86, 0.39), (0.10, 0.10, 0.05), a_rgb),
                    ])
                    if shape in ("tiara", "chaplet"):
                        parts.extend([
                            _diorama_part("cube", (-0.22, 0.84, 0.34), (0.10, 0.12, 0.08), p_hi),
                            _diorama_part("cube", (0.22, 0.84, 0.34), (0.10, 0.12, 0.08), p_hi),
                            _diorama_part("cube", (0.0, 1.00, 0.34), (0.10, 0.10, 0.08), p_hi),
                        ])
                elif shape == "mitre":
                    # Tall twin-peaked ceremonial cloth mitre with embroidered bands & back lappets
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.62, 0.0), (0.68, 0.24, 0.62), p_rgb),
                        _diorama_part("cube", (0.0, 0.96, 0.14), (0.62, 0.48, 0.22), p_rgb),
                        _diorama_part("cube", (0.0, 1.24, 0.14), (0.34, 0.22, 0.18), p_rgb),
                        _diorama_part("cube", (0.0, 0.96, -0.14), (0.62, 0.48, 0.22), p_dark),
                        _diorama_part("cube", (0.0, 0.62, 0.32), (0.71, 0.10, 0.05), a_rgb),
                        _diorama_part("cube", (0.0, 0.96, 0.26), (0.12, 0.56, 0.05), a_rgb),
                        _diorama_part("cube", (-0.16, 0.34, -0.33), (0.12, 0.42, 0.06), a_rgb),
                        _diorama_part("cube", (0.16, 0.34, -0.33), (0.12, 0.42, 0.06), a_rgb),
                    ])
                elif shape == "coronet":
                    # Plush velvet cap encircled by a scalloped bronze/gold coronet rim
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.80, 0.0), (0.64, 0.34, 0.64), p_rgb),
                        _diorama_part("cube", (0.0, 0.64, 0.0), (0.72, 0.16, 0.72), a_rgb),
                        _diorama_part("cube", (-0.28, 0.76, 0.34), (0.12, 0.12, 0.06), a_rgb),
                        _diorama_part("cube", (0.0, 0.78, 0.34), (0.14, 0.16, 0.06), a_rgb),
                        _diorama_part("cube", (0.28, 0.76, 0.34), (0.12, 0.12, 0.06), a_rgb),
                    ])
                elif shape == "chaperon" or str(getattr(item_obj, "id", "") or "").lower() == "vesper_chant_hood":
                    # Fennick-style bent pointed wizard hat with wide brim, buckled band, and tilted spire
                    a_hi = tuple(min(255, int(c * 1.12 + 10)) for c in a_rgb)
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.34, 0.0), (0.12, 0.68, 0.12), stand_wood),
                        _diorama_part("cube", (0.0, 0.04, 0.0), (0.44, 0.08, 0.44), stand_wood),
                        _diorama_part("cube", (0.0, 0.68, 0.0), (1.02, 0.09, 1.02), p_dark),
                        _diorama_part("cube", (0.0, 0.78, 0.0), (0.68, 0.09, 0.68), a_rgb),
                        _diorama_part("cube", (0.0, 0.78, 0.36), (0.18, 0.14, 0.05), a_hi),
                        _diorama_part("cube", (0.0, 0.92, 0.0), (0.62, 0.24, 0.62), p_rgb),
                        _diorama_part("cube", (0.03, 1.14, -0.03), (0.46, 0.24, 0.46), p_rgb, rot=(0, 0, 7)),
                        _diorama_part("cube", (0.10, 1.35, -0.06), (0.32, 0.24, 0.32), p_rgb, rot=(0, 0, -13)),
                        _diorama_part("cube", (0.19, 1.53, -0.09), (0.18, 0.24, 0.18), p_hi, rot=(0, 0, -29)),
                    ])
                else:
                    # Draped cloth hood / headscarf / chaperon / cloth coif / wimple (open face)
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.96, -0.02), (0.72, 0.22, 0.72), p_rgb),
                        _diorama_part("cube", (-0.31, 0.66, -0.04), (0.14, 0.52, 0.64), p_rgb),
                        _diorama_part("cube", (0.31, 0.66, -0.04), (0.14, 0.52, 0.64), p_rgb),
                        _diorama_part("cube", (0.0, 0.66, -0.32), (0.68, 0.58, 0.16), p_dark),
                        _diorama_part("cube", (0.0, 0.38, -0.08), (0.86, 0.18, 0.68), p_dark),
                        _diorama_part("cube", (0.0, 0.98, 0.35), (0.70, 0.08, 0.06), a_rgb),
                    ])
                    if shape in ("hood", "chaperon"):
                        parts.append(_diorama_part("cube", (0.0, 0.88, -0.44), (0.38, 0.28, 0.26), p_dark, rot=(18, 0, 0)))
                    elif shape == "wimple":
                        parts.append(_diorama_part("cube", (0.0, 0.44, 0.24), (0.56, 0.22, 0.12), p_hi))
            elif acls == "leather":
                # Fitted leather cap / arming cap / coif / cowl / huntsman brim / brigandine cap
                parts.extend([
                    _diorama_part("cube", (0.0, 0.34, 0.0), (0.12, 0.68, 0.12), stand_wood),
                    _diorama_part("cube", (0.0, 0.04, 0.0), (0.44, 0.08, 0.44), stand_wood),
                    _diorama_part("cube", (0.0, 0.88, 0.0), (0.66, 0.34, 0.66), p_rgb),
                    _diorama_part("cube", (0.0, 1.04, 0.0), (0.52, 0.12, 0.52), p_hi),
                    _diorama_part("cube", (0.0, 0.72, 0.0), (0.70, 0.10, 0.70), a_rgb),
                ])
                if shape in ("leather_coif", "leather_cowl", "buff_hood", "studded_coif"):
                    parts.extend([
                        _diorama_part("cube", (-0.30, 0.56, -0.06), (0.12, 0.34, 0.52), p_dark),
                        _diorama_part("cube", (0.30, 0.56, -0.06), (0.12, 0.34, 0.52), p_dark),
                        _diorama_part("cube", (0.0, 0.52, -0.24), (0.62, 0.42, 0.14), p_dark),
                    ])
                if shape == "huntsman_cap":
                    parts.append(_diorama_part("cube", (0.0, 0.72, 0.22), (0.86, 0.08, 0.96), p_dark))
                    parts.append(_diorama_part("cube", (0.36, 1.08, -0.04), (0.07, 0.38, 0.13), a_rgb, rot=(0, 0, -14)))
                if shape in ("studded_coif", "brigandine_cap", "banded_cap"):
                    for rx in (-0.22, 0.0, 0.22):
                        parts.append(_diorama_part("cube", (rx, 0.88, 0.34), (0.08, 0.08, 0.04), a_rgb))
                    if shape == "banded_cap":
                        parts.append(_diorama_part("cube", (0.0, 0.92, 0.0), (0.70, 0.38, 0.10), a_rgb))
                        parts.append(_diorama_part("cube", (0.0, 0.92, 0.0), (0.10, 0.38, 0.70), a_rgb))
            else:
                # Fighter steel helms with distinct historical medieval silhouettes!
                if shape == "kettle_hat":
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.34, 0.0), (0.12, 0.68, 0.12), stand_wood),
                        _diorama_part("cube", (0.0, 0.04, 0.0), (0.44, 0.08, 0.44), stand_wood),
                        _diorama_part("cube", (0.0, 0.88, 0.0), (0.62, 0.36, 0.62), p_rgb),
                        _diorama_part("cube", (0.0, 1.08, 0.0), (0.44, 0.12, 0.44), p_hi),
                        _diorama_part("cube", (0.0, 0.68, 0.0), (1.06, 0.09, 1.06), p_dark),
                        _diorama_part("cube", (0.0, 0.76, 0.0), (0.68, 0.08, 0.68), a_rgb),
                    ])
                elif shape == "great_helm":
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.74, 0.0), (0.68, 0.76, 0.68), p_rgb),
                        _diorama_part("cube", (0.0, 1.12, 0.0), (0.64, 0.06, 0.64), p_hi),
                        # Eye slit + cruciform brass reinforcement cross
                        _diorama_part("cube", (0.0, 0.82, 0.34), (0.54, 0.07, 0.04), shadow_in),
                        _diorama_part("cube", (0.0, 0.74, 0.35), (0.10, 0.66, 0.04), a_rgb),
                        _diorama_part("cube", (0.0, 0.74, 0.35), (0.58, 0.08, 0.04), a_rgb),
                    ])
                elif shape == "sallet":
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.88, 0.02), (0.66, 0.44, 0.72), p_rgb),
                        _diorama_part("cube", (0.0, 0.78, 0.36), (0.58, 0.20, 0.10), p_hi),
                        _diorama_part("cube", (0.0, 0.78, 0.41), (0.48, 0.05, 0.04), shadow_in),
                        # Swept lobster-tail neck guard
                        _diorama_part("cube", (0.0, 0.62, -0.44), (0.62, 0.14, 0.44), p_dark, rot=(26, 0, 0)),
                        _diorama_part("cube", (0.0, 1.08, 0.0), (0.10, 0.10, 0.62), a_rgb),
                    ])
                elif shape in ("armet", "close_helm"):
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.84, 0.0), (0.66, 0.56, 0.66), p_rgb),
                        _diorama_part("cube", (0.0, 1.10, 0.0), (0.12, 0.14, 0.58), a_rgb),
                        # Pointed pivoted visor + gorget collar
                        _diorama_part("cube", (0.0, 0.76, 0.38), (0.56, 0.28, 0.16), p_hi),
                        _diorama_part("cube", (0.0, 0.82, 0.46), (0.44, 0.05, 0.04), shadow_in),
                        _diorama_part("cube", (0.0, 0.48, 0.0), (0.76, 0.16, 0.72), p_dark),
                    ])
                else:
                    # Cervelliere, Spangenhelm, Nasal Helm, Bascinet, Barbute
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.34, 0.0), (0.12, 0.68, 0.12), stand_wood),
                        _diorama_part("cube", (0.0, 0.04, 0.0), (0.44, 0.08, 0.44), stand_wood),
                        _diorama_part("cube", (0.0, 0.88, 0.0), (0.66, 0.42, 0.66), p_rgb),
                        _diorama_part("cube", (0.0, 1.10, 0.0), (0.48, 0.14, 0.48), p_hi),
                        _diorama_part("cube", (0.0, 0.68, 0.0), (0.70, 0.09, 0.70), a_rgb),
                    ])
                    if shape == "spangenhelm":
                        parts.append(_diorama_part("cube", (0.0, 0.92, 0.0), (0.70, 0.44, 0.10), a_rgb))
                        parts.append(_diorama_part("cube", (0.0, 0.92, 0.0), (0.10, 0.44, 0.70), a_rgb))
                    elif shape == "nasal_helm":
                        parts.append(_diorama_part("cube", (0.0, 0.55, 0.34), (0.10, 0.30, 0.07), p_hi))
                    elif shape == "bascinet":
                        parts.append(_diorama_part("cube", (0.0, 1.22, 0.0), (0.28, 0.14, 0.28), p_hi))
                        parts.append(_diorama_part("cube", (0.0, 0.46, -0.06), (0.74, 0.32, 0.66), p_dark))
                    elif shape == "barbute":
                        parts.append(_diorama_part("cube", (-0.23, 0.51, 0.21), (0.20, 0.34, 0.24), p_rgb))
                        parts.append(_diorama_part("cube", (0.23, 0.51, 0.21), (0.20, 0.34, 0.24), p_rgb))
                        parts.append(_diorama_part("cube", (0.0, 0.51, -0.23), (0.62, 0.34, 0.16), p_dark))
                # Heraldic swept side wings on winged fighter helms (matching in-game rig silhouettes!)
                iid_l = str(getattr(item_obj, "id", "") or "").lower()
                if shape == "armet" or iid_l in (
                    "tournament_close_helm", "storm_crested_sallet", "gilded_oath_bascinet", "rune_etched_barbute",
                ):
                    a_hi = tuple(min(255, int(c * 1.12 + 10)) for c in a_rgb)
                    for side in (-1.0, 1.0):
                        parts.append(_diorama_part("cube", (side * 0.42, 0.98, -0.04), (0.07, 0.36, 0.22), a_hi, rot=(-16, 0, side * -26)))
                        parts.append(_diorama_part("cube", (side * 0.49, 1.15, -0.11), (0.055, 0.24, 0.15), a_rgb, rot=(-22, 0, side * -34)))

        elif slot == "chest":
            # Humanoid torso armor displayed on a sturdy timber armor-stand peg seated into the torso
            parts.append(_diorama_part("cube", (0.0, 0.36, 0.0), (0.12, 0.72, 0.12), stand_wood))
            if acls == "caster":
                # Draped robe / cassock / shroud / vestment / mantle with flared lower hem & sleeves
                parts.extend([
                    _diorama_part("cube", (0.0, 1.12, 0.0), (0.66, 0.66, 0.38), p_rgb),
                    _diorama_part("cube", (0.0, 0.56, 0.0), (0.76, 0.52, 0.44), p_rgb),
                    _diorama_part("cube", (0.0, 0.32, 0.0), (0.80, 0.10, 0.48), a_rgb),
                    _diorama_part("cube", (0.0, 0.82, 0.0), (0.70, 0.10, 0.42), a_rgb),
                    # Vertical embroidered stole / orphrey band down the front
                    _diorama_part("cube", (0.0, 0.90, 0.215), (0.16, 1.06, 0.05), a_rgb),
                    # Draped sleeves
                    _diorama_part("cube", (-0.46, 1.14, 0.0), (0.26, 0.56, 0.28), p_dark, rot=(0, 0, 10)),
                    _diorama_part("cube", (0.46, 1.14, 0.0), (0.26, 0.56, 0.28), p_dark, rot=(0, 0, -10)),
                    _diorama_part("cube", (0.0, 1.46, 0.0), (0.56, 0.12, 0.34), a_rgb),
                ])
                if shape in ("mantle", "shroud", "houppelande"):
                    parts.append(_diorama_part("cube", (0.0, 1.24, -0.22), (0.82, 0.48, 0.12), p_dark))
            elif acls == "leather":
                # Tailored tunic / jerkin / gambeson / buff coat / cuir bouilli / brigandine
                parts.extend([
                    _diorama_part("cube", (0.0, 1.06, 0.0), (0.68, 0.76, 0.40), p_rgb),
                    _diorama_part("cube", (0.0, 0.64, 0.0), (0.74, 0.22, 0.44), p_dark),
                    _diorama_part("cube", (0.0, 0.78, 0.0), (0.77, 0.10, 0.47), a_rgb),
                    _diorama_part("cube", (0.0, 0.78, 0.24), (0.14, 0.12, 0.05), a_rgb),
                ])
                if shape not in ("jerkin", "studded_jerkin"):
                    parts.extend([
                        _diorama_part("cube", (-0.45, 1.14, 0.0), (0.22, 0.52, 0.24), p_dark, rot=(0, 0, 8)),
                        _diorama_part("cube", (0.45, 1.14, 0.0), (0.22, 0.52, 0.24), p_dark, rot=(0, 0, -8)),
                    ])
                if shape in ("gambeson", "aketon"):
                    for gx in (-0.20, 0.0, 0.20):
                        parts.append(_diorama_part("cube", (gx, 1.08, 0.21), (0.05, 0.66, 0.04), a_rgb))
                elif shape in ("studded_jerkin", "brigandine", "jack_of_plates"):
                    for ry in (0.94, 1.10, 1.26):
                        for rx in (-0.20, 0.0, 0.20):
                            parts.append(_diorama_part("cube", (rx, ry, 0.21), (0.07, 0.07, 0.04), a_rgb))
                elif shape == "cuir_bouilli":
                    parts.append(_diorama_part("cube", (0.0, 1.14, 0.18), (0.58, 0.48, 0.12), p_hi))
            else:
                # Fighter metal chest armor (mail, scale, lamellar, coat of plates, breastplate, gothic/maximilian)
                parts.extend([
                    _diorama_part("cube", (0.0, 1.08, 0.0), (0.72, 0.78, 0.44), p_rgb),
                    _diorama_part("cube", (0.0, 0.62, 0.0), (0.76, 0.24, 0.46), p_dark),
                    # Shoulder pauldrons (like Undead Cleric's!)
                    _diorama_part("cube", (-0.48, 1.32, 0.0), (0.28, 0.28, 0.34), p_hi, rot=(0, 0, 14)),
                    _diorama_part("cube", (0.48, 1.32, 0.0), (0.28, 0.28, 0.34), p_hi, rot=(0, 0, -14)),
                    _diorama_part("cube", (0.0, 0.76, 0.0), (0.79, 0.09, 0.50), a_rgb),
                ])
                if shape in ("byrnie", "hauberk", "scale_armor", "lamellar"):
                    parts.extend([
                        _diorama_part("cube", (-0.46, 1.04, 0.0), (0.22, 0.42, 0.24), p_dark),
                        _diorama_part("cube", (0.46, 1.04, 0.0), (0.22, 0.42, 0.24), p_dark),
                    ])
                    for ry in (0.86, 1.04, 1.22):
                        parts.append(_diorama_part("cube", (0.0, ry, 0.23), (0.64, 0.06, 0.04), a_rgb))
                else:
                    # Sculpted steel breastplate ridge + gorget + tasset flaps
                    parts.extend([
                        _diorama_part("cube", (0.0, 1.14, 0.20), (0.58, 0.52, 0.12), p_hi),
                        _diorama_part("cube", (0.0, 1.48, 0.0), (0.52, 0.12, 0.36), a_rgb),
                        _diorama_part("cube", (-0.22, 0.52, 0.20), (0.26, 0.22, 0.08), p_hi),
                        _diorama_part("cube", (0.22, 0.52, 0.20), (0.26, 0.22, 0.08), p_hi),
                    ])
                    if shape in ("gothic_plate", "maximilian_plate"):
                        for fx in (-0.18, 0.0, 0.18):
                            parts.append(_diorama_part("cube", (fx, 1.14, 0.27), (0.05, 0.46, 0.04), a_rgb))

        elif slot == "hands":
            # Pair of simple mitten/gauntlet cubes with cuff bands (fighter adds knuckle plates, caster a flared cuff)
            for sx in (-0.30, 0.30):
                parts.extend([
                    _diorama_part("cube", (sx, 0.62, 0.0), (0.34, 0.44, 0.30), p_rgb),
                    _diorama_part("cube", (sx + (0.20 if sx < 0 else -0.20), 0.70, 0.0), (0.12, 0.24, 0.20), p_hi),
                    _diorama_part("cube", (sx, 0.88, 0.0), (0.42, 0.14, 0.38), a_rgb),
                ])
                if acls == "fighter":
                    parts.append(_diorama_part("cube", (sx, 0.64, 0.17), (0.26, 0.12, 0.06), a_rgb))
                elif acls == "caster":
                    parts.append(_diorama_part("cube", (sx, 0.97, 0.0), (0.48, 0.06, 0.44), a_rgb))
            # Wrist lanyard joining the pair so the model reads as one hung item
            parts.append(_diorama_part("cube", (0.0, 0.88, 0.0), (0.80, 0.07, 0.10), p_dark))
        elif slot == "feet":
            # Pair of boot/slipper/sabaton cubes: shaft, foot, sole, and shape-driven toe/cuff detail
            for sx in (-0.26, 0.26):
                parts.extend([
                    _diorama_part("cube", (sx, 0.62, -0.06), (0.30, 0.52, 0.30), p_rgb),
                    _diorama_part("cube", (sx, 0.26, 0.06), (0.32, 0.24, 0.52), p_rgb),
                    _diorama_part("cube", (sx, 0.11, 0.06), (0.36, 0.10, 0.56), p_dark),
                    _diorama_part("cube", (sx, 0.90, -0.06), (0.36, 0.08, 0.34), a_rgb),
                ])
                if acls == "fighter":
                    if shape in ("articulated_sabatons", "march_sabatons", "citadel_sabatons", "ironstride_sabatons"):
                        parts.append(_diorama_part("cube", (sx, 0.26, 0.38), (0.20, 0.14, 0.18), a_rgb))
                    else:
                        parts.append(_diorama_part("cube", (sx, 0.28, 0.34), (0.20, 0.14, 0.06), a_rgb))
                elif acls == "caster" and shape in (
                    "soft_shoes", "velvet_slippers", "hush_slippers", "saint_slippers", "firmament_treads",
                ):
                    # Pointed upturned elfin/wizard shoe tip
                    parts.append(_diorama_part("cube", (sx, 0.25, 0.38), (0.18, 0.12, 0.18), p_rgb))
                    parts.append(_diorama_part("cube", (sx, 0.32, 0.49), (0.11, 0.09, 0.13), a_rgb, rot=(-24, 0, 0)))
                elif acls == "leather" and shape in (
                    "riding_boots", "laced_boots", "trail_boots", "league_boots", "eclipse_striders",
                ):
                    parts.append(_diorama_part("cube", (sx, 0.98, -0.06), (0.40, 0.10, 0.38), a_rgb))
            # Lace cord joining the pair so the model reads as one hung item
            parts.append(_diorama_part("cube", (0.0, 0.88, -0.06), (0.60, 0.07, 0.10), p_dark))
        else:
            # Humanoid Leg Armor (Leather Pants & Fighter Greaves/Leg Harness)
            parts.extend([
                # Waist belt / hip yoke connecting both legs
                _diorama_part("cube", (0.0, 1.18, 0.0), (0.70, 0.22, 0.38), p_dark),
                _diorama_part("cube", (0.0, 1.22, 0.0), (0.74, 0.09, 0.42), a_rgb),
                _diorama_part("cube", (0.0, 1.22, 0.22), (0.14, 0.12, 0.05), a_rgb),
                # Left & right thighs + shins
                _diorama_part("cube", (-0.20, 0.84, 0.0), (0.26, 0.52, 0.28), p_rgb),
                _diorama_part("cube", (0.20, 0.84, 0.0), (0.26, 0.52, 0.28), p_rgb),
                _diorama_part("cube", (-0.20, 0.34, 0.0), (0.24, 0.50, 0.26), p_dark if acls == "leather" else p_rgb),
                _diorama_part("cube", (0.20, 0.34, 0.0), (0.24, 0.50, 0.26), p_dark if acls == "leather" else p_rgb),
            ])
            # Knee cops / poleyns or leather knee patches
            if acls == "fighter" or shape in ("leather_cuisses", "studded_leggings", "splinted_leather", "brigandine_legs"):
                parts.extend([
                    _diorama_part("cube", (-0.20, 0.60, 0.14), (0.29, 0.16, 0.10), p_hi if acls == "fighter" else a_rgb),
                    _diorama_part("cube", (0.20, 0.60, 0.14), (0.29, 0.16, 0.10), p_hi if acls == "fighter" else a_rgb),
                ])
            if acls == "fighter" and shape in ("poleyn_legs", "tasset_cuisses", "curved_plate_legs", "gothic_legs", "maximilian_legs"):
                # Winged poleyns & hip tassets
                parts.extend([
                    _diorama_part("cube", (-0.34, 0.60, 0.04), (0.08, 0.13, 0.16), a_rgb),
                    _diorama_part("cube", (0.34, 0.60, 0.04), (0.08, 0.13, 0.16), a_rgb),
                    _diorama_part("cube", (-0.22, 1.04, 0.18), (0.28, 0.22, 0.08), a_rgb),
                    _diorama_part("cube", (0.22, 1.04, 0.18), (0.28, 0.22, 0.08), a_rgb),
                ])
    elif getattr(item_obj, "category", "") == "trinket":
        # 3D models for Necklaces (chain loop + sculpted amulet/pendant) and Charms (pocket talismans)
        tslot = getattr(item_obj, "trinket_slot", getattr(item_obj, "subtype", "necklace"))
        shape = getattr(item_obj, "visual_shape", "medallion")
        p_rgb = tuple(getattr(item_obj, "primary_rgb", (224, 184, 72)))
        a_rgb = tuple(getattr(item_obj, "accent_rgb", (64, 132, 214)))
        p_dark = tuple(max(12, int(c * 0.72)) for c in p_rgb)
        p_hi = tuple(min(255, int(c * 1.16)) for c in p_rgb)
        chain_col = (214, 182, 92) if shape not in ("hag_stone", "nazar", "beads") else (168, 146, 108)

        if tslot == "necklace":
            if shape == "phylactery":
                # Chain connects directly into both end-caps of the horizontal phylactery cylinder
                _add_chain(
                    [(-0.24, 0.72), (-0.36, 1.08), (-0.34, 1.46), (-0.16, 1.72), (0.16, 1.72), (0.34, 1.46), (0.36, 1.08), (0.24, 0.72)],
                    [0.055] * 7,
                    0.055,
                    [chain_col] * 7,
                    overlap=0.06,
                )
                parts.extend([
                    _diorama_part("cube", (0.0, 0.62, 0.0), (0.54, 0.22, 0.22), p_rgb),
                    _diorama_part("cube", (-0.26, 0.62, 0.0), (0.09, 0.26, 0.26), a_rgb),
                    _diorama_part("cube", (0.26, 0.62, 0.0), (0.09, 0.26, 0.26), a_rgb),
                ])
            elif shape == "beads":
                # Cord passes continuously through all 5 strung amber/wooden beads
                _add_chain(
                    [(-0.26, 0.88), (-0.36, 1.24), (-0.32, 1.54), (-0.14, 1.72), (0.14, 1.72), (0.32, 1.54), (0.36, 1.24), (0.26, 0.88), (0.14, 0.72), (0.0, 0.64), (-0.14, 0.72), (-0.26, 0.88)],
                    [0.05] * 11,
                    0.05,
                    [chain_col] * 11,
                    overlap=0.05,
                )
                for bx, by in ((-0.26, 0.88), (-0.14, 0.72), (0.0, 0.64), (0.14, 0.72), (0.26, 0.88)):
                    parts.append(_diorama_part("sphere", (bx, by, 0.0), (0.18, 0.18, 0.18), p_rgb))
            else:
                # Connected chain loop arching smoothly into the top pendant bail
                _add_chain(
                    [(0.0, 0.78), (-0.34, 1.04), (-0.36, 1.44), (-0.16, 1.72), (0.16, 1.72), (0.36, 1.44), (0.34, 1.04), (0.0, 0.78)],
                    [0.055] * 7,
                    0.055,
                    [chain_col] * 7,
                    overlap=0.06,
                )
                if shape == "cornicello":
                    _add_chain(
                        [(0.0, 0.78), (-0.04, 0.56), (-0.10, 0.36), (-0.04, 0.18)],
                        [0.14, 0.11, 0.07],
                        0.10,
                        [p_rgb, p_rgb, p_hi],
                        overlap=0.06,
                    )
                    parts.append(_diorama_part("cube", (0.0, 0.80, 0.0), (0.16, 0.10, 0.14), a_rgb))
                else:
                    # Medallion, Nazar eye, Hag stone, Bulla, Scarab, Carnelian gem, Seal of Solomon
                    parts.extend([
                        _diorama_part("cube", (0.0, 0.76, 0.0), (0.13, 0.14, 0.11), a_rgb),
                        _diorama_part("cube", (0.0, 0.50, 0.0), (0.44, 0.46, 0.14), p_rgb, rot=(0, 0, 45 if shape in ("star_seal", "gem_pendant") else 0)),
                        _diorama_part("cube", (0.0, 0.50, 0.07), (0.24, 0.24, 0.06), a_rgb),
                        _diorama_part("cube", (0.0, 0.50, 0.10), (0.11, 0.11, 0.04), (24, 28, 38) if shape in ("nazar", "hag_stone") else p_hi),
                    ])
        else:
            # Musical Instruments (lyre, panpipes, lute, cittern, harp) & Pocket Charms
            if shape == "lyre":
                parts.extend([
                    _diorama_part("cube", (0.0, 0.34, 0.0), (0.62, 0.34, 0.16), p_rgb),
                    _diorama_part("cube", (-0.24, 0.78, 0.0), (0.10, 0.64, 0.11), p_dark),
                    _diorama_part("cube", (0.24, 0.78, 0.0), (0.10, 0.64, 0.11), p_dark),
                    _diorama_part("cube", (0.0, 1.06, 0.0), (0.64, 0.11, 0.14), a_rgb),
                    _diorama_part("cube", (-0.10, 0.72, 0.0), (0.03, 0.62, 0.03), a_rgb),
                    _diorama_part("cube", (0.0, 0.72, 0.0), (0.03, 0.62, 0.03), a_rgb),
                    _diorama_part("cube", (0.10, 0.72, 0.0), (0.03, 0.62, 0.03), a_rgb),
                ])
            elif shape == "panpipes":
                for idx, h in enumerate((0.92, 0.84, 0.76, 0.68, 0.60, 0.52, 0.44)):
                    px = -0.30 + idx * 0.10
                    parts.append(_diorama_part("cube", (px, 0.30 + h * 0.5, 0.0), (0.095, h, 0.10), p_rgb if idx % 2 == 0 else p_hi))
                parts.extend([
                    _diorama_part("cube", (0.0, 0.64, 0.0), (0.76, 0.10, 0.14), a_rgb),
                    _diorama_part("cube", (0.0, 0.44, 0.0), (0.76, 0.08, 0.14), a_rgb),
                ])
            elif shape in ("lute", "cittern"):
                parts.extend([
                    _diorama_part("sphere", (0.0, 0.44, 0.0), (0.56, 0.62, 0.28 if shape == "lute" else 0.18), p_rgb),
                    _diorama_part("cube", (0.0, 0.46, 0.12), (0.18, 0.18, 0.04), (36, 26, 20)),
                    _diorama_part("cube", (0.0, 0.94, 0.0), (0.12, 0.54, 0.09), p_dark),
                    _diorama_part("cube", (0.0, 1.22, -0.02), (0.16, 0.16, 0.10), a_rgb),
                    _diorama_part("cube", (0.0, 0.74, 0.09), (0.07, 0.72, 0.03), a_rgb),
                ])
            elif shape == "harp":
                parts.extend([
                    _diorama_part("cube", (-0.24, 0.66, 0.0), (0.11, 0.96, 0.14), p_rgb),
                    _diorama_part("cube", (0.0, 0.24, 0.0), (0.64, 0.14, 0.18), p_dark),
                    _diorama_part("cube", (0.06, 0.62, 0.0), (0.14, 0.86, 0.18), p_rgb, rot=(0, 0, -26)),
                    _diorama_part("cube", (0.0, 1.06, 0.0), (0.56, 0.12, 0.12), p_hi, rot=(0, 0, -14)),
                    _diorama_part("cube", (-0.12, 0.66, 0.0), (0.03, 0.78, 0.03), a_rgb),
                    _diorama_part("cube", (-0.02, 0.62, 0.0), (0.03, 0.68, 0.03), a_rgb),
                    _diorama_part("cube", (0.08, 0.56, 0.0), (0.03, 0.56, 0.03), a_rgb),
                ])
            elif shape == "horseshoe":
                _add_chain(
                    [(-0.26, 1.06), (-0.30, 0.62), (-0.16, 0.36), (0.16, 0.36), (0.30, 0.62), (0.26, 1.06)],
                    [0.13] * 5,
                    0.10,
                    [p_rgb, p_rgb, p_hi, p_rgb, p_rgb],
                    overlap=0.08,
                )
            elif shape == "clover":
                parts.extend([
                    _diorama_part("cube", (0.0, 0.40, 0.0), (0.08, 0.48, 0.08), p_dark),
                    _diorama_part("cube", (-0.14, 0.79, 0.0), (0.24, 0.24, 0.08), p_rgb, rot=(0, 0, 22)),
                    _diorama_part("cube", (0.14, 0.79, 0.0), (0.24, 0.24, 0.08), p_rgb, rot=(0, 0, -22)),
                    _diorama_part("cube", (-0.14, 0.57, 0.0), (0.22, 0.22, 0.08), p_hi, rot=(0, 0, -18)),
                    _diorama_part("cube", (0.14, 0.57, 0.0), (0.22, 0.22, 0.08), p_hi, rot=(0, 0, 18)),
                    _diorama_part("cube", (0.0, 0.68, 0.05), (0.14, 0.14, 0.09), a_rgb),
                ])
            elif shape == "sachet":
                parts.extend([
                    _diorama_part("cube", (0.0, 0.54, 0.0), (0.48, 0.54, 0.38), p_rgb),
                    _diorama_part("cube", (0.0, 0.86, 0.0), (0.28, 0.14, 0.26), a_rgb),
                    _diorama_part("cube", (0.0, 1.01, 0.0), (0.36, 0.20, 0.30), p_dark),
                    _diorama_part("cube", (-0.14, 0.78, 0.14), (0.08, 0.24, 0.07), a_rgb, rot=(0, 0, -18)),
                    _diorama_part("cube", (0.14, 0.78, 0.14), (0.08, 0.24, 0.07), a_rgb, rot=(0, 0, 18)),
                ])
            elif shape in ("scroll_charm", "lead_roll"):
                parts.extend([
                    _diorama_part("cube", (0.0, 0.72, 0.0), (0.26, 0.74, 0.26), p_rgb, rot=(0, 0, 12)),
                    _diorama_part("cube", (0.0, 0.72, 0.0), (0.30, 0.12, 0.30), a_rgb, rot=(0, 0, 12)),
                    _diorama_part("cube", (0.075, 1.08, 0.0), (0.30, 0.10, 0.30), p_dark, rot=(0, 0, 12)),
                    _diorama_part("cube", (-0.075, 0.36, 0.0), (0.30, 0.10, 0.30), p_dark, rot=(0, 0, 12)),
                    _diorama_part("cube", (0.0, 0.72, 0.14), (0.14, 0.14, 0.06), a_rgb),
                ])
            elif shape == "dead_star":
                # Jagged obsidian comet shard veined with radiant golden starlight & violet core
                parts.extend([
                    _diorama_part("cube", (0.0, 0.72, 0.0), (0.36, 0.68, 0.24), p_rgb, rot=(0, 0, 14)),
                    _diorama_part("cube", (0.0, 0.72, 0.0), (0.50, 0.34, 0.20), p_dark, rot=(0, 0, -28)),
                    _diorama_part("cube", (0.0, 0.72, 0.0), (0.28, 0.28, 0.28), a_rgb, rot=(0, 0, 45), unlit=True),
                    _diorama_part("cube", (0.0, 0.72, 0.13), (0.14, 0.44, 0.05), a_rgb, rot=(0, 0, 14), unlit=True),
                    _diorama_part("cube", (0.0, 1.06, 0.0), (0.18, 0.18, 0.12), (248, 206, 74)),
                ])
            else:
                # Rabbit's foot, knot cord, birch tally, lodestone, incantation bowl shard
                parts.extend([
                    _diorama_part("cube", (0.0, 0.68, 0.0), (0.46, 0.56, 0.24), p_rgb),
                    _diorama_part("cube", (0.0, 0.96, 0.0), (0.32, 0.14, 0.28), a_rgb),
                    _diorama_part("cube", (0.0, 0.68, 0.13), (0.28, 0.32, 0.06), a_rgb),
                    _diorama_part("cube", (0.0, 0.68, -0.13), (0.28, 0.32, 0.06), p_dark),
                    _diorama_part("cube", (0.0, 1.09, 0.0), (0.16, 0.16, 0.10), chain_col),
                ])
    elif getattr(item_obj, "category", "") == "shield":
        shape = str(getattr(item_obj, "visual_shape", "heater") or "heater")
        emblem = str(getattr(item_obj, "emblem", "boss") or "boss")
        p_rgb = tuple(getattr(item_obj, "primary_rgb", (128, 84, 48)))
        a_rgb = tuple(getattr(item_obj, "accent_rgb", (166, 176, 192)))
        e_rgb = tuple(getattr(item_obj, "emblem_rgb", (224, 184, 72)))
        e_hi = tuple(min(255, int(c * 1.18)) for c in e_rgb)
        leather_strap = (76, 48, 28)

        # Reverse enarmes/grip straps anchored directly into the shield body (z in [-0.115, -0.035])
        parts.extend([
            _diorama_part("cube", (-0.18, 0.96, -0.075), (0.08, 0.30, 0.08), leather_strap),
            _diorama_part("cube", (0.18, 0.96, -0.075), (0.08, 0.30, 0.08), leather_strap),
        ])

        # Z-planes (front = +Z, back = -Z), all overlapping faces stepped >= 0.014u to prevent Z-fighting:
        # - Main plate:      z = 0.000, sz = 0.100 -> [-0.050, +0.050]
        # - Secondary plate: z = -0.014, sz = 0.100 -> [-0.064, +0.036]
        # - Outer rim bars:  z = 0.004, sz = 0.168 -> [-0.080, +0.088] (proud on both front & back; corners butt cleanly)
        RIM_Z, RIM_T = 0.004, 0.168

        if shape == "buckler":
            parts.extend([
                _diorama_part("cube", (0.0, 0.96, 0.0), (0.68, 0.68, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 0.96, -0.014), (0.68, 0.68, 0.10), a_rgb, rot=(0, 0, 45)),
                _diorama_part("cube", (0.0, 0.96, -0.10), (0.38, 0.10, 0.08), leather_strap),
            ])
        elif shape in ("targe", "rondache", "boss_round"):
            sz = 0.92 if shape != "targe" else 0.86
            parts.extend([
                _diorama_part("cube", (0.0, 0.96, 0.0), (sz, sz, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 0.96, -0.014), (sz * 0.96, sz * 0.96, 0.10), p_rgb, rot=(0, 0, 45)),
                _diorama_part("cube", (0.0, 0.96 + sz * 0.50, RIM_Z), (sz * 0.90, 0.09, RIM_T), a_rgb),
                _diorama_part("cube", (0.0, 0.96 - sz * 0.50, RIM_Z), (sz * 0.90, 0.09, RIM_T), a_rgb),
                _diorama_part("cube", (-sz * 0.50, 0.96, RIM_Z), (0.09, sz * 0.82, RIM_T), a_rgb),
                _diorama_part("cube", (sz * 0.50, 0.96, RIM_Z), (0.09, sz * 0.82, RIM_T), a_rgb),
            ])
        elif shape == "kite":
            parts.extend([
                _diorama_part("cube", (0.0, 1.18, 0.0), (0.86, 0.84, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 0.62, -0.014), (0.60, 0.44, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 0.30, 0.0), (0.34, 0.28, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 1.61, RIM_Z), (0.92, 0.09, RIM_T), a_rgb),
                _diorama_part("cube", (-0.44, 1.1425, RIM_Z), (0.09, 0.845, RIM_T), a_rgb),
                _diorama_part("cube", (0.44, 1.1425, RIM_Z), (0.09, 0.845, RIM_T), a_rgb),
                _diorama_part("cube", (0.0, 0.16, RIM_Z), (0.26, 0.10, RIM_T), a_rgb),
            ])
        elif shape == "pavise":
            parts.extend([
                _diorama_part("cube", (0.0, 0.98, 0.0), (0.96, 1.48, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 0.98, 0.062), (0.22, 1.41, 0.09), a_rgb),
                _diorama_part("cube", (0.0, 1.73, RIM_Z), (1.02, 0.09, RIM_T), a_rgb),
                _diorama_part("cube", (0.0, 0.23, RIM_Z), (1.02, 0.09, RIM_T), a_rgb),
                _diorama_part("cube", (-0.49, 0.98, RIM_Z), (0.08, 1.41, RIM_T), a_rgb),
                _diorama_part("cube", (0.49, 0.98, RIM_Z), (0.08, 1.41, RIM_T), a_rgb),
            ])
        elif shape == "winged":
            parts.extend([
                _diorama_part("cube", (0.0, 0.92, 0.0), (0.86, 0.94, 0.10), p_rgb),
                _diorama_part("cube", (0.22, 1.48, -0.014), (0.46, 0.36, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 0.38, -0.014), (0.50, 0.22, 0.10), p_rgb),
                _diorama_part("cube", (0.44, 1.0925, RIM_Z), (0.09, 1.065, RIM_T), a_rgb),
                _diorama_part("cube", (-0.44, 0.92, RIM_Z), (0.09, 0.88, RIM_T), a_rgb),
                _diorama_part("cube", (0.22, 1.67, RIM_Z), (0.51, 0.09, RIM_T), a_rgb),
            ])
        else:
            # Heater / Strapped shield (with optional guige loop on back)
            parts.extend([
                _diorama_part("cube", (0.0, 1.06, 0.0), (0.88, 0.88, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 0.52, -0.014), (0.54, 0.28, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 0.34, 0.0), (0.28, 0.16, 0.10), p_rgb),
                _diorama_part("cube", (0.0, 1.51, RIM_Z), (0.94, 0.09, RIM_T), a_rgb),
                _diorama_part("cube", (-0.45, 1.0525, RIM_Z), (0.09, 0.825, RIM_T), a_rgb),
                _diorama_part("cube", (0.45, 1.0525, RIM_Z), (0.09, 0.825, RIM_T), a_rgb),
                _diorama_part("cube", (0.0, 0.25, RIM_Z), (0.31, 0.09, RIM_T), a_rgb),
            ])

        # Connected front heraldic emblem seated into the shield front face (+Z = +0.034..+0.158)
        if emblem == "stag":
            # Stylized brown stag with connected torso, legs, proud neck, snout, and branched antlers
            parts.extend([
                _diorama_part("cube", (-0.02, 0.88, 0.068), (0.36, 0.19, 0.068), e_rgb),   # torso
                _diorama_part("cube", (-0.15, 0.685, 0.068), (0.08, 0.20, 0.068), e_rgb),  # hindleg
                _diorama_part("cube", (0.11, 0.685, 0.068), (0.08, 0.20, 0.068), e_rgb),   # foreleg
                _diorama_part("cube", (-0.235, 0.94, 0.068), (0.07, 0.08, 0.068), e_hi),   # short tail
                _diorama_part("cube", (0.12, 1.075, 0.068), (0.12, 0.20, 0.068), e_rgb),   # upright neck
                _diorama_part("cube", (0.20, 1.225, 0.068), (0.18, 0.10, 0.068), e_rgb),   # head/snout
                _diorama_part("cube", (0.10, 1.35, 0.092), (0.06, 0.20, 0.052), e_hi, rot=(0, 0, 18)),   # back antler tine
                _diorama_part("cube", (0.21, 1.35, 0.092), (0.06, 0.18, 0.052), e_hi, rot=(0, 0, -16)),  # front antler tine
                _diorama_part("cube", (0.03, 1.40, 0.114), (0.14, 0.05, 0.044), e_hi),    # upper crown tine
                _diorama_part("cube", (0.27, 1.39, 0.114), (0.12, 0.05, 0.044), e_hi),    # forward brow tine
            ])
        elif emblem == "cross":
            z_front = 0.124 if shape == "pavise" else 0.068
            parts.extend([
                _diorama_part("cube", (0.0, 0.98, z_front), (0.14, 0.72, 0.068), e_rgb),
                _diorama_part("cube", (0.0, 1.08, z_front + 0.018), (0.54, 0.14, 0.060), e_rgb),
            ])
        elif emblem == "chevron":
            parts.extend([
                _diorama_part("cube", (-0.13, 1.00, 0.068), (0.34, 0.12, 0.068), e_rgb, rot=(0, 0, 28)),
                _diorama_part("cube", (0.13, 1.00, 0.088), (0.34, 0.12, 0.056), e_rgb, rot=(0, 0, -28)),
                _diorama_part("cube", (0.0, 1.08, 0.108), (0.14, 0.14, 0.048), e_hi, rot=(0, 0, 45)),
            ])
        elif emblem in ("sun", "star"):
            z_front = 0.124 if shape == "pavise" else 0.068
            parts.extend([
                _diorama_part("cube", (0.0, 0.98, z_front), (0.30, 0.30, 0.068), e_rgb),
                _diorama_part("cube", (0.0, 0.98, z_front + 0.020), (0.30, 0.30, 0.060), e_hi, rot=(0, 0, 45)),
                _diorama_part("sphere", (0.0, 0.98, z_front + 0.038), (0.18, 0.18, 0.12), e_hi),
            ])
        elif emblem == "studs":
            parts.append(_diorama_part("sphere", (0.0, 0.96, 0.075), (0.24, 0.24, 0.16), e_rgb))
            for sx_o, sy_o in ((-0.24, 0.0), (0.24, 0.0), (0.0, -0.24), (0.0, 0.24)):
                parts.append(_diorama_part("cube", (sx_o, 0.96 + sy_o, 0.068), (0.10, 0.10, 0.068), e_rgb))
        elif emblem == "wings":
            parts.extend([
                _diorama_part("cube", (0.04, 0.98, 0.068), (0.14, 0.56, 0.068), e_rgb, rot=(0, 0, -18)),
                _diorama_part("cube", (0.14, 1.14, 0.088), (0.12, 0.42, 0.056), e_hi, rot=(0, 0, -26)),
            ])
        elif emblem == "stripe":
            parts.extend([
                _diorama_part("cube", (0.0, 1.02, 0.068), (0.72, 0.16, 0.068), e_rgb, rot=(0, 0, -24)),
                _diorama_part("cube", (0.0, 1.02, 0.092), (0.18, 0.18, 0.052), a_rgb),
            ])
        else:
            # Conical / domed central shield boss (umbo)
            parts.extend([
                _diorama_part("cube", (0.0, 0.96, 0.068), (0.28, 0.28, 0.068), a_rgb),
                _diorama_part("sphere", (0.0, 0.96, 0.095), (0.24, 0.24, 0.18), e_rgb),
            ])
    elif getattr(item_obj, "category", "") == "consumable":
        # Round ruby-red glass potion flask with brass neck collar, flared stopper & top ring
        liq = tuple(getattr(item_obj, "liquid_rgb", (204, 34, 38)))
        stp = tuple(getattr(item_obj, "stopper_rgb", (206, 166, 74)))
        stp_d = tuple(max(12, int(c * 0.76)) for c in stp)
        glass = (218, 232, 244)
        parts.extend([
            # Translucent-looking glass outer flask bulb + rich liquid core + bright highlight
            _diorama_part("sphere", (0.0, 0.56, 0.0), (0.86, 0.86, 0.86), liq),
            _diorama_part("sphere", (0.0, 0.86, 0.0), (0.44, 0.34, 0.44), glass),
            _diorama_part("cube", (-0.24, 0.68, 0.34), (0.10, 0.24, 0.06), (255, 198, 198), rot=(0, 0, 18), unlit=True),
            # Ornate brass neck collar + side loops + flared stopper + top ring
            _diorama_part("cube", (0.0, 1.12, 0.0), (0.28, 0.34, 0.28), stp_d),
            _diorama_part("cube", (-0.18, 1.04, 0.0), (0.09, 0.09, 0.06), stp),
            _diorama_part("cube", (0.18, 1.04, 0.0), (0.09, 0.09, 0.06), stp),
            _diorama_part("cube", (0.0, 1.32, 0.0), (0.38, 0.12, 0.38), stp),
            _diorama_part("cube", (0.0, 1.44, 0.0), (0.26, 0.14, 0.26), stp_d),
            _diorama_part("cube", (0.0, 1.62, 0.0), (0.22, 0.22, 0.07), stp),
        ])
    else:
        # Generic chest/relic icon fallback for future Weapon or misc items
        rr, rg, rb = item_obj.rarity.color_rgb
        parts.extend([
            _diorama_part("cube", (0.0, 0.72, 0.0), (0.64, 0.64, 0.64), (rr, rg, rb)),
            _diorama_part("cube", (0.0, 0.72, 0.0), (0.42, 0.42, 0.42), (246, 248, 255), rot=(45, 45, 0), unlit=True),
        ])

    root = {"p": [0.0, 0.0, 0.0], "r": [0.0, 0.0, 0.0], "s": [1.0, 1.0, 1.0], "ch": parts}
    return root, len(parts)



def _item_stats_with_requirements(it) -> dict[str, str]:
    """Item stats plus a `Requires` row (level / stat requirements) for gated gear."""
    import random

    from assets.items import make_inventory_item
    from core.item_requirements import format_requirements, get_item_requirements

    stats = dict(it.stats)
    try:
        req = get_item_requirements(make_inventory_item(it.id, rng=random.Random(0)))
    except Exception:
        return stats
    if not req.is_trivial:
        stats["Requires"] = format_requirements(req)
    return stats


def _extract_items() -> list[dict[str, Any]]:
    """Auto-discover all registered items from `assets.items.ITEM_CATALOG`."""
    from assets.items import ITEM_CATALOG
    from assets.items.pet_catalog import DROP_ONLY_PET_CATALOG, RARE_PET_CATALOG
    from core.currency import format_copper
    from core.economy import catalog_display_value

    from assets.items.base import RangedWeaponItem

    def _filter_facets(it: Any) -> dict[str, str]:
        """Secondary wiki filter facets (beyond rarity) keyed per top-level item category."""
        cat = it.taxonomy_category
        if cat == "armor":
            is_shield = it.category == "shield"
            return {
                "type": "shield" if is_shield else str(getattr(it, "armor_class", "")),
                "slot": "offhand" if is_shield else str(getattr(it, "armor_slot", "")),
            }
        if cat == "weapon":
            hand = str(getattr(it, "handedness", "one_handed"))
            return {
                "type": str(it.subtype),
                "hands": "one_handed" if hand == "one_handed" else "two_handed",
                "ranged": "ranged" if isinstance(it, RangedWeaponItem) else "melee",
            }
        if cat == "trinket":
            return {"slot": "pocket" if getattr(it, "trinket_slot", "") == "charm" else "necklace"}
        if cat == "profession":
            return {"profession": str(getattr(it, "profession", "")).lower()}
        return {}

    items: list[dict[str, Any]] = []
    for item_id, it in {**ITEM_CATALOG, **DROP_ONLY_PET_CATALOG, **RARE_PET_CATALOG}.items():
        model_tree, part_count = _build_item_3d_model(it)
        items.append({
            "filters": _filter_facets(it),
            "id": item_id,
            "name": it.name,
            "category": it.taxonomy_category,
            "category_label": it.category_label,
            "subtype": it.subtype,
            "subtype_label": it.subtype_label,
            "taxonomy_path": it.taxonomy_path,
            "rarity": it.rarity.id,
            "rarity_label": it.rarity.label,
            "rarity_tier": it.rarity.tier,
            "rarity_rgb": list(it.rarity.color_rgb),
            "value_copper": catalog_display_value(it),
            "value_label": format_copper(catalog_display_value(it)) if it.value_copper > 0 else "—",
            "icon_key": it.icon_key,
            "description": it.description,
            "stats": _item_stats_with_requirements(it),
            "palette": _extract_model_palette(model_tree),
            "part_count": part_count,
            "model": model_tree,
        })
    return items


def export_bestiary(output_path: Path) -> dict[str, Any]:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    _install_ursina_shim()

    from assets.monsters import MONSTER_TYPES
    from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS

    monsters: list[dict[str, Any]] = []
    family_counts: dict[str, int] = {}

    for species_id, cls in MONSTER_TYPES.items():
        entry = _extract_monster_entry(species_id, cls, MONSTER_VISUAL_BUILDERS)
        monsters.append(entry)
        fam = entry["family"]
        family_counts[fam] = family_counts.get(fam, 0) + 1

    biomes = _extract_biomes(monsters)
    professions = _extract_professions()
    spells = _extract_spells(monsters)
    items = _extract_items()
    prof_counts: dict[str, int] = {}
    for p in professions:
        pk = p["profession"]
        prof_counts[pk] = prof_counts.get(pk, 0) + 1

    payload = {
        "project": "mesa-adventure",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": {
            "total_monsters": len(monsters),
            "total_biomes": len(biomes),
            "total_professions": len(professions),
            "total_spells": len(spells),
            "total_items": len(items),
            "families": family_counts,
            "professions": prof_counts,
        },
        "monsters": monsters,
        "biomes": biomes,
        "professions": professions,
        "spells": spells,
        "items": items,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Export mesa-adventure Bestiary, Spells & Biomes data + 3D models to JSON.")
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT / "wiki" / "data.json",
        help="Output JSON path (default: wiki/data.json)",
    )
    args = parser.parse_args()

    payload = export_bestiary(args.out)
    total_m = payload["summary"]["total_monsters"]
    total_b = payload["summary"]["total_biomes"]
    total_p = payload["summary"]["total_professions"]
    total_s = payload["summary"]["total_spells"]
    total_i = payload["summary"]["total_items"]
    print(f"Exported {total_m} monsters, {total_b} biomes, {total_p} profession specimens, {total_s} spells, and {total_i} items to {args.out}")
    for m in payload["monsters"]:
        print(f"  [Monster] {m['name']} ({m['id']}, family={m['family']}, HP={m['stats']['max_hp']}, parts={m['part_count']})")
    for s in payload["spells"]:
        print(f"  [Spell]   {s['name']} ({s['id']}, rank={s['rank_label']}, school={s['school']}, caster={s['showcase_caster']})")
    for b in payload["biomes"]:
        print(f"  [Biome]   {b['name']} ({b['id']}, landmarks={len(b['landmarks'])}, ores={len(b['ores'])}, parts={b['part_count']})")


if __name__ == "__main__":
    main()
