"""Player-owned frontier forts: Warden's Charters, fort treasuries, garrison troops and road tolls.

Builds the latent-RTS layer on top of `core/frontier_outposts.py`:

- **Warden's Charter.** A friendly fort the player has personally supported (`OutpostState.player_contrib`
  >= `CHARTER_MIN_CONTRIB`, from bolstering, reclaiming and defending it) can be chartered for a one-time
  fee that scales with tier. The number of charters is capped at `MAX_CHARTERS` (3), or `MAX_CHARTERS_MARSHAL`
  (6, all forts) with a Marshal's Commission (`charter_cap`). The sponsor guild keeps its banners; the player
  is the patron.
- **Fort treasury.** Each chartered fort keeps its own coffer. Road tolls (tier, prosperity and the realm
  frontline drive them; a Tier 4+ forge adds output) flow in every in-game hour. Troop hire fees and the
  weekly wage bill are paid *from the treasury*, never from the player's purse. The player deposits coin
  and withdraws any surplus above one week of wages.
- **Garrison troops.** `TROOP_SPECS` unlock by tier and fill the barracks (`BARRACKS_CAPACITY`). Troops push
  fort control each hour, raise defence odds in off-screen skirmishes, escort caravans (Outriders), sabotage
  adjacent raider strongholds (Sappers) and fight in live 3D skirmishes (see `main._update_frontier_outposts`).
- **Upkeep and loss.** Every `WAGE_PERIOD_HOURS` the bill is paid; when the treasury is short, the most
  expensive troops desert until it is affordable (no debt, no back pay). If the fort falls (or is otherwise
  no longer friendly) the charter is void: treasury and troops are lost, nothing is refunded.
- **Workers.** `WORKER_SPECS` (woodcutters, miners, herbalists) are civilians with their own quarters
  (`WORKER_CAPACITY`), hired and paid from the same treasury; each extra worker costs more to hire. They gather goods
  into `FortHolding.stores`, and every `WORKER_LOAD_QTY` goods become one supply load of building work
  (`work_hour`, applied by `FrontierOutpostsSim._step_one_hour`). They never fight and are the first to leave when
  wages run short.
- **Works.** The crew also raises buildings from its goods (`FortHolding.queue` -> `works`; catalogue and effects in
  `core/fort_works.py`). `split` is the share of goods that goes to works; the rest feeds the next fort tier, or a
  supply wagon when `line` is set (`core/supply_wagons.py`). With an empty queue the `foreman` picks. When the fort
  falls its works burn, but `FortHoldings.ruins` remembers them: a new charter rebuilds them at half cost.
- **Regiment strength.** Each hire is a regiment of `FULL_STRENGTH`. War Table raids (`core/war_table.py`) leave
  survivors under strength (`FortHolding.wounds`); weakened regiments push and defend less, and refit one point
  every `REFIT_PERIOD_HOURS` for `refit_cost` each. Refits only spend treasury surplus above one week of wages.
  A retreat order moves survivors to the player's other forts (`evacuate`); the treasury is still lost.

Pure logic (no Ursina). Chronicle lines go through `pop_chronicle()` and the owner events through
`pop_events()`: `main.py` toasts `raid`, `lost` and `deserted` like Auction House results, and puts the rest (`built`,
`wagon`, `scout`) in the chat log. All rolls use
`zlib.crc32`. Persisted inside the `"frontier_outposts"` save key under `"gar"`.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Any

from core.fort_works import (
    ARCHER_TOWER_DEFENSE,
    ARCHER_TOWER_LOSS_MULT,
    ARCHER_TOWER_PUSH,
    ARCHER_TOWER_RELIEF,
    ARCHER_TOWER_RISK_MULT,
    BALLISTA_BASTION_DEFENSE,
    BALLISTA_BASTION_LOSS_MULT,
    BALLISTA_BASTION_PUSH,
    BALLISTA_BASTION_RELIEF,
    BALLISTA_BASTION_RISK_MULT,
    BALLISTA_BASTION_TOLL_BONUS,
    BARTER_RATE,
    COTTAGE_WORKERS,
    DEFAULT_SPLIT,
    DRILL_PERIOD_HOURS,
    FOREMAN_WAIT_HOURS,
    GREAT_SPECS,
    INFIRMARY_LOSS_MULT,
    MARKET_TOLL_BONUS,
    MAST_DEFENSE,
    PHASES,
    PLOT_LOCALS,
    ROAD_TOLL_BONUS,
    SPLIT_STEPS,
    STOREHOUSE_CAP,
    WORK_BY_ID,
    WORK_SPECS,
    WORKSHOP_GATHER_BONUS,
    PlotView,
    phase_for,
    plots_for_tier,
    work_cost,
    work_name,
)
from core.supply_wagons import TOWN_STOPS

WAGE_PERIOD_HOURS: float = 168.0            # one in-game week
CHARTER_MIN_CONTRIB: float = 40.0           # personal support needed before a Quartermaster offers a charter
CHARTER_FEES: tuple[int, ...] = (1500, 2500, 3500, 5000, 6500)   # by fort tier 1..5
MAX_CHARTERS: int = 3
MAX_CHARTERS_MARSHAL: int = 6               # with a Marshal's Commission (Grand Siege victory / T5 mastery)
BARRACKS_CAPACITY: tuple[int, ...] = (2, 4, 6, 9, 12)            # troops housed at tier 1..5
BASE_TOLL_PER_HOUR: tuple[float, ...] = (0.6, 1.2, 2.0, 3.2, 5.2)
FORGE_OUTPUT_PER_HOUR: dict[int, float] = {4: 1.4, 5: 2.8}
FOUNDRY_EXTRA_OUTPUT: float = 3.0           # extra hourly forge output for a Siege Foundry T5 specialization
FOUNDRY_REFIT_MULT: float = 0.65            # Siege Foundry cuts refit costs by 35%
RELAY_TOLL_BONUS: float = 0.18              # Signal & Relay Keep: +18% tolls on self & adjacent forts
RELAY_ESCORT_BONUS: float = 0.12            # Signal & Relay Keep: -12% caravan ambush risk on linked routes
CORRIDOR_TOLL_STEP: float = 0.12            # +12% tolls per linked T5 corridor neighbor (capped at +36%)
CORRIDOR_TOLL_CAP: float = 0.36
SPECIALIZATION_FEE: int = 3000              # one-time treasury fee to dedicate a T5 Citadel wing
VET_VETERAN_WINS: int = 1
VET_ELITE_WINS: int = 3
MAX_VET_WINS: int = 3
FRONTLINE_TOLL_MULT: dict[str, float] = {
    "realm_secured": 1.20,
    "explorer_advantage": 1.10,
    "stalemate": 1.00,
    "raider_ascendancy": 0.85,
    "frontier_crisis": 0.70,
}
OUTRIDER_TOLL_BONUS: float = 0.08           # +8% tolls per Outrider (max 4 count)
OUTRIDER_ESCORT_STEP: float = 0.05          # -5% caravan ambush risk per Outrider on linked routes
OUTRIDER_ESCORT_FLOOR: float = 0.50         # combined floor for Outriders + tower/ranged suppression
RANGED_TROOP_IDS: tuple[str, ...] = ("ballista", "crossbowman")
RANGED_ESCORT_STEP: float = 0.03            # -3% road ambush risk per ranged garrison regiment (max 4)
RANGED_ESCORT_MAX: int = 4
MAX_TOWER_LEVEL: int = 3
TOWER_LEVEL_DEFENSE: tuple[float, ...] = (0.0, 0.04, 0.08, 0.12)
TOWER_LEVEL_AMBUSH_DROP: tuple[float, ...] = (0.0, 0.08, 0.15, 0.22)
TOWER_LEVEL_RELIEF: tuple[float, ...] = (0.0, 0.45, 0.90, 1.35)
TOWER_LEVEL_PUSH: tuple[float, ...] = (0.0, 0.03, 0.06, 0.09)
TOWER_LEVEL_TOLL_BONUS: tuple[float, ...] = (0.0, 0.04, 0.08, 0.12)
TOWER_LEVEL_LOSS_MULT: tuple[float, ...] = (1.0, 0.94, 0.88, 0.82)
TOWER_LEVEL_RAID_MULT: tuple[float, ...] = (1.0, 0.98, 0.96, 0.94)
MAX_RAID_RELIEF: float = 5.5
MAX_PUSH_PER_HOUR: float = 0.45
MAX_DEFENSE_BONUS: float = 0.25
MAX_DEFENSE_BY_TIER: tuple[float, ...] = (0.25, 0.25, 0.25, 0.35, 0.45)  # higher tiers let full garrisons actually matter
CAPTAIN_BONUS: float = 0.25                 # Knight-Captain: +25% to every troop effect
MAX_TREASURY: int = 250_000
SAPPER_PERIOD_HOURS: float = 24.0
LIVE_TROOP_SLOTS: int = 4                   # most troops that ride out to a live 3D skirmish
FULL_STRENGTH: int = 10                     # a regiment at full strength (same scale as the War Table)
REFIT_PERIOD_HOURS: float = 4.0             # each weakened regiment regains 1 strength per period
REFIT_COST_SHARE: float = 0.10              # refilling a whole regiment costs this share of its hire fee
REFIT_WAGE_RESERVE_SHARE: float = 0.50      # refits may draw down to half a week of wages before stalling
MEDIC_REFIT_MULT: float = 0.5               # a Field Medic halves refit costs
WORKER_REFIT_COST_MULT: float = 0.80        # an active work crew cuts refit copper cost by 20%
WORKER_REFIT_SPEED_STEP: float = 0.10       # +10% refit speed per hired worker (capped at +40%)
WORKER_REFIT_SPEED_CAP: float = 0.40
RESERVE_TOPUP_STRENGTH: int = 3             # unfielded reserve regiments bolster wounded peers after battle
CADRE_STRENGTH: int = 2                     # a destroyed regiment that regroups comes back this strong
DESTROYED_LOSS_CHANCE: float = 0.15         # ...unless it is lost for good
DESTROYED_LOSS_CHANCE_MEDIC: float = 0.06

WORKER_CAPACITY: tuple[int, ...] = (2, 3, 4, 5, 6)                # workers housed at tier 1..5 (beside the barracks)
WORKER_HOURS_PER_GOOD: float = 20.0         # one worker brings in one good per this many in-game hours
WORKER_RICH_BONUS: float = 0.25             # +25% gathering when the good is plentiful in the fort's biome
WORKER_HIRE_STEP: float = 0.25              # each worker already on the crew adds this share to the next hire fee
WORKER_LOAD_QTY: int = 6                    # goods per supply load
WORKER_LOAD_BUILD_HOURS: float = 48.0       # building progress per load (the same as a player's delivery)
WORKER_LOAD_CONTROL: float = 4.0            # far less than a player's delivery, which also rallies the realm
WORKER_LOAD_RELIEF: float = 3.0             # raid pressure removed per load
WORKER_STORE_CAP: int = 24                  # goods kept while the fort has no use for them

PLAYER_CONTRIB_BOLSTER: float = 22.0
PLAYER_CONTRIB_RECLAIM: float = 30.0
PLAYER_CONTRIB_DEFEND: float = 18.0


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _roll(text: str) -> float:
    return (_crc(text) % 10000) / 10000.0


def vet_rank(wins: int) -> int:
    """Map battle wins to regiment veterancy rank: `0` Regular, `1` Veteran, `2` Elite."""
    w = max(0, int(wins))
    if w >= VET_ELITE_WINS:
        return 2
    if w >= VET_VETERAN_WINS:
        return 1
    return 0


def vet_label(rank: int) -> str:
    return {1: "Veteran", 2: "Elite"}.get(int(rank), "Regular")


@dataclass(frozen=True)
class CitadelSpec:
    """One T5 Citadel specialization wing (funded from the fort treasury, lost if the fort falls)."""

    spec_id: str
    name: str
    guild_id: str
    fee_copper: int
    blurb: str


CITADEL_SPECS: tuple[CitadelSpec, ...] = (
    CitadelSpec(
        "foundry", "Siege Foundry", "ironvein", SPECIALIZATION_FEE,
        "+3c/h forge output, -35% refits, and a War Table Mortar Volley.",
    ),
    CitadelSpec(
        "relay", "Signal & Relay Keep", "wayfarers", SPECIALIZATION_FEE,
        "+18% tolls here & next door; -12% caravan ambush risk on linked roads.",
    ),
    CitadelSpec(
        "staging", "Delver's Staging Keep", "deepdelvers", SPECIALIZATION_FEE,
        "Suppresses nearby dungeon infestation and boosts delve crew survival.",
    ),
    CitadelSpec(
        "apothecary", "Apothecary Bastion", "greenhand", SPECIALIZATION_FEE,
        "Halves refit time here & at adjacent forts; +1 Field Medic heal in battle.",
    ),
)
CITADEL_SPEC_BY_ID: dict[str, CitadelSpec] = {c.spec_id: c for c in CITADEL_SPECS}


@dataclass(frozen=True)
class TowerUpgradeSpec:
    """One treasury-funded fort tower fortification upgrade tier (`FortHolding.tower_level`)."""

    level: int
    upgrade_id: str
    name: str
    min_tier: int
    fee_copper: int
    blurb: str
    icon_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]


TOWER_UPGRADES: tuple[TowerUpgradeSpec, ...] = (
    TowerUpgradeSpec(
        1, "tower_lv1", "Reinforced Watchtowers", 2, 450,
        "+4% def, -8% ambushes, +4% tolls, faster fire",
        (146, 112, 72), (236, 204, 118),
    ),
    TowerUpgradeSpec(
        2, "tower_lv2", "Stone Arrow-Slit Towers", 3, 900,
        "+8% def, -15% ambushes, +1 range, scouts foes",
        (124, 130, 140), (232, 206, 124),
    ),
    TowerUpgradeSpec(
        3, "tower_lv3", "Iron-Shod Ballista Turrets", 4, 1600,
        "+12% def, -22% ambushes, 2 dmg + nerve shock",
        (92, 98, 112), (218, 224, 236),
    ),
)
TOWER_UPGRADE_BY_LEVEL: dict[int, TowerUpgradeSpec] = {t.level: t for t in TOWER_UPGRADES}
TOWER_UPGRADE_BY_ID: dict[str, TowerUpgradeSpec] = {t.upgrade_id: t for t in TOWER_UPGRADES}


@dataclass(frozen=True)
class TroopSpec:
    """One hireable garrison unit type."""

    unit_id: str
    name: str
    plural: str
    min_tier: int
    hire_copper: int
    wage_copper: int
    role: str                     # live skirmish role: fighter | ranger | rogue | caster
    max_count: int                # 0 = limited only by barracks capacity
    push: float                   # hourly control push per troop
    defense: float                # off-screen skirmish odds bonus per troop
    power: float                  # live skirmish HP / damage multiplier
    blurb: str
    icon_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]
    loadout: tuple[tuple[str, str], ...]   # (slot, ITEM_CATALOG id) worn in live skirmishes


TROOP_SPECS: tuple[TroopSpec, ...] = (
    TroopSpec(
        "militia", "Militia Picket", "Militia Pickets", 1, 120, 25, "fighter", 0, 0.035, 0.010, 0.80,
        "Cheap palisade guards. Small control push.",
        (176, 128, 82), (226, 206, 150),
        (("head", "iron_cervelliere"), ("chest", "iron_ring_byrnie"), ("legs", "iron_mail_chausses"),
         ("weapon", "arming_sword"), ("offhand", "umbo_linden_round_shield")),
    ),
    TroopSpec(
        "crossbowman", "Crossbowman", "Crossbowmen", 2, 220, 45, "ranger", 0, 0.040, 0.022, 0.90,
        "Watchtower marksmen. Better defence odds.",
        (92, 132, 84), (214, 196, 128),
        (("head", "rangers_leather_cowl"), ("chest", "suede_scout_jerkin"), ("legs", "scouts_leather_leggings"),
         ("weapon", "crossbow")),
    ),
    TroopSpec(
        "outrider", "Road Outrider", "Road Outriders", 3, 350, 70, "rogue", 4, 0.045, 0.014, 1.00,
        "Escort caravans: safer roads, higher tolls.",
        (120, 88, 150), (236, 208, 120),
        (("head", "soft_leather_coif"), ("chest", "studded_leather_jerkin"), ("legs", "studded_leather_leggings"),
         ("weapon", "rapier")),
    ),
    TroopSpec(
        "medic", "Field Medic", "Field Medics", 3, 400, 80, "caster", 1, 0.020, 0.012, 0.90,
        "Heals in battle; fewer troops are lost.",
        (226, 232, 222), (76, 178, 96),
        (("head", "woolen_chaperon"), ("chest", "acolytes_woolen_robe"), ("weapon", "rowan_ward_staff")),
    ),
    TroopSpec(
        "shieldwall", "Shieldwall Guard", "Shieldwall Guards", 4, 500, 100, "fighter", 0, 0.050, 0.035, 1.25,
        "Heavy line. Big defence odds.",
        (118, 128, 146), (210, 180, 92),
        (("head", "iron_spangenhelm"), ("chest", "iron_scale_hauberk"), ("legs", "iron_mail_chausses"),
         ("weapon", "arming_sword"), ("offhand", "heraldic_azure_heater")),
    ),
    TroopSpec(
        "sapper", "Sapper", "Sappers", 4, 600, 120, "fighter", 2, 0.030, 0.012, 1.00,
        "Daily chance to sabotage a neighbouring raider stronghold.",
        (138, 96, 60), (240, 150, 62),
        (("head", "riveted_nasal_helm"), ("chest", "coat_of_plates"), ("legs", "padded_steel_cuisses"),
         ("weapon", "tundra_gothic_axe")),
    ),
    TroopSpec(
        "ballista", "Ballista Crew", "Ballista Crews", 5, 900, 160, "ranger", 2, 0.060, 0.040, 1.45,
        "Siege bolts. Heavy ranged damage.",
        (104, 76, 50), (196, 204, 214),
        (("head", "cuir_bouilli_cap"), ("chest", "heavy_buff_coat"), ("legs", "heavy_buff_breeches"),
         ("weapon", "crossbow")),
    ),
    TroopSpec(
        "captain", "Knight-Captain", "Knight-Captains", 5, 2000, 300, "fighter", 1, 0.080, 0.050, 1.80,
        "Commander: +25% to every troop's effect.",
        (52, 82, 156), (246, 214, 96),
        (("head", "gilded_oath_bascinet"), ("chest", "sigil_linked_hauberk"), ("legs", "ward_etched_tasset_cuisses"),
         ("weapon", "wardwrights_arming_sword"), ("offhand", "heraldic_azure_heater")),
    ),
)
TROOP_BY_ID: dict[str, TroopSpec] = {t.unit_id: t for t in TROOP_SPECS}
# Order in which troops ride out to a live skirmish (front line first).
LIVE_PRIORITY: tuple[str, ...] = ("captain", "shieldwall", "militia", "crossbowman", "ballista", "outrider", "medic", "sapper")


@dataclass(frozen=True)
class WorkerSpec:
    """One hireable civilian worker type."""

    unit_id: str
    name: str
    plural: str
    good: str                     # "wood" | "ore" | "herbs" (same goods the player can deliver)
    min_tier: int
    hire_copper: int              # base fee, see `worker_hire_cost`
    wage_copper: int
    icon_rgb: tuple[int, int, int]
    accent_rgb: tuple[int, int, int]


WORKER_SPECS: tuple[WorkerSpec, ...] = (
    WorkerSpec("woodcutter", "Woodcutter", "Woodcutters", "wood", 1, 150, 30, (108, 142, 78), (170, 118, 66)),
    WorkerSpec("miner", "Miner", "Miners", "ore", 1, 180, 35, (122, 128, 146), (222, 150, 84)),
    WorkerSpec("herbalist", "Herbalist", "Herbalists", "herbs", 2, 180, 35, (84, 150, 104), (222, 206, 120)),
)
WORKER_BY_ID: dict[str, WorkerSpec] = {w.unit_id: w for w in WORKER_SPECS}
WORKER_GOODS: tuple[str, ...] = tuple(w.good for w in WORKER_SPECS)
_RICH_GOOD: dict[str, str] = {
    "badlands": "ore", "mesa": "ore", "dwarven": "ore", "caldera": "ore", "dark_forest": "wood", "taiga": "wood",
}

_TROOP_NAMES: tuple[str, ...] = (
    "Bren", "Hale", "Ivo", "Marek", "Tamsin", "Oda", "Corwin", "Ysolde", "Pell", "Garra", "Rook", "Edda",
    "Fenn", "Lisbet", "Holt", "Wynn", "Dace", "Maud", "Tobin", "Sabra",
)


def charter_fee(tier: int) -> int:
    return CHARTER_FEES[max(1, min(5, int(tier))) - 1]


def charter_cap(*, marshal_commission: bool = False) -> int:
    """Charters the player may hold: `MAX_CHARTERS` (3), or `MAX_CHARTERS_MARSHAL` (6) with a Marshal's Commission."""
    return MAX_CHARTERS_MARSHAL if marshal_commission else MAX_CHARTERS


