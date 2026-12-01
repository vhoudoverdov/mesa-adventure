"""mesa-adventure: Blocky low-poly 3D exploration & fishing sandbox powered by Ursina Engine.

Usage examples:
    python main.py                                    # launch at Red-Rock Mesa sunset (Retro 360p pixel filter)
    python main.py --biome valley --time 11.5         # start in Emerald Valley at noon
    python main.py --biome alpine --pixel-mode hd     # start in Alpine Peaks at native HD
    python main.py --biome mesa --time 22.0           # starlit canyon night with dynamic campfire glow
"""
from __future__ import annotations

import argparse
import datetime
import math
from pathlib import Path

from ursina import Entity, Text, Ursina, Vec3, application, camera, color, held_keys, time as utime, window

from atmosphere import AtmosphereController
from catch_book import CatchBookUI
from fishing import FISH_CATALOG, FishingSession, find_cast_target
from fishing_visuals import FishingVisuals
from mmo_sim import MMOSimulator
from mmo_visuals import MMOVisuals
from player_ctrl import CameraRig, ExplorerController
from save_data import DEFAULT_SAVE_PATH, load_profile, save_profile
from world_data import BIOME_DISPLAY_NAMES, FAST_TRAVEL_SPOTS, WorldData, dominant_biome
from world_scene import WorldScene


TIME_PRESETS = [
    (6.8, "Golden Dawn"),
    (11.8, "High Noon"),
    (17.5, "Mesa Sunset"),
    (22.2, "Starlit Night"),
]

TIME_SPEEDS = [
    (0.015, "LIVE"),   # ~26.7 minutes per full 24h cycle (unhurried, gradual sky shifts)
    (0.15, "BRISK"),   # ~2.7 minutes per full cycle
    (0.0, "PAUSED"),
]

HELP_TEXT = """MESA-ADVENTURE (Ursina Edition) — Controls

  W / A / S / D          Walk / roam relative to camera
  Shift                  Sprint
  Space                  Jump (or Reel In during a fish bite!)
  F                      Cast fishing line near water / Reel in
  B                      Pitch an Explorer Camp (tent + campfire) on clear land
  C                      Open Catch Book (3D fish journal)
  Y / M                  Wave to nearby explorers / Toggle MMO chat box
  Left / Right / RMB     Orbit camera (or spin 3D preview in Catch Book)
  Up / Down              Tilt camera pitch (or browse Catch Book)
  + / - / Scroll Wheel   Zoom camera in / out
  V                      Cycle camera (3rd-Person / 1st-Person / Isometric)
  1 / 2 / 3              Fast-travel: Red-Rock Mesa / Emerald Valley / Alpine Snow
  N / T                  Cycle sky preset / Toggle day-night clock speed
  X                      Cycle pixel shader (Retro 360p / Crisp 540p / Native HD)
  P                      Save PNG screenshot
  H / ?                  Toggle HUD / Help overlay
  Esc                    Close overlay or quit cleanly"""


