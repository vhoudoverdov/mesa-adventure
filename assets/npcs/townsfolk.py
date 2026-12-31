"""Static Townsfolk NPC taxonomy (Librarians, Town Clerics, etc. — stationary civic NPCs distinct from Explorers)."""
from __future__ import annotations

from dataclasses import dataclass, field
import zlib

from core.currency import COPPER_PER_SILVER, Currency
from core.economy import NPC_PURSE_SCALE

TOWNSFOLK_CATEGORY: str = "townsfolk"
TOWNSFOLK_ROLES: tuple[str, ...] = (
    "librarian",
    "cleric",
    "merchant",
    "artisan",
    "guard",
)

EYE_SCLERA_RGB: tuple[int, int, int] = (242, 240, 236)
NATURAL_EYE_COLORS: tuple[tuple[int, int, int], ...] = (
    (36, 26, 22),     # dark espresso
    (78, 48, 30),     # warm brown
    (118, 86, 46),    # amber hazel
    (54, 108, 66),    # forest green
    (84, 114, 78),    # sage hazel
    (66, 106, 148),   # steel blue
    (54, 126, 184),   # clear sky blue
)


def resolve_eye_rgb(
    seed_key: str,
    eye_rgb: tuple[int, int, int] | None = None,
) -> tuple[int, int, int]:
    """Return an explicit iris RGB or pick a deterministic natural eye color from `seed_key`."""
    if eye_rgb is not None:
        return eye_rgb
    idx = zlib.crc32(seed_key.encode("utf-8")) % len(NATURAL_EYE_COLORS)
    return NATURAL_EYE_COLORS[idx]


@dataclass
class TownsfolkNPC:
    """Stationary humanoid town/building NPC with a dedicated civic or service role.

    Unlike roaming Explorers (`mmo_sim.py`), Townsfolk NPCs do not wander across biomes,
    gather resources, or engage in wilderness exploration — they remain at their post
    (e.g. Librarians in Crownwatch Library, Town Clerics who heal in town).
    """

    npc_id: str
    name: str
    title: str
    role: str
    zone: str
    x: float
    y: float
    z: float
    facing_deg: float
    robe_primary_rgb: tuple[int, int, int]
    robe_accent_rgb: tuple[int, int, int]
    hair_rgb: tuple[int, int, int]
    hair_style: str = "parted"  # "parted" | "bun" | "shoulder" | "braid"
    skin_rgb: tuple[int, int, int] = (232, 198, 168)
    held_item: str = "none"  # "book" | "staff" | "none"
    book_rgb: tuple[int, int, int] = (142, 42, 46)
    dialogue_lines: tuple[str, ...] = ()
    can_cast_restorative: bool = False
    shop_id: str = ""
    purse: Currency = field(default_factory=Currency)
    stationary: bool = True
    faction: str = "friendly"
    category: str = TOWNSFOLK_CATEGORY
    eye_rgb: tuple[int, int, int] | None = None
    pelt: str = "tawny"  # clanfolk only: which animal they wear, and how
    pelt_cut: str = "drape"
    seated: bool = False  # sitting at a trail card table (`main._start_overworld_cards_table`)

    # Runtime speech bubble state
    chat_text: str = ""
    chat_until: float = 0.0
    _line_idx: int = 0

    def next_dialogue_line(self) -> str:
        """Return the next dialogue line for this NPC in round-robin order."""
        if not self.dialogue_lines:
            return f"Greetings, traveler. I am {self.name}."
        line = self.dialogue_lines[self._line_idx % len(self.dialogue_lines)]
        self._line_idx += 1
        return line


def make_crownwatch_librarians() -> list[TownsfolkNPC]:
    """Build the 4 stationary Librarian NPCs populating Crownwatch Library.

    All four wear long red and/or blue scholarly robes, carry a bound book in one hand,
    and have distinct hairstyles and hair colors.
    """
    return [
        TownsfolkNPC(
            npc_id="lib_aldous",
            name="Archivist Aldous",
            title="Head Librarian",
            role="librarian",
            zone="library",
            x=-2.1,
            y=0.0,
            z=8.4,
            facing_deg=140.0,
            robe_primary_rgb=(148, 38, 44),    # deep crimson robe
            robe_accent_rgb=(214, 174, 72),    # gold scholar trim
            hair_rgb=(204, 208, 214),          # silver-gray hair
            hair_style="parted",
            skin_rgb=(234, 202, 174),
            held_item="book",
            book_rgb=(42, 74, 146),
            dialogue_lines=(
                "The World History Chronicle on the central lectern records every notable deed since dawn.",
                "Step softly between the stacks — some of these folios predate Crownwatch itself.",
                "We keep meticulous ledgers of trade, travel, and tavern tales alike.",
            ),
        ),
        TownsfolkNPC(
            npc_id="lib_mirabel",
            name="Lorekeeper Mirabel",
            title="Librarian",
            role="librarian",
            zone="library",
            x=-6.8,
            y=0.0,
            z=-4.6,
            facing_deg=78.0,
            robe_primary_rgb=(42, 78, 154),    # royal sapphire-blue robe
            robe_accent_rgb=(232, 220, 188),   # cream parchment trim
            hair_rgb=(114, 66, 38),            # warm chestnut hair
            hair_style="bun",
            skin_rgb=(226, 190, 158),
            held_item="book",
            book_rgb=(156, 44, 46),
            dialogue_lines=(
                "Cataloging herbariums from Emerald Valley and Lantern Fen takes all afternoon.",
                "Have you consulted the Chronicle today? Explorers have been remarkably busy.",
                "Blue robes for the catalogers, red for the archivists — though plenty of us wear both.",
            ),
        ),
        TownsfolkNPC(
            npc_id="lib_corvus",
            name="Scribe Corvus",
            title="Librarian",
            role="librarian",
            zone="library",
            x=7.4,
            y=0.0,
            z=1.2,
            facing_deg=-105.0,
            robe_primary_rgb=(36, 56, 114),    # deep navy-blue robe
            robe_accent_rgb=(156, 42, 46),     # crimson-red scholar stole
            hair_rgb=(30, 28, 36),             # dark raven-black hair
            hair_style="shoulder",
            skin_rgb=(214, 178, 148),
            held_item="book",
            book_rgb=(54, 116, 74),
            dialogue_lines=(
                "I'm cross-referencing arcane spell ranks — Apprentice, Adept, Archmage, and Wizard.",
                "No monsters ever set foot in this hall; Crownwatch keeps the archive strictly peaceful.",
                "If you spot an Undead Cleric in the Sunken Sun Tomb, do bring back notes on their vestments.",
            ),
        ),
        TownsfolkNPC(
            npc_id="lib_isolde",
            name="Curator Isolde",
            title="Librarian",
            role="librarian",
            zone="library",
            x=6.8,
            y=0.0,
            z=11.8,
            facing_deg=-145.0,
            robe_primary_rgb=(126, 34, 52),    # burgundy-red robe
            robe_accent_rgb=(54, 96, 168),     # cobalt-blue stole & cuffs
            hair_rgb=(172, 78, 38),            # auburn-copper hair
            hair_style="braid",
            skin_rgb=(238, 206, 180),
            held_item="book",
            book_rgb=(184, 134, 54),
            dialogue_lines=(
                "I love watching the north window shift from daylight to starlight while I mend bindings.",
                "Four librarians is barely enough to keep every map and bestiary volume in order!",
                "Town Clerics often borrow our restorative treatises before heading back to the square.",
            ),
        ),
    ]


