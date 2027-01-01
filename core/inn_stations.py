"""Zero-GPU Passive Inn Refining Stations (`core/inn_stations.py`).

Owned by `EmergenceManager.inn_stations` and ticked hourly against `profile.inn_stash`
once the player owns the permanent room at The Pinecrest Inn (25,000c). Once purchased
from Bramwell, each station appears as a visible prop behind The Pinecrest Inn:
- **Herb Drying Rack** (1,500c + 5x herbs): every 12h, cures 2 normal herbs in the stash -> 1 Shiny herb.
- **Elixir Aging Cask** (2,500c + 5x herbs): every 18h, ages 1 Draught (`_d`) -> Tincture (`_t`) or Tincture (`_t`) -> Elixir (`_e`),
  using up the same stashed herbs / catalyst as the vendor service (`core.vendor_services.AGING_STEPS`), with no fee.
- **Smelting Crucible** (3,000c + 5x ore): every 16h, refines 3 normal mined ores in the stash -> 1 Shiny mineral.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from assets.items import get_item, make_inventory_item
from core.work_orders import _consume_raw_from_inventory, _count_raw_in_inventory


@dataclass(frozen=True)
class InnStationSpec:
    station_id: str
    name: str
    cost_copper: int
    raw_good: str          # "herbs" | "ore"
    raw_qty: int
    interval_hours: float
    blurb: str


INN_STATIONS: tuple[InnStationSpec, ...] = (
    InnStationSpec(
        "herb_rack",
        "Herb Drying Rack",
        cost_copper=1500,
        raw_good="herbs",
        raw_qty=5,
        interval_hours=12.0,
        blurb="Cures 2 stashed herbs into 1 Shiny herb every 12h.",
    ),
    InnStationSpec(
        "aging_cask",
        "Elixir Aging Cask",
        cost_copper=2500,
        raw_good="herbs",
        raw_qty=5,
        interval_hours=18.0,
        blurb="Every 18h ages 1 potion: Draught->Tincture (2 herbs) or Tincture->Elixir (4 herbs + Fen Dew).",
    ),
    InnStationSpec(
        "smelting_crucible",
        "Smelting Crucible",
        cost_copper=3000,
        raw_good="ore",
        raw_qty=5,
        interval_hours=16.0,
        blurb="Refines 3 stashed ores into 1 Shiny mineral every 16h.",
    ),
    InnStationSpec(
        "apiary_hive",
        "Apiary Beehive",
        cost_copper=1800,
        raw_good="wood",
        raw_qty=4,
        interval_hours=36.0,
        blurb="Produces 1x Wild Honeycomb every 36h (30% faster while a blooming herb grows in Bramwell's garden).",
    ),
)

APIARY_BLOOM_SPEED_MULT: float = 1.30  # 30% faster honeycomb production when a blooming herb grows nearby

_AGE_UP: tuple[tuple[str, str], ...] = (("_d_q", "_t_q"), ("_t_q", "_e_q"), ("_d", "_t"), ("_t", "_e"))


def aged_potion_id(item_id: str) -> str | None:
    """Next tier of a brewed potion id (`pot_*_d` -> `_t` -> `_e`, Quintessence preserved); None when not agable."""
    if not str(item_id).startswith("pot_"):
        return None
    for old, new in _AGE_UP:
        if item_id.endswith(old):
            return item_id[: -len(old)] + new
    return None


STATION_BY_ID: dict[str, InnStationSpec] = {s.station_id: s for s in INN_STATIONS}


class InnStationsSim:
    """Hourly passive refining stations operating on the player's Pinecrest Inn stash."""

    def __init__(self) -> None:
        self.unlocked: set[str] = set()
        self.accums: dict[str, float] = {}
        self.total_refined: int = 0

    def is_unlocked(self, station_id: str) -> bool:
        return station_id in self.unlocked

    def next_locked(self) -> InnStationSpec | None:
        for spec in INN_STATIONS:
            if spec.station_id not in self.unlocked:
                return spec
        return None

    def unlock_station(
        self,
        station_id: str,
        inventory: Any,
        currency: Any,
    ) -> tuple[bool, str]:
        spec = STATION_BY_ID.get(station_id)
        if spec is None:
            return False, "Unknown room station."
        if station_id in self.unlocked:
            return False, f"{spec.name} is already installed in your room."
        if not currency.can_afford(spec.cost_copper):
            return False, f"Installing {spec.name} requires {spec.cost_copper}c."
        have = _count_raw_in_inventory(inventory)
        if have.get(spec.raw_good, 0) < spec.raw_qty:
            return False, f"Installing {spec.name} requires {spec.raw_qty}x {spec.raw_good} in your pack."
        ok, _fair, _sh = _consume_raw_from_inventory(inventory, spec.raw_good, spec.raw_qty)
        if not ok:
            return False, f"Missing {spec.raw_qty}x {spec.raw_good}."
        currency.spend(spec.cost_copper)
        self.unlocked.add(station_id)
        self.accums[station_id] = 0.0
        return True, f"Installed {spec.name} behind The Pinecrest Inn! ({spec.blurb})"

    def status_summary(self) -> str:
        if not self.unlocked:
            nxt = self.next_locked()
            return f"No inn stations installed yet. Next: {nxt.name} ({nxt.cost_copper}c + {nxt.raw_qty}x {nxt.raw_good})."
        names = [STATION_BY_ID[sid].name for sid in sorted(self.unlocked) if sid in STATION_BY_ID]
        nxt = self.next_locked()
        tail = f" Next: {nxt.name} ({nxt.cost_copper}c + {nxt.raw_qty}x {nxt.raw_good})." if nxt else f" All {len(INN_STATIONS)} stations active!"
        return f"Active inn stations: {', '.join(names)} (refined {self.total_refined}x).{tail}"

    def tick_hours(
        self,
        dt_game_hours: float,
        inn_stash: Any | None,
        *,
        bloom_boost: bool = False,
    ) -> list[str]:
        """Advance unlocked stations; refine items in `inn_stash` when an interval elapses."""
        dt = max(0.0, float(dt_game_hours))
        if dt <= 0.0 or inn_stash is None or not self.unlocked:
            return []
        notices: list[str] = []
        for spec in INN_STATIONS:
            sid = spec.station_id
            if sid not in self.unlocked:
                continue
            step_dt = dt * APIARY_BLOOM_SPEED_MULT if (sid == "apiary_hive" and bloom_boost) else dt
            acc = self.accums.get(sid, 0.0) + step_dt
            while acc >= spec.interval_hours:
                acc -= spec.interval_hours
                line = self._run_station_once(sid, inn_stash)
                if line:
                    self.total_refined += 1
                    notices.append(line)
                else:
                    # Keep accumulator capped when stash has no matching inputs or is full
                    acc = min(acc, spec.interval_hours * 0.5)
                    break
            self.accums[sid] = acc
        return notices

    def _run_station_once(self, station_id: str, stash: Any) -> str | None:
        if station_id == "herb_rack":
            return self._refine_stack(stash, prefix="ing_", subtype="herb", need=2, suffix="_shiny", verb="Herb Drying Rack cured")
        if station_id == "smelting_crucible":
            return self._refine_stack(stash, prefix="min_", subtype="mineral", need=3, suffix="_shiny", verb="Smelting Crucible refined")
        if station_id == "aging_cask":
            return self._age_potion(stash)
        if station_id == "apiary_hive":
            return self._produce_honeycomb(stash)
        return None

    def _produce_honeycomb(self, stash: Any) -> str | None:
        if get_item("rg_honeycomb") is None:
            return None
        out_item = make_inventory_item("rg_honeycomb", quantity=1)
        if stash.add_item(out_item) is None:
            return None
        return f"Apiary Beehive yielded 1x {out_item.name} into your inn stash."

    def _refine_stack(
        self,
        stash: Any,
        *,
        prefix: str,
        subtype: str,
        need: int,
        suffix: str,
        verb: str,
    ) -> str | None:
        for bag in getattr(stash, "bags", ()):
            for idx, it in enumerate(bag.slots):
                if it is None or getattr(it, "equipped", False):
                    continue
                iid = str(getattr(it, "item_id", ""))
                if not iid.startswith(prefix) or iid.endswith(suffix):
                    continue
                if str(getattr(it, "subtype", "")).lower() != subtype:
                    continue
                if int(getattr(it, "quantity", 0)) < need:
                    continue
                out_id = f"{iid}{suffix}"
                if get_item(out_id) is None:
                    continue
                out_item = make_inventory_item(out_id, quantity=1)
                in_name = it.name
                if it.quantity == need:
                    bag.remove(idx)
                    if stash.add_item(out_item) is None:
                        bag.set(idx, it)
                        return None
                else:
                    if stash.add_item(out_item) is None:
                        return None
                    it.quantity -= need
                return f"{verb} {need}x {in_name} into {out_item.name}."
        return None

    def _age_potion(self, stash: Any) -> str | None:
        """Mature the first potion whose ingredients are also stashed (vendor recipe, minus the coin fee)."""
        from core.vendor_services import AGING_STEPS, _catalyst_count, _consume_catalyst, _tier_of

        for bag in getattr(stash, "bags", ()):
            for idx, it in enumerate(bag.slots):
                if it is None or getattr(it, "equipped", False):
                    continue
                iid = str(getattr(it, "item_id", ""))
                if not iid.startswith("pot_"):
                    continue
                out_id = aged_potion_id(iid)
                if out_id is None or get_item(out_id) is None:
                    continue
                step = AGING_STEPS.get(_tier_of(iid))
                if step is None or _count_raw_in_inventory(stash).get("herbs", 0) < step.herbs:
                    continue
                if step.catalyst_id is not None and _catalyst_count(stash, step.catalyst_id) < 1:
                    continue
                out_item = make_inventory_item(out_id, quantity=1)
                in_name = it.name
                if it.quantity == 1:
                    bag.remove(idx)
                    if stash.add_item(out_item) is None:
                        bag.set(idx, it)
                        return None
                else:
                    if stash.add_item(out_item) is None:
                        return None
                    it.quantity -= 1
                _consume_raw_from_inventory(stash, "herbs", step.herbs)
                if step.catalyst_id is not None:
                    _consume_catalyst(stash, step.catalyst_id, 1)
                return f"Elixir Aging Cask matured {in_name} into {out_item.name}."
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "unlocked": sorted(self.unlocked),
            "accums": {k: round(float(v), 2) for k, v in self.accums.items() if k in self.unlocked},
            "total_refined": self.total_refined,
        }

    def load_dict(self, data: Any) -> None:
        self.unlocked = set()
        self.accums = {}
        self.total_refined = 0
        if not isinstance(data, dict):
            return
        try:
            self.unlocked = {str(s) for s in (data.get("unlocked") or []) if str(s) in STATION_BY_ID}
            raw_acc = data.get("accums") or {}
            if isinstance(raw_acc, dict):
                self.accums = {str(k): max(0.0, float(v)) for k, v in raw_acc.items() if str(k) in self.unlocked}
            self.total_refined = max(0, int(data.get("total_refined", 0)))
        except (TypeError, ValueError):
            self.unlocked, self.accums, self.total_refined = set(), {}, 0