def barracks_capacity(tier: int) -> int:
    return BARRACKS_CAPACITY[max(1, min(5, int(tier))) - 1]


def worker_capacity(tier: int) -> int:
    return WORKER_CAPACITY[max(1, min(5, int(tier))) - 1]


def rich_good(biome: str) -> str:
    """The good that workers gather faster around a fort in `biome` (herbs unless it is ore or timber country)."""
    return _RICH_GOOD.get(biome, "herbs")


def refit_cost(unit_id: str, medic: bool = False, *, foundry: bool = False, workers: bool = False) -> int:
    """Copper to restore one strength to a `unit_id` regiment."""
    raw = TROOP_BY_ID[unit_id].hire_copper * REFIT_COST_SHARE / FULL_STRENGTH
    mult = (
        (MEDIC_REFIT_MULT if medic else 1.0)
        * (FOUNDRY_REFIT_MULT if foundry else 1.0)
        * (WORKER_REFIT_COST_MULT if workers else 1.0)
    )
    return max(1, int(raw * mult + 0.5))


def troop_display_name(site_id: str, unit_id: str, idx: int) -> str:
    """Stable personal name for the `idx`-th troop of `unit_id` at `site_id` (live nameplates)."""
    spec = TROOP_BY_ID.get(unit_id)
    title = spec.name if spec is not None else "Trooper"
    pick = _TROOP_NAMES[_crc(f"troop|{site_id}|{unit_id}|{idx}") % len(_TROOP_NAMES)]
    return f"{title} {pick}"


