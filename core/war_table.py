"""War Table: turn-based regiment battles for the frontier forts (rules, army building and AI).

Pure logic (no Ursina), like `core/card_game.py`; the window is `ui/war_table_ui.py`. Two kinds of battle:
- `practice_battle`: no stakes. It reads a garrison roster but never changes forts, troops, coin or saves.
- `raid_battle`: a real raider assault on a chartered fort. `FrontierOutpostsSim.begin_command` stores it on the
  skirmish (`to_dict` / `from_dict` put it in the save) and `settle_command` applies the result.

Rules in short:
- The garrison (left) defends a fort on a 10x8 board against raiders (right). Sides alternate, activating one
  regiment at a time: move, then one action. A round ends when every regiment has acted.
- Every regiment has `MAX_STRENGTH` strength and a pool of nerve. Damage has no dice: `preview_attack` returns
  exactly what `attack` will do. At 0 nerve or strength a regiment routs and leaves the board.
- Facing matters. Flank and rear attacks hit harder, ignore armour and shake nerve. Stepping into the square in
  front of an enemy ends a move.
- Raiders win by standing on the keep at the end of a round or by routing the garrison. The garrison wins by
  routing the raiders or by holding until the end of round `MAX_ROUNDS`.

All variation comes from a seeded `random.Random` / `crc32`, never `hash()`.
"""
from __future__ import annotations

import heapq
import random
import zlib
from dataclasses import dataclass, field

from core.card_catalog import CARD_CATALOG
from core.fort_garrison import FULL_STRENGTH, LIVE_PRIORITY, TROOP_BY_ID, vet_rank

Cell = tuple[int, int]                      # (column, row); row 0 is the top of the board

COLS: int = 10
ROWS: int = 8
MAX_ROUNDS: int = 8
ASSAULT_ROUNDS: int = 10
GRAND_SIEGE_ROUNDS: int = 10
MAX_STRENGTH: int = FULL_STRENGTH
FIELD_CAP: int = 8                          # garrison regiments fielded besides the heroes (T1-T4)
FIELD_CAP_T5: int = 10                      # Tier 5 Citadels field up to 10 regiments (+2 reserves)
MIN_TROOPS: int = 3                         # militia volunteers fill a thinner garrison up to this
HERO_COUNT: int = 2
MAX_RAIDERS: int = 14
RAID_HEROES: int = 3                        # explorers who can rally to a real raid
WALL_COL: int = 2
ASSAULT_WALL_COL: int = COLS - 3            # column 7: monster barricades in an assault
GATE_ROWS: tuple[int, int] = (3, 4)
KEEP_CELLS: tuple[Cell, Cell] = ((0, 3), (0, 4))
ASSAULT_KEEP_CELLS: tuple[Cell, Cell] = ((COLS - 1, 3), (COLS - 1, 4))
WALL_HP: int = 3
TRAP_DAMAGE: int = 2
TOWER_RANGE: int = 3
AURA_RANGE: int = 2
SHAKEN_AT: int = 2                          # nerve at or below this: weaker attacks

GARRISON = "garrison"
RAIDERS = "raiders"

# Facing index -> (column step, row step): east, south, west, north
DIRS: tuple[Cell, ...] = ((1, 0), (0, 1), (-1, 0), (0, -1))

# difficulty id -> (label, raider army size relative to the garrison's point value)
DIFFICULTIES: dict[str, tuple[str, float]] = {
    "drill": ("Drill", 0.85),
    "raid": ("Raid", 1.05),
    "siege": ("Siege", 1.25),
}


# Raider army points in a real raid, by fort tier. Fixed, unlike practice: a stronger garrison is a real edge.
RAID_POINTS: tuple[int, ...] = (21, 25, 33, 43, 47)


@dataclass(frozen=True)
class RegimentClass:
    """Battle stats shared by every regiment of one class."""

    class_id: str
    label: str
    points: int
    attack: int
    armor: int
    move: int
    nerve: int
    shot: int = 0
    reach: int = 0                  # shooting range (Manhattan distance)
    charge: int = 0                 # extra attack after moving 2+ squares
    shield: int = 0                 # extra armour from the front
    special: str = ""               # heal | trap | rally
    uses: int = 0                   # special uses per battle
    line_shot: bool = False         # shoots along a row / column, pierces, cannot move and fire
    pierce_armor: bool = False
    aura: bool = False              # nearby friends lose less nerve
    fear: bool = False              # attacks shake 1 extra nerve
    breach: bool = False            # knocks a wall down in one action
    hint: str = ""


def _rc(*args, **kw) -> RegimentClass:
    return RegimentClass(*args, **kw)


GARRISON_CLASSES: dict[str, RegimentClass] = {
    "militia": _rc("militia", "Militia", 3, 5, 1, 3, 5, hint="Cheap line. Pin enemies in place."),
    "crossbowman": _rc("crossbowman", "Crossbowmen", 4, 3, 0, 2, 4, shot=5, reach=4,
                       hint="Shoots 4 squares, but not with an enemy adjacent."),
    "outrider": _rc("outrider", "Outriders", 5, 5, 1, 5, 5, charge=2, hint="Fast. +2 attack after moving 2 squares."),
    "medic": _rc("medic", "Field Medics", 4, 2, 0, 3, 5, special="heal", uses=4,
                 hint="Restores 3 strength to a neighbour."),
    "shieldwall": _rc("shieldwall", "Shieldwall", 6, 5, 2, 2, 8, shield=1, hint="Very tough from the front."),
    "sapper": _rc("sapper", "Sappers", 5, 5, 1, 3, 6, special="trap", uses=2, breach=True,
                  hint="Lays spike traps on defense; breaches enemy walls in one blow on assault."),
    "ballista": _rc("ballista", "Ballista", 7, 1, 0, 1, 5, shot=7, reach=7, line_shot=True,
                    hint="Pierces a whole line. Cannot move and fire."),
    "captain": _rc("captain", "Knight-Captain", 8, 6, 2, 3, 10, special="rally", uses=1, aura=True,
                   hint="Steadies troops within 2 squares."),
    "hero": _rc("hero", "Explorer", 6, 6, 2, 3, 8, hint="A named explorer who rallied to the fort."),
}

RAIDER_CLASSES: dict[str, RegimentClass] = {
    "swarm": _rc("swarm", "Swarm", 3, 5, 0, 3, 4, hint="Weak alone. Dangerous on your flanks."),
    "warrior": _rc("warrior", "Warriors", 5, 6, 1, 3, 6, hint="Solid front-line fighters."),
    "brute": _rc("brute", "Brute", 8, 8, 2, 2, 8, breach=True, hint="Hits hard and smashes walls."),
    "beast": _rc("beast", "Beasts", 5, 5, 0, 5, 5, charge=2, hint="Fast. +2 attack after moving 2 squares."),
    "shooter": _rc("shooter", "Skirmishers", 4, 3, 0, 3, 4, shot=4, reach=4, hint="Shoots 4 squares."),
    "caster": _rc("caster", "Hexers", 5, 2, 0, 2, 5, shot=4, reach=3, pierce_armor=True,
                  hint="Hexes ignore armour."),
    "leader": _rc("leader", "Banner", 5, 4, 1, 3, 7, aura=True, hint="Steadies raiders within 2 squares."),
    "breacher": _rc("breacher", "Breachers", 4, 5, 0, 3, 5, breach=True, hint="Blows a wall open in one action."),
    "horror": _rc("horror", "Horrors", 6, 6, 1, 3, 7, fear=True, hint="Terrifying: shakes extra nerve."),
    "warlord": _rc("warlord", "Warlord", 10, 8, 2, 3, 10, aura=True, fear=True, breach=True,
                   hint="Coalition commander: rallies raiders, shakes nerve, smashes walls."),
}

