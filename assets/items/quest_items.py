"""Story quest items (see `core/story_quests.py`).

Lazy items resolved by `assets.items.catalog.get_item`, never in `ITEM_CATALOG`, vendor shelves or loot pools.
They have no coin value and `category == "quest"`, which `is_quest_item` checks to keep them from being sold,
discarded, traded or handed to a mercenary. The Inn stash is the one place they may be left.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from assets.items.base import Item

QUEST_ITEM_CATEGORY: str = "quest"


@dataclass(frozen=True)
class QuestItemSpec:
    id: str
    name: str
    lore: str
    shape: str = ""  # quad icon in `ui/inventory_ui.py`
    rgb: tuple[int, int, int] = (226, 208, 164)


QUEST_ITEM_SPECS: tuple[QuestItemSpec, ...] = (
    QuestItemSpec("quest_satchel", "Weathered Satchel",
                  "A courier's satchel with a broken strap. A ring of spilled cider stains the flap.",
                  "satchel", (126, 84, 48)),
    QuestItemSpec("quest_sealed_letter", "Sealed Letter",
                  "Still sealed. The address is too water-stained to read in full.", "letter", (230, 214, 172)),
    QuestItemSpec("quest_chart_east", "Torn Chart (East)",
                  "Half a star chart. Scrawled on the back: 'By the red sands, to spare my knees.'", "chart_east"),
    QuestItemSpec("quest_chart_west", "Torn Chart (West)",
                  "The other half. One star has been circled, then circled again.", "chart_west"),
    QuestItemSpec("quest_lens_wrapping", "Lens Wrapping",
                  "Soft wolf hide, cut and stitched to cradle something that must not be scratched.",
                  "wrap", (196, 202, 214)),
    QuestItemSpec("quest_anvil_glass", "Anvil-Fused Glass",
                  "A clear slug of glass, pressed flat against an anvil. Faintly warm.", "shard", (168, 226, 232)),
    QuestItemSpec("quest_astrid_lens", "Astrid's Lens",
                  "Ground thin and true by a dwarf who complained the whole time.", "lens", (176, 230, 244)),
    QuestItemSpec("quest_tide_shard", "Tide-Worn Shard",
                  "A sliver of fallen star, rounded by the sea. It hums when the tide turns.", "shard", (96, 196, 210)),
    QuestItemSpec("quest_bone_page", "Bone-Bound Page",
                  "One page, stitched with sinew. The ink moves if you look away.", "page", (222, 214, 190)),
    QuestItemSpec("quest_shelf_mark", "Shelf Mark",
                  "A scrap of ledger with a library number, written in a very neat hand.", "page", (206, 184, 140)),
    QuestItemSpec("quest_unopened_copy", "Unopened Copy",
                  "A second copy of a warning. Nobody ever broke the wax.", "letter", (214, 204, 184)),
    QuestItemSpec("quest_cinder_shard", "Cinder Shard",
                  "Black, glassy, and still smelling of smoke.", "shard", (232, 110, 62)),
    QuestItemSpec("quest_reliquary", "Reliquary",
                  "A small locked box. Something inside knocks, very politely.", "box", (190, 160, 92)),
    QuestItemSpec("quest_keep_shard", "Keep Shard",
                  "A shard scorched into the stones of a broken throne hall.", "shard", (244, 152, 72)),
    QuestItemSpec("quest_drowned_shard", "Drowned Shard",
                  "Cold, wet, and it does not dry.", "shard", (92, 148, 224)),
    QuestItemSpec("quest_starless_shard", "Starless Shard",
                  "It reflects a sky with nothing in it.", "shard", (168, 116, 236)),
    QuestItemSpec("quest_cold_heart", "Cold Heart",
                  "What fell first. It is not beating. You check twice.", "heart", (150, 214, 255)),
)

# The one reward that outlives the chain. A wearable charm, not a quest item, so it can be sold like any other.
REWARD_CHARM_ID: str = "charm_last_light"


class QuestItem(Item):
    category = QUEST_ITEM_CATEGORY
    subtype = "story"

    def __init__(self, spec: QuestItemSpec) -> None:
        self.spec = spec

    @property
    def id(self) -> str:
        return self.spec.id

    @property
    def name(self) -> str:
        return self.spec.name

    @property
    def icon_key(self) -> str:
        return self.spec.id

    @property
    def description(self) -> str:
        return self.spec.lore

    @property
    def stats(self) -> dict[str, str]:
        return {"Type": "Quest Item"}


def _reward_charm() -> Item:
    from assets.items.base import ItemRarity
    from assets.items.magic_catalog import MagicTrinketItem, MagicTrinketSpec
    from assets.items.rolls import StatRollSpec

    return MagicTrinketItem(MagicTrinketSpec(
        REWARD_CHARM_ID, "Charm of the Last Light", ItemRarity.RENOWNED, "charm", "relic_pouch",
        900, "What Remains", "The Falling Stars",
        "A sliver that stayed warm after the rest went dark. Astrid says it is yours, and does not say why.",
        (176, 226, 255), (252, 214, 120),
        (
            StatRollSpec("Max HP", 10, 18, "+{v}", 14),
            StatRollSpec("All Wards", 3, 5, "+{v}", 16),
            StatRollSpec("Spell Focus", 8, 16, "+{v}%", 8),
        ),
        vendor_sold=False,
    ))


def quest_item_catalog() -> dict[str, Item]:
    return {**{s.id: QuestItem(s) for s in QUEST_ITEM_SPECS}, REWARD_CHARM_ID: _reward_charm()}


def is_quest_item(item: Any) -> bool:
    return str(getattr(item, "category", "") or "").lower() == QUEST_ITEM_CATEGORY
