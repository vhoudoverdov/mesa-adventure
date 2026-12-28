"""Soft-tonal procedural ground detail shader (overworld terrain, roads, dungeon floors) + animated water.

Shares the fixed shadow/lighting model of `world.atmosphere._FIXED_LIT_FRAGMENT`, but adds per-pixel,
world-space value-noise variation to the vertex colour: broad soft patches plus a fine grain that fades
with camera distance (no shimmer). Variation is hue-aware: darker areas become a deeper, richer version
of the same surface colour, lighter areas a slightly sun-bleached one, so grass, sand, stone and snow each
keep their own character instead of sharing a uniform grey "stain". No textures or UVs are required.

`detail_strength` (default 1.0) scales the effect per entity via `ent.set_shader_input(...)`.
"""
from __future__ import annotations

from ursina import Shader
from ursina.shaders import lit_with_shadows_shader

from world.atmosphere import _FIXED_LIT_FRAGMENT

_TERRAIN_VERTEX = lit_with_shadows_shader.vertex.replace(
    "out vec4 vertex_color;",
    "out vec4 vertex_color;\nout vec3 wpos;\nout vec3 wnorm;",
).replace(
    "vertex_color = p3d_Color;",
    "vertex_color = p3d_Color;\n    wpos = vertex.xyz;\n    wnorm = normalize(normal);",
)

_DETAIL_GLSL = """
in vec3 wpos;
in vec3 wnorm;
uniform float detail_strength;

// Dave Hoskins' hash12: stable for lattice coordinates in the thousands (no large-arg sin()).
float th_hash(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

float th_noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    float a = th_hash(i);
    float b = th_hash(i + vec2(1.0, 0.0));
    float c = th_hash(i + vec2(0.0, 1.0));
    float d = th_hash(i + vec2(1.0, 1.0));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float th_luma(vec3 c) { return dot(c, vec3(0.299, 0.587, 0.114)); }

// v < 0 -> deeper, richer version of the same colour; v > 0 -> lighter, slightly sun-bleached.
vec3 th_vary(vec3 c, float v) {
    v = clamp(v, -1.0, 1.0);
    vec3 dark = max(mix(vec3(th_luma(c * 0.80)), c * 0.80, 1.30), vec3(0.0));
    vec3 light = mix(vec3(th_luma(c * 1.14)), c * 1.14, 0.82) + vec3(0.015, 0.015, 0.0);
    return v < 0.0 ? mix(c, dark, -v) : mix(c, light, v);
}

// Grand Merchant Faire road: painted onto the terrain itself, so the ground can never poke through it.
uniform int road_on;
uniform vec2 road_center;

// Signed distance to the road footprint (< 0 inside): the winding lane plus the central plaza.
float road_distance(vec2 p) {
    float x = p.x - road_center.x;
    // Dead straight between the guide-rope fences (|x| <= 22, rails at z = +/-2.5); it only winds beyond them.
    float bend = sin(x * 0.08) * 0.85 * smoothstep(23.0, 29.0, abs(x));
    float lane = max(abs(p.y - road_center.y - bend) - 1.9, max(-29.0 - x, x - 26.0));
    vec2 q = abs(p - road_center) - vec2(8.0, 3.8);
    float plaza = max(q.x, q.y);
    return min(lane, plaza);
}

// Winter drifts on bare ground, 0..1 cover at p. `snow` is vertex alpha above 1 (`season_palette.ground_snow`):
// up to 0.8 gives light scattered patches, more than that lowers the threshold so drifts join up.
float snow_cover(vec2 p, float snow) {
    vec2 q = p + 2.4 * (vec2(th_noise(p * 0.22 + 31.0), th_noise(p * 0.22 - 47.0)) - 0.5);
    float n = th_noise(q * 0.17 + 5.0) * 0.62 + th_noise(q * 0.38 - 23.0) * 0.28 + th_noise(q * 1.1 + 71.0) * 0.10;
    float lo = 0.56 - 0.25 * max(snow - 0.8, 0.0);
    return smoothstep(lo, lo + 0.22, n) * min(snow, 0.88);
}

vec3 terrain_detail(vec3 col, float shore_a) {
    // Slight height offset so cliff faces do not smear into straight streaks.
    vec2 p = wpos.xz + vec2(wpos.y * 0.61, -wpos.y * 0.43);
    float dist = length(vpos);
    float near = 1.0 - smoothstep(10.0, 42.0, dist);

    float broad = th_noise(p * 0.045) * 0.6 + th_noise(p * 0.11 + 17.0) * 0.4;
    float fine = th_noise(p * 3.1 + 11.0) * 0.5 + th_noise(p * 7.3 - 5.0) * 0.5;
    float v = (broad - 0.5) * 0.9 + (fine - 0.5) * 1.1 * near;

    // Smooth per-pixel shoreline sand & wet-bank blending driven by GPU-interpolated vertex_color.a
    // (default alpha=1.0 -> rel_wy=+0.75 -> zero shore effect on non-overworld terrain).
    float rel_wy = shore_a * 1.10 - 0.35;
    float flat_w = smoothstep(0.52, 0.72, wnorm.y);
    float shore_top = 0.26 + 0.06 * (broad - 0.5);
    float sand_w = (1.0 - smoothstep(0.06, shore_top, rel_wy)) * smoothstep(-0.24, -0.04, rel_wy) * flat_w;
    float snow = max(shore_a - 1.0, 0.0);
    if (snow > 0.0) {
        col = mix(col, vec3(0.80, 0.84, 0.92), snow_cover(wpos.xz, snow) * smoothstep(0.70, 0.90, wnorm.y));
    }
    vec3 sand_col = vec3(0.77, 0.69, 0.51);
    vec3 c = mix(col, sand_col, sand_w * 0.72);
    float wet_w = (1.0 - smoothstep(-0.02, 0.08, rel_wy)) * smoothstep(-0.26, -0.08, rel_wy) * flat_w;
    c = mix(c, c * 0.78, wet_w * 0.55);

    if (road_on > 0) {
        // Packed earth with a clean edge; it takes the same soft grain as the rest of the ground below.
        float d = road_distance(wpos.xz);
        float aa = max(fwidth(d), 0.001);
        c = mix(c, vec3(132.0, 102.0, 72.0) / 255.0, 1.0 - smoothstep(-aa, aa, d));
    }

    return mix(c, th_vary(c, v), detail_strength);
}

uniform float water_time;

// Water: two slowly drifting ripple layers (crossing directions) over a lazy broad swell, plus soft
// light glints where ripples crest. Hue-aware like the ground, so ice, sea and swamp keep their colour.
vec3 water_detail(vec3 col) {
    vec2 p = wpos.xz;
    float dist = length(vpos);
    float near = 1.0 - smoothstep(12.0, 60.0, dist);
    float t = water_time;

    float broad = th_noise(p * 0.05 + vec2(t * 0.020, -t * 0.015));
    float a = th_noise(p * 0.35 + vec2(t * 0.22, t * 0.13));
    float b = th_noise(p * 0.60 + vec2(-t * 0.17, t * 0.26) + 13.0);
    float ripple = 0.5 * (a + b);

    float v = (broad - 0.5) * 0.6 + (ripple - 0.5) * 1.2 * near;
    vec3 c = th_vary(col, v);
    float crest = smoothstep(0.70, 0.88, ripple) * near;
    c = mix(c, c * 1.08 + vec3(0.06), crest * 0.55);
    return mix(col, c, detail_strength);
}

void main() {"""

