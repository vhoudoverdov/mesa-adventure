"""Engine-agnostic simulated MMO player roster, roaming/fishing AI, and reactive chat system.

Gives mesa-adventure the cozy feel of a living multiplayer world: other explorers
roam scenic trails, gather around campfires, cast fishing lines off bridges and docks,
celebrate rare/shiny catches, and chat via floating overhead bubbles + a zone chat feed.
"""
from __future__ import annotations

import math
import random
import textwrap
import zlib
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace

from assets.npcs.explorer_gear import ExplorerGear, build_explorer_gear
from assets.professions.fishing import FishSpecies, find_cast_target, roll_fish_catch
from core.dialogue_grammar import (
    build_biome_context,
    build_emergence_context,
    generate_dialogue,
    is_economy_dialogue,
)
from core.steering import face_detour, nav_of, steer_step
from world.overworld_data import (
    ALPINE_CENTER,
    BADLANDS_CENTER,
    BIOME_DISPLAY_NAMES,
    CALDERA_CENTER,
    CINDERSTEAD_CENTER,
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


# --- Bestiary Cards between explorers who meet near the player (`_scan_card_meetings`) ---
CARD_STATES: frozenset[str] = frozenset({"card_walk", "card_ready", "card_game"})
CARD_MEET_RADIUS: float = 14.0          # close enough to notice each other and wander over
CARD_MEET_CHANCE: float = 0.30          # per meeting; a refusal keeps both from asking again for a while
CARD_REFUSE_COOLDOWN: tuple[float, float] = (45.0, 90.0)
CARD_REMATCH_COOLDOWN: tuple[float, float] = (300.0, 600.0)
CARD_GAME_SECONDS: tuple[float, float] = (22.0, 34.0)
CARD_WALK_TIMEOUT: float = 14.0
CARD_SEAT_OFFSET: float = 0.95          # each player sits this far from the crate between them
VISIT_NEIGHBOR_CHANCE: float = 0.08     # a roaming explorer drops in on another who lives in the same biome
VISIT_NEIGHBOR_RADIUS: float = 45.0

_CARD_INVITE_LINES: tuple[str, ...] = (
    "Got your deck on you? Quick game of Bestiary Cards?",
    "Sit a minute. I've been dying to try this new card opener.",
    "Cards? Loser buys the next round at the Pinecrest.",
)
_CARD_WIN_LINES: tuple[str, ...] = (
    "And that flips the whole row! Good game.",
    "Ha! Never leave a corner open. Good game, though.",
    "That's the match. Same time next week?",
)
_CARD_LOSS_LINES: tuple[str, ...] = (
    "I had you until that last card. Well played.",
    "Back to the Binder for me. Good game.",
)

ECONOMY_CHAT_RGB: tuple[int, int, int] = (56, 156, 88)


@dataclass(frozen=True)
class ChatMessage:
    sender: str
    biome: str
    text: str
    rgb: tuple[int, int, int] = (232, 238, 248)
    is_system: bool = False
    channel: str = "general"  # "general" | "dialogue" | "combat"
    is_economy: bool = False


CHAT_MODES: tuple[str, ...] = ("compact", "expanded", "off")
EVENT_LINGER_SECONDS: float = 6.0  # world-event party lingers at the meet after the fight, then returns home

# Blood Moon skirmishes (`MMOSimulator.update_skirmishes`): explorers fight undead that rise near them.
SKIRMISH_SIGHT: float = 11.0          # an explorer notices a foe this close
SKIRMISH_RANGE: float = 2.4           # ...walks up to this range and swings
SKIRMISH_SPEED: float = 3.4
SKIRMISH_STRIKE_EVERY: float = 1.1
SKIRMISH_HIT_FRACTION: float = 0.13   # of the foe's max HP per strike, x explorer skill (0.70..1.40)
SKIRMISH_PLAYER_RADIUS: float = 52.0  # only explorers near the player are simulated (the rest stay abstract)
SKIRMISH_WIN_LINES: tuple[str, ...] = ("Back to the grave.", "Stay down!", "One less bonewalker.", "Ha - nothing to it.")

# World-event live boss combat (`MMOSimulator.update_world_event_combat`): generic for any world boss.
WORLD_EVENT_CHARGE_SPEED: float = 4.1   # speed when rushing the boss or repositioning around it
WORLD_EVENT_RETREAT_SPEED: float = 3.5  # speed when peeling back toward the meet point
WORLD_EVENT_STRIKE_PAD: float = 1.85    # standoff beyond `boss.collision_radius` to swing
WORLD_EVENT_STRIKE_EVERY: float = 1.15  # base seconds between explorer weapon strikes
WORLD_EVENT_BATTLE_LINES: tuple[str, ...] = (
    "Keep on it!", "Watch that swing!", "Flank it!", "Don't let up!", "Hold the line!",
)
WORLD_EVENT_RETREAT_LINES: tuple[str, ...] = (
    "Taking heavy hits!", "Pulling back!", "Need a breather!", "Too rough - falling back!",
)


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
    fit=None,
) -> list[tuple[str, tuple[int, int, int]]]:
    """Word-wrap all chronological ChatMessages into visual lines without truncating.

    `fit(line)` wraps by drawn width and returns newline-joined text; without it `max_chars` is used.
    """
    width = max(16, int(max_chars))
    wrapped: list[tuple[str, tuple[int, int, int]]] = []
    for m in messages:
        full = format_chat_message(m)
        parts = fit(full).split("\n") if fit else textwrap.wrap(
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
_CSX, _CSZ = CINDERSTEAD_CENTER
_DFX, _DFZ = DARK_FOREST_CENTER
_CWX, _CWZ = CROWNWATCH_CENTER
_FAX, _FAZ = FAIRE_CENTER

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
        role="roamer",
        waypoints=(
            (_VX - 1.8, _VZ - 1.5),
            (_VX + 6.0, _VZ - 2.0),
            (_VX + 4.0, _VZ + 8.0),
            (_VX - 8.0, _VZ + 4.0),
            (_VX - 3.6, _VZ - 3.5),
        ),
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
        role="roamer",
        waypoints=(
            (_VX - 5.4, _VZ - 16.5),
            (_VX - 12.0, _VZ - 10.0),
            (_VX - 14.0, _VZ - 18.0),
            (_VX + 2.0, _VZ - 24.0),
            (_VX + 16.0, _VZ - 14.0),
            (_VX + 22.0, _VZ - 17.0),
        ),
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
        waypoints=((_TX - 5.5, _TZ - 0.5), (_TX - 1.5, _TZ + 2.5), (_TX - 6.0, _TZ + 5.0), (_TX - 8.0, _TZ - 2.0)),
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
        waypoints=((_TX + 6.5, _TZ - 2.5), (_TX + 8.0, _TZ + 3.5), (_TX + 7.2, _TZ + 7.0), (_TX + 4.8, _TZ - 5.0)),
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
        waypoints=((_FX + 6.5, _FZ + 5.6), (_FX + 16.6, _FZ + 13.7), (_FX + 7.6, _FZ + 13.2), (_FX + 14.4, _FZ + 3.9)),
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
        waypoints=((_CWX - 2.0, _CWZ - 2.0), (_CWX - 16.0, _CWZ - 10.0), (_CWX - 12.0, _CWZ - 22.0), (_CWX + 4.0, _CWZ - 24.0)),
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
        waypoints=((_FAX + 8.0, _FAZ), (_FAX + 4.0, _FAZ + 10.0), (_FAX + 20.0, _FAZ - 12.0), (_FAX + 6.0, _FAZ - 12.0)),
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
        waypoints=((_CWX + 14.0, _CWZ - 2.0), (_CWX + 14.0, _CWZ - 16.0), (_CWX + 27.0, _CWZ - 14.0), (_CWX + 30.0, _CWZ - 2.0)),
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
        waypoints=((_FAX - 16.0, _FAZ + 8.0), (_FAX - 8.0, _FAZ), (_FAX - 6.0, _FAZ + 12.0), (_FAX - 4.0, _FAZ - 10.0)),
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
        waypoints=((_TX - 8.5, _TZ + 4.0), (_TX - 3.0, _TZ + 8.5), (_TX - 1.0, _TZ + 6.5), (_TX - 7.5, _TZ + 0.5)),
        personality="zen",
        gender="female",
        hair_rgb=(218, 212, 192),
        pants_rgb=(54, 74, 88),
        hat_style="beanie",
        outfit_style="cloak",
        pack_style="bedroll_pack",
    ),
    # --- Cinderstead (shard-hunting scavenger) ---
    WandererProfile(
        handle="wyrd_gideon",
        home_biome="cinderstead",
        fishing_level=5,
        cloak_rgb=(54, 60, 56),
        scarf_rgb=(112, 232, 92),
        pack_rgb=(78, 66, 52),
        hat_rgb=(44, 46, 44),
        role="roamer",
        waypoints=((_CSX + 20.0, _CSZ + 4.0), (_CSX + 13.0, _CSZ - 2.0), (_CSX + 16.0, _CSZ + 10.0), (_CSX + 24.0, _CSZ + 2.0)),
        personality="chill",
        gender="male",
        hair_rgb=(72, 68, 62),
        pants_rgb=(46, 44, 42),
        hat_style="hood",
        outfit_style="tunic",
        pack_style="mining_pack",
    ),
    # --- Lantern Fen (heron-patient angler of the western pools) ---
    WandererProfile(
        handle="bog_barnaby",
        home_biome="fen",
        fishing_level=7,
        cloak_rgb=(96, 112, 78),
        scarf_rgb=(228, 176, 84),
        pack_rgb=(104, 82, 56),
        hat_rgb=(82, 96, 70),
        role="angler",
        waypoints=((_FX - 35.1, _FZ + 13.7), (_FX - 22.8, _FZ + 0.9), (_FX - 43.6, _FZ + 2.3), (_FX - 29.0, _FZ + 4.5)),
        fishing_spot=(_FX - 35.1, _FZ + 13.7, -60.0),
        personality="zen",
        gender="male",
        hair_rgb=(142, 136, 124),
        pants_rgb=(58, 62, 48),
        hat_style="wide_brim",
        outfit_style="poncho",
        pack_style="satchel",
    ),
    # --- Dwarven Mountains (copper prospector working the southern scree) ---
    WandererProfile(
        handle="copper_dagna",
        home_biome="dwarven",
        fishing_level=2,
        cloak_rgb=(186, 104, 58),
        scarf_rgb=(86, 166, 176),
        pack_rgb=(108, 72, 48),
        hat_rgb=(148, 96, 62),
        role="roamer",
        waypoints=((_DX - 1.3, _DZ - 40.7), (_DX - 6.7, _DZ - 9.3), (_DX - 31.2, _DZ - 9.7), (_DX - 32.3, _DZ - 42.8)),
        personality="hype",
        gender="female",
        hair_rgb=(204, 112, 52),
        pants_rgb=(66, 54, 46),
        hat_style="bandana",
        outfit_style="coat",
        pack_style="mining_pack",
    ),
    # --- Coral Cove (surf angler below the navigator's landing) ---
    WandererProfile(
        handle="tidepool_remy",
        home_biome="coast",
        fishing_level=8,
        cloak_rgb=(236, 132, 96),
        scarf_rgb=(68, 164, 196),
        pack_rgb=(182, 140, 92),
        hat_rgb=(238, 214, 152),
        role="angler",
        waypoints=((_CX + 44.3, _CZ - 15.3), (_CX + 43.1, _CZ - 34.5), (_CX + 28.7, _CZ - 41.3), (_CX + 33.6, _CZ - 24.0)),
        fishing_spot=(_CX + 44.3, _CZ - 15.3, -120.0),
        personality="hype",
        gender="male",
        hair_rgb=(58, 40, 30),
        pants_rgb=(92, 128, 142),
        hat_style="bandana",
        outfit_style="vest",
        pack_style="rucksack",
    ),
    # --- Mushroom Hollow (spore-lamp botanist of the southern ring) ---
    WandererProfile(
        handle="glimmer_odette",
        home_biome="hollow",
        fishing_level=4,
        cloak_rgb=(92, 118, 208),
        scarf_rgb=(238, 160, 226),
        pack_rgb=(126, 94, 72),
        hat_rgb=(74, 88, 164),
        role="roamer",
        waypoints=((_HX + 9.2, _HZ - 47.4), (_HX + 7.9, _HZ - 17.2), (_HX + 30.0, _HZ - 19.1), (_HX + 33.3, _HZ - 42.0)),
        personality="zen",
        gender="female",
        hair_rgb=(236, 220, 206),
        pants_rgb=(76, 72, 118),
        hat_style="hood",
        outfit_style="cloak",
        pack_style="herb_basket",
    ),
    # --- Petrified Badlands (big-game tracker on the western flats) ---
    WandererProfile(
        handle="dusty_marisol",
        home_biome="badlands",
        fishing_level=3,
        cloak_rgb=(204, 146, 92),
        scarf_rgb=(72, 142, 132),
        pack_rgb=(136, 92, 58),
        hat_rgb=(172, 122, 74),
        role="roamer",
        waypoints=((_BX - 45.6, _BZ + 34.0), (_BX - 37.9, _BZ + 3.7), (_BX - 20.6, _BZ + 32.9), (_BX - 15.7, _BZ + 2.4)),
        personality="hype",
        gender="female",
        hair_rgb=(46, 32, 26),
        pants_rgb=(108, 80, 56),
        hat_style="wide_brim",
        outfit_style="vest",
        pack_style="quiver",
    ),
    # --- Obsidian Caldera (ember-reading geomancer west of the keep) ---
    WandererProfile(
        handle="ember_idris",
        home_biome="caldera",
        fishing_level=3,
        cloak_rgb=(152, 52, 44),
        scarf_rgb=(248, 196, 92),
        pack_rgb=(86, 66, 58),
        hat_rgb=(72, 44, 48),
        role="roamer",
        waypoints=((_KLX - 35.1, _KLZ - 27.6), (_KLX - 10.9, _KLZ - 26.0), (_KLX - 35.0, _KLZ - 3.2), (_KLX - 12.9, _KLZ - 3.8)),
        personality="zen",
        gender="male",
        hair_rgb=(32, 26, 28),
        pants_rgb=(52, 44, 48),
        hat_style="hood",
        outfit_style="cloak",
        pack_style="mining_pack",
    ),
    # --- Cinderstead (charcoal burner past the crater rim) ---
    WandererProfile(
        handle="ashen_tobias",
        home_biome="cinderstead",
        fishing_level=3,
        cloak_rgb=(112, 108, 106),
        scarf_rgb=(232, 108, 58),
        pack_rgb=(84, 68, 54),
        hat_rgb=(88, 84, 84),
        role="roamer",
        waypoints=((_CSX - 29.3, _CSZ - 26.0), (_CSX - 32.1, _CSZ - 6.5), (_CSX - 9.8, _CSZ - 2.0), (_CSX - 10.3, _CSZ - 29.9)),
        personality="chill",
        gender="male",
        hair_rgb=(168, 160, 150),
        pants_rgb=(60, 56, 54),
        hat_style="beanie",
        outfit_style="coat",
        pack_style="bedroll_pack",
    ),
    # --- Alpine Snow Peaks (ridge trapper below the Star Sanctum) ---
    WandererProfile(
        handle="summit_kofi",
        home_biome="alpine",
        fishing_level=4,
        cloak_rgb=(58, 112, 188),
        scarf_rgb=(250, 206, 98),
        pack_rgb=(122, 84, 58),
        hat_rgb=(232, 238, 246),
        role="roamer",
        waypoints=((_AX + 36.8, _AZ + 5.8), (_AX + 31.8, _AZ + 32.2), (_AX + 9.2, _AZ + 30.8), (_AX + 10.5, _AZ + 10.5)),
        personality="chill",
        gender="male",
        hair_rgb=(28, 24, 24),
        pants_rgb=(58, 66, 92),
        hat_style="beanie",
        outfit_style="coat",
        pack_style="quiver",
    ),
    # --- Dark Forest (woodcutter of the chapel road) ---
    WandererProfile(
        handle="thornwood_maeve",
        home_biome="dark_forest",
        fishing_level=4,
        cloak_rgb=(122, 68, 54),
        scarf_rgb=(172, 196, 96),
        pack_rgb=(94, 64, 42),
        hat_rgb=(86, 60, 44),
        role="roamer",
        waypoints=((_DFX - 47.4, _DFZ - 2.7), (_DFX - 68.5, _DFZ + 4.9), (_DFX - 47.2, _DFZ - 25.5), (_DFX - 71.8, _DFZ - 24.2)),
        personality="chill",
        gender="female",
        hair_rgb=(44, 34, 32),
        pants_rgb=(72, 60, 44),
        hat_style="feather_cap",
        outfit_style="tunic",
        pack_style="bedroll_pack",
    ),
    # --- Red-Rock Mesa Canyon (sage gatherer of the western rim) ---
    WandererProfile(
        handle="canyon_yara",
        home_biome="mesa",
        fishing_level=3,
        cloak_rgb=(216, 88, 62),
        scarf_rgb=(82, 196, 186),
        pack_rgb=(142, 98, 62),
        hat_rgb=(202, 150, 88),
        role="roamer",
        waypoints=((-45.7, 8.8), (-26.0, 5.1), (-21.7, -22.0), (-42.6, -10.6)),
        personality="zen",
        gender="female",
        hair_rgb=(38, 28, 26),
        pants_rgb=(112, 72, 54),
        hat_style="wide_brim",
        outfit_style="poncho",
        pack_style="herb_basket",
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
        "Mesa ore hauls go straight to Doran's forge—decent coin if the carts are running.",
        "careful down in Sunken Sun Tomb—Undead Clerics keep blessing the Mummies!",
        "heard Ghosts down in Sunken Sun Tomb phase right through steel unless you pack magic",
        "might fast-travel up to Grand Merchant Faire once my ore satchel fills up",
    ],
    "dark_forest": [
        "watch the canopy—saw a huge Brown Bear near the hollow tree keep!",
        "that red-and-blue wagon camped by the road belongs to the Crown—see the Escorts standing around it?",
        "Bramwell at The Pinecrest Inn always has a use for fresh woodland herbs",
        "careful inside Forsaken Chapel—some of those three-candle dishes are actually Sconce Crawlers!",
        "delver told me a Hierophant in Forsaken Chapel dropped to its knees and begged for mercy",
        "Candelabra Wraiths snuff out one floating taper every time they hurl an Adept bolt",
        "Forestmen start collecting the Toll of the Greenwood once dusk settles on the road",
        "peeked inside Hollow Tree Fortress earlier—fresh scout notes pinned right to the board",
        "don't spook the Royal Wagon horses unless you want Crownwatch Escorts drawing steel!",
    ],
    "crownwatch": [
        "Master Garrick says never to take the west road into Dark Forest without a spare blade",
        "you can hear Toren's forge from halfway across the village",
        "stopped by Crownwatch Temple—Brother Aldric's ten-minute Bless is such a lifesaver",
        "Archivist Aldous writes every deed worth a line into the World History Chronicle",
        "the Grand Merchant Faire down the west road is bustling—six whole pavilions open!",
        "Cantor Orin recharged my depleted stave at the Faire in two seconds flat",
        "Captain Vane has both Barbarians and Shadow-Rogues looking for tomb contracts at the Faire",
        "Madame Sybil's crystal ball in the indigo tent predicted fire and deep red sands for me",
        "Vespera's trinket stall is the place to look for amulets and pocket charms",
    ],
    "prairie": [
        "Pioneer's Rest buyers pay the most for herbs picked at dawn, before the sun wilts them.",
        "Mireille's pavilion pays better for a sealed bundle than a loose handful of herbs.",
        "wagons out of Pioneer's Rest carry meadow herbs straight to the Faire—prices follow the wagons.",
        "Prairie herb baskets sell fastest at Mireille's pavilion—she turns them into tonics by the dozen.",
        "met a scout heading west toward Petrified Badlands—warned me about Ogres outside The Ossuary",
        "easy herb foraging around Pioneer's Rest before hiking up to Emerald Valley",
        "traded some meadow herbs earlier and grabbed two Minor Healing Draughts from Mireille at the Faire",
        "brewed my first Healing Draught from honeycomb at a campfire—vials are cheap at the apothecary!",
    ],
    "valley": [
        "Bramwell's stew pot is why the valley anglers never go hungry—or broke.",
        "a clean river catch beats a mountain one at the inn: fresher means better coin.",
        "the Pinecrest Notice Board pays well for fish whenever the larder runs low.",
        "river fish go to Bramwell fresh or not at all—they spoil by the next day.",
        "watch out for the Badgers along the valley trail—their iron-rimmed shields block frontal swings!",
        "that Hedgehog Pikeman rolls into a ball the moment you swing at it. Bring a bow, or a little patience.",
    ],
    "alpine": [
        "Halvar trades smoked char for tonics—a fair swap when the passes are snowed in.",
        "glacial fish keep well in the cold, so I can wait out a bad price up here.",
        "every tonic Mireille sells at the Faire gets hauled up this mountain eventually.",
        "Old Halvar pays fair for glacial fish, but he's the only buyer up here.",
        "warmed my hands at Old Halvar's cabin stove—he swears a Yeti stalks the northwest timberline!",
        "hiked up to The Star Sanctum and Astrid let me peek through the brass telescope",
        "careful on the southeast ridge—aggro one Snow Wolf and the whole pack howls and charges!",
        "Astrid says the constellations line up right over the purple fog gate in Mushroom Hollow",
    ],
    "taiga": [
        "frost-kissed herbs fetch a premium at the Pinecrest Inn—Sable says the cold concentrates them.",
        "Taiga trappers pay in pelts, but the Faire only takes copper—so I always sell first.",
        "the creek here freezes over for days; anglers who hoard fish in autumn eat well in winter.",
        "good herbs from the taiga stay fresh for the trek down to Crownwatch if you pack them in damp moss.",
        "pitched a campfire earlier and a curious Taiga Bear walked right over just to sniff the embers!",
        "when a rockslide opens a new seam over in Dwarven Mountains, every pick in the realm heads there",
    ],
    "dwarven": [
        "dwarven ore sells better to Doran than to the Faire smiths—less haggling, same copper.",
        "a rockslide on these tracks can choke the carts for days; smiths pay double when it does.",
        "every ore cart out of these mountains feeds the smiths at Crownwatch and the Faire.",
        "heard zombie dwarves down in the caverns...",
        "the turquoise crystal cisterns inside Echoing Caverns glow bright enough to read by",
        "friendly Dwarven Miners waved me right past their rail cart earlier",
        "saving my best ore chunks to barter for steel greaves at Toren's Faire marquee",
        "bring a sturdy pick and a spare lantern if you're delving Echoing Caverns tonight",
    ],
    "coast": [
        "salted Coral Cove fish keeps for days, so I can wait out a low price.",
        "pirates raise the price of everything when they close the harbor road.",
        "the fish haul at Coral Cove only pays if it reaches the inn before it spoils.",
        "heard pirates holed up in a sea cave west of the beach...",
        "careful inside Smuggler's Grotto—Barnacled Hulks and Sea Hags prowl the tidewater pools!",
        "saw beach crabs scatter in every direction when a Pirate patrolled down the sand",
        "once a Sea Hag burns through her spell charges in Smuggler's Grotto, she swings her staff in melee!",
        "Drowned Deckhands and tangled Seaweed make those sea-cave corners tricky",
        "thinking of hauling a crate of salted coastal fish up to Bramwell at The Pinecrest Inn",
    ],
    "fen": [
        "Old Wick buys oil by the barrel; if lamp-oil gets dear, the boardwalk goes dark early.",
        "Maren pays well for rare bog herbs—but only if they're fresh from the clearing.",
        "fen herbs are the first to spoil; sell them the same day or lose half the price.",
        "Old Wick was out on his stilt-house porch trimming fresh oil-lantern wicks for dusk",
        "visited Bog-Witch Maren's cauldron clearing—don't ever compare her to a Coral Cove Sea Hag!",
        "rode the twenty-second granite shaft elevator inside Sunken Bell-Shrine... goes SO deep underground",
        "below the Sunken Bell-Shrine undercroft lies Desecrated Fane—inverted bronze bells floating in midair!",
    ],
    "hollow": [
        "Hollow herbs glow brighter than they pay—Mireille still buys every basket I bring.",
        "spore-touched herbs fetch a premium with the apothecaries at the Faire.",
        "that swirling purple fog gate leads straight into the Astral Realm!",
        "careful poking the roaming mushroom folk—they shoot spores!",
        "don't swing at the glowing moths—every Mushroom nearby will rush over to defend them!",
        "delvers coming back from the Astral Realm talked about starship circuitry walls and spaceport viewports",
        "bring magic for the Astral Realm—Echo Shades phase through physical blades just like Ghosts",
        "heard Tesseracts, Overseers, and metallic Quicksilver oozes guard The Arch-Tesseract beyond the veil",
        "Sable at The Pinecrest Inn brews shimmering twilight tea out of herbs from this hollow",
    ],
    "badlands": [
        "badlands ore is heavy to haul but the smiths at the Faire pay by the pound.",
        "stay clear of the Ogre patrols guarding the steps of The Ossuary!",
        "heard Ogre Mages cast Adept's Enrage on nearby Ogres—makes them hit like a falling boulder",
        "delvers say The Ossuary has glowing amber-resin fissures and a Petrified Titan's Heart chamber",
        "watch out for Dread Skulls channeling Entropic Decay alongside Petrified Golems in The Ossuary",
        "Maren's shortcut map from The Pinecrest Inn really does skirt right past the worst patrols!",
    ],
    "caldera": [
        "watch your footing—Keep Sappers inside Shattered Keep lob lit-fuse bombs and kite around corners!",
        "Banner Shamans rally the armored Orcs and Goblins under tattered standards in Shattered Keep",
        "wild how Shattered Keep is open to the live volcanic sky right above its ruined battlements",
        "good coin pouches dropping off the Goblin and Orc raiders if you have a stout shield",
        "basalt ore veins out here chip nicely if you don't let an Orc patrol sneak up on you",
        "Lyra at The Pinecrest Inn wrote a whole tavern ballad about the siege camps at Shattered Keep",
        "hiring a Barbarian mercenary from Captain Vane made clearing the outer caldera ridge way smoother",
    ],
    "cinderstead": [
        "folks in Crownwatch still whisper about the night the green comet split Cinderstead's square",
        "Apothecary Morwen Grim at the Outskirts camp brews Wyrd-Tincture you can't buy anywhere east of the mountains",
        "watch the alleys past the quarantine gate—Plague-Mask Scavengers lob volatile green flasks and bolt",
        "pried a chunk of Raw Wyrdstone right off the crater rim—Silas Knell pays fair coin for salvage",
        "saw stones hovering above the Cinderstead crater with no wind at all... gave me chills",
        "Glass-Eye Carp and Wyrd-Fin Loach are biting in the cracked cistern on the northwest edge of the ruins",
    ],
}

