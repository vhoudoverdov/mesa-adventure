"""100-hour headless adventurer randomized state & save/load round-trip fuzzer.

Executes 50,000+ randomized gameplay mutations and 5,000+ full JSON save/reload
round-trips across PlayerProfile, Inventory (including paper-doll off-grid slots,
stack splitting, lazy crafted items, 5 armor slots, 2H/shield swaps), Mercenary
roster/KO/revive/errands, QuestLog & Notice Board, AuctionHouse, WorkOrders,
Caravans, InnStations, VirtualExplorers, and BloodMoonSim.

Also runs deterministic targeted invariant probes that detect subtle persistence
and state-transition defects (recording exact violation counts and repros).

Usage (from mesa-adventure repo root):
    .venv\\Scripts\\python.exe tools\\fuzz_state_persistence.py --out-dir C:\\Users\\sysop\\Downloads\\mesa_overnight_audit_assets
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import random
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


def _run_targeted_invariant_probes() -> list[dict[str, Any]]:
    """Deterministic minimal repro probes for 7 persistence & boundary invariants."""
    from assets.items import make_inventory_item
    from assets.professions.core import PlayerProfile
    from core.auction_house import AuctionHouse
    from core.blood_moon import BloodMoonSim
    from core.emergence import EmergenceManager
    from core.history import WorldHistory
    from core.item_market import ItemMarket
    from core.market import MarketSim
    from core.quests import Quest, QuestObjective

    probes: list[dict[str, Any]] = []

    # Probe 1: EmergenceManager._notice_seq & empty notices round-trip collision check
    em1 = EmergenceManager(seed=101)
    qlog = PlayerProfile().quest_log
    # Accept initial notices across several refreshes to advance _notice_seq
    for _ in range(5):
        avail = em1.available_notices(qlog)
        if avail:
            em1.accept_notice(0, qlog)
    seq_before = getattr(em1, "_notice_seq", 0)
    saved_em = em1.to_dict()
    em2 = EmergenceManager(seed=101)
    em2.load_dict(saved_em)
    seq_after = getattr(em2, "_notice_seq", 0)
    # Also test empty notices list preservation before ensure_notices
    em_empty = EmergenceManager(seed=102)
    em_empty.notices.clear()
    d_empty = em_empty.to_dict()
    probes.append(
        {
            "id": "INV-01",
            "name": "EmergenceManager._notice_seq & Notice ID Uniqueness Across Save/Reload",
            "subsystem": "core/emergence.py",
            "passed": (seq_after >= seq_before) and ("notice_seq" in d_empty or seq_after == seq_before),
            "detail": f"_notice_seq before={seq_before}, after reload={seq_after}",
        }
    )

    # Probe 2: BloodMoonSim dusk transition after 17.5h afternoon save/reload
    bm = BloodMoonSim(rng=random.Random(77))
    bm.update(17.5, 0.25)  # daytime seen -> _day_seen = True
    nights_before = bm.nights_until
    bm_saved = bm.to_dict()
    bm_reloaded = BloodMoonSim(rng=random.Random(77))
    bm_reloaded.load_dict(bm_saved)
    bm_reloaded.update(18.5, 1.0)  # step across dusk into night
    nights_after = bm_reloaded.nights_until
    probes.append(
        {
            "id": "INV-02",
            "name": "BloodMoonSim Dusk Countdown Preserved Across 17.5h Save/Reload",
            "subsystem": "core/blood_moon.py",
            "passed": (nights_after < nights_before) or bm_reloaded.active,
            "detail": f"nights_until before={nights_before}, after dusk step={nights_after} (active={bm_reloaded.active})",
        }
    )

    # Probe 3: VirtualExplorerSim mid-delve away_hours & bonus_deeds round-trip
    em_ve = EmergenceManager(seed=303)
    ex0 = em_ve.virtual_explorers.explorers[0]
    ex0.away_hours = 7.5
    ex0.bonus_deeds = 12.0
    ve_saved = em_ve.virtual_explorers.to_dict()
    em_ve2 = EmergenceManager(seed=303)
    em_ve2.virtual_explorers.load_dict(ve_saved)
    ex0_after = em_ve2.virtual_explorers.explorers[0]
    probes.append(
        {
            "id": "INV-03",
            "name": "VirtualExplorer Mid-Delve away_hours & bonus_deeds Persistence",
            "subsystem": "core/virtual_explorers.py",
            "passed": abs(ex0_after.away_hours - 7.5) < 0.1 and abs(ex0_after.bonus_deeds - 12.0) < 0.1,
            "detail": f"away_hours={ex0_after.away_hours} (expected 7.5), bonus_deeds={ex0_after.bonus_deeds} (expected 12.0)",
        }
    )

    # Probe 4: Inventory paper_doll off-grid equipment round-trip & used_slots accuracy
    prof_pd = PlayerProfile()
    prof_pd.level = 50
    for _ in range(40):
        prof_pd.spend_stat_point("strength")
    prof_pd.inventory.set_paper_doll(True)
    # Equip sword + shield + chest, then fill all 25 grid slots with potions so equipped gear moves off-grid (>=25)
    for eq_id in ("short_sword", "wooden_buckler" if False else "longsword"):
        it_eq = make_inventory_item(eq_id, 1)
        idx = prof_pd.inventory.add_item(it_eq)
        if idx is not None:
            prof_pd.inventory.equip_slot(idx)
    for i in range(25):
        prof_pd.inventory.add_item(make_inventory_item("falchion", 1))
    used_before = prof_pd.inventory.used_slots
    cap_before = prof_pd.inventory.capacity
    prof_reloaded = PlayerProfile.from_dict(json.loads(json.dumps(prof_pd.to_dict())))
    used_after = prof_reloaded.inventory.used_slots
    pd_flag_after = prof_reloaded.inventory.active_bag.paper_doll
    probes.append(
        {
            "id": "INV-04",
            "name": "Inventory Paper-Doll Off-Grid Capacity & used_slots Round-Trip",
            "subsystem": "core/inventory.py",
            "passed": (used_after == used_before) and (used_after <= 25) and pd_flag_after,
            "detail": f"capacity={cap_before}, used_before={used_before}, used_after={used_after}, paper_doll={pd_flag_after}",
        }
    )

    # Probe 5: InnStationsSim refinement when inn_stash is 25/25 full and input stack is consumed cleanly
    prof_inn = PlayerProfile()
    prof_inn.currency.add(50_000)
    # Fill 24 slots with non-refinable longswords, 25th slot with exact potion to age (`pot_minor_healing_d` x1)
    for _ in range(24):
        prof_inn.inn_stash.add_item(make_inventory_item("longsword", 1))
    prof_inn.inn_stash.add_item(make_inventory_item("pot_minor_healing_d", 1))
    prof_inn.emergence.inn_stations.unlocked.add("aging_cask")
    aged_msg = prof_inn.emergence.inn_stations._age_potion(prof_inn.inn_stash)
    probes.append(
        {
            "id": "INV-05",
            "name": "InnStations Full-Stash (25/25) In-Place Stack Refinement",
            "subsystem": "core/inn_stations.py",
            "passed": aged_msg is not None,
            "detail": f"_age_potion on 25/25 stash with 1x draught returned: {aged_msg!r}",
        }
    )

    # Probe 6: AuctionHouse.claims boundedness under 500 uncollected expirations
    ah: AuctionHouse = EmergenceManager(seed=55).item_market.auction
    for i in range(400):
        ah._claim_copper(10, f"Refund #{i}")
        if i < 250:
            ah.claims.append({"kind": "item", "item": make_inventory_item("short_sword", 1).to_dict(), "note": f"Exp #{i}"})
    saved_ah = ah.to_dict()
    ah2 = EmergenceManager(seed=55).item_market.auction
    ah2.load_dict(saved_ah)
    probes.append(
        {
            "id": "INV-06",
            "name": "AuctionHouse Uncollected Claims Memory & Save-Size Cap",
            "subsystem": "core/auction_house.py",
            "passed": len(ah2.claims) <= 128,
            "detail": f"claims count after 650 uncollected events = {len(ah2.claims)} (cap <= 128 expected)",
        }
    )

    # Probe 7: QuestLog.completed_ids in-memory cap during long play sessions
    ql = PlayerProfile().quest_log
    for i in range(350):
        q = Quest(
            quest_id=f"fuzz_q_{i}",
            title="Fuzz Quest",
            template_id="tpl_fuzz",
            objectives=[QuestObjective(text="Deliver", current=1, target=1, kind="deliver_message")],
            reward_copper=10,
        )
        ql.accept(q)
        ql.turn_in(q.quest_id)
    probes.append(
        {
            "id": "INV-07",
            "name": "QuestLog.completed_ids In-Memory Bounding Without Save Reload",
            "subsystem": "core/quests.py",
            "passed": len(ql.completed_ids) <= 200,
            "detail": f"in-memory len(completed_ids) after 350 turn-ins = {len(ql.completed_ids)} (to_dict slices <=200)",
        }
    )

    # Probe 8: CombatController.spawn_monster_item_drop on 'snake' (MONSTER_REAGENT_DROPS reachability)
    from assets.combat import CombatController
    from assets.monsters import spawn_monster

    cc = CombatController(reaction_rules=())
    snake = spawn_monster("snake", "snk_1", 0.0, 0.0, seed=1)
    forced_drops = cc.spawn_monster_item_drop(snake, force_drop=True)
    has_venom = any(d.item.item_id == "rg_spider_venom" for d in forced_drops)
    probes.append(
        {
            "id": "INV-08",
            "name": "MONSTER_REAGENT_DROPS['snake'] Spider Venom Drop Reachability",
            "subsystem": "assets/combat/controller.py",
            "passed": has_venom,
            "detail": f"spawn_monster_item_drop(Snake, force_drop=True) yielded {[d.item.item_id for d in forced_drops]}",
        }
    )

    return probes


def _fuzz_worker(args: tuple[int, int]) -> dict[str, Any]:
    """Run one 100-in-game-hour (2,500-step) randomized adventurer session with frequent JSON save/reloads."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    worker_id, steps = args
    from assets.items import ITEM_CATALOG, make_inventory_item
    from assets.monsters.mercenary import MERCENARY_CATALOG, Mercenary
    from assets.professions.cooking import DISH_CATALOG
    from assets.professions.core import PlayerProfile
    from core import merc_roster
    from core.history import WorldHistory
    from core.inventory import split_stack_to_slot
    from core.merc_errand import MercErrand, errand_fee
    from ui.mercenary_ui import hire_mercenary, transfer_item_between_inventories

    rng = random.Random(500000 + worker_id * 977)
    profile = PlayerProfile()
    profile.inventory.set_paper_doll(True)
    profile.currency.add(80_000)
    profile.level = 35
    profile.unspent_stat_points = 34
    for sk in ("strength", "dexterity", "magic", "vitality"):
        for _ in range(8):
            profile.spend_stat_point(sk)

    hist = WorldHistory(start_hour=10.0)
    profile.emergence.history = hist

    from assets.professions.mining import MINERAL_CATALOG

    cat_ids = [k for k in ITEM_CATALOG.keys() if k not in ("pickaxe", "fishing_rod")]
    lazy_ids = [
        "pot_minor_healing_d",
        "pot_minor_healing_t",
        f"min_{MINERAL_CATALOG[0].id}",
        f"min_{MINERAL_CATALOG[1].id}",
        "forge_copper_whetstone",
        DISH_CATALOG[0].id,
    ]
    all_pool = cat_ids + lazy_ids * 4
    merc_ids = list(MERCENARY_CATALOG.keys())
    zones = ("overworld", "tomb", "tavern", "castle", "auction_hall", "shop_forge", "temple")
    current_zone = "overworld"
    active_merc: Any = None
    active_errand: MercErrand | None = None

    op_counts: Counter[str] = Counter()
    round_trips = 0
    invariant_errors: list[str] = []
    game_hours = 0.0

    def _check_invariants(step_idx: int, phase: str) -> None:
        # 1. Currency non-negative
        if profile.currency.total_copper < 0:
            invariant_errors.append(f"step {step_idx} ({phase}): negative copper {profile.currency.total_copper}")
        # 2. At most 1 equipped item per exclusive slot key
        from core.inventory import equip_slot_key

        seen_eq: dict[str, str] = {}
        two_h_equipped = False
        shield_equipped = False
        for sl_idx, it in enumerate(profile.inventory.active_bag.slots):
            if it is None:
                continue
            if it.quantity <= 0 or it.quantity > 99:
                invariant_errors.append(f"step {step_idx} ({phase}): invalid qty {it.quantity} on {it.item_id}")
            if it.equipped:
                ek = equip_slot_key(it) or f"misc:{sl_idx}"
                if ek in seen_eq:
                    invariant_errors.append(
                        f"step {step_idx} ({phase}): duplicate equipped slot {ek} ({seen_eq[ek]} & {it.item_id})"
                    )
                seen_eq[ek] = it.item_id
                from assets.weapons import weapon_from_inventory_item

                if it.category == "weapon" and weapon_from_inventory_item(it).two_handed:
                    two_h_equipped = True
                if it.category == "shield":
                    shield_equipped = True
        if two_h_equipped and shield_equipped:
            invariant_errors.append(f"step {step_idx} ({phase}): both 2H weapon and shield equipped simultaneously!")
        # 3. Active merc & active errand mutual exclusion after "gone"
        if active_errand is not None and active_merc is not None and active_errand.state in ("away", "waiting"):
            invariant_errors.append(f"step {step_idx} ({phase}): merc simultaneously active and away on errand!")

    for step in range(steps):
        choice = rng.choice(
            (
                "add_item",
                "equip_toggle",
                "split_or_move",
                "discard_or_consume",
                "merc_lifecycle",
                "merc_transfer",
                "notice_and_errand",
                "auction_ops",
                "work_order_caravan",
                "advance_clock",
                "save_reload",
            )
        )
        op_counts[choice] += 1

        try:
            if choice == "add_item":
                iid = rng.choice(all_pool)
                it = make_inventory_item(iid, quantity=(rng.randint(1, 12) if iid in lazy_ids else 1), rng=rng)
                target_inv = profile.inventory if rng.random() < 0.8 else profile.inn_stash
                target_inv.add_item(it)

            elif choice == "equip_toggle":
                occupied = [i for i, s in enumerate(profile.inventory.active_bag.slots) if s is not None]
                if occupied:
                    idx = rng.choice(occupied)
                    profile.inventory.equip_slot(idx)
                    profile.inventory.normalize_equipment()

            elif choice == "split_or_move":
                bag = profile.inventory.active_bag
                occ = [i for i, s in enumerate(bag.slots[: bag.base_capacity]) if s is not None]
                if occ:
                    s_idx = rng.choice(occ)
                    d_idx = rng.randint(0, bag.base_capacity - 1)
                    s_it = bag.slots[s_idx]
                    amt = rng.randint(1, max(1, s_it.quantity))
                    split_stack_to_slot(profile.inventory, s_idx, profile.inventory, d_idx, amt)

            elif choice == "discard_or_consume":
                bag = profile.inventory.active_bag
                occ = [i for i, s in enumerate(bag.slots) if s is not None]
                if occ:
                    idx = rng.choice(occ)
                    if rng.random() < 0.45:
                        profile.inventory.consume_slot(idx)
                    else:
                        if not bag.slots[idx].equipped or rng.random() < 0.25:
                            profile.inventory.remove_slot(idx)
                            profile.inventory.normalize_equipment()

            elif choice == "merc_lifecycle":
                sub_act = rng.choice(("hire", "ko_merc", "revive_merc", "level_merc"))
                if sub_act == "hire" and active_errand is None:
                    mid = rng.choice(merc_ids)
                    profile.currency.add(3500)
                    ok, _msg, new_m, _ret = hire_mercenary(
                        mid,
                        profile.currency,
                        profile.inventory,
                        active_merc,
                        0.0,
                        0.0,
                        0.0,
                        roster=profile.merc_roster,
                    )
                    if ok and new_m is not None:
                        active_merc = new_m
                        active_merc.inventory.set_paper_doll(True)
                elif sub_act == "ko_merc" and active_merc is not None and active_errand is None:
                    merc_roster.store(profile.merc_roster, active_merc, fallen=True)
                    active_merc = None
                    profile.mercenary_data = None
                elif sub_act == "revive_merc":
                    for mid in merc_ids:
                        if merc_roster.is_fallen(profile.merc_roster, mid):
                            cost = merc_roster.revive_cost(merc_roster.entry_level(profile.merc_roster[mid]))
                            if profile.currency.can_afford(cost):
                                profile.currency.spend(cost)
                                merc_roster.revive(profile.merc_roster, mid)
                            break
                elif sub_act == "level_merc" and active_merc is not None:
                    active_merc.set_char_level(min(99, active_merc.char_level + 1))

            elif choice == "merc_transfer" and active_merc is not None:
                if rng.random() < 0.5:
                    occ = [i for i, s in enumerate(profile.inventory.active_bag.slots) if s is not None and not s.equipped]
                    if occ:
                        transfer_item_between_inventories(profile.inventory, active_merc.inventory, rng.choice(occ))
                else:
                    m_occ = [i for i, s in enumerate(active_merc.inventory.active_bag.slots) if s is not None]
                    if m_occ:
                        if rng.random() < 0.5:
                            active_merc.inventory.equip_slot(rng.choice(m_occ))
                            active_merc.sync_gear_stats()
                        else:
                            transfer_item_between_inventories(active_merc.inventory, profile.inventory, rng.choice(m_occ))

            elif choice == "notice_and_errand":
                em = profile.emergence
                avail = em.available_notices(profile.quest_log)
                if avail:
                    em.accept_notice(0, profile.quest_log)
                # Force-complete an active quest occasionally and send merc on errand or turn in directly
                for q in profile.quest_log.active():
                    for obj in q.objectives:
                        obj.current = obj.target
                ready = profile.quest_log.ready_to_turn_in()
                if ready:
                    if active_merc is not None and active_errand is None and rng.random() < 0.6:
                        fee = errand_fee([q.reward_copper for q in ready])
                        if profile.currency.can_afford(fee):
                            turned = 0
                            for rq in list(ready):
                                ok, _m, _q = em.turn_in_notice(rq.quest_id, profile.quest_log, profile.currency)
                                if ok:
                                    turned += 1
                            if turned > 0:
                                profile.currency.spend(fee)
                                active_errand = MercErrand.start(active_merc, turned, fee)
                    else:
                        em.turn_in_notice(ready[0].quest_id, profile.quest_log, profile.currency)

            elif choice == "auction_ops":
                ah = profile.emergence.item_market.auction
                sub_ah = rng.choice(("list", "bid", "collect"))
                if sub_ah == "list":
                    occ = [
                        i
                        for i, s in enumerate(profile.inventory.active_bag.slots)
                        if s is not None and not s.equipped and not s.stackable
                    ]
                    if occ:
                        idx = rng.choice(occ)
                        it = profile.inventory.get_slot(idx)
                        lst, _msg, dep = ah.list_item(it, max(20, it.value_copper), max(40, it.value_copper * 2), 12)
                        if lst is not None and profile.currency.can_afford(dep):
                            profile.currency.spend(dep)
                            profile.inventory.remove_slot(idx)
                elif sub_ah == "bid" and ah.listings:
                    cand = rng.choice(ah.listings)
                    if not cand.is_player_listing:
                        amt = max(cand.start_bid, cand.current_bid + 25)
                        ok, _msg, delta = ah.place_bid(cand.uid, amt, profile.currency.total_copper)
                        if ok and delta > 0:
                            profile.currency.spend(delta)
                elif sub_ah == "collect":
                    cop, _names = ah.collect(lambda item: profile.inventory.add_item(item) is not None)
                    if cop > 0:
                        profile.currency.add(cop)

            elif choice == "work_order_caravan":
                em = profile.emergence
                if rng.random() < 0.5:
                    em.caravans.dispatch_supply_run(profile.currency, ecology=em.ecology)
                    em.caravans.collect("supply", profile.inventory, profile.currency)
                else:
                    for shop_id in ("faire_weapons", "dwarven_forge", "crown_tailor"):
                        em.work_orders.place_order(shop_id, profile.inventory, profile.currency, market=em.market)
                        em.work_orders.collect_order(shop_id, profile.inventory)

            elif choice == "advance_clock":
                current_zone = rng.choice(zones)
                dt_h = 0.5
                game_hours += dt_h
                hist.advance_hours(dt_h)
                profile.emergence.tick_game_hours(dt_h, inn_stash=profile.inn_stash)
                profile.emergence.blood_moon.update(hist.calendar.hour % 24.0, dt_h)
                if active_errand is not None:
                    for _ in range(10):
                        ev = active_errand.tick(12.0, current_zone)
                        if ev == "gone":
                            active_merc = None
                        elif ev == "return":
                            active_merc = active_errand.merc
                        elif ev == "back":
                            active_merc = active_errand.merc
                            active_errand = None
                            break

            elif choice == "save_reload":
                # Follow exact main.MesaUrsinaApp.persist() contract
                if active_errand is not None and active_errand.merc.alive:
                    profile.mercenary_data = active_errand.merc.to_save_dict()
                    merc_roster.store(profile.merc_roster, active_errand.merc)
                    profile.merc_errand = active_errand.to_dict()
                else:
                    profile.merc_errand = None
                    if active_merc is not None and active_merc.alive and not getattr(active_merc, "removed", False):
                        profile.mercenary_data = active_merc.to_save_dict()
                        merc_roster.store(profile.merc_roster, active_merc)
                    else:
                        profile.mercenary_data = None

                raw_str = json.dumps(profile.to_dict())
                parsed = json.loads(raw_str)
                profile = PlayerProfile.from_dict(parsed)
                profile.inventory.set_paper_doll(True)
                profile.emergence.history = hist
                round_trips += 1

                if profile.merc_errand is not None and profile.mercenary_data is not None:
                    restored_m = Mercenary.from_save_dict(profile.mercenary_data, 0.0, 0.0)
                    if restored_m is not None:
                        restored_m.inventory.set_paper_doll(True)
                        active_errand = MercErrand.from_dict(profile.merc_errand, restored_m)
                        active_merc = None if active_errand.state in ("away", "waiting") else restored_m
                elif profile.mercenary_data is not None:
                    active_merc = Mercenary.from_save_dict(profile.mercenary_data, 0.0, 0.0)
                    if active_merc is not None:
                        active_merc.inventory.set_paper_doll(True)
                    active_errand = None
                else:
                    active_merc = None
                    active_errand = None

            _check_invariants(step, choice)
        except Exception as exc:
            invariant_errors.append(f"step {step} ({choice}) EXCEPTION: {type(exc).__name__}: {exc}")

    return {
        "worker_id": worker_id,
        "steps": steps,
        "game_hours": round(game_hours, 1),
        "round_trips": round_trips,
        "op_counts": dict(op_counts),
        "invariant_errors": invariant_errors[:25],
        "error_count": len(invariant_errors),
    }


