"""The Host's fleets: planning, sailing, landing, interception, captured orders and saves (`core/host_war.py`)."""
from __future__ import annotations

import json
import unittest

from core import host_war as hw
from core.frontier_outposts import FrontierOutpostsSim
from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, OUTPOST_SITES

SID = "fen_causeway"


def _sim(friendly: tuple[str, ...] = (SID,), *, tier: int = 3) -> FrontierOutpostsSim:
    fo = FrontierOutpostsSim(seed=7)
    for s in OUTPOST_SITES:
        st = fo.states[s.site_id]
        st.skirmish, st.skirmish_cooldown_h = None, 0.0
        if s.site_id in friendly:
            st.stage, st.tier, st.control, st.build_hours = "waystation", tier, 70.0, 200.0
        else:
            st.stage, st.tier, st.control = "raider_camp", 2, -70.0
    return fo


def _sailing(**kw) -> FrontierOutpostsSim:
    fo = _sim(**kw)
    fo.next_flashpoint_h = 9.0
    fo.host.launch(SID, 9.0)
    return fo


class TestHostWar(unittest.TestCase):
    def test_raid_on_a_friendly_fort_sails_lands_and_strikes_its_target(self) -> None:
        fo = _sim(tuple(s.site_id for s in OUTPOST_SITES))
        fo.next_flashpoint_h = 11.0
        lines: list[str] = []
        hours = 0
        while not fo.active_skirmish_sites():
            lines += [line for _b, line, _i in fo.tick_hours(1.0)]
            hours += 1
            self.assertLess(hours, 20)
            if fo.host.fleet is not None:
                target = fo.host.fleet.target
                self.assertEqual(fo.raid_forecast()[0], target)
        self.assertEqual([s.site_id for s, _st in fo.active_skirmish_sites()], [target])
        self.assertAlmostEqual(hours, 11, delta=2)                 # the fleet keeps the old raid rhythm
        sk = fo.states[target].skirmish
        self.assertTrue(sk.by_sea)
        self.assertEqual(sk.strength, 1.0)
        self.assertIsNone(fo.host.fleet)
        text = " ".join(lines)
        self.assertIn("Black sails", text)
        self.assertIn("come ashore", text)

    def test_explorer_push_needs_no_ships_and_stays_a_push(self) -> None:
        fo = _sim(())
        fo.next_flashpoint_h = 9.0
        fo.tick_hours(1.0)
        self.assertTrue(fo.host.push_planned)
        self.assertIsNone(fo.host.fleet)
        self.assertIsNone(fo.raid_forecast())
        for s in OUTPOST_SITES[:5]:
            fo.states[s.site_id].stage = "waystation"
        fo.tick_hours(8.0)
        active = fo.active_skirmish_sites()
        self.assertEqual([st.skirmish.kind for _s, st in active], ["explorer_push"])
        self.assertFalse(fo.host.push_planned)

    def test_two_waves_turn_a_force_back(self) -> None:
        fo = _sailing()
        f = fo.host.fleet
        self.assertEqual(fo.beat_host_wave(), [])                  # nobody to fight at sea
        while f.at_sea:
            fo.tick_hours(1.0)
        self.assertTrue(f.can_intercept)
        contrib, serial = fo.states[SID].player_contrib, fo.flashpoint_serial
        self.assertEqual(len(fo.beat_host_wave()), 2)              # the news and the captured orders
        self.assertAlmostEqual(f.strength, 0.75)
        self.assertFalse(f.can_intercept)                          # regrouping
        fo.tick_hours(1.0)
        self.assertTrue(f.can_intercept)
        fo.beat_host_wave()
        self.assertIsNone(fo.host.fleet)
        self.assertEqual((fo.host.turned, fo.flashpoint_serial), (1, serial + 1))
        self.assertGreater(fo.states[SID].player_contrib, contrib)
        self.assertGreaterEqual(fo.next_flashpoint_h, 10.0)

    def test_grand_siege_army_arrives_weaker_but_arrives(self) -> None:
        fo = _sim(tier=5)
        fo.host.launch(SID, 9.0, grand=True)
        fo.next_flashpoint_h = 9.0
        for _ in range(30):
            fo.tick_hours(1.0)
            if fo.host.fleet is not None and fo.host.fleet.can_intercept:
                fo.beat_host_wave()
            if fo.states[SID].skirmish is not None:
                break
        sk = fo.states[SID].skirmish
        self.assertTrue(sk.grand_siege)
        self.assertAlmostEqual(sk.strength, 0.5)

    def test_weaker_raiders_mean_a_smaller_army_on_the_war_table(self) -> None:
        from core.frontier_outposts import ActiveSkirmish

        fo = _sim()
        fo.holdings.add_charter(SID, 1)
        st = fo.states[SID]
        sizes = []
        for strength in (1.0, 0.75, 0.5):
            st.skirmish = ActiveSkirmish("raid_assault", (), serial=3, strength=strength)
            sizes.append(sum(u.strength for u in fo.raid_battle(SID).units if u.side == "raiders"))
        self.assertGreater(sizes[0], sizes[1])
        self.assertGreater(sizes[1], sizes[2])

    def test_fleet_gives_up_when_its_fort_has_fallen(self) -> None:
        fo = _sailing()
        fo.states[SID].stage = "raider_camp"
        lines = [line for _b, line, _i in fo.tick_hours(1.0)]
        self.assertIsNone(fo.host.fleet)
        self.assertTrue(any("went back to its ships" in line for line in lines))

    def test_force_waits_while_the_player_fights_it(self) -> None:
        fo = _sailing()
        f = fo.host.fleet
        while f.at_sea:
            fo.tick_hours(1.0)
        f.held, done = True, f.hours_done
        fo.tick_hours(3.0)
        self.assertEqual(f.hours_done, done)

    def test_orders_or_the_chart_reveal_the_enemy(self) -> None:
        h = hw.HostWar()
        self.assertNotIn(OUTPOST_SITE_BY_ID[SID].name, h.launch(SID, 9.0))
        self.assertFalse(h.target_known())
        self.assertTrue(h.target_known(rangers=True))
        h.orders = hw.ORDERS_TO_KNOW
        self.assertTrue(h.known and h.target_known())
        self.assertIn(OUTPOST_SITE_BY_ID[SID].name, h.launch(SID, 9.0))
        c = hw.HostWar()
        c.charted = True
        self.assertEqual(c.name, "the Host")

    def test_save_round_trip_and_damaged_saves(self) -> None:
        fo = _sailing()
        while fo.host.fleet.at_sea:
            fo.tick_hours(1.0)
        fo.beat_host_wave()
        fo.host.fleet.held = True
        back = FrontierOutpostsSim(seed=7)
        back.load_dict(json.loads(json.dumps(fo.to_dict())))
        self.assertEqual(back.host.to_dict(), fo.host.to_dict())
        self.assertFalse(back.host.fleet.held)
        old = fo.to_dict()
        old.pop("host")
        back.load_dict(old)                                        # a save from before the fleets
        self.assertIsNone(back.host.fleet)
        for bad in (None, 3, {"f": {"t": "nowhere"}}, {"s": "x", "o": 99, "f": {"t": SID, "st": "nan", "wb": 9}}):
            h = hw.HostWar.from_dict(bad)
            self.assertLessEqual(h.orders, hw.ORDERS_TO_KNOW)

    def test_sea_lane_is_water_and_the_landing_is_dry_and_open(self) -> None:
        from core.supply_wagons import LANDING_ID, LANDING_POS, TOWN_STOPS, can_link
        from world.farshore_data import COVE_BOAT
        from world.overworld_data import COAST_CENTER, WorldData

        world = WorldData(seed=19)
        cx, cz = COAST_CENTER                                      # the two pirate wrecks (`overworld_scene`) and Orlan's boat
        moored = ((cx + 10.5, cz - 20.5), (cx - 4.5, cz - 22.0), COVE_BOAT[:2])
        for i in range(41):
            x, z, _f = hw.lane_xz(i / 40.0)
            self.assertTrue(world.sample_ground(x, z)[1], (i, x, z))
            for ox, oz in moored:
                self.assertGreater(((x - ox) ** 2 + (z - oz) ** 2) ** 0.5, 11.0, (i, x, z))
        self.assertFalse(world.sample_ground(*LANDING_POS)[1])
        self.assertTrue(world.is_clear(*LANDING_POS, 1.6))
        self.assertNotIn(LANDING_ID, TOWN_STOPS)
        self.assertFalse(can_link(SID, LANDING_ID))
        for s in OUTPOST_SITES:
            f = hw.Fleet(1, s.site_id, 4.0, hw.march_hours(s.site_id), sea_done=4.0, hours_done=99.0)
            x, z, _f = hw.fleet_xz(world, f)
            self.assertLess(((x - s.x) ** 2 + (z - s.z) ** 2) ** 0.5, 16.0, s.site_id)


if __name__ == "__main__":
    unittest.main()