_PERSONALITY_LINES: dict[str, tuple[str, ...]] = {
    "chill": (),
    "hype": (
        "yo have you seen how huge this world got?! #dungeon# next on my list!!",
        "let's gooo! heard #faire_chatter#—gotta check that out!",
    ),
    "zen": (
        "as Brother Aldric says, steady steps carry you safely past #dungeon#",
    ),
}

_FISH_WAIT_LINES = [
    "bet Bramwell would pay good copper if i land a big one",
    "water's calmer here than the tidepools in Smuggler's Grotto",
    "wonder if Old Halvar is having any luck off the Alpine dock right now",
    "Tomas swears a hand-carved cedar rod adds luck... starting to believe him",
    "a fat catch pays for a night at the inn and then some",
    "fish don't keep—better to sell the morning's catch before it spoils",
    "Bramwell's stew pot eats a lot of fish; somebody has to keep him stocked",
]


_GREET_LINES = [
    "hey there!",
    "good luck out there!",
    "welcome to the zone!",
    "safe travels on the trail!",
    "stay sharp if you're heading near the dungeons!",
    "hey! hope your pack's filling up with good loot!",
]

_FISHING_GREET_LINES = [
    "hey! catch anything good?",
    "any luck with the fish?",
    "anything biting over there?",
    "tight lines! water looks prime today.",
    "hoping for a shiny pull on this cast?",
]

