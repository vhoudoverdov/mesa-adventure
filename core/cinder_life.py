"""What the Ward War looks like up close: street fights, the bell's call, Wyrd scent, camp raids and Gideon's trips.

`core/cinder_wards.py` decides who holds what, hour by hour. This module plays it out around the player, frame by
frame, and reports back who fell. It has two parts:

- `StreetFights` moves monsters. Rivals who meet near the player trade scripted blows (nobody earns XP for those),
  and a rung bell walks everybody in earshot to the belfry. It only touches monsters that are not fighting the player:
  while it moves one it keeps `Monster.brawl_timer` above zero, and the combat controller leaves that monster alone.
- `CinderLife` is the game's one entry point: `main.py` calls its hooks and it talks to the sim, the city and the HUD.

Hounds spawned here carry the `wyrdpack~` id prefix: like Blood Moon undead they are never saved and never earn an
ecology respawn ticket.
"""
from __future__ import annotations

import math
import random
from dataclasses import replace
from typing import Any

from core.cinder_wards import (
    BELL_COST_WYRDSTONE,
    EXPOSURE_GLOW,
    FACTION_NAMES,
    FACTIONS,
    WARD_NAMES,
    carried_wyrdstone,
    spend_wyrdstone,
)
from core.living_dungeons import INFESTATION_SUFFIX
from core.steering import nav_of, steer_step

PACK_PREFIX = "wyrdpack~"
DELVE_ID = "cinder_city"    # Old Cinderstead in `core/living_dungeons.py`
ROOMS_PER_STRETCH = 3       # an emptied ward is worth this many cleared tomb rooms
FIGHT_PLAYER_RADIUS = 36.0
FIGHT_SIGHT = 11.0
FIGHT_REACH = 1.7
FIGHT_NOTICE = 5.5          # a fighter this close to the player's party remembers who the real enemy is
STRIKE_EVERY = 1.25
STRIKE_SHARE = (0.10, 0.17)  # of the victim's full health
SCAN_EVERY = 0.35
BELL_EARSHOT = 52.0
BELL_SECONDS = 50.0
BELL_COST_COPPER = 2500
PACK_SIZE = 3
PACK_DESPAWN = 75.0
RAID_SIGHT = 60.0
INFIRMARY_REACH = 2.4


