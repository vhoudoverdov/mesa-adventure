"""Engine-agnostic simulated MMO player roster, roaming/fishing AI, and reactive chat system.

Gives mesa-adventure the cozy feel of a living multiplayer world: other explorers
roam scenic trails, gather around campfires, cast fishing lines off bridges and docks,
celebrate rare/shiny catches, and chat via floating overhead bubbles + a zone chat feed.
"""
from __future__ import annotations

import math
import random
import textwrap
from dataclasses import dataclass, field, replace

from assets.professions.fishing import FISH_CATALOG, FishSpecies, find_cast_target, roll_fish_catch
from core.dialogue_grammar import build_biome_context, build_emergence_context, generate_dialogue
from world.overworld_data import (
    ALPINE_CENTER,
    BADLANDS_CENTER,
    BIOME_DISPLAY_NAMES,
    CALDERA_CENTER,
    COAST_CENTER,
    CROWNWATCH_CENTER,
    DARK_FOREST_CENTER,
    DWARVEN_CENTER,
    FAIRE_CENTER,
    FEN_CENTER,
    HOLLOW_CENTER,
    PRAIRIE_CENTER,
    TAIGA_CENTER,
    VALLEY_CENTER,
    WorldData,
    dominant_biome,
)


@dataclass(frozen=True)
class ChatMessage:
    sender: str
    biome: str
    text: str
    rgb: tuple[int, int, int] = (232, 238, 248)
    is_system: bool = False
    channel: str = "general"  # "general" | "dialogue" | "combat"


CHAT_MODES: tuple[str, ...] = ("compact", "expanded", "off")


def cycle_chat_mode(current_mode: str) -> str:
    """Cycle chat display mode on [G]: compact -> expanded -> off -> compact."""
    try:
        idx = CHAT_MODES.index(current_mode)
    except ValueError:
        return "compact"
    return CHAT_MODES[(idx + 1) % len(CHAT_MODES)]


def format_chat_message(msg: ChatMessage) -> str:
    """Format a ChatMessage into a full untruncated display string."""
    if msg.channel == "combat":
        return f"[Combat] {msg.text}"
    if msg.is_system:
        return f"* {msg.text}"
    return f"[{msg.biome}] {msg.sender}: {msg.text}"


def wrap_all_chat_messages(
    messages: list[ChatMessage],
    max_chars: int,
) -> list[tuple[str, tuple[int, int, int]]]:
    """Word-wrap all chronological ChatMessages into visual lines without truncating."""
    width = max(16, int(max_chars))
    wrapped: list[tuple[str, tuple[int, int, int]]] = []
    for m in messages:
        full = format_chat_message(m)
        parts = textwrap.wrap(
            full,
            width=width,
            subsequent_indent="  ",
            break_long_words=True,
            break_on_hyphens=False,
        ) or [full]
        for ln in parts:
            wrapped.append((ln, m.rgb))
    return wrapped


def slice_chat_window(
    wrapped_lines: list[tuple[str, tuple[int, int, int]]],
    visible_lines: int,
    scroll_from_bottom: int = 0,
) -> tuple[list[tuple[str, tuple[int, int, int]]], int, int]:
    """Return `(window_lines, clamped_scroll_from_bottom, max_scroll)` for a scrollable chat view.

    `scroll_from_bottom == 0` stays pinned to the newest messages at the bottom; larger values
    scroll upward into older chat history.
    """
    vis = max(1, int(visible_lines))
    max_scroll = max(0, len(wrapped_lines) - vis)
    clamped = max(0, min(max_scroll, int(scroll_from_bottom)))
    end = len(wrapped_lines) - clamped
    start = max(0, end - vis)
    return wrapped_lines[start:end], clamped, max_scroll


def wrap_chat_messages(
    messages: list[ChatMessage],
    max_chars: int,
    max_lines: int,
) -> list[tuple[str, tuple[int, int, int]]]:
    """Word-wrap chronological ChatMessages into up to `max_lines` most recent visual lines.

    Continuation lines are indented by two spaces so multi-line messages stay easy to scan.
    """
    limit = max(1, int(max_lines))
    return wrap_all_chat_messages(messages, max_chars=max_chars)[-limit:]


NATURAL_SKIN_TONES: tuple[tuple[int, int, int], ...] = (
    (246, 218, 194),  # porcelain fair
    (238, 202, 172),  # light warm peach
    (224, 184, 148),  # warm sand
    (204, 162, 122),  # olive tan
    (182, 134, 94),   # golden bronze
    (156, 108, 74),   # warm caramel
    (124, 80, 52),    # rich chestnut
    (94, 62, 42),     # deep espresso
)

NATURAL_EYE_COLORS: tuple[tuple[int, int, int], ...] = (
    (36, 26, 22),     # dark espresso
    (78, 48, 30),     # warm brown
    (118, 86, 46),    # amber hazel
    (54, 108, 66),    # forest green
    (84, 114, 78),    # sage hazel
    (66, 106, 148),   # steel blue
    (54, 126, 184),   # clear sky blue
)


@dataclass(frozen=True)
class WandererProfile:
    handle: str
    home_biome: str
    fishing_level: int
    cloak_rgb: tuple[int, int, int]
    scarf_rgb: tuple[int, int, int]
    pack_rgb: tuple[int, int, int]
    hat_rgb: tuple[int, int, int]
    role: str  # "angler" | "roamer" | "camper"
    waypoints: tuple[tuple[float, float], ...]
    fishing_spot: tuple[float, float, float] | None = None  # (x, z, facing_deg)
    personality: str = "chill"  # "chill" | "hype" | "zen"
    gender: str = "male"  # "male" | "female"
    hair_rgb: tuple[int, int, int] = (78, 54, 38)
    pants_rgb: tuple[int, int, int] = (48, 56, 78)
    hat_style: str = "wide_brim"  # "wide_brim" | "beanie" | "hood" | "tricorn" | "feather_cap" | "bandana" | "none"
    outfit_style: str = "tunic"   # "tunic" | "cloak" | "vest" | "coat" | "poncho"
    pack_style: str = "rucksack"  # "rucksack" | "bedroll_pack" | "satchel" | "quiver" | "herb_basket" | "mining_pack" | "none"
    skin_rgb: tuple[int, int, int] = (238, 202, 172)
    eye_rgb: tuple[int, int, int] = (64, 44, 30)


_VX, _VZ = VALLEY_CENTER
_AX, _AZ = ALPINE_CENTER
_TX, _TZ = TAIGA_CENTER
_PX, _PZ = PRAIRIE_CENTER
_DX, _DZ = DWARVEN_CENTER
_FX, _FZ = FEN_CENTER
_CX, _CZ = COAST_CENTER
_HX, _HZ = HOLLOW_CENTER
_BX, _BZ = BADLANDS_CENTER
_KLX, _KLZ = CALDERA_CENTER
_DFX, _DFZ = DARK_FOREST_CENTER
_CWX, _CWZ = CROWNWATCH_CENTER
_FX, _FZ = FAIRE_CENTER