_MINE_DONE_LINES = [
    "bet Toren or Doran could forge something neat from this ore.",
    "Doran's forge never stops eating ore—this seam will sell itself.",
    "a full pack of ore is a good week's rent at the inn.",
    "smiths at the Faire pay by the weight, so every chunk counts.",
]


_HERB_DONE_LINES = [
    "nightshade, poppy and a little luck make a decent Hush Draught—if you can brew it.",
    "Maren says herbs have aspects; calm and ember make a fine Emberward at any campfire.",
    "lavender and a vial of spring water: a Tincture of calm that lasts four times as long.",
    "Mireille or Bramwell would love a bundle this fresh!",
    "Sable says drying these by the hearth locks in the aroma.",
    "herbs wilt fast—better get these to a buyer today.",
    "Mireille turns a satchel of these into a dozen tonics.",
]


_CHEER_LINES = [
    "grats!!",
    "no way!! nice catch!",
    "gg!!",
    "huge!! put it in the catch book!",
    "sheesh!!",
    "legendary pull!!",
    "Save some luck for the rest of us!!",
]

_WAVE_REPLY_LINES = [
    "o/",
    "hey!!",
    "what's up!",
    "happy exploring!",
    "tight lines!",
    "safe trails! o/",
    "yo! good to see another adventurer!",
]


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


@dataclass
class SimulatedPlayer:
    profile: WandererProfile
    x: float
    y: float
    z: float
    gear: "ExplorerGear | None" = None  # real catalog gear + level/stats (see `assets/npcs/explorer_gear.py`)
    vy: float = 0.0
    ground_y: float = 0.0
    facing_deg: float = 0.0
    walk_phase: float = 0.0
    speed_ratio: float = 0.0
    grounded: bool = True

    state: str = "idle"  # "roam" | "idle" | "fish_walk" | "fish_wait" | "fish_bite" | "fish_caught" | "gather_walk" | "mine_swing" | "herb_gather" | "camp_walk"
    state_timer: float = 0.0
    state_duration: float = 3.0
    wp_idx: int = 0

    # Lightweight obstacle-aware navigation & outdoor behavior state
    nav_x: float = 0.0
    nav_z: float = 0.0
    steer_side: int = 1              # preferred wall-slide direction (+1 or -1)
    detour_angle_deg: float = 0.0    # active detour angle offset from direct heading
    detour_timer: float = 0.0        # seconds remaining to hold current detour heading
    stuck_timer: float = 0.0         # accumulated time making poor progress toward nav target
    progress_x: float = 0.0          # anchor position for stuck-progress check
    progress_z: float = 0.0
    progress_elapsed: float = 0.0    # seconds since last progress anchor check
    look_target_deg: float = 0.0     # gentle idle look-around target yaw
    look_timer: float = 0.0          # seconds until next idle glance
    camp_fire_x: float = 0.0         # campfire coordinates when heading to sit by a fire
    camp_fire_z: float = 0.0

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

    # Bestiary Cards with another explorer met on the trail (see `MMOSimulator._start_card_meeting`)
    card_partner: "SimulatedPlayer | None" = field(default=None, repr=False, compare=False)
    card_host: bool = False          # one of the pair runs the clock, settles the game and shows the crate
    card_x: float = 0.0              # the crate between the two seats
    card_z: float = 0.0
    card_cooldown_until: float = 0.0

    # Overhead speech bubble & animated emote state
    speech_text: str = ""
    speech_until: float = 0.0
    greet_cooldown: float = 0.0
    quiet_until: float = 0.0  # sim-time before which this explorer won't start local dialog (zone-in grace)
    near_local: bool = False  # was within local-chat range last frame
    greet_delay: float = -1.0  # <0 = player not lingering nearby; >=0 counts down a randomized pre-greeting pause
    chat_cooldown: float = 14.0
    in_tavern: bool = False
    delving: bool = False     # leading a crew down a dungeon (hidden; see `core/living_dungeons.py`)
    show_nameplate: bool = True  # False for the nameless fort crew (`assets/npcs/fort_crew.py`)
    work_tool: str = ""       # "hatchet" | "pickaxe" | "hammer" carried in the right hand (fort crew)
    epithet: str = ""         # earned career title shown on the nameplate (see `core/explorer_careers.py`)
    event_away: bool = False  # off on a world-event party (hidden like `in_tavern`; see `core/world_events.py`)
    event_hold: bool = False  # standing at the world-event meet point, frozen and facing the boss
    event_home: tuple[float, float] | None = None  # where they stood before being summoned to the meet
    event_linger: float = -1.0  # >= 0: dismissed; seconds left before they vanish and reappear back home
    event_combat_timer: float = 0.0  # > 0: actively fighting a world boss (see `update_world_event_combat`)
    skirmish_timer: float = 0.0  # > 0: fighting a Blood Moon undead (frozen for normal roaming; see `update_skirmishes`)
    outpost_hold: bool = False  # True while participating in a live Frontier Outpost skirmish
    outpost_home: tuple[float, float] | None = None
    skirmish_hp: int = 0
    skirmish_max_hp: int = 0
    skirmish_hit_flash: float = 0.0
    skirmish_heal_flash: float = 0.0
    fight_swing: bool = False    # in striking range: the rig plays its weapon-swing pose
    fight_cooldown: float = 0.0  # seconds until this explorer's next scripted strike
    active_emote: str | None = None
    emote_timer: float = 0.0
    emote_duration: float = 0.0
    sit_progress: float = 0.0
    coin_purse: Any = None  # Currency purse equivalent to a vendor_purse (seeded lazily by core.explorer_trade)
    resources: dict[str, int] | None = None  # Persistent herb/fish/reagent stash (seeded lazily by core.explorer_trade)
    interact_held: bool = False  # True while player has this NPC's interaction menu open
    interact_hold_until: float = 0.0  # sim elapsed timestamp while player has this explorer's menu/trade open
    trade_cooldown_until: float = 0.0  # sim elapsed timestamp until which this explorer refuses to open a trade


