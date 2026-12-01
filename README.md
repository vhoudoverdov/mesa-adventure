# mesa-adventure

A blocky, flat-shaded **GPU-accelerated 3D exploration & fishing sandbox** built in Python with **Ursina Engine (Panda3D)**—evolving the original terminal prototype into a native desktop window with real-time shadows, shimmering water, sculpted sun/moon & cumulus clouds, diverse multi-color flora, player-pitched camps, dynamic campfires, simulated MMO wanderers, crisp UI overlays, and an optional **Retro Pixel Shader (`X`)** that preserves the chunky blocky soul at 60+ FPS.

## Architecture (Extendible Python Ecosystem)

Engine-agnostic game logic is cleanly decoupled from Ursina 3D visuals so future professions (`Foraging`, `Rockhounding`, `Birdwatching`) and biomes drop straight in:

- `professions.py` & `save_data.py` — Generic RPG profession XP/leveling, `SpecimenRecord`, player camp persistence, and atomic JSON persistence (`~/.mesa-adventure/save.json`).
- `world_data.py` — Continuous expansive 3-biome procedural heightfield (`Red-Rock Mesa`, `Emerald Valley`, `Alpine Peaks`), walkable bridge decks, circular colliders, camp placement validation, and landmarks.
- `fishing.py` — 12 zone-specific fish species (`Common` → `Mythic`, time-of-day affinity, skill-level scaling, **★ Shiny** odds) and chill bite/catch state machine.
- `world_scene.py` & `atmosphere.py` — Single-draw-call flat-shaded GPU terrain & water, real-time 2048×2048 directional shadow map, gradient sky dome, sculpted circular sun & cratered moon, multi-puff cumulus clouds, twinkling stars, flickering campfire `PointLight`s, alpine snowfall, player-pitched camps, and toggleable GLSL retro pixel shader.
- `player_ctrl.py` & `fishing_visuals.py` — Articulated blocky explorer, 3-mode camera rig (keyboard + right-mouse drag + scroll zoom), and 3D blocky fish/rod/bobber visuals.
- `catch_book.py` — Native clickable + keyboard **Catch Book** with a live rotating 3D showcase stage for every species.
- `mmo_sim.py` & `mmo_visuals.py` — Simulated MMO "Mesa Commons" wanderers across all 3 biomes who roam trails, hop, fish off bridges & docks, celebrate shiny catches & new camps, wave back (`Y`), and chat via floating overhead speech bubbles + a live zone chat box (`M`).

## Quick Start

```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -e .
python main.py
```

### Launch Options

```bash
# Default: Red-Rock Mesa Canyon at Golden Sunset with Retro 360p pixel shader
python main.py

# Try Crisp 540p or Native HD low-poly mode (or press X live in-game!)
python main.py --pixel-mode crisp
python main.py --pixel-mode hd

# Jump straight to Emerald Valley at noon or Alpine Peaks at night
python main.py --biome valley --time 11.5
python main.py --biome alpine --time 22.0
```

## Controls

| Key | Action |
| :--- | :--- |
| `W` / `A` / `S` / `D` | Move explorer relative to camera |
| `Shift` | Sprint |
| `Space` | Jump (or Reel In during a fish bite!) |
| `F` | Cast fishing line near water / Reel in |
| `B` | Pitch an Explorer Camp (tent, lantern, campfire) on clear dry land |
| `C` | Open **Catch Book** (3D fish journal) |
| `Y` / `M` | Wave to nearby explorers / Toggle MMO chat box |
| `Tab` *(in Catch Book)* | Toggle Normal vs **★ Shiny** 3D preview |
| `←` / `→` (`Q`/`E`) or `RMB Drag` | Orbit camera (or spin 3D preview in Catch Book) |
| `↑` / `↓` | Tilt camera elevation (or browse Catch Book) |
| `+` / `-` or `Scroll Wheel` | Zoom camera in / out |
| `V` | Cycle camera (`3rd-Person` → `1st-Person` → `Isometric`) |
| `1` / `2` / `3` | Fast-travel (`Red-Rock Mesa` / `Emerald Valley` / `Alpine Snow`) |
| `N` / `T` | Cycle sky preset / Toggle day-night clock speed |
| `X` | Cycle pixel shader (`Retro 360p` / `Crisp 540p` / `Native HD`) |
| `P` | Save PNG screenshot |
| `H` / `?` | Toggle HUD / Help overlay |
| `Esc` | Close overlay or quit cleanly |
