# `mesa-adventure` Agent Guide

Compact, always-relevant project reference for working cleanly in fresh conversations without relying on long chat history. For deep architectural dives, read the relevant chapter in the sibling `../mesa-adventure-docs/` repository on demand (do **not** proactively edit `mesa-adventure-docs` unless explicitly requested).

## 1. Environment & Commands
- **OS / Shell:** Windows PowerShell 5.1 — use `;` (never `&&` or `||`).
- **Python venv:** Always run `.venv\Scripts\python.exe` from the `mesa-adventure` repo root.
- **Unit tests (fast, headless, ~4s):**
  ```powershell
  .venv\Scripts\python.exe -m unittest tests/test_mesa.py
  ```
- **Off-screen startup & rendering smoke test (~40s):**
  ```powershell
  .venv\Scripts\python.exe -m unittest tests/test_smoke.py
  ```
- **Rebuild Wiki data (`wiki/data.json`):**
  ```powershell
  .venv\Scripts\python.exe -m wiki.export
  ```
- **Run game:** `.venv\Scripts\python.exe main.py`
- **PR & Merge (`prm`):** Follow the `prm` skill (`.agents/skills/prm/SKILL.md`). `gh` CLI is not installed; PR creation/squash-merge uses `git credential fill` + GitHub REST API.

## 2. Critical Codebase Invariants (Read Before Editing)
- **Always check target class definitions before calling methods.** Never guess method names (e.g., `Currency` has `format_short()` and module-level `format_copper(n)` in `core/currency.py` — not `.format()`).
- **`Monster.alive` is a read-only property (`self.hp > 0`).** To kill/despawn a monster, set `m.hp = 0` (and `m.removed = True`), never `m.alive = False`.
- **`Inventory` (`core/inventory.py`):** Slots live in `inv.active_bag.slots` (`inv.get_slot(idx)`, `inv.remove_slot(idx)`). Equipped items remain in their bag slot with `item.equipped = True`; toggle via `inv.equip_slot(idx)` and query via `inv.get_equipped(category, subtype)`.
- **Player Allies (`is_player_ally = True`):** Hired mercenaries and friendly summons share the zone monster list. They must be excluded from:
  - Player melee, nova, projectile, and ground-hazard damage (`assets/combat/controller.py`).
  - Tomb room clear counts (`TombRoomSpec.remaining_combat_monsters` in `world/tomb_dungeon.py`).
  - Note: `SummonSpell.spawn_summon(x, z, y)` takes `(x, z, y)` and returns `(monster, is_hostile)`.
- **Ursina UI & Colors:** Use `color.rgba32(r, g, b, a)` for 0–255 alpha (not `color.rgba()`), and `_ui_layer(ent, order)` with fixed bins so UI elements never Z-fight. Always exercise newly added UI `.show()` / `.refresh()` paths in an off-screen Ursina check before finishing.
- **Zero Z-Fighting on Blocky 3D Models:** Never place two different-colored boxes with overlapping dimensions on the same face plane (`abs(face1 - face2) < 0.006`). Common traps:
  - Headgear/hair vs. forehead (`oz_hat + sz_hat/2` must be `>= +0.012u` proud of `oz_head + sz_head/2`).
  - Scarves/collars/beards vs. head & torso/armor front faces.
  - Overlapping cross bars (stagger Z thickness by `>= 0.006u`).
  - Striped roofs, carpets, pennants, and humanoid shoulders (space arm pivots cleanly outside torso half-width).

## 3. Subsystem File Map
| Subsystem | Primary Files | Deep Docs (`../mesa-adventure-docs/`) |
| :--- | :--- | :--- |
| App loop, zoning, inputs | `main.py`, `core/player.py`, `core/chat_commands.py` | `01-architecture-and-loop.md` |
| Monsters, companions, visuals | `assets/monsters/` (`base.py`, `mercenary.py`, `visuals.py`) | `02-monsters-and-critters.md` |
| Combat, weapons, spells | `assets/combat/controller.py`, `assets/weapons/base.py`, `assets/magic/spells.py` | `03-weapons-spells-and-combat.md` |
| Professions, inventory, currency | `assets/professions/core.py`, `core/inventory.py`, `core/currency.py` | `04-professions-inventory-and-currency.md` |
| Overworld, tombs, interiors, props | `world/` (`overworld_scene.py`, `tomb_dungeon.py`, `temple_scene.py`, `statue_props.py`, `candle_props.py`, `bottle_props.py`) | `05-world-biomes-and-interiors.md` |
| Living world, NPCs, chat | `assets/npcs/` (`townsfolk.py`, `mmo_sim.py`, `mmo_visuals.py`) | `06-living-world-and-emergence.md` |
| UI, HUD, persistence, Wiki | `ui/` (`inventory_ui.py`, `mercenary_ui.py`, `buff_bar_ui.py`, `merchant_shop_ui.py`), `wiki/export.py` | `07-ui-persistence-wiki-and-tooling.md` |
| Items, rolls, economy | `assets/items/` (`catalog.py`, `magic_catalog.py`, `rolls.py`) | `08-items-randomization-and-economy.md` |
