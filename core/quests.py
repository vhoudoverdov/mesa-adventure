"""Engine-agnostic RPG Quest system (short-term & long-term quests, objectives, and journal).

Supports quests obtained from notice boards, NPCs, or world discovery. Players must first
accept an available quest into their `QuestLog`, track live objective progress as they play,
and return to the quest source to turn it in once its completion condition is satisfied.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from core.currency import Currency, format_copper
from core.economy import scale_income


QUEST_CATEGORIES: tuple[str, ...] = (
    "gathering",
    "hunting",
    "delivery",
    "dungeon",
    "exploration",
    "crafting",
    "misc",
)

QUEST_CATEGORY_LABELS: dict[str, str] = {
    "gathering": "Gathering",
    "hunting": "Hunting",
    "delivery": "Delivery",
    "dungeon": "Dungeon",
    "exploration": "Exploration",
    "crafting": "Crafting",
    "misc": "Task",
}

# Mapping from legacy notice kinds to (quest_category, objective_kind)
LEGACY_NOTICE_KIND_MAP: dict[str, tuple[str, str]] = {
    "herb": ("gathering", "gather_herb"),
    "fish": ("gathering", "gather_fish"),
    "mine": ("gathering", "gather_mine"),
    "hunt": ("hunting", "defeat_monster"),
    "message": ("delivery", "deliver_message"),
}


@dataclass
class QuestObjective:
    """Single trackable condition/step within a `Quest`."""

    text: str
    current: int = 0
    target: int = 1
    kind: str = "custom"  # e.g. gather_herb, gather_fish, gather_mine, gather_item, defeat_monster, deliver_message, complete_dungeon, visit_location
    target_id: str | None = None
    target_name: str | None = None
    target_biome: str | None = None

    @property
    def done(self) -> bool:
        return self.current >= self.target

    def progress_label(self) -> str:
        if self.target <= 1:
            return "[x]" if self.done else "[ ]"
        return f"{min(self.current, self.target)}/{self.target}"

    def matches(
        self,
        kind: str,
        *,
        target_id: str | None = None,
        target_name: str | None = None,
        biome_id: str | None = None,
    ) -> bool:
        """Return True if an incoming gameplay event matches this objective."""
        if self.kind != kind:
            return False
        if self.target_biome and biome_id and self.target_biome != biome_id:
            return False
        if self.target_id or self.target_name:
            id_match = bool(self.target_id and target_id and self.target_id == target_id)
            name_lo = (target_name or "").strip().lower()
            own_lo = (self.target_name or "").strip().lower()
            name_match = bool(own_lo and name_lo and own_lo == name_lo)
            if not (id_match or name_match):
                return False
        return True

    def advance(self, amount: int = 1) -> tuple[bool, bool]:
        """Advance progress by `amount`. Returns `(progressed, newly_done)`."""
        if self.done or amount <= 0:
            return False, False
        before = self.current
        self.current = min(self.target, self.current + int(amount))
        progressed = self.current > before
        return progressed, progressed and self.done

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "text": self.text,
            "current": int(self.current),
            "target": int(self.target),
            "kind": self.kind,
        }
        if self.target_id:
            d["target_id"] = self.target_id
        if self.target_name:
            d["target_name"] = self.target_name
        if self.target_biome:
            d["target_biome"] = self.target_biome
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> QuestObjective:
        return cls(
            text=str(data.get("text", "")),
            current=max(0, int(data.get("current", 0))),
            target=max(1, int(data.get("target", 1))),
            kind=str(data.get("kind", "custom")),
            target_id=str(data["target_id"]) if data.get("target_id") else None,
            target_name=str(data["target_name"]) if data.get("target_name") else None,
            target_biome=str(data["target_biome"]) if data.get("target_biome") else None,
        )


@dataclass
class Quest:
    """An RPG quest instance (short-term or long-term goal with category, condition & rewards)."""

    quest_id: str
    title: str
    description: str = ""
    category: str = "misc"  # gathering | hunting | delivery | dungeon | exploration | crafting | misc
    giver: str = ""
    objectives: list[QuestObjective] = field(default_factory=list)
    completed: bool = False  # True once turned in (kept for backwards compatibility)
    xp_reward: int = 0
    reward_copper: int = 0
    reward_items: list[str] = field(default_factory=list)
    template_id: str = ""
    term: str = "short"  # "short" | "long" | "story" (see core/story_quests.py)
    source_type: str = "notice_board"  # "notice_board" | "npc" | "world"
    source_id: str = "pinecrest_notice_board"
    turn_in_label: str = "The Pinecrest Inn Notice Board"
    repeatable: bool = True
    status: str = "available"  # "available" | "active" | "turned_in"
    condition: Callable[[Quest, Any], bool] | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.template_id:
            self.template_id = self.quest_id
        if self.category not in QUEST_CATEGORIES:
            self.category = "misc"
        if self.term not in ("short", "long", "story"):
            self.term = "short"
        if self.completed and self.status != "turned_in":
            self.status = "turned_in"

    @property
    def category_label(self) -> str:
        return QUEST_CATEGORY_LABELS.get(self.category, "Task")

    def check_completed(self, context: Any = None) -> bool:
        """Evaluate whether this quest's completion condition is satisfied."""
        if self.condition is not None:
            return bool(self.condition(self, context))
        return bool(self.objectives) and all(o.done for o in self.objectives)

    @property
    def is_complete(self) -> bool:
        """True when all objectives / condition are met (ready to turn in)."""
        return self.check_completed()

    @property
    def is_ready_to_turn_in(self) -> bool:
        return self.status == "active" and self.check_completed()

    # Convenience accessors for single-objective / notice-board compatibility
    @property
    def primary_objective(self) -> QuestObjective | None:
        return self.objectives[0] if self.objectives else None

    @property
    def progress(self) -> int:
        obj = self.primary_objective
        return obj.current if obj is not None else 0

    @progress.setter
    def progress(self, value: int) -> None:
        obj = self.primary_objective
        if obj is not None:
            obj.current = max(0, int(value))

    @property
    def goal(self) -> int:
        obj = self.primary_objective
        return obj.target if obj is not None else 1

    @property
    def notice_id(self) -> str:
        return self.quest_id

    @property
    def author(self) -> str:
        return self.giver

    @property
    def reward_xp(self) -> int:
        return self.xp_reward

    def progress_summary(self) -> str:
        if not self.objectives:
            return "Complete" if self.is_complete else "Active"
        if len(self.objectives) == 1:
            return self.objectives[0].progress_label()
        done_n = sum(1 for o in self.objectives if o.done)
        return f"{done_n}/{len(self.objectives)}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "quest_id": self.quest_id,
            "template_id": self.template_id,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "term": self.term,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "giver": self.giver,
            "turn_in_label": self.turn_in_label,
            "repeatable": bool(self.repeatable),
            "status": self.status,
            "completed": bool(self.completed),
            "reward_copper": int(self.reward_copper),
            "xp_reward": int(self.xp_reward),
            "reward_items": list(self.reward_items),
            "objectives": [o.to_dict() for o in self.objectives],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Quest:
        # Support both new Quest schema and legacy TavernNotice dict schema
        if "notice_id" in data and "quest_id" not in data:
            return cls.from_legacy_notice_dict(data)
        raw_objs = data.get("objectives", [])
        objs = [QuestObjective.from_dict(o) for o in raw_objs if isinstance(o, dict)]
        status = str(data.get("status", "available"))
        if status not in ("available", "active", "turned_in"):
            status = "available"
        completed = bool(data.get("completed", status == "turned_in"))
        if completed:
            status = "turned_in"
        return cls(
            quest_id=str(data.get("quest_id", "quest")),
            template_id=str(data.get("template_id", "")),
            title=str(data.get("title", "Quest")),
            description=str(data.get("description", "")),
            category=str(data.get("category", "misc")),
            term=str(data.get("term", "short")),
            source_type=str(data.get("source_type", "notice_board")),
            source_id=str(data.get("source_id", "pinecrest_notice_board")),
            giver=str(data.get("giver", "")),
            turn_in_label=str(data.get("turn_in_label", "The Pinecrest Inn Notice Board")),
            repeatable=bool(data.get("repeatable", True)),
            status=status,
            completed=completed,
            reward_copper=max(0, int(data.get("reward_copper", 0))),
            xp_reward=max(0, int(data.get("xp_reward", 0))),
            reward_items=[str(i) for i in data.get("reward_items", []) if isinstance(i, str)],
            objectives=objs,
        )

    @classmethod
    def from_legacy_notice_dict(cls, data: dict[str, Any]) -> Quest:
        """Convert a pre-refactor `TavernNotice` save dict into a first-class `Quest`."""
        kind = str(data.get("kind", "fish"))
        cat, obj_kind = LEGACY_NOTICE_KIND_MAP.get(kind, ("misc", "custom"))
        goal = max(1, int(data.get("goal", 1)))
        progress = max(0, int(data.get("progress", 0)))
        npc_id = str(data["target_npc_id"]) if data.get("target_npc_id") else None
        npc_name = str(data["target_npc_name"]) if data.get("target_npc_name") else None
        biome = str(data["target_biome"]) if data.get("target_biome") else None
        if kind == "message":
            obj_text = f"Deliver to {npc_name}" if npc_name else "Deliver message"
            template_id = f"notice_msg_{npc_id}" if npc_id else "notice_msg"
        elif kind == "herb":
            obj_text = "Gather wild herbs"
            template_id = "notice_herb"
        elif kind == "fish":
            obj_text = "Catch fresh fish"
            template_id = "notice_fish"
        elif kind == "mine":
            obj_text = "Mine ore veins"
            template_id = "notice_mine"
        elif kind == "hunt":
            obj_text = "Defeat aggressive monsters"
            template_id = "notice_hunt"
        else:
            obj_text = str(data.get("title", "Complete task"))
            template_id = f"notice_{kind}"
        claimed = bool(data.get("claimed", False))
        return cls(
            quest_id=str(data.get("notice_id", "notice")),
            template_id=template_id,
            title=str(data.get("title", "Tavern Request")),
            description=str(data.get("description", "")),
            category=cat,
            term="short",
            source_type="notice_board",
            source_id="pinecrest_notice_board",
            giver=str(data.get("author", "Bramwell")),
            turn_in_label="The Pinecrest Inn Notice Board",
            repeatable=True,
            status="turned_in" if claimed else "available",
            completed=claimed,
            reward_copper=max(5, int(data.get("reward_copper", scale_income(35)))),
            xp_reward=max(0, 25 + goal * 15),
            objectives=[
                QuestObjective(
                    text=obj_text,
                    current=progress,
                    target=goal,
                    kind=obj_kind,
                    target_id=npc_id,
                    target_name=npc_name,
                    target_biome=biome,
                )
            ],
        )


