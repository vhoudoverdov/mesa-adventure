"""Extra spell charges handed to existing species so the elemental spell lines have enemy casters.

`{species_id: ((spell_id, charges), ...)}`; `Monster.try_cast_loadout` casts them. Charges never refill.
"""
from __future__ import annotations

LOADOUTS: dict[str, tuple[tuple[str, int], ...]] = {
    "sea_hag": (("apprentice_ice_shard", 3),),
    "yeti": (("adept_frost_burst", 2),),
    "yeti_patriarch": (("archmage_frost_field", 1),),
    "petrified_golem": (("adept_boulder", 1), ("apprentice_stone_shard", 3)),
    "runeforge_sentinel": (("archmage_quake", 1),),
    "lich": (("adept_shadow_burst", 2), ("apprentice_shadow_bolt", 4)),
    "dread_skull": (("archmage_umbral_field", 1),),
    "arch_tesseract": (("adept_arcane_burst", 2),),
    "machine_elf": (("archmage_arcane_field", 1),),
}
