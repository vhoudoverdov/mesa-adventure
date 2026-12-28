"""Single source of truth for the named LOD 1 explorer handles used by the zero-GPU sims.

`assets.npcs.mmo_sim.WANDERER_ROSTER` (rendered wanderers) must match `WANDERER_HANDLES`; a unit test
(`tests/test_explorer_roster.py`) enforces it. Core sims import from here instead of copying handle lists.
"""
from __future__ import annotations

WANDERER_HANDLES: tuple[str, ...] = (
    "cactus_jack", "mesa_milo", "sunset_sam", "prairie_wren", "trout_wizard",
    "shiny_hunter99", "dock_gremlin", "frost_pip", "pine_lofi", "taiga_tor",
    "iron_bram", "coral_claire", "fen_fiona", "spore_sylvie", "forest_rowan",
    "briar_wren", "watch_garrick", "baker_marta", "smith_toren", "scribe_elara",
    "badlands_kade", "caldera_nora", "prairie_finn", "taiga_astrid", "wyrd_gideon",
    "bog_barnaby", "copper_dagna", "tidepool_remy", "glimmer_odette", "dusty_marisol",
    "ember_idris", "ashen_tobias", "summit_kofi", "thornwood_maeve", "canyon_yara",
)

# Home biome of each explorer (must match `WandererProfile.home_biome`; tested).
_HOME_ROSTERS: dict[str, tuple[str, ...]] = {
    "mesa": ("cactus_jack", "mesa_milo", "canyon_yara"),
    "prairie": ("sunset_sam", "prairie_wren", "prairie_finn"),
    "valley": ("trout_wizard", "shiny_hunter99"),
    "alpine": ("dock_gremlin", "frost_pip", "summit_kofi"),
    "taiga": ("pine_lofi", "taiga_tor", "taiga_astrid"),
    "dwarven": ("iron_bram", "copper_dagna"),
    "coast": ("coral_claire", "tidepool_remy"),
    "fen": ("fen_fiona", "bog_barnaby"),
    "hollow": ("spore_sylvie", "glimmer_odette"),
    "dark_forest": ("forest_rowan", "briar_wren", "thornwood_maeve"),
    "crownwatch": ("watch_garrick", "baker_marta", "smith_toren", "scribe_elara"),
    "badlands": ("badlands_kade", "dusty_marisol"),
    "caldera": ("caldera_nora", "ember_idris"),
    "cinderstead": ("wyrd_gideon", "ashen_tobias"),
}
WANDERER_HOMES: dict[str, str] = {h: biome for biome, handles in _HOME_ROSTERS.items() for h in handles}

# Townsfolk first names that virtual explorer handles must never collide with.
TOWNSFOLK_NAMES: tuple[str, ...] = (
    "bramwell", "garrick", "mireille", "sybil", "toren", "vespera", "orin",
    "vane", "halvar", "astrid", "wick", "maren", "aldous", "mirabel",
    "corvus", "isolde", "aldric", "doran", "sable", "tomas", "sara",
    "morwen", "silas", "malachi",
)
