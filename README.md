# mesa-adventure

A blocky, flat-shaded 3D adventure game built in Python with **Ursina Engine (Panda3D)**. Built to be extendable and friendly so that others can add new game mechanics and assets easily.

This project is designed so that anyone can create content and contribute to the game, either manually or through agentic coding.

## [Interactive Explorer's Guide](https://vhoudoverdov.github.io/mesa-adventure/)
The interactive Explorer's Guide lets you browse game assets in 3D!  The guide is automatically updated when new assets are added to the game or when existing assets change.

## Current Features

The game provides a number of assets like **Monsters**, **Biomes**, **Professions** (mining, fishing, etc.), **Dungeons**, and more.  These can be extended by others to create new assets for the game, like new monsters, weapons, professions, zones, and more!

Dungeons in mesa-adventure are 25-room roguelikes that have a different map each time.  One of the rooms contains an optional compass that helps you navigate the dungeon.

 * **Biomes**
    * Emerald Valley
    * Red Rock Mesa
    * Golden Prairie
    * Alpine Peaks
    * Boreal Taiga
 * **Monsters**
    * Skeleton
    * Skeleton Mage
    * Zombie
    * Badger
    * Bear
    * Dwarf
 * **Weapons & Magic**
    * Short Sword & Trident
    * Magic Bolt
 * **Dungeons**
    * The Sunken Tomb
    * Echoing Caverns

## Screenshots
![mesa-screenshot-1](screenshots/mesa-20261201-150204.png)
![mesa-screenshot-2](screenshots/mesa-20261201-150246.png)
![mesa-screenshot-3](screenshots/mesa-20261201-152234.png)
![mesa-screenshot-4](screenshots/mesa-20261201-155145.png)

## Project Structure (Extendable Python Ecosystem)

Engine-agnostic game logic is cleanly decoupled from Ursina 3D visuals and organized by domain so it is immediately clear where to add or modify monsters, weapons, spells, professions, zones, or UI:

```text
mesa-adventure/
├── main.py                      # Entry point (`python main.py`)
├── assets/                      # Extendable game content (logic + 3D visuals)
│   ├── monsters/                # Monster classes & 3D rigs (add new monsters here!)
│   │   ├── base.py              # Abstract `Monster` base class
│   │   ├── skeleton.py          # `Skeleton` (5 HP, melee)
│   │   ├── zombie.py            # `Zombie` (10 HP, slower shambling brute)
│   │   ├── mage.py              # `Mage` (jeweled crown, purple cape, ranged caster)
│   │   ├── loot_chest.py        # Breakable `LootChest` + bouncing `LootDropItem`s
│   │   └── visuals.py           # 3D monster rigs & `MONSTER_VISUAL_BUILDERS`
│   ├── weapons/                 # Physical weapons (`Weapon`, `ShortSword`, `WEAPON_CATALOG`)
│   ├── magic/                   # Magic attacks (`MagicAttack`, `MagicBolt`, `MagicProjectile`, `SpellSlot`, `MAGIC_CATALOG`)
│   ├── combat/                  # `CombatController`, `CombatEvent`, and `CombatVisualManager`
│   ├── professions/             # RPG `PlayerProfile`, `fishing` / `fishing_visuals`, `mining` / `mining_visuals`
│   └── npcs/                    # Simulated MMO wanderers (`mmo_sim.py`, `mmo_visuals.py`)
├── world/                       # Overworld biomes, sky/lighting, and 25-room roguelike Tomb
│   ├── overworld_data.py        # Terrain heightfield, biomes, bridges, colliders, overworld spawns
│   ├── overworld_scene.py       # Chunked 60 FPS flat-shaded 3D overworld renderer
│   ├── atmosphere.py            # Day/night sky dome, sun/moon/stars, lighting
│   ├── tomb_dungeon.py          # 25-room grid-embedded roguelike Sunken Sun Tomb generator
│   └── tomb_scene.py            # Batched 3D Tomb chamber renderer
├── core/                        # Player movement, 3-mode camera rig (`player.py`), and JSON saves (`save_data.py`)
├── ui/                          # Fog-of-war Map (`map_ui.py`) and 3D Catch Book (`catch_book.py`)
└── tests/                       # Unit tests (`python -m unittest discover -s tests -v`)
```

## Quick Start

### 1-Click Launch (Download ZIP)
1. Click **Code → Download ZIP** on GitHub and extract the folder.
2. Double-click **`Play Mesa Adventure.bat`** (Windows) or **`Play Mesa Adventure.command`** (macOS / Linux).
   - On the first run, it automatically creates `.venv`, installs dependencies, and launches the game.
   - Every launch after that opens straight into the game in under a second.

### Manual Setup (CLI)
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
