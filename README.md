# mesa-adventure

A blocky, flat-shaded 3D exploration, professions, and roguelike adventure sandbox built in Python with **Ursina Engine (Panda3D)**. Designed from the ground up to be lightweight, modular, and welcoming to extend—whether manually or with agentic coding.

## [Interactive Explorer's Guide (3D Wiki)](https://vhoudoverdov.github.io/mesa-adventure/)
Browse all **biomes**, **monsters & critters**, and **fishing, mining, and herbalism specimens** in an interactive 3D turntable viewer (including Shiny variants!). The Explorer's Guide is automatically updated.

---

## A Living, Emergent World

Beyond exploration and combat, `mesa-adventure` runs a lightweight, engine-agnostic living-world simulation (`core/emergence.py`):

- **24 Roaming Explorers, Rangers & Townsfolk:** Named personas roam all 13 biomes—casting fishing lines off bridges, strolling the cobbled lanes of Crownwatch Village, patrolling the Dark Forest, reacting to your catches, and chatting via procedural grammar (`core/dialogue_grammar.py`).
- **Travelers Who Actually Visit the Inn:** Overworld explorers periodically hike into **The Pinecrest Inn** to warm up by the hearth—and disappear from the overworld while visiting so they are never in two places at once.
- **NPC Moods, Memories, Relationships & Mini-Arcs:** Tavern regulars track moods, coin purses, short-term memories (like winning or losing Poker Dice against you), pairwise friendships & rivalries, and 3-stage personal projects that log milestones into a shared **World Event Log** and rumor mill.
- **Regional "World Pulse" Conditions:** Rotating biome-wide conditions (such as *Luminous Mist*, *Autumn Fish Run*, *Rich Ore Seams*, or *Goblin Hoarders*) ripple through tavern rumors and grant live gameplay bonuses in their active regions.
- **Dynamic Tavern Notice Board & Inn Pantry:** Pick up state-driven bounties and gathering notices on the inn's wooden Notice Board for copper payouts, or deliver fresh catches and herbs to Innkeeper Bramwell to restock the kitchen and set tonight's Daily Special.
- **Local Creature Ecosystem:** Nearby wildlife reacts naturally—frogs dart away from salamanders, nocturnal critters stir after dusk, and Taiga bears drift curiously toward glowing campfires at night.

---

## World Highlights

