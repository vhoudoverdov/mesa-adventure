"""Engine-agnostic orthogonally-adjacent elemental grid-flip card game (`BestiaryMatch`) and NPC AI.

Zero Ursina/Panda3D imports. Uses `core.card_catalog.CARD_CATALOG` and `core.elements.affinity_for`
so every elemental matchup mirrors `mesa-adventure`'s real combat affinities.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import random
import zlib

from core.card_catalog import ALL_CARD_IDS, CARD_CATALOG, CardSpec, EXPLORER_HOLO_CHANCE
from core.elements import Element, affinity_for

ORTHOGONAL_DIRS: tuple[tuple[int, int], ...] = ((-1, 0), (1, 0), (0, -1), (0, 1))
WEAKNESS_BONUS: int = 3
RESIST_PENALTY: int = 2


def _stable_seed(key: str) -> int:
    return zlib.crc32(key.encode("utf-8")) & 0xFFFFFFFF


@dataclass
class HandCard:
    """One card held in a player's or opponent's match hand."""

    species_id: str
    holo: bool = False

    @property
    def spec(self) -> CardSpec:
        return CARD_CATALOG[self.species_id]


@dataclass
class BoardCard:
    """One card placed on the tabletop grid."""

    species_id: str
    owner: str  # "player" | "opponent"
    holo: bool = False

    @property
    def spec(self) -> CardSpec:
        return CARD_CATALOG[self.species_id]


@dataclass(frozen=True)
class FlipPreview:
    """Preview of an orthogonal matchup against one adjacent enemy cell."""

    row: int
    col: int
    will_flip: bool
    modifier: int  # +3 (weak), -2 (resist), 0 (neutral)
    eff_power: int
    def_power: int
    reason: str  # "weakness" | "power" | "resisted" | "too_weak"


@dataclass(frozen=True)
class PlacementResult:
    """Outcome of placing a card on the board."""

    ok: bool
    error: str = ""
    row: int = -1
    col: int = -1
    card: BoardCard | None = None
    flips: tuple[FlipPreview, ...] = ()
    player_score: int = 0
    opponent_score: int = 0
    finished: bool = False
    winner: str | None = None  # "player" | "opponent" | "draw" | None


def elemental_clash_modifier(attacker: CardSpec, defender: CardSpec) -> int:
    """Return `+3` if defender is weak to attacker's element, `-2` if resisted, else `0`."""
    aff = affinity_for(defender.species_id, defender.family.lower())
    mult = float(aff.get(attacker.element, 1.0))
    if mult > 1.0:
        return WEAKNESS_BONUS
    if mult < 1.0:
        return -RESIST_PENALTY
    return 0


def evaluate_orthogonal_clash(attacker: CardSpec, defender: CardSpec) -> tuple[bool, int, int, str]:
    """Evaluate whether `attacker` flips `defender`.

    Weakness (`+3`) wins ties (`>=`); neutral and resisted matchups require strictly greater power (`>`).
    """
    mod = elemental_clash_modifier(attacker, defender)
    eff = attacker.power + mod
    if mod > 0:
        if eff >= defender.power:
            return True, mod, eff, "weakness"
        return False, mod, eff, "too_weak"
    if eff > defender.power:
        return True, mod, eff, "power"
    return False, mod, eff, "resisted" if mod < 0 else "too_weak"