_RAW_WANDERER_ROSTER: tuple[WandererProfile, ...] = (
    # --- Red-Rock Mesa Canyon (2 explorers) ---
    WandererProfile(
        handle="cactus_jack",
        home_biome="mesa",
        fishing_level=4,
        cloak_rgb=(218, 96, 74),
        scarf_rgb=(252, 214, 92),
        pack_rgb=(128, 84, 52),
        hat_rgb=(194, 142, 76),
        role="angler",
        waypoints=((1.8, -18.0), (2.8, -16.2), (1.4, -20.2)),
        fishing_spot=(1.8, -18.0, -90.0),
        personality="chill",
        pants_rgb=(92, 68, 48),
        hat_style="wide_brim",
        outfit_style="poncho",
        pack_style="bedroll_pack",
    ),
    WandererProfile(
        handle="mesa_milo",
        home_biome="mesa",
        fishing_level=2,
        cloak_rgb=(132, 114, 236),
        scarf_rgb=(92, 234, 224),
        pack_rgb=(232, 146, 64),
        hat_rgb=(186, 76, 54),
        role="roamer",
        waypoints=((3.4, 2.8), (1.8, 8.2), (0.6, 12.2), (5.0, 9.2), (6.0, 3.6)),
        personality="hype",
        hair_rgb=(64, 44, 32),
        pants_rgb=(62, 58, 84),
        hat_style="bandana",
        outfit_style="vest",
        pack_style="satchel",
    ),
    # --- Golden Prairie (3 explorers around Pioneer's Rest & wildflower fields) ---
    WandererProfile(
        handle="sunset_sam",
        home_biome="prairie",
        fishing_level=6,
        cloak_rgb=(238, 166, 62),
        scarf_rgb=(232, 82, 116),
        pack_rgb=(88, 132, 168),
        hat_rgb=(156, 98, 56),
        role="camper",
        waypoints=((_PX - 2.5, _PZ - 1.5), (_PX + 1.5, _PZ - 3.2), (_PX + 5.2, _PZ + 1.4), (_PX - 1.0, _PZ + 4.0)),
        personality="zen",
        pants_rgb=(78, 66, 52),
        hat_style="wide_brim",
        outfit_style="coat",
        pack_style="bedroll_pack",
    ),
    WandererProfile(
        handle="prairie_wren",
        home_biome="prairie",
        fishing_level=4,
        cloak_rgb=(218, 178, 68),
        scarf_rgb=(112, 218, 148),
        pack_rgb=(132, 88, 54),
        hat_rgb=(184, 134, 68),
        role="roamer",
        waypoints=((_PX + 8.0, _PZ + 5.0), (_PX + 12.5, _PZ - 2.0), (_PX + 4.0, _PZ - 8.5), (_PX - 6.0, _PZ + 6.5)),
        personality="chill",
        gender="female",
        hair_rgb=(176, 118, 54),
        pants_rgb=(86, 74, 58),
        hat_style="none",
        outfit_style="tunic",
        pack_style="herb_basket",
    ),
    # --- Emerald Pine Valley (2 explorers) ---
    WandererProfile(
        handle="trout_wizard",
        home_biome="valley",
        fishing_level=8,
        cloak_rgb=(68, 178, 112),
        scarf_rgb=(246, 206, 84),
        pack_rgb=(142, 92, 58),
        hat_rgb=(54, 88, 148),
        role="angler",
        waypoints=((_VX - 1.8, _VZ - 1.5), (_VX - 3.2, _VZ - 3.0), (_VX - 0.8, _VZ - 1.5)),
        fishing_spot=(_VX - 1.2, _VZ - 1.5, 180.0),
        personality="zen",
        pants_rgb=(46, 62, 52),
        hat_style="hood",
        outfit_style="cloak",
        pack_style="satchel",
    ),
    WandererProfile(
        handle="shiny_hunter99",
        home_biome="valley",
        fishing_level=9,
        cloak_rgb=(86, 146, 244),
        scarf_rgb=(255, 128, 232),
        pack_rgb=(252, 212, 82),
        hat_rgb=(54, 62, 88),
        role="angler",
        waypoints=((_VX - 4.2, _VZ - 18.0), (_VX - 5.4, _VZ - 16.5)),
        fishing_spot=(_VX - 4.2, _VZ - 18.0, 90.0),
        personality="hype",
        gender="female",
        hair_rgb=(54, 42, 68),
        pants_rgb=(42, 48, 72),
        hat_style="beanie",
        outfit_style="vest",
        pack_style="rucksack",
    ),
    # --- Alpine Snow Peaks (2 explorers) ---
    WandererProfile(
        handle="dock_gremlin",
        home_biome="alpine",
        fishing_level=7,
        cloak_rgb=(104, 212, 236),
        scarf_rgb=(248, 106, 82),
        pack_rgb=(162, 108, 68),
        hat_rgb=(218, 92, 54),
        role="angler",
        waypoints=((_AX - 3.6, _AZ - 1.5), (_AX - 1.2, _AZ - 7.2), (_AX + 3.2, _AZ - 6.0)),
        fishing_spot=(_AX - 3.6, _AZ - 1.5, 88.0),
        personality="hype",
        pants_rgb=(46, 54, 66),
        hat_style="beanie",
        outfit_style="coat",
        pack_style="rucksack",
    ),
    WandererProfile(
        handle="frost_pip",
        home_biome="alpine",
        fishing_level=5,
        cloak_rgb=(176, 134, 244),
        scarf_rgb=(124, 244, 252),
        pack_rgb=(236, 174, 72),
        hat_rgb=(228, 236, 248),
        role="roamer",
        waypoints=((_AX + 4.8, _AZ + 1.5), (_AX + 8.5, _AZ + 6.5), (_AX + 14.5, _AZ + 12.5), (_AX + 2.0, _AZ + 8.2)),
        personality="zen",
        gender="female",
        hair_rgb=(218, 224, 238),
        pants_rgb=(68, 62, 92),
        hat_style="hood",
        outfit_style="cloak",
        pack_style="bedroll_pack",
    ),
    # --- Boreal Taiga (3 explorers around Frostpine Creek & Trapper's Camp) ---
    WandererProfile(
        handle="pine_lofi",
        home_biome="taiga",
        fishing_level=5,
        cloak_rgb=(228, 114, 168),
        scarf_rgb=(242, 236, 218),
        pack_rgb=(92, 174, 156),
        hat_rgb=(188, 72, 118),
        role="roamer",
        waypoints=((_TX - 4.5, _TZ - 3.0), (_TX - 1.5, _TZ + 2.5), (_TX - 6.0, _TZ + 5.0), (_TX - 8.0, _TZ - 2.0)),
        personality="chill",
        gender="female",
        hair_rgb=(132, 64, 48),
        pants_rgb=(54, 60, 74),
        hat_style="beanie",
        outfit_style="coat",
        pack_style="herb_basket",
    ),
    WandererProfile(
        handle="taiga_tor",
        home_biome="taiga",
        fishing_level=6,
        cloak_rgb=(78, 138, 102),
        scarf_rgb=(236, 154, 78),
        pack_rgb=(112, 76, 48),
        hat_rgb=(72, 84, 96),
        role="roamer",
        waypoints=((_TX + 6.5, _TZ - 2.5), (_TX + 8.0, _TZ + 3.5), (_TX + 5.2, _TZ + 7.0), (_TX + 4.8, _TZ - 5.0)),
        personality="zen",
        pants_rgb=(64, 52, 42),
        hat_style="hood",
        outfit_style="poncho",
        pack_style="quiver",
    ),
    # --- Dwarven Mountains (1 explorer prospecting near Ironpeak Minehead & Rail Yard) ---
    WandererProfile(
        handle="iron_bram",
        home_biome="dwarven",
        fishing_level=3,
        cloak_rgb=(118, 134, 162),
        scarf_rgb=(244, 186, 68),
        pack_rgb=(112, 74, 46),
        hat_rgb=(136, 142, 156),
        role="roamer",
        waypoints=((_DX + 2.5, _DZ + 4.5), (_DX + 8.5, _DZ - 2.5), (_DX + 1.0, _DZ - 5.5), (_DX - 4.5, _DZ + 1.5)),
        personality="hype",
        gender="male",
        pants_rgb=(58, 52, 48),
        hat_style="beanie",
        outfit_style="vest",
        pack_style="mining_pack",
    ),
    # --- Coral Cove (female explorer strolling the sunlit beach & lighthouse) ---
    WandererProfile(
        handle="coral_claire",
        home_biome="coast",
        fishing_level=7,
        cloak_rgb=(54, 186, 198),
        scarf_rgb=(248, 126, 102),
        pack_rgb=(196, 148, 88),
        hat_rgb=(228, 196, 128),
        role="roamer",
        waypoints=((_CX - 3.5, _CZ + 8.0), (_CX + 1.5, _CZ + 6.5), (_CX - 6.5, _CZ + 4.0), (_CX - 2.0, _CZ + 10.5)),
        personality="chill",
        gender="female",
        hair_rgb=(224, 174, 82),
        pants_rgb=(188, 168, 132),
        hat_style="tricorn",
        outfit_style="tunic",
        pack_style="satchel",
    ),
    # --- Lantern Fen (female explorer wandering the glowing cypress boardwalk) ---
    WandererProfile(
        handle="fen_fiona",
        home_biome="fen",
        fishing_level=5,
        cloak_rgb=(66, 146, 108),
        scarf_rgb=(248, 196, 78),
        pack_rgb=(114, 78, 52),
        hat_rgb=(64, 102, 78),
        role="roamer",
        waypoints=((_FX - 4.0, _FZ - 0.2), (_FX + 4.0, _FZ + 0.2), (_FX + 1.5, _FZ - 0.1), (_FX - 2.5, _FZ + 0.1)),
        personality="zen",
        gender="female",
        hair_rgb=(162, 74, 46),
        pants_rgb=(44, 62, 54),
        hat_style="hood",
        outfit_style="cloak",
        pack_style="herb_basket",
    ),
    # --- Mushroom Hollow (female explorer studying the bioluminescent caps) ---
    WandererProfile(
        handle="spore_sylvie",
        home_biome="hollow",
        fishing_level=6,
        cloak_rgb=(138, 86, 188),
        scarf_rgb=(96, 238, 224),
        pack_rgb=(146, 98, 66),
        hat_rgb=(196, 102, 54),
        role="roamer",
        waypoints=((_HX - 6.0, _HZ + 6.5), (_HX - 2.0, _HZ + 10.0), (_HX + 4.5, _HZ + 7.5), (_HX - 4.5, _HZ + 2.5)),
        personality="hype",
        gender="female",
        hair_rgb=(62, 48, 84),
        pants_rgb=(68, 52, 86),
        hat_style="wide_brim",
        outfit_style="poncho",
        pack_style="herb_basket",
    ),
    # --- Dark Forest (2 medieval forestmen / woodland rangers patrolling the shaded canopy) ---
    WandererProfile(
        handle="forest_rowan",
        home_biome="dark_forest",
        fishing_level=5,
        cloak_rgb=(36, 118, 48),
        scarf_rgb=(206, 48, 48),
        pack_rgb=(98, 62, 36),
        hat_rgb=(34, 92, 44),
        role="roamer",
        waypoints=((_DFX - 6.0, _DFZ - 5.0), (_DFX + 6.5, _DFZ - 4.5), (_DFX + 2.0, _DFZ - 11.5), (_DFX - 10.0, _DFZ - 9.0)),
        personality="zen",
        gender="male",
        hair_rgb=(72, 46, 28),
        pants_rgb=(54, 44, 34),
        hat_style="feather_cap",
        outfit_style="cloak",
        pack_style="quiver",
    ),
    WandererProfile(
        handle="briar_wren",
        home_biome="dark_forest",
        fishing_level=4,
        cloak_rgb=(46, 98, 62),
        scarf_rgb=(42, 108, 206),
        pack_rgb=(112, 74, 44),
        hat_rgb=(44, 84, 52),
        role="roamer",
        waypoints=((_DFX + 36.0, _DFZ - 6.0), (_DFX + 46.0, _DFZ - 1.5), (_DFX + 40.0, _DFZ + 4.0), (_DFX + 32.0, _DFZ - 1.0)),
        personality="chill",
        gender="female",
        hair_rgb=(156, 68, 42),
        pants_rgb=(62, 52, 44),
        hat_style="feather_cap",
        outfit_style="tunic",
        pack_style="quiver",
    ),
    # --- Crownwatch Village (4 medieval townsfolk, artisans & guards strolling the cobbled lane & square) ---
    WandererProfile(
        handle="watch_garrick",
        home_biome="crownwatch",
        fishing_level=3,
        cloak_rgb=(34, 96, 198),
        scarf_rgb=(206, 44, 44),
        pack_rgb=(82, 88, 96),
        hat_rgb=(118, 126, 138),
        role="roamer",
        waypoints=((_CWX - 15.0, _CWZ + 1.0), (_CWX - 3.0, _CWZ + 1.0), (_CWX, _CWZ - 14.0), (_CWX - 1.5, _CWZ - 4.0)),
        personality="zen",
        gender="male",
        hair_rgb=(54, 46, 42),
        pants_rgb=(46, 52, 68),
        hat_style="tricorn",
        outfit_style="coat",
        pack_style="none",
    ),
    WandererProfile(
        handle="baker_marta",
        home_biome="crownwatch",
        fishing_level=4,
        cloak_rgb=(208, 152, 76),
        scarf_rgb=(238, 228, 202),
        pack_rgb=(136, 92, 54),
        hat_rgb=(236, 226, 204),
        role="roamer",
        waypoints=((_FX - 1.5, _FZ + 2.4), (_FX + 9.5, _FZ + 1.8), (_FX + 6.2, _FZ - 2.6), (_FX - 7.8, _FZ - 2.2)),
        personality="hype",
        gender="female",
        hair_rgb=(228, 186, 96),
        pants_rgb=(98, 72, 52),
        hat_style="none",
        outfit_style="vest",
        pack_style="herb_basket",
    ),
    WandererProfile(
        handle="smith_toren",
        home_biome="crownwatch",
        fishing_level=2,
        cloak_rgb=(74, 68, 76),
        scarf_rgb=(206, 54, 48),
        pack_rgb=(96, 64, 42),
        hat_rgb=(176, 56, 48),
        role="roamer",
        waypoints=((_CWX + 4.2, _CWZ - 9.0), (_CWX + 3.0, _CWZ - 3.0), (_CWX + 5.5, _CWZ - 5.5), (_CWX + 2.0, _CWZ - 11.5)),
        personality="chill",
        gender="male",
        hair_rgb=(42, 34, 30),
        pants_rgb=(48, 44, 46),
        hat_style="bandana",
        outfit_style="vest",
        pack_style="mining_pack",
    ),
    WandererProfile(
        handle="scribe_elara",
        home_biome="crownwatch",
        fishing_level=5,
        cloak_rgb=(52, 108, 186),
        scarf_rgb=(242, 232, 198),
        pack_rgb=(118, 82, 52),
        hat_rgb=(44, 72, 132),
        role="roamer",
        waypoints=((_FX - 11.5, _FZ + 1.6), (_FX - 15.2, _FZ - 2.4), (_FX - 2.2, _FZ - 1.4), (_FX + 4.5, _FZ + 2.2)),
        personality="zen",
        gender="female",
        hair_rgb=(92, 56, 38),
        pants_rgb=(46, 56, 86),
        hat_style="feather_cap",
        outfit_style="coat",
        pack_style="satchel",
    ),
    # --- Petrified Badlands (desert scout) ---
    WandererProfile(
        handle="badlands_kade",
        home_biome="badlands",
        fishing_level=3,
        cloak_rgb=(176, 118, 72),
        scarf_rgb=(192, 64, 52),
        pack_rgb=(126, 88, 56),
        hat_rgb=(148, 104, 64),
        role="roamer",
        waypoints=((_BX + 2.0, _BZ - 2.0), (_BX + 8.0, _BZ + 4.0), (_BX - 4.0, _BZ + 5.0), (_BX - 6.0, _BZ - 3.0)),
        personality="chill",
        gender="male",
        hair_rgb=(64, 46, 34),
        pants_rgb=(88, 66, 48),
        hat_style="bandana",
        outfit_style="poncho",
        pack_style="mining_pack",
    ),
    # --- Obsidian Caldera (volcanic prospector) ---
    WandererProfile(
        handle="caldera_nora",
        home_biome="caldera",
        fishing_level=4,
        cloak_rgb=(84, 58, 96),
        scarf_rgb=(246, 118, 44),
        pack_rgb=(92, 74, 62),
        hat_rgb=(56, 48, 66),
        role="roamer",
        waypoints=((_KLX + 4.0, _KLZ + 4.0), (_KLX + 10.0, _KLZ + 1.0), (_KLX + 6.0, _KLZ - 6.0), (_KLX - 1.0, _KLZ + 2.0)),
        personality="hype",
        gender="female",
        hair_rgb=(188, 76, 42),
        pants_rgb=(44, 42, 52),
        hat_style="none",
        outfit_style="vest",
        pack_style="mining_pack",
    ),
    # --- Golden Prairie (sunlit meadow wanderer) ---
    WandererProfile(
        handle="prairie_finn",
        home_biome="prairie",
        fishing_level=6,
        cloak_rgb=(196, 152, 58),
        scarf_rgb=(76, 168, 224),
        pack_rgb=(132, 92, 52),
        hat_rgb=(196, 158, 78),
        role="roamer",
        waypoints=((_PX - 6.0, _PZ - 4.0), (_PX + 5.0, _PZ - 6.0), (_PX + 8.0, _PZ + 3.0), (_PX - 4.0, _PZ + 6.0)),
        personality="chill",
        gender="male",
        hair_rgb=(194, 146, 72),
        pants_rgb=(72, 92, 118),
        hat_style="feather_cap",
        outfit_style="tunic",
        pack_style="satchel",
    ),
    # --- Boreal Taiga (northern frost trekker) ---
    WandererProfile(
        handle="taiga_astrid",
        home_biome="taiga",
        fishing_level=7,
        cloak_rgb=(64, 152, 168),
        scarf_rgb=(244, 246, 252),
        pack_rgb=(104, 74, 52),
        hat_rgb=(198, 212, 224),
        role="roamer",
        waypoints=((_TX - 8.5, _TZ + 4.0), (_TX - 3.0, _TZ + 8.5), (_TX + 2.5, _TZ + 5.0), (_TX - 5.0, _TZ - 1.5)),
        personality="zen",
        gender="female",
        hair_rgb=(218, 212, 192),
        pants_rgb=(54, 74, 88),
        hat_style="beanie",
        outfit_style="cloak",
        pack_style="bedroll_pack",
    ),
)