class QuestLog:
    """Ordered journal of the player's accepted quests and completion history."""

    def __init__(self) -> None:
        self.quests: list[Quest] = []
        self.completed_ids: list[str] = []
        self.completed_counts: dict[str, int] = {}
        # The player's pack and Inn stash, for `have_item` objectives; never persisted.
        self.pack: Any = None
        self.stash: Any = None
        # Optional `(kind, amount)` callback for the Realm Leaders (see `core/guilds.py`); never persisted.
        self.deed_hook: Any = None

    def count_items(self, inventory: Any, item_id: str) -> int:
        """Total quantity of `item_id` in `inventory`; a gathered ingredient also counts its shiny form."""
        if inventory is None:
            return 0
        ids = (item_id, f"{item_id}_shiny") if item_id.startswith("ing_") else (item_id,)
        return sum(
            item.quantity for bag in inventory.bags for item in bag.slots if item is not None and item.item_id in ids
        )

    def sync_items(self) -> None:
        """Refresh `have_item` objectives: only the pack counts, but say so when the item is in the stash."""
        if self.pack is None:
            return
        for quest in self.active():
            for obj in quest.objectives:
                if obj.kind != "have_item" or not obj.target_id:
                    continue
                obj.current = min(obj.target, self.count_items(self.pack, obj.target_id))
                text = obj.text.removesuffix(" (stashed)")
                stashed = not obj.done and self.count_items(self.stash, obj.target_id) > 0
                obj.text = f"{text} (stashed)" if stashed else text

    def _note_deed(self, kind: str, amount: int) -> None:
        if self.deed_hook is not None:
            try:
                self.deed_hook(kind, int(amount))
            except Exception:
                pass

    def has_active(self, quest_id: str | None = None, template_id: str | None = None) -> bool:
        for q in self.active():
            if quest_id and q.quest_id == quest_id:
                return True
            if template_id and q.template_id == template_id:
                return True
        return False

    def is_template_completed(self, template_id: str) -> bool:
        return self.completed_counts.get(template_id, 0) > 0

    def can_accept(self, quest: Quest) -> bool:
        """Return True if the player is allowed to accept `quest` right now.

        Blocks duplicate active quests (by `quest_id` or `template_id`) and blocks
        non-repeatable quests that have already been turned in.
        """
        if self.has_active(quest_id=quest.quest_id, template_id=quest.template_id):
            return False
        if not quest.repeatable and self.is_template_completed(quest.template_id):
            return False
        return True

    def accept(self, quest: Quest) -> bool:
        """Accept `quest` into the player's Quest Log."""
        if not self.can_accept(quest):
            return False
        quest.status = "active"
        quest.completed = False
        self.quests.append(quest)
        return True

    def add(self, quest: Quest) -> bool:
        """Backwards-compatible alias for `accept(quest)`."""
        return self.accept(quest)

    def get(self, quest_id: str) -> Quest | None:
        return next((q for q in self.quests if q.quest_id == quest_id), None)

    def active(self) -> list[Quest]:
        return [q for q in self.quests if not q.completed and q.status != "turned_in"]

    def active_for_source(self, source_id: str) -> list[Quest]:
        return [q for q in self.active() if q.source_id == source_id]

    def ready_to_turn_in(self, source_id: str | None = None, context: Any = None) -> list[Quest]:
        res: list[Quest] = []
        for q in self.active():
            if source_id is not None and q.source_id != source_id:
                continue
            if q.check_completed(context):
                res.append(q)
        return res

    def record_progress(
        self,
        kind: str,
        *,
        target_id: str | None = None,
        target_name: str | None = None,
        biome_id: str | None = None,
        amount: int = 1,
        context: Any = None,
    ) -> tuple[list[Quest], list[Quest]]:
        """Advance matching objectives across active quests.

        Returns `(progressed_quests, newly_completed_quests)`.
        """
        progressed: list[Quest] = []
        newly_completed: list[Quest] = []
        for q in self.active():
            was_complete = q.check_completed(context)
            q_progressed = False
            for obj in q.objectives:
                if obj.done:
                    continue
                if obj.matches(kind, target_id=target_id, target_name=target_name, biome_id=biome_id):
                    did_prog, _ = obj.advance(amount)
                    if did_prog:
                        q_progressed = True
            if q_progressed:
                progressed.append(q)
                if not was_complete and q.check_completed(context):
                    newly_completed.append(q)
        return progressed, newly_completed

    def record_gather(
        self,
        subkind: str,
        *,
        item_id: str | None = None,
        item_name: str | None = None,
        biome_id: str | None = None,
        amount: int = 1,
    ) -> tuple[list[Quest], list[Quest]]:
        """Convenience dispatcher for gathering herbs, fish, ore, or items."""
        kind_map = {
            "herb": "gather_herb",
            "fish": "gather_fish",
            "mine": "gather_mine",
            "item": "gather_item",
        }
        obj_kind = kind_map.get(subkind, subkind)
        self._note_deed("gather", amount)
        return self.record_progress(
            obj_kind,
            target_id=item_id,
            target_name=item_name,
            biome_id=biome_id,
            amount=amount,
        )

    def record_craft(
        self,
        profession_id: str,
        *,
        item_id: str | None = None,
        item_name: str | None = None,
        biome_id: str | None = None,
        amount: int = 1,
    ) -> tuple[list[Quest], list[Quest]]:
        """Convenience dispatcher for Cooking and Alchemy crafts (scores Guild deeds + quest progress)."""
        n = max(1, int(amount))
        self._note_deed("craft", n)
        return self.record_progress(
            f"craft_{profession_id}",
            target_id=item_id,
            target_name=item_name,
            biome_id=biome_id,
            amount=n,
        )

    def record_monster_defeat(
        self,
        species_id: str | None = None,
        *,
        species_name: str | None = None,
        biome_id: str | None = None,
        amount: int = 1,
    ) -> tuple[list[Quest], list[Quest]]:
        """Convenience dispatcher for defeating monsters."""
        self._note_deed("kill", amount)
        return self.record_progress(
            "defeat_monster",
            target_id=species_id,
            target_name=species_name,
            biome_id=biome_id,
            amount=amount,
        )

    def record_delivery(self, npc_id: str, npc_name: str = "") -> tuple[list[Quest], list[Quest]]:
        """Convenience dispatcher for delivering a message or parcel to an NPC/location."""
        return self.record_progress(
            "deliver_message",
            target_id=npc_id,
            target_name=npc_name,
            amount=1,
        )

    def record_dungeon_complete(
        self,
        dungeon_id: str,
        *,
        dungeon_name: str | None = None,
        biome_id: str | None = None,
    ) -> tuple[list[Quest], list[Quest]]:
        """Convenience dispatcher for completing a dungeon."""
        return self.record_progress(
            "complete_dungeon",
            target_id=dungeon_id,
            target_name=dungeon_name,
            biome_id=biome_id,
            amount=1,
        )

    def turn_in(
        self,
        quest_id: str,
        currency: Currency | None = None,
        context: Any = None,
    ) -> tuple[bool, str, Quest | None]:
        """Turn in a completed active quest, grant copper, and remove it from the active journal."""
        q = self.get(quest_id)
        if q is None or q.completed or q.status == "turned_in":
            return False, "Quest is not active in your journal.", None
        if not q.check_completed(context):
            return False, f"'{q.title}' is not complete yet ({q.progress_summary()}).", q
        q.status = "turned_in"
        q.completed = True
        self.quests = [item for item in self.quests if item.quest_id != quest_id]
        if quest_id not in self.completed_ids:
            self.completed_ids.append(quest_id)
            if len(self.completed_ids) > 200:
                del self.completed_ids[:-200]
        self.completed_counts[q.template_id] = self.completed_counts.get(q.template_id, 0) + 1
        if currency is not None and q.reward_copper > 0:
            currency.add(q.reward_copper)
        reward_bits: list[str] = []
        if q.reward_copper > 0:
            reward_bits.append(f"+{format_copper(q.reward_copper)}")
        if q.xp_reward > 0:
            reward_bits.append(f"+{q.xp_reward} XP")
        reward_str = f" ({', '.join(reward_bits)})" if reward_bits else ""
        return True, f"Turned in '{q.title}'{reward_str}!", q

    def complete(self, quest_id: str) -> bool:
        """Backwards-compatible completion helper that removes the quest from active quests."""
        q = self.get(quest_id)
        if q is None or q.completed or q.status == "turned_in":
            return False
        q.status = "turned_in"
        q.completed = True
        self.quests = [item for item in self.quests if item.quest_id != quest_id]
        if quest_id not in self.completed_ids:
            self.completed_ids.append(quest_id)
            if len(self.completed_ids) > 200:
                del self.completed_ids[:-200]
        self.completed_counts[q.template_id] = self.completed_counts.get(q.template_id, 0) + 1
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_quests": [q.to_dict() for q in self.active()],
            "completed_ids": list(self.completed_ids[-200:]),
            "completed_counts": {str(k): int(v) for k, v in self.completed_counts.items() if int(v) > 0},
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        raw_active = data.get("active_quests", [])
        self.quests = []
        if isinstance(raw_active, list):
            for item in raw_active:
                if isinstance(item, dict):
                    q = Quest.from_dict(item)
                    if not q.completed and q.status != "turned_in":
                        q.status = "active"
                        self.quests.append(q)
        raw_ids = data.get("completed_ids", [])
        self.completed_ids = [str(x) for x in raw_ids if isinstance(x, str)][-200:] if isinstance(raw_ids, list) else []
        raw_counts = data.get("completed_counts", {})
        self.completed_counts = {}
        if isinstance(raw_counts, dict):
            for k, v in raw_counts.items():
                try:
                    cnt = int(v)
                    if cnt > 0:
                        self.completed_counts[str(k)] = cnt
                except (TypeError, ValueError):
                    pass

    @classmethod
    def from_dict(cls, data: Any) -> QuestLog:
        ql = cls()
        ql.load_dict(data)
        return ql
