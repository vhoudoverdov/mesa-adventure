"""Minimal engine-agnostic quest log model (placeholder until true quests are implemented).

The Character screen's Quest Log tab reads `QuestLog.active()`. Nothing in the game awards
quests yet; future systems should call `QuestLog.add()` / `QuestObjective.progress`.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class QuestObjective:
    text: str
    current: int = 0
    target: int = 1

    @property
    def done(self) -> bool:
        return self.current >= self.target

    def progress_label(self) -> str:
        if self.target <= 1:
            return "[x]" if self.done else "[ ]"
        return f"{min(self.current, self.target)}/{self.target}"


@dataclass
class Quest:
    quest_id: str
    title: str
    description: str = ""
    giver: str = ""
    objectives: list[QuestObjective] = field(default_factory=list)
    completed: bool = False
    xp_reward: int = 0


class QuestLog:
    """Ordered collection of the player's quests."""

    def __init__(self) -> None:
        self.quests: list[Quest] = []

    def add(self, quest: Quest) -> bool:
        if any(q.quest_id == quest.quest_id for q in self.quests):
            return False
        self.quests.append(quest)
        return True

    def get(self, quest_id: str) -> Quest | None:
        return next((q for q in self.quests if q.quest_id == quest_id), None)

    def complete(self, quest_id: str) -> bool:
        q = self.get(quest_id)
        if q is None or q.completed:
            return False
        q.completed = True
        return True

    def active(self) -> list[Quest]:
        return [q for q in self.quests if not q.completed]
