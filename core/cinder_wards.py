"""The Ward War of Old Cinderstead, the comet's tide and the Outskirts camp (zero-GPU hourly simulation).

Three factions contest the six wards below the Comet Basilica:

- Each ward has a `holder` and a `grip` (0..1). Killing a holder's people loosens its grip; a loose ward draws rivals.
- An assault is announced by an *omen* (crows gather over the ward) `OMEN_HOURS` before it is decided.
- Each faction has a champion who stands in one of its wards, and one lord sits in the Basilica. Slaying either
  weakens that side; after an interregnum the strongest faction crowns the next lord (Haldrin rises again when all
  of them are weak).
- The comet's tide follows the moon the way sea tides do: high at new and full moon, low at the quarters. `tide_at`
  is a pure function of the lunar phase, so nothing about it is stored.
- The Outskirts camp grows with trade and victories (`camp_tier`) and lives off its `stores`; when they run low wild
  hounds raid it and the merchants' shelves thin.

The city itself (`world/cinder_city_data.py`) never reads this object: it is handed a frozen `WardSnapshot` on entry,
so wards, water and props do not change around a player who is standing in them. Nothing here toasts; news goes to the
Chronicle, the rumor network and Watchman Malachi. Persisted by `EmergenceManager` under `"cinder_wards"`.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Callable

FLAGELLANTS = "flagellants"
SCAVENGERS = "scavengers"
CULTISTS = "cultists"
FACTIONS: tuple[str, ...] = (FLAGELLANTS, SCAVENGERS, CULTISTS)
HALDRIN = "haldrin"

FACTION_NAMES: dict[str, str] = {
    FLAGELLANTS: "Cinder-Bell Flagellants",
    SCAVENGERS: "Plague-Mask Scavengers",
    CULTISTS: "Star Cult",
}
FACTION_RGB: dict[str, tuple[int, int, int]] = {
    FLAGELLANTS: (226, 112, 58),
    SCAVENGERS: (222, 188, 92),
    CULTISTS: (172, 112, 232),
}
FACTION_LABEL_RGB: dict[str, tuple[int, int, int]] = {  # paler, for text over the map
    FLAGELLANTS: (255, 190, 152),
    SCAVENGERS: (250, 230, 164),
    CULTISTS: (220, 192, 255),
}
CHAMPION_NAMES: dict[str, str] = {
    FLAGELLANTS: "Magistrate Vane",
    SCAVENGERS: "Alchemist-Reaver Korvath",
    CULTISTS: "Hierophant Ysmere",
}
LORD_NAMES: dict[str, str] = {
    HALDRIN: "Lord-Mayor Haldrin",
    FLAGELLANTS: "Bell-Mother Ansgard",
    SCAVENGERS: "Salvage-King Drosk",
    CULTISTS: "the Star-Vicar",
}

WARD_NAMES: dict[str, str] = {
    "tanners_row": "Tanner's Row",
    "shambles_alley": "the Shambles",
    "weeping_square": "the Weeping Square",
    "canal_bridge": "the Wyrd-Canal Causeway",
    "apothecary_yard": "the Apothecary's Yard",
    "bell_commons": "the Bell-Tower Commons",
}
WARDS: tuple[str, ...] = tuple(WARD_NAMES)
WARD_NEIGHBOURS: dict[str, tuple[str, ...]] = {
    "tanners_row": ("shambles_alley", "weeping_square"),
    "shambles_alley": ("tanners_row",),
    "weeping_square": ("tanners_row", "canal_bridge", "bell_commons"),
    "canal_bridge": ("weeping_square", "apothecary_yard"),
    "apothecary_yard": ("canal_bridge", "bell_commons"),
    "bell_commons": ("weeping_square", "apothecary_yard"),
}
START_HOLDERS: dict[str, str] = {
    "tanners_row": FLAGELLANTS,
    "shambles_alley": SCAVENGERS,
    "weeping_square": FLAGELLANTS,
    "canal_bridge": CULTISTS,
    "apothecary_yard": CULTISTS,
    "bell_commons": SCAVENGERS,
}
# The ward each champion prefers, while the faction still holds it.
HOME_SEAT: dict[str, str] = {
    FLAGELLANTS: "weeping_square", SCAVENGERS: "bell_commons", CULTISTS: "apothecary_yard",
}

ASSAULT_EVERY_HOURS = 14.0
OMEN_HOURS = 8.0
CHAMPION_AWAY_HOURS = 72.0
INTERREGNUM_HOURS = 12.0
BASE_STRENGTH = 0.55
TIDE_FAVOUR = 0.18          # the tide's favoured faction drifts this much stronger
SPRAWL_WARDS = 4            # a faction holding this many wards is stretched thin
WEAK_ALL = 0.36             # Haldrin rises again when no faction is stronger than this

BELL_COST_WYRDSTONE = 3
BELL_COOLDOWN_HOURS = 4.0

CAMP_TIERS: tuple[int, ...] = (0, 40, 120, 260)
CAMP_TIER_NAMES: tuple[str, ...] = ("a ritual ring and two traders", "a tent camp", "a palisaded camp", "a salvage market")
STORES_MAX = 100.0
STORES_DECAY = 0.45
STORES_LOW = 30.0
RAID_HOURS = 12.0
RAID_CHECK_HOURS = 10.0
REST_COOLDOWN_HOURS = 8.0

GIDEON = "wyrd_gideon"
GIDEON_HOME_HOURS = 26.0
GIDEON_TRIP_HOURS = 16.0
SALVE_HOURS = 6.0

EXPOSURE_MIN_STONES = 3
EXPOSURE_PER_STONE = 0.002  # per second carried in Cinderstead
EXPOSURE_FADE = 0.02
EXPOSURE_GLOW = 0.25        # from here veins shine through the haze
EXPOSURE_AFTER_PACK = 0.35


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def tide_at(lunar_phase: float) -> float:
    """Height of the comet's tide (0 low .. 1 high) for a lunar phase in 0..1: high at new and full moon."""
    return 0.5 + 0.5 * math.cos(4.0 * math.pi * float(lunar_phase))