WANDERER_ROSTER: tuple[WandererProfile, ...] = tuple(
    replace(
        p,
        skin_rgb=NATURAL_SKIN_TONES[i % len(NATURAL_SKIN_TONES)],
        eye_rgb=NATURAL_EYE_COLORS[(i * 3 + 1) % len(NATURAL_EYE_COLORS)],
    )
    for i, p in enumerate(_RAW_WANDERER_ROSTER)
)


_IDLE_LINES = {
    "mesa": [
        "this canyon sunset hits different",
        "anyone catch a mirage koi yet?",
        "sunburst gar supposedly loves sunset",
        "the campfire over there is so cozy",
        "might hike north through the arch soon",
        "loving these blocky mesas",
    ],
    "dark_forest": [
        "watch the canopy—saw a huge Brown Bear near the hollow tree keep!",
        "the red-and-blue supply wagon made it through from Crownwatch safely",
        "nothing cozier than a crackling campfire under these giant brown oaks",
        "heard Bramwell at The Pinecrest Inn is looking for fresh woodland herbs",
    ],
    "crownwatch": [
        "fresh bread and sage tarts by the market fountain today!",
        "the red and blue pennants look sharp against the morning sky",
        "watch_garrick says the west road into Dark Forest is quiet this hour",
        "smith_toren's forge has been ringing since dawn",
    ],
    "prairie": [
        "these wildflowers go on forever!",
        "did you see the butterflies by the wagon?",
        "pioneer's rest is such a chill camp spot",
        "great view of the peaks from this meadow",
        "golden prairie at noon is unbeatable",
    ],
    "valley": [
        "pinewood cabin vibes are immaculate",
        "waiting for night to hunt moonlight carp",
        "bridge fishing > everything",
        "climbed up to the watchtower earlier",
        "emerald bass keep nibbling my line",
    ],
    "alpine": [
        "brrr worth it for aurora sturgeon tho",
        "that glowing shrine is so cool",
        "the penguins here are adorable!",
        "snowflakes + fishing = peak zen",
        "best dock in the whole game",
    ],
    "taiga": [
        "spotted a brown bear near the cabin!",
        "did a little white stoat just zip past?",
        "frostpine creek is super peaceful",
        "love the snowy evergreens out here",
    ],
    "dwarven": [
        "rich gold veins all over these mountains!",
        "heard zombie dwarves down in the caverns...",
        "the dwarven miners are super chill",
        "loaded minecarts everywhere out here",
    ],
    "coast": [
        "the turquoise water at coral cove is unreal!",
        "watched the little beach crabs scuttling past the pier",
        "heard pirates holed up in a sea cave west of the beach...",
        "best lighthouse sunset in the whole world",
    ],
    "fen": [
        "these marsh lanterns look magical at twilight",
        "spotted a bright red salamander near the cypress roots!",
        "fireflies everywhere over the boardwalk tonight",
        "mind your step off the planks—boggy out here!",
    ],
    "hollow": [
        "the glowing mushrooms here light up the whole steppe!",
        "giant orange mushroom dungeon over to the southeast!",
        "careful poking the roaming mushroom folk—they shoot spores!",
        "twilight glow moths are so pretty",
    ],
}

