"""Lightweight headless Ursina / Panda3D shim for Wiki 3D exports and geometry unit tests.

Provides `_ShimEntity` / `ShimEntity`, `_install_ursina_shim` / `install_ursina_shim`, and a
`patch_ursina(*modules)` context manager so headless tools and unit tests can inspect 3D scene
builders without booting an OpenGL context or emitting uninitialized Ursina `Entity()` warnings.
"""
from __future__ import annotations

from contextlib import contextmanager
import sys
import types
from typing import Any, Iterator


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
    """Normalize color to `[r, g, b, a]` in `0..1` range."""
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

    def __add__(self, other: Any) -> _ShimVec3:
        return _ShimVec3(self[0] + other[0], self[1] + other[1], self[2] + other[2])

    def __sub__(self, other: Any) -> _ShimVec3:
        return _ShimVec3(self[0] - other[0], self[1] - other[1], self[2] - other[2])

    def __neg__(self) -> _ShimVec3:
        return _ShimVec3(-self[0], -self[1], -self[2])

    def __truediv__(self, scalar: float) -> _ShimVec3:
        return _ShimVec3(self[0] / scalar, self[1] / scalar, self[2] / scalar)

    def cross(self, other: Any) -> _ShimVec3:
        return _ShimVec3(
            self[1] * other[2] - self[2] * other[1],
            self[2] * other[0] - self[0] * other[2],
            self[0] * other[1] - self[1] * other[0],
        )

    def dot(self, other: Any) -> float:
        return self[0] * other[0] + self[1] * other[1] + self[2] * other[2]

    def length(self) -> float:
        return (self[0] * self[0] + self[1] * self[1] + self[2] * self[2]) ** 0.5

    def normalized(self) -> _ShimVec3:
        l = self.length()
        if l < 1e-8:
            return _ShimVec3(0.0, 1.0, 0.0)
        return _ShimVec3(self[0] / l, self[1] / l, self[2] / l)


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
        self.model: Any = kwargs.get("model")
        self._position: list[float] = _to_vec3(kwargs.get("position"), (0.0, 0.0, 0.0))
        self._scale: list[float] = _to_vec3(kwargs.get("scale"), (1.0, 1.0, 1.0))
        self._rotation: list[float] = _to_vec3(kwargs.get("rotation"), (0.0, 0.0, 0.0))
        self.color: list[float] = _to_rgba(kwargs.get("color"))
        self.unlit: bool = bool(kwargs.get("unlit", False))
        self.enabled: bool = bool(kwargs.get("enabled", True))
        self.double_sided: bool = bool(kwargs.get("double_sided", False))
        self.name: str = str(kwargs.get("name", ""))
        self.text: str = str(kwargs.get("text", ""))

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
        def _noop(*_args: Any, **_kwargs: Any) -> None:
            return None

        return _noop


class _ShimText(_ShimEntity):
    def __init__(self, **kwargs: Any) -> None:
        kwargs.setdefault("model", None)
        super().__init__(**kwargs)


class _ShimMesh:
    """Captures custom procedural crystal spire meshes so Three.js renders them as faceted cones."""

    def __init__(self, vertices: list[Any] | None = None, **_kwargs: Any) -> None:
        verts = vertices or []
        if verts:
            xs = [float(v[0]) for v in verts]
            ys = [float(v[1]) for v in verts]
            zs = [float(v[2]) for v in verts]
            self.size = (
                max(0.12, max(xs) - min(xs)),
                max(0.12, max(ys) - min(ys)),
                max(0.12, max(zs) - min(zs)),
            )
            self.center = (
                (max(xs) + min(xs)) * 0.5,
                (max(ys) + min(ys)) * 0.5,
                (max(zs) + min(zs)) * 0.5,
            )
        else:
            self.size = (0.5, 1.0, 0.5)
            self.center = (0.0, 0.5, 0.0)