def tide_phase(level: float) -> str:
    return "low" if level < 0.25 else ("high" if level > 0.75 else "slack")


TIDE_FAVOURS: dict[str, str] = {"low": SCAVENGERS, "slack": FLAGELLANTS, "high": CULTISTS}


@dataclass(frozen=True)
class WardSnapshot:
    """Everything the city needs to build itself, frozen at the moment the player steps through the ritual."""

    holders: dict[str, str] = field(default_factory=lambda: dict(START_HOLDERS))
    flips: dict[str, int] = field(default_factory=dict)
    champions: dict[str, str] = field(default_factory=lambda: dict(HOME_SEAT))  # faction -> ward (absent when away)
    champion_serial: dict[str, int] = field(default_factory=dict)
    lord: str = HALDRIN          # HALDRIN, a faction, or "" while the throne is empty
    reign: int = 0
    tide: str = "slack"
    tide_level: float = 0.5
    tide_serial: int = 0
    omen: tuple[str, str] | None = None  # (ward, challenger)
    omen_serial: int = 0
    gideon: tuple[str, str] | None = None  # (ward, "camp" | "trouble")
    gideon_serial: int = 0
    bell_repaired: bool = False
    infestation: int = 0  # `LivingDungeonsSim.infestation_band` of the city, filled in by `core/cinder_life.py`


