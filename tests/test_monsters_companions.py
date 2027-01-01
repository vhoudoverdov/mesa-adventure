"""Monsters, critters, AI ticks, flee mechanics, mounts, guards, and hired mercenaries."""
from __future__ import annotations

import math

from tests._mesa_base import (
    MesaWorldTestCase,
    get_wiki_data,
    Aquatic,
    Badger,
    Bear,
    Beast,
    Butterfly,
    CombatController,
    Critter,
    DWARVEN_CENTER,
    FAST_TRAVEL_SPOTS,
    Humanoid,
    LootChest,
    MESA_CENTER,
    MONSTER_TYPES,
    Mage,
    MagicWeapon,
    MeleeWeapon,
    MiningSession,
    Monster,
    Path,
    Penguin,
    Pickaxe,
    PlayerProfile,
    RangedWeapon,
    Shield,
    ShortSword,
    Skeleton,
    Squirrel,
    Stoat,
    TombDungeon,
    TombRoomWorldData,
    Trident,
    Undead,
    WEAPON_CATALOG,
    WORLD_BOUND,
    Weapon,
    WorldData,
    Zombie,
    dominant_biome,
    random,
    spawn_monster,
    unittest,
)


def _coplanar_violations(
    tag: str,
    node: dict,
    eps: float = 0.0059,
    same_color_rgb: tuple | None = None,
    *,
    check_all_same_color: bool = False,
    normal_axis: int | None = None,
) -> list[str]:
    """Same-normal coplanar face pairs between axis-aligned boxes of an exported model tree.

    When `check_all_same_color=True`, every overlapping same-color pair is also audited (needed for shadow-mapped
    shields where tied depths self-shadow/hatch even for identical RGBs). When `normal_axis` (0=X, 2=Z) is set,
    boxes rotated only around that normal axis (e.g. 45-deg diamond shield plates or diagonal emblems) still have
    their parallel front/back planes audited against overlapping boxes.
    """
    import math

    boxes: list[tuple[float, ...]] = []
    rot_boxes: list[tuple[float, ...]] = []

    def walk(n: dict, px=0.0, py=0.0, pz=0.0, sx=1.0, sy=1.0, sz=1.0) -> None:
        lp, lr, ls = n.get("p", [0.0] * 3), n.get("r", [0.0] * 3), n.get("s", [1.0] * 3)
        wx, wy, wz = px + lp[0] * sx, py + lp[1] * sy, pz + lp[2] * sz
        wsx, wsy, wsz = sx * ls[0], sy * ls[1], sz * ls[2]
        if any(abs(a) > 2.0 for a in lr):
            if (
                normal_axis is not None
                and "c" in n
                and n.get("m", "cube") == "cube"
                and all(abs(lr[ax]) <= 2.0 for ax in range(3) if ax != normal_axis)
            ):
                rot_boxes.append((wx, wy, wz, wsx, wsy, wsz, lr[normal_axis], *n["c"][:3]))
            return
        if "c" in n and n.get("m", "cube") == "cube":
            boxes.append((wx, wy, wz, wsx, wsy, wsz, *n["c"][:3]))
        for ch in n.get("ch", []):
            walk(ch, wx, wy, wz, wsx, wsy, wsz)

    walk(node)

    def ov(a0: float, a1: float, b0: float, b1: float) -> bool:
        return min(a1, b1) - max(a0, b0) > 0.004

    def _same_skip(ca: tuple, cb: tuple) -> bool:
        if check_all_same_color or ca != cb:
            return False
        return same_color_rgb is None or any(abs(x * 255.0 - y) > 0.6 for x, y in zip(ca[:3], same_color_rgb))

    out: list[str] = []
    for i, a in enumerate(boxes):
        ab = (a[0] - a[3] / 2, a[0] + a[3] / 2, a[1] - a[4] / 2, a[1] + a[4] / 2, a[2] - a[5] / 2, a[2] + a[5] / 2)
        for j in range(i + 1, len(boxes)):
            b = boxes[j]
            if _same_skip(a[6:], b[6:]):
                continue
            bb = (b[0] - b[3] / 2, b[0] + b[3] / 2, b[1] - b[4] / 2, b[1] + b[4] / 2, b[2] - b[5] / 2, b[2] + b[5] / 2)
            for k0, k1, (u0, u1), (v0, v1), names in (
                (0, 1, (2, 3), (4, 5), ("-X", "+X")),
                (2, 3, (0, 1), (4, 5), ("-Y", "+Y")),
                (4, 5, (0, 1), (2, 3), ("-Z", "+Z")),
            ):
                if ov(ab[u0], ab[u1], bb[u0], bb[u1]) and ov(ab[v0], ab[v1], bb[v0], bb[v1]):
                    for k, nm in ((k0, names[0]), (k1, names[1])):
                        if abs(ab[k] - bb[k]) < eps:
                            out.append(f"{tag} {nm} box#{i}({ab[k]:.3f}) vs box#{j}({bb[k]:.3f})")

    if normal_axis is not None and rot_boxes:
        all_planar = [(*b[:6], 0.0, *b[6:]) for b in boxes] + rot_boxes
        n_aa = len(boxes)
        u_ax, v_ax = (1, 2) if normal_axis == 0 else (0, 1)
        n_names = ("-X", "+X") if normal_axis == 0 else ("-Z", "+Z")

        def _uv_bounds(item: tuple[float, ...]) -> tuple[float, float, float, float]:
            th = math.radians(item[6])
            cu, su = abs(math.cos(th)), abs(math.sin(th))
            hu = (cu * item[3 + u_ax] + su * item[3 + v_ax]) / 2.0
            hv = (su * item[3 + u_ax] + cu * item[3 + v_ax]) / 2.0
            return item[u_ax] - hu, item[u_ax] + hu, item[v_ax] - hv, item[v_ax] + hv

        for i in range(len(all_planar)):
            a = all_planar[i]
            au0, au1, av0, av1 = _uv_bounds(a)
            for j in range(max(i + 1, n_aa), len(all_planar)):
                b = all_planar[j]
                if _same_skip(a[7:], b[7:]):
                    continue
                bu0, bu1, bv0, bv1 = _uv_bounds(b)
                if ov(au0, au1, bu0, bu1) and ov(av0, av1, bv0, bv1):
                    for sgn, nm in ((-1.0, n_names[0]), (1.0, n_names[1])):
                        fa = a[normal_axis] + sgn * a[3 + normal_axis] / 2.0
                        fb = b[normal_axis] + sgn * b[3 + normal_axis] / 2.0
                        if abs(fa - fb) < eps:
                            out.append(f"{tag} {nm} planar#{i}({fa:.3f}) vs planar#{j}({fb:.3f})")
    return out


def _coplanar_obb_violations(
    tag: str,
    node: dict | None,
    eps: float = 0.0059,
    min_ov: float = 0.004,
) -> list[str]:
    """Full 3D OBB face-plane coplanar Z-fighting detector across arbitrarily rotated cubes."""
    import math
    import numpy as np

    if not node:
        return []

    def _rot_yxz(rx_d: float, ry_d: float, rz_d: float) -> np.ndarray:
        rx, ry, rz = math.radians(rx_d), math.radians(ry_d), math.radians(-rz_d)
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)
        Rx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float64)
        Ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
        Rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
        return Ry @ Rx @ Rz

    faces: list[tuple] = []

    def walk(n: dict, pmat: np.ndarray, path: str) -> None:
        lp, lr, ls = n.get("p", [0.0] * 3), n.get("r", [0.0] * 3), n.get("s", [1.0] * 3)
        M_loc = np.eye(4, dtype=np.float64)
        M_loc[:3, :3] = _rot_yxz(lr[0], lr[1], lr[2]) @ np.diag([float(ls[0]), float(ls[1]), float(ls[2])])
        M_loc[:3, 3] = [float(lp[0]), float(lp[1]), float(lp[2])]
        M = pmat @ M_loc
        if n.get("m") == "cube" and "c" in n:
            rgb = tuple(round(float(x) * 255) for x in n["c"][:3])
            A, c = M[:3, :3], M[:3, 3]
            e0, e1, e2 = 0.5 * A[:, 0], 0.5 * A[:, 1], 0.5 * A[:, 2]
            for ek, u, v, ax_nm in ((e0, e1, e2, "X"), (e1, e2, e0, "Y"), (e2, e0, e1, "Z")):
                if np.linalg.norm(u) < 1e-5 or np.linalg.norm(v) < 1e-5:
                    continue
                rn = np.cross(u, v)
                nl = float(np.linalg.norm(rn))
                if nl < 1e-8:
                    continue
                un = rn / nl
                rad = float(np.linalg.norm(u) + np.linalg.norm(v))
                for sgn, sl in ((-1.0, "-"), (1.0, "+")):
                    ov = sgn * ek
                    nv = un if float(np.dot(un, ov)) >= 0.0 else -un
                    faces.append((c + ov, nv, u, v, rad, rgb, f"{path}({sl}{ax_nm})", path))
        for i, ch in enumerate(n.get("ch", [])):
            walk(ch, M, f"{path}/{i}")

    walk(node, np.eye(4, dtype=np.float64), "r")
    hits: list[str] = []
    for i in range(len(faces)):
        fc1, n1, u1, v1, r1, rgb1, p1, b1 = faces[i]
        for j in range(i + 1, len(faces)):
            fc2, n2, u2, v2, r2, rgb2, p2, b2 = faces[j]
            if b1 == b2 or rgb1 == rgb2:
                continue
            if float(np.dot(n1, n2)) < 0.9985:
                continue
            diff = fc2 - fc1
            if abs(float(np.dot(diff, n1))) >= eps:
                continue
            if float(np.linalg.norm(diff)) > r1 + r2 + 0.01:
                continue
            ok = True
            for ax in (u1, v1, u2, v2):
                al = float(np.linalg.norm(ax))
                if al < 1e-7:
                    continue
                d_ax = ax / al
                c1 = float(np.dot(fc1, d_ax))
                e_1 = abs(float(np.dot(u1, d_ax))) + abs(float(np.dot(v1, d_ax)))
                c2 = float(np.dot(fc2, d_ax))
                e_2 = abs(float(np.dot(u2, d_ax))) + abs(float(np.dot(v2, d_ax)))
                if min(c1 + e_1, c2 + e_2) - max(c1 - e_1, c2 - e_2) <= min_ov:
                    ok = False
                    break
            if ok:
                hits.append(f"{tag} {p1} vs {p2}")
    return hits


