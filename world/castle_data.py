"""Engine-agnostic split-level interior layout, collision, and interaction zones for Crownwatch Castle.

The castle is far bigger on the inside than its compact overworld keep. The plan follows a classic
throne-hall layout: a red-carpeted entry hall with a central grand stair up to the raised Throne
Gallery, flanked by West and East wings. Each wing has an *up* stair and a *down* stair:

    West up   -> Barracks & Training Yard   (y = +4)  guards, bunks, practice dummies
    West down -> Castle Undercroft          (y = -4)  dark cellar, sealed tomb door (future dungeon)
    East up   -> The Crown & Tankard        (y = +4)  small drinks-only tavern (no lodging)
    East down -> Undercroft Market          (y = -4)  castle merchants (armor, trinkets, potions, arms)

Every level is laid out side by side (never stacked), so a plain 2D `sample_ground(x, z)` is exact,
the isometric camera never looks through a ceiling, and the walkable space is simply a union of
axis-aligned `WalkRect`s (flat floors or ramps). Collision projects the player back onto that union,
then pushes out of furniture AABBs and NPC bodies.

What the frontier forts have built here (`core/crown_seat.py`) comes on top: `apply_seat` adds the wings' furniture,
keepers and envoys and shuts a looted stall. The scene is built from the same state, so call it before building one.

Performance: this module is pure data (built eagerly, ~zero cost). The 3D `CastleScene` is created
lazily by `ZoneSpec.scene_factory` on entry and destroyed on exit.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from assets.npcs.townsfolk import TownsfolkNPC
from core.currency import COPPER_PER_SILVER, Currency
from core.economy import NPC_PURSE_SCALE
from world.castle_wings import GARDEN_DOOR, standing, wing_npcs, wing_obstacles

# --- Floor levels -----------------------------------------------------------------------------------------
MAIN_Y: float = 0.0
GALLERY_Y: float = 2.0
UPPER_Y: float = 4.0
LOWER_Y: float = -4.0
ROOM_CEIL_H: float = 14.0  # floor-to-ceiling for every region (isometric-only camera needs the headroom)

# Entry hall footprint (kept for the legacy constant names used by tests / tooling)
CASTLE_HALF_X: float = 22.0
CASTLE_HALF_Z: float = 20.0
CASTLE_CEIL_Y: float = GALLERY_Y + ROOM_CEIL_H  # 16.0: shared ceiling over hall, wings & gallery

CASTLE_ENTRY_SPAWN: tuple[float, float, float] = (0.0, -16.2, 0.0)
CASTLE_EXIT_POS: tuple[float, float] = (0.0, -19.0)

# Interaction anchors
SEALED_DOOR_POS: tuple[float, float] = (-47.2, -2.0)   # far West wall of the Undercroft (Catacombs gate)
CATACOMBS_RETURN_SPAWN: tuple[float, float, float] = (-44.8, -2.0, 90.0)  # back in the Undercroft, facing East
TERRACE_DOOR: tuple[float, float] = (30.0, 23.0)  # East wall of the tavern
TERRACE_RETURN: tuple[float, float, float] = (28.6, 23.0, -90.0)
THRONE_POS: tuple[float, float] = (0.0, 13.6)  # centre of the shared dais (King and Queen sit either side)
KING_THRONE_X: float = -1.8
QUEEN_THRONE_X: float = 1.8
THRONE_DAIS_HALF_X: float = 3.4
# Palace guards at the far sides of the dais: (x, z, inward_sign) - they face the hall (-Z)
GUARD_SPOTS: tuple[tuple[float, float, float], ...] = ((-5.4, 14.0, 1.0), (5.4, 14.0, -1.0))
# Braziers flanking the front of the dais
BRAZIER_SPOTS: tuple[tuple[float, float], ...] = ((-4.2, 12.0), (4.2, 12.0))
BAR_TAPS: tuple[tuple[str, float, float], ...] = (
    # (drink_id, x, z) along the front of the tavern bar counter
    ("pale_ale", 13.5, 27.4),
    ("honey_mead", 17.0, 27.4),
    ("black_stout", 24.5, 27.4),
)


@dataclass(frozen=True)
class WalkRect:
    """Walkable axis-aligned floor patch. Ramps interpolate `y0 -> y1` along `ramp_axis` over `[a0, a1]`."""

    region: str
    min_x: float
    max_x: float
    min_z: float
    max_z: float
    y0: float
    y1: float | None = None
    ramp_axis: str = ""  # "" (flat) | "x" | "z"
    a0: float = 0.0
    a1: float = 0.0

    def contains(self, x: float, z: float, inset: float = 0.0) -> bool:
        return (self.min_x + inset) <= x <= (self.max_x - inset) and (self.min_z + inset) <= z <= (self.max_z - inset)

    def height(self, x: float, z: float) -> float:
        if not self.ramp_axis or self.y1 is None:
            return self.y0
        a = x if self.ramp_axis == "x" else z
        t = (a - self.a0) / (self.a1 - self.a0) if abs(self.a1 - self.a0) > 1e-6 else 0.0
        t = max(0.0, min(1.0, t))
        return self.y0 + (self.y1 - self.y0) * t


@dataclass(frozen=True)
class CastleRoom:
    """Display region used for camera bounds, lighting profile, and entry toasts."""

    region: str
    label: str
    min_x: float
    max_x: float
    min_z: float
    max_z: float
    floor_y: float


@dataclass(frozen=True)
class CastleDrink:
    """A drink poured at the Crown & Tankard: a small heal plus an optional short timed buff."""

    drink_id: str
    name: str
    price_copper: int
    heal_hp: int
    buff_name: str = ""
    buff_seconds: float = 0.0
    regen_tick_hp: int = 0
    damage_bonus: int = 0
    speed_multiplier: float = 1.0
    blurb: str = ""


CASTLE_DRINKS: dict[str, CastleDrink] = {
    "pale_ale": CastleDrink(
        "pale_ale", "Crownwatch Pale Ale", 12, heal_hp=12,
        blurb="A crisp, honest pint brewed for the garrison.",
    ),
    "honey_mead": CastleDrink(
        "honey_mead", "Spiced Honey Mead", 30, heal_hp=8,
        buff_name="Mead Warmth", buff_seconds=120.0, regen_tick_hp=2,
        blurb="Clove and wildflower honey; warms you for a good while.",
    ),
    "black_stout": CastleDrink(
        "black_stout", "Garrison Black Stout", 45, heal_hp=6,
        buff_name="Stout Courage", buff_seconds=180.0, damage_bonus=2,
        blurb="Thick as tar and twice as bold. Soldiers swear by it.",
    ),
}

# --- Rooms (camera bounds & lighting) -----------------------------------------------------------------------
ROOMS: tuple[CastleRoom, ...] = (
    CastleRoom("gallery", "Throne Gallery", -8.0, 8.0, 0.0, 16.0, GALLERY_Y),
    CastleRoom("west_wing", "Great Hall", -22.0, -10.0, -20.0, 8.0, MAIN_Y),
    CastleRoom("east_wing", "Great Hall", 10.0, 22.0, -20.0, 8.0, MAIN_Y),
    CastleRoom("hall", "Great Hall", -22.0, 22.0, -20.0, -6.0, MAIN_Y),
    CastleRoom("barracks", "Barracks & Training Yard", -36.0, -10.0, 16.0, 34.0, UPPER_Y),
    CastleRoom("tavern", "The Crown & Tankard", 10.0, 30.0, 16.0, 30.0, UPPER_Y),
    CastleRoom("undercroft", "Castle Undercroft", -48.0, -30.0, -14.0, 10.0, LOWER_Y),
    CastleRoom("market", "Undercroft Market", 30.0, 48.0, -14.0, 10.0, LOWER_Y),
)
ROOM_BY_ID: dict[str, CastleRoom] = {r.region: r for r in ROOMS}

# --- Walkable union -------------------------------------------------------------------------------------------
# Connected patches overlap by >= 1.0u so the radius-inset union never leaves a seam at a doorway.
WALK_RECTS: tuple[WalkRect, ...] = (
    # Ground floor: entry hall + both wings (one open U around the central stair block)
    WalkRect("hall", -22.0, 22.0, -20.0, -6.0, MAIN_Y),
    WalkRect("west_wing", -22.0, -10.0, -20.0, 8.0, MAIN_Y),
    WalkRect("east_wing", 10.0, 22.0, -20.0, 8.0, MAIN_Y),
    # Central grand stair -> raised Throne Gallery
    WalkRect("grand_stair", -4.0, 4.0, -7.0, 1.0, MAIN_Y, GALLERY_Y, "z", -6.0, 0.0),
    WalkRect("gallery", -8.0, 8.0, 0.0, 16.0, GALLERY_Y),
    # Balustraded terraces flanking the grand stair (on top of the arcaded facade, like a royal loggia)
    WalkRect("gallery", -8.0, -4.0, -6.0, 1.0, GALLERY_Y),
    WalkRect("gallery", 4.0, 8.0, -6.0, 1.0, GALLERY_Y),
    # West: up -> Barracks, down -> Undercroft
    WalkRect("barracks_stair", -20.0, -15.0, 7.0, 17.0, MAIN_Y, UPPER_Y, "z", 8.0, 16.0),
    WalkRect("barracks", -36.0, -10.0, 16.0, 34.0, UPPER_Y),
    WalkRect("undercroft_stair", -31.0, -21.0, -2.0, 3.0, MAIN_Y, LOWER_Y, "x", -22.0, -30.0),
    WalkRect("undercroft", -48.0, -30.0, -14.0, 10.0, LOWER_Y),
    # East: up -> Tavern, down -> Market
    WalkRect("tavern_stair", 15.0, 20.0, 7.0, 17.0, MAIN_Y, UPPER_Y, "z", 8.0, 16.0),
    WalkRect("tavern", 10.0, 30.0, 16.0, 30.0, UPPER_Y),
    WalkRect("market_stair", 21.0, 31.0, -2.0, 3.0, MAIN_Y, LOWER_Y, "x", 22.0, 30.0),
    WalkRect("market", 30.0, 48.0, -14.0, 10.0, LOWER_Y),
)

STAIR_REGIONS: dict[str, tuple[str, str]] = {
    # stair walk-rect -> (lower room, upper room) used for camera framing while on the steps
    "grand_stair": ("hall", "gallery"),
    "barracks_stair": ("west_wing", "barracks"),
    "undercroft_stair": ("west_wing", "undercroft"),
    "tavern_stair": ("east_wing", "tavern"),
    "market_stair": ("east_wing", "market"),
}

# Solid furniture / masonry AABBs (min_x, max_x, min_z, max_z, floor_y). Only collide on their own level.
OBSTACLES: tuple[tuple[float, float, float, float, float], ...] = (
    # Entry hall pillars flanking the carpet
    (-9.0, -8.0, -17.0, -16.0, MAIN_Y), (8.0, 9.0, -17.0, -16.0, MAIN_Y),
    (-9.0, -8.0, -11.0, -10.0, MAIN_Y), (8.0, 9.0, -11.0, -10.0, MAIN_Y),
    # Terrace balustrades: front edge over the hall and inner edge over the stair well
    (-8.0, -4.0, -6.0, -5.75, GALLERY_Y), (4.0, 8.0, -6.0, -5.75, GALLERY_Y),
    (-4.25, -4.0, -6.0, 0.0, GALLERY_Y), (4.0, 4.25, -6.0, 0.0, GALLERY_Y),
    # Throne dais (King & Queen), flanking braziers and the two palace guards
    (-THRONE_DAIS_HALF_X, THRONE_DAIS_HALF_X, 12.8, 15.6, GALLERY_Y),
    (-4.8, -3.6, 11.4, 12.6, GALLERY_Y), (3.6, 4.8, 11.4, 12.6, GALLERY_Y),
    (-5.9, -4.9, 13.65, 14.35, GALLERY_Y), (4.9, 5.9, 13.65, 14.35, GALLERY_Y),
    # Barracks: bunk rows along the North wall, weapon racks, officer's desk, practice dummies, targets
    (-35.0, -33.0, 26.0, 33.4, UPPER_Y),
    (-31.0, -29.0, 26.0, 33.4, UPPER_Y),
    (-27.0, -25.0, 26.0, 33.4, UPPER_Y),
    (-23.0, -21.0, 26.0, 33.4, UPPER_Y),
    (-35.6, -35.0, 17.0, 23.0, UPPER_Y),
    (-14.6, -11.4, 30.6, 32.0, UPPER_Y),
    (-28.4, -27.6, 19.6, 20.4, UPPER_Y), (-24.4, -23.6, 19.6, 20.4, UPPER_Y), (-20.4, -19.6, 19.6, 20.4, UPPER_Y),
    # Tavern: bar counter (North), kegs, three round tables
    (11.0, 27.0, 28.0, 29.0, UPPER_Y),
    (27.8, 29.6, 26.2, 29.6, UPPER_Y),
    (12.8, 14.4, 20.0, 21.6, UPPER_Y), (18.2, 19.8, 21.2, 22.8, UPPER_Y), (23.6, 25.2, 20.0, 21.6, UPPER_Y),
    # Undercroft: barrel & crate stacks, wine racks, sarcophagus slab
    (-46.0, -43.0, 6.0, 9.4, LOWER_Y),
    (-35.0, -32.0, -13.4, -10.0, LOWER_Y),
    (-46.6, -44.6, -13.4, -8.6, LOWER_Y),
    (-39.4, -36.6, -1.2, 1.2, LOWER_Y),
    # Market: four stall counters (two West-facing rows) and a central crate well
    (33.0, 37.0, 5.0, 6.0, LOWER_Y), (41.0, 45.0, 5.0, 6.0, LOWER_Y),
    (33.0, 37.0, -11.0, -10.0, LOWER_Y), (41.0, 45.0, -11.0, -10.0, LOWER_Y),
    (38.2, 39.8, -2.4, -0.6, LOWER_Y),
    # Exit & Catacombs Gate door standoffs + grand stair newels + throne candelabras + tavern hearth
    (-1.6, 1.6, -20.0, -19.70, MAIN_Y),
    (-48.0, -47.66, -1.6, 1.6, LOWER_Y),
    (-4.4, -3.8, -6.4, -5.8, MAIN_Y), (3.8, 4.4, -6.4, -5.8, MAIN_Y),
    (-6.6, -5.8, 12.6, 13.4, GALLERY_Y), (5.8, 6.6, 12.6, 13.4, GALLERY_Y),
    (8.0, 11.0, 21.0, 25.0, UPPER_Y),  # the hearth, on into the West wall so that the way out is the room
)


def _merchant(
    npc_id: str,
    name: str,
    title: str,
    shop_id: str,
    x: float,
    z: float,
    facing: float,
    robe: tuple[int, int, int],
    accent: tuple[int, int, int],
    hair: tuple[int, int, int],
    hair_style: str,
    purse_silver: int,
    lines: tuple[str, ...],
) -> TownsfolkNPC:
    return TownsfolkNPC(
        npc_id=npc_id,
        name=name,
        title=title,
        role="merchant",
        zone="castle",
        x=x,
        y=LOWER_Y,
        z=z,
        facing_deg=facing,
        robe_primary_rgb=robe,
        robe_accent_rgb=accent,
        hair_rgb=hair,
        hair_style=hair_style,
        shop_id=shop_id,
        purse=Currency(total_copper=purse_silver * COPPER_PER_SILVER * NPC_PURSE_SCALE),
        dialogue_lines=lines,
    )


def make_castle_npcs() -> list[TownsfolkNPC]:
    """Castle residents: 4 Undercroft merchants, the tavern keeper, and 3 garrison soldiers."""
    merchants = [
        _merchant(
            "castle_armorer_brannoc", "Brannoc", "Castle Armorer", "faire_armor", 35.0, 7.0, 180.0,
            (82, 86, 96), (196, 160, 82), (54, 40, 30), "parted", 140,
            (
                "Garrison-grade plate and mail, fitted right here beneath the keep.",
                "Every buckle on my rack has stood a winter watch on the walls.",
            ),
        ),
        _merchant(
            "castle_jeweler_ysolde", "Ysolde", "Court Jeweler", "faire_trinkets", 43.0, 7.0, 180.0,
            (92, 40, 108), (230, 196, 96), (224, 196, 140), "bun", 120,
            (
                "Amulets once worn at court; a few still hum with old wards.",
                "The lords upstairs never miss what slips down here to my case.",
            ),
        ),
        _merchant(
            "castle_apothecary_odo", "Brother Odo", "Infirmary Apothecary", "faire_apothecary", 35.0, -12.0, 0.0,
            (60, 96, 70), (214, 196, 140), (120, 108, 96), "parted", 80,
            (
                "The infirmary brews more draughts than the garrison drinks. You're welcome to the surplus.",
                "Keep a potion on your belt before you go poking at that sealed door.",
            ),
        ),
        _merchant(
            "castle_quartermaster_hale", "Quartermaster Hale", "Arms Quartermaster", "faire_weapons", 43.0, -12.0, 0.0,
            (110, 40, 40), (210, 206, 196), (30, 26, 24), "parted", 110,
            (
                "Surplus steel from the armory. Swords, axes, the odd zweihander.",
                "Sign nothing, ask nothing; the captain likes his ledgers tidy.",
            ),
        ),
    ]
    staff = [
        TownsfolkNPC(
            npc_id="castle_barkeep_marta", name="Marta", title="Keeper of the Crown & Tankard",
            role="artisan", zone="castle", x=21.0, y=UPPER_Y, z=29.4, facing_deg=180.0,
            robe_primary_rgb=(128, 74, 44), robe_accent_rgb=(236, 220, 186), hair_rgb=(168, 70, 40),
            hair_style="braid",
            dialogue_lines=(
                "No beds up here, love. Just honest drink. Step up to a tap and name your poison.",
                "The ale's for thirst, the mead's for warmth, and the stout's for courage.",
                "Guards drink half price. You are not a guard.",
            ),
        ),
        TownsfolkNPC(
            npc_id="castle_captain_aldric", name="Captain Aldric", title="Captain of the Watch",
            role="guard", zone="castle", x=-13.0, y=UPPER_Y, z=29.2, facing_deg=180.0,
            robe_primary_rgb=(52, 62, 104), robe_accent_rgb=(214, 178, 74), hair_rgb=(150, 146, 140),
            hair_style="parted",
            dialogue_lines=(
                "Crownwatch has never fallen. Not while I hold the watch roster.",
                "Something stirs behind that sealed door in the undercroft. We keep it shut for a reason.",
                "If you're handy with a blade, the dummies won't mind the practice.",
            ),
        ),
        TownsfolkNPC(
            npc_id="castle_sergeant_bryn", name="Sergeant Bryn", title="Drill Sergeant",
            role="guard", zone="castle", x=-24.0, y=UPPER_Y, z=22.6, facing_deg=180.0,
            robe_primary_rgb=(120, 36, 40), robe_accent_rgb=(180, 182, 190), hair_rgb=(40, 30, 24),
            hair_style="shoulder",
            dialogue_lines=(
                "Feet apart! Guard up! Strike! Again!",
                "Recruits hit the straw dummies; veterans hit the recruits.",
            ),
        ),
        TownsfolkNPC(
            npc_id="castle_guard_pell", name="Pell", title="Castle Guard",
            role="guard", zone="castle", x=-12.6, y=MAIN_Y, z=4.6, facing_deg=-90.0,
            robe_primary_rgb=(52, 62, 104), robe_accent_rgb=(180, 182, 190), hair_rgb=(196, 156, 92),
            hair_style="parted",
            dialogue_lines=(
                "Barracks are up these stairs. The cellar's down the west passage; mind the dark.",
                "Market's under the east wing, tavern's above it. Up the stair the King and Queen hold court; speak softly before the throne.",
            ),
        ),
    ]
    return merchants + staff


class CastleWorldData:
    """Split-level Crownwatch Castle: walkable rect union, furniture collision, NPCs, and [F] anchors."""

    def __init__(self) -> None:
        self.name: str = "Crownwatch Castle"
        self.exit_pos: tuple[float, float] = CASTLE_EXIT_POS
        self.residents: list[TownsfolkNPC] = make_castle_npcs()
        self.npcs: list[TownsfolkNPC] = list(self.residents)
        self.walk_rects: tuple[WalkRect, ...] = WALK_RECTS
        self.obstacles: tuple[tuple[float, float, float, float, float], ...] = OBSTACLES
        self.wings: dict[str, str] = {}                              # wing_id -> state (`CrownSeat.state_of`)
        self.envoys: dict[str, tuple[int, int, int]] = {}            # site_id -> colour of its standard
        self.terrace: bool = False                                   # the tavern's terrace is built (`world/castle_terrace.py`)

    def apply_seat(self, wings: dict[str, str], envoys: dict[str, tuple[str, tuple[int, int, int]]], shut_merchant: str = "",
                   terrace: bool = False) -> None:
        """Furnish the castle for the wings' states and the envoys present (`envoys`: site_id -> (fort name, colour))."""
        self.terrace = bool(terrace)
        self.wings = dict(wings)
        self.envoys = {sid: rgb for sid, (_name, rgb) in envoys.items()}
        self.obstacles = OBSTACLES + tuple(wing_obstacles(wings))
        self.npcs = [n for n in self.residents if n.npc_id != shut_merchant]
        self.npcs += wing_npcs(wings, {sid: name for sid, (name, _rgb) in envoys.items()})

    # ---- queries -------------------------------------------------------------------------------------------
    @property
    def merchants(self) -> list[TownsfolkNPC]:
        """Every stallkeeper of the castle, also one whose stall is shut for now."""
        return [n for n in self.residents if n.shop_id]

    def walk_rect_at(self, x: float, z: float) -> WalkRect | None:
        """First walk patch containing (x, z); stair patches win so ramp heights stay continuous."""
        best: WalkRect | None = None
        for r in self.walk_rects:
            if r.contains(x, z):
                if r.ramp_axis:
                    return r
                if best is None:
                    best = r
        return best

    def region_at(self, x: float, z: float) -> str:
        """Room id for camera/lighting (stairs report their own walk-rect id)."""
        r = self.walk_rect_at(x, z)
        return r.region if r is not None else "hall"

    def light_profile(self, x: float, z: float) -> str:
        """`"dark"` deep in the Undercroft, `"warm"` in the tavern/market, else `"stone"`. Working masons light their end."""
        reg = self.region_at(x, z)
        if reg == "undercroft" and z > 1.0 and self.wings.get("masons") == "working":
            return "stone"
        if reg in ("undercroft", "undercroft_stair"):
            return "dark"
        if reg in ("tavern", "market", "tavern_stair", "market_stair"):
            return "warm"
        return "stone"

    def sample_ground(self, x: float, z: float, current_y: float | None = None) -> tuple[float, bool]:
        r = self.walk_rect_at(x, z)
        if r is None:
            return MAIN_Y, False
        return r.height(x, z), False

    def _project_walkable(self, x: float, z: float, inset: float) -> tuple[float, float]:
        """Nearest point to (x, z) inside the radius-inset walkable union (slides cleanly along walls)."""
        best_d = float("inf")
        bx, bz = x, z
        for r in self.walk_rects:
            cx = max(r.min_x + inset, min(r.max_x - inset, x))
            cz = max(r.min_z + inset, min(r.max_z - inset, z))
            d = (cx - x) ** 2 + (cz - z) ** 2
            if d < best_d:
                best_d, bx, bz = d, cx, cz
                if d == 0.0:
                    break
        return bx, bz

    def resolve_collisions(
        self,
        x: float,
        z: float,
        player_radius: float = 0.36,
        y: float | None = None,
    ) -> tuple[float, float]:
        r = player_radius
        if y is None:
            y = self.sample_ground(x, z)[0]
        x, z = self._project_walkable(x, z, r)

        for (mnx, mxx, mnz, mxz, fy) in self.obstacles:
            if y < fy - 0.8 or y > fy + 3.2:
                continue
            nx = max(mnx, min(mxx, x))
            nz = max(mnz, min(mxz, z))
            dx, dz = x - nx, z - nz
            d2 = dx * dx + dz * dz
            if d2 >= r * r:
                continue
            if d2 > 1e-9:
                d = math.sqrt(d2)
                x = nx + dx / d * r
                z = nz + dz / d * r
            else:
                # Center inside the box: exit through the nearest face
                exits = ((x - mnx, -1.0, 0.0), (mxx - x, 1.0, 0.0), (z - mnz, 0.0, -1.0), (mxz - z, 0.0, 1.0))
                dist, ux, uz = min(exits, key=lambda e: e[0])
                x += ux * (dist + r)
                z += uz * (dist + r)

        for npc in self.npcs:
            if y < npc.y - 0.8 or y > npc.y + 3.2:
                continue
            dx, dz = x - npc.x, z - npc.z
            d = math.hypot(dx, dz)
            min_d = r + 0.42
            if 1e-6 < d < min_d:
                x = npc.x + dx / d * min_d
                z = npc.z + dz / d * min_d

        return self._project_walkable(x, z, r)

    def resolve_collisions_3d(self, x: float, z: float, current_y: float, player_radius: float = 0.36) -> tuple[float, float]:
        return self.resolve_collisions(x, z, player_radius=player_radius, y=current_y)

    # ---- interaction anchors -------------------------------------------------------------------------------
    def is_near_exit(self, px: float, pz: float, radius: float = 2.35) -> bool:
        dx = px - self.exit_pos[0]
        dz = pz - self.exit_pos[1]
        return (dx * dx + dz * dz) <= (radius * radius)

    def find_nearby_npc(self, px: float, pz: float, py: float | None = None, radius: float = 2.8) -> TownsfolkNPC | None:
        if py is None:
            py = self.sample_ground(px, pz)[0]
        best: TownsfolkNPC | None = None
        best_d2 = radius * radius
        for npc in self.npcs:
            if abs(npc.y - py) > 1.5:
                continue
            d2 = (px - npc.x) ** 2 + (pz - npc.z) ** 2
            if d2 <= best_d2:
                best, best_d2 = npc, d2
        return best

    def find_nearby_tap(self, px: float, pz: float, radius: float = 1.5) -> CastleDrink | None:
        best: CastleDrink | None = None
        best_d2 = radius * radius
        for drink_id, tx, tz in BAR_TAPS:
            d2 = (px - tx) ** 2 + (pz - tz) ** 2
            if d2 <= best_d2:
                best, best_d2 = CASTLE_DRINKS[drink_id], d2
        return best

    def is_near_sealed_door(self, px: float, pz: float, radius: float = 2.6) -> bool:
        return math.hypot(px - SEALED_DOOR_POS[0], pz - SEALED_DOOR_POS[1]) <= radius

    def is_near_garden_door(self, px: float, pz: float, radius: float = 1.7) -> bool:
        """By the postern to the Royal Garden, once the garden is open."""
        return standing(self.wings.get("garden", "none")) and math.hypot(px - GARDEN_DOOR[0], pz - GARDEN_DOOR[1]) <= radius

    def is_near_terrace_door(self, px: float, pz: float, radius: float = 2.0) -> bool:
        """By the tavern's door to its terrace, once the masons have built it."""
        return self.terrace and math.hypot(px - TERRACE_DOOR[0], pz - TERRACE_DOOR[1]) <= radius

    def is_near_throne(self, px: float, pz: float, radius: float = 2.6) -> bool:
        return math.hypot(px - THRONE_POS[0], pz - THRONE_POS[1]) <= radius

    # ---- camera --------------------------------------------------------------------------------------------
    def _room_bounds(self, room: CastleRoom, open_south_to_hall: bool = False) -> tuple[float, float, float, float, float]:
        min_z = room.min_z
        if open_south_to_hall:
            # Gallery balustrade overlooks the entry hall: let the camera hang back over the open hall.
            min_z = ROOM_BY_ID["hall"].min_z
        return (
            room.min_x + 0.65,
            room.max_x - 0.65,
            min_z + 0.65,
            room.max_z - 0.65,
            room.floor_y + ROOM_CEIL_H - 0.45,
        )

    def camera_bounds_for_pos(self, px: float, py: float, pz: float) -> tuple[float, float, float, float, float]:
        """Keep the indoor camera inside the current room, stair corridor, or open hall bay (no wall clipping)."""
        reg = self.region_at(px, pz)
        if reg == "grand_stair":
            # Open stair in the middle of the hall: frame from the hall, then from the gallery near the top.
            if py > 0.5 * (MAIN_Y + GALLERY_Y):
                return self._room_bounds(ROOM_BY_ID["gallery"], open_south_to_hall=True)
            return self._room_bounds(ROOM_BY_ID["hall"])
        if reg in STAIR_REGIONS:
            lower, upper = STAIR_REGIONS[reg]
            rect = next(r for r in self.walk_rects if r.region == reg)
            ceil = min(ROOM_BY_ID[lower].floor_y, ROOM_BY_ID[upper].floor_y) + ROOM_CEIL_H - 0.45
            return (rect.min_x + 0.55, rect.max_x - 0.55, rect.min_z + 0.55, rect.max_z - 0.55, ceil)
        if reg == "gallery":
            # The gallery balustrade overlooks the entry hall: the camera may hang back over the open hall.
            return self._room_bounds(ROOM_BY_ID["gallery"], open_south_to_hall=True)
        return self._room_bounds(ROOM_BY_ID.get(reg, ROOM_BY_ID["hall"]))

    def room_label(self, px: float, pz: float) -> str:
        reg = self.region_at(px, pz)
        room = ROOM_BY_ID.get(reg)
        return room.label if room is not None else ""
