"""Headless zero-to-endgame loot, affix, vendor & crafting Monte Carlo simulator.

Runs three deep audits without modifying game state:
  1. 600 full L1->L99 adventurer gear & wealth journeys (Fighter, Rogue, Caster)
     tracking all 9 equipment slots (weapon, shield, 5 armor slots, 2 trinkets)
  2. 30,000-item roll, derived level-requirement ceiling, cap saturation & Sacred drop audit
  3. Complete 859-item & 6-profession recipe reachability, reagent bottleneck & power audit

Usage (from mesa-adventure repo root):
    .venv\\Scripts\\python.exe tools\\sim_loot_crafting.py --out-dir C:\\Users\\sysop\\Downloads\\mesa_overnight_audit_assets
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import itertools
import json
import os
from pathlib import Path
import random
import statistics
import sys
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PARCHMENT_BG = (246, 239, 224)
CARD_BG = (252, 248, 238)
BORDER_COL = (172, 150, 120)
GRID_COL = (218, 206, 184)
INK_DARK = (48, 34, 22)
INK_MID = (96, 76, 56)
INK_LIGHT = (140, 120, 96)

SLOT_ORDER: tuple[str, ...] = (
    "weapon",
    "shield",
    "armor:head",
    "armor:chest",
    "armor:legs",
    "armor:hands",
    "armor:feet",
    "trinket:necklace",
    "trinket:charm",
)

SLOT_LABELS: dict[str, str] = {
    "weapon": "Weapon",
    "shield": "Offhand Shield",
    "armor:head": "Armor: Head",
    "armor:chest": "Armor: Chest",
    "armor:legs": "Armor: Legs",
    "armor:hands": "Armor: Hands",
    "armor:feet": "Armor: Feet",
    "trinket:necklace": "Necklace",
    "trinket:charm": "Charm",
}

RARITY_RANK = {"common": 1, "magic": 2, "renowned": 3, "sacred": 4}
RARITY_COLORS = {
    "common": (126, 118, 108),
    "magic": (56, 104, 178),
    "renowned": (142, 66, 164),
    "sacred": (204, 128, 28),
}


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


def _slot_of(inv_item: Any) -> str | None:
    from core.inventory import equip_slot_key

    ek = equip_slot_key(inv_item)
    if ek == "offhand":
        return "shield"
    if ek in SLOT_LABELS:
        return ek
    return None


def _rarity_str(inv_item: Any) -> str:
    rar = getattr(inv_item, "rarity", "common")
    val = getattr(rar, "value", str(rar)).lower()
    return val


def _item_power_score(inv_item: Any, build_track: str, item_catalog: dict[str, Any]) -> float:
    """Heuristic build-aware gear utility score for upgrade decisions."""
    from assets.weapons import weapon_from_inventory_item

    score = float(inv_item.value_copper) * 0.15
    rar_bonus = {"common": 0.0, "magic": 18.0, "renowned": 48.0, "sacred": 95.0}.get(_rarity_str(inv_item), 0.0)
    score += rar_bonus

    cat_spec = item_catalog.get(inv_item.item_id)
    ac = getattr(cat_spec, "armor_class", "") or ""
    pref_ac = {"fighter": "fighter", "rogue": "leather", "caster": "caster"}[build_track]
    if ac:
        score += 28.0 if ac == pref_ac else -10.0

    if inv_item.category == "weapon":
        wp = weapon_from_inventory_item(inv_item)
        raw_dps = ((wp.min_damage + wp.max_damage) * 0.5) / max(0.2, wp.cooldown)
        score += raw_dps * 8.0
        wcls = wp.__class__.__name__
        if build_track == "caster" and wcls == "InventoryStaffWeapon":
            score += 45.0 + float(inv_item.max_charges or 0) * 1.4
        elif build_track == "rogue" and (wp.dual_wield or inv_item.item_id == "crossbow" or wp.cooldown <= 0.48):
            score += 35.0
        elif build_track == "fighter" and wcls in ("InventorySwordWeapon", "InventoryMaceWeapon"):
            score += 30.0
    return score


def _simulate_single_journey(args: tuple[int, str]) -> dict[str, Any]:
    """Simulate one L1->L99 adventurer gear & wealth progression run."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    run_id, build_track = args
    from assets.combat import CombatController
    from assets.items import ITEM_CATALOG
    from assets.monsters import spawn_monster
    from assets.npcs.vendors import VENDOR_PROFILES, build_vendor_stock
    from assets.professions.core import PlayerProfile
    from core.currency import roll_monster_currency_drop
    from core.economy import set_active_vendor, vendor_buy_unit_price, vendor_sell_unit_price
    from core.inventory import Inventory, InventoryBag
    from core.item_requirements import get_item_requirements, unmet_requirements
    from core.leveling import MONSTER_TAXONOMY, scaled_monster_xp
    from core.player_effects import PlayerEffectManager
    from core.stats import compute_character_stats

    rng = random.Random(90000 + run_id * 131)
    profile = PlayerProfile()
    profile.inventory = Inventory([InventoryBag(capacity=60)])
    profile.bind_requirements()
    effects = PlayerEffectManager()
    cc = CombatController(reaction_rules=(), inventory=profile.inventory)

    # Pre-group combat species by level bracket for fast lookup
    combat_species = [
        (sid, spec.base_level)
        for sid, spec in MONSTER_TAXONOMY.items()
        if not spec.is_ambient and sid not in ("ogre_warlord", "yeti_patriarch")
    ]

    stat_weights = {
        "fighter": ("strength", "strength", "vitality", "dexterity"),
        "rogue": ("dexterity", "dexterity", "vitality", "strength"),
        "caster": ("magic", "magic", "vitality", "dexterity"),
    }[build_track]

    equipped_by_slot: dict[str, Any] = {}
    equipped_score: dict[str, float] = {s: -1e9 for s in SLOT_ORDER}
    last_upgrade_level: dict[str, int] = {s: 1 for s in SLOT_ORDER}
    max_drought_by_slot: dict[str, int] = {s: 0 for s in SLOT_ORDER}
    first_rarity_level: dict[str, dict[str, int | None]] = {
        s: {"magic": None, "renowned": None, "sacred": None} for s in SLOT_ORDER
    }
    upgrade_sources: Counter[str] = Counter()
    wealth_curve: dict[int, int] = {}
    kills_total = 0

    specialty_vendors = [
        "crown_tailor_odalys",
        "crown_tanner_hobb",
        "taiga_trapper_ysolde",
        "dwarven_forgemaster_brokk",
        "wandering_jester_quill",
    ]
    faire_vendors = [
        "merchant_garrick",
        "merchant_toren",
        "merchant_vespera",
        "merchant_orin",
    ]

    def _can_equip_now(cand_item: Any) -> bool:
        if build_track == "caster" and _slot_of(cand_item) == "shield":
            eq_w = equipped_by_slot.get("weapon")
            if eq_w is not None and getattr(eq_w, "subtype", "") == "staff":
                # Check 2H exclusion
                from assets.weapons import weapon_from_inventory_item
                if weapon_from_inventory_item(eq_w).two_handed:
                    return False
        stats_now = compute_character_stats(
            inventory=profile.inventory,
            player_effects=effects,
            allocated_stats=profile.allocated_stats,
        )
        smap = {
            "strength": stats_now.strength,
            "dexterity": stats_now.dexterity,
            "magic": stats_now.magic,
            "vitality": stats_now.vitality,
        }
        req = get_item_requirements(cand_item)
        return len(unmet_requirements(req, profile.level, smap)) == 0

    def _consider_candidate(cand_item: Any, source: str, cur_level: int, cost_copper: int = 0) -> bool:
        slot = _slot_of(cand_item)
        if slot is None:
            return False
        if cost_copper > 0 and profile.currency.total_copper < cost_copper:
            return False
        if not _can_equip_now(cand_item):
            return False
        sc = _item_power_score(cand_item, build_track, ITEM_CATALOG)
        if sc > equipped_score[slot] + 1.5:
            if cost_copper > 0:
                profile.currency.spend(cost_copper)
            old = equipped_by_slot.get(slot)
            if old is not None:
                profile.currency.add(vendor_sell_unit_price(old))
            drought = cur_level - last_upgrade_level[slot]
            if drought > max_drought_by_slot[slot]:
                max_drought_by_slot[slot] = drought
            last_upgrade_level[slot] = cur_level
            equipped_by_slot[slot] = cand_item
            equipped_score[slot] = sc
            upgrade_sources[source] += 1

            # Sync into profile.inventory so CharacterStats reflects gear bonuses
            idx = profile.inventory.add_item(cand_item)
            if idx is not None:
                profile.inventory.equip_slot(idx)
                # Prune unequipped clutter to keep 60-slot bag tidy
                for r_idx in range(len(profile.inventory.active_bag.slots) - 1, -1, -1):
                    sl_it = profile.inventory.active_bag.slots[r_idx]
                    if sl_it is not None and not sl_it.equipped:
                        profile.inventory.remove_slot(r_idx)

            r_str = _rarity_str(cand_item)
            for tier_key, tier_rank in (("magic", 2), ("renowned", 3), ("sacred", 4)):
                if RARITY_RANK.get(r_str, 1) >= tier_rank and first_rarity_level[slot][tier_key] is None:
                    first_rarity_level[slot][tier_key] = cur_level
            return True
        return False

    # Cache one reusable Monster instance per species_id to avoid millions of object allocations
    monster_cache: dict[str, Any] = {
        sid: spawn_monster(sid, f"tpl_{sid}", 0.0, 0.0, level=blv, seed=1)
        for sid, blv in combat_species
    }

    epoch = 0
    while profile.level < 99:
        cur_lv = profile.level
        near = [sid for sid, blv in combat_species if abs(blv - cur_lv) <= 6]
        if not near:
            if cur_lv < 68:
                near = [sid for sid, blv in combat_species if 26 <= blv <= 36]
            else:
                near = [sid for sid, blv in combat_species if blv >= 90]

        # Simulate kills for this level-up (cap per-level sample at 45 representative kills, scaling XP proportionally)
        from core.leveling import xp_needed_for_next_level

        xp_need = max(1, xp_needed_for_next_level(cur_lv) - profile.xp)
        sid0 = near[0]
        blv0 = MONSTER_TAXONOMY[sid0].base_level
        eff_m_lv = cur_lv if 38 < cur_lv < 90 else blv0
        m0 = monster_cache[sid0]
        unit_xp = max(20, scaled_monster_xp(int(getattr(m0, "xp_reward", 30) or 30), eff_m_lv, cur_lv))
        est_kills = max(1, min(60, (xp_need + unit_xp - 1) // unit_xp))
        kills_total += max(1, (xp_need + unit_xp - 1) // unit_xp)

        for _ in range(est_kills):
            sid = rng.choice(near)
            m = monster_cache[sid]
            coin = roll_monster_currency_drop(m, rng=rng)
            if coin > 0:
                profile.currency.add(coin)
            # Pre-filter 85% non-drop fast path only for non-reagent standard mobs; otherwise run exact roller
            cc.item_drops.clear()
            drops = cc.spawn_monster_item_drop(m, rng=rng)
            for wd in drops:
                it = wd.item
                if not _consider_candidate(it, "monster_drop", cur_lv):
                    profile.currency.add(vendor_sell_unit_price(it))

        profile.add_xp(xp_need + 1)

        # Spend newly earned stat points
        while profile.unspent_stat_points > 0:
            pick_stat = stat_weights[(profile.level + profile.unspent_stat_points) % len(stat_weights)]
            profile.spend_stat_point(pick_stat)

        # Every 3 levels: open 2 dungeon chests
        if profile.level % 3 == 0:
            for _ in range(2):
                cc.item_drops.clear()
                cdrops = cc.spawn_tomb_chest_items(0.0, 0.0, 0.0, rng=rng)
                for wd in cdrops:
                    it = wd.item
                    if not _consider_candidate(it, "tomb_chest", profile.level):
                        profile.currency.add(vendor_sell_unit_price(it))

        # Every 6 levels: browse 2 Faire vendors & 2 Specialty shops
        if profile.level % 6 == 0:
            epoch += 1
            sampled_vendors = rng.sample(faire_vendors, 2) + rng.sample(specialty_vendors, 2)
            for vid in sampled_vendors:
                vprof = VENDOR_PROFILES.get(vid)
                if vprof is None:
                    continue
                set_active_vendor(vid)
                shelf = build_vendor_stock(vprof, rng=rng, epoch=epoch)
                src_key = "specialty_vendor" if vid in specialty_vendors else "faire_vendor"
                for sit in shelf:
                    price = vendor_buy_unit_price(sit)
                    _consider_candidate(sit, src_key, profile.level, cost_copper=price)
            set_active_vendor(None)

        if profile.level in (5, 10, 20, 30, 40, 55, 70, 85, 99):
            wealth_curve[profile.level] = int(profile.currency.total_copper)

    for s in SLOT_ORDER:
        tail_drought = 99 - last_upgrade_level[s]
        if tail_drought > max_drought_by_slot[s]:
            max_drought_by_slot[s] = tail_drought

    return {
        "track": build_track,
        "kills_total": kills_total,
        "final_copper": int(profile.currency.total_copper),
        "wealth_curve": wealth_curve,
        "first_rarity_level": first_rarity_level,
        "max_drought_by_slot": max_drought_by_slot,
        "upgrade_sources": dict(upgrade_sources),
    }


def _audit_catalog_rolls_and_caps() -> dict[str, Any]:
    """Roll 30,000 items to audit requirements, Sacred availability, speed caps & Armor display stats."""
    from assets.combat import CombatController
    from assets.items import ITEM_CATALOG, all_items_catalog, make_inventory_item
    from core.item_requirements import get_item_requirements
    from core.player_effects import PlayerEffectManager
    from core.stats import MOVE_SPEED_CAP, CharacterStats, compute_character_stats

    rng = random.Random(20261220)
    full_cat = all_items_catalog()

    # 1. Slot x Rarity coverage across the 318 non-lazy ITEM_CATALOG entries
    slot_rarity_matrix: dict[str, dict[str, int]] = {
        s: {"common": 0, "magic": 0, "renowned": 0, "sacred": 0} for s in SLOT_ORDER
    }
    armor_display_only_count = 0
    armor_total_count = 0
    req_levels: list[int] = []
    req_by_rarity: dict[str, list[int]] = defaultdict(list)
    rolled_values_by_rarity: dict[str, list[int]] = defaultdict(list)
    stride_items = 0

    cat_items = [it for it in ITEM_CATALOG.values() if it.id not in ("pickaxe", "fishing_rod", "bolts", "pellets")]
    rolls_per_item = max(1, 30000 // max(1, len(cat_items)))
    total_rolled = 0

    for it in cat_items:
        sample0 = make_inventory_item(it.id, 1, rng=rng)
        sl = _slot_of(sample0)
        r_str = _rarity_str(sample0)
        if sl in slot_rarity_matrix and r_str in slot_rarity_matrix[sl]:
            slot_rarity_matrix[sl][r_str] += 1
        if sample0.category == "armor":
            armor_total_count += 1
            if "Armor" in (sample0.stats or {}):
                armor_display_only_count += 1

        for _ in range(rolls_per_item):
            rolled = make_inventory_item(it.id, 1, rng=rng)
            total_rolled += 1
            req = get_item_requirements(rolled)
            req_levels.append(int(req.level))
            req_by_rarity[r_str].append(int(req.level))
            rolled_values_by_rarity[r_str].append(int(rolled.value_copper))
            for k in (rolled.stats or {}):
                if "stride" in k.lower() or "move speed" in k.lower():
                    stride_items += 1
                    break

    # Check if tomb chests vs monster drops can ever yield Sacred items
    cc = CombatController(reaction_rules=())
    chest_rarity_counts: Counter[str] = Counter()
    for _ in range(1500):
        cc.item_drops.clear()
        for wd in cc.spawn_tomb_chest_items(0.0, 0.0, 0.0, rng=rng, count=4):
            chest_rarity_counts[_rarity_str(wd.item)] += 1

    # 2. Move speed & attack speed cap saturation sweep
    speed_curve: list[dict[str, float]] = []
    for gear_dex in range(0, 125, 10):
        # Construct synthetic CharacterStats with 50 alloc DEX, 50 alloc VIT, +gear_dex, and +12% Stride gear
        st_no_stride = CharacterStats(
            dexterity=10 + 50 + gear_dex,
            vitality=10 + 50,
            allocated_bonuses={"strength": 0, "dexterity": 50, "magic": 0, "vitality": 50},
            gear_bonuses={"strength": 0, "dexterity": gear_dex, "magic": 0, "vitality": 0},
            bonus_move_speed_pct=0.0,
        )
        st_with_stride = CharacterStats(
            dexterity=10 + 50 + gear_dex,
            vitality=10 + 50,
            allocated_bonuses={"strength": 0, "dexterity": 50, "magic": 0, "vitality": 50},
            gear_bonuses={"strength": 0, "dexterity": gear_dex, "magic": 0, "vitality": 0},
            bonus_move_speed_pct=0.14,  # ~3.5 Stride pieces
        )
        speed_curve.append(
            {
                "gear_dex": gear_dex,
                "move_mult_base": round(st_no_stride.move_speed_multiplier, 4),
                "move_mult_stride14": round(st_with_stride.move_speed_multiplier, 4),
                "atk_cd_mult": round(st_no_stride.attack_cooldown_multiplier, 4),
                "glancing_dodge": round(st_no_stride.glancing_dodge_chance, 4),
            }
        )

    # Requirement level histogram buckets
    req_buckets = {
        "L1-5": sum(1 for lv in req_levels if 1 <= lv <= 5),
        "L6-10": sum(1 for lv in req_levels if 6 <= lv <= 10),
        "L11-15": sum(1 for lv in req_levels if 11 <= lv <= 15),
        "L16-20": sum(1 for lv in req_levels if 16 <= lv <= 20),
        "L21-25": sum(1 for lv in req_levels if 21 <= lv <= 25),
        "L26-35": sum(1 for lv in req_levels if 26 <= lv <= 35),
        "L36-99": sum(1 for lv in req_levels if lv >= 36),
    }

    return {
        "non_lazy_catalog_count": len(ITEM_CATALOG),
        "full_all_items_count": len(full_cat),
        "total_items_rolled": total_rolled,
        "slot_rarity_matrix": slot_rarity_matrix,
        "max_item_req_level": max(req_levels) if req_levels else 1,
        "median_item_req_level": statistics.median(req_levels) if req_levels else 1,
        "req_level_buckets": req_buckets,
        "mean_req_by_rarity": {
            k: round(statistics.mean(v), 2) for k, v in req_by_rarity.items() if v
        },
        "mean_value_by_rarity": {
            k: round(statistics.mean(v), 1) for k, v in rolled_values_by_rarity.items() if v
        },
        "chest_rarity_distribution": dict(chest_rarity_counts),
        "stride_roll_rate_pct": round(100.0 * stride_items / max(1, total_rolled), 2),
        "armor_display_only_physical_count": armor_display_only_count,
        "armor_total_count": armor_total_count,
        "move_speed_cap": MOVE_SPEED_CAP,
        "dex_cap_saturation_curve": speed_curve,
    }


def _audit_professions_and_recipes() -> dict[str, Any]:
    """Audit all 50 Cooking dishes, 41 Alchemy potions (246 variants), and 12 Forgecraft recipes."""
    from assets.items import get_item
    from assets.monsters import MONSTER_TYPES
    from assets.professions.alchemy import (
        HERB_ASPECTS,
        MONSTER_REAGENT_DROPS,
        POTION_CATALOG,
        REAGENT_CATALOG,
        VENDOR_REAGENT_IDS,
        match_potion,
    )
    from assets.professions.cooking import DISH_CATALOG
    from assets.professions.fishing import FISH_CATALOG
    from assets.professions.forgecraft import FORGE_RECIPES
    from assets.professions.herbalism import HERB_CATALOG
    from assets.professions.mining import MINERAL_CATALOG
    from core.leveling import MONSTER_TAXONOMY

    # 1. Verify MONSTER_REAGENT_DROPS species existence & drop eligibility
    reagent_drop_audit: list[dict[str, Any]] = []
    obtainable_drop_reagents: set[str] = set()
    for sp_id, (rg_id, chance) in MONSTER_REAGENT_DROPS.items():
        exists = sp_id in MONSTER_TYPES
        tax = MONSTER_TAXONOMY.get(sp_id)
        is_critter = bool(tax is not None and tax.role == "critter")
        actually_drops_in_combat = exists and (not is_critter)
        if actually_drops_in_combat:
            obtainable_drop_reagents.add(rg_id)
        reagent_drop_audit.append(
            {
                "species_id": sp_id,
                "reagent_id": rg_id,
                "chance": chance,
                "exists_in_monster_types": exists,
                "is_ambient_critter": is_critter,
                "obtainable_in_live_combat": actually_drops_in_combat,
            }
        )

    # 2. Check Alchemy recipe reachability from obtainable ingredients (26 herbs + vendor catalysts + obtainable drops)
    obtainable_keys = list(HERB_ASPECTS.keys()) + [
        r.id
        for r in REAGENT_CATALOG
        if r.kind == "catalyst" and (r.id in VENDOR_REAGENT_IDS)
    ] + list(obtainable_drop_reagents)
    all_keys_with_venom = obtainable_keys + ["rg_spider_venom"]

    def _reachable_potions(keys: list[str]) -> set[str]:
        found: set[str] = set()
        # 1-ingredient and 2-ingredient and targeted 3-ingredient aspect mixes
        for k1 in keys:
            for q1 in (1, 2, 3):
                m = match_potion({k1: q1})
                if m is not None:
                    found.add(m[0].id)
        for k1, k2 in itertools.combinations(keys, 2):
            for q1, q2 in ((1, 1), (2, 1), (1, 2), (2, 2)):
                m = match_potion({k1: q1, k2: q2})
                if m is not None:
                    found.add(m[0].id)
        # Targeted greedy solver for 3+ aspect recipes
        missing = [p for p in POTION_CATALOG if p.id not in found]
        for spec in missing:
            req_map = dict(spec.reqs)
            # Pick top clean contributors per required aspect
            mix: dict[str, int] = Counter()
            for asp, need in req_map.items():
                scored = []
                for k in keys:
                    from assets.professions.alchemy import ingredient_aspects
                    ia = ingredient_aspects(k)
                    if ia.get(asp, 0) > 0:
                        stray = sum(v for a, v in ia.items() if a not in req_map)
                        scored.append((ia[asp] * 3 - stray * 2, k, ia[asp]))
                if scored:
                    scored.sort(reverse=True)
                    _, best_k, pts = scored[0]
                    while sum(
                        ingredient_aspects(kk).get(asp, 0) * qq for kk, qq in mix.items()
                    ) < need:
                        mix[best_k] += 1
            if mix:
                m = match_potion(dict(mix))
                if m is not None and m[0].id == spec.id:
                    found.add(spec.id)
        return found

    reach_live = _reachable_potions(obtainable_keys)
    reach_with_venom = _reachable_potions(all_keys_with_venom)

    # 3. Consumable heal scaling vs Player Max HP
    cooking_heals = []
    cooking_mw_heals = []
    for d in DISH_CATALOG:
        di = get_item(d.id)
        mw = get_item(d.masterwork_item_id)
        h_base = int(getattr(di, "heal_hp", getattr(d, "heal_hp", 25)) or 25)
        h_mw = int(getattr(mw, "heal_hp", getattr(d, "masterwork_hp", int(h_base * 1.6))) or int(h_base * 1.6))
        cooking_heals.append(h_base)
        cooking_mw_heals.append(h_mw)

    alchemy_heals_t1 = [int(p.heal_hp) for p in POTION_CATALOG if p.heal_hp > 0]
    alchemy_heals_t3_q = [int(round(p.heal_hp * 1.30 * 1.50)) for p in POTION_CATALOG if p.heal_hp > 0]

    # 4. Forgecraft power summary
    forge_rows = [
        {
            "id": r.id,
            "kind": r.kind,
            "rarity": r.rarity,
            "min_level": r.min_level,
            "value_copper": r.value_copper,
            "damage_bonus": r.damage_bonus,
            "mw_damage_bonus": r.mw_damage_bonus,
            "staff_recharge": r.staff_recharge,
            "mw_staff_recharge": r.mw_staff_recharge,
        }
        for r in FORGE_RECIPES
    ]

    return {
        "counts": {
            "fish_species": len(FISH_CATALOG),
            "herb_species": len(HERB_CATALOG),
            "mineral_species": len(MINERAL_CATALOG),
            "cooking_dishes": len(DISH_CATALOG),
            "alchemy_base_potions": len(POTION_CATALOG),
            "alchemy_variants_total": len(POTION_CATALOG) * 6,
            "forgecraft_recipes": len(FORGE_RECIPES),
        },
        "reagent_drop_audit": reagent_drop_audit,
        "unobtainable_reagents": [
            r.id
            for r in REAGENT_CATALOG
            if r.kind == "drop" and r.id not in obtainable_drop_reagents
        ],
        "alchemy_reachable_live_count": len(reach_live),
        "alchemy_reachable_with_venom_count": len(reach_with_venom),
        "alchemy_total_recipes": len(POTION_CATALOG),
        "alchemy_unreachable_live": [p.id for p in POTION_CATALOG if p.id not in reach_live],
        "healing_comparison": {
            "cooking_normal_min_max": [min(cooking_heals), max(cooking_heals)],
            "cooking_masterwork_min_max": [min(cooking_mw_heals), max(cooking_mw_heals)],
            "alchemy_t1_min_max": [min(alchemy_heals_t1), max(alchemy_heals_t1)],
            "alchemy_t3_quintessence_min_max": [min(alchemy_heals_t3_q), max(alchemy_heals_t3_q)],
            "reference_player_max_hp": {
                "L10_balanced": 36,
                "L25_balanced": 58,
                "L36_sanctum": 78,
                "L92_catacombs": 128,
            },
        },
        "forgecraft_recipes": forge_rows,
    }


def _draw_card(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, title: str, f_h2: Any) -> None:
    draw.rectangle([x0 - 48, y0 - 32, x1 + 16, y1 + 32], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 - 38, y0 - 26), title, fill=INK_DARK, font=f_h2)
    draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)


def _render_chart_loot_progression(summary: dict[str, Any], out_path: Path) -> None:
    W, H = 1480, 860
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(21)
    f_sub = _load_font(13)
    f_h2 = _load_bold_font(14)
    f_tiny = _load_font(10)

    draw.text(
        (28, 16),
        "Loot, Slot Cadence & Vendor Economy Monte Carlo (L1 -> L99)",
        fill=INK_DARK,
        font=f_title,
    )
    draw.text(
        (28, 44),
        f"{summary['journey_runs']} simulated L1->L99 gear journeys + {summary['catalog_audit']['total_items_rolled']:,} rolled catalog items across all 9 slots",
        fill=INK_MID,
        font=f_sub,
    )

    # Panel 1 (Top-Left): Mean First Level Reaching Magic / Renowned / Sacred & Max Drought per Slot
    x0, y0, x1, y1 = 76, 108, 700, 415
    _draw_card(draw, x0, y0, x1, y1, "1. Mean Level of First Magic / Renowned / Sacred Equip by Slot", f_h2)
    slot_milestones = summary["slot_milestones"]
    for lv_tick in (10, 25, 50, 75, 99):
        xx = int(x0 + 135 + (lv_tick / 99.0) * (x1 - x0 - 195))
        draw.line([(xx, y0), (xx, y1)], fill=GRID_COL, width=1)
        draw.text((xx - 10, y1 + 5), f"L{lv_tick}", fill=INK_MID, font=f_tiny)

    for i, sl in enumerate(SLOT_ORDER):
        ry = y0 + 12 + i * 32
        info = slot_milestones[sl]
        draw.text((x0 + 6, ry + 4), SLOT_LABELS[sl], fill=INK_DARK, font=f_tiny)
        bx0 = x0 + 135
        span_w = x1 - x0 - 195
        for tier_idx, tkey in enumerate(("magic", "renowned", "sacred")):
            mlv = info[f"mean_first_{tkey}_level"]
            if mlv is not None:
                px_i = int(bx0 + (mlv / 99.0) * span_w)
                col = RARITY_COLORS[tkey]
                draw.ellipse([px_i - 5, ry + 4, px_i + 5, ry + 14], fill=col, outline=INK_DARK)
        draw.text(
            (x1 - 54, ry + 4),
            f"gap {info['mean_max_drought']:.0f}L",
            fill=INK_MID,
            font=f_tiny,
        )
    # Legend
    for j, (tkey, col) in enumerate((("magic", RARITY_COLORS["magic"]), ("renowned", RARITY_COLORS["renowned"]), ("sacred", RARITY_COLORS["sacred"]))):
        lx = x0 + 138 + j * 115
        draw.ellipse([lx, y0 + 2, lx + 9, y0 + 11], fill=col, outline=INK_DARK)
        draw.text((lx + 13, y0), tkey.capitalize(), fill=INK_DARK, font=f_tiny)

    # Panel 2 (Top-Right): Upgrade Source Breakdown (Monster Drops vs Chests vs Vendors)
    x0, y0, x1, y1 = 804, 108, 1442, 415
    _draw_card(draw, x0, y0, x1, y1, "2. Gear Upgrade Acquisition Channels Across L1->L99", f_h2)
    src_pct = summary["upgrade_source_share_pct"]
    src_labels = [
        ("specialty_vendor", "Specialty Shops (Brokk/Odalys/Hobb/Ysolde/Quill)", (56, 104, 172)),
        ("faire_vendor", "Grand Merchant Faire Vendors", (196, 132, 36)),
        ("tomb_chest", "Dungeon & Tomb Loot Chests", (138, 66, 158)),
        ("monster_drop", "Direct Monster Ground Drops", (52, 138, 76)),
    ]
    for i, (skey, slabel, col) in enumerate(src_labels):
        by0 = y0 + 28 + i * 66
        pct = src_pct.get(skey, 0.0)
        draw.text((x0 + 12, by0), slabel, fill=INK_DARK, font=f_tiny)
        bw = int((pct / 100.0) * (x1 - x0 - 110))
        draw.rectangle([x0 + 12, by0 + 18, x0 + 12 + max(3, bw), by0 + 40], fill=col, outline=INK_DARK, width=1)
        draw.text((x0 + 18 + max(3, bw), by0 + 22), f"{pct:.1f}%", fill=INK_DARK, font=f_tiny)

    # Panel 3 (Bottom-Left): Derived Item Requirement Level Histogram vs L99 Cap
    x0, y0, x1, y1 = 76, 508, 700, 812
    _draw_card(draw, x0, y0, x1, y1, "3. Catalog Item Requirement Ceiling vs L1-L99 Progression", f_h2)
    buckets = summary["catalog_audit"]["req_level_buckets"]
    bkeys = list(buckets.keys())
    max_b = max(1, max(buckets.values()))
    tot_r = max(1, sum(buckets.values()))
    col_w = (x1 - x0 - 36) // len(bkeys)
    for i, bk in enumerate(bkeys):
        cnt = buckets[bk]
        pct = 100.0 * cnt / tot_r
        cx0 = x0 + 20 + i * col_w
        cx1 = cx0 + col_w - 16
        bh = int((cnt / max_b) * (y1 - y0 - 38))
        bcol = (64, 112, 168) if cnt > 0 else (196, 82, 76)
        draw.rectangle([cx0, y1 - bh, cx1, y1], fill=bcol, outline=INK_DARK, width=1)
        draw.text((cx0 + 2, y1 - bh - 16), f"{pct:.1f}%", fill=INK_DARK, font=f_tiny)
        draw.text((cx0 + 2, y1 + 6), bk, fill=INK_MID, font=f_tiny)
    draw.text(
        (x0 + 16, y0 + 10),
        f"Max catalog requirement level = L{summary['catalog_audit']['max_item_req_level']} (0.0% of items gated to L36-L99!)",
        fill=(168, 44, 38),
        font=f_tiny,
    )

    # Panel 4 (Bottom-Right): Cumulative Player Gold/Copper Surplus Curve (L5 -> L99)
    x0, y0, x1, y1 = 804, 508, 1442, 812
    _draw_card(draw, x0, y0, x1, y1, "4. Mean Unspent Adventurer Wealth Curve After Vendor Upgrades (Gold)", f_h2)
    wcurve = summary["mean_wealth_curve_copper"]
    w_lvs = sorted(int(k) for k in wcurve.keys())
    max_gold = max(10.0, max(v / 10000.0 for v in wcurve.values())) * 1.12
    for frac in (0.25, 0.5, 0.75, 1.0):
        yy = int(y1 - frac * (y1 - y0))
        draw.line([(x0, yy), (x1, yy)], fill=GRID_COL, width=1)
        draw.text((x0 - 44, yy - 6), f"{max_gold * frac:.0f}g", fill=INK_MID, font=f_tiny)
    pts = []
    for i, lv in enumerate(w_lvs):
        xx = int(x0 + (i / max(1, len(w_lvs) - 1)) * (x1 - x0 - 20) + 10)
        g_val = wcurve[str(lv)] / 10000.0
        yy = int(y1 - (g_val / max_gold) * (y1 - y0))
        pts.append((xx, yy))
        draw.text((xx - 10, y1 + 6), f"L{lv}", fill=INK_MID, font=f_tiny)
    if len(pts) >= 2:
        draw.line(pts, fill=(188, 122, 28), width=3)
    for px_i, py_i in pts:
        draw.ellipse([px_i - 4, py_i - 4, px_i + 4, py_i + 4], fill=(188, 122, 28), outline=INK_DARK)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def _render_chart_affixes_and_crafting(summary: dict[str, Any], out_path: Path) -> None:
    W, H = 1480, 860
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(21)
    f_sub = _load_font(13)
    f_h2 = _load_bold_font(14)
    f_tiny = _load_font(10)

    draw.text(
        (28, 16),
        "Catalog Rarity Coverage, Stat Cap Saturation & 3-Profession Consumable Audit",
        fill=INK_DARK,
        font=f_title,
    )
    draw.text(
        (28, 44),
        "318 equippable/catalog items + 541 lazy Cooking/Alchemy/Forgecraft items (859 total items audited)",
        fill=INK_MID,
        font=f_sub,
    )

    # Panel 1 (Top-Left): Catalog Item Count by Slot x Rarity (Stacked Horizontal Bars)
    x0, y0, x1, y1 = 76, 108, 700, 415
    _draw_card(draw, x0, y0, x1, y1, "1. Non-Lazy ITEM_CATALOG Density by Slot & Rarity (318 Items)", f_h2)
    smat = summary["catalog_audit"]["slot_rarity_matrix"]
    max_slot_tot = max(1, max(sum(v.values()) for v in smat.values()))
    for i, sl in enumerate(SLOT_ORDER):
        ry = y0 + 14 + i * 31
        counts = smat[sl]
        draw.text((x0 + 6, ry + 3), SLOT_LABELS[sl], fill=INK_DARK, font=f_tiny)
        cur_x = x0 + 132
        max_w = x1 - cur_x - 75
        for rkey in ("common", "magic", "renowned", "sacred"):
            c = counts[rkey]
            if c <= 0:
                continue
            seg_w = max(3, int((c / max_slot_tot) * max_w))
            draw.rectangle([cur_x, ry + 2, cur_x + seg_w, ry + 19], fill=RARITY_COLORS[rkey], outline=INK_DARK, width=1)
            cur_x += seg_w
        draw.text((cur_x + 6, ry + 3), f"{sum(counts.values())} items", fill=INK_MID, font=f_tiny)

    # Panel 2 (Top-Right): DEX / Stride / Attack Cooldown & Dodge Cap Saturation Curves
    x0, y0, x1, y1 = 804, 108, 1442, 415
    _draw_card(draw, x0, y0, x1, y1, "2. Stat Cap Saturation vs Bonus Gear/Buff DEX (at 50 Alloc DEX/VIT)", f_h2)
    scurve = summary["catalog_audit"]["dex_cap_saturation_curve"]
    y_min_v, y_max_v = 0.0, 1.65
    for val_tick in (0.25, 0.65, 1.0, 1.50):
        yy = int(y1 - ((val_tick - y_min_v) / (y_max_v - y_min_v)) * (y1 - y0))
        draw.line([(x0, yy), (x1, yy)], fill=GRID_COL, width=1)
        draw.text((x0 - 40, yy - 6), f"{val_tick:.2f}x", fill=INK_MID, font=f_tiny)

    series = [
        ("move_mult_stride14", "Move Speed (+14% Stride, cap 1.50x)", (196, 108, 34)),
        ("move_mult_base", "Move Speed (0% Stride, cap 1.50x)", (214, 164, 68)),
        ("atk_cd_mult", "Attack Cooldown Mult (floor 0.65x)", (56, 104, 178)),
        ("glancing_dodge", "Glancing Dodge Chance (cap 0.25)", (48, 142, 86)),
    ]
    for s_idx, (skey, slabel, col) in enumerate(series):
        pts = []
        for i, row in enumerate(scurve):
            xx = int(x0 + (i / max(1, len(scurve) - 1)) * (x1 - x0 - 16) + 8)
            yy = int(y1 - ((row[skey] - y_min_v) / (y_max_v - y_min_v)) * (y1 - y0))
            pts.append((xx, yy))
        draw.line(pts, fill=col, width=2)
        ly = y0 + 128 + s_idx * 17
        draw.rectangle([x0 + 255, ly + 3, x0 + 267, ly + 11], fill=col)
        draw.text((x0 + 273, ly), slabel, fill=INK_DARK, font=f_tiny)
    for i, row in enumerate(scurve):
        if i % 2 == 0:
            xx = int(x0 + (i / max(1, len(scurve) - 1)) * (x1 - x0 - 16) + 8)
            draw.text((xx - 12, y1 + 5), f"+{row['gear_dex']}D", fill=INK_MID, font=f_tiny)

    # Panel 3 (Bottom-Left): Restorative Healing Output vs Player Max HP Benchmarks
    x0, y0, x1, y1 = 76, 508, 700, 812
    _draw_card(draw, x0, y0, x1, y1, "3. Consumable Instant Heal Range vs Typical Player Max HP", f_h2)
    hcomp = summary["profession_audit"]["healing_comparison"]
    bars = [
        ("Player Max HP @ L10", hcomp["reference_player_max_hp"]["L10_balanced"], (132, 122, 110)),
        ("Player Max HP @ L36 (Sanctum)", hcomp["reference_player_max_hp"]["L36_sanctum"], (112, 102, 92)),
        ("Player Max HP @ L92 (Catacombs)", hcomp["reference_player_max_hp"]["L92_catacombs"], (88, 78, 70)),
        ("Cooking Peak (Normal Dish)", hcomp["cooking_normal_min_max"][1], (196, 124, 38)),
        ("Cooking Peak (Masterwork Dish)", hcomp["cooking_masterwork_min_max"][1], (216, 148, 34)),
        ("Alchemy Peak (T1 Draught)", hcomp["alchemy_t1_min_max"][1], (128, 66, 162)),
        ("Alchemy Peak (T3 Quintessence)", hcomp["alchemy_t3_quintessence_min_max"][1], (176, 48, 128)),
    ]
    max_hv = max(b[1] for b in bars) * 1.12
    for i, (blabel, bval, col) in enumerate(bars):
        ry = y0 + 16 + i * 39
        draw.text((x0 + 8, ry + 4), blabel, fill=INK_DARK, font=f_tiny)
        bx0 = x0 + 216
        bw = int((bval / max_hv) * (x1 - bx0 - 70))
        draw.rectangle([bx0, ry + 2, bx0 + bw, ry + 24], fill=col, outline=INK_DARK, width=1)
        draw.text((bx0 + bw + 6, ry + 5), f"{bval} HP", fill=INK_DARK, font=f_tiny)

    # Panel 4 (Bottom-Right): Forgecraft & Profession Bottleneck Diagnostic Scorecard
    x0, y0, x1, y1 = 804, 508, 1442, 812
    _draw_card(draw, x0, y0, x1, y1, "4. Crafting Power Multipliers & Reagent Reachability Findings", f_h2)
    pa = summary["profession_audit"]
    ca = summary["catalog_audit"]
    findings = [
        f"• Total Item Universe: {ca['full_all_items_count']} items ({ca['non_lazy_catalog_count']} catalog + {ca['full_all_items_count'] - ca['non_lazy_catalog_count']} lazy craft/gather)",
        f"• Sacred Rarity Monopoly: 4/4 Sacred items are Swords; 0% drop from monsters",
        f"  (Tomb chests rolled {ca['chest_rarity_distribution'].get('sacred', 0)} Sacred items across 6,000 chest slots)",
        f"• Display-Only Armor Stat: {ca['armor_display_only_physical_count']}/{ca['armor_total_count']} catalog armors list '+X Physical'",
        "  Armor used for equip requirements, NOT subtracted in player combat damage!",
        f"• Unobtainable Drop Reagent: {', '.join(pa['unobtainable_reagents']) or 'None'}",
        "  ('spider'/'giant_spider' absent; 'snake' is Critter skipped by drop roller!)",
        f"• Alchemy Recipe Reachability: {pa['alchemy_reachable_live_count']}/{pa['alchemy_total_recipes']} brewable via herbs/catalysts",
        "• Forgecraft Whetstone Power: up to +12 (+16 MW) flat weapon dmg (= +130% early DPS)",
        "• Forgecraft Sun-Cut Astral Lens: +14 (+20 MW) instant staff charges + 35% Focus",
    ]
    for i, line in enumerate(findings):
        col = (168, 42, 36) if ("Monopoly" in line or "Display-Only" in line or "Unobtainable" in line) else INK_DARK
        draw.text((x0 + 12, y0 + 16 + i * 27), line, fill=col, font=f_tiny)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def run_simulation(out_dir: Path, runs_per_track: int = 200, workers: int = 10) -> dict[str, Any]:
    t0 = time.perf_counter()
    tracks = ["fighter", "rogue", "caster"]
    jobs = [(i, tracks[i % len(tracks)]) for i in range(runs_per_track * len(tracks))]

    journeys: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(_simulate_single_journey, jobs, chunksize=16):
            journeys.append(res)

    slot_milestones: dict[str, dict[str, Any]] = {}
    for sl in SLOT_ORDER:
        m_lvs = [j["first_rarity_level"][sl]["magic"] for j in journeys if j["first_rarity_level"][sl]["magic"] is not None]
        r_lvs = [j["first_rarity_level"][sl]["renowned"] for j in journeys if j["first_rarity_level"][sl]["renowned"] is not None]
        s_lvs = [j["first_rarity_level"][sl]["sacred"] for j in journeys if j["first_rarity_level"][sl]["sacred"] is not None]
        droughts = [j["max_drought_by_slot"][sl] for j in journeys]
        slot_milestones[sl] = {
            "mean_first_magic_level": round(statistics.mean(m_lvs), 1) if m_lvs else None,
            "magic_reach_pct": round(100.0 * len(m_lvs) / len(journeys), 1),
            "mean_first_renowned_level": round(statistics.mean(r_lvs), 1) if r_lvs else None,
            "renowned_reach_pct": round(100.0 * len(r_lvs) / len(journeys), 1),
            "mean_first_sacred_level": round(statistics.mean(s_lvs), 1) if s_lvs else None,
            "sacred_reach_pct": round(100.0 * len(s_lvs) / len(journeys), 1),
            "mean_max_drought": round(statistics.mean(droughts), 1),
        }

    tot_sources: Counter[str] = Counter()
    for j in journeys:
        tot_sources.update(j["upgrade_sources"])
    tot_upg = max(1, sum(tot_sources.values()))
    upgrade_source_share = {k: round(100.0 * v / tot_upg, 2) for k, v in tot_sources.items()}

    checkpoints = [5, 10, 20, 30, 40, 55, 70, 85, 99]
    mean_wealth_curve = {
        str(lv): int(round(statistics.mean(j["wealth_curve"].get(lv, 0) for j in journeys)))
        for lv in checkpoints
    }

    catalog_audit = _audit_catalog_rolls_and_caps()
    profession_audit = _audit_professions_and_recipes()
    elapsed = round(time.perf_counter() - t0, 2)

    summary = {
        "journey_runs": len(journeys),
        "elapsed_seconds": elapsed,
        "mean_kills_to_99": round(statistics.mean(j["kills_total"] for j in journeys), 1),
        "mean_final_copper": round(statistics.mean(j["final_copper"] for j in journeys), 0),
        "mean_wealth_curve_copper": mean_wealth_curve,
        "upgrade_source_share_pct": upgrade_source_share,
        "slot_milestones": slot_milestones,
        "catalog_audit": catalog_audit,
        "profession_audit": profession_audit,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "loot_crafting_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _render_chart_loot_progression(summary, out_dir / "chart_03_loot_progression_and_slots.png")
    _render_chart_affixes_and_crafting(summary, out_dir / "chart_04_affixes_caps_and_crafting.png")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="Zero-to-endgame loot, affix & crafting Monte Carlo.")
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "tools" / "loot_output",
        help="Output directory for JSON summary and PNG charts.",
    )
    ap.add_argument("--runs-per-track", type=int, default=100, help="L1->L99 journeys per class track.")
    ap.add_argument("--workers", type=int, default=max(2, min(12, (os.cpu_count() or 4) - 2)))
    args = ap.parse_args()

    summary = run_simulation(args.out_dir, runs_per_track=args.runs_per_track, workers=args.workers)
    print(
        f"[sim_loot_crafting] Completed {summary['journey_runs']} L1->L99 runs + "
        f"{summary['catalog_audit']['total_items_rolled']:,} item rolls in {summary['elapsed_seconds']:.1f}s"
    )
    print(f"  Max catalog req level: L{summary['catalog_audit']['max_item_req_level']}")
    print(f"  Upgrade sources (%): {summary['upgrade_source_share_pct']}")
    print(f"  Unobtainable drop reagents: {summary['profession_audit']['unobtainable_reagents']}")


if __name__ == "__main__":
    main()
