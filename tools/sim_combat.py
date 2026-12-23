"""Headless 10,000-fight combat, build meta, spell efficiency & mercenary simulator.

Exercises production CombatController, CharacterStats, weapon adapters, spells,
elements, status effects, blocking, threat, and mercenaries across:
  1. 6 player build archetypes x 11 progression levels (L2..L92)
  2. All 55 combat monster species at native base_level x 6 archetypes (+ Catacombs packs)
  3. Complete 50-spell damage-per-charge, DPS & 55-species immunity coverage audit
  4. Solo vs Mercenary Trio (Torvald, Vex, Fennick) party synergy & threat absorption

Usage (from mesa-adventure repo root):
    .venv\\Scripts\\python.exe tools\\sim_combat.py --out-dir C:\\Users\\sysop\\Downloads\\mesa_overnight_audit_assets
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
from pathlib import Path
import random
import statistics
import sys
import time
from typing import Any
import zlib

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Chronicle-parchment visual theme (matching tools/sim_emergent_systems.py)
PARCHMENT_BG = (246, 239, 224)
CARD_BG = (252, 248, 238)
BORDER_COL = (172, 150, 120)
GRID_COL = (218, 206, 184)
INK_DARK = (48, 34, 22)
INK_MID = (96, 76, 56)
INK_LIGHT = (140, 120, 96)

ARCHETYPE_COLORS: dict[str, tuple[int, int, int]] = {
    "sword_board": (56, 98, 168),
    "greatsword_2h": (184, 58, 44),
    "dual_rogue": (48, 138, 92),
    "cleric_mace": (196, 134, 34),
    "ranged_xbow": (118, 76, 156),
    "battlemage": (42, 142, 168),
}

ARCHETYPE_LABELS: dict[str, str] = {
    "sword_board": "Sword & Board",
    "greatsword_2h": "2H Greatsword",
    "dual_rogue": "Dual-Wield Rogue",
    "cleric_mace": "Cleric Mace & Shield",
    "ranged_xbow": "Crossbow Marksman",
    "battlemage": "Staff Battle-Mage",
}


class FlatArenaWorld:
    """Zero-allocation headless arena satisfying CombatController & Monster AI."""

    is_dungeon_world = False
    obstacles = ()

    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        return (0.0, False)

    def resolve_collisions(
        self, x: float, z: float, player_radius: float = 0.35
    ) -> tuple[float, float]:
        return (x, z)

    def is_near_campfire(self, x: float, z: float, radius: float = 4.0) -> bool:
        return False


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\consolab.ttf",
    ):
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return _load_font(size)


def _build_archetype_profile(archetype: str, level: int, seed: int) -> tuple[Any, Any, Any]:
    """Construct a level-legal equipped PlayerProfile + CharacterStats for an archetype."""
    from assets.items import ITEM_CATALOG, make_inventory_item
    from assets.professions.core import PlayerProfile
    from assets.weapons import weapon_from_inventory_item
    from core.inventory import ARMOR_SLOT_NAMES, Inventory, InventoryBag, equip_slot_key
    from core.item_requirements import get_item_requirements, unmet_requirements
    from core.player_effects import PlayerEffectManager
    from core.stats import compute_character_stats

    rng = random.Random(seed)
    profile = PlayerProfile()
    profile.inventory = Inventory([InventoryBag(capacity=120)])
    profile.bind_requirements()
    profile.level = max(1, min(99, int(level)))
    pts = profile.level - 1
    profile.unspent_stat_points = pts

    weights_map: dict[str, tuple[tuple[str, float], ...]] = {
        "sword_board": (("strength", 0.52), ("vitality", 0.36), ("dexterity", 0.12)),
        "greatsword_2h": (("strength", 0.65), ("vitality", 0.25), ("dexterity", 0.10)),
        "dual_rogue": (("dexterity", 0.62), ("strength", 0.16), ("vitality", 0.22)),
        "cleric_mace": (("strength", 0.38), ("magic", 0.30), ("vitality", 0.32)),
        "ranged_xbow": (("dexterity", 0.68), ("vitality", 0.24), ("strength", 0.08)),
        "battlemage": (("magic", 0.68), ("vitality", 0.24), ("dexterity", 0.08)),
    }
    weights = weights_map[archetype]
    spent = 0
    for key, frac in weights[:-1]:
        cnt = int(round(pts * frac))
        for _ in range(cnt):
            if profile.unspent_stat_points > 0:
                profile.spend_stat_point(key)
                spent += 1
    while profile.unspent_stat_points > 0:
        profile.spend_stat_point(weights[-1][0])

    effects = PlayerEffectManager()

    def _can_use(inv_item: Any) -> bool:
        cur_stats = compute_character_stats(
            inventory=profile.inventory,
            player_effects=effects,
            allocated_stats=profile.allocated_stats,
        )
        stat_map = {
            "strength": cur_stats.strength,
            "dexterity": cur_stats.dexterity,
            "magic": cur_stats.magic,
            "vitality": cur_stats.vitality,
        }
        req = get_item_requirements(inv_item)
        return len(unmet_requirements(req, profile.level, stat_map)) == 0

    # Pre-roll candidate catalog items once deterministically for this build
    candidates: list[Any] = []
    for cat_item in ITEM_CATALOG.values():
        if cat_item.id in ("pickaxe", "fishing_rod", "bolts", "pellets"):
            continue
        inv_it = make_inventory_item(cat_item.id, 1, rng=rng)
        if _can_use(inv_it):
            candidates.append(inv_it)

    # 1. Equip armor across all 5 slots matching preferred armor_class
    pref_armor_class = {
        "sword_board": ("fighter", "leather"),
        "greatsword_2h": ("fighter", "leather"),
        "dual_rogue": ("leather", "fighter"),
        "cleric_mace": ("fighter", "caster"),
        "ranged_xbow": ("leather", "caster"),
        "battlemage": ("caster", "leather"),
    }[archetype]

    for slot in ARMOR_SLOT_NAMES:
        slot_cands = [
            it
            for it in candidates
            if equip_slot_key(it) == f"armor:{slot}" and _can_use(it)
        ]
        if not slot_cands:
            continue

        def _armor_score(it: Any) -> tuple[int, int]:
            cat_spec = ITEM_CATALOG.get(it.item_id)
            ac = getattr(cat_spec, "armor_class", "") or ""
            pref_bonus = 2 if ac == pref_armor_class[0] else (1 if ac == pref_armor_class[1] else 0)
            return (pref_bonus, int(it.value_copper))

        best = max(slot_cands, key=_armor_score)
        idx = profile.inventory.add_item(best)
        if idx is not None:
            profile.inventory.equip_slot(idx)

    # 2. Equip necklace & charm trinkets
    for t_sub in ("necklace", "charm"):
        tcands = [
            it
            for it in candidates
            if equip_slot_key(it) == f"trinket:{t_sub}" and _can_use(it)
        ]
        if tcands:
            best_t = max(tcands, key=lambda it: int(it.value_copper))
            idx = profile.inventory.add_item(best_t)
            if idx is not None:
                profile.inventory.equip_slot(idx)

    # 3. Equip archetype weapon (+ shield / ammo)
    weapon_cands = [it for it in candidates if it.category == "weapon" and _can_use(it)]
    chosen_wpn = None
    want_shield = archetype in ("sword_board", "cleric_mace")

    if archetype == "ranged_xbow":
        ranged = [it for it in weapon_cands if it.item_id in ("crossbow", "slingshot")]
        xbow = [it for it in ranged if it.item_id == "crossbow"]
        chosen_wpn = xbow[0] if xbow else (ranged[0] if ranged else None)
    elif archetype == "battlemage":
        from assets.magic.spells import SPELL_CATALOG

        offensive_staves = []
        for it in weapon_cands:
            wp = weapon_from_inventory_item(it)
            sp_id = getattr(it, "spell_id", "") or ""
            sp = SPELL_CATALOG.get(sp_id)
            if wp.__class__.__name__ == "InventoryStaffWeapon" and sp is not None:
                is_dmg = sp_id in (
                    "apprentice_magic_bolt",
                    "apprentice_tidal_bolt",
                    "adept_magic_bolt",
                    "adept_bolt",
                    "apprentice_envenom",
                    "adept_void",
                    "archmage_chain_lightning",
                    "archmage_nova",
                    "archmage_venom_mist",
                    "archmage_entropic_decay",
                )
                offensive_staves.append((1 if is_dmg else 0, int(it.value_copper), it))
        if offensive_staves:
            offensive_staves.sort(key=lambda t: (t[0], t[1]), reverse=True)
            chosen_wpn = offensive_staves[0][2]
    elif archetype == "cleric_mace":
        maces = [
            it
            for it in weapon_cands
            if weapon_from_inventory_item(it).__class__.__name__ == "InventoryMaceWeapon"
            and not weapon_from_inventory_item(it).two_handed
        ]
        if maces:
            chosen_wpn = max(maces, key=lambda it: (1 if (it.max_charges or 0) > 0 else 0, int(it.value_copper)))
    elif archetype == "dual_rogue":
        duals = [
            it
            for it in weapon_cands
            if weapon_from_inventory_item(it).dual_wield
            or (
                weapon_from_inventory_item(it).__class__.__name__ == "InventorySwordWeapon"
                and weapon_from_inventory_item(it).cooldown <= 0.48
                and not weapon_from_inventory_item(it).two_handed
            )
        ]
        if duals:
            chosen_wpn = max(
                duals,
                key=lambda it: (
                    (weapon_from_inventory_item(it).min_damage + weapon_from_inventory_item(it).max_damage)
                    / max(0.2, weapon_from_inventory_item(it).cooldown)
                ),
            )
    elif archetype == "greatsword_2h":
        two_h = [
            it
            for it in weapon_cands
            if weapon_from_inventory_item(it).two_handed
            and not weapon_from_inventory_item(it).dual_wield
        ]
        if two_h:
            chosen_wpn = max(two_h, key=lambda it: int(it.value_copper))
    elif archetype == "sword_board":
        one_h = [
            it
            for it in weapon_cands
            if weapon_from_inventory_item(it).__class__.__name__ == "InventorySwordWeapon"
            and not weapon_from_inventory_item(it).two_handed
        ]
        if one_h:
            chosen_wpn = max(one_h, key=lambda it: int(it.value_copper))

    if chosen_wpn is None and weapon_cands:
        chosen_wpn = max(weapon_cands, key=lambda it: int(it.value_copper))

    if chosen_wpn is not None:
        # Top off staff/mace charges for clean arena evaluation
        if (chosen_wpn.max_charges or 0) > 0:
            chosen_wpn.charges = max(chosen_wpn.max_charges, 25)
            chosen_wpn.max_charges = max(chosen_wpn.max_charges, 25)
        idx = profile.inventory.add_item(chosen_wpn)
        if idx is not None:
            profile.inventory.equip_slot(idx)

    if want_shield:
        wp_eq = weapon_from_inventory_item(profile.inventory.get_equipped("weapon"))
        if not wp_eq.two_handed:
            shields = [it for it in candidates if it.category == "shield" and _can_use(it)]
            if shields:
                best_sh = max(shields, key=lambda it: int(it.value_copper))
                idx = profile.inventory.add_item(best_sh)
                if idx is not None:
                    profile.inventory.equip_slot(idx)

    # Stock plenty of ammo if ranged
    eq_w = profile.inventory.get_equipped("weapon")
    if eq_w is not None and eq_w.item_id in ("crossbow", "slingshot"):
        ammo_id = "bolts" if eq_w.item_id == "crossbow" else "pellets"
        for _ in range(6):
            profile.inventory.add_item(make_inventory_item(ammo_id, 99, rng=rng))

    stats = compute_character_stats(
        inventory=profile.inventory,
        player_effects=effects,
        allocated_stats=profile.allocated_stats,
    )
    return profile, effects, stats


def _simulate_single_fight(args: tuple[Any, ...]) -> dict[str, Any]:
    """Worker: run one frame-accurate CombatController encounter."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    (
        tag,
        archetype,
        player_level,
        monster_specs,  # list of (species_id, target_level | None)
        merc_id,        # str | None
        seed,
        max_seconds,
    ) = args

    from assets.combat import CombatController
    from assets.monsters import spawn_monster
    from assets.monsters.mercenary import create_mercenary
    from assets.weapons import weapon_from_inventory_item
    from core.stats import compute_character_stats

    rng = random.Random(seed)
    arena = FlatArenaWorld()
    profile, effects, stats = _build_archetype_profile(archetype, player_level, seed)
    wpn = weapon_from_inventory_item(profile.inventory.get_equipped("weapon"))
    combat = CombatController(weapon=wpn, max_hp=stats.max_hp, reaction_rules=(), inventory=profile.inventory)
    combat.apply_character_stats(stats)
    combat.hp = combat.max_hp
    has_shield = profile.inventory.get_equipped("shield") is not None
    combat.shield_raised = has_shield

    monsters: list[Any] = []
    total_enemy_start_hp = 0
    for i, (sp_id, m_lvl) in enumerate(monster_specs):
        ang = (i / max(1, len(monster_specs))) * math.pi * 0.6 - 0.3
        dist = 7.5 + (i % 3) * 1.2
        mx = math.sin(ang) * dist
        mz = math.cos(ang) * dist
        m = spawn_monster(
            sp_id,
            f"m_{i}_{sp_id}",
            mx,
            mz,
            0.0,
            temperament="aggressive",
            seed=seed + i * 17,
            level=m_lvl,
        )
        monsters.append(m)
        total_enemy_start_hp += int(m.max_hp)

    merc = None
    merc_start_hp = 0
    if merc_id:
        merc = create_mercenary(merc_id, 1.4, 0.0, 1.2, seed=seed + 99)
        merc.set_char_level(max(5, player_level))
        merc.is_player_ally = True
        merc_start_hp = int(merc.max_hp)
        monsters.append(merc)

    px, pz = 0.0, 0.0
    dt = 0.05
    elapsed = 0.0
    base_walk_speed = 5.2
    player_damage_taken = 0
    merc_damage_taken = 0
    prev_player_hp = combat.hp
    prev_merc_hp = merc.hp if merc is not None else 0
    blocked_events = 0

    while elapsed < max_seconds:
        hostiles = [m for m in monsters if m.alive and not getattr(m, "is_player_ally", False)]
        if not hostiles:
            break
        if combat.is_ko:
            break

        # Recompute active buff effects periodically
        if int(round(elapsed / dt)) % 10 == 0:
            stats = compute_character_stats(
                inventory=profile.inventory,
                player_effects=effects,
                allocated_stats=profile.allocated_stats,
            )
            old_ratio = combat.hp / max(1, combat.max_hp)
            combat.apply_character_stats(stats)
            combat.hp = max(1, min(combat.max_hp, int(round(old_ratio * combat.max_hp))))

        regen_hp, _ = effects.tick(dt)
        if regen_hp > 0 and not combat.is_ko:
            combat.hp = min(combat.max_hp, combat.hp + regen_hp)
        if effects.last_drain_hp > 0 and not combat.is_ko:
            combat.hp = max(1, combat.hp - effects.last_drain_hp)
        profile.inventory.tick_staff_charges(dt * stats.charge_regen_multiplier)

        # Pick nearest living hostile (prioritize Congregation supports if in range!)
        target = min(
            hostiles,
            key=lambda m: (
                -3.0 if m.species_id in ("congregation", "undead_cleric", "banner_shaman", "hierophant") else 0.0
            )
            + math.hypot(m.x - px, m.z - pz),
        )
        dx = target.x - px
        dz = target.z - pz
        dist = math.hypot(dx, dz)
        facing_deg = math.degrees(math.atan2(dx, dz)) if dist > 1e-5 else 0.0

        move_spd = base_walk_speed * stats.move_speed_multiplier * effects.total_speed_multiplier()
        eq_wpn_item = profile.inventory.get_equipped("weapon")
        has_staff_charges = (
            archetype == "battlemage"
            and eq_wpn_item is not None
            and (eq_wpn_item.charges or 0) > 0
        )
        can_cast_on_target = False
        staff_desired_dist = 8.2
        if has_staff_charges:
            sp_obj = wpn.get_active_spell() if hasattr(wpn, "get_active_spell") else None
            if sp_obj is not None:
                from core.status_effects import is_status_immune, status_kind

                sk = status_kind(sp_obj)
                if not (sk in ("poison", "frailty", "silence", "sleep", "dread", "charm") and is_status_immune(target, sk)):
                    can_cast_on_target = True
                    if sp_obj.id == "archmage_nova":
                        staff_desired_dist = 4.2
                    else:
                        staff_desired_dist = min(8.2, max(2.2, float(getattr(sp_obj, "cast_range", 12.0)) * 0.72))

        # Movement policy
        desired_dist = max(1.1, wpn.reach * 0.68)
        if archetype == "ranged_xbow":
            desired_dist = 8.8
        elif can_cast_on_target:
            desired_dist = staff_desired_dist

        if dist > desired_dist + 0.35 and dist > 1e-4:
            step = min(move_spd * dt, dist - desired_dist)
            px += (dx / dist) * step
            pz += (dz / dist) * step
        elif (archetype == "ranged_xbow" or can_cast_on_target) and dist < desired_dist - 2.0 and dist > 1e-4:
            # Kite backward slightly slower than forward sprint
            step = move_spd * 0.78 * dt
            px -= (dx / dist) * step
            pz -= (dz / dist) * step

        # Offensive / defensive actions
        combat.shield_raised = has_shield
        if archetype == "battlemage" and can_cast_on_target:
            combat.try_cast_staff_spell(
                px,
                0.0,
                pz,
                facing_deg,
                monsters,
                target=target,
                player_effects=effects,
                world=arena,
                inventory=profile.inventory,
                rng=rng,
            )
            if dist <= wpn.reach * 0.95:
                combat.try_attack(
                    px, 0.0, pz, facing_deg, monsters, rng=rng, player_effects=effects, world=arena, inventory=profile.inventory
                )
        elif archetype == "cleric_mace":
            if eq_wpn_item is not None and (eq_wpn_item.charges or 0) > 0 and combat.spell_cd_timer <= 0.0:
                sp_id = eq_wpn_item.spell_id or ""
                should_invoke = (
                    ("heal" in sp_id and combat.hp <= combat.max_hp * 0.65)
                    or ("holy_bolt" in sp_id or "smite" in sp_id)
                    or (elapsed < 1.5 and ("bless" in sp_id or "fervor" in sp_id or "ward" in sp_id or "regen" in sp_id))
                )
                if should_invoke:
                    foes = [m for m in monsters if m.alive and not m.removed and not getattr(m, "is_player_ally", False)]
                    helpful = not ("holy_bolt" in sp_id or "smite" in sp_id)
                    combat.try_cast_staff_spell(
                        px,
                        0.0,
                        pz,
                        facing_deg,
                        monsters,
                        target="player" if helpful else min(foes, key=lambda m: math.hypot(m.x - px, m.z - pz), default=None),
                        player_effects=effects,
                        rng=rng,
                    )
            if dist <= wpn.reach * 0.98:
                combat.try_attack(
                    px, 0.0, pz, facing_deg, monsters, rng=rng, player_effects=effects, world=arena, inventory=profile.inventory
                )
        else:
            if dist <= wpn.reach * 0.98:
                combat.try_attack(
                    px, 0.0, pz, facing_deg, monsters, rng=rng, player_effects=effects, world=arena, inventory=profile.inventory
                )

        u_evs = combat.update(
            dt,
            px,
            0.0,
            pz,
            monsters,
            arena,
            currency=profile.currency,
            player_effects=effects,
        )
        for ev in u_evs:
            msg = getattr(ev, "message", "") or ""
            if "block" in msg.lower():
                blocked_events += 1

        if combat.hp < prev_player_hp:
            player_damage_taken += prev_player_hp - combat.hp
        prev_player_hp = combat.hp

        if merc is not None:
            cur_m_hp = max(0, int(merc.hp)) if merc.alive else 0
            if cur_m_hp < prev_merc_hp:
                merc_damage_taken += prev_merc_hp - cur_m_hp
            prev_merc_hp = cur_m_hp

        elapsed += dt

    rem_enemy_hp = sum(
        max(0, int(m.hp))
        for m in monsters
        if m.alive and not getattr(m, "is_player_ally", False)
    )
    dealt = max(0, total_enemy_start_hp - rem_enemy_hp)
    won = rem_enemy_hp == 0 and not combat.is_ko
    return {
        "tag": tag,
        "archetype": archetype,
        "player_level": player_level,
        "monsters": [s for s, _ in monster_specs],
        "merc_id": merc_id,
        "won": won,
        "timed_out": (not won) and (not combat.is_ko),
        "elapsed": round(elapsed, 3),
        "dps": round(dealt / max(0.05, elapsed), 3),
        "hp_pct_left": round(max(0, combat.hp) / max(1, combat.max_hp), 4),
        "player_max_hp": combat.max_hp,
        "player_dmg_taken": player_damage_taken,
        "merc_dmg_taken": merc_damage_taken,
        "merc_survived": bool(merc is not None and merc.alive),
        "merc_start_hp": merc_start_hp,
        "blocked_events": blocked_events,
    }


