# mesa-adventure

A flat-shaded 3D adventure RPG built in Python with **Ursina Engine (Panda3D)**, set in a single-player world that simulates the social and economic pulse of a small MMO—and architected around a strict split between **pure-Python simulation logic** and **3D/UI presentation**.

[**Interactive 3D Explorer's Guide (Wiki)**](https://vhoudoverdov.github.io/mesa-adventure/) · [**Live Realm**](https://vhoudoverdov.github.io/mesa-adventure/realm.html) · [**Developer Handbook**](https://vhoudoverdov.github.io/mesa-adventure-docs/)

---

## A Living, Emergent MMO-Like World

Zero multiplayer required: hundreds of simulated adventurers, rival guilds, shifting markets, dynamic frontlines, and roaming world events keep moving on an hourly clock—reacting to each other and to your actions.

- **300+ Roaming Explorers, Careers & Trading** — Thirty-five named adventurers roam the overworld in real gear that visibly upgrades as they earn Chronicle epithets from boss kills, delves, and fishing records—and you can stop and barter or play cards with them. Alongside them, 300 virtual explorers mine, fish, forage, chop timber, migrate away from depleted biomes, and chat.
- **World Bosses, Blood Moons & Walled Frontier Strongholds** — Rotating weekly world bosses (*Ogre Warlord*, *Yeti Patriarch*) prompt named explorers to recruit raid parties that fight off-screen or alongside you in live joint battles. On red-sky **Blood Moon** nights, undead packs roam and nearby explorers skirmish beside you. Six contested **Frontier Outposts** shift between raider camps and 5-tier walled strongholds, with charterable player garrisons, hired workers, and a turn-based **War Table**.
- **Living Economy, Auction House & Black Market** — Hourly NPC gathering and crafting across ore, herbs, fish, hides, timber, and gear nudge vendor prices. At the **Crownwatch Auction House**, patrons, shopkeepers, and explorers wage bidding wars and buy your consigned delve supplies. At night, the **Greenwood Fence** traffics hijacked caravan cargo, unsold auction estates, and lost dungeon relics, while a **Card Market** tracks collectible Bestiary Cards.
- **Player-Backed Supply Chains** — Fill live **Shortage Bounties** and gear **Work Orders**, dispatch regional **Trade Caravans** and **Supply Runs** (whose risk reacts to raider pressure, storms, and your hired mercenary), and install passive refining stations behind The Pinecrest Inn.
- **Six Rival Guilds, Factions & Living Dungeons** — Guilds compete in 5-day **Moots** alongside you on the **Realm Leaders** board, and regional faction standing unlocks local perks. Off-screen delve crews clear or wipe in dungeons—leaving lost collector relics in chests or letting infested sites spill raiders onto nearby roads.
- **Seasons, Ecology, Weather, Astronomy & The Far Shore** — Four 25-day seasons, an interconnected food web, drifting weather fronts, lunar/leyline tides, seasonal festivals, and spatial rumors flow into NPC gossip and the **Library Chronicle**, extending out to the high-level **Far Shore** maritime region.

![A Year in the Realm — 8 Emergent Subsystems Running in Lockstep](docs/sim/timeline_master_year1.png)

---

## Core Architecture

Every subsystem is split across two strictly decoupled layers:

1. **Pure-Python Simulation Layer** (`core/`, `world/*_data.py`, `world/tomb_dungeon.py`, `assets/*/*.py`) — Zero `ursina` or `panda3d` imports. Owns terrain heightfields, procedural dungeons, combat/spells, levels/quests, items/affixes, 6 professions (Fishing, Mining, Herbalism, Cooking, Alchemy, Forgecraft), mercenaries, emergent sims, dialogue grammar, and atomic JSON saves.
2. **Ursina 3D & UI Presentation Layer** (`main.py`, `world/*_scene.py`, `world/*_props.py`, `assets/*/visuals*`, `ui/`) — Thin rendering and input adapters with chunked/batched overworld meshes, lazy interior/dungeon loading, instanced resource nodes, and fixed-layer `camera.ui` overlays.

This boundary keeps the entire simulation fast to unit-test headlessly, supports an off-screen OpenGL smoke suite, and lets `wiki/export.py` build the 3D web Wiki directly from the game's procedural geometry builders.

### Repository Layout

| Path | Role |
| :--- | :--- |
| `main.py` | Frame loop, input routing, zone transitions, CLI launch flags |
| `core/` | Runtime state, combat/threat/status, inventory, quests, emergence sims, save data |
| `assets/` | Pure-Python domain catalogs & 3D rigs (items, weapons, spells, monsters, professions, NPCs) |
| `world/` | Overworld & Far Shore heightfields, procedural dungeons, interiors, atmosphere, props |
| `ui/` | Native `camera.ui` panels, modals, HUD, Catch Book, Auction House, Bestiary Cards |
| `wiki/` & `tools/` | Headless 3D Wiki exporter, mechanics QA (`tools/qa/`), and multi-year emergence simulators |
| `tests/` | Modular headless `unittest` suites (`test_mesa.py`) + off-screen OpenGL `test_smoke.py` |

See [`AGENTS.md`](AGENTS.md) for invariants and subsystem file maps, or the [Developer Handbook](https://vhoudoverdov.github.io/mesa-adventure-docs/) for chapter-by-chapter architecture docs.

---

## Quick Start

### One-Click Launch
1. Clone with Git (`git clone https://github.com/vhoudoverdov/mesa-adventure.git`, recommended for in-game `[F5]` updates) or download the ZIP.
2. Double-click **`Play Mesa Adventure.bat`** (Windows) or **`Play Mesa Adventure.command`** (macOS / Linux) to auto-create `.venv`, install `requirements.lock`, and launch. On Windows, run `.\tools\make_shortcut.ps1` for a **Mesa Adventure** shortcut with the game's icon (add `-Desktop` to put it on the desktop).

### Manual CLI (Python 3.10+)
```bash
git clone https://github.com/vhoudoverdov/mesa-adventure.git
cd mesa-adventure
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate
pip install -r requirements.lock
python main.py
```

*(Conda users: `conda env create -f environment.yml && conda activate mesa-adventure && python main.py`.)*

---

## Development, Testing & Launch Flags

All tests use Python's built-in `unittest`:

```bash
python -m unittest -q -f -b tests/test_combat_spells.py  # Fast single-subsystem check
python -m unittest -q -b tests/test_mesa.py              # Full headless unit suite
python -m unittest -q -b tests/test_smoke.py             # Off-screen Panda3D/Ursina smoke tests
python tools/qa/run_all.py                               # Game-mechanics QA audits
python -m wiki.export                                    # Regenerate 3D Wiki data (headless)
python tools/sim_emergent_systems.py                     # Multi-system 1-year emergence sim
```

Useful `main.py` flags for jumping straight into a scene without touching your save:

```bash
python main.py --no-save
python main.py --biome crownwatch --time 11.5
python main.py --biome farshore --no-save
python main.py --tavern
python main.py --tomb --tomb-seed 42   # Also --fane, --caverns, --ossuary, --keep, --grotto, --sanctum, --cinder-city
```

Press **`F8`** in-game to hot-relaunch immediately after editing code.

---

## Core Controls

| Key | Action |
| :--- | :--- |
| `W` / `A` / `S` / `D` | Move (`Shift` sprint, `Space` jump / profession action) |
| `Left-Click` / `J` | Attack or cast equipped weapon / staff (`Ctrl + Left-Click` casts imbued mace/weapon spell) |
| `1` – `9`, `0` | Use the spell or item in that action bar slot |
| `Right-Click` | Raise shield to block; aim action-bar spell; use charged pack item; drag to orbit camera |
| `F` / `R` / `E` / `B` | Contextual interact / Secondary action (lodging, KO respawn) / Tend bar at inn / Pitch or pack camp |
| `I` / `O` / `L` / `Tab` | Character window / Mercenary bag / Spellbook / Cycle tabs in active window |
| `C` / `Y` | 3D Catch Book / Bestiary Card Binder |
| `M` / `G` | Cycle map (click Full Map to fast travel) / Cycle chat (`K` switches tab) |
| `H` / `?` / `F1` / `Esc` | Realm Almanac & Homestead / Controls overlay / Toggle HUD / Close modal or exit |
| `P` / `F5` / `F8` | Screenshot / Check for Git updates / Dev hot-relaunch |

---

## Author & License

Created and maintained by **Vasken Houdoverdov** ([@vhoudoverdov](https://github.com/vhoudoverdov)).  
Released under the [MIT License](LICENSE).
