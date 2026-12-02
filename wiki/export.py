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
import types
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Lightweight headless Ursina / Panda3D shim
# ---------------------------------------------------------------------------

def _to_vec3(val: Any, default: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> list[float]:
    if val is None:
        return list(default)
    if isinstance(val, (int, float)):
        return [float(val), float(val), float(val)]
    if hasattr(val, "__iter__"):
        items = [float(v) for v in val]
        if len(items) == 1:
            return [items[0], items[0], items[0]]
        if len(items) == 2:
            return [items[0], items[1], default[2]]
        if len(items) >= 3:
            return items[:3]
    return list(default)


def _to_rgba(val: Any) -> list[float]:
    """Normalize color to [r, g, b, a] in 0..1 range."""
    if val is None:
        return [1.0, 1.0, 1.0, 1.0]
    if isinstance(val, (list, tuple)):
        if len(val) == 3:
            r, g, b = val
            a = 1.0
        elif len(val) >= 4:
            r, g, b, a = val[:4]
        else:
            return [1.0, 1.0, 1.0, 1.0]
        if max(r, g, b, a) > 1.0:
            return [round(r / 255.0, 4), round(g / 255.0, 4), round(b / 255.0, 4), round(a / 255.0, 4)]
        return [round(float(r), 4), round(float(g), 4), round(float(b), 4), round(float(a), 4)]
    return [1.0, 1.0, 1.0, 1.0]


class _ShimVec3(tuple):
    def __new__(cls, x: float = 0.0, y: float = 0.0, z: float = 0.0):
        return super().__new__(cls, (float(x), float(y), float(z)))

    @property
    def x(self) -> float:
        return self[0]

    @property
    def y(self) -> float:
        return self[1]

    @property
    def z(self) -> float:
        return self[2]


class _ShimColor:
    white = (1.0, 1.0, 1.0, 1.0)
    black = (0.0, 0.0, 0.0, 1.0)
    gray = (0.5, 0.5, 0.5, 1.0)
    light_gray = (0.75, 0.75, 0.75, 1.0)
    dark_gray = (0.25, 0.25, 0.25, 1.0)
    red = (1.0, 0.2, 0.2, 1.0)
    green = (0.2, 0.85, 0.3, 1.0)
    blue = (0.2, 0.45, 1.0, 1.0)
    yellow = (1.0, 0.9, 0.2, 1.0)
    orange = (1.0, 0.55, 0.15, 1.0)
    cyan = (0.2, 0.9, 0.95, 1.0)
    magenta = (0.9, 0.2, 0.9, 1.0)
    clear = (0.0, 0.0, 0.0, 0.0)

    @staticmethod
    def rgb32(r: float, g: float, b: float) -> tuple[float, float, float, float]:
        return (r / 255.0, g / 255.0, b / 255.0, 1.0)

    @staticmethod
    def rgba32(r: float, g: float, b: float, a: float) -> tuple[float, float, float, float]:
        return (r / 255.0, g / 255.0, b / 255.0, a / 255.0)

    @staticmethod
    def rgb(r: float, g: float, b: float, a: float = 255.0) -> tuple[float, float, float, float]:
        if max(r, g, b) > 1.0:
            return (r / 255.0, g / 255.0, b / 255.0, a / 255.0 if a > 1.0 else a)
        return (float(r), float(g), float(b), float(a if a <= 1.0 else a / 255.0))

    @staticmethod
    def rgba(r: float, g: float, b: float, a: float) -> tuple[float, float, float, float]:
        return _ShimColor.rgb(r, g, b, a)


class _ShimEntity:
    """Records Ursina Entity hierarchy, transforms, primitive shapes, and colors."""

    def __init__(self, **kwargs: Any) -> None:
        self.children: list[_ShimEntity] = []
        self._parent: _ShimEntity | None = None
        self.model: str | None = kwargs.get("model")
        self._position: list[float] = _to_vec3(kwargs.get("position"), (0.0, 0.0, 0.0))
        self._scale: list[float] = _to_vec3(kwargs.get("scale"), (1.0, 1.0, 1.0))
        self._rotation: list[float] = _to_vec3(kwargs.get("rotation"), (0.0, 0.0, 0.0))
        self.color: list[float] = _to_rgba(kwargs.get("color"))
        self.unlit: bool = bool(kwargs.get("unlit", False))
        self.enabled: bool = bool(kwargs.get("enabled", True))
        self.double_sided: bool = bool(kwargs.get("double_sided", False))
        self.name: str = str(kwargs.get("name", ""))
        self.text: str = str(kwargs.get("text", ""))

        # Individual axis overrides passed via kwargs
        for axis, idx in (("x", 0), ("y", 1), ("z", 2)):
            if axis in kwargs:
                self._position[idx] = float(kwargs[axis])
            if f"scale_{axis}" in kwargs:
                self._scale[idx] = float(kwargs[f"scale_{axis}"])
            if f"rotation_{axis}" in kwargs:
                self._rotation[idx] = float(kwargs[f"rotation_{axis}"])

        parent = kwargs.get("parent")
        if isinstance(parent, _ShimEntity):
            self.parent = parent

    @property
    def parent(self) -> _ShimEntity | None:
        return self._parent

    @parent.setter
    def parent(self, new_parent: _ShimEntity | None) -> None:
        if self._parent is not None and self in self._parent.children:
            self._parent.children.remove(self)
        self._parent = new_parent
        if isinstance(new_parent, _ShimEntity):
            new_parent.children.append(self)

    @property
    def position(self) -> tuple[float, float, float]:
        return tuple(self._position)

    @position.setter
    def position(self, val: Any) -> None:
        self._position = _to_vec3(val, (0.0, 0.0, 0.0))

    @property
    def scale(self) -> tuple[float, float, float]:
        return tuple(self._scale)

    @scale.setter
    def scale(self, val: Any) -> None:
        self._scale = _to_vec3(val, (1.0, 1.0, 1.0))

    @property
    def rotation(self) -> tuple[float, float, float]:
        return tuple(self._rotation)

    @rotation.setter
    def rotation(self, val: Any) -> None:
        self._rotation = _to_vec3(val, (0.0, 0.0, 0.0))

    @property
    def x(self) -> float:
        return self._position[0]

    @x.setter
    def x(self, v: float) -> None:
        self._position[0] = float(v)

    @property
    def y(self) -> float:
        return self._position[1]

    @y.setter
    def y(self, v: float) -> None:
        self._position[1] = float(v)

    @property
    def z(self) -> float:
        return self._position[2]

    @z.setter
    def z(self, v: float) -> None:
        self._position[2] = float(v)

    @property
    def rotation_x(self) -> float:
        return self._rotation[0]

    @rotation_x.setter
    def rotation_x(self, v: float) -> None:
        self._rotation[0] = float(v)

    @property
    def rotation_y(self) -> float:
        return self._rotation[1]

    @rotation_y.setter
    def rotation_y(self, v: float) -> None:
        self._rotation[1] = float(v)

    @property
    def rotation_z(self) -> float:
        return self._rotation[2]

    @rotation_z.setter
    def rotation_z(self, v: float) -> None:
        self._rotation[2] = float(v)

    @property
    def scale_x(self) -> float:
        return self._scale[0]

    @scale_x.setter
    def scale_x(self, v: float) -> None:
        self._scale[0] = float(v)

    @property
    def scale_y(self) -> float:
        return self._scale[1]

    @scale_y.setter
    def scale_y(self, v: float) -> None:
        self._scale[1] = float(v)

    @property
    def scale_z(self) -> float:
        return self._scale[2]

    @scale_z.setter
    def scale_z(self, v: float) -> None:
        self._scale[2] = float(v)

    def __getattr__(self, name: str) -> Any:
        # Gracefully absorb Panda3D/Ursina methods like setBin, setDepthTest, etc.
        def _noop(*_args: Any, **_kwargs: Any) -> None:
            return None

        return _noop


class _ShimText(_ShimEntity):
    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("model", None)
        super().__init__(**kwargs)


def _install_ursina_shim() -> None:
    """Install minimal panda3d + ursina shims into sys.modules for headless export."""
    panda3d_mod = types.ModuleType("panda3d")
    panda3d_core = types.ModuleType("panda3d.core")
    panda3d_core.Point2 = _ShimVec3  # type: ignore[attr-defined]
    panda3d_core.Point3 = _ShimVec3  # type: ignore[attr-defined]
    panda3d_core.Vec3 = _ShimVec3  # type: ignore[attr-defined]
    panda3d_mod.core = panda3d_core  # type: ignore[attr-defined]

    ursina_mod = types.ModuleType("ursina")
    ursina_shaders = types.ModuleType("ursina.shaders")
    ursina_shaders.lit_with_shadows_shader = "lit_with_shadows"  # type: ignore[attr-defined]
    ursina_shaders.unlit_shader = "unlit"  # type: ignore[attr-defined]
    ursina_shaders.basic_lighting_shader = "basic_lighting"  # type: ignore[attr-defined]

    ursina_mod.Entity = _ShimEntity  # type: ignore[attr-defined]
    ursina_mod.Text = _ShimText  # type: ignore[attr-defined]
    ursina_mod.Vec3 = _ShimVec3  # type: ignore[attr-defined]
    ursina_mod.color = _ShimColor  # type: ignore[attr-defined]
    ursina_mod.scene = _ShimEntity(name="scene")  # type: ignore[attr-defined]
    ursina_mod.camera = _ShimEntity(name="camera")  # type: ignore[attr-defined]
    ursina_mod.window = types.SimpleNamespace(aspect_ratio=16 / 9)  # type: ignore[attr-defined]
    ursina_mod.destroy = lambda _ent: None  # type: ignore[attr-defined]
    ursina_mod.shaders = ursina_shaders  # type: ignore[attr-defined]

    sys.modules["panda3d"] = panda3d_mod
    sys.modules["panda3d.core"] = panda3d_core
    sys.modules["ursina"] = ursina_mod
    sys.modules["ursina.shaders"] = ursina_shaders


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

    has_mesh = isinstance(ent.model, str) and ent.model != ""
    if not has_mesh and not serialized_children:
        return None, 0

    node: dict[str, Any] = {
        "p": _round_vec(ent._position),
        "r": _round_vec(ent._rotation),
        "s": _round_vec(ent._scale),
    }
    if has_mesh:
        node["m"] = ent.model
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

    spell_slot = getattr(inst, "spell_slot", None)
    if spell_slot is not None and hasattr(spell_slot, "attack"):
        atk = spell_slot.attack
        equipment["spell"] = {
            "name": getattr(atk, "name", type(atk).__name__),
            "min_damage": int(getattr(atk, "min_damage", getattr(atk, "max_damage", 1))),
            "max_damage": int(getattr(atk, "max_damage", 1)),
            "cast_range": round(float(getattr(atk, "cast_range", 10.0)), 2),
            "cooldown": round(float(getattr(atk, "cooldown", 1.5)), 2),
            "max_charges": int(getattr(atk, "max_charges", 0)),
        }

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

    # Taxonomy / traits
    family = str(getattr(inst, "family", "generic")).lower()
    biomes = [str(b) for b in getattr(inst, "native_biomes", ()) or ()]

    model_tree, part_count = _extract_monster_model(species_id, inst, visual_builders)

    return {
        "id": species_id,
        "name": str(inst.name),
        "class_name": cls.__name__,
        "family": family,
        "description": inspect.cleandoc(cls.__doc__ or "").strip(),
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
        "part_count": part_count,
        "model": model_tree,
    }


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

    payload = {
        "project": "mesa-adventure",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "summary": {
            "total_monsters": len(monsters),
            "families": family_counts,
        },
        "monsters": monsters,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Export mesa-adventure Bestiary data & 3D models to JSON.")
    parser.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT / "wiki" / "data.json",
        help="Output JSON path (default: wiki/data.json)",
    )
    args = parser.parse_args()

    payload = export_bestiary(args.out)
    total = payload["summary"]["total_monsters"]
    print(f"Exported {total} monsters to {args.out}")
    for m in payload["monsters"]:
        print(f"  - {m['name']} ({m['id']}, family={m['family']}, HP={m['stats']['max_hp']}, parts={m['part_count']})")


if __name__ == "__main__":
    main()
