# `mesa-adventure` Agent Guide

Router for fresh conversations. Domain checklists live in the skills (`../.agents/skills/`); deep architecture lives in the sibling `../mesa-adventure-docs/` chapters (read on demand; do **not** edit that repo unless explicitly asked). Feature-level invariants live in module docstrings (e.g. `core/elements.py`, `core/ko_pose.py`, `core/item_requirements.py`, `assets/monsters/mercenary.py`).

## 1. Environment
- **OS / Shell:** Windows PowerShell 5.1 — use `;` (never `&&` or `||`). Cap bulky output with `| Select-Object -First 40` / `-Last 30`.
- **Python:** always `.venv\Scripts\python.exe` from the repo root (`pytest` is **not** installed; use `unittest`).
- **Run game:** `.venv\Scripts\python.exe main.py`
- **Mechanics QA:** after adding or changing monsters, spells, items, recipes or zones run `.venv\Scripts\python.exe tools\qa\run_all.py` (money loops, walls, reachability, promise vs effect, sides, interrupted states, dead ends, monster behaviour, spells). Accept a deliberate exception in `tools/qa/baseline.json` with a reason.
- **Tests, wiki export, pre-PR pipeline:** see the `run-tests` skill. PR & squash-merge: the `prm` skill.
- Large files (>800 lines): search with `Select-String -Path <dir>\*.py -Pattern ...` (use `*.py` globs to avoid `__pycache__` errors), then read only a `±50` line slice.

## 2. Cross-cutting invariants not covered by a skill
- **Check target class definitions before calling methods.** Never guess names (e.g. `Currency` has `format_short()` and module-level `format_copper(n)` — not `.format()`).
- **`Inventory` & 5 armor slots:** slots live in `inv.active_bag.slots`; equipped items stay in their slot with `item.equipped = True`; use `inv.equip_slot(idx)` / `inv.get_equipped(category, subtype)`. Armor has 5 slots (`head`, `chest`, `legs`, `hands`, `feet`; `ARMOR_SLOT_NAMES`, `assets/items/handfoot_catalog.py`); new slot-aware code must handle all 5.
- **Lazy items (NOT in `ITEM_CATALOG`):** Cooking, Alchemy (`pot_*`/`rg_*`), Forgecraft (`min_*`/`fg_*`), Hides (`hide_*`), Spell Pages (`page_*`, disenchant-only; `core/spellbook.py`) and the drop-only and rare vendor familiars resolve via `get_item()` and intentionally stay out of `ITEM_CATALOG` and vendor pools. Never add one to a shelf, chest, ledger lot or Fence (familiar sources: `assets/items/pet_catalog.py`).
- **Memory & loading:** interiors/dungeons are built lazily via `ZoneSpec.scene_factory` and unloaded on exit — release buffers/lights via `world/mesh_utils.py`, destroy interior NPC nameplates on teardown, share one mesh per species with `instanceTo`, and throttle dense-node culling (~10 Hz). Camera is isometric-only. (Docs ch. 01 & 05)
- **Economy & emergence silence rule:** hourly zero-GPU sims (`core/market.py`, `core/item_market.py`, `core/auction_house.py`, `core/guilds.py`, `core/ecology.py`, `core/work_orders.py`, `core/inn_stations.py`, `core/caravans.py`) are owned by `EmergenceManager` and **never toast** (except Auction House `won`/`lost`/`sold` events drained by `main._update_auction_events`); they surface via NPC remarks, Chronicle tabs, or chat. Vendor prices flow through `core.economy.set_price_index_provider` (`item_market.price_multiplier_for_item`) and `set_active_vendor`; never hand-multiply `item.value_copper`. All deterministic rolls use `crc32` / `hash_stable` (never `hash()`). (Docs ch. 06 & 08)
- **World events & Blood Moon exclusions:** `OgreWarlord` (`core/world_events.py`, `WORLD_BOSS = True`) and Blood Moon undead (`core/blood_moon.py`, `bloodmoon~` id prefix) are never saved in `WorldData` and are skipped by `core/ecology.py` `sync_kills` (no respawn tickets). (Docs ch. 06)
- **Combat targeting, threat & afflictions:** `CombatController` uses `core/threat.py` (`choose_party_target`/`choose_enemy`) and party-wide monster targeting (`target_ally` / `_damage_party_ally`). Affliction spells live in `core/status_effects.py` (`SPELL_STATUS_KIND`, shared 3D glyphs in `ui/spell_fx_shapes.py`, 10×10 2D HUD icons in `ui/status_icons.py`); undead are immune to poison/sleep/dread and bosses/mercs/critters cannot be charmed. (Docs ch. 03 & 07)
- **Mercenaries:** while on a quest errand `active_mercenary` is None and hiring is refused (`core/merc_errand.py`); zone-entry remarks go through `main._schedule_zone_remark`. Persistence rules: `core/merc_roster.py`.
- **UI modals & discarding:** dragging/clicking a pack or merc-bag item into the world prompts `DiscardConfirmModal` (`ui/discard_confirm_modal.py`, registered with `ModalManager`); drops over item windows never discard. `HistoryBookUI.update()` is driven from `tick` because the Chronicle opens outside the library. (Docs ch. 07)
- **Crownwatch Catacombs:** keep castle wall dressing off the `SEALED_DOOR_POS` z-range, and guard the `fog_gate` import for the headless wiki.