_BASE_LINE = "vec4 base_col = texture(p3d_Texture0, texcoords) * p3d_ColorScale * vertex_color;"
assert "void main() {" in _FIXED_LIT_FRAGMENT and _BASE_LINE in _FIXED_LIT_FRAGMENT
assert "wpos = vertex.xyz;" in _TERRAIN_VERTEX


def _build_fragment(detail_fn: str, *, opaque_shore: bool = False) -> str:
    inject = (
        f"\n    base_col.rgb = {detail_fn}(base_col.rgb, vertex_color.a);\n    base_col.a = 1.0;"
        if opaque_shore
        else f"\n    base_col.rgb = {detail_fn}(base_col.rgb);"
    )
    return _FIXED_LIT_FRAGMENT.replace("void main() {", _DETAIL_GLSL, 1).replace(
        _BASE_LINE,
        _BASE_LINE + inject,
        1,
    )


_TERRAIN_FRAGMENT = _build_fragment("terrain_detail", opaque_shore=True)
_WATER_FRAGMENT = _build_fragment("water_detail")

_default_input = dict(lit_with_shadows_shader.default_input)
_default_input["detail_strength"] = 1.0
_default_input["water_time"] = 0.0
_default_input["road_on"] = 0
_default_input["road_center"] = (0.0, 0.0)

terrain_detail_shader = Shader(
    name="terrain_detail_shader",
    language=Shader.GLSL,
    vertex=_TERRAIN_VERTEX,
    fragment=_TERRAIN_FRAGMENT,
    default_input=_default_input,
)

# Animated water variant: drive with `ent.set_shader_input("water_time", time_s)` each frame.
water_detail_shader = Shader(
    name="water_detail_shader",
    language=Shader.GLSL,
    vertex=_TERRAIN_VERTEX,
    fragment=_WATER_FRAGMENT,
    default_input=dict(_default_input),
)
