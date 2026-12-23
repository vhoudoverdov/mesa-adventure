"""Headless playthrough tester for the story chain ("The Letter That Never Arrived").

A simulated explorer follows the journal like a player: it walks the real collision maps to a spot where
`resolve_contextual_interaction` offers the person or pickup it wants, presses `[F]`, and answers the story window
through `main`'s own handlers. Between steps it misbehaves at random (stash, try to sell or discard, full pack,
save/reload, wrong places, stale buttons, lodging changes) and checks the quest invariants. No window opens.

Usage (repo root):
    .venv\\Scripts\\python.exe tools\\sim_story_quests.py                        # 20 questlines, seeds 1..20
    .venv\\Scripts\\python.exe tools\\sim_story_quests.py --runs 500 --seed 1001
    .venv\\Scripts\\python.exe tools\\sim_story_quests.py --chaos 0              # just play it straight

Exit code is 1 if any questline fails; each distinct failure prints its seed and last actions. Zone state is shared
between runs, so reproduce a failure with the same `--seed` start and `--runs` reaching the failing seed.

Not covered: real combat (monsters are set to 0 HP), fishing and gathering nodes (ingredients are handed over),
rendering and input. After changing quests, add new story methods of `MesaUrsinaApp` to `Explorer` below.
Run it by hand; it is deliberately not part of any test suite.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import types
from collections import Counter, deque
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import main as game_main  # noqa: E402  (only its methods are borrowed; no window is created)
from assets.items.catalog import make_inventory_item  # noqa: E402
from assets.items.quest_items import QUEST_ITEM_SPECS, is_quest_item  # noqa: E402
from assets.npcs.townsfolk import make_shop_keepers  # noqa: E402
from assets.professions.core import PlayerProfile  # noqa: E402
from core import story_quests as sq  # noqa: E402
from core.auction_house import is_consignable, is_listable  # noqa: E402
from core.currency import Currency  # noqa: E402
from core.explorer_trade import ExplorerTradeSession  # noqa: E402
from core.interactions import resolve_contextual_interaction  # noqa: E402
from core.quests import Quest, QuestObjective  # noqa: E402
from ui.mercenary_ui import transfer_item_between_inventories  # noqa: E402
from ui.merchant_shop_ui import sell_item_to_merchant  # noqa: E402
from world.bell_shrine_data import BellShrineWorldData  # noqa: E402
from world.castle_data import CastleWorldData  # noqa: E402
from world.fortress_data import FortressWorldData  # noqa: E402
from world.library_data import LibraryWorldData  # noqa: E402
from world.overworld_data import FAST_TRAVEL_SPOTS, WorldData  # noqa: E402
from world.shop_hall_data import ShopHallWorldData  # noqa: E402
from world.shop_sites import SHOP_SITES  # noqa: E402
from world.tavern_data import TAVERN_ENTRY_SPAWN, TavernWorldData  # noqa: E402
from world.temple_data import TempleWorldData  # noqa: E402
from world.tomb_dungeon import DIR_OPPOSITE, TombDungeon, TombRoomWorldData  # noqa: E402

STORY_ITEM_IDS = tuple(s.id for s in QUEST_ITEM_SPECS)
JUNK_ID = "short_sword"
_App = game_main.MesaUrsinaApp


class SimFailure(AssertionError):
    pass


def walk(start, goal_xz, accept, resolve, ground, *, step=0.5, limit=120_000, near=5.0):
    """Best-first walk from `start`; returns the first standing point near `goal_xz` that `accept`s, or None."""
    import heapq

    sx, sz = start[0], start[1]
    sy = ground(sx, sz, start[2])
    gx, gz = goal_xz
    frontier = [(math.hypot(gx - sx, gz - sz), 0, sx, sz, sy)]
    seen = {(round(sx / step), round(sz / step), round(sy))}
    tick = 0
    while frontier and tick < limit:
        _d, _n, x, z, y = heapq.heappop(frontier)
        if math.hypot(gx - x, gz - z) <= near and accept(x, y, z):
            return x, y, z
        for dx, dz in ((step, 0), (-step, 0), (0, step), (0, -step), (step, step), (-step, -step), (step, -step), (-step, step)):
            nx, nz = x + dx, z + dz
            rx, rz = resolve(nx, nz, y)
            if abs(rx - nx) > 0.12 or abs(rz - nz) > 0.12:
                continue
            ny = ground(nx, nz, y)
            key = (round(nx / step), round(nz / step), round(ny))
            if key in seen:
                continue
            seen.add(key)
            tick += 1
            heapq.heappush(frontier, (math.hypot(gx - nx, gz - nz), tick, nx, nz, ny))
    return None


class Worlds:
    """The real engine-agnostic zone data, shared by every run so leaked state would show up."""

    def __init__(self) -> None:
        self.overworld = WorldData()
        self.tavern = TavernWorldData(seed=7)
        self.library = LibraryWorldData()
        self.temple = TempleWorldData()
        self.fortress = FortressWorldData()
        self.bell = BellShrineWorldData()
        self.castle = CastleWorldData()
        keepers = make_shop_keepers()
        self.shops = {s.zone_id: ShopHallWorldData(s, keepers[s.key]) for s in SHOP_SITES}
        self.people = {}
        for npc in (*self.overworld.overworld_npcs, *self.library.npcs, self.temple.cleric, *self.castle.npcs,
                    *keepers.values(), *self.tavern.npcs):
            self.people[npc.npc_id] = npc
        self.cache: dict[tuple, tuple] = {}


class Explorer:
    """Stands in for `MesaUrsinaApp` around its story methods."""

    _story_site_position = _App._story_site_position
    _use_story_site = _App._use_story_site
    _open_story_business = _App._open_story_business
    _show_story_note = _App._show_story_note
    _turn_in_story = _App._turn_in_story
    _record_story_step = _App._record_story_step

    def __init__(self, worlds: Worlds, rng: random.Random, chaos: float) -> None:
        self.w = worlds
        self.rng = rng
        self.chaos = chaos
        self.profile = PlayerProfile()
        self.quest_log.pack, self.quest_log.stash = self.pack, self.profile.inn_stash
        self.elapsed = 0.0
        self.player = types.SimpleNamespace(x=0.0, y=0.0, z=0.0)
        self.current_zone = "overworld"
        self.world_data = worlds.overworld
        self.tavern_data = worlds.tavern
        self.active_dungeon_theme = ""
        self._tomb_scene = None
        self._story_skip_npc = ""
        self.dialog: dict | None = None
        self.story_note_ui = types.SimpleNamespace(open=self._open_dialog)
        self.mmo = types.SimpleNamespace(push_combat=lambda *a, **k: None)
        self.log_lines: deque[str] = deque(maxlen=40)
        self.xp = 0
        self.stats: Counter = Counter()

    # --- what the borrowed methods call ------------------------------------------------------------
    @property
    def pack(self):
        return self.profile.inventory

    @property
    def quest_log(self):
        return self.profile.quest_log

    def _open_dialog(self, title, body, **kw) -> None:
        self.dialog = {"title": title, "body": body, **kw}

    def set_toast(self, msg: str, *_a) -> None:
        self.note(f"toast: {msg}")

    def _after_story_change(self) -> None:
        self.invariants()

    def _award_experience(self, xp: int, persist: bool = True) -> None:
        self.xp += xp

    def _handle_contextual_action(self) -> None:  # the "Talk" button
        self.stats["talked instead"] += 1

    # --- bookkeeping -------------------------------------------------------------------------------
    def note(self, line: str) -> None:
        self.log_lines.append(line)

    def check(self, cond: bool, what: str) -> None:
        if not cond:
            raise SimFailure(what)

    def count(self, inv, item_id: str) -> int:
        return self.quest_log.count_items(inv, item_id)

    def invariants(self) -> None:
        self.quest_log.sync_items()
        active = [q for q in self.quest_log.active() if q.template_id in sq.STORY_BY_ID]
        self.check(len(active) <= 1, f"{len(active)} story quests active")
        done = [self.quest_log.completed_counts.get(s.quest_id, 0) for s in sq.STORY_QUESTS]
        self.check(all(c <= 1 for c in done), f"a quest paid twice: {done}")
        self.check(done == sorted(done, reverse=True), f"chain completed out of order: {done}")
        n = sum(done)
        for item_id in STORY_ITEM_IDS:
            held = self.count(self.pack, item_id) + self.count(self.profile.inn_stash, item_id)
            self.check(held <= 1, f"{held} copies of {item_id}")
            if held:
                later = sq.STORY_QUESTS[n:]
                needed = any(item_id in [g.item for g in s.objectives] or (s.trade and s.trade.give == item_id) for s in later)
                self.check(needed, f"{item_id} left over after quest {n}; nothing will ever take it")

    # --- moving around -----------------------------------------------------------------------------
    def zone_parts(self, zone: str):
        """`(data, start, resolve, ground, resolve kwargs)` for an indoor zone or the overworld."""
        if zone == "tavern":
            t = self.w.tavern
            start = (TAVERN_ENTRY_SPAWN[0], TAVERN_ENTRY_SPAWN[1], 0.0)
            return (t, start,
                    lambda x, z, y: t.resolve_collisions_3d(x, z, y),
                    lambda x, z, y: t.sample_ground_3d(x, z, y)[0], {"tavern_data": t})
        data = self.w.shops.get(zone) or {"library": self.w.library, "temple": self.w.temple,
                                          "fortress": self.w.fortress, "bell_shrine": self.w.bell,
                                          "castle": self.w.castle}[zone]
        key = "shop_hall_data" if zone in self.w.shops else f"{zone}_data"
        start = (data.exit_pos[0], data.exit_pos[1], 0.0)
        if zone == "castle":
            resolve = lambda x, z, y: data.resolve_collisions_3d(x, z, y)  # noqa: E731
        elif zone == "fortress":
            resolve = lambda x, z, y: data.resolve_collisions(x, z)  # noqa: E731
        else:
            resolve = lambda x, z, y: data.resolve_collisions(x, z, y=y)  # noqa: E731
        return data, start, resolve, lambda x, z, y: data.sample_ground(x, z, y)[0], {key: data}

    def prompt(self, zone: str, x: float, y: float, z: float, sites=(), **kw):
        return resolve_contextual_interaction(
            zone="shop_hall" if zone in self.w.shops else zone, px=x, py=y, pz=z, facing_deg=0.0,
            world_data=self.w.overworld, story_sites=sites, include_professions=False, **kw,
        )

    def go_overworld(self, goal, accept_ix, sites=()):
        spot = min(FAST_TRAVEL_SPOTS.values(), key=lambda s: math.hypot(s.x - goal[0], s.z - goal[1]))
        ow = self.w.overworld

        def accept(x, y, z):
            ix = self.prompt("overworld", x, y, z, sites)
            return ix is not None and accept_ix(ix)

        return walk((spot.x, spot.z, 0.0), goal, accept, lambda x, z, y: ow.resolve_collisions(x, z),
                    lambda x, z, y: ow.sample_ground(x, z)[0], step=0.6, limit=250_000)

    def stand_near(self, zone: str, goal, accept_ix, sites=(), goal_y: float | None = None):
        """Walk to where `[F]` shows what `accept_ix` wants, or fail the run."""
        cache_key = (zone, round(goal[0], 2), round(goal[1], 2), tuple(s[0] for s in sites))
        if zone == "overworld":
            found = self.w.cache.get(cache_key) or self.go_overworld(goal, accept_ix, sites)
        else:
            data, start, resolve, ground, kw = self.zone_parts(zone)

            def accept(x, y, z):
                if goal_y is not None and abs(y - goal_y) > 1.5:
                    return False
                ix = self.prompt(zone, x, y, z, sites, **kw)
                return ix is not None and accept_ix(ix)

            found = None if zone == "tavern" else self.w.cache.get(cache_key)
            found = found or walk(start, goal, accept, resolve, ground, step=0.35)
        if found is None:
            raise SimFailure(f"cannot reach {goal} in {zone} and be offered it")
        self.w.cache[cache_key] = found
        self.current_zone = zone
        self.player.x, self.player.y, self.player.z = found
        self.stats["walks"] += 1
        return found

    # --- story actions -----------------------------------------------------------------------------
    def press_primary(self) -> None:
        dialog, self.dialog = self.dialog, None
        dialog["on_primary"]()

    def talk(self, npc_id: str, action: str) -> None:
        self.note(f"talk {npc_id} expecting {action}")
        self.dialog = None
        if npc_id == sq.TABLE_ID:
            x, z = self.w.fortress.notes_board_pos
            self.stand_near("fortress", (x, z), lambda ix: ix.kind == "fortress_notes")
            opened = self._open_story_business(types.SimpleNamespace(npc_id=sq.TABLE_ID))
        else:
            npc = self.w.people[npc_id]
            zone = getattr(npc, "zone", "tavern")  # tavern folk carry a floor, not a zone
            self.stand_near(zone, (npc.x, npc.z), lambda ix: getattr(ix.target, "npc_id", "") == npc_id,
                            goal_y=npc.y if zone in ("castle", "tavern") else None)
            opened = self._open_story_business(npc)
        self.check(opened and self.dialog is not None, f"{npc_id} had nothing to say; wanted {action}")
        self.check(self.dialog["action"] == action, f"{npc_id} offered {self.dialog['action']!r}, wanted {action!r}")
        stale = self.dialog
        if self.rng.random() < self.chaos * 0.3:
            self.stats["closed the window"] += 1
            self.dialog = None
            return
        self.press_primary()
        if self.rng.random() < self.chaos * 0.3:  # a button fired twice must not pay or grant twice
            self.stats["pressed twice"] += 1
            keep = self.dialog
            stale["on_primary"]()
            self.dialog = keep
        self.invariants()

    def visit_site(self, site: str) -> None:
        where = sq.SITES[site]
        self.note(f"visit {site}")
        if where.zone == "tavern":
            self.current_zone, self.player.y = "tavern", self.w.tavern.floor2_y
            pos = self._story_site_position(site)
            sites = ((site, *pos, where.label),)
            room = next(r for r in self.w.tavern.rooms
                        if r.min_x <= pos[0] <= r.max_x and r.min_z <= pos[2] <= r.max_z)
            mine = (self.w.tavern.owned_room_number, self.w.tavern.rented_room_number)
            self.check(room.room_number not in mine, "the chart is in the player's own room")
            door = next(d for d in self.w.tavern.doors if d.room_number == room.room_number)
            self.check(not door.is_locked, "the chart is behind a locked door")
            door.is_open = True
            self.stand_near("tavern", (pos[0], pos[2]), lambda ix: ix.kind == "story_site", sites, goal_y=pos[1])
        elif where.zone == "overworld":
            self.current_zone = "overworld"
            pos = self._story_site_position(site)
            self.stand_near("overworld", where.pos, lambda ix: ix.kind == "story_site",
                            ((site, *pos, where.label),))
        else:
            self.delve(site, where.theme)
        self._use_story_site(site)
        if self.dialog is not None:  # the satchel note or the journal
            if self.dialog["action"]:
                self.press_primary()
            self.dialog = None
        self.invariants()

    def delve(self, site: str, theme: str) -> None:
        """Generate a dungeon, fight through its rooms to the sanctum, then walk to the pickup."""
        seed = self.rng.randrange(1 << 30)
        dungeon = TombDungeon.generate(num_rooms=25, seed=seed, theme=theme)
        where = f"{theme} seed {seed}"
        dungeon.get_room(0).visited = True
        queue, came_from = deque([0]), {0: "S"}
        sanctum = None
        while queue:
            room = dungeon.get_room(queue.popleft())
            room.visited = True
            if room.archetype == "sun_sanctum":
                sanctum = room
                break
            for monster in room.monsters:
                monster.hp = 0
            for ix in list(room.interactives):
                dungeon.activate_room_interactive(room.room_id, ix)
            for direction, target in room.doors.items():
                if target >= 0 and target not in came_from and not dungeon.is_door_blocked(room.room_id, direction):
                    came_from[target] = DIR_OPPOSITE[direction]
                    queue.append(target)
        self.check(sanctum is not None, f"{where}: sanctum cannot be reached")
        room_world = TombRoomWorldData(sanctum)
        self.current_zone, self.active_dungeon_theme = "tomb", theme
        self._tomb_scene = types.SimpleNamespace(active_spec=sanctum, active_world=room_world)
        self.check(self._story_site_position(site) is None or not sanctum.monsters,
                   f"{where}: pickup is up before the guardians fall")
        for monster in sanctum.monsters:
            monster.hp = 0
        pos = self._story_site_position(site)
        self.check(pos is not None, f"{where}: no pickup after the sanctum is cleared")
        sites = ((site, *pos, sq.SITES[site].label),)

        def accept(x, y, z):
            ix = self.prompt("tomb", x, y, z, sites, tomb_active_world=room_world, tomb_dungeon=dungeon)
            return ix is not None and ix.kind == "story_site"

        sx, sz, _facing = sanctum.spawn_for_entry(came_from[sanctum.room_id])
        found = walk((sx, sz, 0.0), (pos[0], pos[2]), accept, lambda x, z, y: room_world.resolve_collisions(x, z),
                     lambda x, z, y: room_world.sample_ground(x, z)[0], step=0.35)
        self.check(found is not None, f"{where}: pickup at {pos} cannot be walked to")
        self.player.x, self.player.y, self.player.z = found
        self.stats["delves"] += 1

    def ring_bell(self) -> None:
        x, z = self.w.bell.rope_pos
        self.w.bell.level = "upper"
        self.stand_near("bell_shrine", (x, z), lambda ix: ix.kind == "bell_shrine_ring")
        self.note("ring the bell")
        self._record_story_step(sq.BELL_STEP)

    def bell_counted(self) -> bool:
        active = sq.active_story(self.quest_log)
        return bool(active) and any(o.target_id == sq.BELL_STEP and o.done for o in active.objectives)

    # --- misbehaviour ------------------------------------------------------------------------------
    def story_slots(self, inv):
        return [(i, it) for i, it in enumerate(inv.active_bag.slots) if it is not None and is_quest_item(it)]

    def move(self, src, dst, idx: int) -> None:
        item = src.active_bag.remove(idx)
        if dst.add_item(item) is None:
            src.active_bag.set(idx, item)

    def chaos_action(self) -> None:
        kind = self.rng.choice(("reload", "stash", "lose", "fill", "empty", "stranger", "stray_site", "stray_step",
                                "lodging", "side_quest", "eat"))
        self.stats[f"chaos {kind}"] += 1
        self.note(f"chaos {kind}")
        mine = self.story_slots(self.pack)
        if kind == "reload":
            data = json.loads(json.dumps(self.profile.to_dict()))
            self.profile = PlayerProfile.from_dict(data)
            self.quest_log.pack, self.quest_log.stash = self.pack, self.profile.inn_stash
        elif kind == "stash" and mine:
            self.move(self.pack, self.profile.inn_stash, self.rng.choice(mine)[0])
        elif kind == "lose" and mine:
            idx, item = self.rng.choice(mine)
            before = self.count(self.pack, item.item_id)
            sell_item_to_merchant(idx, self.pack, Currency(), Currency(10**9))
            transfer_item_between_inventories(self.pack, type(self.pack)(), idx)
            self.pack.consume_slot(idx)
            offer = types.SimpleNamespace(items=[], has_source_slot=lambda _i: False)
            fence = types.SimpleNamespace(completed=False, player_offer=offer, player_inventory=self.pack)
            self.check(not ExplorerTradeSession.add_player_slot(fence, idx)[0], f"{item.item_id} can be traded or fenced")
            self.profile.emergence.pantry.deliver_from_inventory(self.pack, Currency())
            opened: list = []
            ui = types.SimpleNamespace(
                profile=self.profile, set_toast=self.set_toast,
                discard_modal=types.SimpleNamespace(is_open=False, open=lambda *a, **k: opened.append(1)),
                split_modal=types.SimpleNamespace(is_open=False), _cancel_pending_split=lambda: None,
                player_effects=types.SimpleNamespace(is_stopped=False),
            )
            _App._request_discard(ui, self.pack, idx)
            self.check(not opened, f"{item.item_id} can be thrown away")
            self.check(not is_listable(item) and not is_consignable(item), f"{item.item_id} can be auctioned")
            self.check(self.count(self.pack, item.item_id) == before, f"{item.item_id} was removed from the pack")
        elif kind == "fill":
            while self.pack.add_item(make_inventory_item(JUNK_ID)) is not None:
                pass
        elif kind == "empty":
            self.make_room(99)
        elif kind == "stranger":
            npc_id = self.rng.choice([*self.w.people, sq.TABLE_ID])
            note = sq.npc_note(self.quest_log, self.pack, self.profile.inn_stash, npc_id)
            active = sq.active_story(self.quest_log)
            spec = sq.STORY_BY_ID[active.template_id] if active else sq.next_spec(self.quest_log)
            involved = set()
            if spec is not None:
                involved = {spec.giver_npc} if active is None else {
                    spec.turn_in_npc, spec.trade.npc if spec.trade else "", *(s[5:] for s, _l in spec.hints)}
            self.check(note is None or npc_id in involved, f"{npc_id} has story business out of turn")
        elif kind == "stray_site":
            owned = [at for i, at in sq.ITEM_SITES.items() if self.count(self.pack, i) + self.count(self.profile.inn_stash, i)]
            site = self.rng.choice(owned if owned and self.rng.random() < 0.6 else list(sq.SITES))
            active = sq.active_story(self.quest_log)
            wanted = {o.target_id for o in active.objectives} if active else set()
            item_id = next((i for i, at in sq.ITEM_SITES.items() if at == site), "")
            held = self.count(self.pack, item_id) + self.count(self.profile.inn_stash, item_id) if item_id else 0
            opening = active is None and site in (sq.SATCHEL_SITE, sq.JOURNAL_SITE)
            if held or (item_id not in wanted and not opening):
                before = json.dumps(self.pack.to_dict())
                self._use_story_site(site)
                self.dialog = None
                self.check(before == json.dumps(self.pack.to_dict()), f"site {site} gave something it should not")
        elif kind == "stray_step":
            step = self.rng.choice((sq.BELL_STEP, sq.WICK_STEP))
            was_rung = self.bell_counted()
            self._record_story_step(step)
            active = sq.active_story(self.quest_log)
            if step == sq.BELL_STEP and not was_rung and self.bell_counted():
                short = [o.text for o in active.objectives
                         if o.kind == "have_item" and self.count(self.pack, o.target_id) < o.target]
                self.check(not short, f"the bell counted without: {short}")
        elif kind == "lodging":
            t = self.w.tavern
            numbers = [r.room_number for r in t.rooms]
            t.sync_lodging_from_profile(
                self.rng.choice([None, None, *numbers]), self.rng.choice([0.0, 0.0, 12.0]),
                self.rng.choice([None, *numbers]), 12.0,
            )
        elif kind == "side_quest":
            n = self.rng.randrange(1 << 30)
            self.quest_log.accept(Quest(f"side_{n}", "Side job", "", category="gathering", giver="Board",
                                        objectives=[QuestObjective(text="x", kind="gather_herb")]))
        elif kind == "eat":
            for i, it in enumerate(self.pack.active_bag.slots):
                if it is not None and it.item_id.startswith("ing_"):
                    self.pack.active_bag.remove(i)
                    break
        self.invariants()

    def make_room(self, slots: int) -> None:
        for i, it in enumerate(self.pack.active_bag.slots):
            if slots > 0 and it is not None and it.item_id == JUNK_ID and not getattr(it, "equipped", False):
                self.pack.active_bag.remove(i)
                slots -= 1

    # --- following the journal ---------------------------------------------------------------------
    def next_step(self) -> bool:
        """Do the one thing the journal asks for next. False once the chain is finished."""
        quest = sq.active_story(self.quest_log)
        if quest is None:
            spec = sq.next_spec(self.quest_log)
            if spec is None:
                return False
            if spec.giver_npc:
                self.talk(spec.giver_npc, "accept")
            else:
                sites = sq.available_sites(self.quest_log, self.pack, self.profile.inn_stash)
                self.check(len(sites) == 1, f"{spec.quest_id} has no way to start: {sites}")
                self.visit_site(sites[0])
            return True
        spec = sq.STORY_BY_ID[quest.template_id]
        self.quest_log.sync_items()
        stash = self.profile.inn_stash
        missing = [g for g in spec.objectives if g.item and self.count(self.pack, g.item) < g.count]
        if spec.trade and self.count(self.pack, spec.trade.get):
            missing = [g for g in missing if g.item != spec.trade.get]
        todo = []
        for goal in missing:
            if self.count(stash, goal.item):
                todo.append(("withdraw", goal.item))
            elif spec.trade and goal.item == spec.trade.get:
                if self.count(stash, spec.trade.give):
                    todo.append(("withdraw", spec.trade.give))
                else:
                    todo.append(("trade", spec.trade.npc))
            elif goal.item in sq.ITEM_SITES:
                todo.append(("site", sq.ITEM_SITES[goal.item]))
            elif goal.item.startswith(("ing_", "hide_")):
                todo.append(("gather", goal.item))
            else:
                self.check(False, f"{spec.quest_id}: {goal.item} is needed but cannot be obtained again")
        for obj in quest.objectives:
            if obj.kind == "story_step" and not obj.done:
                if obj.target_id == sq.BELL_STEP:
                    if not missing:
                        todo.append(("bell", ""))
                else:
                    todo.append(("wick", ""))
        if not todo:
            if not quest.check_completed():
                self.check(False, f"{spec.quest_id} is stuck: {[(o.text, o.current) for o in quest.objectives]}")
            self.talk(spec.turn_in_npc, "turn_in")
            return True
        what, arg = self.rng.choice(todo)
        if what == "withdraw":
            self.make_room(1)
            idx = next(i for i, it in enumerate(stash.active_bag.slots) if it is not None and it.item_id == arg)
            self.move(stash, self.pack, idx)
        elif what == "trade":
            self.talk(arg, "trade")
        elif what == "site":
            if self.rng.random() < 0.7:  # sometimes arrive with a full pack
                self.make_room(1)
            self.visit_site(arg)
        elif what == "gather":
            self.make_room(1)
            self.pack.add_item(make_inventory_item(arg, quantity=1))
        elif what == "wick":
            self.talk(sq.WICK_ID, "step")
        elif what == "bell":
            self.ring_bell()
        return True

    def play(self, max_steps: int = 600) -> None:
        for _ in range(max_steps):
            while self.rng.random() < self.chaos:
                self.chaos_action()
            if not self.next_step():
                break
            # A full pack refuses a reward with a toast; a player clears a space and comes back.
            if self.rng.random() < 0.5:
                self.make_room(1)
        else:
            self.check(False, f"not finished after {max_steps} steps")
        self.invariants()
        self.check(sum(self.quest_log.completed_counts.get(s.quest_id, 0) for s in sq.STORY_QUESTS) == len(sq.STORY_QUESTS), "not all done")
        self.check(self.pack.has_item(sq.REWARD_CHARM_ID) or self.profile.inn_stash.has_item(sq.REWARD_CHARM_ID),
                   "no final reward")
        self.check(self.xp == sum(s.xp for s in sq.STORY_QUESTS), f"XP paid {self.xp}")
        for npc_id in (*self.w.people, sq.TABLE_ID):
            self.check(sq.npc_note(self.quest_log, self.pack, self.profile.inn_stash, npc_id) is None,
                       f"{npc_id} still has business after the ending")
        self.check(not sq.available_sites(self.quest_log, self.pack, self.profile.inn_stash), "pickups remain")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=int, default=20)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--chaos", type=float, default=0.55, help="chance of another random action before each step")
    args = ap.parse_args()
    worlds = Worlds()
    totals: Counter = Counter()
    failures: dict[str, tuple[int, list[str]]] = {}
    failed = 0
    for run in range(args.seed, args.seed + args.runs):
        random.seed(run)
        explorer = Explorer(worlds, random.Random(run), args.chaos)
        try:
            explorer.play()
        except Exception as exc:  # a crash is a finding too
            failed += 1
            failures.setdefault(f"{type(exc).__name__}: {exc}"[:200], (run, list(explorer.log_lines)[-8:]))
        totals.update(explorer.stats)
    print(f"{args.runs - failed}/{args.runs} questlines completed cleanly (seeds {args.seed}..{args.seed + args.runs - 1})")
    print(", ".join(f"{k}: {v}" for k, v in sorted(totals.items())))
    for what, (run, trail) in list(failures.items())[:12]:
        print(f"\nFAIL seed {run}: {what}")
        print("\n".join(f"    {line}" for line in trail))
    print(f"\n{len(failures)} distinct failure(s)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
