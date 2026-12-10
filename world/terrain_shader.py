"""Soft-tonal procedural ground detail shader (overworld terrain, roads, and dungeon floors).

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
    "out vec4 vertex_color;\nout vec3 wpos;",
).replace(
    "vertex_color = p3d_Color;",
    "vertex_color = p3d_Color;\n    wpos = vertex.xyz;",
)

_DETAIL_GLSL = """
in vec3 wpos;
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

vec3 terrain_detail(vec3 col) {
    // Slight height offset so cliff faces do not smear into straight streaks.
    vec2 p = wpos.xz + vec2(wpos.y * 0.61, -wpos.y * 0.43);
    float dist = length(vpos);
    float near = 1.0 - smoothstep(10.0, 42.0, dist);

    float broad = th_noise(p * 0.045) * 0.6 + th_noise(p * 0.11 + 17.0) * 0.4;
    float fine = th_noise(p * 3.1 + 11.0) * 0.5 + th_noise(p * 7.3 - 5.0) * 0.5;
    float v = (broad - 0.5) * 0.9 + (fine - 0.5) * 1.1 * near;
    return mix(col, th_vary(col, v), detail_strength);
}

void main() {"""

_BASE_LINE = "vec4 base_col = texture(p3d_Texture0, texcoords) * p3d_ColorScale * vertex_color;"
assert "void main() {" in _FIXED_LIT_FRAGMENT and _BASE_LINE in _FIXED_LIT_FRAGMENT
assert "wpos = vertex.xyz;" in _TERRAIN_VERTEX

_TERRAIN_FRAGMENT = _FIXED_LIT_FRAGMENT.replace("void main() {", _DETAIL_GLSL, 1).replace(
    _BASE_LINE,
    _BASE_LINE + "\n    base_col.rgb = terrain_detail(base_col.rgb);",
    1,
)

_default_input = dict(lit_with_shadows_shader.default_input)
_default_input["detail_strength"] = 1.0

terrain_detail_shader = Shader(
    name="terrain_detail_shader",
    language=Shader.GLSL,
    vertex=_TERRAIN_VERTEX,
    fragment=_TERRAIN_FRAGMENT,
    default_input=_default_input,
)