def make_crownwatch_temple_cleric() -> TownsfolkNPC:
    """Build the stationary blue-robed Town Cleric inside Crownwatch Temple."""
    return TownsfolkNPC(
        npc_id="cleric_aldric",
        name="Brother Aldric",
        title="Town Cleric",
        role="cleric",
        zone="temple",
        x=0.0,
        y=0.0,
        z=5.0,
        facing_deg=180.0,
        robe_primary_rgb=(42, 86, 174),    # serene royal-blue clerical robe (unarmored)
        robe_accent_rgb=(236, 240, 250),   # crisp white-silver clerical stole & cuffs
        hair_rgb=(188, 186, 182),          # warm silver-gray hair
        hair_style="parted",
        skin_rgb=(232, 198, 168),
        held_item="scepter",
        dialogue_lines=(
            "Peace be with you, traveler. Ask anytime if you'd like a Blessing for the road ahead.",
            "Our blue robes honor calm waters and clear skies — no armor is needed in this sanctuary.",
            "Apprentice's Bless will watch over you for ten full minutes wherever your journey leads.",
        ),
        can_cast_restorative=True,
    )


def make_faire_merchants(
    center_x: float,
    center_z: float,
    height_fn,
) -> list[TownsfolkNPC]:
    """Build stationary Merchant NPCs staffing the Grand Merchant Faire between Crownwatch and Dark Forest."""

    def _y(x: float, z: float) -> float:
        return float(height_fn(x, z))

    return [
        TownsfolkNPC(
            npc_id="merchant_garrick",
            name="Master Garrick",
            title="Weapons Merchant",
            role="merchant",
            zone="overworld",
            x=center_x,
            y=_y(center_x, center_z + 5.6),
            z=center_z + 5.6,
            facing_deg=180.0,
            robe_primary_rgb=(138, 34, 46),     # rich burgundy-crimson merchant coat
            robe_accent_rgb=(224, 178, 68),     # warm gilded trim
            hair_rgb=(78, 52, 34),              # dark chestnut hair
            hair_style="parted",
            skin_rgb=(228, 192, 162),
            held_item="none",
            shop_id="faire_weapons",
            purse=Currency(total_copper=100 * COPPER_PER_SILVER * NPC_PURSE_SCALE),  # 100 silver (1g)
            dialogue_lines=(
                "Steel from every corner of the realm — Short Swords, Estocs, Tulwars, even mighty Zweihanders!",
                "Every blade on my rack is balanced, oiled, and ready for the Dark Forest or Sunken Sun Tomb.",
                "Take your time inspecting the racks, traveler. A good sword earns its weight in copper ten times over.",
            ),
        ),
        TownsfolkNPC(
            npc_id="merchant_mireille",
            name="Mireille",
            title="Traveling Apothecary",
            role="merchant",
            zone="overworld",
            x=center_x - 8.5,
            y=_y(center_x - 8.5, center_z - 5.4),
            z=center_z - 5.4,
            facing_deg=0.0,
            robe_primary_rgb=(44, 108, 114),    # deep teal-emerald merchant gown
            robe_accent_rgb=(218, 142, 66),     # saffron-gold brocade
            hair_rgb=(146, 74, 42),             # warm auburn hair
            hair_style="braid",
            skin_rgb=(234, 200, 172),
            held_item="none",
            shop_id="faire_apothecary",
            purse=Currency(total_copper=80 * COPPER_PER_SILVER * NPC_PURSE_SCALE),
            dialogue_lines=(
                "Freshly brewed Minor Healing Draughts, vials, and reagents! Double-click a draught in your pack whenever you take a hit.",
                "We pitch our pavilions here whenever the road between Crownwatch and the Dark Forest clears.",
                "Stock up on red vials before stepping into the Sunken Sun Tomb or Forsaken Chapel!",
            ),
        ),
        TownsfolkNPC(
            npc_id="merchant_sybil",
            name="Madame Sybil",
            title="Fortune Teller",
            role="merchant",
            zone="overworld",
            x=center_x - 11.5,
            y=_y(center_x - 11.5, center_z + 6.45),
            z=center_z + 6.45,
            facing_deg=180.0,
            robe_primary_rgb=(36, 30, 92),      # midnight-indigo mystic robe
            robe_accent_rgb=(236, 196, 74),     # celestial gold starlight trim
            hair_rgb=(196, 192, 210),           # silver-violet hair
            hair_style="shoulder",
            skin_rgb=(224, 188, 162),
            held_item="none",
            purse=Currency(total_copper=45 * COPPER_PER_SILVER * NPC_PURSE_SCALE),
            dialogue_lines=(
                "Peer into the crystal, traveler... I see steel forged in fire and deep chambers beneath the red sands.",
                "The stars shift above the Dark Forest tonight — carry a lucky charm in your pocket before you wander west.",
                "Few step beneath my indigo canopy without learning something they already half-suspected.",
            ),
        ),
        TownsfolkNPC(
            npc_id="merchant_toren",
            name="Toren",
            title="Armor Merchant",
            role="merchant",
            zone="overworld",
            x=center_x + 11.8,
            y=_y(center_x + 11.8, center_z + 5.2),
            z=center_z + 5.2,
            facing_deg=180.0,
            robe_primary_rgb=(156, 46, 44),     # armorer's crimson surcoat
            robe_accent_rgb=(188, 198, 214),    # polished steel-trim collar & cuffs
            hair_rgb=(54, 38, 28),              # dark brown hair
            hair_style="parted",
            skin_rgb=(216, 178, 146),
            held_item="none",
            shop_id="faire_armor",
            purse=Currency(total_copper=150 * COPPER_PER_SILVER * NPC_PURSE_SCALE),  # 150 silver
            dialogue_lines=(
                "Cloth vestments, supple leathers, and forged steel plate — every piece fitted to travel the realm!",
                "Page through my ledger, adventurer: helms, hoods, cuirasses, gambesons, chausses, and greaves all in stock.",
                "Master Garrick sells the steel that strikes; I sell the armor that keeps you standing to strike back!",
            ),
        ),
        TownsfolkNPC(
            npc_id="merchant_vespera",
            name="Vespera",
            title="Trinket Merchant",
            role="merchant",
            zone="overworld",
            x=center_x - 16.0,
            y=_y(center_x - 16.0, center_z - 5.4),
            z=center_z - 5.4,
            facing_deg=0.0,
            robe_primary_rgb=(82, 30, 122),     # dark royal-purple merchant gown
            robe_accent_rgb=(248, 198, 42),     # bold gold trim
            hair_rgb=(36, 28, 48),              # midnight-violet hair
            hair_style="bun",
            skin_rgb=(226, 188, 156),
            held_item="none",
            shop_id="faire_trinkets",
            purse=Currency(total_copper=120 * COPPER_PER_SILVER * NPC_PURSE_SCALE),  # 120 silver
            dialogue_lines=(
                "Step right up! You couldn't miss my pavilion from half a league away — amulets, scarabs, and pocket charms!",
                "Wear one necklace round your throat and tuck one lucky charm in your pocket — tradition says never mix two of a kind!",
                "Mireille brews the phials next door, while I collect every hag stone, nazar, and incantation slip on the road!",
            ),
        ),
        TownsfolkNPC(
            npc_id="merchant_orin",
            name="Cantor Orin",
            title="Magic Weapons Merchant",
            role="merchant",
            zone="overworld",
            x=center_x + 10.5,
            y=_y(center_x + 10.5, center_z - 5.4),
            z=center_z - 5.4,
            facing_deg=0.0,
            robe_primary_rgb=(32, 62, 134),     # deep sapphire-cobalt arcanist robe
            robe_accent_rgb=(128, 224, 255),    # luminous arcane-cyan & silver trim
            hair_rgb=(194, 202, 218),           # silver-white hair
            hair_style="shoulder",
            skin_rgb=(224, 192, 166),
            held_item="none",
            shop_id="faire_magic_weapons",
            purse=Currency(total_copper=120 * COPPER_PER_SILVER * NPC_PURSE_SCALE),  # 120 silver
            dialogue_lines=(
                "Staves of seasoned ash and crystal-crowned cantors' focuses — step inside and weigh the arcane balance!",
                "Every enchanted stave holds finite charges; swing it when full to cast, or let it rest and bring it back to me to recharge.",
                "Even a Simple Wooden Staff has its place in a traveler's pack — light, one-handed, and dependable when magic runs dry.",
            ),
        ),
        TownsfolkNPC(
            npc_id="merchant_vane",
            name="Captain Vane",
            title="Mercenary Recruiter",
            role="merchant",
            zone="overworld",
            x=center_x + 17.8,
            y=_y(center_x + 17.8, center_z - 5.4),
            z=center_z - 5.4,
            facing_deg=0.0,
            robe_primary_rgb=(88, 62, 42),      # weathered leather captain's coat
            robe_accent_rgb=(196, 148, 52),     # brass buckles & crimson trim
            hair_rgb=(64, 58, 52),              # iron-grey hair
            hair_style="parted",
            skin_rgb=(218, 178, 146),
            held_item="none",
            shop_id="faire_mercenaries",
            purse=Currency(total_copper=200 * COPPER_PER_SILVER * NPC_PURSE_SCALE),
            dialogue_lines=(
                "Need steel at your back in the tombs? I broker contracts for Barbarians and Shadow-Rogues alike.",
                "One sworn companion at a time, adventurer — and keep them well-armored, for death in the deep is permanent.",
                "Press [O] once you've signed a contract to outfit your mercenary with weapons and armor from your pack.",
            ),
        ),
    ]