def toll_per_hour(tier: int, prosperity: float, frontline_tier: str, outriders: int = 0, *,
                  corridor_bonus: float = 0.0, relay_bonus: bool = False, foundry: bool = False,
                  toll_mult: float = 1.0, works_bonus: float = 0.0) -> float:
    """Hourly road tolls + forge output (copper) a chartered fort earns at this tier and state."""
    t = max(1, min(5, int(tier)))
    pros = max(0.0, min(100.0, float(prosperity)))
    base = BASE_TOLL_PER_HOUR[t - 1] * (0.5 + pros / 100.0) * FRONTLINE_TOLL_MULT.get(frontline_tier, 1.0)
    base *= 1.0 + OUTRIDER_TOLL_BONUS * max(0, min(4, int(outriders)))
    base *= 1.0 + min(CORRIDOR_TOLL_CAP, max(0.0, float(corridor_bonus))) + (RELAY_TOLL_BONUS if relay_bonus else 0.0)
    base *= max(0.5, float(toll_mult)) * (1.0 + max(0.0, float(works_bonus)))
    forge = FORGE_OUTPUT_PER_HOUR.get(t, 0.0) + (FOUNDRY_EXTRA_OUTPUT if foundry and t >= 5 else 0.0)
    return base + forge


@dataclass
class FortHolding:
    """One chartered fort: its treasury, garrison and payday clock."""

    site_id: str
    serial: int                              # `OutpostState.occupation_serial` when chartered
    treasury: int = 0
    troops: dict[str, int] = field(default_factory=dict)
    wage_hours_left: float = WAGE_PERIOD_HOURS
    toll_accum: float = 0.0
    lifetime_tolls: int = 0
    lifetime_wages: int = 0
    sapper_hours: float = 0.0
    log: list[str] = field(default_factory=list)
    wounds: dict[str, list[int]] = field(default_factory=dict)   # unit_id -> strengths of its weakened regiments
    refit_hours: float = 0.0
    veterancy: dict[str, list[int]] = field(default_factory=dict)  # unit_id -> battle wins of veteran regiments (0..3)
    specialization: str = ""                 # T5 Citadel wing id ("foundry"|"relay"|"staging"|"apothecary"|"")
    workers: dict[str, int] = field(default_factory=dict)          # civilians, never part of `troops`
    stores: dict[str, float] = field(default_factory=dict)         # good -> amount gathered, not yet used
    works: list[str] = field(default_factory=list)                 # finished buildings (`core.fort_works`)
    queue: list[str] = field(default_factory=list)                 # to build, first one under way
    work_goods: dict[str, dict[str, float]] = field(default_factory=dict)   # work_id -> goods on its building site
    plot_of: dict[str, int] = field(default_factory=dict)          # work_id -> plot index (built or queued)
    salvage: list[str] = field(default_factory=list)               # burned with the old fort: half price to rebuild
    split: int = DEFAULT_SPLIT               # % of the crew's goods for works
    foreman: bool = True                     # picks the next building when the queue stays empty
    idle_hours: float = 0.0
    drill_hours: float = 0.0
    line: str = ""                           # supply line: a fort's site_id, `supply_wagons.MARKET_ID` or ""
    tower_level: int = 0                     # 0..MAX_TOWER_LEVEL treasury-funded tower fortification tier

    def count(self, unit_id: str) -> int:
        return max(0, int(self.troops.get(unit_id, 0)))

    @property
    def total_troops(self) -> int:
        return sum(self.count(u) for u in self.troops)

    @property
    def ranged_count(self) -> int:
        return sum(self.count(u) for u in RANGED_TROOP_IDS)

    # --- workers ---
    def worker_count(self, unit_id: str) -> int:
        return max(0, int(self.workers.get(unit_id, 0)))

    @property
    def total_workers(self) -> int:
        return sum(self.worker_count(u) for u in self.workers)

    def worker_hire_cost(self, unit_id: str) -> int:
        """Hire fee for the next `unit_id`: rises with every worker already here."""
        return int(round(WORKER_BY_ID[unit_id].hire_copper * (1.0 + WORKER_HIRE_STEP * self.total_workers)))

    def goods_per_hour(self, biome: str) -> dict[str, float]:
        """Hourly amount of each good the crew brings in around a fort in `biome`."""
        rich = rich_good(biome)
        works = 1.0 + (WORKSHOP_GATHER_BONUS if "workshop" in self.works else 0.0)
        return {
            WORKER_BY_ID[u].good: self.worker_count(u) / WORKER_HOURS_PER_GOOD
            * (1.0 + (WORKER_RICH_BONUS if WORKER_BY_ID[u].good == rich else 0.0)) * works
            for u in self.workers if self.worker_count(u) > 0
        }

    def worker_build_rate(self, biome: str) -> float:
        """Average extra `build_hours` per hour from the crew."""
        return sum(self.goods_per_hour(biome).values()) * WORKER_LOAD_BUILD_HOURS / WORKER_LOAD_QTY

    def remove_worker(self, unit_id: str) -> bool:
        n = self.worker_count(unit_id)
        if n <= 0:
            return False
        if n == 1:
            del self.workers[unit_id]
        else:
            self.workers[unit_id] = n - 1
        return True

    # --- works (`core/fort_works.py`) ---
    @property
    def store_cap(self) -> int:
        return STOREHOUSE_CAP if "storehouse" in self.works else WORKER_STORE_CAP

    @property
    def toll_bonus(self) -> float:
        bonus = MARKET_TOLL_BONUS if "market" in self.works else 0.0
        bonus += TOWER_LEVEL_TOLL_BONUS[max(0, min(MAX_TOWER_LEVEL, int(self.tower_level)))]
        if "ballista_bastion" in self.works:
            bonus += BALLISTA_BASTION_TOLL_BONUS
        return bonus

    def worker_room(self, tier: int) -> int:
        """Workers this fort can house."""
        return worker_capacity(tier) + (COTTAGE_WORKERS if "cottages" in self.works else 0)

    @property
    def project(self) -> str:
        """The building under way ("" when the queue is empty)."""
        return self.queue[0] if self.queue else ""

    @property
    def great_work(self) -> str:
        """The Great Work built or queued here, if any."""
        return next((w for w in self.works + self.queue if WORK_BY_ID[w].great), "")

    def plots_used(self) -> int:
        return sum(not WORK_BY_ID[w].great for w in self.works + self.queue)

    def cost_of(self, work_id: str) -> dict[str, float]:
        return work_cost(work_id, work_id in self.salvage)

    def missing_goods(self, work_id: str) -> dict[str, float]:
        """Goods the `work_id` building site still needs."""
        have = self.work_goods.get(work_id, {})
        left = {g: n - have.get(g, 0.0) for g, n in self.cost_of(work_id).items()}
        return {g: n for g, n in left.items() if n > 1e-6}

    def work_progress(self, work_id: str) -> float:
        total = sum(self.cost_of(work_id).values())
        return 1.0 if work_id in self.works else 1.0 - sum(self.missing_goods(work_id).values()) / total

    def deliver(self, good: str, amount: float) -> float:
        """Put goods on the current building site. Returns what it had no use for."""
        need = self.missing_goods(self.project).get(good, 0.0) if self.project else 0.0
        used = min(need, amount)
        if used > 0.0:
            site = self.work_goods.setdefault(self.project, {})
            site[good] = site.get(good, 0.0) + used
        return amount - used

    def barter(self, amount: float, wanted: list[str]) -> float:
        """Trade `amount` of surplus goods for `wanted` ones at `BARTER_RATE`. Returns the surplus left over."""
        for good in wanted:
            if amount <= 1e-9:
                return 0.0
            amount = self.deliver(good, amount * BARTER_RATE) / BARTER_RATE
        return amount

    def store(self, good: str, amount: float) -> float:
        """Put goods in the stores. Returns what did not fit."""
        kept = min(amount, max(0.0, self.store_cap - sum(self.stores.values())))
        if kept > 0.0:
            self.stores[good] = self.stores.get(good, 0.0) + kept
        return amount - kept

    def plots(self) -> tuple[PlotView, ...]:
        """What stands on each plot, for the 3D model and its colliders."""
        out = [(self.plot_of.get(w, -1), w, PHASES) for w in self.works]
        out += [(self.plot_of.get(w, -1), w, phase_for(self.work_progress(w))) for w in self.queue]
        return tuple(sorted(out))

    def assign_plots(self) -> None:
        """Give every building without a plot the first free one and forget plots of buildings that are gone."""
        ids = [w for w in self.works + self.queue if not WORK_BY_ID[w].great]
        taken: dict[str, int] = {}
        for w in ids:
            idx = self.plot_of.get(w, -1)
            if 0 <= idx < len(PLOT_LOCALS) and idx not in taken.values():
                taken[w] = idx
        for w in ids:
            if w not in taken:
                taken[w] = next(i for i in range(len(PLOT_LOCALS)) if i not in taken.values())
        self.plot_of = taken

    # --- regiment strength & veterancy (only weakened / veteran entries are stored) ---
    def strengths(self, unit_id: str) -> list[int]:
        """Strength of every `unit_id` regiment, strongest first."""
        n = self.count(unit_id)
        hurt = sorted((max(1, min(FULL_STRENGTH, int(s))) for s in self.wounds.get(unit_id, ())), reverse=True)[:n]
        return [FULL_STRENGTH] * (n - len(hurt)) + hurt

    def veterancies(self, unit_id: str) -> list[int]:
        """Battle-win count (`0..MAX_VET_WINS`) of every `unit_id` regiment, most experienced first."""
        n = self.count(unit_id)
        vets = sorted((max(1, min(MAX_VET_WINS, int(v))) for v in self.veterancy.get(unit_id, ())), reverse=True)[:n]
        return vets + [0] * (n - len(vets))

    def vet_ranks(self, unit_id: str) -> list[int]:
        """Veterancy rank (`0` Regular, `1` Veteran, `2` Elite) for every `unit_id` regiment."""
        return [vet_rank(w) for w in self.veterancies(unit_id)]

    def set_strengths(self, unit_id: str, values: list[int], vets: list[int] | None = None) -> None:
        """Replace the `unit_id` regiments: one entry per regiment, and entries at 0 are gone.
        Keeps `troops`, `wounds`, and `veterancy` in step."""
        cur_vets = self.veterancies(unit_id) if vets is None else list(vets)
        pairs = []
        for idx, raw_v in enumerate(values):
            s = min(FULL_STRENGTH, int(raw_v))
            if s > 0:
                w = max(0, min(MAX_VET_WINS, int(cur_vets[idx]))) if idx < len(cur_vets) else 0
                pairs.append((s, w))
        pairs.sort(key=lambda p: (p[0], p[1]), reverse=True)
        self.troops.pop(unit_id, None)
        self.wounds.pop(unit_id, None)
        self.veterancy.pop(unit_id, None)
        if pairs:
            self.troops[unit_id] = len(pairs)
        hurt = [s for s, _w in pairs if s < FULL_STRENGTH]
        if hurt:
            self.wounds[unit_id] = hurt
        kept_vets = sorted((w for _s, w in pairs if w > 0), reverse=True)
        if kept_vets:
            self.veterancy[unit_id] = kept_vets

    def lose_weakest(self, unit_id: str) -> bool:
        """Remove one `unit_id` regiment (the weakest)."""
        have = self.strengths(unit_id)
        if not have:
            return False
        vets = self.veterancies(unit_id)
        self.set_strengths(unit_id, have[:-1], vets[:-1])
        return True

    def pop_strongest(self, unit_id: str) -> tuple[int, int] | None:
        """Remove and return `(strength, vet_wins)` of the strongest/most-veteran `unit_id` regiment."""
        have = self.strengths(unit_id)
        if not have:
            return None
        vets = self.veterancies(unit_id)
        picked = (have[0], vets[0])
        self.set_strengths(unit_id, have[1:], vets[1:])
        return picked

    def effective(self, unit_id: str) -> float:
        """Regiment count weighted by strength and veterancy (+10% per rank)."""
        return sum(
            (s / FULL_STRENGTH) * (1.0 + 0.10 * vet_rank(w))
            for s, w in zip(self.strengths(unit_id), self.veterancies(unit_id))
        )

    def refit_bill(self) -> int:
        """Copper needed to bring every regiment back to full strength."""
        medic = self.count("medic") > 0
        foundry = self.specialization == "foundry"
        workers = self.total_workers > 0
        return sum(
            refit_cost(u, medic, foundry=foundry, workers=workers) * (FULL_STRENGTH - s)
            for u in self.troops for s in self.strengths(u)
        )

    def wage_bill(self) -> int:
        """Weekly wages of the garrison and the workers."""
        return (sum(TROOP_BY_ID[u].wage_copper * self.count(u) for u in self.troops if u in TROOP_BY_ID)
                + sum(WORKER_BY_ID[u].wage_copper * self.worker_count(u) for u in self.workers))

    def note(self, line: str) -> None:
        self.log.append(line)
        if len(self.log) > 6:
            self.log = self.log[-6:]

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "s": int(self.serial),
            "t": int(self.treasury),
            "tp": {u: int(n) for u, n in self.troops.items() if int(n) > 0},
            "wh": round(max(0.0, self.wage_hours_left), 2),
            "ta": round(max(0.0, self.toll_accum), 3),
            "lt": int(self.lifetime_tolls),
            "lw": int(self.lifetime_wages),
            "sp": round(max(0.0, self.sapper_hours), 2),
            "lg": list(self.log[-6:]),
            "wn": {u: [s for s in self.strengths(u) if s < FULL_STRENGTH] for u in self.wounds if self.count(u) > 0},
            "rf": round(max(0.0, self.refit_hours), 2),
        }
        vt = {u: [w for w in self.veterancies(u) if w > 0] for u in self.veterancy if self.count(u) > 0}
        vt = {u: vals for u, vals in vt.items() if vals}
        if vt:
            out["vt"] = vt
        if self.specialization in CITADEL_SPEC_BY_ID:
            out["spz"] = self.specialization
        if self.total_workers > 0:
            out["wk"] = {u: self.worker_count(u) for u in self.workers if self.worker_count(u) > 0}
        stores = {g: round(v, 3) for g, v in self.stores.items() if v >= 0.001}
        if stores:
            out["st"] = stores
        if self.works:
            out["wb"] = list(self.works)
        if self.queue:
            out["wq"] = list(self.queue)
        site_goods = {w: {g: round(n, 4) for g, n in goods.items()} for w, goods in self.work_goods.items() if goods}
        if site_goods:
            out["wg"] = site_goods
        if self.plot_of:
            out["wp"] = dict(self.plot_of)
        if self.salvage:
            out["ws"] = list(self.salvage)
        if self.split != DEFAULT_SPLIT:
            out["sl"] = int(self.split)
        if not self.foreman:
            out["fm"] = False
        if self.idle_hours > 0.0:
            out["ih"] = round(self.idle_hours, 2)
        if self.drill_hours > 0.0:
            out["dh"] = round(self.drill_hours, 2)
        if self.line:
            out["ln"] = self.line
        if self.tower_level > 0:
            out["tl"] = int(max(0, min(MAX_TOWER_LEVEL, self.tower_level)))
        return out

    def _load_works(self, data: dict[str, Any]) -> None:
        """Read the works half of a save (absent in older ones)."""
        def ids(key: str) -> list[str]:
            raw = data.get(key)
            return list(dict.fromkeys(str(w) for w in raw if str(w) in WORK_BY_ID)) if isinstance(raw, list) else []

        room, great = len(PLOT_LOCALS), 1
        for src, dst in ((ids("wb"), self.works), (ids("wq"), self.queue)):
            for w in src:
                if w in self.works or w in self.queue:
                    continue
                if WORK_BY_ID[w].great:
                    if great <= 0:
                        continue
                    great -= 1
                else:
                    if room <= 0:
                        continue
                    room -= 1
                dst.append(w)
        self.salvage = [w for w in ids("ws") if w not in self.works]
        raw_wg = data.get("wg")
        for w, goods in raw_wg.items() if isinstance(raw_wg, dict) else ():
            if str(w) in WORK_BY_ID and str(w) not in self.works and isinstance(goods, dict):
                cost = self.cost_of(str(w))
                self.work_goods[str(w)] = {
                    str(g): max(0.0, min(cost[str(g)], float(n))) for g, n in goods.items() if str(g) in cost
                }
        raw_wp = data.get("wp")
        self.plot_of = {str(w): int(i) for w, i in raw_wp.items()} if isinstance(raw_wp, dict) else {}
        self.assign_plots()
        split = int(data.get("sl", DEFAULT_SPLIT))
        self.split = split if split in SPLIT_STEPS else DEFAULT_SPLIT
        self.foreman = bool(data.get("fm", True))
        self.idle_hours = max(0.0, float(data.get("ih", 0.0)))
        self.drill_hours = max(0.0, min(DRILL_PERIOD_HOURS, float(data.get("dh", 0.0))))
        self.line = str(data.get("ln", ""))

    @classmethod
    def from_dict(cls, site_id: str, data: Any) -> "FortHolding | None":
        if not isinstance(data, dict):
            return None
        try:
            troops: dict[str, int] = {}
            raw_tp = data.get("tp")
            if isinstance(raw_tp, dict):
                for u, n in raw_tp.items():
                    if str(u) in TROOP_BY_ID and int(n) > 0:
                        troops[str(u)] = int(n)
            wounds: dict[str, list[int]] = {}
            raw_wn = data.get("wn")
            if isinstance(raw_wn, dict):
                for u, vals in raw_wn.items():
                    if str(u) in troops and isinstance(vals, list):
                        hurt = [max(1, int(v)) for v in vals if int(v) < FULL_STRENGTH][:troops[str(u)]]
                        if hurt:
                            wounds[str(u)] = hurt
            veterancy: dict[str, list[int]] = {}
            raw_vt = data.get("vt")
            if isinstance(raw_vt, dict):
                for u, vals in raw_vt.items():
                    if str(u) in troops and isinstance(vals, list):
                        vets = [max(1, min(MAX_VET_WINS, int(v))) for v in vals if int(v) > 0][:troops[str(u)]]
                        if vets:
                            veterancy[str(u)] = vets
            spz = str(data.get("spz", ""))
            if spz not in CITADEL_SPEC_BY_ID:
                spz = ""
            raw_wk = data.get("wk")
            workers = {
                str(u): int(n) for u, n in raw_wk.items() if str(u) in WORKER_BY_ID and int(n) > 0
            } if isinstance(raw_wk, dict) else {}
            raw_st = data.get("st")
            stores = {
                str(g): min(float(STOREHOUSE_CAP), float(n))
                for g, n in raw_st.items() if str(g) in WORKER_GOODS and float(n) > 0.0
            } if isinstance(raw_st, dict) else {}
            raw_log = data.get("lg")
            h = cls(
                site_id=site_id,
                serial=max(1, int(data.get("s", 1))),
                treasury=max(0, min(MAX_TREASURY, int(data.get("t", 0)))),
                troops=troops,
                wage_hours_left=max(0.0, min(WAGE_PERIOD_HOURS, float(data.get("wh", WAGE_PERIOD_HOURS)))),
                toll_accum=max(0.0, float(data.get("ta", 0.0))),
                lifetime_tolls=max(0, int(data.get("lt", 0))),
                lifetime_wages=max(0, int(data.get("lw", 0))),
                sapper_hours=max(0.0, float(data.get("sp", 0.0))),
                log=[str(x) for x in raw_log][-6:] if isinstance(raw_log, list) else [],
                wounds=wounds,
                refit_hours=max(0.0, min(REFIT_PERIOD_HOURS, float(data.get("rf", 0.0)))),
                veterancy=veterancy,
                specialization=spz,
                workers=workers,
                tower_level=max(0, min(MAX_TOWER_LEVEL, int(data.get("tl", 0)))),
            )
            h._load_works(data)
            for good, amount in stores.items():
                h.store(good, amount)
            return h
        except (TypeError, ValueError):
            return None


