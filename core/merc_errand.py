"""Mercenary errands: paid quest turn-ins, auction house collection, and rent trips.

From the Mercenary sheet's Errands tab ([O]), the player can dispatch their hired mercenary to
handle available tasks (individually or bundled as a discounted package) for a fee. The mercenary
completes the task(s), then vanishes ("Be right back...") for a while. The model is removed from
the world, the mercenary health bar shows an hourglass in a different colour, and after the timer
expires the mercenary fades back in beside the player -- but only once the player is *outdoors*
(overworld). If the player is indoors/in a tomb when the timer ends, the errand waits (state
``waiting``) until they exit.

This module is pure logic (no Ursina) so it is unit-testable headless. `main.py` owns the state
(`Game._errand`), removes/restores the mercenary from the monster lists and drives the visuals; the
fade is exposed as `fade_scale` (applied by `assets/combat/visuals.py` `_apply_errand_fade` via `Monster.errand_fade`: stealth-style ghosting to invisibility).

Persistence: the mercenary itself stays in `profile.mercenary_data` (written from `errand.merc`);
`profile.merc_errand` only stores the timer/state (see `to_dict` / `from_dict`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

FADE_S: float = 1.4  # fade-out / fade-in duration (seconds)
BASE_DURATION_S: float = 60.0  # base duration for a standard single-stop town errand
PER_UNIT_DURATION_S: float = 30.0  # extra time per additional non-quest item/unit handled
QUEST_BASE_DURATION_S: float = 120.0  # turning in quests takes longer than routine town errands
PER_QUEST_DURATION_S: float = 60.0  # extra time per additional quest turned in
PER_ERRAND_STOP_S: float = 45.0  # extra travel/handling time per additional errand type bundled
FEE_FRACTION: float = 0.25  # of each quest's copper reward
MIN_FEE_PER_QUEST: int = 20  # copper
AUCTION_FEE_FRACTION: float = 0.10  # of pending auction copper proceeds/refunds
AUCTION_FEE_PER_ITEM: int = 20  # copper per pending auction item claim
MIN_FEE_AUCTION: int = 20  # minimum copper fee for an auction collection errand
PACKAGE_FEE_DISCOUNT: float = 0.20  # 20% fee discount when bundling 2+ errands in one trip
SINGLE_KINDS: tuple[str, ...] = ("quests", "auction", "rent", "jobs")
VALID_KINDS: tuple[str, ...] = ("quests", "auction", "rent", "jobs", "all")

LEAVING = "leaving"
AWAY = "away"
WAITING = "waiting"  # timer done; holding until the player is outdoors
RETURNING = "returning"

OUTDOOR_ZONE = "overworld"


@dataclass(frozen=True)
class ErrandOption:
    """One dispatchable option rendered on the Mercenary sheet's Errands tab."""

    key: str  # "quests", "auction", "rent", or "all"
    title: str
    cost_copper: int  # total copper paid by the player (errand fee, plus rent when applicable)
    fee_copper: int  # mercenary's fee portion
    subtitle: str
    enabled: bool
    is_package: bool = False


def errand_fee(reward_coppers: list[int] | tuple[int, ...]) -> int:
    """Total copper fee for turning in quests that pay `reward_coppers` each."""
    return sum(max(MIN_FEE_PER_QUEST, int(round(max(0, int(r)) * FEE_FRACTION))) for r in reward_coppers)


def auction_claim_summary(claims: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None) -> tuple[int, int, int]:
    """Return `(copper_total, item_count, slots_needed)` for pending Auction House claims."""
    copper_total = 0
    item_count = 0
    slots_needed = 0
    for c in claims or ():
        if not isinstance(c, dict):
            continue
        kind = c.get("kind")
        if kind == "copper":
            copper_total += max(0, int(c.get("amount", 0) or 0))
        elif kind == "item" and isinstance(c.get("item"), dict):
            item_count += 1
            item_d = c["item"]
            qty = max(1, int(item_d.get("quantity", 1) or 1))
            if bool(item_d.get("stackable", False)):
                slots_needed += (qty + 98) // 99
            else:
                slots_needed += 1
    return copper_total, item_count, slots_needed