def _audit_spells_and_immunities() -> dict[str, Any]:
    """Evaluate all 50 canonical spells + 55-species elemental & status immunity matrix."""
    from assets.combat import CombatController
    from assets.items import ItemRarity
    from assets.magic.spells import SPELL_CATALOG
    from assets.monsters import spawn_monster
    from assets.weapons import weapon_from_inventory_item
    from core.elements import Element, elemental_multiplier
    from core.inventory import Inventory, InventoryBag, InventoryItem
    from core.leveling import MONSTER_TAXONOMY
    from core.player_effects import PlayerEffectManager
    from core.status_effects import SPELL_STATUS_KIND, charm_block_reason, is_status_immune

    combat_species = [sid for sid, spec in MONSTER_TAXONOMY.items() if not spec.is_ambient]
    monsters_by_id = {
        sid: spawn_monster(sid, f"probe_{sid}", 6.0, 0.0, 0.0, seed=1)
        for sid in combat_species
    }

    # 1. Roster-wide status immunity rates
    status_kinds = ("poison", "sleep", "dread", "frailty", "silence", "charm")
    status_immunity: dict[str, dict[str, Any]] = {}
    for kind in status_kinds:
        immune_list = []
        for sid, m in monsters_by_id.items():
            if kind == "charm":
                if bool(charm_block_reason(m)) or is_status_immune(m, kind):
                    immune_list.append(sid)
            else:
                if is_status_immune(m, kind):
                    immune_list.append(sid)
        status_immunity[kind] = {
            "immune_count": len(immune_list),
            "total_species": len(combat_species),
            "immune_pct": round(100.0 * len(immune_list) / len(combat_species), 1),
            "vulnerable_pct": round(100.0 * (len(combat_species) - len(immune_list)) / len(combat_species), 1),
        }

    # 2. Roster-wide elemental affinity distribution
    elem_summary: dict[str, dict[str, Any]] = {}
    for el in Element:
        mults = [elemental_multiplier(m, el.value) for m in monsters_by_id.values()]
        weak_n = sum(1 for v in mults if v > 1.0)
        res_n = sum(1 for v in mults if v < 1.0)
        elem_summary[el.value] = {
            "mean_mult": round(statistics.mean(mults), 3),
            "weak_species": weak_n,
            "resist_species": res_n,
            "neutral_species": len(mults) - weak_n - res_n,
            "weak_pct": round(100.0 * weak_n / len(mults), 1),
            "resist_pct": round(100.0 * res_n / len(mults), 1),
        }

    # 3. Empirical single-charge spell benchmark across 5 family dummies (Beast, Undead, Fiend, Humanoid, Ooze)
    family_dummies = [
        ("orc", "beast"),
        ("dweller", "undead"),
        ("overseer", "fiend"),
        ("ogre", "humanoid"),
        ("cosmic_tear", "ooze"),
    ]
    arena = FlatArenaWorld()
    spell_rows: list[dict[str, Any]] = []
    for sp_id, spell in SPELL_CATALOG.items():
        dmg_samples: list[float] = []
        for dummy_sid, _fam in family_dummies:
            for trial in range(5):
                rng = random.Random(7000 + trial * 31)
                inv = Inventory([InventoryBag(capacity=10)])
                staff_item = InventoryItem(
                    item_id="cantors_apprentice_stave",
                    name="Test Stave",
                    category="weapon",
                    subtype="staff",
                    rarity=ItemRarity.MAGIC,
                    value_copper=200,
                    icon_key="staff",
                    description="Probe",
                    charges=10,
                    max_charges=10,
                    spell_id=sp_id,
                )
                idx = inv.add_item(staff_item)
                inv.equip_slot(idx)
                wpn = weapon_from_inventory_item(staff_item)
                cc = CombatController(weapon=wpn, max_hp=200, reaction_rules=(), inventory=inv)
                cc.hp = 150
                eff = PlayerEffectManager()

                dummy = spawn_monster(
                    dummy_sid, "d0", 0.0, 3.8, 0.0, temperament="passive", seed=trial, level=99
                )
                dummy.hp = 400
                start_hp = dummy.hp
                mlist = [dummy]

                if sp_id in ("apprentice_holy_bolt", "adept_holy_bolt", "archmage_smite"):
                    staff_item.subtype = "mace"
                    cc.try_cast_staff_spell(
                        0.0, 0.0, 0.0, 0.0, mlist, target=dummy, player_effects=eff, rng=rng
                    )
                else:
                    cc.try_cast_staff_spell(
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        mlist,
                        target=dummy,
                        player_effects=eff,
                        world=arena,
                        inventory=inv,
                        rng=rng,
                    )
                # Tick 11s to allow homing orbs, DoTs, hazards & channeled beams to resolve
                for _ in range(220):
                    # Keep dummy inside ground hazard / beam range for fair single-charge potential measurement
                    dummy.x, dummy.z = 0.0, 3.8
                    cc.update(0.05, 0.0, 0.0, 0.0, mlist, arena, player_effects=eff)
                dealt = max(0, start_hp - max(0, dummy.hp)) if dummy.alive else start_hp
                # Cap % HP execute distortion (Entropic Decay on 400 HP dummy deals 200; normalize to 80 HP elite ref)
                if sp_id == "archmage_entropic_decay":
                    dealt = min(dealt, 40)
                if sp_id == "archmage_smite" and not dummy.alive:
                    dealt = min(dealt, 45)
                dmg_samples.append(float(dealt))

        mean_dpc = round(statistics.mean(dmg_samples), 2)
        cd = float(getattr(spell, "cooldown", 2.0) or 2.0)
        spell_rows.append(
            {
                "spell_id": sp_id,
                "name": getattr(spell, "name", sp_id),
                "rank": getattr(getattr(spell, "rank", None), "name", "APPRENTICE"),
                "element": str(getattr(spell, "element", "arcane")),
                "cooldown": cd,
                "status_kind": SPELL_STATUS_KIND.get(sp_id),
                "mean_damage_per_charge": mean_dpc,
                "effective_spell_dps": round(mean_dpc / max(0.5, cd), 2),
            }
        )

    spell_rows.sort(key=lambda r: r["mean_damage_per_charge"], reverse=True)
    return {
        "status_immunity": status_immunity,
        "element_affinity": elem_summary,
        "spell_benchmarks": spell_rows,
    }