class CinderWardsSim:
    """Who holds Old Cinderstead, how the comet's tide stands, and how the Outskirts camp fares."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng if rng is not None else random.Random(62207)
        self.holders: dict[str, str] = dict(START_HOLDERS)
        self.grip: dict[str, float] = {w: 0.8 for w in WARDS}
        self.flips: dict[str, int] = {w: 0 for w in WARDS}
        self.strength: dict[str, float] = {f: BASE_STRENGTH for f in FACTIONS}
        self.champion_away: dict[str, float] = {f: 0.0 for f in FACTIONS}
        self.champion_serial: dict[str, int] = {f: 0 for f in FACTIONS}
        self.lord: str = HALDRIN
        self.reign: int = 0
        self.interregnum: float = 0.0
        self.omen_ward: str = ""
        self.omen_by: str = ""
        self.omen_hours: float = 0.0
        self.omen_serial: int = 0
        self.assault_accum: float = 0.0
        self.tide_level: float = 0.5
        self.tide_serial: int = 0
        self.bell_repaired: bool = False
        self.bell_cooldown: float = 0.0
        self.camp_points: float = 0.0
        self.stores: float = 70.0
        self.raid_hours: float = 0.0
        self.raid_serial: int = 0
        self.raid_accum: float = 0.0
        self.rest_cooldown: float = 0.0
        self.salve_hours: float = 0.0
        self.gideon_ward: str = ""
        self.gideon_kind: str = ""
        self.gideon_timer: float = 8.0
        self.gideon_serial: int = 0
        self.gideon_met: bool = False
        # Live player state, not saved: how strongly the carried Wyrdstone calls to the hounds.
        self.exposure: float = 0.0

    # --- views ------------------------------------------------------------------------------------------------
    @property
    def tide(self) -> str:
        return tide_phase(self.tide_level)

    @property
    def camp_tier(self) -> int:
        return max(i for i, need in enumerate(CAMP_TIERS) if self.camp_points >= need)

    @property
    def camp_hungry(self) -> bool:
        return self.stores < STORES_LOW or self.raid_hours > 0.0

    def held_by(self, faction: str) -> list[str]:
        return [w for w in WARDS if self.holders[w] == faction]

    def strongest(self) -> str:
        return max(FACTIONS, key=lambda f: (self.strength[f] + 0.05 * len(self.held_by(f)), f))

    def champion_seat(self, faction: str) -> str:
        """The ward this faction's champion stands in, or "" while they are away or it holds nothing."""
        held = self.held_by(faction)
        if self.champion_away[faction] > 0.0 or not held:
            return ""
        return HOME_SEAT[faction] if HOME_SEAT[faction] in held else held[-1]

    def snapshot(self) -> WardSnapshot:
        return WardSnapshot(
            holders=dict(self.holders),
            flips=dict(self.flips),
            champions={f: seat for f in FACTIONS if (seat := self.champion_seat(f))},
            champion_serial=dict(self.champion_serial),
            lord=self.lord,
            reign=self.reign,
            tide=self.tide,
            tide_level=self.tide_level,
            tide_serial=self.tide_serial,
            omen=(self.omen_ward, self.omen_by) if self.omen_ward else None,
            omen_serial=self.omen_serial,
            gideon=(self.gideon_ward, self.gideon_kind) if self.gideon_ward else None,
            gideon_serial=self.gideon_serial,
            bell_repaired=self.bell_repaired,
        )

    def away_handles(self) -> set[str]:
        return {GIDEON} if self.gideon_ward else set()

    # --- what the player does -----------------------------------------------------------------------------------
    def note_kill(self, ward: str, faction: str, rank: str = "") -> list[str]:
        """The player felled someone of `faction` in `ward`. `rank` is "", "champion" or "lord". Returns news lines."""
        if rank == "lord":
            return self._lord_slain()
        if faction not in FACTIONS:
            return []
        if rank == "champion":
            self.strength[faction] = _clamp(self.strength[faction] - 0.25, 0.05, 1.0)
            self.champion_away[faction] = CHAMPION_AWAY_HOURS
            self.champion_serial[faction] += 1
            for w in self.held_by(faction):
                self.grip[w] = _clamp(self.grip[w] - 0.2, 0.0, 1.0)
            self.camp_points += 10.0
            return [f"{CHAMPION_NAMES[faction]} fell in Old Cinderstead, and the {FACTION_NAMES[faction]} are reeling"]
        self.strength[faction] = _clamp(self.strength[faction] - 0.008, 0.05, 1.0)
        if ward in self.grip:
            if self.holders[ward] == faction:
                self.grip[ward] = _clamp(self.grip[ward] - 0.07, 0.0, 1.0)
            else:  # thinning out the attackers helps whoever holds the ward
                self.grip[ward] = _clamp(self.grip[ward] + 0.05, 0.0, 1.0)
        return []

    def _lord_slain(self) -> list[str]:
        if not self.lord:
            return []
        name, fac = LORD_NAMES[self.lord], self.lord
        if fac in FACTIONS:
            self.strength[fac] = _clamp(self.strength[fac] - 0.30, 0.05, 1.0)
        self.lord = ""
        self.interregnum = INTERREGNUM_HOURS
        self.camp_points += 25.0
        return [f"{name} is dead, and the Comet Basilica stands empty"]

    def note_brawl_death(self, ward: str, loser: str) -> None:
        """A street fight between rivals cost `loser` somebody."""
        if loser in FACTIONS:
            self.strength[loser] = _clamp(self.strength[loser] - 0.004, 0.05, 1.0)
            if self.holders.get(ward) == loser:
                self.grip[ward] = _clamp(self.grip[ward] - 0.03, 0.0, 1.0)

    def note_trade(self, item_id: str, qty: int = 1) -> None:
        """Goods sold to Morwen or Silas feed the camp; Wyrdstone counts most."""
        q = max(1, int(qty))
        wyrd = is_wyrdstone_item(item_id)
        self.camp_points += (3.0 if wyrd else 0.5) * q
        self.stores = _clamp(self.stores + (5.0 if wyrd else 1.5) * q, 0.0, STORES_MAX)

    def note_raider_slain(self, remaining: int) -> bool:
        """A raiding hound fell at the camp; True when that broke the raid."""
        self.stores = _clamp(self.stores + 4.0, 0.0, STORES_MAX)
        if self.raid_hours > 0.0 and remaining <= 0:
            self.raid_hours = 0.0
            self.raid_accum = 0.0
            self.stores = _clamp(self.stores + 25.0, 0.0, STORES_MAX)
            self.camp_points += 6.0
            return True
        return False

    def repair_bell(self) -> None:
        self.bell_repaired = True
        self.bell_cooldown = 0.0

    def ring_bell(self) -> bool:
        if not self.bell_repaired or self.bell_cooldown > 0.0:
            return False
        self.bell_cooldown = BELL_COOLDOWN_HOURS
        return True

    def rest_at_infirmary(self) -> bool:
        if self.camp_tier < 2 or self.rest_cooldown > 0.0:
            return False
        self.rest_cooldown = REST_COOLDOWN_HOURS
        self.exposure = 0.0
        return True

    def apply_salve(self) -> None:
        self.salve_hours = SALVE_HOURS
        self.exposure = 0.0

    def meet_gideon(self) -> bool:
        """First meeting of this trip (True once per trip)."""
        if not self.gideon_ward or self.gideon_met:
            return False
        self.gideon_met = True
        self.camp_points += 4.0
        return True

    def update_exposure(self, dt: float, stones: int, in_cinderstead: bool) -> str:
        """Advance Wyrd exposure by `dt` real seconds. Returns "" or "scent" (warning) or "pack" (hounds come)."""
        before = self.exposure
        if not in_cinderstead or stones < EXPOSURE_MIN_STONES or self.salve_hours > 0.0:
            self.exposure = max(0.0, self.exposure - EXPOSURE_FADE * dt)
            return ""
        rate = EXPOSURE_PER_STONE * min(12, stones) * (1.5 if self.tide == "high" else 1.0)
        self.exposure = min(1.0, self.exposure + rate * dt)
        if self.exposure >= 1.0:
            self.exposure = EXPOSURE_AFTER_PACK
            return "pack"
        return "scent" if before < 0.6 <= self.exposure else ""

    # --- clock ------------------------------------------------------------------------------------------------
    def tick_hours(
        self, dt_game_hours: float, *, lunar_phase: float = 0.25, gideon_busy: bool = False,
    ) -> list[tuple[str, int]]:
        """Advance the war. Returns `(line, importance)` news for the Chronicle and the rumor network.

        `gideon_busy` keeps wyrd_gideon home while some other system has him away.
        """
        news: list[tuple[str, int]] = []
        left = max(0.0, float(dt_game_hours))
        before = self.tide
        self.tide_level = tide_at(lunar_phase)
        if self.tide != before:
            self.tide_serial += 1
            if self.tide == "low":
                news.append(("the comet's tide is out, and the Wyrd-Canal in Old Cinderstead has run dry", 1))
            elif self.tide == "high":
                news.append(("the comet's tide is high, and loose stones are rising over Cinderstead", 1))
        while left > 1e-9:
            h = min(1.0, left)
            left -= h
            self._tick_step(h, news, gideon_busy)
        return news

    def _tick_step(self, h: float, news: list[tuple[str, int]], gideon_busy: bool = False) -> None:
        favoured = TIDE_FAVOURS[self.tide]
        for f in FACTIONS:
            held = len(self.held_by(f))
            goal = BASE_STRENGTH + (TIDE_FAVOUR if f == favoured else 0.0)
            goal += 0.10 if self.lord == f else 0.0
            goal += 0.12 if held == 0 else (-0.20 if held >= SPRAWL_WARDS else 0.0)
            self.strength[f] += _clamp(goal - self.strength[f], -0.006 * h, 0.006 * h)
            if self.champion_away[f] > 0.0:
                self.champion_away[f] = max(0.0, self.champion_away[f] - h)
        for w in WARDS:
            self.grip[w] = _clamp(self.grip[w] + 0.016 * self.strength[self.holders[w]] * h, 0.0, 1.0)
        self.bell_cooldown = max(0.0, self.bell_cooldown - h)
        self.rest_cooldown = max(0.0, self.rest_cooldown - h)
        self.salve_hours = max(0.0, self.salve_hours - h)
        self._tick_throne(h, news)
        self._tick_assault(h, news)
        if self.gideon_ward or not gideon_busy:
            self._tick_gideon(h, news)
        self._tick_camp(h, news)

    def _tick_throne(self, h: float, news: list[tuple[str, int]]) -> None:
        if self.lord:
            return
        self.interregnum -= h
        if self.interregnum > 0.0:
            return
        self.interregnum = 0.0
        best = self.strongest()
        self.lord = HALDRIN if self.strength[best] < WEAK_ALL else best
        self.reign += 1
        if self.lord == HALDRIN:
            news.append(("no faction could hold the Comet Basilica, so Lord-Mayor Haldrin rose from its floor again", 2))
        else:
            news.append((f"the {FACTION_NAMES[best]} crowned {LORD_NAMES[best]} in the Comet Basilica", 2))

    def _tick_assault(self, h: float, news: list[tuple[str, int]]) -> None:
        if self.omen_ward:
            self.omen_hours -= h
            if self.omen_hours <= 0.0:
                self._decide_assault(news)
            return
        self.assault_accum += h
        if self.assault_accum < ASSAULT_EVERY_HOURS:
            return
        self.assault_accum = 0.0
        options: list[tuple[str, str, float]] = []
        for f in FACTIONS:
            held = self.held_by(f)
            for w in WARDS:
                if self.holders[w] == f or (held and not any(n in held for n in WARD_NEIGHBOURS[w])):
                    continue
                options.append((w, f, self.strength[f] ** 2 * (1.25 - self.grip[w])))
        ward, by, _wt = self.rng.choices(options, weights=[o[2] for o in options])[0]
        self.omen_ward, self.omen_by, self.omen_hours = ward, by, OMEN_HOURS
        self.omen_serial += 1
        news.append((f"three-eyed crows are gathering over {WARD_NAMES[ward]} in Old Cinderstead", 0))

    def _decide_assault(self, news: list[tuple[str, int]]) -> None:
        ward, by = self.omen_ward, self.omen_by
        holder = self.holders[ward]
        self.omen_ward = self.omen_by = ""
        self.omen_hours = 0.0
        odds = _clamp(0.5 + 0.6 * (self.strength[by] - self.strength[holder]) + 0.7 * (0.65 - self.grip[ward]), 0.08, 0.92)
        if self.rng.random() < odds:
            self.holders[ward] = by
            self.grip[ward] = 0.55
            self.flips[ward] += 1
            news.append((f"the {FACTION_NAMES[by]} drove the {FACTION_NAMES[holder]} out of {WARD_NAMES[ward]}", 1))
        else:
            self.grip[ward] = _clamp(self.grip[ward] + 0.15, 0.0, 1.0)
            self.strength[by] = _clamp(self.strength[by] - 0.06, 0.05, 1.0)
            news.append((f"the {FACTION_NAMES[holder]} threw the {FACTION_NAMES[by]} back from {WARD_NAMES[ward]}", 0))

    def _tick_gideon(self, h: float, news: list[tuple[str, int]]) -> None:
        self.gideon_timer -= h
        if self.gideon_timer > 0.0:
            return
        if self.gideon_ward:
            if self.gideon_kind == "trouble" and not self.gideon_met:
                news.append((f"{GIDEON} limped out of Old Cinderstead with an empty pack", 0))
            self.gideon_ward = self.gideon_kind = ""
            self.gideon_timer = GIDEON_HOME_HOURS * self.rng.uniform(0.8, 1.3)
            return
        self.gideon_ward = self.rng.choice(WARDS)
        self.gideon_kind = "trouble" if self.rng.random() < 0.45 else "camp"
        self.gideon_timer = GIDEON_TRIP_HOURS
        self.gideon_serial += 1
        self.gideon_met = False
        news.append((f"{GIDEON} went into Old Cinderstead alone, making for {WARD_NAMES[self.gideon_ward]}", 0))

    def _tick_camp(self, h: float, news: list[tuple[str, int]]) -> None:
        self.stores = _clamp(self.stores - STORES_DECAY * h, 0.0, STORES_MAX)
        if self.raid_hours > 0.0:
            self.raid_hours = max(0.0, self.raid_hours - h)
            if self.raid_hours <= 0.0:
                self.camp_points = max(0.0, self.camp_points - 8.0)
                self.raid_accum = 0.0
                news.append(("wyrd-hounds picked the Cinderstead Outskirts camp clean and wandered off", 1))
            return
        if self.stores >= STORES_LOW:
            self.raid_accum = 0.0
            return
        self.raid_accum += h
        if self.raid_accum >= RAID_CHECK_HOURS:
            self.raid_accum = 0.0
            if self.rng.random() < 0.5:
                self.raid_hours = RAID_HOURS
                self.raid_serial += 1
                news.append(("wyrd-hounds are prowling the Cinderstead Outskirts, drawn by an unguarded camp", 1))

    # --- merchants ----------------------------------------------------------------------------------------------
    def stock_size_for(self, shop_id: str, size: int) -> int:
        """Shelf size at the camp's two shops: thin when the camp goes hungry, fuller as it grows."""
        if size <= 0 or shop_id not in ("cinderstead_apothecary", "cinderstead_fence"):
            return size
        if self.camp_hungry:
            return int(round(size * 0.6))
        if shop_id == "cinderstead_apothecary":
            return size + (3 if self.camp_tier >= 2 else 0)
        return size + (6 if self.camp_tier >= 3 else 0)

    # --- talk --------------------------------------------------------------------------------------------------
    def malachi_report(self, rng: random.Random | None = None) -> str:
        """Watchman Malachi's read on the city before you step into the ring."""
        r = rng or self.rng
        lines: list[str] = []
        if self.omen_ward:
            lines.append(
                f"Crows over {WARD_NAMES[self.omen_ward]}. The {FACTION_NAMES[self.omen_by]} mean to take it, "
                f"and the {FACTION_NAMES[self.holders[self.omen_ward]]} know it."
            )
        if not self.lord:
            lines.append("The Basilica is dark. Nobody sits in it tonight, and that never lasts.")
        else:
            lines.append(f"There's a light in the Basilica. {LORD_NAMES[self.lord][0].upper()}{LORD_NAMES[self.lord][1:]} holds court there now.")
        weakest = min(WARDS, key=lambda w: self.grip[w])
        lines.append(
            f"The {FACTION_NAMES[self.holders[weakest]]} hold {WARD_NAMES[weakest]}, but only just. One hard push would do it."
        )
        lines.append({
            "low": "Tide's out. The canal's drained to the stones, and there's an old sewer mouth nobody has seen in years.",
            "high": "Tide's in. Wyrdstone's pushing up between the cobbles, and the cultists sing louder for it.",
            "slack": "The comet's quiet today. Give it a few days and its tide will turn again.",
        }[self.tide])
        if self.gideon_ward:
            lines.append(f"Gideon went in ahead of you. He was making for {WARD_NAMES[self.gideon_ward]}.")
        return r.choice(lines)

    def camp_remark(self, npc_id: str, rng: random.Random | None = None) -> str | None:
        """What Morwen or Silas says about the camp's fortunes, or None when there is nothing to say."""
        r = rng or self.rng
        morwen = npc_id == "cinderstead_apothecary_morwen"
        if self.raid_hours > 0.0:
            return ("Hounds at the tents, and my shelf half empty. Put them down and I can brew again."
                    if morwen else "Hounds. In my camp. I'd pay for that problem to stop, but they ate the strongbox lunch.")
        if self.stores < STORES_LOW:
            return ("Our stores are down to dregs. Sell me what you dig up, or the hounds will smell how weak we are."
                    if morwen else "Shelves are thin, friend. Bring me Wyrdstone and I can feed this camp another week.")
        if self.salve_hours <= 0.0 and self.exposure > 0.0 and morwen:
            return "You reek of raw Wyrdstone. The hounds will too, soon enough. A dab of Ash-Salve hides the smell."
        if self.camp_tier >= 1 and r.random() < 0.6:
            return f"Look around. We were three fools and a chalk ring; now it's {CAMP_TIER_NAMES[self.camp_tier]}. That's your doing."
        return None

    def sample_rumor(self, rng: random.Random | None = None) -> str:
        r = rng or self.rng
        pool = [f"the {FACTION_NAMES[self.holders[w]]} hold {WARD_NAMES[w]} in Old Cinderstead" for w in WARDS]
        out = [r.choice(pool)]
        if self.omen_ward:
            out.append(f"crows are circling {WARD_NAMES[self.omen_ward]}, and that ward always changes hands after crows")
        if self.tide == "low":
            out.append("Old Cinderstead's canal has run dry, and there is a sewer mouth in the bed")
        elif self.tide == "high":
            out.append("fresh Wyrdstone is pushing up in Old Cinderstead's streets while the comet's tide is high")
        if self.raid_hours > 0.0:
            out.append("hounds are raiding the camp at the Cinderstead Outskirts")
        elif self.camp_tier >= 2:
            out.append(f"the Cinderstead Outskirts have grown into {CAMP_TIER_NAMES[self.camp_tier]}")
        if not self.lord:
            out.append("nobody rules the Comet Basilica this week")
        return r.choice(out)

    # --- persistence --------------------------------------------------------------------------------------------
    _FLOATS = (
        "interregnum", "omen_hours", "assault_accum", "tide_level", "bell_cooldown", "camp_points", "stores",
        "raid_hours", "raid_accum", "rest_cooldown", "salve_hours", "gideon_timer",
    )
    _INTS = ("reign", "omen_serial", "tide_serial", "raid_serial", "gideon_serial")

    def to_dict(self) -> dict[str, Any]:
        return {
            "holders": dict(self.holders),
            "grip": {w: round(v, 3) for w, v in self.grip.items()},
            "flips": dict(self.flips),
            "strength": {f: round(v, 3) for f, v in self.strength.items()},
            "champ_away": {f: round(v, 2) for f, v in self.champion_away.items()},
            "champ_serial": dict(self.champion_serial),
            "lord": self.lord,
            "omen": [self.omen_ward, self.omen_by],
            "bell": self.bell_repaired,
            "gideon": [self.gideon_ward, self.gideon_kind, self.gideon_met],
            **{k: round(float(getattr(self, k)), 3) for k in self._FLOATS},
            **{k: int(getattr(self, k)) for k in self._INTS},
        }

    def load_dict(self, data: Any) -> None:
        """Restore a save; anything missing or malformed keeps its starting value."""
        fresh = CinderWardsSim(self.rng)
        self.__dict__.update(fresh.__dict__)
        if not isinstance(data, dict):
            return

        def num(v: Any, default: float, lo: float = 0.0, hi: float = 1e9) -> float:
            try:
                f = float(v)
            except (TypeError, ValueError):
                return default
            return _clamp(f, lo, hi) if math.isfinite(f) else default

        def table(key: str) -> dict[str, Any]:
            raw = data.get(key)
            return raw if isinstance(raw, dict) else {}

        for w in WARDS:
            if table("holders").get(w) in FACTIONS:
                self.holders[w] = table("holders")[w]
            self.grip[w] = num(table("grip").get(w), self.grip[w], 0.0, 1.0)
            self.flips[w] = int(num(table("flips").get(w), 0))
        for f in FACTIONS:
            self.strength[f] = num(table("strength").get(f), self.strength[f], 0.05, 1.0)
            self.champion_away[f] = num(table("champ_away").get(f), 0.0, 0.0, CHAMPION_AWAY_HOURS)
            self.champion_serial[f] = int(num(table("champ_serial").get(f), 0))
        if data.get("lord") in ("", HALDRIN, *FACTIONS):
            self.lord = data["lord"]
        self.bell_repaired = bool(data.get("bell", False))
        for k in self._FLOATS:
            setattr(self, k, num(data.get(k), getattr(self, k)))
        for k in self._INTS:
            setattr(self, k, int(num(data.get(k), 0)))
        self.stores = min(STORES_MAX, self.stores)
        self.tide_level = min(1.0, self.tide_level)
        omen = data.get("omen")
        if isinstance(omen, (list, tuple)) and len(omen) == 2 and omen[0] in WARDS and omen[1] in FACTIONS:
            if self.holders[omen[0]] != omen[1]:
                self.omen_ward, self.omen_by = omen
        gid = data.get("gideon")
        if isinstance(gid, (list, tuple)) and len(gid) == 3 and gid[0] in WARDS and gid[1] in ("camp", "trouble"):
            self.gideon_ward, self.gideon_kind, self.gideon_met = gid[0], gid[1], bool(gid[2])