AUCTIONEER_ID: str = "auctioneer_perrin"
# Local offsets from the auction house (Crownwatch townhouse 0): the auctioneer stands just off its front stoop.
AUCTION_HOUSE_OFFSET: tuple[float, float] = (-8.5, -10.0)   # from CROWNWATCH_CENTER
AUCTION_HOUSE_ROT_DEG: float = 90.0                         # door faces +X, onto the main street


def make_hall_auctioneer(x: float, z: float) -> TownsfolkNPC:
    """Auctioneer Perrin Vale, behind the rostrum inside the Crownwatch Auction House hall (`[F]` opens the compact
    menu: Talk / Auctions / Collect; see `core/auction_house.py`)."""
    return TownsfolkNPC(
        npc_id=AUCTIONEER_ID,
        name="Auctioneer Perrin Vale",
        title="Crownwatch Auctioneer",
        role="auctioneer",
        zone="auction_hall",
        x=x,
        y=0.0,
        z=z,
        facing_deg=180.0,
        robe_primary_rgb=(40, 62, 120),     # royal-blue frock coat
        robe_accent_rgb=(226, 182, 74),     # gilt buttons and cuffs
        hair_rgb=(188, 190, 196),           # powdered silver
        hair_style="parted",
        skin_rgb=(230, 196, 166),
        held_item="book",
        book_rgb=(120, 36, 40),             # the lot ledger
        dialogue_lines=(
            "Going once, going twice... every piece on the block is honest steel and honestly appraised!",
            "Bid early or bid late, friend, but mind the clock: when the hour runs out, the gavel falls.",
            "The House keeps a modest cut on a sale and a small deposit to hold your place. Fair is fair.",
            "Savings and guild stakes? Banker Maud keeps those ledgers now, across the street from Hobb's Tannery.",
        ),
    )


