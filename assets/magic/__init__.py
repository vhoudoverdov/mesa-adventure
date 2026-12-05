"""Magic attacks & Spell taxonomy package (`SpellRank`, `SPELL_RANKS`, `SPELL_CATALOG`, `MAGIC_CATALOG`)."""
from assets.magic.spells import (
    MAGIC_CATALOG,
    SPELL_CATALOG,
    SPELL_RANKS,
    AdeptEnrage,
    AdeptMagicBolt,
    ApprenticeMagicBolt,
    MagicAttack,
    MagicBolt,
    MagicProjectile,
    SpellRank,
    SpellSlot,
    SporeBolt,
)

__all__ = [
    "SpellRank",
    "SPELL_RANKS",
    "MagicProjectile",
    "MagicAttack",
    "MagicBolt",
    "ApprenticeMagicBolt",
    "AdeptMagicBolt",
    "AdeptEnrage",
    "SporeBolt",
    "SpellSlot",
    "SPELL_CATALOG",
    "MAGIC_CATALOG",
]