def auction_errand_fee(claims: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None) -> int:
    """Copper fee for sending the mercenary to collect pending Auction House profits & items."""
    copper_total, item_count, _slots = auction_claim_summary(claims)
    if copper_total <= 0 and item_count <= 0:
        return 0
    raw = int(round(copper_total * AUCTION_FEE_FRACTION)) + AUCTION_FEE_PER_ITEM * item_count
    return max(MIN_FEE_AUCTION, raw)


def _item_dict_slots(item_d: Any) -> int:
    if not isinstance(item_d, dict):
        return 0
    qty = max(1, int(item_d.get("quantity", 1) or 1))
    if bool(item_d.get("stackable", False)):
        return (qty + 98) // 99
    return 1


def jobs_claim_summary(work_orders: Any, caravans: Any) -> tuple[int, int, int, int, int]:
    """Return `(ready_orders, ready_supply, ready_caravan, copper_total, slots_needed)` for ready vendor jobs."""
    ready_orders = 0
    ready_supply = 0
    ready_caravan = 0
    copper_total = 0
    slots_needed = 0

    for order in getattr(work_orders, "orders", ()) or ():
        if getattr(order, "status", "") == "ready" and isinstance(getattr(order, "item_dict", None), dict):
            ready_orders += 1
            slots_needed += _item_dict_slots(order.item_dict)

    sr = getattr(caravans, "supply_run", None)
    if sr is not None and getattr(sr, "status", "") == "ready":
        ready_supply = 1
        copper_total += max(0, int(getattr(sr, "payout_copper", 0) or 0))
        for raw_it in getattr(sr, "items", ()) or ():
            slots_needed += _item_dict_slots(raw_it)

    cv = getattr(caravans, "caravan", None)
    if cv is not None and getattr(cv, "status", "") == "ready":
        ready_caravan = 1
        copper_total += max(0, int(getattr(cv, "payout_copper", 0) or 0))
        for raw_it in getattr(cv, "items", ()) or ():
            slots_needed += _item_dict_slots(raw_it)

    return ready_orders, ready_supply, ready_caravan, copper_total, slots_needed


def jobs_errand_fee(work_orders: Any, caravans: Any) -> int:
    """Copper fee for sending the mercenary to retrieve ready commissions, supply runs, and caravans."""
    ready_orders, ready_supply, ready_caravan, copper_total, slots_needed = jobs_claim_summary(work_orders, caravans)
    if ready_orders <= 0 and ready_supply <= 0 and ready_caravan <= 0:
        return 0
    raw = int(round(copper_total * AUCTION_FEE_FRACTION)) + AUCTION_FEE_PER_ITEM * (ready_orders + ready_supply + max(0, slots_needed - ready_orders - ready_supply))
    if ready_caravan > 0 and copper_total <= 0:
        raw += AUCTION_FEE_PER_ITEM
    return max(MIN_FEE_AUCTION, raw)


def package_errand_fee(task_fees: list[int] | tuple[int, ...]) -> int:
    """Bundled mercenary fee when dispatching multiple errands in one trip (discounted)."""
    fees = [max(0, int(f)) for f in task_fees if int(f) > 0]
    if len(fees) <= 1:
        return sum(fees)
    return max(MIN_FEE_PER_QUEST, int(round(sum(fees) * (1.0 - PACKAGE_FEE_DISCOUNT))))


def merc_free_bag_slots(merc: Any) -> int:
    """Number of free backpack slots on `merc` (excluding off-grid equipped paper-doll gear)."""
    inv = getattr(merc, "inventory", None)
    if inv is None:
        return 0
    return max(0, int(inv.visible_capacity) - int(inv.used_slots))


