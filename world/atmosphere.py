"""Day/night + gradual biome-blended atmosphere, gradient sky dome, directional shadows,
and dynamic point lights (always rendered in crisp native HD).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from ursina import AmbientLight, DirectionalLight, Entity, Mesh, Vec2, Vec3, color, scene
from ursina.shaders import lit_with_shadows_shader, unlit_shader

from world.mesh_utils import release_static_mesh_buffers


SHADOW_FILM_SIZE = 44.0
SHADOW_MAP_SIZE = 512
SHADOW_SUN_STEP_DEG = 1.0  # the shadow light turns in steps this big (one every 4-5 s by day on the LIVE clock)

_FIXED_LIT_FRAGMENT = """#version 150
uniform struct {
    vec4 position;
    vec3 color;
    vec3 attenuation;
    vec3 spotDirection;
    float spotCosCutoff;
    float spotExponent;
    sampler2DShadow shadowMap;
    mat4 shadowViewMatrix;
} p3d_LightSource[1];

uniform sampler2D p3d_Texture0;
uniform vec4 p3d_ColorScale;
in vec2 texcoords;

uniform struct {
    vec4 ambient;
} p3d_LightModel;

in vec3 vpos;
in vec3 norm;
in vec4 vertex_color;

out vec4 p3d_FragColor;
uniform vec4 shadow_color;

// Apprentice's Candlelight (ui/candlelight.py): candle_pos is world space, candle_light = rgb + radius.
uniform mat4 p3d_ViewMatrix;
uniform vec4 candle_pos;
uniform vec4 candle_light;