def _install_ursina_shim() -> None:
    """Install minimal `panda3d` + `ursina` shims into `sys.modules` for headless export."""
    panda3d_mod = types.ModuleType("panda3d")
    panda3d_core = types.ModuleType("panda3d.core")
    panda3d_core.Point2 = _ShimVec3  # type: ignore[attr-defined]
    panda3d_core.Point3 = _ShimVec3  # type: ignore[attr-defined]
    panda3d_core.Vec3 = _ShimVec3  # type: ignore[attr-defined]
    panda3d_core.NodePath = _ShimEntity  # type: ignore[attr-defined]
    panda3d_mod.core = panda3d_core  # type: ignore[attr-defined]

    ursina_mod = types.ModuleType("ursina")
    ursina_shaders = types.ModuleType("ursina.shaders")
    ursina_shaders.lit_with_shadows_shader = "lit_with_shadows"  # type: ignore[attr-defined]
    ursina_shaders.unlit_shader = "unlit"  # type: ignore[attr-defined]
    ursina_shaders.basic_lighting_shader = "basic_lighting"  # type: ignore[attr-defined]

    ursina_mod.Entity = _ShimEntity  # type: ignore[attr-defined]
    ursina_mod.Text = _ShimText  # type: ignore[attr-defined]
    ursina_mod.Vec2 = _ShimVec3  # type: ignore[attr-defined]
    ursina_mod.Vec3 = _ShimVec3  # type: ignore[attr-defined]
    ursina_mod.Mesh = _ShimMesh  # type: ignore[attr-defined]
    ursina_mod.Texture = _ShimEntity  # type: ignore[attr-defined]
    ursina_mod.mouse = types.SimpleNamespace(x=0.0, y=0.0, left=False)  # type: ignore[attr-defined]
    ursina_mod.held_keys = {}  # type: ignore[attr-defined]
    ursina_mod.AmbientLight = _ShimEntity  # type: ignore[attr-defined]
    ursina_mod.DirectionalLight = _ShimEntity  # type: ignore[attr-defined]
    ursina_mod.color = _ShimColor  # type: ignore[attr-defined]
    ursina_mod.scene = _ShimEntity(name="scene")  # type: ignore[attr-defined]
    ursina_mod.camera = _ShimEntity(name="camera")  # type: ignore[attr-defined]
    ursina_mod.window = types.SimpleNamespace(aspect_ratio=16 / 9)  # type: ignore[attr-defined]
    ursina_mod.application = types.SimpleNamespace(base=None)  # type: ignore[attr-defined]
    ursina_mod.destroy = lambda _ent: None  # type: ignore[attr-defined]
    ursina_mod.shaders = ursina_shaders  # type: ignore[attr-defined]

    sys.modules["panda3d"] = panda3d_mod
    sys.modules["panda3d.core"] = panda3d_core
    sys.modules["ursina"] = ursina_mod
    sys.modules["ursina.shaders"] = ursina_shaders


ShimVec3 = _ShimVec3
ShimColor = _ShimColor
ShimEntity = _ShimEntity
ShimText = _ShimText
ShimMesh = _ShimMesh
install_ursina_shim = _install_ursina_shim


@contextmanager
def patch_ursina(*modules: Any) -> Iterator[type[_ShimEntity]]:
    """Temporarily replace `Entity`/`Text`/`Mesh`/`destroy` on already-imported modules with headless shims."""
    saved: list[tuple[Any, str, Any]] = []
    replacements = {
        "Entity": _ShimEntity,
        "Text": _ShimText,
        "Mesh": _ShimMesh,
        "color": _ShimColor,
        "destroy": lambda _ent: None,
    }
    try:
        for mod in modules:
            for attr, shim_val in replacements.items():
                if hasattr(mod, attr):
                    saved.append((mod, attr, getattr(mod, attr)))
                    setattr(mod, attr, shim_val)
        yield _ShimEntity
    finally:
        for mod, attr, orig in reversed(saved):
            setattr(mod, attr, orig)
