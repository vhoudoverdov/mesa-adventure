"""Offscreen OpenGL 3D scene, draw-call proxy, memory & teardown-leak profiler.

Boots real Ursina(window_type="offscreen") + MesaUrsinaApp (--no-save) and:
  1. Tours all 13 overworld biomes, all 12 peaceful interiors, and all 9 roguelike
     TombDungeon themes (34 distinct 3D zones), measuring visible Panda3D GeomNodes
     (draw-call proxy), Geoms, vertex rows, Ursina scene.entities, UI nodes, active
     LightAttrib lights on builtins.render, and Win32 process Working Set (RSS MB).
  2. Captures 12 real offscreen OpenGL screenshots and composites a 4x3 Chronicle-
     parchment World Tour Contact Sheet with per-scene telemetry badges.
  3. Runs a 5-cycle enter/exit teardown leak audit across dynamic interiors and
     dungeons (+ active CombatVisuals wave FX across zone exit).

Usage (from mesa-adventure repo root):
    .venv\\Scripts\\python.exe tools\\profile_3d_scenes.py --out-dir C:\\Users\\sysop\\Downloads\\mesa_overnight_audit_assets
"""
from __future__ import annotations

import argparse
import builtins
import ctypes
from ctypes import wintypes
import gc
import json
import os
from pathlib import Path
import sys
import time
from typing import Any
from unittest.mock import PropertyMock, patch

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PARCHMENT_BG = (246, 239, 224)
CARD_BG = (252, 248, 238)
BORDER_COL = (172, 150, 120)
GRID_COL = (218, 206, 184)
INK_DARK = (48, 34, 22)
INK_MID = (96, 76, 56)


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def _get_rss_mb() -> float:
    """Return current process WorkingSetSize in MiB via Win32 K32GetProcessMemoryInfo."""
    try:
        pmc = _PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
        k32 = ctypes.windll.kernel32
        get_cur = k32.GetCurrentProcess
        get_cur.restype = wintypes.HANDLE
        hproc = get_cur()
        fn = getattr(k32, "K32GetProcessMemoryInfo", ctypes.windll.psapi.GetProcessMemoryInfo)
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
        fn.restype = wintypes.BOOL
        if fn(hproc, ctypes.byref(pmc), pmc.cb):
            return round(pmc.WorkingSetSize / (1024.0 * 1024.0), 2)
    except Exception:
        pass
    return 0.0


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\consolab.ttf",
    ):
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return _load_font(size)


def _is_effectively_visible(np: Any, root_np: Any) -> bool:
    cur = np
    guard = 0
    while not cur.isEmpty() and cur != root_np and guard < 32:
        if cur.isHidden():
            return False
        cur = cur.getParent()
        guard += 1
    return True


def _snapshot_scene_metrics() -> dict[str, Any]:
    """Inspect Panda3D builtins.render, camera.ui, ursina.scene, and Win32 RSS."""
    from panda3d.core import LightAttrib, TexturePool
    from ursina import camera, scene

    render_np = getattr(builtins, "render", scene)
    vis_geom_nodes = 0
    total_geom_nodes = 0
    vis_geoms = 0
    vis_vertices = 0

    matches = render_np.findAllMatches("**/+GeomNode")
    total_geom_nodes = matches.getNumPaths()
    for i in range(total_geom_nodes):
        np = matches.getPath(i)
        # Exclude 2D UI nodes if attached under render
        if _is_effectively_visible(np, render_np):
            vis_geom_nodes += 1
            gnode = np.node()
            ng = gnode.getNumGeoms()
            vis_geoms += ng
            for j in range(ng):
                vdata = gnode.getGeom(j).getVertexData()
                if vdata is not None:
                    vis_vertices += vdata.getNumRows()

    ui_geoms = camera.ui.findAllMatches("**/+GeomNode").getNumPaths()
    ui_texts = camera.ui.findAllMatches("**/+TextNode").getNumPaths()
    la = render_np.getAttrib(LightAttrib)
    on_lights = int(la.getNumOnLights()) if la is not None else 0
    tex_count = int(TexturePool.findAllTextures().getNumTextures())

    return {
        "visible_geom_nodes": vis_geom_nodes,
        "total_geom_nodes": total_geom_nodes,
        "visible_geoms": vis_geoms,
        "visible_vertices": vis_vertices,
        "scene_entities": len(scene.entities),
        "scene_collidables": len(scene.collidables),
        "ui_geom_nodes": ui_geoms,
        "ui_text_nodes": ui_texts,
        "render_on_lights": on_lights,
        "textures_pooled": tex_count,
        "rss_mb": _get_rss_mb(),
    }