void main() {
    vec4 base_col = texture(p3d_Texture0, texcoords) * p3d_ColorScale * vertex_color;
    vec3 N = normalize(norm);
    vec3 amb = p3d_LightModel.ambient.rgb;

    vec3 diff = p3d_LightSource[0].position.xyz - vpos * p3d_LightSource[0].position.w;
    vec3 L = normalize(diff);
    float NdotL = clamp(dot(N, L), 0.0, 1.0);

    // Properly negative slope-scaled shadow bias (fixes Ursina's inverted += bias that caused
    // view-dependent self-shadowing flips & shadow acne when orbiting the camera!).
    float bias = max(0.0045 * (1.0 - NdotL), 0.0020);
    // Normal-offset: look the shadow up a little above the surface, so slopes lit at a grazing angle
    // (dawn sun, night moon) don't shadow themselves in stripes. About two shadow-map texels.
    vec4 sc = p3d_LightSource[0].shadowViewMatrix * vec4(vpos + N * 0.15, 1.0);
    float lit_factor = 1.0;
    if (sc.w > 0.0) {
        vec3 proj = sc.xyz / sc.w;
        if (proj.x >= 0.0 && proj.x <= 1.0 && proj.y >= 0.0 && proj.y <= 1.0 && proj.z >= 0.0 && proj.z <= 1.0) {
            sc.z -= bias * sc.w;
            lit_factor = textureProj(p3d_LightSource[0].shadowMap, sc);
        }
    }

    float shadow_atten = mix(0.64, 1.0, lit_factor);
    vec3 sun_col = p3d_LightSource[0].color.rgb;
    vec3 lighting = amb * 0.55 + sun_col * (0.40 + 0.60 * NdotL) * shadow_atten;
    if (candle_light.w > 0.0) {
        vec3 to_candle = (p3d_ViewMatrix * vec4(candle_pos.xyz, 1.0)).xyz - vpos;
        float dist = max(length(to_candle), 0.001);
        float reach = clamp(1.0 - (dist * dist) / (candle_light.w * candle_light.w), 0.0, 1.0);
        float facing = clamp(dot(N, to_candle / dist), 0.0, 1.0);
        // Full strength in the dark, a faint tint in daylight (so noon never washes out).
        float dark = clamp(1.35 - dot(lighting, vec3(0.299, 0.587, 0.114)), 0.12, 1.0);
        lighting += candle_light.rgb * reach * reach * (0.45 + 0.55 * facing) * dark;
    }
    p3d_FragColor = vec4(base_col.rgb * lighting, base_col.a);
}
"""


# Every lit entity carries "off" defaults so the candle uniforms are never missing; `ui/candlelight.py`
# overrides them from `scene` at a higher priority. (The headless shim's shader is a plain string.)
if hasattr(lit_with_shadows_shader, "default_input"):
    from panda3d.core import LVecBase4f

    lit_with_shadows_shader.default_input.setdefault("candle_pos", LVecBase4f(0, 0, 0, 0))
    lit_with_shadows_shader.default_input.setdefault("candle_light", LVecBase4f(0, 0, 0, 0))


def install_fixed_lit_shader() -> None:
    """Patch Ursina's built-in `lit_with_shadows_shader` before compilation to fix inverted shadow bias.

    Ursina's stock fragment shader adds `+0.001` to `shadowcoord.z` (pushing surfaces deeper into
    shadow) and subtracts blue-biased `shadow_color`, causing view-space rounding during camera
    orbit to flip the entire scene between sunlit and self-shadowed dark blue with acne stripes.
    """
    if lit_with_shadows_shader.fragment != _FIXED_LIT_FRAGMENT:
        lit_with_shadows_shader.fragment = _FIXED_LIT_FRAGMENT
        lit_with_shadows_shader.compiled = False

from world import farshore_data as farshore
from world.overworld_data import BIOME_IDS, biome_weights

_ALL_BIOME_IDS = BIOME_IDS + farshore.BIOME_IDS


@dataclass
class SkyState:
    zenith: tuple[float, float, float]
    mid_sky: tuple[float, float, float]
    horizon: tuple[float, float, float]
    sun_dir: tuple[float, float, float]  # unit vector pointing TOWARD sun/moon (+Z = North)
    sun_rgb: tuple[float, float, float]
    ambient_rgb: tuple[float, float, float]
    fog_rgb: tuple[float, float, float]
    fog_range: tuple[float, float]
    star_alpha: float
    night_amount: float
    phase_name: str


# (hour, zenith_255, mid_255, horizon_255, sun_01, amb_01, fog_255, star_a, night_amt)
_SKY_KEYS = [
    (0.0,  (10, 14, 34),  (18, 24, 52),   (28, 36, 68),   (0.36, 0.44, 0.72), (0.22, 0.26, 0.42), (24, 30, 56),   1.00, 1.00),
    (5.2,  (16, 18, 44),  (42, 34, 72),   (96, 60, 82),   (0.48, 0.44, 0.66), (0.26, 0.26, 0.40), (74, 56, 78),   0.65, 0.80),
    (6.8,  (44, 62, 118), (162, 102, 112),(250, 182, 112),(0.98, 0.78, 0.60), (0.42, 0.36, 0.44), (208, 152, 116),0.05, 0.20),
    (11.5, (38, 104, 198),(98, 162, 232), (188, 218, 242),(1.00, 0.96, 0.90), (0.48, 0.50, 0.56), (176, 198, 218),0.00, 0.00),
    (15.5, (36, 84, 168), (112, 144, 206),(218, 196, 168),(1.00, 0.90, 0.76), (0.44, 0.44, 0.48), (196, 178, 156),0.00, 0.05),
    (17.5, (28, 22, 58),  (138, 62, 96),  (252, 168, 88), (1.00, 0.76, 0.56), (0.38, 0.30, 0.42), (196, 114, 98), 0.14, 0.45),
    (19.3, (16, 16, 44),  (58, 36, 78),   (138, 68, 86),  (0.54, 0.42, 0.64), (0.26, 0.25, 0.42), (96, 58, 78),   0.70, 0.85),
    (21.2, (10, 14, 34),  (18, 24, 52),   (28, 36, 68),   (0.36, 0.44, 0.72), (0.22, 0.26, 0.42), (24, 30, 56),   1.00, 1.00),
    (24.0, (10, 14, 34),  (18, 24, 52),   (28, 36, 68),   (0.36, 0.44, 0.72), (0.22, 0.26, 0.42), (24, 30, 56),   1.00, 1.00),
]

# Per-biome gradual atmospheric color multipliers & fog distances:
#   Mesa: warm desert amber sun, dusty rose horizon, open sunny visibility
#   Valley: balanced crisp sky, fresh misty green-blue valley haze
#   Alpine: cool glacial sunlight, sapphire-lavender shadows, crisp snow mist
_BIOME_MODS = {
    "mesa": {
        "sky": (1.06, 0.96, 0.88),
        "sun": (1.06, 0.96, 0.86),
        "amb": (1.05, 0.95, 0.90),
        "fog": (1.08, 0.94, 0.86),
        "fog_range": (48.0, 155.0),
    },
    "valley": {
        "sky": (0.94, 1.04, 1.04),
        "sun": (0.98, 1.03, 0.99),
        "amb": (0.94, 1.04, 1.00),
        "fog": (0.90, 1.04, 1.04),
        "fog_range": (42.0, 138.0),
    },
    "alpine": {
        "sky": (0.88, 0.98, 1.15),
        "sun": (0.90, 0.99, 1.14),
        "amb": (0.88, 0.98, 1.18),
        "fog": (0.90, 1.02, 1.16),
        "fog_range": (34.0, 118.0),
    },
    "taiga": {
        "sky": (0.86, 0.97, 1.10),
        "sun": (0.91, 0.99, 1.08),
        "amb": (0.86, 0.97, 1.12),
        "fog": (0.88, 1.00, 1.10),
        "fog_range": (32.0, 108.0),
    },
    "prairie": {
        "sky": (1.02, 1.01, 0.96),
        "sun": (1.03, 1.01, 0.92),
        "amb": (1.01, 1.00, 0.95),
        "fog": (1.03, 1.00, 0.92),
        "fog_range": (46.0, 148.0),
    },
    "dwarven": {
        "sky": (0.94, 0.95, 1.00),
        "sun": (0.98, 0.95, 0.92),
        "amb": (0.92, 0.93, 0.98),
        "fog": (0.92, 0.92, 0.96),
        "fog_range": (40.0, 128.0),
    },
    "fen": {
        "sky": (0.86, 0.96, 0.92),
        "sun": (0.90, 0.98, 0.90),
        "amb": (0.86, 0.96, 0.90),
        "fog": (0.82, 0.94, 0.88),
        "fog_range": (28.0, 96.0),
    },
    "badlands": {
        "sky": (1.03, 0.99, 0.91),
        "sun": (1.04, 0.98, 0.88),
        "amb": (1.00, 0.96, 0.90),
        "fog": (1.03, 0.96, 0.86),
        "fog_range": (44.0, 142.0),
    },
    "coast": {
        "sky": (0.94, 1.03, 1.06),
        "sun": (1.00, 1.02, 0.98),
        "amb": (0.96, 1.03, 1.06),
        "fog": (0.92, 1.02, 1.06),
        "fog_range": (46.0, 152.0),
    },
    "hollow": {
        "sky": (0.84, 0.86, 1.04),
        "sun": (0.88, 0.92, 1.04),
        "amb": (0.84, 0.90, 1.06),
        "fog": (0.80, 0.84, 1.04),
        "fog_range": (32.0, 108.0),
    },
    "caldera": {
        "sky": (1.00, 0.86, 0.82),
        "sun": (1.06, 0.86, 0.76),
        "amb": (0.96, 0.82, 0.80),
        "fog": (0.96, 0.80, 0.76),
        "fog_range": (34.0, 112.0),
    },
    "dark_forest": {
        "sky": (0.56, 0.68, 0.66),
        "sun": (0.62, 0.72, 0.66),
        "amb": (0.56, 0.66, 0.64),
        "fog": (0.48, 0.60, 0.56),
        "fog_range": (24.0, 82.0),
    },
    "crownwatch": {
        "sky": (0.94, 0.98, 1.04),
        "sun": (1.00, 0.97, 0.92),
        "amb": (0.94, 0.96, 1.00),
        "fog": (0.92, 0.95, 1.00),
        "fog_range": (42.0, 138.0),
    },
    # Cinderstead: clear neutral atmosphere (no green haze or heavy custom fog)
    "cinderstead": {
        "sky": (0.94, 0.95, 0.97),
        "sun": (0.98, 0.96, 0.93),
        "amb": (0.92, 0.93, 0.95),
        "fog": (0.90, 0.91, 0.94),
        "fog_range": (44.0, 144.0),
    },
    # The Far Shore: hazy sea air at the landing, then a huge clear amber sky over the savannah.
    "farshore": {
        "sky": (0.96, 0.98, 1.02),
        "sun": (1.02, 0.98, 0.90),
        "amb": (1.00, 0.97, 0.92),
        "fog": (1.00, 0.95, 0.86),
        "fog_range": (60.0, 190.0),
    },
    "savannah": {
        "sky": (1.04, 0.97, 0.88),
        "sun": (1.06, 0.97, 0.84),
        "amb": (1.03, 0.96, 0.86),
        "fog": (1.04, 0.92, 0.74),
        "fog_range": (70.0, 210.0),
    },
    "jungle": {
        "sky": (0.86, 1.04, 0.92),
        "sun": (0.94, 1.02, 0.86),
        "amb": (0.86, 1.06, 0.88),
        "fog": (0.76, 1.02, 0.82),
        "fog_range": (38.0, 124.0),
    },
    # Low cloud and salt haze: far enough to see the tide coming, not far enough to see the other side.
    "flats": {
        "sky": (0.90, 0.95, 0.98),
        "sun": (0.94, 0.95, 0.95),
        "amb": (0.92, 0.97, 1.00),
        "fog": (0.88, 0.96, 0.98),
        "fog_range": (40.0, 132.0),
    },
}


def _mul3(base: tuple[float, float, float], mod: tuple[float, float, float], cap: float) -> tuple[float, float, float]:
    return (
        max(0.0, min(cap, base[0] * mod[0])),
        max(0.0, min(cap, base[1] * mod[1])),
        max(0.0, min(cap, base[2] * mod[2])),
    )


def sample_sky_state(
    time_of_day: float,
    w_mesa: float = 1.0,
    w_valley: float = 0.0,
    w_alpine: float = 0.0,
    w_taiga: float = 0.0,
    w_prairie: float = 0.0,
    w_dwarven: float = 0.0,
    weights_by_biome: dict[str, float] | None = None,
) -> SkyState:
    """Pure math sky & directional light interpolation blended smoothly over time AND all biome weights."""
    h = time_of_day % 24.0
    k0, k1 = _SKY_KEYS[0], _SKY_KEYS[-1]
    for i in range(len(_SKY_KEYS) - 1):
        if _SKY_KEYS[i][0] <= h <= _SKY_KEYS[i + 1][0]:
            k0, k1 = _SKY_KEYS[i], _SKY_KEYS[i + 1]
            break
    t = (h - k0[0]) / max(1e-5, k1[0] - k0[0])

    def l3(a, b):
        return (
            a[0] * (1.0 - t) + b[0] * t,
            a[1] * (1.0 - t) + b[1] * t,
            a[2] * (1.0 - t) + b[2] * t,
        )

    zenith = l3(k0[1], k1[1])
    mid_sky = l3(k0[2], k1[2])
    horizon = l3(k0[3], k1[3])
    sun_rgb = l3(k0[4], k1[4])
    amb_rgb = l3(k0[5], k1[5])
    fog_rgb = l3(k0[6], k1[6])
    star_a = k0[7] * (1.0 - t) + k1[7] * t
    night_amt = k0[8] * (1.0 - t) + k1[8] * t

    if weights_by_biome is not None:
        raw_w = {bid: float(weights_by_biome.get(bid, 0.0)) for bid in _ALL_BIOME_IDS}
    else:
        raw_w = {bid: 0.0 for bid in _ALL_BIOME_IDS}
        raw_w["mesa"] = w_mesa
        raw_w["valley"] = w_valley
        raw_w["alpine"] = w_alpine
        raw_w["taiga"] = w_taiga
        raw_w["prairie"] = w_prairie
        raw_w["dwarven"] = w_dwarven

    wtot = sum(raw_w.values())
    if wtot <= 1e-6:
        norm_w = {bid: (1.0 if bid == "mesa" else 0.0) for bid in _ALL_BIOME_IDS}
    else:
        norm_w = {bid: v / wtot for bid, v in raw_w.items()}

    def bblend(field: str) -> tuple[float, float, float]:
        r = g = b = 0.0
        for bid, w in norm_w.items():
            if w <= 1e-6:
                continue
            mod = _BIOME_MODS[bid][field]
            r += mod[0] * w
            g += mod[1] * w
            b += mod[2] * w
        return (r, g, b)

    sky_mod = bblend("sky")
    sun_mod = bblend("sun")
    amb_mod = bblend("amb")
    fog_mod = bblend("fog")

    zenith = _mul3(zenith, sky_mod, 255.0)
    mid_sky = _mul3(mid_sky, sky_mod, 255.0)
    horizon = _mul3(horizon, fog_mod, 255.0)
    sun_rgb = _mul3(sun_rgb, sun_mod, 1.0)
    amb_rgb = _mul3(amb_rgb, amb_mod, 1.0)
    fog_rgb = _mul3(fog_rgb, fog_mod, 255.0)

    f0 = sum(_BIOME_MODS[bid]["fog_range"][0] * w for bid, w in norm_w.items())
    f1 = sum(_BIOME_MODS[bid]["fog_range"][1] * w for bid, w in norm_w.items())
    fog_range = (f0, f1)

    if 5.5 <= h <= 19.2:
        day_t = (h - 6.0) / 12.0
        elev = max(0.11, math.sin(max(0.04, min(math.pi - 0.04, day_t * math.pi))) * 0.84 + 0.08)
        azim = math.pi * 0.52 - day_t * math.pi * 0.62
        sx = math.sin(azim) * math.cos(elev)
        sy = math.sin(elev)
        sz = math.cos(azim) * math.cos(elev)
        ln = math.sqrt(sx * sx + sy * sy + sz * sz) + 1e-6
        sun_dir = (sx / ln, sy / ln, sz / ln)
    else:
        sx, sy, sz = -0.22, 0.44, 0.87
        ln = math.sqrt(sx * sx + sy * sy + sz * sz)
        sun_dir = (sx / ln, sy / ln, sz / ln)

    if 5.5 <= h < 8.5:
        phase = "DAWN"
    elif 8.5 <= h < 16.0:
        phase = "DAY"
    elif 16.0 <= h < 19.3:
        phase = "SUNSET"
    else:
        phase = "NIGHT"

    return SkyState(
        zenith=zenith,
        mid_sky=mid_sky,
        horizon=horizon,
        sun_dir=sun_dir,
        sun_rgb=sun_rgb,
        ambient_rgb=amb_rgb,
        fog_rgb=fog_rgb,
        fog_range=fog_range,
        star_alpha=star_a,
        night_amount=night_amt,
        phase_name=phase,
    )


# Blood Moon palette (zenith, mid sky, horizon, fog in 0..255; moonlight and ambient in 0..1).
_BLOOD_ZENITH = (58.0, 8.0, 16.0)
_BLOOD_MID = (112.0, 16.0, 26.0)
_BLOOD_HORIZON = (182.0, 38.0, 32.0)
_BLOOD_FOG = (104.0, 22.0, 26.0)
_BLOOD_MOONLIGHT = (0.92, 0.30, 0.26)
_BLOOD_AMBIENT = (0.46, 0.20, 0.22)


def apply_blood_moon(st: SkyState, amount: float) -> SkyState:
    """Blend a sky state toward the red Blood Moon night by `amount` (0 = untouched, 1 = fully red). Pure."""
    a = max(0.0, min(1.0, float(amount)))
    if a <= 1e-4:
        return st

    def mix(base, target):
        return tuple(base[i] * (1.0 - a) + target[i] * a for i in range(3))

    return SkyState(
        zenith=mix(st.zenith, _BLOOD_ZENITH),
        mid_sky=mix(st.mid_sky, _BLOOD_MID),
        horizon=mix(st.horizon, _BLOOD_HORIZON),
        sun_dir=st.sun_dir,
        sun_rgb=mix(st.sun_rgb, _BLOOD_MOONLIGHT),
        ambient_rgb=mix(st.ambient_rgb, _BLOOD_AMBIENT),
        fog_rgb=mix(st.fog_rgb, _BLOOD_FOG),
        fog_range=(st.fog_range[0] * (1.0 - 0.18 * a), st.fog_range[1] * (1.0 - 0.18 * a)),
        star_alpha=st.star_alpha,
        night_amount=max(st.night_amount, 0.80 * a),
        phase_name=st.phase_name,
    )


def snap_to_shadow_texels(
    anchor: tuple[float, float, float],
    light_dir: tuple[float, float, float],
) -> tuple[float, float, float]:
    """Move the shadow frustum anchor in whole shadow-map texels, as seen by the light. Pure.

    The texel grid is tilted with the light, so rounding world x/y/z still shifts it by a fraction of
    a texel as the player walks, which makes shadow edges and acne crawl.
    """
    dx, dy, dz = light_dir
    flat = math.hypot(dx, dz) or 1.0
    right = (dz / flat, 0.0, -dx / flat)
    up = (dy * right[2], dz * right[0] - dx * right[2], -dy * right[0])
    texel = SHADOW_FILM_SIZE / SHADOW_MAP_SIZE
    out = [0.0, 0.0, 0.0]
    for axis, step in ((right, texel), (up, texel), (light_dir, 0.0)):
        d = sum(a * b for a, b in zip(anchor, axis))
        if step:
            d = round(d / step) * step
        for i in range(3):
            out[i] += axis[i] * d
    return (out[0], out[1], out[2])


def quantize_light_dir(light_dir: tuple[float, float, float]) -> tuple[float, float, float]:
    """Round a unit light direction to whole `SHADOW_SUN_STEP_DEG` steps of azimuth and elevation. Pure.

    A light that turns every frame drags its texel grid across the world (which pivots on the origin,
    so it is worst far from it) and every shadow edge boils. Stepping it holds shadows still in between.
    """
    step = math.radians(SHADOW_SUN_STEP_DEG)
    dx, dy, dz = light_dir
    azim = round(math.atan2(dx, dz) / step) * step
    elev = round(math.asin(max(-1.0, min(1.0, dy))) / step) * step
    return (math.sin(azim) * math.cos(elev), math.sin(elev), math.cos(azim) * math.cos(elev))


def _disc_mesh(sides: int = 24, radius: float = 1.0) -> Mesh:
    """Create a smooth radial polygon disc in the XY plane facing -Z/+Z (for sun, moon, craters, coronas)."""
    verts: list[Vec3] = [Vec3(0.0, 0.0, 0.0)]
    tris: list[int] = []
    for i in range(sides):
        ang = (2.0 * math.pi * i) / sides
        verts.append(Vec3(math.cos(ang) * radius, math.sin(ang) * radius, 0.0))
    for i in range(sides):
        nxt = 1 + ((i + 1) % sides)
        tris.extend([0, 1 + i, nxt])
    from world.mesh_utils import release_static_mesh_buffers

    m = Mesh(vertices=verts, triangles=tris, mode="triangle")
    release_static_mesh_buffers(m)
    return m


class _SunLight(DirectionalLight):
    """The sun/moon light, whose shadow caster and frustum only `AtmosphereController` sets.

    Ursina's `DirectionalLight` assigns `.shadows` again a frame after `__init__`, which switched our
    shadows off after every fresh launch until a zone change turned them back on. Ignore that write.
    """

    shadows = property(lambda self: True, lambda self, value: None)


class AtmosphereController:
    """Manages Ursina sky dome, sculpted sun/moon discs, stars, directional shadows, and biome-blended fog."""

    def __init__(
        self,
        campfire_coords: list[tuple[float, float, float]],
        shrine_lights: list[tuple[float, float, float, tuple[float, float, float]]],
    ) -> None:
        """Create the sky, sun, moon, stars, clouds of light and campfire and shrine lights."""
        self._outdoor_enabled: bool = True
        self.shadows_enabled: bool = True  # the player's [F2] setting (`PlayerProfile.sun_shadows`)
        self.blood_moon: float = 0.0  # 0..1 Blood Moon redness, set each frame by `main.py` (core/blood_moon.py)

        # Smoothly damped live biome weights so lighting glides organically across all 11 biomes
        self._bweights: dict[str, float] = {bid: (1.0 if bid == "mesa" else 0.0) for bid in BIOME_IDS}
        self._weights_init: bool = False

        # Directional Sun/Moon with real-time shadow mapping.
        # Ensure our fixed lit shader (negative slope-scaled shadow bias + proper ambient) is installed.
        install_fixed_lit_shader()
        # `_SunLight` keeps Ursina's delayed setup from touching our tight 44x44 frustum; set high priority so sun_light always owns p3d_LightSource[0].
        self.sun_pivot = Entity()
        self.sun_light = _SunLight(parent=self.sun_pivot)
        self.sun_light.shadow_map_resolution = Vec2(1024, 1024)
        self.sun_light._light.setPriority(100)
        self.sun_light._light.setShadowCaster(True, SHADOW_MAP_SIZE, SHADOW_MAP_SIZE)
        self.sun_light._light.get_lens().set_film_size(SHADOW_FILM_SIZE, SHADOW_FILM_SIZE)
        self.sun_light._light.get_lens().set_near_far(-40, 80)

        self.ambient_light = AmbientLight()

        # Large gradient sky hemisphere following camera (dirty-checked so it never rebuilds unnecessarily!)
        self.sky_dome, self._sky_mesh, self._sky_elevs = self._create_sky_dome()
        self._last_sky_key: tuple[int, ...] | None = None
        self._cached_indoor_sky: SkyState | None = None
        self._cached_indoor_hour_bucket: int = -1

        # Sculpted multi-layered Sun (smooth 24-gon core + inner corona + wide atmospheric bloom!)
        self.sun_group = Entity()
        self.sun_outer_halo = Entity(
            parent=self.sun_group,
            model=_disc_mesh(sides=24, radius=1.0),
            position=(0, 0, 1.2),
            scale=25.0,
            color=color.rgba32(255, 162, 76, 62),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
            fog=False,
        )
        self.sun_inner_corona = Entity(
            parent=self.sun_group,
            model=_disc_mesh(sides=24, radius=1.0),
            position=(0, 0, 0.6),
            scale=13.5,
            color=color.rgba32(255, 214, 128, 128),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
            fog=False,
        )
        self.sun_disc = Entity(
            parent=self.sun_group,
            model=_disc_mesh(sides=24, radius=1.0),
            position=(0, 0, 0.0),
            scale=8.2,
            color=color.rgb32(255, 246, 206),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
            fog=False,
        )

        # Sculpted cratered Moon (smooth 24-gon pale silver disc + maria craters + sapphire aureole!)
        self.moon_group = Entity(enabled=False)
        self.moon_halo = Entity(
            parent=self.moon_group,
            model=_disc_mesh(sides=24, radius=1.0),
            position=(0, 0, 1.0),
            scale=14.5,
            color=color.rgba32(138, 174, 244, 68),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
            fog=False,
        )
        self.moon_disc = Entity(
            parent=self.moon_group,
            model=_disc_mesh(sides=24, radius=1.0),
            position=(0, 0, 0.0),
            scale=6.4,
            color=color.rgb32(232, 240, 255),
            shader=unlit_shader,
            unlit=True,
            double_sided=True,
            fog=False,
        )
        # Subtle lunar craters / maria patches on the moon face
        for cx, cy, cr, shade in (
            (-1.9, 1.6, 1.65, (182, 196, 224)),
            (1.8, -0.8, 1.95, (176, 190, 218)),
            (-0.6, -2.1, 1.15, (188, 200, 228)),
            (2.2, 2.0, 0.95, (186, 198, 226)),
        ):
            Entity(
                parent=self.moon_group,
                model=_disc_mesh(sides=16, radius=1.0),
                position=(cx, cy, -0.18),
                scale=cr,
                color=color.rgb32(*shade),
                shader=unlit_shader,
                unlit=True,
                double_sided=True,
                fog=False,
            )

        # Single-draw-call batched 3D star dome (1 GeomNode instead of 110!)
        self.star_pivot = Entity()
        rng = np.random.default_rng(1337)
        for _ in range(110):
            az = float(rng.uniform(0.0, 2.0 * math.pi))
            el = float(rng.uniform(0.16, 1.35))
            r = 188.0
            sx = r * math.cos(el) * math.sin(az)
            sy = r * math.sin(el)
            sz = r * math.cos(el) * math.cos(az)
            sz_c = float(rng.uniform(0.85, 1.65))
            Entity(
                parent=self.star_pivot,
                model="cube",
                position=(sx, sy, sz),
                scale=sz_c,
                color=color.rgb32(226, 238, 255),
            )
        release_static_mesh_buffers(self.star_pivot.combine(auto_destroy=True))
        self.star_pivot.shader = unlit_shader
        self.star_pivot.unlit = True
        self.star_pivot.fog = False
        self.star_pivot.enabled = False
        self._last_star_alpha: int = -1

        # Track campfire positions for smooth, position-only warm night glow (never spawning
        # global PointLights, which hijack lit_with_shadows_shader's single p3d_LightSource[0]!).
        self._campfire_positions: list[tuple[float, float, float]] = []
        for idx, (fx, fy, fz) in enumerate(campfire_coords):
            self.add_campfire_light(fx, fy, fz, phase=idx * 1.9)

    def set_outdoor_enabled(self, enabled: bool) -> None:
        """Enable or mute outdoor sky, sun/moon discs, stars, and overworld lights (for interior dungeon zones)."""
        self._outdoor_enabled = enabled
        self.sky_dome.enabled = enabled
        self._apply_shadow_caster()
        if not enabled:
            self.sun_group.enabled = False
            self.moon_group.enabled = False
            self.star_pivot.enabled = False

    def set_shadows(self, enabled: bool) -> None:
        """Turn sun/moon shadows on or off. Off skips the second scene pass that draws the shadow map."""
        self.shadows_enabled = bool(enabled)
        self._apply_shadow_caster()

    def _apply_shadow_caster(self) -> None:
        light = self.sun_light._light
        if not (self.shadows_enabled and self._outdoor_enabled):
            light.setShadowCaster(False)
            return
        light.setShadowCaster(True, SHADOW_MAP_SIZE, SHADOW_MAP_SIZE)
        light.get_lens().set_film_size(SHADOW_FILM_SIZE, SHADOW_FILM_SIZE)
        light.get_lens().set_near_far(-40, 80)

    def apply_studio_lighting(self) -> None:
        """Apply clean warm museum key light for the 3D Catch Book studio (works from night or indoors)."""
        self.sun_light._light.setShadowCaster(False)
        self.sun_light.position = Vec3(-3.0, 4.0, -5.0)
        self.sun_light.look_at(Vec3(0.0, 0.0, 0.0))
        self.sun_light.color = color.rgb32(252, 240, 218)
        self.ambient_light.color = color.rgb32(128, 134, 148)

    def add_campfire_light(self, fx: float, fy: float, fz: float, phase: float | None = None) -> None:
        """Register a campfire position for smooth nearby firelight warmth (world & player-pitched camps)."""
        ph = phase if phase is not None else len(self._campfire_positions) * 1.7
        self._campfire_positions.append((fx, fz, ph))

    def remove_campfire_light(self, fx: float, fz: float) -> None:
        """Unregister an expired player campfire's warm night glow."""
        self._campfire_positions = [
            entry for entry in self._campfire_positions
            if not (abs(entry[0] - fx) < 0.05 and abs(entry[1] - fz) < 0.05)
        ]

    def _create_sky_dome(self) -> tuple[Entity, Mesh, list[float]]:
        """Build an inside-out low-poly sky sphere whose vertex colors smoothly update with time + biome."""
        rings = 10
        segs = 20
        radius = 215.0
        verts: list[Vec3] = []
        elevs: list[float] = []
        tris: list[int] = []

        for r in range(rings + 1):
            phi = -0.15 + (r / rings) * (math.pi * 0.5 + 0.15)
            y = math.sin(phi) * radius
            cr = math.cos(phi) * radius
            el_norm = max(0.0, min(1.0, phi / 0.58))
            for s in range(segs):
                theta = (s / segs) * 2.0 * math.pi
                verts.append(Vec3(math.sin(theta) * cr, y, math.cos(theta) * cr))
                elevs.append(el_norm)

        for r in range(rings):
            for s in range(segs):
                ns = (s + 1) % segs
                a = r * segs + s
                b = r * segs + ns
                c = (r + 1) * segs + s
                d = (r + 1) * segs + ns
                tris.extend([a, b, d, a, d, c])

        mesh = Mesh(vertices=verts, triangles=tris, colors=[color.rgb32(30, 30, 60)] * len(verts), mode="triangle")
        dome = Entity(model=mesh, shader=unlit_shader, unlit=True, double_sided=True, fog=False)
        return dome, mesh, elevs

    def update(
        self, time_of_day: float, time_s: float, anchor_pos: Vec3, dt: float = 0.016, fog_offset: float = 0.0
    ) -> SkyState:
        """Set sky, sun, moon, fog and campfire light for the time of day and the biome around `anchor_pos`."""
        if not self._outdoor_enabled:
            h_bucket = int((time_of_day % 24.0) * 4.0)
            if self._cached_indoor_sky is None or h_bucket != self._cached_indoor_hour_bucket:
                self._cached_indoor_hour_bucket = h_bucket
                self._cached_indoor_sky = sample_sky_state(time_of_day, weights_by_biome=self._bweights)
            return self._cached_indoor_sky
        if farshore.is_far(anchor_pos.x):
            here = farshore.biome_at(anchor_pos.x, anchor_pos.z)
            jw = float(farshore.jungle_weight(anchor_pos.x, anchor_pos.z))
            if here == "farshore":
                ws = [1.0 if bid == "farshore" else 0.0 for bid in _ALL_BIOME_IDS]
            else:
                fw = float(farshore.flats_weight(anchor_pos.x, anchor_pos.z))
                far_w = {"flats": fw, "jungle": jw * (1.0 - fw), "savannah": (1.0 - jw) * (1.0 - fw)}
                ws = [far_w.get(bid, 0.0) for bid in _ALL_BIOME_IDS]
        else:
            ws = [*biome_weights(anchor_pos.x, anchor_pos.z), *(0.0 for _ in farshore.BIOME_IDS)]
        if not self._weights_init:
            for bid, val in zip(_ALL_BIOME_IDS, ws):
                self._bweights[bid] = float(val)
            self._weights_init = True
        else:
            k = 1.0 - math.exp(-1.8 * min(0.05, max(0.001, dt)))
            for bid, val in zip(_ALL_BIOME_IDS, ws):
                self._bweights[bid] = self._bweights.get(bid, 0.0) + (float(val) - self._bweights.get(bid, 0.0)) * k

        st = sample_sky_state(time_of_day, weights_by_biome=self._bweights)
        from core.weather_fronts import active_weather_fronts

        wf = active_weather_fronts()
        if wf is not None:
            (fr, fg, fb), rng_sc, sun_sc = wf.atmosphere_tint(float(anchor_pos.x), float(anchor_pos.z))
            if abs(rng_sc - 1.0) > 0.005 or abs(sun_sc - 1.0) > 0.005:
                st = SkyState(
                    zenith=st.zenith,
                    mid_sky=st.mid_sky,
                    horizon=st.horizon,
                    sun_dir=st.sun_dir,
                    sun_rgb=(
                        max(0.0, min(1.2, st.sun_rgb[0] * sun_sc)),
                        max(0.0, min(1.2, st.sun_rgb[1] * sun_sc)),
                        max(0.0, min(1.2, st.sun_rgb[2] * sun_sc)),
                    ),
                    ambient_rgb=st.ambient_rgb,
                    fog_rgb=(
                        max(0.0, min(255.0, st.fog_rgb[0] * fr)),
                        max(0.0, min(255.0, st.fog_rgb[1] * fg)),
                        max(0.0, min(255.0, st.fog_rgb[2] * fb)),
                    ),
                    fog_range=(max(14.0, st.fog_range[0] * rng_sc), max(45.0, st.fog_range[1] * rng_sc)),
                    star_alpha=st.star_alpha,
                    night_amount=st.night_amount,
                    phase_name=st.phase_name,
                )

        blood = self.blood_moon
        if blood > 1e-3:
            st = apply_blood_moon(st, blood)

        self.sky_dome.position = anchor_pos
        self.star_pivot.position = anchor_pos
        # Update sky dome vertex colors ONLY when time/biome visibly changes (avoids 60Hz Mesh.generate() stall!)
        sky_key = (int(round(time_of_day * 40.0)), int(round(blood * 24.0))) + tuple(int(round(self._bweights[bid] * 40.0)) for bid in _ALL_BIOME_IDS)
        if sky_key != self._last_sky_key:
            self._last_sky_key = sky_key
            z0, m0, h0 = st.zenith, st.mid_sky, st.horizon
            cols = []
            for el in self._sky_elevs:
                if el < 0.35:
                    u = el / 0.35
                    r = h0[0] * (1.0 - u) + m0[0] * u
                    g = h0[1] * (1.0 - u) + m0[1] * u
                    b = h0[2] * (1.0 - u) + m0[2] * u
                else:
                    u = (el - 0.35) / 0.65
                    r = m0[0] * (1.0 - u) + z0[0] * u
                    g = m0[1] * (1.0 - u) + z0[1] * u
                    b = m0[2] * (1.0 - u) + z0[2] * u
                cols.append(color.rgb32(int(r), int(g), int(b)))
            self._sky_mesh.colors = cols
            self._sky_mesh.generate()

        # Position sculpted Sun (day/dawn/sunset) & cratered Moon (night/twilight) cleanly!
        sdir = Vec3(*st.sun_dir)
        is_day_sun = st.night_amount < 0.72
        self.sun_group.enabled = is_day_sun
        if is_day_sun:
            self.sun_group.position = anchor_pos + sdir * 184.0
            self.sun_group.look_at(anchor_pos)
            pulse = 1.0 + 0.045 * math.sin(time_s * 1.8)
            sunset_boost = 1.25 if st.phase_name in ("SUNSET", "DAWN") else 0.92
            self.sun_inner_corona.scale = 13.5 * pulse * sunset_boost
            self.sun_outer_halo.scale = 26.0 * pulse * sunset_boost
            if st.phase_name in ("SUNSET", "DAWN"):
                self.sun_disc.color = color.rgb32(255, 236, 178)
                self.sun_inner_corona.color = color.rgba32(255, 178, 86, 138)
                self.sun_outer_halo.color = color.rgba32(252, 118, 72, 72)
            else:
                self.sun_disc.color = color.rgb32(255, 250, 224)
                self.sun_inner_corona.color = color.rgba32(255, 236, 172, 110)
                self.sun_outer_halo.color = color.rgba32(255, 224, 152, 52)

        show_moon = st.night_amount >= 0.40
        self.moon_group.enabled = show_moon
        if show_moon:
            # Moon arcs high in the northern twilight/night sky
            mdir = sdir if st.night_amount >= 0.65 else Vec3(-0.34, 0.36, 0.87).normalized()
            self.moon_group.position = anchor_pos + mdir * 182.0
            self.moon_group.look_at(anchor_pos)
            m_alpha = int(255 * min(1.0, (st.night_amount - 0.35) / 0.45))
            mr = int(232 + (236 - 232) * blood)
            mg = int(240 + (62 - 240) * blood)
            mb = int(255 + (52 - 255) * blood)
            self.moon_disc.color = color.rgba32(mr, mg, mb, m_alpha)
            hr = int(138 + (224 - 138) * blood)
            hg = int(174 + (40 - 174) * blood)
            hb = int(244 + (36 - 244) * blood)
            self.moon_halo.color = color.rgba32(hr, hg, hb, int(72 * (1.0 + 0.8 * blood) * (m_alpha / 255.0)))

        # Smooth, position-based campfire warmth when standing close to a fire at twilight/night
        # (independent of camera angle, and never swaps p3d_LightSource[0]).
        ax, az = anchor_pos.x, anchor_pos.z
        warmth = 0.0
        if st.night_amount > 0.15:
            for fx, fz, ph in self._campfire_positions:
                d2 = (fx - ax) ** 2 + (fz - az) ** 2
                if d2 < 14.0 * 14.0:
                    falloff = (1.0 - math.sqrt(d2) / 14.0) ** 2
                    flicker = 0.92 + 0.08 * math.sin(time_s * 9.0 + ph)
                    warmth = max(warmth, falloff * st.night_amount * flicker * 0.28)

        sun_r = min(1.0, st.sun_rgb[0] + warmth * 0.65)
        sun_g = min(1.0, st.sun_rgb[1] + warmth * 0.28)
        sun_b = st.sun_rgb[2] * (1.0 - warmth * 0.18)

        # Keep the shadow-casting directional light at >= 19 deg elevation so sunset/dawn never
        # produces grazing-angle shadow streaks across flat ground (visual sun disc still sets fully!).
        light_dir = Vec3(*quantize_light_dir(tuple(Vec3(sdir.x, max(0.32, sdir.y), sdir.z).normalized())))
        self.sun_pivot.position = Vec3(*snap_to_shadow_texels(tuple(anchor_pos), tuple(light_dir)))
        self.sun_light.position = light_dir * 32.0
        self.sun_light.look_at(Vec3(0, 0, 0), up=Vec3(0, 1, 0))
        self.sun_light.color = color.rgb32(int(sun_r * 255), int(sun_g * 255), int(sun_b * 255))
        self.ambient_light.color = color.rgb32(
            int(st.ambient_rgb[0] * 255),
            int(st.ambient_rgb[1] * 255),
            int(st.ambient_rgb[2] * 255),
        )

        # Gradual biome-blended atmospheric distance fog (shifted outward when zoomed out so the player stays crisp)
        f_off = max(0.0, float(fog_offset))
        scene.fog_color = color.rgb32(int(st.fog_rgb[0]), int(st.fog_rgb[1]), int(st.fog_rgb[2]))
        scene.fog_density = (st.fog_range[0] + f_off, st.fog_range[1] + f_off)

        # Batched single-draw-call star dome with gentle sky twinkle
        show_stars = st.star_alpha > 0.04
        self.star_pivot.enabled = show_stars
        if show_stars:
            tw = 0.84 + 0.16 * math.sin(time_s * 1.9)
            a = int(255 * st.star_alpha * tw)
            if abs(a - self._last_star_alpha) >= 4:
                self._last_star_alpha = a
                self.star_pivot.color = color.rgba32(226, 238, 255, a)

        return st
