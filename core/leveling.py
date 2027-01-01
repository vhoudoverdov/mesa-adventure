"""RPG character leveling, experience curve (levels 1–99), and monster level/XP scaling."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from core.stats import STAT_KEYS

MAX_LEVEL: int = 99
MIN_LEVEL: int = 1
LEGACY_SAVE_START_LEVEL: int = 10

# Sample early-level anchors extrapolated smoothly to level 99 with pronounced tier jumps at higher levels:
#   Level 1 -> 2: 500 XP
#   Level 2 -> 3: 625 XP
#   Level 3 -> 4: 750 XP
#   Level 4 -> 5: 875 XP
_EARLY_XP_TO_NEXT: dict[int, int] = {
    1: 500,
    2: 625,
    3: 750,
    4: 875,
}


def _build_xp_table() -> tuple[int, ...]:
    """Build `XP_TO_NEXT_LEVEL[level]` for `level` in `0..MAX_LEVEL` (0 at index 0 and at MAX_LEVEL).

    Levels 1..4 use the anchor table (`500, 625, 750, 875`).
    From level 5 onward, required XP accelerates steadily and introduces pronounced tier jumps
    every 10 levels (10, 20, 30, ..., 90) so high-level progression is dramatically steeper.
    """
    table = [0] * (MAX_LEVEL + 1)
    for lvl, req in _EARLY_XP_TO_NEXT.items():
        table[lvl] = req

    cur = float(table[4])
    for lvl in range(5, MAX_LEVEL):
        # Smooth accelerating growth rate per level (1.07x early -> ~1.13x late)
        base_rate = 1.068 + 0.00065 * (lvl - 5)
        cur *= base_rate
        # Significant milestone jumps at major level tiers (10, 20, 30, ..., 90)
        if lvl % 10 == 0:
            tier = lvl // 10  # 1..9
            jump = 1.18 + 0.03 * tier  # 1.21x at 10 -> 1.45x at 90
            cur *= jump
        # Round to clean RPG increments (25s early, 100s mid, 500s/1000s high)
        if cur < 5_000:
            rounded = int(round(cur / 25.0)) * 25
        elif cur < 50_000:
            rounded = int(round(cur / 100.0)) * 100
        elif cur < 500_000:
            rounded = int(round(cur / 500.0)) * 500
        else:
            rounded = int(round(cur / 1_000.0)) * 1_000
        # Guarantee strictly increasing requirements
        table[lvl] = max(table[lvl - 1] + 25, rounded)

    table[MAX_LEVEL] = 0
    return tuple(table)


XP_TO_NEXT_LEVEL: tuple[int, ...] = _build_xp_table()


def xp_needed_for_next_level(level: int) -> int:
    """Experience required to advance from `level` to `level + 1` (0 at `MAX_LEVEL`)."""
    lvl = max(MIN_LEVEL, min(MAX_LEVEL, int(level)))
    if lvl >= MAX_LEVEL:
        return 0
    return XP_TO_NEXT_LEVEL[lvl]


@dataclass(frozen=True)
class LevelUpResult:
    """Outcome of awarding experience points to a player profile."""

    xp_gained: int
    levels_gained: int
    old_level: int
    new_level: int
    current_xp: int
    next_level_xp: int


@dataclass
class CharacterProgression:
    """Level / XP / stat-point state for a non-player character (mercenaries), mirroring `PlayerProfile`.

    `focus` lists the stats this character favours; `auto_spend()` converts every unspent point into the
    focus stat that is furthest behind (round-robin in `focus` order), so a mercenary assigns its own points.
    """

    level: int = MIN_LEVEL
    xp: int = 0
    unspent_stat_points: int = 0
    allocated_stats: dict[str, int] = field(default_factory=lambda: {k: 0 for k in STAT_KEYS})
    focus: tuple[str, ...] = ()

    def add_xp(self, amount: int) -> LevelUpResult:
        """Grant XP (>= 0), applying level-ups exactly like `PlayerProfile.add_xp` (1 stat point per level)."""
        gained = max(0, int(amount))
        old_level = self.level
        if self.level >= MAX_LEVEL:
            self.level, self.xp = MAX_LEVEL, 0
            return LevelUpResult(0, 0, old_level, self.level, 0, 0)
        self.xp = max(0, int(self.xp)) + gained
        while self.level < MAX_LEVEL:
            req = xp_needed_for_next_level(self.level)
            if req <= 0 or self.xp < req:
                break
            self.xp -= req
            self.level += 1
            self.unspent_stat_points += 1
        if self.level >= MAX_LEVEL:
            self.level, self.xp = MAX_LEVEL, 0
        return LevelUpResult(
            gained, self.level - old_level, old_level, self.level, self.xp, xp_needed_for_next_level(self.level)
        )

    def spend_stat_point(self, stat_key: str) -> bool:
        key = str(stat_key or "").strip().lower()
        if key not in STAT_KEYS or self.unspent_stat_points <= 0:
            return False
        self.unspent_stat_points -= 1
        self.allocated_stats[key] = max(0, int(self.allocated_stats.get(key, 0))) + 1
        return True

    def auto_spend(self) -> int:
        """Spend all unspent points on the `focus` stats (least-allocated first, ties by focus order)."""
        spent = 0
        focus = [k for k in self.focus if k in STAT_KEYS]
        if not focus:
            return 0
        while self.unspent_stat_points > 0:
            pick = min(focus, key=lambda k: (int(self.allocated_stats.get(k, 0)), focus.index(k)))
            if not self.spend_stat_point(pick):
                break
            spent += 1
        return spent

    def set_level(self, level: int) -> None:
        """Jump to `level` with `level - 1` total stat points (all unspent), clearing XP and allocations."""
        self.level = max(MIN_LEVEL, min(MAX_LEVEL, int(level)))
        self.xp = 0
        self.allocated_stats = {k: 0 for k in STAT_KEYS}
        self.unspent_stat_points = self.level - MIN_LEVEL

    def to_dict(self) -> dict:
        return {
            "level": int(self.level),
            "xp": int(self.xp),
            "unspent_stat_points": max(0, int(self.unspent_stat_points)),
            "allocated_stats": {k: max(0, int(self.allocated_stats.get(k, 0))) for k in STAT_KEYS},
        }

    def load_dict(self, data: dict) -> None:
        def _int(v, default=0) -> int:
            return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default

        self.level = max(MIN_LEVEL, min(MAX_LEVEL, _int(data.get("level"), MIN_LEVEL)))
        self.xp = 0 if self.level >= MAX_LEVEL else max(0, _int(data.get("xp")))
        self.unspent_stat_points = max(0, _int(data.get("unspent_stat_points")))
        raw = data.get("allocated_stats")
        self.allocated_stats = {k: 0 for k in STAT_KEYS}
        if isinstance(raw, dict):
            for k in STAT_KEYS:
                self.allocated_stats[k] = max(0, _int(raw.get(k)))


# ---------------------------------------------------------------------------
# Monster Level Taxonomy (Levels 1–99), Role/Rank Budgets & Anchor Scaling
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LevelTier:
    """Progression tier band spanning levels 1–99 (plus Tier 0 for ambient/allies)."""

    index: int
    id: str
    label: str
    min_level: int
    max_level: int


LEVEL_TIERS: tuple[LevelTier, ...] = (
    LevelTier(0, "ambient", "Ambient / Companion", 1, 1),
    LevelTier(1, "novice", "Novice", 1, 5),
    LevelTier(2, "wilds", "Wilds", 6, 14),
    LevelTier(3, "frontier", "Frontier & Ruins", 15, 24),
    LevelTier(4, "sanctum", "Deep Wilds & Sanctum", 25, 38),
    LevelTier(5, "veteran", "Veteran Depths", 39, 55),
    LevelTier(6, "champion", "Champion Wastes", 56, 72),
    LevelTier(7, "abyssal", "Abyssal Threshold", 73, 89),
    LevelTier(8, "apex", "Apex / Catacombs", 90, 99),
)

_COMBAT_TIERS: tuple[LevelTier, ...] = tuple(t for t in LEVEL_TIERS if t.index > 0)


def tier_for_level(level: int, *, ambient: bool = False) -> LevelTier:
    """Return the `LevelTier` containing `level` (or Tier 0 when `ambient=True`)."""
    if ambient:
        return LEVEL_TIERS[0]
    lvl = max(MIN_LEVEL, min(MAX_LEVEL, int(level)))
    for tier in _COMBAT_TIERS:
        if tier.min_level <= lvl <= tier.max_level:
            return tier
    return _COMBAT_TIERS[-1]


# Role multipliers: (hp_mult, dmg_mult)
ROLE_MULTIPLIERS: dict[str, tuple[float, float]] = {
    "skirmisher": (0.85, 1.05),
    "caster": (0.80, 0.85),
    "standard": (1.00, 1.00),
    "brute": (1.50, 1.20),
    "support": (1.10, 0.50),
    "boss": (1.80, 1.25),
    "critter": (0.20, 0.00),
    "destructible": (0.20, 0.00),
}

# Rank multipliers: (hp_mult, dmg_mult, xp_mult)
RANK_MULTIPLIERS: dict[str, tuple[float, float, float]] = {
    "ambient": (1.00, 1.00, 0.00),
    "minion": (0.85, 0.90, 0.85),
    "standard": (1.00, 1.00, 1.00),
    "elite": (1.35, 1.15, 1.50),
    "boss": (1.75, 1.25, 2.50),
}


def reference_hp(level: int) -> float:
    """Continuous baseline monster HP curve across L1–99 (L1≈5, L30≈18, L90≈252, L99≈374)."""
    lvl = max(MIN_LEVEL, min(MAX_LEVEL, int(level)))
    return 5.0 * (1.045 ** (lvl - 1))


def reference_damage(level: int) -> float:
    """Continuous baseline monster damage curve across L1–99 (L1≈1.2, L30≈3.8, L90≈43, L99≈61)."""
    lvl = max(MIN_LEVEL, min(MAX_LEVEL, int(level)))
    return 1.2 * (1.041 ** (lvl - 1))


def level_scale_factors(base_level: int, target_level: int) -> tuple[float, float]:
    """Return `(hp_scale, dmg_scale)` for scaling a species anchored at `base_level` to `target_level`.

    Returns exact `(1.0, 1.0)` when `base_level == target_level` so hand-tuned baselines never drift.
    """
    b = max(MIN_LEVEL, min(MAX_LEVEL, int(base_level)))
    t = max(MIN_LEVEL, min(MAX_LEVEL, int(target_level)))
    if b == t:
        return (1.0, 1.0)
    return (reference_hp(t) / reference_hp(b), reference_damage(t) / reference_damage(b))


def monster_xp_for_level(level: int, rank: str = "standard") -> int:
    """Compute base XP reward from `(level, rank)` (0 for ambient critters/allies/destructibles).

    Calibrated to both existing anchors: L2 standard (Skeleton) -> 10 XP; L90 standard (Catacombs) -> ~410 XP.
    """
    _, _, xp_mult = RANK_MULTIPLIERS.get(rank, RANK_MULTIPLIERS["standard"])
    if xp_mult <= 0.0:
        return 0
    lvl = max(MIN_LEVEL, min(MAX_LEVEL, int(level)))
    raw = (8.0 + 1.05 * lvl + 0.038 * (lvl * lvl)) * xp_mult
    return max(1, int(round(raw)))


def monster_stat_budget(
    level: int,
    *,
    role: str = "standard",
    rank: str = "standard",
) -> tuple[int, int, int]:
    """Compute formula-driven `(max_hp, attack_damage, base_xp)` for a monster of `(level, role, rank)`."""
    r_hp, r_dmg = ROLE_MULTIPLIERS.get(role, ROLE_MULTIPLIERS["standard"])
    k_hp, k_dmg, _ = RANK_MULTIPLIERS.get(rank, RANK_MULTIPLIERS["standard"])
    hp = max(1, int(round(reference_hp(level) * r_hp * k_hp)))
    dmg = 0 if r_dmg <= 0.0 else max(1, int(round(reference_damage(level) * r_dmg * k_dmg)))
    xp = monster_xp_for_level(level, rank)
    return (hp, dmg, xp)


@dataclass(frozen=True)
class MonsterLevelSpec:
    """Authoritative level taxonomy entry for a monster species."""

    base_level: int
    level_range: tuple[int, int]
    role: str = "standard"
    rank: str = "standard"

    @property
    def is_ambient(self) -> bool:
        return self.rank == "ambient"

    @property
    def tier(self) -> LevelTier:
        return tier_for_level(self.base_level, ambient=self.is_ambient)

    @property
    def base_xp(self) -> int:
        return monster_xp_for_level(self.base_level, self.rank)


def _spec(
    base_level: int,
    lo: int | None = None,
    hi: int | None = None,
    *,
    role: str = "standard",
    rank: str = "standard",
) -> MonsterLevelSpec:
    low = base_level if lo is None else max(MIN_LEVEL, int(lo))
    high = base_level if hi is None else min(MAX_LEVEL, int(hi))
    if high < low:
        high = low
    return MonsterLevelSpec(
        base_level=max(MIN_LEVEL, min(MAX_LEVEL, int(base_level))),
        level_range=(low, high),
        role=role,
        rank=rank,
    )


# Authoritative taxonomy for every monster species in `MONSTER_TYPES` (all registered entries).
# Existing monsters keep their hand-tuned `max_hp`/`attack_damage` as their canonical anchor at `base_level`;
# spawning or scaling them to another level applies `level_scale_factors(base_level, level)` smoothly.
MONSTER_TAXONOMY: dict[str, MonsterLevelSpec] = {
    # --- Tier 0: Destructibles, Mercenary Allies & Passive Ambient Critters (0 XP) ---
    "loot_chest": _spec(1, role="destructible", rank="ambient"),
    "merc_rogue": _spec(5, 5, 99, role="skirmisher", rank="ambient"),
    "merc_barbarian": _spec(5, 5, 99, role="brute", rank="ambient"),
    "merc_hedge_mage": _spec(5, 5, 99, role="caster", rank="ambient"),
    "merc_bard": _spec(5, 5, 99, role="caster", rank="ambient"),
    "butterfly": _spec(1, role="critter", rank="ambient"),
    "church_mouse": _spec(1, role="critter", rank="ambient"),
    "wyrd_rat": _spec(1, role="critter", rank="ambient"),
    "three_eyed_crow": _spec(1, role="critter", rank="ambient"),
    "firefly": _spec(1, role="critter", rank="ambient"),
    "glow_moth": _spec(1, role="critter", rank="ambient"),
    "sara": _spec(1, role="critter", rank="ambient"),
    "crab": _spec(1, role="critter", rank="ambient"),
    "frog": _spec(1, role="critter", rank="ambient"),
    "lizard": _spec(1, role="critter", rank="ambient"),
    "snake": _spec(1, role="critter", rank="ambient"),
    "rattlesnake": _spec(1, role="critter", rank="ambient"),
    "squirrel": _spec(1, role="critter", rank="ambient"),
    "stoat": _spec(1, role="critter", rank="ambient"),
    "penguin": _spec(1, role="critter", rank="ambient"),
    "lantern_turtle": _spec(1, role="critter", rank="ambient"),
    # --- Tier I: Novice (Levels 1–5) — Starter undead, hollow wisps & forest imps ---
    "skeleton": _spec(2, 1, 3, role="skirmisher"),
    "soot_imp": _spec(2, 1, 3, role="skirmisher"),
    "machine_elf": _spec(2, 1, 4, role="caster"),
    "echo_shade": _spec(2, 1, 4, role="skirmisher"),
    "mage": _spec(3, 2, 4, role="caster"),
    "ghost": _spec(3, 2, 4, role="skirmisher"),
    "mummy": _spec(3, 2, 5, role="brute"),
    "goblin": _spec(3, 2, 5, role="skirmisher"),
    "mushroom": _spec(3, 2, 5, role="caster"),
    "brimstone_imp": _spec(4, 3, 5, role="caster"),
    "zombie": _spec(5, 4, 6, role="standard"),
    "lich": _spec(8, 7, 10, role="caster", rank="boss"),  # Sunken Sun Tomb sanctum pair
    # --- Tier II: Wilds (Levels 6–14) — Overworld fauna, oozes & early dungeon denizens ---
    "badger": _spec(6, 5, 8, role="skirmisher"),
    "green_dragon": _spec(63, 61, 66, role="brute", rank="elite"),  # Far Shore regular mob
    "ember_cobra": _spec(62, 60, 65, role="caster", rank="elite"),
    "scavenger": _spec(60, 58, 63, role="skirmisher"),
    "ironhorn": _spec(64, 62, 66, role="brute", rank="elite"),
    "grass_python": _spec(63, 61, 66, role="standard", rank="elite"),
    "raptor": _spec(64, 62, 66, role="skirmisher"),
    "spitter": _spec(65, 63, 67, role="caster", rank="elite"),
    "thornback": _spec(66, 64, 68, role="brute", rank="elite"),
    "tyrant_rex": _spec(68, 66, 70, role="brute", rank="elite"),
    "mud_crayfish": _spec(63, 61, 65, role="skirmisher"),
    "trapjaw_worm": _spec(64, 62, 66, role="standard"),
    "reef_lobster": _spec(65, 63, 67, role="brute"),
    "sea_scorpion": _spec(66, 64, 68, role="skirmisher", rank="elite"),
    "tidemother": _spec(70, 70, 72, role="brute", rank="boss"),
    "hedgehog": _spec(6, 5, 8, role="standard"),
    "red_salamander": _spec(6, 5, 8, role="standard"),
    "snow_wolf": _spec(7, 6, 9, role="skirmisher"),
    "ink_blot": _spec(7, 6, 9, role="caster"),
    "sconce_crawler": _spec(7, 6, 9, role="skirmisher"),
    "ozone": _spec(8, 7, 10, role="caster"),
    "undead_cleric": _spec(8, 7, 10, role="caster"),
    "zombie_dwarf": _spec(9, 8, 11, role="standard"),
    "brown_horse": _spec(9, 8, 11, role="standard"),
    "cobalt_demon": _spec(10, 9, 12, role="brute"),
    "acolyte": _spec(11, 10, 13, role="caster"),
    "pirate": _spec(11, 10, 13, role="skirmisher"),
    "seaweed": _spec(12, 10, 14, role="caster"),
    "forestman": _spec(13, 11, 15, role="skirmisher"),
    "seer": _spec(14, 12, 16, role="caster"),
    "magma": _spec(14, 12, 16, role="caster"),
    "runeforge_sentinel": _spec(14, 12, 16, role="brute", rank="elite"),
    "wyrd_hound": _spec(14, 12, 16, role="skirmisher"),
    # --- Tier III: Frontier & Ruins (Levels 15–24) — Heavy beasts, ruin cultists & armed humanoids ---
    "drowned_deckhand": _spec(15, 14, 17, role="standard"),
    "cinder_flagellant": _spec(16, 14, 18, role="standard"),
    "cultist": _spec(18, 16, 20, role="caster"),
    "plague_scavenger": _spec(19, 17, 21, role="skirmisher"),
    "candelabra_wraith": _spec(16, 14, 18, role="caster"),
    "censer_bearer": _spec(16, 14, 18, role="standard"),
    "sea_hag": _spec(17, 15, 19, role="caster"),
    "hierophant": _spec(17, 15, 19, role="support"),
    "bear": _spec(18, 16, 20, role="brute"),
    "keep_sapper": _spec(18, 16, 20, role="skirmisher"),
    "dread_skull": _spec(19, 17, 21, role="standard"),
    "overseer": _spec(20, 18, 22, role="caster"),
    "crownwatch_guard": _spec(21, 19, 23, role="standard"),
    "orc": _spec(21, 19, 23, role="brute"),
    "brown_bear": _spec(22, 20, 24, role="brute"),
    "quicksilver": _spec(22, 20, 24, role="caster"),
    "banner_shaman": _spec(23, 21, 25, role="support"),
    "chapel_guardian": _spec(24, 22, 26, role="brute"),
    # --- Tier IV: Deep Wilds & Sanctum (Levels 25–38) — Elite heavies & sanctum boss ---
    "cosmic_tear": _spec(26, 24, 28, role="caster", rank="elite"),
    "ogre": _spec(28, 26, 30, role="brute"),
    "ogre_mage": _spec(29, 27, 32, role="caster", rank="elite"),
    "ogre_warlord": _spec(37, 36, 40, role="brute", rank="boss"),  # weekly world boss (core/world_events.py)
    "yeti_patriarch": _spec(38, 37, 41, role="brute", rank="boss"),  # weekly world boss (core/world_events.py)
    "barnacled_hulk": _spec(30, 28, 33, role="brute", rank="elite"),
    "tesseract": _spec(31, 29, 34, role="caster", rank="elite"),
    "yeti": _spec(32, 30, 35, role="brute", rank="elite"),
    "petrified_golem": _spec(34, 32, 37, role="brute", rank="elite"),
    "flame_totem": _spec(26, 26, 26, role="caster", rank="standard"),
    "arch_tesseract": _spec(36, 35, 38, role="boss", rank="boss"),
    # Sanctum bosses, one per tomb (assets/monsters/tomb_bosses.py)
    "sun_pharaoh": _spec(10, 9, 11, role="boss", rank="boss"),
    "anvil_warden": _spec(18, 17, 19, role="boss", rank="boss"),
    "shattered_sentinel": _spec(27, 26, 29, role="boss", rank="boss"),
    "profaned_seraph": _spec(28, 27, 30, role="boss", rank="boss"),
    "drowned_captain": _spec(33, 31, 34, role="boss", rank="boss"),
    "petrified_titan": _spec(38, 36, 40, role="boss", rank="boss"),
    "drowned_abbot": _spec(54, 52, 55, role="boss", rank="boss"),
    "last_dweller": _spec(98, 97, 99, role="boss", rank="boss"),
    # --- Tiers V–VII (Levels 39–89): mid-level Desecrated Fane undead ---
    "revenant": _spec(48, 45, 52, role="caster"),
    "rotten": _spec(48, 45, 52, role="brute"),
    # --- Tier VIII: Apex / Crownwatch Catacombs (Levels 90–99) ---
    "gravestepper": _spec(90, 90, 94, role="skirmisher"),
    "embalmed": _spec(91, 90, 95, role="standard"),
    "ectoplasm": _spec(91, 90, 95, role="standard"),
    "dweller": _spec(92, 90, 96, role="brute"),
    "congregation": _spec(92, 90, 96, role="support"),
}

# Backwards-compatible `(monster_level, base_xp)` view derived directly from `MONSTER_TAXONOMY`.
MONSTER_LEVEL_XP: dict[str, tuple[int, int]] = {
    sid: (spec.base_level, spec.base_xp)
    for sid, spec in MONSTER_TAXONOMY.items()
}


def monster_taxonomy_for(
    species_id: str,
    *,
    max_hp: int = 5,
    attack_damage: int = 1,
    never_engages: bool = False,
    base_level: int | None = None,
    level_range: tuple[int, int] | None = None,
    role: str = "standard",
    rank: str = "standard",
) -> MonsterLevelSpec:
    """Return the `MonsterLevelSpec` for `species_id`, falling back cleanly for new/custom subclasses."""
    entry = MONSTER_TAXONOMY.get(species_id)
    if entry is not None:
        return entry
    if never_engages:
        return _spec(1, role="critter", rank="ambient")
    if base_level is not None:
        lvl = max(MIN_LEVEL, min(MAX_LEVEL, int(base_level)))
        if level_range is not None:
            return _spec(lvl, level_range[0], level_range[1], role=role, rank=rank)
        return _spec(lvl, max(MIN_LEVEL, lvl - 1), min(MAX_LEVEL, lvl + 1), role=role, rank=rank)
    # Infer approximate level from the inverse of `reference_hp(L) = 5 * 1.045^(L - 1)`
    eff_hp = max(5.0, float(max_hp) + float(attack_damage) * 1.2)
    est_level = max(MIN_LEVEL, min(MAX_LEVEL, int(round(1.0 + math.log(eff_hp / 5.0) / math.log(1.045)))))
    return _spec(est_level, max(MIN_LEVEL, est_level - 1), min(MAX_LEVEL, est_level + 1), role=role, rank=rank)


def scaled_monster_xp(base_xp: int, monster_level: int, player_level: int) -> int:
    """Compute experience granted for killing a monster of `monster_level` at `player_level`.

    Full `base_xp` is granted while `player_level < monster_level + grace`, where `grace` scales
    from 8 at low levels (Skeleton L2 -> full XP below L10) to 10 at mid levels (Ogre L10 -> full
    XP below L20) and up to 12 for high-level monsters. Above that threshold, XP decays linearly
    over 10 levels all the way to 0.
    """
    if base_xp <= 0:
        return 0
    m_lvl = max(MIN_LEVEL, int(monster_level))
    p_lvl = max(MIN_LEVEL, int(player_level))
    grace = max(8, min(12, 8 + m_lvl // 4))
    full_cap = m_lvl + grace
    if p_lvl < full_cap:
        return int(base_xp)
    fade_span = 10
    over = p_lvl - full_cap  # 0 at the exact cap (e.g., L10 for Skeleton, L20 for Ogre)
    remaining = fade_span - (over + 1)
    if remaining <= 0:
        return 0
    return max(0, int(round(base_xp * (remaining / fade_span))))
