# `mesa-adventure` Agent Guide

Compact, always-relevant project reference for working cleanly in fresh conversations without relying on long chat history. For deep architectural dives, read the relevant chapter in the sibling `../mesa-adventure-docs/` repository on demand (do **not** proactively edit `mesa-adventure-docs` unless explicitly requested).

## 1. Environment, Quiet Testing & Context Conservation
- **OS / Shell:** Windows PowerShell 5.1 — use `;` (never `&&` or `||`), and cap bulky shell output with `| Select-Object -First 40` or `| Select-Object -Last 30`.
- **Python venv:** Always run `.venv\Scripts\python.exe` from the `mesa-adventure` repo root (`pytest` is **not** installed; use built-in `unittest`).
- **Targeted subsystem unit tests during iteration (~0.2–0.6s, 3-line output):**
  ```powershell
  .venv\Scripts\python.exe -m unittest -q -f -b tests/test_<subsystem>.py   # or add -k <keyword>
  ```
  *(Modules: `test_world_biomes.py`, `test_dungeons_interiors.py`, `test_monsters_companions.py`, `test_combat_spells.py`, `test_items_economy.py`, `test_professions.py`, `test_living_world_tooling.py`.)*
- **Full headless unit test suite (aggregates all 7 suites, ~4.5s):**
  ```powershell
  .venv\Scripts\python.exe -m unittest -q -b tests/test_mesa.py
  ```
- **Off-screen startup & rendering smoke test (~40s):**
  ```powershell
  .venv\Scripts\python.exe -m unittest -q -b tests/test_smoke.py
  ```
- **Rebuild Wiki data (`wiki/data.json`):**
  ```powershell
  .venv\Scripts\python.exe -m wiki.export
  ```
- **Run game:** `.venv\Scripts\python.exe main.py`
- **Narrow Domain Skills (`../.agents/skills/`):** Load only the matching skill for the task: `manage-monsters`, `manage-spells`, `manage-biomes`, `manage-items`, `manage-professions`, `construct-buildings` (building & roof orientation), `texture-surfaces` (staggered masonry, brick, shingle & flagstone surface relief), `run-tests`, `add-game-content` (3D Z-fighting rules), and `prm` (PR & squash-merge via the installed, authenticated `gh` CLI: `gh pr create` + `gh pr merge --squash --delete-branch`; `gh` can also read repos, PRs, and files, including the private `mesa-adventure-docs`).
- **Search First, Slice Only (>800-line files):** Never read large files (`world/overworld_scene.py` ~3.7k lines, `main.py` ~3.5k, `wiki/export.py` ~2.6k, `assets/combat/controller.py` ~2.3k, `assets/magic/spells.py` ~2.3k, `assets/monsters/visuals/<family>.py` ~800–2.1k) without a target. Find line numbers first (`Select-String -Path assets\monsters\visuals\*.py -Pattern 'class Foo|def bar'` — always use `*.py` globs to avoid `__pycache__` access-denied errors), then read only that `±50` line slice.

## 2. Critical Codebase Invariants (Read Before Editing)
- **Always check target class definitions before calling methods.** Never guess method names (e.g., `Currency` has `format_short()` and module-level `format_copper(n)` in `core/currency.py` — not `.format()`).
- **Shield taxonomy:** Shields are `Item > Armor > Shield` (off-hand armor, not weapons). `ShieldItem.taxonomy_category` is `"armor"` (used by `taxonomy_path` and the Wiki `category` filter), while the runtime `category` stays `"shield"` so inventory/equip/sheath logic is unchanged.
- **`Monster.alive` is a read-only property (`self.hp > 0`).** To kill/despawn a monster, set `m.hp = 0` (and `m.removed = True`), never `m.alive = False`.
- **`Inventory` (`core/inventory.py`):** Slots live in `inv.active_bag.slots` (`inv.get_slot(idx)`, `inv.remove_slot(idx)`). Equipped items remain in their bag slot with `item.equipped = True`; toggle via `inv.equip_slot(idx)` and query via `inv.get_equipped(category, subtype)`.
- **Player Allies (`is_player_ally = True`):** Hired mercenaries and friendly summons share the zone monster list. They must be excluded from:
  - Player melee, nova, projectile, and ground-hazard damage (`assets/combat/controller.py`).
  - Tomb room clear counts (`TombRoomSpec.remaining_combat_monsters` in `world/tomb_dungeon.py`).
- **Mercenary ranged AI:** Ranged-weapon / charged-staff mercenaries hold firing range (`Mercenary.ranged_standoff_range()`); when out of ammo or staff charges they auto-swap to a carried melee weapon via `Mercenary.swap_to_melee_weapon()` (logic in `CombatController._update_player_ally`). Mercenary tests must strip carried melee weapons to assert the no-fallback case.
  - Note: `SummonSpell.spawn_summon(x, z, y)` takes `(x, z, y)` and returns `(monster, is_hostile)`.
