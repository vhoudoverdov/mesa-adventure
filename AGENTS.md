# `mesa-adventure` Agent Guide

Router for fresh conversations. Domain checklists live in the skills (`../.agents/skills/`); deep architecture lives in the sibling `../mesa-adventure-docs/` chapters (read on demand; do **not** edit that repo unless explicitly asked). Feature-level invariants live in module docstrings (e.g. `core/elements.py`, `core/ko_pose.py`, `core/item_requirements.py`, `assets/monsters/mercenary.py`).

## 1. Environment
- **OS / Shell:** Windows PowerShell 5.1 — use `;` (never `&&` or `||`). Cap bulky output with `| Select-Object -First 40` / `-Last 30`.
- **Python:** always `.venv\Scripts\python.exe` from the repo root (`pytest` is **not** installed; use `unittest`).
- **Run game:** `.venv\Scripts\python.exe main.py`
- **Tests, wiki export, pre-PR pipeline:** see the `run-tests` skill. PR & squash-merge: the `prm` skill.
- Large files (>800 lines): search with `Select-String -Path <dir>\*.py -Pattern ...` (use `*.py` globs to avoid `__pycache__` errors), then read only a `±50` line slice.

## 2. Skills (load only the matching one)
`manage-monsters`, `manage-spells`, `manage-biomes`, `manage-items`, `manage-professions`, `construct-buildings`, `texture-surfaces`, `add-game-content` (3D Z-fighting rules, UI layering), `run-tests`, `prm`.

## 3. Cross-cutting invariants not covered by a skill
- **Check target class definitions before calling methods.** Never guess names (e.g. `Currency` has `format_short()` and module-level `format_copper(n)` — not `.format()`).
- **`Inventory`:** slots live in `inv.active_bag.slots`; equipped items stay in their slot with `item.equipped = True`; use `inv.equip_slot(idx)` / `inv.get_equipped(category, subtype)`.
- **Memory & loading:** interiors/dungeons are built lazily via `ZoneSpec.scene_factory` and unloaded on exit — release buffers/lights via `world/mesh_utils.py`; share one mesh per species with `instanceTo`; throttle dense-node culling (~10 Hz). Camera is isometric-only. See docs chapter 01.
- **Catalog swords:** 30 spec-driven swords live in `assets/items/sword_catalog.py` (`SwordSpec`/`SwordVisual`/`EdgeSpec`); art is generated from `SwordVisual` in `ui/inventory_ui.py`, `assets/monsters/visuals/equipment.py` and `wiki/export.py`. Rare elemental edges are stored as `stats["<Element> Damage"]` (see `core/elements.py`). Renowned/Sacred have `vendor_sold=False`.
- **Living market:** `core/market.py` is a zero-GPU hourly NPC gather/craft/trade sim owned by `EmergenceManager.market`; vendor prices pick up its index only via `core.economy.set_price_index_provider` (installed in `main.py`). Price changes are never toasted: NPCs mention them in passing (`remark_for`, `npc_aside`).
- **Ecology:** `core/ecology.py` (owned by `EmergenceManager.ecology`) keeps shared monster/fish/herb/mineral guild pools with a food web and WorldCalendar seasons (`core/history.py` `SEASONS`). It is hourly and non-graphical; it feeds node regrowth, fish/mineral roll weights, monster respawn tickets (`tick_ecology_spawns` in `main.py`) and market supply/demand. Professions reach it via `active_ecology()` (None = neutral). See docs ch. 06 Recipe F.
- **Dweller / Crownwatch Catacombs:** `Dweller` (`assets/monsters/dweller.py`, level 90+ end-game Zombie variant; `DwellerVisual` subclasses `ZombieVisual` via class-level palette/scale/eye hooks) populates the `crownwatch_catacombs` tomb theme (`world/tomb_dungeon.py`), entered from the castle Undercroft gate (`SEALED_DOOR_POS` -> `enter_dungeon`) and exited via `CATACOMBS_RETURN_SPAWN` in `exit_tomb`. Keep castle wall dressing off the gate's z-range.
- **Alchemy:** fifth (secondary) profession sharing the campfire window with Cooking (`ui/cooking_ui.py` `mode`, `Tab` switches). `assets/professions/alchemy.py` holds herb/reagent **aspects**, the 43-potion `POTION_CATALOG`, `match_potion` (most specific recipe wins) and `brew`; tier = solvent (Spring Water Tincture, Distilled Spirit Elixir), Quintessence = the shiny equivalent. Potions are lazy `pot_*`/`rg_*` items (`assets/items/alchemy_items.py`, NOT in `ITEM_CATALOG`; vendor reagents are appended to the apothecary stock). Buffs ride `PlayerEffectManager.apply_potion` with signed `resist_mods`, `spell_cd_mult`, `invisible`, `shiny_bonus` etc.; every potion (and the Healing Potion) has a use-cooldown group, never sickness. Emergence: `elixirs` market good (Mireille/Maren/Halvar craft it), `brew_quint` pulses, `#alchemy_rumor#`, monster reagent drops. See docs ch. 04 §2.5 and the `manage-professions` skill.
- **Lazy items:** cooking items (`assets/items/cooking_items.py`) are resolved by `get_item()` and are intentionally NOT in `ITEM_CATALOG`.

