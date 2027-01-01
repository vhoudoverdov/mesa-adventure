"""Background NPC trade simulation: virtual gathering, crafting, trading and drifting prices.

Zero GPU / entity cost. The whole market is ~9 floats of stock + 9 price indices advanced in continuous in-game
steps by `EmergenceManager.tick_game_hours` (staggered micro-ticks with zero frame-time bursts).

Supply chain (all actors are named townsfolk / explorers who already exist; none are spawned):

    gatherers (explorers)  -> ore, herbs, fish, hides                (raw, perishable herbs/fish)
    tanners and trappers   -> hides          => armor
    smiths                 -> ore            => steel
    Garrick / Toren / Vespera -> steel/ore   => arms / armor / charms (what their Faire racks sell)
    apothecaries           -> herbs          => tonics
    alchemists             -> herbs + ore    => elixirs (brewed potions, vials, catalysts; the player's Alchemy)
    cooks / innkeeper      -> fish + herbs   => meals
    townsfolk (population) -> consume arms, armor, charms, tonics, elixirs, meals every hour

Each good has a stock level and a price index (1.0 = the fair `core.economy` price). Scarcity pushes the target
index up, glut pushes it down, and the index chases its target slowly so prices *drift* over in-game hours/days
instead of jumping. Producers respond to price (dear goods get produced more) and the population buys less when
goods are dear, so the loop is self-correcting. Rare shocks (rockslide, bumper harvest, garrison muster, ...) push
a single good for 10-20 in-game hours; they are the only things worth a rumor and are never toasted.

Ecology (`core.ecology`, optional `MarketSim.ecology`): gatherers' output scales with the live ore/herb/fish pools and
is drawn back out of them; seasons and road safety scale crafters, and winter/autumn/spring scale demand.

Every actor carries a purse: Faire merchants use their real `TownsfolkNPC.purse` (`bind_purse`), everyone else the
`NPCMentalState.purse_copper` already used by tavern dice. Input costs come out of purses (a broke smith buys
less ore, so ore backs up and gets cheaper) and revenue goes in; purses mean-revert toward a baseline so a merchant
you drained with loot restocks over a few in-game days.

The player is a participant: selling loot adds to a good's stock (and depresses its price), buying removes it.
`core.economy.set_price_index_provider(market.price_multiplier_for_item)` makes vendors charge/pay the live index.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Callable

GOODS: tuple[str, ...] = ("ore", "herbs", "fish", "hides", "wood", "steel", "tonics", "elixirs", "meals", "arms", "armor", "charms")

GOOD_LABEL: dict[str, str] = {
    "ore": "ore",
    "herbs": "wild herbs",
    "fish": "fresh fish",
    "hides": "raw hides",
    "wood": "cut timber",
    "steel": "forged steel",
    "tonics": "potions and tonics",
    "elixirs": "brewed elixirs and reagents",
    "meals": "hot meals",
    "arms": "weapons",
    "armor": "armor",
    "charms": "charms and trinkets",
}

PLURAL_GOODS: frozenset[str] = frozenset({"herbs", "hides", "tonics", "elixirs", "meals", "arms", "charms"})


def good_is_plural(good: str) -> bool:
    """Return True when `GOOD_LABEL[good]` takes plural verb agreement (`are`/`have`/`cost`)."""
    return good in PLURAL_GOODS

# Fair wholesale copper per unit (scaled to the post-#295 economy) - only used for purse bookkeeping.
GOOD_BASE_COPPER: dict[str, int] = {
    "ore": 40, "herbs": 28, "fish": 32, "hides": 55, "wood": 38, "steel": 150, "tonics": 120, "elixirs": 170,
    "meals": 70, "arms": 900, "armor": 1100, "charms": 600,
}
# Equilibrium stock, per-hour spoilage (fraction of stock), and the population's baseline hourly demand.
GOOD_TARGET: dict[str, float] = {
    "ore": 60.0, "herbs": 60.0, "fish": 60.0, "hides": 30.0, "wood": 36.0, "steel": 40.0, "tonics": 40.0, "elixirs": 32.0,
    "meals": 50.0, "arms": 30.0, "armor": 30.0, "charms": 24.0,
}
GOOD_SPOILAGE: dict[str, float] = {"herbs": 0.015, "fish": 0.03, "meals": 0.02}
GOOD_DEMAND: dict[str, float] = {"tonics": 1.7, "elixirs": 1.8, "meals": 3.4, "arms": 0.95, "armor": 1.95, "charms": 0.58}  # armor: four more outfitters (`assets/npcs/vendors.py`) share the shoppers
# Raw gathering verb per good, used in explorer remarks.
_GATHER_VERB: dict[str, str] = {"ore": "swinging a pick", "herbs": "filling a basket", "fish": "working a line", "hides": "skinning a catch", "wood": "felling timber"}

# Stock delivered per unit of raw gathering. Tuned so ore / herbs / fish average ~1.0x fair over many seeds
# (`tools/sim_economy.py`); purses and ecology draw are unaffected.
RAW_YIELD: dict[str, float] = {"ore": 1.1, "herbs": 1.32, "fish": 1.06, "hides": 1.15, "wood": 1.15}

INDEX_MIN = 0.6
INDEX_MAX = 1.9
INDEX_NOTABLE = 0.08        # |index - 1| worth mentioning in passing
INDEX_FOLLOW = 0.15         # fraction of the gap to the target index closed per in-game hour
PURSE_RECOVERY = 0.012      # fraction of the gap to baseline restored per hour (guild credit / stall trade)
PURSE_CAP_MULT = 2.5
MAX_STEPS_PER_TICK = 72

# handle -> (good, units gathered per hour). Handles match `core.emergence` / `assets.npcs.mmo_sim` rosters.
# Prices depend on each good's total (ore 4.30, herbs 6.65, fish 3.60, hides 0.74, wood 0.70): a new gatherer takes a
# share from the others instead of adding supply (`tests/test_market.py`).
GATHERERS: dict[str, tuple[str, float]] = {
    "iron_bram": ("ore", 0.82), "caldera_nora": ("ore", 0.68), "badlands_kade": ("ore", 0.68),
    "mesa_milo": ("ore", 0.56), "cactus_jack": ("ore", 0.49), "copper_dagna": ("ore", 0.60),
    "ember_idris": ("ore", 0.47),
    "fen_fiona": ("herbs", 0.86), "spore_sylvie": ("herbs", 0.86), "taiga_astrid": ("herbs", 0.74),
    "prairie_wren": ("herbs", 0.74), "prairie_finn": ("herbs", 0.66), "briar_wren": ("herbs", 0.74),
    "sunset_sam": ("herbs", 0.58), "glimmer_odette": ("herbs", 0.80), "canyon_yara": ("herbs", 0.67),
    "trout_wizard": ("fish", 0.58), "shiny_hunter99": ("fish", 0.43), "dock_gremlin": ("fish", 0.50),
    "frost_pip": ("fish", 0.43), "coral_claire": ("fish", 0.65), "bog_barnaby": ("fish", 0.50),
    "tidepool_remy": ("fish", 0.51),
    "taiga_tor": ("hides", 0.20), "watch_garrick": ("hides", 0.15), "wyrd_gideon": ("hides", 0.15),
    "dusty_marisol": ("hides", 0.13), "summit_kofi": ("hides", 0.11),
    "forest_rowan": ("wood", 0.24), "pine_lofi": ("wood", 0.20), "thornwood_maeve": ("wood", 0.15),
    "ashen_tobias": ("wood", 0.11),
}
# Hourly living costs per gatherer (copper). Scaled with the rates above so purses still hover near baseline.
GATHERER_UPKEEP: float = 4.8


@dataclass(frozen=True)
class Crafter:
    actor: str                       # npc_id (purse owner)
    name: str                        # how neighbours refer to them
    inputs: tuple[tuple[str, float], ...]
    output: str
    rate: float                      # output units per hour at index 1.0
    biome: str = ""                  # home biome: herb inputs are foraged there, so the crafter draws its ecology pool


CRAFTERS: tuple[Crafter, ...] = (
    Crafter("smith_toren", "smith_toren", (("ore", 3.04),), "steel", 2.1),
    Crafter("tavern_patron_doran", "Doran", (("ore", 1.17),), "steel", 0.82),
    Crafter("merchant_garrick", "Master Garrick", (("steel", 1.3), ("wood", 0.35)), "arms", 1.1),
    Crafter("merchant_toren", "Toren", (("steel", 1.3), ("wood", 0.20)), "armor", 1.0),
    Crafter("merchant_vespera", "Vespera", (("ore", 0.8),), "charms", 0.65),
    Crafter("merchant_mireille", "Mireille", (("herbs", 1.05),), "tonics", 1.5),
    Crafter("tavern_patron_sable", "Sable", (("herbs", 0.5),), "tonics", 0.5),
    # Alchemists: herbs plus a little ground ore (catalysts) become brewed elixirs.
    Crafter("merchant_mireille", "Mireille", (("herbs", 0.65), ("ore", 0.3)), "elixirs", 0.8),
    Crafter("hermit_halvar", "Halvar", (("herbs", 0.4),), "elixirs", 0.45),
    Crafter("baker_marta", "baker_marta", (("herbs", 0.65),), "meals", 1.3),
    Crafter("tavern_innkeeper", "Bramwell", (("fish", 1.5), ("herbs", 0.35), ("wood", 0.25)), "meals", 2.2),
    Crafter("tavern_patron_tomas", "Tomas", (("fish", 0.9),), "meals", 0.8),
)

# Newer vendors (`assets/npcs/vendors.py`) declare their own crafting role, so a profile is all a vendor needs.
def _vendor_crafters() -> tuple[Crafter, ...]:
    from assets.npcs.vendors import iter_profiles

    return tuple(
        Crafter(p.vendor_id, p.display_name or p.vendor_id, p.craft_inputs, p.good, p.craft_rate, p.home_biome)
        for p in iter_profiles() if p.craft_rate > 0.0 and p.craft_inputs
    )


CRAFTERS = CRAFTERS + _vendor_crafters()
_VENDOR_IDS = frozenset(__import__("assets.npcs.vendors", fromlist=["VENDOR_PROFILES"]).VENDOR_PROFILES)

# Purse owners that are Faire/overworld `TownsfolkNPC` instances or tavern/virtual states.
_MERCHANT_FOCUS: dict[str, tuple[str, str | None]] = {
    # npc_id -> (good they sell, main input good)
    "merchant_garrick": ("arms", "steel"),
    "merchant_toren": ("armor", "steel"),
    "merchant_orin": ("arms", "ore"),
    "merchant_mireille": ("tonics", "herbs"),
    "merchant_vespera": ("charms", "ore"),
    "merchant_vane": ("arms", None),
    "hermit_halvar": ("tonics", "herbs"),
    "tavern_innkeeper": ("meals", "fish"),
}
for _vp in __import__("assets.npcs.vendors", fromlist=["iter_profiles"]).iter_profiles():
    _MERCHANT_FOCUS.setdefault(_vp.vendor_id, (_vp.good, _vp.craft_inputs[0][0] if _vp.craft_inputs else None))


@dataclass(frozen=True)
class MarketEvent:
    event_id: str
    good: str
    kind: str          # "supply" (production multiplier) | "demand" (consumption multiplier)
    mult: float
    cause: str         # lowercase clause: "a rockslide ... has choked off the ore carts"


EVENT_CATALOG: tuple[MarketEvent, ...] = (
    MarketEvent("ore_rockslide", "ore", "supply", 0.35, "a rockslide in the Dwarven Mountains choked off the ore carts"),
    MarketEvent("ore_rich_seam", "ore", "supply", 1.9, "miners struck a rich seam up at Ironpeak Minehead"),
    MarketEvent("herb_bloom", "herbs", "supply", 1.9, "a bumper bloom has foragers hauling in full baskets"),
    MarketEvent("herb_blight", "herbs", "supply", 0.4, "a creeping blight withered half the herb patches"),
    MarketEvent("fish_run", "fish", "supply", 1.9, "a silver run of fish is crowding the Coral Cove piers"),
    MarketEvent("fish_squalls", "fish", "supply", 0.35, "squalls have kept the boats and anglers off the water"),
    MarketEvent("pelt_haul", "hides", "supply", 1.9, "trappers came down from the taiga with sledges piled with pelts"),
    MarketEvent("deep_snow", "hides", "supply", 0.4, "deep snow has kept the trappers off their lines"),
    MarketEvent("timber_windfall", "wood", "supply", 1.85, "a windstorm in the Dark Forest left seasoned timber stacked along the road"),
    MarketEvent("logjam_flood", "wood", "supply", 0.4, "a river logjam stalled the timber wains coming out of the taiga"),
    MarketEvent("steel_caravan", "steel", "supply", 1.9, "a dwarven caravan just unloaded ingots at Crownwatch"),
    MarketEvent("road_bandits", "tonics", "supply", 0.45, "bandits on the Dark Forest road stalled the apothecary wagons"),
    MarketEvent("garrison_muster", "arms", "demand", 2.3, "the Crownwatch garrison is mustering and buying blades by the crate"),
    MarketEvent("escort_order", "armor", "demand", 2.3, "the Crownwatch Escorts ordered a wagonload of plate for the forest road"),
    MarketEvent("faire_festival", "charms", "demand", 2.4, "festival crowds at the Grand Merchant Faire are snapping up charms"),
    MarketEvent("harvest_feast", "meals", "demand", 2.0, "a harvest feast has every hearth in the valley cooking double"),
    MarketEvent("plague_scare", "tonics", "demand", 2.2, "a fever scare has everyone stocking up on tonics"),
    MarketEvent("elixir_rush", "elixirs", "demand", 2.1, "word of a cursed crypt has delvers buying wards and elixirs by the crate"),
    MarketEvent("stillroom_fire", "elixirs", "supply", 0.4, "a stillroom fire at the apothecary row cut the elixir brewing short"),
    MarketEvent("spirit_glut", "elixirs", "supply", 1.8, "a cask of cheap distilled spirit flooded the alchemists' stalls"),
)
_EVENT_BY_ID: dict[str, MarketEvent] = {e.event_id: e for e in EVENT_CATALOG}


@dataclass
class GoodState:
    stock: float
    index: float = 1.0


@dataclass
class ActiveEvent:
    event_id: str
    hours_left: float


def good_for_item(item: Any) -> str | None:
    """Map an `Item` / `InventoryItem` to the traded good whose price index applies to it (None = untraded)."""
    cat = str(getattr(item, "category", "") or "").lower()
    sub = str(getattr(item, "subtype", "") or "").lower()
    if cat in ("weapon", "ammo"):
        return "arms"
    if cat in ("armor", "shield"):
        return "armor"
    if cat == "trinket":
        return "charms"
    if cat == "consumable":
        if sub == "dish":
            return "meals"
        if sub == "alchemy_potion":
            return "elixirs"
        if sub == "forgecraft":
            return "steel"
        return "tonics"
    if sub == "hide":
        return "hides"
    if sub == "wood":
        return "wood"
    if sub in ("ore", "mineral", "gem"):
        return "ore"
    if cat == "ingredient":
        return "elixirs" if sub == "reagent" else ("fish" if sub == "fish" else "herbs")
    return None


def _pct(index: float) -> int:
    return int(round(abs(index - 1.0) * 100.0))


class MarketSim:
    """Hourly virtual economy. Owned by `EmergenceManager` (`emergence.market`) and persisted with it."""

    def __init__(self, rng: random.Random | None = None, state_getter: Callable[[str], Any] | None = None) -> None:
        self.rng = rng or random.Random()
        self._state_getter = state_getter          # npc_id -> NPCMentalState (purse_copper)
        self.goods: dict[str, GoodState] = {g: GoodState(stock=GOOD_TARGET[g]) for g in GOODS}
        self.events: list[ActiveEvent] = []
        self._currencies: dict[str, Any] = {}      # npc_id -> Currency (real merchant purses)
        self._baseline: dict[str, int] = {}
        self._hour_accum: float = 0.0
        self._event_accum: float = 0.0
        self.player_net_units: dict[str, float] = {g: 0.0 for g in GOODS}
        self.ecology: Any = None                   # `core.ecology.EcologySim` (season + overhunting); None = neutral
        self._virtual_gather_received: dict[str, float] = {"ore": 0.0, "herbs": 0.0, "fish": 0.0, "hides": 0.0, "wood": 0.0}

    # --- purses ---------------------------------------------------------------------------------------------
    def bind_purse(self, npc_id: str, currency: Any, baseline: int | None = None) -> None:
        """Attach a real NPC `Currency` so the sim moves the same coins the player trades against."""
        self._currencies[npc_id] = currency
        self._baseline[npc_id] = int(baseline if baseline is not None else getattr(currency, "total_copper", 0))

    def bound_purses(self) -> dict[str, int]:
        """`npc_id -> copper` for every bound merchant purse (for `PlayerProfile.npc_purses` persistence)."""
        return {nid: int(cur.total_copper) for nid, cur in self._currencies.items()}

    def _baseline_for(self, actor: str) -> int:
        base = self._baseline.get(actor)
        if base is None:
            base = 900 if (actor.startswith(("tavern_", "merchant_")) or actor in _VENDOR_IDS) else 450
            self._baseline[actor] = base
        return base

    def purse_of(self, actor: str) -> int:
        cur = self._currencies.get(actor)
        if cur is not None:
            return int(cur.total_copper)
        st = self._state_getter(actor) if self._state_getter is not None else None
        return int(getattr(st, "purse_copper", 0)) if st is not None else 0

    def _pay(self, actor: str, delta: float) -> None:
        cur = self._currencies.get(actor)
        cap = int(self._baseline_for(actor) * PURSE_CAP_MULT)
        if cur is not None:
            cur.total_copper = max(0, min(cap, int(cur.total_copper) + int(round(delta))))
            return
        st = self._state_getter(actor) if self._state_getter is not None else None
        if st is not None:
            st.purse_copper = max(0, min(cap, int(st.purse_copper) + int(round(delta))))

    def _recover(self, actor: str) -> None:
        gap = self._baseline_for(actor) - self.purse_of(actor)
        if gap:
            self._pay(actor, gap * PURSE_RECOVERY)

    # --- price access ---------------------------------------------------------------------------------------
    def index(self, good: str) -> float:
        st = self.goods.get(good)
        return st.index if st is not None else 1.0

    def price_multiplier_for_item(self, item: Any) -> float:
        good = good_for_item(item)
        return self.index(good) if good else 1.0

    def note_player_trade(self, item: Any, quantity: int, sold_by_player: bool) -> None:
        """The player's own trades move the market: selling adds stock (cheaper), buying removes it (dearer)."""
        good = good_for_item(item)
        if good is None:
            return
        qty = max(1, int(quantity))
        units = float(qty) if not getattr(item, "stackable", False) else max(1.0, qty * 0.15)
        st = self.goods[good]
        delta = units if sold_by_player else -units
        st.stock = max(0.0, min(GOOD_TARGET[good] * 4.0, st.stock + delta))
        self.player_net_units[good] += delta

    def add_stock(self, good: str, units: float) -> None:
        """An NPC side story delivered (or took) `units` of `good` outside the hourly gather / craft loop."""
        st = self.goods[good]
        st.stock = max(0.0, min(GOOD_TARGET[good] * 4.0, st.stock + float(units)))

    # --- simulation -----------------------------------------------------------------------------------------
    def _active(self, good: str, kind: str) -> float:
        m = 1.0
        for ev in self.events:
            spec = _EVENT_BY_ID.get(ev.event_id)
            if spec is not None and spec.good == good and spec.kind == kind:
                m *= spec.mult
        return m

    def event_for(self, good: str) -> MarketEvent | None:
        for ev in self.events:
            spec = _EVENT_BY_ID.get(ev.event_id)
            if spec is not None and spec.good == good:
                return spec
        return None

    def tick_hours(self, dt_game_hours: float) -> list[str]:
        """Advance the market; returns cause lines for newly started shocks (callers must NOT toast them)."""
        if dt_game_hours <= 0.0:
            return []
        self._hour_accum += dt_game_hours
        steps = min(MAX_STEPS_PER_TICK, int(self._hour_accum))
        if steps <= 0:
            return []
        self._hour_accum = 0.0 if steps >= MAX_STEPS_PER_TICK else self._hour_accum - steps
        started: list[str] = []
        for _ in range(steps):
            self._step_hour()
            self._event_accum += 1.0
            if self._event_accum >= 6.0:
                self._event_accum = 0.0
                ev = self._maybe_start_event()
                if ev is not None:
                    started.append(ev.cause)
        return started

    def receive_virtual_gather(self, good: str, raw_units: float, biome: str | None = None) -> float:
        """Accept a staggered raw-good gather contribution from `VirtualExplorerSim`."""
        st = self.goods.get(good)
        if st is None or raw_units <= 0.0:
            return 0.0
        out = raw_units * self._active(good, "supply") * (st.index ** 0.6)
        eco = self.ecology
        if eco is not None:
            out *= eco.supply_mult(good)
            eco.note_npc_harvest(good, out, biome=biome)
        st.stock = min(GOOD_TARGET[good] * 4.0, st.stock + out * RAW_YIELD.get(good, 1.0))
        if good in self._virtual_gather_received:
            self._virtual_gather_received[good] += out
        return out

    def _step_hour(self) -> None:
        """One market hour: expire shocks, add gathered supply, consume demand and move prices."""
        rng = self.rng
        g = self.goods
        # Expire shocks.
        for ev in self.events:
            ev.hours_left -= 1.0
        self.events = [ev for ev in self.events if ev.hours_left > 0.0]

        eco = self.ecology
        # 1. Gatherers bring in raw goods (price-responsive) and are paid wholesale. When the unified virtual
        # explorer pool contributed staggered gathers during this hour, scale the named LOD 1 gatherers to their
        # 20% share so total raw supply stays calibrated around equilibrium.
        from core.virtual_explorers import VIRTUAL_SUPPLY_SHARE

        v_recv = self._virtual_gather_received
        for handle, (good, rate) in GATHERERS.items():
            share = (1.0 - VIRTUAL_SUPPLY_SHARE) if v_recv.get(good, 0.0) > 0.0 else 1.0
            out = rate * share * self._active(good, "supply") * (g[good].index ** 0.6) * rng.uniform(0.7, 1.3)
            if eco is not None:
                out *= eco.supply_mult(good)
                eco.note_npc_harvest(good, out)
            g[good].stock += out * RAW_YIELD.get(good, 1.0)
            self._pay(handle, out * GOOD_BASE_COPPER[good] * g[good].index * 0.35 - GATHERER_UPKEEP * share)
            self._recover(handle)
        self._virtual_gather_received = {"ore": 0.0, "herbs": 0.0, "fish": 0.0, "hides": 0.0, "wood": 0.0}

        # 2. Crafters turn inputs into products, limited by stock on hand and by what their purse can afford.
        for cr in CRAFTERS:
            want = cr.rate * self._active(cr.output, "supply") * (g[cr.output].index ** 0.6) * rng.uniform(0.85, 1.15)
            if eco is not None:
                want *= eco.supply_mult(cr.output)
            cost_per_unit = 0.0
            frac = 1.0
            for in_good, per_out in cr.inputs:
                need = per_out / cr.rate * want
                frac = min(frac, g[in_good].stock / need if need > 0.0 else 1.0)
                cost_per_unit += (per_out / cr.rate) * GOOD_BASE_COPPER[in_good] * g[in_good].index * 0.75
            if frac <= 0.0:
                self._recover(cr.actor)
                continue
            made = want * min(1.0, frac)
            cost = cost_per_unit * made
            purse = self.purse_of(cr.actor)
            if cost > purse:
                made *= purse / cost if cost > 0.0 else 0.0
                cost = float(purse)
            for in_good, per_out in cr.inputs:
                used = per_out / cr.rate * made
                g[in_good].stock = max(0.0, g[in_good].stock - used)
                if eco is not None and cr.biome and in_good == "herbs":
                    eco.note_npc_harvest(in_good, used, biome=cr.biome)
            g[cr.output].stock += made
            self._pay(cr.actor, made * GOOD_BASE_COPPER[cr.output] * g[cr.output].index * 0.9 - cost)
            self._recover(cr.actor)

        # 3. The population consumes finished goods (less when dear); perishables spoil.
        for good, base in GOOD_DEMAND.items():
            use = base * self._active(good, "demand") * (g[good].index ** -0.6) * rng.uniform(0.85, 1.15)
            if eco is not None:
                use *= eco.demand_mult(good)
            g[good].stock = max(0.0, g[good].stock - use)
        for good, st in g.items():
            spoil = GOOD_SPOILAGE.get(good, 0.0)
            if spoil:
                st.stock *= 1.0 - spoil
            st.stock = min(st.stock, GOOD_TARGET[good] * 4.0)

        # 4. Prices chase scarcity.
        for good, st in g.items():
            ratio = max(st.stock, 0.2 * GOOD_TARGET[good]) / GOOD_TARGET[good]
            target = max(INDEX_MIN, min(INDEX_MAX, ratio ** -0.55))
            st.index += (target - st.index) * INDEX_FOLLOW + rng.uniform(-0.006, 0.006)
            st.index = max(INDEX_MIN, min(INDEX_MAX, st.index))

    def _maybe_start_event(self) -> MarketEvent | None:
        if len(self.events) >= 2 or self.rng.random() > 0.22:
            return None
        busy = {_EVENT_BY_ID[e.event_id].good for e in self.events if e.event_id in _EVENT_BY_ID}
        pool = [e for e in EVENT_CATALOG if e.good not in busy]
        if not pool:
            return None
        spec = self.rng.choice(pool)
        self.events.append(ActiveEvent(spec.event_id, self.rng.uniform(10.0, 20.0)))
        return spec

    # --- talk -----------------------------------------------------------------------------------------------
    def _reason(self, good: str, input_good: str | None, dear: bool) -> str:
        ev = self.event_for(good)
        if ev is not None:
            return ev.cause
        if input_good:
            ev_in = self.event_for(input_good)
            idx_in = self.index(input_good)
            have_in = "have" if good_is_plural(input_good) else "has"
            if dear and idx_in >= 1.0 + INDEX_NOTABLE:
                return ev_in.cause if ev_in is not None else f"{GOOD_LABEL[input_good]} {have_in} been hard to come by"
            if not dear and idx_in <= 1.0 - INDEX_NOTABLE:
                return f"{GOOD_LABEL[input_good]} {have_in} been cheap to come by"
        return "the market is thin on them" if dear else "the market is flooded with them"

    def notable_goods(self) -> list[tuple[str, float]]:
        out = [(g, st.index) for g, st in self.goods.items() if abs(st.index - 1.0) >= INDEX_NOTABLE]
        out.sort(key=lambda t: -abs(t[1] - 1.0))
        return out

    def sample_market_rumor(self, rng: random.Random | None = None) -> str | None:
        """One passing remark about a notably dear or cheap good (None while prices are quiet)."""
        notable = self.notable_goods()
        if not notable:
            return None
        r = rng or self.rng
        good, idx = r.choice(notable[:4])
        label = GOOD_LABEL[good]
        be = "are" if good_is_plural(good) else "is"
        ev = self.event_for(good)
        if idx > 1.0:
            base = f"{label} {be} fetching about {_pct(idx)}% over the usual price"
            return f"{base} since {ev.cause}" if ev is not None else base
        base = f"{label} {be} going for about {_pct(idx)}% under the usual price"
        return f"{base} since {ev.cause}" if ev is not None else base

    def remark_for(self, npc_id: str, rng: random.Random | None = None) -> str | None:
        """A first-person remark from an explorer/crafter about their own trade (None if nothing notable)."""
        r = rng or self.rng
        gat = GATHERERS.get(npc_id)
        if gat is not None:
            good = gat[0]
            idx = self.index(good)
            label = GOOD_LABEL[good]
            plural = good_is_plural(good)
            be = "are" if plural else "is"
            recover = "they recover" if plural else "it recovers"
            if idx >= 1.0 + INDEX_NOTABLE:
                return r.choice((
                    f"{label} {be} fetching {_pct(idx)}% over the usual price lately—good time to be {_GATHER_VERB[good]}.",
                    f"every buyer wants {label} right now; I'm holding my bundle for a better offer.",
                ))
            if idx <= 1.0 - INDEX_NOTABLE:
                return r.choice((
                    f"can barely give away my {label} lately—the market's flooded.",
                    f"{label} {be} down {_pct(idx)}% at the stalls, so I'm not selling until {recover}.",
                ))
            purse = self.purse_of(npc_id)
            if purse > self._baseline_for(npc_id) * 1.6:
                return "good week at market—my purse is finally heavy."
            if purse < self._baseline_for(npc_id) * 0.08:
                return "coin's tight this week; I'll sell whatever I dig up at the next stall."
            return None
        for cr in CRAFTERS:
            if cr.actor == npc_id or npc_id.startswith(cr.actor):
                for in_good, _ in cr.inputs:
                    idx = self.index(in_good)
                    in_be = "are" if good_is_plural(in_good) else "is"
                    out_cost = "cost" if good_is_plural(cr.output) else "costs"
                    if idx >= 1.0 + INDEX_NOTABLE:
                        return f"{GOOD_LABEL[in_good]} {in_be} dear right now ({_pct(idx)}% over), so my {GOOD_LABEL[cr.output]} {out_cost} more to make."
                    if idx <= 1.0 - INDEX_NOTABLE:
                        return f"{GOOD_LABEL[in_good]} {in_be} cheap right now, which makes {GOOD_LABEL[cr.output]} a bargain to make."
                return None
        return None

    def npc_aside(self, npc_id: str, rng: random.Random | None = None) -> str | None:
        """Townsfolk talk about prices unprompted: Faire merchants, the innkeeper, and the librarians' ledgers."""
        r = rng or self.rng
        if npc_id.startswith("lib_"):
            notable = self.notable_goods()
            if not notable:
                return None
            dear = [g for g, i in notable if i > 1.0]
            cheap = [g for g, i in notable if i < 1.0]
            parts = []
            if dear:
                d_g = dear[0]
                d_have = "have" if good_is_plural(d_g) else "has"
                parts.append(f"{GOOD_LABEL[d_g]} {d_have} climbed {_pct(self.index(d_g))}%")
            if cheap:
                c_g = cheap[0]
                c_have = "have" if good_is_plural(c_g) else "has"
                parts.append(f"{GOOD_LABEL[c_g]} {c_have} slipped {_pct(self.index(c_g))}%")
            return "The trade ledgers show " + " while ".join(parts) + " against the usual price."
        focus = _MERCHANT_FOCUS.get(npc_id)
        if focus is None:
            return None
        sells, inp = focus
        idx = self.index(sells)
        label = GOOD_LABEL[sells]
        sells_be = "are" if good_is_plural(sells) else "is"
        if idx >= 1.0 + INDEX_NOTABLE:
            return f"I've had to mark my {label} up about {_pct(idx)}%—{self._reason(sells, inp, True)}."
        if idx <= 1.0 - INDEX_NOTABLE:
            return f"My {label} {sells_be} running about {_pct(idx)}% cheaper than usual—{self._reason(sells, inp, False)}."
        if npc_id in self._currencies and self.purse_of(npc_id) < self._baseline_for(npc_id) * 0.2:
            return r.choice((
                "Coin is tight at my stall today—I can't afford to pay full price for your wares.",
                "My purse is nearly empty; sell me small things now and bring the rest back tomorrow.",
            ))
        return None

    # --- persistence ----------------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "goods": {g: [round(s.stock, 2), round(s.index, 4)] for g, s in self.goods.items()},
            "events": [[e.event_id, round(e.hours_left, 2)] for e in self.events],
            "hour_accum": round(self._hour_accum, 3),
            "event_accum": round(self._event_accum, 3),
        }

    def load_dict(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        raw = data.get("goods")
        if isinstance(raw, dict):
            for g, pair in raw.items():
                if g in self.goods and isinstance(pair, (list, tuple)) and len(pair) == 2:
                    try:
                        stock, idx = float(pair[0]), float(pair[1])
                    except (TypeError, ValueError):
                        continue
                    self.goods[g].stock = max(0.0, min(GOOD_TARGET[g] * 4.0, stock))
                    self.goods[g].index = max(INDEX_MIN, min(INDEX_MAX, idx))
        raw_ev = data.get("events")
        self.events = []
        if isinstance(raw_ev, list):
            for pair in raw_ev[:2]:
                if isinstance(pair, (list, tuple)) and len(pair) == 2 and str(pair[0]) in _EVENT_BY_ID:
                    try:
                        self.events.append(ActiveEvent(str(pair[0]), max(0.0, float(pair[1]))))
                    except (TypeError, ValueError):
                        continue
        try:
            self._hour_accum = max(0.0, float(data.get("hour_accum", 0.0)))
            self._event_accum = max(0.0, float(data.get("event_accum", 0.0)))
        except (TypeError, ValueError):
            self._hour_accum = self._event_accum = 0.0
