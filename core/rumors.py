"""Spatial Rumor Propagation & Information Asymmetry (zero-GPU, engine-independent).

Wraps world events with `(text, origin_biome, age_hours, known_biomes)` so NPCs hear local
news first while distant biomes learn of it over in-game hours as caravans, visiting explorers,
and migrating virtual explorers carry word across the realm.

At 2+ hops from the origin biome, rumors pick up subtle second-hand framing ("word down the
road says..."). Backwards-compatible with `EmergenceManager.world_events`.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

MAX_RUMOR_PACKETS: int = 30

# Rough biome adjacency graph for spatial rumor travel across the realm
BIOME_NEIGHBORS: dict[str, tuple[str, ...]] = {
    "mesa": ("prairie", "dwarven", "badlands", "coast"),
    "prairie": ("mesa", "valley", "taiga", "alpine"),
    "valley": ("prairie", "fen", "dark_forest", "alpine"),
    "alpine": ("valley", "prairie", "taiga", "crownwatch"),
    "taiga": ("prairie", "alpine", "hollow"),
    "dwarven": ("mesa", "badlands", "coast", "caldera"),
    "fen": ("valley", "badlands", "dark_forest"),
    "badlands": ("mesa", "dwarven", "fen", "caldera"),
    "coast": ("mesa", "dwarven", "hollow"),
    "hollow": ("coast", "taiga", "mesa"),
    "caldera": ("dwarven", "badlands"),
    "dark_forest": ("valley", "fen", "crownwatch"),
    "crownwatch": ("dark_forest", "alpine", "valley"),
    "far_shore": ("coast",),
}


@dataclass
class RumorPacket:
    text: str
    origin_biome: str = "valley"
    age_hours: float = 0.0
    hops: int = 0
    known_biomes: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        if not self.known_biomes:
            self.known_biomes = {self.origin_biome}

    def render_for_biome(self, biome_id: str | None) -> str:
        if not biome_id or biome_id == self.origin_biome or self.hops <= 1:
            return self.text
        body = self.text[0].lower() + self.text[1:] if self.text else ""
        return f"word down the road says {body}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "t": self.text,
            "o": self.origin_biome,
            "a": round(self.age_hours, 2),
            "h": int(self.hops),
            "k": sorted(self.known_biomes),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "RumorPacket | None":
        if not isinstance(data, dict) or not data.get("t"):
            return None
        origin = str(data.get("o", "valley"))
        known = {str(b) for b in data.get("k", [origin])} if isinstance(data.get("k"), list) else {origin}
        return cls(
            text=str(data["t"]),
            origin_biome=origin,
            age_hours=max(0.0, float(data.get("a", 0.0))),
            hops=max(0, int(data.get("h", 0))),
            known_biomes=known,
        )


class RumorNetwork:
    """Propagates rumors spatially across biomes via travel cadence and caravans."""

    def __init__(self) -> None:
        self.packets: list[RumorPacket] = []
        self._spread_accum: float = 0.0

    def post(self, text: str, *, origin_biome: str = "valley") -> None:
        clean = text.strip()
        if not clean:
            return
        if self.packets and self.packets[-1].text == clean:
            return
        b = origin_biome if origin_biome in BIOME_NEIGHBORS else "valley"
        self.packets.append(RumorPacket(text=clean, origin_biome=b))
        if len(self.packets) > MAX_RUMOR_PACKETS:
            self.packets = self.packets[-MAX_RUMOR_PACKETS:]

    def tick_hours(self, dt_game_hours: float, *, extra_hops: int = 0) -> None:
        h = max(0.0, float(dt_game_hours))
        if h <= 0.0:
            return
        for p in self.packets:
            p.age_hours += h
        self._spread_accum += h
        hops_to_run = int(self._spread_accum // 3.0) + max(0, int(extra_hops))
        if hops_to_run <= 0:
            return
        self._spread_accum = self._spread_accum % 3.0
        for _ in range(min(4, hops_to_run)):
            for p in self.packets:
                frontier: set[str] = set()
                for b in p.known_biomes:
                    frontier.update(BIOME_NEIGHBORS.get(b, ()))
                new_biomes = frontier - p.known_biomes
                if new_biomes:
                    p.known_biomes.update(new_biomes)
                    p.hops += 1

    def sample_for_biome(self, biome_id: str | None = None, *, rng: random.Random | None = None) -> str | None:
        if not self.packets:
            return None
        r = rng or random
        if biome_id:
            local = [p for p in self.packets if biome_id in p.known_biomes]
            if local:
                # Strongly favor fresh local news (last 8 packets)
                pick = r.choice(local[-8:])
                return pick.render_for_biome(biome_id)
        pick = r.choice(self.packets[-8:])
        return pick.render_for_biome(biome_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "packets": [p.to_dict() for p in self.packets[-MAX_RUMOR_PACKETS:]],
            "accum": round(self._spread_accum, 2),
        }

    def load_dict(self, data: Any) -> None:
        self.packets = []
        self._spread_accum = 0.0
        if not isinstance(data, dict):
            return
        raw = data.get("packets")
        if isinstance(raw, list):
            for row in raw[-MAX_RUMOR_PACKETS:]:
                pkt = RumorPacket.from_dict(row)
                if pkt is not None:
                    self.packets.append(pkt)
        self._spread_accum = max(0.0, float(data.get("accum", 0.0)))
