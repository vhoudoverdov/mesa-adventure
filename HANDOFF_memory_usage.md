# Handoff: Runtime Memory & Load-Time Reduction (mesa-adventure)

## Problem
Game RSS is >1 GB and startup is slow. Goal: characterize memory, then reduce it via selective load/unload and other strategies.

## Status
Analysis only (code read, no profiling run, no code changes). Findings below are inferred from code and docs (`mesa-adventure-docs/01-architecture-and-loop.md` §6, `05-world-biomes-and-interiors.md`, `main.py`).

## Key Findings
- Asset files total ~1.5 MB, so memory is procedural geometry plus Python/Panda3D objects, not textures or audio.
- `main.py` L169–231 builds all 8 scenes at startup: `WorldScene`, `TombScene`, `TavernScene`, `LibraryScene`, `TempleScene`, `FortressScene`, `BellShrineScene`, `CastleScene`. `zones.set_only_active_scene()` (L1136, 1203, 1305, 1347) only toggles visibility; nothing is ever freed. This is the likely main cause of both memory and load time.
- Overworld: 36 terrain chunks and 34u prop chunks, each merged via `combine(auto_destroy=True)` (`WorldScene._static_parent`). "Streaming" is visibility culling only (props 58u, terrain 96u); chunks are never freed.
- Batching reduces draw calls, not memory. Flat-shaded normals (unshared vertices) and blocky many-box props inflate vertex data.
- Other contributors (unconfirmed): monster rigs, `MMOSimulator`/`MMOVisuals` NPC objects, Wiki/catalog data, unbounded caches (`lru_cache`/`_CACHE` in `world/atmosphere.py`, `cross_stitch_art.py`, `fog_gate.py`, `overworld_data.py`).

## Recommended Plan (in order)
1. **Measure.** Add `core/profiling.py`, enabled via `MESA_PROFILE=1`:
   - RSS (`psutil`, may need installing in the venv) and `tracemalloc` deltas around each scene constructor in `main.py`.
   - Panda3D stats: `render.analyze()`, prepared-objects and vertex-data counts, entity/NodePath census per scene.
   - `perf_counter` timing per startup phase.
   - Optionally add a memory budget assertion to `tests/test_smoke.py`.
2. **Lazy-build interior scenes** on first entry via a `zones.get_scene(zone_id)` factory, not at startup.
3. **Unload interiors on exit** (destroy the scene root). Optionally keep a 1-scene LRU. Tombs can be regenerated from their seed.
4. **True overworld chunk streaming.** Build and destroy prop and terrain chunks by distance with hysteresis (e.g. build 70u, free 110u). Build at most 1 chunk per frame. Requires deterministic per-chunk generation (the heightfield and seed approach in `overworld_data.py` looks suitable).
5. **Cut vertex data.** Strip hidden faces, use `Mesh` instead of an `Entity` per box, `instanceTo` for repeated props, LOD or skip small props at distance, `flattenStrong()`, and free build-time spec lists (`del` plus `gc.collect()`).
6. **Pool and bound.** Pool monsters, projectiles, FX and NPC visuals. Confirm despawned rigs are actually released. Put `maxsize` on caches.
7. **Load time.** Cache generated world data to disk, spread builds over frames behind a loading screen, and profile with `cProfile`.

## Constraints / Gotchas
- Windows PowerShell 5.1 only (use `;`, not `&&`). Run via `.venv\Scripts\python.exe`; use `unittest`, not pytest.
- Don't read the big files end-to-end (`world/overworld_scene.py`, `main.py`, etc.). Use `Select-String` for line numbers, then read slices.
- Respect the invariants in `AGENTS.md`: `_set_enabled` guard, dirty-check `Text.text`, no raw `PointLight`s, no Z-fighting.
- Don't update `mesa-adventure-docs` unless the user asks.

## Verification
```powershell
.venv\Scripts\python.exe -m unittest -q -b tests/test_mesa.py     # ~4.5s
.venv\Scripts\python.exe -m unittest -q -b tests/test_smoke.py    # ~40s, offscreen startup and all scenes
```
Compare per-scene RSS and startup time before and after each step. Use the `prm` skill to ship.

## Open Questions
- Is a brief loading hitch on first entry into an interior acceptable?
- Target memory budget and load time?
- Is `psutil` acceptable as a dev dependency?

## Implementation Notes

