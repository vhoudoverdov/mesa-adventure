# Handoff: External Asset Studio & Two-Way YAML Workflow (mesa-adventure)

## Goal
Build an **external GUI tool** (outside the game runtime) that lets a user browse all existing `mesa-adventure` assets (items, monsters, spells, and profession specimens: fish, ores, herbs), inspect a detailed YAML representation of any asset, and click **"New from…"** to author new assets via a simplified inheritance + color-transform workflow.

### Core Architectural Principles
1. **External tool, zero game launch required:** Runs outside Ursina/Panda3D as a lightweight local web app (Python stdlib `http.server` backend + static browser UI), requiring no GPU or running game instance.
2. **Reuse existing catalogs and Wiki infrastructure:**
   - Pulls asset metadata and 3D primitive rigs directly from `wiki/export.py`'s existing headless in-memory Ursina/Panda3D shim.
   - Reuses the browser 3D viewer pattern from `wiki/index.html` and `wiki/app.js` for live rotatable previews.
3. **Single source of truth (no asset duplication):**
   - Existing Python-defined assets are **never** copied or redefined in YAML. They remain in their existing Python modules and are projected to detailed read-only YAML on demand.
   - Newly authored YAML assets live in `assets/custom/<category>/<id>.yaml` and are loaded into the existing runtime registries (`FISH_CATALOG`, `HERB_CATALOG`, `ITEM_CATALOG`, etc.) at import time—so the game, Catch Book, economy/market, save files, and `wiki/export.py` all consume one unified catalog.

## Status
Design & feasibility analysis complete; no code changes made yet.

---

## Asymmetric Two-Way YAML Model

The two directions are intentionally asymmetric so authors get full visibility without ever hand-editing 3D rig coordinates:

### 1. Inspect Direction (Verbose, Read-Only YAML)
Generated dynamically from the live Python catalog + `wiki/export.py` headless shim for any selected asset:
- Full stat block, biome/rarity/spawning metadata, and concrete RGB tuples (`body_rgb`, `fin_rgb`, `blade_rgb`, etc.).
- Optional expandable `rig:` section listing the introspected 3D primitive boxes (`position`, `scale`, `rotation`, `rgba`, `emissive`) for reference/debugging.
- **Not** meant to be round-tripped back into Python rig code (procedural animations and custom AI stay in Python).

### 2. Author Direction (Simplified, Saved YAML)
Created via **"New from…"** in the GUI. Inherits model/icon geometry from an existing asset (`extends: <base_id>`) and applies high-level overrides + HSV/tint/slot color transforms:

```yaml
type: fish
id: ember_carp
name: Ember Carp
extends: moonlight_carp
biome: caldera
rarity: rare
preferred_phases: [SUNSET, NIGHT]
lore: Glows like drifting hearth embers in thermal pools.
color_transform:
  hue_shift: 135          # degrees (-180..180); prefer HSV over raw RGB offsets
  saturation: 1.15        # multiplier
  brightness: 1.05        # multiplier
  tint: null              # optional { rgb: [r, g, b], strength: 0.0..1.0 }
  preserve_emissive: true # keeps glowing eyes/accents from washing out
  overrides:
    fin_rgb: [255, 232, 120]
```

---

## External GUI Workflow (`tools/asset_studio/`)

1. **Asset Browser (left pane):** Filterable list grouped by `Fish`, `Ores`, `Herbs`, `Items`, `Monsters`, and `Spells`, distinguishing built-in Python assets vs. custom YAML assets.
2. **Inspector + Live Preview (center/right):**
   - Interactive rotatable 3D preview rendered in the browser from the `wiki/export.py` box list (plus 2D icon preview for items).
   - Read-only verbose YAML view of the selected asset.
3. **"New from…" Editor:**
   - Pre-populates `extends: <selected_id>` and editable form controls for identity, stats, spawn/vendor flags, and lore.
   - **Color Transform controls:** `Hue Shift`, `Saturation`, `Brightness`, `Tint`, `Preserve Emissive`, optional `Scale`, and named slot color pickers (e.g., `body_rgb`, `belly_rgb`, `fin_rgb` for fish; `blade_rgb`, `trim_rgb`, `grip_rgb` for swords).
   - **60 FPS live preview:** Because the browser already has the base asset's exported primitive boxes, dragging sliders recolors/scales the 3D preview client-side in JS with zero Python/Ursina round-trips.
   - **Synced simplified YAML pane:** Updates live alongside form controls (and supports direct YAML editing).
4. **Validate & Save:**
   - Backend validates unique `id`, valid `biome`/`rarity`/enum values, and repo content rules (e.g., no real-world country names).
   - Writes `assets/custom/<category>/<id>.yaml` and reloads the in-memory index so the new asset appears immediately in the browser list.

---

## Domain Readiness & Codebase Integration Points