- **Mercenaries (`assets/monsters/mercenary.py`):** three hireables in `MERCENARY_CATALOG` (Torvald `merc_barbarian`, Vex `merc_rogue`, Fennick `merc_hedge_mage`; his miscast/brilliance log lines and quirk speech are deliberately sparse — `take_log_flavor()` / `_take_speech_flavor()` throttles, mechanics unaffected); their `MONSTER_LEVEL_XP` entries grant 0 XP and one is hired at a time. Locked `LootChest`s are only opened by Vex/Fennick or `LockSpell`s (`adept_fiddle`, `wizard_disengage`); every attempt springs the trap.
- **Item requirements (`core/item_requirements.py`):** level/stat requirements are *derived* from the `InventoryItem` (rarity floor Common 1-5 / Magic 5+ / Renowned 10+ / Sacred 20+, plus power, subtype and rolled `spell_id`; `EXPLICIT_REQUIREMENTS` pins signature items) — never stored, so no save migration. `Inventory.equip_slot` enforces them only when the owner set `inv.requirement_provider` (`PlayerProfile.bind_requirements()`, `Mercenary.__init__`); stats checked = baseline 10 + allocated points + *other* equipped gear (no temporary buffs). Mercenaries have their own `Mercenary.progress` (`core.leveling.CharacterProgression`: level/XP/points auto-spent on `MERC_STAT_FOCUS`; hires and pre-leveling saves start at `MERC_START_LEVEL = 5`); use `merc.char_level` (`Monster.level` is the XP difficulty tier) and `merc.set_char_level()` in tests.
- **Leveling & quests:** character level/XP/`unspent_stat_points`/`allocated_stats` live on `PlayerProfile` (`core/leveling.py` owns the curve and `scaled_monster_xp`); new species should get a `MONSTER_LEVEL_XP[species_id] = (level, base_xp)` entry (otherwise an HP/damage estimate is used). `TavernNotice` is an alias of `core.quests.Quest`; the `QuestLog` is persisted in `save.json["quest_log"]`.
- **KO collapse (`core/ko_pose.py`):** player and the 3 mercenaries randomly play `"kneel"` (knees -> face-plant) or `"fallback"` (backward fall) via `compute_ko_pose`/`apply_ko_pose` (rigs need `body_pivot`, `leg_*`, `arm_*` pivots). The respawn prompt waits for `CombatController.ko_ready`; fallen mercs linger `MERC_CORPSE_LINGER`s before `removed`; slain summons use the existing `begin_summon_dissipate()` shrink.
- **Holy mace spells (mace-only):** `apprentice_holy_bolt`, `adept_holy_bolt` (`damage_type="holy"`, plain damage for now; fast straight "spear" bolts, `projectile_style="spear"`) and `archmage_smite` (50% instant KO of ONE small undead in `SMITE_TARGET_SPECIES`; Dread Skull/wraiths immune; display name "Archwizard's Smite"). Listed in `MACE_ONLY_SPELL_IDS` (`assets/items/rolls.py`): only Magic+ maces roll them (via `MACE_BENEFICIAL_CHARGE_SPELL_POOL`), never wands/staves/armor/trinkets, and Fennick's grimoire skips them. Cast with the mace right-click tap -> `CombatController.try_invoke_mace_spell(..., facing_deg, monsters)` -> `_invoke_mace_holy_spell` (auto-targets in front; smite resolves instantly, emits `smite` event then `kill`). FX: `_MagicProjectileVisual` spear, `_SmiteVisual` (white cross over head, then white body glow); Wiki fx `holy_spear`/`holy_flash`/`smite_cross`/`smite_glow`.
- **Elements (`core/elements.py`):** every spell has `.element` (derived from `damage_type`; `SPELL_ELEMENT_OVERRIDES` in `assets/magic/spells.py` covers buffs/wards/summons/time magic; plain `"magic"` = neutral Arcane). Tidal=water, Holy/Smite=holy, Void/Entropic Decay=shadow, Chain Lightning/Nova/Adept's Bolt=lightning, Spore Bolt=nature. Monster weaknesses/resistances live in `FAMILY_AFFINITY` + per-species `SPECIES_AFFINITY` (multipliers: weak 1.5, very weak 2.0, resist 0.5, near-immune 0.25; a monster can have zero or more). `CombatController._elemental_scale` (-> `apply_elemental_hit`) scales player/ally spell hits at the bolt, nova, void-hazard and ally-nova sites; holy additionally *Turns* weak Undead (flee) and *Banishes* Fiends (strips enrage/haste/bless/wards + slow). New damaging spell/species: set `damage_type` to an element word and add affinity rows; Time affinity has no damage: `Monster.time_affinity` scales Stop duration and Slow duration + strength (Unwind and buffs ignore it). Wiki exports `element` / `weaknesses` / `resistances`.
- **Shield blocking & ally spells:** a shield only mitigates damage while raised (`core/blocking.py`, `block_chance(dex)`); beneficial charged spells can target allies via `core/spell_targeting.py`. Maces roll beneficial-only spells; cast with a right-click tap.
- **Memory & loading rules:** interiors/dungeons are built lazily through `ZoneSpec.scene_factory` and unloaded on exit (`unload_on_exit`, `on_unload`) — new scenes must release buffers/lights via `world/mesh_utils.py`; share one mesh per species with `instanceTo` for repeated world nodes; keep per-frame culling of dense node sets throttled (~10 Hz). The camera is **isometric-only** (`CameraRig.MODES = ("isometric",)`).
- **Cooking items are lazy:** `assets/items/cooking_items.py` (`COOKING_ITEM_CATALOG`, `ing_*`, `dish_*`, `dish_*_mw`) is resolved by `get_item()` and is intentionally NOT in `ITEM_CATALOG` (current counts: 67 monsters, 40 spells, 237 items, 13 biomes, 128 unit tests).
- **Ursina UI & Colors:** Use `color.rgba32(r, g, b, a)` for 0–255 alpha (not `color.rgba()`), and `_ui_layer(ent, order)` with fixed bins so UI elements never Z-fight. Always exercise newly added UI `.show()` / `.refresh()` paths in an off-screen Ursina check before finishing.
- **Zero Z-Fighting on Blocky 3D Models:** Never place two different-colored boxes with overlapping dimensions on the same face plane (`abs(face1 - face2) < 0.006`). Common traps:
  - Headgear/hair vs. forehead (`oz_hat + sz_hat/2` must be `>= +0.012u` proud of `oz_head + sz_head/2`).
  - Scarves/collars/beards vs. head & torso/armor front faces.
  - Overlapping cross bars (stagger Z thickness by `>= 0.006u`).
  - Striped roofs, carpets, pennants, and humanoid shoulders (space arm pivots cleanly outside torso half-width).
  - When adding or modifying 3D models, consult `../.agents/skills/add-game-content/SKILL.md` and run `unittest -q -f -b -k coplanar_z_fighting tests/test_monsters_companions.py` after `python -m wiki.export`.

