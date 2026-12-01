"""Fast frustum/backface-culled pure-NumPy 3D software rasterizer with skybox,
day/night cycle lighting, horizon haze, and dynamic point lights.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from world import PointLight


@dataclass
class Atmosphere:
    zenith: np.ndarray
    mid_sky: np.ndarray
    horizon: np.ndarray
    sun_dir: np.ndarray      # unit vector pointing TOWARD sun/moon in world space
    sun_color: np.ndarray    # RGB multiplier for directional light
    sun_disc_rgb: np.ndarray # visible sky disc color (0..255)
    sun_glow_rgb: np.ndarray # visible halo color (0..255)
    ambient: np.ndarray      # RGB ambient fill multiplier
    fog_color: np.ndarray    # RGB distance haze (0..255)
    star_alpha: float        # 0..1 star visibility
    night_amount: float      # 0..1 intensity multiplier for night point lights
    phase_name: str


# Keyframe table over 24-hour clock: (hour, zenith, mid, horizon, sun_col, ambient, fog, star_a, night_amt)
_SKY_KEYS = [
    (0.0,  (10, 14, 34),  (18, 24, 52),   (28, 36, 68),   (0.42, 0.52, 0.84), (0.20, 0.24, 0.40), (24, 30, 56),   1.00, 1.00),
    (5.2,  (16, 18, 44),  (42, 34, 72),   (96, 60, 82),   (0.55, 0.50, 0.72), (0.24, 0.24, 0.38), (74, 56, 78),   0.65, 0.80),
    (6.8,  (44, 62, 118), (162, 102, 112),(250, 182, 112),(1.08, 0.88, 0.72), (0.38, 0.34, 0.42), (208, 152, 116),0.05, 0.20),
    (11.5, (38, 104, 198),(98, 162, 232), (188, 218, 242),(1.08, 1.05, 0.98), (0.44, 0.46, 0.52), (176, 198, 218),0.00, 0.00),
    (15.5, (36, 84, 168), (112, 144, 206),(218, 196, 168),(1.08, 1.00, 0.88), (0.42, 0.42, 0.46), (196, 178, 156),0.00, 0.05),
    (17.5, (28, 22, 58),  (138, 62, 96),  (252, 168, 88), (1.10, 0.94, 0.80), (0.36, 0.28, 0.40), (196, 114, 98), 0.12, 0.42),
    (19.3, (16, 16, 44),  (58, 36, 78),   (138, 68, 86),  (0.62, 0.50, 0.74), (0.24, 0.24, 0.40), (96, 58, 78),   0.68, 0.85),
    (21.2, (10, 14, 34),  (18, 24, 52),   (28, 36, 68),   (0.42, 0.52, 0.84), (0.20, 0.24, 0.40), (24, 30, 56),   1.00, 1.00),
    (24.0, (10, 14, 34),  (18, 24, 52),   (28, 36, 68),   (0.42, 0.52, 0.84), (0.20, 0.24, 0.40), (24, 30, 56),   1.00, 1.00),
]


def compute_atmosphere(time_of_day: float) -> Atmosphere:
    """Interpolate sky gradient, directional sun/moon vector, fog, and night intensity for 0..24h."""
    h = time_of_day % 24.0
    k0 = _SKY_KEYS[0]
    k1 = _SKY_KEYS[-1]
    for i in range(len(_SKY_KEYS) - 1):
        if _SKY_KEYS[i][0] <= h <= _SKY_KEYS[i + 1][0]:
            k0 = _SKY_KEYS[i]
            k1 = _SKY_KEYS[i + 1]
            break
    span = max(1e-5, k1[0] - k0[0])
    t = (h - k0[0]) / span

    def lerp3(a, b) -> np.ndarray:
        return (np.array(a, dtype=np.float32) * (1.0 - t) + np.array(b, dtype=np.float32) * t)

    zenith = lerp3(k0[1], k1[1])
    mid_sky = lerp3(k0[2], k1[2])
    horizon = lerp3(k0[3], k1[3])
    sun_col = lerp3(k0[4], k1[4])
    ambient = lerp3(k0[5], k1[5])
    fog_col = lerp3(k0[6], k1[6])
    star_alpha = float(k0[7] * (1.0 - t) + k1[7] * t)
    night_amount = float(k0[8] * (1.0 - t) + k1[8] * t)

    # Sun arcs across the sky from dawn (6h) -> noon (12h) -> sunset (17.5h, framed inside Sandstone Arch!)
    if 5.5 <= h <= 19.2:
        day_t = (h - 6.0) / 12.0  # 0 at dawn, 0.5 at noon, ~0.96 at sunset
        elev = max(0.08, math.sin(max(0.04, min(math.pi - 0.04, day_t * math.pi))) * 0.85 + 0.06)
        # Keep sunset aligned directly behind the Sandstone Arch (-z, slight -x) at 17.5h!
        azim = math.pi * 0.52 - day_t * math.pi * 0.64
        sun_dir = np.array([math.sin(azim) * math.cos(elev), math.sin(elev), -math.cos(azim) * math.cos(elev)], dtype=np.float32)
        sun_dir /= np.linalg.norm(sun_dir)
        sun_disc = np.array([255.0, 240.0, 184.0], dtype=np.float32)
        sun_glow = np.array([255.0, 174.0, 82.0], dtype=np.float32)
    else:
        # Cool moonlight arc at night
        sun_dir = np.array([-0.22, 0.44, -0.87], dtype=np.float32)
        sun_dir /= np.linalg.norm(sun_dir)
        sun_disc = np.array([224.0, 236.0, 255.0], dtype=np.float32)
        sun_glow = np.array([120.0, 152.0, 224.0], dtype=np.float32)

    if 5.5 <= h < 8.5:
        phase = "DAWN"
    elif 8.5 <= h < 16.0:
        phase = "DAY"
    elif 16.0 <= h < 19.3:
        phase = "SUNSET"
    else:
        phase = "NIGHT"

    return Atmosphere(
        zenith=zenith,
        mid_sky=mid_sky,
        horizon=horizon,
        sun_dir=sun_dir,
        sun_color=sun_col,
        sun_disc_rgb=sun_disc,
        sun_glow_rgb=sun_glow,
        ambient=ambient,
        fog_color=fog_col,
        star_alpha=star_alpha,
        night_amount=night_amount,
        phase_name=phase,
    )


class Rasterizer:
    """Zero-allocation per-triangle Z-buffer software rasterizer tuned for 30-60 FPS in Python+NumPy."""

    def __init__(self) -> None:
        self._w: int = 0
        self._h: int = 0
        self._px_row: np.ndarray = np.empty(0, dtype=np.float32)
        self._py_col: np.ndarray = np.empty(0, dtype=np.float32)
        self._xx: np.ndarray = np.empty((0, 0), dtype=np.float32)
        self._yy: np.ndarray = np.empty((0, 0), dtype=np.float32)
        self._zbuf: np.ndarray = np.empty((0, 0), dtype=np.float32)
        self._frame: np.ndarray = np.empty((0, 0, 3), dtype=np.float32)
        self._y_norm: np.ndarray = np.empty((0, 1, 1), dtype=np.float32)

        # Deterministic 3D unit vectors for sky dome stars
        rng = np.random.default_rng(1337)
        az = rng.uniform(0.0, 2.0 * math.pi, 140)
        el = rng.uniform(0.06, 1.25, 140)
        self._star_dirs = np.stack(
            [np.cos(el) * np.sin(az), np.sin(el), np.cos(el) * np.cos(az)],
            axis=1,
        ).astype(np.float32)
        self._star_phase = rng.uniform(0.0, 6.28, 140).astype(np.float32)
        self._star_bright = rng.uniform(155.0, 248.0, 140).astype(np.float32)

        self.last_total_tris: int = 0
        self.last_drawn_tris: int = 0

    def _ensure_buffers(self, width: int, height: int) -> None:
        if width == self._w and height == self._h:
            return
        self._w = width
        self._h = height
        self._px_row = np.arange(width, dtype=np.float32) + 0.5
        self._py_col = np.arange(height, dtype=np.float32) + 0.5
        self._yy, self._xx = np.mgrid[0:height, 0:width].astype(np.float32)
        self._zbuf = np.empty((height, width), dtype=np.float32)
        self._frame = np.empty((height, width, 3), dtype=np.float32)
        self._y_norm = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]

    def render(
        self,
        tris_v: np.ndarray,
        tris_c: np.ndarray,
        tris_em: np.ndarray,
        cam_pos: np.ndarray,
        look_at: np.ndarray,
        fov_scale: float,
        atmo: Atmosphere,
        point_lights: list[PointLight],
        width: int,
        height: int,
        time_s: float = 0.0,
        cell_aspect: float = 1.75,
        max_draw_dist: float = 34.0,
    ) -> np.ndarray:
        self._ensure_buffers(width, height)
        self.last_total_tris = len(tris_v)

        up_ref = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        fwd = look_at - cam_pos
        fwd /= np.linalg.norm(fwd) + 1e-6
        right = np.cross(fwd, up_ref)
        right /= np.linalg.norm(right) + 1e-6
        up = np.cross(right, fwd)

        fov_x = width * fov_scale
        fov_y = fov_x / cell_aspect
        half_w = width * 0.5
        half_h = height * 0.52

        # 1. Pitch-aware Sky Gradient
        horizon_shift = float(fwd[1]) * 0.45
        sky_t = np.clip((self._y_norm - horizon_shift) * 1.48, 0.0, 1.0)
        sky = np.where(
            sky_t < 0.50,
            atmo.zenith * (1.0 - sky_t / 0.50) + atmo.mid_sky * (sky_t / 0.50),
            atmo.mid_sky * (1.0 - (sky_t - 0.50) / 0.50) + atmo.horizon * ((sky_t - 0.50) / 0.50),
        )
        self._frame[:] = sky

        # 2. Project 3D Sun / Moon Disc & Glow into sky
        s_cz = float(np.dot(atmo.sun_dir, fwd))
        if s_cz > 0.15:
            s_cx = float(np.dot(atmo.sun_dir, right))
            s_cy = float(np.dot(atmo.sun_dir, up))
            sun_sx = (s_cx / s_cz) * fov_x + half_w
            sun_sy = -(s_cy / s_cz) * fov_y + half_h
            if -width * 0.3 < sun_sx < width * 1.3 and -height * 0.3 < sun_sy < height * 1.2:
                sd = np.sqrt(((self._xx - sun_sx) / cell_aspect) ** 2 + (self._yy - sun_sy) ** 2)
                glow = np.exp(-((sd / (height * 0.21)) ** 2))[..., None]
                self._frame += glow * atmo.sun_glow_rgb * 0.68
                disc_r = height * (0.068 if atmo.night_amount < 0.5 else 0.048)
                self._frame[sd < disc_r] = atmo.sun_disc_rgb
                np.clip(self._frame, 0.0, 255.0, out=self._frame)

        # 3. Project Twinkling 3D Sky Stars at dusk/night
        if atmo.star_alpha > 0.04:
            st_cz = self._star_dirs @ fwd
            vis_st = st_cz > 0.22
            if np.any(vis_st):
                dirs_v = self._star_dirs[vis_st]
                st_cz_v = st_cz[vis_st]
                st_sx = ((dirs_v @ right) / st_cz_v * fov_x + half_w).astype(np.int32)
                st_sy = (-(dirs_v @ up) / st_cz_v * fov_y + half_h).astype(np.int32)
                in_b = (st_sx >= 0) & (st_sx < width) & (st_sy >= 0) & (st_sy < int(height * 0.68))
                if np.any(in_b):
                    twinkle = 0.72 + 0.28 * np.sin(time_s * 2.8 + self._star_phase[vis_st][in_b])
                    bright = (self._star_bright[vis_st][in_b] * twinkle * atmo.star_alpha)[:, None]
                    star_col = bright * np.array([[0.88, 0.94, 1.0]], dtype=np.float32)
                    self._frame[st_sy[in_b], st_sx[in_b]] = np.maximum(
                        self._frame[st_sy[in_b], st_sx[in_b]],
                        star_col,
                    )

        self._zbuf.fill(np.inf)

        if len(tris_v) == 0:
            self.last_drawn_tris = 0
            return self._frame.astype(np.uint8)

        # 4. Vectorized World -> Camera Transform + Multi-Stage Culling
        rel = tris_v - cam_pos[None, None, :]
        cz = np.einsum("ijk,k->ij", rel, fwd)

        # Stage A: Near & Far distance cull
        valid = np.all(cz > 0.35, axis=1) & (cz.mean(axis=1) < max_draw_dist)
        if not np.any(valid):
            self.last_drawn_tris = 0
            return self._frame.astype(np.uint8)

        tv = tris_v[valid]
        tc = tris_c[valid]
        te = tris_em[valid]
        rel = rel[valid]
        cz = cz[valid]

        # Stage B: Backface culling in world space (keeps front-facing triangles!)
        e1 = tv[:, 1] - tv[:, 0]
        e2 = tv[:, 2] - tv[:, 0]
        normals = np.cross(e1, e2)
        n_len = np.linalg.norm(normals, axis=1, keepdims=True)
        valid_n = n_len[:, 0] > 1e-5
        if not np.any(valid_n):
            self.last_drawn_tris = 0
            return self._frame.astype(np.uint8)
        tv, tc, te, rel, cz, normals, n_len = (
            tv[valid_n], tc[valid_n], te[valid_n], rel[valid_n], cz[valid_n], normals[valid_n], n_len[valid_n]
        )
        normals /= n_len

        # View ray from camera to triangle vertex 0
        view_dot = np.sum(normals * rel[:, 0, :], axis=1)
        front_mask = view_dot < 0.08
        if not np.any(front_mask):
            self.last_drawn_tris = 0
            return self._frame.astype(np.uint8)

        tv, tc, te, rel, cz, normals = (
            tv[front_mask], tc[front_mask], te[front_mask], rel[front_mask], cz[front_mask], normals[front_mask]
        )

        # Project remaining front-facing vertices
        cx = np.einsum("ijk,k->ij", rel, right)
        cy = np.einsum("ijk,k->ij", rel, up)
        inv_cz = 1.0 / cz
        sx = (cx * inv_cz) * fov_x + half_w
        sy = -(cy * inv_cz) * fov_y + half_h

        # Stage C: Screen-space frustum & sub-pixel area cull
        min_xs = np.floor(sx.min(axis=1)).astype(np.int32)
        max_xs = np.ceil(sx.max(axis=1)).astype(np.int32)
        min_ys = np.floor(sy.min(axis=1)).astype(np.int32)
        max_ys = np.ceil(sy.max(axis=1)).astype(np.int32)

        x0, x1, x2 = sx[:, 0], sx[:, 1], sx[:, 2]
        y0, y1, y2 = sy[:, 0], sy[:, 1], sy[:, 2]
        denoms = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)

        on_screen = (
            (max_xs >= 0) & (min_xs < width) &
            (max_ys >= 0) & (min_ys < height) &
            (np.abs(denoms) > 0.35)
        )
        if not np.any(on_screen):
            self.last_drawn_tris = 0
            return self._frame.astype(np.uint8)

        tv = tv[on_screen]
        tc = tc[on_screen]
        te = te[on_screen]
        normals = normals[on_screen]
        sx = sx[on_screen]
        sy = sy[on_screen]
        cz = cz[on_screen]
        denoms = denoms[on_screen]
        min_xs = np.clip(min_xs[on_screen], 0, width - 1)
        max_xs = np.clip(max_xs[on_screen], 0, width - 1)
        min_ys = np.clip(min_ys[on_screen], 0, height - 1)
        max_ys = np.clip(max_ys[on_screen], 0, height - 1)

        # 5. Vectorized Flat Shading + Soft Sky Bounce + Dynamic Point Lights + Distance Haze
        ndotl = np.maximum(0.0, normals @ atmo.sun_dir)[:, None]
        rim_fill = np.maximum(0.0, -(normals @ fwd))[:, None] * (0.20 * (1.0 - 0.55 * atmo.night_amount))
        fill_up = np.maximum(0.0, normals[:, 1])[:, None] * 0.16
        light = atmo.ambient[None, :] + fill_up + rim_fill + atmo.sun_color[None, :] * (0.76 * ndotl)

        if point_lights:
            centers = tv.mean(axis=1)
            for pl in point_lights:
                intensity = (1.0 - pl.night_factor) + pl.night_factor * (0.35 + 0.95 * atmo.night_amount)
                if intensity <= 0.04:
                    continue
                if pl.flicker > 0.0:
                    intensity *= 1.0 + pl.flicker * math.sin(time_s * 10.5 + pl.phase)
                lpos = np.array([pl.x, pl.y, pl.z], dtype=np.float32)
                to_l = lpos[None, :] - centers
                d2 = np.sum(to_l * to_l, axis=1)
                rad2 = pl.radius * pl.radius
                near_l = d2 < rad2
                if np.any(near_l):
                    d = np.sqrt(d2[near_l])[:, None] + 1e-4
                    atten = np.clip(1.0 - d / pl.radius, 0.0, 1.0) ** 1.65
                    p_ndotl = np.maximum(0.22, np.sum(normals[near_l] * (to_l[near_l] / d), axis=1, keepdims=True))
                    lcol = np.array(pl.color, dtype=np.float32)[None, :] * intensity
                    light[near_l] += lcol * atten * p_ndotl

        em = te[:, None]
        shaded = np.clip(tc * (light * (1.0 - em) + em * 1.15), 0.0, 255.0)

        avg_z = cz.mean(axis=1)
        fog_t = np.clip((avg_z - 12.5) / (max_draw_dist - 12.0), 0.0, 0.62)[:, None] * (1.0 - em * 0.75)
        shaded = shaded * (1.0 - fog_t) + atmo.fog_color[None, :] * fog_t

        # Sort front-to-back so near geometry writes Z first
        order = np.argsort(avg_z)
        self.last_drawn_tris = len(order)

        # Pre-extract arrays to Python/NumPy local refs for tight loop speed
        px_row = self._px_row
        py_col = self._py_col
        zbuf = self._zbuf
        frame = self._frame
        inv_denoms = 1.0 / denoms

        for idx in order:
            mnx = int(min_xs[idx])
            mxx = int(max_xs[idx])
            mny = int(min_ys[idx])
            mxy = int(max_ys[idx])
            if mnx > mxx or mny > mxy:
                continue

            tx0 = float(sx[idx, 0])
            tx1 = float(sx[idx, 1])
            tx2 = float(sx[idx, 2])
            ty0 = float(sy[idx, 0])
            ty1 = float(sy[idx, 1])
            ty2 = float(sy[idx, 2])
            tz0 = float(cz[idx, 0])
            tz1 = float(cz[idx, 1])
            tz2 = float(cz[idx, 2])
            inv_d = float(inv_denoms[idx])

            gx = px_row[mnx : mxx + 1][None, :]
            gy = py_col[mny : mxy + 1][:, None]

            w0 = ((ty1 - ty2) * (gx - tx2) + (tx2 - tx1) * (gy - ty2)) * inv_d
            w1 = ((ty2 - ty0) * (gx - tx2) + (tx0 - tx2) * (gy - ty2)) * inv_d
            w2 = 1.0 - w0 - w1

            inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
            if not np.any(inside):
                continue

            z_interp = w0 * tz0 + w1 * tz1 + w2 * tz2
            sub_z = zbuf[mny : mxy + 1, mnx : mxx + 1]
            closer = inside & (z_interp < sub_z)
            if np.any(closer):
                sub_z[closer] = z_interp[closer]
                frame[mny : mxy + 1, mnx : mxx + 1][closer] = shaded[idx]

        return np.clip(frame, 0.0, 255.0).astype(np.uint8)
