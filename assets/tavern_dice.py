"""Engine-agnostic Tavern Poker Dice game rules, hand evaluator, AI, and wager state machine.

Played immersively at a real 3D table inside The Pinecrest Inn against any ground-floor
tavern patron (or Innkeeper Bramwell). Supports friendly (0c) or copper-wagered matches
integrated with `core.currency.Currency`.
"""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field

from core.currency import Currency, format_copper


WAGER_OPTIONS: tuple[int, ...] = (0, 20, 60, 200)  # in copper (0 = friendly match)

HAND_NAMES: dict[int, str] = {
    7: "Five of a Kind",
    6: "Four of a Kind",
    5: "Full House",
    4: "Straight",
    3: "Three of a Kind",
    2: "Two Pair",
    1: "One Pair",
    0: "High Die",
}

OPP_WIN_LINES: tuple[str, ...] = (
    "Ha! Fortune favors the tavern tonight!",
    "Better luck next roll, traveler!",
    "Those ivory dice had a mind of their own, eh?",
    "I'll buy the next round with that copper!",
)

OPP_LOSE_LINES: tuple[str, ...] = (
    "Well rolled! You've got a lucky wrist!",
    "Blast—my crimson dice betrayed me!",
    "Fair and square! That pot is all yours.",
    "Remind me never to wager my boots against you!",
)

OPP_DRAW_LINES: tuple[str, ...] = (
    "A dead tie! Keep your coin and let's roll again!",
    "Evenly matched—great throw!",
    "Split pot! That was a close one.",
)


@dataclass(frozen=True)
class DiceHand:
    rank: int                 # 0..7 (higher wins)
    tiebreakers: tuple[int, ...]
    label: str

    @property
    def sort_key(self) -> tuple[int, tuple[int, ...]]:
        return (self.rank, self.tiebreakers)


def evaluate_poker_dice(values: tuple[int, ...] | list[int]) -> DiceHand:
    """Evaluate a 5-die Poker Dice hand with full tie-breaker ordering."""
    vals = sorted((int(v) for v in values), reverse=True)
    counts = Counter(vals)
    # Sort groups by (count desc, face value desc)
    groups = sorted(counts.items(), key=lambda kv: (kv[1], kv[0]), reverse=True)
    freq = tuple(c for _, c in groups)
    tb = tuple(v for v, _ in groups)

    if freq == (5,):
        rank = 7
    elif freq == (4, 1):
        rank = 6
    elif freq == (3, 2):
        rank = 5
    elif sorted(vals) in ([1, 2, 3, 4, 5], [2, 3, 4, 5, 6]):
        rank = 4
        tb = (max(vals),)
    elif freq == (3, 1, 1):
        rank = 3
    elif freq == (2, 2, 1):
        rank = 2
    elif freq == (2, 1, 1, 1):
        rank = 1
    else:
        rank = 0
        tb = tuple(vals)

    return DiceHand(rank=rank, tiebreakers=tb, label=HAND_NAMES[rank])


def choose_ai_holds(values: list[int]) -> list[bool]:
    """Smart opponent hold strategy: keep straights, full houses, pairs/trips/quads, or high 5/6s."""
    hand = evaluate_poker_dice(values)
    if hand.rank >= 4:
        # Straight, Full House, Four/Five of a Kind -> keep all!
        return [True] * len(values)
    counts = Counter(values)
    if hand.rank in (1, 2, 3):
        # Hold all dice that belong to pairs / trips
        return [counts[v] >= 2 for v in values]
    # High die only: hold 5s and 6s, reroll the rest
    holds = [v >= 5 for v in values]
    if not any(holds):
        best = max(values)
        idx = values.index(best)
        holds[idx] = True
    return holds


