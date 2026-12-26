"""Aggregated 20x20 Style C2 woodblock pixel-art sprites for all 100 Bestiary Cards."""
from __future__ import annotations

from core.card_sprites.beasts_critters import BEAST_CRITTER_SPRITES
from core.card_sprites.fiends_oozes import FIEND_OOZE_SPRITES
from core.card_sprites.humanoids import HUMANOID_SPRITES
from core.card_sprites.palette import PALETTE
from core.card_sprites.undead import UNDEAD_SPRITES

SPRITE_SIZE: int = 20

CARD_SPRITES: dict[str, tuple[str, ...]] = {
    **UNDEAD_SPRITES,
    **FIEND_OOZE_SPRITES,
    **BEAST_CRITTER_SPRITES,
    **HUMANOID_SPRITES,
}


def get_card_sprite(species_id: str) -> tuple[str, ...]:
    """Return the 20x20 woodblock sprite grid for `species_id` (falling back to skeleton if unknown)."""
    return CARD_SPRITES.get(species_id, UNDEAD_SPRITES["skeleton"])
