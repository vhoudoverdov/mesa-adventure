"""mesa-adventure: A blocky 24-bit TrueColor 3D terminal exploration sandbox.

Usage examples:
    mesa-adventure                                      # launch at Red-Rock Mesa sunset
    mesa-adventure --biome valley --time 11.5           # start in Emerald Valley at noon
    mesa-adventure --biome mesa --time 22.0             # explore the Mesa Campfire at night
    mesa-adventure --camera isometric                   # classic ls3d-style isometric orbit
    mesa-adventure --headless --snapshot mesa.png       # export a crisp PNG without TUI
"""
from __future__ import annotations

import argparse
import datetime
import math
import time
from pathlib import Path

import numpy as np

from catalog import CatalogViewer
from fishing import FISH_CATALOG, FishingSession, find_cast_target
from input_handler import InputHandler
from player import Camera, Player
from professions import PlayerProfile
from rasterizer import Rasterizer, compute_atmosphere
from renderer import TerminalScreen, compose_terminal_frame, save_png, terminal_size
from save_data import DEFAULT_SAVE_PATH, load_profile, save_profile
from world import BIOME_DISPLAY_NAMES, FAST_TRAVEL_SPOTS, World, dominant_biome


HELP_LINES = [
    "MESA-ADVENTURE - Blocky 3D Exploration & Fishing Sandbox",
    "",
    "  W / A / S / D        Walk / roam relative to camera",
    "  Shift                Sprint",
    "  Space                Jump (or Reel In when a fish bites!)",
    "  F                    Cast fishing line near water / Reel in",
    "  C                    Open Catch Book (3D fish journal)",
    "  Left / Right (Q/E)   Smoothly orbit camera yaw (or spin 3D preview)",
    "  Up / Down            Tilt camera elevation (or browse Catch Book)",
    "  + / -                Zoom camera in / out",
    "  V                    Cycle camera (3rd-Person / 1st-Person / Isometric)",
    "  1 / 2 / 3            Fast-travel: Mesa / Emerald Valley / Alpine Snow",
    "  N                    Cycle time of day (Dawn / Noon / Sunset / Night)",
    "  T                    Cycle clock speed (Live / Fast / Paused)",
    "  G                    Toggle glyph engine (2x2 Quadrant / Half-Block)",
    "  P                    Save crisp PNG screenshot",
    "  H / ?                Toggle HUD / Help overlay",
    "  Esc                  Close overlay or quit cleanly",
]

TIME_PRESETS = [
    (6.8, "Golden Dawn"),
    (11.8, "High Noon"),
    (17.5, "Mesa Sunset"),
    (22.2, "Starlit Night"),
]

TIME_SPEEDS = [
    (0.08, "LIVE"),     # ~5 minutes per full 24h cycle
    (0.75, "FAST"),     # brisk ~32 seconds per full cycle
    (0.0, "PAUSED"),
]


