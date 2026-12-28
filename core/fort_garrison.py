"""Player-owned frontier forts: Warden's Charters, fort treasuries, garrison troops and road tolls.

Builds the latent-RTS layer on top of `core/frontier_outposts.py`:

- **Warden's Charter.** A friendly fort the player has personally supported (`OutpostState.player_contrib`
  >= `CHARTER_MIN_CONTRIB`, from bolstering, reclaiming and defending it) can be chartered for a one-time
  fee that scales with tier. The number of charters is capped by the player's Realm Deeds
  (`charter_cap`). The sponsor guild keeps its banners; the player is the patron.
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
- **Regiment strength.** Each hire is a regiment of `FULL_STRENGTH`. War Table raids (`core/war_table.py`) leave
  survivors under strength (`FortHolding.wounds`); weakened regiments push and defend less, and refit one point
  every `REFIT_PERIOD_HOURS` for `refit_cost` each. Refits only spend treasury surplus above one week of wages.
  A retreat order moves survivors to the player's other forts (`evacuate`); the treasury is still lost.

Pure logic (no Ursina). Chronicle lines go through `pop_chronicle()` and the owner events (`raid`, `lost`,
`deserted`) through `pop_events()`, which `main.py` toasts like Auction House results. All rolls use
`zlib.crc32`. Persisted inside the `"frontier_outposts"` save key under `"gar"`.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Any

WAGE_PERIOD_HOURS: float = 168.0            # one in-game week
CHARTER_MIN_CONTRIB: float = 40.0           # personal support needed before a Quartermaster offers a charter
CHARTER_FEES: tuple[int, ...] = (1500, 2500, 3500, 5000, 6500)   # by fort tier 1..5
CHARTER_DEEDS_STEP: float = 150.0           # +1 charter slot per this many lifetime Realm Deeds
MAX_CHARTERS: int = 3
BARRACKS_CAPACITY: tuple[int, ...] = (2, 4, 6, 9, 12)            # troops housed at tier 1..5
BASE_TOLL_PER_HOUR: tuple[float, ...] = (0.6, 1.2, 2.0, 3.2, 4.5)
FORGE_OUTPUT_PER_HOUR: dict[int, float] = {4: 1.2, 5: 2.0}
FRONTLINE_TOLL_MULT: dict[str, float] = {
    "realm_secured": 1.20,
    "explorer_advantage": 1.10,
    "stalemate": 1.00,
    "raider_ascendancy": 0.85,
    "frontier_crisis": 0.70,
}
OUTRIDER_TOLL_BONUS: float = 0.08           # +8% tolls per Outrider (max 4 count)
OUTRIDER_ESCORT_STEP: float = 0.05          # -5% caravan ambush risk per Outrider on linked routes
OUTRIDER_ESCORT_FLOOR: float = 0.80
MAX_PUSH_PER_HOUR: float = 0.45
MAX_DEFENSE_BONUS: float = 0.25
CAPTAIN_BONUS: float = 0.25                 # Knight-Captain: +25% to every troop effect
MAX_TREASURY: int = 250_000
SAPPER_PERIOD_HOURS: float = 24.0
LIVE_TROOP_SLOTS: int = 4                   # most troops that ride out to a live 3D skirmish
FULL_STRENGTH: int = 10                     # a regiment at full strength (same scale as the War Table)
REFIT_PERIOD_HOURS: float = 4.0             # each weakened regiment regains 1 strength per period
REFIT_COST_SHARE: float = 0.10              # refilling a whole regiment costs this share of its hire fee
MEDIC_REFIT_MULT: float = 0.5               # a Field Medic halves refit costs
CADRE_STRENGTH: int = 2                     # a destroyed regiment that regroups comes back this strong
DESTROYED_LOSS_CHANCE: float = 0.15         # ...unless it is lost for good
DESTROYED_LOSS_CHANCE_MEDIC: float = 0.06

PLAYER_CONTRIB_BOLSTER: float = 22.0
PLAYER_CONTRIB_RECLAIM: float = 30.0
PLAYER_CONTRIB_DEFEND: float = 18.0


def _crc(text: str) -> int:
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def _roll(text: str) -> float:
    return (_crc(text) % 10000) / 10000.0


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

_TROOP_NAMES: tuple[str, ...] = (
    "Bren", "Hale", "Ivo", "Marek", "Tamsin", "Oda", "Corwin", "Ysolde", "Pell", "Garra", "Rook", "Edda",
    "Fenn", "Lisbet", "Holt", "Wynn", "Dace", "Maud", "Tobin", "Sabra",
)


def charter_fee(tier: int) -> int:
    return CHARTER_FEES[max(1, min(5, int(tier))) - 1]


def charter_cap(player_deeds: float) -> int:
    """Charters the player may hold: 1, +1 per `CHARTER_DEEDS_STEP` lifetime Realm Deeds (max `MAX_CHARTERS`)."""
    return max(1, min(MAX_CHARTERS, 1 + int(max(0.0, float(player_deeds)) // CHARTER_DEEDS_STEP)))


def barracks_capacity(tier: int) -> int:
    return BARRACKS_CAPACITY[max(1, min(5, int(tier))) - 1]


def refit_cost(unit_id: str, medic: bool = False) -> int:
    """Copper to restore one strength to a `unit_id` regiment."""
    raw = TROOP_BY_ID[unit_id].hire_copper * REFIT_COST_SHARE / FULL_STRENGTH
    return max(1, int(raw * (MEDIC_REFIT_MULT if medic else 1.0) + 0.5))


def troop_display_name(site_id: str, unit_id: str, idx: int) -> str:
    """Stable personal name for the `idx`-th troop of `unit_id` at `site_id` (live nameplates)."""
    spec = TROOP_BY_ID.get(unit_id)
    title = spec.name if spec is not None else "Trooper"
    pick = _TROOP_NAMES[_crc(f"troop|{site_id}|{unit_id}|{idx}") % len(_TROOP_NAMES)]
    return f"{title} {pick}"


def toll_per_hour(tier: int, prosperity: float, frontline_tier: str, outriders: int = 0) -> float:
    """Hourly road tolls + forge output (copper) a chartered fort earns at this tier and state."""
    t = max(1, min(5, int(tier)))
    pros = max(0.0, min(100.0, float(prosperity)))
    base = BASE_TOLL_PER_HOUR[t - 1] * (0.5 + pros / 100.0) * FRONTLINE_TOLL_MULT.get(frontline_tier, 1.0)
    base *= 1.0 + OUTRIDER_TOLL_BONUS * max(0, min(4, int(outriders)))
    return base + FORGE_OUTPUT_PER_HOUR.get(t, 0.0)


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

    def count(self, unit_id: str) -> int:
        return max(0, int(self.troops.get(unit_id, 0)))

    @property
    def total_troops(self) -> int:
        return sum(self.count(u) for u in self.troops)

    # --- regiment strength (only weakened regiments are stored) ---
    def strengths(self, unit_id: str) -> list[int]:
        """Strength of every `unit_id` regiment, strongest first."""
        n = self.count(unit_id)
        hurt = sorted((max(1, min(FULL_STRENGTH, int(s))) for s in self.wounds.get(unit_id, ())), reverse=True)[:n]
        return [FULL_STRENGTH] * (n - len(hurt)) + hurt

    def set_strengths(self, unit_id: str, values: list[int]) -> None:
        """Replace the `unit_id` regiments: one entry per regiment, and entries at 0 are gone."""
        kept = sorted((min(FULL_STRENGTH, int(v)) for v in values if int(v) > 0), reverse=True)
        self.troops.pop(unit_id, None)
        self.wounds.pop(unit_id, None)
        if kept:
            self.troops[unit_id] = len(kept)
        hurt = [v for v in kept if v < FULL_STRENGTH]
        if hurt:
            self.wounds[unit_id] = hurt

    def lose_weakest(self, unit_id: str) -> bool:
        """Remove one `unit_id` regiment (the weakest)."""
        have = self.strengths(unit_id)
        if not have:
            return False
        self.set_strengths(unit_id, have[:-1])
        return True

    def effective(self, unit_id: str) -> float:
        """Regiment count weighted by strength (a half-strength regiment counts as half)."""
        return sum(self.strengths(unit_id)) / FULL_STRENGTH

    def refit_bill(self) -> int:
        """Copper needed to bring every regiment back to full strength."""
        medic = self.count("medic") > 0
        return sum(refit_cost(u, medic) * (FULL_STRENGTH - s) for u in self.troops for s in self.strengths(u))

    def wage_bill(self) -> int:
        return sum(TROOP_BY_ID[u].wage_copper * self.count(u) for u in self.troops if u in TROOP_BY_ID)

    def note(self, line: str) -> None:
        self.log.append(line)
        if len(self.log) > 6:
            self.log = self.log[-6:]

    def to_dict(self) -> dict[str, Any]:
        return {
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
            raw_log = data.get("lg")
            return cls(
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
            )
        except (TypeError, ValueError):
            return None


class FortHoldings:
    """All of the player's chartered forts (owned by `FrontierOutpostsSim.holdings`)."""

    def __init__(self) -> None:
        self.forts: dict[str, FortHolding] = {}
        self._events: list[dict[str, Any]] = []
        self._chronicle: list[str] = []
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
        return min(MAX_PUSH_PER_HOUR, raw * self._effect_mult(h))

    def defense_bonus(self, site_id: str) -> float:
        """Extra explorer odds when an off-screen raider assault hits this fort (capped)."""
        h = self.forts.get(site_id)
        if h is None:
            return 0.0
        raw = sum(TROOP_BY_ID[u].defense * h.effective(u) for u in h.troops if u in TROOP_BY_ID)
        return min(MAX_DEFENSE_BONUS, raw * self._effect_mult(h))

    def escort_multiplier(self, site_id: str) -> float:
        """Caravan ambush-risk multiplier from Outriders escorting this fort's linked routes."""
        n = self.count(site_id, "outrider")
        if n <= 0:
            return 1.0
        return max(OUTRIDER_ESCORT_FLOOR, 1.0 - OUTRIDER_ESCORT_STEP * n)

    def raid_relief(self, site_id: str) -> float:
        """Hourly `raid_pressure` reduction from the garrison."""
        h = self.forts.get(site_id)
        return 0.0 if h is None else min(3.0, 0.4 * h.total_troops)

    def toll_estimate(self, site_id: str, tier: int, prosperity: float, frontline_tier: str) -> float:
        return toll_per_hour(tier, prosperity, frontline_tier, self.count(site_id, "outrider"))

    def live_roster(self, site_id: str, max_n: int = LIVE_TROOP_SLOTS) -> list[tuple[str, int]]:
        """`[(unit_id, idx), ...]` of the troops who ride out to a live skirmish (front line first)."""
        h = self.forts.get(site_id)
        if h is None:
            return []
        out: list[tuple[str, int]] = []
        for u in LIVE_PRIORITY:
            for i in range(h.count(u)):
                if len(out) >= max_n:
                    return out
                out.append((u, i))
        return out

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
        h = FortHolding(site_id=site_id, serial=max(1, int(serial)))
        self.forts[site_id] = h
        return h

    def hire(self, site_id: str, unit_id: str, tier: int) -> tuple[bool, str]:
        ok, why = self.hire_check(site_id, unit_id, tier)
        if not ok:
            return False, why
        h = self.forts[site_id]
        spec = TROOP_BY_ID[unit_id]
        h.treasury -= spec.hire_copper
        h.troops[unit_id] = h.count(unit_id) + 1
        h.note(f"Hired a {spec.name} ({spec.hire_copper}c).")
        return True, f"Hired a {spec.name} for {spec.hire_copper}c from the treasury (+{spec.wage_copper}c weekly wages)."

    def dismiss(self, site_id: str, unit_id: str) -> tuple[bool, str]:
        h = self.forts.get(site_id)
        spec = TROOP_BY_ID.get(unit_id)
        if h is None or spec is None or h.count(unit_id) <= 0:
            return False, "No such troop to dismiss."
        h.lose_weakest(unit_id)
        h.note(f"Dismissed a {spec.name}.")
        return True, f"Dismissed a {spec.name}. No refund; their wages stop."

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
                  under_attack: bool = False) -> None:
        """One in-game hour for one chartered fort: tolls in, refits (not `under_attack`), payday countdown, desertion
        on a shortfall."""
        h = self.forts.get(site_id)
        if h is None:
            return
        h.toll_accum += toll_per_hour(tier, prosperity, frontline_tier, h.count("outrider"))
        whole = int(h.toll_accum)
        if whole > 0:
            h.toll_accum -= whole
            room = MAX_TREASURY - h.treasury
            h.treasury += min(whole, max(0, room))
            h.lifetime_tolls += whole
        h.sapper_hours += 1.0 if h.count("sapper") > 0 else 0.0
        if not under_attack:
            self._refit(h, site_name)
        h.wage_hours_left -= 1.0
        if h.wage_hours_left > 0.0:
            return
        h.wage_hours_left = WAGE_PERIOD_HOURS
        bill = h.wage_bill()
        if bill <= 0:
            return
        deserted: list[str] = []
        while h.wage_bill() > h.treasury and h.total_troops > 0:
            worst = max((u for u in h.troops if h.count(u) > 0), key=lambda u: TROOP_BY_ID[u].wage_copper)
            h.lose_weakest(worst)
            deserted.append(TROOP_BY_ID[worst].name)
        paid = h.wage_bill()
        h.treasury -= paid
        h.lifetime_wages += paid
        if deserted:
            who = ", ".join(deserted[:3]) + (f" and {len(deserted) - 3} more" if len(deserted) > 3 else "")
            line = f"Unpaid at {site_name}: {who} deserted the garrison (treasury short of {bill}c)."
            h.note(f"Payday short: {len(deserted)} deserted.")
            self._chronicle.append(line)
            self._events.append({"kind": "deserted", "site_id": site_id, "text": line})
        elif paid > 0:
            h.note(f"Paid {paid}c weekly wages.")
            self._chronicle.append(f"The garrison at {site_name} drew its weekly pay ({paid}c) from the fort treasury.")

    def _refit(self, h: FortHolding, site_name: str) -> None:
        """One hour of refitting: every `REFIT_PERIOD_HOURS` each weakened regiment regains 1 strength."""
        if not h.wounds:
            h.refit_hours = 0.0
            return
        h.refit_hours += 1.0
        if h.refit_hours < REFIT_PERIOD_HOURS:
            return
        h.refit_hours = 0.0
        medic = h.count("medic") > 0
        for u in [u for u in LIVE_PRIORITY if u in h.wounds]:
            cost = refit_cost(u, medic)
            vals = h.strengths(u)
            for i, s in enumerate(vals):
                if s < FULL_STRENGTH and h.treasury - cost >= h.wage_bill():
                    h.treasury -= cost
                    vals[i] = s + 1
            h.set_strengths(u, vals)
        if not h.wounds:
            h.note("The garrison is back to full strength.")
            self._chronicle.append(f"The garrison at {site_name} is back to full strength.")

    # --- War Table raids ----------------------------------------------------------------------------------
    def apply_battle(self, site_id: str, site_name: str, fielded: dict[str, list[int]], key: str) -> list[str]:
        """Write a won War Table raid back. `fielded[unit_id]` is each fielded regiment's final strength, in
        `strengths()` order (0 = destroyed). Returns report lines."""
        h = self.forts.get(site_id)
        if h is None:
            return []
        chance = DESTROYED_LOSS_CHANCE_MEDIC if h.count("medic") > 0 else DESTROYED_LOSS_CHANCE
        lost: list[str] = []
        regrouped = 0
        for u, finals in fielded.items():
            have = h.strengths(u)
            after: list[int] = []
            for i, s in enumerate(finals[:len(have)]):
                if s <= 0:
                    if _roll(f"destroyed|{site_id}|{key}|{u}|{i}") < chance:
                        lost.append(TROOP_BY_ID[u].name)
                        continue
                    s = CADRE_STRENGTH
                    regrouped += 1
                after.append(s)
            h.set_strengths(u, after + have[len(finals):])
        out = []
        if lost:
            who = ", ".join(lost)
            out.append(f"Lost for good: {who}.")
            h.note(f"Lost in battle: {who}.")
            self._chronicle.append(f"The garrison at {site_name} held, but lost: {who}.")
        if regrouped:
            out.append(f"{regrouped} shattered regiment{'s' if regrouped != 1 else ''} regrouped at strength {CADRE_STRENGTH}.")
        if h.wounds:
            out.append(f"Refitting the garrison will cost the treasury {h.refit_bill()}c.")
        return out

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
                    h.lose_weakest(u)
                    to.set_strengths(u, to.strengths(u) + [s])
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
        chance = 0.35 * (0.5 if h.count("medic") > 0 else 1.0)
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

    def forfeit(self, site_id: str, site_name: str) -> str | None:
        """The fort fell or changed hands: the charter is void, treasury and troops are lost (no refund)."""
        h = self.forts.pop(site_id, None)
        if h is None:
            return None
        lost_troops = h.total_troops
        line = (
            f"{site_name} has fallen. Your Warden's Charter is void: the treasury ({h.treasury}c) "
            f"and {lost_troops} garrison troop{'s' if lost_troops != 1 else ''} are lost."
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
        return {"f": {sid: h.to_dict() for sid, h in self.forts.items()}, "n": int(self._serial)}

    def load_dict(self, data: Any, valid_sites: set[str] | frozenset[str] | None = None) -> None:
        self.forts = {}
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