_FISH_WAIT_LINES = [
    "c'mon big bite...",
    "patience... patience...",
    "ooo bobber moved?!",
    "just vibing by the water",
    "manifesting a shiny rn",
    "one more cast then i explore",
]

_GREET_LINES = [
    "hey there!",
    "good luck out there!",
    "welcome to the zone!",
    "fine day for exploring!",
]

_FISHING_GREET_LINES = [
    "hey! catch anything good?",
    "any luck with the fish?",
    "anything biting over there?",
]

_MINE_DONE_LINES = [
    "struck a solid vein here!",
    "nice ore pocket!",
    "good haul from this seam.",
]

_HERB_DONE_LINES = [
    "fresh sprig for the satchel!",
    "these herbs smell great.",
    "nice wild patch right here.",
]

_CHEER_LINES = [
    "grats!!",
    "no way!! nice catch!",
    "gg!!",
    "huge!! put it in the catch book!",
    "sheesh!!",
]

_WAVE_REPLY_LINES = [
    "o/",
    "hey!!",
    "what's up!",
    "happy exploring!",
    "tight lines!",
]

_CAMP_REACT_LINES = [
    "cozy camp spot!",
    "mind if i warm up by your fire?",
    "nice tent setup!",
    "looks super peaceful here!",
]


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