def _draw_card(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, title: str, f_h2: Any) -> None:
    draw.rectangle([x0 - 48, y0 - 32, x1 + 16, y1 + 32], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 - 38, y0 - 26), title, fill=INK_DARK, font=f_h2)
    draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)


def _render_chart_progression_and_mercs(summary: dict[str, Any], out_path: Path) -> None:
    W, H = 1480, 860
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(21)
    f_sub = _load_font(13)
    f_h2 = _load_bold_font(14)
    f_lbl = _load_font(11)
    f_tiny = _load_font(10)

    draw.text(
        (28, 16),
        "Combat & Build Meta Audit — Archetype Progression, Survivability & Party Synergy",
        fill=INK_DARK,
        font=f_title,
    )
    draw.text(
        (28, 44),
        f"Headless CombatController Arena ({summary['total_fights']:,} frame-accurate 20 Hz fights across 6 builds, 55 monsters & 3 mercenaries)",
        fill=INK_MID,
        font=f_sub,
    )

    # Panel 1 (Top-Left): DPS vs Level across 6 Archetypes
    x0, y0, x1, y1 = 76, 108, 700, 410
    _draw_card(draw, x0, y0, x1, y1, "1. Realized Arena DPS by Build Archetype (L2 -> L92)", f_h2)
    prog = summary["progression_by_archetype"]
    levels = summary["progression_levels"]
    max_dps = max(
        10.0,
        max(pt["mean_dps"] for rows in prog.values() for pt in rows),
    ) * 1.12
    for frac in (0.25, 0.5, 0.75, 1.0):
        yy = int(y1 - frac * (y1 - y0))
        draw.line([(x0, yy), (x1, yy)], fill=GRID_COL, width=1)
        draw.text((x0 - 40, yy - 6), f"{max_dps * frac:.1f}", fill=INK_MID, font=f_tiny)

    for i, lv in enumerate(levels):
        xx = int(x0 + (i / max(1, len(levels) - 1)) * (x1 - x0))
        draw.text((xx - 10, y1 + 6), f"L{lv}", fill=INK_MID, font=f_tiny)

    for idx_a, (arch, rows) in enumerate(prog.items()):
        pts = []
        for i, row in enumerate(rows):
            xx = int(x0 + (i / max(1, len(levels) - 1)) * (x1 - x0))
            yy = int(y1 - (row["mean_dps"] / max_dps) * (y1 - y0))
            pts.append((xx, yy))
        col = ARCHETYPE_COLORS[arch]
        draw.line(pts, fill=col, width=2)
        for px_i, py_i in pts:
            draw.ellipse([px_i - 3, py_i - 3, px_i + 3, py_i + 3], fill=col)
        lx = x0 + 10 + (idx_a % 3) * 204
        ly = y0 + 8 + (idx_a // 3) * 18
        draw.rectangle([lx, ly + 3, lx + 12, ly + 11], fill=col)
        draw.text((lx + 16, ly), ARCHETYPE_LABELS[arch], fill=INK_DARK, font=f_tiny)

    # Panel 2 (Top-Right): Overall Win Rate across All 55 Native-Level Monsters
    x0, y0, x1, y1 = 804, 108, 1442, 410
    _draw_card(draw, x0, y0, x1, y1, "2. 55-Monster Roster Win Rate & Mean HP Remaining", f_h2)
    roster_arch = summary["roster_win_by_archetype"]
    archs_sorted = sorted(roster_arch.keys(), key=lambda a: roster_arch[a]["win_rate"], reverse=True)
    bar_h = 34
    for i, arch in enumerate(archs_sorted):
        info = roster_arch[arch]
        by0 = y0 + 16 + i * (bar_h + 13)
        by1 = by0 + bar_h
        wr = info["win_rate"]
        hp_left = info["mean_hp_pct_on_win"] * 100.0
        bw = int((wr / 100.0) * (x1 - x0 - 305))
        col = ARCHETYPE_COLORS[arch]
        draw.text((x0 + 8, by0 + 9), ARCHETYPE_LABELS[arch], fill=INK_DARK, font=f_lbl)
        bx_start = x0 + 155
        draw.rectangle([bx_start, by0 + 4, bx_start + bw, by1 - 4], fill=col, outline=INK_DARK, width=1)
        draw.text(
            (bx_start + bw + 8, by0 + 9),
            f"{wr:.1f}% win ({hp_left:.0f}% HP left)",
            fill=INK_MID,
            font=f_tiny,
        )

    # Panel 3 (Bottom-Left): Tier Win-Rate Curve Across Progression Bands ( highlighting L39-89 gap & L90 cliff )
    x0, y0, x1, y1 = 76, 504, 700, 806
    _draw_card(draw, x0, y0, x1, y1, "3. Progression Cliff: Solo Win Rate by Tier & Catacombs Jump", f_h2)
    tier_summary = summary["tier_win_rates"]
    tiers = list(tier_summary.keys())
    col_w = (x1 - x0 - 40) // max(1, len(tiers))
    for frac in (0.25, 0.5, 0.75, 1.0):
        yy = int(y1 - frac * (y1 - y0))
        draw.line([(x0, yy), (x1, yy)], fill=GRID_COL, width=1)
        draw.text((x0 - 38, yy - 6), f"{int(frac * 100)}%", fill=INK_MID, font=f_tiny)
    for i, tname in enumerate(tiers):
        val = tier_summary[tname]
        cx0 = x0 + 24 + i * col_w
        cx1 = cx0 + col_w - 22
        bh = int((val / 100.0) * (y1 - y0 - 18))
        bar_col = (52, 138, 68) if val >= 75 else ((206, 142, 40) if val >= 45 else (184, 52, 44))
        draw.rectangle([cx0, y1 - bh, cx1, y1], fill=bar_col, outline=INK_DARK, width=1)
        draw.text((cx0 + 4, y1 - bh - 16), f"{val:.1f}%", fill=INK_DARK, font=f_tiny)
        draw.text((cx0 - 2, y1 + 6), tname, fill=INK_MID, font=f_tiny)

    # Panel 4 (Bottom-Right): Mercenary Party Win-Rate Lift & Threat Absorption Share
    x0, y0, x1, y1 = 804, 504, 1442, 806
    _draw_card(draw, x0, y0, x1, y1, "4. Mercenary Party Synergy: Win Rate & Threat Absorption", f_h2)
    merc_rows = summary["mercenary_benchmarks"]
    configs = ["solo", "merc_barbarian", "merc_rogue", "merc_hedge_mage"]
    cfg_labels = {
        "solo": "Solo Player",
        "merc_barbarian": "+ Torvald (Tank/Cleave)",
        "merc_rogue": "+ Vex (Stealth/DPS)",
        "merc_hedge_mage": "+ Fennick (Caster/Buffs)",
    }
    cfg_cols = {
        "solo": (124, 114, 102),
        "merc_barbarian": (184, 72, 48),
        "merc_rogue": (52, 138, 92),
        "merc_hedge_mage": (64, 108, 176),
    }
    for i, cfg in enumerate(configs):
        row = merc_rows[cfg]
        by0 = y0 + 22 + i * 66
        wr = row["win_rate"]
        share = row["merc_damage_share_pct"]
        surv = row["merc_survival_pct"]
        draw.text((x0 + 10, by0), cfg_labels[cfg], fill=INK_DARK, font=f_lbl)
        bx0 = x0 + 178
        max_bw = x1 - bx0 - 150
        bw_win = int((wr / 100.0) * max_bw)
        draw.rectangle([bx0, by0 - 1, bx0 + bw_win, by0 + 17], fill=cfg_cols[cfg], outline=INK_DARK, width=1)
        draw.text((bx0 + bw_win + 6, by0 + 1), f"{wr:.1f}% Win (TTK {row['mean_ttk']:.1f}s)", fill=INK_DARK, font=f_tiny)
        if cfg != "solo":
            bw_sh = int((share / 100.0) * max_bw)
            draw.rectangle([bx0, by0 + 22, bx0 + bw_sh, by0 + 36], fill=(198, 152, 64), outline=BORDER_COL, width=1)
            draw.text(
                (bx0 + bw_sh + 6, by0 + 22),
                f"{share:.1f}% Threat/Dmg Absorbed | {surv:.0f}% Merc Survival",
                fill=INK_MID,
                font=f_tiny,
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def _render_chart_monsters_and_spells(summary: dict[str, Any], out_path: Path) -> None:
    W, H = 1480, 860
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(21)
    f_sub = _load_font(13)
    f_h2 = _load_bold_font(14)
    f_tiny = _load_font(10)

    draw.text(
        (28, 16),
        "Monster Lethality Outliers, Catacombs Pack Synergy & 48-Spell Efficiency Audit",
        fill=INK_DARK,
        font=f_title,
    )
    draw.text(
        (28, 44),
        "Empirical player defeat rate at matched monster base_level, Congregation force-multiplier, and spell charge efficiency",
        fill=INK_MID,
        font=f_sub,
    )

    # Panel 1 (Top-Left): Top 14 Deadliest Monsters at Native Base Level
    x0, y0, x1, y1 = 76, 108, 700, 420
    _draw_card(draw, x0, y0, x1, y1, "1. Top 14 Most Lethal Monsters vs Level-Matched Solo Builds", f_h2)
    deadliest = summary["deadliest_monsters"][:14]
    row_h = 21
    for i, mrow in enumerate(deadliest):
        ry = y0 + 10 + i * row_h
        loss_pct = 100.0 - mrow["win_rate"]
        label = f"{mrow['species_id']} (L{mrow['base_level']})"
        draw.text((x0 + 8, ry), label[:24], fill=INK_DARK, font=f_tiny)
        bx0 = x0 + 168
        bw = int((loss_pct / 100.0) * (x1 - bx0 - 175))
        col = (184, 48, 44) if loss_pct >= 50 else ((204, 118, 38) if loss_pct >= 25 else (82, 128, 168))
        draw.rectangle([bx0, ry + 2, bx0 + max(2, bw), ry + 15], fill=col)
        draw.text(
            (bx0 + max(2, bw) + 6, ry + 1),
            f"{loss_pct:.1f}% KO/Timeout (TTK {mrow['mean_ttk']:.1f}s)",
            fill=INK_MID,
            font=f_tiny,
        )

    # Panel 2 (Top-Right): Top 14 Offensive / Affliction Spells by Damage-per-Charge
    x0, y0, x1, y1 = 804, 108, 1442, 420
    _draw_card(draw, x0, y0, x1, y1, "2. Top 14 Offensive & Affliction Spells (Damage per Staff Charge)", f_h2)
    top_spells = [s for s in summary["spell_audit"]["spell_benchmarks"] if s["mean_damage_per_charge"] > 0][:14]
    max_dpc = max(1.0, top_spells[0]["mean_damage_per_charge"] if top_spells else 10.0)
    for i, srow in enumerate(top_spells):
        ry = y0 + 10 + i * row_h
        dpc = srow["mean_damage_per_charge"]
        dps = srow["effective_spell_dps"]
        draw.text((x0 + 8, ry), srow["spell_id"][:25], fill=INK_DARK, font=f_tiny)
        bx0 = x0 + 188
        bw = int((dpc / max_dpc) * (x1 - bx0 - 130))
        rank_col = {
            "APPRENTICE": (76, 134, 96),
            "ADEPT": (56, 104, 172),
            "ARCHMAGE": (136, 62, 158),
            "WIZARD": (196, 122, 32),
        }.get(srow["rank"], (96, 96, 96))
        draw.rectangle([bx0, ry + 2, bx0 + max(2, bw), ry + 15], fill=rank_col)
        draw.text((bx0 + max(2, bw) + 6, ry + 1), f"{dpc:.1f} dmg/chg ({dps:.2f} DPS)", fill=INK_MID, font=f_tiny)

    # Panel 3 (Bottom-Left): Crownwatch Catacombs Pack Synergy (Solo vs Duo vs Congregation Choir)
    x0, y0, x1, y1 = 76, 510, 700, 812
    _draw_card(draw, x0, y0, x1, y1, "3. Crownwatch Catacombs (L92) Pack & Congregation Multiplier", f_h2)
    cata = summary["catacombs_pack_synergy"]
    for i, crow in enumerate(cata):
        by0 = y0 + 18 + i * 56
        wr = crow["win_rate"]
        dmg = crow["mean_player_dmg_taken"]
        draw.text((x0 + 10, by0), crow["label"], fill=INK_DARK, font=f_tiny)
        bx0 = x0 + 215
        bw = int((wr / 100.0) * (x1 - bx0 - 140))
        col = (52, 138, 68) if wr >= 65 else ((206, 142, 40) if wr >= 35 else (184, 48, 44))
        draw.rectangle([bx0, by0 - 1, bx0 + max(2, bw), by0 + 18], fill=col, outline=INK_DARK, width=1)
        draw.text(
            (bx0 + max(2, bw) + 8, by0 + 2),
            f"{wr:.1f}% Win | {dmg:.0f} Dmg Taken",
            fill=INK_MID,
            font=f_tiny,
        )

    # Panel 4 (Bottom-Right): 55-Species Status Immunity & Elemental Resistance Coverage
    x0, y0, x1, y1 = 804, 510, 1442, 812
    _draw_card(draw, x0, y0, x1, y1, "4. 55-Monster Roster Status Immunity & Elemental Weakness Share", f_h2)
    st_imm = summary["spell_audit"]["status_immunity"]
    el_aff = summary["spell_audit"]["element_affinity"]
    draw.text((x0 + 10, y0 + 10), "Affliction Vulnerability vs Immunity (% of 55 species):", fill=INK_DARK, font=f_tiny)
    for i, (kind, info) in enumerate(st_imm.items()):
        ry = y0 + 30 + i * 20
        vuln = info["vulnerable_pct"]
        imm = info["immune_pct"]
        draw.text((x0 + 14, ry), kind.capitalize(), fill=INK_DARK, font=f_tiny)
        bx0 = x0 + 96
        tot_w = 138
        vw = int((vuln / 100.0) * tot_w)
        draw.rectangle([bx0, ry + 2, bx0 + vw, ry + 14], fill=(56, 138, 76))
        draw.rectangle([bx0 + vw, ry + 2, bx0 + tot_w, ry + 14], fill=(184, 68, 62))
        draw.text((bx0 + tot_w + 6, ry), f"{imm:.0f}% immune", fill=INK_MID, font=f_tiny)

    draw.text((x0 + 350, y0 + 10), "Elemental Mean Mult & Weak %:", fill=INK_DARK, font=f_tiny)
    for i, (el_name, info) in enumerate(el_aff.items()):
        ry = y0 + 30 + i * 28
        if ry + 16 > y1:
            break
        draw.text((x0 + 354, ry), f"{el_name.capitalize():9s}", fill=INK_DARK, font=f_tiny)
        draw.text(
            (x0 + 430, ry),
            f"x{info['mean_mult']:.2f} ({info['weak_pct']:.0f}% wk / {info['resist_pct']:.0f}% res)",
            fill=INK_MID,
            font=f_tiny,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def run_simulation(out_dir: Path, seeds_per_matchup: int = 16, workers: int = 10) -> dict[str, Any]:
    from core.leveling import MONSTER_TAXONOMY

    t0 = time.perf_counter()
    archetypes = list(ARCHETYPE_LABELS.keys())
    prog_levels = [2, 6, 10, 15, 20, 25, 30, 36, 50, 75, 92]
    level_rep_monster = {
        2: "skeleton",
        6: "badger",
        10: "zombie_dwarf",
        15: "drowned_deckhand",
        20: "orc",
        25: "chapel_guardian",
        30: "ogre",
        36: "petrified_golem",
        50: "petrified_golem",
        75: "petrified_golem",
        92: "dweller",
    }

    jobs: list[tuple[Any, ...]] = []

    # 1. Progression ladder jobs (6 archetypes x 11 levels x seeds)
    for arch in archetypes:
        for lv in prog_levels:
            rep = level_rep_monster[lv]
            for s in range(seeds_per_matchup):
                jobs.append(("prog", arch, lv, [(rep, lv)], None, 10000 + lv * 100 + s, 75.0))

    # 2. Full 55-species native base_level matrix (55 monsters x 6 archetypes x seeds)
    combat_species = [sid for sid, spec in MONSTER_TAXONOMY.items() if not spec.is_ambient]
    for sid in combat_species:
        blv = MONSTER_TAXONOMY[sid].base_level
        timeout = 120.0 if sid in ("ogre_warlord", "yeti_patriarch") else 75.0
        for arch in archetypes:
            for s in range(seeds_per_matchup):
                sid_hash = zlib.crc32(sid.encode("utf-8"))
                jobs.append(("roster", arch, blv, [(sid, blv)], None, 30000 + sid_hash % 9973 + s, timeout))

    # 3. Catacombs pack synergy jobs (5 pack compositions x 6 archetypes x seeds)
    cata_packs = [
        ("Solo Dweller (L92)", [("dweller", 92)]),
        ("Dweller + Congregation Choir", [("dweller", 92), ("congregation", 92)]),
        ("Gravestepper + Embalmed Duo", [("gravestepper", 90), ("embalmed", 91)]),
        ("Gravestepper + Embalmed + Congregation", [("gravestepper", 90), ("embalmed", 91), ("congregation", 92)]),
        ("Ectoplasm + Dweller Duo", [("ectoplasm", 91), ("dweller", 92)]),
    ]
    for p_idx, (_plabel, pspecs) in enumerate(cata_packs):
        for arch in archetypes:
            for s in range(seeds_per_matchup):
                jobs.append((f"cata_{p_idx}", arch, 92, pspecs, None, 60000 + p_idx * 300 + s, 85.0))

    # 4. Mercenary party synergy jobs (4 party configs x 4 multi-mob encounters x 6 archetypes x 8 seeds)
    merc_encounters = [
        ("wilds_pack", 12, [("dwarven_miner", 12), ("zombie_dwarf", 11)]),
        ("frontier_pack", 21, [("orc", 21), ("banner_shaman", 22)]),
        ("astral_boss", 36, [("arch_tesseract", 36), ("tesseract", 32)]),
        ("catacombs_duo", 92, [("dweller", 92), ("gravestepper", 90)]),
    ]
    merc_configs = [None, "merc_barbarian", "merc_rogue", "merc_hedge_mage"]
    for _ename, elv, especs in merc_encounters:
        for m_id in merc_configs:
            for arch in archetypes:
                for s in range(8):
                    jobs.append(("merc", arch, elv, especs, m_id, 80000 + elv * 50 + s, 85.0))

    results: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(_simulate_single_fight, jobs, chunksize=48):
            results.append(res)

    # Aggregate 1: Progression curves
    prog_by_arch: dict[str, list[dict[str, Any]]] = {a: [] for a in archetypes}
    for arch in archetypes:
        for lv in prog_levels:
            sub = [r for r in results if r["tag"] == "prog" and r["archetype"] == arch and r["player_level"] == lv]
            wins = [r for r in sub if r["won"]]
            prog_by_arch[arch].append(
                {
                    "level": lv,
                    "win_rate": round(100.0 * len(wins) / max(1, len(sub)), 1),
                    "mean_dps": round(statistics.mean(r["dps"] for r in sub), 2),
                    "mean_ttk": round(statistics.mean(r["elapsed"] for r in wins), 2) if wins else 75.0,
                    "player_max_hp": sub[0]["player_max_hp"] if sub else 20,
                }
            )

    # Aggregate 2: 55-species roster matrix
    roster_rows = [r for r in results if r["tag"] == "roster"]
    roster_win_by_arch: dict[str, dict[str, Any]] = {}
    for arch in archetypes:
        sub = [r for r in roster_rows if r["archetype"] == arch]
        wins = [r for r in sub if r["won"]]
        roster_win_by_arch[arch] = {
            "win_rate": round(100.0 * len(wins) / max(1, len(sub)), 1),
            "mean_dps": round(statistics.mean(r["dps"] for r in sub), 2),
            "mean_hp_pct_on_win": round(statistics.mean(r["hp_pct_left"] for r in wins), 3) if wins else 0.0,
        }

    monster_stats: list[dict[str, Any]] = []
    for sid in combat_species:
        sub = [r for r in roster_rows if r["monsters"] == [sid]]
        wins = [r for r in sub if r["won"]]
        blv = MONSTER_TAXONOMY[sid].base_level
        monster_stats.append(
            {
                "species_id": sid,
                "base_level": blv,
                "win_rate": round(100.0 * len(wins) / max(1, len(sub)), 1),
                "mean_ttk": round(statistics.mean(r["elapsed"] for r in sub), 2),
                "mean_player_dmg_taken": round(statistics.mean(r["player_dmg_taken"] for r in sub), 1),
                "win_by_arch": {
                    a: round(
                        100.0
                        * sum(1 for r in sub if r["archetype"] == a and r["won"])
                        / max(1, sum(1 for r in sub if r["archetype"] == a)),
                        1,
                    )
                    for a in archetypes
                },
            }
        )
    monster_stats.sort(key=lambda m: (m["win_rate"], -m["mean_player_dmg_taken"]))

    # Tier win rates
    tier_bands = [
        ("T1 Novice (1-5)", 1, 5),
        ("T2 Wilds (6-14)", 6, 14),
        ("T3 Frontier (15-24)", 15, 24),
        ("T4 Sanctum (25-36)", 25, 36),
        ("World Boss (L37)", 37, 38),
        ("T8 Catacombs (90+)", 90, 99),
    ]
    tier_win_rates: dict[str, float] = {}
    for tlabel, lo, hi in tier_bands:
        sub = [r for r in roster_rows if lo <= MONSTER_TAXONOMY[r["monsters"][0]].base_level <= hi]
        tier_win_rates[tlabel] = round(100.0 * sum(1 for r in sub if r["won"]) / max(1, len(sub)), 1)

    # Aggregate 3: Catacombs pack synergy
    cata_summary: list[dict[str, Any]] = []
    for p_idx, (plabel, _pspecs) in enumerate(cata_packs):
        sub = [r for r in results if r["tag"] == f"cata_{p_idx}"]
        cata_summary.append(
            {
                "label": plabel,
                "win_rate": round(100.0 * sum(1 for r in sub if r["won"]) / max(1, len(sub)), 1),
                "mean_ttk": round(statistics.mean(r["elapsed"] for r in sub), 2),
                "mean_player_dmg_taken": round(statistics.mean(r["player_dmg_taken"] for r in sub), 1),
            }
        )

    # Aggregate 4: Mercenary benchmarks
    merc_summary: dict[str, dict[str, Any]] = {}
    for m_id in merc_configs:
        key = m_id or "solo"
        sub = [r for r in results if r["tag"] == "merc" and r["merc_id"] == m_id]
        tot_p_dmg = sum(r["player_dmg_taken"] for r in sub)
        tot_m_dmg = sum(r["merc_dmg_taken"] for r in sub)
        denom = max(1, tot_p_dmg + tot_m_dmg)
        merc_summary[key] = {
            "win_rate": round(100.0 * sum(1 for r in sub if r["won"]) / max(1, len(sub)), 1),
            "mean_ttk": round(statistics.mean(r["elapsed"] for r in sub), 2),
            "mean_player_dmg_taken": round(statistics.mean(r["player_dmg_taken"] for r in sub), 1),
            "merc_damage_share_pct": round(100.0 * tot_m_dmg / denom, 1) if m_id else 0.0,
            "merc_survival_pct": round(100.0 * sum(1 for r in sub if r["merc_survived"]) / max(1, len(sub)), 1)
            if m_id
            else 0.0,
        }

    spell_audit = _audit_spells_and_immunities()
    elapsed_wall = round(time.perf_counter() - t0, 2)

    summary = {
        "total_fights": len(results),
        "elapsed_seconds": elapsed_wall,
        "progression_levels": prog_levels,
        "progression_by_archetype": prog_by_arch,
        "roster_win_by_archetype": roster_win_by_arch,
        "tier_win_rates": tier_win_rates,
        "deadliest_monsters": monster_stats,
        "catacombs_pack_synergy": cata_summary,
        "mercenary_benchmarks": merc_summary,
        "spell_audit": spell_audit,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "combat_sim_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _render_chart_progression_and_mercs(summary, out_dir / "chart_01_combat_progression_and_archetypes.png")
    _render_chart_monsters_and_spells(summary, out_dir / "chart_02_monster_lethality_and_spells.png")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="Headless 10,000-fight arena & build meta simulator.")
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "tools" / "combat_output",
        help="Output directory for JSON summary and PNG charts.",
    )
    ap.add_argument("--seeds", type=int, default=22, help="Seeds per archetype/monster matchup.")
    ap.add_argument("--workers", type=int, default=max(2, min(12, (os.cpu_count() or 4) - 2)))
    args = ap.parse_args()

    summary = run_simulation(args.out_dir, seeds_per_matchup=args.seeds, workers=args.workers)
    print(
        f"[sim_combat] Completed {summary['total_fights']:,} fights in {summary['elapsed_seconds']:.1f}s -> {args.out_dir}"
    )
    for arch, info in summary["roster_win_by_archetype"].items():
        print(f"  {ARCHETYPE_LABELS[arch]:22s}: {info['win_rate']:5.1f}% win | {info['mean_dps']:5.2f} DPS")


if __name__ == "__main__":
    main()
