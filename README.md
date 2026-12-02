# mesa-adventure

A blocky, flat-shaded 3D adventure game built in Python with **Ursina Engine (Panda3D)**. Built to be extendable and friendly so that others can add new game mechanics and assets easily.

## Current Features

The game provides a number of constructs like Monsters, Professions (mining, fishing, etc.), Dungeons, and more.  These constructs can be extended by others to create new assets for the game, like new monsters, weapons, professions, zones, and more!

 * **Biomes**
    * Emerald Valley
    * Red Rock Mesa
    * Alpine Peaks
 * **Monsters**
    * Skeleton
    * Skeleton Mage
    * Zombie
 * **Weapons**
    * Swords
 * **Rogue-like dungeons**
    * The Sunken Tomb

## Screenshots
![mesa-screenshot-1](https://raw.githubusercontent.com/vhoudoverdov/mesa-adventure/refs/heads/main/screenshots/mesa-20261201-150204.png)
![mesa-screenshot-2](https://raw.githubusercontent.com/vhoudoverdov/mesa-adventure/refs/heads/main/screenshots/mesa-20261201-150246.png)
![mesa-screenshot-3](https://raw.githubusercontent.com/vhoudoverdov/mesa-adventure/refs/heads/main/screenshots/mesa-20261201-152234.png)
![mesa-screenshot-4](https://raw.githubusercontent.com/vhoudoverdov/mesa-adventure/refs/heads/main/screenshots/mesa-20261201-155145.png)

## Architecture (Extendible Python Ecosystem)

Engine-agnostic game logic is cleanly decoupled from Ursina 3D visuals so new professions and dungeon zones drop straight in:

- `professions.py` & `save_data.py` — Generic RPG profession XP/leveling, `SpecimenRecord`, player camp persistence, and atomic JSON persistence (`~/.mesa-adventure/save.json`).
- `world_data.py` — Continuous expansive 3-biome procedural heightfield (`Red-Rock Mesa`, `Emerald Valley`, `Alpine Peaks`), walkable bridge decks, overworld ore deposits, Sunken Sun Tomb entrance, circular colliders, camp placement validation, and landmarks.
- `tomb_dungeon.py` & `tomb_zone.py` — 25-room procedural roguelike **Sunken Sun Tomb** dungeon generator & dynamic single-room renderer: every room has 1–4 bidirectional cardinal doorways (`N`/`S`/`E`/`W`), Indiana Jones architectural archetypes (Vestibule, Pillared Hall, Sun-Disk Mosaic Court, Golden Obelisk Vault, Pharaoh's Crypt, Subterranean Oasis, and the deepest Grand Sun-Idol Sanctum), puzzle hooks, flickering torches, and rich ore veins.
- `fishing.py` & `fishing_visuals.py` — 12 zone-specific fish species (`Common` → `Mythic`, time-of-day affinity, skill-level scaling, **★ Shiny** odds) and chill bite/catch mechanics.
- `mining.py` & `mining_visuals.py` — 12 zone & dungeon minerals/gemstones across Copper, Silver, Gold, Quartz, Amethyst, and Ancient Sunstone deposits, with pickaxe chipping, fracture strike timing, regenerating veins, and **★ Pristine** variants.
- `combat.py` & `combat_visuals.py` — Extendable abstract `Weapon` (`ShortSword`, 1–5 damage) and `Monster` (`Skeleton`, 5 HP, passive or aggressive temperament) architecture with 3D sword swings, cartoony skeleton rigs, overhead HP bars, and floating damage popups.
- `map_ui.py` — Bug-reportable coordinates (`XYZ` + heading outdoors, `GRID (gx,gz) + XYZ + SEED` indoors) shown only on the `[Tab]` Full Map overlay, plus a live bottom-left fog-of-war **Tomb Block Mini-Map** (no coordinates).
- `world_scene.py` & `atmosphere.py` — Crisp native HD single-draw-call flat-shaded GPU terrain & water, real-time 2048×2048 directional shadow map, gradient sky dome, sculpted circular sun & cratered moon, multi-puff cumulus clouds, twinkling stars, flickering campfire `PointLight`s, alpine snowfall, and player-pitched camps.
- `player_ctrl.py` — Articulated blocky explorer and horizon-locked 3-mode camera rig (keyboard + right-mouse drag + scroll zoom, with indoor room-bound clamping).
- `catch_book.py` — Native clickable + keyboard **Catch Book** with **Fishing** & **Mining** tabs and a live rotating 3D showcase stage for every specimen.
- `mmo_sim.py` & `mmo_visuals.py` — Simulated MMO "Mesa Commons" wanderers across all 3 biomes who roam trails, hop, fish off bridges & docks, cheer catches/finds/camps, wave back (`Y`), and chat via floating overhead speech bubbles + a live zone chat box (`M`).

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
# Default: Red-Rock Mesa Canyon at Golden Sunset in crisp native HD
python main.py

# Jump straight to Emerald Valley at noon or Alpine Peaks at night
python main.py --biome valley --time 11.5
python main.py --biome alpine --time 22.0

# Launch directly inside the Sunken Sun Tomb
python main.py --tomb
```

## Controls

| Key | Action |
| :--- | :--- |
| `W` / `A` / `S` / `D` | Move explorer relative to camera |
| `Shift` | Sprint |
| `Space` | Jump (or Reel In / Strike Ore during a timing window!) |
| `Left-Click` / `J` | Attack with equipped weapon (`Short Sword`, 1–5 dmg) |
| `F` | Contextual Action: **Fish** near water / **Mine** ore deposit / **Enter or Exit** Sunken Sun Tomb |
| `B` | Pitch an Explorer Camp (tent, lantern, campfire) on clear dry land |
| `Tab` | Toggle **Full Map** (Fog-of-War Tomb Block Map / Overworld Coordinate Map) |
| `C` | Open **Catch Book** (`1` = Fishing tab, `2` = Mining tab) |
| `Y` / `M` | Wave to nearby explorers / Toggle MMO chat box |
| `Tab` *(in Catch Book)* | Toggle Normal vs **★ Shiny / Pristine** 3D preview |
| `←` / `→` (`Q`/`E`) or `RMB Drag` | Orbit camera (or spin 3D preview in Catch Book) |
| `↑` / `↓` | Tilt camera elevation (or browse Catch Book) |
| `+` / `-` or `Scroll Wheel` | Zoom camera in / out |
| `V` | Cycle camera (`3rd-Person` → `1st-Person` → `Isometric`) |
| `1` / `2` / `3` | Fast-travel (`Red-Rock Mesa` / `Emerald Valley` / `Alpine Snow`) |
| `N` / `T` | Cycle sky preset / Toggle day-night clock speed |
| `P` | Save PNG screenshot |
| `H` / `?` | Toggle HUD / Help overlay |
| `Esc` | Close overlay or quit cleanly |