def _compass_label(cam_yaw: float) -> str:
    """Convert camera look yaw into an 8-point compass direction (N = -z)."""
    deg = (-math.degrees(cam_yaw)) % 360.0
    dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return dirs[int((deg + 22.5) // 45) % 8]


def _format_clock(hour_f: float) -> str:
    h = int(hour_f) % 24
    m = int((hour_f - int(hour_f)) * 60.0) % 60
    return f"{h:02d}:{m:02d}"


class MesaAdventureGame:
    """Core state machine and frame assembly for mesa-adventure."""

    def __init__(self, args: argparse.Namespace) -> None:
        self.world = World()
        self.save_path: Path | None = None if getattr(args, "no_save", False) else DEFAULT_SAVE_PATH
        self.profile: PlayerProfile = load_profile(self.save_path)
        self.profile.get_profession("fishing")

        self.player = Player(start_biome=args.biome)
        spot = FAST_TRAVEL_SPOTS.get(args.biome, FAST_TRAVEL_SPOTS["mesa"])
        self.player.teleport(spot.x, spot.z, spot.facing_yaw, self.world)

        self.camera = Camera(yaw=spot.cam_yaw, mode=args.camera)
        self.camera.snap_to(self.player, yaw=spot.cam_yaw)

        self.rasterizer = Rasterizer()
        self.fishing = FishingSession()
        self.catalog = CatalogViewer()
        self.catalog.open = bool(getattr(args, "catalog", False))

        self.time_of_day: float = float(args.time) % 24.0
        self.time_speed_idx: int = 0
        self.quadrant_mode: bool = not bool(args.halfblock)
        self.show_hud: bool = True
        self.show_help: bool = False

        self.toast: str = ""
        self.toast_until: float = 0.0
        self.elapsed: float = 0.0
        self.fps_ema: float = 30.0
        self.last_rgb: np.ndarray | None = None
        self._near_water_hint: bool = False

    @property
    def discovered(self) -> set[str]:
        return self.profile.discovered_landmarks

    def persist(self) -> None:
        save_profile(self.profile, self.save_path)

    def set_toast(self, msg: str, duration: float = 2.8) -> None:
        self.toast = msg
        self.toast_until = self.elapsed + duration

    def fast_travel(self, biome_key: str) -> None:
        self.fishing.cancel()
        spot = FAST_TRAVEL_SPOTS[biome_key]
        self.player.teleport(spot.x, spot.z, spot.facing_yaw, self.world)
        self.camera.snap_to(self.player, yaw=spot.cam_yaw)
        self.set_toast(f"Fast-traveled to {spot.label}")

    def _check_landmarks(self) -> None:
        px, pz = self.player.x, self.player.z
        for lm in self.world.landmarks:
            if lm.id in self.profile.discovered_landmarks:
                continue
            dx = px - lm.x
            dz = pz - lm.z
            if dx * dx + dz * dz <= lm.radius * lm.radius:
                self.profile.discovered_landmarks.add(lm.id)
                self.persist()
                self.set_toast(
                    f"* Discovered: {lm.name} ({len(self.profile.discovered_landmarks)}/{len(self.world.landmarks)})",
                    3.4,
                )

    def _handle_fish_button(self) -> None:
        if not self.fishing.is_active:
            atmo = compute_atmosphere(self.time_of_day)
            ok, msg = self.fishing.try_cast(
                self.player.x,
                self.player.z,
                self.player.facing_yaw,
                self.world,
                atmo.phase_name,
                self.profile,
            )
            if ok:
                self.player.facing_yaw = self.fishing.cast_yaw
                self.player.vx = 0.0
                self.player.vz = 0.0
            self.set_toast(msg, 2.4)
        else:
            msg, res = self.fishing.attempt_reel(self.profile)
            if res is not None:
                self.persist()
                self.set_toast(msg, 4.2)
            elif msg:
                self.set_toast(msg, 2.2)

    def _gather_scene_triangles(self, cam_pos: np.ndarray, max_dist: float = 35.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Collect local terrain + nearby static props + dynamic props + explorer + fishing visuals."""
        tv_list: list[np.ndarray] = []
        tc_list: list[np.ndarray] = []
        te_list: list[np.ndarray] = []

        # 1. Local radial-LOD terrain centered around player
        ter_v, ter_c, ter_e = self.world.get_local_terrain(self.player.x, self.player.z)
        if len(ter_v):
            tv_list.append(ter_v)
            tc_list.append(ter_c)
            te_list.append(ter_e)

        # 2. Distance-culled static props
        if len(self.world.static_v):
            diff = self.world.static_centers - cam_pos[None, :]
            d2 = np.sum(diff * diff, axis=1)
            near = d2 < (max_dist * max_dist)
            if np.any(near):
                tv_list.append(self.world.static_v[near])
                tc_list.append(self.world.static_c[near])
                te_list.append(self.world.static_em[near])

        # 3. Animated campfires & clouds
        dyn_v, dyn_c, dyn_e = self.world.build_dynamic_props(self.elapsed)
        if len(dyn_v):
            tv_list.append(dyn_v)
            tc_list.append(dyn_c)
            te_list.append(dyn_e)

        # 4. Explorer mesh (hidden in First-Person mode)
        if self.camera.mode != "first_person":
            pl_v, pl_c, pl_e = self.player.build_mesh()
            if len(pl_v):
                tv_list.append(pl_v)
                tc_list.append(pl_c)
                te_list.append(pl_e)

        # 5. Active 3D fishing rod, bobber, splash, and leaping caught fish
        if self.fishing.is_active:
            fv, fc, fe = self.fishing.build_3d_mesh(self.player.x, self.player.y, self.player.z, self.elapsed)
            if len(fv):
                tv_list.append(fv)
                tc_list.append(fc)
                te_list.append(fe)

        if not tv_list:
            return (
                np.zeros((0, 3, 3), dtype=np.float32),
                np.zeros((0, 3), dtype=np.float32),
                np.zeros((0,), dtype=np.float32),
            )
        return (
            np.concatenate(tv_list, axis=0),
            np.concatenate(tc_list, axis=0),
            np.concatenate(te_list, axis=0),
        )

    def render_rgb(self, cols: int, rows: int) -> np.ndarray:
        """Render either the live 3D Catch Book or the 3D overworld."""
        if self.catalog.open:
            rgb = self.catalog.render_rgb(
                self.rasterizer,
                self.profile,
                cols,
                rows,
                self.quadrant_mode,
                self.elapsed,
            )
            self.last_rgb = rgb
            return rgb

        if self.quadrant_mode:
            sub_w = cols * 2
            sub_h = rows * 2
            aspect = 1.75
        else:
            sub_w = cols
            sub_h = rows * 2
            aspect = 1.0

        cam_pos, look_at, fov_scale = self.camera.get_view(self.world)
        atmo = compute_atmosphere(self.time_of_day)
        tris_v, tris_c, tris_em = self._gather_scene_triangles(cam_pos, max_dist=35.0)

        rgb = self.rasterizer.render(
            tris_v=tris_v,
            tris_c=tris_c,
            tris_em=tris_em,
            cam_pos=cam_pos,
            look_at=look_at,
            fov_scale=fov_scale,
            atmo=atmo,
            point_lights=self.world.point_lights,
            width=sub_w,
            height=sub_h,
            time_s=self.elapsed,
            cell_aspect=aspect,
            max_draw_dist=35.0,
        )
        self.last_rgb = rgb
        return rgb

    def _format_hud(self, cols: int, total_rows: int) -> str:
        if self.catalog.open:
            return self.catalog.format_overlay(self.profile, cols, total_rows)

        atmo = compute_atmosphere(self.time_of_day)
        biome = BIOME_DISPLAY_NAMES[dominant_biome(self.player.x, self.player.z)]
        hdg = _compass_label(self.camera.yaw)
        clk = _format_clock(self.time_of_day)
        spd_lbl = TIME_SPEEDS[self.time_speed_idx][1]
        glyph_tag = "2x2 QUAD" if self.quadrant_mode else "HALF-BLK"

        fish_prof = self.profile.get_profession("fishing")
        fish_found = sum(1 for f in FISH_CATALOG if self.profile.get_record(f.id).discovered)

        top_text = (
            f" mesa-adventure | {biome} | {clk} {atmo.phase_name} ({spd_lbl}) "
            f"| POS: ({self.player.x:+.0f},{self.player.z:+.0f}) {hdg} "
            f"| FISH LV.{fish_prof.level} ({fish_found}/{len(FISH_CATALOG)}) "
            f"| LANDMARKS {len(self.discovered)}/{len(self.world.landmarks)} "
            f"| {self.fps_ema:4.1f} FPS [{glyph_tag}]"
        )
        top_bar = f"\x1b[1;1H\x1b[48;2;16;20;30m\x1b[38;2;236;228;214m{top_text[:cols]:<{cols}}\x1b[0m"

        bot_text = (
            " [WASD] Move  [Space] Jump/Reel  [F] Fish  [C] Catch Book  [Left/Right] Orbit  "
            "[V] Cam  [1-3] Biome  [N/T] Sky  [P] Snap  [?] Help  [Esc] Quit"
        )
        bot_bar = f"\x1b[{total_rows};1H\x1b[48;2;16;20;30m\x1b[38;2;176;186;204m{bot_text[:cols]:<{cols}}\x1b[0m"

        out = top_bar + bot_bar

        # Fishing active prompt takes visual priority near top center
        fish_prompt = self.fishing.hud_prompt()
        if fish_prompt is not None:
            msg, (fr, fg_c, fb) = fish_prompt
            banner = f"  {msg}  "
            bx = max(1, (cols - len(banner)) // 2)
            out += f"\x1b[3;{bx}H\x1b[48;2;22;30;48m\x1b[38;2;{fr};{fg_c};{fb}m{banner[:cols]}\x1b[0m"
        elif self.toast and self.elapsed < self.toast_until:
            banner = f"  {self.toast}  "
            bx = max(1, (cols - len(banner)) // 2)
            out += f"\x1b[3;{bx}H\x1b[48;2;36;28;44m\x1b[38;2;255;216;120m{banner[:cols]}\x1b[0m"
        elif self._near_water_hint and not self.show_help:
            hint = " [F] Cast Fishing Line "
            hx = max(1, cols - len(hint) - 1)
            out += f"\x1b[{total_rows - 2};{hx}H\x1b[48;2;20;36;52m\x1b[38;2;146;228;252m{hint}\x1b[0m"

        if self.show_help:
            box_w = min(cols - 4, max(len(line) for line in HELP_LINES) + 4)
            start_r = max(3, (total_rows - len(HELP_LINES) - 2) // 2)
            start_c = max(2, (cols - box_w) // 2)
            top_b = "+" + "-" * (box_w - 2) + "+"
            out += f"\x1b[{start_r};{start_c}H\x1b[48;2;18;22;34m\x1b[38;2;242;186;104m{top_b}\x1b[0m"
            for i, line in enumerate(HELP_LINES):
                padded = f"| {line[: box_w - 4]:<{box_w - 4}} |"
                out += f"\x1b[{start_r + 1 + i};{start_c}H\x1b[48;2;18;22;34m\x1b[38;2;226;232;242m{padded}\x1b[0m"
            out += f"\x1b[{start_r + 1 + len(HELP_LINES)};{start_c}H\x1b[48;2;18;22;34m\x1b[38;2;242;186;104m{top_b}\x1b[0m"

        return out

    def run_interactive(self) -> int:
        with TerminalScreen() as screen, InputHandler() as inp:
            prev_t = time.perf_counter()
            while True:
                now = time.perf_counter()
                dt = max(1e-4, min(0.08, now - prev_t))
                prev_t = now
                self.elapsed += dt

                st = inp.poll()
                for act in st.actions:
                    if act == "QUIT":
                        if self.catalog.open:
                            self.catalog.open = False
                            screen.write("\x1b[2J")
                            continue
                        if self.show_help:
                            self.show_help = False
                            continue
                        self.persist()
                        return 0
                    elif act == "TOGGLE_CATALOG":
                        self.fishing.cancel()
                        self.show_help = False
                        self.catalog.open = not self.catalog.open
                        screen.write("\x1b[2J")
                    elif self.catalog.open:
                        if act == "NAV_UP":
                            self.catalog.move_selection(-1)
                        elif act == "NAV_DOWN":
                            self.catalog.move_selection(1)
                        elif act == "TAB":
                            self.catalog.toggle_shiny_display()
                        elif act == "SNAPSHOT" and self.last_rgb is not None:
                            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
                            save_png(f"mesa-catch-{stamp}.png", self.last_rgb, self.quadrant_mode)
                    else:
                        if act == "FISH":
                            self._handle_fish_button()
                        elif act == "CYCLE_CAM":
                            lbl = self.camera.cycle_mode()
                            self.set_toast(f"Camera: {lbl}")
                        elif act == "BIOME_1":
                            self.fast_travel("mesa")
                        elif act == "BIOME_2":
                            self.fast_travel("valley")
                        elif act == "BIOME_3":
                            self.fast_travel("alpine")
                        elif act == "NEXT_TIME":
                            next_idx = 0
                            for idx, (hr, _) in enumerate(TIME_PRESETS):
                                if hr > self.time_of_day + 0.4:
                                    next_idx = idx
                                    break
                            self.time_of_day, lbl = TIME_PRESETS[next_idx]
                            self.set_toast(f"Sky: {lbl} ({_format_clock(self.time_of_day)})")
                        elif act == "TOGGLE_TIME_SPEED":
                            self.time_speed_idx = (self.time_speed_idx + 1) % len(TIME_SPEEDS)
                            self.set_toast(f"Day/Night Cycle: {TIME_SPEEDS[self.time_speed_idx][1]}")
                        elif act == "TOGGLE_QUADRANT":
                            self.quadrant_mode = not self.quadrant_mode
                            self.set_toast("Glyph Engine: 2x2 Quadrant" if self.quadrant_mode else "Glyph Engine: Half-Block")
                        elif act == "TOGGLE_HUD":
                            self.show_hud = not self.show_hud
                            screen.write("\x1b[2J")
                        elif act == "TOGGLE_HELP":
                            self.show_help = not self.show_help
                        elif act == "ZOOM_IN":
                            self.camera.adjust_zoom(1.12)
                        elif act == "ZOOM_OUT":
                            self.camera.adjust_zoom(1.0 / 1.12)
                        elif act == "SNAPSHOT" and self.last_rgb is not None:
                            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
                            out_p = save_png(f"mesa-adventure-{stamp}.png", self.last_rgb, self.quadrant_mode)
                            self.set_toast(f"Saved snapshot: {out_p.name}")

                if self.catalog.open:
                    self.catalog.update(dt, manual_spin=st.orbit_yaw)
                else:
                    # Advance day/night clock
                    time_rate = TIME_SPEEDS[self.time_speed_idx][0]
                    if time_rate > 0.0:
                        self.time_of_day = (self.time_of_day + dt * time_rate) % 24.0

                    if not self.show_help:
                        # Pressing Space during a fish bite reels in instead of jumping!
                        jump_for_player = st.jump_pressed
                        if self.fishing.state == FishingSession.BITE and st.jump_pressed:
                            self._handle_fish_button()
                            jump_for_player = False

                        # Walking cancels active waiting line smoothly
                        if self.fishing.state in (FishingSession.WAITING, FishingSession.BITE) and (
                            abs(st.move_fwd) > 0.1 or abs(st.move_right) > 0.1
                        ):
                            self.fishing.cancel()

                        fish_msg = self.fishing.update(dt)
                        if fish_msg:
                            self.set_toast(fish_msg, 2.8)

                        if st.orbit_yaw != 0.0 or st.orbit_pitch != 0.0:
                            self.camera.orbit(st.orbit_yaw * 1.9 * dt, st.orbit_pitch * 1.15 * dt)

                        move_f = 0.0 if self.fishing.is_active else st.move_fwd
                        move_r = 0.0 if self.fishing.is_active else st.move_right
                        self.player.update(
                            dt=dt,
                            move_fwd=move_f,
                            move_right=move_r,
                            cam_yaw=self.camera.yaw,
                            sprint=st.sprint,
                            jump=jump_for_player and not self.fishing.is_active,
                            world=self.world,
                        )
                        self.camera.update(dt, self.player)
                        self._check_landmarks()
                        self._near_water_hint = (
                            not self.fishing.is_active
                            and find_cast_target(self.player.x, self.player.z, self.player.facing_yaw, self.world)
                            is not None
                        )

                cols, total_rows = terminal_size()
                hud_active = self.show_hud or self.catalog.open
                view_rows = max(10, total_rows - (2 if hud_active else 0))
                row_off = 2 if hud_active else 1

                t_render0 = time.perf_counter()
                rgb = self.render_rgb(cols, view_rows)
                frame_ansi = compose_terminal_frame(rgb, quadrant_mode=self.quadrant_mode, row_offset=row_off)
                if hud_active:
                    frame_ansi += self._format_hud(cols, total_rows)
                screen.write(frame_ansi)

                frame_ms = (time.perf_counter() - t_render0) * 1000.0
                inst_fps = 1000.0 / max(1.0, frame_ms)
                self.fps_ema = self.fps_ema * 0.85 + inst_fps * 0.15

                sleep_s = (1.0 / 60.0) - (time.perf_counter() - now)
                if sleep_s > 0.001:
                    time.sleep(sleep_s)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mesa-adventure",
        description="A blocky 24-bit TrueColor 3D terminal exploration & fishing sandbox.",
    )
    p.add_argument(
        "--biome",
        choices=("mesa", "valley", "alpine"),
        default="mesa",
        help="Starting biome region (default: mesa)",
    )
    p.add_argument(
        "--time",
        type=float,
        default=17.5,
        help="Starting time of day on a 24-hour clock (default: 17.5 = golden mesa sunset)",
    )
    p.add_argument(
        "--camera",
        choices=("third_person", "first_person", "isometric"),
        default="third_person",
        help="Initial camera mode (default: third_person)",
    )
    p.add_argument(
        "--catch-book",
        "--catalog",
        dest="catalog",
        action="store_true",
        help="Open directly in the Catch Book (3D fish journal)",
    )
    p.add_argument(
        "--no-save",
        action="store_true",
        help="Do not load or overwrite ~/.mesa-adventure/save.json",
    )
    p.add_argument(
        "--halfblock",
        action="store_true",
        help="Start with half-block glyphs instead of 2x2 quadrant sub-cells",
    )
    p.add_argument(
        "--headless",
        action="store_true",
        help="Render a single frame without opening interactive terminal UI",
    )
    p.add_argument(
        "--snapshot",
        type=str,
        default="",
        help="Save a crisp PNG snapshot to this path (combine with --headless for scripting)",
    )
    p.add_argument("--cols", type=int, default=160, help="Headless terminal column width (default: 160)")
    p.add_argument("--rows", type=int, default=46, help="Headless terminal row height (default: 46)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.headless or args.snapshot:
        args.no_save = True
    game = MesaAdventureGame(args)

    if args.headless or args.snapshot:
        t0 = time.perf_counter()
        rgb = game.render_rgb(args.cols, args.rows)
        ms = (time.perf_counter() - t0) * 1000.0
        out_path = Path(args.snapshot or "mesa-adventure-snapshot.png")
        save_png(out_path, rgb, quadrant_mode=game.quadrant_mode)
        print(
            f"Rendered {args.biome} ({'catalog' if args.catalog else args.camera}, time={args.time:.1f}h) "
            f"[{game.rasterizer.last_drawn_tris}/{game.rasterizer.last_total_tris} tris] "
            f"in {ms:.1f} ms (~{1000.0 / max(1.0, ms):.1f} FPS) -> {out_path}"
        )
        return 0

    try:
        return game.run_interactive()
    except KeyboardInterrupt:
        game.persist()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