@dataclass
class SimulatedPlayer:
    profile: WandererProfile
    x: float
    y: float
    z: float
    vy: float = 0.0
    ground_y: float = 0.0
    facing_deg: float = 0.0
    walk_phase: float = 0.0
    speed_ratio: float = 0.0
    grounded: bool = True

    state: str = "idle"  # "roam" | "idle" | "fish_wait" | "fish_bite" | "fish_caught" | "gather_walk" | "mine_swing" | "herb_gather"
    state_timer: float = 0.0
    state_duration: float = 3.0
    wp_idx: int = 0

    # Fishing state for this simulated player
    bobber_x: float = 0.0
    bobber_y: float = 0.0
    bobber_z: float = 0.0
    cast_deg: float = 0.0
    last_catch: tuple[FishSpecies, float, bool] | None = None
    best_fish_cm: float = 0.0

    # Mining / Herbalism autonomous gathering state
    gather_kind: str = ""  # "" | "mine" | "herb"
    gather_x: float = 0.0
    gather_z: float = 0.0
    gather_label: str = ""

    # Overhead speech bubble
    speech_text: str = ""
    speech_until: float = 0.0
    greet_cooldown: float = 0.0
    chat_cooldown: float = 4.0
    in_tavern: bool = False


class MMOSimulator:
    """Drives all ambient simulated MMO explorers and maintains the live zone chat log."""

    def __init__(self, world: WorldData, seed: int = 42) -> None:
        self.world = world
        self.rng = random.Random(seed)
        self.players: list[SimulatedPlayer] = []
        self.chat_log: list[ChatMessage] = []
        self.elapsed: float = 0.0
        self._max_log = 64
        self._recent_idle: list[str] = []
        self.emergence: object | None = None

        self._spawn_roster()
        self.push_chat(
            ChatMessage(
                sender="System",
                biome="world",
                text=f"Mesa Commons ({len(self.players) + 1} online).",
                rgb=(146, 224, 252),
                is_system=True,
            )
        )

    def _spawn_roster(self) -> None:
        for idx, prof in enumerate(WANDERER_ROSTER):
            if prof.role == "angler" and prof.fishing_spot is not None:
                sx, sz, sdeg = prof.fishing_spot
                init_state = "fish_wait"
            else:
                sx, sz = prof.waypoints[0]
                sdeg = self.rng.uniform(-180.0, 180.0)
                init_state = "roam" if prof.role == "roamer" else "idle"

            gy, _ = self.world.sample_ground(sx, sz)
            sp = SimulatedPlayer(
                profile=prof,
                x=sx,
                y=gy,
                z=sz,
                ground_y=gy,
                facing_deg=sdeg,
                state=init_state,
                state_duration=self.rng.uniform(2.5, 6.5),
                chat_cooldown=self.rng.uniform(2.5, 9.0) + idx * 1.1,
            )
            if init_state == "fish_wait":
                self._start_fishing(sp)
            self.players.append(sp)

    def push_chat(self, msg: ChatMessage) -> None:
        self.chat_log.append(msg)
        if len(self.chat_log) > self._max_log:
            self.chat_log = self.chat_log[-self._max_log :]

    def push_dialogue(
        self,
        sender: str,
        biome: str,
        text: str,
        rgb: tuple[int, int, int] = (234, 240, 250),
    ) -> None:
        """Append spoken player or monster dialogue (visible in 'All' and 'Dialogue' tabs)."""
        self.push_chat(
            ChatMessage(
                sender=sender,
                biome=biome,
                text=text,
                rgb=rgb,
                is_system=False,
                channel="dialogue",
            )
        )

    def push_combat(self, text: str, rgb: tuple[int, int, int] = (255, 198, 126)) -> None:
        """Append a combat log entry (visible in both 'All' and 'Combat' chat tabs)."""
        self.push_chat(
            ChatMessage(
                sender="Combat",
                biome="Combat",
                text=text,
                rgb=rgb,
                is_system=False,
                channel="combat",
            )
        )

    def all_messages(self, tab: str = "all") -> list[ChatMessage]:
        """Return all stored chat entries filtered by tab ('all' | 'dialogue' | 'combat')."""
        if tab == "combat":
            return [m for m in self.chat_log if m.channel == "combat"]
        if tab == "dialogue":
            return [
                m for m in self.chat_log
                if m.channel == "dialogue" or (m.channel == "general" and not m.is_system)
            ]
        return list(self.chat_log)

    def recent_messages(self, tab: str = "all", limit: int = 6) -> list[ChatMessage]:
        """Return up to `limit` most recent chat entries filtered by tab ('all' | 'dialogue' | 'combat')."""
        return self.all_messages(tab=tab)[-limit:]

    def _say(self, sp: SimulatedPlayer, text: str, duration: float = 4.6, to_log: bool = True) -> None:
        sp.speech_text = text
        sp.speech_until = self.elapsed + duration
        if to_log:
            b_name = BIOME_DISPLAY_NAMES[dominant_biome(sp.x, sp.z)].split()[0].title()
            self.push_dialogue(sender=sp.profile.handle, biome=b_name, text=text, rgb=(234, 240, 250))

    def _start_fishing(self, sp: SimulatedPlayer) -> bool:
        target = find_cast_target(sp.x, sp.z, sp.facing_deg, self.world)
        if target is None and sp.profile.fishing_spot is not None:
            fx, fz, fdeg = sp.profile.fishing_spot
            target = find_cast_target(fx, fz, fdeg, self.world)
            if target is not None:
                sp.facing_deg = fdeg
        if target is None:
            sp.state = "idle"
            sp.state_timer = 0.0
            sp.state_duration = 3.0
            return False

        bx, by, bz = target
        sp.bobber_x, sp.bobber_y, sp.bobber_z = bx, by, bz
        sp.cast_deg = math.degrees(math.atan2(bx - sp.x, bz - sp.z))
        sp.facing_deg = sp.cast_deg
        sp.state = "fish_wait"
        sp.state_timer = 0.0
        sp.state_duration = self.rng.uniform(4.5, 9.5)
        return True

    def notify_local_player_wave(self, px: float, pz: float) -> str:
        """Called when the local player presses [Y] to wave/say hi; nearby wanderers react!"""
        b_name = BIOME_DISPLAY_NAMES[dominant_biome(px, pz)].split()[0].title()
        self.push_dialogue(sender="You", biome=b_name, text="waves! o/", rgb=(124, 242, 184))

        replied = 0
        for sp in self.players:
            dist = math.hypot(sp.x - px, sp.z - pz)
            if dist < 14.0:
                # Turn toward player, do a happy little hop, and reply!
                if sp.state not in ("fish_wait", "fish_bite"):
                    sp.facing_deg = math.degrees(math.atan2(px - sp.x, pz - sp.z))
                    if sp.grounded:
                        sp.vy = 5.4
                        sp.grounded = False
                if replied < 2:
                    self._say(sp, self.rng.choice(_WAVE_REPLY_LINES), duration=3.8, to_log=True)
                    replied += 1
        return "You waved to nearby explorers!"

    def notify_local_player_catch(
        self,
        px: float,
        pz: float,
        species: FishSpecies,
        size_cm: float,
        is_shiny: bool,
        is_new_pb: bool = False,
    ) -> None:
        """Record local player's catch quietly; only log/cheer for personal bests or super-rare shiny catches."""
        if is_new_pb and not is_shiny:
            self.push_chat(
                ChatMessage(
                    sender="System",
                    biome="world",
                    text=f"New personal best! Caught a {species.name} ({size_cm:.1f} cm)!",
                    rgb=(142, 232, 194),
                    is_system=True,
                )
            )
        # Nearby wanderers only cheer for Shiny, Personal Best, or rare occasional Mythic catches
        notable = is_shiny or is_new_pb or (species.rarity == "mythic" and self.rng.random() < 0.35)
        if not notable:
            return
        cheered = 0
        for sp in self.players:
            if math.hypot(sp.x - px, sp.z - pz) < 15.0 and cheered < 2:
                self._say(sp, self.rng.choice(_CHEER_LINES), duration=4.0, to_log=True)
                if sp.grounded and sp.state not in ("fish_wait", "fish_bite"):
                    sp.vy = 5.6
                    sp.grounded = False
                cheered += 1

    def notify_local_player_camp(self, cx: float, cz: float) -> None:
        """Announce a newly pitched player camp and let nearby wanderers react."""
        b_name = BIOME_DISPLAY_NAMES[dominant_biome(cx, cz)].title()
        self.push_chat(
            ChatMessage(
                sender="System",
                biome="world",
                text=f"You pitched a camp in {b_name}!",
                rgb=(255, 204, 118),
                is_system=True,
            )
        )
        reacted = 0
        for sp in self.players:
            if math.hypot(sp.x - cx, sp.z - cz) < 16.0 and reacted < 2:
                self._say(sp, self.rng.choice(_CAMP_REACT_LINES), duration=4.2, to_log=True)
                reacted += 1

    def notify_local_player_mine(
        self,
        px: float,
        pz: float,
        mineral_name: str,
        carats: float,
        is_shiny: bool,
        rarity: str,
        in_tomb: bool = False,
    ) -> None:
        """Log local player's mineral extraction (no global shiny announcements!) and let nearby explorers cheer."""
        if not is_shiny:
            loc_tag = " in Sunken Sun Tomb" if in_tomb else ""
            self.push_chat(
                ChatMessage(
                    sender="System",
                    biome="world",
                    text=f"You mined {mineral_name} ({carats:.1f} ct){loc_tag}!",
                    rgb=(246, 186, 102),
                    is_system=True,
                )
            )
        if in_tomb:
            return
        exciting = is_shiny or rarity in ("rare", "mythic")
        cheered = 0
        for sp in self.players:
            if math.hypot(sp.x - px, sp.z - pz) < 15.0 and (exciting or self.rng.random() < 0.45):
                if cheered < 2:
                    self._say(sp, self.rng.choice(_CHEER_LINES), duration=4.0, to_log=True)
                    cheered += 1

    def _try_start_gather(self, sp: SimulatedPlayer) -> bool:
        """Look for a nearby ore deposit or herb node for an explorer to mine or forage."""
        candidates: list[tuple[str, float, float, str, float]] = []
        for dep in getattr(self.world, "ore_deposits", ()):
            d = math.hypot(dep.x - sp.x, dep.z - sp.z)
            if 0.6 <= d <= 20.0:
                candidates.append(("mine", dep.x, dep.z, getattr(dep, "label", "ore"), d))
        for hn in getattr(self.world, "herb_nodes", ()):
            d = math.hypot(hn.x - sp.x, hn.z - sp.z)
            if 0.6 <= d <= 20.0:
                candidates.append(("herb", hn.x, hn.z, getattr(hn, "label", "herb"), d))
        if not candidates:
            return False
        candidates.sort(key=lambda c: c[4])
        pool = candidates[:4]
        kind, gx, gz, lbl, _ = self.rng.choice(pool)
        sp.gather_kind = kind
        sp.gather_x = gx
        sp.gather_z = gz
        sp.gather_label = lbl
        sp.state = "gather_walk"
        sp.state_timer = 0.0
        sp.state_duration = 9.0
        return True

    def _someone_fishing_nearby(self, x: float, z: float, local_is_fishing: bool, radius: float = 14.0) -> bool:
        if local_is_fishing:
            return True
        for other in self.players:
            if other.in_tavern:
                continue
            if other.state in ("fish_wait", "fish_bite", "fish_caught"):
                if math.hypot(other.x - x, other.z - z) <= radius:
                    return True
        return False

    def update(
        self,
        dt: float,
        local_px: float,
        local_pz: float,
        phase_name: str,
        local_is_fishing: bool = False,
    ) -> None:
        dt = min(dt, 0.05)
        self.elapsed += dt

        visiting_handle = getattr(self.emergence, "visiting_explorer_handle", None) if self.emergence is not None else None
        for sp in self.players:
            sp.in_tavern = (visiting_handle is not None and sp.profile.handle == visiting_handle)
            if sp.in_tavern:
                continue
            sp.state_timer += dt
            sp.greet_cooldown = max(0.0, sp.greet_cooldown - dt)
            sp.chat_cooldown = max(0.0, sp.chat_cooldown - dt)

            dist_to_local = math.hypot(sp.x - local_px, sp.z - local_pz)

            # Skip per-frame movement/terrain physics for far-off explorers (>68u); keep chat & fishing timers live!
            if dist_to_local > 68.0:
                if sp.state == "fish_wait" and sp.state_timer >= sp.state_duration:
                    sp.state = "fish_bite"
                    sp.state_timer = 0.0
                    sp.state_duration = 0.8
                elif sp.state == "fish_bite" and sp.state_timer >= sp.state_duration:
                    sp.state = "roam"
                    sp.state_timer = 0.0
                    sp.state_duration = self.rng.uniform(4.0, 9.0)
                continue

            # Vertical hop physics
            sp.vy -= 17.5 * dt
            sp.y += sp.vy * dt
            gy, _ = self.world.sample_ground(sp.x, sp.z)
            sp.ground_y = gy
            if sp.y <= gy:
                sp.y = gy
                sp.vy = 0.0
                sp.grounded = True

            # Friendly proximity greeting when the local player walks right up to a wanderer!
            if dist_to_local < 4.8 and sp.greet_cooldown <= 0.0 and self.elapsed > sp.speech_until:
                sp.greet_cooldown = self.rng.uniform(22.0, 38.0)
                if self._someone_fishing_nearby(sp.x, sp.z, local_is_fishing) and self.rng.random() < 0.45:
                    g_line = self.rng.choice(_FISHING_GREET_LINES)
                else:
                    g_line = self.rng.choice(_GREET_LINES)
                self._say(sp, g_line, duration=4.0, to_log=True)

            # Behavior state transitions
            if sp.state == "roam":
                tx, tz = sp.profile.waypoints[sp.wp_idx]
                dx, dz = tx - sp.x, tz - sp.z
                d = math.hypot(dx, dz)
                if d < 0.55:
                    sp.wp_idx = (sp.wp_idx + 1) % len(sp.profile.waypoints)
                    sp.speed_ratio = 0.0
                    # Anglers sometimes stop to fish; roamers/campers sometimes mine ore or forage herbs!
                    if sp.profile.fishing_spot is not None and self.rng.random() < 0.45:
                        sp.x, sp.z = sp.profile.fishing_spot[0], sp.profile.fishing_spot[1]
                        sp.facing_deg = sp.profile.fishing_spot[2]
                        self._start_fishing(sp)
                    elif self.rng.random() < 0.36 and self._try_start_gather(sp):
                        pass
                    else:
                        sp.state = "idle"
                        sp.state_timer = 0.0
                        # Daily schedule: roamers rest longer around camps at NIGHT, move briskly by DAY
                        if phase_name == "NIGHT":
                            sp.state_duration = self.rng.uniform(5.2, 9.5)
                            if self.emergence is not None and self.rng.random() < 0.25:
                                self.emergence.get_npc_state(sp.profile.handle).remember(
                                    "warmed up by the campfire under starlight",
                                    mood_delta=0.10,
                                )
                        else:
                            sp.state_duration = self.rng.uniform(2.5, 5.5)
                else:
                    spd = 2.6 if sp.profile.personality == "zen" else 3.3
                    nx = sp.x + (dx / d) * spd * dt
                    nz = sp.z + (dz / d) * spd * dt
                    nx, nz = self.world.resolve_collisions(nx, nz, player_radius=0.32)
                    ngy, _ = self.world.sample_ground(nx, nz)
                    if ngy <= sp.y + 0.85:
                        sp.x, sp.z = nx, nz
                        if sp.grounded:
                            sp.y = ngy
                    else:
                        # Skip obstructed waypoint cleanly
                        sp.wp_idx = (sp.wp_idx + 1) % len(sp.profile.waypoints)

                    target_deg = math.degrees(math.atan2(dx, dz))
                    sp.facing_deg = _wrap_deg(sp.facing_deg + _wrap_deg(target_deg - sp.facing_deg) * (1.0 - math.exp(-9.0 * dt)))
                    sp.speed_ratio = min(1.0, spd / 4.2)
                    sp.walk_phase += dt * (4.5 + spd * 1.4)

                    # Occasional playful MMO bunny-hop while roaming!
                    if sp.grounded and self.rng.random() < 0.004:
                        sp.vy = 5.4
                        sp.grounded = False

            elif sp.state == "gather_walk":
                dx, dz = sp.gather_x - sp.x, sp.gather_z - sp.z
                d = math.hypot(dx, dz)
                if d <= 1.75:
                    sp.speed_ratio = 0.0
                    sp.facing_deg = math.degrees(math.atan2(dx, dz))
                    sp.state = "mine_swing" if sp.gather_kind == "mine" else "herb_gather"
                    sp.state_timer = 0.0
                    sp.state_duration = self.rng.uniform(3.4, 5.4) if sp.gather_kind == "mine" else self.rng.uniform(2.6, 4.2)
                elif sp.state_timer >= sp.state_duration:
                    sp.gather_kind = ""
                    sp.state = "roam"
                    sp.state_timer = 0.0
                else:
                    spd = 2.8 if sp.profile.personality == "zen" else 3.3
                    nx = sp.x + (dx / d) * spd * dt
                    nz = sp.z + (dz / d) * spd * dt
                    nx, nz = self.world.resolve_collisions(nx, nz, player_radius=0.32)
                    ngy, _ = self.world.sample_ground(nx, nz)
                    if ngy <= sp.y + 0.85:
                        sp.x, sp.z = nx, nz
                        if sp.grounded:
                            sp.y = ngy
                    else:
                        sp.gather_kind = ""
                        sp.state = "roam"
                        sp.state_timer = 0.0
                    target_deg = math.degrees(math.atan2(dx, dz))
                    sp.facing_deg = _wrap_deg(sp.facing_deg + _wrap_deg(target_deg - sp.facing_deg) * (1.0 - math.exp(-9.0 * dt)))
                    sp.speed_ratio = min(1.0, spd / 4.2)
                    sp.walk_phase += dt * (4.5 + spd * 1.4)

            elif sp.state == "mine_swing":
                sp.speed_ratio = 0.0
                sp.walk_phase += dt * 7.5
                if sp.state_timer >= sp.state_duration:
                    if self.emergence is not None:
                        self.emergence.get_npc_state(sp.profile.handle).remember(
                            f"mined {sp.gather_label or 'ore'}",
                            mood_delta=0.14,
                        )
                        if getattr(self.emergence, "history", None) is not None:
                            b_pretty = BIOME_DISPLAY_NAMES.get(dominant_biome(sp.x, sp.z), "the wilds").title()
                            self.emergence.history.record(
                                f"{sp.profile.handle} mined {sp.gather_label or 'ore'} in {b_pretty}.",
                                category="gathering",
                            )
                    if dist_to_local < 18.0 and self.elapsed > sp.speech_until and self.rng.random() < 0.25:
                        self._say(sp, self.rng.choice(_MINE_DONE_LINES), duration=3.8, to_log=False)
                    sp.gather_kind = ""
                    sp.state = "roam"
                    sp.state_timer = 0.0

            elif sp.state == "herb_gather":
                sp.speed_ratio = 0.0
                sp.walk_phase += dt * 5.2
                if sp.state_timer >= sp.state_duration:
                    if self.emergence is not None:
                        self.emergence.get_npc_state(sp.profile.handle).remember(
                            f"gathered {sp.gather_label or 'wild herbs'}",
                            mood_delta=0.14,
                        )
                        if getattr(self.emergence, "history", None) is not None:
                            b_pretty = BIOME_DISPLAY_NAMES.get(dominant_biome(sp.x, sp.z), "the wilds").title()
                            self.emergence.history.record(
                                f"{sp.profile.handle} gathered {sp.gather_label or 'wild herbs'} in {b_pretty}.",
                                category="gathering",
                            )
                    if dist_to_local < 18.0 and self.elapsed > sp.speech_until and self.rng.random() < 0.22:
                        self._say(sp, self.rng.choice(_HERB_DONE_LINES), duration=3.8, to_log=False)
                    sp.gather_kind = ""
                    sp.state = "roam"
                    sp.state_timer = 0.0

            elif sp.state == "idle":
                sp.speed_ratio *= math.exp(-6.0 * dt)
                sp.walk_phase *= math.exp(-6.0 * dt)
                if sp.state_timer >= sp.state_duration:
                    if sp.profile.role == "angler" and sp.profile.fishing_spot is not None and self.rng.random() < 0.72:
                        sp.x, sp.z = sp.profile.fishing_spot[0], sp.profile.fishing_spot[1]
                        sp.facing_deg = sp.profile.fishing_spot[2]
                        self._start_fishing(sp)
                    elif self.rng.random() < 0.32 and self._try_start_gather(sp):
                        pass
                    else:
                        sp.state = "roam"
                        sp.state_timer = 0.0

            elif sp.state == "fish_wait":
                sp.speed_ratio = 0.0
                if sp.state_timer >= sp.state_duration:
                    sp.state = "fish_bite"
                    sp.state_timer = 0.0
                    sp.state_duration = 1.15

            elif sp.state == "fish_bite":
                if sp.state_timer >= sp.state_duration:
                    biome = dominant_biome(sp.bobber_x, sp.bobber_z)
                    species, size_cm, is_shiny = roll_fish_catch(
                        biome, phase_name, sp.profile.fishing_level, rng=self.rng
                    )
                    sp.last_catch = (species, size_cm, is_shiny)
                    sp.state = "fish_caught"
                    sp.state_timer = 0.0
                    sp.state_duration = 2.4

                    # Track personal-best fish record (via emergence if present, else local field)
                    if self.emergence is not None:
                        beat_pb, _ = self.emergence.record_fish_catch(sp.profile.handle, species.name, size_cm)
                        st = self.emergence.get_npc_state(sp.profile.handle)
                        st.remember(f"caught a {species.name}", mood_delta=0.20)
                        if is_shiny or beat_pb:
                            b_pretty = BIOME_DISPLAY_NAMES.get(biome, biome.title()).title()
                            tag = "shiny " if is_shiny else "personal-best "
                            self.emergence.record_event(
                                f"{sp.profile.handle} landed a {tag}{size_cm:.0f} cm {species.name} in {b_pretty}",
                                category="gathering",
                            )
                    else:
                        beat_pb = (sp.best_fish_cm > 0.0) and (size_cm > sp.best_fish_cm)
                    if size_cm > sp.best_fish_cm:
                        sp.best_fish_cm = size_cm

                    # Only speak/announce when beating their own personal record or catching a super-rare shiny!
                    if is_shiny:
                        if dist_to_local < 18.0:
                            self._say(sp, f"no way!! a shiny {species.name}!", duration=4.4, to_log=False)
                        if sp.grounded:
                            sp.vy = 5.8
                            sp.grounded = False
                    elif beat_pb:
                        if dist_to_local < 18.0:
                            self._say(
                                sp,
                                f"new personal best! {size_cm:.0f}cm {species.name}!",
                                duration=4.2,
                                to_log=(dist_to_local < 22.0),
                            )
                        if sp.grounded:
                            sp.vy = 5.6
                            sp.grounded = False

            elif sp.state == "fish_caught":
                if sp.state_timer >= sp.state_duration:
                    sp.last_catch = None
                    if sp.profile.role == "angler" and self.rng.random() < 0.80:
                        self._start_fishing(sp)
                    else:
                        sp.state = "roam"
                        sp.state_timer = 0.0

            # Organic ambient chatter (only log to chat if in same/nearby biome so chat feels lively, not spammy!)
            if sp.chat_cooldown <= 0.0 and self.elapsed > sp.speech_until:
                sp.chat_cooldown = self.rng.uniform(11.0, 24.0)
                if dist_to_local < 28.0:
                    if sp.state == "fish_wait" and self.rng.random() < 0.65:
                        line = self.rng.choice(_FISH_WAIT_LINES)
                    else:
                        b = dominant_biome(sp.x, sp.z)
                        ctx = build_biome_context(b)
                        em_ctx, em_tpls = build_emergence_context(
                            self.emergence,
                            sp.profile.handle,
                            rng=self.rng,
                            biome_id=sp.profile.home_biome,
                        )
                        ctx.update(em_ctx)
                        extras = list(_IDLE_LINES.get(b, ())) + em_tpls
                        line = generate_dialogue(
                            "overworld_idle",
                            rng=self.rng,
                            context=ctx,
                            recent=self._recent_idle,
                            extra_templates=extras,
                        )
                        self._recent_idle.append(line)
                        if len(self._recent_idle) > 10:
                            self._recent_idle.pop(0)
                    self._say(sp, line, duration=4.5, to_log=True)