def errand_duration(
    quest_count: int,
    *,
    kind: str = "quests",
    tasks: tuple[str, ...] | list[str] | None = None,
    other_units: int = 0,
) -> float:
    """Compute away duration in seconds.

    Quest turn-ins take longer than standard town errands (`QUEST_BASE_DURATION_S` plus
    `PER_QUEST_DURATION_S` for each additional quest), and total time continues increasing
    without a hard ceiling as more quests, units, and distinct errand stops are bundled.
    """
    resolved_tasks = (
        tuple(t for t in tasks if t in SINGLE_KINDS)
        if tasks is not None
        else (SINGLE_KINDS if kind == "all" else (kind,))
    )
    if not resolved_tasks:
        resolved_tasks = (kind,)
    extra_units = max(0, int(other_units))
    if "quests" in resolved_tasks:
        q_count = max(1, int(quest_count))
        extra_stops = sum(1 for t in resolved_tasks if t != "quests")
        return (
            QUEST_BASE_DURATION_S
            + PER_QUEST_DURATION_S * (q_count - 1)
            + PER_ERRAND_STOP_S * extra_stops
            + PER_UNIT_DURATION_S * extra_units
        )
    total_units = max(1, max(0, int(quest_count)) + extra_units)
    extra_stops = max(0, len(resolved_tasks) - 1)
    return BASE_DURATION_S + PER_UNIT_DURATION_S * (total_units - 1) + PER_ERRAND_STOP_S * extra_stops


def in_combat(merc: Any, monsters: Any) -> bool:
    """True while the mercenary or any hostile is engaged in a fight (errands cannot start then)."""
    if getattr(merc, "engaged", False):
        return True
    return any(
        m.alive
        and not m.removed
        and not m.is_player_ally
        and m.family != "destructible"
        and not m.never_engages
        and m.engaged
        for m in (monsters or ())
    )


def is_outdoors(zone_id: str) -> bool:
    return zone_id == OUTDOOR_ZONE


def format_clock(seconds: float) -> str:
    s = max(0, int(seconds + 0.999))
    return f"{s // 60}:{s % 60:02d}"