class MMOSimulator:
    """Drives all ambient simulated MMO explorers and maintains the live zone chat log."""

    def __init__(self, world: WorldData, seed: int = 42) -> None:
        self.world = world
        self.rng = random.Random(seed)
        self.players: list[SimulatedPlayer] = []
        # Garrison troops riding out from a chartered fort to a live skirmish (`spawn_outpost_troops`); never roam.
        self.troops: list[SimulatedPlayer] = []
        # Workers in sight at the player's nearest fort (`assets/npcs/fort_crew.py`); just for show.
        self.crew: list[SimulatedPlayer] = []
        self._troop_site: dict[int, str] = {}
        self._troop_patrol: dict[int, dict[str, Any]] = {}
        self.chat_log: list[ChatMessage] = []
        self.elapsed: float = 0.0
        self._max_log = 64
        self._recent_idle: list[str] = []
        self._remote_chat_cooldown: float = self.rng.uniform(38.0, 66.0)
        self._virtual_chat_cooldown: float = self.rng.uniform(60.0, 150.0)
        self._card_scan_timer: float = 1.0
        self._last_local_pos: tuple[float, float] | None = None
        self._last_local_biome: str | None = None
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

    def _snap_to_clear_ground(self, x: float, z: float, radius: float = 0.35) -> tuple[float, float]:
        """Nudge `(x, z)` out of any solid collider and onto nearby dry ground if needed."""
        rx, rz = self.world.resolve_collisions(x, z, player_radius=radius)
        _, in_water = self.world.sample_ground(rx, rz)
        if not in_water:
            return rx, rz
        for r in (0.8, 1.6, 2.6, 3.8):
            for k in range(8):
                ang = k * (math.tau / 8.0)
                cx = rx + math.cos(ang) * r
                cz = rz + math.sin(ang) * r
                qx, qz = self.world.resolve_collisions(cx, cz, player_radius=radius)
                if math.hypot(qx - cx, qz - cz) > 0.12:
                    continue
                _, w = self.world.sample_ground(qx, qz)
                if not w:
                    return qx, qz
        return rx, rz

    def _reset_nav_tracking(self, sp: SimulatedPlayer, tx: float, tz: float) -> None:
        """Bind a fresh walk target and reset detour/stuck timers."""
        sp.nav_x = tx
        sp.nav_z = tz
        sp.detour_angle_deg = 0.0
        sp.detour_timer = 0.0
        sp.stuck_timer = 0.0
        sp.progress_x = sp.x
        sp.progress_z = sp.z
        sp.progress_elapsed = 0.0

    def _pick_roam_target(self, sp: SimulatedPlayer, skip_current: bool = False) -> None:
        """Pick the next organic roam destination (mostly patrol loop, occasional varied order + gentle jitter)."""
        # Opportunistic frontier stop: nearby roamers occasionally hike over to an established Guild Waystation/Post!
        fo = getattr(self.emergence, "frontier_outposts", None) if self.emergence is not None else None
        if not skip_current and fo is not None and self.rng.random() < 0.22:
            near_posts = fo.established_sites_near(sp.x, sp.z, radius=55.0)
            if near_posts:
                from core.frontier_outposts_site import gather_world_pos

                chosen_post = self.rng.choice(near_posts)
                fx, fz = gather_world_pos(chosen_post)
                ang = self.rng.uniform(0.0, math.tau)
                tx, tz = self._snap_to_clear_ground(fx + math.cos(ang) * 2.1, fz + math.sin(ang) * 2.1, radius=0.35)
                sp.state = "roam"
                sp.state_timer = 0.0
                sp.state_duration = 22.0
                if sp.active_emote == "sit":
                    sp.active_emote = None
                self._reset_nav_tracking(sp, tx, tz)
                return

        if not skip_current and self.rng.random() < VISIT_NEIGHBOR_CHANCE and self._try_visit_neighbor(sp):
            return

        wps = sp.profile.waypoints
        n = len(wps)
        if n > 1:
            if skip_current:
                sp.wp_idx = (sp.wp_idx + 1) % n
            elif n >= 3 and self.rng.random() < 0.25:
                choices = [i for i in range(n) if i != sp.wp_idx]
                sp.wp_idx = self.rng.choice(choices)
            else:
                sp.wp_idx = (sp.wp_idx + 1) % n
        wx, wz = wps[sp.wp_idx]
        # Subtle ±0.75m organic offset so patrols feel lived-in rather than marching on a rail
        jx = wx + self.rng.uniform(-0.75, 0.75)
        jz = wz + self.rng.uniform(-0.75, 0.75)
        tx, tz = self._snap_to_clear_ground(jx, jz, radius=0.35)
        sp.state = "roam"
        sp.state_timer = 0.0
        sp.state_duration = 18.0
        if sp.active_emote == "sit":
            sp.active_emote = None
        self._reset_nav_tracking(sp, tx, tz)

    def _try_visit_neighbor(self, sp: SimulatedPlayer) -> bool:
        """Stroll over to another explorer of the same biome (which is how neighbours come to meet)."""
        near = [
            o for o in self.players
            if o is not sp and o.profile.home_biome == sp.profile.home_biome and self._free_for_cards(o)
            and CARD_MEET_RADIUS < math.hypot(o.x - sp.x, o.z - sp.z) < VISIT_NEIGHBOR_RADIUS
        ]
        if not near:
            return False
        other = self.rng.choice(near)
        tx, tz = self._snap_to_clear_ground(
            other.x + self.rng.uniform(-2.0, 2.0), other.z + self.rng.uniform(-2.0, 2.0), radius=0.35
        )
        if self.world.sample_ground(tx, tz)[1]:
            return False
        sp.state = "roam"
        sp.state_timer = 0.0
        sp.state_duration = 22.0
        if sp.active_emote == "sit":
            sp.active_emote = None
        self._reset_nav_tracking(sp, tx, tz)
        return True

    # --- Bestiary Cards on the trail --------------------------------------------------------------------------
    def _free_for_cards(self, sp: SimulatedPlayer) -> bool:
        """Out in the open with nothing better to do."""
        return (
            sp.state in ("roam", "idle") and sp.grounded and sp.active_emote is None and sp.card_partner is None
            and not self._pulled_away(sp) and not sp.interact_held and self.elapsed >= sp.interact_hold_until
        )

    @staticmethod
    def _pulled_away(sp: SimulatedPlayer) -> bool:
        return bool(
            sp.in_tavern or sp.event_away or sp.event_hold or sp.delving or sp.outpost_hold or sp.skirmish_timer > 0.0
        )

    def _scan_card_meetings(self, px: float, pz: float) -> None:
        """Once a second: let two free explorers who meet near the player decide whether to play."""
        near = [sp for sp in self.players if math.hypot(sp.x - px, sp.z - pz) <= 68.0 and not sp.in_tavern]
        meets = getattr(self.emergence, "card_meets", None)
        if meets is not None:
            meets.note_onscreen(sp.profile.handle for sp in near)
        for sp in self.players:  # called away mid-game (fort raid, boss party, undead): the seat is empty now
            if sp.card_partner is not None and sp.state not in CARD_STATES:
                sp.card_partner = None
                sp.card_host = False
        free = [sp for sp in near if self.elapsed >= sp.card_cooldown_until and self._free_for_cards(sp)]
        for i, a in enumerate(free):
            for b in free[i + 1:]:
                if a.card_partner is not None or self.elapsed < a.card_cooldown_until:
                    break
                if b.card_partner is not None or self.elapsed < b.card_cooldown_until:
                    continue
                if math.hypot(a.x - b.x, a.z - b.z) > CARD_MEET_RADIUS:
                    continue
                if self.rng.random() < CARD_MEET_CHANCE and self._start_card_meeting(a, b):
                    if math.hypot(a.x - px, a.z - pz) < 18.0 and self.elapsed >= a.quiet_until:
                        self._say(a, self.rng.choice(_CARD_INVITE_LINES), duration=4.0, to_log=True)
                else:
                    for sp in (a, b):
                        sp.card_cooldown_until = self.elapsed + self.rng.uniform(*CARD_REFUSE_COOLDOWN)

    def _start_card_meeting(self, a: SimulatedPlayer, b: SimulatedPlayer) -> bool:
        """Pick flat, dry, open ground between `a` and `b` and send both to their seats."""
        base = math.atan2(b.x - a.x, b.z - a.z)
        mx, mz = (a.x + b.x) * 0.5, (a.z + b.z) * 0.5
        for ox, oz in ((0.0, 0.0), (1.5, 0.0), (-1.5, 0.0), (0.0, 1.5), (0.0, -1.5), (2.5, 2.5), (-2.5, -2.5)):
            cx, cz = mx + ox, mz + oz
            for turn in (0.0, 0.8, -0.8, 1.57):
                dx, dz = math.sin(base + turn) * CARD_SEAT_OFFSET, math.cos(base + turn) * CARD_SEAT_OFFSET
                spots = ((cx - dx, cz - dz), (cx, cz), (cx + dx, cz + dz))
                heights = []
                for x, z in spots:
                    rx, rz = self.world.resolve_collisions(x, z, player_radius=0.36)
                    gy, wet = self.world.sample_ground(x, z)
                    if wet or math.hypot(rx - x, rz - z) > 0.02:
                        break
                    heights.append(gy)
                if len(heights) < 3 or max(heights) - min(heights) > 0.16:
                    continue
                for sp, partner, seat in ((a, b, spots[0]), (b, a, spots[2])):
                    sp.card_partner = partner
                    sp.card_host = sp is a
                    sp.card_x, sp.card_z = cx, cz
                    sp.state = "card_walk"
                    sp.state_timer = 0.0
                    sp.state_duration = CARD_WALK_TIMEOUT
                    self._reset_nav_tracking(sp, *seat)
                return True
        return False

    def _leave_card_game(self, sp: SimulatedPlayer, cooldown: tuple[float, float] = CARD_REFUSE_COOLDOWN) -> None:
        """Stand up and go back to roaming (also used when the other player was called away)."""
        sp.card_partner = None
        sp.card_host = False
        sp.card_cooldown_until = self.elapsed + self.rng.uniform(*cooldown)
        self._pick_roam_target(sp, skip_current=False)

    def _update_card_player(self, sp: SimulatedPlayer, dt: float, local_px: float, local_pz: float) -> None:
        """Walk to the seat, wait for the other player, then play until the host settles the game."""
        partner = sp.card_partner
        if (
            partner is None or partner.card_partner is not sp or partner.state not in CARD_STATES
            or self._pulled_away(partner)
        ):
            self._leave_card_game(sp)
            return
        if sp.state == "card_walk":
            nav = self._step_toward(sp, sp.nav_x, sp.nav_z, 2.8, dt, 0.22, local_px, local_pz)
            if nav == "arrived":
                sp.state = "card_ready"
                sp.state_timer = 0.0
                sp.state_duration = CARD_WALK_TIMEOUT
            elif nav == "stuck" or sp.state_timer >= sp.state_duration:
                self._leave_card_game(sp)
            return
        # Seated: face the crate (a wave or bow to the player may have replaced the sitting pose for a moment).
        sp.speed_ratio = 0.0
        sp.facing_deg = math.degrees(math.atan2(sp.card_x - sp.x, sp.card_z - sp.z))
        if sp.active_emote != "sit":
            sp.active_emote = "sit"
            sp.emote_timer = 0.0
            sp.emote_duration = 0.0
        if sp.state == "card_ready":
            if sp.card_host and partner.state == "card_ready":
                length = self.rng.uniform(*CARD_GAME_SECONDS)
                for p in (sp, partner):
                    p.state = "card_game"
                    p.state_timer = 0.0
                    p.state_duration = length
            elif sp.state_timer >= sp.state_duration:
                self._leave_card_game(sp)
        elif sp.card_host and sp.state_timer >= sp.state_duration:
            self._finish_card_game(sp, partner, local_px, local_pz)
        elif sp.state_timer >= sp.state_duration + CARD_WALK_TIMEOUT:
            self._leave_card_game(sp)  # the host never settled up

    def _finish_card_game(self, a: SimulatedPlayer, b: SimulatedPlayer, px: float, pz: float) -> None:
        em = self.emergence
        if em is not None and getattr(em, "card_meets", None) is not None:
            won = em.card_meets.play(em, a.profile.handle, b.profile.handle).winner
        else:
            won = self.rng.choice((a, b)).profile.handle
        winner, loser = (a, b) if won == a.profile.handle else (b, a)
        if math.hypot(a.x - px, a.z - pz) < 18.0:
            speaker, pool = (winner, _CARD_WIN_LINES) if self.rng.random() < 0.65 else (loser, _CARD_LOSS_LINES)
            self._say(speaker, self.rng.choice(pool), duration=4.2, to_log=True)
        for sp in (a, b):
            self._leave_card_game(sp, CARD_REMATCH_COOLDOWN)

    def _try_start_campfire_rest(self, sp: SimulatedPlayer, phase_name: str) -> bool:
        """Walk to a clear dry spot facing a nearby campfire to sit and warm up."""
        find_cf = getattr(self.world, "find_nearby_campfire", None)
        if find_cf is None:
            return False
        cf = find_cf(sp.x, sp.z, radius=14.0)
        if cf is None:
            return False
        fx, _, fz = cf
        # Pick a clear seat ~1.9-2.4m from the fire, favoring the explorer's current side
        base_ang = math.atan2(sp.z - fz, sp.x - fx)
        for off_deg in (0.0, 35.0, -35.0, 75.0, -75.0, 120.0, -120.0):
            ang = base_ang + math.radians(off_deg)
            dist = self.rng.uniform(1.85, 2.35)
            cx = fx + math.cos(ang) * dist
            cz = fz + math.sin(ang) * dist
            qx, qz = self.world.resolve_collisions(cx, cz, player_radius=0.36)
            if math.hypot(qx - cx, qz - cz) > 0.15:
                continue
            _, in_w = self.world.sample_ground(qx, qz)
            if in_w:
                continue
            sp.camp_fire_x = fx
            sp.camp_fire_z = fz
            sp.state = "camp_walk"
            sp.state_timer = 0.0
            sp.state_duration = 12.0
            if sp.active_emote == "sit":
                sp.active_emote = None
            self._reset_nav_tracking(sp, qx, qz)
            return True
        return False

    def _start_idle(
        self,
        sp: SimulatedPlayer,
        phase_name: str,
        sit: bool = False,
        face_deg: float | None = None,
    ) -> None:
        """Enter idle state (standing look-around or seated by a campfire)."""
        sp.state = "idle"
        sp.state_timer = 0.0
        sp.speed_ratio = 0.0
        if sit:
            sp.active_emote = "sit"
            sp.emote_timer = 0.0
            sp.emote_duration = 0.0  # cleared smoothly ~1s before standing to walk
            sp.state_duration = self.rng.uniform(8.0, 14.0) if phase_name == "NIGHT" else self.rng.uniform(5.5, 9.5)
            if face_deg is not None:
                sp.facing_deg = _wrap_deg(face_deg)
                sp.look_target_deg = sp.facing_deg
            if phase_name == "NIGHT" and self.emergence is not None and self.rng.random() < 0.30:
                self.emergence.get_npc_state(sp.profile.handle).remember(
                    "warmed up by the campfire under starlight",
                    mood_delta=0.10,
                )
        else:
            if sp.active_emote == "sit":
                sp.active_emote = None
            if phase_name == "NIGHT":
                sp.state_duration = self.rng.uniform(4.8, 8.8)
            else:
                sp.state_duration = self.rng.uniform(2.4, 5.2)
            sp.look_target_deg = _wrap_deg(sp.facing_deg + self.rng.uniform(-55.0, 55.0))
            sp.look_timer = self.rng.uniform(1.4, 2.8)

    def _try_start_fish_walk(self, sp: SimulatedPlayer) -> bool:
        """Walk naturally to this explorer's shoreline fishing spot instead of teleporting."""
        if sp.profile.fishing_spot is None:
            return False
        fx, fz, fdeg = sp.profile.fishing_spot
        if math.hypot(fx - sp.x, fz - sp.z) <= 1.25:
            sp.facing_deg = fdeg
            return self._start_fishing(sp)
        tx, tz = self._snap_to_clear_ground(fx, fz, radius=0.32)
        sp.state = "fish_walk"
        sp.state_timer = 0.0
        sp.state_duration = 16.0
        if sp.active_emote == "sit":
            sp.active_emote = None
        self._reset_nav_tracking(sp, tx, tz)
        return True

    def _choose_next_activity(self, sp: SimulatedPlayer, phase_name: str, from_idle: bool = False) -> None:
        """Lightweight utility picker for the explorer's next outdoor activity (zero per-frame cost)."""
        role = sp.profile.role
        is_night = phase_name == "NIGHT"
        is_evening = phase_name in ("SUNSET", "NIGHT")

        # 1. Anglers favor walking back to their shoreline fishing spot
        if sp.profile.fishing_spot is not None:
            fish_p = 0.70 if role == "angler" else 0.35
            if not from_idle:
                fish_p *= 0.65
            if self.rng.random() < fish_p and self._try_start_fish_walk(sp):
                return

        # 2. Campers (and anyone near a campfire at dusk/night) may walk over and sit by the fire
        if not from_idle:
            camp_p = 0.42 if (role == "camper" or is_night) else (0.22 if is_evening else 0.10)
            if self.rng.random() < camp_p and self._try_start_campfire_rest(sp, phase_name):
                return

        # 3. Opportunistic nearby ore/herb gathering
        gather_p = 0.32 if not is_night else 0.18
        if self.rng.random() < gather_p and self._try_start_gather(sp):
            return

        # 4. Rest/look around when arriving from a walk, or head out to the next patrol point from idle
        if not from_idle and self.rng.random() < (0.78 if is_night else 0.62):
            self._start_idle(sp, phase_name, sit=False)
            return

        self._pick_roam_target(sp, skip_current=False)

    def _probe_step(
        self,
        sp: SimulatedPlayer,
        ang_rad: float,
        probe_dist: float,
        allow_water: bool,
        strict_clearance: bool = False,
    ) -> tuple[bool, float, float, float, float]:
        """Test a candidate step (or multi-sample feeler ray when `strict_clearance=True`) along `ang_rad`."""
        dx = math.sin(ang_rad)
        dz = math.cos(ang_rad)
        if strict_clearance and probe_dist > 0.32:
            # Sample every <= 0.32m so a feeler ray never tunnels across a thin wooden fence
            steps = 2 if probe_dist <= 0.64 else 3
            last_nx, last_nz, last_gy = sp.x, sp.z, sp.y
            for i in range(1, steps + 1):
                frac = probe_dist * (i / steps)
                cx = sp.x + dx * frac
                cz = sp.z + dz * frac
                nx, nz = self.world.resolve_collisions(cx, cz, player_radius=0.32)
                if math.hypot(nx - cx, nz - cz) > 0.05:
                    return False, nx, nz, last_gy, 0.0
                ngy, in_water = self.world.sample_ground(nx, nz)
                if ngy > sp.y + 0.85 or (in_water and not allow_water):
                    return False, nx, nz, ngy, 0.0
                last_nx, last_nz, last_gy = nx, nz, ngy
            return True, last_nx, last_nz, last_gy, probe_dist

        cx = sp.x + dx * probe_dist
        cz = sp.z + dz * probe_dist
        nx, nz = self.world.resolve_collisions(cx, cz, player_radius=0.32)
        if strict_clearance and math.hypot(nx - cx, nz - cz) > 0.05:
            return False, nx, nz, sp.y, 0.0
        ngy, in_water = self.world.sample_ground(nx, nz)
        if ngy > sp.y + 0.85:
            return False, nx, nz, ngy, 0.0
        if in_water and not allow_water:
            return False, nx, nz, ngy, 0.0
        progress = (nx - sp.x) * dx + (nz - sp.z) * dz
        return progress >= probe_dist * 0.48, nx, nz, ngy, progress

    def _fort_waypoint(self, x: float, z: float, tx: float, tz: float) -> tuple[float, float]:
        """`WorldData.fort_waypoint`, or the target itself in worlds without forts."""
        find = getattr(self.world, "fort_waypoint", None)
        return find(x, z, tx, tz) if find is not None else (tx, tz)

    def _step_toward(
        self,
        sp: SimulatedPlayer,
        tx: float,
        tz: float,
        spd: float,
        dt: float,
        arrival_dist: float,
        local_px: float,
        local_pz: float,
    ) -> str:
        """Unified obstacle-steering walk step. Returns 'arrived', 'moving', or 'stuck'."""
        dx = tx - sp.x
        dz = tz - sp.z
        dist = math.hypot(dx, dz)
        if dist <= arrival_dist:
            sp.speed_ratio = 0.0
            sp.detour_angle_deg = 0.0
            sp.detour_timer = 0.0
            sp.stuck_timer = 0.0
            return "arrived"

        # A fort wall in between: head for its gate or corner first.
        via_x, via_z = self._fort_waypoint(sp.x, sp.z, tx, tz)
        if (via_x, via_z) != (tx, tz):
            dx, dz = via_x - sp.x, via_z - sp.z
            dist = max(1e-3, math.hypot(dx, dz))

        prev_x, prev_z = sp.x, sp.z
        _, currently_in_water = self.world.sample_ground(sp.x, sp.z)

        # Desired heading + gentle personal-space separation from nearby explorers & local player
        ux = dx / dist
        uz = dz / dist
        if dist > arrival_dist + 0.7:
            sep_x = 0.0
            sep_z = 0.0
            pdx = sp.x - local_px
            pdz = sp.z - local_pz
            pd = math.hypot(pdx, pdz)
            if 1e-4 < pd < 1.15:
                w = (1.15 - pd) / 1.15 * 0.45
                sep_x += (pdx / pd) * w
                sep_z += (pdz / pd) * w
            for other in self.players:
                if other is sp or other.in_tavern:
                    continue
                odx = sp.x - other.x
                odz = sp.z - other.z
                if abs(odx) > 1.3 or abs(odz) > 1.3:
                    continue
                od = math.hypot(odx, odz)
                if 1e-4 < od < 1.25:
                    w = (1.25 - od) / 1.25 * 0.40
                    sep_x += (odx / od) * w
                    sep_z += (odz / od) * w
            if sep_x or sep_z:
                ux += sep_x
                uz += sep_z
                ulen = math.hypot(ux, uz)
                if ulen > 1e-4:
                    ux /= ulen
                    uz /= ulen

        base_rad = math.atan2(ux, uz)
        step_len = min(spd * dt, dist)

        # If holding a brief detour, check whether direct line has opened up
        if sp.detour_timer > 0.0:
            sp.detour_timer = max(0.0, sp.detour_timer - dt)
            if sp.detour_timer <= 0.30:
                clear_direct, _, _, _, _ = self._probe_step(
                    sp, base_rad, min(0.85, dist), currently_in_water, strict_clearance=True
                )
                if clear_direct:
                    sp.detour_angle_deg = 0.0
                    sp.detour_timer = 0.0

        move_rad = base_rad + math.radians(sp.detour_angle_deg)
        ok, nx, nz, ngy, _ = self._probe_step(sp, move_rad, step_len, currently_in_water)

        # Only run feeler probes when the current step is actually blocked (zero cost in open terrain!)
        if not ok:
            side = sp.steer_side if sp.steer_side in (-1, 1) else 1
            probe_len = min(0.85, max(0.50, dist))
            chosen_deg: float | None = None
            for cand_deg in (
                40.0 * side,
                75.0 * side,
                95.0 * side,
                122.0 * side,
                -40.0 * side,
                -75.0 * side,
                -95.0 * side,
                -122.0 * side,
                150.0 * side,
            ):
                cand_rad = base_rad + math.radians(cand_deg)
                pok, _, _, _, _ = self._probe_step(
                    sp, cand_rad, probe_len, currently_in_water, strict_clearance=True
                )
                if pok:
                    chosen_deg = cand_deg
                    break
            if chosen_deg is not None:
                sp.detour_angle_deg = chosen_deg
                sp.detour_timer = self.rng.uniform(0.55, 1.05)
                sp.steer_side = 1 if chosen_deg >= 0.0 else -1
                move_rad = base_rad + math.radians(chosen_deg)
                ok, nx, nz, ngy, _ = self._probe_step(sp, move_rad, step_len, currently_in_water)

        if ok:
            sp.x, sp.z = nx, nz
            if sp.grounded:
                sp.y = ngy

        # Drive walk animation & facing from ACTUAL displacement so NPCs never run in place into a fence!
        actual_dx = sp.x - prev_x
        actual_dz = sp.z - prev_z
        actual_move = math.hypot(actual_dx, actual_dz)
        actual_spd = actual_move / dt if dt > 1e-6 else 0.0
        sp.speed_ratio = min(1.0, actual_spd / 4.2)
        if actual_spd > 0.25:
            sp.walk_phase += dt * (2.5 + actual_spd * 1.9)
            target_deg = math.degrees(math.atan2(actual_dx, actual_dz))
        else:
            target_deg = math.degrees(math.atan2(dx, dz))
        sp.facing_deg = _wrap_deg(sp.facing_deg + _wrap_deg(target_deg - sp.facing_deg) * (1.0 - math.exp(-9.0 * dt)))

        # Stuck / no-progress watchdog: guarantees recovery from concave traps or newly added walls
        sp.progress_elapsed += dt
        if sp.progress_elapsed >= 0.65:
            net_moved = math.hypot(sp.x - sp.progress_x, sp.z - sp.progress_z)
            sp.progress_x = sp.x
            sp.progress_z = sp.z
            sp.progress_elapsed = 0.0
            if net_moved < 0.35:
                sp.stuck_timer += 0.65
                sp.steer_side = -sp.steer_side
                sp.detour_angle_deg = 0.0
                sp.detour_timer = 0.0
                if sp.stuck_timer >= 1.95:
                    sp.stuck_timer = 0.0
                    sp.speed_ratio = 0.0
                    return "stuck"
            else:
                sp.stuck_timer = max(0.0, sp.stuck_timer - 0.65)

        return "moving"

    def _spawn_roster(self) -> None:
        for idx, prof in enumerate(WANDERER_ROSTER):
            if prof.role == "angler" and prof.fishing_spot is not None:
                sx, sz, sdeg = prof.fishing_spot
                init_state = "fish_wait"
            else:
                sx, sz = self._snap_to_clear_ground(*prof.waypoints[0], radius=0.35)
                sdeg = self.rng.uniform(-180.0, 180.0)
                init_state = "roam" if prof.role == "roamer" else "idle"

            gy, _ = self.world.sample_ground(sx, sz)
            init_wp = prof.waypoints[1 % len(prof.waypoints)]
            sp = SimulatedPlayer(
                profile=prof,
                gear=build_explorer_gear(prof.handle),
                x=sx,
                y=gy,
                z=sz,
                ground_y=gy,
                facing_deg=sdeg,
                state=init_state,
                state_duration=self.rng.uniform(2.5, 6.5),
                chat_cooldown=self.rng.uniform(14.0, 32.0) + idx * 2.8,
                greet_cooldown=self.rng.uniform(12.0, 40.0),
                steer_side=1 if (idx % 2 == 0) else -1,
                nav_x=init_wp[0],
                nav_z=init_wp[1],
                progress_x=sx,
                progress_z=sz,
                look_target_deg=sdeg,
                look_timer=self.rng.uniform(1.5, 3.2),
            )
            if init_state == "fish_wait":
                self._start_fishing(sp)
            elif init_state == "roam":
                self._pick_roam_target(sp, skip_current=False)
            self.players.append(sp)

    def apply_event_party(
        self,
        away: set[str],
        present: dict[str, tuple[float, float, float]],
    ) -> None:
        """Sync world-event party state onto the rigs: `away` handles are hidden; `present` handles
        (handle -> (x, z, facing_deg)) are placed and frozen at the meet point. Everyone else is released."""
        for sp in self.players:
            h = sp.profile.handle
            sp.event_away = h in away
            pos = present.get(h)
            if pos is not None:
                if sp.event_home is None:
                    sp.event_home = (sp.x, sp.z)
                sp.event_linger = -1.0
                gx, gz = self._snap_to_clear_ground(pos[0], pos[1], radius=0.35)
                gy, _ = self.world.sample_ground(gx, gz)
                sp.x, sp.z, sp.y, sp.ground_y = gx, gz, gy, gy
                sp.vy = 0.0
                sp.facing_deg = pos[2]
                sp.speed_ratio = 0.0
                sp.active_emote = None
                sp.fight_swing = False
                sp.skirmish_timer = 0.0
                sp.event_combat_timer = 0.0
                sp.fight_cooldown = self.rng.uniform(0.15, 0.9)
                sp.event_hold = True
            elif sp.event_hold and sp.event_linger < 0.0:
                sp.fight_swing = False
                sp.skirmish_timer = 0.0
                sp.event_combat_timer = 0.0
                sp.speed_ratio = 0.0
                if sp.event_away:
                    self._send_event_member_home(sp)  # hidden anyway (fight aborted): no need to linger
                else:
                    sp.event_linger = EVENT_LINGER_SECONDS

    def update_world_event_combat(
        self,
        boss: Any,
        dt: float,
        meet_xy: tuple[float, float],
        party_handles: list[str] | tuple[str, ...],
        retreated: set[str] | None = None,
    ) -> None:
        """Drive a live world-event party fighting any world boss (`OgreWarlord`, `YetiPatriarch`, etc.).

        Active members rush from `meet_xy` into a flanking arc around the boss, swing their weapons on staggered
        cooldowns (flashing the boss and halting its out-of-combat regen), and peel back toward `meet_xy` when listed
        in `retreated`. When the boss is not engaged with the player side, it turns and swings back at the party.
        """
        if boss is None or not getattr(boss, "alive", False) or getattr(boss, "removed", False) or not party_handles:
            return
        dt = min(max(0.0, float(dt)), 0.05)
        if dt <= 0.0:
            return
        by_handle = {sp.profile.handle: sp for sp in self.players}
        members = [
            by_handle[h]
            for h in party_handles
            if h in by_handle and by_handle[h].event_hold and by_handle[h].event_linger < 0.0
        ]
        if not members:
            return

        bx, bz = float(boss.x), float(boss.z)
        mx, mz = float(meet_xy[0]), float(meet_xy[1])
        boss_rad = float(getattr(boss, "collision_radius", 0.85))
        base_ang = math.atan2(mx - bx, mz - bz)
        n = len(members)
        attackers: list[SimulatedPlayer] = []

        for i, sp in enumerate(members):
            sp.event_combat_timer = 0.35
            sp.active_emote = None
            is_retreating = bool(retreated and sp.profile.handle in retreated)
            if is_retreating:
                if sp.fight_swing and self.elapsed >= sp.speech_until and self.rng.random() < 0.65:
                    sp.speech_text = self.rng.choice(WORLD_EVENT_RETREAT_LINES)
                    sp.speech_until = self.elapsed + 2.6
                sp.fight_swing = False
                sp.skirmish_timer = 0.0
                off = (i - (n - 1) / 2.0) * 1.8
                rx = mx + math.cos(base_ang) * off
                rz = mz - math.sin(base_ang) * off
                rdx, rdz = rx - sp.x, rz - sp.z
                rd = math.hypot(rdx, rdz)
                if rd > 1.2:
                    step = min(WORLD_EVENT_RETREAT_SPEED * dt, rd)
                    nx, nz = steer_step(sp, self.world, sp.x + rdx / rd * step, sp.z + rdz / rd * step, dt, 0.35)
                    sp.x, sp.z = nx, nz
                    sp.y = sp.ground_y = self.world.sample_ground(nx, nz)[0]
                    sp.facing_deg = math.degrees(math.atan2(rdx, rdz))
                    face_detour(sp)
                    sp.speed_ratio = nav_of(sp).pace
                    sp.walk_phase += dt * 8.5
                else:
                    sp.facing_deg = math.degrees(math.atan2(bx - sp.x, bz - sp.z))
                    sp.speed_ratio = 0.0
                continue

            # Flanking arc on the approachable side of the boss with gentle per-member drift.
            spread = 0.0 if n == 1 else ((i / (n - 1)) - 0.5) * math.radians(160.0)
            drift = 0.14 * math.sin(self.elapsed * 0.45 + i * 1.7)
            slot_ang = base_ang + spread + drift
            ring_r = boss_rad + WORLD_EVENT_STRIKE_PAD + ((i % 3) - 1) * 0.25
            tx = bx + math.sin(slot_ang) * ring_r
            tz = bz + math.cos(slot_ang) * ring_r

            bd = math.hypot(bx - sp.x, bz - sp.z)
            sdx, sdz = tx - sp.x, tz - sp.z
            sd = math.hypot(sdx, sdz)
            if bd > ring_r + 1.0 or (sd > 1.8 and bd > ring_r + 0.45):
                step = min(WORLD_EVENT_CHARGE_SPEED * dt, max(sd, bd - ring_r))
                mx_d, mz_d, md = (sdx, sdz, sd) if sd > 1e-4 else (bx - sp.x, bz - sp.z, bd)
                if md > 1e-4:
                    nx, nz = steer_step(sp, self.world, sp.x + mx_d / md * step, sp.z + mz_d / md * step, dt, 0.35)
                    sp.x, sp.z = nx, nz
                    sp.y = sp.ground_y = self.world.sample_ground(nx, nz)[0]
                    sp.facing_deg = math.degrees(math.atan2(mx_d, mz_d))
                    face_detour(sp)
                sp.speed_ratio = nav_of(sp).pace
                sp.walk_phase += dt * 9.5
                sp.fight_swing = False
                sp.skirmish_timer = 0.0
                continue

            sp.facing_deg = math.degrees(math.atan2(bx - sp.x, bz - sp.z))
            sp.speed_ratio = 0.0
            sp.fight_swing = True
            sp.skirmish_timer = 0.35
            sp.walk_phase += dt * 11.0
            attackers.append(sp)
            sp.fight_cooldown -= dt
            if sp.fight_cooldown <= 0.0:
                sp.fight_cooldown = WORLD_EVENT_STRIKE_EVERY * self.rng.uniform(0.80, 1.28)
                boss.hit_flash_timer = max(float(getattr(boss, "hit_flash_timer", 0.0)), 0.16)
                if hasattr(boss, "since_hit"):
                    boss.since_hit = 0.0
                if self.elapsed >= sp.speech_until and self.rng.random() < 0.05:
                    sp.speech_text = self.rng.choice(WORLD_EVENT_BATTLE_LINES)
                    sp.speech_until = self.elapsed + 2.4

        # Visual counter-swings when the boss isn't currently engaged with the player / mercenary / summons.
        if attackers and not getattr(boss, "engaged", False):
            target = attackers[int(self.elapsed // 3.0) % len(attackers)]
            tdx, tdz = target.x - bx, target.z - bz
            td = math.hypot(tdx, tdz)
            if td > 1e-4:
                boss.facing_deg = math.degrees(math.atan2(tdx, tdz))
            if float(getattr(boss, "attack_cooldown_timer", 0.0)) <= 0.0:
                boss.attack_swing_timer = 0.45
                boss.attack_cooldown_timer = float(getattr(boss, "attack_cooldown", 1.9))
                if td > 1e-4:
                    nx, nz = self.world.resolve_collisions(
                        target.x + tdx / td * 0.7, target.z + tdz / td * 0.7, player_radius=0.35
                    )
                    target.x, target.z = nx, nz
                    target.y = target.ground_y = self.world.sample_ground(nx, nz)[0]

    def update_skirmishes(self, monsters: Any, dt: float, px: float, pz: float) -> None:
        """Named explorers near the player who spot a hostile Blood Moon undead (`bloodmoon~` ids) fight it.

        Explorers have no HP, so this is scripted: the explorer walks up, faces the foe and lands a strike every
        ~1.1 s for a skill-scaled slice of its max HP (`core.world_events.explorer_skill`), ending in a normal
        death. No loot or XP goes to the player unless the player's own hits land the kill.
        """
        foes = [m for m in monsters if m.alive and not m.removed and str(m.id).startswith("bloodmoon~")]
        if not foes:
            return
        from core.world_events import explorer_skill

        dt = min(dt, 0.05)
        for sp in self.players:
            if sp.in_tavern or sp.event_hold or sp.event_away:
                continue
            if sp.sit_progress > 1e-3 and sp.state not in CARD_STATES:
                continue
            if sp.interact_held or self.elapsed < sp.interact_hold_until:
                continue
            if math.hypot(sp.x - px, sp.z - pz) > SKIRMISH_PLAYER_RADIUS:
                continue
            foe, foe_d = None, SKIRMISH_SIGHT
            for m in foes:
                d = math.hypot(m.x - sp.x, m.z - sp.z)
                if m.alive and d < foe_d:
                    foe, foe_d = m, d
            if foe is None:
                continue
            sp.skirmish_timer = 0.5
            sp.active_emote = None
            if sp.state in CARD_STATES:  # the undead break up a card game: on their feet at once
                sp.state = "idle"
                sp.state_timer = sp.state_duration
                sp.sit_progress = 0.0
            if sp.state in ("fish_walk", "fish_wait", "fish_bite", "fish_caught"):
                sp.state = "idle"
                sp.state_timer = sp.state_duration
            dx, dz = foe.x - sp.x, foe.z - sp.z
            sp.facing_deg = math.degrees(math.atan2(dx, dz))
            if foe_d > SKIRMISH_RANGE:
                step = min(SKIRMISH_SPEED * dt, foe_d - SKIRMISH_RANGE * 0.9)
                nx, nz = steer_step(sp, self.world, sp.x + dx / foe_d * step, sp.z + dz / foe_d * step, dt, 0.35)
                face_detour(sp)
                sp.x, sp.z = nx, nz
                sp.y = sp.ground_y = self.world.sample_ground(nx, nz)[0]
                sp.speed_ratio = nav_of(sp).pace
                sp.walk_phase += dt * 9.0
                sp.fight_swing = False
                continue
            sp.speed_ratio = 0.0
            sp.fight_swing = True
            sp.walk_phase += dt * 11.0
            sp.fight_cooldown -= dt
            if sp.fight_cooldown <= 0.0:
                sp.fight_cooldown = SKIRMISH_STRIKE_EVERY * self.rng.uniform(0.85, 1.2)
                dmg = max(1, int(foe.max_hp * SKIRMISH_HIT_FRACTION * explorer_skill(sp.profile.handle)))
                foe.hp = max(0, foe.hp - dmg)
                foe.hit_flash_timer = 0.18
                if foe.hp <= 0:
                    sp.speech_text = self.rng.choice(SKIRMISH_WIN_LINES)
                    sp.speech_until = self.elapsed + 3.2

    def _send_event_member_home(self, sp: SimulatedPlayer) -> None:
        """Abstracted return trip: no pathfinding, no walking across biomes. They reappear where they came from."""
        if sp.event_home is not None:
            hx, hz = self._snap_to_clear_ground(sp.event_home[0], sp.event_home[1], radius=0.35)
            hy, _ = self.world.sample_ground(hx, hz)
            sp.x, sp.z, sp.y, sp.ground_y = hx, hz, hy, hy
        sp.event_home = None
        sp.event_hold = False
        sp.event_linger = -1.0
        sp.event_combat_timer = 0.0
        sp.fight_swing = False
        sp.skirmish_timer = 0.0
        sp.vy = 0.0
        sp.state = "idle"
        sp.state_timer = 0.0
        sp.state_duration = 1.5

    def attach_outpost_skirmish(
        self,
        handles: Collection[str],
        staging_positions: list[tuple[float, float, float]],
    ) -> list[SimulatedPlayer]:
        """Rally available named explorers from `handles` into a live Frontier Outpost skirmish."""
        chosen: list[SimulatedPlayer] = []
        by_handle = {sp.profile.handle: sp for sp in self.players}
        for idx, h in enumerate(handles):
            sp = by_handle.get(str(h))
            if sp is None or sp.in_tavern or sp.event_hold or sp.event_away:
                continue
            if not sp.outpost_hold:
                sp.outpost_home = (sp.x, sp.z)
                sp.outpost_hold = True
                if idx < len(staging_positions):
                    sx, sz, fdeg = staging_positions[idx]
                    sx, sz = self._snap_to_clear_ground(sx, sz, radius=0.35)
                    gy, _ = self.world.sample_ground(sx, sz)
                    sp.x, sp.y, sp.z = sx, gy, sz
                    sp.ground_y = gy
                    sp.facing_deg = fdeg
            sp.active_emote = None
            sp.sit_progress = 0.0
            sp.state = "idle"
            chosen.append(sp)
        return chosen

    def spawn_outpost_troops(
        self,
        site_id: str,
        roster: list[tuple[str, int]],
        staging_positions: list[tuple[float, ...]],
    ) -> list[SimulatedPlayer]:
        """Create temporary rigs for a chartered fort's garrison troops joining a live skirmish at `site_id`.

        `roster` is `FortHoldings.live_roster` (`[(unit_id, idx), ...]`). Troops live in `self.troops`, not
        `self.players`, so roaming, chat and careers never see them; `release_outpost_troops` removes them.
        """
        from assets.npcs.explorer_gear import build_troop_gear
        from core.fort_garrison import TROOP_BY_ID, troop_display_name

        self.release_outpost_troops(site_id)
        bucket_by_role = {"fighter": "fighter", "ranger": "leather", "rogue": "leather", "caster": "caster"}
        out: list[SimulatedPlayer] = []
        for slot_i, (unit_id, idx) in enumerate(roster):
            spec = TROOP_BY_ID.get(unit_id)
            if spec is None or slot_i >= len(staging_positions):
                continue
            pos = staging_positions[slot_i]
            sx, sz, fdeg = float(pos[0]), float(pos[1]), float(pos[2])
            perch_dy = float(pos[3]) if len(pos) >= 4 else 0.0
            if perch_dy <= 0.0:
                sx, sz = self._snap_to_clear_ground(sx, sz, radius=0.35)
            gy, _ = self.world.sample_ground(sx, sz)
            py = gy + max(0.0, perch_dy)
            handle = troop_display_name(site_id, unit_id, idx)
            prof = WandererProfile(
                handle=handle,
                home_biome="crownwatch",
                fishing_level=1,
                cloak_rgb=spec.icon_rgb,
                scarf_rgb=spec.accent_rgb,
                pack_rgb=(92, 70, 48),
                hat_rgb=spec.accent_rgb,
                role="camper",
                waypoints=((sx, sz),),
                gender="female" if zlib.crc32(handle.encode("utf-8")) % 3 == 0 else "male",
                pants_rgb=(58, 54, 64),
                hat_style="none",
                outfit_style="tunic",
                pack_style="none",
            )
            sp = SimulatedPlayer(
                profile=prof,
                gear=build_troop_gear(unit_id, bucket_by_role.get(spec.role, "fighter"), spec.loadout),
                x=sx,
                y=py,
                z=sz,
                ground_y=py,
                facing_deg=fdeg,
                state="idle",
            )
            sp.outpost_hold = True
            sp.troop_unit = unit_id          # read by `FrontierSkirmishSession` / `main.py`
            sp.troop_power = spec.power
            sp.troop_role = spec.role
            sp.troop_perched = perch_dy > 0.0
            self.troops.append(sp)
            self._troop_site[id(sp)] = site_id
            out.append(sp)
        return out

    def release_outpost_troops(self, site_id: str | None = None) -> None:
        """Remove the temporary troop rigs for `site_id` (all sites when None)."""
        if not self.troops:
            return
        keep: list[SimulatedPlayer] = []
        for sp in self.troops:
            if site_id is None or self._troop_site.get(id(sp)) == site_id:
                self._troop_site.pop(id(sp), None)
                self._troop_patrol.pop(id(sp), None)
                continue
            keep.append(sp)
        self.troops = keep

    def start_outpost_troop_patrol(
        self,
        site_id: str,
        center: tuple[float, float],
        *,
        duration_s: float = 36.0,
        alive_handles: Collection[str] | None = None,
    ) -> int:
        """Keep surviving garrison troops for `site_id` on a brief close patrol around the fort after victory."""
        if not self.troops:
            return 0
        allowed = None if alive_handles is None else set(alive_handles)
        cx, cz = float(center[0]), float(center[1])
        keep: list[SimulatedPlayer] = []
        patrolling = 0
        for sp in self.troops:
            if self._troop_site.get(id(sp)) != site_id:
                keep.append(sp)
                continue
            if allowed is not None and sp.profile.handle not in allowed:
                self._troop_site.pop(id(sp), None)
                self._troop_patrol.pop(id(sp), None)
                continue
            sp.outpost_hold = False
            sp.skirmish_hp = 0
            sp.skirmish_max_hp = 0
            sp.skirmish_hit_flash = 0.0
            sp.skirmish_heal_flash = 0.0
            sp.fight_swing = False
            sp.speed_ratio = 0.0
            sp.state = "idle"
            if getattr(sp, "troop_perched", False):
                self._troop_patrol[id(sp)] = {
                    "site_id": site_id,
                    "center": (cx, cz),
                    "waypoints": ((sp.x, sp.z),),
                    "idx": 0,
                    "pause": 0.8,
                    "left": max(5.0, float(duration_s)),
                    "perched": True,
                }
                keep.append(sp)
                patrolling += 1
                continue
            # Build 4 close-in perimeter patrol points around the fort apron/walls (snapped to clear ground).
            base_ang = (patrolling * 1.57) + ((zlib.crc32(sp.profile.handle.encode("utf-8")) % 100) / 100.0) * 0.6
            pts: list[tuple[float, float]] = []
            for step in range(4):
                ang = base_ang + step * (math.pi * 0.5)
                rad = 4.6 + (step % 2) * 1.4
                wx, wz = self._snap_to_clear_ground(cx + math.cos(ang) * rad, cz + math.sin(ang) * rad, radius=0.35)
                pts.append((wx, wz))
            self._troop_patrol[id(sp)] = {
                "site_id": site_id,
                "center": (cx, cz),
                "waypoints": tuple(pts),
                "idx": 0,
                "pause": 0.6 + 0.45 * patrolling,
                "left": max(5.0, float(duration_s)),
            }
            keep.append(sp)
            patrolling += 1
        self.troops = keep
        return patrolling

    def _update_troop_patrols(self, dt: float, local_px: float, local_pz: float) -> None:
        """Step any garrison troops currently on a brief post-skirmish close patrol around their fort."""
        if not self._troop_patrol or not self.troops:
            return
        keep: list[SimulatedPlayer] = []
        speed = 2.1
        for sp in self.troops:
            pat = self._troop_patrol.get(id(sp))
            if pat is None:
                keep.append(sp)
                continue
            pat["left"] -= dt
            cx, cz = pat["center"]
            if pat["left"] <= 0.0 or math.hypot(local_px - cx, local_pz - cz) > 95.0:
                self._troop_site.pop(id(sp), None)
                self._troop_patrol.pop(id(sp), None)
                continue
            if pat.get("perched"):
                sp.state = "idle"
                sp.speed_ratio = 0.0
                sp.facing_deg = (sp.facing_deg + 18.0 * dt) % 360.0
                keep.append(sp)
                continue
            if pat["pause"] > 0.0:
                pat["pause"] -= dt
                sp.state = "idle"
                sp.speed_ratio = 0.0
                keep.append(sp)
                continue
            pts = pat["waypoints"]
            tx, tz = pts[pat["idx"] % len(pts)]
            d = math.hypot(tx - sp.x, tz - sp.z)
            via_x, via_z = self._fort_waypoint(sp.x, sp.z, tx, tz)
            dx, dz = via_x - sp.x, via_z - sp.z
            if d > 0.35:
                d = max(1e-3, math.hypot(dx, dz))
            if d <= 0.35:
                pat["idx"] = (pat["idx"] + 1) % len(pts)
                pat["pause"] = self.rng.uniform(1.5, 3.0)
                sp.state = "idle"
                sp.speed_ratio = 0.0
            else:
                step = min(d, speed * dt)
                nx, nz = steer_step(sp, self.world, sp.x + dx / d * step, sp.z + dz / d * step, dt, 0.35)
                nav = nav_of(sp)
                gy, in_water = self.world.sample_ground(nx, nz)
                if in_water or nav.rest_s > 0.0:  # shoreline, or boxed in: give up on this point and try the next
                    pat["idx"] = (pat["idx"] + 1) % len(pts)
                    pat["pause"] = 1.0
                    nav.rest_s = 0.0
                    nav.fails = nav.side = 0
                    sp.state = "idle"
                    sp.speed_ratio = 0.0
                else:
                    sp.x, sp.z = nx, nz
                    sp.y = sp.ground_y = gy
                    sp.facing_deg = math.degrees(math.atan2(dx, dz))
                    face_detour(sp)
                    sp.state = "walk"
                    sp.speed_ratio = 0.55 * nav.pace
                    sp.walk_phase += dt * (2.5 + speed * 1.9)
            keep.append(sp)
        self.troops = keep

    def release_outpost_skirmish(self, handles: Collection[str] | None = None, *, send_home: bool = False) -> None:
        """Release explorers from a live Frontier Outpost skirmish back to normal roaming."""
        target = None if handles is None else set(handles)
        for sp in self.players:
            if not sp.outpost_hold:
                continue
            if target is not None and sp.profile.handle not in target:
                continue
            if send_home and sp.outpost_home is not None:
                hx, hz = sp.outpost_home
                gy, _ = self.world.sample_ground(hx, hz)
                sp.x, sp.y, sp.z = hx, gy, hz
                sp.ground_y = gy
            sp.outpost_hold = False
            sp.outpost_home = None
            sp.skirmish_hp = 0
            sp.skirmish_max_hp = 0
            sp.skirmish_hit_flash = 0.0
            sp.skirmish_heal_flash = 0.0
            sp.fight_swing = False
            sp.speed_ratio = 0.0
            sp.state = "idle"
            sp.state_timer = 0.0
            sp.state_duration = 2.0

    def push_chat(self, msg: ChatMessage) -> None:
        self.chat_log.append(msg)
        self.chat_revision = int(getattr(self, "chat_revision", 0)) + 1
        if msg.is_economy:
            # Mirror green economy chatter into the Crownwatch Library Chronicle ("Economy" tab).
            hist = getattr(self.emergence, "history", None)
            if hist is not None:
                who = f"{msg.sender} ({msg.biome})" if msg.biome else msg.sender
                hist.record(f"{who}: {msg.text}", category="economy")
        if len(self.chat_log) > self._max_log:
            self.chat_log = self.chat_log[-self._max_log :]

    def push_dialogue(
        self,
        sender: str,
        biome: str,
        text: str,
        rgb: tuple[int, int, int] | None = None,
        is_economy: bool = False,
    ) -> None:
        """Append spoken player or monster dialogue (visible in 'All', 'Dialogue', and if economy, 'Economy' tabs)."""
        resolved_rgb = rgb if rgb is not None else (ECONOMY_CHAT_RGB if is_economy else (234, 240, 250))
        self.push_chat(
            ChatMessage(
                sender=sender,
                biome=biome,
                text=text,
                rgb=resolved_rgb,
                is_system=False,
                channel="dialogue",
                is_economy=bool(is_economy),
            )
        )

    def push_system(self, text: str, rgb: tuple[int, int, int] = (255, 224, 118)) -> None:
        """Append a system notice (trade, etc.) visible only in the 'All' chat tab."""
        self.push_chat(ChatMessage(sender="System", biome="", text=text, rgb=rgb, is_system=True, channel="general"))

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
        """Return all stored chat entries filtered by tab ('all' | 'dialogue' | 'economy' | 'combat')."""
        if tab == "combat":
            return [m for m in self.chat_log if m.channel == "combat"]
        if tab == "economy":
            return [
                m for m in self.chat_log
                if m.is_economy and (m.channel == "dialogue" or (m.channel == "general" and not m.is_system))
            ]
        if tab == "dialogue":
            return [
                m for m in self.chat_log
                if m.channel == "dialogue" or (m.channel == "general" and not m.is_system)
            ]
        return list(self.chat_log)

    def recent_messages(self, tab: str = "all", limit: int = 6) -> list[ChatMessage]:
        """Return up to `limit` most recent chat entries filtered by tab ('all' | 'dialogue' | 'economy' | 'combat')."""
        return self.all_messages(tab=tab)[-limit:]

    def _say(
        self,
        sp: SimulatedPlayer,
        text: str,
        duration: float = 4.6,
        to_log: bool = True,
        is_economy: bool = False,
    ) -> None:
        sp.speech_text = text
        sp.speech_until = self.elapsed + duration
        if to_log:
            b_name = BIOME_DISPLAY_NAMES[dominant_biome(sp.x, sp.z)].split()[0].title()
            self.push_dialogue(
                sender=sp.profile.handle,
                biome=b_name,
                text=text,
                rgb=ECONOMY_CHAT_RGB if is_economy else (234, 240, 250),
                is_economy=is_economy,
            )

    def _generate_explorer_chat(self, sp: SimulatedPlayer, phase_name: str) -> tuple[str, bool]:
        """Synthesize a fresh emergent line for `sp` and flag whether it comments on economy trends/shifts."""
        b = dominant_biome(sp.x, sp.z)
        ctx = build_biome_context(b, phase_name=phase_name)
        em_ctx, em_tpls = build_emergence_context(
            self.emergence,
            sp.profile.handle,
            rng=self.rng,
            biome_id=b,
        )
        ctx.update(em_ctx)
        extras = (
            list(_IDLE_LINES.get(b, ()))
            + list(_PERSONALITY_LINES.get(sp.profile.personality, ()))
            + em_tpls
        )
        line = generate_dialogue(
            "overworld_idle",
            rng=self.rng,
            context=ctx,
            recent=self._recent_idle,
            extra_templates=extras,
        )
        self._recent_idle.append(line)
        if len(self._recent_idle) > 14:
            self._recent_idle.pop(0)
        return line, is_economy_dialogue(line, em_ctx)

    def explorer_say(
        self,
        sp: SimulatedPlayer,
        line: str,
        px: float | None = None,
        pz: float | None = None,
        *,
        duration: float = 4.2,
        is_economy: bool = False,
    ) -> None:
        """Turn `sp` toward the player (if coordinates given) and speak `line` overhead + in chat."""
        if px is not None and pz is not None:
            dx, dz = px - sp.x, pz - sp.z
            if dx * dx + dz * dz > 1e-4:
                sp.facing_deg = math.degrees(math.atan2(dx, dz))
        sp.speed_ratio = 0.0
        self._say(sp, line, duration=duration, to_log=True, is_economy=is_economy)

    def talk_to_explorer(
        self,
        sp: SimulatedPlayer,
        px: float,
        pz: float,
        phase_name: str = "Day",
    ) -> str:
        """Have `sp` speak a line drawn from their existing casual dialogue pools."""
        line, is_econ = self._generate_explorer_chat(sp, phase_name)
        self.explorer_say(sp, line, px=px, pz=pz, duration=4.4, is_economy=is_econ)
        return line

    def _trade_remark(self, sp: SimulatedPlayer) -> str | None:
        """A passing comment about prices in this explorer's own trade (or live Bestiary Card market)."""
        card_mkt = getattr(self.emergence, "card_market", None)
        if card_mkt is not None and self.rng.random() < 0.22:
            c_line = card_mkt.remark(rng=self.rng)
            if c_line:
                return c_line
        market = getattr(self.emergence, "market", None)
        if market is None:
            return None
        return market.remark_for(sp.profile.handle, rng=self.rng)

    def _work_line_tagged(self, sp: SimulatedPlayer, pool: Sequence[str], p_market: float = 0.35) -> tuple[str, bool]:
        """Pick a gathering/fishing aside and flag whether it is a live economy/price remark."""
        if self.rng.random() < p_market:
            remark = self._trade_remark(sp)
            if remark:
                return remark, True
        return self.rng.choice(pool), False

    def _work_line(self, sp: SimulatedPlayer, pool: Sequence[str], p_market: float = 0.35) -> str:
        """Pick a gathering/fishing aside: often a price remark when notable, otherwise curated flavor."""
        line, _ = self._work_line_tagged(sp, pool, p_market=p_market)
        return line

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

    def notify_local_player_emote(
        self,
        emote_id: str,
        px: float,
        pz: float,
        reciprocate_chance: float = 0.70,
        radius: float = 12.0,
    ) -> list[SimulatedPlayer]:
        """Trigger nearby explorers (~70% chance each) to reciprocate `/bow` or `/wave` visually."""
        from core.chat_commands import BOW_DURATION, WAVE_DURATION

        if emote_id not in ("bow", "wave"):
            return []
        dur = BOW_DURATION if emote_id == "bow" else WAVE_DURATION
        verb = "bows back respectfully." if emote_id == "bow" else "waves back at you."
        reacted: list[SimulatedPlayer] = []
        for sp in self.players:
            if sp.in_tavern:
                continue
            dist = math.hypot(sp.x - px, sp.z - pz)
            if dist > radius or sp.state == "fish_bite":
                continue
            if self.rng.random() < reciprocate_chance:
                if sp.state not in ("fish_wait", "fish_bite", "fish_caught"):
                    if dist > 1e-4:
                        sp.facing_deg = math.degrees(math.atan2(px - sp.x, pz - sp.z))
                    sp.speed_ratio = 0.0
                sp.active_emote = emote_id
                sp.emote_timer = 0.0
                sp.emote_duration = dur
                reacted.append(sp)
                self.push_chat(
                    ChatMessage(
                        sender="",
                        biome="Emote",
                        text=f"{sp.profile.handle} {verb}",
                        rgb=(236, 214, 152),
                        is_system=True,
                        channel="general",
                    )
                )
        return reacted

    def notify_local_player_catch(
        self,
        px: float,
        pz: float,
        species: FishSpecies,
        size_cm: float,
        is_shiny: bool,
        is_new_pb: bool = False,
        announce: bool = True,
    ) -> None:
        """Record local player's catch quietly; only log/cheer for personal bests or super-rare shiny catches."""
        if announce and is_new_pb and not is_shiny:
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
        """Announce a newly pitched player camp."""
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

    def notify_local_player_camp_packed(self, cx: float, cz: float) -> None:
        """Announce packing up a player-pitched camp."""
        b_name = BIOME_DISPLAY_NAMES[dominant_biome(cx, cz)].title()
        self.push_chat(
            ChatMessage(
                sender="System",
                biome="world",
                text=f"You packed up your camp in {b_name}.",
                rgb=(255, 204, 118),
                is_system=True,
            )
        )

    def notify_local_player_mine(
        self,
        px: float,
        pz: float,
        mineral_name: str,
        carats: float,
        is_shiny: bool,
        rarity: str,
        in_tomb: bool = False,
        announce: bool = True,
    ) -> None:
        """Log local player's mineral extraction (no global shiny announcements!) and let nearby explorers cheer."""
        if announce and not is_shiny:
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
        sp.state_duration = 11.0
        if sp.active_emote == "sit":
            sp.active_emote = None
        self._reset_nav_tracking(sp, gx, gz)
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
        suppress_virtual_chat: bool = False,
    ) -> None:
        """Advance the simulated explorers: movement, professions, emotes and staggered chat, cheaply for distant ones."""
        dt = min(dt, 0.05)
        self.elapsed += dt
        self._update_troop_patrols(dt, local_px, local_pz)
        self._remote_chat_cooldown = max(0.0, self._remote_chat_cooldown - dt)
        self._virtual_chat_cooldown = max(0.0, self._virtual_chat_cooldown - dt)
        local_biome = dominant_biome(local_px, local_pz)
        remote_candidates: list[SimulatedPlayer] = []

        # Zone-in grace: fast travel (position jump) or crossing into a new biome silences every explorer for a
        # randomized stretch, so nobody ever speaks strictly on arrival.
        jumped = self._last_local_pos is not None and math.hypot(
            local_px - self._last_local_pos[0], local_pz - self._last_local_pos[1]
        ) > 15.0
        if jumped or (self._last_local_biome is not None and local_biome != self._last_local_biome):
            for other in self.players:
                other.quiet_until = max(other.quiet_until, self.elapsed + self.rng.uniform(8.0, 26.0))
                other.greet_delay = -1.0
        self._last_local_pos = (local_px, local_pz)
        self._last_local_biome = local_biome

        self._card_scan_timer -= dt
        if self._card_scan_timer <= 0.0:
            self._card_scan_timer = 1.0
            self._scan_card_meetings(local_px, local_pz)

        visiting_handle = getattr(self.emergence, "visiting_explorer_handle", None) if self.emergence is not None else None
        delvers = (
            self.emergence.living_dungeons.away_handles() | self.emergence.cinder_wards.away_handles()
            if self.emergence is not None
            else frozenset()
        )
        tourney_away = (
            self.emergence.card_tournament.active_explorer_handles()
            if self.emergence is not None and hasattr(self.emergence, "card_tournament")
            else frozenset()
        )
        for idx, sp in enumerate(self.players):
            if sp.profile.handle not in delvers:
                sp.delving = False
            elif not sp.delving and not (sp.event_hold or sp.outpost_hold):  # slips away only once out of sight
                sp.delving = math.hypot(sp.x - local_px, sp.z - local_pz) > 45.0
            sp.in_tavern = (
                (visiting_handle is not None and sp.profile.handle == visiting_handle)
                or sp.profile.handle in tourney_away
                or sp.event_away
                or sp.delving
            )
            if sp.event_hold and sp.event_linger >= 0.0:  # dismissed after the fight: cheer a moment, then "go home"
                sp.event_linger -= dt  # (counts down even for the tavern's visiting explorer, who may be in the party)
                if sp.event_linger <= 0.0:
                    self._send_event_member_home(sp)
            if sp.in_tavern:
                continue
            if sp.event_hold:
                if sp.event_combat_timer > 0.0:
                    sp.event_combat_timer = max(0.0, sp.event_combat_timer - dt)
                    continue
                sp.speed_ratio = 0.0
                sp.fight_swing = False
                continue
            if sp.outpost_hold:  # live Frontier Outpost skirmish: `FrontierSkirmishSession` drives the body
                continue
            if sp.skirmish_timer > 0.0:  # fighting a Blood Moon undead: `update_skirmishes` drives the body
                sp.skirmish_timer = max(0.0, sp.skirmish_timer - dt)
                if sp.skirmish_timer > 0.0:
                    continue
                sp.fight_swing = False
                sp.speed_ratio = 0.0
            if sp.interact_held or self.elapsed < sp.interact_hold_until:
                dx, dz = local_px - sp.x, local_pz - sp.z
                if dx * dx + dz * dz > 1e-4:
                    sp.facing_deg = math.degrees(math.atan2(dx, dz))
                sp.speed_ratio = 0.0
                if sp.active_emote is not None:
                    sp.emote_timer += dt
                    if sp.emote_timer >= sp.emote_duration:
                        sp.active_emote = None
                        sp.emote_timer = 0.0
                continue
            sp.state_timer += dt
            sp.greet_cooldown = max(0.0, sp.greet_cooldown - dt)
            sp.chat_cooldown = max(0.0, sp.chat_cooldown - dt)

            dist_to_local = math.hypot(sp.x - local_px, sp.z - local_pz)
            # An explorer newly entering local range (player arrived, or it wandered in) gets a staggered grace.
            now_near = dist_to_local < 28.0
            if now_near and not sp.near_local:
                sp.quiet_until = max(sp.quiet_until, self.elapsed + self.rng.uniform(8.0, 26.0))
                sp.greet_delay = -1.0
            sp.near_local = now_near
            quiet = self.elapsed < sp.quiet_until
            if dist_to_local >= 28.0 and self.elapsed > sp.speech_until:
                remote_candidates.append(sp)

            # Skip per-frame movement/terrain physics for far-off explorers (>68u); keep chat & fishing timers live!
            if dist_to_local > 68.0:
                if sp.state == "fish_wait" and sp.state_timer >= sp.state_duration:
                    sp.state = "fish_bite"
                    sp.state_timer = 0.0
                    sp.state_duration = 0.8
                elif sp.state == "fish_bite" and sp.state_timer >= sp.state_duration:
                    self._pick_roam_target(sp, skip_current=False)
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

            # Tick smooth 1.0s sitting progress & timed one-shot emotes (/bow, /wave)
            from core.chat_commands import compute_sit_progress

            sp.sit_progress = compute_sit_progress(
                sp.sit_progress,
                sitting_active=bool(sp.active_emote == "sit" and sp.grounded),
                dt=dt,
            )
            if sp.active_emote is not None:
                sp.emote_timer += dt
                if sp.emote_duration > 0.0 and sp.emote_timer >= sp.emote_duration:
                    sp.active_emote = None
                    sp.emote_timer = 0.0
                    sp.emote_duration = 0.0

            # Friendly proximity greeting when the local player walks right up to a wanderer!
            # Never instant: the player must linger a randomized few seconds, and even then only some explorers speak up.
            if dist_to_local >= 4.8:
                sp.greet_delay = -1.0
            elif quiet:
                sp.greet_delay = -1.0
            elif sp.greet_cooldown <= 0.0 and self.elapsed > sp.speech_until:
                if sp.greet_delay < 0.0:
                    sp.greet_delay = self.rng.uniform(4.0, 11.0)
                else:
                    sp.greet_delay -= dt
                    if sp.greet_delay <= 0.0:
                        sp.greet_delay = -1.0
                        if self.rng.random() < 0.5:
                            sp.greet_cooldown = self.rng.uniform(75.0, 140.0)
                            if self._someone_fishing_nearby(sp.x, sp.z, local_is_fishing) and self.rng.random() < 0.45:
                                g_line = self.rng.choice(_FISHING_GREET_LINES)
                            else:
                                g_line = self.rng.choice(_GREET_LINES)
                            self._say(sp, g_line, duration=4.0, to_log=False)
                        else:
                            sp.greet_cooldown = self.rng.uniform(20.0, 45.0)

            if sp.active_emote in ("bow", "wave"):
                sp.speed_ratio = 0.0
                sp.walk_phase *= math.exp(-6.0 * dt)
                continue

            # Behavior state transitions
            if sp.state in CARD_STATES:
                self._update_card_player(sp, dt, local_px, local_pz)

            elif sp.state == "roam":
                spd = 2.6 if sp.profile.personality == "zen" else 3.3
                nav_res = self._step_toward(sp, sp.nav_x, sp.nav_z, spd, dt, 0.65, local_px, local_pz)
                if nav_res == "arrived":
                    self._choose_next_activity(sp, phase_name, from_idle=False)
                elif nav_res == "stuck" or sp.state_timer >= sp.state_duration:
                    # Cleanly abandon obstructed or unreachable waypoint and pick another
                    self._pick_roam_target(sp, skip_current=True)
                elif sp.grounded and sp.speed_ratio > 0.5 and self.rng.random() < 0.004:
                    # Occasional playful MMO bunny-hop while roaming!
                    sp.vy = 5.4
                    sp.grounded = False

            elif sp.state == "fish_walk":
                spd = 2.7 if sp.profile.personality == "zen" else 3.3
                nav_res = self._step_toward(sp, sp.nav_x, sp.nav_z, spd, dt, 1.05, local_px, local_pz)
                if nav_res == "arrived":
                    if sp.profile.fishing_spot is not None:
                        sp.facing_deg = sp.profile.fishing_spot[2]
                    if not self._start_fishing(sp):
                        self._start_idle(sp, phase_name, sit=False)
                elif nav_res == "stuck" or sp.state_timer >= sp.state_duration:
                    self._pick_roam_target(sp, skip_current=False)

            elif sp.state == "camp_walk":
                spd = 2.5 if sp.profile.personality == "zen" else 3.0
                nav_res = self._step_toward(sp, sp.nav_x, sp.nav_z, spd, dt, 0.70, local_px, local_pz)
                if nav_res == "arrived":
                    face_fire = math.degrees(math.atan2(sp.camp_fire_x - sp.x, sp.camp_fire_z - sp.z))
                    self._start_idle(sp, phase_name, sit=True, face_deg=face_fire)
                elif nav_res == "stuck" or sp.state_timer >= sp.state_duration:
                    self._start_idle(sp, phase_name, sit=False)

            elif sp.state == "gather_walk":
                spd = 2.8 if sp.profile.personality == "zen" else 3.3
                nav_res = self._step_toward(sp, sp.gather_x, sp.gather_z, spd, dt, 1.75, local_px, local_pz)
                if nav_res == "arrived":
                    sp.facing_deg = math.degrees(math.atan2(sp.gather_x - sp.x, sp.gather_z - sp.z))
                    sp.state = "mine_swing" if sp.gather_kind == "mine" else "herb_gather"
                    sp.state_timer = 0.0
                    sp.state_duration = self.rng.uniform(3.4, 5.4) if sp.gather_kind == "mine" else self.rng.uniform(2.6, 4.2)
                elif nav_res == "stuck" or sp.state_timer >= sp.state_duration:
                    sp.gather_kind = ""
                    self._pick_roam_target(sp, skip_current=False)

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
                    if dist_to_local < 18.0 and self.elapsed > sp.speech_until and self.rng.random() < 0.12:
                        self._say(sp, self._work_line(sp, _MINE_DONE_LINES), duration=3.8, to_log=False)
                    sp.gather_kind = ""
                    self._choose_next_activity(sp, phase_name, from_idle=False)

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
                    if dist_to_local < 18.0 and self.elapsed > sp.speech_until and self.rng.random() < 0.10:
                        self._say(sp, self._work_line(sp, _HERB_DONE_LINES), duration=3.8, to_log=False)
                    sp.gather_kind = ""
                    self._choose_next_activity(sp, phase_name, from_idle=False)

            elif sp.state == "idle":
                sp.speed_ratio *= math.exp(-6.0 * dt)
                sp.walk_phase *= math.exp(-6.0 * dt)
                # Stand back up smoothly ~1s before the idle ends so sit_progress finishes cleanly
                if sp.active_emote == "sit" and (sp.state_duration - sp.state_timer) <= 1.05:
                    sp.active_emote = None
                elif sp.active_emote != "sit":
                    # Gentle idle look-around (or glance toward the local player if standing right next to them)
                    if dist_to_local < 4.5 and dist_to_local > 0.2:
                        sp.look_target_deg = math.degrees(math.atan2(local_px - sp.x, local_pz - sp.z))
                    else:
                        sp.look_timer -= dt
                        if sp.look_timer <= 0.0:
                            sp.look_target_deg = _wrap_deg(sp.facing_deg + self.rng.uniform(-65.0, 65.0))
                            sp.look_timer = self.rng.uniform(1.6, 3.4)
                    sp.facing_deg = _wrap_deg(
                        sp.facing_deg + _wrap_deg(sp.look_target_deg - sp.facing_deg) * (1.0 - math.exp(-3.5 * dt))
                    )
                if sp.state_timer >= sp.state_duration:
                    if sp.active_emote == "sit":
                        sp.active_emote = None
                    self._choose_next_activity(sp, phase_name, from_idle=True)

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
                        self._pick_roam_target(sp, skip_current=False)

            # Organic ambient chatter for nearby explorers + occasional world-chat remarks from distant zones!
            if sp.chat_cooldown <= 0.0 and self.elapsed > sp.speech_until:
                sp.chat_cooldown = self.rng.uniform(34.0, 68.0)
                if dist_to_local < 28.0 and quiet:
                    sp.chat_cooldown = max(0.0, sp.quiet_until - self.elapsed)
                elif dist_to_local < 28.0:
                    if sp.state == "fish_wait" and self.rng.random() < 0.55:
                        line, is_econ = self._work_line_tagged(sp, _FISH_WAIT_LINES, 0.40)
                    else:
                        line, is_econ = self._generate_explorer_chat(sp, phase_name)
                    self._say(sp, line, duration=4.5, to_log=True, is_economy=is_econ)

        # Gentle cross-zone world chat: periodically let an explorer in another biome chime into the chat feed
        if self._remote_chat_cooldown <= 0.0 and remote_candidates:
            self._remote_chat_cooldown = self.rng.uniform(58.0, 96.0)
            other_zone_pool = [c for c in remote_candidates if dominant_biome(c.x, c.z) != local_biome]
            speaker = self.rng.choice(other_zone_pool or remote_candidates)
            speaker.chat_cooldown = self.rng.uniform(36.0, 68.0)
            if speaker.state == "fish_wait" and self.rng.random() < 0.25:
                r_line, r_is_econ = self._work_line_tagged(speaker, _FISH_WAIT_LINES, 0.40)
            else:
                r_line, r_is_econ = self._generate_explorer_chat(speaker, phase_name)
            self._say(speaker, r_line, duration=4.5, to_log=True, is_economy=r_is_econ)

        # Restrained LOD 2+ virtual explorer chat (1 msg per 60-150s, muted slate tint)
        if not suppress_virtual_chat and self._virtual_chat_cooldown <= 0.0 and self.emergence is not None:
            ve = getattr(self.emergence, "virtual_explorers", None)
            cand = ve.pop_chat_candidate() if ve is not None else None
            if cand is not None:
                self._virtual_chat_cooldown = self.rng.uniform(60.0, 150.0)
                card_mkt = getattr(self.emergence, "card_market", None)
                if card_mkt is not None and self.rng.random() < 0.12:
                    c_text = card_mkt.remark(rng=self.rng)
                    if c_text:
                        self.push_chat(
                            ChatMessage(
                                sender=cand.handle,
                                biome=cand.biome_pretty,
                                text=c_text,
                                rgb=ECONOMY_CHAT_RGB,
                                channel="general",
                                is_economy=True,
                            )
                        )
                        cand = None
            if cand is not None:
                is_econ = cand.trigger == "market"
                self.push_chat(
                    ChatMessage(
                        sender=cand.handle,
                        biome=cand.biome_pretty,
                        text=cand.text,
                        rgb=ECONOMY_CHAT_RGB if is_econ else (188, 206, 224),
                        channel="general",
                        is_economy=is_econ,
                    )
                )