class TestMonstersAndCompanions(MesaWorldTestCase):
    def test_weapons_monsters_passive_aggressive_and_combat_kill(self) -> None:
        # Abstract Weapon & ShortSword damage range [1, 5] + arc contact check
        sword = ShortSword()
        self.assertIsInstance(sword, Weapon)
        rng = random.Random(99)
        rolls = {sword.roll_damage(rng) for _ in range(120)}
        self.assertEqual(rolls, {1, 2, 3, 4, 5})
        self.assertTrue(sword.can_hit(0.0, 0.0, 0.0, 0.0, 2.0))       # directly ahead (+Z)
        self.assertFalse(sword.can_hit(0.0, 0.0, 0.0, 0.0, -2.2))     # behind explorer
        self.assertFalse(sword.can_hit(0.0, 0.0, 0.0, 0.0, 8.0))      # out of reach

        # Passive monster (Bear) ignores player standing nearby until provoked
        passive_z = spawn_monster("bear", "test_passive", 12.0, -4.0, temperament="passive", seed=1)
        self.assertIsInstance(passive_z, Monster)
        self.assertEqual(passive_z.temperament, "passive")

        dmg_from_passive = passive_z.update_ai(0.05, 12.0, -5.0, self.world)
        self.assertFalse(passive_z.engaged)
        self.assertEqual(dmg_from_passive, 0)

        # Skeletons, Skeleton Mages, and Undead Clerics are ALWAYS aggressive even if spawned with temperament="passive"
        sk_always = spawn_monster("skeleton", "test_sk_always", 12.0, -4.0, temperament="passive", seed=1)
        mg_always = spawn_monster("mage", "test_mg_always", 12.0, -4.0, temperament="passive", seed=2)
        uc_always = spawn_monster("undead_cleric", "test_uc_always", 12.0, -4.0, temperament="passive", seed=3)
        self.assertIsInstance(sk_always, Skeleton)
        self.assertEqual(sk_always.max_hp, 8)
        self.assertEqual(sk_always.hp, 8)
        self.assertEqual(sk_always.temperament, "aggressive")
        self.assertEqual(mg_always.temperament, "aggressive")
        self.assertEqual(uc_always.temperament, "aggressive")
        sk_always.update_ai(0.05, 12.0, -8.0, self.world)
        mg_always.update_ai(0.05, 12.0, -8.0, self.world)
        uc_always.update_ai(0.05, 12.0, -8.0, self.world)
        self.assertTrue(sk_always.engaged)
        self.assertTrue(mg_always.engaged)
        self.assertTrue(uc_always.engaged)

        # CombatController swings Short Sword, provokes passive Zombie, and kills it when HP hits 0
        combat = CombatController(weapon=sword)
        killed = False
        for _ in range(15):
            combat.cooldown_timer = 0.0
            evs = combat.try_attack(
                passive_z.x,
                passive_z.y,
                passive_z.z - 1.4,
                0.0,
                [passive_z],
                rng=rng,
            )
            self.assertTrue(any(e.kind in ("hit", "kill") for e in evs))
            self.assertTrue(passive_z.engaged)
            if any(e.kind == "kill" for e in evs):
                killed = True
                break
        self.assertTrue(killed)
        self.assertFalse(passive_z.alive)
        self.assertEqual(passive_z.hp, 0)
        self.assertEqual(combat.total_defeated, 1)

        # Death topple timer cleanly marks defeated monster as removed
        for _ in range(30):
            passive_z.update_ai(0.05, 0.0, 0.0, self.world)
        self.assertTrue(passive_z.removed)

        # Overworld & Tomb rooms contain Skeleton spawns (while Room 0 stays safe); all Skeletons & Mages are aggressive
        self.assertGreaterEqual(len(self.world.monsters), 2)
        dungeon = TombDungeon.generate(num_rooms=25, seed=42)
        self.assertEqual(len(dungeon.get_room(0).monsters), 0)
        self.assertGreaterEqual(sum(len(r.monsters) for r in dungeon.rooms), 15)
        for r in dungeon.rooms:
            for m in r.monsters:
                if m.species_id in ("skeleton", "mage"):
                    self.assertEqual(m.temperament, "aggressive")

        # Final Sun Sanctum room has a breakable 1-HP Metal Loot Chest + Return Portal to Room 0!
        sanctum = next(r for r in dungeon.rooms if r.archetype == "sun_sanctum")
        self.assertIsNotNone(sanctum.return_portal_pos)
        sw = TombRoomWorldData(sanctum)
        self.assertTrue(sw.is_near_return_portal(*sanctum.return_portal_pos))
        self.assertFalse(sw.is_near_return_portal(99.0, 99.0))

        chests = [m for m in sanctum.monsters if isinstance(m, LootChest)]
        self.assertEqual(len(chests), 1)
        chest = chests[0]
        self.assertEqual(chest.max_hp, 1)
        self.assertEqual(chest.temperament, "passive")
        init_xy = (chest.x, chest.z)
        self.assertEqual(chest.update_ai(0.05, chest.x, chest.z - 1.0, sw), 0)
        self.assertEqual((chest.x, chest.z), init_xy)  # never moves!

        # One sword hit shatters the chest and drops a burst of random treasure items onto the floor
        combat.cooldown_timer = 0.0
        evs = combat.try_attack(chest.x, chest.y, chest.z - 1.4, 0.0, [chest], rng=rng)
        self.assertTrue(any(e.kind == "kill" for e in evs))
        self.assertFalse(chest.alive)
        self.assertGreaterEqual(len(chest.dropped_loot), 8)
        for _ in range(60):
            chest.update_ai(0.05, chest.x, chest.z - 1.4, sw)
        self.assertTrue(all(item.landed for item in chest.dropped_loot))
        self.assertFalse(chest.removed)  # remains visible with scattered loot on floor!

    def test_badger_trident_shield_and_grassy_outdoor_spawns(self) -> None:
        # 1-level Weapon taxonomy: Weapon -> MeleeWeapon / RangedWeapon / MagicWeapon
        self.assertTrue(issubclass(MeleeWeapon, Weapon))
        self.assertTrue(issubclass(RangedWeapon, Weapon))
        self.assertTrue(issubclass(MagicWeapon, Weapon))
        self.assertIsInstance(ShortSword(), MeleeWeapon)
        self.assertIn("trident", WEAPON_CATALOG)
        self.assertIsInstance(WEAPON_CATALOG["trident"], Trident)
        self.assertIsInstance(WEAPON_CATALOG["trident"], MeleeWeapon)
        self.assertEqual(WEAPON_CATALOG["trident"].category, "melee")
        self.assertEqual(WEAPON_CATALOG["trident"].damage_type, "physical")

        # 1-level Monster taxonomy: Monster -> Undead / Beast / Humanoid / Aquatic
        self.assertTrue(issubclass(Undead, Monster))
        self.assertTrue(issubclass(Beast, Monster))
        self.assertTrue(issubclass(Humanoid, Monster))
        self.assertTrue(issubclass(Aquatic, Monster))
        self.assertTrue(issubclass(Skeleton, Undead))
        self.assertTrue(issubclass(Zombie, Undead))
        self.assertTrue(issubclass(Mage, Undead))
        self.assertTrue(issubclass(Badger, Beast))
        self.assertTrue(Aquatic.aquatic)

        self.assertIn("badger", MONSTER_TYPES)
        badger = spawn_monster("badger", "test_badger", 0.0, 0.0, temperament="passive", facing_deg=0.0, seed=7)
        self.assertIsInstance(badger, Badger)
        self.assertIsInstance(badger, Beast)
        self.assertIsInstance(badger, Monster)
        self.assertEqual(badger.family, "beast")
        self.assertIsInstance(badger.weapon, Trident)
        self.assertIsInstance(badger.shield, Shield)
        self.assertFalse(badger.can_cast_magic)
        self.assertFalse(badger.indoor_allowed)
        self.assertEqual(badger.native_biomes, ("valley",))
        self.assertEqual(badger.pop_projectiles(), [])

        # Shield softens frontal hits (3 -> 2) while rear hits take full damage (3 -> 3)
        frontal_dmg, _ = badger.take_damage(3, 0.0, 2.0)  # attacker directly in front (+Z)
        self.assertEqual(frontal_dmg, 2)
        rear_dmg, _ = badger.take_damage(3, 0.0, -2.0)    # attacker behind (-Z)
        self.assertEqual(rear_dmg, 3)

        # Outdoors-only: Badgers spawn on dry land in grassy Emerald Valley, and NEVER inside the Tomb
        badgers_ow = [m for m in self.world.monsters if m.species_id == "badger"]
        self.assertGreaterEqual(len(badgers_ow), 1)
        for b in badgers_ow:
            _, in_water = self.world.sample_ground(b.x, b.z)
            self.assertFalse(in_water, f"Badger {b.id} spawned in water!")
            self.assertEqual(dominant_biome(b.x, b.z), "valley")

        for seed in (17, 42, 108):
            dungeon = TombDungeon.generate(num_rooms=25, seed=seed)
            tomb_species = {m.species_id for rm in dungeon.rooms for m in rm.monsters}
            self.assertNotIn("badger", tomb_species)

    def test_hedgehog_curls_against_melee_only(self) -> None:
        hog = spawn_monster("hedgehog", "test_hog", 0.0, 0.0, temperament="passive", seed=7)
        self.assertIn("hedgehog", MONSTER_TYPES)
        self.assertEqual(hog.native_biomes, ("valley", "prairie"))

        # Ranged and spell hits go straight to take_damage and never make it curl
        self.assertEqual(hog.take_damage(2, 0.0, 2.0)[0], 2)
        self.assertFalse(hog.is_curled)

        # The first melee blow lands in full, then it curls and blades only scratch it
        self.assertEqual(hog.soften_melee(3), 3)
        self.assertTrue(hog.is_curled)
        self.assertEqual(hog.soften_melee(5), 1)
        self.assertEqual(hog.take_damage(3, 0.0, 2.0)[0], 3)
        self.assertTrue(hog.pop_notice())

        # Curled: no movement or attacks; it uncurls and stays open for a while
        for _ in range(75):
            self.assertEqual(hog.update_ai(0.05, 0.0, 1.0, self.world), 0)
        self.assertTrue(hog.is_curled)
        for _ in range(10):
            hog.update_ai(0.05, 0.0, 1.0, self.world)
        self.assertFalse(hog.is_curled)
        self.assertEqual(hog.soften_melee(3), 3)
        self.assertFalse(hog.is_curled)

        spawned = [m for m in self.world.monsters if m.species_id == "hedgehog"]
        self.assertGreaterEqual(len(spawned), 1)
        for m in spawned:
            self.assertFalse(self.world.sample_ground(m.x, m.z)[1], f"{m.id} spawned in water")
            self.assertIn(dominant_biome(m.x, m.z), hog.native_biomes)

    def test_taiga_biome_and_passive_bears(self) -> None:
        self.assertIn("taiga", FAST_TRAVEL_SPOTS)
        self.assertIn("bear", MONSTER_TYPES)
        self.assertTrue(issubclass(Bear, Beast))
        self.assertFalse(Bear.indoor_allowed)
        self.assertEqual(Bear.native_biomes, ("taiga",))

        # Exactly two passive Bears spawn outdoors in the Boreal Taiga on dry land
        bears = [m for m in self.world.monsters if m.species_id == "bear"]
        self.assertEqual(len(bears), 2)
        for b in bears:
            self.assertIsInstance(b, Bear)
            self.assertIsInstance(b, Beast)
            self.assertEqual(b.temperament, "passive")
            self.assertEqual(dominant_biome(b.x, b.z), "taiga")
            _, in_water = self.world.sample_ground(b.x, b.z)
            self.assertFalse(in_water, f"Bear {b.id} spawned in water!")

        # Bears never spawn inside the Tomb
        dungeon = TombDungeon.generate(num_rooms=25, seed=42)
        tomb_species = {m.species_id for rm in dungeon.rooms for m in rm.monsters}
        self.assertNotIn("bear", tomb_species)

    def test_dwarven_mountains_miners_pickaxe_and_ore_cleanup(self) -> None:
        # Pickaxe weapon is registered under MeleeWeapon
        self.assertIn("pickaxe", WEAPON_CATALOG)
        self.assertIsInstance(WEAPON_CATALOG["pickaxe"], Pickaxe)
        self.assertIsInstance(WEAPON_CATALOG["pickaxe"], MeleeWeapon)

        self.assertIn("dwarven", FAST_TRAVEL_SPOTS)

        # Dwarven Mountains extends SW of Mesa while leaving outer SW/W/S space inside WORLD_BOUND
        self.assertLess(DWARVEN_CENTER[0], MESA_CENTER[0] - 40.0)
        self.assertLess(DWARVEN_CENTER[1], MESA_CENTER[1] - 40.0)
        self.assertGreater(DWARVEN_CENTER[0], -WORLD_BOUND + 60.0)
        self.assertGreater(DWARVEN_CENTER[1], -WORLD_BOUND + 60.0)

        # The three living Dwarven Miners are townsfolk, not monsters: nothing can target them
        self.assertNotIn("dwarven_miner", MONSTER_TYPES)
        miners = [n for n in self.world.overworld_npcs if n.role == "dwarf_miner"]
        self.assertEqual(len(miners), 3)
        self.assertFalse({n.npc_id for n in miners} & {m.id for m in self.world.monsters})
        for miner in miners:
            self.assertEqual(miner.held_item, "pickaxe")
            self.assertGreaterEqual(len(miner.dialogue_lines), 3)
            self.assertEqual(dominant_biome(miner.x, miner.z), "dwarven")
            _, in_water = self.world.sample_ground(miner.x, miner.z)
            self.assertFalse(in_water, f"{miner.name} stands in water!")
            self.assertIs(self.world.find_nearby_overworld_npc(miner.x + 1.0, miner.z), miner)

        # Zero ore deposits in Emerald Valley, Golden Prairie, or Sunken Sun Tomb
        for dep in self.world.ore_deposits:
            self.assertNotIn(dep.biome, ("valley", "prairie", "tomb"))
            self.assertNotIn(dominant_biome(dep.x, dep.z), ("valley", "prairie"))

        # Rich ore deposits exist in Dwarven Mountains
        dwarven_ores = [d for d in self.world.ore_deposits if d.biome == "dwarven"]
        self.assertGreaterEqual(len(dwarven_ores), 8)

    def test_passive_critters_penguins_and_butterflies(self) -> None:
        # Critter subclasses Monster, is outdoors-only, and never engages the player
        self.assertTrue(issubclass(Critter, Monster))
        self.assertTrue(issubclass(Penguin, Critter))
        self.assertTrue(issubclass(Butterfly, Critter))
        self.assertIn("penguin", MONSTER_TYPES)
        self.assertIn("butterfly", MONSTER_TYPES)

        # Even if instantiated with "aggressive" or poked, critters remain passive & unengaged
        p_test = spawn_monster("penguin", "p_test", 0.0, 0.0, temperament="aggressive", seed=1)
        self.assertEqual(p_test.temperament, "passive")
        self.assertTrue(p_test.never_engages)
        self.assertEqual(p_test.attack_damage, 0)
        p_test.take_damage(1, 1.0, 0.0)
        self.assertFalse(p_test.engaged)
        dmg = p_test.update_ai(0.05, 0.5, 0.0, self.world, player_alive=True)
        self.assertEqual(dmg, 0)
        self.assertFalse(p_test.engaged)

        # All Penguins spawn strictly in Alpine Peaks on dry land
        penguins = [m for m in self.world.monsters if m.species_id == "penguin"]
        self.assertGreaterEqual(len(penguins), 4)
        for p in penguins:
            self.assertIsInstance(p, Penguin)
            self.assertEqual(dominant_biome(p.x, p.z), "alpine")
            _, in_water = self.world.sample_ground(p.x, p.z)
            self.assertFalse(in_water, f"Penguin {p.id} spawned in water!")

        # All Butterflies spawn strictly in Golden Prairie with multiple distinct wing colors
        butterflies = [m for m in self.world.monsters if m.species_id == "butterfly"]
        self.assertGreaterEqual(len(butterflies), 9)
        wing_colors = set()
        for b in butterflies:
            self.assertIsInstance(b, Butterfly)
            self.assertEqual(dominant_biome(b.x, b.z), "prairie")
            wing_colors.add(b.wing_colors)
            _, in_water = self.world.sample_ground(b.x, b.z)
            self.assertFalse(in_water, f"Butterfly {b.id} spawned in water!")
        self.assertGreaterEqual(len(wing_colors), 4)

        # All Squirrels spawn strictly in Emerald Valley on dry land
        self.assertTrue(issubclass(Squirrel, Critter))
        self.assertIn("squirrel", MONSTER_TYPES)
        squirrels = [m for m in self.world.monsters if m.species_id == "squirrel"]
        self.assertGreaterEqual(len(squirrels), 4)
        for sq in squirrels:
            self.assertIsInstance(sq, Squirrel)
            self.assertEqual(sq.temperament, "passive")
            self.assertTrue(sq.never_engages)
            self.assertEqual(dominant_biome(sq.x, sq.z), "valley")
            _, in_water = self.world.sample_ground(sq.x, sq.z)
            self.assertFalse(in_water, f"Squirrel {sq.id} spawned in water!")

        # All White Stoats spawn strictly in Boreal Taiga on dry land
        self.assertTrue(issubclass(Stoat, Critter))
        self.assertIn("stoat", MONSTER_TYPES)
        stoats = [m for m in self.world.monsters if m.species_id == "stoat"]
        self.assertGreaterEqual(len(stoats), 4)
        for st in stoats:
            self.assertIsInstance(st, Stoat)
            self.assertEqual(st.temperament, "passive")
            self.assertTrue(st.never_engages)
            self.assertEqual(dominant_biome(st.x, st.z), "taiga")
            _, in_water = self.world.sample_ground(st.x, st.z)
            self.assertFalse(in_water, f"Stoat {st.id} spawned in water!")

    def test_lantern_fen_red_salamander_and_firefly(self) -> None:
        from assets.monsters import Beast, Critter, Firefly, RedSalamander

        self.assertIn("red_salamander", MONSTER_TYPES)
        self.assertIn("firefly", MONSTER_TYPES)
        self.assertTrue(issubclass(RedSalamander, Beast))
        self.assertTrue(issubclass(Firefly, Critter))

        sals = [m for m in self.world.monsters if m.species_id == "red_salamander"]
        self.assertGreaterEqual(len(sals), 3)
        for s in sals:
            self.assertIsInstance(s, RedSalamander)
            self.assertEqual(s.temperament, "aggressive")
            self.assertEqual(dominant_biome(s.x, s.z), "fen")
            _, in_water = self.world.sample_ground(s.x, s.z)
            self.assertFalse(in_water, f"RedSalamander {s.id} spawned in water!")
        # Solitary: pairwise spacing between salamanders should be >= 10u
        for i in range(len(sals)):
            for j in range(i + 1, len(sals)):
                d = ((sals[i].x - sals[j].x) ** 2 + (sals[i].z - sals[j].z) ** 2) ** 0.5
                self.assertGreaterEqual(d, 10.0)

        flies = [m for m in self.world.monsters if m.species_id == "firefly"]
        self.assertGreaterEqual(len(flies), 6)
        for f in flies:
            self.assertIsInstance(f, Firefly)
            self.assertTrue(f.never_engages)
            self.assertEqual(dominant_biome(f.x, f.z), "fen")
            _, in_water = self.world.sample_ground(f.x, f.z)
            self.assertFalse(in_water, f"Firefly {f.id} spawned in water!")

    def test_caldera_goblins_and_orcs(self) -> None:
        import json
        import math
        from pathlib import Path
        from assets.monsters import Beast, Goblin, MONSTER_TYPES, Orc, spawn_monster
        from assets.weapons import GreatSword, SmallClub

        # Both Goblin and Orc subclass Beast and are registered in MONSTER_TYPES
        self.assertTrue(issubclass(Goblin, Beast))
        self.assertTrue(issubclass(Orc, Beast))
        self.assertIn("goblin", MONSTER_TYPES)
        self.assertIn("orc", MONSTER_TYPES)

        # Always aggressive even if caller passes temperament="passive"
        g_probe = spawn_monster("goblin", "g_probe", 0.0, 0.0, temperament="passive", seed=1)
        o_probe = spawn_monster("orc", "o_probe", 0.0, 0.0, temperament="passive", seed=2)
        self.assertEqual(g_probe.temperament, "aggressive")
        self.assertEqual(o_probe.temperament, "aggressive")
        self.assertIsInstance(g_probe.weapon, SmallClub)
        self.assertIsInstance(o_probe.weapon, GreatSword)
        self.assertGreater(o_probe.max_hp, g_probe.max_hp)

        # Goblins spawn in Obsidian Caldera in groups of 3 on dry land
        goblins = [m for m in self.world.monsters if m.species_id == "goblin"]
        self.assertGreaterEqual(len(goblins), 6)
        self.assertEqual(len(goblins) % 3, 0)
        for g in goblins:
            self.assertEqual(dominant_biome(g.x, g.z), "caldera")
            _, in_water = self.world.sample_ground(g.x, g.z)
            self.assertFalse(in_water, f"Goblin {g.id} spawned in water!")
            # Each goblin has 2 packmates within 4.5 units
            mates = [o for o in goblins if o is not g and math.hypot(o.x - g.x, o.z - g.z) <= 4.5]
            self.assertEqual(len(mates), 2, f"Goblin {g.id} should be in a group of 3!")

        # Roaming Orcs spawn solitary in Obsidian Caldera on dry land (spaced well apart; gatehouse sentinels flank the Keep)
        orcs = [m for m in self.world.monsters if m.species_id == "orc" and not m.id.startswith("caldera_keep_guard")]
        self.assertGreaterEqual(len(orcs), 3)
        for idx, o in enumerate(orcs):
            self.assertEqual(dominant_biome(o.x, o.z), "caldera")
            _, in_water = self.world.sample_ground(o.x, o.z)
            self.assertFalse(in_water, f"Orc {o.id} spawned in water!")
            for o2 in orcs[idx + 1:]:
                self.assertGreaterEqual(math.hypot(o.x - o2.x, o.z - o2.z), 12.0, "Orcs should be solitary!")

        # Explorer's Guide exports both Goblin and Orc with their weapons & 3D models
        root = Path(__file__).resolve().parent.parent
        wiki_data = get_wiki_data()
        by_id = {m["id"]: m for m in wiki_data["monsters"]}
        self.assertIn("goblin", by_id)
        self.assertIn("orc", by_id)
        self.assertEqual(by_id["goblin"]["family"], "beast")
        self.assertEqual(by_id["orc"]["family"], "beast")
        self.assertEqual(by_id["goblin"]["equipment"]["weapon"]["id"], "small_club")
        self.assertEqual(by_id["orc"]["equipment"]["weapon"]["id"], "great_sword")
        self.assertGreater(by_id["goblin"]["part_count"], 10)
        self.assertGreater(by_id["orc"]["part_count"], 20)

    def test_badlands_ogres_ogre_mage_and_enrage_buff(self) -> None:
        import json
        from pathlib import Path
        from assets.combat import CombatController
        from assets.monsters import Humanoid, MONSTER_TYPES, Ogre, OgreMage, spawn_monster
        from assets.weapons import HugeClub

        # Both Ogre and OgreMage subclass Humanoid and are registered
        self.assertTrue(issubclass(Ogre, Humanoid))
        self.assertTrue(issubclass(OgreMage, Humanoid))
        self.assertIn("ogre", MONSTER_TYPES)
        self.assertIn("ogre_mage", MONSTER_TYPES)

        ogres = [m for m in self.world.monsters if m.species_id == "ogre"]
        ogre_mages = [m for m in self.world.monsters if m.species_id == "ogre_mage"]
        self.assertGreaterEqual(len(ogres), 2)
        self.assertGreaterEqual(len(ogre_mages), 1)
        for m in ogres + ogre_mages:
            self.assertEqual(dominant_biome(m.x, m.z), "badlands")
            _, in_water = self.world.sample_ground(m.x, m.z)
            self.assertFalse(in_water, f"{m.id} spawned in water!")

        # Ogre wields HugeClub; Ogre Mage casts Strength Buff that enrages nearby Ogre (+damage, +speed)
        ogre = spawn_monster("ogre", "test_ogre", 0.0, 0.0, seed=10)
        mage = spawn_monster("ogre_mage", "test_ogre_mage", 3.0, 0.0, seed=11)
        self.assertIsInstance(ogre.weapon, HugeClub)
        self.assertFalse(ogre.is_enraged)
        base_speed = ogre.move_speed

        # Unengaged wander tick (player far away) runs cleanly without attribute errors
        self.assertEqual(mage.update_ai(0.05, 100.0, 100.0, self.world, player_alive=True), 0)

        combat = CombatController()
        # Engage the Ogre Mage with a player within sight range -> buffs the nearby Ogre!
        events = combat.update(0.05, 6.0, 0.0, 0.0, [ogre, mage], self.world)
        self.assertTrue(ogre.is_enraged)
        self.assertGreater(ogre.move_speed, base_speed)
        self.assertGreaterEqual(ogre.attack_damage, ogre.weapon.min_damage + Ogre.ENRAGED_DAMAGE_BONUS)
        self.assertTrue(any(ev.kind == "buff" for ev in events))

        # Explorer's Guide exports both Ogre and Ogre Mage with Humanoid family & 3D models
        root = Path(__file__).resolve().parent.parent
        wiki_data = get_wiki_data()
        by_id = {m["id"]: m for m in wiki_data["monsters"]}
        self.assertIn("ogre", by_id)
        self.assertIn("ogre_mage", by_id)
        self.assertEqual(by_id["ogre"]["family"], "humanoid")
        self.assertEqual(by_id["ogre_mage"]["family"], "humanoid")
        self.assertEqual(by_id["ogre"]["equipment"]["weapon"]["id"], "huge_club")
        self.assertTrue(by_id["ogre_mage"]["traits"]["can_cast_magic"])
        self.assertGreater(by_id["ogre"]["part_count"], 25)
        self.assertGreater(by_id["ogre_mage"]["part_count"], 25)

    def test_all_monsters_smoke_tick_unengaged_and_engaged(self) -> None:
        from assets.combat import CombatController
        from assets.monsters import MONSTER_TYPES, spawn_monster
        from world.overworld_data import FAST_TRAVEL_SPOTS, WorldData

        # 1. Tick every overworld monster from the default Mesa spawn (real launch path)
        fresh_world = WorldData()
        spot = FAST_TRAVEL_SPOTS["mesa"]
        combat = CombatController()
        for _ in range(10):
            combat.update(0.05, spot.x, 0.0, spot.z, fresh_world.monsters, fresh_world)

        # 2. Exercise every registered monster species across idle/wander, engaged, and death ticks
        for idx, sp_id in enumerate(MONSTER_TYPES):
            m = spawn_monster(sp_id, f"smoke_{sp_id}", 0.0, 0.0, seed=idx + 1)
            for _ in range(3):
                m.update_ai(0.05, 200.0, 200.0, fresh_world, player_alive=True)
            for _ in range(3):
                m.update_ai(0.05, 2.0, 0.0, fresh_world, player_alive=True)
            m.take_damage(999, 2.0, 0.0)
            for _ in range(2):
                m.update_ai(0.05, 2.0, 0.0, fresh_world, player_alive=True)

    def test_enemy_health_bars_default_off_and_persists(self) -> None:
        prof = PlayerProfile()
        self.assertFalse(prof.show_enemy_health_bars)

        # Backwards-compatible load when key is absent -> defaults False
        legacy = PlayerProfile.from_dict({"version": 1})
        self.assertFalse(legacy.show_enemy_health_bars)

        # Toggling ON persists through save/load roundtrip
        prof.show_enemy_health_bars = True
        data = prof.to_dict()
        self.assertTrue(data["show_enemy_health_bars"])
        restored_on = PlayerProfile.from_dict(data)
        self.assertTrue(restored_on.show_enemy_health_bars)

        # Toggling OFF again persists cleanly
        restored_on.show_enemy_health_bars = False
        restored_off = PlayerProfile.from_dict(restored_on.to_dict())
        self.assertFalse(restored_off.show_enemy_health_bars)

        # Sun shadows default on (older saves too) and an OFF choice survives a save
        self.assertTrue(PlayerProfile.from_dict({}).sun_shadows)
        prof.sun_shadows = False
        self.assertFalse(PlayerProfile.from_dict(prof.to_dict()).sun_shadows)

    def test_brown_horse_beast_dark_forest_wagon_patrol(self) -> None:
        """BrownHorse subclasses Horse/Beast, spawns near Dark Forest wagon, stays near cart, and exports to wiki."""
        import json
        import math
        from assets.monsters import MONSTER_TYPES, Beast, BrownHorse, Horse
        from world.overworld_data import DARK_FOREST_CENTER, dominant_biome

        self.assertTrue(issubclass(Horse, Beast))
        self.assertTrue(issubclass(BrownHorse, Horse))
        self.assertIn("brown_horse", MONSTER_TYPES)

        horses = [m for m in self.world.monsters if m.species_id == "brown_horse" and m.id.startswith("dark_forest_horse_")]
        self.assertEqual(len(horses), 2)
        self.assertEqual({getattr(h, "coat_variant", "bay") for h in horses}, {"bay", "light"})
        h = horses[0]
        self.assertEqual(h.family, "beast")
        self.assertEqual(h.temperament, "passive")
        self.assertEqual(dominant_biome(h.x, h.z), "dark_forest")

        # Positioned right beside the Royal Forest Road wagon in Dark Forest
        wagon_x, wagon_z = DARK_FOREST_CENTER[0] + 42.0, DARK_FOREST_CENTER[1] - 4.0
        for horse in horses:
            self.assertLess(math.hypot(horse.x - wagon_x, horse.z - wagon_z), 10.5)

        # Emergence herd co-location nudges horses back together if separated > 11.5u
        from core.emergence import EmergenceManager
        em = EmergenceManager(seed=5)
        h0, h1 = horses[0], horses[1]
        orig_x0, orig_z0 = h0.x, h0.z
        h0.x, h0.z = h1.x + 15.0, h1.z
        nudges = em.tick_local_ecosystem(1.0, h1.x, h1.z, horses)
        self.assertGreaterEqual(nudges, 1)
        self.assertLess(math.hypot(h0._wander_x - h1.x, h0._wander_z - h1.z), 8.0)
        h0.x, h0.z = orig_x0, orig_z0

        # Patrol ticks keep the horse roaming gently near the wagon inside Dark Forest
        for _ in range(120):
            h.update_ai(0.1, 0.0, 0.0, self.world)
        self.assertEqual(dominant_biome(h.x, h.z), "dark_forest")
        self.assertLess(math.hypot(h.x - wagon_x, h.z - wagon_z), 12.0)

        # Wiki palette deduplication: zero duplicate paint names across all monsters, biomes & professions!
        root = Path(__file__).resolve().parent.parent
        wiki_data = get_wiki_data()
        self.assertIn("brown_horse", {m["id"] for m in wiki_data["monsters"]})
        for sec in ("monsters", "biomes", "professions"):
            for entry in wiki_data[sec]:
                pnames = [p["name"] for p in entry.get("palette", [])]
                self.assertEqual(len(pnames), len(set(pnames)), f"Duplicate palette in {sec}/{entry['id']}: {pnames}")

        # Mining strike variability spans both quick fractures (<4.5s) and deeper seams (>10s)
        import random
        from assets.professions.mining import MiningSession
        from core.save_data import PlayerProfile
        prof = PlayerProfile()
        dep = self.world.ore_deposits[0]
        ms = MiningSession()
        durs = []
        rng = random.Random(123)
        for _ in range(30):
            ok, _ = ms.try_start(dep.x + 0.5, dep.z, [dep], prof, rng=rng)
            self.assertTrue(ok)
            durs.append(ms.chip_duration)
            ms.cancel()
        self.assertLess(min(durs), 4.5)
        self.assertGreater(max(durs), 10.0)

    def test_forestman_bribe_refusal_rallies_nearby_allies(self):
        from assets.combat import CombatController
        from assets.monsters.forestman import Forestman
        from core.emergence import evaluate_monster_reactions

        # Place two Forestmen across the Hollow Tree clearing (~18u apart) and a third far away (~38u)
        fm1 = Forestman("fm_1", 0.0, 0.0, seed=1)
        fm2 = Forestman("fm_2", 18.0, 0.0, seed=2)
        fm3 = Forestman("fm_3", -38.0, 0.0, seed=3)
        monsters = [fm1, fm2, fm3]

        # Player stands 4u west of fm1 (so 22u from fm2) and refuses the bribe -> fm1 engages
        fm1.engaged = True
        rallied = evaluate_monster_reactions(
            trigger="engaged_in_combat",
            subject=fm1,
            monsters=monsters,
            biome_id="dark_forest",
        )
        rallied_ids = {r.id for r, _ in rallied}
        self.assertIn("fm_2", rallied_ids)
        self.assertNotIn("fm_3", rallied_ids)
        self.assertTrue(fm2.engaged)
        self.assertFalse(fm3.engaged)

        # Verify both fm1 and rallied fm2 remain engaged through CombatController.update() ticks
        combat = CombatController()
        fm1.x, fm1.z = 0.0, 0.0
        fm2.x, fm2.z = 18.0, 0.0
        fm2.engaged = False  # Let CombatController's engaged_in_combat loop rally fm2 automatically too!
        evs = combat.update(0.05, -4.0, 0.0, 0.0, monsters, self.world, biome_id="dark_forest")
        self.assertTrue(fm1.engaged)
        self.assertTrue(fm2.engaged)
        self.assertFalse(fm3.engaged)
        self.assertTrue(any(ev.kind == "alert" for ev in evs))

    def test_generalized_monster_flee_from_combat(self):
        from assets.combat import CombatController
        from assets.monsters import Goblin, Hierophant

        combat = CombatController()
        # 1. Hierophant uses `flee_when_alone = True` & `kneels_for_mercy = True`, emitting kneel log once when alone
        hie = Hierophant("hie_flee_1", 0.0, 0.0, seed=1)
        self.assertTrue(hie.flee_when_alone)
        self.assertTrue(hie.kneels_for_mercy)
        evs1 = combat.update(0.05, 4.0, 0.0, 0.0, [hie], self.world)
        flee_evs1 = [ev for ev in evs1 if ev.kind == "flee"]
        self.assertEqual(len(flee_evs1), 1)
        self.assertEqual(flee_evs1[0].message, "Hierophant kneels and begs for mercy.")
        self.assertTrue(hie.is_fleeing_combat)

        # Subsequent ticks while already kneeling must NOT spam duplicate combat log messages; stays kneeling in place
        evs2 = combat.update(0.05, 4.0, 0.0, 0.0, [hie], self.world)
        self.assertEqual([ev for ev in evs2 if ev.kind == "flee"], [])
        for _ in range(10):
            combat.update(0.05, 4.0, 0.0, 0.0, [hie], self.world)
        self.assertAlmostEqual(hie.x, 0.0, places=2)
        self.assertGreater(hie.kneel_progress, 0.9)

        # 2. Any other monster opting into `flee_hp_ratio` flees at low HP, logs "<Name> flees from combat.",
        #    and Adept's Fervor cancels fleeing!
        gob = Goblin("gob_coward", 12.0, -4.0, temperament="aggressive", seed=2)
        gob.flee_hp_ratio = 0.35
        gob.hp = max(1, int(gob.max_hp * 0.25))
        evs_g = combat.update(0.05, 16.0, 0.0, -4.0, [gob], self.world)
        flee_g = [ev for ev in evs_g if ev.kind == "flee"]
        self.assertEqual(len(flee_g), 1)
        self.assertEqual(flee_g[0].message, "Goblin flees from combat.")
        self.assertTrue(gob.is_fleeing_combat)
        self.assertFalse(gob.engaged)
        for _ in range(10):
            combat.update(0.05, 16.0, 0.0, -4.0, [gob], self.world)
        self.assertLess(gob.x, 11.4)

        # Inspiring with Adept's Fervor restores courage and stops fleeing
        gob.apply_fervor(60.0)
        self.assertFalse(gob.is_fleeing_combat)
        self.assertFalse(gob.should_flee_combat(16.0, -4.0, monsters=[gob], player_alive=True))

    def test_candelabra_wraith_sconce_crawler_and_chapel_spawns(self) -> None:
        from assets.monsters import CandelabraWraith, SconceCrawler, spawn_monster
        from world.tomb_dungeon import TombDungeon

        # 1. Candelabra Wraith starts with 5 lit candles; each cast snuffs one out!
        wraith = spawn_monster("candelabra_wraith", "cw_test", 0.0, 0.0, seed=11)
        self.assertIsInstance(wraith, CandelabraWraith)
        self.assertEqual(wraith.lit_candle_count, 5)
        wraith.engaged = True
        # Tick at mid-range (hover-strafe band 5..9.5u), close (flee), and far (approach)
        wraith.update_ai(0.1, 0.0, 7.0, self.world, player_alive=True)
        wraith.update_ai(0.1, 0.0, 2.0, self.world, player_alive=True)
        wraith.update_ai(0.1, 0.0, 12.0, self.world, player_alive=True)
        projs = wraith.try_cast_spell(0.1, 0.0, 0.0, 7.0, player_alive=True)
        self.assertTrue(len(projs) > 0)
        self.assertEqual(wraith.lit_candle_count, 4)

        # 2. Sconce-Crawler starts disguised & motionless until player enters ambush range or attacks
        crawler = spawn_monster("sconce_crawler", "sc_test", 0.0, 0.0, seed=19)
        self.assertIsInstance(crawler, SconceCrawler)
        self.assertTrue(crawler.disguised)
        self.assertEqual(crawler.unfold_progress, 0.0)
        crawler.update_ai(0.2, 20.0, 20.0, self.world, player_alive=True)
        self.assertTrue(crawler.disguised)
        self.assertEqual(crawler.unfold_progress, 0.0)
        # Step inside ambush range (<= 6.2u): awakens and unfolds iron spider legs!
        crawler.update_ai(0.2, 0.0, 4.0, self.world, player_alive=True)
        self.assertFalse(crawler.disguised)
        self.assertTrue(crawler.engaged)
        self.assertGreater(crawler.unfold_progress, 0.0)

        # 3. Forsaken Chapel populates both Candelabra Wraiths and Sconce-Crawlers
        chapel = TombDungeon.generate(num_rooms=25, seed=77, theme="forsaken_chapel")
        species = {m.species_id for rm in chapel.rooms for m in rm.monsters}
        self.assertIn("candelabra_wraith", species)
        self.assertIn("sconce_crawler", species)

    def test_mercenaries_whirlwind_stealth_phase_hiring_inventory_and_permadeath(self) -> None:
        import random
        from assets.combat.controller import CombatController
        from assets.items import make_inventory_item
        from assets.monsters import Skeleton
        from assets.monsters.mercenary import BarbarianMercenary, Mercenary, RogueMercenary
        from assets.npcs.townsfolk import make_faire_merchants
        from assets.professions.core import PlayerProfile
        from core.currency import Currency
        from core.inventory import Inventory
        from ui.mercenary_ui import hire_mercenary, transfer_item_between_inventories

        # 1. Captain Vane is stationed at the Grand Merchant Faire
        merchants = make_faire_merchants(0.0, 0.0, lambda x, z: 0.0)
        vane = next((n for n in merchants if n.npc_id == "merchant_vane"), None)
        self.assertIsNotNone(vane)
        self.assertEqual(vane.shop_id, "faire_mercenaries")

        # 2. Hiring Barbarian deducts currency; equipping gear boosts stats; replacing returns gear
        purse = Currency(total_copper=6000)
        player_inv = Inventory()
        sword = make_inventory_item("longsword", rng=random.Random(3))
        helm = make_inventory_item("rune_etched_barbute", rng=random.Random(4))
        player_inv.add_item(sword)
        player_inv.add_item(helm)

        ok, msg, barb, ov = hire_mercenary("merc_barbarian", purse, player_inv, None, 0.0, 0.0, 0.0)
        self.assertTrue(ok)
        self.assertIsInstance(barb, BarbarianMercenary)
        self.assertEqual(ov, [])
        self.assertEqual(purse.total_copper, 3500)

        # Torvald starts with Tundra Gothic Axe (Common, Two-Handed) equipped in his inventory by default!
        from assets.weapons.base import weapon_from_inventory_item
        default_axe = barb.inventory.get_equipped("weapon")
        self.assertIsNotNone(default_axe)
        self.assertEqual(default_axe.item_id, "tundra_gothic_axe")
        self.assertEqual(default_axe.name, "Tundra Gothic Axe")
        self.assertTrue(weapon_from_inventory_item(default_axe).two_handed)

        # Transfer sword & helm from player inventory to Barbarian (slots 1 & 2, after default axe at slot 0)
        ok_t1, _ = transfer_item_between_inventories(player_inv, barb.inventory, 0)
        ok_t2, _ = transfer_item_between_inventories(player_inv, barb.inventory, 1)
        self.assertTrue(ok_t1 and ok_t2)
        base_def = barb.defense
        ok_deny, deny_msg = barb.inventory.equip_slot(2)  # Magic barbute needs level 7 (Torvald is level 5)
        self.assertFalse(ok_deny)
        self.assertIn("Level", deny_msg)
        barb.set_char_level(12)
        ok_eq1, _ = barb.inventory.equip_slot(1)
        ok_eq2, _ = barb.inventory.equip_slot(2)
        self.assertTrue(ok_eq1 and ok_eq2)
        barb.sync_gear_stats()
        self.assertGreater(barb.defense, base_def)

        # Save/load round-trip on PlayerProfile preserves mercenary + equipped gear
        prof = PlayerProfile()
        prof.mercenary_data = barb.to_save_dict()
        loaded = PlayerProfile.from_dict(prof.to_dict())
        self.assertIsInstance(loaded.mercenary_data, dict)
        restored = Mercenary.from_save_dict(loaded.mercenary_data, 0.0, 0.0, 0.0)
        self.assertIsInstance(restored, BarbarianMercenary)
        self.assertIsNotNone(restored.inventory.get_equipped("weapon"))
        self.assertIsNotNone(restored.inventory.get_equipped("armor", "head"))

        # Barbarian Whirlwind AoE cleaves multiple nearby enemies
        e1 = Skeleton("ww_sk1", 1.2, 0.0, seed=10)
        e2 = Skeleton("ww_sk2", -1.2, 0.5, seed=11)
        e1.temperament = "aggressive"
        e2.temperament = "aggressive"
        barb.whirlwind_cooldown_timer = 0.0
        ww_hits = barb.try_whirlwind(0.05, [e1, e2])
        self.assertEqual(len(ww_hits), 2)
        self.assertGreater(barb.whirlwind_timer, 0.0)

        # Replacing Barbarian with Rogue returns Barbarian's 2 items to player_inv
        ok_rep, _, rogue, ov2 = hire_mercenary("merc_rogue", purse, player_inv, barb, 0.0, 0.0, 0.0)
        self.assertTrue(ok_rep)
        self.assertIsInstance(rogue, RogueMercenary)
        self.assertEqual(ov2, [])
        self.assertEqual(purse.total_copper, 6000 - 2500 - 2500)
        self.assertGreaterEqual(sum(1 for s in player_inv.active_bag.slots if s is not None), 2)

        # Rogue conditional stealth phase: starts solid, triggers on ambush (unengaged foe) or low HP
        self.assertFalse(rogue.stealth_active)
        unengaged_foe = Skeleton("ambush_sk", 4.0, 0.0, seed=19)
        unengaged_foe.engaged = False
        self.assertEqual(rogue.tick_stealth(0.05, target_enemy=unengaged_foe), "ambush")
        self.assertTrue(rogue.stealth_active)
        rng_r = random.Random(123)
        phased = 0
        for _ in range(120):
            rogue.hp = rogue.max_hp
            actual, _ = rogue.take_damage(4, 1.0, 0.0, rng=rng_r)
            if rogue.last_hit_phased:
                self.assertEqual(actual, 0)
                phased += 1
        self.assertGreater(phased, 12)
        self.assertLess(phased, 55)
        # Low-HP reflex also triggers stealth once cooldown expires
        rogue.stealth_active = False
        rogue.stealth_timer = 0.0
        rogue.stealth_cooldown = 0.0
        rogue.hp = max(1, int(rogue.max_hp * 0.40))
        self.assertEqual(rogue.tick_stealth(0.05, target_enemy=None), "low_hp")
        self.assertTrue(rogue.stealth_active)

        # Permadeath drops all equipped & bagged gear onto the ground permanently
        # First verify a living mercenary in a tomb vestibule NEVER seals the room's doors!
        from world.tomb_dungeon import TombDungeon
        chapel = TombDungeon.generate(num_rooms=5, seed=17, theme="forsaken_chapel")
        vestibule = chapel.rooms[0]
        self.assertEqual(vestibule.remaining_combat_monsters, 0)
        vestibule.monsters.append(rogue)
        self.assertEqual(vestibule.remaining_combat_monsters, 0)
        self.assertTrue(vestibule.combat_cleared)
        self.assertTrue(vestibule.is_solved)

        self.assertIsNotNone(rogue.inventory.get_equipped("weapon"))
        self.assertEqual(rogue.inventory.get_equipped("weapon").item_id, "twin_daggers")
        transfer_item_between_inventories(player_inv, rogue.inventory, 0)
        transfer_item_between_inventories(player_inv, rogue.inventory, 1)
        rogue.inventory.equip_slot(1)
        cc = CombatController()
        rogue.hp = 0
        events = cc.update(0.05, 0.0, 0.0, 0.0, [rogue], self.world)
        # The fallen mercenary plays its KO collapse and lingers before the body is cleared
        self.assertFalse(rogue.removed)
        self.assertIn(rogue.ko_style, ("kneel", "fallback"))
        self.assertEqual(len(cc.item_drops), 0)  # gear is kept on the fallen merc (revived by Brother Aldric)
        self.assertTrue(any(ev.kind == "merc_died" for ev in events))
        for _ in range(140):
            cc.update(0.05, 0.0, 0.0, 0.0, [rogue], self.world)
        self.assertTrue(rogue.removed)
        self.assertEqual(len(cc.item_drops), 0)
        self.assertEqual(sum(1 for it in rogue.inventory.active_bag.slots if it is not None), 3)

    def test_ko_dropped_weapon_falls_to_ground_beside_body(self) -> None:
        """A fallen wielder lets go: the weapon stays in hand at first, then falls and lies flat on the ground."""
        from core.ko_pose import KO_STYLES, blend_ko_weapon, ko_weapon_rest

        held_pos, held_rot = (0.42, 0.76, 0.18), (-18.0, 10.0, 0.0)
        for style in KO_STYLES:
            rest = ko_weapon_rest(style, 1.0)
            self.assertEqual(blend_ko_weapon(held_pos, held_rot, rest, 0.0), (held_pos, held_rot))
            prev_y = held_pos[1]
            for i in range(1, 60):
                (x, y, z), _rot = blend_ko_weapon(held_pos, held_rot, rest, i * 0.02)
                self.assertLessEqual(y, prev_y + 0.08)  # only falls (plus a small landing hop)
                prev_y = y
            (x, y, z), (pitch, yaw, roll) = blend_ko_weapon(held_pos, held_rot, rest, 5.0)
            for got, want in zip((x, y, z), rest[:3]):
                self.assertAlmostEqual(got, want)
            self.assertLess(y, 0.1)
            self.assertAlmostEqual(abs(pitch), 2.0)
            # Off-hand weapon lands on the opposite side
            self.assertLess(ko_weapon_rest(style, -1.0)[0], 0.0)

    def test_ko_collapse_poses_for_player_mercenaries_and_summon_shrink(self) -> None:
        """Both KO variations are smooth and end flat; the respawn prompt waits for them; summons shrink instead."""
        from assets.combat import CombatController
        from assets.monsters import Skeleton
        from assets.monsters.mercenary import BarbarianMercenary, HedgeMageMercenary, RogueMercenary
        from core.ko_pose import KO_STYLES, KO_RESPAWN_PAUSE, compute_ko_pose, ko_duration, rest_on_ground

        class _Pt:
            def __init__(self, y):
                self.y = y

            def getY(self):
                return self.y

        class _Piv:
            def __init__(self, low):
                self.y = -0.30
                self.low = low

            def getTightBounds(self, _root):
                return (_Pt(self.low + self.y), _Pt(self.low + self.y + 1.0))

        sunk = _Piv(-0.12)  # lowest point 0.12 under the root plane once at y=-0.30 -> -0.42
        lift = rest_on_ground(object(), sunk, clearance=0.015)
        self.assertAlmostEqual(lift, 0.435, places=3)
        self.assertAlmostEqual(sunk.low + sunk.y, 0.015, places=3)
        floating = _Piv(0.5)
        self.assertEqual(rest_on_ground(object(), floating), 0.0)  # only ever raises

        for style in KO_STYLES:
            dur = ko_duration(style)
            first = compute_ko_pose(style, 0.0)
            self.assertEqual((first.body_y, first.body_z, first.body_rot_x), (0.0, 0.0, 0.0))
            last = compute_ko_pose(style, dur + 5.0)
            self.assertAlmostEqual(abs(last.body_rot_x), 90.0, places=3)
            self.assertAlmostEqual(last.body_rot_x > 0.0, style == "kneel")  # face-down vs on the back
            prev = 0.0
            for i in range(101):
                p = compute_ko_pose(style, dur * i / 100.0)
                self.assertGreaterEqual(abs(p.body_rot_x), prev - 1e-9)  # monotonic, no snapping back
                self.assertLess(abs(abs(p.body_rot_x) - prev), 8.0)  # smooth, no pops
                prev = abs(p.body_rot_x)
                # Hip stays above the floor and the hips never drop below the prone resting height
                self.assertGreaterEqual(0.50 + p.body_y, 0.19)

        # Player: the respawn prompt only becomes available after the collapse + pause
        cc = CombatController(max_hp=3)
        cc._apply_player_damage(5, "Overseer", 0.0, 0.0, 0.0, [], [])
        self.assertTrue(cc.is_ko)
        self.assertIn(cc.ko_style, KO_STYLES)
        self.assertFalse(cc.ko_ready)
        cc.tick_ko(ko_duration(cc.ko_style) - 0.1)
        self.assertFalse(cc.ko_ready)
        cc.tick_ko(0.1 + KO_RESPAWN_PAUSE + 0.01)
        self.assertTrue(cc.ko_ready)
        cc.respawn([])
        self.assertFalse(cc.ko_ready)
        self.assertEqual(cc.ko_style, "")

        # All three mercenaries collapse (in either style) and linger before removal
        for cls in (BarbarianMercenary, RogueMercenary, HedgeMageMercenary):
            for style in KO_STYLES:
                merc = cls(f"ko_{cls.__name__}_{style}", 0.0, 0.0)
                combat = CombatController()
                merc.hp = 0
                combat.update(0.05, 5.0, 0.0, 0.0, [merc], self.world)
                merc.ko_style = style
                merc.ko_timer = 0.0
                self.assertFalse(merc.removed)
                combat.update(0.05, 5.0, 0.0, 0.0, [merc], self.world)
                self.assertGreater(merc.ko_timer, 0.0)
                self.assertFalse(merc.removed)

        # A slain summon uses the existing shrink-out dissipation rather than vanishing instantly
        summon = Skeleton("ko_summon", 1.0, 1.0, seed=3)
        summon.is_player_ally = True
        summon.is_summoned = True
        summon.hp = 0
        combat = CombatController()
        combat.update(0.05, 0.0, 0.0, 0.0, [summon], self.world)
        self.assertTrue(summon.is_dissipating)
        self.assertFalse(summon.removed)
        self.assertLess(summon.summon_transition_scale, 1.0)
        for _ in range(60):
            combat.update(0.05, 0.0, 0.0, 0.0, [summon], self.world)
        self.assertTrue(summon.removed)

    def test_twin_daggers_dual_wield_merc_3d_equipment_and_enemy_ally_targeting(self) -> None:
        """Verify Twin Daggers dual-wield equip rules, Vex default gear, dynamic 3D merc equipment & 2H axe grip, and enemy AI ignoring player allies."""
        from assets.combat import CombatController
        from assets.items import ITEM_CATALOG, TwinDaggersItem, make_inventory_item
        from assets.monsters import Hierophant, Seaweed, Skeleton, UndeadCleric
        from assets.monsters.mercenary import BarbarianMercenary, RogueMercenary
        from assets.weapons import weapon_from_inventory_item
        from core.inventory import Inventory, InventoryItem, is_dual_wield_item, is_two_handed_item
        from wiki.export import _ShimColor, _ShimEntity
        import assets.monsters.visuals as m_vis
        from unittest.mock import patch

        # 1. Twin Daggers item & weapon properties
        self.assertIn("twin_daggers", ITEM_CATALOG)
        td_cat = ITEM_CATALOG["twin_daggers"]
        self.assertIsInstance(td_cat, TwinDaggersItem)
        self.assertEqual(td_cat.category, "weapon")
        self.assertEqual(td_cat.subtype, "dagger")
        self.assertEqual(td_cat.handedness, "dual_wield")
        self.assertTrue(td_cat.is_dual_wield)
        self.assertTrue(td_cat.is_two_handed)

        td_item = make_inventory_item("twin_daggers")
        self.assertTrue(is_dual_wield_item(td_item))
        self.assertTrue(is_two_handed_item(td_item))
        td_wpn = weapon_from_inventory_item(td_item)
        self.assertTrue(td_wpn.two_handed)
        self.assertTrue(td_wpn.dual_wield)
        self.assertAlmostEqual(td_wpn.cooldown, 0.34, places=2)

        # 2. Dual-wield two-handed replacement rules (both player and merc inventories):
        #    - Equipping Twin Daggers unequips any 1H sword AND any shield.
        #    - Equipping a 1H sword while Twin Daggers is equipped unequips Twin Daggers (leaving only the 1H sword).
        #    - Equipping a shield while Twin Daggers is equipped unequips Twin Daggers (leaving only the shield).
        inv = Inventory()
        s_daggers = inv.add_item(make_inventory_item("twin_daggers"))
        s_sword = inv.add_item(make_inventory_item("short_sword"))
        s_shield = inv.add_item(
            InventoryItem(
                item_id="iron_rimmed_shield",
                name="Iron-Rimmed Shield",
                category="shield",
                subtype="shield",
                stats={"Armor": "+2"},
            )
        )
        inv.equip_slot(s_sword)
        inv.equip_slot(s_shield)
        self.assertTrue(inv.get_slot(s_sword).equipped)
        self.assertTrue(inv.get_slot(s_shield).equipped)

        # Equip Twin Daggers -> unequips both 1H sword and shield!
        inv.equip_slot(s_daggers)
        self.assertTrue(inv.get_slot(s_daggers).equipped)
        self.assertFalse(inv.get_slot(s_sword).equipped)
        self.assertFalse(inv.get_slot(s_shield).equipped)

        # Double-click 1H sword -> unequips Twin Daggers, equips only 1H sword!
        inv.equip_slot(s_sword)
        self.assertFalse(inv.get_slot(s_daggers).equipped)
        self.assertTrue(inv.get_slot(s_sword).equipped)
        self.assertFalse(inv.get_slot(s_shield).equipped)

        # Re-equip Twin Daggers, then double-click shield -> unequips Twin Daggers, equips only shield!
        inv.equip_slot(s_daggers)
        self.assertTrue(inv.get_slot(s_daggers).equipped)
        inv.equip_slot(s_shield)
        self.assertFalse(inv.get_slot(s_daggers).equipped)
        self.assertFalse(inv.get_slot(s_sword).equipped)
        self.assertTrue(inv.get_slot(s_shield).equipped)

        # 3. Rogue Mercenary Vex starts with Twin Daggers equipped; 3D models dynamically sync weapon & armor!
        barb = BarbarianMercenary("merc_b_vis", 0.0, 0.0)
        rogue = RogueMercenary("merc_r_vis", 2.0, 0.0)
        self.assertEqual(rogue.inventory.get_equipped("weapon").item_id, "twin_daggers")
        self.assertEqual(barb.inventory.get_equipped("weapon").item_id, "tundra_gothic_axe")

        def _shim_destroy(ent, *_a, **_kw) -> None:
            if isinstance(ent, _ShimEntity):
                ent.parent = None

        with patch.multiple(
            m_vis,
            Entity=_ShimEntity,
            Text=_ShimEntity,
            color=_ShimColor,
            destroy=_shim_destroy,
        ):
            w_root = _ShimEntity()
            u_root = _ShimEntity()
            b_vis = m_vis.BarbarianMercenaryVisual(barb, w_root, u_root)
            r_vis = m_vis.RogueMercenaryVisual(rogue, w_root, u_root)

            # Torvald holds Tundra Gothic Axe in two-handed grip (both arms clasping inward on weapon_2h_piv)
            self.assertEqual(b_vis._weapon_mode, "two_handed")
            self.assertGreater(len(b_vis.weapon_2h_piv.children), 10)
            self.assertEqual(len(b_vis.weapon_r_piv.children), 0)
            self.assertLess(b_vis.arm_l.rotation[2], -30.0)
            self.assertGreater(b_vis.arm_r.rotation[2], 30.0)

            # Vex holds Twin Daggers in dual-wield mode (one dagger in right hand, one dagger in left hand)
            self.assertEqual(r_vis._weapon_mode, "dual_wield")
            self.assertGreater(len(r_vis.weapon_r_piv.children), 4)
            self.assertGreater(len(r_vis.weapon_l_piv.children), 4)
            self.assertEqual(len(r_vis.weapon_2h_piv.children), 0)

            # Swapping Vex to a 1H sword updates his 3D model to one-handed (right hand only, left hand empty!)
            rogue.progress.allocated_stats["strength"] = 2  # Longsword requires 12 STR
            r_sw_idx = rogue.inventory.add_item(make_inventory_item("longsword"))
            rogue.inventory.equip_slot(r_sw_idx)
            r_vis.update(1.0, 0.0, 0.0, show_ui=False)
            self.assertEqual(r_vis._weapon_mode, "one_handed")
            self.assertGreater(len(r_vis.weapon_r_piv.children), 3)
            self.assertEqual(len(r_vis.weapon_l_piv.children), 0)

            # Swapping Vex to Tundra Gothic Axe updates his 3D model to two-handed both-arms grip!
            r_ax_idx = rogue.inventory.add_item(make_inventory_item("tundra_gothic_axe"))
            rogue.inventory.equip_slot(r_ax_idx)
            r_vis.update(1.2, 0.0, 0.0, show_ui=False)
            self.assertEqual(r_vis._weapon_mode, "two_handed")
            self.assertGreater(len(r_vis.weapon_2h_piv.children), 10)
            self.assertEqual(len(r_vis.weapon_r_piv.children), 0)

            # Equipping head & chest armor on Torvald hides default pelt/horned helm and builds 3D armor overlays
            barb.progress.allocated_stats["dexterity"] = 2  # Padded Gambeson requires 12 DEX
            b_helm_idx = barb.inventory.add_item(make_inventory_item("gothic_sallet"))
            b_chest_idx = barb.inventory.add_item(make_inventory_item("padded_gambeson"))
            barb.inventory.equip_slot(b_helm_idx)
            barb.inventory.equip_slot(b_chest_idx)
            b_vis.update(1.4, 0.0, 0.0, show_ui=False)
            self.assertTrue(all(not p.enabled for p in b_vis._default_head_parts))
            self.assertTrue(all(not p.enabled for p in b_vis._default_chest_parts))

        # 4. Enemies never cast restorative/buff spells on mercenaries, and Hierophant begs for mercy when only mercs remain
        merc = BarbarianMercenary("ally_merc", 1.5, 0.0)
        merc.hp = 8  # severely injured & unblessed — juicy bait if Undead Cleric/Seaweed mistakenly thought merc was a monster!
        merc.engaged = True

        cleric = UndeadCleric("enemy_cleric", 0.0, 0.0)
        cleric.engaged = True
        # Bless self first so Cleric would look for an unblessed ally next
        cleric.apply_bless(duration=600.0)
        casts_c = cleric.try_cast_restorative(0.05, [cleric, merc])
        self.assertEqual(casts_c, [])
        self.assertFalse(merc.is_blessed)
        self.assertFalse(merc.is_regenerating)
        self.assertEqual(merc.hp, 8)

        # With a real injured hostile Skeleton present, Cleric heals/buffs the Skeleton (never the merc!)
        ally_skel = Skeleton("enemy_skel", 2.0, 0.0)
        ally_skel.hp = 2
        ally_skel.engaged = True
        casts_c2 = cleric.try_cast_restorative(0.05, [cleric, merc, ally_skel])
        self.assertEqual(len(casts_c2), 1)
        self.assertIs(casts_c2[0][1], ally_skel)
        self.assertEqual(merc.hp, 8)

        seaweed = Seaweed("enemy_seaweed", 0.0, 0.0)
        seaweed.engaged = True
        seaweed.apply_water_ward(30.0)
        self.assertEqual(seaweed.try_cast_ward(0.05, [seaweed, merc]), [])
        self.assertEqual(seaweed.try_cast_restorative(0.05, [seaweed, merc]), [])
        self.assertFalse(merc.is_water_warded)
        self.assertFalse(merc.is_regenerating)

        # Hierophant with only a living mercenary nearby recognizes NO monster allies remain and kneels for mercy!
        hiero = Hierophant("enemy_hiero", 3.0, 0.0)
        self.assertFalse(hiero.has_living_combat_allies([hiero, merc]))
        self.assertEqual(hiero.try_cast_fervor(0.05, [hiero, merc]), [])
        self.assertFalse(hiero._has_allies)
        self.assertFalse(merc.is_fervor_inspired)

        cc = CombatController()
        # Even if Hierophant previously had an enemy ally (_has_allies=True) that dies while merc lives, it immediately kneels!
        dead_skel = Skeleton("dead_enemy_skel", 2.0, 0.0)
        dead_skel.hp = 0
        hiero._has_allies = True
        evs = cc.update(0.05, 0.0, 0.0, 0.0, [hiero, merc, dead_skel], self.world)
        self.assertFalse(hiero._has_allies)
        self.assertTrue(hiero.is_fleeing_combat)
        self.assertGreater(hiero.kneel_progress, 0.0)
        self.assertTrue(any(ev.kind == "flee" and "kneels and begs for mercy" in ev.message for ev in evs))


        # 5. Player cannot transfer equipped items to a mercenary (must unequip first!)
        from ui.mercenary_ui import transfer_item_between_inventories

        p_inv = Inventory()
        p_sw_slot = p_inv.add_item(make_inventory_item("longsword"))
        p_arm_slot = p_inv.add_item(make_inventory_item("padded_gambeson"))
        p_inv.equip_slot(p_sw_slot)
        p_inv.equip_slot(p_arm_slot)
        m_inv = Inventory()

        ok_eq_sw, msg_eq_sw = transfer_item_between_inventories(p_inv, m_inv, p_sw_slot, allow_equipped=False)
        self.assertFalse(ok_eq_sw)
        self.assertIn("Unequip", msg_eq_sw)
        self.assertIsNotNone(p_inv.get_slot(p_sw_slot))
        self.assertTrue(p_inv.get_slot(p_sw_slot).equipped)
        self.assertEqual(m_inv.used_slots, 0)

        ok_eq_arm, msg_eq_arm = transfer_item_between_inventories(p_inv, m_inv, p_arm_slot, allow_equipped=False)
        self.assertFalse(ok_eq_arm)
        self.assertIn("Unequip", msg_eq_arm)
        self.assertIsNotNone(p_inv.get_slot(p_arm_slot))
        self.assertTrue(p_inv.get_slot(p_arm_slot).equipped)
        self.assertEqual(m_inv.used_slots, 0)

        # Once unequipped, transferring to the mercenary succeeds cleanly!
        p_inv.equip_slot(p_sw_slot)
        self.assertFalse(p_inv.get_slot(p_sw_slot).equipped)
        ok_un_sw, _ = transfer_item_between_inventories(p_inv, m_inv, p_sw_slot, allow_equipped=False)
        self.assertTrue(ok_un_sw)
        self.assertIsNone(p_inv.get_slot(p_sw_slot))
        self.assertEqual(m_inv.used_slots, 1)

        # 6. Mercenary explorer-campfire & overworld regeneration matches player rates (and decorative fires do NOT trigger campfire regen)
        self.assertTrue(len(self.world.campfires) > 0)
        dec_x, dec_y, dec_z = self.world.campfires[0]
        self.assertFalse(self.world.is_near_campfire(dec_x, dec_z, radius=4.0))
        fx, fy, fz = 30.0, dec_y, 30.0
        self.world.register_explorer_campfire(fx, fy, fz)
        try:
            camp_merc = BarbarianMercenary("camp_merc", fx + 1.2, fz + 0.8, y=fy)
            camp_merc.hp = camp_merc.max_hp - 4
            camp_cc = CombatController()
            camp_cc.hp = camp_cc.max_hp - 4

            # Tick 1.65s (33 x 0.05s) near explorer campfire -> both player & mercenary heal +1 HP at the exact same 1.6s rate!
            for _ in range(33):
                camp_cc.update(0.05, fx + 0.8, fy, fz + 0.6, [camp_merc], self.world, resting_near_campfire=True)
            self.assertEqual(camp_cc.hp, camp_cc.max_hp - 3)
            self.assertEqual(camp_merc.hp, camp_merc.max_hp - 3)

            # Move mercenary away from the explorer campfire (outside 4.0u radius) -> fast campfire regen stops, switches to normal 3.5s overworld rate!
            camp_merc.x, camp_merc.z = fx + 8.0, fz + 8.0
            hp_away = camp_merc.hp
            for _ in range(33):
                camp_merc.x, camp_merc.z = fx + 8.0, fz + 8.0
                camp_cc.update(0.05, fx + 0.8, fy, fz + 0.6, [camp_merc], self.world, resting_near_campfire=True)
            self.assertEqual(camp_merc.hp, hp_away)
            self.assertEqual(camp_merc.campfire_regen_timer, 0.0)
            self.assertEqual(camp_cc.hp, camp_cc.max_hp - 2)
            # After another 38 ticks (total 71 x 0.05s = 3.55s >= 3.5s), merc heals +1 HP at normal overworld rate matching player!
            for _ in range(38):
                camp_merc.x, camp_merc.z = fx + 8.0, fz + 8.0
                camp_cc.update(0.05, fx + 0.8, fy, fz + 0.6, [camp_merc], self.world, resting_near_campfire=False)
            self.assertEqual(camp_merc.hp, hp_away + 1)

            # Return mercenary within explorer campfire vicinity -> fast 1.6s regeneration resumes!
            hp_before_return = camp_merc.hp
            camp_merc.x, camp_merc.z = fx + 1.2, fz + 0.8
            for _ in range(33):
                camp_cc.update(0.05, fx + 0.8, fy, fz + 0.6, [camp_merc], self.world, resting_near_campfire=True)
            self.assertEqual(camp_merc.hp, hp_before_return + 1)
        finally:
            self.world.unregister_explorer_campfire(fx, fz)

    def test_mercenary_situational_dialogue_and_town_lay_low_stealth(self) -> None:
        """Verify Torvald & Vex situational dialogue pools, occasional cooldown gating, town lay-low phase, and speech bubbles."""
        from unittest.mock import patch
        import assets.monsters.visuals as m_vis
        from assets.combat import CombatController
        from assets.monsters import MachineElf, Skeleton, Tesseract
        from assets.monsters.mercenary import (
            MERCENARY_CHAT_RGB,
            MERCENARY_DIALOGUE,
            BarbarianMercenary,
            RogueMercenary,
            is_fiend_or_alien_monster,
            merc_dialogue_key_for_biome,
            merc_dialogue_key_for_tomb,
        )
        from wiki.export import _ShimColor, _ShimEntity

        # 1. Both Torvald and Vex have >= 20 distinct persona-authentic lines across interiors, tombs, biomes, and combat behaviors
        barb_pools = MERCENARY_DIALOGUE["merc_barbarian"]
        rogue_pools = MERCENARY_DIALOGUE["merc_rogue"]
        barb_all = {ln for lines in barb_pools.values() for ln in lines}
        rogue_all = {ln for lines in rogue_pools.values() for ln in lines}
        self.assertGreaterEqual(len(barb_all), 20)
        self.assertGreaterEqual(len(rogue_all), 20)
        self.assertTrue(barb_all.isdisjoint(rogue_all))

        for required_key in (
            "enter_tavern",
            "enter_temple",
            "enter_library",
            "enter_fortress",
            "enter_bell_shrine",
            "enter_tomb_general",
            "enter_tomb_arcane",
            "biome_crownwatch",
            "notice_board",
            "loot_chest",
            "enemy_flee",
            "enemy_mercy",
            "spot_fiend_alien",
        ):
            self.assertTrue(barb_pools.get(required_key), f"Missing Torvald pool: {required_key}")
            self.assertTrue(rogue_pools.get(required_key), f"Missing Vex pool: {required_key}")

        # Torvald laughs when foes flee; Vex includes his signature town lay-low line
        self.assertTrue(all("ha" in ln.lower() for ln in barb_pools["enemy_flee"]))
        self.assertIn("I'm gonna lay low for a while.", rogue_pools["town_lay_low"])

        # Mercenary chat lines render in a distinct vivid orange (strong red, mid green, low blue)
        mr, mg, mb = MERCENARY_CHAT_RGB
        self.assertGreaterEqual(mr, 240)
        self.assertTrue(110 <= mg <= 180)
        self.assertLessEqual(mb, 80)

        # 2. Tomb, biome, and fiend/alien classifiers map accurately
        self.assertEqual(merc_dialogue_key_for_tomb("astral_realm"), "enter_tomb_arcane")
        self.assertEqual(merc_dialogue_key_for_tomb("forsaken_chapel"), "enter_tomb_arcane")
        self.assertEqual(merc_dialogue_key_for_tomb("desecrated_fane"), "enter_tomb_arcane")
        self.assertEqual(merc_dialogue_key_for_tomb("echoing_caverns"), "enter_tomb_caverns")
        self.assertEqual(merc_dialogue_key_for_tomb("smugglers_grotto"), "enter_tomb_grotto")
        self.assertEqual(merc_dialogue_key_for_tomb("sun_tomb"), "enter_tomb_general")
        self.assertEqual(merc_dialogue_key_for_biome("crownwatch"), "biome_crownwatch")
        self.assertEqual(merc_dialogue_key_for_biome("taiga"), "biome_cold")
        self.assertEqual(merc_dialogue_key_for_biome("mesa"), "biome_arid")
        self.assertEqual(merc_dialogue_key_for_biome("hollow"), "biome_hollow_fen")
        self.assertEqual(merc_dialogue_key_for_biome("fen"), "biome_hollow_fen")
        self.assertEqual(merc_dialogue_key_for_biome("coast"), "biome_coast")
        self.assertEqual(merc_dialogue_key_for_biome("dwarven"), "biome_dwarven")
        self.assertEqual(merc_dialogue_key_for_biome("valley"), "biome_wilds")
        self.assertEqual(merc_dialogue_key_for_biome("dark_forest"), "biome_wilds")
        for ln in barb_pools["biome_wilds"] + rogue_pools["biome_wilds"]:
            self.assertNotIn("mushroom", ln.lower())
            self.assertNotIn("bog", ln.lower())
        self.assertTrue(is_fiend_or_alien_monster(Tesseract("tess_1", 0.0, 0.0)))
        self.assertTrue(is_fiend_or_alien_monster(MachineElf("elf_1", 0.0, 0.0)))
        self.assertTrue(is_fiend_or_alien_monster("The Arch-Tesseract"))
        self.assertFalse(is_fiend_or_alien_monster(Skeleton("sk_1", 0.0, 0.0)))

        # 3. maybe_speak plays occasionally (not every time), enforces cooldowns, and avoids immediate repeats
        torvald = BarbarianMercenary("torvald_dlg", 0.0, 0.0, seed=7)
        rng = random.Random(42)
        fired = 0
        for step in range(40):
            now = step * 15.0  # past cooldown so only probability gates firing
            if torvald.maybe_speak("enter_tavern", now, chance=0.40, cooldown_s=10.0, rng=rng) is not None:
                fired += 1
        self.assertGreater(fired, 6)
        self.assertLess(fired, 30)

        # Cooldown blocks immediate second trigger unless ignore_cooldown=True (doorway transitions after fast-travel)
        l1 = torvald.maybe_speak("biome_wilds", 1000.0, chance=1.0, cooldown_s=12.0, rng=rng)
        self.assertIsNotNone(l1)
        self.assertIsNone(torvald.maybe_speak("biome_wilds", 1003.0, chance=1.0, cooldown_s=12.0, rng=rng))
        # Doorway transition 3s after fast-travel bypasses biome cooldown while still debouncing <1.5s double-taps
        l_door = torvald.maybe_speak("enter_tavern", 1003.0, chance=1.0, cooldown_s=8.0, rng=rng, ignore_cooldown=True)
        self.assertIsNotNone(l_door)
        self.assertIsNone(
            torvald.maybe_speak("enter_tavern", 1003.5, chance=1.0, cooldown_s=8.0, rng=rng, ignore_cooldown=True)
        )
        l2 = torvald.maybe_speak("enter_tavern", 1015.0, chance=1.0, cooldown_s=12.0, rng=rng)
        self.assertIsNotNone(l2)
        self.assertNotEqual(l_door, l2)

        # 4. Vex occasionally phases into shadow-stealth to lay low while in civilized towns/interiors
        vex = RogueMercenary("vex_town", 2.0, 2.0, seed=19)
        cc = CombatController()
        laid_low_events = 0
        for _ in range(12):
            vex.stealth_active = False
            vex.stealth_timer = 0.0
            vex.stealth_cooldown = 0.0
            vex.town_lay_low_cooldown = 0.01
            evs = cc.update(0.05, 0.0, 0.0, 0.0, [vex], self.world, biome_id="crownwatch")
            if any(ev.kind == "merc_lay_low" for ev in evs):
                laid_low_events += 1
                self.assertTrue(vex.stealth_active)
                self.assertGreaterEqual(vex.stealth_timer, 7.5)
        self.assertGreater(laid_low_events, 0)
        self.assertLess(laid_low_events, 12)

        # Outside town (e.g. Red-Rock Mesa), peaceful roaming never triggers town lay-low stealth
        vex.stealth_active = False
        vex.stealth_timer = 0.0
        vex.stealth_cooldown = 0.0
        vex.town_lay_low_cooldown = 0.01
        evs_wild = cc.update(0.05, 0.0, 0.0, 0.0, [vex], self.world, biome_id="mesa")
        self.assertFalse(any(ev.kind == "merc_lay_low" for ev in evs_wild))
        self.assertFalse(vex.stealth_active)

        # 5. Overhead speech bubbles render on both mercenary 3D visuals even when enemy HP bars (show_ui) are OFF
        def _shim_destroy(ent, *_a, **_kw) -> None:
            if isinstance(ent, _ShimEntity):
                ent.parent = None

        with patch.multiple(
            m_vis,
            Entity=_ShimEntity,
            Text=_ShimEntity,
            color=_ShimColor,
            destroy=_shim_destroy,
        ), patch("assets.monsters.visuals.mercenaries._world_to_plate", lambda _v: (0.1, 0.2)):
            w_root = _ShimEntity()
            u_root = _ShimEntity()
            b_vis = m_vis.BarbarianMercenaryVisual(torvald, w_root, u_root)
            r_vis = m_vis.RogueMercenaryVisual(vex, w_root, u_root)
            torvald.maybe_speak("enemy_flee", 50.0, force=True)
            vex.maybe_speak("town_lay_low", 50.0, force=True)
            b_vis.update(51.0, 0.0, 0.0, show_ui=False)
            r_vis.update(51.0, 2.0, 2.0, show_ui=False)
            self.assertFalse(b_vis.bubble_bg.enabled)  # bubbles removed; dialog is chat-only
            self.assertFalse(b_vis.bubble_text.enabled)
            self.assertFalse(r_vis.bubble_bg.enabled)
            self.assertFalse(r_vis.bubble_text.enabled)
            # Once speech_until elapses, speech bubbles hide cleanly
            b_vis.update(60.0, 0.0, 0.0, show_ui=False)
            r_vis.update(60.0, 2.0, 2.0, show_ui=False)
            self.assertFalse(b_vis.bubble_bg.enabled)
            self.assertFalse(r_vis.bubble_bg.enabled)

    def test_dweller_is_end_game_zombie_variant_and_fills_crownwatch_catacombs(self) -> None:
        from assets.monsters import MONSTER_TYPES, spawn_monster
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from core.leveling import MONSTER_LEVEL_XP
        from world.tomb_dungeon import TombDungeon

        self.assertIn("dweller", MONSTER_TYPES)
        self.assertIn("dweller", MONSTER_VISUAL_BUILDERS)
        self.assertGreaterEqual(MONSTER_LEVEL_XP["dweller"][0], 90)
        dw = spawn_monster(species_id="dweller", monster_id="t_dw", x=0.0, z=0.0, temperament="passive")
        zb = Zombie("t_zb", 0.0, 0.0)
        self.assertIsInstance(dw, Undead)
        self.assertEqual(dw.temperament, "aggressive")  # locked, like the Zombie
        self.assertLess(dw.move_speed, zb.move_speed)  # slower
        self.assertGreater(dw.max_hp, zb.max_hp * 10)  # sturdier
        self.assertGreaterEqual(dw.attack_damage, 40)  # one-shots fresh explorers
        self.assertGreater(dw.attack_cooldown, zb.attack_cooldown)

        for seed in (3, 11, 42):
            cat = TombDungeon.generate(num_rooms=25, seed=seed, theme="crownwatch_catacombs")
            self.assertEqual(cat.display_name, "Crownwatch Catacombs")
            sizes: set[int] = set()
            for rm in cat.rooms:
                mobs = [m for m in rm.monsters if m.species_id != "loot_chest"]
                if rm.room_id == 0:
                    self.assertEqual(len(mobs), 0)
                    continue
                self.assertLessEqual({m.species_id for m in mobs}, {"dweller", "embalmed", "gravestepper", "ectoplasm", "congregation", "last_dweller"})
                self.assertLessEqual(sum(m.species_id != "last_dweller" for m in mobs), 5)
                sizes.add(len(mobs))
            self.assertTrue(sizes - {0}, "catacombs rooms should hold dwellers")
            self.assertTrue(any(sum(m.species_id in ("dweller", "embalmed", "gravestepper", "ectoplasm") for m in rm.monsters) >= 2 for rm in cat.rooms), "end-game undead appear in groups")

    def test_embalmed_throws_acid_vials_and_shares_the_catacombs_with_dwellers(self) -> None:
        from assets.magic import MagicProjectile
        from assets.monsters import MONSTER_TYPES, spawn_monster
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from core.leveling import MONSTER_LEVEL_XP
        from world.tomb_dungeon import TombDungeon

        self.assertIn("embalmed", MONSTER_TYPES)
        self.assertIn("embalmed", MONSTER_VISUAL_BUILDERS)
        self.assertGreaterEqual(MONSTER_LEVEL_XP["embalmed"][0], 90)
        em = spawn_monster(species_id="embalmed", monster_id="t_em", x=0.0, z=0.0, temperament="passive")
        mummy = spawn_monster(species_id="mummy", monster_id="t_mu", x=0.0, z=0.0)
        self.assertIsInstance(em, Undead)
        self.assertEqual(em.temperament, "aggressive")
        self.assertGreater(em.max_hp, mummy.max_hp * 10)
        self.assertGreaterEqual(em.VIAL_DAMAGE, 40)  # one vial one-shots a fresh explorer
        self.assertEqual(em.VIAL_COOLDOWN, 3.0)

        # Out of sight/engagement: no throw. Engaged at range: a ballistic nature-damage vial, then ~3 s of cooldown.
        self.assertEqual(em.try_ranged_attack(0.05, 8.0, 0.0, 0.0), [])
        em.engaged = True
        em.vial_cooldown_timer = 0.0
        self.assertEqual(em.try_ranged_attack(0.05, 1.0, 0.0, 0.0), [])  # too close: claws instead
        shots = em.try_ranged_attack(0.05, 8.0, 0.0, 0.0)
        self.assertEqual(len(shots), 1)
        self.assertIsInstance(shots[0], MagicProjectile)
        self.assertTrue(shots[0].spell_id.startswith("embalmed_vial_"))
        self.assertEqual(shots[0].damage_type, "nature")
        self.assertGreater(shots[0].gravity, 0.0)
        self.assertEqual(em.try_ranged_attack(0.05, 8.0, 0.0, 0.0), [])  # cooling down
        em.vial_cooldown_timer = 0.0
        colours = set()
        for _ in range(60):
            em.vial_cooldown_timer = 0.0
            colours.add(em.try_ranged_attack(0.05, 8.0, 0.0, 0.0)[0].spell_id)
        self.assertGreaterEqual(len(colours), 4, "vials come in several colours")

        for seed in (3, 11, 42):
            cat = TombDungeon.generate(num_rooms=25, seed=seed, theme="crownwatch_catacombs")
            kinds = {m.species_id for rm in cat.rooms for m in rm.monsters}
            self.assertIn("embalmed", kinds)
            self.assertIn("dweller", kinds)

    def test_gravestepper_snipes_with_poison_stars_from_afar_and_backs_away(self) -> None:
        from assets.magic import MagicProjectile
        from assets.monsters import MONSTER_TYPES, spawn_monster
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from core.leveling import MONSTER_LEVEL_XP
        from world.tomb_dungeon import TombDungeon

        self.assertIn("gravestepper", MONSTER_TYPES)
        self.assertIn("gravestepper", MONSTER_VISUAL_BUILDERS)
        self.assertGreaterEqual(MONSTER_LEVEL_XP["gravestepper"][0], 90)
        gs = spawn_monster(species_id="gravestepper", monster_id="t_gs", x=0.0, z=0.0, temperament="passive")
        mummy = spawn_monster(species_id="mummy", monster_id="t_mu2", x=0.0, z=0.0)
        self.assertIsInstance(gs, Undead)
        self.assertEqual(gs.temperament, "aggressive")
        self.assertGreater(gs.max_hp, mummy.max_hp * 10)
        self.assertEqual(gs.STAR_COOLDOWN, 2.0)
        self.assertLess(gs.attack_damage, gs.STAR_DAMAGE)  # the stars are the real threat

        self.assertEqual(gs.try_ranged_attack(0.05, 9.0, 0.0, 0.0), [])  # not engaged
        gs.engaged = True
        gs.star_cooldown_timer = 0.0
        self.assertEqual(gs.try_ranged_attack(0.05, 3.0, 0.0, 0.0), [])  # too close to throw
        self.assertEqual(gs.try_ranged_attack(0.05, gs.STAR_MAX_RANGE + 2.0, 0.0, 0.0), [])  # too far
        shots = gs.try_ranged_attack(0.05, 9.0, 0.0, 0.0)
        self.assertEqual(len(shots), 1)
        self.assertIsInstance(shots[0], MagicProjectile)
        self.assertEqual(shots[0].spell_id, "gravestepper_star")
        self.assertEqual(shots[0].damage_type, "nature")  # poison stand-in
        self.assertEqual(shots[0].gravity, 0.0)  # flies straight
        self.assertGreater(shots[0].vx, 0.0)
        self.assertEqual(gs.try_ranged_attack(0.05, 9.0, 0.0, 0.0), [])  # ~2 s cooldown
        self.assertAlmostEqual(gs.star_cooldown_timer, 2.0)

        class _Open:
            def resolve_collisions(self, x, z, player_radius=0.0):
                return x, z

            def sample_ground(self, x, z):
                return 0.0, False

        world = _Open()
        gs.engaged = True
        gs._los_ok = True
        gs._los_timer = 99.0
        d0 = abs(gs.x - 3.0)
        for _ in range(20):
            gs.update_ai(0.05, 3.0, 0.0, world)
        self.assertGreater(abs(gs.x - 3.0), d0 + 1.0, "backs away from a target inside throwing range")
        self.assertLess(gs.x, 0.0)

        for seed in (3, 11, 42):
            cat = TombDungeon.generate(num_rooms=25, seed=seed, theme="crownwatch_catacombs")
            kinds = {m.species_id for rm in cat.rooms for m in rm.monsters}
            self.assertIn("gravestepper", kinds)

    def test_ectoplasm_shifts_between_mist_and_core_with_a_three_second_cooldown(self) -> None:
        import random as _random
        from assets.monsters import MONSTER_TYPES, Ectoplasm
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from assets.monsters.base import Ooze
        from core.elements import apply_elemental_hit
        from core.leveling import MONSTER_LEVEL_XP

        self.assertIn("ectoplasm", MONSTER_TYPES)
        self.assertIn("ectoplasm", MONSTER_VISUAL_BUILDERS)
        self.assertGreaterEqual(MONSTER_LEVEL_XP["ectoplasm"][0], 90)
        ec = spawn_monster(species_id="ectoplasm", monster_id="t_ec", x=0.0, z=0.0, temperament="passive")
        self.assertIsInstance(ec, Ectoplasm)
        self.assertIsInstance(ec, Ooze)
        self.assertEqual(ec.temperament, "aggressive")
        self.assertEqual(ec.form, "mist")
        # Mist: physical mostly phases through, magic lands in full
        self.assertGreaterEqual(ec.physical_phase_chance, 0.7)
        self.assertEqual(apply_elemental_hit(ec, "arcane", 40).damage, 40)
        # Cooldown: a shift is impossible until 3 s have passed
        ec.form_timer = 0.0
        self.assertFalse(ec.can_shift_form())
        ec.form_timer = 2.9
        self.assertFalse(ec.can_shift_form())
        ec.form_timer = 3.0
        self.assertTrue(ec.can_shift_form())
        self.assertEqual(ec.shift_form(), "core")
        self.assertEqual(ec.pop_notice(), "Ectoplasm morphs!")
        self.assertEqual(ec.pop_notice(), "")
        self.assertFalse(ec.can_shift_form())
        # Core: physical lands, magic bounces (1 chip) or heals slightly, heavy knockback staggers
        self.assertEqual(ec.physical_phase_chance, 0.0)
        ec.hp = ec.max_hp // 2
        seen_heal = seen_bounce = False
        for _ in range(60):
            before = ec.hp
            hit = apply_elemental_hit(ec, "arcane", 60)
            self.assertEqual(hit.damage, 1)
            seen_heal |= ec.hp > before
            seen_bounce |= ec.hp == before
        self.assertTrue(seen_heal and seen_bounce)
        ec.hp = ec.max_hp
        ec.take_damage(30, -2.0, 0.0, knockback=5.0)
        self.assertTrue(ec.is_slowed)
        # It only ever shifts after the cooldown while engaged
        ec2 = spawn_monster(species_id="ectoplasm", monster_id="t_ec2", x=0.0, z=0.0, temperament="aggressive")
        ec2.engaged = True
        ec2._rng = _random.Random(1)
        ec2.form_timer = 0.0
        t = 0.0
        shifts: list[float] = []
        last = ec2.form_shift_count
        for _ in range(2000):
            ec2.form_timer += 0.05
            if ec2.can_shift_form() and ec2._rng.random() < 0.2:
                ec2.shift_form()
            t += 0.05
            if ec2.form_shift_count != last:
                shifts.append(t)
                last = ec2.form_shift_count
        self.assertTrue(all(b - a >= 3.0 - 1e-6 for a, b in zip(shifts, shifts[1:])))
        for seed in (3, 11, 42):
            cat = TombDungeon.generate(num_rooms=25, seed=seed, theme="crownwatch_catacombs")
            kinds = {m.species_id for rm in cat.rooms for m in rm.monsters}
            self.assertIn("ectoplasm", kinds)

    def test_congregation_is_a_stationary_buffer_with_one_per_catacombs_room(self) -> None:
        from assets.monsters import MONSTER_TYPES, Congregation, spawn_monster
        from assets.monsters.visuals import MONSTER_VISUAL_BUILDERS
        from core.leveling import MONSTER_LEVEL_XP
        from world.tomb_dungeon import TombDungeon

        self.assertIn("congregation", MONSTER_TYPES)
        self.assertIn("congregation", MONSTER_VISUAL_BUILDERS)
        self.assertGreaterEqual(MONSTER_LEVEL_XP["congregation"][0], 90)
        cg = spawn_monster(species_id="congregation", monster_id="t_cg", x=0.0, z=0.0, temperament="passive")
        self.assertIsInstance(cg, Congregation)
        self.assertEqual(cg.move_speed, 0.0)
        self.assertEqual(cg.attack_damage, 0)
        self.assertEqual(cg.ACOLYTE_COUNT, 5)

        class _W:
            def resolve_collisions(self, x, z, player_radius=0.0):
                return x, z

            def sample_ground(self, x, z):
                return (0.0, 0.0)

        for _ in range(40):
            cg.update_ai(0.05, 3.0, 4.0, _W())
        self.assertEqual((cg.x, cg.z), (0.0, 0.0))

        ally = spawn_monster(species_id="zombie", monster_id="t_cg_z", x=3.0, z=0.0, temperament="aggressive")
        ally.engaged = True
        casts = cg.try_cast_archmage_war_chant(0.05, [cg, ally])
        self.assertEqual(len(casts), 1)
        self.assertTrue(ally.is_enraged or ally.is_hasted)
        self.assertFalse(cg.is_enraged or cg.is_hasted)  # never buffs itself
        cg.enrage_slot.cooldown_timer = cg.haste_slot.cooldown_timer = 99.0
        self.assertEqual(cg.try_cast_archmage_war_chant(0.05, [cg, ally]), [])
        lone = spawn_monster(species_id="congregation", monster_id="t_cg2", x=0.0, z=0.0)
        self.assertEqual(lone.try_cast_archmage_war_chant(0.05, [lone]), [])

        seen = 0
        for seed in (3, 11, 42, 77, 123):
            cat = TombDungeon.generate(num_rooms=25, seed=seed, theme="crownwatch_catacombs")
            for rm in cat.rooms:
                mobs = [m for m in rm.monsters if m.species_id != "loot_chest"]
                n = sum(m.species_id == "congregation" for m in mobs)
                self.assertLessEqual(n, 1, "only ever one congregation per room")
                self.assertLessEqual(sum(m.species_id != "last_dweller" for m in mobs), 5)
                seen += n
        self.assertGreater(seen, 0, "congregations show up sporadically")

    def test_monster_models_have_no_coplanar_z_fighting_faces(self) -> None:
        import json
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        wiki_data = get_wiki_data()
        by_id = {m["id"]: m for m in wiki_data["monsters"]}

        audited_ids = (
            "brimstone_imp", "soot_imp", "arch_tesseract", "quicksilver",
            "skeleton", "zombie", "mage", "undead_cleric", "mummy", "drowned_deckhand", "dread_skull",
            "badger", "hedgehog", "bear", "brown_bear", "brown_horse", "mushroom", "goblin", "orc", "yeti", "snow_wolf",
            "zombie_dwarf", "pirate", "forestman", "crownwatch_guard",
            "acolyte", "hierophant", "censer_bearer", "sea_hag", "keep_sapper", "banner_shaman",
            "merc_barbarian", "merc_rogue", "merc_hedge_mage", "loot_chest",
            "sara", "petrified_golem", "dweller", "embalmed", "gravestepper", "congregation",
            "rotten", "lich", "revenant",
            "ember_cobra", "grass_python", "scavenger", "ironhorn",
        )

        # Quicksilver (#162): pure faceless liquid-mercury dome — zero spheres, eyes, tears, or zig-zag mouth bars
        qs_nodes: list[dict] = []

        def _walk_all(n: dict) -> None:
            qs_nodes.append(n)
            for c_n in n.get("ch", []):
                _walk_all(c_n)

        _walk_all(by_id["quicksilver"]["model"])
        self.assertFalse(any(n.get("m") == "sphere" for n in qs_nodes), "Quicksilver should have no orbiting spheres")
        qs_pal_rgbs = {tuple(p["rgb"]) for p in by_id["quicksilver"]["palette"]}
        self.assertNotIn((68, 236, 255), qs_pal_rgbs)
        self.assertNotIn((168, 248, 255), qs_pal_rgbs)
        self.assertNotIn((52, 62, 76), qs_pal_rgbs)

        def _audit_with_subrigs(tag: str, node: dict) -> list[str]:
            hits = _coplanar_violations(tag, node)
            stack = list(node.get("ch", []))
            idx = 0
            while stack:
                cur = stack.pop()
                ch = cur.get("ch", [])
                if any(abs(a) > 2.0 for a in cur.get("r", [0, 0, 0])) and ch:
                    idx += 1
                    sub = {"p": [0, 0, 0], "r": [0, 0, 0], "s": cur.get("s", [1, 1, 1]), "ch": ch}
                    hits += _coplanar_violations(f"{tag}@rot{idx}", sub)
                stack.extend(ch)
            return hits

        violations: list[str] = []
        # Audit ALL monsters (root + rotated sub-rigs), ALL 424 wiki items, ALL 200 profession specimens, and ALL biomes
        self.assertGreaterEqual(len(wiki_data["monsters"]), 70)
        for m in wiki_data["monsters"]:
            violations += _audit_with_subrigs(f"mon:{m['id']}", m["model"])
        for it in wiki_data.get("items", []):
            if it.get("model"):
                violations += _audit_with_subrigs(f"item:{it['id']}", it["model"])
        for sp in wiki_data.get("professions", []):
            if sp.get("model"):
                violations += _audit_with_subrigs(f"prof:{sp['id']}", sp["model"])
        for b in wiki_data.get("biomes", []):
            bm = b.get("model") or b.get("diorama")
            if bm:
                violations += _audit_with_subrigs(f"biome:{b['id']}", bm)

        self.assertEqual(violations, [], f"Coplanar Z-fighting faces detected: {violations[:10]}")

    def test_locked_chests_vex_lockpicking_merc_characteristics_and_stop_nova_traps(self) -> None:
        import random
        from unittest.mock import patch

        from assets.combat import CombatController
        from assets.monsters import (
            DEFAULT_LOCKED_CHEST_TRAP,
            MERCENARY_CHARACTERISTICS,
            BarbarianMercenary,
            Butterfly,
            ChestTrap,
            ChurchMouse,
            LootChest,
            RogueMercenary,
            Skeleton,
            TrapSpellStep,
        )
        from assets.monsters.mercenary import MERCENARY_CATALOG
        from core.interactions import resolve_contextual_interaction
        from core.player_effects import PlayerEffectManager
        from world.overworld_data import WorldData
        from world.tomb_dungeon import TombDungeon, TombRoomWorldData

        # 1. Mercenary Characteristics: Torvald vs Vex structured traits & 75% lockpicking
        barb = BarbarianMercenary("test_barb_char", 0.0, 0.0)
        vex = RogueMercenary("test_vex_char", 0.0, 0.0)
        self.assertIn("merc_barbarian", MERCENARY_CHARACTERISTICS)
        self.assertIn("merc_rogue", MERCENARY_CHARACTERISTICS)
        self.assertEqual(MERCENARY_CATALOG["merc_barbarian"]["characteristics"], barb.characteristics)
        self.assertEqual(MERCENARY_CATALOG["merc_rogue"]["characteristics"], vex.characteristics)
        self.assertTrue(barb.has_characteristic("whirlwind_cleave"))
        self.assertFalse(barb.can_pick_locks)
        self.assertEqual(barb.lockpick_chance, 0.0)
        self.assertTrue(vex.has_characteristic("shadow_phase"))
        self.assertTrue(vex.has_characteristic("lockpicking"))
        self.assertTrue(vex.can_pick_locks)
        self.assertAlmostEqual(vex.lockpick_chance, 0.75)

        rng_stat = random.Random(2026)
        picks = sum(1 for _ in range(600) if vex.roll_lockpick(rng=rng_stat))
        self.assertTrue(410 <= picks <= 490, f"Expected ~75% (450/600) lockpick rate, got {picks}")

        # 2. Locked chest cannot be broken by melee, magic projectiles, or player Archmage's Nova
        ctrl = CombatController()
        locked = LootChest("locked_1", 0.0, 1.5, is_locked=True)
        self.assertTrue(locked.is_locked)
        self.assertEqual(locked.name, "Locked Loot Chest")
        self.assertEqual(locked.trap, DEFAULT_LOCKED_CHEST_TRAP)

        evs_melee = ctrl.try_attack(0.0, 0.0, 0.0, 0.0, [locked], rng=random.Random(1))
        self.assertTrue(locked.alive)
        self.assertTrue(locked.is_locked)
        self.assertEqual(locked.dropped_loot, [])
        self.assertEqual(ctrl.item_drops, [])
        self.assertTrue(any(ev.kind == "alert" for ev in evs_melee))

        from assets.weapons import weapon_from_inventory_item
        from core.inventory import InventoryItem

        nova_staff_item = InventoryItem(
            item_id="test_nova_staff",
            name="Nova Test Staff",
            category="weapon",
            subtype="staff",
            rarity="renowned",
            icon_key="staff",
            spell_id="archmage_nova",
            max_charges=3,
            charges=3,
        )
        ctrl.set_equipped_weapon(weapon_from_inventory_item(nova_staff_item))
        ctrl.cooldown_timer = 0.0
        ctrl.try_attack(0.0, 0.0, 0.0, 0.0, [locked], rng=random.Random(3))
        self.assertTrue(locked.alive)
        self.assertTrue(locked.is_locked)
        self.assertEqual(locked.dropped_loot, [])

        # 3. Without Vex (no merc or Torvald hired), there is no way to open a locked chest
        ix_none = resolve_contextual_interaction(
            zone="overworld",
            px=0.0,
            py=0.0,
            pz=0.0,
            facing_deg=0.0,
            world_data=self.world,
            active_mercenary=None,
            active_monsters=[locked],
        )
        self.assertIsNotNone(ix_none)
        self.assertEqual(ix_none.kind, "locked_chest")
        self.assertIn("Locked", ix_none.label)

        out_none, _ = ctrl.try_open_locked_chest(
            locked, mercenary=None, px=0.0, py=0.0, pz=0.0, monsters=[locked]
        )
        self.assertEqual(out_none, "no_lockpicker")
        out_barb, _ = ctrl.try_open_locked_chest(
            locked, mercenary=barb, px=0.0, py=0.0, pz=0.0, monsters=[locked, barb]
        )
        self.assertEqual(out_barb, "no_lockpicker")
        self.assertTrue(locked.is_locked)

        # 4. Vex cannot pick locks while dead or while in combat
        sk_hostile = Skeleton("near_foe", 3.0, 2.0)
        sk_hostile.engaged = True
        ix_combat = resolve_contextual_interaction(
            zone="overworld",
            px=0.0,
            py=0.0,
            pz=0.0,
            facing_deg=0.0,
            world_data=self.world,
            active_mercenary=vex,
            active_monsters=[locked, vex, sk_hostile],
        )
        self.assertIn("Combat", ix_combat.label)
        out_combat, _ = ctrl.try_open_locked_chest(
            locked, mercenary=vex, px=0.0, py=0.0, pz=0.0, monsters=[locked, vex, sk_hostile]
        )
        self.assertEqual(out_combat, "in_combat")
        self.assertTrue(locked.is_locked)

        vex.hp = 0
        out_dead, _ = ctrl.try_open_locked_chest(
            locked, mercenary=vex, px=0.0, py=0.0, pz=0.0, monsters=[locked, vex]
        )
        self.assertEqual(out_dead, "unavailable")
        vex.hp = vex.max_hp

        # 5. Vex out of combat: successful pick (roll < 0.75) opens chest & follows existing chest loot rules
        ix_vex = resolve_contextual_interaction(
            zone="overworld",
            px=0.0,
            py=0.0,
            pz=0.0,
            facing_deg=0.0,
            world_data=self.world,
            active_mercenary=vex,
            active_monsters=[locked, vex],
        )
        self.assertIn("75%", ix_vex.label)
        # Find deterministic seeds for success (< 0.75) and failure (>= 0.75)
        succ_seed = next(s for s in range(50) if random.Random(s).random() < 0.75)
        fail_seed = next(s for s in range(50) if random.Random(s).random() >= 0.75)

        out_ok, evs_ok = ctrl.try_open_locked_chest(
            locked,
            mercenary=vex,
            px=0.0,
            py=0.0,
            pz=0.0,
            monsters=[locked, vex],
            world=self.world,
            rng=random.Random(succ_seed),
        )
        self.assertEqual(out_ok, "unlocked")
        self.assertFalse(locked.is_locked)
        self.assertFalse(locked.alive)
        self.assertGreaterEqual(len(locked.dropped_loot), 8)
        self.assertTrue(any(ev.kind == "kill" for ev in evs_ok))

        # 6. Vex failed pick (roll >= 0.75): 100% triggers Stop on EVERYONE in radius (player, Vex, critters, monsters),
        #    followed by Archmage's Nova blasted from the chest!
        trap_ctrl = CombatController()
        pe = PlayerEffectManager()
        trapped_chest = LootChest("locked_trapped", 0.0, 2.0, is_locked=True)
        vex2 = RogueMercenary("vex_trap", -1.0, 1.0)
        vex2.stealth_active = True  # Even if in stealth, Stop prevents Vex from phasing through Nova!
        mouse_near = ChurchMouse("mouse_in_radius", 1.5, 2.5)
        b_fly_near = Butterfly("bfly_in_radius", -1.2, 3.0)
        skel_near = Skeleton("skel_in_radius", 2.0, 3.2)
        skel_near.hp = 12
        skel_far = Skeleton("skel_out_of_radius", 20.0, 20.0)
        room_entities = [trapped_chest, vex2, mouse_near, b_fly_near, skel_near, skel_far]

        out_fail, evs_fail = trap_ctrl.try_open_locked_chest(
            trapped_chest,
            mercenary=vex2,
            px=0.0,
            py=0.0,
            pz=0.5,
            monsters=room_entities,
            world=self.world,
            player_effects=pe,
            rng=random.Random(fail_seed),
        )
        self.assertEqual(out_fail, "trap_sprung")
        self.assertTrue(trapped_chest.is_locked)
        self.assertTrue(trapped_chest.alive)
        self.assertEqual(trapped_chest.trap_sprung_count, 1)
        # Immediate Step 1: Archmage's Stop freezes player, Vex, critters, and monsters within radius!
        self.assertTrue(pe.is_stopped)
        self.assertTrue(vex2.is_stopped)
        self.assertTrue(mouse_near.is_stopped)
        self.assertTrue(b_fly_near.is_stopped)
        self.assertTrue(skel_near.is_stopped)
        self.assertFalse(skel_far.is_stopped)
        self.assertTrue(trapped_chest.trap_active)

        # Step 2: Advance time past 0.65s -> Archmage's Nova erupts from the chest!
        hp_player_before = trap_ctrl.hp
        hp_vex_before = vex2.hp
        hp_skel_before = skel_near.hp
        nova_seen = False
        for _ in range(18):
            step_evs = trap_ctrl.update(
                0.05, 0.0, 0.0, 0.5, room_entities, self.world, player_effects=pe
            )
            if any(ev.kind == "nova" for ev in step_evs):
                nova_seen = True
        self.assertTrue(nova_seen)
        self.assertFalse(trapped_chest.trap_active)
        self.assertLess(trap_ctrl.hp, hp_player_before)
        self.assertLess(vex2.hp, hp_vex_before)
        self.assertLess(skel_near.hp, hp_skel_before)
        self.assertFalse(mouse_near.alive)  # 1-HP critter in Nova radius is caught in the blast
        self.assertEqual(skel_far.hp, skel_far.max_hp)

        # 7. Generalized ChestTrap: custom spell trap (e.g. Adept's Void hazard) works via the same engine
        void_trap = ChestTrap(
            trap_id="void_ward",
            name="Void Ward Trap",
            steps=(TrapSpellStep(spell_id="adept_void", delay_s=0.0, radius_override=3.0),),
        )
        void_chest = LootChest("locked_void", 0.0, 2.0, is_locked=True, trap=void_trap)
        hz_ctrl = CombatController()
        hz_evs = hz_ctrl.trigger_chest_trap(
            void_chest, px=0.0, py=0.0, pz=0.5, monsters=[void_chest]
        )
        self.assertEqual(len(hz_ctrl.hazards), 1)
        self.assertTrue(getattr(hz_ctrl.hazards[0], "from_trap", False))
        self.assertTrue(any(ev.kind == "hazard" for ev in hz_evs))

        # 8. Tomb & Overworld spawning rules: final sanctum chest is NEVER locked; non-final tomb rooms & overworld
        #    sporadically spawn locked chests on clear dry ground without blocking room doors, and reset_room preserves them
        found_tomb_locked = 0
        for s in range(12):
            dng = TombDungeon.generate(num_rooms=25, seed=100 + s, theme="sun_tomb")
            for rm in dng.rooms:
                for m in rm.monsters:
                    if isinstance(m, LootChest):
                        if rm.archetype == "sun_sanctum":
                            self.assertFalse(m.is_locked, "Final dungeon loot chest must remain unlocked/breakable!")
                        elif rm.room_id > 0 and m.is_locked:
                            found_tomb_locked += 1
                            self.assertEqual(m.trap, DEFAULT_LOCKED_CHEST_TRAP)
                            # Locked chest never counts as a required combat monster blocking room doors
                            for cm in rm.monsters:
                                if cm.family not in ("destructible", "critter"):
                                    cm.hp = 0
                            self.assertEqual(rm.remaining_combat_monsters, 0)
                            # Wizard's Unwind / reset_room restores the locked chest in its locked + trapped state
                            m.unlock_and_open()
                            self.assertFalse(m.is_locked)
                            rm.reset_room()
                            restored_locked = [x for x in rm.monsters if isinstance(x, LootChest) and x.is_locked]
                            self.assertEqual(len(restored_locked), 1)
                            self.assertEqual(restored_locked[0].trap, DEFAULT_LOCKED_CHEST_TRAP)
                            rw = TombRoomWorldData(rm)
                            ix_tomb = resolve_contextual_interaction(
                                zone="tomb",
                                px=restored_locked[0].x,
                                py=0.0,
                                pz=restored_locked[0].z,
                                facing_deg=0.0,
                                world_data=self.world,
                                tomb_active_world=rw,
                                tomb_dungeon=dng,
                                active_mercenary=vex,
                                active_monsters=rm.monsters,
                            )
                            self.assertIsNotNone(ix_tomb)
                            self.assertEqual(ix_tomb.kind, "locked_chest")
        self.assertGreater(found_tomb_locked, 0, "Expected sporadic locked chests across 12 generated 25-room tombs")

        found_ow_locked = 0
        for s in range(12):
            wd = WorldData(seed=300 + s)
            test_chest = next(m for m in wd.monsters if m.id == "badlands_test_loot_chest")
            self.assertFalse(getattr(test_chest, "is_locked", False))
            test_locked_chest = next(m for m in wd.monsters if m.id == "badlands_test_locked_chest")
            self.assertTrue(getattr(test_locked_chest, "is_locked", False))
            self.assertEqual(getattr(test_locked_chest, "trap", None), DEFAULT_LOCKED_CHEST_TRAP)
            for m in wd.monsters:
                if isinstance(m, LootChest) and m.is_locked and m.id != "badlands_test_locked_chest":
                    found_ow_locked += 1
                    _, in_water = wd.sample_ground(m.x, m.z)
                    self.assertFalse(in_water)
        self.assertGreater(found_ow_locked, 0, "Expected uncommon overworld locked chests across 12 seeds")

        # 9. Locked LootChest 3D padlock geometry has zero coplanar Z-fighting faces
        import sys
        import types
        from wiki.export import _ShimColor, _ShimEntity, _ShimText, _serialize_entity

        fake_ursina = types.ModuleType("ursina")
        fake_ursina.Entity = _ShimEntity
        fake_ursina.Text = _ShimText
        fake_ursina.Vec3 = lambda *a: a
        fake_ursina.color = _ShimColor()
        fake_ursina.destroy = lambda e: None
        fake_shaders = types.ModuleType("ursina.shaders")
        fake_shaders.lit_with_shadows_shader = "lit"
        fake_shaders.unlit_shader = "unlit"
        with patch.dict(sys.modules, {"ursina": fake_ursina, "ursina.shaders": fake_shaders}):
            import importlib
            import assets.monsters.visuals.props as props_mod

            importlib.reload(props_mod)
            w_root = _ShimEntity()
            u_root = _ShimEntity()
            vis_lc = props_mod.LootChestVisual(LootChest("z_audit_lc", 0.0, 0.0, is_locked=True), w_root, u_root)
            # Regression check: after overworld distance culling disables root/shadow (>56u away at Faire),
            # LootChestVisual.update() must re-enable root, shadow, and any floor loot upon returning!
            vis_lc.root.enabled = False
            vis_lc.shadow.enabled = False
            vis_lc.update(1.0, 0.0, 0.0, False)
            self.assertTrue(vis_lc.root.enabled)
            self.assertTrue(vis_lc.shadow.enabled)

            tree, part_cnt = _serialize_entity(vis_lc.root, set())
            self.assertIsNotNone(tree)
            self.assertGreaterEqual(part_cnt, 18)

            def _gather_boxes(node, px=0.0, py=0.0, pz=0.0, out=None):
                if out is None:
                    out = []
                lp = node.get("p", [0.0, 0.0, 0.0])
                ls = node.get("s", [1.0, 1.0, 1.0])
                wx, wy, wz = px + lp[0], py + lp[1], pz + lp[2]
                if "c" in node and node.get("m", "cube") == "cube":
                    out.append((wx, wy, wz, ls[0], ls[1], ls[2], tuple(node["c"][:3])))
                for ch in node.get("ch", []):
                    _gather_boxes(ch, wx, wy, wz, out)
                return out

            lc_boxes = _gather_boxes(tree)
            for i in range(len(lc_boxes)):
                ax, ay, az, asx, asy, asz, ac = lc_boxes[i]
                ab = (ax - asx * 0.5, ax + asx * 0.5, ay - asy * 0.5, ay + asy * 0.5, az - asz * 0.5, az + asz * 0.5)
                for j in range(i + 1, len(lc_boxes)):
                    bx, by, bz, bsx, bsy, bsz, bc = lc_boxes[j]
                    if ac == bc:
                        continue
                    bb = (bx - bsx * 0.5, bx + bsx * 0.5, by - bsy * 0.5, by + bsy * 0.5, bz - bsz * 0.5, bz + bsz * 0.5)
                    if (min(ab[3], bb[3]) - max(ab[2], bb[2]) > 0.004) and (min(ab[5], bb[5]) - max(ab[4], bb[4]) > 0.004):
                        self.assertGreaterEqual(abs(ab[0] - bb[0]), 0.006)
                        self.assertGreaterEqual(abs(ab[1] - bb[1]), 0.006)
                    if (min(ab[1], bb[1]) - max(ab[0], bb[0]) > 0.004) and (min(ab[5], bb[5]) - max(ab[4], bb[4]) > 0.004):
                        self.assertGreaterEqual(abs(ab[2] - bb[2]), 0.006)
                        self.assertGreaterEqual(abs(ab[3] - bb[3]), 0.006)
                    if (min(ab[1], bb[1]) - max(ab[0], bb[0]) > 0.004) and (min(ab[3], bb[3]) - max(ab[2], bb[2]) > 0.004):
                        self.assertGreaterEqual(abs(ab[4] - bb[4]), 0.006)
                        self.assertGreaterEqual(abs(ab[5] - bb[5]), 0.006)

    def test_companion_and_enemy_summon_emergent_spacing_while_following(self) -> None:
        """Verify multiple player companions and enemy-summoned followers spread out gently instead of bunching (#165)."""
        import math
        import random
        from assets.combat.controller import CombatController
        from assets.magic import AdeptSummonBear, ApprenticeSummonSkeleton, WizardSummonUndeadCleric
        from assets.monsters import Mage, Skeleton
        from assets.monsters.mercenary import BarbarianMercenary, RogueMercenary
        from assets.weapons import weapon_from_inventory_item
        from core.inventory import InventoryItem

        class _FlatWorld:
            def resolve_collisions(self, x: float, z: float, player_radius: float = 0.45) -> tuple[float, float]:
                return x, z

            def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
                return 0.0, False

        flat_world = _FlatWorld()

        # 1. Stationary un-bunching: companions stacked on the exact same spot drift apart and settle cleanly
        cc = CombatController()
        merc = BarbarianMercenary("spacing_merc_1", 0.0, -2.3)
        skel, _ = ApprenticeSummonSkeleton().spawn_summon(0.0, -2.3, 0.0, seq=1, rng=random.Random(10))
        bear, _ = AdeptSummonBear().spawn_summon(0.0, -2.3, 0.0, seq=2, rng=random.Random(11))
        self.assertEqual(merc.summoner_id, "player")
        self.assertEqual(skel.summoner_id, "player")
        self.assertEqual(bear.summoner_id, "player")

        party = [merc, skel, bear]
        for _ in range(55):
            cc.update(0.05, 0.0, 0.0, 0.0, party, flat_world)

        for i in range(len(party)):
            dp = math.hypot(party[i].x, party[i].z)
            self.assertGreaterEqual(dp, 1.45)
            self.assertLessEqual(dp, 4.8)
            for j in range(i + 1, len(party)):
                pair_d = math.hypot(party[i].x - party[j].x, party[i].z - party[j].z)
                self.assertGreaterEqual(pair_d, 1.85)

        # Verify settled companions stop cleanly without perpetual oscillation
        snap = [(m.x, m.z) for m in party]
        for _ in range(20):
            cc.update(0.05, 0.0, 0.0, 0.0, party, flat_world)
        for idx, m in enumerate(party):
            self.assertLess(math.hypot(m.x - snap[idx][0], m.z - snap[idx][1]), 0.05)
            self.assertAlmostEqual(m.speed_ratio, 0.0, places=3)

        # 2. Trailing a moving player along a straight line: followers fan out onto flanks instead of collapsing to x=0
        rogue = RogueMercenary("spacing_rogue", 0.0, -2.5)
        s_a, _ = ApprenticeSummonSkeleton().spawn_summon(0.0, -2.6, 0.0, seq=3, rng=random.Random(21))
        s_b, _ = WizardSummonUndeadCleric().spawn_summon(0.0, -2.7, 0.0, seq=4, rng=random.Random(22))
        trail_party = [rogue, s_a, s_b]
        px, pz = 0.0, 0.0
        for _ in range(135):  # ~6.75s walking North at 4.4 u/s -> ~29.7u
            pz += 4.4 * 0.05
            cc.update(0.05, px, 0.0, pz, trail_party, flat_world)
        for _ in range(60):  # allow slower Undead Cleric companion to catch up to destination
            cc.update(0.05, px, 0.0, pz, trail_party, flat_world)

        xs = [m.x for m in trail_party]
        self.assertGreaterEqual(max(xs) - min(xs), 1.80)
        for i in range(len(trail_party)):
            self.assertLessEqual(math.hypot(trail_party[i].x - px, trail_party[i].z - pz), 5.0)
            for j in range(i + 1, len(trail_party)):
                self.assertGreaterEqual(
                    math.hypot(trail_party[i].x - trail_party[j].x, trail_party[i].z - trail_party[j].z),
                    1.80,
                )

        # 3. Consecutive summon casts spawn spread out, and >22u obstacle re-sync uses spread formation offsets
        staff_item = InventoryItem(
            item_id="skel_summon_staff",
            name="Apprentice's Bone Staff",
            category="weapon",
            subtype="staff",
            spell_id="apprentice_summon_skeleton",
            charges=3,
            max_charges=3,
            stats={"Damage": "2-4"},
        )
        cc_cast = CombatController()
        cc_cast.equip(weapon_from_inventory_item(staff_item))
        cast_monsters = []
        for c_idx in range(3):
            cc_cast.cooldown_timer = 0.0
            cc_cast.spell_cd_timer = 0.0
            cc_cast.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, cast_monsters, target="player", rng=random.Random(30 + c_idx), world=flat_world)
        self.assertEqual(len(cast_monsters), 3)
        for i in range(3):
            for j in range(i + 1, 3):
                self.assertGreaterEqual(
                    math.hypot(cast_monsters[i].x - cast_monsters[j].x, cast_monsters[i].z - cast_monsters[j].z),
                    1.45,
                )

        for m in cast_monsters:
            m.x, m.z = -30.0, -30.0
        cc_cast.update(0.05, 0.0, 0.0, 0.0, cast_monsters, flat_world)
        for i in range(3):
            for j in range(i + 1, 3):
                self.assertGreaterEqual(
                    math.hypot(cast_monsters[i].x - cast_monsters[j].x, cast_monsters[i].z - cast_monsters[j].z),
                    1.80,
                )

        # 4. Enemy summoner with multiple summoned followers: minions trail their summoner while staying spread out
        enemy_master = Mage("enemy_summoner", 0.0, 0.0, temperament="passive", seed=55)
        enemy_minions = []
        skel_spell = ApprenticeSummonSkeleton()
        for m_idx in range(3):
            em, is_h = skel_spell.spawn_summon(
                0.0,
                -2.2,
                0.0,
                seq=10 + m_idx,
                rng=random.Random(60 + m_idx),
                summoner_id=enemy_master.id,
                for_player=False,
            )
            self.assertTrue(is_h)
            self.assertFalse(em.is_player_ally)
            self.assertEqual(em.summoner_id, enemy_master.id)
            em.temperament = "passive"
            enemy_minions.append(em)

        enemy_group = [enemy_master, *enemy_minions]
        # Keep player within 68u active AI radius (at 35, 35) while passive master patrols +20u East
        for _ in range(140):
            enemy_master.x += 2.6 * 0.05
            enemy_master.home_x = enemy_master.x
            enemy_master._wander_x = enemy_master.x
            enemy_master._wander_z = enemy_master.z
            cc.update(0.05, 35.0, 0.0, 35.0, enemy_group, flat_world)
        for _ in range(25):
            cc.update(0.05, 35.0, 0.0, 35.0, enemy_group, flat_world)

        zs_e = [em.z for em in enemy_minions]
        self.assertGreaterEqual(max(zs_e) - min(zs_e), 1.75)
        for i in range(len(enemy_minions)):
            d_master = math.hypot(enemy_minions[i].x - enemy_master.x, enemy_minions[i].z - enemy_master.z)
            self.assertLessEqual(d_master, 5.0)
            for j in range(i + 1, len(enemy_minions)):
                self.assertGreaterEqual(
                    math.hypot(
                        enemy_minions[i].x - enemy_minions[j].x,
                        enemy_minions[i].z - enemy_minions[j].z,
                    ),
                    1.75,
                )

        # Verify `try_cast_summon` hook on an enemy monster spawns non-overlapping minions bound to caster
        class _SummoningMage(Mage):
            def __init__(self) -> None:
                super().__init__("hook_summoner", 2.0, 2.0, temperament="passive", seed=77)
                self._fired = False

            def try_cast_summon(self, dt: float, world, monsters):
                if self._fired:
                    return []
                self._fired = True
                m1 = Skeleton("hook_min_1", self.x, self.z, temperament="passive", seed=1)
                m2 = Skeleton("hook_min_2", self.x, self.z, temperament="passive", seed=2)
                return [(skel_spell, m1), (skel_spell, m2)]

        caster = _SummoningMage()
        hook_list = [caster]
        evs_hook = cc.update(0.05, 10.0, 0.0, 10.0, hook_list, flat_world)
        self.assertEqual(len(hook_list), 3)
        self.assertEqual(sum(1 for e in evs_hook if e.kind == "summon"), 2)
        self.assertEqual(hook_list[1].summoner_id, caster.id)
        self.assertEqual(hook_list[2].summoner_id, caster.id)
        self.assertGreaterEqual(math.hypot(hook_list[1].x - hook_list[2].x, hook_list[1].z - hook_list[2].z), 1.45)

        # 5. 60-FPS convergence smoothness check: zero rapid velocity reversals, gaze-stabilized yaw,
        # and wrapped walk_phase relaxation (no high-frequency limb unwinding after long walks)
        dt60 = 1.0 / 60.0
        cc60 = CombatController()
        p60 = [
            BarbarianMercenary("smooth_m", 0.0, -2.3),
            ApprenticeSummonSkeleton().spawn_summon(0.0, -2.3, 0.0, rng=random.Random(81))[0],
            AdeptSummonBear().spawn_summon(0.0, -2.3, 0.0, rng=random.Random(82))[0],
        ]
        pz60 = 0.0
        prev_v60 = [(0.0, 0.0)] * len(p60)
        reversals60 = [0] * len(p60)
        for step in range(480):
            if step < 240:
                pz60 += 4.5 * dt60
            before = [(m.x, m.z, math.sin(m.walk_phase)) for m in p60]
            cc60.update(dt60, 0.0, 0.0, pz60, p60, flat_world)
            for idx, m in enumerate(p60):
                self.assertLessEqual(abs(m.walk_phase), math.tau + 1e-4)
                vx60 = (m.x - before[idx][0]) / dt60
                vz60 = (m.z - before[idx][1]) / dt60
                pvx, pvz = prev_v60[idx]
                if math.hypot(vx60, vz60) > 0.05 and math.hypot(pvx, pvz) > 0.05:
                    if vx60 * pvx + vz60 * pvz < 0.0:
                        reversals60[idx] += 1
                prev_v60[idx] = (vx60, vz60)
                # Ensure sin(walk_phase) never jumps violently in a single 60-FPS frame during stopping
                self.assertLess(abs(math.sin(m.walk_phase) - before[idx][2]), 0.45)
        self.assertEqual(reversals60, [0, 0, 0])


    def test_explorer_npc_shield_and_set_piece_rigs_have_no_coplanar_faces(self) -> None:
        """Explorers (wanderers), townsfolk (incl. held books), held shields and the Crimson Lionfish stay Z-fight free."""
        import types
        from dataclasses import replace
        from unittest.mock import patch

        import assets.npcs.mmo_sim as mmo_sim
        import assets.npcs.mmo_visuals as mmo_vis
        import assets.npcs.townsfolk as townsfolk
        import assets.npcs.townsfolk_visual as town_vis
        import assets.monsters.visuals.equipment as equip_vis
        import assets.professions.fishing_visuals as fish_vis
        from assets.professions.fishing import FISH_CATALOG
        from wiki.export import _ShimColor, _ShimEntity, _ShimText, _serialize_entity

        class _TextShim(_ShimText):
            def __init__(self, *a, **kw) -> None:
                super().__init__(*a, **kw)
                self.__dict__.update(width=0.1, height=0.02)

        violations: list[str] = []

        # Explorers: every roster profile as male AND female (hair/hat/outfit/pack combinations)
        with patch.multiple(mmo_vis, Entity=_ShimEntity, Text=_TextShim, color=_ShimColor), \
                patch.multiple(equip_vis, Entity=_ShimEntity, color=_ShimColor):
            for prof in mmo_sim.WANDERER_ROSTER:
                for gender in ("male", "female"):
                    sp = types.SimpleNamespace(profile=replace(prof, gender=gender), epithet="")
                    vis = mmo_vis.WandererVisual(sp, _ShimEntity(name="w"), _ShimEntity(name="u"))
                    node, _ = _serialize_entity(vis.root, {id(vis.shadow)})
                    violations += _coplanar_violations(f"explorer:{prof.handle}/{gender}", node)

        # Townsfolk NPCs: robes, sashes, hair, eyes, and held books
        from world.castle_data import make_castle_npcs
        import world.tavern_data as tavern_data
        import world.tavern_scene as tavern_scene

        npcs = townsfolk.make_crownwatch_librarians() + [townsfolk.make_crownwatch_temple_cleric()]
        npcs += townsfolk.make_faire_merchants(0.0, 0.0, lambda x, z: 0.0)
        npcs += townsfolk.make_alpine_residents(0.0, 0.0, lambda x, z: 0.0)
        npcs += townsfolk.make_fen_residents(0.0, 0.0, lambda x, z: 0.0, 0.0)
        npcs += townsfolk.make_cinderstead_residents(0.0, 0.0, lambda x, z: 0.0)
        npcs += townsfolk.make_coral_cove_residents(lambda x, z: 0.0)
        npcs += townsfolk.make_dwarven_miners(0.0, 0.0, lambda x, z: 0.0)
        npcs += townsfolk.make_cemetery_necromancers(0.0, 0.0, lambda x, z: 0.0)
        npcs += [townsfolk.make_hall_auctioneer(0.0, 0.0)]
        npcs += townsfolk.make_hall_regulars()
        npcs += list(townsfolk.make_shop_keepers().values())
        npcs += [townsfolk.make_wandering_jester(0.0, 0.0, 0.0, "test")]
        npcs += make_castle_npcs()
        self.assertTrue(any(n.held_item == "book" for n in npcs))
        with patch.multiple(town_vis, Entity=_ShimEntity, Text=_TextShim, color=_ShimColor):
            for npc in npcs:
                vis = town_vis.TownsfolkVisual(npc, _ShimEntity(name="w"), _ShimEntity(name="u"))
                node, _ = _serialize_entity(vis.root, {id(vis.shadow), id(vis.plate)})
                node.update(p=[0.0, 0.0, 0.0], r=[0.0, 0.0, 0.0])
                violations += _coplanar_violations(f"npc:{npc.name}", node)
                # Held book is a rotated sub-rig: audit its children in their own local frame
                for ch in node.get("ch", []):
                    stack = [ch]
                    while stack:
                        cur = stack.pop()
                        if any(abs(a) > 2.0 for a in cur.get("r", [0, 0, 0])) and cur.get("ch"):
                            sub = {"p": [0, 0, 0], "r": [0, 0, 0], "s": cur.get("s", [1, 1, 1]), "ch": cur["ch"]}
                            violations += _coplanar_violations(f"npc:{npc.name}@held", sub)
                        stack.extend(cur.get("ch", []))

        # Tavern NPCs (innkeeper + male & female patrons/guests)
        tavern_samples = [
            tavern_data.TavernNPC(
                npc_id="test_innkeeper", name="Marta", title="Innkeeper", role="innkeeper",
                floor=1, x=0.0, y=0.0, z=0.0, facing_deg=0.0,
                cloak_rgb=(140, 74, 58), scarf_rgb=(218, 184, 122), hat_rgb=(92, 62, 42),
                skin_rgb=(234, 196, 166), dialogue_lines=("Welcome!",), gender="female",
            ),
            tavern_data.TavernNPC(
                npc_id="test_patron_f", name="Bryn", title="Patron", role="patron",
                floor=1, x=0.0, y=0.0, z=0.0, facing_deg=0.0,
                cloak_rgb=(64, 96, 124), scarf_rgb=(196, 152, 86), hat_rgb=(82, 60, 48),
                skin_rgb=(228, 188, 156), dialogue_lines=("Cheers!",), gender="female",
            ),
            tavern_data.TavernNPC(
                npc_id="test_patron_m", name="Orin", title="Patron", role="patron",
                floor=1, x=0.0, y=0.0, z=0.0, facing_deg=0.0,
                cloak_rgb=(88, 72, 56), scarf_rgb=(162, 66, 54), hat_rgb=(68, 52, 42),
                skin_rgb=(218, 178, 146), dialogue_lines=("Ale!",), gender="male",
            ),
        ]
        with patch.multiple(
            tavern_scene, Entity=_ShimEntity, Text=_TextShim, color=_ShimColor,
            batch_static_bucket=lambda *a, **kw: None,
            make_plate=lambda: _ShimEntity(name="plate"),
            plate_layer=lambda e, _o: e,
        ):
            for tnpc in tavern_samples:
                vis = tavern_scene.TavernNPCVisual(tnpc, _ShimEntity(name="w"), _ShimEntity(name="u"))
                node, _ = _serialize_entity(vis.root, {id(vis.shadow), id(vis.plate)})
                node.update(p=[0.0, 0.0, 0.0], r=[0.0, 0.0, 0.0])
                violations += _coplanar_violations(f"tavern_npc:{tnpc.npc_id}", node)

        # Held shields AND Wiki 3D shield dioramas (all silhouettes x emblems) + ALL held weapons:
        # every plate, rim, strap & emblem on shields stays >=0.012u clear (incl same-color corners & in-plane rotations),
        # and every held weapon stays >=0.006u clear across all distinct-color faces.
        from assets.items import ITEM_CATALOG
        from wiki.export import _build_item_3d_model

        seen_shapes: set[tuple[str, str]] = set()
        weapons_checked = 0
        with patch.multiple(equip_vis, Entity=_ShimEntity, color=_ShimColor):
            for iid, it in ITEM_CATALOG.items():
                cat = getattr(it, "category", "")
                if cat == "weapon":
                    holder = _ShimEntity(name="weapon_root")
                    equip_vis.build_held_weapon_parts(holder, iid)
                    node, _ = _serialize_entity(holder, set())
                    violations += _coplanar_violations(f"held_weapon:{iid}", node)
                    weapons_checked += 1
                    continue
                if cat != "shield":
                    continue
                key = (str(getattr(it, "visual_shape", "")), str(getattr(it, "emblem", "")))
                if key in seen_shapes:
                    continue
                seen_shapes.add(key)
                holder = _ShimEntity(name="shield_root")
                equip_vis.build_held_shield_parts(holder, iid)
                node, _ = _serialize_entity(holder, set())
                violations += _coplanar_violations(
                    f"shield:{key}", node, eps=0.0119, check_all_same_color=True, normal_axis=0,
                )
                wiki_model, _ = _build_item_3d_model(it)
                violations += _coplanar_violations(
                    f"wiki_shield:{key}", wiki_model, eps=0.0119, check_all_same_color=True, normal_axis=2,
                )
        self.assertGreaterEqual(len(seen_shapes), 8)
        self.assertGreaterEqual(weapons_checked, 100)

        # Crimson Lionfish (normal + shiny): the pectoral fan blades must not share parallel faces
        lion = next(f for f in FISH_CATALOG if f.id == "crimson_lionfish")
        for shiny in (False, True):
            with patch.multiple(fish_vis, Entity=_ShimEntity, color=_ShimColor):
                root, _, _ = fish_vis.create_fish_entity(lion, parent=_ShimEntity(name="fish"), scale=1.0, is_shiny=shiny)
            node, _ = _serialize_entity(root, set())
            # Fan blades: identical-normal faces of the six rotated pectoral blades must differ by >= 0.012u in X
            blades = [
                c for c in node.get("ch", [])
                if abs(c["r"][0]) > 2.0 and abs(c["r"][1]) > 2.0 and abs(c["s"][1] - 0.14) < 1e-3 and abs(c["s"][2] - 0.34) < 1e-3
            ]
            self.assertEqual(len(blades), 6)
            for side in (1.0, -1.0):
                faces = sorted(
                    (c["p"][0] + sgn * c["s"][0] / 2.0, sgn)
                    for c in blades
                    if (c["p"][2] > 0) == (side > 0)
                    for sgn in (-1.0, 1.0)
                )
                for sgn in (-1.0, 1.0):
                    xs = sorted(f for f, g in faces if g == sgn)
                    self.assertTrue(all(b - a >= 0.012 for a, b in zip(xs, xs[1:])), f"lionfish blade faces {xs}")

        self.assertEqual(violations, [], f"Coplanar Z-fighting faces detected: {violations[:10]}")

    def test_equipped_armor_variety_has_no_coplanar_faces_across_all_rigs(self) -> None:
        """Every armor visual_shape silhouette (head/chest/hands/feet) has zero coplanar Z-fighting on player, explorers & mercs."""
        import types
        from dataclasses import replace
        from unittest.mock import patch

        import assets.monsters.visuals.equipment as equip_vis
        import assets.monsters.visuals.mercenaries as merc_vis
        import assets.npcs.mmo_sim as mmo_sim
        import assets.npcs.mmo_visuals as mmo_vis
        import core.player as player_mod
        from assets.items import ITEM_CATALOG
        from assets.monsters.mercenary import BarbarianMercenary, HedgeMageMercenary, RogueMercenary
        from wiki.export import _ShimColor, _ShimEntity, _ShimText, _serialize_entity

        class _TextShim(_ShimText):
            def __init__(self, *a, **kw) -> None:
                super().__init__(*a, **kw)
                self.__dict__.update(width=0.1, height=0.02)

        special_ids = set(equip_vis.WIZARD_HAT_IDS) | set(equip_vis.WINGED_HELM_IDS) | {"crown_of_the_undying_bastion"}
        by_slot: dict[str, dict[tuple[str, str, str], object]] = {"head": {}, "chest": {}, "hands": {}, "feet": {}}
        for iid, it in ITEM_CATALOG.items():
            if getattr(it, "category", "") == "armor":
                sl = getattr(it, "armor_slot", "")
                if sl in by_slot:
                    key = (getattr(it, "armor_class", ""), getattr(it, "visual_shape", ""), iid if iid in special_ids else "")
                    by_slot[sl][key] = it

        def _fake(it):
            return types.SimpleNamespace(item_id=it.id, subtype=it.subtype)

        violations: list[str] = []

        # 1. Player rig across all unique head, chest, hands, feet shapes (reset root yaw & restore arm_l_piv so AABB audit doesn't skip or collapse left arm)
        fake_world = types.SimpleNamespace(sample_ground=lambda x, z: (0.0, False))
        with patch.multiple(player_mod, Entity=_ShimEntity, color=_ShimColor), \
                patch.multiple(equip_vis, Entity=_ShimEntity, color=_ShimColor):
            player = player_mod.ExplorerController(fake_world)
            player.root.rotation_y = 0.0
            player.arm_l_piv.position = (-0.385, 0.96, 0.0)
            player.arm_l_piv._guard_base_pos = (-0.385, 0.96, 0.0)
            for sl in ("head", "chest", "hands", "feet"):
                for k, it in by_slot[sl].items():
                    kw = {"head_item": None, "armor_item": None, "hands_item": None, "feet_item": None}
                    kw["armor_item" if sl == "chest" else f"{sl}_item"] = _fake(it)
                    player.set_equipped_armor(**kw)
                    # Hat and coral bandana are visible only when no head armor is equipped
                    expect_bare = (sl != "head")
                    self.assertEqual(player._hat_brim.enabled, expect_bare, f"hat_brim visibility mismatch for {sl}:{k}")
                    self.assertEqual(player._hat_crown.enabled, expect_bare, f"hat_crown visibility mismatch for {sl}:{k}")
                    self.assertEqual(player._scarf.enabled, expect_bare, f"scarf/bandana visibility mismatch for {sl}:{k}")
                    node, _ = _serialize_entity(player.root, set())
                    violations += _coplanar_violations(f"player:{sl}:{k}", node)
            # Also verify simultaneous cross-class multi-slot combos (head + mantle/robe + plate legs + tall boots + gauntlets + shield)
            sample_head = next(iter(by_slot["head"].values()))
            mantle_it = next(it for (_, sh, _), it in by_slot["chest"].items() if sh in ("mantle", "shroud", "houppelande"))
            plate_legs = next(it for it in ITEM_CATALOG.values() if getattr(it, "armor_slot", "") == "legs" and getattr(it, "armor_class", "") == "fighter")
            tall_boots = next(it for (_, sh, _), it in by_slot["feet"].items() if sh in equip_vis.TALL_BOOT_SHAPES)
            plate_hands = next(it for (ac, _, _), it in by_slot["hands"].items() if ac == "fighter")
            shield_it = next(it for it in ITEM_CATALOG.values() if getattr(it, "subtype", "") == "shield")
            player.set_equipped_armor(
                _fake(mantle_it),
                head_item=_fake(sample_head),
                legs_item=_fake(plate_legs),
                hands_item=_fake(plate_hands),
                feet_item=_fake(tall_boots),
                offhand_item=_fake(shield_it),
            )
            self.assertFalse(player._scarf.enabled)
            node, _ = _serialize_entity(player.root, set())
            violations += _coplanar_violations("player:full_cross_class", node)

        # 2. Explorer rig (male & female) across all unique head, hands, feet shapes
        prof = mmo_sim.WANDERER_ROSTER[0]
        with patch.multiple(mmo_vis, Entity=_ShimEntity, Text=_TextShim, color=_ShimColor), \
                patch.multiple(equip_vis, Entity=_ShimEntity, color=_ShimColor):
            for gender in ("male", "female"):
                for sl in ("head", "hands", "feet"):
                    for k, it in by_slot[sl].items():
                        gear = types.SimpleNamespace(
                            revision=1, char_level=5,
                            equipped=lambda s, _sl=sl, _it=it: _fake(_it) if s == _sl else None,
                        )
                        sp = types.SimpleNamespace(profile=replace(prof, gender=gender), gear=gear, epithet="")
                        vis = mmo_vis.WandererVisual(sp, _ShimEntity(name="w"), _ShimEntity(name="u"))
                        node, _ = _serialize_entity(vis.root, {id(vis.shadow)})
                        violations += _coplanar_violations(f"explorer_{gender}:{sl}:{k}", node)
                # Cross-pack & cross-class simultaneous gear combos (satchel/rucksack/herb_basket vs plate/leather + caster gloves)
                chest_by_cls = {ac: next(it for (c_ac, _, _), it in by_slot["chest"].items() if c_ac == ac) for ac in ("caster", "leather", "fighter")}
                caster_hands = next(it for (h_ac, _, _), it in by_slot["hands"].items() if h_ac == "caster")
                for pack_style in ("rucksack", "satchel", "herb_basket"):
                    for c_ac, c_it in chest_by_cls.items():
                        slots = {"head": _fake(sample_head), "chest": _fake(c_it), "legs": _fake(plate_legs), "hands": _fake(caster_hands), "feet": _fake(tall_boots)}
                        gear = types.SimpleNamespace(revision=1, char_level=20, equipped=lambda s, _sl=slots: _sl.get(s))
                        sp = types.SimpleNamespace(profile=replace(prof, gender=gender, pack_style=pack_style), gear=gear, epithet="")
                        vis = mmo_vis.WandererVisual(sp, _ShimEntity(name="w"), _ShimEntity(name="u"))
                        node, _ = _serialize_entity(vis.root, {id(vis.shadow)})
                        violations += _coplanar_violations(f"explorer_{gender}:{pack_style}:{c_ac}_combo", node)

        # 3. Mercenary rigs (Torvald, Vex, Fennick) across all unique head, hands, feet shapes
        with patch.multiple(merc_vis, Entity=_ShimEntity, Text=_TextShim, color=_ShimColor), \
                patch.multiple(equip_vis, Entity=_ShimEntity, color=_ShimColor):
            for m_cls, v_cls, tag in (
                (BarbarianMercenary, merc_vis.BarbarianMercenaryVisual, "barbarian"),
                (RogueMercenary, merc_vis.RogueMercenaryVisual, "rogue"),
                (HedgeMageMercenary, merc_vis.HedgeMageMercenaryVisual, "mage"),
            ):
                for sl in ("head", "hands", "feet"):
                    for k, it in by_slot[sl].items():
                        m = m_cls(0.0, 0.0, 0.0)
                        m.inventory = types.SimpleNamespace(
                            get_equipped=lambda cat, sub=None, _sl=sl, _it=it: _fake(_it) if cat == "armor" and sub == _sl else None
                        )
                        vis = v_cls(m, _ShimEntity(name="w"), _ShimEntity(name="u"))
                        node, _ = _serialize_entity(
                            vis.root,
                            {id(vis.shadow), id(vis.hp_bg), id(vis.hp_fill), id(vis.label_text), id(vis.bubble_bg), id(vis.bubble_text)},
                        )
                        violations += _coplanar_violations(f"{tag}:{sl}:{k}", node)

        self.assertEqual(violations, [], f"Equipped armor coplanar Z-fighting detected: {violations[:10]}")

    def test_pet_rigs_status_glyphs_royals_and_fence_thieves_have_no_coplanar_faces(self) -> None:
        """Full 3D OBB coplanar check across all 6 PetRigs, all 6 status glyphs, Castle Royals, and Fence Thieves."""
        from unittest.mock import patch
        from assets.items.pet_catalog import PET_SPECS
        from assets.pets import visuals as pet_vis
        from core.ursina_headless_shim import _ShimColor, _ShimEntity
        from ui import spell_fx_shapes as sfx
        from wiki.export import _serialize_entity
        from world import castle_royals as cr
        from world import fortress_scene as fs

        violations: list[str] = []
        with patch.multiple(pet_vis, Entity=_ShimEntity, color=_ShimColor):
            for spec in PET_SPECS:
                rig = pet_vis.build_pet_rig(spec, _ShimEntity(name="root"), batch=False)
                node, _ = _serialize_entity(rig.root, set())
                violations += _coplanar_obb_violations(f"pet:{spec.visual_shape}", node)

        with patch.multiple(sfx, Entity=_ShimEntity, color=_ShimColor):
            for kind in ("poison", "frailty", "silence", "sleep", "dread", "charm"):
                root = sfx.build_status_glyph(kind, _ShimEntity(name="root"))
                root.enabled = True
                node, _ = _serialize_entity(root, set())
                violations += _coplanar_obb_violations(f"glyph:{kind}", node)

        royal_root = _ShimEntity(name="royals")
        def _span(x0, x1, y0, y1, z0, z1, rgb, emissive=False):
            _ShimEntity(
                parent=royal_root,
                model="cube",
                position=((x0 + x1) * 0.5, (y0 + y1) * 0.5, (z0 + z1) * 0.5),
                scale=(abs(x1 - x0), abs(y1 - y0), abs(z1 - z0)),
                color=_ShimColor.rgb32(*rgb),
            )
        cr.build_king(_span, 0.0)
        cr.build_queen(_span, 0.0)
        r_node, _ = _serialize_entity(royal_root, set())
        violations += _coplanar_obb_violations("castle_royals", r_node)

        with patch.multiple(fs, Entity=_ShimEntity, color=_ShimColor):
            for idx, spec in enumerate(fs._FENCE_THIEVES):
                t_root = _ShimEntity(name=f"thief_{idx}")
                fs.FortressScene._build_fence_thief(t_root, 0.0, 0.0, spec)
                t_node, _ = _serialize_entity(t_root, set())
                violations += _coplanar_obb_violations(f"fence_thief:{idx}", t_node)

        self.assertEqual(violations, [], f"3D OBB coplanar violations detected: {violations[:12]}")

    def test_monster_level_taxonomy_and_scaling(self) -> None:
        from assets.monsters import MONSTER_TYPES, Monster, spawn_monster
        from core.leveling import (
            LEVEL_TIERS,
            MONSTER_LEVEL_XP,
            MONSTER_TAXONOMY,
            RANK_MULTIPLIERS,
            ROLE_MULTIPLIERS,
            level_scale_factors,
            monster_stat_budget,
            tier_for_level,
        )

        # 1. Complete 1:1 coverage across all registered monsters & synced MONSTER_LEVEL_XP
        self.assertEqual(set(MONSTER_TAXONOMY.keys()), set(MONSTER_TYPES.keys()))
        self.assertEqual(set(MONSTER_LEVEL_XP.keys()), set(MONSTER_TYPES.keys()))
        self.assertEqual(len(LEVEL_TIERS), 9)  # Tier 0 (ambient) + Tiers 1..8 (L1..99)
        for sid, cls in MONSTER_TYPES.items():
            spec = MONSTER_TAXONOMY[sid]
            self.assertIn(spec.role, ROLE_MULTIPLIERS, sid)
            self.assertIn(spec.rank, RANK_MULTIPLIERS, sid)
            lo, hi = spec.level_range
            self.assertTrue(1 <= lo <= spec.base_level <= hi <= 99, (sid, spec))
            self.assertEqual(MONSTER_LEVEL_XP[sid], (spec.base_level, spec.base_xp), sid)
            m = cls("tax_t", 0.0, 0.0)
            self.assertEqual(m.level, spec.base_level, sid)
            self.assertEqual(m.xp_reward, spec.base_xp, sid)
            self.assertEqual(m.level_tier.id, spec.tier.id, sid)

        # 2. Anchors: weakest undead in Tier I (L1-3), Catacombs apex in Tier VIII (L90+)
        for sid in ("skeleton", "mummy", "mage", "ghost"):
            spec = MONSTER_TAXONOMY[sid]
            self.assertLessEqual(spec.base_level, 3, sid)
            self.assertEqual(spec.tier.id, "novice", sid)
        for sid in ("dweller", "embalmed", "gravestepper", "ectoplasm", "congregation"):
            spec = MONSTER_TAXONOMY[sid]
            self.assertGreaterEqual(spec.base_level, 90, sid)
            self.assertEqual(spec.tier.id, "apex", sid)

        # 3. Exact identity at base_level & smooth anchor-relative scaling via spawn_monster / set_level
        self.assertEqual(level_scale_factors(2, 2), (1.0, 1.0))
        skel_base = spawn_monster("skeleton", "sk_base", 0.0, 0.0)
        self.assertEqual((skel_base.level, skel_base.max_hp, skel_base.attack_damage, skel_base.xp_reward), (2, 8, 1, 10))
        skel_vet = spawn_monster("skeleton", "sk_vet", 0.0, 0.0, level=45)
        self.assertEqual(skel_vet.level, 45)
        self.assertEqual(skel_vet.level_tier.id, "veteran")
        self.assertGreater(skel_vet.max_hp, skel_base.max_hp * 5)
        self.assertEqual(skel_vet.hp, skel_vet.max_hp)
        self.assertGreater(skel_vet.attack_damage, skel_base.attack_damage * 3)
        self.assertGreater(skel_vet.xp_reward, skel_base.xp_reward * 10)
        # Restoring base_level returns exact anchor stats
        skel_vet.set_level(2)
        self.assertEqual((skel_vet.max_hp, skel_vet.attack_damage, skel_vet.xp_reward), (8, 1, 10))

        # Non-attacking monsters stay at 0 attack_damage even when scaled
        cong = spawn_monster("congregation", "cg_hi", 0.0, 0.0, level=98)
        self.assertEqual(cong.attack_damage, 0)
        self.assertGreater(cong.max_hp, 260)

        # 4. Future formula-driven monster subclass (omits max_hp / attack_damage)
        class _FutureDepthBrute(Monster):
            species_id = "future_depth_brute"
            name = "Depth Brute"
            base_level = 50
            level_range = (48, 54)
            combat_role = "brute"
            monster_rank = "elite"

        brute = _FutureDepthBrute("fb1", 0.0, 0.0)
        exp_hp, exp_dmg, exp_xp = monster_stat_budget(50, role="brute", rank="elite")
        self.assertEqual((brute.level, brute.max_hp, brute.attack_damage, brute.xp_reward), (50, exp_hp, exp_dmg, exp_xp))
        self.assertEqual(brute.level_tier, tier_for_level(50))
        brute.set_level(75)
        self.assertGreater(brute.max_hp, exp_hp * 2)
        self.assertEqual(brute.level_tier.id, "abyssal")

        # 5. Mercenaries use CharacterProgression for live level & ignore Monster.set_level
        merc = spawn_monster("merc_barbarian", "mb_tax", 0.0, 0.0)
        self.assertEqual(merc.level, merc.progress.level)
        self.assertEqual(merc.xp_reward, 0)
        base_merc_hp = merc.max_hp
        merc.set_level(90)  # no-op for uses_character_progression
        self.assertEqual(merc.level, merc.progress.level)
        self.assertEqual(merc.max_hp, base_merc_hp)
        merc.progress.add_xp(100_000)
        self.assertGreater(merc.level, 5)


