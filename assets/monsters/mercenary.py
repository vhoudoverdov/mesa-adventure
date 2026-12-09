"""Hireable permanent Mercenary companions (`BarbarianMercenary` & `RogueMercenary`).

Mercenaries inherit from `Humanoid` (`Monster`) with `is_player_ally = True` and
`is_mercenary = True`, carry their own full `Inventory` (25 slots + equipped gear),
dynamically scale from equipped gear via `compute_character_stats()`, follow the player
within a leash while freely spotting & engaging nearby hostile enemies, and permanently
die (dropping all equipped & carried gear on the ground) if their HP reaches 0.
"""
from __future__ import annotations

import math
from abc import ABC

from assets.monsters.base import Humanoid, Monster
from core.inventory import Inventory, InventoryItem
from core.stats import CharacterStats, compute_character_stats

MERCENARY_CATALOG: dict[str, dict] = {
    "merc_barbarian": {
        "species_id": "merc_barbarian",
        "name": "Torvald the Barbarian",
        "class_label": "Barbarian",
        "cost_copper": 250,
        "summary": "Fur-clad northern bruiser wielding a massive battle-axe. Periodically unleashes a 360-degree Whirlwind cleave hitting all nearby foes.",
    },
    "merc_rogue": {
        "species_id": "merc_rogue",
        "name": "Vex the Shadow-Rogue",
        "class_label": "Rogue",
        "cost_copper": 250,
        "summary": "Agile hooded cutthroat moving in shadow-stealth. Phases through 25% (1/4) of incoming attacks and strikes swiftly at close range.",
    },
}


