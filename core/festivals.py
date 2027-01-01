"""Calendar-Driven Civic & Seasonal Festivals (zero-GPU, engine-independent).

Runs four 2-day non-combat seasonal gatherings tied to `WorldCalendar` (`DAYS_PER_YEAR = 100`):
  - Days 10–11 (Spring): **Spring Planting Faire** (herbs & elixirs demand bump)
  - Days 35–36 (Summer): **Midsummer Angler's Moot** (fish & meals demand bump)
  - Days 60–61 (Autumn): **Autumn Harvest Faire** (fish, herbs & charms demand bump, highest tavern stakes)
  - Days 85–86 (Winter): **Midwinter Hearth Night** (herbs, elixirs, charms & firewood demand bump)

Chronicles opening silently (zero toast spam per the emergence silence rule) and surfaces via
NPC `#festival_rumor#` remarks, dearer goods while the crowds are buying (`MarketSim` stock), higher tavern stakes,
and garlands in Crownwatch, the Faire and Pinecrest (`world/living_marks_visuals.py`).

Persisted by `EmergenceManager` under `"festivals"`.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from core.market import GOOD_TARGET

FESTIVAL_DRAW_PER_HOUR = 0.02  # share of a good's normal stock the crowds buy up each hour
FESTIVAL_STOCK_FLOOR = 0.55


@dataclass(frozen=True)
class FestivalSpec:
    festival_id: str
    name: str
    season: str
    start_day: int          # day-of-year (0..99)
    duration_days: int
    demand_goods: tuple[str, ...]
    tavern_stake_mult: float
    rumor: str


FESTIVAL_SPECS: tuple[FestivalSpec, ...] = (
    FestivalSpec(
        "spring_planting",
        "Spring Planting Faire",
        "spring",
        10,
        2,
        ("herbs", "elixirs"),
        1.25,
        "Crownwatch and Pinecrest are celebrating the Spring Planting Faire — apothecaries are buying herbs briskly",
    ),
    FestivalSpec(
        "midsummer_anglers",
        "Midsummer Angler's Moot",
        "summer",
        35,
        2,
        ("fish", "meals"),
        1.35,
        "anglers are gathering for the Midsummer Angler's Moot — fresh fish and tavern wagers are running hot",
    ),
    FestivalSpec(
        "autumn_harvest",
        "Autumn Harvest Faire",
        "autumn",
        60,
        2,
        ("fish", "herbs", "charms"),
        1.50,
        "lanterns are up for the Autumn Harvest Faire — market stalls and tavern tables are packed",
    ),
    FestivalSpec(
        "midwinter_hearth",
        "Midwinter Hearth Night",
        "winter",
        85,
        2,
        ("herbs", "elixirs", "charms", "wood"),
        1.40,
        "everyone is crowding around Pinecrest's fire for Midwinter Hearth Night — spiced tea and dice are flying",
    ),
)
FESTIVAL_BY_ID: dict[str, FestivalSpec] = {f.festival_id: f for f in FESTIVAL_SPECS}


class FestivalSim:
    """Evaluates active seasonal festivals from `WorldCalendar` and applies subtle economy/tavern nudges."""

    def __init__(self) -> None:
        self.active_festival_id: str = ""
        self._last_announced_key: str = ""  # "<year>:<festival_id>"
        self.completed_rituals: set[str] = set()  # "<year>:<festival_id>"
        self.midsummer_best_cm: float = 0.0
        self.midsummer_best_fish: str = ""
        self.midsummer_year: int = -1
        self.festival_seed_ready: bool = False

    def ritual_done(self, year: int, festival_id: str) -> bool:
        return f"{int(year)}:{festival_id}" in self.completed_rituals

    def record_midsummer_catch(self, fish_name: str, size_cm: float, year: int) -> bool:
        """Track the player's biggest catch during Midsummer Angler's Moot. Returns True if new best."""
        if self.active_festival_id != "midsummer_anglers":
            return False
        if self.midsummer_year != int(year):
            self.midsummer_year = int(year)
            self.midsummer_best_cm = 0.0
            self.midsummer_best_fish = ""
        cm = round(float(size_cm), 1)
        if cm > self.midsummer_best_cm:
            self.midsummer_best_cm = cm
            self.midsummer_best_fish = str(fish_name)
            return True
        return False

    def ritual_label(self, year: int) -> str | None:
        """Interactive Bramwell menu label for the currently active festival ritual, or None."""
        spec = self.active_festival()
        if spec is None:
            return None
        done = self.ritual_done(year, spec.festival_id)
        if spec.festival_id == "spring_planting":
            if self.festival_seed_ready:
                return "Spring Faire: Festival Seed Ready (Plant in Garden!)"
            return "Spring Faire: Trade Herb for Festival Seed" + (" (Done)" if done else "")
        if spec.festival_id == "midsummer_anglers":
            best = f" ({self.midsummer_best_fish} {self.midsummer_best_cm:.1f}cm)" if self.midsummer_best_cm > 0 else ""
            return f"Midsummer Moot: Weigh-In Board{best}" + (" (Done)" if done else "")
        if spec.festival_id == "autumn_harvest":
            return "Autumn Faire: Contribute to Tasting Table" + (" (Done)" if done else "")
        if spec.festival_id == "midwinter_hearth":
            return "Midwinter Hearth: Feed the Inn Fire" + (" (Done)" if done else "")
        return None

    def perform_ritual(
        self,
        year: int,
        inventory: Any,
        currency: Any,
        *,
        player_effects: Any | None = None,
        guilds: Any | None = None,
    ) -> tuple[bool, str, str]:
        """Run the active seasonal festival's interactive ritual.

        Returns `(ok, player_message, chronicle_line)`.
        """
        from assets.professions.herbalism import HERB_BY_ID
        from core.player_effects import ActiveSpellEffect

        spec = self.active_festival()
        if spec is None:
            return False, "No seasonal festival is underway today.", ""
        key = f"{int(year)}:{spec.festival_id}"
        if key in self.completed_rituals:
            return False, f"You already took part in this year's {spec.name} ritual.", ""

        if spec.festival_id == "spring_planting":
            # Consume 1 common non-shiny herb -> grant a Festival Seed for Bramwell's garden
            for bag in inventory.bags:
                for idx, it in enumerate(bag.slots):
                    if it is None or getattr(it, "equipped", False):
                        continue
                    iid = str(getattr(it, "item_id", ""))
                    herb = HERB_BY_ID.get(iid[4:]) if (iid.startswith("ing_") and not iid.endswith("_shiny")) else None
                    if herb is not None and herb.rarity == "common" and it.quantity > 0:
                        it.quantity -= 1
                        if it.quantity <= 0:
                            bag.remove(idx)
                        self.completed_rituals.add(key)
                        self.festival_seed_ready = True
                        return (
                            True,
                            f"Traded {herb.name} for a Spring Festival Seed! Plant it in Bramwell's garden for a guaranteed uncommon/rare crop.",
                            f"You traded a {herb.name} for Bramwell's Spring Festival Seed.",
                        )
            return False, "Bring any common herb in your pack to trade for a Festival Seed.", ""

        if spec.festival_id == "midsummer_anglers":
            if self.midsummer_year != int(year) or self.midsummer_best_cm <= 0.0:
                return False, "Catch a fish during the Midsummer Angler's Moot first, then return to weigh it in!", ""
            prize = min(350, max(120, int(100 + self.midsummer_best_cm * 2.5)))
            currency.add(prize)
            if guilds is not None and hasattr(guilds, "note_player_deed"):
                guilds.note_player_deed(15.0)
            self.completed_rituals.add(key)
            return (
                True,
                f"Weighed in {self.midsummer_best_fish} ({self.midsummer_best_cm:.1f} cm)! Won {prize}c and +15 Guild Deeds!",
                f"Weighed in a {self.midsummer_best_cm:.1f} cm {self.midsummer_best_fish} at the Midsummer Angler's Moot for {prize}c.",
            )

        if spec.festival_id == "autumn_harvest":
            # Accept any cooked dish OR 2 non-shiny herbs
            consumed_name = ""
            for bag in inventory.bags:
                for idx, it in enumerate(bag.slots):
                    if it is None or getattr(it, "equipped", False):
                        continue
                    iid = str(getattr(it, "item_id", ""))
                    if iid.startswith("dish_") and it.quantity > 0:
                        consumed_name = it.name
                        it.quantity -= 1
                        if it.quantity <= 0:
                            bag.remove(idx)
                        break
                if consumed_name:
                    break
            if not consumed_name:
                # Try 2 herbs
                herb_slots: list[tuple[Any, int, Any]] = []
                total_h = 0
                for bag in inventory.bags:
                    for idx, it in enumerate(bag.slots):
                        if it is None or getattr(it, "equipped", False):
                            continue
                        iid = str(getattr(it, "item_id", ""))
                        if iid.startswith("ing_") and HERB_BY_ID.get(iid[4:].removesuffix("_shiny")) is not None:
                            herb_slots.append((bag, idx, it))
                            total_h += int(it.quantity)
                if total_h < 2:
                    return False, "Bring a cooked dish or 2 herbs to contribute to the Autumn Tasting Table.", ""
                need = 2
                for bag, idx, it in herb_slots:
                    take = min(need, int(it.quantity))
                    it.quantity -= take
                    if it.quantity <= 0:
                        bag.remove(idx)
                    need -= take
                    if need <= 0:
                        break
                consumed_name = "fresh herbs"
            self.completed_rituals.add(key)
            if player_effects is not None and hasattr(player_effects, "apply_potion"):
                player_effects.apply_potion(
                    ActiveSpellEffect(
                        spell_id="festival_autumn_feast",
                        name="Autumn Harvest Feast",
                        effect_type="buff",
                        remaining_s=600.0,
                        duration_s=600.0,
                        color_rgb=(236, 168, 72),
                        core_rgb=(255, 226, 152),
                        icon_style="green_cross",
                        is_potion=True,
                        stack_group="festival",
                        stat_deltas={"strength": 2, "dexterity": 2, "magic": 2, "vitality": 2},
                        shiny_bonus=0.04,
                    )
                )
            return (
                True,
                f"Contributed {consumed_name} to the Autumn Tasting Table! Granted Autumn Harvest Feast (+2 all stats, 10m).",
                f"Shared {consumed_name} at Pinecrest's Autumn Harvest Faire tasting table.",
            )

        if spec.festival_id == "midwinter_hearth":
            # Accept 1 wood_* log OR 1 herb
            consumed_name = ""
            for bag in inventory.bags:
                for idx, it in enumerate(bag.slots):
                    if it is None or getattr(it, "equipped", False):
                        continue
                    iid = str(getattr(it, "item_id", ""))
                    if (iid.startswith("wood_") or (iid.startswith("ing_") and HERB_BY_ID.get(iid[4:].removesuffix("_shiny")) is not None)) and it.quantity > 0:
                        consumed_name = it.name
                        it.quantity -= 1
                        if it.quantity <= 0:
                            bag.remove(idx)
                        break
                if consumed_name:
                    break
            if not consumed_name:
                return False, "Bring a piece of timber or an aromatic herb to toss onto the Midwinter Hearth.", ""
            self.completed_rituals.add(key)
            if player_effects is not None and hasattr(player_effects, "apply_potion"):
                player_effects.apply_potion(
                    ActiveSpellEffect(
                        spell_id="festival_midwinter_hearth",
                        name="Hearthfire Warmth",
                        effect_type="buff",
                        remaining_s=600.0,
                        duration_s=600.0,
                        color_rgb=(255, 134, 62),
                        core_rgb=(255, 224, 138),
                        icon_style="blue_cross",
                        is_potion=True,
                        stack_group="festival",
                        shiny_bonus=0.08,
                        regen_tick_hp=2,
                        regen_tick_interval=5.0,
                    )
                )
            return (
                True,
                f"Tossed {consumed_name} onto Pinecrest's fire! Granted Hearthfire Warmth (+8% shiny luck & gentle warmth, 10m).",
                f"Tossed {consumed_name} into the hearth during Midwinter Hearth Night.",
            )

        return False, "Unknown festival ritual.", ""

    def active_festival(self) -> FestivalSpec | None:
        return FESTIVAL_BY_ID.get(self.active_festival_id)

    def tavern_stake_multiplier(self) -> float:
        spec = self.active_festival()
        return spec.tavern_stake_mult if spec is not None else 1.0

    def festival_for_day(self, day_of_year: int) -> FestivalSpec | None:
        d = int(day_of_year) % 100
        for spec in FESTIVAL_SPECS:
            if spec.start_day <= d < spec.start_day + spec.duration_days:
                return spec
        return None

    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        calendar: Any | None = None,
        market: Any | None = None,
    ) -> list[str]:
        """Update active festival from `calendar` and apply gentle market demand nudges. Returns Chronicle lines."""
        if dt_game_hours <= 0.0 or calendar is None:
            return []
        day = int(getattr(calendar, "day", 0))
        year = int(getattr(calendar, "year", 0))
        spec = self.festival_for_day(day)
        lines: list[str] = []
        if spec is None:
            self.active_festival_id = ""
            return []

        self.active_festival_id = spec.festival_id
        key = f"{year}:{spec.festival_id}"
        if key != self._last_announced_key:
            self._last_announced_key = key
            lines.append(f"The {spec.name} has begun across the realm!")

        # Festival crowds buy a share of the usual stock every hour, down to a floor that keeps prices in bounds
        if market is not None and hasattr(market, "goods"):
            hours = min(48.0, float(dt_game_hours))
            for good in spec.demand_goods:
                g = market.goods[good]
                floor = GOOD_TARGET[good] * FESTIVAL_STOCK_FLOOR
                if g.stock > floor:
                    g.stock = max(floor, g.stock - GOOD_TARGET[good] * FESTIVAL_DRAW_PER_HOUR * hours)
        return lines

    def sample_rumor(self, rng: random.Random | None = None, *, calendar: Any | None = None) -> str | None:
        spec = self.active_festival()
        if spec is not None:
            return spec.rumor
        if calendar is not None:
            day = int(getattr(calendar, "day", 0)) % 100
            for f in FESTIVAL_SPECS:
                diff = (f.start_day - day) % 100
                if 1 <= diff <= 4:
                    return f"folk are already hanging ribbons for the {f.name} in {diff} days"
        return None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "active": self.active_festival_id,
            "announced": self._last_announced_key,
        }
        if self.completed_rituals:
            out["rituals"] = sorted(self.completed_rituals)[-24:]
        if self.midsummer_best_cm > 0.0:
            out["mb_cm"] = round(self.midsummer_best_cm, 1)
            out["mb_f"] = self.midsummer_best_fish
            out["mb_y"] = self.midsummer_year
        if self.festival_seed_ready:
            out["seed"] = True
        return out

    def load_dict(self, data: Any) -> None:
        self.active_festival_id = ""
        self._last_announced_key = ""
        self.completed_rituals = set()
        self.midsummer_best_cm = 0.0
        self.midsummer_best_fish = ""
        self.midsummer_year = -1
        self.festival_seed_ready = False
        if not isinstance(data, dict):
            return
        aid = str(data.get("active", ""))
        self.active_festival_id = aid if aid in FESTIVAL_BY_ID else ""
        self._last_announced_key = str(data.get("announced", ""))
        self.completed_rituals = {str(k) for k in (data.get("rituals") or [])}
        try:
            self.midsummer_best_cm = max(0.0, float(data.get("mb_cm", 0.0)))
            self.midsummer_best_fish = str(data.get("mb_f", ""))
            self.midsummer_year = int(data.get("mb_y", -1))
            self.festival_seed_ready = bool(data.get("seed", False))
        except (TypeError, ValueError):
            self.midsummer_best_cm = 0.0
            self.midsummer_best_fish = ""
            self.midsummer_year = -1
            self.festival_seed_ready = False