def is_wyrdstone_item(item_id: str) -> bool:
    return str(item_id).startswith(("min_raw_wyrdstone", "min_comet_glass"))


def carried_wyrdstone(inventory: Any) -> int:
    """How many raw Wyrdstone and Comet-Glass pieces the player carries."""
    n = 0
    for it in (it for bag in inventory.bags for it in bag.slots):
        if it is not None and is_wyrdstone_item(it.item_id):
            n += max(1, int(getattr(it, "quantity", 1) or 1))
    return n


def spend_wyrdstone(inventory: Any, count: int) -> bool:
    """Take `count` plain Raw Wyrdstone out of the player's bags, or nothing at all."""
    have = [
        (bag.slots, i, it)
        for bag in inventory.bags for i, it in enumerate(bag.slots)
        if it is not None and it.item_id == "min_raw_wyrdstone"
    ]
    if sum(max(1, int(it.quantity)) for _s, _i, it in have) < count:
        return False
    for slots, i, it in have:
        take = min(count, max(1, int(it.quantity)))
        it.quantity -= take
        count -= take
        if it.quantity <= 0:
            slots[i] = None
        if count <= 0:
            break
    return True


# The live sim, for the vendor shelves (`assets/npcs/vendors.py`), which have no path to the player's profile.
_ACTIVE: Callable[[], CinderWardsSim | None] | None = None


def set_active_wards(provider: Callable[[], CinderWardsSim | None] | None) -> None:
    global _ACTIVE
    _ACTIVE = provider


def active_wards() -> CinderWardsSim | None:
    return _ACTIVE() if _ACTIVE is not None else None
