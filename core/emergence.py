"""Low-frequency, zero-overhead living-world emergence simulation.

All subsystems are pure-Python, throttled to low tick rates (0.33-2 Hz or per in-game
hour), and add zero GPU draw calls or PointLights so frame rate stays locked at 60 FPS:
  1. NPCMentalState  - mood, fatigue, purse, and 4-item short-term memory ring
  2. WorldEventLog   - persisted 25-event rumor mill feeding `core.dialogue_grammar`
  3. InnPantry       - Pinecrest Inn micro-economy (fish/herbs/ale/fuel + Daily Special)
  4. TavernRecords   - living Darts & Poker Dice high-score champions
  5. Local Ecosystem - 2 Hz, <=35u pairwise critter/predator & bear-campfire reactions
  6. MarketSim       - hourly virtual gather/craft/trade loop that drifts prices (`core/market.py`)
  7. ItemMarket      - item-level tastes, virtual collector trades and the Treasure Ledger (`core/item_market.py`)
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Sequence

from core.astral import AstralTidesSim
from core.currency import Currency, format_copper
from core.economy import scale_income
from core.ecology import SEASON_LINES, EcologySim
from core.explorer_careers import ExplorerCareerSim
from core.factions import FactionStandingSim
from core.far_shore_sim import FarShoreSim
from core.daily_forage import DailyForageSim
from core.festivals import FestivalSim
from core.frontier_outposts import FrontierOutpostsSim
from core.mailbox import MailboxSim
from core.passive_holdings import PassiveHoldingsSim
from core.item_market import ItemMarket
from core.guilds import GuildSim, set_active_guilds
from core.black_market import BlackMarketSim, set_clock_provider as _set_fence_clock
from core.caravans import CaravanSim
from core.inn_stations import InnStationsSim
from core.living_dungeons import LivingDungeonsSim
from core.blood_moon import BloodMoonSim
from core.rumors import RumorNetwork
from core.world_events import WorldEventSim
from core.cinder_wards import GIDEON, CinderWardsSim
from core.world_scars import AMBUSH_SCAR_HOURS, AMBUSH_SPOTS, WorldScarsSim
from core.work_orders import WorkOrderSim
from core.market import MarketSim
from core.quests import Quest, QuestLog, QuestObjective
from core.virtual_explorers import STALE_NOTICE_HOURS, VirtualExplorerSim
from core.weather_fronts import WeatherFrontsSim

TAVERN_GAMERS: tuple[tuple[str, str], ...] = (
    ("tavern_patron_lyra", "Lyra"),
    ("tavern_patron_doran", "Doran"),
    ("tavern_patron_maren", "Maren"),
    ("tavern_patron_sable", "Sable"),
    ("tavern_patron_tomas", "Tomas"),
    ("tavern_guest_vesper", "Vesper"),
)
TAVERN_MATCH_INTERVAL_HOURS: float = 4.5
RELATIONSHIP_NOTABLE: float = 0.25  # |affinity| at which a pair is worth gossiping about

NOTICE_BOARD_SOURCE_ID = "pinecrest_notice_board"
NOTICE_BOARD_TURN_IN_LABEL = "The Pinecrest Inn Notice Board"


MAX_WORLD_EVENTS = 25
MAX_NPC_MEMORIES = 4


@dataclass(frozen=True)
class MonsterReactionRule:
    """General relational emergence rule tuple for monster-to-monster world reactions.

    Tuple schema: `(reactor_species, trigger, subject_species, reaction, radius_mode, radius_scale, biome_id)`.
    - `reactor_species`: species_id (or tuple of species_ids / `"*"`) of reacting monsters.
    - `trigger`: criterion on a nearby subject monster — `"attacked"` (hit or killed by player),
      `"killed"`, or `"engaged_in_combat"` (subject is actively engaged with the player).
    - `subject_species`: species_id (or tuple of species_ids / `"*"`) whose event triggers the reaction.
    - `reaction`: `"aggro"` (future-extensible to `"flee"`, `"alert"`, `"buff_ally"`, etc.).
    - `radius_mode`: `"sight_range"` (uses reactor's own `sight_range * radius_scale`) or `"fixed"` (`radius_scale` units).
    - `biome_id`: optional biome restriction (`None` = any biome).
    """

    reactor_species: str | tuple[str, ...]
    trigger: str
    subject_species: str | tuple[str, ...]
    reaction: str = "aggro"
    radius_mode: str = "sight_range"
    radius_scale: float = 1.0
    biome_id: str | None = None
    message: str = ""

    def as_tuple(self) -> tuple[str | tuple[str, ...], str, str | tuple[str, ...], str, str, float, str | None]:
        return (
            self.reactor_species,
            self.trigger,
            self.subject_species,
            self.reaction,
            self.radius_mode,
            self.radius_scale,
            self.biome_id,
        )

    @staticmethod
    def _species_matches(spec: str | tuple[str, ...], species_id: str) -> bool:
        if spec == "*":
            return True
        if isinstance(spec, str):
            return species_id == spec
        return species_id in spec

    def matches_subject(self, species_id: str) -> bool:
        return self._species_matches(self.subject_species, species_id)

    def matches_reactor(self, species_id: str) -> bool:
        return self._species_matches(self.reactor_species, species_id)


DEFAULT_MONSTER_REACTION_RULES: tuple[MonsterReactionRule, ...] = (
    # Mushroom Hollow emergence: attacking a Will-o'-Wisp aggros nearby Mushrooms within their sight range
    MonsterReactionRule(
        reactor_species="mushroom",
        trigger="attacked",
        subject_species="glow_moth",
        reaction="aggro",
        radius_mode="sight_range",
        radius_scale=1.0,
        biome_id="hollow",
        message="Nearby Mushrooms stir defensively to protect the Will-o'-Wisp!",
    ),
    # Dark Forest emergence 1: attacking a Royal Wagon Brown Horse aggros nearby Crownwatch Escorts
    MonsterReactionRule(
        reactor_species="crownwatch_guard",
        trigger="attacked",
        subject_species="brown_horse",
        reaction="aggro",
        radius_mode="sight_range",
        radius_scale=1.2,
        biome_id="dark_forest",
        message="Crownwatch Escorts draw steel to defend the Royal Wagon horses!",
    ),
    # Dark Forest emergence 2: nearby Brown Horses bolt/flee when combat erupts in the Dark Forest
    MonsterReactionRule(
        reactor_species="brown_horse",
        trigger="attacked",
        subject_species="*",
        reaction="flee",
        radius_mode="sight_range",
        radius_scale=1.0,
        biome_id="dark_forest",
        message="Startled Brown Horses bolt away from the skirmish!",
    ),
    # Dark Forest emergence 3: fighting one Brown Bear pulls nearby Brown Bears within sight range
    MonsterReactionRule(
        reactor_species="brown_bear",
        trigger="engaged_in_combat",
        subject_species="brown_bear",
        reaction="aggro",
        radius_mode="sight_range",
        radius_scale=1.0,
        biome_id="dark_forest",
        message="Another Dark Forest Brown Bear roars and charges into the fray!",
    ),
    # Dark Forest emergence 4: Forestmen rally together if one of their band is attacked or engaged (e.g. refused bribe)
    MonsterReactionRule(
        reactor_species="forestman",
        trigger="attacked",
        subject_species="forestman",
        reaction="aggro",
        radius_mode="sight_range",
        radius_scale=2.0,
        biome_id="dark_forest",
        message="Nearby Forestmen sound a horn and rally to defend their comrade!",
    ),
    MonsterReactionRule(
        reactor_species="forestman",
        trigger="engaged_in_combat",
        subject_species="forestman",
        reaction="aggro",
        radius_mode="sight_range",
        radius_scale=2.0,
        biome_id="dark_forest",
        message="Nearby Forestmen sound a horn and join the fray!",
    ),
    # Alpine Peaks emergence: Snow Wolves hunt as a coordinated pack
    MonsterReactionRule(
        reactor_species="snow_wolf",
        trigger="attacked",
        subject_species="snow_wolf",
        reaction="aggro",
        radius_mode="sight_range",
        radius_scale=1.5,
        biome_id="alpine",
        message="Nearby Snow Wolves howl and rush to defend their packmate!",
    ),
    MonsterReactionRule(
        reactor_species="snow_wolf",
        trigger="engaged_in_combat",
        subject_species="snow_wolf",
        reaction="aggro",
        radius_mode="sight_range",
        radius_scale=1.5,
        biome_id="alpine",
        message="Nearby Snow Wolves howl and join the pack!",
    ),
    # Obsidian Caldera emergence: Goblins rally when a campmate is attacked
    MonsterReactionRule(
        reactor_species="goblin",
        trigger="attacked",
        subject_species="goblin",
        reaction="aggro",
        radius_mode="sight_range",
        radius_scale=1.4,
        biome_id="caldera",
        message="Nearby Goblins shriek and rush to back up their kin!",
    ),
    # Far Shore Ember Savannah emergence: Ironhorns stampede together if one is attacked
    MonsterReactionRule(
        reactor_species="ironhorn",
        trigger="attacked",
        subject_species="ironhorn",
        reaction="aggro",
        radius_mode="sight_range",
        radius_scale=1.6,
        biome_id="far_shore",
        message="Nearby Ironhorns snort and lower their horns to defend the herd!",
    ),
)


def evaluate_monster_reactions(
    *,
    trigger: str,
    subject: Any,
    monsters: Sequence[Any],
    rules: Sequence[MonsterReactionRule] = DEFAULT_MONSTER_REACTION_RULES,
    biome_id: str | None = None,
    player_pos: tuple[float, float] | None = None,
) -> list[tuple[Any, MonsterReactionRule]]:
    """Evaluate general monster reaction rules when `subject` triggers `trigger`.

    Returns `[(reactor, rule), ...]` for every distinct alive nearby monster that newly reacts.
    """
    if getattr(subject, "is_player_ally", False):
        return []
    subject_sp = str(getattr(subject, "species_id", ""))
    if not subject_sp or not rules:
        return []

    matching_rules = [
        r
        for r in rules
        if r.trigger == trigger
        and r.matches_subject(subject_sp)
        and (not r.biome_id or not biome_id or r.biome_id == biome_id)
    ]
    if not matching_rules:
        return []

    sx = float(getattr(subject, "x", 0.0))
    sz = float(getattr(subject, "z", 0.0))
    triggered: list[tuple[Any, MonsterReactionRule]] = []

    for reactor in monsters:
        if reactor is subject:
            continue
        if not getattr(reactor, "alive", False) or getattr(reactor, "removed", False) or getattr(reactor, "is_player_ally", False):
            continue
        r_sp = str(getattr(reactor, "species_id", ""))
        rx = float(getattr(reactor, "x", 0.0))
        rz = float(getattr(reactor, "z", 0.0))
        dist = math.hypot(rx - sx, rz - sz)
        for rule in matching_rules:
            if not rule.matches_reactor(r_sp):
                continue
            if rule.radius_mode == "sight_range":
                radius = float(getattr(reactor, "sight_range", 10.0)) * float(rule.radius_scale)
            else:
                radius = float(rule.radius_scale)
            if dist > radius:
                continue
            if rule.reaction == "aggro":
                if getattr(reactor, "engaged", False):
                    continue
                if getattr(reactor, "never_engages", False):
                    continue
                if getattr(reactor, "is_fleeing_combat", False) and float(getattr(reactor, "flee_timer", 0.0)) > 0.0:
                    continue
                # Never re-aggro a monster that update_ai() would immediately leash/disengage on the same frame
                leash_r = float(getattr(reactor, "leash_range", 24.0))
                if player_pos is not None:
                    if math.hypot(rx - player_pos[0], rz - player_pos[1]) > leash_r:
                        continue
                home_x = getattr(reactor, "home_x", None)
                home_z = getattr(reactor, "home_z", None)
                if home_x is not None and home_z is not None:
                    if math.hypot(rx - float(home_x), rz - float(home_z)) > leash_r * 1.4:
                        continue
                reactor.engaged = True
                triggered.append((reactor, rule))
                break
            elif rule.reaction == "flee":
                if float(getattr(reactor, "flee_timer", 0.0)) > 0.5:
                    continue
                if hasattr(reactor, "trigger_flee"):
                    reactor.trigger_flee(sx, sz, duration=4.5)
                    triggered.append((reactor, rule))
                    break
    return triggered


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
        if self.ale < 25.0:
            self.ale = 90.0
            alerts.append("Bramwell tapped a fresh delivery of ale casks at The Pinecrest Inn")
        return alerts

    def restock(self, kind: str, units: float) -> None:
        """Put gathered fish or herbs on the shelf (settled Notice Board errands)."""
        if kind in ("fish", "herbs"):
            setattr(self, kind, min(100.0, self.level_for(kind) + 8.0 * max(0.0, float(units))))

    def level_for(self, kind: str) -> float:
        return float(getattr(self, kind, 50.0))

    def payout_copper(self, kind: str) -> int:
        """Pay more copper when Bramwell is running low on `kind` ('fish' or 'herbs')."""
        lvl = self.level_for(kind)
        if lvl < 25.0:
            return scale_income(28)
        if lvl < 50.0:
            return scale_income(20)
        if lvl < 80.0:
            return scale_income(14)
        return scale_income(10)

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

    def deliver_from_inventory(self, inventory: Any, currency: Currency) -> tuple[bool, str, str, int, str]:
        """Consume 1 fresh fish or herb from `inventory.active_bag.slots` and deliver it to the pantry.

        Returns `(ok, kind, specimen_name, pay_copper, daily_special)`.
        Never pays out unless an actual gathered fish/herb ingredient item is present and consumed.
        """
        bag = getattr(inventory, "active_bag", None)
        slots = getattr(bag, "slots", ()) if bag is not None else ()
        fish_slots: list[tuple[int, Any]] = []
        herb_slots: list[tuple[int, Any]] = []
        for idx, item in enumerate(slots):
            if item is None or getattr(item, "quantity", 0) <= 0:
                continue
            cat = (getattr(item, "category", "") or "").strip().lower()
            sub = (getattr(item, "subtype", "") or "").strip().lower()
            if cat != "ingredient":
                continue
            if sub == "fish":
                fish_slots.append((idx, item))
            elif sub == "herb":
                herb_slots.append((idx, item))
        prefer_kind = "fish" if self.fish <= self.herbs else "herbs"
        if prefer_kind == "fish":
            chosen_kind, pool = ("fish", fish_slots) if fish_slots else ("herbs", herb_slots)
        else:
            chosen_kind, pool = ("herbs", herb_slots) if herb_slots else ("fish", fish_slots)
        if not pool:
            return False, "", "", 0, ""
        slot_idx, chosen_item = pool[-1]
        specimen = str(getattr(chosen_item, "name", "Fresh Supply"))
        if chosen_item.quantity > 1:
            chosen_item.quantity -= 1
        else:
            inventory.remove_slot(slot_idx)
        pay, new_sp = self.deliver_supply(chosen_kind, specimen, currency)
        return True, chosen_kind, specimen, pay, new_sp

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


@dataclass(frozen=True)
class NPCRelationship:
    """Lightweight pairwise social tie between two named NPCs."""

    npc_a: str
    npc_b: str
    kind: str  # "friend" | "rival" | "partner"
    gossip_line: str


DEFAULT_RELATIONSHIPS: tuple[NPCRelationship, ...] = (
    NPCRelationship("Doran", "Lyra", "rival", "Doran swears Lyra's lucky dice are weighted, and Lyra swears he just can't count"),
    NPCRelationship("Maren", "Sable", "friend", "Maren and Sable are planning a dawn foraging trek into Lantern Fen"),
    NPCRelationship("Tomas", "Lyra", "rival", "Tomas swears he can beat Lyra at darts, though nobody's seen it yet"),
    NPCRelationship("Bramwell", "Sable", "partner", "Bramwell buys half his evening tea herbs straight from Sable's satchel"),
    NPCRelationship("Doran", "Maren", "friend", "Doran forged Maren a new steel buckle for her Badlands scouting pack"),
    NPCRelationship("Vesper", "Orrin", "partner", "Vesper and Orrin traded old dungeon rubbings over spiced cider upstairs"),
    NPCRelationship("watch_garrick", "Doran", "friend", "watch_garrick brought word from Crownwatch Village that Doran's iron hinges held all winter"),
    NPCRelationship("forest_rowan", "Maren", "partner", "forest_rowan left a fresh trail map of the Dark Forest on the inn's Notice Board for Maren"),
    NPCRelationship("baker_marta", "Bramwell", "partner", "baker_marta over in Crownwatch Village swaps Crownwatch Sage recipes with Bramwell every week"),
    NPCRelationship("Master Garrick", "Toren", "partner", "Master Garrick and Toren at the Grand Merchant Faire have a friendly wager on whether swords or plate cuirasses sell faster today"),
    NPCRelationship("Mireille", "Vespera", "friend", "Mireille trades empty apothecary vials to Vespera for lucky hag-stones between customers at the Faire"),
    NPCRelationship("Cantor Orin", "Scribe Corvus", "partner", "Cantor Orin sends notes on depleted stave crystals over to Scribe Corvus at Crownwatch Library"),
    NPCRelationship("Old Wick", "Bog-Witch Maren", "rival", "Old Wick insists Bog-Witch Maren's cauldron smoke fogs his boardwalk lanterns, though she still leaves him warm toadstool broth"),
    NPCRelationship("Old Halvar", "Astrid", "friend", "Old Halvar brings smoked Alpine char up the ridge whenever Astrid pulls an all-night watch at The Star Sanctum"),
    NPCRelationship("Brother Aldric", "Curator Isolde", "friend", "Brother Aldric borrows freshly mended restorative treatises from Curator Isolde every week"),
    NPCRelationship("Captain Vane", "forest_rowan", "partner", "Captain Vane checks with forest_rowan on Forsaken Chapel hazards before sending newly hired mercenaries west"),
    NPCRelationship("bog_barnaby", "fen_fiona", "friend", "bog_barnaby saves the quiet pools for fen_fiona's reed cutting, and she never tells anyone where he fishes"),
    NPCRelationship("copper_dagna", "iron_bram", "rival", "copper_dagna and iron_bram each swear the other is working the poorer seam up in the Dwarven Mountains"),
    NPCRelationship("tidepool_remy", "coral_claire", "rival", "tidepool_remy and coral_claire measure every catch at Coral Cove twice, because neither trusts the other's string"),
    NPCRelationship("glimmer_odette", "spore_sylvie", "partner", "glimmer_odette and spore_sylvie are mapping which Mushroom Hollow caps glow brightest after rain"),
    NPCRelationship("dusty_marisol", "badlands_kade", "partner", "dusty_marisol reads the tracks and badlands_kade reads the sky, and between them nobody gets lost in the Badlands"),
    NPCRelationship("ember_idris", "caldera_nora", "friend", "ember_idris taught caldera_nora to listen for the hiss before the Caldera's vents blow"),
    NPCRelationship("ashen_tobias", "wyrd_gideon", "friend", "ashen_tobias keeps a charcoal fire lit past the Cinderstead rim so wyrd_gideon can find the way home"),
    NPCRelationship("summit_kofi", "Old Halvar", "friend", "summit_kofi leaves a brace of snow hare at Old Halvar's door whenever the ridge trail ices over"),
    NPCRelationship("thornwood_maeve", "forest_rowan", "rival", "thornwood_maeve says a tree marked is a tree felled, and forest_rowan keeps rubbing out her marks"),
    NPCRelationship("canyon_yara", "Sable", "partner", "canyon_yara trades canyon sage to Sable for fen moss, a satchel for a satchel"),
    NPCRelationship("Madame Sybil", "Astrid", "partner", "Madame Sybil at the Faire compares her crystal-ball omens against Astrid's star charts from Alpine Peaks"),
)


@dataclass
class NPCMiniArc:
    """3-stage personal ongoing project for a named NPC."""

    npc_id: str
    npc_name: str
    title: str
    stages: tuple[str, str, str]
    stage_idx: int = 0
    # Every project this NPC cycles through, `(title, stages)`; the current one is `projects[project_idx]`.
    projects: tuple[tuple[str, tuple[str, str, str]], ...] = ()
    project_idx: int = 0

    def set_project(self, idx: int) -> None:
        if self.projects:
            self.project_idx = int(idx) % len(self.projects)
            self.title, self.stages = self.projects[self.project_idx]

    @property
    def current_line(self) -> str:
        return self.stages[max(0, min(len(self.stages) - 1, self.stage_idx))]

    def advance(self) -> tuple[bool, str]:
        """Advance one stage, or start the NPC's next project after a finished one. Returns `(completed, event_text)`."""
        if self.stage_idx < len(self.stages) - 1:
            self.stage_idx += 1
            if self.stage_idx == len(self.stages) - 1:
                return True, f"{self.npc_name} finished {self.title}"
            return False, ""
        self.stage_idx = 0
        self.set_project(self.project_idx + 1)
        return False, ""


DEFAULT_MINI_ARCS: tuple[tuple[str, str, str, tuple[str, str, str]], ...] = (
    (
        "tavern_patron_lyra",
        "Lyra",
        "her Shattered Keep ballad",
        (
            "Still sketching the opening verse of my ballad about the Shattered Keep Ogres.",
            "Finally nailed the chorus for my Shattered Keep ballad—just need a grand finale!",
            "Finished my Shattered Keep ballad! Debuting it by the hearth tonight!",
        ),
    ),
    (
        "tavern_patron_doran",
        "Doran",
        "a brass storm lantern",
        (
            "Filing down brass housing for a storm lantern that won't blow out in Alpine winds.",
            "Fitted the Canyon Silver reflector into my storm lantern—almost ready to test!",
            "My brass storm lantern works like a charm! Bright enough to light up Echoing Caverns!",
        ),
    ),
    (
        "tavern_patron_maren",
        "Maren",
        "a safe Badlands trail map",
        (
            "Marking where the Ogre patrols cross the Petrified Badlands ridge.",
            "Found a sneaky dry gulch that skirts right around the Badlands zombies!",
            "Finished my safe Badlands shortcut map—Bramwell pinned a copy behind the bar.",
        ),
    ),
    (
        "tavern_patron_sable",
        "Sable",
        "a glowing twilight tea blend",
        (
            "Drying fresh Mushroom Hollow herbs to test a new twilight tea blend.",
            "Steeping the second batch of my twilight tea—it actually shimmers in the cup!",
            "Perfected my glowing twilight tea blend! Bramwell says it's already a hit.",
        ),
    ),
    (
        "tavern_patron_tomas",
        "Tomas",
        "a carved cedar fishing rod",
        (
            "Whittling a flexible cedar blank for a rod tough enough to land an Aurora Sturgeon.",
            "Wrapping brass line guides onto my new cedar rod—balanced like a feather!",
            "My hand-carved cedar fishing rod is finished! Heading to the river at first light.",
        ),
    ),
    (
        "tavern_guest_vesper",
        "Vesper",
        "an eight-dungeon architectural atlas",
        (
            "Comparing floorplans between Sunken Sun Tomb, The Ossuary, and Forsaken Chapel.",
            "Sketched the flooded belfry arches of Desecrated Fane right beside the Astral Realm monoliths!",
            "Wrapped up my eight-dungeon atlas! Every explorer at the inn wants a peek.",
        ),
    ),
)


MINI_ARC_INTERVAL_HOURS: float = 16.0  # one patron makes progress; a project takes roughly two weeks

# What each patron takes on after their `DEFAULT_MINI_ARCS` project, in order, before coming back round to it.
LATER_PROJECTS: dict[str, tuple[tuple[str, tuple[str, str, str]], ...]] = {
    "tavern_patron_lyra": (
        ("her Lantern Fen lullaby", (
            "Humming a slow tune that sounds like fen water. No words yet.",
            "The fen lullaby has two verses now, and Sara the cat slept through both.",
            "The Lantern Fen lullaby is finished. If you nod off, I'll take it as applause.",
        )),
        ("her song about the Forestmen's toll", (
            "Trying to rhyme something with 'Greenwood'. It's harder than it looks.",
            "The toll song has a chorus the whole bar can stamp to.",
            "Finished the Forestmen's toll song. Don't hum it on the canopy road after dusk.",
        )),
        ("her sea shanty for Coral Cove", (
            "Collecting pirate curses for a shanty. The polite ones, mostly.",
            "My Coral Cove shanty needs one more verse and a louder drum.",
            "The shanty's done! It takes three people to sing and four to carry home.",
        )),
    ),
    "tavern_patron_doran": (
        ("a folding camp stove", (
            "Sketching a camp stove that folds flat enough for a saddlebag.",
            "The camp stove folds now. Unfolding it is the next problem.",
            "The folding camp stove works! Boiled a kettle on it in the yard.",
        )),
        ("a set of dwarven hinges", (
            "Copying a hinge pattern I saw in the Dwarven Mountains. Clever folk.",
            "Two of the three hinges swing true. The third squeals like a goblin.",
            "All the dwarven hinges are hung, and not one of them squeaks.",
        )),
        ("a spring-loaded ore sieve", (
            "Winding springs for a sieve that shakes the grit out of ore by itself.",
            "The ore sieve shakes so hard it walked off the bench.",
            "The ore sieve's finished, and bolted down this time.",
        )),
    ),
    "tavern_patron_maren": (
        ("a survey of the Alpine passes", (
            "Pacing out the Alpine passes on paper before I do it in snow.",
            "Half the Alpine passes are marked. The wolves can keep the other half for now.",
            "The Alpine survey's done. Every safe ledge has a tick beside it.",
        )),
        ("a chart of the fen boardwalks", (
            "Counting planks in Lantern Fen. Old Wick keeps losing my place for me.",
            "The fen chart shows which boards to skip. There are a lot of them.",
            "My boardwalk chart is finished, so nobody has to get wet boots twice.",
        )),
        ("a map of the canopy road", (
            "Walking the canopy road by day and drawing it by night.",
            "Marked every spot a Forestman could hide. I ran out of red ink.",
            "The canopy road map is done. Bramwell has the spare copy.",
        )),
    ),
    "tavern_patron_sable": (
        ("a frostberry cordial", (
            "Mashing taiga berries for a cordial. My fingers are purple.",
            "The frostberry cordial is clear at last, and only slightly explosive.",
            "The frostberry cordial's ready. Sip it. I mean that.",
        )),
        ("a sage and honey salve", (
            "Working Crownwatch Sage into a salve that doesn't smell of feet.",
            "Honey fixed the smell of my salve. Now the bees follow me.",
            "The sage salve is potted up, a jar for every blister in the house.",
        )),
        ("a spiced mushroom broth", (
            "Tasting Mushroom Hollow caps one at a time. Slowly.",
            "The mushroom broth needs pepper, and braver tasters.",
            "The spiced mushroom broth is on Bramwell's stove tonight.",
        )),
    ),
    "tavern_patron_tomas": (
        ("a woven eel trap", (
            "Soaking willow for an eel trap. The bath is out of bounds for a while.",
            "The eel trap holds water, which is the one thing it shouldn't do.",
            "The eel trap's woven tight, and supper's in it.",
        )),
        ("a tin of hand-tied flies", (
            "Tying flies out of Sara's shed fur. She hasn't noticed.",
            "A dozen flies tied. Two of them fooled a real spider.",
            "The fly tin's full. Pick one, tell me what bites.",
        )),
        ("a mended river skiff", (
            "Patching an old skiff somebody left to rot by the bank.",
            "The skiff floats if you bail with both hands.",
            "The skiff's river-worthy again. Mostly dry, even.",
        )),
    ),
    "tavern_guest_vesper": (
        ("a glossary of tomb inscriptions", (
            "Sorting rubbings from the Sunken Sun Tomb into words and scratches.",
            "Half my glossary is names. The dead were very fond of names.",
            "The tomb glossary is bound. It turns out most of them say 'keep out'.",
        )),
        ("a study of chapel candlework", (
            "Drawing the candle dishes in Forsaken Chapel. From a distance.",
            "I can tell a Sconce Crawler from a real dish now: count the legs.",
            "My candlework study is finished, with a page on which dishes bite.",
        )),
        ("a tide table for the grotto", (
            "Timing the tides in Smuggler's Grotto from a dry rock.",
            "The grotto tide table is nearly right. My socks disagree.",
            "The grotto tide table is done. Go in on the ebb.",
        )),
    ),
}

ROUTE_NOTES_HOURS: float = 48.0  # how long Maren's fresh map / Vesper's fresh notes keep helping travellers


@dataclass(frozen=True)
class WorldPulseCondition:
    """Active regional world condition affecting gameplay bonuses & NPC rumors."""

    pulse_id: str
    biome_id: str
    biome_name: str
    title: str
    rumor: str
    effect_kind: str  # "fish_fast" | "herb_shiny" | "bonus_copper" | "mine_fast" | "brew_quint"


WORLD_PULSE_CATALOG: tuple[WorldPulseCondition, ...] = (
    WorldPulseCondition(
        "fen_witchlight", "fen", "Lantern Fen", "Witchlight Steam",
        "witchlight is hanging low over Lantern Fen—brews at the campfires there are coming out gleaming", "brew_quint",
    ),
    WorldPulseCondition(
        "alpine_clear_melt", "alpine", "Alpine Peaks", "Clear Spring Melt",
        "meltwater is running crystal clear on Alpine Peaks—alchemists swear their potions come out potent there", "brew_quint",
    ),
    WorldPulseCondition(
        "glassy_cove", "coast", "Coral Cove", "Glassy Waters",
        "the water at Coral Cove is glassy calm—fish are biting fast today", "fish_fast",
    ),
    WorldPulseCondition(
        "cove_smuggler_spoils", "coast", "Coral Cove", "Washed-Up Contraband",
        "Pirates and Drowned Deckhands near Coral Cove have been carrying extra sea-stained copper", "bonus_copper",
    ),
    WorldPulseCondition(
        "valley_hatch", "valley", "Emerald Valley", "Mayfly Hatch",
        "a huge mayfly hatch over Emerald Valley has the trout striking quick", "fish_fast",
    ),
    WorldPulseCondition(
        "hollow_bloom", "hollow", "Mushroom Hollow", "Bioluminescent Bloom",
        "spores are blooming bright in Mushroom Hollow—shiny wild herbs are everywhere", "herb_shiny",
    ),
    WorldPulseCondition(
        "fen_mist", "fen", "Lantern Fen", "Luminous Mist",
        "warm lantern mist in Lantern Fen has rare bog herbs shimmering tonight", "herb_shiny",
    ),
    WorldPulseCondition(
        "fen_turtle_calm", "fen", "Lantern Fen", "Still Channels",
        "Lantern Turtles are basking across Lantern Fen and marsh fish are striking fast", "fish_fast",
    ),
    WorldPulseCondition(
        "badlands_restless", "badlands", "Petrified Badlands", "Restless Badlands",
        "Ogres and Petrified Golems in Petrified Badlands are carrying extra hoarded copper", "bonus_copper",
    ),
    WorldPulseCondition(
        "badlands_amber_seams", "badlands", "Petrified Badlands", "Cracked Amber Ridges",
        "dry desert winds scoured sand off Petrified Badlands ledges, exposing fast-chipping ore seams", "mine_fast",
    ),
    WorldPulseCondition(
        "caldera_raids", "caldera", "Obsidian Caldera", "Siege Hoarders",
        "Goblins, Orcs, and Keep Sappers in Obsidian Caldera have been hauling extra copper pouches", "bonus_copper",
    ),
    WorldPulseCondition(
        "caldera_vent_glint", "caldera", "Obsidian Caldera", "Cooling Lava Seams",
        "freshly cooled basalt cracks in Obsidian Caldera are yielding ore twice as quick", "mine_fast",
    ),
    WorldPulseCondition(
        "dwarven_veins", "dwarven", "Dwarven Mountains", "Exposed Ore Seams",
        "recent rockslides in Dwarven Mountains exposed fresh, fast-cracking ore seams", "mine_fast",
    ),
    WorldPulseCondition(
        "alpine_clear", "alpine", "Alpine Peaks", "Crystal Clear Ice",
        "clear skies over Alpine Peaks have deep glacial fish rising fast", "fish_fast",
    ),
    WorldPulseCondition(
        "mesa_sunstone_glint", "mesa", "Red-Rock Mesa", "Canyon Sunburst",
        "bright canyon sun in Red-Rock Mesa has exposed crisp sandstone ore veins", "mine_fast",
    ),
    WorldPulseCondition(
        "mesa_sunset_run", "mesa", "Red-Rock Mesa", "Canyon Current",
        "warm canyon currents in Red-Rock Mesa have Mirage Koi and Sunburst Gar biting fast", "fish_fast",
    ),
    WorldPulseCondition(
        "prairie_pollen_glow", "prairie", "Golden Prairie", "Sunlit Wildflower Surge",
        "golden afternoon pollen across Golden Prairie has shiny meadow herbs blooming thick", "herb_shiny",
    ),
    WorldPulseCondition(
        "taiga_frostberry", "taiga", "Boreal Taiga", "Frostberry Flush",
        "an early frost in Boreal Taiga turned the wild woodland herbs luminous", "herb_shiny",
    ),
    WorldPulseCondition(
        "dark_forest_brigands", "dark_forest", "Dark Forest", "Heavy Toll Pouches",
        "Forestmen and wandering beasts in Dark Forest are dropping extra copper along the canopy road", "bonus_copper",
    ),
    WorldPulseCondition(
        "dark_forest_foxglove", "dark_forest", "Dark Forest", "Dappled Canopy Dew",
        "misty sunbeams in Dark Forest have rare foxglove and ferns gleaming with shiny dew", "herb_shiny",
    ),
    WorldPulseCondition(
        "crownwatch_sage_flush", "crownwatch", "Crownwatch Village", "Faire-Road Herb Bloom",
        "warm breezes between Crownwatch Village and the Grand Merchant Faire have wild sage shining", "herb_shiny",
    ),
    WorldPulseCondition(
        "cinderstead_wyrd_surge", "cinderstead", "Cinderstead", "Comet-Shard Resonance",
        "faint tremors beneath Cinderstead's crater have Wyrdstone veins pulsing brighter than usual", "ore_rich",
    ),
)

VISITING_EXPLORER_POOL: tuple[str, ...] = (
    "coral_claire",
    "iron_bram",
    "fen_fiona",
    "forest_rowan",
    "scribe_elara",
    "caldera_nora",
    "badlands_kade",
    "spore_sylvie",
    "taiga_astrid",
    "prairie_wren",
    "frost_pip",
    "briar_wren",
    "wyrd_gideon",
    "canyon_yara",
    "summit_kofi",
    "copper_dagna",
    "tidepool_remy",
    "thornwood_maeve",
    "bog_barnaby",
    "glimmer_odette",
    "dusty_marisol",
    "ember_idris",
    "ashen_tobias",
)


# Backwards-compatible alias: Tavern Notice Board postings are first-class `Quest` instances.
TavernNotice = Quest


# Cadence timers persisted so save/load does not restart every beat (pulses, arcs, visitor, tavern...).
_SAVED_ACCUMS: tuple[str, ...] = (
    "_record_hours_accum", "_arc_hours_accum", "_pulse_hours_accum",
    "_visitor_hours_accum", "_tavern_game_accum", "trail_map_hours", "delve_notes_hours",
)


class EmergenceManager:
    """Coordinates persistent world events, NPC mental states, Inn Pantry, and Tavern Records."""

    def __init__(self, seed: int | None = None) -> None:
        """Create every off-screen simulation the living world owns and wire their shared providers."""
        self.rng = random.Random(seed)
        self.world_events: list[str] = []
        self.npc_states: dict[str, NPCMentalState] = {}
        self.pantry: InnPantry = InnPantry()
        self.records: TavernRecords = TavernRecords()
        self.fish_records: dict[str, dict[str, Any]] = {}
        self.history: Any = None  # Optional session WorldHistory chronicle
        self.market: MarketSim = MarketSim(random.Random(None if seed is None else seed + 7919), self.get_npc_state)
        # Realm ecology (shared monster/fish/herb/mineral pools + seasons); the market reads it for supply and demand.
        self.ecology: EcologySim = EcologySim(random.Random(None if seed is None else seed + 104729))
        self.market.ecology = self.ecology
        # Item-level economy on top of the per-good market: tastes, virtual collector trades, Treasure Ledger.
        self.item_market: ItemMarket = ItemMarket(random.Random(None if seed is None else seed + 600011), self.market)
        from core.card_market import CardMarket

        from core.card_meets import CardMeetSim
        from core.card_tournament import CardTournamentSim

        # Bestiary Card games between explorers who meet outdoors (the tavern tables are separate).
        self.card_meets: CardMeetSim = CardMeetSim(rng=random.Random(None if seed is None else seed + 515021))
        # Seasonal Pinecrest Inn 1v1 Bestiary Card tournament (once per 25-day season, offset from festivals).
        self.card_tournament: CardTournamentSim = CardTournamentSim()
        from core.explorer_cards import ExplorerCardStock

        # Cards the explorers carry for trade, restocked every couple of days.
        self.explorer_cards: ExplorerCardStock = ExplorerCardStock(salt=seed)
        self.card_market: CardMarket = CardMarket(rng=random.Random(None if seed is None else seed + 712349))
        self.virtual_explorers: VirtualExplorerSim = VirtualExplorerSim(
            seed=None if seed is None else seed + 424242
        )
        # Guilds, Moots and Realm Leaders: score the virtual explorers' real activity (Chronicle + rumors only).
        self.guilds: GuildSim = GuildSim(rng=random.Random(None if seed is None else seed + 577215))
        self.guilds.bind(self.virtual_explorers)
        # The auction house's explorer bidders are the live virtual pool (a callable: load/replace-safe).
        self.item_market.auction.explorer_source = lambda: self.virtual_explorers
        self.living_dungeons: LivingDungeonsSim = LivingDungeonsSim(
            rng=random.Random(None if seed is None else seed + 271828)
        )
        self.astral: AstralTidesSim = AstralTidesSim(
            rng=random.Random(None if seed is None else seed + 314159)
        )
        self.weather_fronts: WeatherFrontsSim = WeatherFrontsSim(
            rng=random.Random(None if seed is None else seed + 161803)
        )
        self.work_orders: WorkOrderSim = WorkOrderSim(
            rng=random.Random(None if seed is None else seed + 693147)
        )
        self.inn_stations: InnStationsSim = InnStationsSim()
        # Weekly announced world events (the Ogre Warlord boss): recruiting, muster and fight over the named explorers.
        self.world_event_sim: WorldEventSim = WorldEventSim(
            rng=random.Random(None if seed is None else seed + 1618033)
        )
        self.world_event_sim.deed_sink = self.guilds.note_named_deed  # victors earn Realm Leaders deeds
        # Rare red-sky nights when ephemeral undead drift across the overworld (clock-driven from `main.py`).
        self.blood_moon: BloodMoonSim = BloodMoonSim(
            rng=random.Random(None if seed is None else seed + 2718281)
        )
        self.caravans: CaravanSim = CaravanSim(
            rng=random.Random(None if seed is None else seed + 884213)
        )
        # Night-only Greenwood Fence in the Hollow Tree Fortress (hot goods, `core/black_market.py`).
        self.black_market: BlackMarketSim = BlackMarketSim(
            rng=random.Random(None if seed is None else seed + 313373)
        )
        _set_fence_clock(lambda: self.black_market.clock_h)
        # Regional faction standing, named explorer careers, Far Shore savannah/maritime sim,
        # spatial rumor network, seasonal festivals, and temporary world-state scars.
        self.factions: FactionStandingSim = FactionStandingSim()
        self.careers: ExplorerCareerSim = ExplorerCareerSim()
        self.far_shore_sim: FarShoreSim = FarShoreSim(
            rng=random.Random(None if seed is None else seed + 919393)
        )
        self.rumors: RumorNetwork = RumorNetwork()
        self.festivals: FestivalSim = FestivalSim()
        self.daily_forage: DailyForageSim = DailyForageSim()
        self.mailbox: MailboxSim = MailboxSim()
        self.world_scars: WorldScarsSim = WorldScarsSim()
        # The faction war inside Old Cinderstead, the comet's tide and the Outskirts camp (`core/cinder_wards.py`).
        self.cinder_wards: CinderWardsSim = CinderWardsSim(
            rng=random.Random(None if seed is None else seed + 622070)
        )
        self.frontier_outposts: FrontierOutpostsSim = FrontierOutpostsSim(
            seed=0 if seed is None else seed + 515077,
            rng=random.Random(None if seed is None else seed + 515077),
        )
        set_active_guilds(self.guilds)
        # Standing investments: trade charters, guild stakes, deposits, sponsorships, kitchen contract.
        self.holdings: PassiveHoldingsSim = PassiveHoldingsSim()
        self._kitchen_accum: float = 0.0
        self._patron_streaks: dict[str, int] = {}
        self._tavern_game_accum: float = 0.0

        # 1. Social graph relationships, 2. NPC personal mini-arcs, 3. Regional World Pulse,
        # 4. Rotating visiting overworld explorer, 5. Dynamic Tavern Notice Board
        self.relationships: list[NPCRelationship] = list(DEFAULT_RELATIONSHIPS)
        self.rel_affinities: dict[str, float] = {}
        self.mini_arcs: dict[str, NPCMiniArc] = {
            nid: NPCMiniArc(nid, nm, ttl, stgs, stage_idx=0, projects=((ttl, stgs), *LATER_PROJECTS.get(nid, ())))
            for nid, nm, ttl, stgs in DEFAULT_MINI_ARCS
        }
        self.trail_map_hours: float = 0.0    # Maren's latest map is helping the caravans
        self.delve_notes_hours: float = 0.0  # Vesper's latest notes are helping the delving parties
        self.rel_notes: dict[str, dict[str, str]] = {}  # pair key -> {"neg"/"pos": what last soured or warmed it}
        self.active_pulses: list[WorldPulseCondition] = []
        self.visiting_explorer_handle: str | None = None
        self.visitor_version: int = 0
        self.notices: list[Quest] = []
        self.notice_ages: dict[str, float] = {}
        self._notice_seq: int = 0
        self.last_claimed_xp: int = 0

        self._record_hours_accum: float = 0.0
        self._arc_hours_accum: float = 0.0
        self._pulse_hours_accum: float = 0.0
        self._visitor_hours_accum: float = 0.0
        self._npc_tick_accum: float = 0.0
        self._eco_tick_accum: float = 0.0
        self._eco_sync_accum: float = 0.0

        self._roll_world_pulses()
        self._rotate_visiting_explorer(initial=True)
        self.ensure_notices()

    def sample_notice_rumor(self, rng: random.Random | None = None) -> str | None:
        """Summarize an available Tavern Notice Board quest for passing explorer chatter."""
        active = [n for n in self.notices if not n.completed and n.status == "available"]
        if not active:
            return None
        r = rng or self.rng
        n = r.choice(active)
        reward_txt = format_copper(n.reward_copper)
        obj = n.primary_objective
        if n.category == "delivery" and obj is not None and obj.target_name:
            return f"{n.giver} posted {reward_txt} on the Notice Board for a delivery to {obj.target_name}"
        return f"{n.giver} is offering {reward_txt} on the Notice Board"

    def sample_fish_record_rumor(self, rng: random.Random | None = None) -> str | None:
        """Sample a notable personal-best catch recorded by any angler in the realm."""
        if not self.fish_records:
            return None
        r = rng or self.rng
        entries = [
            (handle, info.get("species", ""), float(info.get("size_cm", 0.0)))
            for handle, info in self.fish_records.items()
            if isinstance(info, dict) and info.get("species") and float(info.get("size_cm", 0.0)) > 0.0
        ]
        if not entries:
            return None
        handle, sp_name, cm = r.choice(entries)
        who = "an angler" if handle == "You" else handle
        return f"{who} reeled in a {cm:.0f} cm {sp_name}"

    def pantry_status_tuple(self) -> tuple[str, str]:
        """Return a live `(status_tag, rumor_phrase)` tuple summarizing The Pinecrest Inn's pantry."""
        if self.pantry.fish < 30.0:
            return ("low_fish", "Bramwell's larder is running low on fish, and he's paying extra to restock it")
        if self.pantry.herbs < 30.0:
            return ("low_herbs", "Bramwell is running low on dried herbs for his evening tea")
        if self.pantry.fish >= 80.0 and self.pantry.herbs >= 80.0:
            return ("abundant", "the inn's larder is overflowing with fresh fish and herbs")
        return ("steady", f"the kitchen is stocked up and serving {self.pantry.daily_special}")

    def _pulse_causal_weight(self, cond: WorldPulseCondition) -> float:
        """Compute a causal weight for `cond` from weather fronts, ecology, astral tides, and Guild Moot winner."""
        w = 1.0
        wf = getattr(self, "weather_fronts", None)
        if wf is not None:
            soak = float(getattr(wf, "rain_soak", {}).get(cond.biome_id, 0.0))
            if cond.effect_kind in ("herb_shiny", "brew_quint") and soak >= 0.25:
                w += 2.2 * min(1.0, soak)
            for fr in getattr(wf, "fronts", ()):
                fkind = getattr(fr, "kind", "")
                if fkind == "early_frost" and cond.pulse_id == "taiga_frostberry":
                    w += 2.5
                elif fkind == "heatwave" and cond.effect_kind in ("mine_fast", "ore_rich"):
                    w += 1.4
                elif fkind == "coastal_fog" and cond.biome_id in ("coast", "fen"):
                    w += 1.5
        eco = getattr(self, "ecology", None)
        if eco is not None and hasattr(eco, "abundance"):
            if cond.effect_kind == "bonus_copper" and float(eco.abundance("monster", "raiders")) >= 1.05:
                w += 1.8
            elif cond.effect_kind == "fish_fast" and float(eco.abundance("fish", cond.biome_id)) >= 1.0:
                w += 1.0
        astral = getattr(self, "astral", None)
        if astral is not None and hasattr(astral, "current"):
            snap = astral.current()
            if snap.dominant_element == "fire" and cond.biome_id in ("caldera", "mesa", "badlands"):
                w += 1.5
            elif snap.dominant_element == "water" and cond.effect_kind == "fish_fast":
                w += 1.5
            elif snap.dominant_element == "nature" and cond.effect_kind in ("herb_shiny", "brew_quint"):
                w += 1.5
            if snap.conjunction == "Solar Conjunction" and cond.biome_id == "caldera":
                w += 2.0
            elif snap.conjunction == "Aether Convergence" and cond.effect_kind in ("brew_quint", "ore_rich"):
                w += 2.0
        guilds = getattr(self, "guilds", None)
        if guilds is not None and hasattr(guilds, "active_champion_guild"):
            champ = guilds.active_champion_guild()
            if champ == "greenhand" and cond.effect_kind == "herb_shiny":
                w += 1.6
            elif champ in ("tidecallers", "lanternreed") and cond.effect_kind == "fish_fast":
                w += 1.6
            elif champ in ("ironvein", "deepdelvers") and cond.effect_kind in ("mine_fast", "ore_rich"):
                w += 1.4
        return max(0.1, w)

    def _roll_world_pulses(self) -> None:
        """Select 2 distinct regional world conditions across different biomes, causally weighted by world state."""
        pool = list(WORLD_PULSE_CATALOG)
        picked: list[WorldPulseCondition] = []
        seen_biomes: set[str] = set()
        while pool and len(picked) < 2:
            weights = [self._pulse_causal_weight(c) for c in pool]
            chosen = self.rng.choices(pool, weights=weights, k=1)[0]
            pool = [c for c in pool if c.biome_id != chosen.biome_id]
            if chosen.biome_id not in seen_biomes:
                picked.append(chosen)
                seen_biomes.add(chosen.biome_id)
        self.active_pulses = picked

    def _rotate_visiting_explorer(self, initial: bool = False) -> str | None:
        """Rotate which overworld explorer (if any) is currently visiting The Pinecrest Inn."""
        prev = self.visiting_explorer_handle
        if initial:
            # Start with one explorer visiting the inn so players immediately experience the living connection!
            self.visiting_explorer_handle = self.rng.choice(VISITING_EXPLORER_POOL)
        else:
            choices: list[str | None] = list(VISITING_EXPLORER_POOL) + [None]
            self.rng.shuffle(choices)
            self.visiting_explorer_handle = next((c for c in choices if c != prev), None)
        if self.visiting_explorer_handle != prev:
            self.visitor_version += 1
            if self.visiting_explorer_handle:
                return f"{self.visiting_explorer_handle} hiked over to warm up at The Pinecrest Inn"
        return None

    def fishing_wait_multiplier(self, biome_id: str) -> float:
        mult = 1.0
        for p in self.active_pulses:
            if p.biome_id == biome_id and p.effect_kind == "fish_fast":
                mult *= 0.72
                break
        if biome_id == "savannah":
            mult /= self.far_shore_sim.waterhole_fishing_mult()
        bite = self.weather_fronts.fishing_bite_mult(biome_id)
        if bite > 0.0:
            mult /= bite
        return max(0.55, min(1.30, mult))

    def herb_shiny_bonus(self, biome_id: str) -> float:
        bonus = 0.0
        for p in self.active_pulses:
            if p.biome_id == biome_id and p.effect_kind == "herb_shiny":
                bonus += 0.12
                break
        bonus += self.weather_fronts.herb_shiny_bonus(biome_id)
        return bonus

    def brew_quintessence_bonus(self, biome_id: str) -> float:
        """Extra Quintessence chance for campfire Alchemy from biome pulses and Astral Tides."""
        bonus = 0.0
        for p in self.active_pulses:
            if p.biome_id == biome_id and p.effect_kind == "brew_quint":
                bonus += 0.15
                break
        bonus += self.astral.alchemy_quintessence_bonus()
        return bonus

    def mining_chip_multiplier(self, biome_id: str) -> float:
        for p in self.active_pulses:
            if p.biome_id == biome_id and p.effect_kind == "mine_fast":
                return 0.75
        return 1.0

    def mining_bonus_minerals(self, biome_id: str) -> int:
        """Extra minerals a successful strike breaks loose while an `ore_rich` pulse is over `biome_id`."""
        return int(any(p.biome_id == biome_id and p.effect_kind == "ore_rich" for p in self.active_pulses))

    def bonus_copper_for_biome(self, biome_id: str) -> int:
        for p in self.active_pulses:
            if p.biome_id == biome_id and p.effect_kind == "bonus_copper":
                return 4
        return 0

    @staticmethod
    def _rel_key(npc_a: str, npc_b: str) -> str:
        a, b = sorted((str(npc_a).strip(), str(npc_b).strip()))
        return f"{a}|{b}"

    def adjust_relationship(self, npc_a: str, npc_b: str, delta: float, *, note: str = "") -> float:
        """Nudge pairwise social affinity (`-1.0..+1.0`) between two named NPCs; `note` says what caused it."""
        if not npc_a or not npc_b or npc_a == npc_b:
            return 0.0
        key = self._rel_key(npc_a, npc_b)
        cur = float(self.rel_affinities.get(key, 0.0))
        nxt = max(-1.0, min(1.0, round(cur + float(delta), 3)))
        self.rel_affinities[key] = nxt
        if note:
            self.rel_notes.setdefault(key, {})["neg" if delta < 0 else "pos"] = note
        return nxt

    def _cool_relationships(self, dt_game_hours: float) -> None:
        """Grudges and favours both fade, so a pair's standing reflects the last week or two."""
        keep = math.exp(-0.004 * dt_game_hours)
        for key, val in list(self.rel_affinities.items()):
            nxt = val * keep
            if abs(nxt) < 0.02:
                del self.rel_affinities[key]
                self.rel_notes.pop(key, None)
            else:
                self.rel_affinities[key] = nxt

    def relationship_affinity(self, npc_a: str, npc_b: str) -> float:
        return float(self.rel_affinities.get(self._rel_key(npc_a, npc_b), 0.0))

    def sample_relationship_gossip(self, rng: random.Random | None = None) -> str | None:
        if not self.relationships:
            return None
        r = rng or self.rng
        # Pairs whose standing really moved are the talk of the inn; otherwise it's the old familiar stories.
        strong = [k for k, v in self.rel_affinities.items() if abs(v) >= RELATIONSHIP_NOTABLE and "|" in k]
        if strong and r.random() < 0.6:
            key = r.choice(strong)
            a, b = key.split("|", 1)
            warm = self.rel_affinities[key] > 0.0
            note = self.rel_notes.get(key, {}).get("pos" if warm else "neg", "")
            mood = "getting along famously" if warm else "frosty with each other"
            return f"{a} and {b} have been {mood} lately" + (f"; {note}" if note else "")
        return r.choice(self.relationships).gossip_line

    def _apply_mini_arc_outcome(self, arc: NPCMiniArc) -> None:
        """Apply a small lasting world/economy outcome whenever an NPC completes their 3-stage project."""
        nid = arc.npc_id
        st = self.get_npc_state(nid)
        own = arc.title.replace("her ", "my ", 1) if arc.title.startswith("her ") else arc.title
        st.remember(f"finished {own}", mood_delta=0.22)
        if nid == "tavern_patron_sable":
            self.pantry.daily_special = (
                "Sable's Shimmering Twilight Tea" if arc.project_idx == 0
                else f"Sable's {arc.title.split(' ', 1)[1].title()}" if arc.project_idx != 2  # nobody eats the salve
                else self.pantry.daily_special
            )
            self.pantry.herbs = min(100.0, self.pantry.herbs + 8.0)
        elif nid == "tavern_patron_doran":
            self.market.add_stock("ore", 1.0)
        elif nid == "tavern_patron_tomas":
            self.pantry.fish = min(100.0, self.pantry.fish + 8.0)
        elif nid == "tavern_patron_lyra":
            for pid, _pname in TAVERN_GAMERS:
                if pid != nid:
                    self.get_npc_state(pid).remember(f"heard Lyra play {arc.title}", mood_delta=0.08)
        elif nid == "tavern_patron_maren":
            self.trail_map_hours = ROUTE_NOTES_HOURS
        elif nid == "tavern_guest_vesper":
            self.delve_notes_hours = ROUTE_NOTES_HOURS

    def sample_world_pulse_rumor(self, rng: random.Random | None = None) -> str | None:
        if not self.active_pulses:
            return None
        r = rng or self.rng
        return r.choice(self.active_pulses).rumor

    def _home_herb_shortage_author(self) -> str | None:
        """Short name of a vendor whose home herb pool is depleted (drives a Notice Board plea), else None."""
        from assets.npcs.vendors import iter_profiles

        for p in iter_profiles():
            if p.home_biome and self.ecology.abundance("herb", p.home_biome) < 0.55:
                return (p.display_name or p.vendor_id).replace("Bog-Witch ", "")
        return None

    def _make_notice(
        self,
        kind: str,
        seq: int,
        excluded_templates: set[str] | None = None,
    ) -> Quest | None:
        """Build a varied Notice Board `Quest` (gathering, hunting, or NPC courier delivery)."""
        blocked = excluded_templates or set()
        if kind == "herb":
            if "notice_herb" in blocked:
                return None
            qty = self.rng.randint(1, 10)
            noun = "wild herb" if qty == 1 else "wild herbs"
            title, author, desc = self.rng.choice([
                ("Evening Tea Herbs", "Bramwell", f"Gather {qty} {noun} anywhere to restock Bramwell's tea shelf."),
                ("Apothecary Bundle", "Maren", f"Collect {qty} {noun} from the wilds for tonight's hearth tonics."),
                ("Hearth Seasoning Run", "Tomas", f"Bring back {qty} {noun} for Tomas's spiced tavern broth."),
            ])
            fen_short = self._home_herb_shortage_author()
            if fen_short is not None:
                # A home vendor's herb pool is over-harvested: her plea replaces the cosy postings and pays extra.
                qty = max(qty, 4)
                noun = "wild herbs"
                title, author = "Fen Herb Shortage", fen_short
                desc = f"The herb patches near my cauldron are picked bare. Gather {qty} {noun}; I will pay over the odds."
            return Quest(
                quest_id=f"notice_herb_{seq}_{qty}",
                template_id="notice_herb",
                title=title,
                description=desc,
                category="gathering",
                term="short",
                source_type="notice_board",
                source_id=NOTICE_BOARD_SOURCE_ID,
                giver=author,
                turn_in_label=NOTICE_BOARD_TURN_IN_LABEL,
                repeatable=True,
                status="available",
                reward_copper=scale_income(int((15 + qty * 12) * (1.5 if fen_short is not None else 1.0))),
                xp_reward=25 + qty * 15,
                objectives=[
                    QuestObjective(
                        text=f"Gather {noun}",
                        current=0,
                        target=qty,
                        kind="gather_herb",
                    )
                ],
            )
        if kind == "fish":
            if "notice_fish" in blocked:
                return None
            qty = self.rng.randint(1, 10)
            title, author, desc = self.rng.choice([
                ("Fresh Catch for the Hearth", "Tomas", f"Catch {qty} fresh fish from any river or bay for tonight's stew pot."),
                ("Smokehouse Order", "Bramwell", f"Reel in {qty} fresh fish to keep the inn's smokehouse stocked."),
                ("Angler's Tally", "Doran", f"Land {qty} fresh fish anywhere across the realm for the supper table."),
            ])
            return Quest(
                quest_id=f"notice_fish_{seq}_{qty}",
                template_id="notice_fish",
                title=title,
                description=desc,
                category="gathering",
                term="short",
                source_type="notice_board",
                source_id=NOTICE_BOARD_SOURCE_ID,
                giver=author,
                turn_in_label=NOTICE_BOARD_TURN_IN_LABEL,
                repeatable=True,
                status="available",
                reward_copper=scale_income(18 + qty * 14),
                xp_reward=25 + qty * 15,
                objectives=[
                    QuestObjective(
                        text="Catch fresh fish",
                        current=0,
                        target=qty,
                        kind="gather_fish",
                    )
                ],
            )
        if kind == "hunt":
            if "notice_hunt" in blocked:
                return None
            qty = self.rng.randint(1, 10)
            noun = "aggressive monster" if qty == 1 else "aggressive monsters"
            title, author, desc = self.rng.choice([
                ("Trail Safety Bounty", "Maren", f"Defeat {qty} {noun} out in the wild or dungeons."),
                ("Roadwatch Contract", "Doran", f"Clear {qty} {noun} threatening the trade roads."),
                ("Frontier Watch", "Bramwell", f"Subdue {qty} {noun} so travelers can reach Crownwatch safely."),
            ])
            reward_mult = 1.0
            purge_id = ""
            infested = self.living_dungeons.infested_dungeons() if hasattr(self.living_dungeons, "infested_dungeons") else []
            if infested:
                # Milder dungeons are posted more often, so the bounty is usually one a newer explorer can take.
                top_d = self.rng.choices(infested, weights=[1.0 / d.tier for d in infested], k=1)[0]
                purge_id = top_d.dungeon_id
                qty = max(qty, 5)
                noun = f"monsters inside {top_d.name}"
                title = f"Purge {top_d.name}"
                author = "Captain Vane"
                desc = (
                    f"Infestation in {top_d.name} is spilling onto nearby roads. "
                    f"Defeat {qty} {noun} to thin them out."
                )
                reward_mult = 1.25 + 0.10 * top_d.tier
            return Quest(
                quest_id=f"notice_hunt_{seq}_{qty}",
                template_id="notice_hunt",
                title=title,
                description=desc,
                category="hunting",
                term="short",
                source_type="notice_board",
                source_id=NOTICE_BOARD_SOURCE_ID,
                giver=author,
                turn_in_label=NOTICE_BOARD_TURN_IN_LABEL,
                repeatable=True,
                status="available",
                reward_copper=scale_income(int((22 + qty * 18) * reward_mult)),
                xp_reward=25 + qty * 15,
                objectives=[
                    QuestObjective(
                        text=f"Defeat {noun}",
                        current=0,
                        target=qty,
                        kind="defeat_monster",
                        target_biome=purge_id or None,
                    )
                ],
            )
        if kind == "mine":
            if "notice_mine" in blocked:
                return None
            qty = self.rng.randint(1, 10)
            noun = "ore vein" if qty == 1 else "ore veins"
            title, author, desc = self.rng.choice([
                ("Lantern Ore Request", "Doran", f"Mine {qty} {noun} to help Doran finish his brass lantern."),
                ("Hearth Forge Supply", "Tomas", f"Extract {qty} {noun} from rocky ridges for new tavern hinges."),
                ("Mineral Survey", "Bramwell", f"Mine {qty} {noun} anywhere in the realm for Crownwatch smiths."),
            ])
            return Quest(
                quest_id=f"notice_mine_{seq}_{qty}",
                template_id="notice_mine",
                title=title,
                description=desc,
                category="gathering",
                term="short",
                source_type="notice_board",
                source_id=NOTICE_BOARD_SOURCE_ID,
                giver=author,
                turn_in_label=NOTICE_BOARD_TURN_IN_LABEL,
                repeatable=True,
                status="available",
                reward_copper=scale_income(18 + qty * 15),
                xp_reward=25 + qty * 15,
                objectives=[
                    QuestObjective(
                        text=f"Mine {noun}",
                        current=0,
                        target=qty,
                        kind="gather_mine",
                    )
                ],
            )
        # kind == "message": deliver a note/dispatch to a real Townsfolk NPC or dead-drop!
        deliveries = [
            (
                "lib_aldous",
                "Archivist Aldous",
                "Bramwell",
                "Archive Ledger Note",
                "Deliver Bramwell's tavern ledger note to Archivist Aldous in Crownwatch Library.",
            ),
            (
                "lib_mirabel",
                "Lorekeeper Mirabel",
                "Maren",
                "Herbarium Field Notes",
                "Deliver Maren's pressed-leaf notes to Lorekeeper Mirabel in Crownwatch Library.",
            ),
            (
                "lib_corvus",
                "Scribe Corvus",
                "Doran",
                "Ruin Sighting Dispatch",
                "Deliver Doran's ruin dispatch to Scribe Corvus in Crownwatch Library.",
            ),
            (
                "lib_isolde",
                "Curator Isolde",
                "Tomas",
                "Sealed Parchment Parcel",
                "Deliver Tomas's sealed message to Curator Isolde in Crownwatch Library.",
            ),
            (
                "cleric_aldric",
                "Brother Aldric",
                "Bramwell",
                "Sanctuary Candle Order",
                "Deliver Bramwell's candle order to Brother Aldric in Crownwatch Temple.",
            ),
            (
                "fortress_notes",
                "Hollow Tree Fortress",
                "forest_rowan",
                "Hollow Tree Dead-Drop",
                "Check the pinned explorer notes inside the Hollow Tree Fortress in Dark Forest.",
            ),
        ]
        eligible = [d for d in deliveries if f"notice_msg_{d[0]}" not in blocked]
        if not eligible:
            return None
        npc_id, npc_name, author, title, desc = self.rng.choice(eligible)
        obj_text = (
            "Inspect notes in Hollow Tree Fortress"
            if npc_id == "fortress_notes"
            else f"Deliver to {npc_name}"
        )
        return Quest(
            quest_id=f"notice_msg_{seq}_{npc_id}",
            template_id=f"notice_msg_{npc_id}",
            title=title,
            description=desc,
            category="delivery",
            term="short",
            source_type="notice_board",
            source_id=NOTICE_BOARD_SOURCE_ID,
            giver=author,
            turn_in_label=NOTICE_BOARD_TURN_IN_LABEL,
            repeatable=True,
            status="available",
            reward_copper=scale_income(self.rng.randint(40, 65)),
            xp_reward=40,
            objectives=[
                QuestObjective(
                    text=obj_text,
                    current=0,
                    target=1,
                    kind="deliver_message",
                    target_id=npc_id,
                    target_name=npc_name,
                )
            ],
        )

    def ensure_notices(self, quest_log: QuestLog | None = None) -> None:
        """Keep up to 3 available, varied `Quest` postings on the Tavern Notice Board.

        Any quest whose `template_id` is already active in `quest_log` is hidden and
        will not be re-offered until after the player completes and turns it in.
        """
        active_templates: set[str] = set()
        if quest_log is not None:
            active_templates = {q.template_id for q in quest_log.active()}

        kept: list[Quest] = []
        seen_templates: set[str] = set(active_templates)
        for q in self.notices:
            if q.completed or q.status != "available":
                continue
            if q.template_id in seen_templates:
                continue
            if quest_log is not None and not quest_log.can_accept(q):
                continue
            kept.append(q)
            seen_templates.add(q.template_id)

        pool = ["herb", "fish", "hunt", "mine", "message"]
        self.rng.shuffle(pool)
        # Gently prioritize herb restocking if pantry herbs lag behind fish
        if self.pantry.herbs <= self.pantry.fish and "herb" in pool:
            pool.remove("herb")
            pool.insert(0, "herb")

        # Pass 1: try distinct kinds first for board variety
        for kind in pool:
            if len(kept) >= 3:
                break
            self._notice_seq += 1
            q = self._make_notice(kind, self._notice_seq, excluded_templates=seen_templates)
            if q is not None:
                kept.append(q)
                seen_templates.add(q.template_id)

        # Pass 2: if gather/hunt slots are all active in journal, top up with remaining distinct deliveries
        while len(kept) < 3:
            self._notice_seq += 1
            q = self._make_notice("message", self._notice_seq, excluded_templates=seen_templates)
            if q is None:
                break
            kept.append(q)
            seen_templates.add(q.template_id)

        self.notices = kept[:3]
        active_ids = {q.quest_id for q in self.notices}
        self.notice_ages = {qid: age for qid, age in self.notice_ages.items() if qid in active_ids}
        for q in self.notices:
            self.notice_ages.setdefault(q.quest_id, 0.0)

    def available_notices(self, quest_log: QuestLog | None = None) -> list[Quest]:
        """Return currently available Notice Board quests (excluding any active in `quest_log`)."""
        self.ensure_notices(quest_log)
        if quest_log is None:
            return list(self.notices)
        return [q for q in self.notices if quest_log.can_accept(q)]

    def accept_notice(self, idx: int, quest_log: QuestLog) -> tuple[bool, str, Quest | None]:
        """Accept available Notice Board quest at `idx` into `quest_log`."""
        self.ensure_notices(quest_log)
        if idx < 0 or idx >= len(self.notices):
            return False, "No notice in that slot.", None
        q = self.notices[idx]
        if not quest_log.accept(q):
            return False, f"You already have '{q.title}' in your Quest Log!", None
        self.notices.pop(idx)
        self.notice_ages.pop(q.quest_id, None)
        self.ensure_notices(quest_log)
        return True, f"Accepted Quest: '{q.title}' (check Quest Log [I])", q

    def try_virtual_claim_stale_notice(self, explorer: Any) -> Quest | None:
        """Let a matching chat-eligible virtual explorer claim an unaccepted notice aged >= 72 in-game hours.

        Never touches quests already accepted into `PlayerProfile.quest_log`.
        """
        if not self.notices:
            return None
        act = getattr(explorer, "activity", "")
        aff = getattr(explorer, "affinity_good", "")
        act_kinds = {
            "mine": ("gather_mine",),
            "fish": ("gather_fish",),
            "herb": ("gather_herb",),
            "hunt": ("defeat_monster",),
            "trade": ("deliver_message", "defeat_monster"),
            "idle": ("deliver_message", "defeat_monster"),
        }.get(act, ())
        aff_kind = {"ore": "gather_mine", "fish": "gather_fish", "herbs": "gather_herb"}.get(aff, "")

        for idx, q in enumerate(self.notices):
            if q.completed or q.status != "available":
                continue
            age = self.notice_ages.get(q.quest_id, 0.0)
            if age < STALE_NOTICE_HOURS:
                continue
            obj_kind = q.objectives[0].kind if q.objectives else ""
            # Match by activity/affinity, or allow any regular to clear very stale notices (>= 96h)
            matches = (
                obj_kind in act_kinds
                or (aff_kind and obj_kind == aff_kind)
                or obj_kind in ("defeat_monster", "deliver_message")
                or age >= STALE_NOTICE_HOURS + 24.0
            )
            if not matches:
                continue
            claimed = self.notices.pop(idx)
            self.notice_ages.pop(claimed.quest_id, None)
            if hasattr(explorer, "purse_copper"):
                explorer.purse_copper = int(explorer.purse_copper) + int(claimed.reward_copper)
            self._settle_notice_supplies(claimed, by=str(explorer.handle))
            self.ensure_notices()
            self.record_event(
                f"{explorer.handle} claimed the Pinecrest notice for '{claimed.title}'",
                category="world",
            )
            return claimed
        return None

    def _settle_notice_supplies(self, q: Quest, *, by: str) -> None:
        """A finished notice did what it asked for: larder and ore bins fill, a purged dungeon quietens."""
        for obj in q.objectives:
            if obj.kind == "gather_herb":
                self.pantry.restock("herbs", obj.target)
            elif obj.kind == "gather_fish":
                self.pantry.restock("fish", obj.target)
            elif obj.kind == "gather_mine":
                self.market.add_stock("ore", 0.4 * obj.target)
            elif obj.kind == "defeat_monster" and obj.target_biome:
                self.living_dungeons.note_purge(str(obj.target_biome), obj.target, by=by)

    def turn_in_notice(
        self,
        quest_id: str,
        quest_log: QuestLog,
        currency: Currency,
    ) -> tuple[bool, str, Quest | None]:
        """Turn in a completed Notice Board quest from `quest_log` for copper & XP."""
        ok, msg, q = quest_log.turn_in(quest_id, currency=currency)
        if not ok or q is None:
            return False, msg, q
        self._settle_notice_supplies(q, by="You")
        bonus_mult = self.factions.notice_reward_multiplier()
        if bonus_mult > 1.0 and q.reward_copper > 0:
            extra = max(1, int(round(q.reward_copper * (bonus_mult - 1.0))))
            currency.add(extra)
        _, f_line = self.factions.adjust("crownwatch", 4, reason=f"completed '{q.title}'")
        if f_line and self.history is not None:
            self.history.record(f_line, category="world", importance=2)
        self.last_claimed_xp = q.xp_reward
        self.record_event(
            f"You completed {q.giver}'s quest '{q.title}' for {format_copper(q.reward_copper)}",
            origin_biome="valley",
        )
        self.ensure_notices(quest_log)
        return True, msg, q

    def generate_fortress_explorer_notes(self) -> list[tuple[str, str, str]]:
        """Generate 3 dynamic pinned explorer notes inside the Hollow Tree Fortress.

        Each note is `(author, title, body)` synthesized from live world events,
        relational pair tuples, regional pulses, and Dark Forest lore.
        """
        notes: list[tuple[str, str, str]] = []

        # Note 1: Live rumor / recent world event signed by forest_rowan
        if self.world_events:
            ev = self.world_events[-1]
            notes.append((
                "forest_rowan",
                "Trail Watch Dispatch",
                f"Word along the canopy: {ev}. Keep your lanterns shuttered until sunset — the Crownwatch Escorts are watching the East road.",
            ))
        else:
            notes.append((
                "forest_rowan",
                "Trail Watch Dispatch",
                "Royal Tax Wagon is camped on the East forest road with two bay horses. Leave the horses be unless you want steel from the Crownwatch Escorts.",
            ))

        # Note 2: Regional World Pulse condition or Forager's fallback note
        if self.active_pulses:
            p = self.active_pulses[0]
            notes.append((
                "Maren",
                f"Scout Report: {p.biome_name}",
                f"{p.title} — {p.rumor} If you're heading out from the Hollow Tree, pack extra provisions and watch for Brown Bears hunting in pairs.",
            ))
        else:
            notes.append((
                "Sable",
                "Forager's Margin Note",
                "Woodland Foxglove and Sword Ferns are thick along the northern roots. Pay the Forestmen's dusk toll if your purse is heavy — their goodwill goes far.",
            ))

        # Note 3: Rotating explorer tip / secret Greenwood lore
        notes.append((
            "watch_garrick",
            "Torn Greenwood Ledger",
            "Three lantern flashes from the west Hideout mean the road is clear after dusk. Nobody in Crownwatch knows about the chest tucked behind the roots."
            " After dark, hooded folk set up shop in the middle of the floor here. Pay their door fee, ask no names, and mind that whatever you buy is hot.",
        ))
        return notes

    def get_npc_state(self, npc_id: str, default_purse: int = 45) -> NPCMentalState:
        st = self.npc_states.get(npc_id)
        if st is None:
            st = NPCMentalState(npc_id=npc_id, purse_copper=default_purse)
            self.npc_states[npc_id] = st
        return st

    def record_fish_catch(self, handle: str, species_name: str, size_cm: float) -> tuple[bool, float]:
        """Track each angler's personal-best fish length (cm).

        Returns ``(beat_previous_record, previous_best_cm)``. The very first catch
        establishes a baseline (returns ``False, 0.0``); only beating an existing
        record returns ``True``.
        """
        cur = self.fish_records.get(handle)
        prev_cm = float(cur.get("size_cm", 0.0)) if isinstance(cur, dict) else 0.0
        if size_cm > prev_cm:
            self.fish_records[handle] = {
                "species": species_name,
                "size_cm": round(float(size_cm), 1),
            }
            if prev_cm > 0.0 and handle != "You":
                for line in self.careers.note_fish_record(handle, species_name):
                    if self.history is not None:
                        self.history.record(line, category="gathering", importance=1)
            return (prev_cm > 0.0), prev_cm
        return False, prev_cm

    def record_event(self, text: str, category: str = "world", origin_biome: str = "valley") -> None:
        clean = text.strip()
        if not clean:
            return
        if self.world_events and self.world_events[-1] == clean:
            return
        self.world_events.append(clean)
        if len(self.world_events) > MAX_WORLD_EVENTS:
            self.world_events = self.world_events[-MAX_WORLD_EVENTS:]
        self.rumors.post(clean, origin_biome=origin_biome)
        if self.history is not None:
            self.history.record(clean, category=category)

    def sample_rumor(self, rng: random.Random | None = None, biome_id: str | None = None) -> str | None:
        r = rng or self.rng
        if self.rumors.packets:
            pkt = self.rumors.sample_for_biome(biome_id, rng=r)
            if pkt:
                return pkt
        if not self.world_events:
            return None
        # Bias gently toward the 8 most recent events so world gossip feels timely!
        recent_slice = self.world_events[-8:]
        return r.choice(recent_slice)

    def _post_patron_recovery_notice(self, patron_name: str) -> Quest | None:
        """Post an urgent personal Notice Board favor from a patron who busted out at tavern games."""
        self._notice_seq += 1
        qid = f"notice_patron_{self._notice_seq}"
        qty = self.rng.randint(2, 4)
        reward_c = scale_income(self.rng.randint(18, 30))
        q = Quest(
            quest_id=qid,
            template_id=f"notice_patron_{patron_name.lower()}",
            title=f"{patron_name}'s Tab Recovery",
            description=(
                f"{patron_name} lost a rough round at The Pinecrest Inn and needs {qty} wild herbs "
                f"to settle their tab with Bramwell."
            ),
            category="gathering",
            term="short",
            source_type="notice_board",
            source_id=NOTICE_BOARD_SOURCE_ID,
            giver=patron_name,
            turn_in_label=NOTICE_BOARD_TURN_IN_LABEL,
            repeatable=True,
            status="available",
            reward_copper=reward_c,
            xp_reward=35 + qty * 10,
            objectives=[
                QuestObjective(
                    text="Gather wild herbs",
                    current=0,
                    target=qty,
                    kind="gather_herb",
                )
            ],
        )
        if len(self.notices) >= 3:
            oldest = max(self.notices, key=lambda n: self.notice_ages.get(n.quest_id, 0.0))
            self.notices.remove(oldest)
            self.notice_ages.pop(oldest.quest_id, None)
        self.notices.append(q)
        self.notice_ages[qid] = 0.0
        return q

    def _tick_tavern_patron_games(self, dt_game_hours: float) -> list[str]:
        """Simulate off-screen Tavern Darts & Poker Dice matches between Pinecrest patrons + reactions."""
        if dt_game_hours <= 0.0:
            return []
        events: list[str] = []
        # Gentle passive purse mean-reversion from day jobs so regulars never stay permanently broke
        drip = int(round(dt_game_hours * 3.0))
        if drip > 0:
            for pid, _pname in TAVERN_GAMERS:
                st = self.get_npc_state(pid)
                if 15 < st.purse_copper < 65:
                    st.adjust_purse(min(drip, 65 - st.purse_copper))

        self._tavern_game_accum += dt_game_hours
        runs = 0
        while self._tavern_game_accum >= TAVERN_MATCH_INTERVAL_HOURS and runs < 6:
            self._tavern_game_accum -= TAVERN_MATCH_INTERVAL_HOURS
            runs += 1
            roster: list[tuple[str, str]] = list(TAVERN_GAMERS)
            if self.visiting_explorer_handle:
                roster.append((self.visiting_explorer_handle, self.visiting_explorer_handle))
            (id_a, name_a), (id_b, name_b) = self.rng.sample(roster, 2)
            st_a = self.get_npc_state(id_a)
            st_b = self.get_npc_state(id_b)
            # Ensure both have at least a friendly stake to play
            if st_a.purse_copper < 10:
                st_a.adjust_purse(15)
            if st_b.purse_copper < 10:
                st_b.adjust_purse(15)

            game = self.rng.choice(("Poker Dice", "Tavern Darts", "Bestiary Cards"))
            max_stake = min(st_a.purse_copper, st_b.purse_copper)
            fest_mult = self.festivals.tavern_stake_multiplier()
            desired = int(round(self.rng.choice((20, 40, 60)) * fest_mult))
            wager = max(10, min(desired, max_stake))

            # Slight mood and tiredness edge in focus (stronger in Darts than in chance-heavy Poker Dice)
            if game == "Tavern Darts":
                focus = (st_a.mood - st_b.mood) * 0.15 + (st_b.fatigue - st_a.fatigue) * 0.15
                edge_a = 0.5 + max(-0.15, min(0.15, focus))
            else:
                edge_a = 0.5 + max(-0.04, min(0.04, (st_a.mood - st_b.mood) * 0.04))
            if self.rng.random() < edge_a:
                w_id, w_name, w_st = id_a, name_a, st_a
                l_id, l_name, l_st = id_b, name_b, st_b
            else:
                w_id, w_name, w_st = id_b, name_b, st_b
                l_id, l_name, l_st = id_a, name_a, st_a

            w_st.adjust_purse(wager)
            l_st.adjust_purse(-wager)
            w_st.remember(f"won {wager}c off {l_name} at {game}", mood_delta=0.18)
            l_st.remember(f"lost {wager}c to {w_name} at {game}", mood_delta=-0.16)
            self.adjust_relationship(
                w_name, l_name, -0.12 if wager >= 40 else -0.04, note=f"{w_name} took {wager}c off {l_name} at {game}"
            )
            if game == "Bestiary Cards":
                for c_line in self.careers.note_card_win(w_id):  # only named explorers keep a career
                    if self.history is not None:
                        self.history.record(c_line, category="inn", importance=1)
            self._patron_streaks[w_id] = self._patron_streaks.get(w_id, 0) + 1
            self._patron_streaks[l_id] = 0
            streak = self._patron_streaks[w_id]

            # Check TavernRecords (tail-weighted Darts distribution + per-game Poker Dice streaks
            # so records climb organically across seasons instead of saturating in week 1)
            if game == "Tavern Darts":
                # Right-skewed score: typical wins land 72-94; 110+ is rare; 118-120 is a true miracle
                raw_tail = int(round(48.0 * (self.rng.random() ** 2.6)))
                score = min(120, 68 + raw_tail + max(0, int(w_st.mood * 4)))
                if score > self.records.darts_best_score:
                    self.records.darts_best_score = score
                    self.records.darts_holder = w_name
                    events.append(f"{w_name} beat {l_name} and set a new Pinecrest Darts record of {self.records.darts_best_score} points")
            elif game == "Poker Dice":
                dice_key = f"dice:{w_id}"
                dice_lose_key = f"dice:{l_id}"
                self._patron_streaks[dice_key] = self._patron_streaks.get(dice_key, 0) + 1
                self._patron_streaks[dice_lose_key] = 0
                dice_streak = self._patron_streaks[dice_key]
                if dice_streak > self.records.dice_best_streak:
                    self.records.dice_best_streak = min(9, dice_streak)
                    self.records.dice_holder = w_name
                    events.append(f"{w_name} went on a {self.records.dice_best_streak}-win Poker Dice streak at the inn")

            # Reaction 1: Hot streak -> winner buys a round for the house!
            if streak >= 2 and w_st.purse_copper >= 95:
                round_cost = 35
                w_st.adjust_purse(-round_cost)
                self.pantry.ale = max(0.0, self.pantry.ale - 4.0)
                w_st.remember("bought a round for the tavern after a hot streak", mood_delta=0.10)
                for pid, _pname in TAVERN_GAMERS:
                    if pid != w_id:
                        self.get_npc_state(pid).remember(f"had a free mug on {w_name}'s tab", mood_delta=0.12)
                        self.adjust_relationship(w_name, _pname, 0.10, note=f"{w_name} stood {_pname} a drink")
                events.append(f"{w_name} hit a {streak}-win streak at {game} and bought a round for The Pinecrest Inn")

            # Reaction 2: Bust-out -> loser pawns a keepsake or posts a personal Notice Board favor
            if l_st.purse_copper <= 15:
                if self.rng.random() < 0.50:
                    q = self._post_patron_recovery_notice(l_name)
                    if q is not None:
                        l_st.remember("posted a quick favor on the Notice Board to cover losses", mood_delta=-0.05)
                        events.append(f"{l_name} busted out at {game} and pinned a tab-recovery favor to the Notice Board")
                else:
                    l_st.adjust_purse(55)
                    l_st.remember("pawned a keepsake to cover tavern losses", mood_delta=-0.08)
                    self.market.add_stock("charms", 0.6)
                    events.append(f"{l_name} lost heavily to {w_name} at {game} and pawned a keepsake to settle up")

        return events

    def tick_game_hours(
        self,
        dt_game_hours: float,
        inn_stash: Any | None = None,
        *,
        garden: Any | None = None,
        pond: Any | None = None,
    ) -> list[str]:
        """Advance low-frequency world simulation: pantry decay, off-screen events, NPC records."""
        if dt_game_hours <= 0.0:
            return []
        new_events: list[str] = []

        # 1. Inn Pantry consumption
        for alert in self.pantry.tick_hours(dt_game_hours):
            self.record_event(alert)
            new_events.append(alert)

        # 2. Off-screen Tavern Patron Darts / Poker Dice matches & social reactions (every ~4.5 in-game hours)
        for ev in self._tick_tavern_patron_games(dt_game_hours):
            self.record_event(ev, category="inn")
            new_events.append(ev)

        self._cool_relationships(dt_game_hours)
        self.trail_map_hours = max(0.0, self.trail_map_hours - dt_game_hours)
        self.delve_notes_hours = max(0.0, self.delve_notes_hours - dt_game_hours)

        # 4. Advance one NPC's personal project
        self._arc_hours_accum += dt_game_hours
        if self._arc_hours_accum >= MINI_ARC_INTERVAL_HOURS:
            self._arc_hours_accum = 0.0
            if self.mini_arcs:
                arc = self.rng.choice(list(self.mini_arcs.values()))
                completed, ev = arc.advance()
                if completed and ev:
                    self._apply_mini_arc_outcome(arc)
                    self.record_event(ev)
                    new_events.append(ev)

        # 5. Rotate Regional World Pulse every ~10 in-game hours
        self._pulse_hours_accum += dt_game_hours
        if self._pulse_hours_accum >= 10.0:
            self._pulse_hours_accum = 0.0
            self._roll_world_pulses()
            if self.active_pulses:
                ev = f"Regional shift: {self.active_pulses[0].rumor}"
                self.record_event(ev)
                new_events.append(ev)

        # 6. Rotate traveling overworld explorer visiting The Pinecrest Inn every ~6 in-game hours
        self._visitor_hours_accum += dt_game_hours
        if self._visitor_hours_accum >= 6.0:
            self._visitor_hours_accum = 0.0
            ev = self._rotate_visiting_explorer(initial=False)
            if ev:
                self.record_event(ev, category="travel")
                new_events.append(ev)

        # 7a. Weather fronts & Ecology first (so rain soak feeds herb pools, and virtual explorers & market see both).
        cal = getattr(self.history, "calendar", None)
        season = getattr(cal, "season", None)
        self.weather_fronts.tick_hours(dt_game_hours, season=season, ecology=self.ecology)
        for line in self.ecology.tick_hours(dt_game_hours, season=season):
            if self.history is not None:
                self.history.record(line, category="world", importance=2 if line in SEASON_LINES.values() else 0)
                from assets.npcs.vendors import supply_chronicle_line

                vendor_line = supply_chronicle_line(line)
                if vendor_line:
                    self.history.record(vendor_line, category="world")

        # 8a2. Astral Tides & Leylines (nudge collector affix heat; rare conjunctions go to chronicle only).
        for line in self.astral.tick_hours(dt_game_hours, calendar=cal, item_market=self.item_market):
            if self.history is not None:
                self.history.record(line, category="world", importance=2)

        # 8a3. Living Dungeons & Off-Screen Delving (updates saturation/infestation & lost relics in ItemMarket).
        for cat, line in self.living_dungeons.tick_hours(
            dt_game_hours,
            item_market=self.item_market,
            virtual_explorers=self.virtual_explorers,
            ecology=self.ecology,
            guilds=self.guilds,
            busy_handles=self._busy_named_handles(),
            safety_bonus=0.05 if self.delve_notes_hours > 0.0 else 0.0,
        ):
            if self.history is not None:
                self.history.record(line, category=cat)
        for handle, dname in self.living_dungeons.pop_named_clears():
            for c_line in self.careers.note_delve_clear(handle, dname):
                if self.history is not None:
                    self.history.record(c_line, category="world", importance=1)

        # 8b. Age unaccepted Pinecrest Notice Board postings & tick staggered virtual explorers (LOD 2+).
        for q in self.notices:
            self.notice_ages[q.quest_id] = self.notice_ages.get(q.quest_id, 0.0) + dt_game_hours
        ve_res = self.virtual_explorers.tick_hours(
            dt_game_hours,
            market=self.market,
            ecology=self.ecology,
            emergence=self,
            hour_of_day=getattr(cal, "hour", None),
        )
        if self.history is not None and ve_res.history_lines:
            for cat, line in ve_res.history_lines:
                self.history.record(line, category=cat)

        # 8b2. Guild scoring over the same explorers (Moots, lead changes, Realm Leaders): Chronicle only.
        for cat, line in self.guilds.tick_hours(dt_game_hours, calendar=cal):
            if self.history is not None:
                major = " Moot" in line and " won " in line or "edged out" in line
                self.history.record(line, category=cat, importance=3 if major else 0)

        # 8c. Background NPC market (gather -> craft -> trade). Shocks go to the chronicle only: never toasted,
        # never pushed into the 25-event rumor ring (NPCs mention prices in passing via `sample_market_rumor`).
        for cause in self.market.tick_hours(dt_game_hours):
            if self.history is not None:
                self.history.record(f"Trade shock: {cause}", category="economy")
        if self.history is not None:
            self.history.sample_prices(self.market, dt_game_hours)

        # 8d. Item tastes + virtual collector trades (silent; read via the Library's Treasure Ledger).
        self.item_market.tick_hours(dt_game_hours, season=getattr(cal, "season", None))
        for line in self.item_market.auction.pop_chronicle():
            if self.history is not None:
                self.history.record(line, category="economy")

        # 8d2. Bestiary Card market (family supply/demand, crazes, gluts, Holo collector waves — silent).
        for line in self.card_market.tick_hours(dt_game_hours):
            if self.history is not None:
                self.history.record(line, category="economy")

        # 8e. Crafter Work Orders & Shortage Bounties (zero-GPU hourly tick).
        for notice in self.work_orders.tick_hours(dt_game_hours):
            if self.history is not None:
                self.history.record(notice, category="economy")

        # 8f. Pinecrest Inn passive refining stations & garden rain auto-watering (zero-GPU hourly tick).
        now_h = float(getattr(cal, "total_hours", 0.0)) if cal is not None else 0.0
        if garden is not None and hasattr(garden, "apply_rain"):
            v_soak = float(getattr(self.weather_fronts, "rain_soak", {}).get("valley", 0.0))
            garden.apply_rain(now_h, v_soak)
        bloom_boost = bool(garden is not None and hasattr(garden, "has_blooming_crop") and garden.has_blooming_crop(now_h))
        for notice in self.inn_stations.tick_hours(dt_game_hours, inn_stash, bloom_boost=bloom_boost):
            if self.history is not None:
                self.history.record(notice, category="economy")

        # 8g. Mercenary Supply Runs & Regional Trade Caravans (zero-GPU hourly tick).
        for notice in self.caravans.tick_hours(
            dt_game_hours,
            market=self.market,
            ecology=self.ecology,
            weather_fronts=self.weather_fronts,
            living_dungeons=self.living_dungeons,
            frontier_outposts=self.frontier_outposts,
            route_risk_mult=0.80 if self.trail_map_hours > 0.0 else 1.0,
        ):
            if self.history is not None:
                self.history.record(notice, category="economy", importance=2)
        for route in self.caravans.pop_ambushes():
            x, z = AMBUSH_SPOTS[route.biome]  # every route's biome has one (tested)
            self.world_scars.add_scar(
                "caravan_ambush", biome_id=route.biome, x=x, z=z, hours=AMBUSH_SCAR_HOURS, label=route.name
            )

        # 8g2. Greenwood Fence: clock for hot goods, purse refill and a fresh shelf every two days (silent).
        self.black_market.collect_from_world(
            dt_game_hours, caravans=self.caravans, item_market=self.item_market
        )  # real goods: seized cargo, unsold lots, abandoned relics
        for line in self.black_market.tick_hours(dt_game_hours):
            self.record_event(line)  # also forwards to the Chronicle

        # 8h. World events (weekly world boss): Chronicle lines now; chat lines are drained by `main.py`.
        for cat, line in self.world_event_sim.tick_hours(dt_game_hours):
            if self.history is not None:
                self.history.record(line, category=cat, importance=3)
        self.settle_world_events()

        # 8i. Seasonal festivals, daily mail, Far Shore savannah/maritime sim, spatial rumor propagation, & world scars.
        for f_line in self.festivals.tick_hours(dt_game_hours, calendar=cal, market=self.market):
            self.record_event(f_line, category="world", origin_biome="crownwatch")
            new_events.append(f_line)
        self.mailbox.tick_hours(dt_game_hours, calendar=cal, festivals=self.festivals)
        for fs_line in self.far_shore_sim.tick_hours(dt_game_hours, season=season):
            if self.history is not None:
                self.history.record(fs_line, category="travel")
        self.rumors.tick_hours(dt_game_hours)
        self.world_scars.tick_hours(dt_game_hours)
        for cw_line, imp in self.cinder_wards.tick_hours(
            dt_game_hours,
            lunar_phase=self.astral.current().lunar_phase,
            gideon_busy=GIDEON in (self._busy_named_handles() | self.living_dungeons.away_handles()),
        ):
            self.post_cinder_news(cw_line, imp)

        # 8j. Frontier Outposts & Contested Roads (zero-GPU hourly tug-of-war across near-side & Far Shore).
        busy_h = self._busy_named_handles() | self.living_dungeons.away_handles()
        for origin_biome, fo_line, imp in self.frontier_outposts.tick_hours(
            dt_game_hours,
            virtual_explorers=self.virtual_explorers,
            guilds=self.guilds,
            ecology=self.ecology,
            living_dungeons=self.living_dungeons,
            weather_fronts=self.weather_fronts,
            calendar=cal,
            blood_moon_active=bool(getattr(self.blood_moon, "active", False)),
            busy_handles=busy_h,
            market=self.market,
        ):
            self.rumors.post(fo_line, origin_biome=origin_biome)
            if self.history is not None:
                self.history.record(fo_line, category="world", importance=imp)
        self.explorer_cards.tick_hours(dt_game_hours)
        # 8j2. Seasonal Pinecrest Inn Card Tournament & outdoor Bestiary Card meets (silent).
        in_skirmish = {
            h for s in self.frontier_outposts.states.values() if s.skirmish is not None for h in s.skirmish.explorer_handles
        }
        prev_tourney_ver = self.card_tournament.roster_version
        for t_line in self.card_tournament.tick_hours(self, dt_game_hours, calendar=cal, busy=busy_h | in_skirmish):
            self.record_event(t_line, category="inn", origin_biome="alpine")
            new_events.append(t_line)
        if self.card_tournament.roster_version != prev_tourney_ver:
            self.visitor_version += 1
        tourney_busy = self.card_tournament.active_explorer_handles()
        self.card_meets.tick_hours(self, dt_game_hours, busy=busy_h | in_skirmish | tourney_busy)
        # 8k. The player's chartered forts (tolls, wages, desertions, losses) and passive investments: Chronicle only.
        for g_line in self.frontier_outposts.holdings.pop_chronicle():
            if self.history is not None:
                self.history.record(g_line, category="world", importance=1)
        for h_line in self.holdings.tick_hours(
            dt_game_hours,
            frontier_outposts=self.frontier_outposts,
            guilds=self.guilds,
            careers=self.careers,
            market=self.market,
        ):
            if self.history is not None:
                self.history.record(h_line, category="economy", importance=1)
        self._kitchen_accum += dt_game_hours
        if self._kitchen_accum >= 1.0 and (garden is not None or pond is not None):
            self._kitchen_accum = 0.0
            now = float(getattr(cal, "total_hours", 0.0)) if cal is not None else 0.0
            for k_line in self.holdings.settle_kitchen(garden, pond, now, pantry=self.pantry):
                if self.history is not None:
                    self.history.record(k_line, category="inn")

        return new_events

    def _busy_named_handles(self) -> set[str]:
        """Named explorers who can't be sent anywhere else: on a world-boss party or sitting at the inn."""
        sim = self.world_event_sim
        busy = set(sim.party_handles()) if sim.phase in ("recruiting", "mustering", "engaged") else set()
        if self.visiting_explorer_handle:
            busy.add(self.visiting_explorer_handle)
        busy.update(self.card_tournament.active_explorer_handles())
        busy |= self.cinder_wards.away_handles()
        return busy

    def post_cinder_news(self, line: str, importance: int = 0) -> None:
        """News out of Old Cinderstead: passed on as a rumor and written in the Chronicle, never toasted."""
        self.rumors.post(line, origin_biome="cinderstead")
        if self.history is not None:
            self.history.record(line[0].upper() + line[1:] + ".", category="world", importance=importance)

    def settle_world_events(self) -> None:
        """Chronicle finished world-boss fights, scar the battlefield and credit the winning party's careers.

        Runs every hourly tick; `main.py` also calls it when a live fight ends so the credit is in that save.
        """
        sim = self.world_event_sim
        if self.history is not None:
            for cat, line in sim.pop_chronicle():
                self.history.record(line, category=cat, importance=3)
        for res in sim.pop_results():
            spec = res.spec
            self.world_scars.add_scar(
                "world_boss_victory" if res.win else "world_boss_wipe",
                biome_id="badlands" if spec.event_id == "ogre_warlord" else "alpine",
                x=float(spec.boss_pos[0]),
                z=float(spec.boss_pos[1]),
                label=spec.title,
            )
            if not res.win:
                continue
            for c_line in self.careers.note_world_boss_victory(res.party, boss_title=spec.title):
                if self.history is not None:
                    self.history.record(c_line, category="world", importance=2)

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

    def tick_ecology_spawns(
        self, dt_real: float, monsters: list[Any], spawn_fn: Any, avoid: tuple[float, float] | None = None,
    ) -> int:
        """~1 Hz: count newly killed wild monsters, then re-spawn those whose seasonal spawn ticket came due.

        `spawn_fn(ticket) -> Monster | None` builds the monster (terrain height, factory); it is appended to `monsters`
        and the dead husk it replaces is dropped. `avoid` is the player's (x, z): nothing reappears next to them.
        Returns the number of monsters respawned.
        """
        self._eco_sync_accum += dt_real
        if self._eco_sync_accum < 1.0:
            return 0
        self._eco_sync_accum = 0.0
        eco = self.ecology
        eco.sync_kills(monsters)
        n = 0
        for t in eco.pop_ready_spawns(avoid):
            m = spawn_fn(t)
            if m is None:
                continue
            monsters[:] = [x for x in monsters if not (x.removed and x.id.split("~", 1)[0] == t.mid)]
            monsters.append(m)
            n += 1
        return n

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
            if m.alive
            and not m.removed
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
        rain_boost = False
        if hasattr(self, "weather_fronts") and self.weather_fronts is not None:
            rain_boost = any(float(v) >= 0.35 for v in getattr(self.weather_fronts, "rain_soak", {}).values())
        for m in nearby:
            if m.engaged or not hasattr(m, "_wander_wait"):
                continue
            if is_night and m.species_id in ("butterfly", "squirrel"):
                if m._wander_wait < 1.2:
                    m._wander_wait = 2.6
            elif is_night and m.species_id in ("firefly", "glow_moth"):
                if m._wander_wait > 1.0:
                    m._wander_wait = 0.4
            elif rain_boost and m.species_id in ("frog", "firefly"):
                if m._wander_wait > 0.8:
                    m._wander_wait = 0.35
                    nudges += 1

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

        # Curious Taiga Bears (and nocturnal Fen Wisps/Moths) drift toward nearby player campfires!
        if campfires:
            for m in nearby:
                if getattr(m, "engaged", False) or not hasattr(m, "_wander_x"):
                    continue
                if m.species_id == "bear" or (is_night and m.species_id in ("glow_moth", "firefly")):
                    for cx, _cy, cz in campfires:
                        dist = math.hypot(m.x - cx, m.z - cz)
                        if 3.6 < dist <= 16.0:
                            ux = (m.x - cx) / dist
                            uz = (m.z - cz) / dist
                            m._wander_x = cx + ux * 2.8
                            m._wander_z = cz + uz * 2.8
                            m._wander_wait = 0.0
                            nudges += 1
                            break

        # Herd co-location (2 Hz, <=35u): horses & Far Shore ironhorns stay loosely co-located without clumping!
        for herd_sp in ("brown_horse", "ironhorn"):
            herd = [m for m in nearby if m.species_id == herd_sp and not m.engaged]
            if len(herd) >= 2:
                for i, ha in enumerate(herd):
                    for hb in herd[i + 1 :]:
                        dx = hb.x - ha.x
                        dz = hb.z - ha.z
                        dist = math.hypot(dx, dz)
                        if dist > 11.5 and hasattr(ha, "_wander_x"):
                            ux, uz = dx / dist, dz / dist
                            ha._wander_x = hb.x - ux * 6.0
                            ha._wander_z = hb.z - uz * 6.0
                            ha._wander_wait = min(ha._wander_wait, 0.4)
                            nudges += 1
                        elif 0.1 < dist < 3.4 and hasattr(ha, "_wander_x"):
                            ux, uz = dx / dist, dz / dist
                            ha._wander_x = ha.x - ux * 3.8
                            ha._wander_z = ha.z - uz * 3.8
                            ha._wander_wait = min(ha._wander_wait, 0.4)
                            nudges += 1

        return nudges

    def to_dict(self) -> dict[str, Any]:
        return {
            "world_events": list(self.world_events[-MAX_WORLD_EVENTS:]),
            "npc_states": {k: v.to_dict() for k, v in self.npc_states.items()},
            "pantry": self.pantry.to_dict(),
            "records": self.records.to_dict(),
            "fish_records": {k: dict(v) for k, v in self.fish_records.items()},
            "arc_stages": {k: a.stage_idx for k, a in self.mini_arcs.items()},
            "arc_projects": {k: a.project_idx for k, a in self.mini_arcs.items()},
            "active_pulse_ids": [p.pulse_id for p in self.active_pulses],
            "visiting_explorer_handle": self.visiting_explorer_handle,
            "notices": [n.to_dict() for n in self.notices],
            "notice_ages": {str(k): round(max(0.0, float(v)), 2) for k, v in self.notice_ages.items()},
            "notice_seq": int(self._notice_seq),
            "market": self.market.to_dict(),
            "ecology": self.ecology.to_dict(),
            "item_market": self.item_market.to_dict(),
            "card_market": self.card_market.to_dict(),
            "card_meets": self.card_meets.to_dict(),
            "card_tournament": self.card_tournament.to_dict(),
            "explorer_cards": self.explorer_cards.to_dict(),
            "virtual_explorers": self.virtual_explorers.to_dict(),
            "guilds": self.guilds.to_dict(),
            "living_dungeons": self.living_dungeons.to_dict(),
            "astral": self.astral.to_dict(),
            "weather_fronts": self.weather_fronts.to_dict(),
            "work_orders": self.work_orders.to_dict(),
            "inn_stations": self.inn_stations.to_dict(),
            "caravans": self.caravans.to_dict(),
            "black_market": self.black_market.to_dict(),
            "world_event_director": self.world_event_sim.to_dict(),
            "blood_moon": self.blood_moon.to_dict(),
            "factions": self.factions.to_dict(),
            "careers": self.careers.to_dict(),
            "far_shore_sim": self.far_shore_sim.to_dict(),
            "rumors": self.rumors.to_dict(),
            "festivals": self.festivals.to_dict(),
            "daily_forage": self.daily_forage.to_dict(),
            "mailbox": self.mailbox.to_dict(),
            "world_scars": self.world_scars.to_dict(),
            "cinder_wards": self.cinder_wards.to_dict(),
            "frontier_outposts": self.frontier_outposts.to_dict(),
            "holdings": self.holdings.to_dict(),
            "accums": {k: round(float(getattr(self, k)), 3) for k in _SAVED_ACCUMS},
            "patron_streaks": {str(k): int(v) for k, v in self._patron_streaks.items() if int(v) > 0},
            "rel_affinities": {str(k): round(float(v), 3) for k, v in self.rel_affinities.items() if abs(float(v)) >= 0.01},
            "rel_notes": {str(k): dict(v) for k, v in self.rel_notes.items()},
        }

    def load_dict(self, data: Any) -> None:
        """Restore the living world from saved data, keeping defaults for anything missing or malformed."""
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
        raw_fish_rec = data.get("fish_records", {})
        self.fish_records = {}
        if isinstance(raw_fish_rec, dict):
            for k, v in raw_fish_rec.items():
                if isinstance(v, dict):
                    self.fish_records[str(k)] = {
                        "species": str(v.get("species", "")),
                        "size_cm": max(0.0, float(v.get("size_cm", 0.0))),
                    }

        raw_arcs = data.get("arc_stages", {})
        if isinstance(raw_arcs, dict):
            for k, stg in raw_arcs.items():
                if k in self.mini_arcs:
                    self.mini_arcs[k].stage_idx = max(0, min(2, int(stg)))
        raw_projects = data.get("arc_projects", {})
        if isinstance(raw_projects, dict):
            for k, idx in raw_projects.items():
                if k in self.mini_arcs and isinstance(idx, int):
                    self.mini_arcs[k].set_project(idx)

        raw_pulses = data.get("active_pulse_ids")
        if isinstance(raw_pulses, list) and raw_pulses:
            by_id = {p.pulse_id: p for p in WORLD_PULSE_CATALOG}
            restored_p = [by_id[pid] for pid in raw_pulses if pid in by_id]
            if restored_p:
                self.active_pulses = restored_p[:2]

        if "visiting_explorer_handle" in data:
            vh = data.get("visiting_explorer_handle")
            self.visiting_explorer_handle = str(vh) if vh in VISITING_EXPLORER_POOL else None
            self.visitor_version += 1

        self.market.load_dict(data.get("market"))
        self.ecology.load_dict(data.get("ecology"))
        self.item_market.load_dict(data.get("item_market"))
        self.card_market.load_dict(data.get("card_market"))
        self.card_meets.load_dict(data.get("card_meets"))
        self.card_tournament.load_dict(data.get("card_tournament"))
        self.visitor_version += 1
        self.explorer_cards.load_dict(data.get("explorer_cards"))
        self.virtual_explorers.load_dict(data.get("virtual_explorers"))
        self.guilds.bind(self.virtual_explorers)
        self.guilds.load_dict(data.get("guilds"))
        self.living_dungeons.load_dict(data.get("living_dungeons"))
        self.astral.load_dict(data.get("astral"))
        self.weather_fronts.load_dict(data.get("weather_fronts"))
        self.work_orders.load_dict(data.get("work_orders"))
        self.inn_stations.load_dict(data.get("inn_stations"))
        self.caravans.load_dict(data.get("caravans"))
        self.black_market.load_dict(data.get("black_market"))
        self.world_event_sim.load_dict(data.get("world_event_director"))
        self.blood_moon.load_dict(data.get("blood_moon"))
        self.factions.load_dict(data.get("factions"))
        self.careers.load_dict(data.get("careers"))
        self.far_shore_sim.load_dict(data.get("far_shore_sim"))
        self.rumors.load_dict(data.get("rumors"))
        self.festivals.load_dict(data.get("festivals"))
        self.daily_forage.load_dict(data.get("daily_forage"))
        self.mailbox.load_dict(data.get("mailbox"))
        self.world_scars.load_dict(data.get("world_scars"))
        self.cinder_wards.load_dict(data.get("cinder_wards"))
        self.frontier_outposts.load_dict(data.get("frontier_outposts"))
        self.holdings.load_dict(data.get("holdings"))
        set_active_guilds(self.guilds)
        raw_accums = data.get("accums")
        if isinstance(raw_accums, dict):
            for k in _SAVED_ACCUMS:
                v = raw_accums.get(k)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    setattr(self, k, max(0.0, float(v)))
        raw_streaks = data.get("patron_streaks")
        self._patron_streaks = {}
        if isinstance(raw_streaks, dict):
            for k, v in raw_streaks.items():
                try:
                    iv = int(v)
                    if iv > 0:
                        self._patron_streaks[str(k)] = iv
                except (TypeError, ValueError):
                    pass

        raw_aff = data.get("rel_affinities")
        self.rel_affinities = {}
        if isinstance(raw_aff, dict):
            for k, v in raw_aff.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    self.rel_affinities[str(k)] = max(-1.0, min(1.0, float(v)))

        raw_notes = data.get("rel_notes")
        self.rel_notes = {}
        if isinstance(raw_notes, dict):
            for k, v in raw_notes.items():
                if isinstance(v, dict):
                    self.rel_notes[str(k)] = {s: str(v[s]) for s in ("neg", "pos") if v.get(s)}

        raw_seq = data.get("notice_seq")
        if isinstance(raw_seq, (int, float)) and not isinstance(raw_seq, bool):
            self._notice_seq = max(self._notice_seq, int(raw_seq))
        raw_notices = data.get("notices")
        if isinstance(raw_notices, list):
            self.notices = [Quest.from_dict(n) for n in raw_notices if isinstance(n, dict)]
            for nq in self.notices:
                for tok in str(nq.quest_id).split("_"):
                    if tok.isdigit():
                        self._notice_seq = max(self._notice_seq, int(tok))
        raw_ages = data.get("notice_ages")
        self.notice_ages = {}
        if isinstance(raw_ages, dict):
            for qid, age in raw_ages.items():
                if isinstance(age, (int, float)) and not isinstance(age, bool):
                    self.notice_ages[str(qid)] = max(0.0, float(age))
        self.ensure_notices()
