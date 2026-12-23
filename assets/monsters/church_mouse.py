"""Church Mouse critter definition (1 HP passive Forsaken Chapel mouse in 4 coat variants with low-tick flee emergence)."""
from __future__ import annotations


from assets.monsters.base import Critter, Monster

CHURCH_MOUSE_COATS: tuple[str, ...] = ("brown", "black", "white", "tan")


class ChurchMouse(Critter):
    """Tiny, skittish 1 HP mouse inhabiting the Forsaken Chapel in groups of 1–3.
    Appears in brown, black, white, or tan/beige coats and uses an ultra-low-tick (~2 Hz)
    activity sensor to skitter away from nearby players, other monsters, or active combat.
    """

    native_biomes: tuple[str, ...] = ("dark_forest",)
    indoor_allowed: bool = True
    never_engages: bool = True
    can_cast_magic: bool = False

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
    ) -> None:
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="passive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.coat_variant: str = CHURCH_MOUSE_COATS[abs(seed) % len(CHURCH_MOUSE_COATS)]
        # Stagger initial sense timer so groups of mice don't all evaluate on the same frame
        self._sense_timer: float = self._rng.uniform(0.05, 0.45)

    @property
    def species_id(self) -> str:
        return "church_mouse"

    @property
    def name(self) -> str:
        return "Church Mouse"

    @property
    def max_hp(self) -> int:
        return 1

    @property
    def move_speed(self) -> float:
        return 2.65 * self.enrage_factor

    @property
    def wander_speed(self) -> float:
        return 1.25

    @property
    def collision_radius(self) -> float:
        return 0.16

    def sense_activity(self, dt: float, px: float, pz: float, monsters: list[Monster]) -> bool:
        """Low-tick (~2 Hz) emergence check: skitter away from nearby players, monsters, or combat."""
        if not self.alive or self.removed:
            return False
        self._sense_timer -= min(dt, 0.05)
        if self._sense_timer > 0.0:
            return False
        self._sense_timer = 0.48

        threat_x: float | None = None
        threat_z: float | None = None
        best_d2 = 4.8 * 4.8

        # 1. Flee from nearby player presence
        dp2 = (px - self.x) ** 2 + (pz - self.z) ** 2
        if dp2 < best_d2:
            best_d2 = dp2
            threat_x, threat_z = px, pz

        # 2. Flee from nearby non-mouse monsters (wider panic radius if they are engaged in combat)
        for m in monsters:
            if m is self or not m.alive or m.removed:
                continue
            if m.species_id in ("church_mouse", "loot_chest"):
                continue
            rad = 6.5 if m.engaged else 3.8
            d2 = (m.x - self.x) ** 2 + (m.z - self.z) ** 2
            if d2 < rad * rad and d2 < best_d2:
                best_d2 = d2
                threat_x, threat_z = m.x, m.z

        if threat_x is not None and threat_z is not None:
            self._flee_from_x = threat_x
            self._flee_from_z = threat_z
            self.flee_timer = max(self.flee_timer, 1.35)
            return True
        return False