# Regulars in the hall's gallery: (npc_id, name, title, x, z, facing, robe, accent, hair, hair_style, line)
_HALL_REGULARS = (
    ("hall_garrick", "Master Garrick", "Collector of Blades", -4.4, 0.6, 20.0, (96, 40, 36), (210, 168, 70), (84, 60, 44), "parted",
     "A good edge is a patient investment. I never bid on the first hour."),
    ("hall_vespera", "Vespera", "Trinket Dealer", 4.6, -1.8, 340.0, (88, 44, 110), (190, 150, 226), (40, 30, 52), "bun",
     "Watch the hour before the gavel. That is when the quiet ones strike."),
    ("hall_toren", "Toren", "Armorer", -4.8, -4.4, 10.0, (62, 74, 92), (170, 178, 190), (110, 84, 60), "shoulder",
     "Steel is steel, but provenance is gold. Ask what a piece has seen."),
)


def make_hall_regulars() -> list[TownsfolkNPC]:
    """Three of the House's named bidders, standing in the gallery of the auction hall."""
    out: list[TownsfolkNPC] = []
    for nid, name, title, x, z, face, robe, accent, hair, style, line in _HALL_REGULARS:
        out.append(TownsfolkNPC(
            npc_id=nid, name=name, title=title, role="bidder", zone="auction_hall", x=x, y=0.0, z=z, facing_deg=face,
            robe_primary_rgb=robe, robe_accent_rgb=accent, hair_rgb=hair, hair_style=style,
            dialogue_lines=(line,),
        ))
    return out


def make_alpine_residents(
    alpine_x: float,
    alpine_z: float,
    sample_y,
) -> list[TownsfolkNPC]:
    """Create the Hermit Ice-Fisher (Old Halvar) and Star Sanctum astronomer (Astrid) in Alpine Peaks."""
    def _y(px: float, pz: float) -> float:
        return float(sample_y(px, pz))

    hx, hz = 107.0, 101.0
    ax_n, az_n = 148.0, 131.0
    return [
        TownsfolkNPC(
            npc_id="hermit_halvar",
            name="Old Halvar",
            title="Hermit Ice-Fisher",
            role="merchant",
            zone="overworld",
            x=hx,
            y=_y(hx, hz),
            z=hz,
            facing_deg=74.0,
            robe_primary_rgb=(54, 78, 108),     # weathered frost-navy wool parka
            robe_accent_rgb=(218, 224, 232),    # thick snow-white fur trim
            hair_rgb=(224, 228, 236),           # frosty silver-white hair
            hair_style="parted",
            skin_rgb=(222, 184, 158),
            held_item="none",
            shop_id="alpine_hermit",
            purse=Currency(total_copper=60 * COPPER_PER_SILVER * NPC_PURSE_SCALE),
            dialogue_lines=(
                "Pull up a spot by my fire, traveler — the glacial wind bites, and warm coals mend bruised ribs fast!",
                "Best ice-fishing in the realm right off that wooden dock. Just don't wander too far northwest into the deep pines...",
                "Saw massive white tracks up in the far northwest timberline last snowfall. A Yeti Stalker — twice a man's breadth, no weapon needed.",
            ),
        ),
        TownsfolkNPC(
            npc_id="stargazer_astrid",
            name="Astrid",
            title="Star Sanctum Astronomer",
            role="astronomer",
            zone="overworld",
            x=ax_n,
            y=_y(ax_n, az_n),
            z=az_n,
            facing_deg=-45.0,
            robe_primary_rgb=(34, 40, 104),     # deep celestial indigo cloak
            robe_accent_rgb=(242, 198, 72),     # brass & starlight gold trim
            hair_rgb=(212, 178, 114),           # pale honey-gold hair
            hair_style="braid",
            skin_rgb=(234, 204, 178),
            held_item="book",
            book_rgb=(36, 48, 112),
            dialogue_lines=(
                "Welcome to the Star Sanctum! Up here above the timberline, the brass lens catches stars you'd never spot from the valley.",
                "Every night the constellations drift closer to the veil — some say the purple fog gate in Mushroom Hollow opens straight into them.",
                "Keep to the south path if you hear howling on the lower ridge; a pack of Snow Wolves has claimed the southeast pines.",
            ),
        ),
    ]


def make_fen_residents(
    fen_x: float,
    fen_z: float,
    sample_y,
    stilt_porch_y: float,
    witch_x: float | None = None,
    witch_z: float | None = None,
) -> list[TownsfolkNPC]:
    """Create Old Wick (Fen Lamplighter) at the stilt-house and Bog-Witch Maren at the cauldron clearing."""
    def _y(px: float, pz: float) -> float:
        return float(sample_y(px, pz))

    wx, wz = fen_x + 11.4, fen_z - 4.2
    mx = (witch_x - 1.6) if witch_x is not None else (fen_x - 38.6)
    mz = (witch_z - 1.6) if witch_z is not None else (fen_z + 27.4)
    return [
        TownsfolkNPC(
            npc_id="lamplighter_wick",
            name="Old Wick",
            title="Fen Lamplighter",
            role="lamplighter",
            zone="overworld",
            x=wx,
            y=stilt_porch_y,
            z=wz,
            facing_deg=-118.0,
            robe_primary_rgb=(62, 74, 52),      # weathered peat-olive marsh coat
            robe_accent_rgb=(228, 174, 72),     # warm brass-amber trim
            hair_rgb=(212, 206, 192),           # wispy silver-grey hair
            hair_style="parted",
            skin_rgb=(216, 182, 152),
            held_item="lantern",
            dialogue_lines=(
                "Keep to the boardwalk, traveler! I string fresh oil-lanterns every dusk so folks don't chase the wisps into deep bog.",
                "Hear that faint hum from the northwest? That's the old Sunken Bell-Shrine — far grander inside than its mossy stones let on.",
                "If you spot a Lantern Turtle dozing on the lily pads, leave the old fellow be; they bring calm weather to the channels.",
            ),
        ),
        TownsfolkNPC(
            npc_id="bog_witch_maren",
            name="Bog-Witch Maren",
            title="Swamp Alchemist",
            role="swamp_hag",
            zone="overworld",
            x=mx,
            y=_y(mx, mz),
            z=mz,
            facing_deg=-140.0,
            robe_primary_rgb=(44, 62, 46),      # mossy swamp-olive witch coat
            robe_accent_rgb=(176, 56, 48),      # spotted toadstool crimson accent
            hair_rgb=(168, 160, 128),           # scraggly straw-gray locks
            hair_style="shoulder",
            skin_rgb=(208, 174, 138),
            held_item="staff",
            shop_id="fen_witch",
            purse=Currency(total_copper=90 * COPPER_PER_SILVER * NPC_PURSE_SCALE),  # alchemist: joins the elixir market
            dialogue_lines=(
                "Heh-heh! Mind the steam, sprout — one pinch of spotted redcap toadstool and two drops of fen-dew keeps the marsh chill out of your bones.",
                "People confuse me with those barnacle-crusted sea hags down in Coral Cove. Pah! Salt ruins a good toadstool broth!",
                "Herbs have aspects, sprout: calm and ember make a fine ward, venom and shadow a fine cloak. Brew at any campfire, and bring your own vials!",
                "A Tincture lasts four times a Draught, an Elixir twelve. Spring water and good spirit are cheap beside a wasted afternoon.",
                "The Sunken Bell-Shrine to the west used to summon ferries through the mist. Step inside if you've a mind to pull the old rope yourself.",
            ),
        ),
    ]