class StreetFights:
    """Scripted fights between rival factions, and the walk to a ringing bell."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng if rng is not None else random.Random(5150)
        self._scan = 0.0
        self._pairs: dict[str, Any] = {}       # fighter id -> foe
        self._calls: dict[str, dict[str, Any]] = {}  # called monster id -> {"path", "left", "home"}
        self.fallen: list[Any] = []            # losers of this frame, for loot

    def reset(self) -> None:
        self._pairs.clear()
        self._calls.clear()
        self.fallen.clear()

    @staticmethod
    def _idle(m: Any) -> bool:
        return (
            m.alive and not m.removed and not m.engaged and not m.is_player_ally and m.flee_timer <= 0.0
            and not m.is_stopped and not m.is_dreading and not m.is_turned and not m.is_dissipating
        )

    @classmethod
    def _can_fight(cls, m: Any) -> bool:
        return (
            getattr(m, "ward_faction", "") in FACTIONS and not getattr(m, "ward_rank", "")
            and getattr(m, "ward_group", "") != "gideon" and cls._idle(m)
        )

    def ring(self, city: Any, monsters: list) -> int:
        """Everybody in earshot starts walking to the belfry. Returns how many heard it."""
        from world.cinder_city_data import BELL_POS

        n = 0
        for m in monsters:
            group = getattr(m, "ward_group", "")
            if not group or group in ("gideon", "basilica", "lord") or getattr(m, "ward_rank", "") or not self._idle(m):
                continue
            if m.species_id in ("loot_chest", "three_eyed_crow") or math.hypot(m.x - BELL_POS[0], m.z - BELL_POS[1]) > BELL_EARSHOT:
                continue
            if abs(m.y - city.sample_ground(*BELL_POS)[0]) > 2.6:  # down in the sewer nobody hears it
                continue
            a = 0.8 + 0.7 * n
            r = 4.4 + 0.5 * (n % 4)
            gx, gz = city.resolve_collisions(BELL_POS[0] + math.sin(a) * r, BELL_POS[1] + math.cos(a) * r, player_radius=0.6)
            home = self._calls[m.id]["home"] if m.id in self._calls else (m.home_x, m.home_z)
            self._calls[m.id] = {"path": city.route(m.x, m.z, gx, gz), "left": BELL_SECONDS, "home": home}
            n += 1
        return n

    def is_called(self, m: Any) -> bool:
        return m.id in self._calls

    def update(self, city: Any, monsters: list, dt: float, px: float, pz: float, *, allies=(), hidden: bool = False) -> None:
        dt = min(dt, 0.05)
        party = [] if hidden else [(px, pz)]
        party += [(a.x, a.z) for a in allies]
        self._scan -= dt
        if self._scan <= 0.0:
            self._scan = SCAN_EVERY
            self._match(monsters, px, pz, party)
        by_id = {m.id: m for m in monsters} if (self._pairs or self._calls) else {}
        for mid, foe in list(self._pairs.items()):
            m = by_id.get(mid)
            if m is None or not self._can_fight(m) or not foe.alive or foe.engaged:
                del self._pairs[mid]
                continue
            self._fight(city, m, foe, dt)
        for mid, call in list(self._calls.items()):
            m = by_id.get(mid)
            if m is None or not m.alive or m.engaged:
                del self._calls[mid]
                continue
            if mid in self._pairs or not self._idle(m):
                continue
            if any(math.hypot(m.x - ax, m.z - az) < FIGHT_NOTICE for ax, az in party):
                del self._calls[mid]
                continue
            self._answer(city, m, call, dt)

    def _match(self, monsters: list, px: float, pz: float, party: list) -> None:
        ready = [
            m for m in monsters
            if self._can_fight(m) and math.hypot(m.x - px, m.z - pz) <= FIGHT_PLAYER_RADIUS
            and not any(math.hypot(m.x - ax, m.z - az) < FIGHT_NOTICE for ax, az in party)
        ]
        self._pairs = {}
        for m in ready:
            best, best_d = None, FIGHT_SIGHT
            for o in ready:
                if o.ward_faction == m.ward_faction or abs(o.y - m.y) > 1.2:
                    continue
                d = math.hypot(o.x - m.x, o.z - m.z)
                if d < best_d:
                    best, best_d = o, d
            if best is not None:
                self._pairs[m.id] = best

    def _step(self, city: Any, m: Any, tx: float, tz: float, speed: float, dt: float) -> float:
        dx, dz = tx - m.x, tz - m.z
        d = math.hypot(dx, dz)
        self._hold(m, dt)
        if d < 1e-6:
            return 0.0
        m.facing_deg = math.degrees(math.atan2(dx, dz))
        step = min(d, speed * dt)
        nx, nz = steer_step(m, city, m.x + dx / d * step, m.z + dz / d * step, dt, m.collision_radius)
        ny = city.sample_ground(nx, nz)[0]
        if abs(ny - m.y) <= 0.95:
            m.x, m.z, m.y = nx, nz, ny
        m.speed_ratio = nav_of(m).pace
        m.walk_phase = (m.walk_phase + dt * (4.5 + speed * 1.65)) % math.tau
        return d - step

    @staticmethod
    def _hold(m: Any, dt: float) -> None:
        """Keep the controller's hands off this monster, and run the timers its own AI would have."""
        m.brawl_timer = 0.12
        m.hit_flash_timer = max(0.0, m.hit_flash_timer - dt)
        m.attack_swing_timer = max(0.0, m.attack_swing_timer - dt)

    def _fight(self, city: Any, m: Any, foe: Any, dt: float) -> None:
        dx, dz = foe.x - m.x, foe.z - m.z
        d = math.hypot(dx, dz)
        reach = FIGHT_REACH + m.collision_radius + foe.collision_radius - 0.8
        if d > reach:
            self._step(city, m, foe.x, foe.z, max(1.4, m.move_speed * 0.85), dt)
            return
        self._hold(m, dt)
        m.facing_deg = math.degrees(math.atan2(dx, dz))
        m.speed_ratio = 0.0
        m.brawl_cooldown = getattr(m, "brawl_cooldown", self.rng.uniform(0.2, STRIKE_EVERY)) - dt
        if m.brawl_cooldown > 0.0:
            return
        m.brawl_cooldown = STRIKE_EVERY * self.rng.uniform(0.85, 1.25)
        m.attack_swing_timer = 0.40
        foe.hp = max(0, foe.hp - max(1, round(foe.max_hp * self.rng.uniform(*STRIKE_SHARE))))
        foe.hit_flash_timer = 0.18
        if foe.hp <= 0:
            foe.brawl_death = True
            self.fallen.append(foe)

    def _answer(self, city: Any, m: Any, call: dict[str, Any], dt: float) -> None:
        path = call["path"]
        call["left"] -= dt
        if call["left"] <= 0.0 and call["home"] is not None:  # the ringing has died away: everyone drifts back
            path[:] = city.route(m.x, m.z, *call["home"])
            call["home"] = None
        while path and math.hypot(path[0][0] - m.x, path[0][1] - m.z) < 0.7:
            path.pop(0)
        if path:
            self._step(city, m, path[0][0], path[0][1], max(1.6, m.move_speed * 0.9), dt)
        elif call["home"] is None:
            del self._calls[m.id]
        else:
            self._hold(m, dt)
            m.speed_ratio = 0.0


