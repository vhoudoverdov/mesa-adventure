"""The Crown's invasion of the Far Shore: a war chest, an army, one landing and one beachhead (engine-free).

`Invasion` is `HostWar.invasion` (saved under `"host"` -> `"iv"`), stepped once an in-game hour. It sleeps until the
player knows who the Host is (`HostWar.known`).

- **War chest**: the castle pays in every hour for each friendly fort, and the player can add coin. It pays for the
  landing, the army's wages and healing, and the beachhead's walls. Coin in it never comes back to the player.
- **Army**: regiments taken out of the player's forts (`muster`). They are `crown_seat.Relief` records, so while they are
  away they are in no garrison and defend nothing at home.
- **Landing** (`build_landing`, `begin`, `settle`): a War Table assault led from Orlan's ship. It needs a tier 5 fort at
  Coral Cove. Every stronghold of the Host that is down makes it easier.
- **Beachhead** (`BEACHHEAD`): one fort on Wyrmfall Strand. The Host marches on it again and again (`Attack`). Each battle
  is commanded at the fort, or fought by its captains once `SIEGE_HOURS` have passed. If it falls, survivors sail home.
- **March** (`can_march`, `build_march`): from a strong beachhead, once the front is far enough (`core/war_tide.py`), the
  army can attack the Hollow Throne. Winning ends the war for a long peace; losing costs regiments, not the beachhead.
- **What holding it does**: some raids on the mainland never sail (`draws_off`), and razed strongholds are rebuilt at
  `HARRIED_RATE` (`Strongholds.pace`). Without a beachhead nothing here touches the mainland war.

The beachhead is not in `OUTPOST_SITES`: no charter, treasury, workers, wagons or fast travel. Never toasts by itself;
owner events of kind `"beachhead"` are toasted by `main`, the rest is Chronicle and chat.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from typing import Any

from core.crown_seat import Relief
from core.fort_garrison import FULL_STRENGTH, LIVE_PRIORITY, MAX_VET_WINS, TROOP_BY_ID
from core.frontier_outposts_site import FRIENDLY_OUTPOST_STAGES, OUTPOST_SITE_BY_ID, OUTPOST_SITES, OutpostSiteSpec, charter_world_pos
from core import war_tide
from world.farshore_data import BEACHHEAD_PAD

BEACHHEAD_ID: str = "beachhead"
BEACHHEAD: OutpostSiteSpec = OutpostSiteSpec(
    site_id=BEACHHEAD_ID, name="Wyrmwatch", x=BEACHHEAD_PAD[0], z=BEACHHEAD_PAD[1], rot_deg=BEACHHEAD_PAD[3],
    primary_biome="farshore", linked_biomes=(), caravan_route_ids=(), raider_species=("orc",), garrison_bands=(),
)
BEACHHEAD_GUILD: str = "crownwatch"      # no guild's banner: the visuals fall back to the realm's own colours
PORT_ID: str = "cove_waypost"            # the fort the fleet sails from
PORT_TIER: int = 5

# --- War chest (copper) ---
GRANT_PER_TIER: float = 1.5              # an hour, for each tier of each friendly fort
CHEST_CAP: float = 12_000.0
GIFT: int = 500
LANDING_COST: int = 4000
WALL_COSTS: dict[int, int] = {3: 1500, 4: 3000, 5: 5000}     # by the tier it raises the beachhead to
BUILD_HOURS: float = 24.0
WAGE_HOURS: float = 168.0                # wages are weekly, paid by the hour
UNPAID_HOURS: float = 48.0               # without coin for this long, a regiment sails home

# --- Army ---
ARMY_CAP: int = 8
MIN_ARMY: int = 4
SAIL_HOURS: float = 8.0
HEAL_HOURS: int = 6                      # every regiment regains 1 strength
HEAL_COST: float = 6.0

# --- Battles ---
LANDING_POINTS: float = 52.0             # the Host's army at full strength
LANDING_EASE: float = 0.11               # share it loses for each stronghold that is down
RETRY_HOURS: float = 96.0                # after a failed landing, or a lost beachhead
ATTACK_POINTS: float = 36.0
ATTACK_GROWTH: float = 2.0               # for each attack beaten off in a row
ATTACK_POINTS_MAX: float = 50.0
ATTACK_GAP: tuple[float, float] = (96.0, 144.0)
NO_SEAT_GAP: float = 1.5                 # nobody gives orders while the warlord's seat is down
MARCH_HOURS: float = 12.0                # warning before an attack reaches the walls
SIEGE_HOURS: float = 8.0
VANGUARD_LOSS: float = 0.20
VANGUARD: tuple[str, ...] = ("orc", "raptor", "banner_shaman", "orc", "raptor")
VANGUARD_LEVEL: int = 62
VANGUARD_LOCAL: tuple[float, float] = (-4.0, 36.0)           # inland of the fort, on the way the Host comes
LANDING_BOUNTY: tuple[int, int, int] = (2000, 900, 15)       # copper, XP, Crownwatch standing
ATTACK_BOUNTY: tuple[int, int, int] = (700, 400, 5)

# --- The march on the Hollow Throne ---
THRONE_TIER: int = 4                     # of the beachhead it sets out from
THRONE_ARMY: int = 6
THRONE_COST: int = 6000
THRONE_POINTS: float = 70.0
THRONE_GROWTH: float = 3.0               # for each warlord who fell before this one
THRONE_EASE: float = 0.08                # share the Host lacks for each stronghold that is down
THRONE_EASE_LEAN: float = 0.16           # and for the one the warlord leans on
RANK_GROWTH: float = 2.0                 # points later warlords add to a landing's or an attack's army
THRONE_BOUNTY: tuple[int, int, int] = (6000, 2500, 30)

DRAW_OFF: float = 0.25                   # chance that a raid on the mainland never sails while the beachhead stands
HARRIED_RATE: float = 0.5

# Where the regiments on guard stand, in the fort's own axes: `(x, z, facing)`. The first two hold the gate.
POSTS: tuple[tuple[float, float, float], ...] = (
    (-2.9, -10.2, 180.0), (2.9, -10.2, 180.0), (-3.4, -5.0, 180.0), (3.4, -5.0, 180.0),
    (-4.5, 8.2, 0.0), (4.5, 8.2, 0.0), (-9.3, -2.2, 270.0), (9.3, -2.2, 90.0),
)

Row = tuple[str, str, tuple[tuple[str, str, str, bool], ...]]


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _num(data: dict[str, Any], key: str, default: float = 0.0, hi: float = 1e9) -> float:
    try:
        v = float(data.get(key, default))
    except (TypeError, ValueError):
        return default
    return max(0.0, min(hi, v)) if math.isfinite(v) else default


def near_beachhead_banner(px: float, pz: float, reach: float = 2.6) -> bool:
    cx, cz = charter_world_pos(BEACHHEAD)
    return (px - cx) ** 2 + (pz - cz) ** 2 <= reach * reach


@dataclass
class Attack:
    """One of the Host's marches on the beachhead."""

    serial: int
    hours_left: float = MARCH_HOURS
    siege_left: float = 0.0              # > 0: at the walls
    strength: float = 1.0
    vanguard_beaten: bool = False
    held: bool = False                   # transient: its vanguard is fighting the player

    @property
    def at_walls(self) -> bool:
        return self.siege_left > 0.0


