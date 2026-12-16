"""RPG character leveling, experience curve (levels 1–99), and monster level/XP scaling."""
from __future__ import annotations

from dataclasses import dataclass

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


# Authoritative `(monster_level, base_xp)` table for every monster species in `MONSTER_TYPES`.
# Examples from specification:
#   - Skeleton: level 2, base 10 XP (full XP if player < level 10, scaled down to 0 above)
#   - Ogre: level 10, base 20 XP (full XP if player < level 20, scaled down to 0 above)
MONSTER_LEVEL_XP: dict[str, tuple[int, int]] = {
    # Destructibles & player allies (grant 0 XP)
    "loot_chest": (1, 0),
    "merc_rogue": (8, 0),
    "merc_barbarian": (10, 0),
    "merc_hedge_mage": (9, 0),
    # Passive ambient critters (level 1, 0 XP)
    "butterfly": (1, 0),
    "church_mouse": (1, 0),
    "firefly": (1, 0),
    "glow_moth": (1, 0),
    "sara": (1, 0),
    "crab": (1, 0),
    "frog": (1, 0),
    "lizard": (1, 0),
    "snake": (1, 0),
    "squirrel": (1, 0),
    "stoat": (1, 0),
    "penguin": (1, 0),
    "lantern_turtle": (1, 0),
    # Early tier (levels 2–4, 10–14 XP)
    "skeleton": (2, 10),
    "soot_imp": (2, 10),
    "brimstone_imp": (3, 12),
    "cobalt_demon": (5, 16),
    "goblin": (3, 12),
    "mage": (3, 12),
    "machine_elf": (3, 12),
    "echo_shade": (3, 12),
    "mushroom": (3, 12),
    "badger": (4, 13),
    "red_salamander": (4, 13),
    "snow_wolf": (4, 14),
    "ink_blot": (4, 14),
    "sconce_crawler": (4, 14),
    # Mid-early tier (levels 5–7, 14–18 XP)
    "brown_horse": (5, 14),
    "zombie": (5, 15),
    "ghost": (5, 15),
    "ozone": (5, 15),
    "undead_cleric": (5, 16),
    "zombie_dwarf": (5, 16),
    "acolyte": (6, 16),
    "pirate": (6, 16),
    "seaweed": (6, 16),
    "dwarven_miner": (6, 16),
    "forestman": (6, 17),
    "seer": (6, 17),
    "drowned_deckhand": (7, 18),
    "candelabra_wraith": (7, 18),
    "censer_bearer": (7, 18),
    "sea_hag": (7, 18),
    "hierophant": (7, 18),
    "bear": (7, 18),
    "keep_sapper": (7, 18),
    "mummy": (7, 18),
    # Mid tier (levels 8–10, 19–22 XP)
    "overseer": (8, 19),
    "crownwatch_guard": (8, 19),
    "orc": (8, 19),
    "dread_skull": (8, 19),
    "brown_bear": (8, 19),
    "quicksilver": (9, 20),
    "banner_shaman": (9, 20),
    "chapel_guardian": (9, 20),
    "ogre": (10, 20),
    "cosmic_tear": (10, 22),
    # High / Elite / Boss tier (levels 11–18, 24–65 XP)
    "ogre_mage": (11, 24),
    "barnacled_hulk": (11, 25),
    "tesseract": (12, 28),
    "yeti": (12, 30),
    "petrified_golem": (13, 32),
    "arch_tesseract": (18, 65),
}


def monster_level_and_xp(
    species_id: str,
    *,
    max_hp: int = 5,
    attack_damage: int = 1,
    never_engages: bool = False,
) -> tuple[int, int]:
    """Return `(monster_level, base_xp)` for `species_id`, falling back cleanly for custom subclasses."""
    entry = MONSTER_LEVEL_XP.get(species_id)
    if entry is not None:
        return entry
    if never_engages:
        return (1, 0)
    est_level = max(1, min(MAX_LEVEL, int(round(max_hp / 2.8 + attack_damage * 0.4))))
    est_xp = max(5, int(round(6 + est_level * 1.6)))
    return (est_level, est_xp)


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