## 3. Subsystem File Map
| Subsystem | Primary Files | Deep Docs (`../mesa-adventure-docs/`) |
| :--- | :--- | :--- |
| App loop, zoning, inputs | `main.py`, `core/player.py`, `core/chat_commands.py`, `core/zone_manager.py`, `world/mesh_utils.py` | `01-architecture-and-loop.md` |
| Monsters, companions, visuals | `assets/monsters/` (`base.py`, `mercenary.py`, `visuals/<family>.py`), `core/leveling.py` | `02-monsters-and-critters.md` |
| Combat, weapons, spells | `assets/combat/controller.py`, `assets/weapons/base.py`, `assets/magic/spells.py`, `core/blocking.py`, `core/spell_targeting.py` | `03-weapons-spells-and-combat.md` |
| Professions, inventory, currency, quests | `assets/professions/core.py`, `core/inventory.py`, `core/currency.py`, `core/quests.py`; Cooking: `assets/professions/cooking.py` (50 dishes, recipes, odds), `assets/items/cooking_items.py` (ingredient/dish items, looked up lazily by `get_item`, NOT in `ITEM_CATALOG`), `ui/cooking_ui.py` (campfire window) | `04-professions-inventory-and-currency.md` |
| Overworld, tombs, interiors, props | `world/` (`overworld_scene.py`, `tomb_dungeon.py`, `temple_scene.py`, `statue_props.py`, `candle_props.py`, `bottle_props.py`) | `05-world-biomes-and-interiors.md` |
| Living world, NPCs, chat | `assets/npcs/` (`townsfolk.py`, `mmo_sim.py`, `mmo_visuals.py`) | `06-living-world-and-emergence.md` |
| UI, HUD, persistence, Wiki | `ui/` (`inventory_ui.py` (hosts the Character window: Inventory/Equipment/Character/Quest tabs), `character_screens.py` (tab strip + Equipment/Stats/Quest pages),  `mercenary_ui.py` (`[O]` merc inventory is standalone from `[I]`; Inventory / Equipment / Character tab buttons swap in an `EquipmentPage` or a `StatsPage` fed by `core/monster_effects.py`), `buff_bar_ui.py`, `spell_fx_shapes.py` (single source of truth for spell FX shared by monster & player auras), `merchant_shop_ui.py`), `wiki/export.py` | `07-ui-persistence-wiki-and-tooling.md` |
| Items, rolls, economy | `assets/items/` (`catalog.py`, `magic_catalog.py`, `rolls.py`) | `08-items-randomization-and-economy.md` |