class TestAdeptSlowOnMonsters(MesaWorldTestCase):
    """Adept's Slow hexes any target but the caster: monsters (cast by player/allies) and allies (cast by monsters)."""

    def test_monster_slow_state_speed_and_expiry(self) -> None:
        from assets.magic import SPELL_CATALOG
        from assets.monsters import Skeleton
        from core.spell_targeting import apply_slow_to_monster

        sp = SPELL_CATALOG["adept_slow"]
        sk = Skeleton("sk_slow", 0.0, 0.0, seed=1)
        self.assertFalse(sk.is_slowed)
        self.assertEqual(sk.slow_factor, 1.0)
        self.assertTrue(apply_slow_to_monster(sp, sk))
        self.assertTrue(sk.is_slowed)
        self.assertAlmostEqual(sk.slow_factor, 0.5)
        self.assertAlmostEqual(sk.slow_timer, 5.0)
        self.assertAlmostEqual(sk.water_speed_multiplier(self.world, 0.0, 0.0), 0.5 * (0.65 if self.world.sample_ground(0.0, 0.0)[1] else 1.0))
        # A stronger re-cast keeps the lower multiplier and refreshes duration; weaker never undoes it
        sk.slow_timer = 1.0
        sk.apply_slow(5.0, 0.8)
        self.assertAlmostEqual(sk.slow_factor, 0.5)
        self.assertAlmostEqual(sk.slow_timer, 5.0)
        # Real chase speed is halved
        a = Skeleton("sk_fast", 0.0, 5.0, seed=1)
        b = Skeleton("sk_slowed", 0.0, 5.0, seed=1)
        for m in (a, b):
            m.engaged = True
            m.temperament = "aggressive"
        b.apply_slow(5.0, 0.5)
        for _ in range(30):
            a.update_ai(0.05, 12.0, 5.0, self.world, True)
            b.update_ai(0.05, 12.0, 5.0, self.world, True)
        self.assertGreater(a.x, 2.0)
        self.assertLess(b.x, a.x * 0.7)
        # Expires after its duration and never touches dead monsters
        for _ in range(110):
            b.tick_restorative_effects(0.05)
        self.assertFalse(b.is_slowed)
        self.assertEqual(b.slow_factor, 1.0)
        b.hp = 0
        self.assertFalse(b.apply_slow(5.0, 0.5))

    def test_player_staff_and_ally_cast_slow_monsters_never_allies(self) -> None:
        from assets.combat.controller import CombatController
        from assets.monsters import Skeleton
        from assets.monsters.mercenary import BarbarianMercenary
        from assets.weapons.base import weapon_from_inventory_item
        from core.inventory import InventoryItem
        from core.player_effects import PlayerEffectManager

        cc = CombatController()
        staff = InventoryItem(
            item_id="test_slow_staff", name="Treacle Staff", category="weapon", subtype="staff",
            rarity="renowned", icon_key="staff", spell_id="adept_slow", max_charges=5, charges=5,
        )
        cc.equip(weapon_from_inventory_item(staff))
        cc.cooldown_timer = 0.0
        cc.spell_cd_timer = 0.0
        foe = Skeleton("sk_treacle", 0.0, 5.0, seed=2)
        foe.temperament = "aggressive"
        buddy = BarbarianMercenary("merc_slow_buddy", 0.2, 2.5, 0.0)
        evs = cc.try_cast_staff_spell(0.0, 0.0, 0.0, 0.0, [buddy, foe], target=foe, player_effects=PlayerEffectManager())
        self.assertTrue(foe.is_slowed)
        self.assertFalse(buddy.is_slowed)
        self.assertTrue(any(e.kind == "debuff" and "SLOWED" in e.message for e in evs))

    def test_monster_caster_slows_nearer_player_ally(self) -> None:
        from assets.combat.controller import CombatController
        from assets.monsters import Ozone
        from assets.monsters.mercenary import BarbarianMercenary
        from core.player_effects import PlayerEffectManager

        oz = Ozone("oz_hex", 8.0, 0.0, seed=4)
        oz.engaged = True
        merc = BarbarianMercenary("merc_hexed", 4.0, 0.0, 0.0)
        merc.engaged = False
        effects = PlayerEffectManager()
        cc = CombatController()
        evs = cc.update(0.05, 0.0, 0.0, 0.0, [oz, merc], self.world, player_effects=effects)
        self.assertTrue(merc.is_slowed, [e.message for e in evs])
        self.assertFalse(effects.has("adept_slow"))
        self.assertAlmostEqual(merc.slow_factor, 0.5)