class Mercenary(Humanoid, ABC):
    """Base class for permanent hired player companions with their own equippable `Inventory`."""

    native_biomes: tuple[str, ...] = ("crownwatch",)
    indoor_allowed: bool = True
    follow_leash: float = 5.5
    spot_range: float = 14.0

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
        inventory: Inventory | None = None,
    ) -> None:
        self.inventory: Inventory = inventory if inventory is not None else Inventory()
        self._gear_stats: CharacterStats = compute_character_stats(self.inventory)
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament="passive",
            facing_deg=facing_deg,
            seed=seed,
        )
        self.is_player_ally = True
        self.is_mercenary = True
        self.is_summoned = False
        self.summon_lifetime = None
        self.campfire_regen_timer: float = 0.0
        self.sync_gear_stats(preserve_hp_ratio=False)

    @property
    def base_max_hp(self) -> int:
        return 22

    @property
    def base_attack_damage(self) -> int:
        return 3

    @property
    def role_title(self) -> str:
        entry = MERCENARY_CATALOG.get(self.species_id)
        return str(entry.get("class_label", "Mercenary")) if entry else "Mercenary"

    @property
    def damage(self) -> int:
        return self.attack_damage

    @property
    def chase_speed(self) -> float:
        return self.move_speed

    @property
    def defense(self) -> int:
        total = 0
        for bag in self.inventory.bags:
            for eq in bag.slots:
                if eq is None or not eq.equipped:
                    continue
                raw_armor = str(eq.stats.get("Armor", "") or "")
                if raw_armor:
                    digits = "".join(ch if ch.isdigit() else " " for ch in raw_armor).split()
                    if digits:
                        total += int(digits[0])
        return total

    @property
    def max_hp(self) -> int:
        bonus = max(0, self._gear_stats.max_hp - 20)
        return max(10, self.base_max_hp + bonus)

    @property
    def attack_damage(self) -> int:
        # Factor in any equipped weapon's average damage + STR bonus + active buffs
        eq_w = self.inventory.get_equipped("weapon")
        w_bonus = 0
        if eq_w is not None:
            raw_dmg = str(eq_w.stats.get("Damage", "") or "")
            if raw_dmg:
                nums = [int(tok) for tok in "".join(ch if ch.isdigit() else " " for ch in raw_dmg).split()]
                if len(nums) >= 2:
                    w_bonus = max(1, (nums[0] + nums[1]) // 2)
                elif len(nums) == 1:
                    w_bonus = max(1, nums[0])
            if w_bonus <= 0:
                from assets.items import get_item

                cat = get_item(eq_w.item_id)
                if cat is not None:
                    w_min = int(getattr(cat, "damage_min", 0) or 0)
                    w_max = int(getattr(cat, "damage_max", w_min) or w_min)
                    if w_max > 0:
                        w_bonus = max(1, (w_min + w_max) // 2)
        base = max(self.base_attack_damage, w_bonus)
        return max(1, base + self._gear_stats.melee_damage_bonus + self.bless_damage_bonus + self.enrage_damage_bonus)

    def sync_gear_stats(self, preserve_hp_ratio: bool = True) -> None:
        """Recompute live CharacterStats whenever the player equips/unequips gear on this mercenary."""
        old_max = max(1, self.max_hp)
        old_hp = getattr(self, "hp", old_max)
        self._gear_stats = compute_character_stats(self.inventory)
        new_max = self.max_hp
        if preserve_hp_ratio and old_hp > 0:
            diff = new_max - old_max
            self.hp = max(1, min(new_max, old_hp + max(0, diff)))
        else:
            self.hp = min(new_max, old_hp) if old_hp > 0 else new_max

    def extract_all_items(self) -> list[InventoryItem]:
        """Remove and return every equipped and bagged item (dropped to ground on permadeath)."""
        dropped: list[InventoryItem] = []
        for bag in self.inventory.bags:
            for idx in range(len(bag.slots)):
                it = bag.slots[idx]
                if it is not None:
                    it.equipped = False
                    dropped.append(it)
                    bag.slots[idx] = None
        return dropped

    def to_save_dict(self) -> dict:
        return {
            "species_id": self.species_id,
            "name": self.name,
            "hp": int(self.hp),
            "inventory": self.inventory.to_dict(),
        }

    @classmethod
    def from_save_dict(cls, data: dict, x: float, z: float, y: float = 0.0) -> "Mercenary | None":
        if not isinstance(data, dict):
            return None
        sp_id = str(data.get("species_id", "") or "")
        inv = Inventory.from_dict(data.get("inventory") or {}, ensure_starters=False)
        m_cls = BarbarianMercenary if sp_id == "merc_barbarian" else (RogueMercenary if sp_id == "merc_rogue" else None)
        if m_cls is None:
            return None
        merc = m_cls(f"hired_{sp_id}", x=x, z=z, y=y, inventory=inv, seed=42)
        saved_hp = int(data.get("hp", merc.max_hp))
        merc.hp = max(1, min(merc.max_hp, saved_hp))
        return merc


class BarbarianMercenary(Mercenary):
    """Fur-clad northern warrior wielding a huge battle-axe with a 360-degree Whirlwind attack."""

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
        inventory: Inventory | None = None,
    ) -> None:
        if inventory is None:
            from assets.items import make_inventory_item

            inventory = Inventory()
            axe_item = make_inventory_item("tundra_gothic_axe")
            slot_idx = inventory.add_item(axe_item)
            if slot_idx is not None:
                inventory.equip_slot(slot_idx)
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
            inventory=inventory,
        )
        self.whirlwind_timer: float = 0.0
        self.whirlwind_cooldown_timer: float = 1.5
        self.whirlwind_spin_deg: float = 0.0

    @property
    def species_id(self) -> str:
        return "merc_barbarian"

    @property
    def name(self) -> str:
        return "Torvald the Barbarian"

    @property
    def base_max_hp(self) -> int:
        return 28

    @property
    def base_attack_damage(self) -> int:
        return 4

    @property
    def move_speed(self) -> float:
        base = 3.25 * self._gear_stats.move_speed_multiplier
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def attack_range(self) -> float:
        return 2.15

    @property
    def attack_cooldown(self) -> float:
        return max(0.55, 1.15 * self._gear_stats.attack_cooldown_multiplier)

    @property
    def collision_radius(self) -> float:
        return 0.52

    def try_whirlwind(self, dt: float, hostiles: list[Monster]) -> list[tuple[Monster, int]]:
        """Periodically spin 360 degrees with the battle-axe, cleaving all hostile enemies within 2.85u."""
        if self.whirlwind_timer > 0.0:
            self.whirlwind_timer = max(0.0, self.whirlwind_timer - dt)
            self.whirlwind_spin_deg = (self.whirlwind_spin_deg + dt * 960.0) % 360.0
        if self.whirlwind_cooldown_timer > 0.0:
            self.whirlwind_cooldown_timer = max(0.0, self.whirlwind_cooldown_timer - dt)
        if not self.alive or self.whirlwind_cooldown_timer > 0.0:
            return []
        in_arc = [
            e
            for e in hostiles
            if e.alive and not e.removed and math.hypot(e.x - self.x, e.z - self.z) <= 2.85 + e.collision_radius
        ]
        if not in_arc:
            return []
        self.whirlwind_timer = 0.65
        self.whirlwind_cooldown_timer = 5.2
        self.attack_swing_timer = 0.65
        dmg = max(2, self.attack_damage + 1)
        return [(e, dmg) for e in in_arc]


