"""Named Explorer Careers & Visual Gear Upgrades (zero-GPU, engine-independent).

Tracks persistent career milestones for the named overworld explorers (`WANDERER_HANDLES`):
  - `world_boss_kills`: victories in `WorldEventSim`
  - `delves_cleared`: dungeon clears credited to named explorers
  - `fish_records`: personal-best fishing records beaten
  - `card_wins`: Bestiary Card victories
  - `epithet`: earned Chronicle title (e.g. "Warlord-Breaker", "Deep-Delver", "Master Angler")
  - `upgraded_slots`: `{slot_name: item_id}` applied onto `ExplorerGear` via `equip_item_id`,
    bumping `gear.revision` so `WandererVisual` automatically repaints the explorer's 3D rig!

All deterministic selection uses `zlib.crc32` (never `hash()`). Persisted under `"careers"`.
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass, field
from typing import Any

from core.explorer_roster import WANDERER_HANDLES

# Curated catalog upgrade pools per bucket so upgraded gear always matches the explorer's class silhouette.
CAREER_UPGRADE_POOLS: dict[str, tuple[tuple[str, str], ...]] = {
    "caster": (
        ("weapon", "sceptre_of_the_thunder_choir"),
        ("weapon", "rowan_ward_staff"),
        ("chest", "astral_thread_mantle"),
        ("head", "cantors_silver_circlet"),
    ),
    "leather": (
        ("weapon", "gale_cutter_rapier"),
        ("weapon", "shamshir"),
        ("chest", "masterwork_brigandine"),
        ("head", "leather_brigandine_cap"),
    ),
    "fighter": (
        ("weapon", "dawnbringer_longsword"),
        ("weapon", "embertongue_flamberge"),
        ("chest", "ember_tempered_breastplate"),
        ("head", "storm_crested_sallet"),
    ),
}


# Explorers also play when they meet outdoors (`core/card_meets.py`), so the nickname takes a longer record to earn.
CARDSHARP_WINS: int = 6


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


@dataclass
class ExplorerCareer:
    handle: str
    world_boss_kills: int = 0
    delves_cleared: int = 0
    fish_records: int = 0
    card_wins: int = 0
    epithet: str = ""
    upgraded_slots: dict[str, str] = field(default_factory=dict)

    def display_title(self) -> str:
        return f"{self.handle}, {self.epithet}" if self.epithet else self.handle

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.world_boss_kills:
            out["wb"] = int(self.world_boss_kills)
        if self.delves_cleared:
            out["dv"] = int(self.delves_cleared)
        if self.fish_records:
            out["fr"] = int(self.fish_records)
        if self.card_wins:
            out["cw"] = int(self.card_wins)
        if self.epithet:
            out["ep"] = self.epithet
        if self.upgraded_slots:
            out["up"] = dict(self.upgraded_slots)
        return out

    @classmethod
    def from_dict(cls, handle: str, data: Any) -> "ExplorerCareer":
        if not isinstance(data, dict):
            return cls(handle=handle)
        up = data.get("up")
        return cls(
            handle=handle,
            world_boss_kills=max(0, int(data.get("wb", 0))),
            delves_cleared=max(0, int(data.get("dv", 0))),
            fish_records=max(0, int(data.get("fr", 0))),
            card_wins=max(0, int(data.get("cw", 0))),
            epithet=str(data.get("ep", "")),
            upgraded_slots={str(k): str(v) for k, v in up.items()} if isinstance(up, dict) else {},
        )


class ExplorerCareerSim:
    """Manages career progression, epithets, and visual gear upgrades for named wanderers."""

    def __init__(self) -> None:
        self.careers: dict[str, ExplorerCareer] = {}
        self._recent_rumors: list[str] = []
        self.revision: int = 0  # bumped on every new epithet or upgrade; `main.py` re-syncs the live rigs on change

    def get(self, handle: str) -> ExplorerCareer:
        h = str(handle)
        c = self.careers.get(h)
        if c is None:
            c = ExplorerCareer(handle=h)
            self.careers[h] = c
        return c

    def _remember(self, text: str) -> None:
        if not text:
            return
        self._recent_rumors.append(text)
        if len(self._recent_rumors) > 8:
            self._recent_rumors = self._recent_rumors[-8:]

    def _maybe_grant_upgrade(self, career: ExplorerCareer, milestone_tag: str) -> str | None:
        """Deterministically pick an eligible catalog upgrade for a named explorer's bucket."""
        if career.handle not in WANDERER_HANDLES:
            return None
        try:
            from assets.npcs.explorer_gear import EXPLORER_LOADOUTS
            from assets.items.catalog import ITEM_CATALOG
        except Exception:
            return None
        loadout = EXPLORER_LOADOUTS.get(career.handle)
        if loadout is None:
            return None
        pool = CAREER_UPGRADE_POOLS.get(loadout.bucket, ())
        candidates = [
            (slot, iid)
            for slot, iid in pool
            if iid in ITEM_CATALOG
            and career.upgraded_slots.get(slot) != iid
            and getattr(loadout, slot, "") != iid
        ]
        if not candidates:
            return None
        idx = _crc(f"career_up|{career.handle}|{milestone_tag}") % len(candidates)
        slot, iid = candidates[idx]
        career.upgraded_slots[slot] = iid
        self.revision += 1
        item_name = ITEM_CATALOG[iid].name
        self._remember(f"{career.display_title()} is sporting a newly won {item_name}")
        return f"{career.display_title()} equipped a {item_name} after {milestone_tag}."

    def note_world_boss_victory(self, handles: list[str] | tuple[str, ...], boss_title: str = "a world boss") -> list[str]:
        lines: list[str] = []
        for h in handles:
            if h not in WANDERER_HANDLES:
                continue
            c = self.get(h)
            c.world_boss_kills += 1
            if c.world_boss_kills == 1 and not c.epithet:
                c.epithet = "Warlord-Breaker" if "Warlord" in boss_title else "Giant-Slayer"
                self.revision += 1
                lines.append(f"{h} earned the epithet '{c.epithet}' after defeating {boss_title}.")
                self._remember(f"{h} is being called '{c.epithet}' at the inn after {boss_title}")
            up_line = self._maybe_grant_upgrade(c, f"slaying {boss_title}")
            if up_line:
                lines.append(up_line)
        return lines

    def note_delve_clear(self, handle: str, dungeon_name: str = "a dungeon") -> list[str]:
        if handle not in WANDERER_HANDLES:
            return []
        c = self.get(handle)
        c.delves_cleared += 1
        lines: list[str] = []
        if c.delves_cleared >= 2 and not c.epithet:
            c.epithet = "Deep-Delver"
            self.revision += 1
            lines.append(f"{handle} earned the epithet 'Deep-Delver' for repeated clears of {dungeon_name}.")
            self._remember(f"{handle} is known as 'Deep-Delver' now")
        if c.delves_cleared % 2 == 0:
            up_line = self._maybe_grant_upgrade(c, f"clearing {dungeon_name}")
            if up_line:
                lines.append(up_line)
        return lines

    def note_fish_record(self, handle: str, species_name: str) -> list[str]:
        if handle not in WANDERER_HANDLES:
            return []
        c = self.get(handle)
        c.fish_records += 1
        lines: list[str] = []
        if c.fish_records >= 2 and not c.epithet:
            c.epithet = "Master Angler"
            self.revision += 1
            lines.append(f"{handle} earned the title 'Master Angler' after landing a record {species_name}.")
            self._remember(f"{handle} is bragging about being called 'Master Angler'")
        return lines

    def note_card_win(self, handle: str) -> list[str]:
        if handle not in WANDERER_HANDLES:
            return []
        c = self.get(handle)
        c.card_wins += 1
        if c.card_wins >= CARDSHARP_WINS and not c.epithet:
            c.epithet = "Cardsharp"
            self.revision += 1
            self._remember(f"{handle} has earned the nickname 'Cardsharp' at the card tables")
            return [f"{handle} earned the epithet 'Cardsharp' on the Bestiary Card circuit."]
        return []

    def sync_to_mmo(self, mmo_sim: Any) -> int:
        """Apply gear upgrades and epithets onto the live `SimulatedPlayer` rigs (bumps `gear.revision`)."""
        if mmo_sim is None:
            return 0
        players = getattr(mmo_sim, "players", None) or getattr(mmo_sim, "wanderers", None) or ()
        applied = 0
        for sp in players:
            prof = getattr(sp, "profile", None)
            handle = getattr(prof, "handle", None) or getattr(sp, "handle", None)
            if not handle or handle not in self.careers:
                continue
            sp.epithet = self.careers[handle].epithet
            gear = getattr(sp, "gear", None)
            if gear is None or not hasattr(gear, "equip_item_id"):
                continue
            career = self.careers[handle]
            for _slot, iid in career.upgraded_slots.items():
                # Skip if already equipped in inventory
                already = any(
                    it is not None and getattr(it, "equipped", False) and getattr(it, "item_id", "") == iid
                    for it in getattr(getattr(gear, "inventory", None), "active_bag", None).slots
                )
                if not already:
                    equipped_ok = gear.equip_item_id(iid)
                    if not equipped_ok and hasattr(gear, "set_char_level") and hasattr(gear, "char_level"):
                        # Career milestones also represent real leveling; advance level just enough to wear the piece.
                        from core.leveling import MAX_LEVEL

                        start_lv = int(gear.char_level)
                        for lv in range(start_lv + 1, MAX_LEVEL + 1):
                            gear.set_char_level(lv)
                            if gear.equip_item_id(iid):
                                equipped_ok = True
                                break
                    if equipped_ok:
                        applied += 1
        return applied

    def sample_rumor(self, rng: random.Random | None = None) -> str | None:
        if not self._recent_rumors:
            return None
        return (rng or random).choice(self._recent_rumors)

    def to_dict(self) -> dict[str, Any]:
        entries = {h: c.to_dict() for h, c in self.careers.items() if c.to_dict()}
        return {
            "entries": entries,
            "rumors": list(self._recent_rumors[-8:]),
        }

    def load_dict(self, data: Any) -> None:
        self.careers.clear()
        self._recent_rumors = []
        if not isinstance(data, dict):
            return
        raw = data.get("entries")
        if isinstance(raw, dict):
            for h, payload in raw.items():
                self.careers[str(h)] = ExplorerCareer.from_dict(str(h), payload)
        raw_r = data.get("rumors")
        if isinstance(raw_r, list):
            self._recent_rumors = [str(r) for r in raw_r][-8:]