def _compass_label(cam_yaw_deg: float) -> str:
    # In Ursina +Z is North (yaw=0), +X is East (yaw=+90)
    deg = cam_yaw_deg % 360.0
    dirs = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    return dirs[int((deg + 22.5) // 45) % 8]


def _format_clock(hour_f: float) -> str:
    h = int(hour_f) % 24
    m = int((hour_f - int(hour_f)) * 60.0) % 60
    return f"{h:02d}:{m:02d}"


def _ui_layer(ent: Entity, order: int) -> Entity:
    """Force deterministic 2D draw order in Panda3D's UI graph (zero Z-fighting or alpha-sort glitches)."""
    ent.setBin("fixed", order)
    ent.setDepthTest(False)
    ent.setDepthWrite(False)
    return ent


class MesaUrsinaApp:
    """Top-level Ursina game coordinator tying together world, explorer, fishing, Catch Book, and HUD."""

    def __init__(self, args: argparse.Namespace) -> None:
        # Enforce one uniform, crisp high-resolution monospace font across every UI element
        Text.default_font = "VeraMono.ttf"
        Text.default_resolution = 1080 * Text.size * 2

        self.args = args
        self.save_path: Path | None = None if args.no_save else DEFAULT_SAVE_PATH
        self.profile = load_profile(self.save_path)
        self.profile.get_profession("fishing")

        # 1. Core world data + GPU 3D scene + atmosphere
        self.world_data = WorldData()
        self.world_scene = WorldScene(self.world_data)
        self.atmo = AtmosphereController(self.world_data.campfires, self.world_data.shrine_lights)

        mode_map = {"retro": 0, "crisp": 1, "hd": 2}
        self.atmo.pixel_mode_idx = mode_map.get(args.pixel_mode, 0)
        self.atmo.apply_pixel_mode()

        # 2. Explorer + Multi-mode camera
        spot = FAST_TRAVEL_SPOTS.get(args.biome, FAST_TRAVEL_SPOTS["mesa"])
        self.player = ExplorerController(self.world_data, start_biome=args.biome)
        self.cam_rig = CameraRig(yaw_deg=spot.cam_yaw_deg, mode=args.camera)
        self.cam_rig.snap_to(self.player, yaw_deg=spot.cam_yaw_deg)

        # 3. Modular Fishing Profession + 3D Catch Book + Simulated MMO Commons
        self.fishing = FishingSession()
        self.fishing_vis = FishingVisuals()
        self.catch_book = CatchBookUI(self.profile)
        self.mmo = MMOSimulator(self.world_data)
        self.mmo_vis = MMOVisuals(self.mmo)

        # Restore previously pitched player camps from save file!
        for camp in self.profile.player_camps:
            cy = self.world_data.sample_ground(camp["x"], camp["z"])[0]
            fx, fy, fz = self.world_scene.spawn_player_camp(camp["x"], cy, camp["z"], camp.get("yaw_deg", 0.0))
            self.atmo.add_campfire_light(fx, fy, fz)

        # 4. Simulation state
        self.time_of_day: float = float(args.time) % 24.0
        self.time_speed_idx: int = 0
        self.elapsed: float = 0.0
        self.fps_ema: float = 60.0
        self.show_hud: bool = True
        self.show_help: bool = False
        self.toast_until: float = 0.0

        # 5. Crisp native Ursina HUD (camera.ui)
        self._hud_refresh_accum: float = 0.0
        self._build_hud()

        if args.catch_book:
            self.toggle_catch_book()

    def _build_hud(self) -> None:
        self.hud_root = Entity(parent=camera.ui)

        # Top status bar (deterministic fixed UI bins: bg=10, text=30 -> zero Z-fighting or alpha occlusion!)
        _ui_layer(Entity(parent=self.hud_root, model="quad", position=(0, 0.472), scale=(2.0, 0.056), color=color.rgba32(14, 18, 28, 232)), 10)
        self.top_text = _ui_layer(Text(parent=self.hud_root, text="", position=(-0.86, 0.484), scale=0.80, color=color.rgb32(238, 230, 216), use_tags=False), 30)

        # Bottom controls bar
        _ui_layer(Entity(parent=self.hud_root, model="quad", position=(0, -0.472), scale=(2.0, 0.056), color=color.rgba32(14, 18, 28, 232)), 10)
        _ui_layer(
            Text(
                parent=self.hud_root,
                text="[WASD] Move  [Space] Jump/Reel  [F] Fish  [B] Camp  [C] Catch Book  [Y] Wave  [M] Chat  [V] Cam  [1-3] Biome  [N/T] Sky  [X] Pixel",
                position=(-0.86, -0.460),
                scale=0.70,
                color=color.rgb32(176, 188, 206),
                use_tags=False,
            ),
            30,
        )

        # Center-top Toast / Fishing Bite Banner
        self.banner_bg = _ui_layer(Entity(parent=self.hud_root, model="quad", position=(0, 0.39), scale=(1.04, 0.058), color=color.rgba32(28, 24, 42, 236), enabled=False), 32)
        self.banner_text = _ui_layer(Text(parent=self.hud_root, text="", origin=(0, 0), position=(0, 0.39), scale=0.92, color=color.rgb32(255, 224, 118), use_tags=False, enabled=False), 34)

        # Bottom-right fishing proximity hint pill
        self.fish_hint_bg = _ui_layer(Entity(parent=self.hud_root, model="quad", position=(0.72, -0.40), scale=(0.32, 0.048), color=color.rgba32(18, 36, 54, 232), enabled=False), 32)
        self.fish_hint_text = _ui_layer(Text(parent=self.hud_root, text="[F] Cast Fishing Line", origin=(0, 0), position=(0.72, -0.40), scale=0.78, color=color.rgb32(148, 232, 255), use_tags=False, enabled=False), 34)

        # Help overlay box (rendered strictly in front of HUD & nameplates)
        self.help_root = Entity(parent=camera.ui, enabled=False)
        _ui_layer(Entity(parent=self.help_root, model="quad", position=(0, 0.0), scale=(1.18, 0.74), color=color.rgba32(14, 18, 30, 244)), 50)
        _ui_layer(Text(parent=self.help_root, text=HELP_TEXT, position=(-0.54, 0.32), scale=0.82, color=color.rgb32(230, 236, 246), use_tags=False), 52)

    def persist(self) -> None:
        save_profile(self.profile, self.save_path)

    def set_toast(self, msg: str, duration: float = 2.8) -> None:
        self.banner_text.text = msg
        self.banner_text.color = color.rgb32(255, 224, 118)
        self.banner_bg.color = color.rgba32(34, 26, 46, 232)
        self.toast_until = self.elapsed + duration

    def fast_travel(self, biome_key: str) -> None:
        self.fishing.cancel()
        spot = FAST_TRAVEL_SPOTS[biome_key]
        self.player.teleport(spot.x, spot.z, spot.facing_deg)
        self.cam_rig.snap_to(self.player, yaw_deg=spot.cam_yaw_deg)
        self.set_toast(f"Fast-traveled to {spot.label}")

    def toggle_catch_book(self) -> None:
        self.fishing.cancel()
        self.show_help = False
        self.help_root.enabled = False
        if self.catch_book.is_open:
            self.catch_book.close_book()
            self.hud_root.enabled = self.show_hud
            self.mmo_vis.set_visible(self.show_hud)
            self.atmo.apply_pixel_mode(force_hd=False)
        else:
            self.hud_root.enabled = False
            self.mmo_vis.set_visible(False)
            self.atmo.apply_pixel_mode(force_hd=False)
            self.catch_book.open_book()

    def _handle_fish_button(self) -> None:
        if not self.fishing.is_active:
            st = self.atmo.update(self.time_of_day, self.elapsed, Vec3(self.player.x, self.player.y, self.player.z))
            ok, msg = self.fishing.try_cast(
                self.player.x,
                self.player.z,
                self.player.facing_deg,
                self.world_data,
                st.phase_name,
                self.profile,
            )
            if ok:
                self.player.facing_deg = self.fishing.cast_deg
                self.player.vx = 0.0
                self.player.vz = 0.0
            self.set_toast(msg, 2.4)
        else:
            msg, res = self.fishing.attempt_reel(self.profile)
            if res is not None:
                self.persist()
                self.set_toast(msg, 4.2)
                self.mmo.notify_local_player_catch(
                    self.player.x, self.player.z, res.species, res.size_cm, res.is_shiny
                )
            elif msg:
                self.set_toast(msg, 2.2)

    def try_pitch_camp(self) -> bool:
        """Attempt to pitch a permanent 3D camp ~2.7 units ahead of the explorer."""
        if self.fishing.is_active:
            self.set_toast("Finish fishing before pitching camp!", 2.2)
            return False

        rad = math.radians(self.player.facing_deg)
        cx = self.player.x + math.sin(rad) * 2.85
        cz = self.player.z + math.cos(rad) * 2.85

        all_players = [(self.player.x, self.player.z)] + [(p.x, p.z) for p in self.mmo.players]
        ok, reason, cy = self.world_data.validate_camp_spot(cx, cz, player_positions=all_players)
        if not ok:
            self.set_toast(reason, 2.6)
            return False

        # Orient tent & campfire facing back toward the explorer who pitched it
        camp_yaw = (self.player.facing_deg + 180.0) % 360.0
        fx, fy, fz = self.world_scene.spawn_player_camp(cx, cy, cz, yaw_deg=camp_yaw)
        self.atmo.add_campfire_light(fx, fy, fz)

        self.profile.player_camps.append({"x": round(cx, 2), "z": round(cz, 2), "yaw_deg": round(camp_yaw, 1)})
        self.persist()
        self.mmo.notify_local_player_camp(cx, cz)
        self.set_toast(f"Explorer Camp pitched! ({len(self.profile.player_camps)} camps built)", 3.2)
        return True

    def _check_landmarks(self) -> None:
        px, pz = self.player.x, self.player.z
        for lm in self.world_data.landmarks:
            if lm.id in self.profile.discovered_landmarks:
                continue
            dx, dz = px - lm.x, pz - lm.z
            if dx * dx + dz * dz <= lm.radius * lm.radius:
                self.profile.discovered_landmarks.add(lm.id)
                self.persist()
                self.set_toast(
                    f"* Discovered: {lm.name} ({len(self.profile.discovered_landmarks)}/{len(self.world_data.landmarks)})",
                    3.6,
                )

    def save_screenshot(self, custom_path: str | None = None) -> Path:
        from panda3d.core import Filename

        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        out_p = Path(custom_path).resolve() if custom_path else Path(f"mesa-ursina-{stamp}.png").resolve()
        application.base.screenshot(namePrefix=Filename.from_os_specific(str(out_p)), defaultFilename=False)
        return out_p

    def handle_input(self, key: str) -> None:
        if key == "escape":
            if self.catch_book.is_open:
                self.toggle_catch_book()
                return
            if self.show_help:
                self.show_help = False
                self.help_root.enabled = False
                return
            self.persist()
            application.quit()
            return

        if key == "c":
            self.toggle_catch_book()
            return

        if self.catch_book.is_open:
            if key in ("up arrow", "w"):
                self.catch_book.move_selection(-1)
            elif key in ("down arrow", "s"):
                self.catch_book.move_selection(1)
            elif key == "tab":
                self.catch_book.toggle_shiny_display()
            elif key == "p":
                p = self.save_screenshot()
                print(f"Saved Catch Book screenshot: {p}")
            return

        if key in ("?", "/"):
            self.show_help = not self.show_help
            self.help_root.enabled = self.show_help
            return

        if key == "h":
            self.show_hud = not self.show_hud
            self.hud_root.enabled = self.show_hud
            return

        if self.show_help:
            return

        if key == "f":
            self._handle_fish_button()
        elif key == "b":
            self.try_pitch_camp()
        elif key == "y":
            wave_msg = self.mmo.notify_local_player_wave(self.player.x, self.player.z)
            if not self.fishing.is_active and self.player.grounded:
                self.player.update_physics(0.0, 0.0, 0.0, self.cam_rig.yaw_deg, False, True)
            self.set_toast(wave_msg, 2.2)
        elif key == "m":
            vis = self.mmo_vis.toggle_chat_box()
            self.set_toast("MMO Chat: Shown" if vis else "MMO Chat: Hidden", 1.8)
        elif key == "space":
            if self.fishing.state == FishingSession.BITE:
                self._handle_fish_button()
            elif not self.fishing.is_active:
                self.player.update_physics(0.0, 0.0, 0.0, self.cam_rig.yaw_deg, False, True)
        elif key == "v":
            lbl = self.cam_rig.cycle_mode()
            self.set_toast(f"Camera: {lbl}")
        elif key == "1":
            self.fast_travel("mesa")
        elif key == "2":
            self.fast_travel("valley")
        elif key == "3":
            self.fast_travel("alpine")
        elif key == "n":
            next_idx = 0
            for idx, (hr, _) in enumerate(TIME_PRESETS):
                if hr > self.time_of_day + 0.4:
                    next_idx = idx
                    break
            self.time_of_day, lbl = TIME_PRESETS[next_idx]
            self.set_toast(f"Sky: {lbl} ({_format_clock(self.time_of_day)})")
        elif key == "t":
            self.time_speed_idx = (self.time_speed_idx + 1) % len(TIME_SPEEDS)
            self.set_toast(f"Day/Night Cycle: {TIME_SPEEDS[self.time_speed_idx][1]}")
        elif key == "x":
            lbl = self.atmo.cycle_pixel_mode()
            self.set_toast(f"Render Style: {lbl}")
        elif key in ("+", "=", "scroll up"):
            self.cam_rig.adjust_zoom(1.12)
        elif key in ("-", "_", "scroll down"):
            self.cam_rig.adjust_zoom(1.0 / 1.12)
        elif key == "p":
            out_p = self.save_screenshot()
            self.set_toast(f"Saved screenshot: {out_p.name}")

    def update(self) -> None:
        dt = max(1e-4, min(0.05, utime.dt))
        self.elapsed += dt
        self.fps_ema = self.fps_ema * 0.90 + (1.0 / dt) * 0.10

        if self.catch_book.is_open:
            from ursina import scene

            scene.fog_density = 0.0
            self.catch_book.update(dt, self.elapsed)
            return

        # Advance day/night clock
        rate = TIME_SPEEDS[self.time_speed_idx][0]
        if rate > 0.0:
            self.time_of_day = (self.time_of_day + dt * rate) % 24.0

        if not self.show_help:
            move_f = (1.0 if held_keys["w"] else 0.0) - (1.0 if held_keys["s"] else 0.0)
            move_r = (1.0 if held_keys["d"] else 0.0) - (1.0 if held_keys["a"] else 0.0)
            sprint = bool(held_keys["shift"] or held_keys["left shift"] or held_keys["right shift"])

            if self.fishing.state in (FishingSession.WAITING, FishingSession.BITE) and (abs(move_f) > 0.1 or abs(move_r) > 0.1):
                self.fishing.cancel()

            fish_msg = self.fishing.update(dt)
            if fish_msg:
                self.set_toast(fish_msg, 2.8)

            self.player.update_physics(
                dt=dt,
                move_fwd=0.0 if self.fishing.is_active else move_f,
                move_right=0.0 if self.fishing.is_active else move_r,
                cam_yaw_deg=self.cam_rig.yaw_deg,
                sprint=sprint,
                jump=False,  # edge-triggered in handle_input("space")
            )
            self.cam_rig.update(dt, self.player, self.world_data, allow_input=True)
            self.fishing_vis.update(self.fishing, self.player.x, self.player.y, self.player.z, self.elapsed)
            self._check_landmarks()

        sky = self.atmo.update(self.time_of_day, self.elapsed, Vec3(self.player.x, self.player.y, self.player.z), dt=dt)
        self.world_scene.update(dt, self.elapsed, sky=sky)
        self.mmo.update(dt, self.player.x, self.player.z, sky.phase_name)
        self.mmo_vis.update(self.elapsed, ui_visible=(self.show_hud and not self.show_help and not self.catch_book.is_open))

        # Update HUD readouts (only rebuild TextNodes when text actually changes — prevents font atlas thrashing!)
        if self.show_hud:
            self._hud_refresh_accum += dt
            if self._hud_refresh_accum >= 0.20 or not self.top_text.text:
                self._hud_refresh_accum = 0.0
                biome = BIOME_DISPLAY_NAMES[dominant_biome(self.player.x, self.player.z)]
                clk = _format_clock(self.time_of_day)
                spd_lbl = TIME_SPEEDS[self.time_speed_idx][1]
                fish_prof = self.profile.get_profession("fishing")
                fish_found = sum(1 for f in FISH_CATALOG if self.profile.get_record(f.id).discovered)
                online_n = len(self.mmo.players) + 1
                new_top = (
                    f"mesa-adventure  |  {biome}  |  {clk} {sky.phase_name} ({spd_lbl})  "
                    f"|  ONLINE: {online_n}  |  FISH LV.{fish_prof.level} ({fish_found}/{len(FISH_CATALOG)})  "
                    f"|  LANDMARKS {len(self.profile.discovered_landmarks)}/{len(self.world_data.landmarks)}  "
                    f"|  {self.atmo.pixel_mode_label}  |  {self.fps_ema:4.0f} FPS"
                )
                if self.top_text.text != new_top:
                    self.top_text.text = new_top

            # Active fishing prompt or toast banner
            if self.fishing.state == FishingSession.BITE:
                rem = max(0.0, self.fishing.bite_window - self.fishing.timer)
                bars = max(1, int(round((rem / max(0.1, self.fishing.bite_window)) * 10)))
                meter = "#" * bars + "-" * (10 - bars)
                new_b = f"!! BITE !!   PRESS [SPACE] OR [F] TO REEL!   [{meter}]"
                if self.banner_text.text != new_b:
                    self.banner_text.text = new_b
                self.banner_text.color = color.rgb32(255, 232, 92)
                self.banner_bg.color = color.rgba32(22, 34, 58, 240)
                self.banner_bg.enabled = True
                self.banner_text.enabled = True
            elif self.fishing.state == FishingSession.WAITING:
                dots = "." * (1 + int(self.fishing.timer * 2.5) % 3)
                new_b = f"FISHING: Watching the bobber{dots:<3}   ([WASD] or [F] cancel)"
                if self.banner_text.text != new_b:
                    self.banner_text.text = new_b
                self.banner_text.color = color.rgb32(176, 228, 252)
                self.banner_bg.color = color.rgba32(18, 28, 46, 232)
                self.banner_bg.enabled = True
                self.banner_text.enabled = True
            elif self.elapsed < self.toast_until and self.banner_text.text:
                self.banner_bg.enabled = True
                self.banner_text.enabled = True
            else:
                self.banner_bg.enabled = False
                self.banner_text.enabled = False

            near_water = (
                not self.fishing.is_active
                and not self.show_help
                and find_cast_target(self.player.x, self.player.z, self.player.facing_deg, self.world_data) is not None
            )
            self.fish_hint_bg.enabled = near_water
            self.fish_hint_text.enabled = near_water


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="mesa-adventure",
        description="Blocky low-poly GPU-accelerated 3D exploration & fishing sandbox built with Ursina.",
    )
    p.add_argument("--biome", choices=("mesa", "valley", "alpine"), default="mesa")
    p.add_argument("--time", type=float, default=17.5, help="Starting 24h clock time (default: 17.5 = Mesa Sunset)")
    p.add_argument("--camera", choices=("third_person", "first_person", "isometric"), default="third_person")
    p.add_argument("--pixel-mode", choices=("retro", "crisp", "hd"), default="retro", help="Retro pixelation shader preset")
    p.add_argument("--catch-book", action="store_true", help="Open directly in the 3D Catch Book")
    p.add_argument("--no-save", action="store_true", help="Do not load or overwrite save.json")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    app = Ursina(
        title="mesa-adventure — Blocky 3D Exploration Sandbox",
        size=(1280, 720),
        borderless=False,
        development_mode=False,
        vsync=True,
    )
    window.exit_button.visible = False
    window.fps_counter.enabled = False
    window.entity_counter.enabled = False
    window.collider_counter.enabled = False

    # Enforce one uniform, high-resolution crisp monospace font across every UI element!
    Text.default_font = "VeraMono.ttf"
    Text.default_resolution = 1080 * Text.size * 2

    game = MesaUrsinaApp(args)

    # Ursina looks for module-level `update` and `input` callbacks
    globals()["update"] = game.update
    globals()["input"] = game.handle_input

    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
