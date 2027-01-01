"""Unit tests for cozy daily chores, beachcombing, mailboxes, festival rituals, and Realm Almanac."""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from assets.items import get_item, make_inventory_item
from assets.items.cooking_items import add_ingredient_to_inventory
from assets.professions.core import PlayerProfile
from assets.professions.herbalism import HERB_CATALOG
from core.currency import Currency
from core.daily_forage import DailyForageSim, active_spots_for_day
from core.emergence import EmergenceManager
from core.festivals import FestivalSim
from core.fish_pond import FishPond, feedable_items
from core.garden_plot import COMPOST_POS, GROW_HOURS, WATER_HOURS_BONUS, GardenPlot, compostable_items
from core.interactions import resolve_contextual_interaction
from core.inventory import Inventory
from core.mailbox import (
    COMMON_HERB_FLOWER_GIFTS,
    DEED_FAR_SHORE_MIN_DAYS,
    DEED_MAIL_COOLDOWN_DAYS,
    DEED_MAX_AGE_DAYS,
    DEED_MIN_AGE_DAYS,
    MAILBOX_BY_ID,
    MAILBOX_SITES,
    RUMOR_MIN_AGE_HOURS,
    MailboxSim,
    _pick_aged_rumor,
    all_mail_gift_ids,
    nearest_mailbox,
)
from core.player_effects import PlayerEffectManager
from ui.almanac_ui import build_almanac_view, progress_bar_str
from world.farshore_data import SPLIT_X
from world.overworld_data import WorldData

COMMON_HERB = next(h for h in HERB_CATALOG if h.rarity == "common")
BLOOM_HERB = next(h for h in HERB_CATALOG if h.rarity == "common" and h.shape == "bloom")


