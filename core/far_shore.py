"""The lost chart that opens the way to the Far Shore (engine-independent).

Orlan cannot sail south without their chart of the reef passage. The Drowned Abbot holds it. Handing it to Orlan
(either post) unlocks the voyage for good. Saves written before this existed are owed the chart and get it as soon
as the pack has a free slot.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

CHART_ITEM_ID = "quest_sea_chart"
CHART_HOLDER_SPECIES = "drowned_abbot"
ORLAN_IDS: tuple[str, ...] = ("coral_navigator_orlan", "farshore_navigator_orlan")
FAR_ORLAN_ID = "farshore_navigator_orlan"


@dataclass
class FarShoreState:
    chart_owed: bool = False  # due to the player, waiting for a free slot
    chart_found: bool = False  # received once; never granted again
    unlocked: bool = False

    def to_dict(self) -> dict[str, bool]:
        return {"chart_owed": self.chart_owed, "chart_found": self.chart_found, "unlocked": self.unlocked}

    @classmethod
    def from_save(cls, data: Any) -> "FarShoreState":
        """`data` is the save's `far_shore` entry; `None` marks a save older than the expansion."""
        if not isinstance(data, dict):
            return cls(chart_owed=True)
        return cls(bool(data.get("chart_owed")), bool(data.get("chart_found")), bool(data.get("unlocked")))


def _slots(inventory: Any):
    for bag in inventory.bags:
        for idx, item in enumerate(bag.slots):
            if item is not None and item.item_id == CHART_ITEM_ID:
                yield bag, idx


def has_chart(inventory: Any) -> bool:
    return next(_slots(inventory), None) is not None


def deliver_chart(state: FarShoreState, inventory: Any) -> bool:
    """Put an owed chart in the pack. False when nothing is owed or there is no room (it stays owed)."""
    if not state.chart_owed or state.chart_found or state.unlocked:
        return False
    from assets.items.quest_items import quest_item_catalog

    if inventory.add_item(quest_item_catalog()[CHART_ITEM_ID].to_inventory_item()) is None:
        return False
    state.chart_owed, state.chart_found = False, True
    return True


def award_chart(state: FarShoreState, inventory: Any) -> bool:
    """The holder has fallen: owe the chart (once) and hand it over if it fits."""
    if not (state.chart_found or state.unlocked):
        state.chart_owed = True
    return deliver_chart(state, inventory)


def hand_over_chart(state: FarShoreState, inventory: Any) -> bool:
    """Give Orlan the chart from the pack, unlocking the voyage."""
    found = next(_slots(inventory), None)
    if found is None:
        return False
    bag, idx = found
    bag.remove(idx)
    state.unlocked = state.chart_found = True
    state.chart_owed = False
    return True