def _tick_and_render(game: Any, frames: int = 4) -> None:
    from ursina import application

    for _ in range(frames):
        game.update()
    if getattr(application, "base", None) is not None and getattr(application.base, "graphicsEngine", None) is not None:
        application.base.graphicsEngine.renderFrame()


def _return_to_overworld(game: Any) -> None:
    """Safely return game to 'overworld' from any interior or nested tomb."""
    if game.current_zone == "tomb":
        game.exit_tomb()
    if game.current_zone == "bell_shrine":
        if hasattr(game, "bell_shrine_data") and hasattr(game.bell_shrine_data, "reset_to_upper"):
            game.bell_shrine_data.reset_to_upper()
        game.exit_interior("bell_shrine")
    elif game.current_zone != "overworld":
        game.exit_interior(game.current_zone)
    _tick_and_render(game, frames=3)


def _draw_card(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, title: str, f_h2: Any) -> None:
    draw.rectangle([x0 - 48, y0 - 32, x1 + 16, y1 + 32], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 - 38, y0 - 26), title, fill=INK_DARK, font=f_h2)
    draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)


def _render_chart_3d_metrics(summary: dict[str, Any], out_path: Path) -> None:
    W, H = 1480, 860
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(21)
    f_sub = _load_font(13)
    f_h2 = _load_bold_font(14)
    f_tiny = _load_font(10)

    draw.text(
        (28, 16),
        "Offscreen OpenGL 3D Scene Profiler — Draw-Call Proxy, Vertex Budget & Teardown Leaks",
        fill=INK_DARK,
        font=f_title,
    )
    draw.text(
        (28, 44),
        f"34 zones profiled (13 overworld biomes, 12 interiors, 9 roguelike dungeons) + 5-cycle enter/exit leak stress test",
        fill=INK_MID,
        font=f_sub,
    )

    # Panel 1 (Top-Left): Top 14 Heaviest Zones by Active Visible GeomNodes (Draw-Call Proxy)
    x0, y0, x1, y1 = 76, 108, 700, 415
    _draw_card(draw, x0, y0, x1, y1, "1. Top 14 Heaviest Scenes by Visible GeomNodes (Draw-Call Proxy)", f_h2)
    zones_sorted = sorted(summary["zone_profiles"], key=lambda z: z["visible_geom_nodes"], reverse=True)[:14]
    max_gn = max(1, zones_sorted[0]["visible_geom_nodes"] if zones_sorted else 1)
    cat_cols = {"biome": (52, 136, 74), "interior": (56, 104, 174), "dungeon": (146, 66, 158)}
    for i, zrow in enumerate(zones_sorted):
        ry = y0 + 10 + i * 21
        gn = zrow["visible_geom_nodes"]
        draw.text((x0 + 6, ry), f"{zrow['label'][:24]}", fill=INK_DARK, font=f_tiny)
        bx0 = x0 + 178
        bw = int((gn / max_gn) * (x1 - bx0 - 115))
        draw.rectangle([bx0, ry + 2, bx0 + max(3, bw), ry + 15], fill=cat_cols.get(zrow["kind"], (96, 96, 96)))
        draw.text(
            (bx0 + max(3, bw) + 6, ry + 1),
            f"{gn:,} nodes ({zrow['visible_vertices'] // 1000}k verts)",
            fill=INK_MID,
            font=f_tiny,
        )

    # Panel 2 (Top-Right): Mean Scene Complexity by Category (Biomes vs Interiors vs Dungeons)
    x0, y0, x1, y1 = 804, 108, 1442, 415
    _draw_card(draw, x0, y0, x1, y1, "2. Category Averages: Visible GeomNodes, Entities & Vertex Rows", f_h2)
    cat_avgs = summary["category_averages"]
    for i, (ckey, clabel) in enumerate((("biome", "Overworld Biomes (13)"), ("interior", "Peaceful Interiors (12)"), ("dungeon", "Tomb Dungeons (9)"))):
        info = cat_avgs.get(ckey, {})
        by0 = y0 + 22 + i * 92
        col = cat_cols[ckey]
        draw.text((x0 + 12, by0), clabel, fill=INK_DARK, font=f_h2)
        draw.text(
            (x0 + 12, by0 + 22),
            f"Mean Visible GeomNodes: {info.get('mean_geom_nodes', 0):.0f}  |  Max: {info.get('max_geom_nodes', 0)}",
            fill=INK_DARK,
            font=f_tiny,
        )
        draw.text(
            (x0 + 12, by0 + 40),
            f"Mean Visible Vertices : {info.get('mean_vertices', 0):,.0f}  |  Mean Ursina Entities: {info.get('mean_entities', 0):.0f}",
            fill=INK_MID,
            font=f_tiny,
        )
        bw = int(min(1.0, info.get("mean_geom_nodes", 0) / max(1, max_gn)) * (x1 - x0 - 40))
        draw.rectangle([x0 + 12, by0 + 60, x0 + 12 + max(4, bw), by0 + 74], fill=col, outline=INK_DARK, width=1)

    # Panel 3 (Bottom-Left): 5-Cycle Enter/Exit Teardown Leak Audit Scorecard
    x0, y0, x1, y1 = 76, 508, 700, 812
    _draw_card(draw, x0, y0, x1, y1, "3. 5-Cycle Enter/Exit Teardown Leak Audit (Deltas After 5 Unloads)", f_h2)
    leaks = summary["leak_audit"]
    for i, lrow in enumerate(leaks[:9]):
        ry = y0 + 14 + i * 31
        dl = lrow["delta_render_on_lights"]
        de = lrow["delta_scene_entities"]
        dgn = lrow["delta_visible_geom_nodes"]
        nw = lrow.get("lingering_nova_waves", 0)
        has_leak = (dl > 0) or (de > 2) or (dgn > 2) or (nw > 0)
        bcol = (184, 48, 44) if has_leak else (46, 138, 62)
        btxt = "LEAK" if has_leak else "CLEAN"
        draw.rectangle([x0 + 8, ry, x0 + 56, ry + 19], fill=bcol, outline=INK_DARK, width=1)
        draw.text((x0 + 14, ry + 3), btxt, fill=(255, 255, 255), font=f_tiny)
        draw.text((x0 + 64, ry + 3), f"{lrow['target']:20s}", fill=INK_DARK, font=f_tiny)
        draw.text(
            (x0 + 218, ry + 3),
            f"dLights={dl:+d} | dEntities={de:+d} | dGeomNodes={dgn:+d} | waves={nw}",
            fill=bcol if has_leak else INK_MID,
            font=f_tiny,
        )

    # Panel 4 (Bottom-Right): Process Working-Set Memory (RSS MiB) Across Full 34-Zone Tour
    x0, y0, x1, y1 = 804, 508, 1442, 812
    _draw_card(draw, x0, y0, x1, y1, "4. Process Working Set (RSS MiB) Across 34-Zone Tour & Leak Cycles", f_h2)
    rss_pts = [z["rss_mb"] for z in summary["zone_profiles"]] + [l["end_rss_mb"] for l in leaks]
    min_r = max(0.0, min(rss_pts) * 0.85) if rss_pts else 0.0
    max_r = max(100.0, max(rss_pts) * 1.10) if rss_pts else 500.0
    for frac in (0.0, 0.33, 0.66, 1.0):
        val = min_r + frac * (max_r - min_r)
        yy = int(y1 - frac * (y1 - y0))
        draw.line([(x0, yy), (x1, yy)], fill=GRID_COL, width=1)
        draw.text((x0 - 46, yy - 6), f"{val:.0f}M", fill=INK_MID, font=f_tiny)
    pts = [
        (
            int(x0 + (i / max(1, len(rss_pts) - 1)) * (x1 - x0 - 16) + 8),
            int(y1 - ((rv - min_r) / max(1.0, max_r - min_r)) * (y1 - y0)),
        )
        for i, rv in enumerate(rss_pts)
    ]
    if len(pts) >= 2:
        draw.line(pts, fill=(56, 104, 172), width=2)
    draw.text(
        (x0 + 14, y0 + 10),
        f"Boot RSS: {rss_pts[0]:.1f} MiB -> Peak: {max(rss_pts):.1f} MiB -> Post-Unload Final: {rss_pts[-1]:.1f} MiB",
        fill=INK_DARK,
        font=f_tiny,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def _render_contact_sheet(shots: list[dict[str, Any]], out_path: Path) -> None:
    cols, rows = 4, 3
    cell_w, cell_h = 340, 215
    pad_x, pad_y = 22, 42
    W = 36 + cols * cell_w + (cols - 1) * pad_x + 36
    H = 86 + rows * (cell_h + pad_y) + 24
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(21)
    f_sub = _load_font(13)
    f_lbl = _load_bold_font(11)
    f_tiny = _load_font(10)

    draw.text(
        (28, 16),
        "Offscreen OpenGL 3D World Tour — Multi-Zone Visual & Draw-Call Contact Sheet",
        fill=INK_DARK,
        font=f_title,
    )
    draw.text(
        (28, 44),
        "Captured directly from Ursina/Panda3D offscreen GraphicsBuffer across representative biomes, interiors & dungeons",
        fill=INK_MID,
        font=f_sub,
    )

    for idx, item in enumerate(shots[: cols * rows]):
        r_i = idx // cols
        c_i = idx % cols
        cx = 36 + c_i * (cell_w + pad_x)
        cy = 82 + r_i * (cell_h + pad_y)
        draw.rectangle([cx - 4, cy - 4, cx + cell_w + 4, cy + cell_h + 28], fill=CARD_BG, outline=BORDER_COL, width=1)
        sp = Path(item["path"])
        if sp.exists():
            sub_im = Image.open(sp).convert("RGB").resize((cell_w, cell_h), Image.Resampling.LANCZOS)
            img.paste(sub_im, (cx, cy))
        draw.rectangle([cx, cy, cx + cell_w, cy + cell_h], outline=INK_DARK, width=1)
        draw.text((cx + 4, cy + cell_h + 5), item["label"][:28], fill=INK_DARK, font=f_lbl)
        draw.text(
            (cx + cell_w - 148, cy + cell_h + 6),
            f"{item['geom_nodes']} GN | {item['verts'] // 1000}k vtx",
            fill=INK_MID,
            font=f_tiny,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def run_profiler(out_dir: Path) -> dict[str, Any]:
    from panda3d.core import loadPrcFileData

    loadPrcFileData("", "window-type offscreen")
    loadPrcFileData("", "audio-library-name null")

    from ursina import Ursina, mouse
    import main
    from world import overworld_data as owd

    t0 = time.perf_counter()
    _app = Ursina(window_type="offscreen")
    args = main.build_parser().parse_args(["--no-save", "--biome", "crownwatch"])
    game = main.MesaUrsinaApp(args)

    shots_dir = out_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    zone_profiles: list[dict[str, Any]] = []
    contact_shots: list[dict[str, Any]] = []
    leak_audit: list[dict[str, Any]] = []

    biome_coords = [
        ("mesa", "Red-Rock Mesa", owd.MESA_CENTER),
        ("valley", "Emerald Pine Valley", owd.VALLEY_CENTER),
        ("alpine", "Alpine Snow Peaks", owd.ALPINE_CENTER),
        ("taiga", "Boreal Taiga", owd.TAIGA_CENTER),
        ("prairie", "Sunlit Prairie", owd.PRAIRIE_CENTER),
        ("dwarven", "Dwarven Mountains", owd.DWARVEN_CENTER),
        ("fen", "Lantern Fen", owd.FEN_CENTER),
        ("badlands", "Scorched Badlands", owd.BADLANDS_CENTER),
        ("coast", "Shipwreck Coast", owd.COAST_CENTER),
        ("hollow", "Glimmering Hollow", owd.HOLLOW_CENTER),
        ("caldera", "Ashen Caldera", owd.CALDERA_CENTER),
        ("dark_forest", "Dark Forest", owd.DARK_FOREST_CENTER),
        ("crownwatch", "Crownwatch Capital", owd.CROWNWATCH_CENTER),
    ]

    interiors = [
        ("tavern", "Pinecrest Inn"),
        ("library", "Crownwatch Library"),
        ("auction_hall", "Crownwatch Auction Hall"),
        ("shop_tailor", "Odalys' Tailor Shop"),
        ("shop_tanner", "Hobb's Tannery"),
        ("shop_bank", "Crownwatch Bank"),
        ("shop_lodge", "Kask Trapper's Lodge"),
        ("shop_forge", "Brokk's Deepforge"),
        ("temple", "Crownwatch Temple"),
        ("fortress", "Hollow Tree Fortress"),
        ("bell_shrine", "Sunken Bell-Shrine"),
        ("castle", "Crownwatch Castle"),
    ]

    dungeons = [
        ("sun_tomb", "Sun Tomb (Mesa)"),
        ("echoing_caverns", "Echoing Caverns (Dwarven)"),
        ("smugglers_grotto", "Smuggler's Grotto (Coast)"),
        ("the_ossuary", "The Ossuary (Badlands)"),
        ("forsaken_chapel", "Forsaken Chapel (Forest)"),
        ("shattered_keep", "Shattered Keep (Caldera)"),
        ("desecrated_fane", "Desecrated Fane (Fen)"),
        ("astral_realm", "Astral Realm (Hollow)"),
        ("crownwatch_catacombs", "Crownwatch Catacombs"),
    ]

    featured_shot_ids = {
        "dwarven",
        "crownwatch",
        "fen",
        "tavern",
        "auction_hall",
        "shop_forge",
        "bell_shrine",
        "castle",
        "sun_tomb",
        "echoing_caverns",
        "astral_realm",
        "crownwatch_catacombs",
    }

    with (
        patch.object(type(mouse), "x", new_callable=PropertyMock, return_value=0.0),
        patch.object(type(mouse), "y", new_callable=PropertyMock, return_value=0.0),
    ):
        _tick_and_render(game, frames=4)

        # 1. Profile all 13 Overworld Biomes (using fast_travel so player & cam_rig snap cleanly)
        for bid, blabel, (_bx, _bz) in biome_coords:
            _return_to_overworld(game)
            game.fast_travel(bid)
            _tick_and_render(game, frames=6)
            snap = _snapshot_scene_metrics()
            row = {"id": bid, "label": blabel, "kind": "biome", **snap}
            zone_profiles.append(row)
            if bid in featured_shot_ids:
                sp = shots_dir / f"shot_{bid}.png"
                game.save_screenshot(str(sp))
                contact_shots.append(
                    {"id": bid, "label": blabel, "path": str(sp), "geom_nodes": snap["visible_geom_nodes"], "verts": snap["visible_vertices"]}
                )

        # 2. Profile all 12 Peaceful Interiors
        for zid, zlabel in interiors:
            _return_to_overworld(game)
            game.enter_interior(zid)
            # Wait >2 frames so DirectionalLight delayed 1/60s shadow callback settles cleanly
            time.sleep(0.025)
            _tick_and_render(game, frames=4)
            snap = _snapshot_scene_metrics()
            row = {"id": zid, "label": zlabel, "kind": "interior", **snap}
            zone_profiles.append(row)
            if zid in featured_shot_ids:
                sp = shots_dir / f"shot_{zid}.png"
                game.save_screenshot(str(sp))
                contact_shots.append(
                    {"id": zid, "label": zlabel, "path": str(sp), "geom_nodes": snap["visible_geom_nodes"], "verts": snap["visible_vertices"]}
                )
            _return_to_overworld(game)

        # 3. Profile all 9 Roguelike TombDungeon Themes (picking signature/landmark room when present)
        for tid, tlabel in dungeons:
            _return_to_overworld(game)
            dng = game._get_dungeon(tid)
            landmark_rm = next(
                (rm.room_id for rm in dng.rooms if getattr(rm, "archetype", "standard") != "standard" and rm.room_id != 0),
                0,
            )
            game.enter_tomb(room_id=landmark_rm, theme=tid)
            _tick_and_render(game, frames=4)
            snap = _snapshot_scene_metrics()
            row = {"id": tid, "label": tlabel, "kind": "dungeon", "room_id": landmark_rm, **snap}
            zone_profiles.append(row)
            if tid in featured_shot_ids:
                sp = shots_dir / f"shot_{tid}.png"
                game.save_screenshot(str(sp))
                contact_shots.append(
                    {"id": tid, "label": tlabel, "path": str(sp), "geom_nodes": snap["visible_geom_nodes"], "verts": snap["visible_vertices"]}
                )
            _return_to_overworld(game)

        # 4. 5-Cycle Enter/Exit Teardown Leak Audit
        # Warm up Crownwatch overworld baseline first so chunk streaming is steady
        cx, cz = owd.CROWNWATCH_CENTER
        gy, _ = game.world_data.sample_ground(cx, cz)
        game.player.x, game.player.y, game.player.z = cx, gy, cz
        _tick_and_render(game, frames=5)

        leak_interiors = ["castle", "bell_shrine", "fortress", "tavern", "auction_hall", "shop_forge", "library"]
        for zid in leak_interiors:
            # 1 warm-up pass for one-time module mesh/texture caches, then measure 5 cycles!
            game.enter_interior(zid)
            time.sleep(0.025)
            _tick_and_render(game, frames=3)
            _return_to_overworld(game)
            gc.collect()
            base_snap = _snapshot_scene_metrics()

            for _ in range(5):
                game.enter_interior(zid)
                time.sleep(0.025)
                _tick_and_render(game, frames=3)
                _return_to_overworld(game)
            gc.collect()
            after_snap = _snapshot_scene_metrics()
            leak_audit.append(
                {
                    "target": f"interior:{zid}",
                    "cycles": 5,
                    "delta_render_on_lights": after_snap["render_on_lights"] - base_snap["render_on_lights"],
                    "delta_scene_entities": after_snap["scene_entities"] - base_snap["scene_entities"],
                    "delta_visible_geom_nodes": after_snap["visible_geom_nodes"] - base_snap["visible_geom_nodes"],
                    "lingering_nova_waves": len(game.combat_vis._nova_waves),
                    "start_rss_mb": base_snap["rss_mb"],
                    "end_rss_mb": after_snap["rss_mb"],
                }
            )

        # Dungeon room-hop + transient CombatVisuals wave FX leak probe
        # Warm up rooms 0..4 once so one-time _shared_ore_meshes deposit templates are pre-populated
        for warm_r in range(5):
            game.enter_tomb(room_id=warm_r, theme="echoing_caverns")
            _tick_and_render(game, frames=2)
        _return_to_overworld(game)
        gc.collect()
        base_dng = _snapshot_scene_metrics()

        for cyc in range(5):
            game.enter_tomb(room_id=cyc % 5, theme="echoing_caverns")
            _tick_and_render(game, frames=2)
            # Trigger an Unwind coil wave right before exiting the dungeon!
            game.combat_vis.spawn_unwind_coil(game.player.x, game.player.y, game.player.z)
            _return_to_overworld(game)
        gc.collect()
        after_dng = _snapshot_scene_metrics()
        # Note: measure lingering _nova_waves right on exit without waiting out its timer
        game.enter_tomb(room_id=0, theme="echoing_caverns")
        game.combat_vis.spawn_unwind_coil(0.0, 0.0, 0.0)
        game.exit_tomb()
        lingering_waves = len(game.combat_vis._nova_waves)
        # Clean up any leftover wave ticks
        _tick_and_render(game, frames=40)

        leak_audit.append(
            {
                "target": "tomb+fx:echoing_caverns",
                "cycles": 5,
                "delta_render_on_lights": after_dng["render_on_lights"] - base_dng["render_on_lights"],
                "delta_scene_entities": after_dng["scene_entities"] - base_dng["scene_entities"],
                "delta_visible_geom_nodes": after_dng["visible_geom_nodes"] - base_dng["visible_geom_nodes"],
                "lingering_nova_waves": lingering_waves,
                "start_rss_mb": base_dng["rss_mb"],
                "end_rss_mb": after_dng["rss_mb"],
            }
        )

    cat_avgs: dict[str, dict[str, float]] = {}
    for ckey in ("biome", "interior", "dungeon"):
        sub = [z for z in zone_profiles if z["kind"] == ckey]
        if sub:
            cat_avgs[ckey] = {
                "count": len(sub),
                "mean_geom_nodes": round(sum(z["visible_geom_nodes"] for z in sub) / len(sub), 1),
                "max_geom_nodes": max(z["visible_geom_nodes"] for z in sub),
                "mean_vertices": round(sum(z["visible_vertices"] for z in sub) / len(sub), 0),
                "mean_entities": round(sum(z["scene_entities"] for z in sub) / len(sub), 1),
            }

    summary = {
        "zones_profiled": len(zone_profiles),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "category_averages": cat_avgs,
        "zone_profiles": zone_profiles,
        "leak_audit": leak_audit,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "profile_3d_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _render_chart_3d_metrics(summary, out_dir / "chart_07_3d_scene_drawcalls_and_leaks.png")
    _render_contact_sheet(contact_shots, out_dir / "chart_08_3d_world_tour_contact_sheet.png")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="Offscreen OpenGL 3D scene & teardown-leak profiler.")
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "tools" / "profile_3d_output",
        help="Output directory for JSON summary and PNG charts.",
    )
    args = ap.parse_args()

    summary = run_profiler(args.out_dir)
    print(
        f"[profile_3d_scenes] Profiled {summary['zones_profiled']} 3D zones in {summary['elapsed_seconds']:.1f}s -> {args.out_dir}"
    )
    for row in summary["leak_audit"]:
        print(
            f"  {row['target']:25s}: dLights={row['delta_render_on_lights']:+d} | "
            f"dEntities={row['delta_scene_entities']:+d} | dGeomNodes={row['delta_visible_geom_nodes']:+d} | "
            f"lingeringWaves={row['lingering_nova_waves']}"
        )


if __name__ == "__main__":
    main()