### The Far Shore (expansion region)
A second region of the same world, reached only by Navigator Orlan's ship. Design: `../mesa-adventure-docs/09-second-world.md`.
- Anything at `x > farshore_data.SPLIT_X` is far side; `overworld_data` terrain queries dispatch on it. Don't build query arrays that straddle the split.
- Realm systems that act around the player (spawners, teleports, map layers) must check `farshore.is_far(x)`.
- Far-side content is tuned for level 60+.

## 3. Subsystem File Map
| Subsystem | Primary Files | Deep Docs (`../mesa-adventure-docs/`) |
| :--- | :--- | :--- |
| App loop, zoning, inputs | `main.py`, `core/player.py`, `core/chat_commands.py`, `core/zone_manager.py`, `world/mesh_utils.py` | `01-architecture-and-loop.md` |
| Monsters, companions, visuals, KO poses | `assets/monsters/` (`base.py`, `mercenary.py`, `visuals/<family>.py`), `core/leveling.py`, `core/ko_pose.py`, `core/merc_roster.py`, `core/merc_errand.py` | `02-monsters-and-critters.md` |
| Combat, weapons, spells, elements, status | `assets/combat/controller.py`, `assets/weapons/base.py`, `assets/magic/spells.py`, `core/elements.py`, `core/blocking.py`, `core/spell_targeting.py`, `core/threat.py`, `core/status_effects.py` | `03-weapons-spells-and-combat.md` |
| Professions, inventory, currency, quests | `assets/professions/` (`core.py`, `cooking.py`, `alchemy.py`, `forgecraft.py`), `core/inventory.py`, `core/currency.py`, `core/quests.py`, `core/story_quests.py`, `core/garden_plot.py`, `core/fish_pond.py`, `tools/sim_story_quests.py` (run after story-quest changes), `ui/cooking_ui.py`, `ui/catch_book.py` | `04-professions-inventory-and-currency.md` |
| Overworld, tombs, interiors, props | `world/` (`overworld_scene.py`, `tomb_dungeon.py`, `tomb_layouts.py`, `temple_scene.py`, `castle_scene.py`, `auction_hall_scene.py`, `shop_hall_scene.py`, `*_props.py`) | `05-world-biomes-and-interiors.md` |
| Far Shore region and voyage | `core/far_shore.py`, `world/farshore_data.py`, `world/farshore_props.py` | `09-second-world.md` |
| Living world, NPCs, emergence, events | `assets/npcs/` (`townsfolk.py`, `mmo_sim.py`, `explorer_gear.py`), `core/` (`emergence.py`, `guilds.py`, `ecology.py`, `living_dungeons.py`, `world_events.py`, `blood_moon.py`, `work_orders.py`, `inn_stations.py`, `caravans.py`) | `06-living-world-and-emergence.md` |
| UI, HUD, persistence, Wiki, simulators | `ui/` (`inventory_ui.py`, `character_screens.py`, `mercenary_ui.py`, `buff_bar_ui.py`, `status_icons.py`, `spell_fx_shapes.py`, `auction_house_ui.py`, `history_book_ui.py`), `wiki/export.py`, `tools/sim_economy.py`, `tools/sim_emergent_systems.py` | `07-ui-persistence-wiki-and-tooling.md` |
| Items, rolls, vendors, economy, auction | `assets/items/` (`catalog.py`, `magic_catalog.py`, `sword_catalog.py`, `handfoot_catalog.py`, `item_models_3d.py`, `rolls.py`), `assets/npcs/vendors.py`, `core/item_requirements.py`, `core/economy.py`, `core/market.py`, `core/item_market.py`, `core/auction_house.py` | `08-items-randomization-and-economy.md` |