Explore a seamless, multi-biome overworld, **6 procedurally generated 25-room roguelike dungeons**, and a lively two-story tavern. *(Browse every zone, creature, and specimen in the [Explorer's Guide](https://vhoudoverdov.github.io/mesa-adventure/).)*

- **Biomes (13 Connected Zones):** Start in **Emerald Valley** facing **The Pinecrest Inn**, then roam across **Red-Rock Mesa**, **Dark Forest**, **Crownwatch Village**, **Alpine Peaks**, **Lantern Fen**, **Coral Cove**, **Mushroom Hollow**, **Obsidian Caldera**, and more—each with blended day/night skies, lighting, and landmarks.
- **The Pinecrest Inn:** A cozy two-story hub featuring a warm hearth, **Tavern Poker Dice**, **Under-Stairs Darts**, nightly lodging or permanent room deeds with a 25-slot **Personal Stash**, and 6 upstairs guest rooms with interactive doors and scenic exterior windows with adjustable curtains.
- **Monsters & Wildlife (26 Species):** Encounter passive critters and fierce guardians including **Skeletons**, **Mages**, **Zombies**, **Ogres & Ogre Mages**, **Pirates**, **Goblins & Orcs**, **Dwarven Miners**, **Red Salamanders**, **Taiga Bears**, and darker **Dark Forest Brown Bears**.
- **Professions & 3D Catch Book:** Level up **Fishing**, **Mining**, and **Herbalism** across 74 distinct 3D specimens—each with rare **Shiny** variants and size/weight records tracked in your 3D Catch Book.
- **Roguelike Dungeons (6 Themed 25-Room Labyrinths):** Delve into the **Sunken Sun Tomb**, **Echoing Caverns**, **Shattered Keep**, **Smuggler's Grotto**, **Sporecap Sanctum**, and **Ancient Tech Vault**—each newly generated per run with a hidden **Dungeon Compass** chest.

## Screenshots
![mesa-screenshot-1](screenshots/mesa-20261201-150204.png)
![mesa-screenshot-2](screenshots/mesa-20261201-150246.png)
![mesa-screenshot-3](screenshots/mesa-20261201-152234.png)
![mesa-screenshot-4](screenshots/mesa-20261201-155145.png)

---

## Architecture (Decoupled & Extendable)

Game simulation, AI, world math, professions, and emergence live in pure, engine-independent Python modules—cleanly separated from Ursina 3D renderers and UI so headless unit tests run in ~1 second and new content is easy to add:

```text
mesa-adventure/
├── main.py                      # Entry point (`python main.py`)
├── assets/                      # Game content (pure logic + 3D visual builders)
│   ├── monsters/                # 26 monster/critter classes & articulated 3D rigs
│   ├── weapons/ & magic/        # Melee weapons, spells & projectiles
│   ├── combat/                  # Combat controller, hitboxes & visual feedback
│   ├── professions/             # Fishing, Mining & Herbalism catalogs, logic & 3D models
│   ├── npcs/                    # 24 simulated overworld explorers + word-wrapped chat UI
│   └── tavern_dice.py / darts   # First-person tavern minigame engines
├── world/                       # Overworld biomes, atmosphere/lighting, dungeons & tavern
├── core/                        # Player & camera, emergence simulation, dialogue grammar, saves, updater
├── ui/                          # Maps & minimaps, 3D Catch Book, Inventory, Tavern UIs
├── wiki/                        # Auto-exported 3D Explorer's Guide (`python wiki/export.py`)
└── tests/                       # Fast headless unit test suite (`python -m unittest tests/test_mesa.py`)
```

---

## Quick Start

### 1-Click Launch
1. Get a copy of the project using either option:
   - **Download ZIP (no Git required):** Click **Code → Download ZIP** on GitHub and extract the folder anywhere on your computer.
   - **Clone with Git (recommended — enables in-game `[F5]` updates):** Run `git clone https://github.com/vhoudoverdov/mesa-adventure.git` in your terminal to pull the repository locally.
2. Open the extracted/cloned folder and double-click **`Play Mesa Adventure.bat`** (Windows) or **`Play Mesa Adventure.command`** (macOS / Linux).
   - On the first run, it automatically creates `.venv`, installs exact pinned dependencies from `requirements.lock`, and launches the game.
   - Every launch after that opens straight into the game in under a second.

### Manual Setup (CLI)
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

### Launch Options
```bash
python main.py                                  # Default: Emerald Valley facing The Pinecrest Inn
python main.py --tavern                         # Start directly inside The Pinecrest Inn
python main.py --biome dark_forest --time 12.5  # Explore the shaded medieval Dark Forest
python main.py --biome crownwatch               # Visit Crownwatch Village in the far Northeast
python main.py --tomb                           # Launch directly into a 25-room dungeon (--caverns, --keep, --grotto, --sanctum, --vault)
```

---

## Controls

| Key | Action |
| :--- | :--- |
| `W` / `A` / `S` / `D` | Move explorer relative to camera (`Shift` to sprint, `Space` to jump / reel / strike) |
| `Left-Click` / `J` | Attack with equipped weapon |
| `F` | Contextual Interact (Fish, Mine, Gather Herbs, Talk, Doors, Curtains, Notice Board, Enter/Exit Zones) |
| `R` | Tavern contextual action (Rooms & Lodging at Bramwell / Play Poker Dice with patrons) |
| `B` | Pitch an Explorer Camp (tent + glowing campfire) on clear dry land |
| `M` / `Tab` | Cycle Map (`Full Map` → `Top-Left Minimap` → `Off`) |
| `U` | Open Fast-Travel destination picker |
| `I` / `C` | Open 25-slot **Inventory** / 3D **Catch Book** |
| `G` / `K` | Cycle word-wrapped **Chat** (`Compact` → `Expanded` → `Off`) / Cycle Chat Tab (`All`, `Dialogue`, `Combat`) |
| `Y` | Wave to nearby explorers |
| `V` | Cycle camera (`3rd-Person` → `1st-Person` → `Isometric`) |
| `N` / `T` | Cycle sky time preset / Toggle day-night clock speed |
| `X` | Toggle enemy health bars (saved automatically) |
| `P` / `F5` | Save PNG screenshot / Check for game updates (`git pull` & restart) |
| `H` / `?` / `Esc` | Toggle HUD / Help overlay / Close overlay or quit |