## 4. Subsystem File Map
| Subsystem | Primary Files | Deep Docs (`../mesa-adventure-docs/`) |
| :--- | :--- | :--- |
| App loop, zoning, inputs | `main.py`, `core/player.py`, `core/chat_commands.py`, `core/zone_manager.py`, `world/mesh_utils.py` | `01-architecture-and-loop.md` |
| Monsters, companions, visuals, KO poses | `assets/monsters/` (`base.py`, `mercenary.py`, `dweller.py`, `visuals/<family>.py`), `core/leveling.py`, `core/ko_pose.py` | `02-monsters-and-critters.md` |
| Combat, weapons, spells, elements | `assets/combat/controller.py`, `assets/weapons/base.py`, `assets/magic/spells.py`, `core/elements.py`, `core/blocking.py`, `core/spell_targeting.py` | `03-weapons-spells-and-combat.md` |
| Professions, inventory, currency, quests | `assets/professions/core.py`, `core/inventory.py`, `core/currency.py`, `core/quests.py`; Cooking: `assets/professions/cooking.py`, `assets/items/cooking_items.py`, `ui/cooking_ui.py`; Alchemy: `assets/professions/alchemy.py`, `assets/items/alchemy_items.py`, `ui/alchemy_icons.py` | `04-professions-inventory-and-currency.md` |
| Overworld, tombs, interiors, props | `world/` (`overworld_scene.py`, `tomb_dungeon.py`, `temple_scene.py`, `statue_props.py`, `candle_props.py`, `bottle_props.py`, `castle_scene.py` + `castle_royals.py` for the Crownwatch throne dais: seated King/Queen, guards, braziers) | `05-world-biomes-and-interiors.md` |
| Living world, NPCs, chat | `assets/npcs/` (`townsfolk.py`, `mmo_sim.py`, `mmo_visuals.py`) | `06-living-world-and-emergence.md` |
| UI, HUD, persistence, Wiki | `ui/` (`inventory_ui.py` Character window, `character_screens.py`, `mercenary_ui.py`, `buff_bar_ui.py`, `spell_fx_shapes.py`, `merchant_shop_ui.py`), `wiki/export.py` | `07-ui-persistence-wiki-and-tooling.md` |
| Items, rolls, requirements, economy | `assets/items/` (`catalog.py`, `magic_catalog.py`, `rolls.py`), `core/item_requirements.py`, `core/economy.py` (fair values), `core/market.py` (background NPC trade sim / live price index) | `08-items-randomization-and-economy.md` |
