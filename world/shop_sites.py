"""Where the four enterable specialty shops and the Crownwatch Bank stand, and where the travelling jester pitches up.

Pure data (no engine imports) so `overworld_data` (entrance triggers, colliders), `overworld_scene` (exteriors) and
`main` (zone registration) all agree. All sites share one generic interior (`world/shop_hall_*.py`) themed per site.
The bank (`service="bank"`) sells nothing: its keeper opens the Ledger of Holdings instead. The jester is an outdoor NPC whose pitch moves weekly (`assets.npcs.vendors.jester_stop_index`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# Crownwatch village centre (mirrors `overworld_data.CROWNWATCH_CENTER`; asserted equal in tests).
_CW = (128.0, 194.0)


@dataclass(frozen=True)
class ShopSite:
    key: str                 # `shop_<key>` is the zone id
    name: str
    vendor_id: str           # keeper npc_id (shops: see `assets.npcs.vendors`)
    kind: str                # "townhouse" | "lodge" | "forge"
    x: float                 # world position of the building's centre
    z: float
    rot_deg: float           # door faces (sin rot, cos rot)
    entry_out: float         # entrance trigger distance in front of the building centre
    exit_out: float          # where the player reappears when leaving
    theme: str               # interior palette: "tudor_cloth" | "tudor_leather" | "lodge" | "forge" | "bank"
    landmark_id: str
    house_index: int = -1    # Crownwatch townhouse index (see `_build_crownwatch_village`)
    existing: bool = False   # the building (and its collider) already exists in the world; only a sign is added
    service: str = "shop"    # "shop" (merchant dialog) | "bank" (Ledger of Holdings)

    @property
    def zone_id(self) -> str:
        return f"shop_{self.key}"

    def door_point(self, out: float) -> tuple[float, float]:
        r = math.radians(self.rot_deg)
        return self.x + out * math.sin(r), self.z + out * math.cos(r)


SHOP_SITES: tuple[ShopSite, ...] = (
    # Crownwatch townhouses 1, 3 and 4 (townhouse 0 is the Auction House). Offsets mirror the village `houses` table.
    ShopSite("tailor", "Odalys' Needle & Thread", "crown_tailor_odalys", "townhouse",
             _CW[0] + 8.5, _CW[1] - 9.5, -90.0, 3.0, 4.5, "tudor_cloth", "crownwatch_tailor", house_index=1),
    ShopSite("tanner", "Hobb's Tannery", "crown_tanner_hobb", "townhouse",
             _CW[0] - 8.2, _CW[1] + 10.5, 92.0, 3.0, 4.5, "tudor_leather", "crownwatch_tanner", house_index=3),
    # The bank faces Hobb's Tannery across the main street.
    ShopSite("bank", "Crownwatch Bank", "crown_banker_maud", "townhouse",
             _CW[0] + 8.4, _CW[1] + 10.8, -88.0, 3.0, 4.5, "bank", "crownwatch_bank", house_index=4, service="bank"),
    # Boreal Taiga: the existing Boreal Trapper's Cabin (built with `_add_cabin(..., rot_deg=24.0)`, door on local -Z -> faces 204°).
    ShopSite("lodge", "Kask Trapper's Lodge", "taiga_trapper_ysolde", "lodge",
             118.5, 12.5, 204.0, 2.3, 3.5, "lodge", "taiga_trapper_lodge", existing=True),
    # Dwarven Mountains: the Deepforge, on the flat shoulder east of the minehead.
    ShopSite("forge", "Brokk's Deepforge", "dwarven_forgemaster_brokk", "forge",
             -67.0, -68.0, -27.0, 2.6, 3.7, "forge", "dwarven_deepforge"),
)
SITE_BY_KEY: dict[str, ShopSite] = {s.key: s for s in SHOP_SITES}
SITE_BY_ZONE: dict[str, ShopSite] = {s.zone_id: s for s in SHOP_SITES}
SHOP_ZONE_IDS: tuple[str, ...] = tuple(s.zone_id for s in SHOP_SITES)


# --- the travelling jester --------------------------------------------------------------------------------------
# (pretty biome name, x, z): flat clearings a few steps from each biome's fast-travel arrival.
JESTER_STOPS: tuple[tuple[str, float, float], ...] = (
    ("Red-Rock Mesa", 6.3, 1.8),
    ("Emerald Valley", -10.5, 118.0),
    ("Alpine Peaks", 110.2, 98.0),
    ("Boreal Taiga", 122.5, 29.0),
    ("Golden Prairie", 42.0, 43.0),
    ("the Badlands", -166.0, 31.0),
    ("Coral Cove", 12.0, -108.0),
    ("Mushroom Hollow", 126.0, -80.0),
    ("Crownwatch Square", 128.0, 179.0),
)


def jester_stop(week: int) -> tuple[str, float, float]:
    from assets.npcs.vendors import jester_stop_index

    return JESTER_STOPS[jester_stop_index(week, len(JESTER_STOPS))]