class BestiaryMatch:
    """State and rules for a 3x3 (5-card) or 4x4 (8-card) Bestiary Card match."""

    def __init__(
        self,
        player_hand: list[tuple[str, bool]],
        opponent_hand: list[tuple[str, bool]],
        *,
        opponent_id: str = "tavern_patron",
        opponent_name: str = "Tavern Regular",
        difficulty: str = "regular",
        board_size: int = 3,
        first_turn: str = "player",
        wager_copper: int = 0,
    ) -> None:
        self.board_size: int = 4 if int(board_size) >= 4 else 3
        self.opponent_id: str = str(opponent_id)
        self.opponent_name: str = str(opponent_name)
        self.difficulty: str = difficulty if difficulty in ("novice", "regular", "master") else "regular"
        self.wager_copper: int = max(0, int(wager_copper))

        self.player_hand: list[HandCard] = [HandCard(sid, bool(h)) for sid, h in player_hand if sid in CARD_CATALOG]
        self.opponent_hand: list[HandCard] = [HandCard(sid, bool(h)) for sid, h in opponent_hand if sid in CARD_CATALOG]
        # Remember opponent's initial hand for post-match prize claim
        self.opponent_initial_hand: tuple[tuple[str, bool], ...] = tuple(
            (c.species_id, c.holo) for c in self.opponent_hand
        )

        self.board: list[list[BoardCard | None]] = [
            [None for _ in range(self.board_size)] for _ in range(self.board_size)
        ]
        self.turn: str = "opponent" if first_turn == "opponent" else "player"
        self.finished: bool = False
        self.winner: str | None = None
        self.prize_claimed: bool = False
        self.last_flips: tuple[FlipPreview, ...] = ()

    def scores(self) -> tuple[int, int]:
        """Return `(player_board_count, opponent_board_count)`."""
        p_cnt = 0
        o_cnt = 0
        for row in self.board:
            for cell in row:
                if cell is not None:
                    if cell.owner == "player":
                        p_cnt += 1
                    else:
                        o_cnt += 1
        return p_cnt, o_cnt

    def empty_cells(self) -> list[tuple[int, int]]:
        return [
            (r, c)
            for r in range(self.board_size)
            for c in range(self.board_size)
            if self.board[r][c] is None
        ]

    def preview_flips(self, side: str, species_id: str, row: int, col: int) -> list[FlipPreview]:
        """Return orthogonal clash previews if `side` places `species_id` at `(row, col)`."""
        if not (0 <= row < self.board_size and 0 <= col < self.board_size):
            return []
        if self.board[row][col] is not None or species_id not in CARD_CATALOG:
            return []
        atk_spec = CARD_CATALOG[species_id]
        enemy = "opponent" if side == "player" else "player"
        previews: list[FlipPreview] = []
        for dr, dc in ORTHOGONAL_DIRS:
            nr, nc = row + dr, col + dc
            if 0 <= nr < self.board_size and 0 <= nc < self.board_size:
                adj = self.board[nr][nc]
                if adj is not None and adj.owner == enemy:
                    will_flip, mod, eff, reason = evaluate_orthogonal_clash(atk_spec, adj.spec)
                    previews.append(
                        FlipPreview(
                            row=nr,
                            col=nc,
                            will_flip=will_flip,
                            modifier=mod,
                            eff_power=eff,
                            def_power=adj.spec.power,
                            reason=reason,
                        )
                    )
        return previews

    def place_card(self, side: str, hand_idx: int, row: int, col: int) -> PlacementResult:
        """Place `hand_idx` from `side`'s hand onto `(row, col)` and resolve orthogonal flips."""
        if self.finished:
            return PlacementResult(False, "Match is already finished.")
        if side != self.turn:
            return PlacementResult(False, "It is not your turn.")
        if not (0 <= row < self.board_size and 0 <= col < self.board_size):
            return PlacementResult(False, "Out of bounds.")
        if self.board[row][col] is not None:
            return PlacementResult(False, "That square is already occupied.")

        hand = self.player_hand if side == "player" else self.opponent_hand
        if not (0 <= hand_idx < len(hand)):
            return PlacementResult(False, "Invalid hand card.")

        previews = self.preview_flips(side, hand[hand_idx].species_id, row, col)
        hc = hand.pop(hand_idx)
        placed = BoardCard(species_id=hc.species_id, owner=side, holo=hc.holo)
        self.board[row][col] = placed

        flipped: list[FlipPreview] = []
        for pv in previews:
            if pv.will_flip:
                target = self.board[pv.row][pv.col]
                if target is not None:
                    target.owner = side
                    flipped.append(pv)
        self.last_flips = tuple(flipped)

        p_score, o_score = self.scores()
        next_side = "opponent" if side == "player" else "player"
        next_hand = self.player_hand if next_side == "player" else self.opponent_hand
        if not self.empty_cells() or not next_hand:
            self.finished = True
            if p_score > o_score:
                self.winner = "player"
            elif o_score > p_score:
                self.winner = "opponent"
            else:
                self.winner = "draw"
        else:
            self.turn = next_side

        return PlacementResult(
            ok=True,
            row=row,
            col=col,
            card=placed,
            flips=tuple(flipped),
            player_score=p_score,
            opponent_score=o_score,
            finished=self.finished,
            winner=self.winner,
        )

    @property
    def has_unclaimed_prize(self) -> bool:
        return self.winner == "player" and not self.prize_claimed and bool(self.opponent_initial_hand)

    def best_prize_index(self) -> int:
        """The prize taken for a winner who leaves without choosing: a Holographic card first, then the highest Power."""
        hand = self.opponent_initial_hand
        return max(range(len(hand)), key=lambda i: (hand[i][1], CARD_CATALOG[hand[i][0]].power))

    @property
    def leaving_concedes(self) -> bool:
        """True for a Card Cup match in progress: once a card is down, walking away loses it."""
        started = any(cell is not None for row in self.board for cell in row)
        return self.opponent_id.startswith("tourney:") and started and not self.finished

    def concede(self) -> None:
        """The player gives up the match."""
        self.finished = True
        self.winner = "opponent"

    def clone(self) -> BestiaryMatch:
        """Lightweight deep copy used by Master AI lookahead."""
        m = BestiaryMatch(
            [(c.species_id, c.holo) for c in self.player_hand],
            [(c.species_id, c.holo) for c in self.opponent_hand],
            opponent_id=self.opponent_id,
            opponent_name=self.opponent_name,
            difficulty=self.difficulty,
            board_size=self.board_size,
            first_turn=self.turn,
            wager_copper=self.wager_copper,
        )
        for r in range(self.board_size):
            for c in range(self.board_size):
                cell = self.board[r][c]
                if cell is not None:
                    m.board[r][c] = BoardCard(cell.species_id, cell.owner, cell.holo)
        m.finished = self.finished
        m.winner = self.winner
        return m


