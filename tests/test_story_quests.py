"""Story quest chain: order, pack-only turn-ins, stash rules and quest item protection."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from assets.items.catalog import ITEM_CATALOG, get_item, make_inventory_item
from assets.items.quest_items import QUEST_ITEM_SPECS, is_quest_item, readable_page
from core import story_quests as sq
from core.auction_house import is_listable
from core.currency import Currency
from core.interactions import resolve_contextual_interaction
from core.inventory import Inventory
from core.quests import QuestLog
from world.overworld_data import WorldData


def _setup() -> tuple[QuestLog, Inventory, Inventory]:
    log, pack, stash = QuestLog(), Inventory(), Inventory()
    log.pack, log.stash = pack, stash
    return log, pack, stash


def _move(src: Inventory, dst: Inventory, item_id: str) -> None:
    for idx, item in enumerate(src.active_bag.slots):
        if item is not None and item.item_id == item_id:
            dst.add_item(src.active_bag.remove(idx))
            return
    raise AssertionError(f"{item_id} not found")


def _to_quest_two() -> tuple[QuestLog, Inventory, Inventory]:
    log, pack, stash = _setup()
    sq.use_site(sq.SATCHEL_SITE, log, pack, stash)
    sq.turn_in("story_01_satchel", log, pack, Currency())
    sq.accept(log, "story_02_room")
    return log, pack, stash


def _skip_to(quest_id: str) -> tuple[QuestLog, Inventory, Inventory]:
    """A journal with everything before `quest_id` done and that quest accepted, holding nothing."""
    log, pack, stash = _setup()
    for spec in sq.STORY_QUESTS:
        if spec.quest_id == quest_id:
            break
        log.completed_counts[spec.quest_id] = 1
    assert sq.accept(log, quest_id)
    return log, pack, stash


def _gain(pack: Inventory, item_id: str, quantity: int = 1) -> None:
    assert pack.add_item(make_inventory_item(item_id, quantity=quantity)) is not None


def _play_through(test: unittest.TestCase) -> tuple[QuestLog, Inventory]:
    """All fifteen quests, taking every item from the source the game offers it from."""
    log, pack, stash = _setup()
    purse = Currency()
    for spec in sq.STORY_QUESTS:
        if spec.giver_npc:
            offer = sq.npc_note(log, pack, stash, spec.giver_npc)
            test.assertEqual((offer.action, offer.quest_id), ("accept", spec.quest_id))
            test.assertTrue(sq.accept(log, spec.quest_id))
        elif spec.quest_id == "story_01_satchel":
            sq.use_site(sq.SATCHEL_SITE, log, pack, stash)
        else:
            _ok, _msg, journal = sq.use_site(sq.JOURNAL_SITE, log, pack, stash)
            test.assertTrue(sq.accept(log, journal.quest_id))
        for site in sq.available_sites(log, pack, stash):
            test.assertTrue(sq.use_site(site, log, pack, stash)[0], (spec.quest_id, site))
        for goal in spec.objectives:
            if goal.item.startswith(("ing_", "hide_")):
                _gain(pack, goal.item, goal.count)
        if spec.trade is not None:
            test.assertEqual(sq.npc_note(log, pack, stash, spec.trade.npc).action, "trade")
            test.assertTrue(sq.trade(spec.quest_id, log, pack, spec.trade.npc)[0])
        for goal in spec.objectives:
            if goal.step:
                test.assertTrue(sq.record_step(log, goal.step)[0], (spec.quest_id, goal.step))
        note = sq.npc_note(log, pack, stash, spec.turn_in_npc)
        test.assertEqual((note.action, note.quest_id), ("turn_in", spec.quest_id), note.body)
        ok, msg, _xp = sq.turn_in(spec.quest_id, log, pack, purse)
        test.assertTrue(ok, msg)
    return log, pack


class TestStoryQuests(unittest.TestCase):
    def test_all_fifteen_quests_play_through(self) -> None:
        log, pack = _play_through(self)
        self.assertEqual(len(sq.STORY_QUESTS), 15)
        self.assertIsNone(sq.next_spec(log))
        self.assertIsNone(sq.active_story(log))
        self.assertTrue(pack.has_item(sq.REWARD_CHARM_ID))
        self.assertFalse(is_quest_item(get_item(sq.REWARD_CHARM_ID)))
        self.assertNotIn(sq.REWARD_CHARM_ID, ITEM_CATALOG)
        held = [i.item_id for bag in pack.bags for i in bag.slots if i is not None and is_quest_item(i)]
        self.assertEqual(held, [], "every quest item is handed over by the end")

    def test_every_offer_states_its_goal(self) -> None:
        for spec in sq.STORY_QUESTS:
            self.assertTrue(spec.summary, spec.quest_id)
            self.assertEqual(sq.offer_note(spec).summary, spec.summary)

    def test_every_objective_has_a_source_and_site(self) -> None:
        granted = {i for s in sq.STORY_QUESTS for i in s.grants}
        granted |= {s.trade.get for s in sq.STORY_QUESTS if s.trade}
        for spec in sq.STORY_QUESTS:
            for goal in spec.objectives:
                if goal.item.startswith("quest_"):
                    self.assertTrue(goal.item in sq.ITEM_SITES or goal.item in granted, goal.item)
                elif goal.item:
                    self.assertIsNotNone(get_item(goal.item), goal.item)
        self.assertEqual(set(sq.ITEM_SITES.values()) | {sq.JOURNAL_SITE}, set(sq.SITES))

    def test_counted_ingredients_accept_shiny_and_take_only_what_is_needed(self) -> None:
        log, pack, stash = _skip_to("story_09_ferry")
        _gain(pack, "ing_redcap_toadstool", 1)
        self.assertFalse(sq.record_step(log, sq.BELL_STEP)[0])
        _gain(pack, "ing_redcap_toadstool_shiny", 4)
        self.assertTrue(sq.record_step(log, sq.BELL_STEP)[0])
        self.assertEqual(sq.npc_note(log, pack, stash, sq.WICK_ID).action, "step")
        self.assertIsNone(sq.npc_note(log, pack, stash, sq.MAREN_ID))
        self.assertTrue(sq.record_step(log, sq.WICK_STEP)[0])
        self.assertTrue(sq.turn_in("story_09_ferry", log, pack, Currency())[0])
        self.assertEqual(log.count_items(pack, "ing_redcap_toadstool"), 2)

    def test_turn_in_wording_depends_on_having_met_the_person(self) -> None:
        def verb(quest_id: str) -> str:
            log, _pack, _stash = _skip_to(quest_id)
            return sq.turn_in_verb(log, log.get(quest_id))

        self.assertEqual(verb("story_02_room"), "Return to")  # Bramwell gave it
        self.assertEqual(verb("story_03_red_sands"), "Seek out")  # Bramwell -> Halvar
        self.assertEqual(verb("story_07_number"), "Return to")  # Astrid again
        self.assertEqual(verb("story_09_ferry"), "Seek out")  # first time to Maren

    def test_chart_room_is_never_the_players_own(self) -> None:
        def room(number: int, occupied: bool, guest: bool = False) -> SimpleNamespace:
            return SimpleNamespace(room_number=number, occupied=occupied, guest_present=guest)

        rooms = [room(101, False), room(102, True, True), room(103, False)]
        self.assertEqual(sq.pick_guest_room(rooms, [], (101, None)).room_number, 103)
        full = [room(101, False), room(102, True, True), room(103, True, False)]
        self.assertEqual(sq.pick_guest_room(full, [], (101, None)).room_number, 103, "the guest who is out")

    def test_trade_needs_the_shelf_mark_in_the_pack(self) -> None:
        log, pack, stash = _skip_to("story_11_shelves")
        _gain(stash, "quest_shelf_mark")
        self.assertIn("stash", sq.npc_note(log, pack, stash, sq.ALDOUS_ID).body)
        self.assertFalse(sq.trade("story_11_shelves", log, pack, sq.ALDOUS_ID)[0])
        _move(stash, pack, "quest_shelf_mark")
        self.assertTrue(sq.trade("story_11_shelves", log, pack, sq.ALDOUS_ID)[0])
        self.assertIsNone(sq.npc_note(log, pack, stash, sq.ALDOUS_ID))

    def test_act_one_from_satchel_to_halvar(self) -> None:
        log, pack, stash = _setup()
        purse = Currency()
        self.assertEqual(sq.available_sites(log, pack, stash), [sq.SATCHEL_SITE])
        ok, _msg, note = sq.use_site(sq.SATCHEL_SITE, log, pack, stash)
        self.assertTrue(ok)
        self.assertEqual(note.title, "Something Left Behind")
        self.assertEqual(sq.available_sites(log, pack, stash), [])
        self.assertIsNone(sq.npc_note(log, pack, stash, sq.HALVAR_ID))
        self.assertEqual(sq.npc_note(log, pack, stash, sq.INNKEEPER_ID).action, "turn_in")

        ok, _msg, xp = sq.turn_in("story_01_satchel", log, pack, purse)
        self.assertTrue(ok)
        self.assertGreater(xp, 0)
        self.assertGreater(purse.total_copper, 0)
        self.assertFalse(pack.has_item("quest_satchel"))
        self.assertTrue(pack.has_item("quest_sealed_letter"))

        offer = sq.npc_note(log, pack, stash, sq.INNKEEPER_ID)
        self.assertEqual((offer.action, offer.quest_id), ("accept", "story_02_room"))
        self.assertTrue(sq.accept(log, offer.quest_id))
        sq.use_site(sq.CHART_EAST_SITE, log, pack, stash)
        self.assertTrue(sq.turn_in("story_02_room", log, pack, purse)[0])
        self.assertTrue(pack.has_item("quest_chart_east"), "the chart is kept")

        self.assertEqual(sq.available_sites(log, pack, stash), [sq.JOURNAL_SITE])
        _ok, _msg, journal = sq.use_site(sq.JOURNAL_SITE, log, pack, stash)
        self.assertTrue(sq.accept(log, journal.quest_id))
        self.assertEqual(sq.available_sites(log, pack, stash), [sq.CHART_WEST_SITE])
        sq.use_site(sq.CHART_WEST_SITE, log, pack, stash)
        self.assertTrue(sq.turn_in("story_03_red_sands", log, pack, purse)[0])
        self.assertTrue(pack.has_item("quest_chart_west"))
        self.assertEqual(sq.next_spec(log).quest_id, "story_04_climb")
        self.assertEqual(sq.available_sites(log, pack, stash), [])

    def test_stashed_items_do_not_count_and_do_not_respawn(self) -> None:
        log, pack, stash = _to_quest_two()
        sq.use_site(sq.CHART_EAST_SITE, log, pack, stash)
        _move(pack, stash, "quest_chart_east")
        self.assertEqual(sq.available_sites(log, pack, stash), [])
        self.assertFalse(sq.turn_in("story_02_room", log, pack, Currency())[0])
        note = sq.npc_note(log, pack, stash, sq.INNKEEPER_ID)
        self.assertEqual(note.action, "")
        self.assertIn("stash", note.body)
        self.assertIn("(stashed)", sq.active_story(log).objectives[0].text)
        _move(stash, pack, "quest_chart_east")
        self.assertTrue(sq.turn_in("story_02_room", log, pack, Currency())[0])

    def test_full_pack_leaves_the_pickup(self) -> None:
        log, pack, stash = _setup()
        while pack.add_item(make_inventory_item("short_sword")) is not None:
            pass
        ok, msg, _note = sq.use_site(sq.SATCHEL_SITE, log, pack, stash)
        self.assertFalse(ok)
        self.assertIn("full", msg)
        self.assertEqual(sq.available_sites(log, pack, stash), [sq.SATCHEL_SITE])
        self.assertIsNone(sq.active_story(log))

    def test_progress_survives_a_save_and_load(self) -> None:
        log, pack, stash = _to_quest_two()
        loaded = QuestLog.from_dict(log.to_dict())
        loaded.pack, loaded.stash = pack, stash
        quest = sq.active_story(loaded)
        self.assertEqual((quest.quest_id, quest.term), ("story_02_room", "story"))
        self.assertEqual(sq.available_sites(loaded, pack, stash), [sq.CHART_EAST_SITE])
        sq.use_site(sq.CHART_EAST_SITE, loaded, pack, stash)
        self.assertTrue(sq.turn_in("story_02_room", loaded, pack, Currency())[0])

    def test_quest_items_are_lazy_and_cannot_be_sold_or_listed(self) -> None:
        for spec in QUEST_ITEM_SPECS:
            self.assertNotIn(spec.id, ITEM_CATALOG)
            item = get_item(spec.id).to_inventory_item()
            self.assertTrue(is_quest_item(item))
            self.assertEqual((item.value_copper, item.sockets), (0, 0))
            self.assertFalse(is_listable(item))

    def test_story_site_is_offered_on_f(self) -> None:
        site = (sq.SATCHEL_SITE, -9.0, 0.0, 127.0, "label")
        ix = resolve_contextual_interaction(
            zone="overworld", px=-9.0, py=0.0, pz=127.0, facing_deg=0.0, world_data=WorldData(), story_sites=(site,),
        )
        self.assertEqual((ix.kind, ix.target), ("story_site", sq.SATCHEL_SITE))

    def test_notes_and_letters_are_readable(self) -> None:
        for item_id in ("quest_sealed_letter", "quest_chart_east", "quest_chart_west",
                        "quest_bone_page", "quest_shelf_mark", "quest_unopened_copy"):
            title, page = readable_page(item_id)
            self.assertEqual(title, get_item(item_id).name)
            self.assertTrue(page)
            self.assertEqual(get_item(item_id).stats.get("Read"), "Right-click")
        self.assertIsNone(readable_page("quest_cold_heart"))
        self.assertNotIn("Read", get_item("quest_cold_heart").stats)


if __name__ == "__main__":
    unittest.main()
