"""Engine-agnostic two-story Alpine Tavern ('The Pinecrest Inn') interior model.

Conceptually distinct from the roguelike tombs: this is a peaceful, cozy two-story
traveler's inn with:
  - Ground floor: spacious communal dining & drinking hall, tavern bar with innkeeper,
    roaring stone hearth, tables/benches, staircase, and 2-6 patrons at all times.
  - Second floor: 6 individual traveler guest rooms off a central upper hallway, each
    with an interactive hinged door that can be opened and closed, a bed, and a chest.
    Some rooms are occupied by resting travelers and some are vacant.
  - Rich tavern-specific NPC dialogue for the innkeeper, common-room patrons, and
    upstairs room guests.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from assets.monsters import Sara
from core.dialogue_grammar import build_emergence_context, generate_dialogue, is_economy_dialogue
from core.economy import ROOM_BUY_PERMANENT_COPPER, ROOM_RENT_NIGHT_COPPER  # noqa: F401  (re-exported)


TAVERN_NAME = "The Pinecrest Inn"

# Lodging economy & dynamic vacancy settings
NO_VACANCY_CHANCE: float = 0.15            # 15% chance all rooms are booked when entering/refreshing
NO_VACANCY_MIN_HOURS: float = 6.0          # clears in 6-18 in-game hours
NO_VACANCY_MAX_HOURS: float = 18.0
ROOM_RENT_DURATION_HOURS: float = 24.0     # rented rooms last 24 continuous in-game hours

# Spacious interior dimensions (larger inside than the 7.8x5.8 exterior)
TAVERN_HALF_X = 12.0
TAVERN_HALF_Z = 9.5
FLOOR1_Y = 0.0
FLOOR2_Y = 8.0  # raised from 4.2 for the isometric-only camera
CEIL_Y = 16.0  # raised from 8.4 (both storeys) for the isometric-only camera

# Barstools in front of the East bar counter (shared by data, scene, and seated bar visuals)
BAR_STOOL_X = 6.25
BAR_STOOL_ZS: tuple[float, ...] = (-3.2, -1.6, 0.0, 1.6, 3.2)

# Staircase along West wall connecting Floor 1 (y=0.0) to Floor 2 (y=4.2)
STAIR_X_MIN = -11.75
STAIR_X_MAX = -9.15
STAIR_Z_BOTTOM = -2.2
STAIR_Z_TOP = 6.2

# Front entry/exit door centered on South wall (Ground floor)
TAVERN_ENTRY_SPAWN = (0.0, -7.4, 0.0)  # (x, z, facing_deg facing North into hall)
TAVERN_EXIT_POS = (0.0, -9.0)


@dataclass(frozen=True)
class BoxCollider:
    min_x: float
    max_x: float
    min_z: float
    max_z: float


@dataclass
class TavernDoor:
    door_id: str
    room_number: int
    x: float
    z: float
    width: float
    facing: str  # "S" (opens north into north-row room) | "N" (opens south into south-row room)
    is_open: bool = False
    open_progress: float = 0.0  # 0.0 = closed, 1.0 = fully swung open (animated in TavernScene)
    is_locked: bool = False

    @property
    def label(self) -> str:
        return f"Room {self.room_number}"

    def closed_collider(self) -> BoxCollider:
        hw = self.width * 0.5 + 0.05
        return BoxCollider(self.x - hw, self.x + hw, self.z - 0.22, self.z + 0.22)


@dataclass
class TavernWindow:
    """Interactive upstairs exterior window with simulated vista & adjustable cloth curtains."""

    room_number: int
    x: float
    z: float
    facing: str  # "S" (mounted on North outer wall, facing inward South) | "N" (South wall, facing North)
    curtain_rgb: tuple[int, int, int]
    curtain_open: bool = True
    curtain_progress: float = 1.0  # 1.0 = fully open (parted), 0.0 = fully drawn closed


@dataclass
class GuestRoomSpec:
    room_number: int
    min_x: float
    max_x: float
    min_z: float
    max_z: float
    door_x: float
    door_z: float
    door_facing: str  # "S" for north row, "N" for south row
    occupied: bool
    quilt_rgb: tuple[int, int, int]
    bed_pos: tuple[float, float]
    chest_pos: tuple[float, float]
    nightstand_pos: tuple[float, float]
    guest_present: bool = True


@dataclass
class TavernNPC:
    npc_id: str
    name: str
    title: str
    role: str  # "innkeeper" | "patron" | "guest"
    floor: int  # 1 or 2
    x: float
    y: float
    z: float
    facing_deg: float
    cloak_rgb: tuple[int, int, int]
    scarf_rgb: tuple[int, int, int]
    hat_rgb: tuple[int, int, int]
    skin_rgb: tuple[int, int, int]
    dialogue_lines: tuple[str, ...]
    gender: str = "male"  # "male" | "female"
    hair_rgb: tuple[int, int, int] = (78, 54, 38)
    grammar_key: str = ""
    room_number: int | None = None
    waypoints: tuple[tuple[float, float], ...] = ()
    weapon_drawn: bool = False
    eye_rgb: tuple[int, int, int] | None = None
    # Dynamic animation & chat state
    home_x: float = 0.0
    home_z: float = 0.0
    wp_idx: int = 0
    pause_timer: float = 2.0
    walk_phase: float = 0.0
    speed_ratio: float = 0.0
    chat_text: str = ""
    chat_until: float = 0.0
    last_line_is_economy: bool = False
    next_chatter_at: float = 4.0
    interact_held: bool = False
    interact_hold_until: float = 0.0
    _line_idx: int = 0
    _recent_lines: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.home_x = self.x
        self.home_z = self.z

    def next_line(
        self,
        rng: random.Random | None = None,
        context: dict[str, str] | None = None,
        reactive_templates: list[str] | None = None,
    ) -> str:
        if self.grammar_key:
            extras = list(self.dialogue_lines[:2])
            if reactive_templates:
                extras.extend(reactive_templates)
            line = generate_dialogue(
                self.grammar_key,
                rng=rng,
                context=context,
                recent=self._recent_lines,
                extra_templates=extras,
            )
            self._recent_lines.append(line)
            if len(self._recent_lines) > 8:
                self._recent_lines.pop(0)
            return line
        if not self.dialogue_lines:
            return "Warm fire tonight, eh?"
        line = self.dialogue_lines[self._line_idx % len(self.dialogue_lines)]
        self._line_idx += 1
        return line


# ---------------------------------------------------------------------------
# Brand-new Tavern Dialogue Pools (Innkeeper, Common-Hall Patrons, Room Guests)
# ---------------------------------------------------------------------------

INNKEEPER_LINES: tuple[str, ...] = (
    "Welcome to The Pinecrest Inn! Pull up a stool by the hearth.",
    "Hot venison stew and pine-spiced cider on tap tonight!",
    "We've got a few vacant rooms upstairs if you need to rest your boots.",
    "Careful knocking on the closed doors upstairs—some travelers turn in early.",
    "Folks come down from the Alpine Peaks just for a warm mug and a dry bed.",
    "Heard rumors of Ogres guarding a ruined castle out in the Petrified Badlands.",
    "Leave your pack by the fire, friend—no monsters ever cross this threshold.",
)

PATRON_ARCHETYPES: tuple[dict, ...] = (
    {
        "npc_id": "tavern_patron_maren",
        "name": "Maren",
        "title": "Trail Scout",
        "grammar_key": "tavern_scout",
        "gender": "female",
        "hair_rgb": (136, 76, 46),
        "cloak_rgb": (74, 134, 96),
        "scarf_rgb": (232, 186, 82),
        "hat_rgb": (96, 68, 44),
        "skin_rgb": (240, 202, 168),
        "lines": (
            "Hiked all the way from Red-Rock Mesa—this hearth feels like heaven.",
            "Saw two huge Ogres standing guard outside the Shattered Keep!",
            "The bridge over Emerald Valley creek is still my favorite view.",
            "Bramwell's pine cider warms you right down to your boots.",
        ),
    },
    {
        "npc_id": "tavern_patron_doran",
        "name": "Doran",
        "title": "Dwarven Tinker",
        "grammar_key": "tavern_tinker",
        "cloak_rgb": (132, 92, 66),
        "scarf_rgb": (214, 96, 62),
        "hat_rgb": (82, 88, 102),
        "skin_rgb": (236, 194, 160),
        "lines": (
            "Traded forty copper for a whole wheel of valley cheese earlier!",
            "If you head into the Echoing Caverns, bring a sharp blade and a lantern.",
            "Solid timber work in this inn—bet a dwarf helped lay these beams.",
            "One more mug and I'm heading back to Ironpeak Minehead.",
        ),
    },
    {
        "npc_id": "tavern_patron_lyra",
        "name": "Lyra",
        "title": "Wandering Bard",
        "grammar_key": "tavern_bard",
        "gender": "female",
        "hair_rgb": (176, 86, 52),
        "cloak_rgb": (148, 76, 168),
        "scarf_rgb": (246, 214, 118),
        "hat_rgb": (118, 56, 136),
        "skin_rgb": (244, 210, 178),
        "lines": (
            "I'm composing a ballad about the glowing spores in Mushroom Hollow!",
            "Have you ever seen the Coral Cove lighthouse at sunset? Pure magic.",
            "Every traveler who walks through that door brings a new verse.",
            "Keep your ears open—sometimes the regulars sing after midnight.",
        ),
    },
    {
        "npc_id": "tavern_patron_tomas",
        "name": "Tomas",
        "title": "River Angler",
        "grammar_key": "tavern_angler",
        "cloak_rgb": (64, 128, 168),
        "scarf_rgb": (238, 134, 72),
        "hat_rgb": (146, 106, 64),
        "skin_rgb": (232, 190, 154),
        "lines": (
            "Swear I hooked an Aurora Sturgeon twice the size of my oar!",
            "Nothing beats drying your waders by a real stone fireplace.",
            "The trout in Emerald Valley bite best right around golden dawn.",
            "Got a pocket full of copper from clearing crabs off the cove.",
        ),
    },
    {
        "npc_id": "tavern_patron_sable",
        "name": "Sable",
        "title": "Herb Forager",
        "grammar_key": "tavern_forager",
        "gender": "female",
        "hair_rgb": (48, 42, 54),
        "cloak_rgb": (96, 148, 78),
        "scarf_rgb": (218, 124, 148),
        "hat_rgb": (88, 62, 42),
        "skin_rgb": (214, 168, 132),
        "lines": (
            "Found fresh wild herbs along the valley ridge before the chill set in.",
            "Bramwell buys my dried mint and sage for his evening tea.",
            "Lantern Fen is eerie after dark, but the bog flora is unmatched.",
            "A quiet tavern corner is the best place to sort a full satchel.",
        ),
    },
)

GUEST_ARCHETYPES: tuple[dict, ...] = (
    {
        "npc_id": "tavern_guest_orrin",
        "name": "Orrin",
        "title": "Caravan Merchant",
        "cloak_rgb": (176, 118, 58),
        "scarf_rgb": (78, 152, 168),
        "hat_rgb": (108, 74, 46),
        "skin_rgb": (238, 198, 166),
        "lines": (
            "Oh! Thought you were the innkeeper bringing extra blankets!",
            "Don't mind the chest—just ledger books and a few spare copper coins.",
            "Best feather mattress north of the Golden Prairie, I'll tell you that.",
            "If you're looking for an empty room, check across the hall!",
        ),
    },
    {
        "npc_id": "tavern_guest_vesper",
        "name": "Vesper",
        "title": "Scholar",
        "cloak_rgb": (76, 92, 156),
        "scarf_rgb": (228, 196, 98),
        "hat_rgb": (58, 68, 118),
        "skin_rgb": (244, 212, 182),
        "lines": (
            "Come in, come in—just sketching maps of the old valley trails.",
            "I swear this inn is bigger on the inside than it looks from the road!",
            "The laughter from the common room drifts right up through the floorboards.",
            "Left my field notes safely locked in the chest by the bed.",
        ),
    },
    {
        "npc_id": "tavern_guest_finn",
        "name": "Finn",
        "title": "Mountain Guide",
        "cloak_rgb": (162, 68, 68),
        "scarf_rgb": (238, 232, 216),
        "hat_rgb": (92, 74, 58),
        "skin_rgb": (228, 186, 152),
        "lines": (
            "Hey there! Mind shutting the door behind you? Keeps the draft out.",
            "Heading up to Alpine Peaks at first light—needed a proper roof tonight.",
            "That roaring fire downstairs warms the whole second floor nicely.",
            "Bramwell always keeps these rooms spotless for weary travelers.",
        ),
    },
    {
        "npc_id": "tavern_guest_rowan",
        "name": "Rowan",
        "title": "Cartographer",
        "cloak_rgb": (68, 128, 118),
        "scarf_rgb": (236, 178, 76),
        "hat_rgb": (84, 62, 44),
        "skin_rgb": (236, 196, 162),
        "lines": (
            "Busy night at the inn! Lucky I grabbed a room before the rush.",
            "Charting the hidden trails between Lantern Fen and the Badlands.",
            "Please don't bump the inkwell—just finished drawing Coral Cove!",
            "Should be checking out by tomorrow afternoon if you need a room.",
        ),
    },
    {
        "npc_id": "tavern_guest_nadia",
        "name": "Nadia",
        "title": "Alchemist",
        "gender": "female",
        "hair_rgb": (64, 44, 78),
        "cloak_rgb": (118, 72, 146),
        "scarf_rgb": (124, 218, 186),
        "hat_rgb": (72, 48, 96),
        "skin_rgb": (218, 172, 138),
        "lines": (
            "Careful stepping in—I've got dried Mushroom Hollow spores airing out!",
            "Every room upstairs filled up fast tonight with travelers off the road.",
            "Bramwell's pine cider pairs surprisingly well with my herbal tonics.",
            "I'll be packing up my vials and heading out in a few hours.",
        ),
    },
    {
        "npc_id": "tavern_guest_gideon",
        "name": "Gideon",
        "title": "Relic Hunter",
        "cloak_rgb": (146, 112, 68),
        "scarf_rgb": (196, 74, 64),
        "hat_rgb": (98, 72, 46),
        "skin_rgb": (226, 182, 148),
        "lines": (
            "Just got back from the Sunken Sun Tomb—my boots are still full of sand!",
            "Full house upstairs tonight, eh? Good thing I arrived at dusk.",
            "Hands off the chest by the wall—just dusty maps and a bent compass.",
            "A good night's sleep here is worth every copper.",
        ),
    },
)

# Common-hall anchor spots for up to 5 patrons (distinct from bar, hearth, tables, and stairs)
_PATRON_SPOTS: tuple[tuple[float, float, float, tuple[tuple[float, float], ...]], ...] = (
    # Near SW dining table
    (-5.4, -2.5, 165.0, ((-5.4, -2.5), (-3.6, -2.5), (-5.4, -2.5))),
    # Leaning by the north end of the bar counter (near last barstool closest to notice board)
    (5.85, 3.7, 90.0, ((5.85, 3.7), (6.1, 4.25), (5.85, 3.7))),
    # Warming up near the North stone hearth
    (-0.8, 6.2, 15.0, ((-0.8, 6.2), (1.4, 6.0), (-0.8, 6.2))),
    # Near Center-East dining table
    (2.4, -1.5, -155.0, ((2.4, -1.5), (4.2, -2.8), (2.4, -1.5))),
    # Near Center-West dining table
    (-3.2, 4.0, -45.0, ((-3.2, 4.0), (-5.2, 3.2), (-3.2, 4.0))),
)


def _resolve_circle_box(x: float, z: float, radius: float, box: BoxCollider) -> tuple[float, float]:
    """Push circle `(x, z, radius)` smoothly out of axis-aligned `box`."""
    cx = max(box.min_x, min(x, box.max_x))
    cz = max(box.min_z, min(z, box.max_z))
    dx = x - cx
    dz = z - cz
    d2 = dx * dx + dz * dz
    if d2 >= radius * radius:
        return x, z
    if d2 > 1e-8:
        d = math.sqrt(d2)
        push = radius - d
        return x + (dx / d) * push, z + (dz / d) * push
    # Center is inside box: push out along nearest face
    left_pen = (x - box.min_x) + radius
    right_pen = (box.max_x - x) + radius
    bot_pen = (z - box.min_z) + radius
    top_pen = (box.max_z - z) + radius
    m = min(left_pen, right_pen, bot_pen, top_pen)
    if m == left_pen:
        return box.min_x - radius, z
    if m == right_pen:
        return box.max_x + radius, z
    if m == bot_pen:
        return x, box.min_z - radius
    return x, box.max_z + radius


def _wrap_deg(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


_DRAWN_WEAPON_REACTIONS: tuple[str, ...] = (
    "Easy with that steel by the hearth, traveler—no monsters ever cross this threshold!",
    "Mind sheathing that blade? Folks are just trying to enjoy their stew and ale.",
    "You can put the sword away, friend—The Pinecrest Inn is safe ground.",
    "Careful waving bare steel indoors! Tap [Z] to sheath it before someone spills their cider.",
    "Whoa now—keep that blade sheathed inside the inn, eh? We save the fighting for the wilds.",
)


class TavernWorldData:
    """Two-story walkable tavern interior with floor-aware height, dynamic doors, and NPCs."""

    def __init__(self, seed: int | None = None) -> None:
        self.rng = random.Random(seed)
        self.name: str = TAVERN_NAME
        self.half_x: float = TAVERN_HALF_X
        self.half_z: float = TAVERN_HALF_Z
        self.floor1_y: float = FLOOR1_Y
        self.floor2_y: float = FLOOR2_Y
        self.ceil_y: float = CEIL_Y

        # Default camera bounds (ground floor); CameraRig calls camera_bounds_for_y(y) when available
        self.camera_bounds: tuple[float, float, float, float, float] = (
            -self.half_x + 0.65,
            self.half_x - 0.65,
            -self.half_z + 0.65,
            self.half_z - 0.65,
            FLOOR2_Y - 0.35,
        )

        # Ground-floor dining tables: (cx, cz, half_w, half_d)
        self.tables: tuple[tuple[float, float, float, float], ...] = (
            (-5.2, -4.6, 1.35, 0.85),
            (-3.6, 1.8, 1.35, 0.85),
            (2.2, -3.8, 1.35, 0.85),
            (2.4, 3.4, 1.35, 0.85),
        )

        self.rooms: list[GuestRoomSpec] = []
        self.doors: list[TavernDoor] = []
        self.windows: list[TavernWindow] = []
        self.npcs: list[TavernNPC] = []
        self._floor1_boxes: list[BoxCollider] = []
        self._floor2_boxes: list[BoxCollider] = []
        self._seated_dice_npc: tuple[TavernNPC, float, float, float, tuple[tuple[float, float], ...]] | None = None

        # Lodging ownership, 24h room rental, and dynamic No Vacancy state
        self.owned_room_number: int | None = None
        self.rented_room_number: int | None = None
        self.rented_room_hours_remaining: float = 0.0
        self.no_vacancy_hours_remaining: float = 0.0
        self.occupancy_version: int = 0
        self.emergence: object | None = None
        self._synced_visitor_version: int = -1
        self.tournament_active: bool = False

        self._build_rooms_and_doors()
        self._build_colliders()
        self._spawn_npcs()
        self.cat: Sara = self._spawn_sara()

    def _spawn_sara(self) -> Sara:
        """Spawn the unique tortoiseshell inn cat Sara (favoring the guarded 2nd-floor stair overlook)."""
        # Weighted perches: 3 spots along the guarded 2nd-floor gallery overlooking the stairs (~67%),
        # plus 2 cozy 1st-floor spots (~33%) near the hearth and common-room carpet.
        perches = (
            (-8.05, FLOOR2_Y, 1.8, -90.0),   # 2F guarded stair overlook (mid)
            (-8.15, FLOOR2_Y, -0.3, -110.0), # 2F guarded stair overlook (south corner)
            (-7.85, FLOOR2_Y, 4.0, -75.0),   # 2F guarded stair overlook (north end)
            (-1.15, FLOOR1_Y, 6.2, 165.0),   # 1F warm stone hearth
            (0.0, FLOOR1_Y, -1.2, 20.0),     # 1F common-room carpet
        )
        sx, sy, sz, sf = self.rng.choice(perches)
        return Sara(
            monster_id="tavern_cat_sara",
            x=sx,
            z=sz,
            y=sy,
            facing_deg=sf,
            seed=self.rng.randint(1, 99999),
        )

    def _build_rooms_and_doors(self) -> None:
        """Create 6 upstairs guest rooms (3 North row, 3 South row), half occupied & half vacant."""
        # Always have a mix of occupied and vacant rooms (3 occupied, 3 vacant)
        occupied_flags = [True, False, True, False, True, False]
        self.rng.shuffle(occupied_flags)

        quilt_colors = (
            (178, 56, 54),   # crimson wool
            (62, 118, 158),  # alpine blue
            (84, 138, 76),   # pine green
            (188, 134, 58),  # golden ochre
            (132, 74, 144),  # plum quilt
            (168, 92, 62),   # russet plaid
        )
        col_ranges = (
            (-6.6, -0.6),
            (-0.4, 5.6),
            (5.8, 11.8),
        )

        idx = 0
        # North row: Rooms 101, 102, 103 (z in [2.0, 9.3], doors at z = 2.0 facing South)
        for ci, (x0, x1) in enumerate(col_ranges):
            room_num = 101 + ci
            cx = (x0 + x1) * 0.5
            occ = occupied_flags[idx]
            bed_x = x1 - 1.35
            bed_z = 7.45
            chest_x = x0 + 1.15
            chest_z = 8.15
            ns_x = x1 - 2.65
            ns_z = 8.45
            self.rooms.append(
                GuestRoomSpec(
                    room_number=room_num,
                    min_x=x0,
                    max_x=x1,
                    min_z=2.0,
                    max_z=9.3,
                    door_x=cx,
                    door_z=2.0,
                    door_facing="S",
                    occupied=occ,
                    quilt_rgb=quilt_colors[idx],
                    bed_pos=(bed_x, bed_z),
                    chest_pos=(chest_x, chest_z),
                    nightstand_pos=(ns_x, ns_z),
                )
            )
            self.doors.append(
                TavernDoor(
                    door_id=f"room_{room_num}",
                    room_number=room_num,
                    x=cx,
                    z=2.0,
                    width=1.8,
                    facing="S",
                    is_open=False,
                )
            )
            self.windows.append(
                TavernWindow(
                    room_number=room_num,
                    x=cx,
                    z=self.half_z - 0.06,
                    facing="S",
                    curtain_rgb=quilt_colors[idx],
                    curtain_open=True,
                    curtain_progress=1.0,
                )
            )
            idx += 1

        # South row: Rooms 104, 105, 106 (z in [-9.3, -2.0], doors at z = -2.0 facing North)
        for ci, (x0, x1) in enumerate(col_ranges):
            room_num = 104 + ci
            cx = (x0 + x1) * 0.5
            occ = occupied_flags[idx]
            bed_x = x1 - 1.35
            bed_z = -7.45
            chest_x = x0 + 1.15
            chest_z = -8.15
            ns_x = x1 - 2.65
            ns_z = -8.45
            self.rooms.append(
                GuestRoomSpec(
                    room_number=room_num,
                    min_x=x0,
                    max_x=x1,
                    min_z=-9.3,
                    max_z=-2.0,
                    door_x=cx,
                    door_z=-2.0,
                    door_facing="N",
                    occupied=occ,
                    quilt_rgb=quilt_colors[idx],
                    bed_pos=(bed_x, bed_z),
                    chest_pos=(chest_x, chest_z),
                    nightstand_pos=(ns_x, ns_z),
                )
            )
            self.doors.append(
                TavernDoor(
                    door_id=f"room_{room_num}",
                    room_number=room_num,
                    x=cx,
                    z=-2.0,
                    width=1.8,
                    facing="N",
                    is_open=False,
                )
            )
            self.windows.append(
                TavernWindow(
                    room_number=room_num,
                    x=cx,
                    z=-self.half_z + 0.06,
                    facing="N",
                    curtain_rgb=quilt_colors[idx],
                    curtain_open=True,
                    curtain_progress=1.0,
                )
            )
            idx += 1

    def _build_colliders(self) -> None:
        # --- Floor 1 Colliders ---
        # Tavern Bar Counter on East side (x in [6.8, 7.9], z in [-5.0, 5.0]) + top/bottom returns
        self._floor1_boxes.append(BoxCollider(6.75, 7.85, -5.0, 5.0))
        self._floor1_boxes.append(BoxCollider(7.85, 12.0, -5.0, -4.1))
        self._floor1_boxes.append(BoxCollider(7.85, 12.0, 4.1, 5.0))
        # Back-bar shelves along East wall
        self._floor1_boxes.append(BoxCollider(10.8, 12.0, -4.2, 4.2))
        # Roaring Stone Hearth on North wall (including 0.75m stone apron)
        self._floor1_boxes.append(BoxCollider(-2.6, 2.6, 7.22, 9.5))
        # Five barstools in front of the East bar counter
        for sz in BAR_STOOL_ZS:
            self._floor1_boxes.append(BoxCollider(BAR_STOOL_X - 0.26, BAR_STOOL_X + 0.26, sz - 0.26, sz + 0.26))
        # Dining tables (including benches footprint)
        for tx, tz, hw, hd in self.tables:
            self._floor1_boxes.append(BoxCollider(tx - hw, tx + hw, tz - hd - 0.35, tz + hd + 0.35))
        # Staircase east side wall on Floor 1 (ends at STAIR_Z_TOP so z in [6.2, 9.5] forms the under-stairs Darts Alcove!)
        self._floor1_boxes.append(BoxCollider(STAIR_X_MAX - 0.10, STAIR_X_MAX + 0.25, STAIR_Z_BOTTOM + 0.4, STAIR_Z_TOP))

        # --- Floor 2 Colliders ---
        # Stairwell east guardrail (separates upper west gallery from stair chute)
        self._floor2_boxes.append(BoxCollider(STAIR_X_MAX, STAIR_X_MAX + 0.20, STAIR_Z_BOTTOM, STAIR_Z_TOP))
        # South overlook guardrail along z = -2.0 from west wall to Room 104 (prevents walking into stair void)
        self._floor2_boxes.append(BoxCollider(-12.0, -6.6, -2.25, -1.85))
        # Partition walls between guest rooms (x = -6.6, -0.5, +5.7)
        for wx in (-6.6, -0.5, 5.7):
            self._floor2_boxes.append(BoxCollider(wx - 0.14, wx + 0.14, 2.0, 9.5))
            self._floor2_boxes.append(BoxCollider(wx - 0.14, wx + 0.14, -9.5, -2.0))
        # Corridor walls along z = +2.0 (North rooms) and z = -2.0 (South rooms) with 1.8u doorway gaps
        for rm in self.rooms:
            wall_z = rm.door_z
            door_l = rm.door_x - 0.90
            door_r = rm.door_x + 0.90
            if door_l > rm.min_x + 0.05:
                self._floor2_boxes.append(BoxCollider(rm.min_x, door_l, wall_z - 0.14, wall_z + 0.14))
            if rm.max_x > door_r + 0.05:
                self._floor2_boxes.append(BoxCollider(door_r, rm.max_x, wall_z - 0.14, wall_z + 0.14))
            # Room furniture colliders: Bed + Chest + Nightstand
            bx, bz = rm.bed_pos
            self._floor2_boxes.append(BoxCollider(bx - 0.85, bx + 0.85, bz - 1.25, bz + 1.25))
            cx, cz = rm.chest_pos
            self._floor2_boxes.append(BoxCollider(cx - 0.58, cx + 0.58, cz - 0.42, cz + 0.42))
            nx, nz = rm.nightstand_pos
            self._floor2_boxes.append(BoxCollider(nx - 0.38, nx + 0.38, nz - 0.38, nz + 0.38))

    def _spawn_npcs(self) -> None:
        """Seat the innkeeper and a random handful of patrons."""
        # 1. Innkeeper Bramwell behind the bar counter (gently paces the bar)
        self.npcs.append(
            TavernNPC(
                npc_id="tavern_innkeeper",
                name="Bramwell",
                title="Innkeeper",
                role="innkeeper",
                floor=1,
                x=9.1,
                y=FLOOR1_Y,
                z=0.0,
                facing_deg=-90.0,
                cloak_rgb=(156, 76, 52),
                scarf_rgb=(242, 224, 184),
                hat_rgb=(98, 62, 38),
                skin_rgb=(242, 206, 174),
                dialogue_lines=INNKEEPER_LINES,
                grammar_key="tavern_innkeeper",
                # Full length behind the bar counter so Bramwell naturally paces in and out of the seated bar view
                waypoints=[(9.1, -3.5), (9.1, -1.5), (9.1, 0.0), (9.1, 1.5), (9.1, 3.5)],
                pause_timer=4.0,
                next_chatter_at=9.0,
            )
        )

        # 2. Ground-floor patrons: pick between 2 and 5 patrons (+ innkeeper = 3 to 6 people downstairs!)
        # Always ensure at least 2 female characters are present in the inn!
        num_patrons = self.rng.randint(2, 5)
        females = [p for p in PATRON_ARCHETYPES if p.get("gender") == "female"]
        males = [p for p in PATRON_ARCHETYPES if p.get("gender", "male") != "female"]
        self.rng.shuffle(females)
        self.rng.shuffle(males)
        guaranteed_f = females[:2]
        remaining_pool = females[2:] + males
        self.rng.shuffle(remaining_pool)
        chosen = guaranteed_f + remaining_pool[: max(0, num_patrons - len(guaranteed_f))]
        self.rng.shuffle(chosen)
        spots = list(_PATRON_SPOTS)
        for idx, spec in enumerate(chosen):
            sx, sz, sf, wps = spots[idx % len(spots)]
            self.npcs.append(
                TavernNPC(
                    npc_id=spec["npc_id"],
                    name=spec["name"],
                    title=spec["title"],
                    role="patron",
                    floor=1,
                    x=sx,
                    y=FLOOR1_Y,
                    z=sz,
                    facing_deg=sf,
                    cloak_rgb=spec["cloak_rgb"],
                    scarf_rgb=spec["scarf_rgb"],
                    hat_rgb=spec["hat_rgb"],
                    skin_rgb=spec["skin_rgb"],
                    dialogue_lines=spec["lines"],
                    gender=spec.get("gender", "male"),
                    hair_rgb=spec.get("hair_rgb", (78, 54, 38)),
                    grammar_key=spec.get("grammar_key", "tavern_scout"),
                    waypoints=wps,
                    pause_timer=self.rng.uniform(2.0, 5.5),
                    next_chatter_at=self.rng.uniform(12.0, 26.0),
                )
            )

        # 3. Upstairs guests inside occupied rooms
        self._rebuild_upstairs_guests()

    def _rebuild_upstairs_guests(self) -> None:
        """Synchronize upstairs guest NPCs, away-occupant status, and locked doors with room occupancy."""
        self.npcs = [n for n in self.npcs if n.floor != 2]
        guest_pool = list(GUEST_ARCHETYPES)
        self.rng.shuffle(guest_pool)
        g_idx = 0
        door_by_room = {d.room_number: d for d in self.doors}
        for rm in self.rooms:
            door = door_by_room.get(rm.room_number)
            is_player_room = rm.room_number in (self.owned_room_number, self.rented_room_number)
            if not rm.occupied or is_player_room:
                rm.guest_present = False
                if door is not None:
                    door.is_locked = False
                continue
            # Occupied by an NPC guest: they may be inside OR out exploring, and the door may be locked either way!
            rm.guest_present = self.rng.random() >= 0.35
            if door is not None:
                door.is_locked = (not door.is_open) and (self.rng.random() < 0.45)
            if not rm.guest_present:
                continue
            spec = guest_pool[g_idx % len(guest_pool)]
            g_idx += 1
            gx = (rm.min_x + rm.max_x) * 0.5 - 0.35
            gz = (rm.min_z + rm.max_z) * 0.5 - (0.3 if rm.door_facing == "S" else -0.3)
            g_face = 180.0 if rm.door_facing == "S" else 0.0
            self.npcs.append(
                TavernNPC(
                    npc_id=f"{spec['npc_id']}_{rm.room_number}",
                    name=spec["name"],
                    title=f"{spec['title']} (Rm {rm.room_number})",
                    role="guest",
                    floor=2,
                    x=gx,
                    y=FLOOR2_Y,
                    z=gz,
                    facing_deg=g_face,
                    cloak_rgb=spec["cloak_rgb"],
                    scarf_rgb=spec["scarf_rgb"],
                    hat_rgb=spec["hat_rgb"],
                    skin_rgb=spec["skin_rgb"],
                    dialogue_lines=spec["lines"],
                    gender=spec.get("gender", "male"),
                    hair_rgb=spec.get("hair_rgb", (78, 54, 38)),
                    grammar_key="tavern_guest",
                    room_number=rm.room_number,
                    next_chatter_at=self.rng.uniform(18.0, 38.0),
                )
            )
        self.occupancy_version += 1

    @property
    def available_rooms(self) -> list[GuestRoomSpec]:
        """Rooms currently vacant and not already owned or rented by the player."""
        return [
            r
            for r in self.rooms
            if not r.occupied
            and r.room_number != self.owned_room_number
            and r.room_number != self.rented_room_number
        ]

    @property
    def is_no_vacancy(self) -> bool:
        return self.no_vacancy_hours_remaining > 0.0 or len(self.available_rooms) == 0

    def sync_lodging_from_profile(
        self,
        owned_room: int | None,
        no_vacancy_hours: float,
        rented_room: int | None = None,
        rented_hours: float = 0.0,
    ) -> None:
        """Apply persisted room ownership, 24h rental & No Vacancy timer from PlayerProfile."""
        self.owned_room_number = owned_room
        self.no_vacancy_hours_remaining = max(0.0, float(no_vacancy_hours))
        if owned_room is None and rented_room is not None and float(rented_hours) > 0.0:
            self.rented_room_number = int(rented_room)
            self.rented_room_hours_remaining = max(0.0, float(rented_hours))
        else:
            self.rented_room_number = None
            self.rented_room_hours_remaining = 0.0
        for rm in self.rooms:
            if rm.room_number in (self.owned_room_number, self.rented_room_number):
                rm.occupied = False
        if self.no_vacancy_hours_remaining > 0.0:
            self._apply_no_vacancy_rooms()
        else:
            self._rebuild_upstairs_guests()

    def _apply_no_vacancy_rooms(self) -> None:
        """Mark all non-player-owned rooms as occupied and populate them with traveler guests."""
        for rm in self.rooms:
            if rm.room_number == self.owned_room_number:
                rm.occupied = False
            else:
                rm.occupied = True
        self.rented_room_number = None
        self.rented_room_hours_remaining = 0.0
        self._rebuild_upstairs_guests()

    def _apply_normal_vacancy_rooms(self) -> None:
        """Restore a healthy mix of occupied and vacant rooms upstairs."""
        other_rooms = [
            rm
            for rm in self.rooms
            if rm.room_number != self.owned_room_number and rm.room_number != self.rented_room_number
        ]
        self.rng.shuffle(other_rooms)
        n_occ = max(1, len(other_rooms) // 2)
        for i, rm in enumerate(other_rooms):
            rm.occupied = i < n_occ
        for rm in self.rooms:
            if rm.room_number in (self.owned_room_number, self.rented_room_number):
                rm.occupied = False
        self._rebuild_upstairs_guests()

    def maybe_roll_occupancy_on_enter(self, force_no_vacancy: bool | None = None) -> bool:
        """Small chance (15%) on tavern entry that all non-owned rooms are booked for 6-18 in-game hours.

        Returns True if No Vacancy is currently active.
        """
        if self.no_vacancy_hours_remaining > 0.0:
            return True
        if self.rented_room_number is not None:
            return False
        trigger = (
            bool(force_no_vacancy)
            if force_no_vacancy is not None
            else (self.rng.random() < NO_VACANCY_CHANCE)
        )
        if trigger:
            self.no_vacancy_hours_remaining = self.rng.uniform(NO_VACANCY_MIN_HOURS, NO_VACANCY_MAX_HOURS)
            self._apply_no_vacancy_rooms()
            return True
        return False

    def tick_in_game_hours(self, dt_game_hours: float) -> bool:
        """Advance No Vacancy & 24h room rental timers by `dt_game_hours`.

        Returns True on the tick No Vacancy clears.
        """
        if dt_game_hours <= 0.0:
            return False
        if self.rented_room_number is not None and self.rented_room_hours_remaining > 0.0:
            self.rented_room_hours_remaining = max(0.0, self.rented_room_hours_remaining - dt_game_hours)
            if self.rented_room_hours_remaining <= 0.0:
                self.rented_room_number = None
        if self.no_vacancy_hours_remaining <= 0.0:
            return False
        self.no_vacancy_hours_remaining = max(0.0, self.no_vacancy_hours_remaining - dt_game_hours)
        if self.no_vacancy_hours_remaining <= 0.0:
            self._apply_normal_vacancy_rooms()
            return True
        return False

    def rent_room_for_night(self, currency) -> tuple[bool, int | None, str]:
        """Rent a vacant room for 24 continuous in-game hours (60c; allows resting, no persistent stash)."""
        if self.owned_room_number is not None:
            return False, self.owned_room_number, f"You already own Room {self.owned_room_number} permanently — rest there anytime for free!"
        if self.rented_room_number is not None:
            hrs = max(1, int(math.ceil(self.rented_room_hours_remaining)))
            return False, self.rented_room_number, f"Room {self.rented_room_number} is already yours for another ~{hrs}h!"
        if self.is_no_vacancy:
            hrs = max(1, int(math.ceil(self.no_vacancy_hours_remaining)))
            return False, None, f"Sorry friend, No Vacancy! Every room is taken—check back in about {hrs}h."
        if currency.total_copper < ROOM_RENT_NIGHT_COPPER:
            return False, None, f"A room for 24 hours is {ROOM_RENT_NIGHT_COPPER}c — you don't have enough copper."
        rm = self.available_rooms[0]
        currency.spend(ROOM_RENT_NIGHT_COPPER)
        self.rented_room_number = rm.room_number
        self.rented_room_hours_remaining = ROOM_RENT_DURATION_HOURS
        return True, rm.room_number, f"Room {rm.room_number} is all yours for the next 24 hours! Head upstairs to rest anytime."

    def buy_permanent_room(self, currency) -> tuple[bool, int | None, str]:
        """Permanently purchase a room + persistent personal stash chest for 2g 50s (25,000c)."""
        if self.owned_room_number is not None:
            return False, self.owned_room_number, f"You already hold the deed to Room {self.owned_room_number}!"
        # Allow upgrading currently rented room, otherwise require a vacant room
        target_num = self.rented_room_number
        if target_num is None:
            if self.is_no_vacancy:
                hrs = max(1, int(math.ceil(self.no_vacancy_hours_remaining)))
                return False, None, f"Sorry friend, No Vacancy right now! Check back in about {hrs}h once a room opens."
            target_num = self.available_rooms[0].room_number
        if currency.total_copper < ROOM_BUY_PERMANENT_COPPER:
            return False, None, "A permanent room with a personal stash chest costs 2g 50s (25,000c)."
        currency.spend(ROOM_BUY_PERMANENT_COPPER)
        self.owned_room_number = target_num
        self.rented_room_number = None
        self.rented_room_hours_remaining = 0.0
        return True, target_num, f"Congratulations! Room {target_num} is permanently yours — bed & personal stash chest unlocked!"

    def find_nearby_bed(self, px: float, py: float, pz: float, radius: float = 1.95) -> GuestRoomSpec | None:
        if py < 2.2:
            return None
        best: GuestRoomSpec | None = None
        best_d2 = radius * radius
        for rm in self.rooms:
            bx, bz = rm.bed_pos
            d2 = (px - bx) ** 2 + (pz - bz) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = rm
        return best

    def find_nearby_chest(self, px: float, py: float, pz: float, radius: float = 1.75) -> GuestRoomSpec | None:
        if py < 2.2:
            return None
        best: GuestRoomSpec | None = None
        best_d2 = radius * radius
        for rm in self.rooms:
            cx, cz = rm.chest_pos
            d2 = (px - cx) ** 2 + (pz - cz) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = rm
        return best

    def can_sleep_in_room(self, rm: GuestRoomSpec) -> tuple[bool, str]:
        if rm.room_number == self.owned_room_number:
            return True, f"Resting in your permanent Room {rm.room_number}..."
        if rm.room_number == self.rented_room_number:
            return True, f"Resting in your rented Room {rm.room_number}..."
        if rm.occupied:
            if rm.guest_present:
                return False, "Hey! That's my bed — ask Bramwell downstairs for a room!"
            return False, "This room is checked out to another traveler."
        return False, "Arrange a room with Innkeeper Bramwell downstairs before turning in."

    def can_use_stash_in_room(self, rm: GuestRoomSpec) -> tuple[bool, str]:
        if rm.room_number == self.owned_room_number:
            return True, f"Opened Personal Stash (Room {rm.room_number})"
        if rm.occupied:
            if rm.guest_present:
                return False, "Hey! Hands off my travel trunk!"
            return False, "This travel trunk belongs to another guest."
        return False, "Personal stash chests are only available in a permanently owned room (2g 50s from Bramwell)."

    @property
    def ground_floor_npc_count(self) -> int:
        return sum(1 for n in self.npcs if n.floor == 1)

    @property
    def occupied_rooms(self) -> list[GuestRoomSpec]:
        return [r for r in self.rooms if r.occupied]

    @property
    def vacant_rooms(self) -> list[GuestRoomSpec]:
        return [r for r in self.rooms if not r.occupied]

    def camera_bounds_for_y(self, y: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera below the active story's ceiling."""
        max_y = (CEIL_Y - 0.45) if y >= 2.2 else (FLOOR2_Y - 0.35)
        return (
            -self.half_x + 0.65,
            self.half_x - 0.65,
            -self.half_z + 0.65,
            self.half_z - 0.65,
            max_y,
        )

    def camera_bounds_for_pos(self, x: float, y: float, z: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera inside the active floor, hallway, or guest room (zero wall clipping!)."""
        if y < 2.2:
            return self.camera_bounds_for_y(y)
        max_y = CEIL_Y - 0.45
        # Upstairs inside one of the 6 guest rooms -> clamp within that room's side walls (allow peeking from doorway)
        for rm in self.rooms:
            if rm.min_x <= x <= rm.max_x and rm.min_z <= z <= rm.max_z:
                if rm.door_facing == "S":
                    return (rm.min_x + 0.35, rm.max_x - 0.35, -1.65, rm.max_z - 0.35, max_y)
                return (rm.min_x + 0.35, rm.max_x - 0.35, rm.min_z + 0.35, 1.65, max_y)
        # Upstairs central hallway (east of x = -6.8, z in [-1.9, +1.9]) -> keep camera inside hallway walls!
        if x >= -6.8 and -1.95 <= z <= 1.95:
            return (-self.half_x + 0.65, self.half_x - 0.65, -1.65, 1.65, max_y)
        # Upstairs west gallery & stair landing
        return (-self.half_x + 0.55, -6.95, -1.75, self.half_z - 0.55, max_y)

    def _on_stairs_footprint(self, x: float, z: float) -> bool:
        return (STAIR_X_MIN - 0.25) <= x <= (STAIR_X_MAX + 0.05) and STAIR_Z_BOTTOM <= z <= STAIR_Z_TOP

    def _stair_height(self, z: float) -> float:
        t = (z - STAIR_Z_BOTTOM) / max(1e-4, STAIR_Z_TOP - STAIR_Z_BOTTOM)
        t = max(0.0, min(1.0, t))
        return FLOOR1_Y + t * (FLOOR2_Y - FLOOR1_Y)

    def sample_ground(self, x: float, z: float) -> tuple[float, bool]:
        """Fallback 2D ground query (ground floor + stairs)."""
        if self._on_stairs_footprint(x, z):
            return self._stair_height(z), False
        return FLOOR1_Y, False

    def sample_ground_3d(self, x: float, z: float, current_y: float) -> tuple[float, bool]:
        """Floor-aware walkable height supporting both Ground Floor, Staircase, and Second Floor."""
        if self._on_stairs_footprint(x, z):
            return self._stair_height(z), False
        # Top landing at NW corner seamlessly joins stairs to Floor 2
        if current_y >= 2.4:
            # Everywhere on Floor 2 except the stair chute itself is solid floor at FLOOR2_Y
            return FLOOR2_Y, False
        return FLOOR1_Y, False

    def resolve_collisions(self, x: float, z: float, player_radius: float = 0.35) -> tuple[float, float]:
        return self.resolve_collisions_3d(x, z, FLOOR1_Y, player_radius=player_radius)

    def resolve_collisions_3d(
        self, x: float, z: float, current_y: float, player_radius: float = 0.35
    ) -> tuple[float, float]:
        """Resolve interior perimeter walls, furniture, stair railings, and closed room doors."""
        x = max(-self.half_x + player_radius + 0.15, min(self.half_x - player_radius - 0.15, x))
        z = max(-self.half_z + player_radius + 0.15, min(self.half_z - player_radius - 0.15, z))

        # Anywhere on the stair chute below the top landing keeps using the ground-floor rule set so the
        # collider set never flips mid-staircase (flipping at y=2.4 pushed the player sideways off the
        # 2F guardrail box -> visible snap/rubberband at the same stair step every time).
        on_chute = (
            (STAIR_X_MIN - 0.25) <= x <= (STAIR_X_MAX + 0.05)
            and STAIR_Z_BOTTOM <= z <= STAIR_Z_TOP
            and current_y < FLOOR2_Y - 0.05
        )
        if current_y < 2.4 or on_chute:
            # Ground floor & stairs
            for box in self._floor1_boxes:
                # Only clamp inside the stair chute itself (z <= STAIR_Z_TOP), NEVER inside the under-stairs Darts Alcove (z > 6.2)!
                if x <= STAIR_X_MAX and STAIR_Z_BOTTOM <= z <= STAIR_Z_TOP and box.min_x >= STAIR_X_MAX - 0.15:
                    x = min(x, STAIR_X_MAX - player_radius)
                    continue
                x, z = _resolve_circle_box(x, z, player_radius, box)
        else:
            # Second floor: walls, furniture, railings, and currently-closed room doors
            for box in self._floor2_boxes:
                x, z = _resolve_circle_box(x, z, player_radius, box)
            for door in self.doors:
                if not door.is_open:
                    x, z = _resolve_circle_box(x, z, player_radius, door.closed_collider())

        # Same-floor NPC body collision (exclude innkeeper behind bar)
        cur_floor = 1 if (current_y < 2.4 or on_chute) else 2
        for npc in self.npcs:
            if npc.floor != cur_floor or npc.role == "innkeeper":
                continue
            dx, dz = x - npc.x, z - npc.z
            d2 = dx * dx + dz * dz
            min_d = player_radius + 0.35
            if 1e-6 < d2 < min_d * min_d:
                d = math.sqrt(d2)
                x = npc.x + (dx / d) * min_d
                z = npc.z + (dz / d) * min_d

        return x, z

    def sync_visiting_explorer(self) -> None:
        """Spawn or despawn traveling overworld explorers visiting The Pinecrest Inn (including tournament entrants)."""
        em = self.emergence
        if em is None:
            return
        tourney = getattr(em, "card_tournament", None)
        ver = (
            int(getattr(em, "visitor_version", 0)),
            int(getattr(tourney, "roster_version", 0)) if tourney is not None else 0,
        )
        if ver == self._synced_visitor_version:
            return
        self._synced_visitor_version = ver

        # Remove any previous visitor & tournament NPCs
        self.npcs = [n for n in self.npcs if n.role not in ("visitor", "tournament")]
        tourney_active = bool(tourney is not None and tourney.is_inn_active())
        self.tournament_active = tourney_active

        from assets.npcs.mmo_sim import WANDERER_ROSTER
        from core.dialogue_grammar import _BIOME_PRETTY

        by_handle = {w.handle: w for w in WANDERER_ROSTER}
        tourney_handles: set[str] = set()

        if tourney_active and tourney is not None:
            from core.card_tournament import PLAYER_TOKEN, TOURNAMENT_NAME, TOURNAMENT_SHORT_NAME

            rname = tourney.round_name()
            player_opp = tourney.player_current_opponent()
            seated: dict[str, tuple[float, float, float, str]] = {}
            # Seat active round matches across the 4 ground-floor dining tables (rotated per edition/round)
            if tourney.phase == "active":
                t_shift = (int(tourney.edition) + int(tourney.current_round)) % len(self.tables)
                for m_idx, match in enumerate(tourney.current_matches()):
                    t_idx = (m_idx + t_shift) % len(self.tables)
                    tx, tz, _hw, hd = self.tables[t_idx]
                    south_z = tz - hd - 0.38
                    north_z = tz + hd + 0.38
                    north_x = tx + 0.45 if t_idx == 0 else tx
                    if match.player_a != PLAYER_TOKEN:
                        lbl = (
                            f"Your {rname} Opponent"
                            if match.player_a == player_opp
                            else f"{TOURNAMENT_NAME} — {rname}"
                        )
                        seated[match.player_a] = (tx, south_z, 0.0, lbl)
                    if match.player_b != PLAYER_TOKEN:
                        lbl = (
                            f"Your {rname} Opponent"
                            if match.player_b == player_opp
                            else f"{TOURNAMENT_NAME} — {rname}"
                        )
                        seated[match.player_b] = (north_x, north_z, 180.0, lbl)

            # Spectator / celebration spots around the hearth, west hall, and south corners
            # (disjoint from tables, patron anchors, regular visitor (3.8, 5.6), and the bar front by Bramwell)
            spectator_spots: tuple[tuple[float, float, float], ...] = (
                (-2.2, 6.4, 165.0),
                (1.2, 6.8, -165.0),
                (-0.6, -5.8, 15.0),
                (-7.4, -0.4, 85.0),
                (-7.4, 2.2, 95.0),
                (-7.4, 4.8, 115.0),
                (-2.8, -6.8, 25.0),
                (5.0, -5.6, -120.0),
            )
            spec_i = 0
            for handle in tourney.entrants:
                if handle == PLAYER_TOKEN:
                    continue
                prof = by_handle.get(handle)
                if prof is None:
                    continue
                tourney_handles.add(handle)
                b_pretty = _BIOME_PRETTY.get(prof.home_biome, prof.home_biome.title())
                if handle in seated:
                    nx, nz, nface, ntitle = seated[handle]
                else:
                    nx, nz, nface = spectator_spots[spec_i % len(spectator_spots)]
                    spec_i += 1
                    if tourney.phase == "cooldown" and tourney.champion == handle:
                        ntitle = f"{TOURNAMENT_NAME} Champion!"
                    elif tourney.phase == "cooldown":
                        ntitle = f"{TOURNAMENT_NAME} Entrant"
                    else:
                        ntitle = f"Spectating {TOURNAMENT_NAME}"

                if handle == player_opp:
                    d_lines = (
                        f"You're my {rname} match! Ready to lay down your cards?",
                        f"Came all the way from {b_pretty} for {TOURNAMENT_NAME} — let's play!",
                    )
                elif tourney.phase == "cooldown" and tourney.champion == handle:
                    d_lines = (
                        f"I actually took {TOURNAMENT_NAME}! First round's on me!",
                        f"Wait until the folks back in {b_pretty} hear about this cup!",
                    )
                else:
                    d_lines = (
                        f"The {TOURNAMENT_SHORT_NAME} tables are fierce today — glad I hiked in from {b_pretty}!",
                        f"Nothing beats a full house of cards by Bramwell's hearth.",
                    )
                self.npcs.append(
                    TavernNPC(
                        npc_id=f"tavern_tourney_{prof.handle}",
                        name=prof.handle,
                        title=ntitle,
                        role="tournament",
                        floor=1,
                        x=nx,
                        y=FLOOR1_Y,
                        z=nz,
                        facing_deg=nface,
                        cloak_rgb=prof.cloak_rgb,
                        scarf_rgb=prof.scarf_rgb,
                        hat_rgb=prof.hat_rgb,
                        skin_rgb=(242, 202, 168),
                        dialogue_lines=d_lines,
                        gender=prof.gender,
                        hair_rgb=prof.hair_rgb,
                        grammar_key="tavern_visitor",
                        next_chatter_at=10.0 + (spec_i * 2.5),
                    )
                )

        handle = getattr(em, "visiting_explorer_handle", None)
        if handle and handle not in tourney_handles:
            prof = by_handle.get(handle)
            if prof is not None:
                # Keep ground-floor headcount <= 6 cleanly when no tournament is running
                if not tourney_active:
                    g_patrons = [n for n in self.npcs if n.floor == 1 and n.role == "patron"]
                    if self.ground_floor_npc_count >= 6 and g_patrons:
                        self.npcs.remove(g_patrons[-1])
                b_pretty = _BIOME_PRETTY.get(prof.home_biome, prof.home_biome.title())
                self.npcs.append(
                    TavernNPC(
                        npc_id=f"tavern_visitor_{prof.handle}",
                        name=prof.handle,
                        title=f"Visiting from {b_pretty}",
                        role="visitor",
                        floor=1,
                        x=3.8,
                        y=FLOOR1_Y,
                        z=5.6,
                        facing_deg=-135.0,
                        cloak_rgb=prof.cloak_rgb,
                        scarf_rgb=prof.scarf_rgb,
                        hat_rgb=prof.hat_rgb,
                        skin_rgb=(242, 202, 168),
                        dialogue_lines=(
                            f"Just hiked over from {b_pretty} to warm up by Bramwell's fire!",
                            f"Heading back out toward {b_pretty} once I finish my cider.",
                        ),
                        gender=prof.gender,
                        hair_rgb=prof.hair_rgb,
                        grammar_key="tavern_visitor",
                        next_chatter_at=14.0,
                    )
                )
        self.occupancy_version += 1

    def is_near_notice_board(self, px: float, py: float, pz: float) -> bool:
        """True when on the ground floor standing near the Tavern Notice Board at (4.6, 9.35)."""
        if py > 1.8:
            return False
        return math.hypot(px - 4.6, pz - 8.6) <= 2.35

    def find_nearby_window(self, px: float, py: float, pz: float, radius: float = 2.65) -> TavernWindow | None:
        """Return the closest 2nd-floor guest room window within `radius`, or None."""
        if py < 2.2:
            return None
        best: TavernWindow | None = None
        best_d2 = radius * radius
        for win in self.windows:
            d2 = (win.x - px) ** 2 + (win.z - pz) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = win
        return best

    def toggle_window_curtain(self, win: TavernWindow) -> bool:
        """Open or draw closed an upstairs room's window curtains. Returns the new `curtain_open` state."""
        win.curtain_open = not win.curtain_open
        return win.curtain_open

    def is_near_exit(self, px: float, py: float, pz: float) -> bool:
        if py > 1.8:
            return False
        return math.hypot(px - TAVERN_EXIT_POS[0], pz - TAVERN_EXIT_POS[1]) <= 2.35

    def is_near_dice_table(self, px: float, py: float, pz: float) -> bool:
        """True when on the ground floor standing beside the Tavern Dice Table at (-3.6, 1.8)."""
        if py > 1.8:
            return False
        return math.hypot(px - (-3.6), pz - 1.8) <= 2.85

    def is_near_darts_lane(self, px: float, py: float, pz: float) -> bool:
        """True when on the ground floor in the under-stairs Darts Corridor or at the oche line (-4.2, 7.8)."""
        if py > 1.8:
            return False
        return -11.9 <= px <= -3.0 and 6.1 <= pz <= 9.4

    def pick_dice_opponent(self, px: float, pz: float) -> TavernNPC:
        """Return the closest ground-floor patron (or Innkeeper if none) to play Tavern Dice."""
        patrons = [n for n in self.npcs if n.floor == 1 and n.role == "patron"]
        pool = patrons if patrons else [n for n in self.npcs if n.floor == 1]
        return min(pool, key=lambda n: (n.x - px) ** 2 + (n.z - pz) ** 2)

    def seat_npc_at_dice_table(self, npc: TavernNPC, seat_pos: tuple[float, float, float] = (-3.6, 0.0, 3.12)) -> None:
        """Temporarily seat `npc` across the Dice Table facing South toward the player."""
        self.restore_npc_from_dice_table()
        self._seated_dice_npc = (npc, npc.x, npc.z, npc.facing_deg, npc.waypoints)
        npc.x = seat_pos[0]
        npc.y = seat_pos[1]
        npc.z = seat_pos[2]
        npc.facing_deg = 180.0
        npc.waypoints = ()
        npc.speed_ratio = 0.0

    def restore_npc_from_dice_table(self) -> None:
        """Restore the dice opponent NPC back to their original position and waypoints."""
        if self._seated_dice_npc is None:
            return
        npc, ox, oz, oface, owps = self._seated_dice_npc
        npc.x = ox
        npc.z = oz
        npc.facing_deg = oface
        npc.waypoints = owps
        self._seated_dice_npc = None

    def find_nearby_door(self, px: float, py: float, pz: float, radius: float = 2.1) -> TavernDoor | None:
        """Return the closest 2nd-floor guest room door within `radius`, or None."""
        if py < 2.2:
            return None
        best: TavernDoor | None = None
        best_d2 = radius * radius
        for d in self.doors:
            d2 = (px - d.x) ** 2 + (pz - d.z) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = d
        return best

    def toggle_door(self, door: TavernDoor, sim_time: float = 0.0) -> tuple[bool, str | None]:
        """Toggle a guest-room door open/closed. Locked occupied rooms rattle shut instead of opening."""
        if door.is_locked and not door.is_open:
            rm = next((r for r in self.rooms if r.room_number == door.room_number), None)
            if rm is not None and rm.guest_present:
                guest = next((n for n in self.npcs if n.room_number == door.room_number), None)
                msg = "Occupied! Mind giving a traveler some privacy?"
                if guest is not None:
                    guest.chat_text = msg
                    guest.chat_until = sim_time + 4.5
                return False, msg
            return False, f"Room {door.room_number} is locked — the occupant appears to be out."

        door.is_open = not door.is_open
        reaction: str | None = None
        if door.is_open:
            # If the room is occupied, have the guest inside greet/react!
            for npc in self.npcs:
                if npc.room_number == door.room_number:
                    em_ctx, em_tpls = build_emergence_context(self.emergence, npc.npc_id, rng=self.rng, in_tavern=True)
                    reaction = npc.next_line(rng=self.rng, context=em_ctx, reactive_templates=em_tpls)
                    npc.chat_text = reaction
                    npc.chat_until = sim_time + 5.5
                    npc.last_line_is_economy = is_economy_dialogue(reaction, em_ctx)
                    break
        return door.is_open, reaction

    def closest_bar_seat(self, px: float, pz: float) -> tuple[float, float]:
        """Return `(BAR_STOOL_X, stool_z)` for the barstool closest to `(px, pz)`."""
        best_sz = min(BAR_STOOL_ZS, key=lambda sz: (px - BAR_STOOL_X) ** 2 + (pz - sz) ** 2)
        return (BAR_STOOL_X, best_sz)

    def serve_bar_seat(self, seat_z: float, sim_time: float, line: str | None = None) -> TavernNPC | None:
        """Direct Bramwell to step toward `seat_z` and face the seated patron."""
        inn = next((n for n in self.npcs if n.role == "innkeeper"), None)
        if inn is None:
            return None
        if inn.waypoints:
            best_idx = min(range(len(inn.waypoints)), key=lambda i: abs(inn.waypoints[i][1] - seat_z))
            inn.wp_idx = best_idx
        dx = BAR_STOOL_X - inn.x
        dz = seat_z - inn.z
        inn.facing_deg = math.degrees(math.atan2(dx, dz))
        # If far down the bar, walk right over to serve; if already close, pause facing the patron
        if abs(inn.z - seat_z) > 1.2:
            inn.pause_timer = 0.0
        else:
            inn.pause_timer = max(inn.pause_timer, 3.0)
        if line:
            inn.chat_text = line
            inn.chat_until = sim_time + 4.8
        return inn

    def find_nearby_npc(self, px: float, py: float, pz: float, radius: float = 3.55) -> TavernNPC | None:
        """Return the closest tavern NPC on the same floor within `radius`, or None."""
        player_floor = 2 if py >= 2.2 else 1
        best: TavernNPC | None = None
        best_d2 = radius * radius
        for npc in self.npcs:
            if npc.floor != player_floor:
                continue
            d2 = (px - npc.x) ** 2 + (pz - npc.z) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best = npc
        return best

    def _someone_has_weapon_drawn(self, player_weapon_drawn: bool, floor: int) -> bool:
        """True if the player or any NPC on the same floor currently has a weapon drawn."""
        if player_weapon_drawn:
            return True
        return any(n.weapon_drawn and n.floor == floor for n in self.npcs)

    def talk_to_npc(
        self,
        npc: TavernNPC,
        px: float,
        pz: float,
        sim_time: float,
        player_weapon_drawn: bool = False,
    ) -> str:
        """Turn NPC toward the explorer and deliver a fresh line of tavern dialogue."""
        dx = px - npc.x
        dz = pz - npc.z
        if dx * dx + dz * dz > 1e-4:
            npc.facing_deg = math.degrees(math.atan2(dx, dz))
        weapon_out = self._someone_has_weapon_drawn(player_weapon_drawn, npc.floor)
        is_econ = False
        if weapon_out and self.rng.random() < 0.38:
            line = self.rng.choice(_DRAWN_WEAPON_REACTIONS)
        elif npc.role == "innkeeper" and self.is_no_vacancy and self.owned_room_number is None:
            hrs = max(1, int(math.ceil(self.no_vacancy_hours_remaining)))
            line = f"Busy night! Every room upstairs is taken—check back in about {hrs}h!"
        else:
            em_ctx, em_tpls = build_emergence_context(self.emergence, npc.npc_id, rng=self.rng, in_tavern=True)
            if npc.role == "visitor":
                em_ctx["home_biome"] = npc.title.replace("Visiting from ", "")
            line = npc.next_line(rng=self.rng, context=em_ctx, reactive_templates=em_tpls)
            is_econ = is_economy_dialogue(line, em_ctx)
        npc.chat_text = line
        npc.chat_until = sim_time + 5.8
        npc.last_line_is_economy = is_econ
        npc.next_chatter_at = sim_time + self.rng.uniform(24.0, 40.0)
        return line

    def wave_at_npcs(self, px: float, py: float, pz: float, sim_time: float) -> tuple[str, list[tuple[TavernNPC, str]]]:
        """Wave at nearby tavern patrons/innkeeper and collect their replies."""
        player_floor = 2 if py >= 2.2 else 1
        replies: list[tuple[TavernNPC, str]] = []
        for npc in self.npcs:
            if npc.floor != player_floor:
                continue
            if math.hypot(px - npc.x, pz - npc.z) <= 7.5:
                line = self.talk_to_npc(npc, px, pz, sim_time)
                replies.append((npc, line))
                if len(replies) >= 2:
                    break
        if replies:
            return f"You raise a friendly hand — {replies[0][0].name} waves back!", replies
        return "You wave across the warm tavern hall.", []

    def update(
        self,
        dt: float,
        sim_time: float,
        px: float,
        py: float,
        pz: float,
        player_weapon_drawn: bool = False,
    ) -> list[tuple[TavernNPC, str]]:
        """Tick door swing animations, gentle patron strolling, and ambient tavern chatter."""
        dt = min(dt, 0.05)
        self.sync_visiting_explorer()
        spoken: list[tuple[TavernNPC, str]] = []

        # Tick Sara's gentle indoor cat wandering (never knocked out, stays on her current floor)
        if getattr(self, "cat", None) is not None:
            self.cat.update_ai(dt, px, pz, self, player_alive=True)

        # Smoothly animate doors swinging open/closed
        for door in self.doors:
            target = 1.0 if door.is_open else 0.0
            if abs(door.open_progress - target) > 1e-3:
                step = dt * 4.8
                if door.open_progress < target:
                    door.open_progress = min(target, door.open_progress + step)
                else:
                    door.open_progress = max(target, door.open_progress - step)
            else:
                door.open_progress = target

        # Smoothly slide upstairs window curtains open / closed
        for win in self.windows:
            target = 1.0 if win.curtain_open else 0.0
            if abs(win.curtain_progress - target) > 1e-3:
                step = dt * 3.4
                if win.curtain_progress < target:
                    win.curtain_progress = min(target, win.curtain_progress + step)
                else:
                    win.curtain_progress = max(target, win.curtain_progress - step)
            else:
                win.curtain_progress = target

        player_floor = 2 if py >= 2.2 else 1

        # Gentle patron movement + ambient tavern chatter
        for npc in self.npcs:
            if npc.interact_held or sim_time < npc.interact_hold_until:
                npc.speed_ratio = max(0.0, npc.speed_ratio - dt * 4.0)
                dx, dz = px - npc.x, pz - npc.z
                if dx * dx + dz * dz > 1e-4:
                    target_deg = math.degrees(math.atan2(dx, dz))
                    diff = _wrap_deg(target_deg - npc.facing_deg)
                    npc.facing_deg = _wrap_deg(npc.facing_deg + diff * min(1.0, dt * 8.0))
            elif npc.waypoints and len(npc.waypoints) >= 2:
                if npc.pause_timer > 0.0:
                    npc.pause_timer -= dt
                    npc.speed_ratio = max(0.0, npc.speed_ratio - dt * 3.0)
                    if npc.role == "innkeeper":
                        # Face West across the bar counter while paused tending the bar
                        diff = _wrap_deg(-90.0 - npc.facing_deg)
                        npc.facing_deg = _wrap_deg(npc.facing_deg + diff * min(1.0, dt * 6.0))
                else:
                    tx, tz = npc.waypoints[npc.wp_idx]
                    dx, dz = tx - npc.x, tz - npc.z
                    dist = math.hypot(dx, dz)
                    if dist < 0.20:
                        npc.wp_idx = (npc.wp_idx + 1) % len(npc.waypoints)
                        if npc.role == "innkeeper":
                            npc.pause_timer = self.rng.uniform(5.5, 11.0)
                        else:
                            npc.pause_timer = self.rng.uniform(3.5, 8.0)
                        npc.speed_ratio = 0.0
                    else:
                        spd = 0.95 if npc.role == "innkeeper" else 1.35
                        step = min(dist, spd * dt)
                        npc.x += (dx / dist) * step
                        npc.z += (dz / dist) * step
                        target_deg = math.degrees(math.atan2(dx, dz))
                        diff = _wrap_deg(target_deg - npc.facing_deg)
                        npc.facing_deg = _wrap_deg(npc.facing_deg + diff * min(1.0, dt * 8.0))
                        npc.walk_phase += dt * 5.8
                        npc.speed_ratio = 0.55
            else:
                npc.speed_ratio = 0.0

            # Periodic cozy ambient chatter from NPCs on the same floor
            if sim_time >= npc.next_chatter_at:
                npc.next_chatter_at = sim_time + self.rng.uniform(32.0, 56.0)
                if npc.floor == player_floor and math.hypot(px - npc.x, pz - npc.z) <= 13.0:
                    # Upstairs guests only chime in ambiently if their door is open
                    if npc.room_number is not None:
                        door = next((d for d in self.doors if d.room_number == npc.room_number), None)
                        if door is None or not door.is_open:
                            continue
                    em_ctx, em_tpls = build_emergence_context(self.emergence, npc.npc_id, rng=self.rng, in_tavern=True)
                    if npc.role == "visitor":
                        em_ctx["home_biome"] = npc.title.replace("Visiting from ", "")
                    if self._someone_has_weapon_drawn(player_weapon_drawn, player_floor) and self.rng.random() < 0.32:
                        line = self.rng.choice(_DRAWN_WEAPON_REACTIONS)
                        is_econ = False
                    else:
                        line = npc.next_line(rng=self.rng, context=em_ctx, reactive_templates=em_tpls)
                        is_econ = is_economy_dialogue(line, em_ctx)
                    npc.chat_text = line
                    npc.chat_until = sim_time + 4.8
                    npc.last_line_is_economy = is_econ
                    spoken.append((npc, line))

        return spoken
