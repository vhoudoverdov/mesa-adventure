"""Engine-agnostic contextual interaction resolver shared by HUD hints and [F] actions.

Single source of truth for what the player can interact with in every zone
(`overworld`, `tomb`, `tavern`, `library`, `temple`, `fortress`) — zero Ursina imports
so all priority rules can be unit-tested headlessly.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from assets.monsters.loot_chest import find_nearby_locked_chest
from assets.professions.fishing import find_cast_target
from assets.professions.herbalism import find_nearby_herb
from assets.professions.mining import find_nearby_deposit
from core.frontier_outposts_site import HOSTILE_OUTPOST_STAGES, nearest_outpost_site
from core.crown_invasion import BEACHHEAD, near_beachhead_banner
from core.host_strongholds import nearest_stronghold
from core.inn_stations import STATION_BY_ID
from core.inn_stations_site import nearest_unlocked_station
from core.living_dungeons import ROGUELIKE_DUNGEONS
from core.mailbox import nearest_mailbox
from world.tomb_dungeon import DIR_LABELS, OVERWORLD_EXIT_ID

DUNGEON_EXIT_BIOME_LABELS: dict[str, str] = {d.dungeon_id: d.exit_label for d in ROGUELIKE_DUNGEONS}

RAID_COMMAND_REACH: float = 30.0            # how far from the charter post a raided fort can be commanded

INTERIOR_EXIT_KINDS: frozenset[str] = frozenset(
    {
        "tavern_exit",
        "library_exit",
        "auction_hall_exit",
        "shop_hall_exit",
        "temple_exit",
        "fortress_exit",
        "bell_shrine_exit",
        "castle_exit",
        "cinder_city_exit",
    }
)


@dataclass(frozen=True)
class ContextualInteraction:
    """Structured description of the highest-priority interactable near the player."""

    kind: str
    label: str
    text_rgb: tuple[int, int, int]
    bg_rgb: tuple[int, int, int]
    target: Any = None
    show_hint: bool = True


def _resolve_locked_chest_interaction(
    px: float,
    pz: float,
    monsters: Any,
    active_mercenary: Any,
) -> ContextualInteraction | None:
    """Build a contextual `[F]` prompt when standing near an intact locked `LootChest`."""
    chest = find_nearby_locked_chest(px, pz, monsters, radius=3.2)
    if chest is None:
        return None
    if getattr(chest, "trap_active", False):
        return ContextualInteraction(
            kind="locked_chest",
            label="Locked Loot Chest (Trap Discharging!)",
            text_rgb=(255, 146, 138),
            bg_rgb=(56, 20, 28),
            target=chest,
        )
    if (
        active_mercenary is not None
        and getattr(active_mercenary, "alive", False)
        and not getattr(active_mercenary, "removed", False)
        and getattr(active_mercenary, "can_pick_locks", False)
    ):
        hostiles_engaged = any(
            m.alive
            and not m.removed
            and not m.is_player_ally
            and m.family != "destructible"
            and not m.never_engages
            and m.engaged
            for m in (monsters or ())
        )
        if getattr(active_mercenary, "engaged", False) or hostiles_engaged:
            return ContextualInteraction(
                kind="locked_chest",
                label="[F] Locked Loot Chest (Vex Busy in Combat)",
                text_rgb=(255, 192, 128),
                bg_rgb=(52, 32, 20),
                target=chest,
            )
        pct = int(round(float(getattr(active_mercenary, "lockpick_chance", 0.75)) * 100))
        return ContextualInteraction(
            kind="locked_chest",
            label=f"[F] Have Vex Pick Lock ({pct}%)",
            text_rgb=(255, 226, 134),
            bg_rgb=(48, 34, 20),
            target=chest,
        )
    return ContextualInteraction(
        kind="locked_chest",
        label="[F] Inspect Locked Loot Chest (Locked)",
        text_rgb=(224, 196, 162),
        bg_rgb=(44, 30, 24),
        target=chest,
    )


def resolve_contextual_interaction(
    *,
    zone: str,
    px: float,
    py: float,
    pz: float,
    facing_deg: float,
    world_data: Any,
    tomb_active_world: Any = None,
    tomb_dungeon: Any = None,
    active_dungeon_theme: str = "sun_tomb",
    active_deposits: Any = (),
    tavern_data: Any = None,
    library_data: Any = None,
    temple_data: Any = None,
    auction_hall_data: Any = None,
    shop_hall_data: Any = None,
    fortress_data: Any = None,
    bell_shrine_data: Any = None,
    castle_data: Any = None,
    cinder_city_data: Any = None,
    active_mercenary: Any = None,
    active_monsters: Any = None,
    include_professions: bool = True,
    story_sites: Any = (),
    garden: Any = None,
    pond: Any = None,
    inn_stations: Any = None,
    frontier_outposts: Any = None,
    mailbox: Any = None,
    daily_forage: Any = None,
    rain_soak: Any = None,
    tide_level: float = 0.0,
    calendar_day_stamp: int = -1,
    now_hours: float = 0.0,
) -> ContextualInteraction | None:
    """Resolve the closest/highest-priority contextual `[F]` interaction for the current zone.

    `story_sites` holds the story pickups present in this zone as `(site_id, x, y, z, label)`.
    """
    for site_id, sx, sy, sz, label in story_sites:
        if abs(py - sy) < 2.5 and (px - sx) ** 2 + (pz - sz) ** 2 <= 1.9**2:
            return ContextualInteraction("story_site", label, (255, 232, 160), (52, 38, 20), target=site_id)

    if zone == "tomb":
        if tomb_active_world is not None:
            if tomb_active_world.is_near_return_portal(px, pz):
                return ContextualInteraction(
                    kind="tomb_return",
                    label="[F] Return Portal -> Entrance (Room 01)",
                    text_rgb=(148, 244, 255),
                    bg_rgb=(18, 38, 52),
                )
            near_door = tomb_active_world.find_nearby_door(px, pz)
            if near_door is not None:
                direction, target_id = near_door
                if target_id == OVERWORLD_EXIT_ID:
                    exit_dest = DUNGEON_EXIT_BIOME_LABELS.get(active_dungeon_theme, "Red-Rock Mesa")
                    return ContextualInteraction(
                        kind="tomb_exit",
                        label=f"[F] Exit to {exit_dest}",
                        text_rgb=(255, 224, 134),
                        bg_rgb=(48, 32, 18),
                    )
                if (
                    tomb_dungeon is not None
                    and tomb_dungeon.is_door_blocked(tomb_active_world.spec.room_id, direction)
                ):
                    return ContextualInteraction(
                        kind="tomb_door_blocked",
                        label=f"{DIR_LABELS[direction]} Door -> Sealed",
                        text_rgb=(196, 204, 218),
                        bg_rgb=(44, 48, 56),
                        target=(direction, target_id),
                    )
                tgt = tomb_dungeon.get_room(target_id) if tomb_dungeon is not None else None
                dest_lbl = f"Room {target_id + 1:02d}" if (tgt is not None and tgt.visited) else "Unexplored"
                return ContextualInteraction(
                    kind="tomb_door",
                    label=f"[F] {DIR_LABELS[direction]} Door -> {dest_lbl}",
                    text_rgb=(166, 242, 224),
                    bg_rgb=(24, 38, 36),
                    target=(direction, target_id),
                )
            tomb_monsters = (
                active_monsters
                if active_monsters is not None
                else getattr(getattr(tomb_active_world, "spec", None), "monsters", None)
            )
            lc_ix = _resolve_locked_chest_interaction(px, pz, tomb_monsters, active_mercenary)
            if lc_ix is not None:
                return lc_ix
            find_ix = getattr(tomb_active_world, "find_nearby_interactive", None)
            near_room_ix = find_ix(px, pz) if callable(find_ix) else None
            if near_room_ix is not None:
                return ContextualInteraction(
                    kind="tomb_interactive",
                    label=f"[F] {near_room_ix.label}",
                    text_rgb=(176, 242, 255),
                    bg_rgb=(24, 36, 46),
                    target=near_room_ix,
                )
        if include_professions and find_nearby_deposit(px, pz, active_deposits, include_depleted=True) is not None:
            return ContextualInteraction(
                kind="mine",
                label="[F] Mine Ore Deposit",
                text_rgb=(244, 218, 136),
                bg_rgb=(44, 34, 22),
                show_hint=False,
            )
        return None

    if zone == "tavern" and tavern_data is not None:
        if tavern_data.is_near_exit(px, py, pz):
            return ContextualInteraction("tavern_exit", "[F] Exit to Emerald Valley", (255, 224, 134), (48, 32, 18))
        near_door = tavern_data.find_nearby_door(px, py, pz)
        if near_door is not None:
            if near_door.is_locked and not near_door.is_open:
                lbl = f"[F] Try {near_door.label} Door (Locked)"
                tc, bc = (246, 178, 128), (52, 28, 22)
            else:
                verb = "Close" if near_door.is_open else "Open"
                tag = (
                    " (Yours)"
                    if near_door.room_number in (tavern_data.owned_room_number, tavern_data.rented_room_number)
                    else ""
                )
                lbl = f"[F] {verb} {near_door.label}{tag} Door"
                tc, bc = (246, 214, 138), (46, 30, 20)
            return ContextualInteraction("tavern_door", lbl, tc, bc, target=near_door)
        near_win = tavern_data.find_nearby_window(px, py, pz, radius=2.05)
        if near_win is not None:
            verb = "Draw" if near_win.curtain_open else "Open"
            return ContextualInteraction(
                "tavern_window",
                f"[F] {verb} Curtains (Room {near_win.room_number})",
                (196, 232, 255),
                (28, 38, 52),
                target=near_win,
            )
        near_bed = tavern_data.find_nearby_bed(px, py, pz)
        if near_bed is not None:
            return ContextualInteraction(
                "tavern_bed",
                f"[F] Rest in Bed (Room {near_bed.room_number})",
                (168, 228, 255),
                (24, 38, 52),
                target=near_bed,
            )
        near_chest = tavern_data.find_nearby_chest(px, py, pz)
        if near_chest is not None:
            if near_chest.room_number == tavern_data.owned_room_number:
                lbl = f"[F] Open Personal Stash (Room {near_chest.room_number})"
                tc, bc = (255, 224, 134), (52, 36, 18)
            else:
                lbl = f"[F] Inspect Chest (Room {near_chest.room_number})"
                tc, bc = (224, 212, 186), (42, 32, 24)
            return ContextualInteraction("tavern_chest", lbl, tc, bc, target=near_chest)
        near_npc = tavern_data.find_nearby_npc(px, py, pz)
        if near_npc is not None:
            bc = (48, 30, 18) if near_npc.role == "innkeeper" else (42, 28, 18)
            return ContextualInteraction("tavern_npc", f"[F] Talk to {near_npc.name}", (255, 234, 166), bc, target=near_npc)
        if tavern_data.is_near_notice_board(px, py, pz):
            return ContextualInteraction("tavern_notice_board", "[F] Read Tavern Notice Board", (255, 224, 134), (48, 32, 18))
        if tavern_data.is_near_dice_table(px, py, pz):
            opp = tavern_data.pick_dice_opponent(px, pz)
            return ContextualInteraction("tavern_dice", f"[F] Play Tavern Dice vs {opp.name}", (166, 244, 184), (24, 46, 30))
        if tavern_data.is_near_darts_lane(px, py, pz):
            return ContextualInteraction(
                "tavern_darts",
                "[F] Play Tavern Darts (Under-Stairs Corridor)",
                (255, 214, 134),
                (48, 28, 22),
            )
        return None

    if zone == "library" and library_data is not None:
        if library_data.is_near_exit(px, pz):
            return ContextualInteraction("library_exit", "[F] Exit to Crownwatch Village", (255, 224, 134), (48, 32, 18))
        if library_data.is_near_chronicle_lectern(px, pz):
            return ContextualInteraction("library_chronicle", "[F] Read World History Chronicle", (255, 232, 152), (46, 30, 22))
        near_lib_npc = library_data.find_nearby_npc(px, pz)
        if near_lib_npc is not None:
            return ContextualInteraction(
                "library_npc",
                f"[F] Talk to {near_lib_npc.name}",
                (214, 232, 255),
                (32, 36, 56),
                target=near_lib_npc,
            )
        return None

    if zone == "auction_hall" and auction_hall_data is not None:
        if auction_hall_data.is_near_exit(px, pz):
            return ContextualInteraction("auction_hall_exit", "[F] Exit to Crownwatch Village", (255, 224, 134), (48, 32, 18))
        if auction_hall_data.is_near_board(px, pz):
            return ContextualInteraction("auction_hall_board", "[F] Browse the Lot Board", (255, 232, 160), (44, 40, 70))
        near_npc = auction_hall_data.find_nearby_npc(px, pz)
        if near_npc is not None:
            auctioneer = getattr(near_npc, "role", "") == "auctioneer"
            return ContextualInteraction(
                "auction_hall_npc",
                f"[F] Talk to {near_npc.name}",
                (255, 232, 160) if auctioneer else (214, 232, 255),
                (44, 40, 70) if auctioneer else (32, 36, 56),
                target=near_npc,
            )
        return None

    if zone.startswith("shop_") and shop_hall_data is not None:
        is_bank = shop_hall_data.site.service == "bank"
        if shop_hall_data.is_near_exit(px, pz):
            place = "Bank" if is_bank else "Shop"
            return ContextualInteraction("shop_hall_exit", f"[F] Leave the {place}", (255, 224, 134), (48, 32, 18))
        keeper = shop_hall_data.find_nearby_npc(px, pz)
        if keeper is not None and is_bank:
            return ContextualInteraction(
                "bank_teller", f"[F] Talk to {keeper.name}", (246, 216, 128), (26, 52, 44), target=keeper,
            )
        if keeper is not None:
            return ContextualInteraction(
                "shop_hall_npc", f"[F] Browse {keeper.name}'s Wares", (255, 224, 134), (56, 32, 24), target=keeper,
            )
        return None

    if zone == "temple" and temple_data is not None:
        if temple_data.is_near_exit(px, pz):
            return ContextualInteraction("temple_exit", "[F] Exit to Crownwatch Village", (255, 224, 134), (48, 32, 18))
        near_cleric = temple_data.find_nearby_npc(px, pz)
        if near_cleric is not None:
            return ContextualInteraction(
                "temple_cleric",
                f"[F] Talk to {near_cleric.name}",
                (186, 226, 255),
                (28, 42, 74),
                target=near_cleric,
            )
        return None

    if zone == "fortress" and fortress_data is not None:
        if fortress_data.is_near_exit(px, pz):
            return ContextualInteraction("fortress_exit", "[F] Exit to Dark Forest", (255, 224, 134), (48, 32, 18))
        if fortress_data.is_near_chest(px, pz):
            if fortress_data.chest_looted:
                return ContextualInteraction("fortress_chest", "Forestmen Chest (Empty)", (186, 186, 178), (38, 34, 28))
            return ContextualInteraction("fortress_chest", "[F] Open Forestmen Treasure Chest", (255, 226, 124), (56, 40, 20))
        if getattr(fortress_data, "fence_open", False) and fortress_data.is_near_fence(px, pz):
            return ContextualInteraction("fortress_fence", "[F] Approach the Hooded Thieves", (222, 214, 164), (34, 30, 22))
        if fortress_data.is_near_notes_board(px, pz):
            return ContextualInteraction("fortress_notes", "[F] Read Explorer Notes", (214, 242, 198), (30, 48, 30))
        return None

    if zone == "bell_shrine" and bell_shrine_data is not None:
        if bell_shrine_data.is_near_exit(px, pz):
            return ContextualInteraction("bell_shrine_exit", "[F] Exit to Lantern Fen", (255, 224, 134), (48, 32, 18))
        if bell_shrine_data.is_near_fane_entrance(px, pz):
            return ContextualInteraction("enter_dungeon", "[F] Enter Desecrated Fane", (196, 152, 255), (28, 18, 46), target="desecrated_fane")
        if bell_shrine_data.is_near_bell_rope(px, pz):
            if getattr(bell_shrine_data, "level", "upper") == "lower":
                return ContextualInteraction(
                    "bell_shrine_ring",
                    "[F] Pull Counterweight Chain (Ascend to Belfry)",
                    (174, 244, 232),
                    (20, 44, 46),
                )
            return ContextualInteraction("bell_shrine_ring", "[F] Pull the Sunken Bell Rope", (174, 244, 232), (24, 48, 48))
        return None

    if zone == "castle" and castle_data is not None:
        if castle_data.is_near_exit(px, pz):
            return ContextualInteraction("castle_exit", "[F] Exit to Crownwatch Village", (255, 224, 134), (48, 32, 18))
        tap = castle_data.find_nearby_tap(px, pz)
        if tap is not None:
            return ContextualInteraction(
                "castle_drink",
                f"[F] Order a {tap.name} ({tap.price_copper}c)",
                (255, 226, 150),
                (56, 34, 18),
                target=tap,
            )
        near_castle_npc = castle_data.find_nearby_npc(px, pz, py)
        if near_castle_npc is not None:
            if near_castle_npc.shop_id:
                lbl, tc, bc = (
                    f"[F] Talk to {near_castle_npc.name}",
                    (255, 224, 134),
                    (56, 32, 24),
                )
            else:
                lbl, tc, bc = (
                    f"[F] Talk to {near_castle_npc.name}",
                    (214, 228, 255),
                    (34, 40, 62),
                )
            return ContextualInteraction("castle_npc", lbl, tc, bc, target=near_castle_npc)
        if castle_data.is_near_sealed_door(px, pz):
            return ContextualInteraction(
                "enter_dungeon",
                "[F] Enter the Crownwatch Catacombs",
                (206, 176, 255),
                (32, 20, 52),
                target="crownwatch_catacombs",
            )
        if castle_data.is_near_garden_door(px, pz):
            return ContextualInteraction("castle_garden_out", "[F] Step out into the Royal Garden", (206, 246, 190), (34, 54, 30))
        if castle_data.is_near_terrace_door(px, pz):
            return ContextualInteraction("castle_terrace_out", "[F] Step out onto the Terrace", (255, 226, 150), (56, 34, 18))
        if castle_data.is_near_throne(px, pz):
            return ContextualInteraction("castle_throne", "[F] Address the Throne", (255, 224, 134), (48, 32, 18))
        return None

    if zone == "cinder_city" and cinder_city_data is not None:
        if cinder_city_data.is_near_exit(px, pz):
            return ContextualInteraction(
                "cinder_city_exit",
                "[F] Step into Return Ritual (Cinderstead Outskirts)",
                (146, 255, 146),
                (22, 48, 28),
            )
        if hasattr(cinder_city_data, "is_near_south_gate") and cinder_city_data.is_near_south_gate(px, pz):
            verb = "Close" if cinder_city_data.south_gate_open else "Open"
            return ContextualInteraction(
                "cinder_city_gate",
                f"[F] {verb} the Quarantine Gate",
                (206, 224, 212),
                (28, 38, 34),
            )
        if cinder_city_data.is_near_gideon(px, pz):
            return ContextualInteraction("cinder_gideon", "[F] Talk to wyrd_gideon", (186, 244, 168), (30, 42, 30))
        locked = _resolve_locked_chest_interaction(px, pz, active_monsters, active_mercenary)
        if locked is not None:
            return locked
        if cinder_city_data.is_near_bell(px, pz):
            label = {
                "broken": "[F] Mend the Cracked Bell (3 Raw Wyrdstone, 25 silver)",
                "ready": "[F] Ring the City Bell",
            }.get(cinder_city_data.bell_state, "The bell is still humming")
            return ContextualInteraction("cinder_bell", label, (246, 214, 138), (50, 38, 22))
        # Allow mining Wyrdstone ore veins inside Old Cinderstead
        if include_professions:
            for dep in getattr(cinder_city_data, "ore_deposits", ()):
                if not dep.is_depleted and math.hypot(px - dep.x, pz - dep.z) <= 2.7:
                    return ContextualInteraction(
                        "mine",
                        f"[F] Mine {dep.label}",
                        (184, 248, 174),
                        (24, 46, 28),
                        target=dep,
                    )
        return None

    on_terrace = getattr(world_data, "on_castle_terrace", None)
    if on_terrace is not None and on_terrace(px, pz, py):    # nothing on the ground below is within reach from up here
        if world_data.is_near_terrace_door(px, pz):
            return ContextualInteraction("castle_terrace_in", "[F] Go back into The Crown & Tankard", (255, 226, 150), (56, 34, 18))
        return None

    # Overworld stationary Townsfolk / Faire Merchants
    find_ow_npc = getattr(world_data, "find_nearby_overworld_npc", None)
    if find_ow_npc is not None:
        near_ow_npc = find_ow_npc(px, pz)
        if near_ow_npc is not None:
            if getattr(near_ow_npc, "shop_id", ""):
                lbl = f"[F] Talk to {near_ow_npc.name}"
                tc, bc = (255, 224, 134), (56, 32, 24)
            else:
                lbl = f"[F] Talk to {near_ow_npc.name}"
                tc, bc = (232, 240, 255), (34, 42, 58)
            return ContextualInteraction("overworld_npc", lbl, tc, bc, target=near_ow_npc)

    near_cots = getattr(world_data, "is_near_cinder_infirmary", None)
    if near_cots is not None and near_cots(px, pz):
        return ContextualInteraction("cinder_infirmary", "[F] Rest at the Camp Infirmary", (196, 244, 214), (28, 48, 38))

    near_gate = getattr(world_data, "is_near_cemetery_gate", None)
    if near_gate is not None and near_gate(px, pz):
        verb = "Close" if world_data.cemetery_gate_open else "Open"
        return ContextualInteraction("cemetery_gate", f"[F] {verb} the Cemetery Gate", (206, 214, 222), (36, 30, 46))

    # Specialty shop doors (Crownwatch tailor/tanner/bank, taiga lodge, Deepforge)
    shop_at = getattr(world_data, "shop_site_at", None)
    if shop_at is not None:
        site = shop_at(px, pz)
        if site is not None:
            return ContextualInteraction("enter_zone", f"[F] Enter {site.name}", (255, 232, 170), (48, 34, 24), target=site.zone_id)

    if hasattr(world_data, "is_near_garden_postern") and world_data.is_near_garden_postern(px, pz):
        return ContextualInteraction("castle_garden_in", "[F] Go back into Crownwatch Castle", (198, 224, 255), (34, 42, 78))

    # Overworld entrances (buildings & dungeons)
    overworld_entrances = (
        ("is_near_tavern_entrance", "enter_zone", "tavern", "[F] Enter The Pinecrest Inn", (255, 222, 138), (52, 34, 20)),
        ("is_near_library_entrance", "enter_zone", "library", "[F] Enter Crownwatch Library", (184, 220, 255), (28, 36, 56)),
        ("is_near_auction_house_entrance", "enter_zone", "auction_hall", "[F] Enter the Auction House", (255, 232, 160), (44, 40, 70)),
        ("is_near_temple_entrance", "enter_zone", "temple", "[F] Enter Crownwatch Temple", (186, 228, 255), (26, 44, 78)),
        ("is_near_castle_entrance", "enter_zone", "castle", "[F] Enter Crownwatch Castle", (198, 224, 255), (34, 42, 78)),
        ("is_near_cinder_ritual", "enter_zone", "cinder_city", "[F] Step into Malachi & Silas's Ritual (Old Cinderstead)", (146, 255, 146), (22, 48, 28)),
        ("is_near_fortress_entrance", "enter_zone", "fortress", "[F] Enter Hollow Tree Fortress", (198, 246, 182), (30, 52, 28)),
        ("is_near_bell_shrine_entrance", "enter_zone", "bell_shrine", "[F] Enter Sunken Bell-Shrine", (166, 242, 226), (22, 46, 46)),
        ("is_near_tomb_entrance", "enter_dungeon", "sun_tomb", "[F] Enter Sunken Sun Tomb", (255, 224, 134), (52, 34, 18)),
        ("is_near_caverns_entrance", "enter_dungeon", "echoing_caverns", "[F] Enter Echoing Caverns", (142, 232, 255), (20, 34, 52)),
        ("is_near_ossuary_entrance", "enter_dungeon", "the_ossuary", "[F] Enter The Ossuary", (255, 212, 132), (48, 34, 22)),
        ("is_near_keep_entrance", "enter_dungeon", "shattered_keep", "[F] Enter Shattered Keep", (246, 178, 128), (48, 28, 24)),
        ("is_near_grotto_entrance", "enter_dungeon", "smugglers_grotto", "[F] Enter Smuggler's Grotto", (128, 238, 224), (20, 42, 46)),
        ("is_near_astral_portal", "enter_dungeon", "astral_realm", "[F] Enter Astral Realm Portal", (142, 234, 255), (20, 26, 48)),
        ("is_near_chapel_entrance", "enter_dungeon", "forsaken_chapel", "[F] Enter Forsaken Chapel", (204, 198, 248), (30, 26, 48)),
        ("is_near_valor_entrance", "enter_dungeon", "valor", "[F] Enter Valor", (255, 228, 148), (52, 42, 22)),
    )
    for check_fn_name, kind, target_id, label, text_rgb, bg_rgb in overworld_entrances:
        check_fn = getattr(world_data, check_fn_name, None)
        if check_fn is not None and check_fn(px, pz):
            return ContextualInteraction(kind=kind, label=label, text_rgb=text_rgb, bg_rgb=bg_rgb, target=target_id)

    near_plot_gate = getattr(world_data, "is_near_garden_gate", None)
    if near_plot_gate is not None and near_plot_gate(px, pz):
        verb = "Close" if world_data.garden_gate_open else "Open"
        return ContextualInteraction("garden_gate", f"[F] {verb} the Garden Gate", (240, 220, 170), (52, 38, 24))

    if garden is not None:
        bed_idx = garden.nearest_bed(px, pz)
        if bed_idx is not None:
            bed = garden.beds[bed_idx]
            stage = bed.stage(now_hours)
            if not garden.unlocked:
                label = "Herb Bed (ask Bramwell)"
            elif stage == 0:
                label = "[F] Plant Herb"
            elif stage == 3:
                label = "[F] Harvest"
            elif not bed.watered_today(now_hours):
                label = "[F] Water Herb Bed"
            else:
                label = "[F] Inspect Bed"
            return ContextualInteraction("garden", label, (156, 242, 168), (24, 46, 30), target=bed_idx)
        if hasattr(garden, "near_compost") and garden.near_compost(px, pz):
            c_lbl = f"[F] Compost Bin ({garden.compost_charges}/5)" if garden.unlocked else "Compost Bin (ask Bramwell)"
            return ContextualInteraction("compost_bin", c_lbl, (186, 224, 144), (36, 48, 24))

    if pond is not None and pond.near(px, pz):
        show_hint = True
        if not pond.unlocked:
            label = "Fish Pond (ask Bramwell)"
        elif pond.ripe(now_hours):
            label, show_hint = "[F] Fish the Pond", False
        elif pond.empty:
            label = "[F] Stock the Pond"
        elif hasattr(pond, "can_feed") and pond.can_feed(now_hours):
            label = "[F] Feed the Pond"
        else:
            label = "[F] Check the Pond"
        return ContextualInteraction("pond", label, (158, 228, 255), (20, 40, 56), show_hint=show_hint)

    if mailbox is not None:
        mb_site = nearest_mailbox(px, pz)
        if mb_site is not None:
            unread = int(getattr(mailbox, "unread_count", 0))
            tag = f" ({unread} new!)" if unread > 0 else ""
            return ContextualInteraction("mailbox", f"[F] {mb_site.name}{tag}", (255, 228, 152), (42, 52, 76), target=mb_site.box_id)

    if daily_forage is not None and calendar_day_stamp >= 0:
        spot = daily_forage.nearest_spot(px, pz, calendar_day_stamp, rain_soak=rain_soak, tide_level=tide_level)
        if spot is not None:
            return ContextualInteraction("daily_forage", f"[F] Search {spot.label}", (186, 246, 206), (24, 48, 38), target=spot)

    if inn_stations is not None and getattr(inn_stations, "unlocked", None):
        near_sid = nearest_unlocked_station(px, pz, inn_stations.unlocked)
        if near_sid is not None and near_sid in STATION_BY_ID:
            spec = STATION_BY_ID[near_sid]
            return ContextualInteraction("inn_station", f"[F] Inspect {spec.name}", (255, 222, 148), (52, 34, 22), target=near_sid)

    if frontier_outposts is not None and hasattr(frontier_outposts, "state_for"):
        near_outpost = nearest_outpost_site(px, pz)
        # A raid on the player's own fort can be commanded from anywhere on its grounds, not only the charter post.
        raided = near_outpost or nearest_outpost_site(px, pz, RAID_COMMAND_REACH)
        if raided is not None and frontier_outposts.can_command(raided.site_id):
            return ContextualInteraction(
                "frontier_outpost",
                f"[F] Take Command of {raided.name} (Raid!)",
                (255, 204, 108),
                (62, 34, 20),
                target=raided.site_id,
            )
        if near_outpost is not None:
            ost = frontier_outposts.state_for(near_outpost.site_id)
            if getattr(ost, "skirmish", None) is not None:
                return ContextualInteraction(
                    "frontier_outpost",
                    f"[F] Inspect {near_outpost.name} (Skirmish Underway!)",
                    (255, 204, 108),
                    (62, 34, 20),
                    target=near_outpost.site_id,
                )
            if ost.stage in HOSTILE_OUTPOST_STAGES:
                if hasattr(frontier_outposts, "can_sabotage") and frontier_outposts.can_sabotage(near_outpost.site_id):
                    tgt_lbl = "Shaman Altar" if getattr(ost, "tier", 1) >= 4 else "Beast Pen"
                    return ContextualInteraction(
                        "frontier_outpost",
                        f"[F] Sabotage {near_outpost.name} {tgt_lbl} (T{getattr(ost, 'tier', 1)})",
                        (255, 168, 128),
                        (62, 26, 22),
                        target=near_outpost.site_id,
                    )
                if hasattr(frontier_outposts, "can_wreck") and frontier_outposts.can_wreck(near_outpost.site_id):
                    return ContextualInteraction(
                        "frontier_outpost",
                        f"[F] Wreck the Building Site at {near_outpost.name}",
                        (255, 168, 128),
                        (62, 26, 22),
                        target=near_outpost.site_id,
                    )
                return ContextualInteraction(
                    "frontier_outpost",
                    f"[F] Inspect {near_outpost.name} T{getattr(ost, 'tier', 1)} (Defeat Raiders to Reclaim)",
                    (255, 168, 152),
                    (56, 24, 24),
                    target=near_outpost.site_id,
                )
            # Friendly fort: [F] opens the Fort Command window (charter, treasury, garrison, bolster, hearth).
            hold = getattr(frontier_outposts, "holdings", None)
            owned = bool(hold is not None and hold.is_chartered(near_outpost.site_id))
            tier_i = getattr(ost, "tier", 1)
            own_tag = " · Your Charter" if owned else ""
            if ost.stage == "thriving_post" and frontier_outposts.can_claim_rest(near_outpost.site_id, calendar_day_stamp):
                return ContextualInteraction(
                    "frontier_outpost",
                    f"[F] {near_outpost.name} Command (Warm Up at Hearth){own_tag}",
                    (176, 244, 188),
                    (24, 48, 30),
                    target=near_outpost.site_id,
                )
            if frontier_outposts.can_bolster(near_outpost.site_id):
                nxt_lbl = f" -> T{tier_i + 1}" if tier_i < 5 else ""
                return ContextualInteraction(
                    "frontier_outpost",
                    f"[F] {near_outpost.name} Command (Bolster T{tier_i}{nxt_lbl}){own_tag}",
                    (255, 226, 144),
                    (50, 36, 20),
                    target=near_outpost.site_id,
                )
            return ContextualInteraction(
                "frontier_outpost",
                f"[F] {near_outpost.name} Command (T{tier_i}){own_tag}",
                (224, 228, 240),
                (32, 38, 50),
                target=near_outpost.site_id,
            )

        if hasattr(frontier_outposts, "host") and frontier_outposts.host.invasion.held and near_beachhead_banner(px, pz):
            iv = frontier_outposts.host.invasion
            if iv.can_command():
                return ContextualInteraction("beachhead", f"[F] Command the Defence of {BEACHHEAD.name}", (255, 168, 152), (56, 24, 24))
            return ContextualInteraction("beachhead", f"[F] {BEACHHEAD.name} Command (T{iv.tier})", (224, 228, 240), (32, 38, 50))
        hold = nearest_stronghold(px, pz)
        if hold is not None and hasattr(frontier_outposts, "host"):
            forts = frontier_outposts.host.strongholds
            verb = f"Raze {hold.site.name}" if forts.can_raze(hold.sid) else (
                f"Sabotage the {hold.target} of {hold.site.name}" if forts.can_sabotage(hold.sid) else f"Inspect {hold.site.name}")
            return ContextualInteraction("host_stronghold", f"[F] {verb}", (255, 168, 128), (62, 26, 22), target=hold.sid)

    find_cf = getattr(world_data, "find_nearby_campfire", None)
    if find_cf is not None:
        near_cf = find_cf(px, pz)
        if near_cf is not None:
            return ContextualInteraction("campfire", "[F] Use Campfire", (255, 200, 118), (54, 30, 18), target=near_cf)

    ow_monsters = active_monsters if active_monsters is not None else getattr(world_data, "monsters", None)
    ow_lc_ix = _resolve_locked_chest_interaction(px, pz, ow_monsters, active_mercenary)
    if ow_lc_ix is not None:
        return ow_lc_ix

    if include_professions:
        if find_nearby_deposit(px, pz, world_data.ore_deposits, include_depleted=True) is not None:
            return ContextualInteraction("mine", "[F] Mine Ore Deposit", (244, 218, 136), (44, 34, 22), show_hint=False)
        if find_nearby_herb(px, pz, world_data.herb_nodes, include_depleted=False) is not None:
            return ContextualInteraction("herb", "[F] Gather Wild Herb", (156, 242, 168), (24, 46, 30), show_hint=False)
        if find_cast_target(px, pz, facing_deg, world_data) is not None:
            return ContextualInteraction("fish", "[F] Cast Fishing Line", (158, 228, 255), (20, 40, 56), show_hint=False)

    return None
