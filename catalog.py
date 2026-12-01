"""Field Catalog & 3D Virtual Taxidermy Trophy Viewer for mesa-adventure.

Renders any caught (or undiscovered silhouette) fish specimen live in 3D mounted on
a carved wooden lodge plaque using the same 2x2 Unicode quadrant TrueColor rasterizer.
"""
from __future__ import annotations

import math

import numpy as np

from fishing import FISH_CATALOG, FishSpecies, build_fish_mesh, fishing_stats_for_level
from professions import RARITY_LABELS, RARITY_RGB, PlayerProfile
from rasterizer import Atmosphere, Rasterizer
from world import BIOME_DISPLAY_NAMES, MeshBuilder, PointLight


class CatalogViewer:
    """Interactive state and live 3D virtual taxidermy renderer for the Field Catalog."""

    def __init__(self) -> None:
        self.open: bool = False
        self.selected_idx: int = 0
        self.show_shiny_variant: bool = True  # automatically shows shiny mount when unlocked
        self.spin_angle: float = 0.0
        self.manual_yaw_offset: float = 0.0

    @property
    def selected_species(self) -> FishSpecies:
        return FISH_CATALOG[self.selected_idx % len(FISH_CATALOG)]

    def move_selection(self, delta: int) -> None:
        self.selected_idx = (self.selected_idx + delta) % len(FISH_CATALOG)
        self.manual_yaw_offset = 0.0

    def toggle_shiny_display(self) -> None:
        self.show_shiny_variant = not self.show_shiny_variant

    def update(self, dt: float, manual_spin: float = 0.0) -> None:
        self.spin_angle += dt * 0.55
        if manual_spin != 0.0:
            self.manual_yaw_offset += manual_spin * 2.1 * dt

    def _build_trophy_scene(
        self,
        species: FishSpecies,
        discovered: bool,
        display_shiny: bool,
        time_s: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        mb = MeshBuilder()

        # Gentle showcase oscillation around front view + user manual orbit
        yaw = math.sin(self.spin_angle) * 0.42 + self.manual_yaw_offset

        # Carved wooden virtual-taxidermy wall plaque (shifted slightly right so left sidebar doesn't cover it!)
        px, py, pz = 0.65, 0.20, 0.0
        c, s = math.cos(yaw), math.sin(yaw)

        def loc(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
            return (px + lx * c + lz * s, py + ly, pz - lx * s + lz * c)

        # Outer dark walnut bevel + warm cedar face
        trim_col = (218, 172, 64) if display_shiny else (96, 58, 36)
        face_col = (146, 94, 54) if discovered else (54, 58, 72)
        mb.add_box(*loc(0.0, 0.0, -0.32), 2.75, 1.56, 0.14, trim_col, yaw=yaw, emissive=0.25 if display_shiny else 0.0)
        mb.add_box(*loc(0.0, 0.0, -0.22), 2.45, 1.30, 0.14, face_col, yaw=yaw)

        # Brass mounting peg & lower brass nameplate bar on the plaque
        mb.add_box(*loc(0.0, 0.0, -0.06), 0.24, 0.20, 0.26, (186, 154, 72), yaw=yaw)
        plate_col = (242, 206, 92) if discovered else (88, 96, 114)
        mb.add_box(*loc(0.0, -0.48, -0.13), 1.15, 0.18, 0.06, plate_col, yaw=yaw, emissive=0.25 if display_shiny else 0.0)

        # Mounted 3D blocky fish specimen sitting cleanly in front of the plaque!
        fx, fy, fz = loc(0.0, 0.06, 0.22)
        fish_scale = 1.05 if species.body_shape != "titan" else 0.90
        build_fish_mesh(
            mb,
            species,
            fx,
            fy,
            fz,
            scale=fish_scale,
            yaw=yaw,
            pitch=0.06 * math.sin(time_s * 1.8),
            is_shiny=display_shiny,
            time_s=time_s,
            silhouette=not discovered,
        )

        # Orbiting prismatic sparkle cubes for Shiny virtual-taxidermy mounts!
        if discovered and display_shiny:
            for i in range(6):
                ang = time_s * 2.4 + i * (math.pi / 3.0)
                sx, sy, sz = loc(
                    math.cos(ang) * 1.18,
                    0.08 + math.sin(ang * 1.5) * 0.56,
                    0.35 + 0.22 * math.sin(ang),
                )
                mb.add_box(
                    sx,
                    sy,
                    sz,
                    0.10,
                    0.10,
                    0.10,
                    (255, 232, 96) if i % 2 == 0 else (112, 246, 255),
                    emissive=1.0,
                )

        return mb.build()

    def render_rgb(
        self,
        rasterizer: Rasterizer,
        profile: PlayerProfile,
        cols: int,
        rows: int,
        quadrant_mode: bool,
        time_s: float,
    ) -> np.ndarray:
        """Render the 3D virtual taxidermy showcase into an RGB pixel buffer."""
        sub_w = cols * 2 if quadrant_mode else cols
        sub_h = rows * 2
        aspect = 1.75 if quadrant_mode else 1.0

        sp = self.selected_species
        rec = profile.get_record(sp.id)
        discovered = rec.discovered
        display_shiny = discovered and rec.has_shiny and self.show_shiny_variant

        tv, tc, te = self._build_trophy_scene(sp, discovered, display_shiny, time_s)

        # Warm cabin-lodge studio lighting tailored to showcase 3D fish colors crisply
        atmo = Atmosphere(
            zenith=np.array([14.0, 18.0, 30.0], dtype=np.float32),
            mid_sky=np.array([22.0, 26.0, 42.0], dtype=np.float32),
            horizon=np.array([34.0, 28.0, 38.0], dtype=np.float32),
            sun_dir=np.array([0.42, 0.58, 0.70], dtype=np.float32),
            sun_color=np.array([1.12, 1.06, 0.98], dtype=np.float32),
            sun_disc_rgb=np.array([255.0, 240.0, 200.0], dtype=np.float32),
            sun_glow_rgb=np.array([255.0, 180.0, 100.0], dtype=np.float32),
            ambient=np.array([0.38, 0.38, 0.44], dtype=np.float32),
            fog_color=np.array([20.0, 24.0, 36.0], dtype=np.float32),
            star_alpha=0.0,
            night_amount=0.25,
            phase_name="LODGE",
        )

        # Warm spotlight illuminating the wooden plaque
        lights = [PointLight(0.8, 1.6, 2.4, (0.85, 0.76, 0.62), radius=8.0, night_factor=0.0)]
        cam_pos = np.array([0.0, 0.35, 3.65], dtype=np.float32)
        look_at = np.array([0.0, 0.15, 0.0], dtype=np.float32)

        return rasterizer.render(
            tris_v=tv,
            tris_c=tc,
            tris_em=te,
            cam_pos=cam_pos,
            look_at=look_at,
            fov_scale=0.82,
            atmo=atmo,
            point_lights=lights,
            width=sub_w,
            height=sub_h,
            time_s=time_s,
            cell_aspect=aspect,
            max_draw_dist=20.0,
        )

    def format_overlay(self, profile: PlayerProfile, cols: int, total_rows: int) -> str:
        """Build crisp monospace ANSI HUD overlays for the species list, skill bar, and specimen plaque card."""
        prof = profile.get_profession("fishing")
        stats = fishing_stats_for_level(prof.level)
        sp = self.selected_species
        rec = profile.get_record(sp.id)

        discovered_total = sum(1 for f in FISH_CATALOG if profile.get_record(f.id).discovered)
        shiny_total = sum(1 for f in FISH_CATALOG if profile.get_record(f.id).has_shiny)

        # XP progress bar
        xp_frac = min(1.0, prof.xp / max(1, prof.next_level_xp))
        xp_fill = int(round(xp_frac * 10))
        xp_bar = "#" * xp_fill + "-" * (10 - xp_fill)

        top_text = (
            f" FIELD CATALOG & VIRTUAL TAXIDERMY | FISHING LV.{prof.level} [{xp_bar}] "
            f"{prof.xp}/{prof.next_level_xp} XP | SPECIES: {discovered_total}/{len(FISH_CATALOG)} "
            f"| SHINIES: {shiny_total}/{len(FISH_CATALOG)} | SHINY ODDS: {stats['shiny_chance']*100:.1f}%"
        )
        out = [f"\x1b[1;1H\x1b[48;2;16;20;30m\x1b[38;2;246;216;138m{top_text[:cols]:<{cols}}\x1b[0m"]

        # Left sidebar species list
        side_w = min(34, max(24, cols // 4))
        list_r = 3
        out.append(
            f"\x1b[{list_r};2H\x1b[48;2;18;22;34m\x1b[38;2;232;196;112m"
            f"{' SPECIMEN ROSTER':<{side_w}}\x1b[0m"
        )
        cur_r = list_r + 1
        last_biome = ""
        for idx, item in enumerate(FISH_CATALOG):
            if cur_r >= total_rows - 6:
                break
            if item.biome != last_biome:
                last_biome = item.biome
                hdr = f" -- {BIOME_DISPLAY_NAMES[item.biome]} --"
                out.append(
                    f"\x1b[{cur_r};2H\x1b[48;2;18;22;34m\x1b[38;2;124;142;172m"
                    f"{hdr[:side_w]:<{side_w}}\x1b[0m"
                )
                cur_r += 1
                if cur_r >= total_rows - 6:
                    break

            r_item = profile.get_record(item.id)
            if r_item.has_shiny:
                mark = "*"
            elif r_item.discovered:
                mark = "+"
            else:
                mark = "."
            name_txt = item.name if r_item.discovered else "???"
            prefix = ">" if idx == self.selected_idx else " "
            line = f"{prefix}[{mark}] {name_txt}"

            if idx == self.selected_idx:
                bg_s = "\x1b[48;2;46;58;84m"
                fg_rgb = (255, 240, 178) if r_item.has_shiny else (246, 248, 255)
            else:
                bg_s = "\x1b[48;2;18;22;34m"
                fg_rgb = RARITY_RGB[item.rarity] if r_item.discovered else (102, 114, 134)

            out.append(
                f"\x1b[{cur_r};2H{bg_s}\x1b[38;2;{fg_rgb[0]};{fg_rgb[1]};{fg_rgb[2]}m"
                f"{line[:side_w]:<{side_w}}\x1b[0m"
            )
            cur_r += 1

        # Bottom-right Specimen Info Plaque Card
        card_c = side_w + 4
        card_w = max(30, cols - card_c - 1)
        card_r = max(4, total_rows - 5)

        rar_rgb = RARITY_RGB[sp.rarity]
        pref_str = "/".join(sp.preferred_phases) if sp.preferred_phases else "ANY TIME"
        if rec.discovered:
            shiny_tag = (
                " [*SHINY MOUNT*]"
                if (rec.has_shiny and self.show_shiny_variant)
                else (" [SHINY UNLOCKED - Tab]" if rec.has_shiny else "")
            )
            l1 = f" {sp.name}{shiny_tag}"
            l2 = (
                f" {RARITY_LABELS[sp.rarity]} | {BIOME_DISPLAY_NAMES[sp.biome]} | "
                f"ACTIVE: {pref_str} | CAUGHT: {rec.count} (SHINY: {rec.shiny_count}) | BEST: {rec.best_cm:.1f} cm"
            )
            l3 = f" \"{sp.lore}\""
        else:
            l1 = " ??? (Undiscovered Specimen)"
            l2 = f" {RARITY_LABELS[sp.rarity]} | HABITAT: {BIOME_DISPLAY_NAMES[sp.biome]} | ACTIVE: {pref_str}"
            l3 = " Cast your line [F] in this zone's waters to discover and mount this specimen."

        out.append(
            f"\x1b[{card_r};{card_c}H\x1b[48;2;20;24;36m"
            f"\x1b[38;2;{rar_rgb[0]};{rar_rgb[1]};{rar_rgb[2]}m{l1[:card_w]:<{card_w}}\x1b[0m"
        )
        out.append(
            f"\x1b[{card_r + 1};{card_c}H\x1b[48;2;20;24;36m"
            f"\x1b[38;2;206;218;236m{l2[:card_w]:<{card_w}}\x1b[0m"
        )
        out.append(
            f"\x1b[{card_r + 2};{card_c}H\x1b[48;2;20;24;36m"
            f"\x1b[38;2;164;178;200m{l3[:card_w]:<{card_w}}\x1b[0m"
        )

        bot_text = (
            " [Up/Down or W/S] Browse Specimen  [Left/Right] Spin 3D Mount  "
            "[Tab] Toggle Shiny/Normal  [P] Save Trophy PNG  [C / Esc] Return to World"
        )
        out.append(
            f"\x1b[{total_rows};1H\x1b[48;2;16;20;30m\x1b[38;2;176;186;204m{bot_text[:cols]:<{cols}}\x1b[0m"
        )
        return "".join(out)