SPECIES_CLASS: dict[str, str] = {
    "goblin": "swarm", "mushroom": "swarm", "soot_imp": "swarm", "seaweed": "swarm", "zombie": "swarm",
    "orc": "warrior", "pirate": "warrior", "skeleton": "warrior", "zombie_dwarf": "warrior", "mummy": "warrior",
    "drowned_deckhand": "warrior", "cobalt_demon": "warrior", "plague_scavenger": "warrior",
    "ogre": "brute", "barnacled_hulk": "brute", "yeti": "brute", "petrified_golem": "brute", "bear": "brute", "thornback": "brute",
    "brown_bear": "brute", "runeforge_sentinel": "brute", "magma": "brute",
    "snow_wolf": "beast", "wyrd_hound": "beast", "badger": "beast", "red_salamander": "beast", "raptor": "beast",
    "forestman": "shooter", "brimstone_imp": "shooter", "acolyte": "shooter",
    "mage": "caster", "ogre_mage": "caster", "sea_hag": "caster", "cultist": "caster", "undead_cleric": "caster",
    "banner_shaman": "leader", "censer_bearer": "leader",
    "keep_sapper": "breacher",
    "ghost": "horror", "ectoplasm": "horror", "rotten": "horror", "echo_shade": "horror", "candelabra_wraith": "horror",
}


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _half_up(x: float) -> int:
    return int(x + 0.5)


def dist(a: Cell, b: Cell) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def direction_to(a: Cell, b: Cell) -> int:
    """Facing index that points from `a` towards `b` (the longer axis wins)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    if abs(dx) >= abs(dy):
        return 0 if dx >= 0 else 2
    return 1 if dy > 0 else 3


def in_board(c: Cell) -> bool:
    return 0 <= c[0] < COLS and 0 <= c[1] < ROWS


@dataclass
class Regiment:
    """One regiment on the board."""

    uid: int
    side: str
    kind: str                       # troop unit_id, "hero" or a raider species id (picks the sprite)
    name: str
    cls: RegimentClass
    cell: Cell
    facing: int
    strength: int = MAX_STRENGTH
    nerve: int = 0
    uses: int = 0
    acted: bool = False
    braced: bool = False
    routed: bool = False
    steps: int = 0                  # squares moved this activation
    source: str = ""                # troop | volunteer | hero | relief for the garrison, "" for raiders
    vet: int = 0                    # veterancy rank: 0 Regular, 1 Veteran, 2 Elite

    @property
    def max_nerve(self) -> int:
        return self.cls.nerve + max(0, int(self.vet))

    @property
    def shaken(self) -> bool:
        return self.nerve <= SHAKEN_AT


@dataclass(frozen=True)
class AttackPreview:
    """Exact outcome of an attack (there are no dice)."""

    damage: int
    nerve_loss: int
    counter: int
    counter_nerve: int
    angle: str                      # front | flank | rear | shot
    routs: bool
    attacker_routs: bool


@dataclass(frozen=True)
class Event:
    """Something the UI animates or logs."""

    kind: str                       # move | attack | shoot | hit | heal | rout | trap | set_trap | breach | hold | rally | tower | round | end
    uid: int = -1
    target: int = -1
    amount: int = 0
    cells: tuple[Cell, ...] = ()
    text: str = ""


@dataclass
class ArmyEntry:
    """One regiment before deployment."""

    kind: str
    name: str
    cls: RegimentClass
    strength: int = MAX_STRENGTH
    source: str = ""
    vet: int = 0                    # veterancy rank (0..2)
    extra_uses: int = 0             # bonus special uses (e.g. Apothecary Bastion Field Medic)


def field_cap_for_tier(tier: int) -> int:
    """Maximum hired garrison regiments deployed on the War Table for a fort of `tier`."""
    return FIELD_CAP_T5 if int(tier) >= 5 else FIELD_CAP


def garrison_army(troops: dict[str, int], heroes: tuple[str, ...], strengths: dict[str, list[int]] | None = None,
                  hero_strengths: tuple[int, ...] = (), *, veterancies: dict[str, list[int]] | None = None,
                  apothecary: bool = False, relief: list[tuple[str, int, int]] | None = None,
                  include_volunteers: bool = True, field_cap: int = FIELD_CAP) -> list[ArmyEntry]:
    """Regiments for a fort roster (`FortHolding.troops`), plus named heroes, relief columns and militia volunteers.

    `strengths` (unit_id -> one value per regiment), `veterancies` (unit_id -> win counts), and `hero_strengths`
    configure initial state. `relief` is optional `[(unit_id, strength, vet_wins), ...]` from an adjacent T5 fort."""
    out = [ArmyEntry("hero", h, GARRISON_CLASSES["hero"], hero_strengths[i] if i < len(hero_strengths) else MAX_STRENGTH,
                     "hero") for i, h in enumerate(heroes)]
    n = 0
    for unit_id in LIVE_PRIORITY:
        for i in range(max(0, int(troops.get(unit_id, 0)))):
            if n >= field_cap:
                break
            have = (strengths or {}).get(unit_id, [])
            vets = (veterancies or {}).get(unit_id, [])
            rank = vet_rank(vets[i]) if i < len(vets) else 0
            extra = 1 if (apothecary and unit_id == "medic") else 0
            out.append(ArmyEntry(unit_id, TROOP_BY_ID[unit_id].name, GARRISON_CLASSES[unit_id],
                                 max(1, min(MAX_STRENGTH, have[i])) if i < len(have) else MAX_STRENGTH, "troop",
                                 vet=rank, extra_uses=extra))
            n += 1
    for unit_id, r_str, r_wins in (relief or ()):
        if unit_id in TROOP_BY_ID and unit_id in GARRISON_CLASSES:
            out.append(ArmyEntry(unit_id, f"Relief {TROOP_BY_ID[unit_id].name}", GARRISON_CLASSES[unit_id],
                                 max(1, min(MAX_STRENGTH, int(r_str))), "relief", vet=vet_rank(r_wins)))
            n += 1
    if include_volunteers:
        for _ in range(max(0, MIN_TROOPS - n)):
            out.append(ArmyEntry("militia", "Militia Volunteer", GARRISON_CLASSES["militia"], source="volunteer"))
    return out


def raider_army(species: tuple[str, ...], budget: float) -> list[ArmyEntry]:
    """Spend `budget` points on regiments, cycling through the warband's species."""
    pool = [s for s in species if s in SPECIES_CLASS] or ["goblin", "orc"]
    out: list[ArmyEntry] = []
    left, i, misses = float(budget), 0, 0
    leaders = 0
    while len(out) < MAX_RAIDERS and misses < len(pool):
        sid = pool[i % len(pool)]
        i += 1
        cls = RAIDER_CLASSES[SPECIES_CLASS[sid]]
        if cls.points > left + cls.points * 0.5 or (cls.aura and leaders >= 1 and len(set(pool)) > 1):
            misses += 1
            continue
        misses = 0
        leaders += int(cls.aura)
        left -= cls.points
        out.append(ArmyEntry(sid, CARD_CATALOG[sid].name, cls))
    return out or [ArmyEntry("goblin", "Goblin", RAIDER_CLASSES["swarm"])]


def mixed_warband(species: tuple[str, ...], locals_: list[str], seed: int, min_classes: int = 3) -> tuple[str, ...]:
    """Add seeded picks from the region's other raiders until the band spans `min_classes` regiment classes."""
    out = list(species)
    seen = {SPECIES_CLASS.get(s) for s in out}
    for s in sorted(set(locals_), key=lambda k: _crc(f"warband|{seed}|{k}")):
        if len(seen) >= min_classes:
            break
        if SPECIES_CLASS.get(s, "") and SPECIES_CLASS[s] not in seen:
            out.append(s)
            seen.add(SPECIES_CLASS[s])
    # One of each species first, so even a small army shows the whole mix before repeating anyone.
    firsts = list(dict.fromkeys(out))
    for s in firsts:
        out.remove(s)
    return tuple(firsts + out)


