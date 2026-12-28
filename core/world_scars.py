"""Physical World-State Scars & Ambient Environmental Tells (zero-GPU, engine-independent).

Tracks temporary, sim-driven physical marks on the world that scene/ecology systems can query
without adding per-frame GPU overhead:
  - 24-hour battlefields where a World Boss party won or was wiped out, and 18-hour wrecks where a Trade Caravan
    was ambushed (drawn by `world/living_marks_visuals.py`, with rain and puddles from `WeatherFrontsSim`)
  - `thin_out_nodes`: over-harvested herb and mineral pools lose a share of their nodes until they recover

Persisted by `EmergenceManager` under `"world_scars"`.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from typing import Any

MAX_WORLD_SCARS: int = 12
BOSS_SCAR_HOURS: float = 24.0
AMBUSH_SCAR_HOURS: float = 18.0
# Clear, level ground beside each caravan route's biome road.
AMBUSH_SPOTS: dict[str, tuple[float, float]] = {
    "dwarven": (-73.0, -72.0), "alpine": (94.0, 108.0), "coast": (22.4, -112.0), "mesa": (12.0, 2.0),
    "taiga": (120.0, 18.0), "dark_forest": (-68.5, 186.2),
}
THIN_NODE_SECONDS: float = 45.0   # a thinned node sleeps this long before the pool is looked at again
THIN_UNSEEN_RANGE: float = 45.0   # nodes never vanish in front of the player


@dataclass
class WorldScar:
    scar_id: str
    kind: str              # "world_boss_victory" | "world_boss_wipe" | "caravan_ambush"
    biome_id: str
    x: float
    z: float
    hours_left: float
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.scar_id,
            "k": self.kind,
            "b": self.biome_id,
            "x": round(self.x, 1),
            "z": round(self.z, 1),
            "h": round(max(0.0, self.hours_left), 2),
            "l": self.label,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "WorldScar | None":
        if not isinstance(data, dict) or not data.get("id"):
            return None
        try:
            return cls(
                scar_id=str(data["id"]),
                kind=str(data.get("k", "world_boss_victory")),
                biome_id=str(data.get("b", "mesa")),
                x=float(data.get("x", 0.0)),
                z=float(data.get("z", 0.0)),
                hours_left=max(0.0, float(data.get("h", 0.0))),
                label=str(data.get("l", "")),
            )
        except (TypeError, ValueError):
            return None


class WorldScarsSim:
    """Tracks temporary physical world marks and computes ecology/hydrology density tells."""

    def __init__(self) -> None:
        self.scars: list[WorldScar] = []
        self._seq: int = 0

    def add_scar(
        self,
        kind: str,
        *,
        biome_id: str,
        x: float,
        z: float,
        hours: float = BOSS_SCAR_HOURS,
        label: str = "",
    ) -> WorldScar:
        self._seq += 1
        scar = WorldScar(
            scar_id=f"scar_{self._seq}_{kind}",
            kind=str(kind),
            biome_id=str(biome_id),
            x=float(x),
            z=float(z),
            hours_left=max(1.0, float(hours)),
            label=str(label),
        )
        self.scars.append(scar)
        if len(self.scars) > MAX_WORLD_SCARS:
            self.scars = self.scars[-MAX_WORLD_SCARS:]
        return scar

    def tick_hours(self, dt_game_hours: float) -> None:
        h = max(0.0, float(dt_game_hours))
        if h <= 0.0:
            return
        kept: list[WorldScar] = []
        for s in self.scars:
            s.hours_left = max(0.0, s.hours_left - h)
            if s.hours_left > 0.0:
                kept.append(s)
        self.scars = kept

    def active_scars_near(self, x: float, z: float, radius: float = 45.0) -> list[WorldScar]:
        r2 = float(radius) * float(radius)
        return [s for s in self.scars if (s.x - x) ** 2 + (s.z - z) ** 2 <= r2]

    @staticmethod
    def ambient_node_density_mult(kind: str, biome_id: str, ecology: Any | None) -> float:
        """Share of nodes left standing (`0.55..1.0`) for `EcologySim`'s abundance of `kind` in `biome_id`."""
        if ecology is None or not hasattr(ecology, "abundance"):
            return 1.0
        ab = float(ecology.abundance(kind, biome_id))
        if ab < 0.45:
            return round(max(0.55, 0.55 + (ab / 0.45) * 0.30), 3)
        return 1.0

    def thin_out_nodes(self, herb_nodes: list[Any], deposits: list[Any], ecology: Any, px: float, pz: float) -> int:
        """Put a pool's missing share of herbs and ore to sleep, out of the player's sight. Returns how many.

        The same nodes always go first, and each wakes by its normal regrowth timer once the pool has recovered.
        """
        n = 0
        for kind, nodes in (("herb", herb_nodes), ("mineral", deposits)):
            density: dict[str, float] = {}
            for node in nodes:
                pool = node.biome if kind == "herb" else node.deposit_type
                if pool not in density:
                    density[pool] = self.ambient_node_density_mult(kind, pool, ecology)
                if density[pool] >= 1.0 or (zlib.crc32(node.id.encode()) % 1000) / 1000.0 < density[pool]:
                    continue
                if math.hypot(node.x - px, node.z - pz) < THIN_UNSEEN_RANGE:
                    continue
                if kind == "herb":
                    node.depleted, node.respawn_timer = True, max(node.respawn_timer, THIN_NODE_SECONDS)
                else:
                    node.depleted_remaining = max(node.depleted_remaining, THIN_NODE_SECONDS)
                n += 1
        return n

    def to_dict(self) -> dict[str, Any]:
        return {
            "seq": int(self._seq),
            "scars": [s.to_dict() for s in self.scars if s.hours_left > 0.0],
        }

    def load_dict(self, data: Any) -> None:
        self.scars = []
        self._seq = 0
        if not isinstance(data, dict):
            return
        self._seq = max(0, int(data.get("seq", 0)))
        raw = data.get("scars")
        if isinstance(raw, list):
            for row in raw[-MAX_WORLD_SCARS:]:
                sc = WorldScar.from_dict(row)
                if sc is not None and sc.hours_left > 0.0:
                    self.scars.append(sc)
