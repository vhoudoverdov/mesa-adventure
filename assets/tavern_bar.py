"""Engine-agnostic state machine for sitting at The Pinecrest Inn bar & sipping cider."""
from __future__ import annotations

from core.currency import Currency, format_copper

CIDER_MAX_SIPS = 4
CIDER_COST_COPPER = 5
SIP_ANIM_DURATION = 0.72
SIP_COOLDOWN = 0.75


class TavernBarSession:
    """Tracks seated state at the tavern bar, active cider glass, and multi-sip drinking."""

    def __init__(self, cider_cost_copper: int = CIDER_COST_COPPER) -> None:
        self.cider_cost_copper = int(cider_cost_copper)
        self._active: bool = False
        self.seat_z: float = 0.0
        self.has_cider: bool = False
        self.sips_remaining: int = 0
        self.sip_cooldown: float = 0.0
        self._sip_timer: float = 0.0
        self.total_ciders_ordered: int = 0
        self.total_sips_taken: int = 0

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def is_open(self) -> bool:
        """Alias used by ModalManager to lock movement while seated at the bar."""
        return self._active

    @property
    def fill_ratio(self) -> float:
        if not self.has_cider or self.sips_remaining <= 0:
            return 0.0
        return max(0.0, min(1.0, self.sips_remaining / float(CIDER_MAX_SIPS)))

    @property
    def sip_anim(self) -> float:
        """0.0 at rest, smoothly rising to 1.0 mid-sip and returning to 0.0."""
        if self._sip_timer <= 0.0:
            return 0.0
        t = 1.0 - max(0.0, min(1.0, self._sip_timer / SIP_ANIM_DURATION))
        # Smooth sine arch: 0 -> 1 -> 0
        import math
        return math.sin(t * math.pi)

    def sit(self, seat_z: float) -> None:
        self._active = True
        self.seat_z = float(seat_z)
        self.sip_cooldown = 0.0
        self._sip_timer = 0.0

    def stand(self) -> None:
        self._active = False
        self.has_cider = False
        self.sips_remaining = 0
        self.sip_cooldown = 0.0
        self._sip_timer = 0.0

    def close(self) -> None:
        """Alias used by ModalManager."""
        self.stand()

    def order_cider(self, currency: Currency) -> tuple[bool, str]:
        """Pay for and pour a fresh glass of warm pine cider."""
        if not self._active:
            return False, "Have a seat at the bar first."
        if self.has_cider and self.sips_remaining >= CIDER_MAX_SIPS:
            return False, ""
        cost = self.cider_cost_copper
        if not currency.spend(cost):
            return False, f"A glass of pine cider costs {format_copper(cost)}."
        self.has_cider = True
        self.sips_remaining = CIDER_MAX_SIPS
        self._sip_timer = 0.0
        self.sip_cooldown = 0.25
        self.total_ciders_ordered += 1
        return True, "One mug of warm pine cider, fresh from the cask!"

    def take_sip(self) -> tuple[bool, str]:
        """Take one sip from the cider glass if any remains."""
        if not self._active:
            return False, ""
        if not self.has_cider or self.sips_remaining <= 0:
            return False, "Your glass is empty — order another cider!"
        if self.sip_cooldown > 0.0:
            return False, ""
        self.sips_remaining -= 1
        self.total_sips_taken += 1
        self._sip_timer = SIP_ANIM_DURATION
        self.sip_cooldown = SIP_COOLDOWN
        if self.sips_remaining == 0:
            return True, "You finish the last warm sip of pine cider."
        if self.sips_remaining == 1:
            return True, "You take a sip of cider — one last sip left."
        return True, f"You take a warm sip of pine cider ({self.sips_remaining}/{CIDER_MAX_SIPS} left)."

    def update(self, dt: float) -> None:
        if not self._active:
            return
        dt = min(max(0.0, dt), 0.05)
        if self.sip_cooldown > 0.0:
            self.sip_cooldown = max(0.0, self.sip_cooldown - dt)
        if self._sip_timer > 0.0:
            self._sip_timer = max(0.0, self._sip_timer - dt)