class CinderLife:
    """Runtime side of the Ward War. `game` is the running `MesaGame` (or a stand-in with the same few members)."""

    def __init__(self, game: Any, rng: random.Random | None = None) -> None:
        self.game = game
        self.rng = rng if rng is not None else random.Random()
        self.fights = StreetFights(self.rng)
        self._fought: set[str] = set()  # wards where the player or a companion killed someone
        self._stones = 0
        self._stones_check = 0.0
        self._here = False
        self._pack_serial = 0
        self._raid_serial = -1
        self._raid_left = 0
        self._call_out = 0.0

    @property
    def sim(self) -> Any:
        return self.game.profile.emergence.cinder_wards

    @property
    def city(self) -> Any:
        return self.game.cinder_city_data

    @property
    def wyrd_sight(self) -> bool:
        """Raw Wyrdstone in the pack hums in answer to the veins around it."""
        return self.sim.exposure >= EXPOSURE_GLOW

    # --- entering and leaving ---------------------------------------------------------------------------------
    def prepare_city(self) -> None:
        """Bring the city up to date with the war. Must run before its scene is built."""
        ld = self.game.profile.emergence.living_dungeons
        ld.note_player_enter(DELVE_ID)
        band = ld.infestation_band(DELVE_ID)
        self.fights.reset()
        self.city.configure(replace(self.sim.snapshot(), infestation=band))
        self._sync_bell()
        if any(m.alive and m.id.endswith(INFESTATION_SUFFIX) for m in self.city.monsters):
            self.game.mmo.push_system(
                "Old Cinderstead is crawling. Expect more in the streets than usual." if band == 2
                else "Something has been stirring in Old Cinderstead; there are a few extra bodies in the streets.",
                rgb=(226, 178, 132),
            )

    def leave_city(self) -> None:
        self._count_fallen()
        self.fights.reset()

    def _sync_bell(self) -> None:
        self.city.bell_state = (
            "broken" if not self.sim.bell_repaired else ("humming" if self.sim.bell_cooldown > 0.0 else "ready")
        )

    # --- frame updates ------------------------------------------------------------------------------------------
    def update(self, dt: float) -> None:
        """Runs once per gameplay frame, before the combat controller."""
        g = self.game
        in_city = g.current_zone == "cinder_city"
        self._update_exposure(dt, in_city)
        if in_city:
            self._sync_bell()
            self.city.wyrd_sight = self.wyrd_sight
            self._count_fallen()
            allies = [m for m in self.city.monsters if m.is_player_ally and m.alive]
            self.fights.update(
                self.city, self.city.monsters, dt, g.player.x, g.player.z,
                allies=allies, hidden=bool(g.player_effects.is_invisible),
            )
            for m in self.fights.fallen:
                self._drop_spoils(m)
            self.fights.fallen.clear()
            self._update_gideon(dt)
        elif g.current_zone == "overworld":
            self._update_overworld_hounds()

    def _count_fallen(self) -> None:
        """Report everyone who died since the last look to the war."""
        fell = False
        for m in self.city.monsters:
            if m.alive or getattr(m, "ward_counted", False):
                continue
            m.ward_counted = fell = True
            if not getattr(m, "brawl_death", False) and m.species_id != "loot_chest":
                self._fought.add(self.city.stretch_of(m))
            faction = getattr(m, "ward_faction", "")
            if not faction:
                continue
            ward = self.city.district_at(m.x, m.z)
            if getattr(m, "brawl_death", False):
                self.sim.note_brawl_death(ward, faction)
                continue
            for line in self.sim.note_kill(ward, faction, getattr(m, "ward_rank", "")):
                self.game.profile.emergence.post_cinder_news(line, 2)
        if fell:
            self._note_cleared_stretches()

    def _note_cleared_stretches(self) -> None:
        """An emptied ward quietens the delve like cleared tomb rooms do, provided the player had a hand in it."""
        for stretch in sorted(self._fought - self.city.cleared_stretches - {""}):
            if any(m.alive and m.species_id != "loot_chest" and self.city.stretch_of(m) == stretch
                   for m in self.city.monsters):
                continue
            self.city.cleared_stretches.add(stretch)
            self._fought.discard(stretch)
            self.game.profile.emergence.living_dungeons.note_player_room_clear(DELVE_ID, rooms=ROOMS_PER_STRETCH)

    def _drop_spoils(self, m: Any) -> None:
        """What the loser of a street fight leaves behind for whoever waited it out."""
        combat = self.game.combat
        combat._spawn_coin_burst(m.x, m.y, m.z, int(m.level) * self.rng.randint(3, 7), self.rng)
        if self.rng.random() < 0.25:
            from assets.items import make_inventory_item

            combat.spawn_ground_item(make_inventory_item("rg_wyrd_dust", quantity=1, rng=self.rng), m.x, m.y, m.z, rng=self.rng)

    def _update_exposure(self, dt: float, in_city: bool) -> None:
        from world.overworld_data import dominant_biome

        g = self.game
        self._stones_check -= dt
        if self._stones_check <= 0.0:
            self._stones_check = 1.0
            self._stones = carried_wyrdstone(g.profile.inventory)
            self._here = in_city or (
                g.current_zone == "overworld" and dominant_biome(g.player.x, g.player.z) == "cinderstead"
            )
        what = self.sim.update_exposure(dt, self._stones, self._here)
        if what == "scent":
            g.mmo.push_system("The raw Wyrdstone in your pack is humming. Something has caught the scent.", rgb=(168, 236, 128))
        elif what == "pack" and self._spawn_pack(PACK_SIZE, g.player.x, g.player.z, 15.0, hunting=True):
            g.mmo.push_system("Wyrd-hounds howl nearby. They want what you are carrying.", rgb=(255, 176, 120))

    def _spawn_pack(self, count: int, cx: float, cz: float, dist: float, *, hunting: bool, tag: str = "scent") -> int:
        from assets.monsters import spawn_monster

        g = self.game
        world, monsters = g.active_world, g.active_monsters
        if hunting and any(m.alive and str(m.id).startswith(PACK_PREFIX + "scent") for m in monsters):
            return 0
        self._pack_serial += 1
        base = self.rng.uniform(0.0, math.tau)
        in_city = g.current_zone == "cinder_city"
        placed = 0
        for i in range(count):
            for attempt in range(10):
                a = base + i * 0.35 + attempt * 0.63
                r = dist * (1.0 - 0.05 * attempt)
                x, z = world.resolve_collisions(cx + math.sin(a) * r, cz + math.cos(a) * r, player_radius=0.7)
                y, wet = world.sample_ground(x, z)
                far_enough = math.hypot(x - g.player.x, z - g.player.z) > (7.0 if hunting else 0.0)
                if wet or not far_enough or (in_city and abs(y - g.player.y) > 2.4):
                    continue
                mid = f"{PACK_PREFIX}{tag}{self._pack_serial}_{i}"
                m = spawn_monster(
                    "wyrd_hound", mid, x, z, y=y, temperament="aggressive",
                    facing_deg=math.degrees(math.atan2(g.player.x - x, g.player.z - z)),
                    seed=self.rng.randrange(1 << 30), level=16 if in_city else 12,
                )
                if hunting:
                    m.home_x, m.home_z = g.player.x, g.player.z
                    m.engaged = True
                monsters.append(m)
                placed += 1
                break
        return placed

    def _update_overworld_hounds(self) -> None:
        g, sim = self.game, self.sim
        monsters = g.world_data.monsters
        px, pz = g.player.x, g.player.z
        raiders = 0
        purge = False
        for m in monsters:
            if not str(m.id).startswith(PACK_PREFIX):
                continue
            is_raider = str(m.id).startswith(PACK_PREFIX + "raid")
            if not m.alive and not getattr(m, "ward_counted", False):
                m.ward_counted = True
                if is_raider:
                    self._raid_left = max(0, self._raid_left - 1)
                    if sim.note_raider_slain(self._raid_left):
                        g.profile.emergence.post_cinder_news("a traveler broke the hound raid on the Cinderstead Outskirts", 1)
                        self._camp_thanks()
            if m.removed:
                purge = True
            elif math.hypot(m.x - px, m.z - pz) > PACK_DESPAWN or (is_raider and sim.raid_hours <= 0.0 and not m.engaged):
                m.removed = purge = True
            elif is_raider and m.alive:
                raiders += 1
        if purge:
            monsters[:] = [m for m in monsters if not (m.removed and str(m.id).startswith(PACK_PREFIX))]
        if sim.raid_hours <= 0.0:
            return
        from world.overworld_data import CINDERSTEAD_OUTSKIRTS_CENTER as camp

        if self._raid_serial != sim.raid_serial:
            self._raid_serial, self._raid_left = sim.raid_serial, 3 + sim.camp_tier
        if not raiders and self._raid_left > 0 and math.hypot(px - camp[0], pz - camp[1]) < RAID_SIGHT:
            placed = self._spawn_pack(self._raid_left, camp[0], camp[1], 11.0, hunting=False, tag="raid")
            self._raid_left = max(placed, 1)

    def _camp_thanks(self) -> None:
        g = self.game
        npc = next((n for n in g.world_data.overworld_npcs if n.npc_id == "watchman_malachi"), None)
        if npc is not None:
            npc.chat_text = "That's the last of them! The camp owes you."
            npc.chat_until = g.elapsed + 6.0
            g.mmo.push_dialogue(npc.name, "Cinderstead Outskirts", npc.chat_text, rgb=(246, 232, 198))

    # --- wyrd_gideon --------------------------------------------------------------------------------------------
    def _update_gideon(self, dt: float) -> None:
        npc = self.city.gideon_npc
        self._call_out -= dt
        if npc is None or self._call_out > 0.0:
            return
        g = self.game
        if math.hypot(npc.x - g.player.x, npc.z - g.player.z) > 16.0:
            return
        if self.city.gideon_threatened():
            self._call_out = 14.0
            self._gideon_says(self.rng.choice((
                "Over here! They have me boxed in!", "A little help? A lot of help?", "I had a plan. This was not it.",
            )))

    def _gideon_says(self, line: str) -> None:
        g, npc = self.game, self.city.gideon_npc
        npc.chat_text = line
        npc.chat_until = g.elapsed + 5.0
        g.mmo.push_dialogue(npc.name, "Old Cinderstead", line, rgb=(176, 240, 160))

    def talk_to_gideon(self) -> None:
        from assets.items import make_inventory_item

        g, sim, city = self.game, self.sim, self.city
        if city.gideon_npc is None:
            return
        if city.gideon_threatened():
            self._gideon_says("Talk later! Swing now!")
            return
        trouble = city.snapshot.gideon is not None and city.snapshot.gideon[1] == "trouble"
        if sim.meet_gideon():
            item = make_inventory_item("min_comet_glass" if trouble else "pot_ash_salve_d", quantity=1, rng=self.rng)
            if g.profile.inventory.add_item(item) is not None:
                g.inventory_ui.refresh()
            else:
                g.combat.spawn_ground_item(item, g.player.x, g.player.y, g.player.z, rng=self.rng)
            self._gideon_says(
                f"I owe you my skin. Take the {item.name}; I nearly died for it, so it may as well be yours." if trouble
                else f"You found me! Sit a moment. Take this {item.name}; the hounds go blind to you with it on."
            )
            if trouble:
                g.world_history.record("You pulled wyrd_gideon out of a corner in Old Cinderstead.", category="world")
            g.persist()
            return
        ward = min(WARD_NAMES, key=lambda w: sim.grip[w])
        self._gideon_says(self.rng.choice((
            f"The {FACTION_NAMES[sim.holders[ward]]} are losing their hold on {WARD_NAMES[ward]}. Watch it.",
            "Ring that old bell and half the city walks up the hill. Then the squares below are yours.",
            "Let them fight each other first. Then go through the pockets.",
            sim.malachi_report(self.rng),
        )))

    # --- the bell -----------------------------------------------------------------------------------------------
    def use_bell(self) -> None:
        g, sim = self.game, self.sim
        if not sim.bell_repaired:
            if carried_wyrdstone(g.profile.inventory) < BELL_COST_WYRDSTONE or g.profile.currency.total_copper < BELL_COST_COPPER:
                g.set_toast(f"The bell is cracked. Mending it takes {BELL_COST_WYRDSTONE} Raw Wyrdstone and 25 silver.", 3.4)
                return
            if not spend_wyrdstone(g.profile.inventory, BELL_COST_WYRDSTONE):
                g.set_toast("Only plain Raw Wyrdstone will melt into the crack.", 2.8)
                return
            g.profile.currency.spend(BELL_COST_COPPER)
            sim.repair_bell()
            self._sync_bell()
            g.inventory_ui.refresh()
            g.inventory_ui.refresh_currency()
            g.set_toast("Molten Wyrdstone fills the crack. The city bell can ring again.", 3.6)
            g.world_history.record("You mended the great bell of Old Cinderstead.", category="world", importance=1)
            g.persist()
            return
        if not sim.ring_bell():
            g.set_toast("The bell is still humming. Let it fall quiet first.", 2.4)
            return
        self._sync_bell()
        heard = self.fights.ring(self.city, self.city.monsters)
        scene = g.cinder_city_scene
        if scene is not None:
            scene.ring_bell()
        g.set_toast("The bell tolls over Old Cinderstead. Footsteps turn toward the belfry." if heard
                    else "The bell tolls, and nothing answers.", 3.4)

    # --- the Outskirts camp ---------------------------------------------------------------------------------------
    def rest_at_infirmary(self) -> None:
        g = self.game
        if not self.sim.rest_at_infirmary():
            g.set_toast("The cots are full. Come back in a few hours.", 2.4)
            return
        g.combat.hp = g.combat.max_hp
        g.player_effects.cleanse()
        g._sync_character_stats()
        g.set_toast("The camp healers clean your wounds and scrub the Wyrd-scent from your gear.", 3.4)

    def infirmary_near(self, px: float, pz: float) -> bool:
        from world.cinder_marks_data import INFIRMARY_POS

        return self.sim.camp_tier >= 2 and math.hypot(px - INFIRMARY_POS[0], pz - INFIRMARY_POS[1]) <= INFIRMARY_REACH

    def note_sale(self, npc_id: str, item: Any) -> None:
        if npc_id in ("cinderstead_apothecary_morwen", "cinderstead_fence_silas"):
            self.sim.note_trade(item.item_id, int(getattr(item, "quantity", 1) or 1))

    def note_consumed(self, item_id: str) -> str:
        """Ash-Salve covers the scent of raw Wyrdstone. Returns a message part, or ""."""
        if not str(item_id).startswith("pot_ash_salve"):
            return ""
        self.sim.apply_salve()
        return "Wyrd-scent masked"

    def talk_line(self, npc_id: str) -> str | None:
        """News from the three founders of the camp, or None to let them say something else."""
        if npc_id == "watchman_malachi" and self.rng.random() < 0.7:
            return self.sim.malachi_report(self.rng)
        if npc_id in ("cinderstead_apothecary_morwen", "cinderstead_fence_silas") and self.rng.random() < 0.5:
            return self.sim.camp_remark(npc_id, self.rng)
        return None

    def chest_bonus(self, x: float, z: float) -> int:
        return self.city.chest_bonus_at(x, z) if self.game.current_zone == "cinder_city" else 0