def make_cemetery_necromancers(cx: float, cz: float, sample_y) -> list[TownsfolkNPC]:
    """The three exiled necromancers of Gallowmere Cemetery (`world/cemetery_data.py`); offsets are plot-local.

    Flavor only: their craft has no player-facing mechanics yet. The lines hint that it is a separate,
    shunned school drawing on dark forces, unlike the elemental study of mages such as Fennick.
    """
    def npc(npc_id, name, title, lx, lz, facing, **look) -> TownsfolkNPC:
        x, z = cx + lx, cz + lz
        return TownsfolkNPC(
            npc_id=npc_id, name=name, title=title, role="necromancer", zone="overworld",
            x=x, y=float(sample_y(x, z)), z=z, facing_deg=facing,
            skin_rgb=(212, 214, 208), faction="exiled", **look,
        )

    return [
        npc(
            "necromancer_morrow", "Morrow Ashgrave", "Exiled Necromancer", -1.4, 2.5, 155.0,
            robe_primary_rgb=(38, 32, 48), robe_accent_rgb=(104, 72, 132), hair_rgb=(40, 36, 44),
            hair_style="streaked", held_item="skull_staff", eye_rgb=(96, 156, 120),
            dialogue_lines=(
                "Lost, are you? Nobody walks this far into the fen to be cheerful.",
                "Your mages borrow from flame, frost and storm. What we borrow from expects to be repaid.",
                "Were we cast out, or did we leave? Both. We were packing before they finished shouting.",
                "No academy will name our school. A named thing has to be argued with.",
                "Not today. What we know isn't taught to the merely curious.",
            ),
        ),
        npc(
            "necromancer_ilse", "Ilse Vantry", "Gravetender", 3.6, -3.7, 165.0,
            robe_primary_rgb=(30, 40, 40), robe_accent_rgb=(92, 118, 100), hair_rgb=(150, 148, 152),
            hair_style="hood", held_item="grave_lantern", eye_rgb=(150, 160, 176),
            dialogue_lines=(
                "Mind the open one. It's spoken for.",
                "That prodigy with the scorched sleeves, Fennick? All sparks and footnotes. No necromancer, and lucky for it.",
                "Fire goes out when you stop feeding it. The things we call don't always.",
                "The temple would burn these stones to be rid of us. So we don't invite the temple.",
            ),
        ),
        npc(
            "necromancer_tamsin", "Tamsin Rook", "Keeper of the Black Ledger", -4.4, -1.5, 75.0,
            robe_primary_rgb=(46, 30, 38), robe_accent_rgb=(132, 124, 110), hair_rgb=(108, 36, 40),
            hair_style="cropped", held_item="grimoire", book_rgb=(26, 22, 32), eye_rgb=(172, 120, 204),
            dialogue_lines=(
                "Close the gate behind you. Or don't. Nothing here is trying to get out. Yet.",
                "The Crownwatch Library locks its restricted shelves. Our book was never allowed onto one.",
                "A healer calls a soul back before it's gone. We ask after it goes. Guess which gets a temple.",
                "It isn't a spell you learn. It's a bargain you keep.",
            ),
        ),
    ]


def pick_astrid_dialogue(
    npc: TownsfolkNPC,
    history_texts: list[str] | tuple[str, ...],
    *,
    has_dead_star: bool = False,
) -> str:
    """Cross-world Star Sanctum <-> Astral Realm reactive dialogue for Astrid."""
    slain_arch = has_dead_star or any("Arch-Tesseract" in t for t in history_texts)
    if slain_arch:
        return (
            "Wait — the Shattered Comet constellation just went dark in my lens! You actually broke "
            "The Arch-Tesseract beyond the veil?! Keep that Fragment of a Dead Star close..."
        )
    visited_astral = any("Astral Realm" in t for t in history_texts)
    if visited_astral:
        return (
            "My brass prism hummed the moment you stepped through the purple fog gate in Mushroom Hollow! "
            "Did you see the reflections moving on their own in the starlight?"
        )
    return npc.next_dialogue_line()


# --- Specialty shopkeepers (see `assets/npcs/vendors.py` for their shelves and `world/shop_sites.py` for places) --
JESTER_NPC_ID: str = "wandering_jester_quill"