class Invasion:
    def __init__(self) -> None:
        self.chest: float = 0.0
        self.army: list[Relief] = []         # `hours_left`: still at sea
        self.tier: int = 0                   # of the beachhead; 0: there is none
        self.build_h: float = 0.0            # hours until the next tier stands
        self.fallen_h: float = 0.0           # the ruins smoke for this long
        self.cooldown_h: float = 0.0
        self.unpaid_h: float = 0.0
        self.clock: int = 0
        self.landings: int = 0               # tried
        self.held_off: int = 0               # attacks beaten at this beachhead
        self.attack_n: int = 0
        self.next_attack_h: float = 0.0
        self.attack: Attack | None = None
        self.battle: Any | None = None       # a `WarTableBattle` the player has committed to
        self.marching: bool = False          # that battle is the one for the Hollow Throne
        self.live: bool = False              # transient: the player is at the table (or deciding)

    # --- queries --------------------------------------------------------------------------------------------
    @property
    def held(self) -> bool:
        return self.tier > 0

    @property
    def ashore(self) -> list[Relief]:
        """Regiments that can fight: everyone not at sea."""
        return [r for r in self.army if r.hours_left <= 0.0]

    @staticmethod
    def friendly(fo: Any, site_id: str) -> bool:
        return fo.states[site_id].stage in FRIENDLY_OUTPOST_STAGES

    def income(self, fo: Any) -> float:
        return GRANT_PER_TIER * fo.host.tide.levy() * sum(fo.states[s.site_id].tier for s in OUTPOST_SITES if self.friendly(fo, s.site_id))

    def wages(self) -> float:
        """Weekly wages of the army."""
        return float(sum(TROOP_BY_ID[r.unit_id].wage_copper for r in self.army))

    def draws_off(self, key: str) -> bool:
        """Whether the raid rolled under `key` is kept at home to face the beachhead."""
        return self.held and _crc(f"draw|{key}") % 1000 < DRAW_OFF * 1000.0

    def visual(self) -> tuple[str, str, int] | None:
        """`(stage, guild, tier)` of what stands on the strand, or None for bare ground."""
        if self.held:
            return ("waystation" if self.tier <= 2 else "thriving_post"), BEACHHEAD_GUILD, self.tier
        return ("sacked", "", 1) if self.fallen_h > 0.0 else None

    # --- war chest ------------------------------------------------------------------------------------------
    def give(self, currency: Any) -> tuple[bool, str]:
        from core.currency import format_copper

        if self.chest >= CHEST_CAP:
            return False, "The war chest is full."
        if not currency.can_afford(GIFT):
            return False, f"You need {format_copper(GIFT)}."
        currency.spend(GIFT)
        self.chest = min(CHEST_CAP, self.chest + GIFT)
        return True, f"You gave {format_copper(GIFT)} to the war chest."

    def can_fortify(self) -> tuple[bool, str]:
        from core.currency import format_copper

        cost = WALL_COSTS.get(self.tier + 1)
        if not self.held or cost is None:
            return False, "The walls are as strong as they can be."
        if self.build_h > 0.0:
            return False, f"Tier {self.tier + 1} stands in {math.ceil(self.build_h)}h."
        if self.chest < cost:
            return False, f"Needs {format_copper(cost)} in the war chest."
        return True, f"Costs {format_copper(cost)} from the war chest and takes {int(BUILD_HOURS)}h."

    def fortify(self) -> tuple[bool, str]:
        ok, why = self.can_fortify()
        if not ok:
            return False, why
        self.chest -= WALL_COSTS[self.tier + 1]
        self.build_h = BUILD_HOURS
        return True, f"Masons are raising {BEACHHEAD.name} to tier {self.tier + 1}."

    # --- army -----------------------------------------------------------------------------------------------
    def next_regiment(self, fo: Any, site_id: str) -> str:
        """The unit that `site_id` would send next ("" for none)."""
        h = fo.holdings.get(site_id)
        return next((u for u in LIVE_PRIORITY if h.count(u) > 0), "") if h is not None else ""

    def can_muster(self, fo: Any, site_id: str) -> tuple[bool, str]:
        h = fo.holdings.get(site_id)
        if h is None or not self.friendly(fo, site_id):
            return False, "You hold no charter there."
        if self.battle is not None:
            return False, "A battle is being fought."
        if len(self.army) >= ARMY_CAP:
            return False, f"The ships carry no more than {ARMY_CAP} regiments."
        if fo.states[site_id].skirmish is not None:
            return False, "That fort is under attack itself."
        if h.total_troops < 2:
            return False, "One regiment must stay behind."
        if self.held and not self.friendly(fo, PORT_ID):
            return False, f"No ship can leave while raiders hold {OUTPOST_SITE_BY_ID[PORT_ID].name}."
        return True, ""

    def muster(self, fo: Any, site_id: str) -> tuple[bool, str]:
        """The fort's best regiment joins the army. It is gone from the fort until it is sent home."""
        ok, why = self.can_muster(fo, site_id)
        if not ok:
            return False, why
        h = fo.holdings.forts[site_id]
        unit = self.next_regiment(fo, site_id)
        picked = h.pop_strongest(unit)
        assert picked is not None
        self.army.append(Relief(site_id, unit, picked[0], picked[1], SAIL_HOURS if self.held else 0.0))
        h.note("A regiment left for the Far Shore.")
        who = f"A {TROOP_BY_ID[unit].name} regiment from {OUTPOST_SITE_BY_ID[site_id].name}"
        return True, f"{who} sails for {BEACHHEAD.name}." if self.held else f"{who} is camped at Coral Cove."

    def dismiss(self, fo: Any, index: int) -> tuple[bool, str]:
        """Send one regiment back to its fort, or another of the player's with a bunk."""
        if self.battle is not None or (self.attack is not None and self.attack.at_walls):
            return False, "Nobody can leave during a battle."
        if not 0 <= index < len(self.army):
            return False, "That regiment is gone."
        r = self.army[index]
        home = fo.crown._send_home(fo, r)
        if not home:
            return False, "None of your forts has a free bunk."
        del self.army[index]
        return True, f"The {TROOP_BY_ID[r.unit_id].name} regiment is back at {OUTPOST_SITE_BY_ID[home].name}."

    def _sail_home(self, fo: Any) -> tuple[int, int]:
        """The whole army goes home. Returns `(got back, lost)`."""
        back = sum(1 for r in self.army if r.strength > 0 and fo.crown._send_home(fo, r))
        lost = len(self.army) - back
        self.army = []
        return back, lost

    # --- battles --------------------------------------------------------------------------------------------
    def landing_needs(self, fo: Any) -> list[tuple[str, bool]]:
        """Everything a landing waits for, and whether it is there."""
        from core.currency import format_copper

        port, st = OUTPOST_SITE_BY_ID[PORT_ID].name, fo.states[PORT_ID]
        out = [
            (f"{port} at tier {PORT_TIER}, under your charter",
             fo.holdings.is_chartered(PORT_ID) and self.friendly(fo, PORT_ID) and st.tier >= PORT_TIER),
            (f"{format_copper(LANDING_COST)} in the war chest", self.chest >= LANDING_COST),
            (f"{MIN_ARMY} regiments at Coral Cove", len(self.army) >= MIN_ARMY),
        ]
        if st.skirmish is not None:
            out.append((f"peace at {port}", False))
        if self.cooldown_h > 0.0:
            out.append((f"new ships, in {math.ceil(self.cooldown_h)}h", False))
        return out

    def can_land(self, fo: Any) -> bool:
        return fo.host.known and not self.held and self.battle is None and all(ok for _t, ok in self.landing_needs(fo))

    def _heroes(self, fo: Any) -> tuple[str, ...]:
        squad = tuple(fo._pick_skirmish_squad(OUTPOST_SITE_BY_ID[PORT_ID], frozenset())[:2])
        guest = fo.crown.feast_guest(fo, squad)
        return squad + ((guest,) if guest else ())

    def build_landing(self, fo: Any) -> Any:
        from core.war_table import landing_battle

        holds = fo.host.strongholds
        down = sum(st.loss for st in holds.states.values())
        return landing_battle(
            army=[(r.unit_id, r.strength, r.wins) for r in self.army], heroes=self._heroes(fo),
            budget=(LANDING_POINTS + RANK_GROWTH * fo.host.tide.rank) * (1.0 - LANDING_EASE * down), beasts=holds.beasts,
            band=fo.host.tide.warlord.band,
            altar_aura=holds.states["hs_seat"].loss == 0.0, seed=_crc(f"landing|{fo._seed}|{self.landings}"),
        )

    def attack_points(self, fo: Any) -> float:
        a = self.attack
        grown = min(ATTACK_POINTS_MAX, ATTACK_POINTS + ATTACK_GROWTH * self.held_off + RANK_GROWTH * fo.host.tide.rank)
        return grown * (a.strength if a is not None else 1.0) * fo.host.strongholds.muster()

    def build_defence(self, fo: Any) -> Any:
        from core.war_table import beachhead_battle

        a = self.attack
        assert a is not None
        return beachhead_battle(
            army=[(r.unit_id, r.strength, r.wins) for r in self.ashore], heroes=self._heroes(fo), tier=self.tier,
            budget=self.attack_points(fo), beasts=fo.host.strongholds.beasts, site_name=BEACHHEAD.name,
            seed=_crc(f"beachhead|{fo._seed}|{a.serial}"), band=fo.host.tide.warlord.band,
        )

    def march_needs(self, fo: Any) -> list[tuple[str, bool]]:
        """Everything the march on the Hollow Throne waits for, and whether it is there."""
        from core.currency import format_copper

        out = [
            (f"the front at {war_tide.REELING:+.0f} (now {fo.host.tide.front:+.0f})", fo.host.tide.front >= war_tide.REELING),
            (f"{BEACHHEAD.name} at tier {THRONE_TIER}", self.tier >= THRONE_TIER),
            (f"{THRONE_ARMY} regiments ashore", len(self.ashore) >= THRONE_ARMY),
            (f"{format_copper(THRONE_COST)} in the war chest", self.chest >= THRONE_COST),
        ]
        if self.attack is not None:
            out.append(("the attack on the fort beaten", False))
        if self.cooldown_h > 0.0:
            out.append((f"the army rested, in {math.ceil(self.cooldown_h)}h", False))
        return out

    def can_march(self, fo: Any) -> bool:
        return (fo.host.known and self.held and self.battle is None and not fo.host.tide.peace
                and all(ok for _t, ok in self.march_needs(fo)))

    def build_march(self, fo: Any) -> Any:
        from core.war_table import throne_battle

        holds, lord = fo.host.strongholds, fo.host.tide.warlord
        ease = sum(st.loss * (THRONE_EASE_LEAN if sid == lord.leans_on else THRONE_EASE) for sid, st in holds.states.items())
        return throne_battle(
            army=[(r.unit_id, r.strength, r.wins) for r in self.ashore], heroes=self._heroes(fo), warlord=lord.full,
            budget=(THRONE_POINTS + THRONE_GROWTH * fo.host.tide.rank) * (1.0 - ease), beasts=holds.beasts,
            seat_stands=holds.states["hs_seat"].standing, seed=_crc(f"throne|{fo._seed}|{len(fo.host.tide.fallen)}|{self.attack_n}"),
            band=lord.band,
        )

    def begin_march(self, fo: Any, battle: Any) -> bool:
        """The army leaves for the Hollow Throne. From here it is decided on the War Table and nowhere else."""
        if not self.can_march(fo):
            return False
        self.chest -= THRONE_COST
        self.battle, self.live, self.marching = battle, True, True
        return True

    def war_resumes(self, fo: Any) -> None:
        """The peace is over. The Host will come for the beachhead again."""
        self.held_off = 0
        if self.held:
            self._plan_attack(fo)

    def can_command(self) -> bool:
        return self.attack is not None and self.attack.at_walls and self.battle is None

    def begin(self, fo: Any, battle: Any) -> bool:
        """The player commits to `battle`. From here it is decided on the War Table and nowhere else."""
        if self.held:
            if not self.can_command():
                return False
        elif not self.can_land(fo):
            return False
        else:
            self.chest -= LANDING_COST
            self.landings += 1
        self.battle, self.live = battle, True
        return True

    def settle(self, fo: Any) -> Any | None:
        """Apply the battle exactly once. The AI first finishes it if it was cut short."""
        from core.frontier_outposts import RaidReport
        from core.war_table import GARRISON, WarTableAI

        b = self.battle
        if b is None:
            return None
        if not b.finished:
            WarTableAI.play_out(b)
        self.battle, self.live = None, False
        won, landing, throne = b.winner == GARRISON, not self.held, self.marching
        self.marching = False
        fought = self.army if landing else self.ashore
        before = len(self.army)
        for r, unit in zip(fought, [u for u in b.units if u.source == "troop"]):
            r.strength, r.wins = unit.strength, min(MAX_VET_WINS, r.wins + int(won))
        self.army = [r for r in self.army if r.strength > 0]
        lost = before - len(self.army)
        notes: list[str] = []
        name = BEACHHEAD.name
        if throne:
            lord = fo.host.tide.warlord.full
            notes.append(f"{len(self.army)} regiments are back at {name}." + (f" {lost} were lost." if lost else ""))
            self.attack = None
            if won:
                line = f"{lord} is dead. The Crown has taken the Hollow Throne, and the Host is scattered."
                notes.append("There is peace. No fleet will sail from the Far Shore for a long while.")
                fo.host.scatter()
                if fo.host.fleet is not None:
                    fo._next_flashpoint()            # whoever is at sea turns for home
            else:
                line = f"The march on the Hollow Throne failed. {lord} still leads the Host."
                notes.append(f"The army can march again in {int(RETRY_HOURS)} hours.")
                self.cooldown_h = RETRY_HOURS
                fo.host.tide.move(war_tide.THRONE_LOST)
        elif won:
            fo.host.tide.move(war_tide.LANDED if landing else war_tide.BEACHHEAD_HELD)
            notes.append(f"{len(self.army)} regiments hold {name}." + (f" {lost} were lost." if lost else ""))
            if landing:
                self.tier, self.held_off, self.build_h, self.fallen_h, self.unpaid_h = 2, 0, 0.0, 0.0, 0.0
                line = f"The Crown has landed on the Far Shore. Its banner flies over {name}."
                notes.append("Hold it: the Host will come to throw you back into the sea.")
            else:
                self.held_off += 1
                line = f"The Host broke against the walls of {name}."
            self.attack = None
            self._plan_attack(fo)
        else:
            fo.host.tide.move(war_tide.LANDING_LOST if landing else war_tide.BEACHHEAD_LOST)
            back, stranded = self._sail_home(fo)
            lost += stranded
            notes.append(f"{back} regiment{'s' if back != 1 else ''} reached home" + (f", {lost} lost." if lost else "."))
            self.cooldown_h = RETRY_HOURS
            if landing:
                line = "The Crown's landing on the Far Shore was thrown back into the sea."
                notes.append(f"New ships will be ready in {int(RETRY_HOURS)} hours.")
            else:
                line = f"{name} has fallen. The Crown has no foothold on the Far Shore."
                self.tier, self.build_h, self.attack, self.fallen_h = 0, 0.0, None, RETRY_HOURS
        fo._remember(line[0].lower() + line[1:].rstrip(".").replace(". ", ", "))
        fo.holdings.report("invasion", "", line)
        return RaidReport(won, False, line, 2, tuple(notes))

    def _plan_attack(self, fo: Any) -> None:
        self.attack_n += 1
        lo, hi = ATTACK_GAP
        gap = lo + (hi - lo) * (_crc(f"gap|{fo._seed}|{self.attack_n}") % 1000) / 1000.0
        self.next_attack_h = gap * (1.0 if fo.host.strongholds.states["hs_seat"].standing else NO_SEAT_GAP)

    def beat_vanguard(self) -> str:
        """The player beat the force marching on the beachhead in the field. Returns the Chronicle line."""
        a = self.attack
        if a is None or a.vanguard_beaten or a.at_walls:
            return ""
        a.vanguard_beaten, a.held = True, False
        a.strength -= VANGUARD_LOSS
        return f"You broke the vanguard of the force marching on {BEACHHEAD.name}."

    # --- the hour ------------------------------------------------------------------------------------------
    def step_hour(self, fo: Any) -> None:
        fo.host.strongholds.pace = HARRIED_RATE if self.held else 1.0
        if not fo.host.known:
            return
        self.clock += 1
        self.chest = min(CHEST_CAP, self.chest + self.income(fo))
        self.cooldown_h = max(0.0, self.cooldown_h - 1.0)
        self.fallen_h = max(0.0, self.fallen_h - 1.0)
        for r in self.army:
            r.hours_left = max(0.0, r.hours_left - 1.0)
        if self.battle is not None:
            if not self.live:                        # the player quit mid-battle: the captains finish it
                self.settle(fo)
            return
        self._pay(fo)
        if self.build_h > 0.0:
            self.build_h = max(0.0, self.build_h - 1.0)
            if self.build_h <= 0.0:
                self.tier += 1
                fo.holdings.report("invasion", "", f"{BEACHHEAD.name} on the Far Shore now stands at tier {self.tier}.")
        if self.held and not fo.host.tide.peace:
            self._step_attack(fo)

    def _pay(self, fo: Any) -> None:
        due = self.wages() / WAGE_HOURS
        if self.chest >= due:
            self.chest -= due
            self.unpaid_h = 0.0
        else:
            self.chest, self.unpaid_h = 0.0, self.unpaid_h + 1.0
            if self.unpaid_h >= UNPAID_HOURS and not (self.attack is not None and self.attack.at_walls):
                self.unpaid_h = 0.0
                i = max(range(len(self.army)), key=lambda k: TROOP_BY_ID[self.army[k].unit_id].wage_copper)
                r = self.army.pop(i)
                home = fo.crown._send_home(fo, r)
                fo.holdings.report("beachhead", "", f"The war chest is empty. An unpaid {TROOP_BY_ID[r.unit_id].name} regiment "
                                   + ("sailed home." if home else "has disbanded."))
        if self.clock % HEAL_HOURS == 0:
            for r in self.army:
                if r.strength < FULL_STRENGTH and self.chest >= HEAL_COST:
                    r.strength += 1
                    self.chest -= HEAL_COST

    def _step_attack(self, fo: Any) -> None:
        a = self.attack
        if a is None:
            self.next_attack_h = max(0.0, self.next_attack_h - 1.0)
            if self.next_attack_h <= 0.0:
                self.attack = Attack(self.attack_n)
                fo.holdings.report("beachhead", "", f"The Host is marching on {BEACHHEAD.name}. It will be at the walls in "
                                   f"{int(MARCH_HOURS)} hours.")
            return
        if a.held or self.live:
            return
        if a.at_walls:
            a.siege_left = max(0.0, a.siege_left - 1.0)
            if a.siege_left <= 0.0:
                self.battle = self.build_defence(fo)
                report = self.settle(fo)
                fo.holdings.events.append({"kind": "beachhead", "site_id": "", "text": report.line})
            return
        a.hours_left = max(0.0, a.hours_left - 1.0)
        if a.hours_left <= 0.0:
            a.siege_left = SIEGE_HOURS
            fo.holdings.report("beachhead", "", f"The Host is at the walls of {BEACHHEAD.name}! It attacks within "
                               f"{int(SIEGE_HOURS)} hours. Take command at its banner.")

    # --- telling it -----------------------------------------------------------------------------------------
    def rumor(self) -> str:
        if self.attack is not None:
            return f"the Host is throwing everything it has at {BEACHHEAD.name}, across the sea"
        if self.held:
            return f"the King's banner flies over {BEACHHEAD.name}, on the Far Shore itself"
        return f"{len(self.army)} regiments are camped at Coral Cove, waiting for ships" if self.army else ""

    def rows(self, fo: Any, purse: int = 0, *, at_port: bool = False, at_banner: bool = False) -> list[Row]:
        """The castle window's Invasion tab: `(headline, detail, buttons)`."""
        from core.currency import format_copper

        if not fo.host.known:
            return [("Nobody knows where the black ships come from", "Beat the raiders they put ashore, or find Navigator Orlan's lost chart.", ())]
        rows: list[Row] = [(*fo.host.tide.row(), ())]
        name = BEACHHEAD.name
        a = self.attack
        if a is not None and a.at_walls:
            rows.append((f"The Host is at the walls of {name}", f"It attacks within {max(1, math.ceil(a.siege_left))}h. Take command at the fort's banner.", ()))
        elif a is not None:
            rows.append((f"The Host is marching on {name}", f"At the walls in {max(1, math.ceil(a.hours_left))}h. "
                         + ("Its vanguard is broken." if a.vanguard_beaten else "Meet it north of the fort to weaken it."), ()))
        rows.append((f"War chest: {format_copper(int(self.chest))}", f"The castle adds {format_copper(round(self.income(fo) * 24))} a day. "
                     f"The army costs {format_copper(round(self.wages() / 7))} a day.",
                     ((f"Give {format_copper(GIFT)}", "gift", "", purse >= GIFT and self.chest < CHEST_CAP),)))
        if self.held:
            ok, why = self.can_fortify()
            rows.append((f"{name}, tier {self.tier}. Attacks beaten off: {self.held_off}",
                         why, (("Fortify", "fortify", "", ok),) if self.tier + 1 in WALL_COSTS else ()))
            if not fo.host.tide.peace:
                missing = [t for t, ok in self.march_needs(fo) if not ok]
                ready = f"Costs {format_copper(THRONE_COST)} from the war chest." + ("" if at_banner else f" Give the order at {name}'s banner.")
                rows.append(("The march on the Hollow Throne", f"Still needed: {'; '.join(missing)}." if missing else ready,
                             (("March", "march", "", not missing),) if at_banner else ()))
        else:
            needs = self.landing_needs(fo)
            missing = [t for t, ok in needs if not ok]
            down = sum(st.loss for st in fo.host.strongholds.states.values())
            easier = f" The Host is {LANDING_EASE * down:.0%} weaker for the strongholds it has lost." if down else ""
            if missing:
                rows.append(("A landing on the Far Shore", f"Still needed: {'; '.join(missing)}.", ()))
            elif at_port:
                rows.append(("Everything is ready for the landing", f"Costs {format_copper(LANDING_COST)} from the war chest.{easier}", (("Set sail", "land", "", True),)))
            else:
                rows.append(("Everything is ready for the landing", f"Navigator Orlan waits at Coral Cove to take you.{easier}", ()))
        for sid in fo.holdings.forts:
            ok, why = self.can_muster(fo, sid)
            unit = self.next_regiment(fo, sid)
            detail = f"Sends its {TROOP_BY_ID[unit].name}, {fo.holdings.forts[sid].strengths(unit)[0]}/{FULL_STRENGTH} strength." if ok else why
            rows.append((f"Regiment from {OUTPOST_SITE_BY_ID[sid].name}", detail, (("Muster", "muster", sid, ok),)))
        for i, r in enumerate(self.army):
            where = f"At sea, lands in {math.ceil(r.hours_left)}h" if r.hours_left > 0.0 else f"At {name}" if self.held else "Camped at Coral Cove"
            rows.append((f"{TROOP_BY_ID[r.unit_id].name} from {OUTPOST_SITE_BY_ID[r.site_id].name}, {r.strength}/{FULL_STRENGTH} strength",
                         f"{where}. It defends nothing at home while it is away.", (("Send home", "recall", str(i), True),)))
        if not fo.holdings.forts:
            rows.append(("No army", "Regiments come from forts you hold a charter for.", ()))
        return rows

    # --- persistence --------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {k: round(v, 2) for k, v in (
            ("c", self.chest), ("t", self.tier), ("b", self.build_h), ("f", self.fallen_h), ("cd", self.cooldown_h),
            ("u", self.unpaid_h), ("k", self.clock), ("l", self.landings), ("h", self.held_off), ("n", self.attack_n),
            ("na", self.next_attack_h)) if v}
        if self.army:
            out["a"] = [r.to_list() for r in self.army]
        a = self.attack
        if a is not None:
            out["at"] = {"n": a.serial, "h": round(a.hours_left, 2), "s": round(a.siege_left, 2), "p": round(a.strength, 3), "v": a.vanguard_beaten}
        if self.battle is not None:
            out["bt"] = self.battle.to_dict()
            if self.marching:
                out["mt"] = True
        return out

    @classmethod
    def from_dict(cls, data: Any) -> "Invasion":
        iv = cls()
        if not isinstance(data, dict):
            return iv
        iv.chest, iv.tier = _num(data, "c", hi=CHEST_CAP), int(_num(data, "t", hi=max(WALL_COSTS)))
        iv.build_h = _num(data, "b", hi=BUILD_HOURS) if iv.tier + 1 in WALL_COSTS else 0.0
        iv.fallen_h, iv.cooldown_h = _num(data, "f", hi=RETRY_HOURS), _num(data, "cd", hi=RETRY_HOURS)
        iv.unpaid_h, iv.next_attack_h = _num(data, "u", hi=UNPAID_HOURS), _num(data, "na", hi=ATTACK_GAP[1] * NO_SEAT_GAP)
        iv.clock, iv.landings, iv.held_off, iv.attack_n = (int(_num(data, k)) for k in ("k", "l", "h", "n"))
        army = data.get("a")
        iv.army = [r for r in map(Relief.from_list, army) if r is not None][:ARMY_CAP] if isinstance(army, list) else []
        at = data.get("at")
        if isinstance(at, dict) and iv.held:
            iv.attack = Attack(int(_num(at, "n")), _num(at, "h", hi=MARCH_HOURS), _num(at, "s", hi=SIEGE_HOURS),
                               max(1.0 - VANGUARD_LOSS, _num(at, "p", 1.0, hi=1.0)), bool(at.get("v")))
            if iv.attack.hours_left <= 0.0 and not iv.attack.at_walls:
                iv.attack.siege_left = 1.0
        iv.marching = iv.held and bool(data.get("mt"))
        if data.get("bt") is not None and (not iv.held or iv.marching or (iv.attack is not None and iv.attack.at_walls)):
            from core.war_table import WarTableBattle

            iv.battle = WarTableBattle.from_dict(data["bt"])
        iv.marching = iv.marching and iv.battle is not None
        return iv
