"""Low-frequency, zero-overhead living-world emergence simulation.

All subsystems are pure-Python, throttled to low tick rates (0.33-2 Hz or per in-game
hour), and add zero GPU draw calls or PointLights so frame rate stays locked at 60 FPS:
  1. NPCMentalState  - mood, fatigue, purse, and 4-item short-term memory ring
  2. WorldEventLog   - persisted 25-event rumor mill feeding `core.dialogue_grammar`
  3. InnPantry       - Pinecrest Inn micro-economy (fish/herbs/ale/fuel + Daily Special)
  4. TavernRecords   - living Darts & Poker Dice high-score champions
  5. Local Ecosystem - 2 Hz, <=35u pairwise critter/predator & bear-campfire reactions
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Sequence

from core.currency import Currency, format_copper


MAX_WORLD_EVENTS = 25
MAX_NPC_MEMORIES = 4


@dataclass
class NPCMentalState:
    """Lightweight mood, fatigue, purse, and short-term memory ring for a named NPC."""

    npc_id: str
    mood: float = 0.25          # -1.0 (grumpy) .. +1.0 (delighted)
    fatigue: float = 0.20       #  0.0 (rested) ..  1.0 (exhausted)
    purse_copper: int = 45
    memories: list[str] = field(default_factory=list)

    @property
    def mood_label(self) -> str:
        if self.mood >= 0.55:
            return "delighted"
        if self.mood >= 0.05:
            return "in good spirits"
        if self.mood >= -0.40:
            return "a bit weary"
        return "grumpy"

    def remember(self, text: str, mood_delta: float = 0.0) -> None:
        self.mood = max(-1.0, min(1.0, self.mood + mood_delta))
        if not text:
            return
        if self.memories and self.memories[-1] == text:
            return
        self.memories.append(text)
        if len(self.memories) > MAX_NPC_MEMORIES:
            self.memories.pop(0)

    def adjust_purse(self, delta_copper: int) -> None:
        self.purse_copper = max(0, self.purse_copper + int(delta_copper))

    def latest_memory(self) -> str | None:
        return self.memories[-1] if self.memories else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "npc_id": self.npc_id,
            "mood": round(self.mood, 3),
            "fatigue": round(self.fatigue, 3),
            "purse_copper": int(self.purse_copper),
            "memories": list(self.memories[-MAX_NPC_MEMORIES:]),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NPCMentalState:
        return cls(
            npc_id=str(data.get("npc_id", "")),
            mood=max(-1.0, min(1.0, float(data.get("mood", 0.25)))),
            fatigue=max(0.0, min(1.0, float(data.get("fatigue", 0.20)))),
            purse_copper=max(0, int(data.get("purse_copper", 45))),
            memories=[str(m) for m in data.get("memories", [])][-MAX_NPC_MEMORIES:],
        )


@dataclass
class InnPantry:
    """Pinecrest Inn micro-economy: 4 supply gauges + live Daily Special."""

    fish: float = 65.0
    herbs: float = 65.0
    ale: float = 78.0
    fuel: float = 78.0
    daily_special: str = "Hearth-Baked Venison Stew"

    def tick_hours(self, dt_game_hours: float) -> list[str]:
        """Slowly consume pantry stocks over in-game hours; return scarce-item alerts."""
        if dt_game_hours <= 0.0:
            return []
        alerts: list[str] = []
        prev_fish, prev_herbs = self.fish, self.herbs
        self.fish = max(5.0, self.fish - dt_game_hours * 2.2)
        self.herbs = max(5.0, self.herbs - dt_game_hours * 2.0)
        self.ale = max(10.0, self.ale - dt_game_hours * 1.4)
        self.fuel = max(10.0, self.fuel - dt_game_hours * 1.1)
        if prev_fish >= 25.0 and self.fish < 25.0:
            alerts.append("Bramwell ran low on fresh fish for the evening stew")
        if prev_herbs >= 25.0 and self.herbs < 25.0:
            alerts.append("Bramwell ran low on dried herbs for his pine tea")
        return alerts

    def level_for(self, kind: str) -> float:
        return float(getattr(self, kind, 50.0))

    def payout_copper(self, kind: str) -> int:
        """Pay more copper when Bramwell is running low on `kind` ('fish' or 'herbs')."""
        lvl = self.level_for(kind)
        if lvl < 25.0:
            return 28
        if lvl < 50.0:
            return 20
        if lvl < 80.0:
            return 14
        return 10

    def deliver_supply(self, kind: str, specimen_name: str, currency: Currency) -> tuple[int, str]:
        """Sell a fresh fish or herb to Bramwell, boosting stock & updating the Daily Special."""
        pay = self.payout_copper(kind)
        currency.add(pay)
        if kind == "fish":
            self.fish = min(100.0, self.fish + 32.0)
            self.daily_special = f"Smoked {specimen_name} Stew"
        else:
            self.herbs = min(100.0, self.herbs + 32.0)
            self.daily_special = f"Spiced {specimen_name} Tea & Pie"
        return pay, self.daily_special

    def to_dict(self) -> dict[str, Any]:
        return {
            "fish": round(self.fish, 2),
            "herbs": round(self.herbs, 2),
            "ale": round(self.ale, 2),
            "fuel": round(self.fuel, 2),
            "daily_special": self.daily_special,
        }

    @classmethod
    def from_dict(cls, data: Any) -> InnPantry:
        if not isinstance(data, dict):
            return cls()
        return cls(
            fish=max(0.0, min(100.0, float(data.get("fish", 65.0)))),
            herbs=max(0.0, min(100.0, float(data.get("herbs", 65.0)))),
            ale=max(0.0, min(100.0, float(data.get("ale", 78.0)))),
            fuel=max(0.0, min(100.0, float(data.get("fuel", 78.0)))),
            daily_special=str(data.get("daily_special", "Hearth-Baked Venison Stew")),
        )


@dataclass
class TavernRecords:
    """Persistent reigning champions for Pinecrest Inn Darts & Poker Dice."""

    darts_best_score: int = 75
    darts_holder: str = "Doran"
    dice_best_streak: int = 2
    dice_holder: str = "Lyra"
    player_dice_streak: int = 0

    def record_darts_score(self, score: int, holder: str = "You") -> bool:
        if score > self.darts_best_score:
            self.darts_best_score = int(score)
            self.darts_holder = holder
            return True
        return False

    def record_dice_outcome(self, outcome: str, holder: str = "You") -> bool:
        if outcome == "win":
            self.player_dice_streak += 1
            if self.player_dice_streak > self.dice_best_streak:
                self.dice_best_streak = self.player_dice_streak
                self.dice_holder = holder
                return True
        elif outcome == "lose":
            self.player_dice_streak = 0
        return False

    def to_dict(self) -> dict[str, Any]:
        return {
            "darts_best_score": int(self.darts_best_score),
            "darts_holder": self.darts_holder,
            "dice_best_streak": int(self.dice_best_streak),
            "dice_holder": self.dice_holder,
            "player_dice_streak": int(self.player_dice_streak),
        }

    @classmethod
    def from_dict(cls, data: Any) -> TavernRecords:
        if not isinstance(data, dict):
            return cls()
        return cls(
            darts_best_score=max(0, int(data.get("darts_best_score", 75))),
            darts_holder=str(data.get("darts_holder", "Doran")),
            dice_best_streak=max(1, int(data.get("dice_best_streak", 2))),
            dice_holder=str(data.get("dice_holder", "Lyra")),
            player_dice_streak=max(0, int(data.get("player_dice_streak", 0))),
        )


_OFFSCREEN_EVENT_TEMPLATES: tuple[str, ...] = (
    "coral_claire landed a 72 cm catch off the Coral Cove pier",
    "trout_wizard spotted a shimmering carp beneath Emerald Valley bridge",
    "iron_bram struck a bright vein of silver near Ironpeak Minehead",
    "fen_fiona counted a dozen fireflies dancing over Lantern Fen boardwalk",
    "spore_sylvie sketched the giant orange mushroom cap in Mushroom Hollow",
    "Maren spotted two towering Ogres patrolling outside Shattered Keep",
    "Doran won a lively hand of Poker Dice down by the Pinecrest hearth",
)


class EmergenceManager:
    """Coordinates persistent world events, NPC mental states, Inn Pantry, and Tavern Records."""

    def __init__(self, seed: int | None = None) -> None:
        self.rng = random.Random(seed)
        self.world_events: list[str] = []
        self.npc_states: dict[str, NPCMentalState] = {}
        self.pantry: InnPantry = InnPantry()
        self.records: TavernRecords = TavernRecords()

        self._offscreen_hours_accum: float = 0.0
        self._record_hours_accum: float = 0.0
        self._npc_tick_accum: float = 0.0
        self._eco_tick_accum: float = 0.0

    def get_npc_state(self, npc_id: str, default_purse: int = 45) -> NPCMentalState:
        st = self.npc_states.get(npc_id)
        if st is None:
            st = NPCMentalState(npc_id=npc_id, purse_copper=default_purse)
            self.npc_states[npc_id] = st
        return st

    def record_event(self, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        if self.world_events and self.world_events[-1] == clean:
            return
        self.world_events.append(clean)
        if len(self.world_events) > MAX_WORLD_EVENTS:
            self.world_events = self.world_events[-MAX_WORLD_EVENTS:]

    def sample_rumor(self, rng: random.Random | None = None) -> str | None:
        if not self.world_events:
            return None
        r = rng or self.rng
        # Bias gently toward the 8 most recent events so world gossip feels timely!
        recent_slice = self.world_events[-8:]
        return r.choice(recent_slice)

    def tick_game_hours(self, dt_game_hours: float) -> list[str]:
        """Advance low-frequency world simulation: pantry decay, off-screen events, NPC records."""
        if dt_game_hours <= 0.0:
            return []
        new_events: list[str] = []

        # 1. Inn Pantry consumption
        for alert in self.pantry.tick_hours(dt_game_hours):
            self.record_event(alert)
            new_events.append(alert)

        # 2. Periodic off-screen world rumor (every ~3.5 in-game hours)
        self._offscreen_hours_accum += dt_game_hours
        if self._offscreen_hours_accum >= 3.5:
            self._offscreen_hours_accum = 0.0
            ev = self.rng.choice(_OFFSCREEN_EVENT_TEMPLATES)
            self.record_event(ev)
            new_events.append(ev)

        # 3. Occasional NPC challenge to reigning Tavern Darts / Dice records (every ~12 in-game hours)
        self._record_hours_accum += dt_game_hours
        if self._record_hours_accum >= 12.0:
            self._record_hours_accum = 0.0
            if self.rng.random() < 0.22:
                challenger = self.rng.choice(("Maren", "Doran", "Lyra", "Tomas", "Sable"))
                if self.rng.random() < 0.55:
                    score = min(115, max(80, self.records.darts_best_score + self.rng.choice((5, 10))))
                    if score > self.records.darts_best_score:
                        self.records.darts_best_score = score
                        self.records.darts_holder = challenger
                        ev = f"{challenger} set a new Pinecrest Darts record of {score} points"
                        self.record_event(ev)
                        new_events.append(ev)
                else:
                    streak = min(4, self.records.dice_best_streak + 1)
                    if streak > self.records.dice_best_streak:
                        self.records.dice_best_streak = streak
                        self.records.dice_holder = challenger
                        ev = f"{challenger} went on a {streak}-win Poker Dice streak at the inn"
                        self.record_event(ev)
                        new_events.append(ev)

        return new_events

    def tick_npc_needs(self, dt_real: float, time_of_day: float) -> None:
        """Throttled (~0.33 Hz) gentle mood/fatigue drift for tracked NPCs."""
        self._npc_tick_accum += dt_real
        if self._npc_tick_accum < 3.0:
            return
        step = self._npc_tick_accum
        self._npc_tick_accum = 0.0
        is_night = time_of_day >= 20.5 or time_of_day < 5.5
        for st in self.npc_states.values():
            # Fatigue rises gently at night and recovers slowly in daylight
            if is_night:
                st.fatigue = min(1.0, st.fatigue + step * 0.004)
            else:
                st.fatigue = max(0.05, st.fatigue - step * 0.003)
            # Mood slowly drifts back toward a cozy baseline (0.20)
            st.mood += (0.20 - st.mood) * min(1.0, step * 0.015)

    def tick_local_ecosystem(
        self,
        dt_real: float,
        px: float,
        pz: float,
        monsters: Sequence[Any],
        campfires: Sequence[tuple[float, float, float]] = (),
        phase_name: str = "DAY",
        active_radius: float = 35.0,
    ) -> int:
        """2 Hz local creature-vs-creature, diurnal/nocturnal critter cycles, and bear-campfire reactions.

        Returns the number of ecosystem nudges applied (useful for tests & telemetry).
        Never interrupts monsters currently engaged in combat with the player.
        """
        self._eco_tick_accum += dt_real
        if self._eco_tick_accum < 0.50:
            return 0
        self._eco_tick_accum = 0.0

        r2_lim = active_radius * active_radius
        nearby = [
            m
            for m in monsters
            if getattr(m, "alive", False)
            and not getattr(m, "removed", False)
            and ((m.x - px) ** 2 + (m.z - pz) ** 2) <= r2_lim
        ]
        if not nearby:
            return 0

        # Prey -> Predator flee pairs: (prey_species, predator_species, flee_radius)
        flee_pairs = (
            ("frog", "red_salamander", 6.5),
            ("squirrel", "badger", 7.5),
            ("crab", "pirate", 6.5),
        )
        nudges = 0

        # Diurnal vs. nocturnal critter rhythm (butterflies/squirrels rest longer at night; fireflies/moths dance livelier!)
        is_night = phase_name in ("NIGHT", "SUNSET")
        for m in nearby:
            if getattr(m, "engaged", False) or not hasattr(m, "_wander_wait"):
                continue
            if is_night and m.species_id in ("butterfly", "squirrel"):
                if m._wander_wait < 1.2:
                    m._wander_wait = 2.6
            elif is_night and m.species_id in ("firefly", "glow_moth"):
                if m._wander_wait > 1.0:
                    m._wander_wait = 0.4

        for prey_sp, pred_sp, frad in flee_pairs:
            frad2 = frad * frad
            preds = [m for m in nearby if m.species_id == pred_sp]
            if not preds:
                continue
            for prey in nearby:
                if prey.species_id != prey_sp or getattr(prey, "engaged", False):
                    continue
                for pred in preds:
                    dx = prey.x - pred.x
                    dz = prey.z - pred.z
                    d2 = dx * dx + dz * dz
                    if 1e-4 < d2 < frad2:
                        d = math.sqrt(d2)
                        flee_dist = 4.5
                        if hasattr(prey, "_wander_x"):
                            prey._wander_x = prey.x + (dx / d) * flee_dist
                            prey._wander_z = prey.z + (dz / d) * flee_dist
                            prey._wander_wait = 0.0
                            nudges += 1
                        break

        # Curious Taiga Bears occasionally wander over to sniff nearby player campfires!
        if campfires:
            for bear in nearby:
                if bear.species_id != "bear" or getattr(bear, "engaged", False):
                    continue
                for cx, _cy, cz in campfires:
                    dist = math.hypot(bear.x - cx, bear.z - cz)
                    if 3.6 < dist <= 16.0 and hasattr(bear, "_wander_x"):
                        # Approach to ~2.8u from the warm campfire to sniff
                        ux = (bear.x - cx) / dist
                        uz = (bear.z - cz) / dist
                        bear._wander_x = cx + ux * 2.8
                        bear._wander_z = cz + uz * 2.8
                        bear._wander_wait = 0.0
                        nudges += 1
                        break

        return nudges

    def to_dict(self) -> dict[str, Any]:
        return {
            "world_events": list(self.world_events[-MAX_WORLD_EVENTS:]),
            "npc_states": {k: v.to_dict() for k, v in self.npc_states.items()},
            "pantry": self.pantry.to_dict(),
            "records": self.records.to_dict(),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        self.world_events = [str(e) for e in data.get("world_events", [])][-MAX_WORLD_EVENTS:]
        self.npc_states.clear()
        raw_npcs = data.get("npc_states", {})
        if isinstance(raw_npcs, dict):
            for k, v in raw_npcs.items():
                if isinstance(v, dict):
                    st = NPCMentalState.from_dict(v)
                    if not st.npc_id:
                        st.npc_id = str(k)
                    self.npc_states[st.npc_id] = st
        self.pantry = InnPantry.from_dict(data.get("pantry"))
        self.records = TavernRecords.from_dict(data.get("records"))
