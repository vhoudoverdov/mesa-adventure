"""Zero-GPU Mercenary Supply Runs & Regional Trade Caravans (`core/caravans.py`).

Owned by `EmergenceManager.caravans` and ticked hourly:
- **Supply Run** (180c, 4h): Dispatches scouts/off-duty mercs to gather `ore`, `herbs`, or `fish`.
  Yields scale with `core.ecology.EcologySim` pool abundance and record real harvest pressure.
- **Trade Caravan** (350c, 6h): Hauls regional goods between biomes and the Grand Merchant Faire.
  Profit scales with `core.market.MarketSim` price index; ambush/delay risk scales with
  `ecology.abundance("monster", "raiders")` and active `WeatherFrontsSim` storms. Having a
  hired mercenary cuts ambush risk in half.

Dispatched at Captain Vane (`shop_id == "faire_mercenaries"`).
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from assets.items import make_inventory_item
from core.inventory import InventoryItem

SUPPLY_RUN_FEE: int = 180
SUPPLY_RUN_HOURS: float = 4.0
CARAVAN_STAKE: int = 350
CARAVAN_HOURS: float = 6.0


@dataclass(frozen=True)
class CaravanRoute:
    route_id: str
    name: str
    biome: str
    good: str          # "ore" | "herbs" | "fish" | "hides" | "wood"
    base_payout: int


CARAVAN_ROUTES: tuple[CaravanRoute, ...] = (
    CaravanRoute("dwarven_ore", "Dwarven Ore Train", "dwarven", "ore", 470),
    CaravanRoute("alpine_herbs", "Alpine Herb Run", "alpine", "herbs", 460),
    CaravanRoute("coast_fish", "Coral Cove Fish Haul", "coast", "fish", 450),
    CaravanRoute("mesa_ore", "Red-Rock Copper Wagon", "mesa", "ore", 440),
    CaravanRoute("taiga_hides", "Taiga Pelt Sled", "taiga", "hides", 455),
    CaravanRoute("forest_timber", "Dark Forest Timber Wain", "dark_forest", "wood", 450),
)
ROUTE_BY_ID: dict[str, CaravanRoute] = {r.route_id: r for r in CARAVAN_ROUTES}

# A hide stack is one kind, mostly small pelts so a run is not a shortcut past hunting bears.
HIDE_CARGO_WEIGHTS: tuple[tuple[str, float], ...] = (
    ("hide_small_pelt", 0.70), ("hide_wolf_pelt", 0.22), ("hide_bear", 0.08),
)
WOOD_CARGO_WEIGHTS: tuple[tuple[str, float], ...] = (
    ("wood_pine", 0.68), ("wood_oak", 0.24), ("wood_ironwood", 0.08),
)


@dataclass
class ActiveDispatch:
    kind: str                  # "supply" | "caravan"
    route_id: str
    label: str
    hours_left: float
    has_escort: bool
    status: str = "active"     # "active" | "ready"
    payout_copper: int = 0
    items: list[dict[str, Any]] | None = None
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "route_id": self.route_id,
            "label": self.label,
            "hours_left": round(max(0.0, float(self.hours_left)), 2),
            "has_escort": bool(self.has_escort),
            "status": self.status,
            "payout_copper": int(self.payout_copper),
            "items": list(self.items or []),
            "summary": self.summary,
        }

    @classmethod
    def from_dict(cls, d: Any) -> ActiveDispatch | None:
        if not isinstance(d, dict):
            return None
        try:
            return cls(
                kind=str(d["kind"]),
                route_id=str(d.get("route_id", "")),
                label=str(d.get("label", "Dispatch")),
                hours_left=max(0.0, float(d.get("hours_left", 0.0))),
                has_escort=bool(d.get("has_escort", False)),
                status=str(d.get("status", "active")),
                payout_copper=max(0, int(d.get("payout_copper", 0))),
                items=[dict(x) for x in (d.get("items") or []) if isinstance(x, dict)],
                summary=str(d.get("summary", "")),
            )
        except (KeyError, TypeError, ValueError):
            return None


class CaravanSim:
    """Hourly supply-run and trade-caravan manager owned by `EmergenceManager`."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.supply_run: ActiveDispatch | None = None
        self.caravan: ActiveDispatch | None = None
        self.completed_runs: int = 0
        self.completed_caravans: int = 0
        # Cargo raiders made off with (drained hourly by `core.black_market.BlackMarketSim.collect_from_world`).
        self.seized: list[dict[str, Any]] = []
        self._ambushes: list[CaravanRoute] = []

    def pop_ambushes(self) -> list[CaravanRoute]:
        """Routes whose caravan was just ambushed (the wreck is left by `core/world_scars.py`)."""
        out, self._ambushes = self._ambushes, []
        return out

    def pop_seized(self) -> list[dict[str, Any]]:
        out, self.seized = self.seized, []
        return out

    def dispatch_supply_run(
        self,
        currency: Any,
        *,
        ecology: Any | None = None,
        has_escort: bool = False,
    ) -> tuple[bool, str]:
        if self.supply_run is not None:
            if self.supply_run.status == "ready":
                return False, "Collect your finished Supply Run first."
            return False, f"Supply Run already underway ({max(1, int(round(self.supply_run.hours_left)))}h left)."
        if not currency.can_afford(SUPPLY_RUN_FEE):
            return False, f"Dispatching a Supply Run costs {SUPPLY_RUN_FEE}c."
        currency.spend(SUPPLY_RUN_FEE)
        # Pick the route whose biome ecology is currently healthiest
        best = max(
            CARAVAN_ROUTES,
            key=lambda r: self._eco_abundance(ecology, r) + self.rng.random() * 0.25,
        )
        self.supply_run = ActiveDispatch(
            kind="supply",
            route_id=best.route_id,
            label=f"Supply Run ({best.name})",
            hours_left=SUPPLY_RUN_HOURS,
            has_escort=bool(has_escort),
        )
        return True, f"Dispatched {self.supply_run.label} ({int(SUPPLY_RUN_HOURS)}h) for {SUPPLY_RUN_FEE}c."

    def dispatch_caravan(
        self,
        currency: Any,
        *,
        market: Any | None = None,
        has_escort: bool = False,
        guilds: Any | None = None,
    ) -> tuple[bool, str]:
        if self.caravan is not None:
            if self.caravan.status == "ready":
                return False, "Collect your finished Trade Caravan first."
            return False, f"Trade Caravan already en route ({max(1, int(round(self.caravan.hours_left)))}h left)."
        stake = CARAVAN_STAKE
        if guilds is not None and hasattr(guilds, "active_champion_guild"):
            if guilds.active_champion_guild() == "wayfarers":
                stake = int(round(CARAVAN_STAKE * 0.90))
        if not currency.can_afford(stake):
            return False, f"Backing a Trade Caravan requires a {stake}c stake."
        currency.spend(stake)
        # Pick the route whose traded good has the strongest market price index
        goods = getattr(market, "goods", {}) if market is not None else {}
        best = max(
            CARAVAN_ROUTES,
            key=lambda r: float(getattr(goods.get(r.good), "index", 1.0)) + self.rng.random() * 0.12,
        )
        self.caravan = ActiveDispatch(
            kind="caravan",
            route_id=best.route_id,
            label=best.name,
            hours_left=CARAVAN_HOURS,
            has_escort=bool(has_escort),
        )
        escort_note = " (mercenary escort halves raider risk)" if has_escort else ""
        return True, f"Backed {best.name} ({int(CARAVAN_HOURS)}h) for {stake}c{escort_note}."

    def collect(self, kind: str, inventory: Any, currency: Any) -> tuple[bool, str]:
        disp = self.supply_run if kind == "supply" else self.caravan
        if disp is None:
            return False, "No dispatch to collect."
        if disp.status != "ready":
            return False, f"{disp.label} will return in ~{max(1, int(round(disp.hours_left)))}h."
        if disp.payout_copper > 0:
            currency.add(disp.payout_copper)
        leftover: list[dict[str, Any]] = []
        got_names: list[str] = []
        for raw in (disp.items or []):
            it = InventoryItem.from_dict(raw)
            if inventory.add_item(it) is not None:
                got_names.append(f"{it.quantity}x {it.name}")
            else:
                leftover.append(raw)
        disp.payout_copper = 0
        disp.items = leftover
        if leftover:
            return False, "Pack full — collected what fit; make room for the rest."
        summary = disp.summary or (
            "Collected: " + ", ".join(got_names) if got_names else f"{disp.label} settled."
        )
        if kind == "supply":
            self.supply_run = None
            self.completed_runs += 1
        else:
            self.caravan = None
            self.completed_caravans += 1
        return True, summary

    def tick_hours(
        self,
        dt_game_hours: float,
        *,
        market: Any | None = None,
        ecology: Any | None = None,
        weather_fronts: Any | None = None,
        living_dungeons: Any | None = None,
        frontier_outposts: Any | None = None,
        route_risk_mult: float = 1.0,
    ) -> list[str]:
        dt = max(0.0, float(dt_game_hours))
        if dt <= 0.0:
            return []
        notices: list[str] = []
        if self.supply_run is not None and self.supply_run.status == "active":
            self.supply_run.hours_left = max(0.0, self.supply_run.hours_left - dt)
            if self.supply_run.hours_left <= 0.0:
                notices.append(self._resolve_supply_run(self.supply_run, ecology=ecology))
        if self.caravan is not None and self.caravan.status == "active":
            self.caravan.hours_left = max(0.0, self.caravan.hours_left - dt)
            if self.caravan.hours_left <= 0.0:
                notices.append(
                    self._resolve_caravan(
                        self.caravan,
                        market=market,
                        ecology=ecology,
                        weather_fronts=weather_fronts,
                        living_dungeons=living_dungeons,
                        frontier_outposts=frontier_outposts,
                        route_risk_mult=route_risk_mult,
                    )
                )
        return notices

    def _eco_abundance(self, ecology: Any | None, route: CaravanRoute) -> float:
        if ecology is None or not hasattr(ecology, "abundance"):
            return 1.0
        if route.good == "ore":
            return float(ecology.abundance("mineral", "copper"))
        if route.good == "herbs":
            return float(ecology.abundance("herb", route.biome))
        if route.good == "hides":  # beasts: the small-game and predator pools
            return (float(ecology.abundance("monster", "frog")) + float(ecology.abundance("monster", "bear"))) * 0.5
        if route.good == "wood":
            return float(ecology.abundance("timber", route.biome))
        return float(ecology.abundance("fish", route.biome))

    def _cargo_item(self, route: CaravanRoute, qty: int, shiny: bool = False) -> InventoryItem:
        """One stack of `route`'s trade good (ore / herb / fish from the route's biome, hides, or wood)."""
        from assets.professions.fishing import FISH_CATALOG
        from assets.professions.herbalism import HERB_CATALOG
        from assets.professions.mining import MINERAL_CATALOG

        sfx = "_shiny" if shiny else ""
        if route.good == "hides":  # hides have no shiny form
            ids, weights = zip(*HIDE_CARGO_WEIGHTS)
            iid = self.rng.choices(ids, weights=weights, k=1)[0]
        elif route.good == "wood":  # timber has no shiny form
            ids, weights = zip(*WOOD_CARGO_WEIGHTS)
            iid = self.rng.choices(ids, weights=weights, k=1)[0]
        elif route.good == "ore":
            pool = [m for m in MINERAL_CATALOG if m.biome == route.biome] or list(MINERAL_CATALOG)
            iid = f"min_{self.rng.choice(pool).id}{sfx}"
        elif route.good == "herbs":
            pool = [h for h in HERB_CATALOG if h.biome == route.biome] or list(HERB_CATALOG)
            iid = f"ing_{self.rng.choice(pool).id}{sfx}"
        else:
            pool = [f for f in FISH_CATALOG if f.biome == route.biome] or [f for f in FISH_CATALOG if not f.tool_tier]
            iid = f"ing_{self.rng.choice(pool).id}{sfx}"
        return make_inventory_item(iid, quantity=qty)

    def _resolve_supply_run(self, disp: ActiveDispatch, *, ecology: Any | None) -> str:
        route = ROUTE_BY_ID.get(disp.route_id, CARAVAN_ROUTES[0])
        ab = self._eco_abundance(ecology, route)
        qty = max(2, min(7, int(round(3.5 * ab)) + (1 if disp.has_escort else 0)))
        shiny = self.rng.random() < (0.14 if disp.has_escort else 0.08)

        item = self._cargo_item(route, qty, shiny)
        if ecology is not None and hasattr(ecology, "note_npc_harvest"):
            ecology.note_npc_harvest(route.good, float(qty))
        disp.status = "ready"
        disp.hours_left = 0.0
        disp.items = [item.to_dict()]
        disp.summary = f"Supply Run returned with {qty}x {item.name}!"
        return f"Captain Vane's scouts returned from {route.name} with {qty}x {item.name}."

    def _resolve_caravan(
        self,
        disp: ActiveDispatch,
        *,
        market: Any | None,
        ecology: Any | None,
        weather_fronts: Any | None,
        living_dungeons: Any | None = None,
        frontier_outposts: Any | None = None,
        route_risk_mult: float = 1.0,
    ) -> str:
        route = ROUTE_BY_ID.get(disp.route_id, CARAVAN_ROUTES[0])
        goods = getattr(market, "goods", {}) if market is not None else {}
        idx = float(getattr(goods.get(route.good), "index", 1.0))

        raiders = float(ecology.abundance("monster", "raiders")) if (ecology is not None and hasattr(ecology, "abundance")) else 1.0
        storm_pen = 0.08 if (weather_fronts is not None and route.biome in weather_fronts.harsh_biomes()) else 0.0
        dungeon_pen = 0.0
        if living_dungeons is not None and hasattr(living_dungeons, "biome_infestation_pressure"):
            dungeon_pen = 0.08 * float(living_dungeons.biome_infestation_pressure(route.biome))
        risk = max(0.04, min(0.48, 0.12 * raiders + storm_pen + dungeon_pen))
        if frontier_outposts is not None and hasattr(frontier_outposts, "caravan_risk_multiplier"):
            risk = max(0.03, min(0.52, risk * float(frontier_outposts.caravan_risk_multiplier(route.route_id))))
        risk *= max(0.5, float(route_risk_mult))  # a fresh trail map helps the drivers pick their road
        if disp.has_escort:
            risk *= 0.5

        ambushed = self.rng.random() < risk
        if frontier_outposts is not None and hasattr(frontier_outposts, "note_caravan_outcome"):
            frontier_outposts.note_caravan_outcome(route.route_id, ambushed=ambushed)

        if ambushed:
            self._ambushes.append(route)
            # Raiders or storm took a cut; return partial salvage of stake
            payout = max(120, int(round(CARAVAN_STAKE * (0.65 if disp.has_escort else 0.50))))
            disp.summary = f"{route.name} hit trouble on the road — recovered {payout}c."
            notice = f"{route.name} ran into raiders/weather and salvaged {payout}c."
            if len(self.seized) < 4:  # the raiders' haul: the fence picks it up (`black_market.collect_from_world`)
                haul = self._cargo_item(route, self.rng.randint(2, 4))
                self.seized.append({"item": haul.to_dict(), "route": route.name})
        else:
            payout = max(CARAVAN_STAKE + 40, int(round(route.base_payout * idx)))
            if route.good in goods:
                goods[route.good].stock += 3.0
            disp.summary = f"{route.name} arrived safely! Collected {payout}c."
            notice = f"{route.name} reached the Faire safely ({payout}c payout, {route.good} stocked)."

        disp.status = "ready"
        disp.hours_left = 0.0
        disp.payout_copper = payout
        disp.items = []
        return notice

    def to_dict(self) -> dict[str, Any]:
        return {
            "supply_run": self.supply_run.to_dict() if self.supply_run is not None else None,
            "caravan": self.caravan.to_dict() if self.caravan is not None else None,
            "completed_runs": self.completed_runs,
            "completed_caravans": self.completed_caravans,
        }

    def load_dict(self, data: Any) -> None:
        self.supply_run = None
        self.caravan = None
        self.completed_runs = 0
        self.completed_caravans = 0
        if not isinstance(data, dict):
            return
        self.supply_run = ActiveDispatch.from_dict(data.get("supply_run"))
        self.caravan = ActiveDispatch.from_dict(data.get("caravan"))
        self.completed_runs = max(0, int(data.get("completed_runs", 0)))
        self.completed_caravans = max(0, int(data.get("completed_caravans", 0)))