class TestGardenAndPondChores(unittest.TestCase):
    def test_garden_watering_rain_and_compost(self) -> None:
        plot = GardenPlot()
        plot.agree(0.0)
        pack = Inventory()
        add_ingredient_to_inventory(pack, BLOOM_HERB.id, 4)
        pack.add_item(make_inventory_item("rg_murky_sludge", quantity=1))

        # Compost murky sludge + common herbs
        self.assertGreaterEqual(len(compostable_items(pack)), 2)
        ok, _ = plot.add_compost("rg_murky_sludge", pack)
        self.assertTrue(ok)
        self.assertEqual(plot.compost_charges, 1)

        # Planting consumes compost charge -> faster growth
        ok, msg = plot.plant(0, BLOOM_HERB.id, pack, 20.0)
        self.assertTrue(ok, msg)
        self.assertTrue(plot.beds[0].composted)
        self.assertEqual(plot.compost_charges, 0)
        self.assertTrue(plot.has_blooming_crop(20.0))

        before_left = plot.beds[0].hours_left(20.0)
        ok, _ = plot.water(0, 20.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(plot.beds[0].hours_left(20.0), before_left - WATER_HOURS_BONUS, places=2)
        # Cannot water twice on same calendar day
        self.assertFalse(plot.water(0, 22.0)[0])
        # Rain on the next day auto-waters while still growing
        self.assertTrue(plot.apply_rain(25.0, 0.50))
        self.assertTrue(plot.beds[0].watered_today(25.0))

        # Round-trip save/load
        loaded = GardenPlot()
        loaded.load_dict(plot.to_dict())
        self.assertEqual(loaded.to_dict(), plot.to_dict())

    def test_pond_daily_feeding(self) -> None:
        pond = FishPond()
        pond.agree(0.0)
        pack = Inventory()
        add_ingredient_to_inventory(pack, "mesa_sunfish", 1)
        add_ingredient_to_inventory(pack, "copper_catfish", 1)
        add_ingredient_to_inventory(pack, COMMON_HERB.id, 3)

        ok, _ = pond.stock(["mesa_sunfish", "copper_catfish"], pack, 3, 0.0)
        self.assertTrue(ok)
        self.assertTrue(pond.can_feed(1.0))
        self.assertTrue(feedable_items(pack))

        before_sizes = [row[1] for row in pond.batch]
        ok, msg = pond.feed(f"ing_{COMMON_HERB.id}", pack, 1.0)
        self.assertTrue(ok, msg)
        self.assertEqual(pond.feed_count, 1)
        self.assertFalse(pond.can_feed(5.0))  # same day
        self.assertTrue(pond.can_feed(26.0))  # next day
        after_sizes = [row[1] for row in pond.batch]
        self.assertGreaterEqual(sum(after_sizes), sum(before_sizes))

        loaded = FishPond()
        loaded.load_dict(pond.to_dict())
        self.assertEqual(loaded.to_dict(), pond.to_dict())

    def test_apiary_bloom_boost(self) -> None:
        em = EmergenceManager(seed=101)
        em.inn_stations.unlocked.add("apiary_hive")
        stash = Inventory()
        # 28h with 1.30x bloom boost = 36.4h >= 36.0h -> produces 1 honeycomb
        notices = em.inn_stations.tick_hours(28.0, stash, bloom_boost=True)
        self.assertEqual(len(notices), 1)
        self.assertIn("rg_honeycomb", [it.item_id for it in stash.active_bag.slots if it is not None])


class TestDailyForageAndMailbox(unittest.TestCase):
    def test_beachcombing_flats_tide_and_rain_forage(self) -> None:
        sim = DailyForageSim()
        # High tide, dry weather -> only 4 Coral Cove spots
        spots_dry = active_spots_for_day(5, rain_soak={}, tide_level=0.0)
        self.assertEqual(len(spots_dry), 4)

        # Low tide + valley rain -> 4 cove + 3 flats + 3 valley = 10 spots
        spots_full = active_spots_for_day(5, rain_soak={"valley": 0.5}, tide_level=-0.9)
        self.assertEqual(len(spots_full), 10)

        profile = PlayerProfile()
        ok, msg, _letter = sim.collect(spots_full[0], profile.inventory, profile.currency, profile)
        self.assertTrue(ok, msg)
        self.assertFalse(sim.collect(spots_full[0], profile.inventory, profile.currency, profile)[0])

        # Advancing day resets collected set
        sim.sync_day(6)
        self.assertEqual(len(sim.collected), 0)

        blob = sim.to_dict()
        sim2 = DailyForageSim()
        sim2.load_dict(blob)
        self.assertEqual(sim2.to_dict(), blob)

    def test_multi_location_mailboxes(self) -> None:
        # Must include Pinecrest, Crownwatch, Faire, and Far Shore Hearthwind
        self.assertEqual(set(MAILBOX_BY_ID.keys()), {"pinecrest", "crownwatch", "faire", "hearthwind"})
        self.assertGreater(MAILBOX_BY_ID["hearthwind"].x, SPLIT_X)
        self.assertIsNotNone(nearest_mailbox(MAILBOX_BY_ID["pinecrest"].x, MAILBOX_BY_ID["pinecrest"].z))
        self.assertIsNotNone(nearest_mailbox(MAILBOX_BY_ID["crownwatch"].x, MAILBOX_BY_ID["crownwatch"].z))

        mb = MailboxSim()
        cal = SimpleNamespace(year=0, day=0, season="spring")
        mb.tick_hours(1.0, calendar=cal)
        self.assertEqual(mb.unread_count, 1)

        pack, cur = Inventory(), Currency(0)
        lid = mb.letters[0].letter_id
        # Read-only from Almanac does NOT claim gift
        letter, note = mb.open_letter(lid, pack, cur, allow_claim=False)
        self.assertIsNotNone(letter)
        self.assertEqual(note, "")
        self.assertEqual(cur.total_copper, 0)
        self.assertFalse(letter.claimed)

        # Opening at a physical mailbox claims the gift
        letter, note = mb.open_letter(lid, pack, cur, allow_claim=True)
        self.assertTrue(letter.claimed)
        self.assertGreater(cur.total_copper, 0)

        mb2 = MailboxSim()
        mb2.load_dict(mb.to_dict())
        self.assertEqual(mb2.to_dict(), mb.to_dict())

    def test_send_player_mail_to_virtual_explorers_and_replies(self) -> None:
        em = EmergenceManager(seed=42)
        ve = em.virtual_explorers
        self.assertEqual(len(ve.explorers), 300)
        mb = em.mailbox
        cur = Currency(500)
        cal = SimpleNamespace(year=0, day=1, season="spring", total_hours=24.0)

        # Unknown handle is refused without spending copper
        ok, msg = mb.send_player_mail("totally_fake_handle_999", "hi!", virtual_explorers=ve, currency=cur, calendar=cal)
        self.assertFalse(ok)
        self.assertEqual(cur.total_copper, 500)

        # Valid virtual explorer handle (case-insensitive) succeeds and charges 5c postage
        sample_handle = ve.explorers[0].handle
        ok, msg = mb.send_player_mail(sample_handle.upper(), "Good luck fishing!", virtual_explorers=ve, currency=cur, calendar=cal)
        self.assertTrue(ok, msg)
        self.assertEqual(cur.total_copper, 495)
        self.assertEqual(mb.total_sent, 1)

        # Same handle within 24h cooldown is refused
        self.assertFalse(mb.send_player_mail(sample_handle, "again?", virtual_explorers=ve, currency=cur, calendar=cal)[0])

        # Mail several distinct virtual explorers until at least one schedules a reply (65% chance each)
        for ex in ve.explorers[1:12]:
            mb.send_player_mail(ex.handle, "Hello from Pinecrest!", virtual_explorers=ve, currency=cur, calendar=cal)
            if mb.pending_replies:
                break
        self.assertGreater(len(mb.pending_replies), 0)

        # Roundtrip persistence keeps pending replies & cooldowns
        mb_copy = MailboxSim()
        mb_copy.load_dict(mb.to_dict())
        self.assertEqual(len(mb_copy.pending_replies), len(mb.pending_replies))

        # Advancing calendar past deliver_at_hour delivers the reply into the inbox
        due_h = max(r.deliver_at_hour for r in mb_copy.pending_replies) + 1.0
        cal_later = SimpleNamespace(year=0, day=int(due_h // 24), season="spring", total_hours=due_h)
        before_count = len(mb_copy.letters)
        mb_copy.tick_hours(2.0, calendar=cal_later)
        self.assertEqual(len(mb_copy.pending_replies), 0)
        self.assertGreater(len(mb_copy.letters), before_count)
        self.assertTrue(any(m.subject.startswith("Reply from ") for m in mb_copy.letters))

    def test_all_mail_gift_items_resolve_and_include_common_herbs(self) -> None:
        gift_ids = all_mail_gift_ids()
        self.assertGreaterEqual(len(gift_ids), 15)
        for gid in gift_ids:
            self.assertIsNotNone(get_item(gid), f"Mailbox references unknown item id: {gid}")
        # Common herbs & flowers must be present and claimable into an inventory
        pack, cur = Inventory(), Currency(0)
        mb = MailboxSim()
        letter = mb.send_letter("Lyra", "Pressed Bloom", "Here is a flower.", day=1, gift_item_id=COMMON_HERB_FLOWER_GIFTS[0], gift_qty=2)
        opened, note = mb.open_letter(letter.letter_id, pack, cur, allow_claim=True)
        self.assertIsNotNone(opened)
        self.assertTrue(opened.claimed)
        self.assertIn("Claimed 2x", note)

    def test_delayed_emergent_deed_mail_and_cooldowns(self) -> None:
        mb = MailboxSim()
        # Day 0 init
        mb.tick_hours(1.0, calendar=SimpleNamespace(year=0, day=0, season="spring", total_hours=12.0))
        # Mark welcome letter read so unread cap doesn't block delivery
        mb.letters[0].read = True

        # Record a mainland deed on Day 1 (hour 30.0)
        deed = mb.note_player_deed("world_boss", "Ogre Warlord", "mesa", day=1, hour=30.0)
        self.assertIsNotNone(deed)

        # Same day and next day (< DEED_MIN_AGE_DAYS / < DEED_MIN_AGE_HOURS): MUST NOT be eligible yet
        self.assertEqual(mb._eligible_deeds(1, 36.0), [])
        self.assertEqual(mb._eligible_deeds(2, 54.0), [])
        self.assertEqual(mb._eligible_deeds(3, 60.0), [])  # 30h elapsed < 36h minimum

        # After 2+ days and 36+ hours, it becomes eligible
        self.assertEqual(len(mb._eligible_deeds(3, 72.0)), 1)

        # Far Shore deeds require even longer sea-mail lag
        fs_deed = mb.note_player_deed("far_shore", "Wyrmfall Strand", "farshore", day=1, hour=30.0)
        self.assertIsNotNone(fs_deed)
        elig_day3 = mb._eligible_deeds(3, 72.0)
        self.assertNotIn(fs_deed, elig_day3)
        elig_day4 = mb._eligible_deeds(1 + DEED_FAR_SHORE_MIN_DAYS, 96.0)
        self.assertIn(fs_deed, elig_day4)

        # Simulate 45 days with periodic deeds; verify deed mail arrives sometimes, respects cooldown, and never same-day
        mb2 = MailboxSim()
        em = EmergenceManager(seed=7)
        mb2.tick_hours(1.0, calendar=SimpleNamespace(year=0, day=0, season="spring", total_hours=10.0), emergence=em)
        mb2.letters[0].read = True

        deed_days_sent: list[int] = []
        seen_senders: set[str] = set()
        seen_item_gifts: set[str] = set()
        saw_copper_gift = False
        saw_giftless = False

        for d in range(1, 60):
            if d in (2, 12, 22, 32, 42):
                mb2.note_player_deed("fort_reclaim", f"Outpost #{d}", "mesa", day=d, hour=d * 24.0 + 6.0)
            prev_len = len(mb2.letters)
            cal_d = SimpleNamespace(year=0, day=d, season="spring" if d < 25 else "summer", total_hours=d * 24.0 + 18.0)
            mb2.tick_hours(1.0, calendar=cal_d, emergence=em)
            if len(mb2.letters) > prev_len:
                newest = mb2.letters[0]
                newest.read = True
                seen_senders.add(newest.sender)
                if newest.gift_item_id:
                    seen_item_gifts.add(newest.gift_item_id)
                elif newest.gift_copper > 0:
                    saw_copper_gift = True
                else:
                    saw_giftless = True
                if "Outpost #" in newest.subject or "Outpost #" in newest.body:
                    # Must never arrive on the same day or next day
                    num = int(newest.body.split("Outpost #")[1].split()[0].rstrip("!.,"))
                    self.assertGreaterEqual(d - num, DEED_MIN_AGE_DAYS)
                    deed_days_sent.append(d)

        # At least one deed-reflective letter arrived, and consecutive ones respect the cooldown
        self.assertGreaterEqual(len(deed_days_sent), 1)
        for a, b in zip(deed_days_sent, deed_days_sent[1:]):
            self.assertGreaterEqual(b - a, DEED_MAIL_COOLDOWN_DAYS)
        # Variety across senders and gift types
        self.assertGreaterEqual(len(seen_senders), 5)
        self.assertGreaterEqual(len(seen_item_gifts), 3)
        self.assertTrue(saw_copper_gift)
        self.assertTrue(saw_giftless)

        # Stale deeds older than DEED_MAX_AGE_DAYS are pruned
        mb2.note_player_deed("big_fish", "Old Trout", "valley", day=1, hour=24.0)
        self.assertEqual(
            [x for x in mb2._eligible_deeds(1 + DEED_MAX_AGE_DAYS + 1, (DEED_MAX_AGE_DAYS + 5) * 24.0) if x.subject == "Old Trout"],
            [],
        )

        # Persistence round-trip keeps recent_deeds, last_deed_mail_day, and recent_note_ids
        blob = mb2.to_dict()
        mb3 = MailboxSim()
        mb3.load_dict(blob)
        self.assertEqual(mb3.to_dict(), blob)

    def test_aged_rumors_filter_out_same_day_news(self) -> None:
        em = EmergenceManager(seed=11)
        em.rumors.post("Caravan reached Pinecrest safely", origin_biome="valley")
        # Brand new rumor (age 0h, 0 hops) is NOT picked for mail
        self.assertIsNone(_pick_aged_rumor(em, 123))
        # After 24+ hours of rumor travel, it becomes eligible
        em.rumors.tick_hours(RUMOR_MIN_AGE_HOURS + 2.0)
        picked = _pick_aged_rumor(em, 123)
        self.assertIsNotNone(picked)
        self.assertIn("caravan reached Pinecrest safely", picked)


class TestFestivalRitualsAndAlmanac(unittest.TestCase):
    def test_all_four_seasonal_rituals(self) -> None:
        fest = FestivalSim()
        pack, cur, fx = Inventory(), Currency(0), PlayerEffectManager()
        add_ingredient_to_inventory(pack, COMMON_HERB.id, 4)
        pack.add_item(make_inventory_item("wood_pine", quantity=1))

        # 1. Spring Planting Faire
        fest.active_festival_id = "spring_planting"
        ok, msg, _ = fest.perform_ritual(0, pack, cur, player_effects=fx)
        self.assertTrue(ok, msg)
        self.assertTrue(fest.festival_seed_ready)
        self.assertFalse(fest.perform_ritual(0, pack, cur, player_effects=fx)[0])  # once per year

        # 2. Midsummer Angler's Moot
        fest.active_festival_id = "midsummer_anglers"
        self.assertFalse(fest.perform_ritual(0, pack, cur)[0])  # no catch yet
        self.assertTrue(fest.record_midsummer_catch("Canyon Sunfish", 42.5, 0))
        ok, msg, _ = fest.perform_ritual(0, pack, cur)
        self.assertTrue(ok, msg)
        self.assertGreater(cur.total_copper, 0)

        # 3. Autumn Harvest Faire
        fest.active_festival_id = "autumn_harvest"
        ok, msg, _ = fest.perform_ritual(0, pack, cur, player_effects=fx)
        self.assertTrue(ok, msg)
        self.assertIn("festival_autumn_feast", fx.active)

        # 4. Midwinter Hearth Night
        fest.active_festival_id = "midwinter_hearth"
        ok, msg, _ = fest.perform_ritual(0, pack, cur, player_effects=fx)
        self.assertTrue(ok, msg)
        self.assertIn("festival_midwinter_hearth", fx.active)

        fest2 = FestivalSim()
        fest2.load_dict(fest.to_dict())
        self.assertEqual(fest2.to_dict(), fest.to_dict())

    def test_almanac_view_and_interactions(self) -> None:
        profile = PlayerProfile()
        cal = SimpleNamespace(year=0, day=10, hour=11.5, season="spring", total_hours=251.5)
        profile.emergence.mailbox.tick_hours(1.0, calendar=cal)
        view = build_almanac_view(profile=profile, calendar=cal, biome_id="valley", tide_level=-0.9, tide_phase="low")
        self.assertEqual(set(view["tabs"].keys()), {"season", "homestead", "daily", "jobs"})
        self.assertTrue(all(len(rows) > 0 for rows in view["tabs"].values()))
        self.assertEqual(progress_bar_str(0.5, 10), "[#####.....] 50%")

        # Contextual interactions for compost bin & mailbox
        world = WorldData()
        profile.garden.agree(0.0)
        ix_c = resolve_contextual_interaction(
            zone="overworld", px=COMPOST_POS[0], py=0.0, pz=COMPOST_POS[1], facing_deg=0.0,
            world_data=world, garden=profile.garden, include_professions=False,
        )
        self.assertIsNotNone(ix_c)
        self.assertEqual(ix_c.kind, "compost_bin")

        mb_site = MAILBOX_SITES[0]
        ix_m = resolve_contextual_interaction(
            zone="overworld", px=mb_site.x, py=0.0, pz=mb_site.z, facing_deg=0.0,
            world_data=world, mailbox=profile.emergence.mailbox, include_professions=False,
        )
        self.assertIsNotNone(ix_m)
        self.assertEqual(ix_m.kind, "mailbox")
        self.assertIn("new!", ix_m.label)


if __name__ == "__main__":
    unittest.main()