class CardAI:
    """Opponent move selection across `novice`, `regular`, and `master` tiers."""

    @staticmethod
    def choose_move(
        match: BestiaryMatch,
        side: str = "opponent",
        rng: random.Random | None = None,
    ) -> tuple[int, int, int] | None:
        """Return `(hand_idx, row, col)` for `side`, or `None` if no legal move exists."""
        hand = match.opponent_hand if side == "opponent" else match.player_hand
        empties = match.empty_cells()
        if not hand or not empties or match.finished:
            return None

        r = rng or random
        scored: list[tuple[float, int, int, int]] = []
        n = match.board_size
        corners = {(0, 0), (0, n - 1), (n - 1, 0), (n - 1, n - 1)}

        for hi, hc in enumerate(hand):
            for row, col in empties:
                pvs = match.preview_flips(side, hc.species_id, row, col)
                flips = sum(1 for pv in pvs if pv.will_flip)
                # Prefer corners slightly (fewer exposed orthogonal flanks) and save highest power when flips == 0
                pos_bonus = 0.35 if (row, col) in corners else 0.0
                power_pen = -hc.spec.power * 0.04 if flips == 0 else hc.spec.power * 0.02
                score = flips * 2.0 + pos_bonus + power_pen

                if match.difficulty == "master" and len(empties) <= 12:
                    # 1-step counter-flip penalty: see how many flips the enemy can get in response
                    sim = match.clone()
                    sim.place_card(side, hi, row, col)
                    if not sim.finished:
                        enemy = "player" if side == "opponent" else "opponent"
                        e_hand = sim.player_hand if enemy == "player" else sim.opponent_hand
                        worst_reply = 0
                        for ehc in e_hand:
                            for er, ec in sim.empty_cells():
                                e_flips = sum(1 for pv in sim.preview_flips(enemy, ehc.species_id, er, ec) if pv.will_flip)
                                if e_flips > worst_reply:
                                    worst_reply = e_flips
                        score -= worst_reply * 1.15

                scored.append((score, hi, row, col))

        scored.sort(key=lambda t: t[0], reverse=True)
        if match.difficulty == "novice" and len(scored) > 1:
            top = scored[: min(3, len(scored))]
            _, hi, row, col = r.choice(top)
            return hi, row, col
        _, hi, row, col = scored[0]
        return hi, row, col


# --- Themed NPC Deck Builder --------------------------------------------------

_NPC_THEMES: dict[str, tuple[tuple[str, ...], str, int, int]] = {
    # npc_id substring -> (preferred families/elements, difficulty, max_power, wager_copper)
    "maren": (("Undead", "Ooze", "shadow", "nature"), "master", 7, 180),
    "orlan": (("Aquatic", "water", "frost"), "master", 8, 250),
    "quill": (("Fiend", "arcane", "time", "shadow"), "master", 8, 220),
    "librarian": (("Fiend", "Ooze", "arcane", "time"), "regular", 6, 90),
    "vane": (("Humanoid", "holy", "earth"), "regular", 6, 100),
    "halvar": (("Beast", "Humanoid", "earth", "frost"), "regular", 6, 95),
    "innkeeper": (("Beast", "Critter", "Humanoid"), "novice", 5, 50),
    "cleric": (("Humanoid", "holy"), "regular", 6, 85),
    "auctioneer": (("Humanoid", "Beast", "Fiend"), "master", 8, 300),
}


def build_npc_deck(
    npc_id: str,
    *,
    level: int = 10,
    hand_size: int = 5,
    seed: int = 0,
) -> tuple[list[tuple[str, bool]], str, int]:
    """Build a deterministic `(hand, difficulty, wager_copper)` for any Townsfolk NPC or Explorer."""
    key = str(npc_id or "patron").lower()
    prefs: tuple[str, ...] = ()
    difficulty = "novice" if level < 12 else ("regular" if level < 35 else "master")
    max_power = 4 if level < 10 else (6 if level < 25 else (8 if level < 55 else 9))
    wager = 35 if level < 10 else (85 if level < 30 else 180)

    for sub, (p_tags, diff, mp, wg) in _NPC_THEMES.items():
        if sub in key:
            prefs = p_tags
            difficulty = diff
            max_power = max(max_power, mp)
            wager = wg
            break

    rng = random.Random(_stable_seed(f"npc_deck:{key}:{seed}"))
    pool: list[str] = []
    for sid in ALL_CARD_IDS:
        spec = CARD_CATALOG[sid]
        if spec.power > max_power:
            continue
        if prefs:
            if spec.family in prefs or spec.element.value in prefs:
                pool.append(sid)
        else:
            pool.append(sid)

    if len(pool) < hand_size:
        pool = [sid for sid in ALL_CARD_IDS if CARD_CATALOG[sid].power <= max_power] or list(ALL_CARD_IDS)

    chosen = rng.sample(pool, k=min(hand_size, len(pool)))
    hand: list[tuple[str, bool]] = []
    for sid in chosen:
        is_holo = difficulty == "master" and rng.random() < EXPLORER_HOLO_CHANCE
        hand.append((sid, is_holo))
    return hand, difficulty, wager
