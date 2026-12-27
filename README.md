# mesa-adventure

A modular, flat-shaded 3D adventure RPG built in Python with **Ursina Engine (Panda3D)** and architected around a strict decoupling of **engine-agnostic simulation logic** and **3D/UI presentation**.

Designed to stay lightweight, fast to test, and straightforward to extend—whether manually in an editor or with agentic coding workflows.

[**Interactive 3D Explorer's Guide (Wiki)**](https://vhoudoverdov.github.io/mesa-adventure/)

---

## A Living World That Keeps Moving

mesa-adventure is an elaborate, emergent world where **hundreds of adventurers, rival guilds, shifting markets, drifting storms, and randomized items** keep changing the world. These systems interconnect, have noticeable effects on the each other and the rest of the universe, and contribute to an immersive experience that constantly changes.

- **300+ Roaming Explorers** — Alongside two dozen named adventurers wearing real gear (who you can actually stop and trade with), 300 virtual explorers mine, fish, gather herbs, keep a day-and-night rhythm, migrate away from depleted biomes, and gossip in chat. The world feels inhabited like a small MMO, with zero multiplayer required.
- **A Living Economy & Treasure Ledger** — NPCs gather, craft, and trade every in-game hour, gently nudging vendor prices as supply tightens or gluts hit. You'll hear merchants and townsfolk complaining about timber or elixirs in passing. On top of that sits the **Treasure Ledger**, where fads, seasons, and estates drift the values of coveted collector pieces—including renowned gear you sell yourself.
- **The Crownwatch Auction House** — Collector trades don't happen behind closed doors. Step into Crownwatch's Auction House to browse the board, watch lots, place bids, or put your own finds on the block with Auctioneer Perrin Vale. Patrons, specialty shopkeepers, and virtual explorers bid hour by hour—complete with late-hour snipers and bidding wars. If a shopkeeper wins a piece, don't be surprised to see it on their shelf later. You can also consign stacks of crafted potions, stews, forged whetstones, focusing crystals, and ammo on the **Supplies** tab; off-screen delve crews buy them before entering dungeons, improving their survival odds and paying proceeds into your claims.
- **Player-Powered Supply Chains, Caravans & Room Stations** — The background economy responds directly to what you gather, craft, and back. Supply specialty shopkeepers with raw ore, herbs, or fish to commission bespoke gear over time—and when market shocks push a resource into shortage, fill their live **Shortage Bounties** to earn a premium, gain guild deeds, and physically ease the shortage. Through Captain Vane, dispatch ecology-scaled **Supply Runs** and regional **Trade Caravans** whose profits and ambush risks react live to market prices, raider populations, and drifting storms (with your hired mercenary halving road risk). Once you own a permanent room at The Pinecrest Inn, install passive hourly stations behind the inn (a Herb Drying Rack, Elixir Aging Cask, and Smelting Crucible) that refine your stash while you explore.
- **Six Rival Guilds, Moots & Realm Leaders** — Every explorer belongs to one of six guilds that earn points from their *actual* hourly work (plus dangerous dungeon delves). Every five in-game days, the realm holds a **Moot** to crown a winner, hand out renown, and nudge loyal merchants' prices—with a win-streak handicap so no single dynasty stays on top forever. You don't have to join a guild to make the board; your own hunts and harvests climb the same **Realm Leaders** list.
- **Seasons, Ecology & Drifting Weather** — Four 25-day seasons push and pull an interconnected food web of monsters, fish, herbs, and mineral veins. Over-hunt predators and prey booms; strip a biome bare and it takes weeks to recover; wait for winter and critters like frogs and butterflies vanish altogether. Meanwhile, traveling storms, heatwaves, coastal fog, and early frost soak the terrain and sway fishing bites, herb regrowth, and elemental combat.
- **Astronomy & Leyline Tides** — A 14-day lunar cycle, 25-day elemental tide, and rare alignments like Solar Conjunctions, Lunar Eclipses, and Aether Convergences ripple across the whole game. They tug at spell damage, staff recharge speeds, alchemical Quintessence odds, collector tastes, and Madame Sybil's forecasts.
- **Living Dungeons & Delve Crews** — Dungeons aren't static loot hallways. Off-screen crews of explorers delve into them, shifting each site between quiet, disturbed, loot-rich, and infested states. Cleared runs thin out monsters and earn guild glory—and if a crew wipes, a prized collector lot can end up lost deep inside a chest, waiting for you to haul it back out.
- **Gossip, Memories & the Chronicle** — NPCs carry moods, memories, relationships, and regional world pulses woven together by a recursive dialogue grammar. Between tavern rumors, passing remarks from adventurers, and the **Library Chronicle**, you can always catch up on what the realm has been up to while you were away.

### Graphing the systems over in-game time

Every system above can be extrapolated across multiple full in-game years. Below is a single 100-day (2,400 game-hour) run of all 8 emergent subsystems executing in lockstep.

![A Year in the Realm — 8 Emergent Subsystems Running in Lockstep](docs/sim/timeline_master_year1.png)

---

## Core Architecture: Decoupled Logic & Presentation

Every subsystem in `mesa-adventure` is split across two strictly separated layers:

1. **Pure-Python Domain & Simulation Layer** (`core/`, `world/*_data.py`, `world/tomb_dungeon.py`, `assets/*/*.py`)
   - **Zero `ursina` or `panda3d` imports.** Built with standard Python (`dataclass`, `Enum`, `math`, `random`) and `numpy`.
   - Owns all authoritative state and rules: continuous heightfields and biome weighting, procedural dungeon graph generation, combat/spell state machines, character levels/XP and quests, item rarity and affix rolls, profession catalogs and progression (Fishing, Mining, Herbalism, Cooking, Alchemy, Forgecraft), hireable mercenaries, emergent NPC simulation, context-free dialogue grammar, inventory/currency, and atomic JSON persistence.
2. **Ursina 3D Scene & UI Presentation Layer** (`main.py`, `world/*_scene.py`, `world/*_props.py`, `assets/*/visuals*`, `ui/`)
   - Thin rendering and input adapters that read pure-Python state each frame and project it into Ursina `Entity` transforms, articulated blocky 3D rigs, atmospheric lighting, and native `camera.ui` overlays.

### Why This Boundary Matters

- **Fast Headless Verification:** Because simulation code has no graphics dependency, split per-subsystem `unittest` modules (`tests/test_*.py`, aggregated in `tests/test_mesa.py`) validate world math, combat, AI, items, professions, persistence, and emergence in seconds without opening a window. An off-screen Panda3D smoke test (`tests/test_smoke.py`) separately verifies startup, scene batching, and UI paths.
- **Headless 3D Web Export:** `wiki/export.py` executes the same procedural 3D visual builders under a lightweight headless Ursina shim, serializing primitive geometry trees, color palettes, and stats into `wiki/data.json` for the browser-based 3D turntable viewer—keeping documentation synchronized with code.
- **Registry-Driven Extensibility:** Content subsystems pair a data/logic module with a matching visual builder and expose central registries/factories (e.g., monsters, items, weapons, spells, professions, zones). Adding a new entity, spell, profession, or interior follows a predictable pattern with minimal coupling to `main.py`.
- **Unified World & UI Protocols:** Zones (`overworld`, procedural dungeons, and interiors) implement a shared duck-typed world interface coordinated by `ZoneRegistry` (`core/zone_manager.py`). Inputs, contextual actions, and overlays route through `core/interactions.py` and `ModalManager` (`ui/modal_manager.py`).
- **Rendering, Memory & Geometry Discipline:** Overworld terrain and props use spatial chunking, static mesh batching, and distance culling to keep draw calls low. Interiors and dungeons are built lazily on entry and unloaded on exit (`ZoneRegistry`), static mesh buffers are released after batching (`world/mesh_utils.py`), and herb/ore nodes share one instanced mesh per species. `camera.ui` elements use fixed draw-bin layering (`_ui_layer`) and dirty-checked text updates, while automated tests guard procedural 3D models against coplanar Z-fighting.

---

## Repository Structure

```text
mesa-adventure/
├── main.py                      # App coordinator (frame loop, input routing, zone transitions, CLI flags)
├── AGENTS.md                    # Compact reference: invariants, subsystem file map, quiet test commands
├── core/                        # Engine-agnostic runtime state & infrastructure
│   ├── player.py                # Movement physics, camera rig, equipped-gear rig
│   ├── stats.py                 # Character stats, allocated stat points & innate perk resolution
│   ├── leveling.py / quests.py  # Levels 1–99 XP curve & monster XP scaling; Quest/QuestLog (Notice Board)
│   ├── blocking.py              # Active shield blocking (raise timing, Dexterity-scaled block chance)
│   ├── spell_targeting.py       # Beneficial-spell ally target selection (target-selection casting)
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
│   ├── weapons/ & magic/        # Weapon/shield abstractions, spell ranks (Apprentice→Wizard), summons, lock spells, projectiles, beams & hazards
│   ├── combat/                  # CombatController (logic) + CombatVisualManager (3D feedback/drops)
│   ├── monsters/                # Monster ABC, species AI/stats, hireable mercenaries & articulated 3D rigs (`visuals/`)
│   ├── professions/             # Shared progression core + Fishing, Mining, Herbalism & Cooking logic/visuals
│   ├── npcs/                    # Roaming NPC simulation, townsfolk logic & 3D rigs/chat UI
│   └── tavern_dice.py / _darts.py  # Pure-Python minigame state machines
├── world/                       # Spatial math, procedural generators, scenes & reusable prop libraries
│   ├── overworld_data.py / _scene.py  # Heightfields, biome blending, spawns + chunked/batched 3D scene
│   ├── tomb_dungeon.py / _scene.py    # Procedural 25-room dungeon graph generator + batched 3D builder
│   ├── atmosphere.py            # Time-of-day & biome-weighted sky, fog & lighting interpolation
│   ├── *_data.py / *_scene.py   # Decoupled interior data & scene pairs (tavern, library, temple, castle, etc.)
│   ├── mesh_utils.py / terrain_shader.py  # Memory helpers (packed buffers, cleanup) & soft-tonal ground/water shaders
│   └── *_props.py / fog_gate.py # Reusable procedural 3D prop & texture libraries
├── ui/                          # Native Ursina `camera.ui` overlays: Character window tabs, cooking, mercenary & shop UIs, ModalManager, draggable panes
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

### Miniconda / Conda
```bash
git clone https://github.com/vhoudoverdov/mesa-adventure.git
cd mesa-adventure
conda env create -f environment.yml
conda activate mesa-adventure
python main.py
```

> **Note:** Always run `conda activate mesa-adventure` before launching so in-game `[F5]` updates use the environment's `pip` and libraries.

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

# Run headless 1-year economy or multi-system emergent simulations (outputs charts + report)
python tools/sim_economy.py
python tools/sim_emergent_systems.py
```

### Useful Developer Launch Flags
`main.py` accepts CLI flags for jumping directly into specific states without modifying your save file:

```bash
python main.py --no-save                        # Sandbox session (does not read/write save.json)
python main.py --biome crownwatch --time 11.5   # Start in a specific biome and 24h clock time
python main.py --tavern                         # Start directly inside an interior scene
python main.py --tomb --tomb-seed 42            # Deterministic procedural dungeon run
python main.py --fane                           # Also --caverns, --ossuary, --keep, --grotto, --sanctum dungeons
python main.py --catch-book                     # Open directly in the 3D Catch Book (Fishing/Mining/Herbalism/Cooking)
```

While running, press **`F8`** to immediately hot-relaunch the game.

---

## Controls

| Key | Action |
| :--- | :--- |
| `W` / `A` / `S` / `D` | Move relative to camera (`Shift` sprint, `Space` jump / profession action) |
| `Left-Click` / `J` | Attack / cast with equipped weapon or staff (charged maces always swing) |
| `Right-Click` | Hold to raise an equipped shield (Dexterity-scaled block); on an action bar spell, aim it (then left-click a target); on a charged item in your pack, use a charge |
| `F` | Contextual interact (gather, talk, hire mercenaries, doors, portals, notice board quests, campfire cooking, zone transitions) |
| `R` | Secondary contextual action (lodging / tavern minigames) |
| `B` | Place camp on clear dry land |
| `M` | Cycle map (`Full Map` → `Minimap` → `Off`) |
| `Tab` | Cycle the tabs of the open window you last used (your own by default) |
| `U` | Fast-travel picker |
| `I` / `O` | Character window (Inventory · Equipment · Stats · Quest Log) / Mercenary inventory |
| `C` | 3D Catch Book (`1`–`7` / `Tab` switch pages, `V` shows the shiny variant) |
| `G` / `K` | Cycle chat layout (`Compact` → `Expanded` → `Off`) / Cycle chat tab |
| `Y` | Emote / wave to nearby NPCs (chat also accepts `/sit`, `/bow`, `/wave`) |
| `V` | Re-frame the isometric camera (the camera is isometric-only) |
| `N` / `T` | Cycle sky time preset / Toggle day-night clock speed |
| `X` | Toggle entity health bars |
| `P` / `F5` / `F8` | Save PNG screenshot / Check for Git updates / Dev hot-relaunch |
| `H` / `?` / `Esc` | Toggle HUD / Help overlay / Close active modal or exit |

---

## Author & License

Created and maintained by **Vasken Houdoverdov** ([@vhoudoverdov](https://github.com/vhoudoverdov)).

Released under the [MIT License](LICENSE).

