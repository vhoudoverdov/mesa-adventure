"""Bestiary Cards between named explorers who meet out in the overworld (zero-GPU, engine-independent).

The tavern tables (`EmergenceManager._tick_tavern_patron_games`) only reach whoever is visiting the inn. Here two
explorers who cross paths outdoors may sit down for a match:

  - Near the player `MMOSimulator` stages it: they walk together, sit, play on a crate and the winner speaks up.
  - Elsewhere `tick_hours` rolls one quiet meeting chance per biome and in-game hour.

Both settle through `play`, so stakes, memories, friendships and career wins work the same way. Explorers the player
can see are reported with `note_onscreen` and skipped by the hourly roll, so nobody plays two games at once. Never
toasts. Persisted under `"card_meets"`.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Iterable

from core.explorer_roster import WANDERER_HOMES

# Chance per in-game hour that two free explorers sharing a biome sit down for a match (about 1.5 games a day overall).
MEET_CHANCE_PER_HOUR: float = 0.0045
STAKES: tuple[int, ...] = (10, 15, 20, 30)
MAX_PURSE_SHARE: float = 0.25     # nobody bets more than this much of their purse on a roadside game
MIN_STAKE: int = 5                # below this they play for fun
MAX_STEPS_PER_TICK: int = 72


@dataclass(frozen=True)
class CardMeetResult:
    winner: str
    loser: str
    stake: int      # copper that changed hands (0 = a friendly game)


class CardMeetSim:
    """Decides and settles overworld card games. Owned by `EmergenceManager` (`emergence.card_meets`)."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng: random.Random = rng if rng is not None else random.Random(5150217)
        self.total_games: int = 0
        self._hour_accum: float = 0.0
        self._onscreen: frozenset[str] = frozenset()  # refreshed by `MMOSimulator`, never saved

    def note_onscreen(self, handles: Iterable[str]) -> None:
        """Explorers close enough to the player that their meetings are staged live."""
        self._onscreen = frozenset(handles)

    def play(self, em: Any, a: str, b: str) -> CardMeetResult:
        """Settle one match between explorers `a` and `b`: stake, moods, friendship and career credit."""
        st_a, st_b = em.get_npc_state(a), em.get_npc_state(b)
        stake = min(self.rng.choice(STAKES), int(min(st_a.purse_copper, st_b.purse_copper) * MAX_PURSE_SHARE))
        if stake < MIN_STAKE:
            stake = 0
        edge = 0.5 + max(-0.04, min(0.04, (st_a.mood - st_b.mood) * 0.04))  # same edge as the tavern tables
        winner, loser = (a, b) if self.rng.random() < edge else (b, a)
        st_w, st_l = em.get_npc_state(winner), em.get_npc_state(loser)
        if stake:
            st_w.adjust_purse(stake)
            st_l.adjust_purse(-stake)
            st_w.remember(f"won {stake}c off {loser} at Bestiary Cards out on the trail", mood_delta=0.12)
            st_l.remember(f"lost {stake}c to {winner} at Bestiary Cards out on the trail", mood_delta=-0.08)
        else:
            st_w.remember(f"beat {loser} at a friendly game of Bestiary Cards", mood_delta=0.10)
            st_l.remember(f"played a friendly game of Bestiary Cards with {winner}", mood_delta=0.04)
        sour = stake >= 30
        em.adjust_relationship(
            winner, loser, -0.04 if sour else 0.05,
            note=f"{winner} took {stake}c off {loser} at cards on the trail" if sour
            else f"{winner} and {loser} shared a roadside game of cards",
        )
        for line in em.careers.note_card_win(winner):
            if em.history is not None:
                em.history.record(line, category="world", importance=1)
        self.total_games += 1
        return CardMeetResult(winner, loser, stake)

    def tick_hours(self, em: Any, dt_game_hours: float, busy: Iterable[str] = ()) -> list[CardMeetResult]:
        """Roll the meetings that happen out of the player's sight; returns the games played."""
        if dt_game_hours <= 0.0:
            return []
        self._hour_accum += float(dt_game_hours)
        steps = min(MAX_STEPS_PER_TICK, int(self._hour_accum))
        if steps <= 0:
            return []
        self._hour_accum = 0.0 if steps >= MAX_STEPS_PER_TICK else self._hour_accum - steps
        skip = set(busy) | self._onscreen
        # The live game refreshes this every second, so it lapses by itself once the player goes indoors.
        self._onscreen = frozenset()
        by_biome: dict[str, list[str]] = {}
        for handle, biome in WANDERER_HOMES.items():
            if handle not in skip:
                by_biome.setdefault(biome, []).append(handle)
        games: list[CardMeetResult] = []
        for _ in range(steps):
            for locals_ in by_biome.values():
                if len(locals_) >= 2 and self.rng.random() < MEET_CHANCE_PER_HOUR:
                    a, b = self.rng.sample(locals_, 2)
                    games.append(self.play(em, a, b))
        return games

    def to_dict(self) -> dict[str, Any]:
        return {"n": int(self.total_games), "acc": round(self._hour_accum, 4)}

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        try:
            self.total_games = max(0, int(data.get("n", 0)))
            self._hour_accum = max(0.0, min(1.0, float(data.get("acc", 0.0))))
        except (TypeError, ValueError):
            pass
