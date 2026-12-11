# mesa-adventure

A modular, flat-shaded 3D adventure sandbox built in Python with **Ursina Engine (Panda3D)**, architected around a strict decoupling of **engine-agnostic simulation logic** and **3D/UI presentation**.

Designed to stay lightweight, fast to test, and straightforward to extend—whether manually in an editor or with agentic coding workflows (see [`AGENTS.md`](AGENTS.md)).

> **Live Build Artifact:** Browse every entity, biome, and specimen in the auto-generated [**Interactive 3D Explorer's Guide (Wiki)**](https://vhoudoverdov.github.io/mesa-adventure/), built directly from the codebase via a headless 3D exporter (`python -m wiki.export`).

---

## Core Architecture: Decoupled Logic & Presentation

Every subsystem in `mesa-adventure` is split across two strictly separated layers:

1. **Pure-Python Domain & Simulation Layer** (`core/`, `world/*_data.py`, `world/tomb_dungeon.py`, `assets/*/*.py`)
   - **Zero `ursina` or `panda3d` imports.** Built with standard Python (`dataclass`, `Enum`, `math`, `random`) and `numpy`.
   - Owns all authoritative state and rules: continuous heightfields and biome weighting, procedural dungeon graph generation, combat/spell state machines, item rarity and affix rolls, profession catalogs and progression, emergent NPC simulation, context-free dialogue grammar, inventory/currency, and atomic JSON persistence.
2. **Ursina 3D Scene & UI Presentation Layer** (`main.py`, `world/*_scene.py`, `world/*_props.py`, `assets/*/visuals*`, `ui/`)
   - Thin rendering and input adapters that read pure-Python state each frame and project it into Ursina `Entity` transforms, articulated blocky 3D rigs, atmospheric lighting, and native `camera.ui` overlays.

### Why This Boundary Matters

- **Fast Headless Verification:** Because simulation code has no graphics dependency, split per-subsystem `unittest` modules (`tests/test_*.py`, aggregated in `tests/test_mesa.py`) validate world math, combat, AI, items, professions, persistence, and emergence in seconds without opening a window. An off-screen Panda3D smoke test (`tests/test_smoke.py`) separately verifies startup, scene batching, and UI paths.
- **Headless 3D Web Export:** `wiki/export.py` executes the same procedural 3D visual builders under a lightweight headless Ursina shim, serializing primitive geometry trees, color palettes, and stats into `wiki/data.json` for the browser-based 3D turntable viewer—keeping documentation synchronized with code.
- **Registry-Driven Extensibility:** Content subsystems pair a data/logic module with a matching visual builder and expose central registries/factories (e.g., monsters, items, weapons, spells, professions, zones). Adding a new entity, spell, profession, or interior follows a predictable pattern with minimal coupling to `main.py`.
- **Unified World & UI Protocols:** Zones (`overworld`, procedural dungeons, and interiors) implement a shared duck-typed world interface coordinated by `ZoneRegistry` (`core/zone_manager.py`). Inputs, contextual actions, and overlays route through `core/interactions.py` and `ModalManager` (`ui/modal_manager.py`).
- **Rendering & Geometry Discipline:** Overworld terrain and props use spatial chunking, static mesh batching, and distance culling to keep draw calls low. `camera.ui` elements use fixed draw-bin layering (`_ui_layer`) and dirty-checked text updates, while automated tests guard procedural 3D models against coplanar Z-fighting.

---

## Repository Structure

```text
mesa-adventure/
├── main.py                      # App coordinator (frame loop, input routing, zone transitions, CLI flags)
├── AGENTS.md                    # Compact reference: invariants, subsystem file map, quiet test commands
├── core/                        # Engine-agnostic runtime state & infrastructure
│   ├── player.py                # Movement physics, camera rig, equipped-gear rig
│   ├── stats.py                 # Character stats & innate perk resolution
│   ├── player_effects.py        # Timed buffs, wards, debuffs & regen manager
│   ├── inventory.py / currency.py  # Bag/slot inventory, equipment state, multi-tier currency
│   ├── zone_manager.py          # ZoneRegistry & exclusive zone state switching
│   ├── interactions.py          # Priority-ordered contextual interaction resolver
│   ├── emergence.py             # NPC moods, memories, relationships, arcs, world pulses & notices
│   ├── dialogue_grammar.py      # Recursive `#slot#` context-free grammar generator
│   ├── history.py               # World calendar & event chronicle
│   ├── save_data.py             # Atomic JSON persistence (~/.mesa-adventure/save.json)
│   └── updater.py               # Git update check ([F5]) & hot-relaunch helper ([F8])
├── assets/                      # Domain content split into pure logic + 3D visual builders
│   ├── colors.py                # Named miniature-paint palette & perceptual RGB matcher
│   ├── items/                   # Item hierarchy, rarity tiers, doubly-random affix/spell rolls & catalogs
│   ├── weapons/ & magic/        # Weapon/shield abstractions, spell ranks, projectiles, beams & hazards
│   ├── combat/                  # CombatController (logic) + CombatVisualManager (3D feedback/drops)
│   ├── monsters/                # Monster ABC, species AI/stats & articulated 3D rigs (`visuals/`)
│   ├── professions/             # Shared progression core + Fishing, Mining & Herbalism logic/visuals
│   ├── npcs/                    # Roaming NPC simulation, townsfolk logic & 3D rigs/chat UI
│   └── tavern_dice.py / _darts.py  # Pure-Python minigame state machines
├── world/                       # Spatial math, procedural generators, scenes & reusable prop libraries
│   ├── overworld_data.py / _scene.py  # Heightfields, biome blending, spawns + chunked/batched 3D scene
│   ├── tomb_dungeon.py / _scene.py    # Procedural 25-room dungeon graph generator + batched 3D builder
│   ├── atmosphere.py            # Time-of-day & biome-weighted sky, fog & lighting interpolation
│   ├── *_data.py / *_scene.py   # Decoupled interior data & scene pairs (tavern, library, temple, etc.)
│   └── *_props.py / fog_gate.py # Reusable procedural 3D prop & texture libraries
├── ui/                          # Native Ursina `camera.ui` overlays, ModalManager & draggable panes
├── wiki/                        # Headless 3D exporter (`python -m wiki.export`) + static web viewer
└── tests/                       # Split headless unit test suites (`test_*.py`) + off-screen `test_smoke.py`
```

---

## Quick Start

### One-Click Launch
1. Get the repository:
   - **Clone with Git (recommended — enables in-game `[F5]` updates):** `git clone https://github.com/vhoudoverdov/mesa-adventure.git`
   - **Download ZIP (no Git required):** Click **Code → Download ZIP** on GitHub and extract the folder.
2. Double-click **`Play Mesa Adventure.bat`** (Windows) or **`Play Mesa Adventure.command`** (macOS / Linux).
   - First launch automatically creates `.venv`, installs pinned dependencies from `requirements.lock`, and starts the app.

### Manual Setup (CLI)
Requires **Python 3.10+**.

```bash
git clone https://github.com/vhoudoverdov/mesa-adventure.git
cd mesa-adventure
python -m venv .venv

# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.lock
python main.py
```

---

## Development, Testing & Tooling

All tests use Python's built-in `unittest` module (no external test runner required):

```bash
# Run a single subsystem test module during iteration (fast, headless)
python -m unittest -q -f -b tests/test_combat_spells.py

# Run the full headless unit test suite (aggregates all 7 subsystem modules)
python -m unittest -q -b tests/test_mesa.py

# Run the off-screen Panda3D/Ursina startup, batching & UI smoke test
python -m unittest -q -b tests/test_smoke.py

# Regenerate the 3D Explorer's Guide data (headless, no GPU required)
python -m wiki.export
```

### Useful Developer Launch Flags
`main.py` accepts CLI flags for jumping directly into specific states without modifying your save file:

```bash
python main.py --no-save                        # Sandbox session (does not read/write save.json)
python main.py --biome crownwatch --time 11.5   # Start in a specific biome and 24h clock time
python main.py --tavern                         # Start directly inside an interior scene
python main.py --tomb --tomb-seed 42            # Deterministic procedural dungeon run
python main.py --camera isometric               # Start with third_person | first_person | isometric
```

While running, press **`F8`** after editing Python files to immediately hot-relaunch the process.

---

## Controls

| Key | Action |
| :--- | :--- |
| `W` / `A` / `S` / `D` | Move relative to camera (`Shift` sprint, `Space` jump / profession action) |
| `Left-Click` / `J` | Attack / cast with equipped weapon or staff |
| `F` | Contextual interact (gather, talk, doors, portals, notice board, zone transitions) |
| `R` | Secondary contextual action (lodging / tavern minigames) |
| `B` | Place camp on clear dry land |
| `M` / `Tab` | Cycle map (`Full Map` → `Minimap` → `Off`) |
| `U` | Fast-travel picker |
| `I` / `C` | Inventory / 3D Catch Book |
| `G` / `K` | Cycle chat layout (`Compact` → `Expanded` → `Off`) / Cycle chat tab |
| `Y` | Emote / wave to nearby NPCs |
| `V` | Cycle camera (`3rd-Person` → `1st-Person` → `Isometric`) |
| `N` / `T` | Cycle sky time preset / Toggle day-night clock speed |
| `X` | Toggle entity health bars |
| `P` / `F5` / `F8` | Save PNG screenshot / Check for Git updates / Dev hot-relaunch |
| `H` / `?` / `Esc` | Toggle HUD / Help overlay / Close active modal or exit |