### High-Impact Addition (Missed in Handoff)
Clear Ursina Mesh Python vertex buffers after generate() (and/or use vertex_buffer): Ursina's Mesh.generate() uploads geometry into Panda3D's C++ GeomVertexData, but never clears mesh.vertices, mesh.normals, mesh.colors, mesh.uvs, or mesh.triangles. Every batched chunk in _batch_static_bucket, _build_terrain_chunks, _build_water_chunks, tomb_scene.py, and every interior scene keeps huge Python lists of Vec3/Color objects resident in RAM forever.
Clearing those Python lists on static=True meshes immediately after generate() is a low-risk, zero-visual-change win across every scene.
Longer term, Ursina's Mesh.generate() already supports a packed vertex_buffer (raw NumPy float32 bytes), which avoids allocating millions of temporary Vec3/Color Python objects altogether and cuts both peak RAM and build time.

### Evaluation of Steps 2–7
- Step 2: Lazy-build interior scenes — Strong Yes (Highest Priority)
main.py eagerly constructs all 7 interior scenes and generates all eight 25-room TombDungeon instances (200 rooms of specs/monsters/ore) at startup.
Improvement: Lazy-generate the TombDungeon instances on first entry too, not just TombScene.
Couplings to handle cleanly:
ZoneSpec currently stores an eager scene instance; extend it with an optional scene_factory and get_scene(zone_id) / unload_scene(zone_id) on ZoneRegistry.
TavernDiceVisuals and TavernDartsVisuals parent directly to self.tavern_scene.root at startup — they must be created/destroyed alongside TavernScene.
Direct self.<x>_scene accesses in main.py (tomb_scene.active_world, fortress_scene.sync_chest(), bell_shrine_scene.ring_bell(), bell_shrine_scene.sync_level_visibility()) and tests/test_smoke.py need property/accessor backing or guards so lazy scenes stay compatible with tests.
- Step 3: Unload interiors on exit — Yes, with 3 Important Corrections
Do not regenerate TombDungeon from seed on exit/re-entry. TombDungeon holds cleared rooms, defeated monsters, mined ore, opened chests, and room_history (Wizard's Unwind). TombScene already renders only one room at a time (self._room_root). Destroying self._room_root on tomb exit frees 100% of tomb 3D geometry while preserving all dungeon progress.
Keep *WorldData alive; destroy only *Scene. BellShrineWorldData (tracks level="lower" when entering/exiting Desecrated Fane), FortressWorldData (chest state), and TavernWorldData (lodging/visiting explorer) are tiny pure-Python objects. Keeping them alive preserves all state across scene unloads.
Destroying only scene.root will leak UI entities. TavernScene, LibraryScene, and TempleScene attach self.ui_root (PlateGroup) to camera.ui, not self.root. Every scene needs an explicit destroy() method that tears down both self.root and self.ui_root (plus any minigame visuals).
- Step 4: True overworld chunk streaming — Major Architectural Caveat
Terrain & water chunks (_build_terrain_chunks, _build_water_chunks) are already pure functions of (cx_i, cz_i) and are straightforward to build/destroy on demand with hysteresis.
Prop chunks are NOT per-chunk deterministic. _populate_props (~6,200 lines) builds landmarks and biomes in world coordinates (Castle, Crownwatch Village, Faire, Fen Boardwalk, Dark Forest) that span multiple 34u chunks, share sequential rng state, and populate animated lists (_campfire_fx, _dark_forest_night_lanterns, _astral_monoliths, _crystal_ball_swirls). Rewriting all of _populate_props into (gx, gz) chunk generators would be a massive, fragile refactor.
Better approach: Pair this with Step 7's per-chunk disk cache (Panda3D .bam files or packed NumPy buffers per (gx, gz) chunk). You keep _populate_props intact to generate/cache the chunks once (or on version mismatch), and at runtime stream only nearby prop chunks in/out from disk!
- Step 5: Cut vertex data — Selectively Yes (Watch FPS Trade-offs)
Good: Replace temporary Entity(model="cube") + combine(auto_destroy=True) + second mesh.generate() in _batch_static_bucket with a lightweight box-batcher that writes directly to a packed Mesh(vertex_buffer=...) (eliminates thousands of temporary Ursina Entity + Panda3D NodePath allocations and the double normal-recomputation pass).
Caution on instanceTo: Panda3D instanceTo breaks static batching and adds a draw call per instance (unless using custom hardware-instancing shaders), which can hurt FPS in dense forests/villages. Keep static props batched into chunk meshes.
Low value: flattenStrong() is mostly redundant on buckets already combined into 1–2 GeomNodes; hidden-face stripping only pays off on large grid/masonry builders (ashlar walls/floors), not arbitrary rotated props.
- Step 6: Pool and bound — Mostly Low ROI / Already Handled
Caches: All caches cited in the handoff are already bounded/small: _GROUND_GRID_CACHE in overworld_data.py is a fixed 2 MB (two 512×512 float32 grids), _FOG_TEXTURE_CACHE holds 2–3 tiny 64×64 textures, _SAMPLER_CACHE / _ART_CACHE / _WORLD_VOCAB_CACHE have fixed small key sets, and _cached_indoor_sky is a single object. Adding maxsize won't noticeably affect RSS.
Pooling monsters/FX: CombatVisualManager already spawns monster visuals lazily within 34u–46u and destroys them on removal (along with projectiles, hazards, beams, and drops). Pooling diverse multi-part monster rigs risks stale visual state for little RAM gain.
Better improvement: Evict (destroy) overworld monster visuals once the player moves far away (e.g., > 75u hysteresis), since right now out-of-range monster rigs stay disabled in memory until despawned.
- Step 7: Load time & on-screen loading indicator — Good (with Your UI Constraint)
On-screen indicator (no separate loading screen): A small camera.ui status pill (e.g., bottom-right "Loading Crownwatch Castle..." / "Streaming terrain...") is clean and non-intrusive. For synchronous interior builds, we just show the indicator, call base.graphicsEngine.renderFrame() once so it actually paints before the build hitch, then hide it once ready.
Disk caching: Serializing baked static chunk meshes (e.g., Panda3D .bam or compressed .npz keyed by a hash of world/ sources) cuts repeat startup time dramatically and unlocks true prop-chunk streaming for Step 4.
Suggested Implementation Order (Skipping Step 1)
Clear static Mesh Python vertex lists across overworld, tomb, and interiors (fast, safe, immediate RAM drop).
Lazy-build & unload interior scenes + lazy TombDungeon generation with explicit scene.destroy() (cleaning up ui_root + tavern minigame visuals) and a lightweight on-screen loading indicator.
Evict distant overworld monster visuals (> 75u hysteresis) in CombatVisualManager.
Direct NumPy vertex_buffer batching (replacing Entity + combine + double generate) and/or per-chunk disk cache + true overworld chunk streaming (terrain/water first, then cached prop chunks).

## What Changed
Static Mesh Python buffer cleanup
Added world/mesh_utils.py with release_static_mesh_buffers() and destroy_scene_light().
Cleared Python-side vertices/normals/colors/uvs/triangles lists immediately after GPU upload on static meshes in overworld_scene.py (prop buckets, terrain chunks, water chunks), tomb_scene.py, tavern_scene.py, library_scene.py, temple_scene.py, fortress_scene.py, bell_shrine_scene.py, castle_scene.py, and atmosphere.py (stars).
Lazy interior & dungeon loading + unload on exit + on-screen loading indicator
Extended ZoneSpec & ZoneRegistry with scene_factory, unload_on_exit, on_unload, is_scene_loaded(), get_scene(), and unload_scene().
Added destroy() cleanup to all interior scenes (tearing down both 3D root and camera.ui ui_root / PlateGroups, detaching interior Panda3D lights via destroy_scene_light(), and destroying TavernDiceVisuals / TavernDartsVisuals on tavern unload).
Updated main.py so 0 interior scenes and 0 TombDungeons are built at startup; interiors build on entry and unload on exit while keeping lightweight *WorldData state intact; TombScene builds lazily (load_initial=False) and frees its active room geometry via unload_room() on tomb exit while preserving dungeon progress.
Added a compact bottom-right on-screen loading indicator pill (_loading_root / _run_with_loading_indicator, no separate loading screen) shown briefly while lazy scenes construct.
Distant overworld monster visual eviction
Added _evict_monster_visual() in assets/combat/visuals.py to destroy non-ally monster rigs (and attached aura visuals) once beyond hysteresis distance (68u critters / 78u monsters) instead of keeping disabled rigs resident across biomes.
Verification
tests/test_mesa.py (including new lazy ZoneRegistry + release_static_mesh_buffers unit tests in test_dungeons_interiors.py): 115/115 passed.
tests/test_smoke.py (including assertions in test_smoke.py verifying 0 interiors/dungeons loaded at startup and interiors unload cleanly on exit): passed.

Implemented Phase 4 (packed Panda3D GeomNode vertex buffers + true terrain/water chunk streaming + disk-backed prop chunk streaming with hysteresis) and running tests/test_mesa.py and tests/test_smoke.py...

tests/test_mesa.py passed (115/115). Waiting for tests/test_smoke.py to finish...

Phase 4 is implemented, verified, and committed on perf/memory-usage-reduction (c9fa6a2).

## What Was Added in Phase 4
Zero-copy packed Panda3D GeomNode builder in world/mesh_utils.py (pack_vertex_arrays, make_packed_geom_node, extract_bucket_packed_buffer): uploads interleaved float32 (vertex:3f, normal:3f, color:4f) directly via memoryview, bypassing Ursina's Python Vec3/Color vertex list loops and double-generate() pass.
True overworld terrain & water chunk streaming in world/overworld_scene.py: builds only chunks within TERRAIN_LOAD_RADIUS (104u) around the starting biome (initial_pos passed from main.py), streams at most 1 terrain + 1 water chunk per cull tick while walking (or immediate batch on fast-travel/teleport), and destroys distant chunks beyond TERRAIN_UNLOAD_RADIUS (144u).
Disk-backed overworld prop chunk streaming in world/overworld_scene.py: bakes static prop chunks into zlib-compressed float32 buffers in a temporary session directory, immediately destroys distant chunks + runs gc.collect(), and streams prop chunks in (PROP_LOAD_RADIUS = 72u, up to 2/tick) and out (PROP_UNLOAD_RADIUS = 108u) with hysteresis.


## Follow-Up Findings & Tick Optimization (PR #261, `59a7fad`)
- **Merchant inventory generation:** Already lazy (`MerchantShopUI.open()` calls `get_merchant_stock(shop_id)` on browse; `MerchantShopUI.__init__` builds only the hidden UI shell with `self.stock = []` and 0 item icons). All 5 shops combined (189 items) take ~43 ms / ~737 KB; no optimization needed.
- **Per-tick gameplay simulation cost (Overworld, 300-tick avg):** Total pure-Python simulation is ~0.35 ms/frame (~2% of 60 FPS budget): `combat.update` (114 monsters, 56u AI cull) ~0.281 ms; `mmo.update` (24 explorers, 68u physics cull + long chat cooldowns) ~0.052 ms; `emergence.tick_*` ~0.003 ms; `tick_deposits`/`tick_herbs` ~0.001 ms. Frame time is dominated by Ursina/Panda3D visual updates (`combat_vis.update`, `world_scene.update`, `mmo_vis.update`, `atmo.update`, minimap), not simulation logic.
- **Fixed 60Hz culling bug (`world/overworld_scene.py`, PR #261):** Ore/herb visibility culling and `biome_weight_map(px, pz)` were accidentally nested under `if sky is not None and self._dark_forest_night_lanterns:` outside the `if self._cull_accum >= 0.10 or moved2 >= 1.0:` throttle block, running at 60Hz instead of 10Hz. Moved them back into the 10Hz / >1u movement throttle block (`tests/test_mesa.py` 115/115, `tests/test_smoke.py` 1/1).

## Future Architecture Note: Second Overworld (Boat Transition, 1× Memory)
A second overworld reachable by boat can maintain ~1× steady-state RAM/VRAM (analogous to only one world existing at a time) by reusing the `ZoneRegistry` lazy-build + `unload_on_exit` pattern:
- **Destroy-before-build order:** `world1_scene.destroy()` -> clear references -> `gc.collect()` -> construct `World2Data` & `World2Scene` (prevents a 2× peak during transition; CPython arenas freed by World 1 are reused by World 2).
- **`WorldScene.destroy()`:** Tear down `self.root` (terrain, water, prop chunks, clouds, snow, campfires, overworld NPCs) and `self._npc_ui_root` (`camera.ui`). Optionally keep World 1's compressed prop-chunk temp dir (`self._chunk_cache_dir`) on disk (0 RAM) for fast return voyages.
- **Scope heightfield cache per world:** Move `_GROUND_GRID_CACHE` (`world/overworld_data.py`, ~2 MB global) onto the `WorldData` instance (or clear on world swap).
- **Rebind attached world systems in `main.py`:**
  - `CombatVisualManager`: evict all non-ally monster rigs, projectiles, hazards, and loot drops; transfer hired mercenary/allies to World 2's monster list.
  - `MMOSimulator` / `MMOVisuals`: destroy World 1's wanderer rigs & UI plates and swap to World 2's explorers.
  - `AtmosphereController`: rebind `campfires` and `shrine_lights`.
  - `ExplorerController`: update `self.player.world` to World 2's `WorldData`.
  - `OverworldMinimap` / `FullMapOverlay`: swap/rebuild map texture and release World 1's texture.
- **Persistence & UX:** Key per-world state (discovered landmarks, camps, cleared dungeons) by `world_id` in `PlayerProfile` (few KB). Hide the unload + build hitch behind the boat voyage transition using `_run_with_loading_indicator`.


## Follow-Up Findings & Tick Optimization (PR #261, `59a7fad`)
- **Merchant inventory generation:** Already lazy (`MerchantShopUI.open()` calls `get_merchant_stock(shop_id)` on browse; `MerchantShopUI.__init__` builds only the hidden UI shell with `self.stock = []` and 0 item icons). All 5 shops combined (189 items) take ~43 ms / ~737 KB; no optimization needed.
- **Per-tick gameplay simulation cost (Overworld, 300-tick avg):** Total pure-Python simulation is ~0.35 ms/frame (~2% of 60 FPS budget): `combat.update` (114 monsters, 56u AI cull) ~0.281 ms; `mmo.update` (24 explorers, 68u physics cull + long chat cooldowns) ~0.052 ms; `emergence.tick_*` ~0.003 ms; `tick_deposits`/`tick_herbs` ~0.001 ms. Frame time is dominated by Ursina/Panda3D visual updates (`combat_vis.update`, `world_scene.update`, `mmo_vis.update`, `atmo.update`, minimap), not simulation logic.
- **Fixed 60Hz culling bug (`world/overworld_scene.py`, PR #261):** Ore/herb visibility culling and `biome_weight_map(px, pz)` were accidentally nested under `if sky is not None and self._dark_forest_night_lanterns:` outside the `if self._cull_accum >= 0.10 or moved2 >= 1.0:` throttle block, running at 60Hz instead of 10Hz. Moved them back into the 10Hz / >1u movement throttle block (`tests/test_mesa.py` 115/115, `tests/test_smoke.py` 1/1).

## Future Architecture Note: Second Overworld (Boat Transition, 1× Memory)
A second overworld reachable by boat can maintain ~1× steady-state RAM/VRAM (analogous to only one world existing at a time) by reusing the `ZoneRegistry` lazy-build + `unload_on_exit` pattern:
- **Destroy-before-build order:** `world1_scene.destroy()` -> clear references -> `gc.collect()` -> construct `World2Data` & `World2Scene` (prevents a 2× peak during transition; CPython arenas freed by World 1 are reused by World 2).
- **`WorldScene.destroy()`:** Tear down `self.root` (terrain, water, prop chunks, clouds, snow, campfires, overworld NPCs) and `self._npc_ui_root` (`camera.ui`). Optionally keep World 1's compressed prop-chunk temp dir (`self._chunk_cache_dir`) on disk (0 RAM) for fast return voyages.
- **Scope heightfield cache per world:** Move `_GROUND_GRID_CACHE` (`world/overworld_data.py`, ~2 MB global) onto the `WorldData` instance (or clear on world swap).
- **Rebind attached world systems in `main.py`:**
  - `CombatVisualManager`: evict all non-ally monster rigs, projectiles, hazards, and loot drops; transfer hired mercenary/allies to World 2's monster list.
  - `MMOSimulator` / `MMOVisuals`: destroy World 1's wanderer rigs & UI plates and swap to World 2's explorers.
  - `AtmosphereController`: rebind `campfires` and `shrine_lights`.
  - `ExplorerController`: update `self.player.world` to World 2's `WorldData`.
  - `OverworldMinimap` / `FullMapOverlay`: swap/rebuild map texture and release World 1's texture.
- **Persistence & UX:** Key per-world state (discovered landmarks, camps, cleared dungeons) by `world_id` in `PlayerProfile` (few KB). Hide the unload + build hitch behind the boat voyage transition using `_run_with_loading_indicator`.
