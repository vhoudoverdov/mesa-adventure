"""Cut timber: stackable trade goods dropped by woodland raiders, salvaged from wooden gear, and hauled by scouts.

Lazy items like hides and alchemy reagents: resolved by `assets.items.catalog.get_item`, never in `ITEM_CATALOG`,
vendor shelves or loot pools. Crafters, work orders, shortage bounties, and Frontier Outpost bolstering consume
them; `core.market` prices them as the ``wood`` good.
"""
from __future__ import annotations

from dataclasses import dataclass

from assets.items.base import Item


@dataclass(frozen=True)
class WoodSpec:
    id: str
    name: str
    value_copper: int
    rgb: tuple[int, int, int]
    lore: str


WOOD_SPECS: tuple[WoodSpec, ...] = (
    WoodSpec("wood_pine", "Pine Timber", 16, (176, 134, 86), "Straight, resinous pine cut from valley and taiga stands."),
    WoodSpec("wood_oak", "Heartwood Oak", 36, (124, 84, 52), "Dense seasoned oak prized for hafts, staves, and palisades."),
    WoodSpec("wood_ironwood", "Ironwood Bough", 58, (88, 72, 66), "Heavy dark timber from deep woods, tough enough to turn a blade."),
)
WOOD_BY_ID: dict[str, WoodSpec] = {s.id: s for s in WOOD_SPECS}

# species_id -> (wood id, drop chance, min quantity, max quantity).
WOOD_DROPS: dict[str, tuple[str, float, int, int]] = {
    "goblin": ("wood_pine", 0.35, 1, 2),
    "orc": ("wood_oak", 0.45, 1, 2),
    "ogre": ("wood_oak", 0.75, 2, 3),
    "ogre_mage": ("wood_ironwood", 0.75, 1, 2),
}


# Stacked log/plank silhouettes shared by the pack icon and the ground model, in a [-1, 1] square.
# Each part is (x, y, width, height, rotation_degrees, layer, shade), where shade multiplies the wood colour.
WoodPart = tuple[float, float, float, float, float, int, float]
WOOD_SHAPES: dict[str, tuple[WoodPart, ...]] = {
    # Three slim pine logs tied with a twine band.
    "wood_pine": (
        (-0.04, -0.34, 1.32, 0.28, -8, 0, 0.76),
        (0.04, 0.02, 1.36, 0.28, -8, 1, 1.0),
        (0.00, 0.36, 1.24, 0.26, -8, 2, 1.18),
        (0.62, 0.02, 0.14, 0.24, -8, 2, 1.35),
        (-0.18, 0.02, 0.12, 0.96, -8, 3, 0.42),
        (0.24, 0.02, 0.12, 0.96, -8, 3, 0.42),
    ),
    # Broad split heartwood oak timbers stacked neatly with pale cut ends.
    "wood_oak": (
        (-0.02, -0.28, 1.44, 0.42, 6, 0, 0.72),
        (0.02, 0.22, 1.40, 0.40, 6, 1, 1.0),
        (0.68, -0.22, 0.16, 0.36, 6, 1, 1.32),
        (0.68, 0.26, 0.16, 0.34, 6, 2, 1.36),
        (0.00, -0.02, 1.18, 0.10, 6, 2, 0.56),
        (0.00, 0.22, 0.92, 0.08, 6, 2, 1.18),
    ),
    # Heavy gnarled ironwood bough with dark bark and silver-grey heartwood core.
    "wood_ironwood": (
        (-0.06, -0.10, 1.48, 0.46, -16, 0, 0.70),
        (0.26, 0.30, 0.74, 0.26, 22, 1, 0.92),
        (-0.22, 0.10, 0.96, 0.28, -16, 1, 1.08),
        (0.62, -0.28, 0.18, 0.34, -16, 2, 1.42),
        (-0.68, 0.08, 0.18, 0.34, -16, 2, 1.38),
        (0.04, -0.06, 0.78, 0.12, -16, 2, 1.28),
    ),
}


def wood_shade(rgb: tuple[int, int, int], shade: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * shade))) for c in rgb)


class WoodItem(Item):
    """Item > Material > Timber."""

    category = "material"
    subtype = "wood"

    def __init__(self, spec: WoodSpec) -> None:
        self.spec = spec

    @property
    def id(self) -> str:
        return self.spec.id

    @property
    def name(self) -> str:
        return self.spec.name

    @property
    def stackable(self) -> bool:
        return True

    @property
    def value_copper(self) -> int:
        return self.spec.value_copper

    @property
    def icon_key(self) -> str:
        return f"wood:{self.spec.id}"

    @property
    def description(self) -> str:
        return self.spec.lore

    @property
    def stats(self) -> dict[str, str]:
        return {"Type": "Timber", "Use": "Commissions, outpost bolstering, and shortage bounties", "Max Stack": "99"}


def wood_item_catalog() -> dict[str, Item]:
    return {s.id: WoodItem(s) for s in WOOD_SPECS}
