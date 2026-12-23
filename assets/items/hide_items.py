"""Animal hides: stackable trade goods skinned from wild beasts (the market's ``hides`` good).

Lazy items like the alchemy reagents: resolved by `assets.items.catalog.get_item`, never in `ITEM_CATALOG`,
vendor shelves or loot pools. Kills are the player's only source, besides salvaging leather armor. Crafters
(Hobb, Ysolde) and work orders consume them; `core.market` prices them as one good.
"""
from __future__ import annotations

from dataclasses import dataclass

from assets.items.base import Item


@dataclass(frozen=True)
class HideSpec:
    id: str
    name: str
    value_copper: int
    rgb: tuple[int, int, int]
    lore: str


HIDE_SPECS: tuple[HideSpec, ...] = (
    HideSpec("hide_small_pelt", "Small Pelt", 16, (176, 132, 92), "A soft little pelt, good for trim and glove linings."),
    HideSpec("hide_wolf_pelt", "Wolf Pelt", 40, (196, 202, 214), "A thick silver-white pelt off the alpine ridges."),
    HideSpec("hide_bear", "Bear Hide", 60, (112, 76, 50), "A heavy hide that tanners cut a whole jerkin from."),
)
HIDE_BY_ID: dict[str, HideSpec] = {s.id: s for s in HIDE_SPECS}

# species_id -> (hide id, drop chance, min quantity, max quantity). Horses and the armed badger and
# hedgehog folk are deliberately absent.
HIDE_DROPS: dict[str, tuple[str, float, int, int]] = {
    "stoat": ("hide_small_pelt", 0.50, 1, 1),
    "squirrel": ("hide_small_pelt", 0.50, 1, 1),
    "snow_wolf": ("hide_wolf_pelt", 1.0, 1, 2),
    "bear": ("hide_bear", 1.0, 2, 3),
    "brown_bear": ("hide_bear", 1.0, 2, 3),
}


# Flat pelt silhouettes shared by the pack icon and the ground model, in a [-1, 1] square (+y = head end).
# Each part is (x, y, width, height, rotation_degrees, layer, shade), where shade multiplies the hide colour.
HidePart = tuple[float, float, float, float, float, int, float]
HIDE_SHAPES: dict[str, tuple[HidePart, ...]] = {
    # Narrow body, small paws and a long thin black-tipped tail.
    "hide_small_pelt": (
        (-0.34, 0.34, 0.20, 0.42, -50, 0, 0.66), (0.34, 0.34, 0.20, 0.42, 50, 0, 0.66),
        (-0.34, -0.22, 0.20, 0.42, 50, 0, 0.66), (0.34, -0.22, 0.20, 0.42, -50, 0, 0.66),
        (0.0, 0.07, 0.50, 1.02, 0, 1, 1.0), (0.0, 0.66, 0.30, 0.30, 45, 1, 1.0),
        (0.0, -0.66, 0.12, 0.54, 0, 0, 0.82), (0.0, -0.94, 0.14, 0.16, 0, 2, 0.22),
        (0.0, 0.07, 0.14, 0.74, 0, 2, 1.18),
    ),
    # Pointed ears, splayed legs, dark saddle and a big bushy pale-tipped tail.
    "hide_wolf_pelt": (
        (-0.56, 0.36, 0.30, 0.62, -52, 0, 0.66), (0.56, 0.36, 0.30, 0.62, 52, 0, 0.66),
        (-0.52, -0.28, 0.30, 0.62, 48, 0, 0.66), (0.52, -0.28, 0.30, 0.62, -48, 0, 0.66),
        (0.0, 0.03, 0.82, 0.94, 0, 1, 1.0), (0.0, 0.62, 0.46, 0.34, 0, 1, 1.0),
        (-0.20, 0.82, 0.17, 0.30, -24, 0, 0.55), (0.20, 0.82, 0.17, 0.30, 24, 0, 0.55),
        (0.10, -0.64, 0.32, 0.56, -18, 0, 0.82), (0.19, -0.90, 0.24, 0.22, -18, 2, 1.16),
        (0.0, 0.08, 0.28, 0.86, 0, 2, 0.70),
    ),
    # Very broad hide, thick legs with pale claws, round ears and a stub of a tail.
    "hide_bear": (
        (-0.66, 0.44, 0.46, 0.60, -46, 0, 0.66), (0.66, 0.44, 0.46, 0.60, 46, 0, 0.66),
        (-0.64, -0.48, 0.46, 0.60, 46, 0, 0.66), (0.64, -0.48, 0.46, 0.60, -46, 0, 0.66),
        (-0.84, 0.62, 0.16, 0.16, 44, 2, 2.0), (0.84, 0.62, 0.16, 0.16, 44, 2, 2.0),
        (-0.82, -0.66, 0.16, 0.16, 44, 2, 2.0), (0.82, -0.66, 0.16, 0.16, 44, 2, 2.0),
        (0.0, -0.04, 1.18, 1.14, 0, 1, 1.0), (0.0, 0.66, 0.58, 0.42, 0, 1, 1.0),
        (-0.29, 0.86, 0.22, 0.22, 0, 0, 0.55), (0.29, 0.86, 0.22, 0.22, 0, 0, 0.55),
        (0.0, -0.68, 0.24, 0.20, 0, 0, 0.66), (0.0, -0.02, 0.56, 0.62, 0, 2, 0.80),
    ),
}


def hide_shade(rgb: tuple[int, int, int], shade: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(c * shade))) for c in rgb)


class HideItem(Item):
    """Item > Material > Hide."""

    category = "material"
    subtype = "hide"

    def __init__(self, spec: HideSpec) -> None:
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
        return f"hide:{self.spec.id}"

    @property
    def description(self) -> str:
        return self.spec.lore

    @property
    def stats(self) -> dict[str, str]:
        return {"Type": "Hide", "Use": "Commissions and shortage bounties", "Max Stack": "99"}


def hide_item_catalog() -> dict[str, Item]:
    return {s.id: HideItem(s) for s in HIDE_SPECS}
