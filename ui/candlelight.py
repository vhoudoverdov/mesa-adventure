"""Candlelight and Illuminate: the golden orb above the caster's right shoulder and the light it casts.

Invariants:
  * The light is a second term in the shared lit fragment shader (`world/atmosphere.py`), never a Panda
    `PointLight`, which would take over the sun's `p3d_LightSource[0]`.
  * `candle_light.w` is the radius; 0 means no light. Both inputs are set on `scene` with a priority that
    beats the zero defaults every lit entity carries.
  * The light adds most where the scene is dark and only tints it in daylight (handled in the shader).
"""
from __future__ import annotations

import math

from panda3d.core import LVecBase4f, NodePath, ShaderInput
from ursina import Entity, color, scene
from ursina.shaders import unlit_shader

# spell id -> (light radius, light rgb, orb size multiplier), strongest first
LIGHTS: dict[str, tuple[float, tuple[float, float, float], float]] = {
    "adept_illuminate": (20.0, (1.45, 1.18, 0.66), 1.35),
    "apprentice_candlelight": (12.0, (1.05, 0.80, 0.38), 1.0),
}
FADE_OUT_S: float = 8.0  # the flame gutters over its last seconds
_SIDE, _BACK, _HEIGHT = 0.66, 0.16, 2.3
_INPUT_PRIORITY = 1000


def shoulder_position(px: float, py: float, pz: float, facing_deg: float) -> tuple[float, float, float]:
    """Resting point of the orb: just above and behind the right shoulder."""
    yaw = math.radians(facing_deg)
    fx, fz = math.sin(yaw), math.cos(yaw)
    return (px + fz * _SIDE - fx * _BACK, py + _HEIGHT, pz - fx * _SIDE - fz * _BACK)


def set_candle_light(pos: tuple[float, float, float], radius: float = 0.0,
                     rgb: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> None:
    """Place the light at `pos`; a `radius` of 0 switches it off."""
    r, g, b = rgb
    for name, value in (
        ("candle_pos", LVecBase4f(pos[0], pos[1], pos[2], 1.0)),
        ("candle_light", LVecBase4f(r, g, b, radius)),
    ):
        NodePath.setShaderInput(scene, ShaderInput(name, value, _INPUT_PRIORITY))


class CandlelightOrbVisual:
    """Built on first cast; follows the shoulder with a soft lag and a candle flicker."""

    def __init__(self) -> None:
        self.root: Entity | None = None
        self._parts: list[tuple[Entity, tuple[int, int, int], int, float]] = []
        self._pos: tuple[float, float, float] | None = None
        self._last_t = 0.0

    def _build(self) -> None:
        self.root = Entity(enabled=False)
        # (diameter, rgb, alpha): white-hot heart, golden body, two soft halos
        for size, rgb, alpha in (
            (0.13, (255, 250, 222), 255),
            (0.23, (255, 214, 82), 190),
            (0.38, (255, 196, 64), 72),
            (0.60, (255, 180, 48), 30),
        ):
            part = Entity(
                parent=self.root, model="sphere", scale=size, color=color.rgba32(*rgb, alpha),
                shader=unlit_shader, unlit=True,
            )
            if alpha < 255:
                part.setDepthWrite(False)
            self._parts.append((part, rgb, alpha, size))

    def hide(self) -> None:
        if self.root is not None and self.root.enabled:
            self.root.enabled = False
            set_candle_light((0.0, 0.0, 0.0))
        self._pos = None

    def update(self, effects, px: float, py: float, pz: float, facing_deg: float, time_s: float,
               visible: bool = True) -> None:
        spell_id = next((s for s in LIGHTS if s in effects.active), None)
        if spell_id is None or not visible:
            self.hide()
            return
        eff = effects.active[spell_id]
        radius, rgb_light, size_mult = LIGHTS[spell_id]
        if self.root is None:
            self._build()
        target = shoulder_position(px, py, pz, facing_deg)
        dt = max(0.0, min(0.1, time_s - self._last_t))
        self._last_t = time_s
        if self._pos is None or math.dist(self._pos, target) > 3.0:  # first frame, or a zone change
            self._pos = target
        else:
            k = 1.0 - math.exp(-10.0 * dt)
            self._pos = tuple(a + (b - a) * k for a, b in zip(self._pos, target))
        x, y, z = self._pos
        y += 0.06 * math.sin(time_s * 2.1)
        flicker = 0.95 + 0.03 * math.sin(time_s * 9.0) + 0.02 * math.sin(time_s * 23.0)
        fade = max(0.15, min(1.0, eff.remaining_s / FADE_OUT_S))
        self.root.enabled = True
        self.root.position = (x, y, z)
        for part, rgb, alpha, size in self._parts:
            part.scale = size * size_mult * flicker
            part.color = color.rgba32(*rgb, int(alpha * fade))
        set_candle_light((x, y, z), radius, tuple(c * flicker * fade for c in rgb_light))