class RogueMercenary(Mercenary):
    """Agile hooded shadow-rogue in stealth mode — phases through 25% (1/4) of incoming attacks."""

    phase_evasion_chance: float = 0.25

    def __init__(
        self,
        monster_id: str,
        x: float,
        z: float,
        y: float = 0.0,
        temperament: str = "passive",
        facing_deg: float = 0.0,
        seed: int = 0,
        inventory: Inventory | None = None,
    ) -> None:
        if inventory is None:
            from assets.items import make_inventory_item

            inventory = Inventory()
            daggers_item = make_inventory_item("twin_daggers")
            slot_idx = inventory.add_item(daggers_item)
            if slot_idx is not None:
                inventory.equip_slot(slot_idx)
        super().__init__(
            monster_id=monster_id,
            x=x,
            z=z,
            y=y,
            temperament=temperament,
            facing_deg=facing_deg,
            seed=seed,
            inventory=inventory,
        )
        self.stealth_active: bool = False
        self.stealth_timer: float = 0.0
        self.stealth_cooldown: float = 0.0
        self.stealth_flash_timer: float = 0.0

    @property
    def species_id(self) -> str:
        return "merc_rogue"

    @property
    def name(self) -> str:
        return "Vex the Shadow-Rogue"

    @property
    def base_max_hp(self) -> int:
        return 20

    @property
    def base_attack_damage(self) -> int:
        return 3

    @property
    def move_speed(self) -> float:
        base = 3.90 * self._gear_stats.move_speed_multiplier
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def attack_range(self) -> float:
        return 1.90

    @property
    def attack_cooldown(self) -> float:
        return max(0.45, 0.85 * self._gear_stats.attack_cooldown_multiplier)

    @property
    def collision_radius(self) -> float:
        return 0.44

    def tick_stealth(self, dt: float, *, target_enemy: Monster | None = None) -> str | None:
        """Conditionally trigger stealth phase on ambush (unengaged foe) or low health."""
        if self.stealth_flash_timer > 0.0:
            self.stealth_flash_timer = max(0.0, self.stealth_flash_timer - dt)
        if self.stealth_cooldown > 0.0:
            self.stealth_cooldown = max(0.0, self.stealth_cooldown - dt)
        if self.stealth_timer > 0.0:
            self.stealth_timer = max(0.0, self.stealth_timer - dt)
            if self.stealth_timer <= 0.0:
                self.stealth_active = False

        if not self.alive or self.stealth_active or self.stealth_cooldown > 0.0:
            return None

        # 1. Emergency shadow-veil when wounded (<= 45% HP)
        if self.hp <= max(1, int(self.max_hp * 0.45)):
            self.stealth_active = True
            self.stealth_timer = 6.0
            self.stealth_cooldown = 14.0
            return "low_hp"

        # 2. Ambush stealth when moving to engage an enemy not yet engaged by the player
        if target_enemy is not None and target_enemy.alive and not getattr(target_enemy, "engaged", False):
            self.stealth_active = True
            self.stealth_timer = 5.5
            self.stealth_cooldown = 12.0
            return "ambush"

        return None

    def take_damage(self, amount: int, from_x: float = 0.0, from_z: float = 0.0, knockback: float = 0.0, *, rng=None) -> tuple[int, bool]:
        self.last_hit_phased = False
        r = rng if rng is not None else self._rng
        if self.alive and not self.is_stopped and amount > 0 and self.stealth_active and r.random() < self.phase_evasion_chance:
            self.last_hit_phased = True
            self.stealth_flash_timer = 0.45
            return 0, False
        return super().take_damage(amount, from_x, from_z, knockback)


def create_mercenary(merc_id: str, x: float, y: float, z: float, *, seed: int = 42) -> Mercenary:
    """Instantiate a new hired `Mercenary` by `merc_id` (`merc_barbarian` or `merc_rogue`)."""
    if merc_id == "merc_barbarian":
        return BarbarianMercenary(f"hired_{merc_id}", x=x, z=z, y=y, seed=seed)
    if merc_id == "merc_rogue":
        return RogueMercenary(f"hired_{merc_id}", x=x, z=z, y=y, seed=seed)
    raise ValueError(f"Unknown mercenary id: {merc_id}")
