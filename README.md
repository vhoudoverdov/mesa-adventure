# mesa-adventure

A blocky, flat-shaded **24-bit TrueColor 3D terminal exploration & fishing sandbox** rendered natively inside your terminal using **2×2 Unicode Quadrant Sub-Cells** (`▘▝▖▗▚▞▛▜▙▟▀▄▌▐█`) and a pure Python + NumPy software Z-buffer rasterizer.

Start at sunset on the rim of a **Red-Rock Mesa Canyon**, cross the canyon bridge beneath a towering sandstone arch, cast a fishing line into turquoise canyon waters, and roam seamlessly across three connected biomes while building your **Field Catalog & 3D Virtual Taxidermy** collection.

## Features

- **Continuous Multi-Biome World:** Roam on foot (or fast-travel via `1`–`3`) across:
  1. **Red-Rock Mesa Canyon:** Terraced terracotta cliffs, turquoise canyon river & wooden crossing, giant sandstone arch, flat-topped mesa buttes, saguaro cacti, and a desert campfire outpost.
  2. **Emerald Pine Valley:** Rolling green hills, river footbridge, cozy log cabin with glowing windows, faceted pine groves, and a cliffside watchtower.
  3. **Alpine Snow Peaks:** Snow-dusted spruces, frozen glacial lake with wooden dock, and a glowing cyan shrine monolith.
- **Modular Fishing Profession (`F`):**
  - 12 distinct zone-specific blocky fish species (4 per biome, from *Common* to *Mythic*), with time-of-day preferences (*Sunset*, *Night*, *Dawn*).
  - Skill level progression (`Lv. 1` → `10+`) that speeds up bites, widens the chill catch window, boosts specimen size rolls, and increases **Rare** and **★ Shiny** odds.
  - Full 3D in-world fishing visuals: blocky rod, arching line, bobbing red-and-white bobber, splash & `!` bite alert, and celebratory leaping fish.
- **Field Catalog & 3D Virtual Taxidermy (`C`):**
  - Persistent local save (`~/.mesa-adventure/save.json`) tracking landmarks, Fishing XP/level, catch counts, personal-best sizes (`cm`), and **★ Shiny** unlocks.
  - Live **rotating 3D blocky mounted specimens on carved wooden trophy plaques** (with golden trim & orbiting sparkles for Shiny catches, and mysterious 3D silhouettes for undiscovered species).
- **Responsive Terminal Controls & 3 Camera Modes (`V`):** Closer **Third-Person Follow-Cam** (default), **First-Person**, and `ls3d`-style **Isometric Diorama**.
- **Live Day/Night Cycle & Dynamic Lighting:** Smooth sky gradients, 3D-projected sun/moon & twinkling stars, and flickering campfire / shrine point lights.
- **Zero Compiled Dependencies:** Pure Python 3.10+ and NumPy (`numpy>=1.24`).

## Quick Start

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -e .
.\.venv\Scripts\mesa-adventure
```

Or run directly:

```powershell
python main.py
```

### Launch Options

```powershell
# Start in Red-Rock Mesa at golden sunset (default)
mesa-adventure

# Start at night to hunt nocturnal fish & see dynamic campfire lighting
mesa-adventure --biome mesa --time 22.0

# Start in Emerald Valley at noon or Alpine Snow in isometric mode
mesa-adventure --biome valley --time 11.5
mesa-adventure --biome alpine --camera isometric

# Export a crisp headless PNG snapshot
mesa-adventure --headless --snapshot mesa.png --biome mesa --time 17.5
```

## Controls

| Key | Action |
| :--- | :--- |
| `W` / `A` / `S` / `D` | Move explorer relative to camera heading |
| `Shift` | Sprint |
| `Space` | Jump (or Reel In during a fish bite!) |
| `F` | Cast fishing line near water / Reel in |
| `C` | Open Field Catalog & 3D Virtual Taxidermy viewer |
| `Tab` *(in Catalog)* | Toggle Normal vs **★ Shiny** 3D trophy mount |
| `←` / `→` (or `Q` / `E`) | Orbit camera yaw (or spin 3D trophy plaque in Catalog) |
| `↑` / `↓` | Tilt camera pitch (or browse specimens in Catalog) |
| `+` / `-` | Zoom camera in / out |
| `V` | Cycle camera (`3rd-Person` → `1st-Person` → `Isometric`) |
| `1` / `2` / `3` | Fast-travel (`Red-Rock Mesa` / `Emerald Valley` / `Alpine Snow`) |
| `N` / `T` | Jump sky preset (`Dawn`/`Noon`/`Sunset`/`Night`) / Cycle clock speed |
| `G` | Toggle `2×2 Quadrant Sub-Cells` vs `Half-Block` glyph engine |
| `P` | Save PNG screenshot (`mesa-adventure-YYYYMMDD-HHMMSS.png`) |
| `H` / `?` | Toggle HUD / Help overlay |
| `Esc` | Close overlay or quit cleanly |