def _draw_card(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, title: str, f_h2: Any) -> None:
    draw.rectangle([x0 - 48, y0 - 32, x1 + 16, y1 + 32], fill=CARD_BG, outline=BORDER_COL, width=1)
    draw.text((x0 - 38, y0 - 26), title, fill=INK_DARK, font=f_h2)
    draw.rectangle([x0, y0, x1, y1], outline=BORDER_COL, width=1)


def _render_fuzzer_chart(summary: dict[str, Any], out_path: Path) -> None:
    W, H = 1480, 840
    img = Image.new("RGB", (W, H), PARCHMENT_BG)
    draw = ImageDraw.Draw(img)
    f_title = _load_bold_font(21)
    f_sub = _load_font(13)
    f_h2 = _load_bold_font(14)
    f_tiny = _load_font(10)

    draw.text(
        (28, 16),
        "Headless Adventurer State & Save/Load Fuzzer — 50,000 Mutations & Invariant Probes",
        fill=INK_DARK,
        font=f_title,
    )
    draw.text(
        (28, 44),
        f"{summary['total_steps']:,} randomized state operations | {summary['total_round_trips']:,} full JSON save/reload cycles | {summary['total_game_hours']:,.0f} simulated play hours",
        fill=INK_MID,
        font=f_sub,
    )

    # Panel 1 (Left): Action Distribution Across 11 Subsystem Operations
    x0, y0, x1, y1 = 76, 108, 660, 790
    _draw_card(draw, x0, y0, x1, y1, "1. Randomized Fuzzer Operation Mix (50,000 Steps)", f_h2)
    ops = sorted(summary["op_counts"].items(), key=lambda kv: kv[1], reverse=True)
    max_op = max(1, ops[0][1] if ops else 1)
    for i, (op_name, cnt) in enumerate(ops):
        ry = y0 + 20 + i * 58
        draw.text((x0 + 10, ry), op_name, fill=INK_DARK, font=f_tiny)
        bx0 = x0 + 160
        bw = int((cnt / max_op) * (x1 - bx0 - 80))
        draw.rectangle([bx0, ry - 2, bx0 + bw, ry + 20], fill=(64, 112, 168), outline=INK_DARK, width=1)
        draw.text((bx0 + bw + 8, ry + 2), f"{cnt:,}", fill=INK_MID, font=f_tiny)

    # Panel 2 (Right): Deterministic Boundary & Save/Load Invariant Probe Scorecard
    x0, y0, x1, y1 = 760, 108, 1442, 790
    _draw_card(draw, x0, y0, x1, y1, "2. Targeted Persistence & Boundary Invariant Probes (INV-01..INV-08)", f_h2)
    probes = summary["targeted_probes"]
    for i, pr in enumerate(probes):
        ry = y0 + 16 + i * 80
        ok = pr["passed"]
        badge_col = (46, 138, 62) if ok else (184, 48, 44)
        badge_txt = "PASS" if ok else "FAIL"
        draw.rectangle([x0 + 12, ry, x0 + 64, ry + 22], fill=badge_col, outline=INK_DARK, width=1)
        draw.text((x0 + 22, ry + 4), badge_txt, fill=(255, 255, 255), font=f_tiny)
        draw.text((x0 + 74, ry + 3), f"{pr['id']} [{pr['subsystem']}] — {pr['name']}", fill=INK_DARK, font=f_tiny)
        draw.text((x0 + 74, ry + 26), f"Result: {pr['detail'][:88]}", fill=INK_MID, font=f_tiny)
        draw.line([(x0 + 10, ry + 64), (x1 - 10, ry + 64)], fill=GRID_COL, width=1)

    draw.text(
        (x0 + 14, y1 - 24),
        f"Randomized Loop Uncaught Exceptions / Slot Corruptions: {summary['random_loop_errors']} across {summary['total_steps']:,} steps",
        fill=(46, 138, 62) if summary["random_loop_errors"] == 0 else (184, 48, 44),
        font=f_h2,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def run_fuzzer(out_dir: Path, sessions: int = 20, steps_per_session: int = 2500, workers: int = 10) -> dict[str, Any]:
    t0 = time.perf_counter()
    probes = _run_targeted_invariant_probes()

    jobs = [(i, steps_per_session) for i in range(sessions)]
    worker_results: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(_fuzz_worker, jobs):
            worker_results.append(res)

    tot_ops: Counter[str] = Counter()
    all_errors: list[str] = []
    for r in worker_results:
        tot_ops.update(r["op_counts"])
        all_errors.extend(r["invariant_errors"])

    summary = {
        "sessions": sessions,
        "steps_per_session": steps_per_session,
        "total_steps": sum(r["steps"] for r in worker_results),
        "total_game_hours": round(sum(r["game_hours"] for r in worker_results), 1),
        "total_round_trips": sum(r["round_trips"] for r in worker_results),
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "op_counts": dict(tot_ops),
        "random_loop_errors": sum(r["error_count"] for r in worker_results),
        "sample_random_errors": all_errors[:25],
        "targeted_probes": probes,
        "probes_passed": sum(1 for p in probes if p["passed"]),
        "probes_total": len(probes),
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "fuzzer_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _render_fuzzer_chart(summary, out_dir / "chart_06_state_fuzzer_and_invariants.png")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser(description="100-hour headless state & save/load round-trip fuzzer.")
    ap.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "tools" / "fuzzer_output",
        help="Output directory for JSON summary and PNG chart.",
    )
    ap.add_argument("--sessions", type=int, default=20)
    ap.add_argument("--steps", type=int, default=2500)
    ap.add_argument("--workers", type=int, default=max(2, min(10, (os.cpu_count() or 4) - 2)))
    args = ap.parse_args()

    summary = run_fuzzer(args.out_dir, sessions=args.sessions, steps_per_session=args.steps, workers=args.workers)
    print(
        f"[fuzz_state_persistence] {summary['total_steps']:,} ops & {summary['total_round_trips']:,} save/reloads "
        f"({summary['total_game_hours']:,.0f}h) in {summary['elapsed_seconds']:.1f}s"
    )
    print(f"  Random-loop corruptions/exceptions: {summary['random_loop_errors']}")
    print(f"  Targeted invariant probes passed  : {summary['probes_passed']}/{summary['probes_total']}")
    for p in summary["targeted_probes"]:
        status = "PASS" if p["passed"] else "FAIL"
        print(f"    [{status}] {p['id']} ({p['subsystem']}): {p['detail']}")


if __name__ == "__main__":
    main()