def make_shop_keepers() -> dict[str, TownsfolkNPC]:
    """The interior shopkeepers and the banker keyed by `ShopSite.key`: they stand behind the counter of their hall."""
    purse = lambda silver: Currency(total_copper=silver * COPPER_PER_SILVER * NPC_PURSE_SCALE)  # noqa: E731
    return {
        "tailor": TownsfolkNPC(
            npc_id="crown_tailor_odalys", name="Odalys Thimblewick", title="Crownwatch Tailor", role="merchant",
            zone="shop_tailor", x=0.0, y=0.0, z=3.7, facing_deg=180.0,
            robe_primary_rgb=(122, 52, 112), robe_accent_rgb=(236, 206, 120), hair_rgb=(150, 150, 164), hair_style="bun",
            skin_rgb=(232, 198, 170), shop_id="crown_tailor", purse=purse(110),
            dialogue_lines=(
                "Cloth is kind to a caster: light on the shoulders, loud with enchantment. Mind the pins!",
                "Toren sells whatever the road throws at him. I sell what I stitched myself, and no two bolts of cloth match.",
                "Slippers and mitts wear out first, dear. Come see me when the new week's thread arrives.",
            ),
        ),
        "tanner": TownsfolkNPC(
            npc_id="crown_tanner_hobb", name="Hobb Tallowhide", title="Crownwatch Tanner", role="merchant",
            zone="shop_tanner", x=0.0, y=0.0, z=3.7, facing_deg=180.0,
            robe_primary_rgb=(118, 78, 46), robe_accent_rgb=(196, 150, 78), hair_rgb=(96, 62, 38), hair_style="shoulder",
            skin_rgb=(214, 172, 140), shop_id="crown_tanner", purse=purse(110),
            dialogue_lines=(
                "Good leather has a smell, friend. That smell is honest work.",
                "Slings and crossbows hang on the rack; a hunter without kit is just a person in the woods.",
                "The Greenhand folk send me hides by the cartload. What I do not cure, I cut.",
            ),
        ),
        "bank": TownsfolkNPC(   # no `shop_id`: `[F]` opens the banker's menu (`main._open_banker_menu`)
            npc_id="crown_banker_maud", name="Banker Maud Sterling", title="Keeper of the Crownwatch Bank", role="banker",
            zone="shop_bank", x=0.0, y=0.0, z=3.7, facing_deg=180.0,
            robe_primary_rgb=(34, 74, 62), robe_accent_rgb=(222, 182, 78), hair_rgb=(92, 88, 96), hair_style="bun",
            skin_rgb=(224, 186, 156), held_item="book", book_rgb=(52, 40, 34),
            dialogue_lines=(
                "Coin in a pack buys nothing while you sleep. Coin in my vault earns its keep every week.",
                "Safe roads make for generous interest. When the raiders press the frontier, my rates tighten with my nerves.",
                "A guild stake pays by the guild's standing. Back a champion and you will hear no complaints from me.",
                "Sponsor an explorer and they send a cut home. Most of them even come back to thank you.",
            ),
        ),
        "lodge": TownsfolkNPC(
            npc_id="taiga_trapper_ysolde", name="Ysolde Kask", title="Boreal Trapper", role="merchant",
            zone="shop_lodge", x=0.0, y=0.0, z=3.4, facing_deg=180.0,
            robe_primary_rgb=(70, 92, 78), robe_accent_rgb=(226, 232, 238), hair_rgb=(214, 186, 134), hair_style="braid",
            skin_rgb=(226, 190, 160), shop_id="taiga_lodge", purse=purse(90),
            dialogue_lines=(
                "Pelts, rods and picks. Everything a long winter asks of you.",
                "The deep pines are quiet until they are not. Carry a blade and a spare pair of boots.",
                "I trade with the Lanternreed anglers. Their rods, my furs. Fair as thaw-water.",
            ),
        ),
        "forge": TownsfolkNPC(
            npc_id="dwarven_forgemaster_brokk", name="Brokk Ironvein", title="Deepforge Master", role="merchant",
            zone="shop_forge", x=0.0, y=0.0, z=3.4, facing_deg=180.0,
            robe_primary_rgb=(86, 60, 44), robe_accent_rgb=(214, 138, 54), hair_rgb=(170, 84, 40), hair_style="braid",
            skin_rgb=(220, 176, 146), shop_id="dwarven_forge", purse=purse(140),
            dialogue_lines=(
                "Plate, bucklers and maces. If it cannot take a hammer, I will not hang it on my wall.",
                "The Ironvein Compact buys my surplus by the ton. What they leave, you may have.",
                "Every piece here cooled in mountain water. You can tell by the ring.",
            ),
        ),
    }


def make_cinderstead_residents(
    out_x: float,
    out_z: float,
    sample_y,
) -> list[TownsfolkNPC]:
    """Create the three Outskirts Camp NPCs outside Cinderstead's quarantine gate."""
    def _y(px: float, pz: float) -> float:
        return float(sample_y(px, pz))

    # Spaced in a wide ring (~4.2u radius) around CINDER_RITUAL_POS = (out_x + 0.2, out_z)
    mx, mz = out_x + 1.4, out_z - 4.1
    cx, cz = out_x + 1.6, out_z + 4.0
    wx, wz = out_x - 4.0, out_z
    return [
        TownsfolkNPC(
            npc_id="cinderstead_apothecary_morwen",
            name="Apothecary Morwen Grim",
            title="Cinderstead Alchemist",
            role="merchant",
            zone="overworld",
            x=mx,
            y=_y(mx, mz),
            z=mz,
            facing_deg=-16.0,
            robe_primary_rgb=(36, 44, 38),      # dark plague-coat charcoal-olive
            robe_accent_rgb=(112, 232, 92),     # wyrdstone viridian trim
            hair_rgb=(54, 58, 56),
            hair_style="hooded",
            skin_rgb=(210, 198, 182),
            held_item="lantern",
            shop_id="cinderstead_apothecary",
            purse=Currency(total_copper=120 * COPPER_PER_SILVER * NPC_PURSE_SCALE),
            dialogue_lines=(
                "Keep your kerchief tight, traveler. The green dust from the crater ruins ordinary lungs, yet distills into finer tinctures than anything at Crownwatch Faire.",
                "My Wyrd-Tincture and Ash-Salve are brewed strictly from Cinderstead's blighted blooms and spire scrapings. You won't find them on any eastern shelf.",
                "If you harvest Ashen-Bloom or Star-Blighted Nightshade inside the ruins, bring them to a campfire with my Wyrdstone Dust.",
            ),
        ),
        TownsfolkNPC(
            npc_id="cinderstead_fence_silas",
            name="Silas Knell",
            title="Shard Fence",
            role="merchant",
            zone="overworld",
            x=cx,
            y=_y(cx, cz),
            z=cz,
            facing_deg=-160.0,
            robe_primary_rgb=(64, 58, 54),      # soot-stained scavenger cloak
            robe_accent_rgb=(196, 152, 74),     # tarnished brass-ochre trim
            hair_rgb=(42, 38, 34),
            hair_style="short",
            skin_rgb=(204, 172, 144),
            held_item="dagger",
            shop_id="cinderstead_fence",
            purse=Currency(total_copper=135 * COPPER_PER_SILVER * NPC_PURSE_SCALE),
            dialogue_lines=(
                "No questions asked, friend. Half the warbands in the western hills pay good silver for raw Wyrdstone shards — and twice that for whatever survived the town vaults.",
                "Watch the alleys past the gate. The Cinder-Bell Flagellants think the green star blessed them, and the Plague-Mask Scavengers don't share their salvage.",
                "Need a sturdy pickaxe for the Wyrdstone veins or a rod for the old cistern? My wagon's stocked.",
                "See that chalk ring between Malachi and me? I tuned six comet-shards to the inner ward's resonance. Step inside if you're mad enough to walk Old Cinderstead — the city's gone feral.",
            ),
        ),
        TownsfolkNPC(
            npc_id="watchman_malachi",
            name="Watchman Malachi",
            title="Quarantine Guard",
            role="guard",
            zone="overworld",
            x=wx,
            y=_y(wx, wz),
            z=wz,
            facing_deg=90.0,
            robe_primary_rgb=(54, 62, 78),      # charred slate-blue town watch coat
            robe_accent_rgb=(188, 192, 198),    # weathered silver trim
            hair_rgb=(142, 140, 136),
            hair_style="parted",
            skin_rgb=(212, 180, 152),
            held_item="lantern",
            dialogue_lines=(
                "Cinderstead was Crownwatch's twin on the western trade road once — timber gables, dwarven caravans, warm hearths. Then the green comet split the market square.",
                "The Star Sanctum astronomers up in the Alpine Peaks sent a courier three nights before impact, and Crownwatch Library still keeps the ledger of the dead.",
                "The fog cleared weeks ago, thank mercy, yet the stones by the crater still float when the wind drops. Step carefully past the barricade.",
                "Silas talked me into anchoring an occult transit circle right here in the camp. It bypasses the collapsed inner wall straight into the cursed heart of Old Cinderstead — steel yourself before stepping in.",
            ),
        ),
    ]