class TavernDiceSession:
    """Interactive state machine for a single immersive tabletop Poker Dice match."""

    IDLE = "idle"
    WAGER = "wager"
    PLAYER_ROLLING = "player_rolling"
    PLAYER_HOLD = "player_hold"
    PLAYER_REROLLING = "player_rerolling"
    OPP_ROLLING = "opp_rolling"
    OPP_THINKING = "opp_thinking"
    OPP_REROLLING = "opp_rerolling"
    SHOWDOWN = "showdown"

    ROLL_DURATION = 0.58
    OPP_THINK_DURATION = 0.72

    def __init__(self, seed: int | None = None) -> None:
        self.rng = random.Random(seed)
        self.state: str = self.IDLE
        self.opponent_name: str = ""
        self.opponent_npc_id: str = ""
        self.wager_copper: int = 5
        self.wager_idx: int = 1

        self.player_dice: list[int] = [1, 2, 3, 4, 5]
        self.player_held: list[bool] = [False] * 5
        self.opp_dice: list[int] = [1, 2, 3, 4, 5]
        self.opp_held: list[bool] = [False] * 5

        self.state_timer: float = 0.0
        self.outcome: str = ""       # "win" | "lose" | "draw" | ""
        self.outcome_text: str = ""
        self.opponent_reaction: str = ""
        self.player_wins: int = 0
        self.opp_wins: int = 0

    @property
    def is_active(self) -> bool:
        return self.state != self.IDLE

    @property
    def player_hand(self) -> DiceHand:
        return evaluate_poker_dice(self.player_dice)

    @property
    def opp_hand(self) -> DiceHand:
        return evaluate_poker_dice(self.opp_dice)

    def start(self, opponent_name: str, opponent_npc_id: str, currency: Currency) -> None:
        self.opponent_name = opponent_name
        self.opponent_npc_id = opponent_npc_id
        self.state = self.WAGER
        self.state_timer = 0.0
        self.outcome = ""
        self.outcome_text = ""
        self.opponent_reaction = ""
        self.player_held = [False] * 5
        self.opp_held = [False] * 5
        # Default to the smallest real wager if affordable, otherwise friendly 0c
        if currency.total_copper >= WAGER_OPTIONS[1]:
            self.wager_idx = 1
        else:
            self.wager_idx = 0
        self.wager_copper = WAGER_OPTIONS[self.wager_idx]

    def stop(self) -> None:
        self.state = self.IDLE
        self.outcome = ""
        self.outcome_text = ""

    def select_wager_index(self, idx: int, currency: Currency) -> tuple[bool, str]:
        if self.state != self.WAGER:
            return False, ""
        if idx < 0 or idx >= len(WAGER_OPTIONS):
            return False, ""
        amt = WAGER_OPTIONS[idx]
        if amt > currency.total_copper:
            return False, f"Need {format_copper(amt)} to place that wager!"
        self.wager_idx = idx
        self.wager_copper = amt
        lbl = "Friendly (0c)" if amt == 0 else format_copper(amt)
        return True, f"Wager set to {lbl}"

    def confirm_wager_and_roll(self, currency: Currency) -> tuple[bool, str]:
        if self.state != self.WAGER:
            return False, ""
        if self.wager_copper > currency.total_copper:
            self.wager_idx = 0
            self.wager_copper = 0
            return False, "Not enough copper for that wager—switched to Friendly (0c)!"
        if self.wager_copper > 0:
            currency.spend(self.wager_copper)
        self.player_held = [False] * 5
        self.opp_held = [False] * 5
        self.player_dice = [self.rng.randint(1, 6) for _ in range(5)]
        self.state = self.PLAYER_ROLLING
        self.state_timer = 0.0
        self.outcome = ""
        self.outcome_text = ""
        self.opponent_reaction = ""
        return True, "Rolling your dice..."

    def toggle_hold(self, die_idx: int) -> bool:
        if self.state != self.PLAYER_HOLD or not (0 <= die_idx < 5):
            return False
        self.player_held[die_idx] = not self.player_held[die_idx]
        return self.player_held[die_idx]

    def finish_player_turn(self) -> bool:
        """Reroll all unheld player dice (or proceed straight to opponent's roll if all 5 are held)."""
        if self.state != self.PLAYER_HOLD:
            return False
        if all(self.player_held):
            self._begin_opponent_roll()
            return True
        for i in range(5):
            if not self.player_held[i]:
                self.player_dice[i] = self.rng.randint(1, 6)
        self.state = self.PLAYER_REROLLING
        self.state_timer = 0.0
        return True

    def _begin_opponent_roll(self) -> None:
        self.opp_held = [False] * 5
        self.opp_dice = [self.rng.randint(1, 6) for _ in range(5)]
        self.state = self.OPP_ROLLING
        self.state_timer = 0.0

    def _resolve_showdown(self, currency: Currency) -> str:
        p_hand = self.player_hand
        o_hand = self.opp_hand
        if p_hand.sort_key > o_hand.sort_key:
            self.outcome = "win"
            self.player_wins += 1
            if self.wager_copper > 0:
                currency.add(self.wager_copper * 2)
                self.outcome_text = f"YOU WIN! {p_hand.label} beats {o_hand.label} (+{format_copper(self.wager_copper)})"
            else:
                self.outcome_text = f"YOU WIN! {p_hand.label} beats {o_hand.label} (Friendly)"
            self.opponent_reaction = self.rng.choice(OPP_LOSE_LINES)
        elif o_hand.sort_key > p_hand.sort_key:
            self.outcome = "lose"
            self.opp_wins += 1
            if self.wager_copper > 0:
                self.outcome_text = f"{self.opponent_name} WINS! {o_hand.label} beats {p_hand.label} (-{format_copper(self.wager_copper)})"
            else:
                self.outcome_text = f"{self.opponent_name} WINS! {o_hand.label} beats {p_hand.label} (Friendly)"
            self.opponent_reaction = self.rng.choice(OPP_WIN_LINES)
        else:
            self.outcome = "draw"
            if self.wager_copper > 0:
                currency.add(self.wager_copper)
                self.outcome_text = f"DRAW! Both rolled {p_hand.label} ({format_copper(self.wager_copper)} returned)"
            else:
                self.outcome_text = f"DRAW! Both rolled {p_hand.label}"
            self.opponent_reaction = self.rng.choice(OPP_DRAW_LINES)
        self.state = self.SHOWDOWN
        self.state_timer = 0.0
        return self.outcome

    def play_again(self, currency: Currency) -> None:
        if self.state != self.SHOWDOWN:
            return
        self.start(self.opponent_name, self.opponent_npc_id, currency)

    def update(self, dt: float, currency: Currency) -> bool:
        """Advance roll/AI timers. Returns True on the exact tick SHOWDOWN is reached."""
        if not self.is_active:
            return False
        self.state_timer += min(dt, 0.05)

        if self.state == self.PLAYER_ROLLING and self.state_timer >= self.ROLL_DURATION:
            self.state = self.PLAYER_HOLD
            self.state_timer = 0.0
        elif self.state == self.PLAYER_REROLLING and self.state_timer >= self.ROLL_DURATION:
            self._begin_opponent_roll()
        elif self.state == self.OPP_ROLLING and self.state_timer >= self.ROLL_DURATION:
            self.opp_held = choose_ai_holds(self.opp_dice)
            self.state = self.OPP_THINKING
            self.state_timer = 0.0
        elif self.state == self.OPP_THINKING and self.state_timer >= self.OPP_THINK_DURATION:
            if all(self.opp_held):
                self._resolve_showdown(currency)
                return True
            for i in range(5):
                if not self.opp_held[i]:
                    self.opp_dice[i] = self.rng.randint(1, 6)
            self.state = self.OPP_REROLLING
            self.state_timer = 0.0
        elif self.state == self.OPP_REROLLING and self.state_timer >= self.ROLL_DURATION:
            self._resolve_showdown(currency)
            return True

        return False