@dataclass
class MercErrand:
    """One in-flight errand. `merc` is the live Mercenary object (not in any monster list while away)."""

    merc: Any
    total_s: float
    remaining_s: float
    fee: int = 0
    quest_count: int = 0
    state: str = LEAVING
    fade_t: float = 0.0  # seconds elapsed within the current leaving/returning fade
    departing: bool = False  # unpaid wages: fade out for good (never persisted as an errand)
    kind: str = "quests"  # "quests", "auction", "rent", or "all"
    tasks: tuple[str, ...] = ()  # concrete task keys to complete upon return ("quests", "auction", "rent")
    rent_copper: int = 0  # prepaid rent principal carried to Bramwell (refunded if unused)

    def __post_init__(self) -> None:
        if not self.tasks and not self.departing:
            self.tasks = SINGLE_KINDS if self.kind == "all" else (self.kind,)

    @classmethod
    def depart(cls, merc: Any) -> "MercErrand":
        """A one-way fade-out (`core.merc_wages`): the caller drops the errand on the ``"gone"`` event."""
        return cls(merc=merc, total_s=0.0, remaining_s=0.0, departing=True)

    @classmethod
    def start(
        cls,
        merc: Any,
        quest_count: int,
        fee: int,
        kind: str = "quests",
        *,
        tasks: tuple[str, ...] | list[str] | None = None,
        other_units: int = 0,
        rent_copper: int = 0,
    ) -> "MercErrand":
        resolved_tasks = (
            tuple(t for t in tasks if t in SINGLE_KINDS)
            if tasks is not None
            else (SINGLE_KINDS if kind == "all" else (kind,))
        )
        dur = errand_duration(quest_count, kind=kind, tasks=resolved_tasks, other_units=other_units)
        return cls(
            merc=merc,
            total_s=dur,
            remaining_s=dur,
            fee=int(fee),
            quest_count=int(quest_count),
            kind=kind,
            tasks=resolved_tasks,
            rent_copper=max(0, int(rent_copper)),
        )

    # --- queries -------------------------------------------------------------------------
    @property
    def merc_in_world(self) -> bool:
        """True while the mercenary model should exist (fading out or fading back in)."""
        return self.state in (LEAVING, RETURNING)

    @property
    def fade_scale(self) -> float:
        """Visibility 1.0 -> 0.0 while leaving (ghosts out like Vex's stealth), 0.0 -> 1.0 while returning."""
        p = max(0.0, min(1.0, self.fade_t / FADE_S))
        if self.state == LEAVING:
            return 1.0 - p
        if self.state == RETURNING:
            return p
        return 1.0

    @property
    def progress(self) -> float:
        """0..1 completion of the away timer (1.0 once waiting/returning)."""
        if self.state in (WAITING, RETURNING):
            return 1.0
        if self.total_s <= 0.0:
            return 1.0
        return max(0.0, min(1.0, 1.0 - self.remaining_s / self.total_s))

    def return_task_text(self) -> str:
        if self.kind == "rent":
            return "paying Bramwell"
        if self.kind == "auction":
            return "collecting from the Auction House"
        if self.kind == "jobs":
            return "collecting your commissions & runs"
        if self.kind == "all":
            return "running your errands"
        return "turning in your quests"

    def label(self, short_name: str) -> str:
        if self.state == WAITING:
            return f"{short_name} · Waiting for you outdoors"
        if self.state == RETURNING:
            return f"{short_name} · Returning..."
        return f"{short_name} · Errand {format_clock(self.remaining_s)}"

    # --- simulation ----------------------------------------------------------------------
    def tick(self, dt: float, zone_id: str) -> str | None:
        """Advance the errand by `dt` seconds. Returns an event name or None.

        Events: ``"gone"`` (fade-out finished: remove the model), ``"return"`` (timer done and player is
        outdoors: respawn the mercenary beside the player), ``"back"`` (fade-in finished: errand over).
        """
        dt = max(0.0, float(dt))
        if self.state == LEAVING:
            self.fade_t += dt
            if self.fade_t >= FADE_S:
                self.state = AWAY
                self.fade_t = 0.0
                return "gone"
            return None
        if self.state == AWAY:
            self.remaining_s = max(0.0, self.remaining_s - dt)
            if self.remaining_s > 0.0:
                return None
            self.state = WAITING
        if self.state == WAITING:
            if is_outdoors(zone_id):
                self.state = RETURNING
                self.fade_t = 0.0
                return "return"
            return None
        if self.state == RETURNING:
            self.fade_t += dt
            if self.fade_t >= FADE_S:
                return "back"
        return None

    # --- persistence ---------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        # A fade in progress is saved as its stable neighbour: leaving -> away, returning -> waiting.
        state = {LEAVING: AWAY, RETURNING: WAITING}.get(self.state, self.state)
        return {
            "state": state,
            "total_s": round(float(self.total_s), 2),
            "remaining_s": round(float(self.remaining_s), 2),
            "fee": int(self.fee),
            "quest_count": int(self.quest_count),
            "kind": self.kind,
            "tasks": list(self.tasks),
            "rent_copper": int(self.rent_copper),
        }

    @classmethod
    def from_dict(cls, data: Any, merc: Any) -> "MercErrand | None":
        if not isinstance(data, dict) or merc is None:
            return None
        state = data.get("state")
        if state not in (AWAY, WAITING):
            state = AWAY
        try:
            total = max(1.0, float(data.get("total_s", BASE_DURATION_S)))
            remaining = max(0.0, min(total, float(data.get("remaining_s", total))))
            kind = data.get("kind") if data.get("kind") in VALID_KINDS else "quests"
            raw_tasks = data.get("tasks")
            if isinstance(raw_tasks, list):
                tasks = tuple(str(t) for t in raw_tasks if str(t) in SINGLE_KINDS)
            else:
                tasks = SINGLE_KINDS if kind == "all" else (kind,)
            return cls(
                merc=merc,
                total_s=total,
                remaining_s=remaining if state == AWAY else 0.0,
                fee=max(0, int(data.get("fee", 0))),
                quest_count=max(0, int(data.get("quest_count", 0))),
                state=state,
                kind=kind,
                tasks=tasks,
                rent_copper=max(0, int(data.get("rent_copper", 0))),
            )
        except (TypeError, ValueError):
            return None