def make_city_gideon(x: float, y: float, z: float, *, trouble: bool) -> TownsfolkNPC:
    """wyrd_gideon inside Old Cinderstead: at a cold camp, or cornered (`core/cinder_wards.py`)."""
    return TownsfolkNPC(
        npc_id="city_wyrd_gideon",
        name="wyrd_gideon",
        title="Cornered!" if trouble else "Shard Hunter",
        role="explorer",
        zone="cinder_city",
        x=x,
        y=y,
        z=z,
        facing_deg=180.0,
        robe_primary_rgb=(54, 60, 56),
        robe_accent_rgb=(112, 232, 92),
        hair_rgb=(72, 68, 62),
        hair_style="hooded",
        skin_rgb=(206, 176, 150),
        held_item="lantern",
        dialogue_lines=("Quiet. They hear better than they see.",),
    )


def make_coral_cove_residents(sample_y) -> list[TownsfolkNPC]:
    """Create the Coral Cove shoreline NPC(s) overlooking the southern sea."""
    nx, nz = 43.0, -157.0
    return [
        TownsfolkNPC(
            npc_id="coral_navigator_orlan",
            name="Navigator Orlan",
            title="Horizon Watcher",
            role="navigator",
            zone="overworld",
            x=nx,
            y=float(sample_y(nx, nz)),
            z=nz,
            facing_deg=-25.0,
            robe_primary_rgb=(36, 74, 108),      # deep sea-navy mariner coat
            robe_accent_rgb=(218, 174, 76),      # weathered brass-gold nautical trim
            hair_rgb=(176, 178, 184),            # salt-and-silver windswept hair
            hair_style="parted",
            skin_rgb=(218, 176, 142),
            held_item="book",
            book_rgb=(42, 92, 106),              # salt-stained sea-chart logbook
            eye_rgb=(54, 126, 184),              # clear sky-blue mariner eyes
            dialogue_lines=(
                "Look past the outer reef at low tide, traveler. Those driftwood timbers aren't from Crownwatch or the Mesa — they rode a current from another landmass beyond the southern swell.",
                "Everyone up north assumes the world ends where Coral Cove meets the deep water. Yet the trade winds carry warm cedar smoke and unfamiliar seabirds from due south.",
                "I made that crossing once, long ago. I drew the only chart of the reef passage, and like a fool I sent it inland to the abbey for safekeeping.",
                "The abbey went under the swamp, abbot and all. Bring me my chart from whatever he has become, and my boat is yours.",
            ),
        ),
    ]


def make_dwarven_miners(dx: float, dz: float, sample_y) -> list[TownsfolkNPC]:
    """The three living miners outside the Echoing Caverns: they talk, trade and play cards (`main._open_miner_menu`).

    Robe colours are the tunic and the leather vest, and the hair colour is the beard.
    """
    rows = (
        ("dwarven_miner_1", "Grum Flintbeard", "Shift Foreman", dx - 1.5, dz + 3.0, 140.0,
         (68, 86, 114), (118, 74, 44), (146, 68, 34), (232, 184, 148),
         (
             "Mind the rails, friend. The carts still run, even if we don't go down past the threshold any more.",
             "Those were our own lads down in the caverns once. Now they swing a pick at anything with a pulse.",
             "If a dwarf's got colour in his cheeks, he'll share his lunch. If he's gone blue, run.",
         )),
        ("dwarven_miner_2", "Haldrek Copperbrow", "Rail Hand", dx + 9.5, dz - 9.5, -20.0,
         (92, 74, 58), (74, 58, 48), (196, 132, 58), (222, 170, 134),
         (
             "Ore goes out by cart, coin comes back by cart. Some days it's mostly the carts coming back.",
             "Brokk buys our best ore for the Deepforge. Haggles like a badger, pays like a king.",
             "Slow shift. Fancy a hand of cards? I keep a deck in my helmet.",
         )),
        ("dwarven_miner_3", "Odrin Slagfoot", "Old Prospector", dx - 13.5, dz - 11.0, 55.0,
         (74, 92, 70), (104, 70, 46), (188, 186, 180), (226, 178, 146),
         (
             "Sixty years I've tapped this ridge. It taps back, if you put your ear to it.",
             "There's a forge below that no one lit, and it's still warm. I stopped asking about it.",
             "I've a few odds and ends in my pack, if you've something worth swapping.",
         )),
    )
    return [
        TownsfolkNPC(
            npc_id=nid, name=name, title=title, role="dwarf_miner", zone="overworld", x=x, y=float(sample_y(x, z)), z=z,
            facing_deg=face, robe_primary_rgb=tunic, robe_accent_rgb=vest, hair_rgb=beard, skin_rgb=skin,
            held_item="pickaxe", dialogue_lines=lines,
        )
        for nid, name, title, x, z, face, tunic, vest, beard, skin, lines in rows
    ]