| Domain | Current Data Model | Integration Hook Needed | Scope Boundary |
| :--- | :--- | :--- | :--- |
| **Fish** | `FishSpecies` (`assets/professions/fishing.py`) | Add optional `visual_base: str \| None = None` and update `assets/professions/fishing_visuals.py` (e.g. `sid = species.visual_base or species.id` at the `mirage_koi`/`moonlight_carp` branch). | Full support (spawning already driven by `biome` + `rarity`). |
| **Herbs** | `HerbSpec` (`assets/professions/herbalism.py`) | Same `visual_base` fallback in `assets/professions/herbalism_visuals.py` if any species-ID branches exist. | Full support. |
| **Ores** | `DepositTypeInfo` / mineral specs (`assets/professions/mining.py`) | Same `visual_base` fallback in `assets/professions/mining_visuals.py`. | Full support. |
| **Spec-driven Items** | `SwordSpec`/`SwordVisual` (`sword_catalog.py`), `ArmorSpec` (`armor_catalog.py`), `MaceSpec` (`mace_catalog.py`), `ShieldSpec`, `TrinketSpec` | Register YAML-constructed specs into each catalog + `ITEM_CATALOG` and vendor/drop pools (`vendor_sold`). Icons & 3D held meshes already derive from the spec. | Full support for spec-driven families; legacy subclasses in `assets/items/catalog.py` and `ui/item_icon_variants.py` (`_Pen`) need an optional color-transform hook only if targeted later. |
| **Monsters** | `Monster` subclasses (`assets/monsters/*.py`) + `assets/monsters/visuals/*.py` | Dynamic variant subclass/factory inheriting stats from base species; apply post-build HSV/tint transform over `self._parts` (non-emissive `(Entity, rgb)` list already tracked by visuals like `GoblinVisual`) and root `scale`. Wire `native_biomes` / spawn tables. | Variants/recolors + stat overrides only; new AI or custom animations stay in Python. |
| **Spells** | `MagicAttack` subclasses (`assets/magic/spells.py`) | Parameterized clone factory for existing spell archetypes (damage, cooldown, element, `color_rgb`, `core_rgb`, `splash_radius`). | Parameterized variants only; novel mechanics (beams, summons, time magic) stay in Python. |

---

## Recommended Phased Implementation Plan

1. **Phase 0 — Shared Color Transform & YAML Loader Core (`core/color_transform.py`, `core/custom_assets.py`):**
   - Implement HSV (`hue_shift`, `saturation`, `brightness`), `tint`, and slot-override transform helpers (shared formula mirrored in JS for the browser preview).
   - Decide parser dependency: add `PyYAML` to the venv (true YAML) or use a strict YAML-subset / stdlib `tomllib` layer.
   - Add `assets/custom/` discovery + schema validation.
2. **Phase 1 — Vertical Slice: Fish + Swords + External Studio MVP (`tools/asset_studio/`):**
   - Add `visual_base` to `FishSpecies` and wire `assets/custom/fish/*.yaml` into `FISH_CATALOG` and `assets/custom/swords/*.yaml` into `SWORD_CATALOG` / `ITEM_CATALOG`.
   - Build `tools/asset_studio/server.py` (stdlib `http.server` exposing `/api/assets`, `/api/asset/<type>/<id>/yaml`, `/api/asset/<type>/<id>/rig`, `/api/save`) leveraging `wiki/export.py`'s headless shim.
   - Build the static frontend reusing `wiki/app.js`'s 3D viewer with Browse → Inspect Verbose YAML → "New from…" → Live HSV Sliders → Save.
   - Verify an authored `ember_carp.yaml` and custom sword appear in-game, in Catch Book / Inventory, and in `wiki/export.py`.
3. **Phase 2 — Remaining Professions & Spec-Driven Items:**
   - Extend loader + GUI forms to `herbs`, `ores`, `maces`, `armor`, `shields`, and `trinkets`.
4. **Phase 3 — Monster & Spell Variants:**
   - Add `Monster` variant factory + post-build `Entity`/`_parts` color/scale transform (with `preserve_emissive` toggle) and biome spawn registration.
   - Add parameterized `MagicAttack` variant factory for projectile/hazard archetypes.

---

## Constraints & Gotchas
- **Catalog guard tests:** Existing unit tests assert exact counts of built-in items/fish/herbs/monsters and enforce naming rules (e.g. no real-world country names in `test_magic_and_renowned_item_rolls_pricing_and_no_real_countries`). Keep built-in counts distinct from user-created `assets/custom/` entries (or add a dedicated `tests/test_custom_assets.py` that validates any custom YAML files present).
- **Save compatibility:** `PlayerProfile` and `Inventory` serialize by `id` / `species_id`. Custom YAML assets must be registered into catalogs **before** save loading, and IDs should be immutable once saved.
- **No duplicate renderer logic:** Keep the studio backend calling `wiki/export.py`'s shim rather than writing a second Ursina mock.
- **Environment:** Windows PowerShell 5.1 (`;` not `&&`), `.venv\Scripts\python.exe`, `unittest` (no `pytest`). Do not update `mesa-adventure-docs` unless explicitly requested.

## Verification
```powershell
.venv\Scripts\python.exe -m unittest -q -f -b tests/test_professions.py
.venv\Scripts\python.exe -m unittest -q -f -b tests/test_items.py
.venv\Scripts\python.exe -m unittest -q -b tests/test_mesa.py
.venv\Scripts\python.exe wiki/export.py --out wiki/data.json
```
Once `tools/asset_studio/` exists, add `tests/test_custom_assets.py` covering YAML round-trip/validation, color-transform math, `visual_base` inheritance, and catalog registration.