class FortHoldings:
    """All of the player's chartered forts (owned by `FrontierOutpostsSim.holdings`)."""

    def __init__(self) -> None:
        self.forts: dict[str, FortHolding] = {}
        self._events: list[dict[str, Any]] = []
        self._chronicle: list[str] = []
        self.ruins: dict[str, list[str]] = {}   # site_id -> works that burned with the last fort there
        self._serial: int = 0   # bumps on every attrition roll so repeated outcomes differ

    # --- queries ------------------------------------------------------------------------------------------
    def is_chartered(self, site_id: str) -> bool:
        return site_id in self.forts

    def get(self, site_id: str) -> FortHolding | None:
        return self.forts.get(site_id)

    def count(self, site_id: str, unit_id: str) -> int:
        h = self.forts.get(site_id)
        return h.count(unit_id) if h is not None else 0

    def _effect_mult(self, h: FortHolding) -> float:
        return 1.0 + (CAPTAIN_BONUS if h.count("captain") > 0 else 0.0)

    def push_bonus(self, site_id: str) -> float:
        """Extra hourly control push from the garrison (capped)."""
        h = self.forts.get(site_id)
        if h is None:
            return 0.0
        raw = sum(TROOP_BY_ID[u].push * h.effective(u) for u in h.troops if u in TROOP_BY_ID)
        tl = max(0, min(MAX_TOWER_LEVEL, int(h.tower_level)))
        extra = TOWER_LEVEL_PUSH[tl]
        if "archer_tower" in h.works:
            extra += ARCHER_TOWER_PUSH
        if "ballista_bastion" in h.works:
            extra += BALLISTA_BASTION_PUSH
        return min(MAX_PUSH_PER_HOUR, raw * self._effect_mult(h)) + extra

    def defense_bonus(self, site_id: str, tier: int = 3) -> float:
        """Extra explorer odds when an off-screen raider assault hits this fort (cap scales with fort tier)."""
        h = self.forts.get(site_id)
        if h is None:
            return 0.0
        cap = MAX_DEFENSE_BY_TIER[max(1, min(5, int(tier))) - 1]
        raw = sum(TROOP_BY_ID[u].defense * h.effective(u) for u in h.troops if u in TROOP_BY_ID)
        tl = max(0, min(MAX_TOWER_LEVEL, int(h.tower_level)))
        extra = TOWER_LEVEL_DEFENSE[tl]
        if "mast" in h.works:
            extra += MAST_DEFENSE
        if "archer_tower" in h.works:
            extra += ARCHER_TOWER_DEFENSE
        if "ballista_bastion" in h.works:
            extra += BALLISTA_BASTION_DEFENSE
        return min(cap, raw * self._effect_mult(h)) + extra

    def tower_ambush_multiplier(self, site_id: str) -> float:
        """Ambush-risk multiplier from this fort's towers, defensive works, and manned ranged troops."""
        h = self.forts.get(site_id)
        if h is None:
            return 1.0
        tl = max(0, min(MAX_TOWER_LEVEL, int(h.tower_level)))
        mult = 1.0 - TOWER_LEVEL_AMBUSH_DROP[tl]
        if "archer_tower" in h.works:
            mult *= ARCHER_TOWER_RISK_MULT
        if "ballista_bastion" in h.works:
            mult *= BALLISTA_BASTION_RISK_MULT
        ranged_n = min(RANGED_ESCORT_MAX, h.ranged_count)
        if ranged_n > 0:
            mult *= 1.0 - RANGED_ESCORT_STEP * ranged_n
        return max(OUTRIDER_ESCORT_FLOOR, mult)

    def escort_multiplier(self, site_id: str) -> float:
        """Caravan ambush-risk multiplier from Outriders, watchtowers, defensive works and ranged garrisons."""
        n = self.count(site_id, "outrider")
        outrider_mult = max(0.80, 1.0 - OUTRIDER_ESCORT_STEP * n) if n > 0 else 1.0
        return max(OUTRIDER_ESCORT_FLOOR, outrider_mult * self.tower_ambush_multiplier(site_id))

    def raid_relief(self, site_id: str) -> float:
        """Hourly `raid_pressure` reduction from the garrison, upgraded towers, and defensive bastions."""
        h = self.forts.get(site_id)
        if h is None:
            return 0.0
        tl = max(0, min(MAX_TOWER_LEVEL, int(h.tower_level)))
        relief = 0.4 * h.total_troops + TOWER_LEVEL_RELIEF[tl]
        if "archer_tower" in h.works:
            relief += ARCHER_TOWER_RELIEF
        if "ballista_bastion" in h.works:
            relief += BALLISTA_BASTION_RELIEF
        return min(MAX_RAID_RELIEF, relief)

    def tower_level_of(self, site_id: str) -> int:
        h = self.forts.get(site_id)
        return max(0, min(MAX_TOWER_LEVEL, int(h.tower_level))) if h is not None else 0

    def upgrade_tower_check(self, site_id: str, level: int, tier: int) -> tuple[bool, str]:
        """Check whether `site_id` can upgrade its towers to `level` (1..MAX_TOWER_LEVEL)."""
        h = self.forts.get(site_id)
        spec = TOWER_UPGRADE_BY_LEVEL.get(int(level))
        if h is None:
            return False, "Charter this fort before upgrading its towers."
        if spec is None:
            return False, "Unknown tower upgrade."
        if h.tower_level >= spec.level:
            return False, f"{spec.name} already built."
        if h.tower_level + 1 < spec.level:
            prev = TOWER_UPGRADE_BY_LEVEL[spec.level - 1]
            return False, f"Build {prev.name} first."
        if int(tier) < spec.min_tier:
            return False, f"{spec.name} require a Tier {spec.min_tier} fort."
        if h.treasury < spec.fee_copper:
            return False, f"The treasury needs {spec.fee_copper}c for {spec.name}."
        return True, ""

    def upgrade_tower(self, site_id: str, level: int, tier: int, site_name: str = "") -> tuple[bool, str]:
        """Pay from the fort treasury to upgrade `site_id` towers to `level`."""
        ok, reason = self.upgrade_tower_check(site_id, level, tier)
        if not ok:
            return False, reason
        h = self.forts[site_id]
        spec = TOWER_UPGRADE_BY_LEVEL[int(level)]
        h.treasury -= spec.fee_copper
        h.tower_level = spec.level
        h.note(f"Upgraded to {spec.name} ({spec.fee_copper}c).")
        if site_name:
            self._chronicle.append(f"{site_name} raised {spec.name}.")
        return True, f"Upgraded to {spec.name} for {spec.fee_copper}c from the treasury."

    def toll_estimate(self, site_id: str, tier: int, prosperity: float, frontline_tier: str, *,
                      corridor_bonus: float = 0.0, relay_bonus: bool = False,
                      toll_mult: float = 1.0) -> float:
        h = self.forts.get(site_id)
        foundry = h is not None and h.specialization == "foundry"
        relay = relay_bonus or (h is not None and h.specialization == "relay")
        return toll_per_hour(
            tier, prosperity, frontline_tier, self.count(site_id, "outrider"),
            corridor_bonus=corridor_bonus, relay_bonus=relay, foundry=foundry, toll_mult=toll_mult,
            works_bonus=self.toll_works_bonus(h),
        )

    def toll_works_bonus(self, h: FortHolding | None) -> float:
        """Toll share added by Market Stalls here and the Royal Road anywhere in the player's hands."""
        return 0.0 if h is None else h.toll_bonus + (ROAD_TOLL_BONUS if self.has_great("royal_road") else 0.0)

    def has_great(self, work_id: str) -> bool:
        """True while a finished `work_id` Great Work stands at one of the player's forts."""
        return any(work_id in h.works for h in self.forts.values())

    def specialization_of(self, site_id: str) -> str:
        h = self.forts.get(site_id)
        return h.specialization if h is not None else ""

    def set_specialization(self, site_id: str, spec_id: str, tier: int, site_name: str = "") -> tuple[bool, str]:
        """Dedicate a chartered T5 Citadel to one specialization wing (paid from the fort treasury)."""
        h = self.forts.get(site_id)
        spec = CITADEL_SPEC_BY_ID.get(str(spec_id))
        if h is None:
            return False, "Charter this fort before dedicating a Citadel wing."
        if spec is None:
            return False, "Unknown Citadel specialization."
        if int(tier) < 5:
            return False, "Citadel specializations unlock at Tier 5."
        if h.specialization:
            cur = CITADEL_SPEC_BY_ID.get(h.specialization)
            return False, f"This Citadel is already dedicated as a {cur.name if cur else h.specialization}."
        if h.treasury < spec.fee_copper:
            return False, f"The treasury needs {spec.fee_copper}c to build the {spec.name}."
        h.treasury -= spec.fee_copper
        h.specialization = spec.spec_id
        h.note(f"Dedicated {spec.name} ({spec.fee_copper}c).")
        if site_name:
            self._chronicle.append(f"{site_name} was dedicated as a Tier 5 {spec.name}.")
        return True, f"Dedicated {spec.name} for {spec.fee_copper}c from the treasury."

    def live_roster(self, site_id: str, max_n: int = LIVE_TROOP_SLOTS, *, tier: int = 1) -> list[tuple[str, int]]:
        """`[(unit_id, idx), ...]` of the troops who join a live skirmish (front line first, plus ranged wall
        perches within the same `max_n` rig budget so no extra rigs are spawned)."""
        h = self.forts.get(site_id)
        if h is None or max_n <= 0:
            return []
        has_perch_2 = (
            int(tier) >= 3
            or h.tower_level >= 2
            or ("archer_tower" in h.works and "ballista_bastion" in h.works)
        )
        has_perch_1 = (
            has_perch_2
            or int(tier) >= 2
            or h.tower_level >= 1
            or "archer_tower" in h.works
            or "ballista_bastion" in h.works
        )
        perch_cap = 2 if has_perch_2 else (1 if has_perch_1 else 0)
        perched: list[tuple[str, int]] = []
        if perch_cap > 0:
            for u in RANGED_TROOP_IDS:
                for i in range(h.count(u)):
                    if len(perched) >= min(perch_cap, max_n):
                        break
                    perched.append((u, i))
        picked_set = set(perched)
        ground_cap = max(0, max_n - len(perched))
        ground: list[tuple[str, int]] = []
        for u in LIVE_PRIORITY:
            for i in range(h.count(u)):
                if (u, i) in picked_set:
                    continue
                if len(ground) >= ground_cap:
                    break
                ground.append((u, i))
        return ground + perched

    def hire_check(self, site_id: str, unit_id: str, tier: int) -> tuple[bool, str]:
        h = self.forts.get(site_id)
        spec = TROOP_BY_ID.get(unit_id)
        if spec is None:
            return False, "Unknown troop."
        if h is None:
            return False, "Charter this fort before raising a garrison."
        if int(tier) < spec.min_tier:
            return False, f"{spec.plural} need a Tier {spec.min_tier} fort."
        if h.total_troops >= barracks_capacity(tier):
            return False, f"The barracks are full ({barracks_capacity(tier)} troops at Tier {int(tier)})."
        if spec.max_count and h.count(unit_id) >= spec.max_count:
            return False, f"This fort can keep only {spec.max_count} {spec.plural if spec.max_count > 1 else spec.name}."
        if h.treasury < spec.hire_copper:
            return False, f"The treasury needs {spec.hire_copper}c to hire a {spec.name}."
        return True, ""

    # --- player actions -----------------------------------------------------------------------------------
    def add_charter(self, site_id: str, serial: int) -> FortHolding:
        h = FortHolding(site_id=site_id, serial=max(1, int(serial)), salvage=self.ruins.pop(site_id, []))
        self.forts[site_id] = h
        return h

    def hire(self, site_id: str, unit_id: str, tier: int) -> tuple[bool, str]:
        ok, why = self.hire_check(site_id, unit_id, tier)
        if not ok:
            return False, why
        h = self.forts[site_id]
        spec = TROOP_BY_ID[unit_id]
        h.treasury -= spec.hire_copper
        self._muster(h, unit_id)
        h.note(f"Hired a {spec.name} ({spec.hire_copper}c).")
        return True, f"Hired a {spec.name} for {spec.hire_copper}c from the treasury (+{spec.wage_copper}c weekly wages)."

    def _muster(self, h: FortHolding, unit_id: str) -> None:
        """One new regiment joins at full strength, already Veteran once a War College stands."""
        wins = VET_VETERAN_WINS if self.has_great("war_college") else 0
        h.set_strengths(unit_id, h.strengths(unit_id) + [FULL_STRENGTH], h.veterancies(unit_id) + [wins])

    def dismiss(self, site_id: str, unit_id: str) -> tuple[bool, str]:
        h = self.forts.get(site_id)
        spec = TROOP_BY_ID.get(unit_id)
        if h is None or spec is None or h.count(unit_id) <= 0:
            return False, "No such troop to dismiss."
        h.lose_weakest(unit_id)
        h.note(f"Dismissed a {spec.name}.")
        return True, f"Dismissed a {spec.name}. No refund; their wages stop."

    def worker_hire_check(self, site_id: str, unit_id: str, tier: int) -> tuple[bool, str]:
        h = self.forts.get(site_id)
        spec = WORKER_BY_ID.get(unit_id)
        if spec is None:
            return False, "Unknown worker."
        if h is None:
            return False, "Charter this fort before hiring workers."
        if int(tier) < spec.min_tier:
            return False, f"{spec.plural} need a Tier {spec.min_tier} fort."
        if h.total_workers >= h.worker_room(tier):
            return False, f"Quarters full ({h.worker_room(tier)} at Tier {int(tier)})."
        cost = h.worker_hire_cost(unit_id)
        if h.treasury < cost:
            return False, f"The treasury needs {cost}c to hire a {spec.name}."
        return True, ""

    def hire_worker(self, site_id: str, unit_id: str, tier: int) -> tuple[bool, str]:
        ok, why = self.worker_hire_check(site_id, unit_id, tier)
        if not ok:
            return False, why
        h = self.forts[site_id]
        spec = WORKER_BY_ID[unit_id]
        cost = h.worker_hire_cost(unit_id)
        h.treasury -= cost
        h.workers[unit_id] = h.worker_count(unit_id) + 1
        h.note(f"Hired a {spec.name} ({cost}c).")
        return True, f"Hired a {spec.name} for {cost}c from the treasury (+{spec.wage_copper}c weekly wages)."

    def dismiss_worker(self, site_id: str, unit_id: str) -> tuple[bool, str]:
        h = self.forts.get(site_id)
        if h is None or not h.remove_worker(unit_id):
            return False, "No such worker to dismiss."
        spec = WORKER_BY_ID[unit_id]
        h.note(f"Dismissed a {spec.name}.")
        return True, f"Dismissed a {spec.name}. No refund; their wages stop."

    # --- works (`core/fort_works.py`) ---
    def work_check(self, site_id: str, work_id: str, tier: int) -> tuple[bool, str]:
        """Whether `work_id` can join the building queue."""
        h = self.forts.get(site_id)
        spec = WORK_BY_ID.get(work_id)
        if spec is None:
            return False, "Unknown building."
        if h is None:
            return False, "Charter this fort before building."
        if work_id in h.works or work_id in h.queue:
            return False, f"{spec.name} is already {'built' if work_id in h.works else 'queued'}."
        if int(tier) < spec.min_tier:
            return False, f"Needs a Tier {spec.min_tier} fort."
        if spec.great:
            if h.great_work:
                return False, "One Great Work per fort."
            if any(o.great_work == work_id for o in self.forts.values()):
                return False, "Another of your forts has it."
        elif h.plots_used() >= plots_for_tier(tier):
            return False, f"No free plot ({plots_for_tier(tier)} at Tier {int(tier)})."
        return True, ""

    def queue_work(self, site_id: str, work_id: str, tier: int, *, rich: str = "") -> tuple[bool, str]:
        ok, why = self.work_check(site_id, work_id, tier)
        if not ok:
            return False, why
        h = self.forts[site_id]
        h.queue.append(work_id)
        h.idle_hours = 0.0
        h.assign_plots()
        name = work_name(work_id, rich)
        if h.total_workers <= 0:
            return True, f"{name} queued. Hire workers to build it."
        return True, f"{name} queued." if len(h.queue) > 1 else f"The crew starts on the {name}."

    def cancel_work(self, site_id: str, work_id: str, *, rich: str = "") -> tuple[bool, str]:
        h = self.forts.get(site_id)
        if h is None or work_id not in h.queue:
            return False, "That is not in the queue."
        h.queue.remove(work_id)
        h.idle_hours = 0.0
        h.assign_plots()
        return True, f"{work_name(work_id, rich)} set aside. Goods already delivered are kept for later."

    def demolish_work(self, site_id: str, work_id: str, *, rich: str = "") -> tuple[bool, str]:
        h = self.forts.get(site_id)
        if h is None or work_id not in h.works:
            return False, "That is not built here."
        h.works.remove(work_id)
        h.idle_hours = 0.0
        h.assign_plots()
        name = work_name(work_id, rich)
        h.note(f"Pulled down the {name}.")
        return True, f"Pulled down the {name}. Its plot is free."

    def cycle_split(self, site_id: str) -> tuple[bool, str]:
        h = self.forts.get(site_id)
        if h is None:
            return False, "You hold no charter here."
        h.split = SPLIT_STEPS[(SPLIT_STEPS.index(h.split) + 1) % len(SPLIT_STEPS)]
        return True, f"{h.split}% of the crew's goods now go to works."

    def toggle_foreman(self, site_id: str) -> tuple[bool, str]:
        h = self.forts.get(site_id)
        if h is None:
            return False, "You hold no charter here."
        h.foreman, h.idle_hours = not h.foreman, 0.0
        return True, ("The foreman will pick a building when the queue stays empty." if h.foreman
                      else "The crew will wait for your orders.")

    def _finish_work(self, h: FortHolding, site_name: str, rich: str) -> None:
        """The first building in the queue has all its goods: it stands."""
        work_id = h.queue.pop(0)
        h.works.append(work_id)
        h.work_goods.pop(work_id, None)
        if work_id in h.salvage:
            h.salvage.remove(work_id)
        name = work_name(work_id, rich)
        h.note(f"Finished the {name}.")
        line = f"The crew at {site_name} finished the {name}."
        if WORK_BY_ID[work_id].great:
            line = f"The {name} stands complete at {site_name}, a Great Work of the realm!"
        self.report("built", h.site_id, line)

    def _foreman_hour(self, h: FortHolding, tier: int, site_name: str, rich: str, gathered: dict[str, float]) -> None:
        """An empty queue: after `FOREMAN_WAIT_HOURS` the foreman picks whatever suits the crew's goods best."""
        if h.queue or not h.foreman or h.total_workers <= 0:
            h.idle_hours = 0.0
            return
        pool = [w.work_id for w in WORK_SPECS if self.work_check(h.site_id, w.work_id, tier)[0]]
        if not pool:
            pool = [w.work_id for w in GREAT_SPECS if self.work_check(h.site_id, w.work_id, tier)[0]]
        if not pool:
            h.idle_hours = 0.0
            return
        h.idle_hours += 1.0
        if h.idle_hours < FOREMAN_WAIT_HOURS:
            return

        def suits(work_id: str) -> float:
            cost = h.cost_of(work_id)
            return sum(n for g, n in cost.items() if gathered.get(g, 0.0) > 0.0) / sum(cost.values())

        pick = max(pool, key=suits)   # ties go to the first in the catalogue
        self.queue_work(h.site_id, pick, tier, rich=rich)
        h.note(f"The foreman began the {work_name(pick, rich)}.")

    def receive_goods(self, site_id: str, goods: dict[str, float], site_name: str, biome: str) -> None:
        """A supply wagon unloads: the building site first, then the stores."""
        h = self.forts.get(site_id)
        if h is None:
            return
        for good, amount in goods.items():
            h.store(good, h.deliver(good, amount))
        if h.project and not h.missing_goods(h.project):
            self._finish_work(h, site_name, rich_good(biome))

    def deposit(self, site_id: str, amount: int, currency: Any) -> tuple[bool, str]:
        h = self.forts.get(site_id)
        amt = int(amount)
        if h is None:
            return False, "You hold no charter here."
        amt = min(amt, MAX_TREASURY - h.treasury, int(getattr(currency, "total_copper", 0)))
        if amt <= 0:
            return False, "Nothing to deposit." if h.treasury < MAX_TREASURY else "The treasury is full."
        if not currency.spend(amt):
            return False, "You can't afford that."
        h.treasury += amt
        h.note(f"You deposited {amt}c.")
        return True, f"Deposited {amt}c into the treasury."

    def withdrawable(self, site_id: str) -> int:
        """Coin the patron may take out: anything above one week of wages."""
        h = self.forts.get(site_id)
        return 0 if h is None else max(0, h.treasury - h.wage_bill())

    def withdraw(self, site_id: str, amount: int, currency: Any) -> tuple[bool, str]:
        h = self.forts.get(site_id)
        if h is None:
            return False, "You hold no charter here."
        amt = min(int(amount), self.withdrawable(site_id))
        if amt <= 0:
            return False, "No surplus: the treasury keeps one week of wages in reserve."
        h.treasury -= amt
        currency.add(amt)
        h.note(f"You withdrew {amt}c.")
        return True, f"Withdrew {amt}c of surplus from the treasury."

    # --- simulation ---------------------------------------------------------------------------------------
    def tick_hour(self, site_id: str, *, tier: int, prosperity: float, frontline_tier: str, site_name: str,
                  under_attack: bool = False, corridor_bonus: float = 0.0, relay_bonus: bool = False,
                  apothecary_aura: bool = False, toll_mult: float = 1.0,
                  sister_site_ids: tuple[str, ...] = ()) -> None:
        """One in-game hour for one chartered fort: tolls in, refits (not `under_attack`), payday countdown,
        corridor mutual treasury relief, and desertion on a shortfall."""
        h = self.forts.get(site_id)
        if h is None:
            return
        foundry = h.specialization == "foundry"
        relay = relay_bonus or h.specialization == "relay"
        h.toll_accum += toll_per_hour(
            tier, prosperity, frontline_tier, h.count("outrider"),
            corridor_bonus=corridor_bonus, relay_bonus=relay, foundry=foundry, toll_mult=toll_mult,
            works_bonus=self.toll_works_bonus(h),
        )
        whole = int(h.toll_accum)
        if whole > 0:
            h.toll_accum -= whole
            room = MAX_TREASURY - h.treasury
            h.treasury += min(whole, max(0, room))
            h.lifetime_tolls += whole
        h.sapper_hours += 1.0 if h.count("sapper") > 0 else 0.0
        if not under_attack:
            self._drill(h, tier, site_name)
            self._refit(h, site_name, apothecary_aura=apothecary_aura or h.specialization == "apothecary")
        h.wage_hours_left -= 1.0
        if h.wage_hours_left > 0.0:
            return
        h.wage_hours_left = WAGE_PERIOD_HOURS
        bill = h.wage_bill()
        if bill <= 0:
            return
        # Corridor mutual treasury relief: adjacent chartered T5 sister forts cover wage shortfalls from surplus.
        if bill > h.treasury and sister_site_ids:
            need = bill - h.treasury
            for sis_id in sister_site_ids:
                if need <= 0:
                    break
                sis = self.forts.get(sis_id)
                if sis is None or sis is h:
                    continue
                surplus = max(0, sis.treasury - sis.wage_bill())
                give = min(need, surplus)
                if give > 0:
                    sis.treasury -= give
                    h.treasury += give
                    need -= give
                    sis.note(f"Corridor relief: sent {give}c to {site_name}.")
                    h.note(f"Corridor relief: received {give}c.")
        deserted: list[str] = []
        # Civilians walk out before any soldier does (the best paid first).
        while h.wage_bill() > h.treasury and h.total_workers > 0:
            worst_w = max((u for u in h.workers if h.worker_count(u) > 0), key=lambda u: WORKER_BY_ID[u].wage_copper)
            h.remove_worker(worst_w)
            deserted.append(WORKER_BY_ID[worst_w].name)
        soldiers_before = h.total_troops
        # Drop the cheapest troops first so irreplaceable commanders (Knight-Captain, Ballistas) are last to go.
        while h.wage_bill() > h.treasury and h.total_troops > 0:
            cheapest = min((u for u in h.troops if h.count(u) > 0), key=lambda u: TROOP_BY_ID[u].wage_copper)
            h.lose_weakest(cheapest)
            deserted.append(TROOP_BY_ID[cheapest].name)
        paid = h.wage_bill()
        h.treasury -= paid
        h.lifetime_wages += paid
        if deserted:
            who = ", ".join(deserted[:3]) + (f" and {len(deserted) - 3} more" if len(deserted) > 3 else "")
            verb = "deserted the garrison" if h.total_troops < soldiers_before else "walked out"
            line = f"Unpaid at {site_name}: {who} {verb} (treasury short of {bill}c)."
            h.note(f"Payday short: {len(deserted)} deserted.")
            self._chronicle.append(line)
            self._events.append({"kind": "deserted", "site_id": site_id, "text": line})
        elif paid > 0:
            h.note(f"Paid {paid}c weekly wages.")
            who = "garrison" if h.total_troops > 0 else "work crew"
            self._chronicle.append(f"The {who} at {site_name} drew its weekly pay ({paid}c) from the fort treasury.")

    def work_hour(self, site_id: str, biome: str, *, needs_supplies: bool, tier: int = 1, site_name: str = "") -> int:
        """One hour of gathering and building. Returns the supply loads the fort itself uses now.

        `split` % of the goods go to the building under way (all of them when nothing else needs any); goods it has no
        use for are bartered for ones it needs. The rest becomes supply loads, or waits in
        `stores` for a wagon (`line`) or until the fort needs supplies again."""
        h = self.forts.get(site_id)
        if h is None:
            return 0
        rich = rich_good(biome)
        gathered = h.goods_per_hour(biome)
        self._foreman_hour(h, tier, site_name, rich, gathered)
        needs_supplies = needs_supplies and not h.line
        project = h.project
        share = 0.0
        if project:
            share = h.split / 100.0 if needs_supplies or h.line else 1.0
        spill = 0.0
        for good, amount in gathered.items():
            extra = h.deliver(good, amount * share)
            if extra > 0.0 and project:
                extra = h.barter(extra, list(h.missing_goods(project)))
            spill += h.store(good, amount * (1.0 - share) + extra)
        if project:
            if spill > 0.0:
                h.barter(spill, list(h.missing_goods(project)))
            if not needs_supplies and not h.line:
                for good in list(h.missing_goods(project)):
                    h.stores[good] = h.deliver(good, h.stores.get(good, 0.0))
            if not h.missing_goods(project):
                self._finish_work(h, site_name, rich)
        loads = int(sum(h.stores.values()) / WORKER_LOAD_QTY + 1e-6) if needs_supplies else 0
        self.take_goods(h, float(loads * WORKER_LOAD_QTY))
        return loads

    @staticmethod
    def take_goods(h: FortHolding, amount: float) -> dict[str, float]:
        """Take `amount` goods out of the stores, the most plentiful first."""
        out: dict[str, float] = {}
        for good in sorted(h.stores, key=lambda g: (-h.stores[g], g)):
            take = min(amount, h.stores[good])
            if take > 0.0:
                h.stores[good] -= take
                amount -= take
                out[good] = take
        return out

    def _drill(self, h: FortHolding, tier: int, site_name: str) -> None:
        """A Drill Yard trains one free Militia Picket a week while there is a bunk and pay for them."""
        if "drill_yard" not in h.works:
            h.drill_hours = 0.0
            return
        h.drill_hours = min(DRILL_PERIOD_HOURS, h.drill_hours + 1.0)
        if h.drill_hours < DRILL_PERIOD_HOURS or h.total_troops >= barracks_capacity(tier):
            return
        if h.treasury < h.wage_bill() + TROOP_BY_ID["militia"].wage_copper:
            return
        h.drill_hours = 0.0
        self._muster(h, "militia")
        h.note("The Drill Yard trained a Militia Picket.")
        self._chronicle.append(f"The Drill Yard at {site_name} trained a new Militia Picket.")

    def _refit(self, h: FortHolding, site_name: str, *, apothecary_aura: bool = False) -> None:
        """One hour of refitting: every `REFIT_PERIOD_HOURS` (faster with Apothecary Bastion or hired workers)
        each weakened regiment regains 1 strength, down to `REFIT_WAGE_RESERVE_SHARE` of weekly wages."""
        if not h.wounds:
            h.refit_hours = 0.0
            return
        worker_speed = 1.0 + min(WORKER_REFIT_SPEED_CAP, WORKER_REFIT_SPEED_STEP * h.total_workers)
        period = (REFIT_PERIOD_HOURS * (0.5 if apothecary_aura else 1.0)) / worker_speed
        h.refit_hours += 1.0
        if h.refit_hours < period:
            return
        h.refit_hours = 0.0
        medic = h.count("medic") > 0
        foundry = h.specialization == "foundry"
        workers = h.total_workers > 0
        floor = int(h.wage_bill() * REFIT_WAGE_RESERVE_SHARE)
        stalled = False
        for u in [u for u in LIVE_PRIORITY if u in h.wounds]:
            cost = refit_cost(u, medic, foundry=foundry, workers=workers)
            vals = h.strengths(u)
            vets = h.veterancies(u)
            for i, s in enumerate(vals):
                if s < FULL_STRENGTH:
                    if h.treasury - cost >= floor:
                        h.treasury -= cost
                        vals[i] = s + 1
                    else:
                        stalled = True
            h.set_strengths(u, vals, vets)
        if stalled and (not h.log or "Refits stalled" not in h.log[-1]):
            h.note(f"Refits stalled: treasury low (keep >{floor}c).")
        if not h.wounds:
            h.note("The garrison is back to full strength.")
            self._chronicle.append(f"The garrison at {site_name} is back to full strength.")

    # --- War Table raids & assaults -----------------------------------------------------------------------
    def apply_battle(self, site_id: str, site_name: str, fielded: dict[str, list[int]], key: str, *,
                     award_veterancy: bool = True) -> list[str]:
        """Write a War Table battle back. `fielded[unit_id]` is each fielded regiment's final strength, in
        `strengths()` order (0 = destroyed). Surviving regiments earn +1 battle win when `award_veterancy` is True."""
        h = self.forts.get(site_id)
        if h is None:
            return []
        chance = DESTROYED_LOSS_CHANCE_MEDIC if h.count("medic") > 0 else DESTROYED_LOSS_CHANCE
        chance *= self.loss_mult(site_id)
        lost: list[str] = []
        promoted: list[str] = []
        regrouped = 0
        for u, finals in fielded.items():
            have = h.strengths(u)
            vets = h.veterancies(u)
            after_s: list[int] = []
            after_v: list[int] = []
            for i, s in enumerate(finals[:len(have)]):
                w = vets[i] if i < len(vets) else 0
                if s <= 0:
                    if _roll(f"destroyed|{site_id}|{key}|{u}|{i}") < chance:
                        lost.append(TROOP_BY_ID[u].name)
                        continue
                    s = CADRE_STRENGTH
                    regrouped += 1
                elif award_veterancy:
                    old_r = vet_rank(w)
                    w = min(MAX_VET_WINS, w + 1)
                    if vet_rank(w) > old_r:
                        promoted.append(f"{TROOP_BY_ID[u].name} ({vet_label(vet_rank(w))})")
                after_s.append(s)
                after_v.append(w)
            reserves_s = have[len(finals):]
            reserves_v = vets[len(finals):]
            # Unfielded reserve regiments bolster wounded peers of the same unit type after battle.
            if reserves_s and any(s < FULL_STRENGTH for s in after_s):
                pool = sum(min(RESERVE_TOPUP_STRENGTH, max(0, rs - CADRE_STRENGTH)) for rs in reserves_s)
                for j in range(len(after_s)):
                    if pool <= 0:
                        break
                    need = FULL_STRENGTH - after_s[j]
                    if need > 0:
                        add = min(need, pool)
                        after_s[j] += add
                        pool -= add
            h.set_strengths(u, after_s + reserves_s, after_v + reserves_v)
        out = []
        if lost:
            who = ", ".join(lost)
            out.append(f"Lost for good: {who}.")
            h.note(f"Lost in battle: {who}.")
            self._chronicle.append(f"The garrison at {site_name} held, but lost: {who}.")
        if regrouped:
            out.append(f"{regrouped} shattered regiment{'s' if regrouped != 1 else ''} regrouped at strength {CADRE_STRENGTH}.")
        if promoted:
            who_p = ", ".join(promoted[:3]) + (f" +{len(promoted) - 3}" if len(promoted) > 3 else "")
            out.append(f"Promoted: {who_p}.")
            h.note(f"Promoted: {who_p}.")
        if h.wounds:
            out.append(f"Refitting the garrison will cost the treasury {h.refit_bill()}c.")
        return out

    def loss_mult(self, site_id: str) -> float:
        """Multiplier on the chance to lose a regiment for good (Infirmary and defensive towers lower it)."""
        h = self.forts.get(site_id)
        if h is None:
            return 1.0
        mult = INFIRMARY_LOSS_MULT if "infirmary" in h.works else 1.0
        tl = max(0, min(MAX_TOWER_LEVEL, int(h.tower_level)))
        mult *= TOWER_LEVEL_LOSS_MULT[tl]
        if "archer_tower" in h.works:
            mult *= ARCHER_TOWER_LOSS_MULT
        if "ballista_bastion" in h.works:
            mult *= BALLISTA_BASTION_LOSS_MULT
        return mult

    def refuges(self, site_id: str, tiers: dict[str, int]) -> list[tuple[str, int]]:
        """`[(other chartered site_id, free barracks places), ...]`, roomiest first. `tiers` maps site to fort tier."""
        free = [(sid, barracks_capacity(tiers.get(sid, 1)) - h.total_troops)
                for sid, h in self.forts.items() if sid != site_id and sid in tiers]
        return sorted((f for f in free if f[1] > 0), key=lambda f: (-f[1], f[0]))

    def evacuate(self, site_id: str, survivors: dict[str, list[int]], tiers: dict[str, int]) -> dict[str, int]:
        """Move `survivors` (unit_id -> strengths) from `site_id` to the player's other forts while places last, best
        troops first. Returns `{site_id: regiments moved}`; whoever is left stays and falls with the fort."""
        h = self.forts.get(site_id)
        moved: dict[str, int] = {}
        if h is None:
            return moved
        for sid, room in self.refuges(site_id, tiers):
            to = self.forts[sid]
            for u in LIVE_PRIORITY:
                cap = TROOP_BY_ID[u].max_count
                left = survivors.get(u) or []
                while left and room > 0 and h.count(u) > 0 and not (cap and to.count(u) >= cap):
                    s = left.pop(0)
                    picked = h.pop_strongest(u)
                    w = picked[1] if picked is not None else 0
                    to.set_strengths(u, to.strengths(u) + [s], to.veterancies(u) + [w])
                    room -= 1
                    moved[sid] = moved.get(sid, 0) + 1
            if sid in moved:
                to.note(f"{moved[sid]} regiment{'s' if moved[sid] != 1 else ''} fell back here.")
        return moved

    def take_sapper_turn(self, site_id: str) -> int:
        """Sappers present and a day elapsed: reset the clock and return how many sappers act (else 0)."""
        h = self.forts.get(site_id)
        if h is None or h.count("sapper") <= 0 or h.sapper_hours < SAPPER_PERIOD_HOURS:
            return 0
        h.sapper_hours = 0.0
        return h.count("sapper")

    def offscreen_attrition(self, site_id: str, site_name: str, key: str) -> str | None:
        """After a defended off-screen raider assault: maybe lose one trooper (a Field Medic halves the chance)."""
        h = self.forts.get(site_id)
        if h is None or h.total_troops <= 0:
            return None
        self._serial += 1
        chance = 0.35 * (0.5 if h.count("medic") > 0 else 1.0) * self.loss_mult(site_id)
        if _roll(f"attr|{site_id}|{key}|{self._serial}") >= chance:
            return None
        pool = [u for u in LIVE_PRIORITY if h.count(u) > 0 and u != "medic"] or [u for u in h.troops if h.count(u) > 0]
        weights = [h.count(u) for u in pool]
        pick = _crc(f"attr_pick|{site_id}|{key}|{self._serial}") % max(1, sum(weights))
        for u, w in zip(pool, weights):
            if pick < w:
                return self.apply_casualties(site_id, [u], site_name)
            pick -= w
        return None

    def apply_casualties(self, site_id: str, unit_ids: list[str], site_name: str) -> str | None:
        h = self.forts.get(site_id)
        if h is None:
            return None
        fallen: list[str] = []
        for u in unit_ids:
            if h.lose_weakest(u):
                fallen.append(TROOP_BY_ID[u].name)
        if not fallen:
            return None
        who = ", ".join(fallen)
        line = f"The garrison at {site_name} held, but lost: {who}."
        h.note(f"Lost in battle: {who}.")
        self._chronicle.append(line)
        return line

    def apply_breach_losses(self, site_id: str, site_name: str, key: str) -> tuple[int, list[str]]:
        """A chartered T4-T5 fort lost a raid and was breached instead of sacked: lose 25% of treasury and
        suffer garrison casualties (up to 2 weakened/lost regiments). Returns `(looted_copper, notes)`."""
        h = self.forts.get(site_id)
        if h is None:
            return 0, []
        looted = int(round(h.treasury * 0.25))
        h.treasury = max(0, h.treasury - looted)
        notes: list[str] = []
        if looted > 0:
            notes.append(f"Raiders looted {looted}c from the outer ward.")
        medic = h.count("medic") > 0
        lost: list[str] = []
        wounded = 0
        for idx, u in enumerate([u for u in LIVE_PRIORITY if h.count(u) > 0][:3]):
            have = h.strengths(u)
            vets = h.veterancies(u)
            if not have:
                continue
            drop = 3 if medic else 4
            have[-1] = max(0, have[-1] - drop)
            if have[-1] <= 0:
                loss_p = (DESTROYED_LOSS_CHANCE_MEDIC if medic else DESTROYED_LOSS_CHANCE) * self.loss_mult(site_id)
                if _roll(f"breach|{site_id}|{key}|{u}|{idx}") < loss_p:
                    lost.append(TROOP_BY_ID[u].name)
                    have.pop()
                    vets.pop()
                else:
                    have[-1] = CADRE_STRENGTH
                    wounded += 1
            else:
                wounded += 1
            h.set_strengths(u, have, vets)
        if lost:
            notes.append("Lost in the breach: " + ", ".join(lost) + ".")
        if wounded:
            notes.append(f"{wounded} regiment{'s' if wounded != 1 else ''} took wounds holding the inner keep.")
        h.note(f"Outer walls breached ({looted}c looted).")
        return looted, notes

    def forfeit(self, site_id: str, site_name: str) -> str | None:
        """The fort fell or changed hands: the charter is void, treasury and troops are lost (no refund)."""
        h = self.forts.pop(site_id, None)
        if h is None:
            return None
        burned = h.works + [w for w in h.salvage if w not in h.works]
        if burned:
            self.ruins[site_id] = burned
        lost_troops = h.total_troops
        n_workers = h.total_workers
        crew = f" The {n_workers} worker{'s' if n_workers != 1 else ''} fled." if n_workers else ""
        line = (
            f"{site_name} has fallen. Your Warden's Charter is void: the treasury ({h.treasury}c) "
            f"and {lost_troops} garrison troop{'s' if lost_troops != 1 else ''} are lost.{crew}"
            + (" Its works burned, but the foundations can be built on again." if h.works else "")
        )
        self._chronicle.append(line)
        self._events.append({"kind": "lost", "site_id": site_id, "text": line})
        return line

    def raid_alert(self, site_id: str, site_name: str, hours_left: float) -> None:
        """Raiders are attacking a chartered fort: warn its Warden (nothing for other forts)."""
        h = self.forts.get(site_id)
        if h is None:
            return
        n = max(1, math.ceil(hours_left))
        self._events.append({"kind": "raid", "site_id": site_id, "text": (
            f"Raiders are attacking {site_name}! You have about {n} hour{'s' if n != 1 else ''} to reach it and take "
            "command. You can fast travel there from the map.")})

    def report(self, kind: str, site_id: str, text: str) -> None:
        """News for the Warden: a Chronicle line, plus an owner event that `main.py` puts in the chat log."""
        self._chronicle.append(text)
        self._events.append({"kind": kind, "site_id": site_id, "text": text})

    def pay_in(self, site_id: str, amount: int) -> int:
        """Income for the treasury. Returns what fitted."""
        h = self.forts[site_id]
        paid = max(0, min(int(amount), MAX_TREASURY - h.treasury))
        h.treasury += paid
        return paid

    def pop_chronicle(self) -> list[str]:
        out, self._chronicle = self._chronicle, []
        return out

    def pop_events(self) -> list[dict[str, Any]]:
        out, self._events = self._events, []
        return out

    @property
    def events(self) -> list[dict[str, Any]]:
        return self._events

    # --- persistence --------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"f": {sid: h.to_dict() for sid, h in self.forts.items()}, "n": int(self._serial)}
        if self.ruins:
            out["ru"] = {sid: list(works) for sid, works in self.ruins.items()}
        return out

    def load_dict(self, data: Any, valid_sites: set[str] | frozenset[str] | None = None) -> None:
        self.forts = {}
        self.ruins = {}
        self._events = []
        self._chronicle = []
        self._serial = 0
        if not isinstance(data, dict):
            return
        try:
            self._serial = max(0, int(data.get("n", 0)))
        except (TypeError, ValueError):
            self._serial = 0
        raw = data.get("f")
        if isinstance(raw, dict):
            for sid, hd in raw.items():
                if valid_sites is not None and str(sid) not in valid_sites:
                    continue
                h = FortHolding.from_dict(str(sid), hd)
                if h is not None:
                    self.forts[str(sid)] = h
        raw_ru = data.get("ru")
        for sid, works in raw_ru.items() if isinstance(raw_ru, dict) else ():
            if (valid_sites is None or str(sid) in valid_sites) and str(sid) not in self.forts and isinstance(works, list):
                self.ruins[str(sid)] = list(dict.fromkeys(str(w) for w in works if str(w) in WORK_BY_ID))
        for sid, h in self.forts.items():
            if h.line and valid_sites is not None and h.line not in TOWN_STOPS and (h.line not in valid_sites or h.line == sid):
                h.line = ""
