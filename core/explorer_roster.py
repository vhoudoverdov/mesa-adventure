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
)

# Townsfolk first names that virtual explorer handles must never collide with.
TOWNSFOLK_NAMES: tuple[str, ...] = (
    "bramwell", "garrick", "mireille", "sybil", "toren", "vespera", "orin",
    "vane", "halvar", "astrid", "wick", "maren", "aldous", "mirabel",
    "corvus", "isolde", "aldric", "doran", "sable", "tomas", "sara",
    "morwen", "silas", "malachi",
)