class TestHedgeMageFennick(MesaWorldTestCase):
    """Fennick the Prodigy (`merc_hedge_mage`): all-spells caster who fizzles, forgets, and has streaks of brilliance."""

    @staticmethod
    def _refill(mage) -> None:
        for slot in mage.spell_slots.values():
            slot.uses_remaining = slot.max_uses
            slot.cooldown_timer = 0.0
        mage.attack_cooldown_timer = 0.0
        mage.notes_timer = 0.0
        mage._arcane_spent = False

    def test_identity_grimoire_registry_hiring_and_save_roundtrip(self) -> None:
        import random
        from assets.items import make_inventory_item
        from assets.magic import SPELL_CATALOG, SpellRank
        from assets.monsters import MONSTER_TYPES, HedgeMageMercenary
        from assets.monsters.mercenary import (
            HEDGE_MAGE_SPELL_IDS,
            MERCENARY_CATALOG,
            MERCENARY_CHARACTERISTICS,
            Mercenary,
            create_mercenary,
        )
        from core.currency import Currency
        from core.inventory import Inventory
        from core.leveling import MONSTER_LEVEL_XP
        from ui.mercenary_ui import hire_mercenary

        self.assertIs(MONSTER_TYPES["merc_hedge_mage"], HedgeMageMercenary)
        self.assertIn("merc_hedge_mage", MONSTER_LEVEL_XP)
        self.assertEqual(len(MERCENARY_CATALOG), 4)
        spec = MERCENARY_CATALOG["merc_hedge_mage"]
        self.assertEqual(spec["class_label"], "Hedge-Mage")
        self.assertEqual(spec["characteristics"], MERCENARY_CHARACTERISTICS["merc_hedge_mage"])

        mage = create_mercenary("merc_hedge_mage", 0.0, 0.0, 0.0)
        self.assertIsInstance(mage, HedgeMageMercenary)
        self.assertTrue(mage.is_player_ally and mage.is_mercenary)
        self.assertEqual(mage.name, "Fennick the Prodigy")
        self.assertEqual(mage.inventory.get_equipped("weapon").item_id, "simple_wooden_staff")

        # Knows every spell except Wizard-rank ones and the mace-only holy spells, each with its own charge pool
        from assets.items.rolls import MACE_ONLY_SPELL_IDS
        from assets.magic import MONSTER_ONLY_SPELL_IDS

        non_wizard = {
            sid
            for sid, sp in SPELL_CATALOG.items()
            if sp.rank not in (SpellRank.WIZARD, SpellRank.ARCHMAGE)
            and sid not in MACE_ONLY_SPELL_IDS
            and sid not in MONSTER_ONLY_SPELL_IDS
            and not getattr(sp, "is_song", False)
            and not getattr(sp, "player_only", False)  # support magic he has no casting logic for
            and getattr(sp, "aura_style", "") != "candlelight"  # the shoulder light is the player's alone
        }
        self.assertEqual(set(mage.spell_slots), non_wizard)
        self.assertEqual(HEDGE_MAGE_SPELL_IDS, frozenset(non_wizard))
        self.assertFalse(any(sid.startswith("wizard_") for sid in mage.spell_slots))
        self.assertEqual({sp.rank for sp in (s.attack for s in mage.spell_slots.values())}, {SpellRank.APPRENTICE, SpellRank.ADEPT})
        self.assertFalse(any(sid.startswith("archmage_") for sid in mage.spell_slots))
        for sid, slot in mage.spell_slots.items():
            base = SPELL_CATALOG[sid].recharge_seconds
            self.assertGreaterEqual(slot.recharge_seconds, (base or 10.0) * 1.59, sid)  # slow to refill his pools
        self.assertFalse(mage.can_pick_locks)  # lockpicking is unique to Vex
        self.assertEqual(mage.lockpick_chance, 0.0)

        # Hiring (3000c), save/load round trip restores the right class
        purse = Currency(total_copper=5000)
        ok, _msg, hired, overflow = hire_mercenary("merc_hedge_mage", purse, Inventory(), None, 0.0, 0.0, 0.0)
        self.assertTrue(ok)
        self.assertEqual(purse.total_copper, 2000)
        self.assertIsInstance(hired, HedgeMageMercenary)
        self.assertEqual(overflow, [])
        restored = Mercenary.from_save_dict(hired.to_save_dict(), 0.0, 0.0, 0.0)
        self.assertIsInstance(restored, HedgeMageMercenary)

        # Wiki: his grimoire is listed on the bestiary entry and he is a listed caster of every non-Wizard spell
        import json

        root = Path(__file__).resolve().parent.parent
        data = get_wiki_data()
        entry = next(m for m in data["monsters"] if m["id"] == "merc_hedge_mage")
        listed = {sp["id"] for sp in entry["equipment"]["spells"]}
        self.assertEqual(listed, non_wizard)
        spells_by_id = {sp["id"]: sp for sp in data["spells"]}
        for sid in non_wizard:
            self.assertIn("merc_hedge_mage", [c["id"] for c in spells_by_id[sid]["casters"]], sid)
        self.assertEqual(spells_by_id["apprentice_magic_bolt"]["showcase_caster"], "Mage")

    def test_dialogue_covers_zones_and_every_casting_quirk(self) -> None:
        from assets.monsters import HedgeMageMercenary
        from assets.monsters.mercenary import MERCENARY_DIALOGUE

        pools = MERCENARY_DIALOGUE["merc_hedge_mage"]
        all_lines = {ln for lines in pools.values() for ln in lines}
        self.assertGreaterEqual(len(all_lines), 40)
        for key in (
            "hired", "enter_tavern", "enter_temple", "enter_library", "enter_fortress", "enter_bell_shrine",
            "enter_castle", "enter_tomb_general", "enter_tomb_caverns", "enter_tomb_grotto", "enter_tomb_arcane",
            "biome_crownwatch", "biome_cold", "biome_arid", "biome_hollow_fen", "biome_coast", "biome_dwarven",
            "biome_wilds", "notice_board", "notice_claimed", "loot_chest", "locked_chest_blocked",
            "enemy_flee", "enemy_mercy", "spot_fiend_alien",
            "cast_brilliant", "cast_fizzle", "cast_fizzle_damp", "cast_forgot", "cast_wrong_rank_under",
            "cast_wrong_rank_over", "cast_wrong_element", "cast_singe", "cast_overchannel", "staff_empty",
            "melee_fallback", "staff_recharged", "low_hp_clutch",
        ):
            self.assertTrue(pools.get(key), f"Missing Fennick pool: {key}")
        # Every remark he can queue while casting has a pool, and fizzles always come with an excuse
        mage = HedgeMageMercenary("fen_dlg", 0.0, 0.0, seed=2)
        self.assertTrue(any("humidity" in ln.lower() or "damp" in ln.lower() for ln in pools["cast_fizzle_damp"]))
        self.assertTrue(any("technically" in ln.lower() for ln in pools["cast_fizzle"]))
        self.assertTrue(any("conserving arcane momentum" in ln.lower() for ln in pools["melee_fallback"] + pools["cast_wrong_rank_under"]))
        line = mage.maybe_speak("cast_forgot", 1.0, force=True)
        self.assertIn(line, pools["cast_forgot"])

    def test_miscast_table_brilliance_overkill_and_charge_burn(self) -> None:
        import random
        from assets.monsters import Orc, Skeleton
        from assets.magic import SPELL_CATALOG
        from assets.monsters import HedgeMageMercenary

        mage = HedgeMageMercenary("quirk_mage", 0.0, 0.0, seed=11)
        mage._rng = random.Random(1234)
        tough = Orc("quirk_orc", 0.0, 6.0, temperament="aggressive", seed=1)
        tough.hp = 20
        outcomes: dict[str, int] = {}
        wrong_under = 0
        burned = 0
        for i in range(1200):
            self._refill(mage)
            plan = mage.choose_cast(enemy=tough, hostiles=[tough], dist=6.0, damp_air=(i % 2 == 0))
            self.assertIsNotNone(plan)
            outcomes[plan.outcome] = outcomes.get(plan.outcome, 0) + 1
            if plan.outcome == "wrong_rank" and plan.spell_id == "apprentice_magic_bolt":
                wrong_under += 1
            burned += int(plan.burn_extra > 0)
            if plan.spell_id:
                self.assertFalse(plan.spell_id.startswith("wizard_"))
            mage.commit_cast(plan)
            mage.pop_speech()
        for needed in ("clean", "brilliant", "fizzle", "forgot", "wrong_rank", "wrong_element", "singe"):
            self.assertGreater(outcomes.get(needed, 0), 0, f"never saw outcome {needed}: {outcomes}")
        total = sum(outcomes.values())
        miscast = sum(outcomes.get(k, 0) for k in ("fizzle", "forgot", "wrong_rank", "wrong_element", "singe"))
        non_brilliant = total - outcomes["brilliant"]
        self.assertTrue(0.22 <= miscast / non_brilliant <= 0.40, f"miscast ratio {miscast / non_brilliant:.2f}")
        self.assertGreater(wrong_under, 0)  # big spell intended -> tiny Apprentice Magic Bolt comes out
        self.assertGreater(burned, 0)  # impulsive: burns extra charges
        # Streak of brilliance: the 4th committed cast always locks in (casts 1-3 are never brilliant while safe)
        mage3 = HedgeMageMercenary("cadence3", 0.0, 0.0, seed=13)
        self.assertEqual(mage3.BRILLIANCE_EVERY, 4)
        mage3.cast_count = mage3.BRILLIANCE_EVERY - 1
        self._refill(mage3)
        p3 = mage3.choose_cast(enemy=tough, hostiles=[tough], dist=6.0)
        self.assertEqual(p3.outcome, "brilliant")
        self.assertGreaterEqual(SPELL_CATALOG[p3.spell_id].rank.tier, 2)  # clean Adept-grade spell

        # In trouble (party at low HP) he locks in much more often
        mage4 = HedgeMageMercenary("trouble_mage", 0.0, 0.0, seed=14)
        mage4._rng = random.Random(99)
        hits = 0
        for _ in range(200):
            self._refill(mage4)
            mage4.cast_count = 0
            plan = mage4.choose_cast(enemy=tough, hostiles=[tough], dist=6.0, player_hp_ratio=0.2, dist_player=2.0)
            hits += int(plan.outcome == "brilliant")
            mage4.commit_cast(plan)
            mage4.pop_speech()
        self.assertGreater(hits, 80)

        # Overkill instinct: a 1-HP mouse draws a massive Adept blast surprisingly often
        mage5 = HedgeMageMercenary("overkill_mage", 0.0, 0.0, seed=15)
        mage5._rng = random.Random(5)
        mouse = Skeleton("one_hp", 0.0, 4.0, temperament="aggressive", seed=3)
        mouse.hp = 1
        big = 0
        for _ in range(300):
            self._refill(mage5)
            mage5.cast_count = 0
            plan = mage5.choose_cast(enemy=mouse, hostiles=[mouse], dist=4.0)
            if plan.spell_id and SPELL_CATALOG[plan.spell_id].rank.tier == 2 and plan.outcome == "wrong_rank":
                big += 1
                self.assertIn("cast_wrong_rank_over", plan.speech)
            mage5.commit_cast(plan)
            mage5.pop_speech()
        self.assertGreater(big, 30)

    def test_fennick_wards_are_sporadic_and_offense_dominates(self) -> None:
        import random
        from assets.monsters import HedgeMageMercenary, Orc
        from assets.monsters.mercenary import hedge_mage_spell_kind

        mage = HedgeMageMercenary("ward_rate", 0.0, 0.0, seed=51)
        mage._rng = random.Random(77)
        foe = Orc("ward_orc", 0.0, 6.0, temperament="aggressive", seed=2)
        foe.hp = 20
        kinds: dict[str, int] = {}
        for _ in range(1500):
            self._refill(mage)
            mage.hp = mage.max_hp  # singes must not tip him into healing mode
            mage._support_cd = 0.0
            plan = mage.choose_cast(enemy=foe, hostiles=[foe], dist=6.0)
            if plan is not None and plan.spell_id:
                k = hedge_mage_spell_kind(plan.spell_id)
                kinds[k] = kinds.get(k, 0) + 1
            if plan is not None:
                mage.commit_cast(plan)
                mage.pop_speech()
            mage._ward_cd = max(0.0, mage._ward_cd - 4.0)
        total = sum(kinds.values())
        offense = sum(kinds.get(k, 0) for k in ("bolt", "sky", "void"))
        self.assertLess(kinds.get("ward", 0) / total, 0.04, kinds)
        self.assertGreater(offense / total, 0.5, kinds)

    def test_forgotten_incantation_pause_charge_accounting_and_empty_staff_quirk(self) -> None:
        from assets.magic import SPELL_CATALOG
        from assets.monsters import HedgeMageMercenary
        from assets.monsters.mercenary import ArcaneCastPlan

        mage = HedgeMageMercenary("acct_mage", 0.0, 0.0, seed=21)
        self._refill(mage)
        mage._speech_flavor_cd = 0.0  # quirk speech is throttled; open the gate for this check
        before = mage.spell_slots["adept_bolt"].uses_remaining
        mage.commit_cast(ArcaneCastPlan("adept_bolt", "", "forgot", speech=("cast_forgot",)))
        self.assertEqual(mage.spell_slots["adept_bolt"].uses_remaining, before)  # forgetting costs no charge...
        self.assertGreater(mage.notes_timer, 1.0)  # ...but costs time while he squints at his parchment
        self.assertEqual(mage.pop_speech(), ["cast_forgot"])
        mage.tick_arcane(0.05)
        self.assertIsNone(mage.choose_cast(enemy=mage, hostiles=[], dist=5.0))  # busy reading
        mage.notes_timer = 0.0

        mage.commit_cast(ArcaneCastPlan("adept_bolt", "", "fizzle"))  # fizzles still burn the charge
        self.assertEqual(mage.spell_slots["adept_bolt"].uses_remaining, before - 1)
        mage.commit_cast(ArcaneCastPlan("adept_bolt", "adept_bolt", "clean", burn_extra=1))
        self.assertEqual(mage.spell_slots["adept_bolt"].uses_remaining, before - 3)

        # Out of offensive charges: shakes the staff, mutters, switches to melee; resumes after a couple recharge
        from assets.monsters.mercenary import _HM_DAMAGE
        for sid in _HM_DAMAGE:
            mage.spell_slots[sid].uses_remaining = 0
        mage.tick_arcane(0.05)
        self.assertFalse(mage.arcane_standoff_active)
        self.assertTrue(mage.is_magic_exhausted())
        self.assertGreater(mage.staff_shake_timer, 1.0)
        self.assertIn("staff_empty", mage.pop_speech())
        self.assertLess(mage.attack_range, 3.0)  # melee range with the staff
        mage.spell_slots["apprentice_magic_bolt"].uses_remaining = 1
        mage.tick_arcane(0.05)
        self.assertFalse(mage.arcane_standoff_active)  # one charge is not enough to resume yet
        mage.spell_slots["apprentice_tidal_bolt"].uses_remaining = 1
        mage.tick_arcane(0.05)
        self.assertTrue(mage.arcane_standoff_active)
        self.assertIn("staff_recharged", mage.pop_speech())
        self.assertGreater(mage.attack_range, 8.0)
        self.assertIn("apprentice_magic_bolt", SPELL_CATALOG)

    def test_combat_standoff_casting_melee_fallback_and_support_spells(self) -> None:
        import random
        from assets.combat import CombatController
        from assets.monsters import HedgeMageMercenary, Orc

        mage = HedgeMageMercenary("combat_mage", 0.0, 0.0, y=0.0, seed=31)
        mage._rng = random.Random(8)
        mage._speech_flavor_cd = 0.0  # flavor remarks are deliberately sparse; let the first one through
        foe = Orc("combat_orc", 0.0, 9.0, y=0.0, temperament="aggressive", seed=9)
        foe.hp = 400
        cc = CombatController()
        evs: list = []
        start_hp = foe.hp
        for _ in range(240):
            foe.attack_cooldown_timer = 99.0
            evs.extend(cc.update(0.05, 0.0, 0.0, 0.0, [mage, foe], self.world))
        self.assertGreater(math.hypot(foe.x - mage.x, foe.z - mage.z), 2.0)  # gives ground instead of trading blows
        self.assertFalse(any("struck" in ev.message and mage.name in ev.message for ev in evs))  # casts, never melees, while charged
        self.assertTrue(any(ev.kind in ("cast", "nova", "summon", "buff", "debuff") and mage.name in ev.message for ev in evs))
        self.assertLess(foe.hp, start_hp)  # his spells hurt
        self.assertTrue(any(ev.kind == "merc_speak" for ev in evs))
        self.assertLessEqual(sum(1 for ev in evs if ev.kind == "merc_speak"), 2)  # occasional, not every cast
        self.assertTrue(any(p.from_player and p.owner_id == mage.id for p in cc.projectiles) or foe.hp < start_hp)
        self.assertTrue(all(ev.kind != "kill" or ev.target_name != "player" for ev in evs))

        # Empty staff -> closes in and whacks the foe with it (melee fallback)
        foe2 = Orc("combat_orc2", 0.0, 6.0, y=0.0, temperament="aggressive", seed=10)
        foe2.hp = 300
        mage2 = HedgeMageMercenary("combat_mage2", 0.0, 0.0, y=0.0, seed=32)
        for slot in mage2.spell_slots.values():
            slot.uses_remaining = 0
            slot.recharge_seconds = None
        cc2 = CombatController()
        evs2: list = []
        for _ in range(240):
            foe2.attack_cooldown_timer = 99.0
            evs2.extend(cc2.update(0.05, 0.0, 0.0, 0.0, [mage2, foe2], self.world))
        self.assertLess(foe2.hp, 300)
        self.assertTrue(any("struck" in ev.message and mage2.name in ev.message for ev in evs2))
        self.assertLess(math.hypot(foe2.x - mage2.x, foe2.z - mage2.z), 3.2)
        self.assertTrue(any(ev.kind == "merc_speak" and ev.message in ("staff_empty", "melee_fallback") for ev in evs2))

    def test_every_spell_kind_executes_without_errors_and_never_hurts_allies(self) -> None:
        import random
        from assets.combat import CombatController
        from assets.monsters import HedgeMageMercenary, Orc, Skeleton
        from assets.monsters.mercenary import ArcaneCastPlan, HEDGE_MAGE_SPELL_IDS, hedge_mage_spell_kind
        from core.player_effects import PlayerEffectManager

        kinds_seen: set[str] = set()
        for sid in sorted(HEDGE_MAGE_SPELL_IDS):
            kind = hedge_mage_spell_kind(sid)
            if kind == "utility":
                continue
            mage = HedgeMageMercenary(f"all_{sid}", 0.0, 0.0, y=0.0, seed=41)
            mage._rng = random.Random(3)
            foe = Orc(f"foe_{sid}", 0.0, 5.0, y=0.0, temperament="aggressive", seed=5)
            foe.hp = 120
            buddy = Skeleton(f"buddy_{sid}", 1.0, 1.0, y=0.0, seed=6)
            buddy.is_player_ally = True
            cc = CombatController()
            cc.hp = max(1, cc.max_hp // 2)
            effects = PlayerEffectManager()
            events: list = []
            plan = ArcaneCastPlan(sid, sid, "clean", target="player" if kind in ("heal", "regen", "bless", "ward", "haste") else "self")
            monsters = [mage, foe, buddy]
            buddy_hp = buddy.hp
            cc._hedge_mage_execute(mage, plan, foe, [foe], monsters, self.world, events, 0.0, 0.0, 0.0, player_effects=effects)
            kinds_seen.add(kind)
            self.assertTrue(events, f"{sid} produced no events")
            self.assertEqual(buddy.hp, buddy_hp, f"{sid} hurt an ally")
            self.assertEqual(mage.spell_slots[sid].uses_remaining, mage.spell_slots[sid].max_uses - 1, sid)
            # Flush effects over a few combat ticks to make sure projectiles/hazards/summons resolve cleanly
            for _ in range(40):
                foe.attack_cooldown_timer = 99.0
                cc.update(0.05, 0.0, 0.0, 0.0, monsters, self.world, player_effects=effects)
            if kind == "summon":
                self.assertTrue(any(getattr(m, "is_summoned", False) for m in monsters), sid)
        for expected in ("bolt", "sky", "void", "slow", "heal", "regen", "bless", "ward", "haste", "enrage", "fervor", "summon"):
            self.assertIn(expected, kinds_seen)

    def test_fennick_3d_rig_robes_staff_quirk_poses_and_equipment_swaps(self) -> None:
        from unittest.mock import patch
        from assets.items import make_inventory_item
        from assets.monsters import HedgeMageMercenary
        import assets.monsters.visuals as m_vis
        from wiki.export import _ShimColor, _ShimEntity

        mage = HedgeMageMercenary("fen_vis", 0.0, 0.0)
        mage.inventory.requirement_provider = None  # this test is about visuals, not gear requirements

        def _shim_destroy(ent, *_a, **_kw) -> None:
            if isinstance(ent, _ShimEntity):
                ent.parent = None

        with patch.multiple(m_vis, Entity=_ShimEntity, Text=_ShimEntity, color=_ShimColor, destroy=_shim_destroy):
            vis = m_vis.HedgeMageMercenaryVisual(mage, _ShimEntity(), _ShimEntity())
            self.assertEqual(vis._weapon_mode, "one_handed")
            self.assertTrue(vis._custom_staff)
            self.assertGreater(len(vis.weapon_r_piv.children), 8)
            self.assertEqual(len(vis._crystal_ents), 2)
            self.assertEqual(len(vis.weapon_l_piv.children), 0)
            self.assertFalse(vis.notes_root.enabled)

            # Quirk poses: parchment appears while he reads his notes; staff arm thrusts forward when casting
            idle_arm = vis.arm_r.rotation[0]
            mage.notes_timer = 1.0
            mage.cast_anim_timer = 0.5
            vis.update(1.0, 0.0, 0.0, show_ui=False)
            self.assertTrue(vis.notes_root.enabled)
            self.assertLess(vis.arm_l.rotation[0], -60.0)
            self.assertLess(vis.arm_r.rotation[0], idle_arm)
            mage.notes_timer = 0.0
            mage.cast_anim_timer = 0.0
            vis.update(1.1, 0.0, 0.0, show_ui=False)
            self.assertFalse(vis.notes_root.enabled)

            # Gear swaps: a longsword replaces the staff model; head & chest armor hide the default hat & robe
            sword_idx = mage.inventory.add_item(make_inventory_item("longsword"))
            mage.inventory.equip_slot(sword_idx)
            vis.update(1.2, 0.0, 0.0, show_ui=False)
            self.assertFalse(vis._custom_staff)
            self.assertEqual(vis._crystal_ents, [])
            helm_idx = mage.inventory.add_item(make_inventory_item("gothic_sallet"))
            chest_idx = mage.inventory.add_item(make_inventory_item("padded_gambeson"))
            mage.inventory.equip_slot(helm_idx)
            mage.inventory.equip_slot(chest_idx)
            vis.update(1.3, 0.0, 0.0, show_ui=False)
            self.assertTrue(all(not p.enabled for p in vis._default_head_parts))
            self.assertTrue(all(not p.enabled for p in vis._default_chest_parts))


class TestTorvaldScrounge(unittest.TestCase):
    class _Rng:
        def __init__(self, vals):
            self.vals = list(vals)

        def random(self):
            return self.vals.pop(0) if self.vals else 0.99

        def randint(self, a, b):
            return a

        def uniform(self, a, b):
            return a

        def choice(self, seq):
            return seq[0]

    def _setup(self):
        from assets.monsters.mercenary import BarbarianMercenary

        cc = CombatController()
        torv = BarbarianMercenary("scr_t", 0.0, 0.0)
        foe = Zombie("scr_z", 3.0, 0.0)
        foe.hp = 0
        foe.removed = True
        return cc, torv, foe

    def test_scrounge_after_combat_finds_loot(self):
        from assets.monsters.mercenary import BarbarianMercenary

        self.assertAlmostEqual(BarbarianMercenary.SCROUNGE_TRIGGER_CHANCE, 0.10)
        self.assertFalse(hasattr(BarbarianMercenary, "SCROUNGE_FIND_CHANCE"))

        # Single 10% roll: 0.08 (< 0.10) succeeds without a second find roll (0.99 skips only the bonus potion)
        cc, torv, foe = self._setup()
        ev = []
        cc._update_torvald_scrounge(0.1, [foe], [torv], True, ev, rng=self._Rng([]))
        cc._update_torvald_scrounge(0.1, [], [torv], False, ev, rng=self._Rng([0.08, 0.99]))
        self.assertTrue(cc.coin_drops)
        self.assertFalse(cc.item_drops)
        self.assertTrue(any("scrounged" in e.message for e in ev))

        # When the bonus potion roll (< 0.5) also passes, both coins and potion drop
        cc2, torv2, foe2 = self._setup()
        ev2 = []
        cc2._update_torvald_scrounge(0.1, [foe2], [torv2], True, ev2, rng=self._Rng([]))
        cc2._update_torvald_scrounge(0.1, [], [torv2], False, ev2, rng=self._Rng([0.05, 0.1, 0.1]))
        self.assertTrue(cc2.coin_drops)
        self.assertTrue(cc2.item_drops)
        self.assertTrue(any("scrounged" in e.message for e in ev2))

    def test_scrounge_no_trigger_or_still_in_combat(self):
        cc, torv, foe = self._setup()
        ev = []
        cc._update_torvald_scrounge(0.1, [foe], [torv], True, ev, rng=self._Rng([]))
        cc._update_torvald_scrounge(0.1, [], [torv], True, ev, rng=self._Rng([0.01]))
        self.assertFalse(cc.coin_drops)
        cc._update_torvald_scrounge(0.1, [], [torv], False, ev, rng=self._Rng([0.12]))
        self.assertFalse(cc.coin_drops)
        self.assertFalse(ev)



    def test_mercenary_leveling_stat_points_and_requirements(self) -> None:
        from assets.items import make_inventory_item
        from assets.monsters.mercenary import (
            MERC_START_LEVEL,
            BarbarianMercenary,
            HedgeMageMercenary,
            Mercenary,
            RogueMercenary,
        )

        barb, rogue, mage = (
            BarbarianMercenary("lv_b", 0.0, 0.0),
            RogueMercenary("lv_r", 0.0, 0.0),
            HedgeMageMercenary("lv_m", 0.0, 0.0),
        )
        for m in (barb, rogue, mage):
            self.assertEqual(m.char_level, MERC_START_LEVEL)
            self.assertEqual(sum(m.progress.allocated_stats.values()), MERC_START_LEVEL - 1)
            self.assertEqual(m.progress.unspent_stat_points, 0)
            self.assertGreater(m.stat_totals["vitality"], 10)
        # Class-specific point assignment
        self.assertGreater(barb.stat_totals["strength"], 10)
        self.assertEqual(barb.stat_totals["dexterity"], 10)
        self.assertGreater(rogue.stat_totals["dexterity"], 10)
        self.assertEqual(rogue.stat_totals["strength"], 10)
        self.assertGreater(mage.stat_totals["magic"], 10)
        self.assertEqual(mage.stat_totals["strength"], 10)
        # Allocated points really feed combat stats (identical to the player's formulas)
        self.assertGreater(barb.max_hp, barb.base_max_hp)

        # Level-ups from XP assign new points automatically, using the player's XP curve
        from core.leveling import xp_needed_for_next_level

        hp_before, lvl_before = barb.max_hp, barb.char_level
        res = barb.award_xp(xp_needed_for_next_level(lvl_before))
        self.assertEqual(res.levels_gained, 1)
        self.assertEqual(barb.char_level, lvl_before + 1)
        self.assertEqual(sum(barb.progress.allocated_stats.values()), lvl_before)
        self.assertEqual(barb.progress.unspent_stat_points, 0)
        self.assertGreaterEqual(barb.max_hp, hp_before)

        # Equip rules match the player's: level and stats from allocation + gear
        zw_idx = rogue.inventory.add_item(make_inventory_item("zweihander"))
        ok, msg = rogue.inventory.equip_slot(zw_idx)
        self.assertFalse(ok)
        self.assertIn("Strength 15", msg)
        est_idx = rogue.inventory.add_item(make_inventory_item("estoc"))  # L3, DEX 13: Vex (DEX 12) falls short
        self.assertFalse(rogue.inventory.equip_slot(est_idx)[0])
        rogue.set_char_level(8)
        self.assertTrue(rogue.inventory.equip_slot(est_idx)[0])

        # Save round trip persists level / XP / points; saves from before leveling become level 5
        saved = barb.to_save_dict()
        self.assertEqual(saved["level"], barb.char_level)
        back = Mercenary.from_save_dict(saved, 0.0, 0.0, 0.0)
        self.assertEqual(back.char_level, barb.char_level)
        self.assertEqual(back.progress.allocated_stats, barb.progress.allocated_stats)
        for key in ("level", "xp", "unspent_stat_points", "allocated_stats"):
            saved.pop(key)
        legacy = Mercenary.from_save_dict(saved, 0.0, 0.0, 0.0)
        self.assertEqual(legacy.char_level, 5)
        self.assertEqual(sum(legacy.progress.allocated_stats.values()), 4)
        self.assertGreater(legacy.progress.allocated_stats["strength"], 0)


class LichKinTests(MesaWorldTestCase):
    def _run_until_raised(self, caster, minion_species: str) -> list:
        cc = CombatController(max_hp=100000)
        monsters = [caster]
        for _ in range(200):
            cc.update(0.05, caster.x + 7.0, 0.0, caster.z, monsters, self.world)
            raised = [m for m in monsters if m.species_id == minion_species]
            if raised:
                return raised
        self.fail(f"{caster.name} never raised {minion_species}")

    def test_lich_and_revenant_raise_five_hostile_minions_per_charge(self) -> None:
        from assets.magic import SPELL_CATALOG, SpellRank

        cases = (
            ("lich", "skeleton", "adept_bone_stir", SpellRank.ADEPT, "Adept's Bone Stir", 15.0),
            ("revenant", "rotten", "archmage_shambling_wake", SpellRank.ARCHMAGE, "Archwizard's Shambling Wake", 20.0),
        )
        for species, minion_species, spell_id, rank, spell_name, cooldown in cases:
            spell = SPELL_CATALOG[spell_id]
            self.assertEqual((spell.rank, spell.name, spell.cooldown), (rank, spell_name, cooldown))
            self.assertEqual((spell.summon_count, spell.max_uses, spell.recharge_seconds), (5, 5, None))

            caster = spawn_monster(species, f"t_{species}", 0.0, 0.0, seed=4)
            self.assertTrue(caster.floats)
            raised = self._run_until_raised(caster, minion_species)
            self.assertEqual(len(raised), 5, species)
            self.assertEqual(len({m.id for m in raised}), 5)
            for m in raised:
                self.assertFalse(m.is_player_ally)
                self.assertTrue(m.is_summoned)
                self.assertEqual(m.summoner_id, caster.id)
            self.assertEqual(caster.summon_slot.uses_remaining, 4)

    def test_lich_and_revenant_carry_affliction_spells(self) -> None:
        expected = {
            "lich": ["adept_hex_of_frailty"],
            "revenant": ["adept_dread", "adept_hex_of_frailty"],
        }
        for species, spell_ids in expected.items():
            caster = spawn_monster(species, f"t_{species}", 0.0, 0.0)
            self.assertEqual([s.attack.id for s in caster.status_slots], spell_ids)
            caster.engaged = True
            cast = caster.try_cast_status(0.05, 5.0, 0.0, True)
            self.assertEqual([s.id for s in cast], spell_ids[:1])

    def test_summon_waits_out_cooldown_and_stops_after_five_charges(self) -> None:
        lich = spawn_monster("lich", "t_lich_cd", 0.0, 0.0, seed=4)
        lich.engaged = True
        self.assertEqual(len(lich.try_cast_summon(0.05, self.world, [lich])), 5)
        for _ in range(int(14.8 / 0.05)):
            self.assertEqual(lich.try_cast_summon(0.05, self.world, [lich]), [])
        total = 1
        for _ in range(int(120.0 / 0.05)):
            if lich.try_cast_summon(0.05, self.world, [lich]):
                total += 1
        self.assertEqual(total, 5)
        self.assertEqual(lich.summon_slot.uses_remaining, 0)

    def test_rotten_sits_between_zombie_and_dweller(self) -> None:
        zombie, rotten, dweller = (spawn_monster(s, f"t_{s}", 0.0, 0.0) for s in ("zombie", "rotten", "dweller"))
        for attr in ("level", "max_hp", "attack_damage", "collision_radius"):
            self.assertLess(getattr(zombie, attr), getattr(rotten, attr), attr)
            self.assertLess(getattr(rotten, attr), getattr(dweller, attr), attr)

    def test_rare_liches_in_tomb_and_revenants_throughout_fane(self) -> None:
        from world.tomb_dungeon import TombDungeon

        for seed in (1, 7, 108):
            tomb = TombDungeon.generate(num_rooms=25, seed=seed, theme="sun_tomb")
            sanctum = next(r for r in tomb.rooms if r.archetype == "sun_sanctum")
            self.assertEqual(sum(m.species_id == "lich" for m in sanctum.monsters), 0, seed)
            sanctum_minions = [m.species_id for m in sanctum.monsters if m.species_id in ("skeleton", "zombie")]
            self.assertGreaterEqual(len(sanctum_minions), 3, seed)
            self.assertIn("skeleton", sanctum_minions)
            self.assertIn("zombie", sanctum_minions)
            lich_rooms = [r for r in tomb.rooms if any(m.species_id == "lich" for m in r.monsters)]
            self.assertGreaterEqual(len(lich_rooms), 1, seed)
            self.assertNotIn(0, [r.room_id for r in lich_rooms])
            self.assertNotIn(sanctum.room_id, [r.room_id for r in lich_rooms])
            fane = TombDungeon.generate(num_rooms=25, seed=seed, theme="desecrated_fane")
            haunted = [r for r in fane.rooms if any(m.species_id == "revenant" for m in r.monsters)]
            self.assertGreaterEqual(len(haunted), 3, seed)
            self.assertNotIn(0, [r.room_id for r in haunted])


if __name__ == "__main__":
    unittest.main()


class TestMercenaryStatsPage(unittest.TestCase):
    def test_monster_effects_view_maps_timers_to_effects(self) -> None:
        from assets.monsters.mercenary import create_mercenary
        from core.monster_effects import MonsterEffectsView

        merc = create_mercenary("merc_barbarian", 0.0, 0.0, 0.0)
        view = MonsterEffectsView(merc)
        self.assertEqual(view.active_list(), [])
        merc.apply_bless()
        merc.apply_slow(8.0)
        effs = view.active_list()
        self.assertEqual([e.name for e in effs], ["Bless", "Slow"])  # buffs first, debuffs last
        self.assertTrue(effs[1].is_debuff)
        self.assertFalse(effs[0].can_cancel_by_click)

    def test_no_traits_wording_in_merc_ui(self) -> None:
        from pathlib import Path

        src = Path("ui/mercenary_ui.py").read_text(encoding="utf-8")
        self.assertNotIn("Traits", src)
        self.assertNotIn("trait_", src)


class TestMercenaryStatsPageNoHudHint(__import__('unittest').TestCase):
    def test_active_effect_tooltip_has_no_hud_right_click_hint(self):
        src = __import__('pathlib').Path(__file__).resolve().parents[1].joinpath("ui", "character_screens.py").read_text(encoding="utf-8")
        self.assertNotIn("Right-click HUD", src)

    def test_merc_inventory_has_equipment_character_inventory_tabs(self):
        src = __import__('pathlib').Path(__file__).resolve().parents[1].joinpath("ui", "mercenary_ui.py").read_text(encoding="utf-8")
        self.assertIn('_TAB_ORDER: tuple[str, ...] = ("inventory", "equipment", "stats", "errands")', src)


class TestMercDragToPlayerPack(unittest.TestCase):
    def test_send_to_player_moves_item_and_refreshes(self):
        from types import SimpleNamespace
        from assets.items import make_inventory_item
        from core.inventory import Inventory
        from ui.mercenary_ui import MercenaryInventoryUI

        p_inv, m_inv = Inventory(), Inventory()
        slot = m_inv.add_item(make_inventory_item("longsword"))
        m_inv.equip_slot(slot)
        calls = []
        merc = SimpleNamespace(alive=True, name="Merc", inventory=m_inv, sync_gear_stats=lambda: calls.append("sync"))
        fake = SimpleNamespace(
            visible=True, merc=merc, player_inventory=p_inv,
            _emit_status=lambda m: calls.append(m),
            refresh=lambda: calls.append("refresh"),
            _on_transfer_refresh=lambda: calls.append("xfer"),
        )
        self.assertTrue(MercenaryInventoryUI.send_to_player(fake, slot))
        self.assertIsNone(m_inv.get_slot(slot))
        self.assertEqual(p_inv.used_slots, 1)
        self.assertFalse(p_inv.get_slot(0).equipped)
        self.assertIn("xfer", calls)



class TestBardMercenaryLirael(unittest.TestCase):
    """Lirael the Bard (`merc_bard`): hiring, persistence, revival, bard-only instruments, Songs & leather gear."""

    def test_lirael_hire_revive_save_roundtrip_and_kit(self) -> None:
        from assets.monsters import BardMercenary, MONSTER_TYPES
        from assets.monsters.mercenary import (
            MERCENARY_CATALOG,
            MERCENARY_CHARACTERISTICS,
            Mercenary,
            create_mercenary,
        )
        from core import merc_roster
        from core.currency import Currency
        from core.inventory import Inventory
        from core.leveling import MONSTER_LEVEL_XP
        from ui.mercenary_ui import hire_mercenary

        self.assertIs(MONSTER_TYPES["merc_bard"], BardMercenary)
        self.assertIn("merc_bard", MONSTER_LEVEL_XP)
        spec = MERCENARY_CATALOG["merc_bard"]
        self.assertEqual(spec["name"], "Lirael the Bard")
        self.assertEqual(spec["class_label"], "Bard")
        self.assertEqual(spec["characteristics"], MERCENARY_CHARACTERISTICS["merc_bard"])

        # Hiring & starter kit (crossbow + bolts + Traveler's Lyre)
        purse = Currency(total_copper=5000)
        ok, _msg, bard, overflow = hire_mercenary("merc_bard", purse, Inventory(), None, 0.0, 0.0, 0.0)
        self.assertTrue(ok)
        self.assertIsInstance(bard, BardMercenary)
        self.assertEqual(overflow, [])
        self.assertEqual(bard.inventory.get_equipped("weapon").item_id, "crossbow")
        self.assertEqual(bard.get_equipped_instrument().item_id, "travelers_lyre")
        self.assertTrue(bard.inventory.can_equip_instruments)

        # Save/load roundtrip preserves class, crossbow, instrument & bard-equip capability
        restored = Mercenary.from_save_dict(bard.to_save_dict(), 0.0, 0.0, 0.0)
        self.assertIsInstance(restored, BardMercenary)
        self.assertTrue(restored.inventory.can_equip_instruments)
        self.assertEqual(restored.get_equipped_instrument().item_id, "travelers_lyre")

        # Roster persistence & Brother Aldric revival flow
        roster: dict = {}
        merc_roster.store(roster, bard, fallen=True)
        self.assertTrue(merc_roster.is_fallen(roster, "merc_bard"))
        self.assertTrue(merc_roster.revive(roster, "merc_bard"))
        self.assertFalse(merc_roster.is_fallen(roster, "merc_bard"))
        # Also test direct factory
        direct = create_mercenary("merc_bard", 1.0, 0.0, 2.0)
        self.assertIsInstance(direct, BardMercenary)

    def test_every_mercenary_rig_renders_every_catalog_gear_piece(self) -> None:
        from unittest.mock import patch
        from assets.items import ITEM_CATALOG, make_inventory_item
        from assets.monsters.mercenary import create_mercenary
        import assets.monsters.visuals as m_vis
        from wiki.export import _ShimColor, _ShimEntity

        def _shim_destroy(ent, *_a, **_kw) -> None:
            if isinstance(ent, _ShimEntity):
                ent.parent = None

        gear = [iid for iid, it in ITEM_CATALOG.items() if getattr(it, "category", "") in ("weapon", "offhand", "armor")]
        rigs = {
            "merc_barbarian": "BarbarianMercenaryVisual",
            "merc_rogue": "RogueMercenaryVisual",
            "merc_hedge_mage": "HedgeMageMercenaryVisual",
            "merc_bard": "BardMercenaryVisual",
        }
        with patch.multiple(m_vis, Entity=_ShimEntity, Text=_ShimEntity, color=_ShimColor, destroy=_shim_destroy):
            for merc_id, rig_name in rigs.items():
                merc = create_mercenary(merc_id, 0.0, 0.0, 0.0)
                merc.inventory.requirement_provider = None  # this test is about visuals, not gear requirements
                vis = getattr(m_vis, rig_name)(merc, _ShimEntity(), _ShimEntity())
                equipped = 0
                for iid in gear:
                    idx = merc.inventory.add_item(make_inventory_item(iid))
                    ok = merc.inventory.equip_slot(idx)
                    with self.subTest(merc=merc_id, item=iid):
                        vis._sync_equipped_gear()
                    equipped += bool(ok[0] if isinstance(ok, tuple) else ok)
                    merc.inventory.active_bag.slots[idx] = None
                self.assertGreater(equipped, len(gear) // 2, merc_id)

    def test_instruments_are_bard_only_charm_slot_song_only_and_sparse_at_vendor(self) -> None:
        import random as _rnd

        from assets.items import ITEM_CATALOG, make_inventory_item
        from assets.magic import SONG_SPELL_IDS
        from assets.monsters.mercenary import create_mercenary
        from assets.npcs.vendors import PROFILE_BY_SHOP, vendor_stock_items
        from core.inventory import Inventory, equip_slot_key

        instrument_ids = (
            "travelers_lyre",
            "woodland_panpipes",
            "minstrels_lute",
            "silver_strung_cittern",
            "gilded_court_harp",
        )
        for iid in instrument_ids:
            self.assertIn(iid, ITEM_CATALOG)
            cat_item = ITEM_CATALOG[iid]
            self.assertEqual(cat_item.category, "trinket")
            self.assertEqual(cat_item.subtype, "instrument")
            for sp_entry in cat_item.spell_pool:
                self.assertIn(sp_entry.spell_id, SONG_SPELL_IDS)
            rolled = make_inventory_item(iid, rng=_rnd.Random(7))
            self.assertIn(rolled.spell_id, SONG_SPELL_IDS)
            self.assertEqual(equip_slot_key(rolled), "trinket:charm")

        # Player & non-bard mercenaries cannot equip instruments
        p_inv = Inventory()
        lyre = make_inventory_item("travelers_lyre", rng=_rnd.Random(1))
        slot = p_inv.add_item(lyre)
        ok, msg = p_inv.equip_slot(slot)
        self.assertFalse(ok)
        self.assertIn("Bard", msg)

        barb = create_mercenary("merc_barbarian", 0.0, 0.0, 0.0)
        b_slot = barb.inventory.add_item(make_inventory_item("woodland_panpipes", rng=_rnd.Random(2)))
        ok_b, _ = barb.inventory.equip_slot(b_slot)
        self.assertFalse(ok_b)

        # Bard CAN equip an instrument, and it occupies/replaces the Charm slot
        bard = create_mercenary("merc_bard", 0.0, 0.0, 0.0)
        charm_slot = bard.inventory.add_item(make_inventory_item("pressed_clover_charm"))
        ok_c, _ = bard.inventory.equip_slot(charm_slot)
        self.assertTrue(ok_c)
        self.assertIsNone(bard.get_equipped_instrument())  # equipping a charm replaced the Lyre
        lute_slot = bard.inventory.add_item(make_inventory_item("minstrels_lute", rng=_rnd.Random(3)))
        ok_l, _ = bard.inventory.equip_slot(lute_slot)
        self.assertTrue(ok_l)
        self.assertEqual(bard.get_equipped_instrument().item_id, "minstrels_lute")
        self.assertEqual(bard.inventory.get_equipped("trinket", "charm").item_id, "minstrels_lute")

        # Merchant Vespera sells instruments sparingly (at most 1 per weekly rotation)
        vespera_profile = PROFILE_BY_SHOP["faire_trinkets"]
        for ep in range(1, 6):
            shelf = vendor_stock_items(vespera_profile, epoch=ep)
            inst_count = sum(1 for it in shelf if getattr(it, "subtype", "") == "instrument")
            self.assertLessEqual(inst_count, 1, f"Too many instruments ({inst_count}) on Vespera shelf at epoch {ep}")

    def test_persistent_song_party_buffs_immunities_swap_and_clear(self) -> None:
        from assets.items import make_inventory_item
        from assets.magic import SPELL_CATALOG
        from assets.monsters import Skeleton
        from assets.monsters.mercenary import create_mercenary
        from core.elements import elemental_multiplier, incoming_elemental_multiplier
        from core.inventory import Inventory
        from core.player_effects import PlayerEffectManager
        from core.stats import compute_character_stats
        from core.status_effects import apply_status_to_monster, apply_status_to_player, is_status_immune
        from ui.status_icons import resolve_icon_art

        bard = create_mercenary("merc_bard", 0.0, 0.0, 0.0)
        bard.set_char_level(35)
        # Equip a Gilded Court Harp forced to Archwizard's Song of Peace
        harp = make_inventory_item("gilded_court_harp")
        harp.spell_id = "archmage_song_peace"
        h_slot = bard.inventory.add_item(harp)
        ok_h, msg_h = bard.inventory.equip_slot(h_slot)
        self.assertTrue(ok_h, msg_h)

        effects = PlayerEffectManager()
        summon = Skeleton("ally_skel", 1.0, 1.0, 0.0)
        summon.is_player_ally = True
        summon.is_summoned = True

        started, stopped = bard.sync_party_song(effects, [bard, summon])
        self.assertEqual(started, "Archwizard's Song of Peace")
        self.assertIsNone(stopped)

        # Persistent: never expires on tick, formats as "Song", resolves to "song" 2D HUD icon
        song_eff = effects.active_song()
        self.assertIsNotNone(song_eff)
        self.assertEqual(song_eff.format_remaining(), "Song")
        self.assertEqual(resolve_icon_art(song_eff), "song")
        effects.tick(0.25)
        effects.tick(0.25)
        self.assertIsNotNone(effects.active_song())

        # Stat deltas, elemental resistance & Charm/Dread/Sleep immunities apply to player AND allies
        base_stats = compute_character_stats(Inventory(), None)
        song_stats = compute_character_stats(Inventory(), effects)
        self.assertEqual(song_stats.magic, base_stats.magic + 3)
        self.assertEqual(song_stats.vitality, base_stats.vitality + 3)
        mit, _ = effects.mitigate_damage(10, "fire")
        self.assertEqual(mit, 7)  # 30% elemental resist
        self.assertLess(incoming_elemental_multiplier(summon, "fire"), 1.0)
        self.assertEqual(elemental_multiplier(summon, "time"), elemental_multiplier(Skeleton("x", 0.0, 0.0), "time"))
        self.assertTrue(is_status_immune(summon, "charm"))
        self.assertTrue(is_status_immune(summon, "dread"))
        self.assertIsNone(apply_status_to_player(SPELL_CATALOG["adept_dread"], effects, caster_name="Enemy"))
        ok_charm, _ = apply_status_to_monster(SPELL_CATALOG["archmage_charm"], summon)
        self.assertFalse(ok_charm)

        # Only one Song active at a time: swapping instruments replaces the Song
        lyre = make_inventory_item("travelers_lyre")
        lyre.spell_id = "adept_song_harmony"
        l_slot = bard.inventory.add_item(lyre)
        bard.inventory.equip_slot(l_slot)
        started2, _ = bard.sync_party_song(effects, [bard, summon])
        self.assertEqual(started2, "Adept's Song of Harmony")
        self.assertEqual(sum(1 for e in effects.active_list() if e.is_song), 1)
        self.assertEqual(effects.active_song().spell_id, "adept_song_harmony")
        self.assertEqual(summon.active_song_id, "adept_song_harmony")

        # When Lirael dies, the Song immediately clears from player and allies
        bard.hp = 0
        _, stopped2 = bard.sync_party_song(effects, [bard, summon])
        self.assertEqual(stopped2, "Adept's Song of Harmony")
        self.assertIsNone(effects.active_song())
        self.assertEqual(summon.active_song_id, "")
        self.assertFalse(is_status_immune(summon, "charm"))

    def test_song_damage_bonus_and_stat_deltas_reach_summoned_gargoyle_melee(self) -> None:
        from assets.items import make_inventory_item
        from assets.monsters import spawn_monster
        from assets.monsters.mercenary import create_mercenary
        from core.player_effects import PlayerEffectManager

        bard = create_mercenary("merc_bard", 0.0, 0.0, 0.0)
        bard.set_char_level(35)
        lyre = make_inventory_item("gilded_court_harp")
        lyre.spell_id = "wizard_song_triumph"  # flat damage bonus + STR/DEX/MAG/VIT +4
        ok, msg = bard.inventory.equip_slot(bard.inventory.add_item(lyre))
        self.assertTrue(ok, msg)
        gargoyle = spawn_monster("chapel_guardian", "summon_gar", 1.0, 1.0, 0.0)
        gargoyle.is_player_ally = True
        gargoyle.is_summoned = True
        self.assertEqual(gargoyle.song_damage_for("melee"), 0)
        bard.sync_party_song(PlayerEffectManager(), [bard, gargoyle])
        sp = bard.equipped_song_spell()
        self.assertEqual(gargoyle.active_song_id, sp.id)
        # Flat bonus plus +1 per +3 of the matching stat, exactly as the player's CharacterStats
        self.assertEqual(gargoyle.song_damage_for("melee"), sp.song_damage_bonus + sp.song_stat_deltas["strength"] // 3)
        self.assertGreaterEqual(gargoyle.song_damage_for("melee"), 1)
        bard.hp = 0
        bard.sync_party_song(PlayerEffectManager(), [bard, gargoyle])
        self.assertEqual(gargoyle.song_damage_for("melee"), 0)

    def test_hostile_elemental_hits_on_allies_use_affinity_and_song_resist(self) -> None:
        from assets.items import make_inventory_item
        from assets.monsters import spawn_monster
        from assets.monsters.mercenary import create_mercenary
        from core.elements import scale_incoming_elemental
        from core.player_effects import PlayerEffectManager

        garg = spawn_monster("chapel_guardian", "summon_gar2", 1.0, 1.0, 0.0)
        garg.is_player_ally = True
        # Species affinity applies to allies even with no Song: resists Holy, weak to Shadow; physical/magic untouched
        self.assertLess(scale_incoming_elemental(garg, 20, "holy"), 20)
        self.assertGreater(scale_incoming_elemental(garg, 20, "shadow"), 20)
        self.assertEqual(scale_incoming_elemental(garg, 20, "physical"), 20)
        self.assertEqual(scale_incoming_elemental(garg, 20, "magic"), 20)
        before_fire = scale_incoming_elemental(garg, 20, "fire")
        before_holy = scale_incoming_elemental(garg, 20, "holy")

        bard = create_mercenary("merc_bard", 0.0, 0.0, 0.0)
        bard.set_char_level(35)
        harp = make_inventory_item("gilded_court_harp")
        harp.spell_id = "archmage_song_peace"  # 30% elemental resist, same value the player gets
        ok, msg = bard.inventory.equip_slot(bard.inventory.add_item(harp))
        self.assertTrue(ok, msg)
        effects = PlayerEffectManager()
        bard.sync_party_song(effects, [bard, garg])
        mit, _ = effects.mitigate_damage(20, "fire")
        self.assertEqual(scale_incoming_elemental(garg, 20, "fire"), mit)  # parity with the player's mitigation
        self.assertLess(scale_incoming_elemental(garg, 20, "fire"), before_fire)
        # Elements outside the Song's resist set (holy) are unchanged by the Song
        self.assertEqual(scale_incoming_elemental(garg, 20, "holy"), before_holy)

    def test_bard_themed_leather_gear_wearable_by_anyone_with_stats(self) -> None:
        from assets.items import ITEM_CATALOG, make_inventory_item
        from core.inventory import Inventory

        p_inv = Inventory()
        for iid in ("feathered_minstrel_cap", "troubadours_brigandine", "merry_outlaws_hose"):
            self.assertIn(iid, ITEM_CATALOG)
            self.assertEqual(ITEM_CATALOG[iid].armor_class, "leather")
            slot = p_inv.add_item(make_inventory_item(iid))
            ok, msg = p_inv.equip_slot(slot)
            self.assertTrue(ok, f"Player should be able to equip {iid}: {msg}")
        self.assertIn("silver_tongued_doublet", ITEM_CATALOG)
        self.assertEqual(ITEM_CATALOG["silver_tongued_doublet"].armor_class, "leather")