def make_farshore_residents(sample_y) -> list[TownsfolkNPC]:
    """Navigator Orlan's post on the Far Shore, where their ship waits to carry the player home."""
    from world.farshore_data import ORLAN_POS

    nx, nz = ORLAN_POS
    return [
        TownsfolkNPC(
            npc_id="farshore_navigator_orlan",
            name="Navigator Orlan",
            title="Horizon Watcher",
            role="navigator",
            zone="overworld",
            x=nx,
            y=float(sample_y(nx, nz)),
            z=nz,
            facing_deg=-70.0,
            robe_primary_rgb=(36, 74, 108),
            robe_accent_rgb=(218, 174, 76),
            hair_rgb=(176, 178, 184),
            hair_style="parted",
            skin_rgb=(218, 176, 142),
            held_item="book",
            book_rgb=(42, 92, 106),
            eye_rgb=(54, 126, 184),
            dialogue_lines=(
                "I'll keep the ship provisioned and the anchor light. You go no further inland than you can run back from.",
                "Those are no lizards out on the grass. I have charted a great many coasts, and never one where the grazing was that thin.",
                "Say the word and we raise sail for Coral Cove.",
            ),
        ),
    ]


# Each clan member wears a different animal: (pelt, cut).
_HEARTHWIND_PELTS = {
    "hearthwind_tavra": ("tawny", "cape"),
    "hearthwind_korrun": ("stripes", "drape"),
    "hearthwind_peshka": ("shag", "cape"),
    "hearthwind_nim": ("spots", "vest"),
}


def make_hearthwind_residents(sample_y) -> list[TownsfolkNPC]:
    """The fur-clad clan of the Hearthwind Camp, and their angler down at the camp's waterhole."""
    from world.farshore_data import CAMP_CENTER, CENTER_X

    cx, cz = CAMP_CENTER
    rows = (
        ("hearthwind_tavra", "Hearthmother Tavra", "Keeper of the Fire", cx + 3.2, cz + 2.6, -130.0, (126, 92, 66), (214, 196, 168), (214, 212, 206), "braid", (176, 126, 92),
         (
             "Sit. Whoever walks in past the tusks gets a place by the fire before anyone asks their name.",
             "We are the Hearthwind. The herds move, so we move. Stone houses are for people who expect the ground to stay kind.",
             "The great drakes keep to the south grass this season. When they come north, we fold the felt and go.",
             "West, over the red ridge, are the Drowning Flats. The sea has them all night and gives them back from mid-morning until two. Be off the mud by then.",
             "North of our camp the dry grass turns green and wet. We call it the Primeval Jungle — older than the clans, and best left to the tall lizards that rule it.",
         )),
        ("hearthwind_korrun", "Korrun Longstride", "Spear of the Clan", cx + -9.5, cz + -6.0, 225.0, (92, 66, 48), (168, 128, 88), (40, 30, 26), "shoulder", (164, 112, 80),
         (
             "An ironhorn will let you walk under its chin. Strike it and it paws the dirt first: step aside, never back.",
             "The little yellow hunters come in threes. Hit one and you have insulted the family.",
             "In the tall grass, watch for grass that moves against the wind.",
             "On the Flats a lobster runs you down in the water and cannot catch you on the mud. So fight it on the mud.",
             "If you push north into the Primeval Jungle, watch for two-legged raptors hunting in packs — and if the ground shakes, a Tyrant Rex is already too close.",
         )),
        ("hearthwind_peshka", "Old Peshka", "Hide-Worker", cx + -6.0, cz + 10.0, 140.0, (146, 104, 72), (226, 214, 190), (188, 186, 180), "bun", (184, 136, 100),
         (
             "Roots out here are tough as sinew. Nothing short of a sunstone sickle cuts them clean.",
             "Same with the stone. Bring a lesser pick and you will take home a blunt pick.",
             "Every skin on that frame fed someone first. We waste nothing.",
             "Herbalists risk the jungle ferns for Silver Ferns, Amber Orchids, and Moonvine Blossoms — lush as a garden, if you keep your head on a swivel.",
         )),
        ("hearthwind_nim", "Nim Reedfoot", "Waterhole Angler", CENTER_X + 67.6, 66.0, -90.0,
         (118, 98, 64), (188, 170, 138), (90, 52, 34), "parted", (172, 122, 86),
         (
             "Water is rare out here, so everything comes to it. Fish with one eye on the bank.",
             "Lungfish by day, tigerfish at dawn and dusk. The old Sovereign rises when the light goes red.",
             "Your little river rod would snap. Bring a Starweave Deep-Water Rod or just watch.",
             "The Drowning Flats fish well at high water, if you can walk on it. The wrecks out there have decks nobody has climbed from below.",
             "North in the jungle lagoons swim armored Amber Gar, leaping Arowana, and a bone-plated relic called the Dunkle.",
         )),
    )
    return [
        TownsfolkNPC(
            npc_id=nid, name=name, title=title, role="clanfolk", zone="overworld", x=x, y=float(sample_y(x, z)), z=z,
            facing_deg=face, robe_primary_rgb=robe, robe_accent_rgb=accent, hair_rgb=hair, hair_style=style,
            skin_rgb=skin, dialogue_lines=lines, pelt=_HEARTHWIND_PELTS[nid][0], pelt_cut=_HEARTHWIND_PELTS[nid][1],
        )
        for nid, name, title, x, z, face, robe, accent, hair, style, skin, lines in rows
    ]


def make_wandering_jester(x: float, y: float, z: float, stop_label: str = "") -> TownsfolkNPC:
    """Quill Marrowmere, the travelling jester-peddler (a different biome each realm week)."""
    return TownsfolkNPC(
        npc_id=JESTER_NPC_ID, name="Quill Marrowmere", title="Wandering Jester", role="jester", zone="overworld",
        x=x, y=y, z=z, facing_deg=200.0,
        robe_primary_rgb=(196, 44, 84), robe_accent_rgb=(244, 196, 60), hair_rgb=(44, 150, 170), hair_style="shoulder",
        skin_rgb=(238, 204, 176), held_item="none", shop_id="wandering_jester",
        purse=Currency(total_copper=150 * COPPER_PER_SILVER * NPC_PURSE_SCALE),
        dialogue_lines=(
            "Ha! A customer! Curios from the Glass Souks, charms from the Drowned Gardens, all of it genuine or very nearly!",
            "I never stay put: this week the road brought me here, next week who knows. Buy while the bells still ring!",
            "A jester sees every court and every ditch. Trinkets, tonics, a staff or two. What is your fancy?",
        ),
    )