def army_points(army: list[ArmyEntry]) -> int:
    return sum(e.cls.points for e in army)


@dataclass
class WarTableBattle:
    """One battle. The UI calls `move`, `turn`, `undo_move` and one action per activation, then reads `events`."""

    garrison: list[ArmyEntry]
    raiders: list[ArmyEntry]
    tier: int = 1
    seed: int = 0
    site_name: str = "the fort"
    biome: str = "valley"
    band_label: str = "raiders"
    difficulty: str = "raid"        # a `DIFFICULTIES` id, or "real" / "assault" / "grand_siege"
    retreated: bool = False
    mode: str = "defense"           # "defense" | "assault" | "grand_siege"
    specialization: str = ""        # T5 Citadel wing ("foundry" | "apothecary" | "")
    altar_aura: bool = False        # unsabotaged Monster T4-T5 Shaman Altar (+1 raider attack in assault)
    tower_level: int = 0            # 0..3 treasury-funded fort tower fortification level
    fort_works: tuple[str, ...] = ()  # built Fort Works (e.g. "archer_tower", "ballista_bastion")
    units: list[Regiment] = field(default_factory=list)
    round: int = 1
    side: str = GARRISON
    winner: str = ""
    reason: str = ""
    active: int = -1                # regiment that has moved but not acted yet
    walls: dict[Cell, int] = field(default_factory=dict)
    towers: set[Cell] = field(default_factory=set)
    forest: set[Cell] = field(default_factory=set)
    traps: set[Cell] = field(default_factory=set)
    events: list[Event] = field(default_factory=list)

    @property
    def is_assault(self) -> bool:
        return self.mode == "assault"

    @property
    def max_rounds(self) -> int:
        if self.mode == "assault":
            return ASSAULT_ROUNDS
        if self.mode == "grand_siege":
            return GRAND_SIEGE_ROUNDS
        return MAX_ROUNDS

    @property
    def keep_cells(self) -> tuple[Cell, Cell]:
        return ASSAULT_KEEP_CELLS if self.is_assault else KEEP_CELLS

    @property
    def wall_col(self) -> int:
        return ASSAULT_WALL_COL if self.is_assault else WALL_COL

    def __post_init__(self) -> None:
        self.rng = random.Random(self.seed)
        self._undo: tuple[int, Cell, int] | None = None
        self._keep_dist: dict[Cell, float] | None = None
        self._build_terrain()
        self._deploy()

    # --- setup ----------------------------------------------------------------------------------------------
    def _build_terrain(self) -> None:
        t = max(1, min(5, int(self.tier)))
        wc = self.wall_col
        rows = {1: (2, 5), 2: (1, 2, 5, 6)}.get(t, (0, 1, 2, 5, 6, 7))
        self.walls = {(wc, r): WALL_HP for r in rows}
        if t >= 2:
            self.towers.add((wc, 2))
        if t >= 3:
            self.towers.add((wc, 5))
        if not self.is_assault:
            has_tower_work = ("archer_tower" in self.fort_works) or ("ballista_bastion" in self.fort_works)
            if self.tower_level >= 1 or has_tower_work:
                self.towers.add((wc, 2))
            if t >= 2 and (self.tower_level >= 2 or "archer_tower" in self.fort_works):
                self.towers.add((wc, 5))
        n = {"dark_forest": 8, "taiga": 7, "hollow": 7, "badlands": 3, "dwarven": 4, "coast": 4}.get(self.biome, 5)
        if self.is_assault:
            spots = [(c, r) for c in range(2, 7) for r in range(ROWS) if not (c == 6 and r in GATE_ROWS)]
        else:
            spots = [(c, r) for c in range(3, 8) for r in range(ROWS) if not (c == 3 and r in GATE_ROWS)]
        self.rng.shuffle(spots)
        self.forest = set(spots[:n])

    def _deploy(self) -> None:
        def place(army: list[ArmyEntry], side: str, cells: list[Cell], facing: int) -> None:
            free = list(cells)
            for e in army:
                if not free:
                    break
                back = e.cls.reach > 0 or e.cls.special == "heal"
                cell = (free.pop() if back else free.pop(0))
                self.units.append(Regiment(len(self.units), side, e.kind, e.name, e.cls, cell, facing,
                                           strength=e.strength, nerve=e.cls.nerve + max(0, int(e.vet)),
                                           uses=e.cls.uses + max(0, int(e.extra_uses)), source=e.source,
                                           vet=max(0, int(e.vet))))

        order = (3, 4, 2, 5, 1, 6, 0, 7)
        if self.is_assault:
            # Garrison assaults east from cols 1 & 0; Raiders defend behind barricades at col 7 & keep at col 9.
            g_cells = ([(1, r) for r in order] + [(0, r) for r in order])[:max(len(self.garrison), 1)]
            place(self.garrison, GARRISON, g_cells, 0)
            r_cells = [(6, 3), (6, 4)] + [(8, r) for r in order] + [(9, r) for r in reversed(order) if (9, r) not in ASSAULT_KEEP_CELLS]
            r_cells = r_cells[:len(self.raiders) + 2]
            place(self.raiders, RAIDERS, r_cells, 2)
        else:
            # Front cells first; shooters and medics take cells from the back of the list.
            g_cells = [(3, 3), (3, 4)] + [(1, r) for r in order] + [(0, r) for r in reversed(order) if (0, r) not in KEEP_CELLS]
            g_cells = g_cells[:len(self.garrison) + 2]
            place(self.garrison, GARRISON, g_cells, 0)
            r_cells = ([(8, r) for r in order] + [(9, r) for r in order])[:max(len(self.raiders), 1)]
            place(self.raiders, RAIDERS, r_cells, 2)

    # --- queries --------------------------------------------------------------------------------------------
    @property
    def finished(self) -> bool:
        return bool(self.winner)

    def unit(self, uid: int) -> Regiment:
        return self.units[uid]

    def alive(self, side: str | None = None) -> list[Regiment]:
        return [u for u in self.units if not u.routed and (side is None or u.side == side)]

    def at(self, cell: Cell) -> Regiment | None:
        for u in self.units:
            if not u.routed and u.cell == cell:
                return u
        return None

    def ready(self, side: str | None = None) -> list[Regiment]:
        """Regiments that may activate now."""
        s = side or self.side
        if self.active >= 0 and self.units[self.active].side == s:
            return [self.units[self.active]]
        return [u for u in self.alive(s) if not u.acted]

    def enemies(self, u: Regiment) -> list[Regiment]:
        return [e for e in self.units if not e.routed and e.side != u.side]

    def reachable(self, u: Regiment) -> dict[Cell, tuple[Cell, ...]]:
        """Cells `u` can move to, with the path walked (its own cell maps to an empty path)."""
        start = u.cell
        out: dict[Cell, tuple[Cell, ...]] = {start: ()}
        if u.acted or u.uid == self.active:
            return out
        occupied = {o.cell: o.side for o in self.units if not o.routed and o.uid != u.uid}
        stops = {(e.cell[0] + DIRS[e.facing][0], e.cell[1] + DIRS[e.facing][1]) for e in self.enemies(u)}
        if u.side == RAIDERS:
            stops |= self.traps
        best: dict[Cell, int] = {start: 0}
        heap: list[tuple[int, Cell, tuple[Cell, ...]]] = [(0, start, ())]
        while heap:
            cost, cell, path = heapq.heappop(heap)
            if cost > best.get(cell, 99):
                continue
            if cell != start and cell not in occupied:
                out.setdefault(cell, path)
            if cell in stops and cell != start:
                continue
            for dx, dy in DIRS:
                nxt = (cell[0] + dx, cell[1] + dy)
                if not in_board(nxt) or nxt in self.walls or occupied.get(nxt, u.side) != u.side:
                    continue
                c = cost + (2 if nxt in self.forest else 1)
                # A regiment can always push one square into woods.
                if (c <= u.cls.move or (cost == 0 and u.cls.move > 0)) and c < best.get(nxt, 99):
                    best[nxt] = c
                    heapq.heappush(heap, (c, nxt, path + (nxt,)))
        return out

    def _aura(self, u: Regiment, cell: Cell | None = None) -> bool:
        at = cell or u.cell
        return any(f.cls.aura and f.uid != u.uid and f.side == u.side and dist(f.cell, at) <= AURA_RANGE
                   for f in self.units if not f.routed)

    def melee_targets(self, u: Regiment, cell: Cell | None = None) -> list[Regiment]:
        at = cell or u.cell
        return [e for e in self.enemies(u) if dist(e.cell, at) == 1]

    def shot_targets(self, u: Regiment, cell: Cell | None = None, steps: int | None = None) -> list[Regiment]:
        at = cell or u.cell
        moved = u.steps if steps is None else steps
        if u.cls.reach <= 0 or (u.cls.line_shot and moved > 0) or self.melee_targets(u, at):
            return []
        out = []
        for e in self.enemies(u):
            if dist(e.cell, at) > u.cls.reach:
                continue
            if u.cls.line_shot and e.cell[0] != at[0] and e.cell[1] != at[1]:
                continue
            out.append(e)
        return out

    def wall_targets(self, u: Regiment, cell: Cell | None = None) -> list[Cell]:
        attacker_side = GARRISON if self.is_assault else RAIDERS
        if u.side != attacker_side:
            return []
        at = cell or u.cell
        return [w for w in self.walls if dist(w, at) == 1]

    def heal_targets(self, u: Regiment, cell: Cell | None = None) -> list[Regiment]:
        if u.cls.special != "heal" or u.uses <= 0:
            return []
        at = cell or u.cell
        return [f for f in self.alive(u.side) if f.uid != u.uid and dist(f.cell, at) == 1 and f.strength < MAX_STRENGTH]

    def trap_cells(self, u: Regiment, cell: Cell | None = None) -> list[Cell]:
        if u.cls.special != "trap" or u.uses <= 0:
            return []
        at = cell or u.cell
        cells = [(at[0] + dx, at[1] + dy) for dx, dy in DIRS]
        return [c for c in cells if in_board(c) and c not in self.walls and c not in self.traps and self.at(c) is None]

    # --- combat maths ---------------------------------------------------------------------------------------
    @staticmethod
    def _angle(attacker_cell: Cell, d: Regiment) -> str:
        rel = (direction_to(d.cell, attacker_cell) - d.facing) % 4
        return "front" if rel == 0 else "rear" if rel == 2 else "flank"

    @staticmethod
    def _power(u: Regiment, base: float, strength: int | None = None) -> float:
        s = u.strength if strength is None else strength
        return base * (0.5 + 0.5 * s / MAX_STRENGTH) * (0.75 if u.shaken else 1.0)

    def _nerve_loss(self, target: Regiment, dmg: int, extra: int) -> int:
        return max(0, dmg // 2 + extra - (1 if self._aura(target) else 0))

    def preview_attack(self, a: Regiment, d: Regiment, *, cell: Cell | None = None, steps: int | None = None) -> AttackPreview:
        """Exact result of `a` attacking `d` from `cell` (melee when adjacent, otherwise a shot)."""
        at = cell or a.cell
        moved = a.steps if steps is None else steps
        side = self._angle(at, d)
        d_vet_armor = 1 if d.vet >= 2 else 0
        a_vet_atk = 1 if a.vet >= 1 else 0
        a_altar = 1 if (self.altar_aura and a.side == RAIDERS) else 0
        d_altar = 1 if (self.altar_aura and d.side == RAIDERS) else 0
        front_armor = d.cls.armor + d_vet_armor + d.cls.shield + (1 if d.braced else 0)
        if dist(at, d.cell) > 1:
            armor = 0 if a.cls.pierce_armor else (front_armor if side == "front" else d.cls.armor + d_vet_armor)
            behind_wall = (d.side == RAIDERS and d.cell[0] > self.wall_col) if self.is_assault else (d.side == GARRISON and d.cell[0] < self.wall_col)
            if d.cell in self.forest or behind_wall:
                armor += 1
            wall_platform = (
                1 if (not self.is_assault and a.side == GARRISON and at[0] <= self.wall_col
                      and ("archer_tower" in self.fort_works or "ballista_bastion" in self.fort_works))
                else 0
            )
            dmg = min(d.strength, max(1, _half_up(self._power(a, a.cls.shot + a_vet_atk + a_altar + wall_platform)) - armor))
            loss = self._nerve_loss(d, dmg, 0)
            return AttackPreview(dmg, loss, 0, 0, "shot", dmg >= d.strength or loss >= d.nerve, False)
        base = a.cls.attack + a_vet_atk + a_altar
        if a.cls.charge and moved >= 2 and not (side == "front" and d.cls.shield):
            base += a.cls.charge
        mult = {"front": 1.0, "flank": 1.3, "rear": 1.6}[side]
        armor = {"front": front_armor, "flank": (d.cls.armor + d_vet_armor) // 2, "rear": 0}[side]
        dmg = min(d.strength, max(1, _half_up(self._power(a, base) * mult) - armor))
        extra = {"front": 0, "flank": 1, "rear": 2}[side] + (1 if a.cls.fear else 0)
        loss = self._nerve_loss(d, dmg, extra)
        routs = dmg >= d.strength or loss >= d.nerve
        counter = counter_loss = 0
        if not routs and side != "rear":
            d_atk = d.cls.attack + (1 if d.vet >= 1 else 0) + d_altar
            a_armor = a.cls.armor + (1 if a.vet >= 2 else 0)
            back = self._power(d, d_atk, d.strength - dmg) * (0.7 if side == "front" else 0.35)
            counter = min(a.strength, max(0, _half_up(back) - a_armor))
            counter_loss = self._nerve_loss(a, counter, 0)
        a_routs = counter > 0 and (counter >= a.strength or counter_loss >= a.nerve)
        return AttackPreview(dmg, loss, counter, counter_loss, side, routs, a_routs)

    def best_approach(self, a: Regiment, d: Regiment) -> tuple[Cell, AttackPreview] | None:
        """Reachable cell from which `a` hurts `d` the most (its current cell wins ties), or None."""
        best: tuple[tuple[int, int, int], Cell, AttackPreview] | None = None
        for cell, path in self.reachable(a).items():
            steps = len(path) if path else a.steps
            if dist(cell, d.cell) != 1 and d not in self.shot_targets(a, cell, steps):
                continue
            pv = self.preview_attack(a, d, cell=cell, steps=steps)
            key = (int(pv.routs) * 100 + 2 * pv.damage + pv.nerve_loss - pv.counter, -len(path), -cell[1])
            if best is None or key > best[0]:
                best = (key, cell, pv)
        return None if best is None else (best[1], best[2])

    # --- commands -------------------------------------------------------------------------------------------
    def _can_command(self, u: Regiment) -> bool:
        return (not self.finished and not u.routed and not u.acted and u.side == self.side
                and self.active in (-1, u.uid))

    def move(self, uid: int, cell: Cell) -> bool:
        u = self.units[uid]
        if not self._can_command(u) or cell == u.cell:
            return False
        path = self.reachable(u).get(cell)
        if not path:
            return False
        self._undo = (uid, u.cell, u.facing)
        prev = path[-2] if len(path) > 1 else u.cell
        start = u.cell
        u.cell = cell
        u.facing = direction_to(prev, cell)
        u.steps = len(path)
        u.braced = False
        self.active = uid
        self.events.append(Event("move", uid, cells=(start,) + path))
        if u.side == RAIDERS and cell in self.traps:
            self.traps.discard(cell)
            self._undo = None
            self.events.append(Event("trap", uid, amount=TRAP_DAMAGE, cells=(cell,), text=f"{u.name} hit a spike trap."))
            self._hurt(u, TRAP_DAMAGE, 1)
            if u.routed:
                self._finish_activation(u)
        return True

    def can_undo(self) -> bool:
        return self._undo is not None and self._undo[0] == self.active

    def undo_move(self) -> bool:
        if not self.can_undo():
            return False
        uid, cell, facing = self._undo  # type: ignore[misc]
        u = self.units[uid]
        start = u.cell
        u.cell, u.facing, u.steps = cell, facing, 0
        self.active, self._undo = -1, None
        self.events.append(Event("move", uid, cells=(start, cell)))
        return True

    def turn(self, uid: int, facing: int) -> bool:
        """Turn on the spot (free, any time before the regiment acts)."""
        u = self.units[uid]
        if not self._can_command(u):
            return False
        u.facing = int(facing) % 4
        return True

    def attack(self, uid: int, target: int) -> bool:
        u, d = self.units[uid], self.units[target]
        if not self._can_command(u) or d.routed or d.side == u.side:
            return False
        melee = dist(u.cell, d.cell) == 1
        if not melee and d not in self.shot_targets(u):
            return False
        pv = self.preview_attack(u, d)
        u.facing = direction_to(u.cell, d.cell)
        verb = "shot" if not melee else {"front": "hit", "flank": "flanked", "rear": "struck the rear of"}[pv.angle]
        self.events.append(Event("attack" if melee else "shoot", uid, target, pv.damage,
                                 text=f"{u.name} {verb} {d.name}: -{pv.damage}"))
        behind = self._pierced(u, d) if u.cls.line_shot and not melee else None
        self._hurt(d, pv.damage, pv.nerve_loss)
        if behind is not None:
            p2 = self.preview_attack(u, behind)
            self._hurt(behind, max(1, p2.damage // 2), p2.nerve_loss // 2)
        if pv.counter:
            self._hurt(u, pv.counter, pv.counter_nerve)
        self._finish_activation(u)
        return True

    def _pierced(self, u: Regiment, d: Regiment) -> Regiment | None:
        dx, dy = DIRS[direction_to(u.cell, d.cell)]
        nxt = self.at((d.cell[0] + dx, d.cell[1] + dy))
        return nxt if nxt is not None and nxt.side != u.side else None

    def batter_wall(self, uid: int, wall: Cell) -> bool:
        u = self.units[uid]
        if not self._can_command(u) or wall not in self.wall_targets(u):
            return False
        u.facing = direction_to(u.cell, wall)
        self.walls[wall] -= WALL_HP if u.cls.breach else 1
        fell = self.walls[wall] <= 0
        if fell:
            del self.walls[wall]
            self.towers.discard(wall)
            self._keep_dist = None
        self.events.append(Event("breach", uid, amount=int(fell), cells=(wall,),
                                 text=f"{u.name} {'broke through the wall!' if fell else 'batters the wall.'}"))
        self._finish_activation(u)
        return True

    def heal(self, uid: int, target: int) -> bool:
        u, f = self.units[uid], self.units[target]
        if not self._can_command(u) or f not in self.heal_targets(u):
            return False
        gain = min(3, MAX_STRENGTH - f.strength)
        f.strength += gain
        f.nerve = min(f.max_nerve, f.nerve + 1)
        u.uses -= 1
        self.events.append(Event("heal", uid, target, gain, text=f"{u.name} healed {f.name}: +{gain}"))
        self._finish_activation(u)
        return True

    def lay_trap(self, uid: int, cell: Cell) -> bool:
        u = self.units[uid]
        if not self._can_command(u) or cell not in self.trap_cells(u):
            return False
        self.traps.add(cell)
        u.uses -= 1
        self.events.append(Event("set_trap", uid, cells=(cell,), text=f"{u.name} laid a spike trap."))
        self._finish_activation(u)
        return True

    def rally(self, uid: int) -> bool:
        u = self.units[uid]
        if not self._can_command(u) or u.cls.special != "rally" or u.uses <= 0:
            return False
        u.uses -= 1
        for f in self.alive(u.side):
            if dist(f.cell, u.cell) <= AURA_RANGE + 1:
                f.nerve = min(f.max_nerve, f.nerve + 4)
        self.events.append(Event("rally", uid, text=f"{u.name} rallied the troops!"))
        self._finish_activation(u)
        return True

    def hold(self, uid: int) -> bool:
        """End the activation braced: +1 front armour until this regiment moves, and 1 nerve back."""
        u = self.units[uid]
        if not self._can_command(u):
            return False
        u.braced = True
        u.nerve = min(u.max_nerve, u.nerve + 1)
        self.events.append(Event("hold", uid))
        self._finish_activation(u)
        return True

    def retreat(self) -> bool:
        """Give up the fort at once so that the surviving regiments can march away."""
        if self.finished:
            return False
        self.retreated = True
        self.active, self._undo = -1, None
        self._end(RAIDERS, "You sounded the retreat.")
        return True

    # --- resolution -----------------------------------------------------------------------------------------
    def _hurt(self, u: Regiment, dmg: int, nerve: int) -> None:
        if u.routed or dmg <= 0:
            return
        u.strength = max(0, u.strength - dmg)
        u.nerve = max(0, u.nerve - nerve)
        self.events.append(Event("hit", u.uid, amount=dmg))
        if u.strength > 0 and u.nerve > 0:
            return
        u.routed = True
        self.events.append(Event("rout", u.uid, text=f"{u.name} {'was destroyed' if u.strength <= 0 else 'broke and fled'}!"))
        for f in self.alive(u.side):    # watching friends run is unsettling, but never routs anyone by itself
            if dist(f.cell, u.cell) <= 2 and f.nerve > 1 and not self._aura(f):
                f.nerve -= 1

    def _finish_activation(self, u: Regiment) -> None:
        u.acted = True
        u.steps = 0
        self.active, self._undo = -1, None
        if self._check_routs():
            return
        other = RAIDERS if u.side == GARRISON else GARRISON
        if any(not o.acted for o in self.alive(other)):
            self.side = other
        elif any(not o.acted for o in self.alive(u.side)):
            self.side = u.side
        else:
            self._end_round()

    def _end(self, winner: str, reason: str) -> None:
        self.winner, self.reason = winner, reason
        self.events.append(Event("end", text=reason))

    def _check_routs(self) -> bool:
        if self.finished:
            return True
        if not self.alive(RAIDERS):
            self._end(GARRISON, "The raiders broke and ran.")
        elif not self.alive(GARRISON):
            self._end(RAIDERS, "The garrison was routed.")
        return self.finished

    def _end_round(self) -> None:
        tower_target_side = GARRISON if self.is_assault else RAIDERS
        foundry_defense = (not self.is_assault) and self.specialization == "foundry"
        has_archer_work = (not self.is_assault) and ("archer_tower" in self.fort_works)
        has_ballista_work = (not self.is_assault) and ("ballista_bastion" in self.fort_works)
        tl = 0 if self.is_assault else max(0, min(3, int(self.tower_level)))
        t_range = TOWER_RANGE + (1 if foundry_defense else 0) + (1 if (tl >= 2 or has_archer_work) else 0)
        nerve_shock = 1 if (tl >= 3 or has_archer_work or has_ballista_work) else 0
        for idx, tower in enumerate(sorted(self.towers)):
            foes = [e for e in self.alive(tower_target_side) if dist(e.cell, tower) <= t_range]
            if foes:
                tgt = min(foes, key=lambda e: (dist(e.cell, tower), e.strength, e.uid))
                dmg = 2 if (tl >= 3 or (foundry_defense and idx == 0)) else 1
                who = (
                    "Lookout perch" if self.is_assault
                    else ("Foundry mortar" if foundry_defense and idx == 0
                          else ("Ballista turret" if tl >= 3 else "Tower archers"))
                )
                self.events.append(Event("tower", target=tgt.uid, amount=dmg, cells=(tower, tgt.cell),
                                         text=f"{who} hit {tgt.name}: -{dmg}"))
                self._hurt(tgt, dmg, nerve_shock)
        if has_ballista_work:
            origin = (WALL_COL, 3)
            foes = [e for e in self.alive(RAIDERS) if dist(e.cell, origin) <= t_range + 2]
            if foes:
                tgt = max(foes, key=lambda e: (e.strength, e.cls.points, -dist(e.cell, origin), -e.uid))
                self.events.append(Event("tower", target=tgt.uid, amount=2, cells=(origin, tgt.cell),
                                         text=f"Ballista Bastion skewered {tgt.name}: -2"))
                self._hurt(tgt, 2, 1)
        if self.is_assault and self.specialization == "foundry":
            # Assaulting from a Siege Foundry brings a field mortar volley against the nearest defender.
            foes = self.alive(RAIDERS)
            if foes:
                tgt = min(foes, key=lambda e: (e.cell[0], e.strength, e.uid))
                self.events.append(Event("tower", target=tgt.uid, amount=1, cells=((0, 3), tgt.cell),
                                         text=f"Field mortar hit {tgt.name}: -1"))
                self._hurt(tgt, 1, 0)
        if self._check_routs():
            return
        if self.is_assault:
            if any(e.cell in self.keep_cells for e in self.alive(GARRISON)):
                self._end(GARRISON, "Your column seized the enemy bastion!")
                return
            if self.round >= self.max_rounds:
                self._end(RAIDERS, "The enemy stronghold held out.")
                return
        else:
            if any(e.cell in self.keep_cells for e in self.alive(RAIDERS)):
                self._end(RAIDERS, "Raiders seized the keep.")
                return
            if self.round >= self.max_rounds:
                self._end(GARRISON, "The fort held until relief came.")
                return
        self.round += 1
        for u in self.units:
            u.acted = False
        self.side = GARRISON if self.round % 2 else RAIDERS
        self.events.append(Event("round", amount=self.round, text=f"Round {self.round}"))

    def pop_events(self) -> list[Event]:
        out, self.events = self.events, []
        return out

    def fielded_troops(self) -> dict[str, list[int]]:
        """Current strength of each hired regiment by unit_id, in roster order (0 = destroyed). Regiments that broke
        and fled keep their strength; heroes and volunteers are left out."""
        out: dict[str, list[int]] = {}
        for u in self.units:
            if u.source == "troop":
                out.setdefault(u.kind, []).append(u.strength)
        return out

    # --- persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        out = {
            "t": self.tier, "sd": self.seed, "sn": self.site_name, "bi": self.biome, "bl": self.band_label,
            "df": self.difficulty, "rt": self.retreated, "r": self.round, "s": self.side, "w": self.winner,
            "rs": self.reason, "a": self.active,
            "wl": [[c, r, hp] for (c, r), hp in self.walls.items()],
            "tw": [list(c) for c in sorted(self.towers)], "fo": [list(c) for c in sorted(self.forest)],
            "tr": [list(c) for c in sorted(self.traps)],
            "u": [[u.side, u.kind, u.name, u.cls.class_id, u.cell[0], u.cell[1], u.facing, u.strength, u.nerve, u.uses,
                   int(u.acted), int(u.braced), int(u.routed), u.steps, u.source, int(u.vet)] for u in self.units],
        }
        if self.mode != "defense":
            out["md"] = self.mode
        if self.specialization:
            out["spz"] = self.specialization
        if self.altar_aura:
            out["al"] = True
        if self.tower_level > 0:
            out["tl"] = int(self.tower_level)
        if self.fort_works:
            out["fw"] = list(self.fort_works)
        return out

    @classmethod
    def from_dict(cls, data: object) -> "WarTableBattle | None":
        """Rebuild a saved battle, or None when the data is not usable."""
        if not isinstance(data, dict):
            return None
        try:
            d: dict = data
            mode = str(d.get("md", "defense"))
            if mode not in ("defense", "assault", "grand_siege"):
                mode = "defense"
            raw_fw = d.get("fw")
            fw = tuple(str(w) for w in raw_fw) if isinstance(raw_fw, list) else ()
            b = cls([], [], tier=int(d["t"]), seed=int(d["sd"]), site_name=str(d["sn"]), biome=str(d["bi"]),
                    band_label=str(d["bl"]), difficulty=str(d["df"]), retreated=bool(d["rt"]),
                    mode=mode, specialization=str(d.get("spz", "")), altar_aura=bool(d.get("al", False)),
                    tower_level=max(0, min(3, int(d.get("tl", 0)))), fort_works=fw)
            b.round, b.side, b.winner = max(1, min(b.max_rounds, int(d["r"]))), str(d["s"]), str(d["w"])
            b.reason, b.active = str(d["rs"]), int(d["a"])
            b.rng = random.Random(b.seed + b.round)
            b.walls = {(int(c), int(r)): int(hp) for c, r, hp in d["wl"]}
            b.towers, b.forest, b.traps = ({(int(c), int(r)) for c, r in d[k]} for k in ("tw", "fo", "tr"))
            for row in d["u"]:
                side, kind, name, cid, c, r, facing, strength, nerve, uses, acted, braced, routed, steps, src = row[:15]
                vet = int(row[15]) if len(row) > 15 else 0
                classes = GARRISON_CLASSES if side == GARRISON else RAIDER_CLASSES
                known = GARRISON_CLASSES if side == GARRISON else SPECIES_CLASS
                if kind not in known or not in_board((int(c), int(r))):
                    return None
                b.units.append(Regiment(
                    len(b.units), str(side), str(kind), str(name), classes[cid], (int(c), int(r)), int(facing) % 4,
                    max(0, min(MAX_STRENGTH, int(strength))), int(nerve), int(uses), bool(acted), bool(braced),
                    bool(routed), int(steps), str(src), max(0, min(2, vet))))
            sides = {u.side for u in b.units}
            if sides != {GARRISON, RAIDERS} or b.side not in sides or b.winner not in ("", GARRISON, RAIDERS):
                return None
            if not -1 <= b.active < len(b.units) or (not b.winner and not b.ready()):
                return None
            return b
        except (KeyError, TypeError, ValueError, IndexError):
            return None

    # --- AI support -----------------------------------------------------------------------------------------
    def keep_distance(self, cell: Cell) -> float:
        """Walking distance from `cell` to the objective keep, counting a wall as extra steps (units are ignored)."""
        if self._keep_dist is None:
            kc = self.keep_cells
            d: dict[Cell, float] = {c: 0.0 for c in kc}
            heap = [(0.0, c) for c in kc]
            while heap:
                cost, c = heapq.heappop(heap)
                if cost > d.get(c, 99.0):
                    continue
                for dx, dy in DIRS:
                    n = (c[0] + dx, c[1] + dy)
                    if not in_board(n):
                        continue
                    step = cost + (4.0 if n in self.walls else 1.5 if n in self.forest else 1.0)
                    if step < d.get(n, 99.0):
                        d[n] = step
                        heapq.heappush(heap, (step, n))
            self._keep_dist = d
        return self._keep_dist.get(cell, 20.0)


@dataclass(frozen=True)
class Plan:
    """One AI activation."""

    uid: int
    cell: Cell
    action: str                     # attack | wall | heal | trap | rally | hold
    target: int = -1
    at: Cell | None = None
    facing: int = -1


class WarTableAI:
    """Greedy one-activation lookahead. Plays either side (auto-resolve uses it for both)."""

    @staticmethod
    def _worth(u: Regiment) -> float:
        return 0.55 + u.cls.points * 0.09

    @classmethod
    def _attack_score(cls, u: Regiment, d: Regiment, pv: AttackPreview) -> float:
        s = pv.damage * cls._worth(d) + pv.nerve_loss * 0.55
        if pv.routs:
            s += 3.0 + d.strength * 0.35 * cls._worth(d)
        s -= pv.counter * cls._worth(u) * 0.9 + pv.counter_nerve * 0.4
        return s - (6.0 if pv.attacker_routs else 0.0)

    @classmethod
    def _position(cls, b: WarTableBattle, u: Regiment, cell: Cell, foes: list[Regiment]) -> float:
        """How good it is for `u` to end its activation on `cell`."""
        near = min((dist(cell, e.cell) for e in foes), default=9)
        attacker_side = GARRISON if b.is_assault else RAIDERS
        if u.side == attacker_side:
            s = -0.95 * b.keep_distance(cell) * (0.55 if u.cls.reach or u.cls.aura else 1.0)
            if cell in b.keep_cells:
                s += 9.0
            if u.cls.reach:
                s -= 0.6 * abs(near - u.cls.reach)
            if u.side == RAIDERS and cell in b.traps:
                s -= 2.0
        else:
            guard = min(dist(cell, (b.wall_col, r)) for r in GATE_ROWS)
            s = -0.55 * guard - 0.10 * near
            intruder = min((b.keep_distance(e.cell) for e in foes), default=9.0)
            if intruder <= 4.0:                         # attackers inside: fall back on the keep
                s -= 0.8 * min(dist(cell, k) for k in b.keep_cells)
            if u.cls.reach or u.cls.special == "heal":
                s -= 1.2 if near <= 2 else 0.0
                behind = (cell[0] > b.wall_col) if b.is_assault else (cell[0] < b.wall_col)
                s += 0.4 if behind else 0.0
        # Standing where many enemies can strike is risky, most of all for irreplaceable commanders.
        risk = sum(1 for e in foes if dist(cell, e.cell) <= (e.cls.reach or e.cls.move + 1))
        s -= risk * (0.55 if u.cls.aura else 0.12 if u.side == RAIDERS else 0.22) * (1.4 - 0.2 * u.cls.armor)
        if cell in b.forest:
            s += 0.25
        return s

    @classmethod
    def plan(cls, b: WarTableBattle) -> Plan | None:
        """Best activation for the side to move."""
        best: tuple[float, Plan] | None = None
        for u in b.ready():
            foes = b.enemies(u)
            here = cls._position(b, u, u.cell, foes)
            for cell, path in b.reachable(u).items():
                steps = len(path) if path else u.steps
                pos = cls._position(b, u, cell, foes) - here
                near = min(foes, key=lambda e: (dist(e.cell, cell), e.uid), default=None)
                facing = direction_to(cell, near.cell) if near is not None else u.facing
                options: list[tuple[float, Plan]] = [(0.2, Plan(u.uid, cell, "hold", facing=facing))]
                for d in b.melee_targets(u, cell) + b.shot_targets(u, cell, steps):
                    pv = b.preview_attack(u, d, cell=cell, steps=steps)
                    s = cls._attack_score(u, d, pv)
                    if d.cell in b.keep_cells:
                        s += 4.0
                    options.append((s, Plan(u.uid, cell, "attack", d.uid)))
                for w in b.wall_targets(u, cell):
                    if w[1] in (1, 2, 5, 6):
                        options.append((2.6 if u.cls.breach else 0.9, Plan(u.uid, cell, "wall", at=w)))
                for f in b.heal_targets(u, cell):
                    gain = min(3, MAX_STRENGTH - f.strength)
                    options.append((gain * cls._worth(f) * 1.1, Plan(u.uid, cell, "heal", f.uid, facing=facing)))
                for c in b.trap_cells(u, cell):
                    if not b.is_assault and c[0] in (3, 4) and c[1] in GATE_ROWS:
                        options.append((2.0, Plan(u.uid, cell, "trap", at=c, facing=facing)))
                if u.cls.special == "rally" and u.uses > 0:
                    lost = sum(min(4, f.max_nerve - f.nerve) for f in b.alive(u.side)
                               if dist(f.cell if f.uid != u.uid else cell, cell) <= AURA_RANGE + 1)
                    options.append((lost * 0.45 - 2.0, Plan(u.uid, cell, "rally", facing=facing)))
                for s, p in options:
                    total = s + pos + b.rng.random() * 0.15
                    if best is None or total > best[0]:
                        best = (total, p)
        return None if best is None else best[1]

    @staticmethod
    def execute(b: WarTableBattle, p: Plan) -> None:
        u = b.units[p.uid]
        if p.cell != u.cell:
            b.move(p.uid, p.cell)
        if b.finished or u.routed or u.acted:
            return
        if p.facing >= 0:
            b.turn(p.uid, p.facing)
        done = False
        if p.action == "attack":
            done = b.attack(p.uid, p.target)
        elif p.action == "wall" and p.at is not None:
            done = b.batter_wall(p.uid, p.at)
        elif p.action == "heal":
            done = b.heal(p.uid, p.target)
        elif p.action == "trap" and p.at is not None:
            done = b.lay_trap(p.uid, p.at)
        elif p.action == "rally":
            done = b.rally(p.uid)
        if not done:
            b.hold(p.uid)

    @classmethod
    def step(cls, b: WarTableBattle) -> bool:
        """Play one activation for the side to move. False when there is nothing left to do."""
        p = None if b.finished else cls.plan(b)
        if p is None:
            return False
        cls.execute(b, p)
        return True

    @classmethod
    def play_out(cls, b: WarTableBattle) -> str:
        """Auto-resolve: the AI plays both sides to the end."""
        for _ in range(b.max_rounds * (FIELD_CAP_T5 + HERO_COUNT + MAX_RAIDERS + 6) + 1):
            if not cls.step(b):
                break
        return b.winner


def practice_battle(site_id: str, *, tier: int, troops: dict[str, int], difficulty: str = "raid", serial: int = 0,
                    veterancies: dict[str, list[int]] | None = None, specialization: str = "",
                    tower_level: int = 0, fort_works: tuple[str, ...] = ()) -> WarTableBattle:
    """A no-stakes battle at a fort: its garrison (or volunteers) against a regional warband of matching size."""
    from core.explorer_roster import WANDERER_HANDLES
    from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, pick_skirmish_raiders

    site = OUTPOST_SITE_BY_ID[site_id]
    seed = _crc(f"wartable|{site_id}|{int(serial)}")
    start = seed % len(WANDERER_HANDLES)
    heroes = tuple(WANDERER_HANDLES[(start + i * 3) % len(WANDERER_HANDLES)] for i in range(HERO_COUNT))
    diff = difficulty if difficulty in DIFFICULTIES else "raid"
    army = garrison_army(troops, heroes, veterancies=veterancies, apothecary=(specialization == "apothecary"),
                         field_cap=field_cap_for_tier(tier))
    band = pick_skirmish_raiders(site, serial=int(serial) + 1, n_explorers=3, seed=seed % 9973, tier=tier)
    species = mixed_warband(band.species, [s for b in site.garrison_bands for s in b.species], seed)
    # Elite garrisons are worth many points but act no more often than cheap ones, so high tiers face a bit less.
    scale = DIFFICULTIES[diff][1] - 0.04 * max(0, tier - 3)
    foes = raider_army(species, army_points(army) * scale)
    return WarTableBattle(army, foes, tier=tier, seed=seed, site_name=site.name, biome=site.primary_biome,
                          band_label=band.label, difficulty=diff, specialization=specialization,
                          tower_level=int(tower_level), fort_works=tuple(fort_works))


def raid_battle(site_id: str, *, tier: int, troops: dict[str, int], strengths: dict[str, list[int]],
                heroes: tuple[str, ...], hero_strengths: tuple[int, ...] = (), band_label: str, species: tuple[str, ...],
                seed: int, raider_scale: float = 1.0, veterancies: dict[str, list[int]] | None = None,
                specialization: str = "", relief: list[tuple[str, int, int]] | None = None,
                grand_siege: bool = False, tower_level: int = 0,
                fort_works: tuple[str, ...] = ()) -> WarTableBattle:
    """A real raid (or Grand Siege): the fort's own regiments, rallying explorers, and any relief column against
    the skirmish's warband. `raider_scale` carries night, storms, and 3D skirmish carry-over."""
    from core.frontier_outposts_site import OUTPOST_SITE_BY_ID

    site = OUTPOST_SITE_BY_ID[site_id]
    army = garrison_army(
        troops, heroes[:RAID_HEROES], strengths, hero_strengths,
        veterancies=veterancies, apothecary=(specialization == "apothecary"), relief=relief,
        field_cap=field_cap_for_tier(tier),
    )
    band = mixed_warband(species, [s for b in site.garrison_bands for s in b.species], seed)
    gs_mult = 1.35 if grand_siege else 1.0
    budget = RAID_POINTS[max(1, min(5, int(tier))) - 1] * max(0.1, raider_scale) * gs_mult
    foes = raider_army(band, budget)
    if grand_siege:
        foes.insert(0, ArmyEntry("ogre", "Coalition Warlord", RAIDER_CLASSES["warlord"]))
    mode = "grand_siege" if grand_siege else "defense"
    diff = "grand_siege" if grand_siege else "real"
    return WarTableBattle(army, foes, tier=tier, seed=seed, site_name=site.name, biome=site.primary_biome,
                          band_label=band_label, difficulty=diff, mode=mode, specialization=specialization,
                          tower_level=int(tower_level), fort_works=tuple(fort_works))


def castle_battle(*, tier: int, guard: dict[str, int], heroes: tuple[str, ...], relief: list[tuple[str, int, int]],
                  species: tuple[str, ...], band_label: str, budget: float, seed: int, site_name: str) -> WarTableBattle:
    """A raider warhost at the gates of Crownwatch Castle (`core/crown_seat.py`): the castle guard, rallying explorers and
    relief from the player's forts against `budget` points of raiders under a Warlord."""
    army = garrison_army(guard, heroes[:RAID_HEROES], relief=relief, field_cap=field_cap_for_tier(5))
    lord = ArmyEntry("ogre", "Warhost Warlord", RAIDER_CLASSES["warlord"])
    foes = [lord] + raider_army(mixed_warband(species, ["orc", "goblin", "banner_shaman", "keep_sapper"], seed),
                                max(6.0, budget - lord.cls.points))
    return WarTableBattle(army, foes, tier=tier, seed=seed, site_name=site_name, biome="crownwatch", band_label=band_label,
                          difficulty="castle")


_HOST_BAND: tuple[str, ...] = ("orc", "pirate", "keep_sapper", "ogre", "banner_shaman", "goblin", "ogre_mage")


def _overseas_army(army: list[tuple[str, int, int]], heroes: tuple[str, ...]) -> list[ArmyEntry]:
    """Explorers, then the regiments in the order given, so that `core.crown_invasion` can match them up afterwards."""
    return [ArmyEntry("hero", h, GARRISON_CLASSES["hero"], source="hero") for h in heroes[:RAID_HEROES]] + [
        ArmyEntry(u, TROOP_BY_ID[u].name, GARRISON_CLASSES[u], max(1, min(MAX_STRENGTH, int(s))), "troop", vet=vet_rank(w))
        for u, s, w in army]


def _host_band(beasts: bool, band: tuple[str, ...] = ()) -> tuple[str, ...]:
    """The Host's regiments: a warlord's own mix (`core.war_tide.Warlord.band`) or the usual one, without beasts if it has none."""
    if band:
        return band if beasts else tuple(s for s in band if SPECIES_CLASS[s] != "beast")
    return ("orc", "raptor", *_HOST_BAND[1:]) if beasts else _HOST_BAND


def landing_battle(*, army: list[tuple[str, int, int]], heroes: tuple[str, ...], budget: float, beasts: bool,
                   altar_aura: bool, seed: int, band: tuple[str, ...] = ()) -> WarTableBattle:
    """The Crown's army storming the Host's camp on Wyrmfall Strand (`core/crown_invasion.py`)."""
    return WarTableBattle(_overseas_army(army, heroes), raider_army(_host_band(beasts, band), budget), tier=3, seed=seed,
                          site_name="Wyrmfall Strand", biome="farshore", band_label="the Host", difficulty="landing",
                          mode="assault", altar_aura=altar_aura)


def beachhead_battle(*, army: list[tuple[str, int, int]], heroes: tuple[str, ...], tier: int, budget: float, beasts: bool,
                     site_name: str, seed: int, band: tuple[str, ...] = ()) -> WarTableBattle:
    """The Host at the walls of the Crown's beachhead. Sailors fill a garrison thinner than `MIN_TROOPS`."""
    ours = _overseas_army(army, heroes)
    ours += [ArmyEntry("militia", "Ship's Crew", GARRISON_CLASSES["militia"], source="volunteer")
             for _ in range(max(0, MIN_TROOPS - len(army)))]
    return WarTableBattle(ours, raider_army(_host_band(beasts, band), budget), tier=tier, seed=seed, site_name=site_name,
                          biome="farshore", band_label="the Host", difficulty="beachhead", tower_level=max(0, tier - 2))


def throne_battle(*, army: list[tuple[str, int, int]], heroes: tuple[str, ...], warlord: str, budget: float, beasts: bool,
                  seat_stands: bool, seed: int, band: tuple[str, ...] = ()) -> WarTableBattle:
    """The march on the Hollow Throne (`core/war_tide.py`): the warlord and the last of the Host, behind walls if the seat stands."""
    lord = ArmyEntry("ogre", warlord, RAIDER_CLASSES["warlord"])
    foes = [lord] + raider_army(_host_band(beasts, band), max(6.0, budget - lord.cls.points))
    return WarTableBattle(_overseas_army(army, heroes), foes, tier=3 if seat_stands else 1, seed=seed, site_name="Hollow Throne",
                          biome="farshore", band_label="the Host", difficulty="throne", mode="assault", altar_aura=seat_stands)


def assault_battle(origin_site_id: str, target_site_id: str, *, target_tier: int, troops: dict[str, int],
                   strengths: dict[str, list[int]], heroes: tuple[str, ...], seed: int,
                   veterancies: dict[str, list[int]] | None = None, specialization: str = "",
                   sabotaged: bool = False, raider_scale: float = 1.0,
                   extra_species: tuple[str, ...] = ()) -> WarTableBattle:
    """An offensive War Table siege launched from a chartered T5 Citadel against an adjacent Monster stronghold."""
    from core.frontier_outposts_site import OUTPOST_SITE_BY_ID, pick_garrison_band

    target = OUTPOST_SITE_BY_ID[target_site_id]
    army = garrison_army(
        troops, heroes[:3], strengths,
        veterancies=veterancies, apothecary=(specialization == "apothecary"), include_volunteers=False,
        field_cap=FIELD_CAP_T5,
    )
    band = pick_garrison_band(target, stage="raider_camp", serial=max(1, seed % 997), seed=seed % 9973, tier=target_tier)
    pool = list(band.species) + [s for s in extra_species if s in SPECIES_CLASS]
    species = mixed_warband(tuple(pool), [s for b in target.garrison_bands for s in b.species], seed)
    budget = RAID_POINTS[max(1, min(5, int(target_tier))) - 1] * max(0.25, raider_scale)
    foes = raider_army(species, budget)
    altar_aura = (int(target_tier) >= 4) and not sabotaged
    return WarTableBattle(
        army, foes, tier=target_tier, seed=seed, site_name=f"Assault on {target.name}", biome=target.primary_biome,
        band_label=band.label, difficulty="assault", mode="assault", specialization=specialization,
        altar_aura=altar_aura,
    )
