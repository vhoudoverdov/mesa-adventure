"""Hireable permanent Mercenary companions (`BarbarianMercenary` & `RogueMercenary`).

Mercenaries inherit from `Humanoid` (`Monster`) with `is_player_ally = True` and
`is_mercenary = True`, carry their own full `Inventory` (25 slots + equipped gear),
dynamically scale from equipped gear via `compute_character_stats()`, follow the player
within a leash while freely spotting & engaging nearby hostile enemies, and permanently
die (dropping all equipped & carried gear on the ground) if their HP reaches 0.
"""
from __future__ import annotations

import math
import random
from abc import ABC
from dataclasses import dataclass

from assets.monsters.base import Humanoid, Monster
from core.inventory import Inventory, InventoryItem
from core.stats import CharacterStats, compute_character_stats


@dataclass(frozen=True)
class MercenaryCharacteristic:
    """Innate class trait or field capability carried by a hired mercenary."""

    id: str
    name: str
    description: str
    value: float = 0.0


MERCENARY_CHARACTERISTICS: dict[str, tuple[MercenaryCharacteristic, ...]] = {
    "merc_barbarian": (
        MercenaryCharacteristic(
            id="whirlwind_cleave",
            name="Whirlwind Cleave",
            description="Periodically spins 360 degrees with his battle-axe, cleaving all nearby foes.",
            value=2.85,
        ),
        MercenaryCharacteristic(
            id="northern_brawn",
            name="Northern Brawn",
            description="High base vitality (28 HP) and two-handed heavy cleave mastery.",
            value=28.0,
        ),
    ),
    "merc_rogue": (
        MercenaryCharacteristic(
            id="shadow_phase",
            name="Shadow Phase (25%)",
            description="Phases through 25% of incoming attacks while moving in shadow-stealth.",
            value=0.25,
        ),
        MercenaryCharacteristic(
            id="lockpicking",
            name="Lockpicking (75%)",
            description="Picks locked chests out of combat with a 75% chance to open them (failure springs any trap).",
            value=0.75,
        ),
    ),
}

MERCENARY_CATALOG: dict[str, dict] = {
    "merc_barbarian": {
        "species_id": "merc_barbarian",
        "name": "Torvald the Barbarian",
        "class_label": "Barbarian",
        "cost_copper": 250,
        "characteristics": MERCENARY_CHARACTERISTICS["merc_barbarian"],
        "summary": "Fur-clad northern bruiser wielding a massive battle-axe. Periodically unleashes a 360-degree Whirlwind cleave hitting all nearby foes.",
    },
    "merc_rogue": {
        "species_id": "merc_rogue",
        "name": "Vex the Shadow-Rogue",
        "class_label": "Rogue",
        "cost_copper": 250,
        "characteristics": MERCENARY_CHARACTERISTICS["merc_rogue"],
        "summary": "Agile hooded cutthroat moving in shadow-stealth. Phases through 25% of attacks and picks locked chests out of combat (75% chance).",
    },
}

# Persona-authentic situational dialogue pools (~24 distinct lines per mercenary across zones & behaviors).
# - Torvald (`merc_barbarian`): tundra/taiga bruiser baffled by southern civilization, books, stained glass,
#   and arcane/alien fiends; boisterous and laughs when foes turn tail.
# - Vex (`merc_rogue`): treasure-hungry shadow cutthroat sizing up tomb loot, Notice Board coin payouts,
#   and dark corners; inclined to phase/lay low while in civilized towns.
MERCENARY_DIALOGUE: dict[str, dict[str, tuple[str, ...]]] = {
    "merc_barbarian": {
        "hired": (
            "Torvald's axe is yours! Point me toward the loud ones—skip the southern small talk.",
            "Coin is coin, southlander. Lead us somewhere with a good fight!",
        ),
        "enter_tavern": (
            "Too many tiny chairs in here... back on the tundra we feast on logs around a whole roast elk!",
            "What sort of battle-banner is a 'cross-stitch sampler'? Still—that hearth fire smells like victory!",
        ),
        "enter_temple": (
            "Painted glass windows and blue silk robes... in the taiga our only temple is the howling sky.",
            "That priest's glowing stick-magic makes my beard tingle. Strange southern sorcery—even if it's warm.",
        ),
        "enter_library": (
            "Thousands of scratched sheepskins and not one axe rack... how do city folk fight with paper?",
            "Why is everyone whispering?! These robed scribes stare at ink marks like wolf tracks in fresh snow.",
        ),
        "enter_fortress": (
            "Hah! A stronghold carved straight inside a living oak—now these forest folk have proper sense!",
        ),
        "enter_bell_shrine": (
            "Why build a stone tower halfway under bog water? Southern masons drink too much spiced mead.",
        ),
        "enter_castle": (
            "Thick stone walls and tall blue spires—much grander inside than that little gatehouse out in the woods!",
        ),
        "enter_tomb_general": (
            "Dead kings and dusty bones... if it still walks, Torvald's axe puts it right back down!",
            "Stone halls thick with old blood and rust. Stay close—my axe clears a wide path!",
        ),
        "enter_tomb_caverns": (
            "Glowing blue rocks and little iron carts... mountain folk dig deep, I'll give them that!",
        ),
        "enter_tomb_grotto": (
            "Smells like wet salt, rot, and sea-raiders. Let's crack some barnacled skulls!",
        ),
        "enter_tomb_arcane": (
            "Blinking star-iron walls and floating stones?! What manner of sky-demon witchcraft is this place?!",
            "Upside-down bells and walking temple candles... my axe does not trust this arcane sorcery!",
        ),
        "biome_crownwatch": (
            "Cobblestones hurt the heels worse than glacier ice. Too many roofs, too many banners, too many laws!",
            "A woman in a purple tent tried to read my fate inside a glowing glass turnip. Civilized folk are bizarre.",
        ),
        "biome_cold": (
            "Hah! Breathe that frostpine air—finally a wind sharp enough to wake northern blood!",
            "Snow underfoot and tall evergreens overhead... feels just like home on the high taiga.",
        ),
        "biome_arid": (
            "Bah! My mammoth furs were stitched for blizzards, not roasting inside this red-rock oven!",
            "Burning stone and ash in the teeth... even the ground here is angry. Good!",
        ),
        "biome_hollow_fen": (
            "Giant glowing mushrooms and bog-lights? Even our oldest tundra shamans never brewed visions like this.",
            "Soggy swamp planks and floating marsh-fire... watch your footing or the mud eats your boots!",
        ),
        "biome_coast": (
            "Warm salt-water as far as the eye can see—no ice floes, no seals, just tiny sideways-walking crabs!",
        ),
        "biome_dwarven": (
            "Iron rails and stone peaks! These mountain folk hammer rock almost as hard as northern smiths.",
        ),
        "biome_wilds": (
            "Tall pines, open meadows, and rustling oaks—good hunting ground out here. Keep your ears sharp!",
            "Fresh woodland wind and plenty of game tracks. Reminds me of summer thaws south of the tundra.",
        ),
        "notice_board": (
            "More tiny parchments nailed to a board? Just point me at the beast and skip the reading!",
            "Do we really need a paper permission slip from an innkeeper to go hunt monsters?",
        ),
        "notice_claimed": (
            "Hah! Heavy coin for honest axe-work—buy a whole keg of that dark dwarven stout!",
        ),
        "loot_chest": (
            "Iron lock? Bah—one good chop opens any chest faster than a tiny key!",
        ),
        "locked_chest_blocked": (
            "Bah! That rune-bound padlock won't even dent under my axe—takes a nimble lockpicker!",
        ),
        "enemy_flee": (
            "Hahaha! Run faster, little coward—my axe has longer legs!",
            "Bahaha! Look at them bolt! Even tundra snow-hares stand firmer than that!",
            "Hahaha! That's right—drop your shield and scurry back to the dark!",
        ),
        "enemy_mercy": (
            "Hah! Dropping to your knees won't save your tall fancy hat, temple sorcerer!",
        ),
        "spot_fiend_alien": (
            "By the frost-giants—that thing has no proper head to chop! I'll smash it anyway!",
            "Foul arcane sky-demon! Stop floating and face honest northern steel!",
        ),
    },
    "merc_rogue": {
        "hired": (
            "Contract's signed. You take the front door, I'll take the blind spots—and my fair cut of the gold.",
            "Blades are sharp and my boots don't squeak. Let's go find a vault worth emptying.",
        ),
        "enter_tavern": (
            "Corner booth, back to the wall, eyes on the stairs. Now—what's paying gold on that Notice Board?",
            "Warm fire and plenty of loose coin clinking by the Poker Dice table... my kind of safehouse.",
        ),
        "enter_temple": (
            "Solid gold candlesticks and zero locks on the front doors... bold choice, Brother Aldric. Relax, I'm behaving.",
            "Always feel like those stained-glass saints are staring right through my cowl. Let's grab the blessing and move.",
        ),
        "enter_library": (
            "Half these dusty ledgers probably map out forgotten vaults. Think the archivists notice if I browse?",
            "Quiet halls and dim alcoves—not bad, though paper weighs too much for how little it sells for.",
        ),
        "enter_fortress": (
            "A secret hideout inside a hollow oak with a stash chest? Now these Forestmen know how to live.",
        ),
        "enter_bell_shrine": (
            "Twenty seconds down a wet granite shaft... there'd better be sunken treasure at the bottom of this well.",
        ),
        "enter_castle": (
            "Royal banners outside and bare stone halls within... keep your voice low before the castle guard takes notice.",
        ),
        "enter_tomb_general": (
            "Smells like old traps and older treasure. Keep your eyes peeled for gilded chests—I'll work the shadows.",
            "Twenty-five chambers means twenty-five chances at a fat loot chest. Wonder how much gold's buried in here?",
        ),
        "enter_tomb_caverns": (
            "Dwarven mine shafts mean uncut gems and heavy gold veins. Let's not walk out of here light.",
        ),
        "enter_tomb_grotto": (
            "Smuggler's sea-cave, eh? Pirates never guard empty crates—there's bound to be contraband silver in here.",
        ),
        "enter_tomb_arcane": (
            "Strange glowing relics or ancient gold—doesn't matter to me, as long as Vespera pays top silver for it.",
            "Plenty of pitch-black corners in these halls... let's see what treasures these cultists hoarded.",
        ),
        "biome_crownwatch": (
            "Lot of fat coin purses jingling along this Faire road... relax, I'm strictly window-shopping. Mostly.",
            "Too many Crownwatch watchmen on these cobblestones—keep moving and don't draw eyes.",
        ),
        "town_lay_low": (
            "I'm gonna lay low for a while.",
            "Too many guards on patrol around here... gonna lay low in the shadows for a bit.",
            "Blending into the shade—wake me when we're back where the treasure is.",
        ),
        "biome_cold": (
            "Frozen boots ruin a clean sneak. There'd better be warm gold waiting at the end of this snowdrift.",
        ),
        "biome_arid": (
            "Way too bright out on these open flats—nowhere decent to throw a shadow.",
        ),
        "biome_hollow_fen": (
            "Glowing spore-mist and marsh lanterns... eerie, sure, but nobody spots a dark cloak out here.",
            "Watch your step off the planks—wet bog mud ruins good leather boots fast.",
        ),
        "biome_coast": (
            "Where there's a quiet cove and a lighthouse, there's smuggler silver stashed nearby.",
        ),
        "biome_dwarven": (
            "Loaded minecarts and exposed gold seams everywhere... try not to stare too obviously.",
        ),
        "biome_wilds": (
            "Deep tree shade and winding trails... practically tailor-made for an ambush. Watch your coin purse.",
            "Quiet paths and long shadows. If anything jumps us out here, they won't see me second.",
        ),
        "notice_board": (
            "Let's read the fine print—is there real gold in this job, or just pocket lint?",
            "Bounties, courier drops, supply runs... pick whichever notice pays the heaviest pouch.",
        ),
        "notice_claimed": (
            "Now that's the clink of coin I like hearing. Pleasure doing business.",
        ),
        "loot_chest": (
            "Music to my ears—check the shine on that haul! Always peek behind the pillars for a second chest.",
            "Cracked right open. Let's see if there's something Renowned glinting at the bottom.",
        ),
        "lockpick_success": (
            "Click—tumblers gave right up. Stand back and count the shine!",
            "Child's play. Never met an iron padlock that truly wanted to stay shut.",
            "Clean pick, zero scratches. Let's see what they thought was worth locking up!",
        ),
        "lockpick_fail": (
            "Blast—tripwire inside the latch! Watch out—",
            "Snapped a pin on an arcane ward—BRACE!",
        ),
        "enemy_flee": (
            "Smart move running—shame they didn't drop their coin pouch on the way out.",
            "Look at 'em bolt. Watch your step in case they're luring us toward a trap.",
        ),
        "enemy_mercy": (
            "Begging on their knees? Tell 'em mercy costs extra.",
        ),
        "spot_fiend_alien": (
            "No pockets to pick on that thing... aim for whatever glowing bit holds it together!",
        ),
    },
}

# Vivid orange used for all hired-mercenary lines in the chat pane, so companion remarks stand out
# from explorer chatter (near-white), townsfolk (cream/blue), and combat log entries (pale amber).
MERCENARY_CHAT_RGB: tuple[int, int, int] = (255, 146, 44)

_ARCANE_TOMB_THEMES: frozenset[str] = frozenset({"astral_realm", "forsaken_chapel", "desecrated_fane"})
_FIEND_OR_ALIEN_SPECIES: frozenset[str] = frozenset({
    "tesseract",
    "arch_tesseract",
    "machine_elf",
    "overseer",
    "echo_shade",
    "quicksilver",
    "cosmic_tear",
    "brimstone_imp",
    "cobalt_demon",
    "soot_imp",
    "seer",
    "candelabra_wraith",
    "sconce_crawler",
})


def merc_dialogue_key_for_tomb(theme: str) -> str:
    """Map a roguelike dungeon theme id to the appropriate mercenary situational dialogue key."""
    if theme in _ARCANE_TOMB_THEMES:
        return "enter_tomb_arcane"
    if theme == "echoing_caverns":
        return "enter_tomb_caverns"
    if theme == "smugglers_grotto":
        return "enter_tomb_grotto"
    return "enter_tomb_general"


def merc_dialogue_key_for_biome(biome_id: str) -> str:
    """Map an overworld biome id to the appropriate mercenary situational dialogue key."""
    if biome_id == "crownwatch":
        return "biome_crownwatch"
    if biome_id in ("taiga", "alpine"):
        return "biome_cold"
    if biome_id in ("mesa", "badlands", "caldera"):
        return "biome_arid"
    if biome_id in ("hollow", "fen"):
        return "biome_hollow_fen"
    if biome_id == "coast":
        return "biome_coast"
    if biome_id == "dwarven":
        return "biome_dwarven"
    return "biome_wilds"


def is_fiend_or_alien_monster(target: object) -> bool:
    """Return True if `target` (a `Monster` instance or display name) is an arcane fiend or Astral entity."""
    if isinstance(target, str):
        low = target.strip().lower()
        return any(
            tok in low
            for tok in (
                "tesseract",
                "machine elf",
                "overseer",
                "echo shade",
                "quicksilver",
                "cosmic tear",
                "brimstone imp",
                "soot imp",
                "seer",
                "candelabra wraith",
                "sconce crawler",
            )
        )
    fam = str(getattr(target, "family", "") or "").lower()
    sp = str(getattr(target, "species_id", "") or "").lower()
    return fam == "fiend" or sp in _FIEND_OR_ALIEN_SPECIES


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
        self.summoner_id = "player"
        self.summon_lifetime = None
        self.campfire_regen_timer: float = 0.0
        self.speech_text: str = ""
        self.speech_until: float = 0.0
        self.speech_cooldown_until: float = 0.0
        self._last_zone_speech_at: float = -99.0
        self._speech_rng: random.Random = random.Random()
        self._recent_speech: list[str] = []
        self._out_of_ammo_warned: bool = False
        self._stowed_ranged_item: InventoryItem | None = None
        self._swapped_melee_item: InventoryItem | None = None
        self.sync_gear_stats(preserve_hp_ratio=False)

    def maybe_speak(
        self,
        event_key: str,
        now_s: float,
        *,
        chance: float = 0.45,
        cooldown_s: float = 11.0,
        duration_s: float = 5.0,
        rng=None,
        force: bool = False,
        ignore_cooldown: bool = False,
    ) -> str | None:
        """Occasionally select a non-repeating situational flavor line for this mercenary."""
        if not self.alive or self.removed:
            return None
        pool = MERCENARY_DIALOGUE.get(self.species_id, {}).get(event_key, ())
        if not pool:
            return None
        r = rng if rng is not None else self._speech_rng
        if not force:
            if ignore_cooldown:
                if (now_s - self._last_zone_speech_at) < 1.5:
                    return None
            elif now_s < self.speech_cooldown_until:
                return None
            if r.random() >= max(0.0, min(1.0, chance)):
                return None
        fresh = [ln for ln in pool if ln not in self._recent_speech]
        if not fresh and len(pool) > 1 and self._recent_speech:
            fresh = [ln for ln in pool if ln != self._recent_speech[-1]]
        line = r.choice(fresh if fresh else pool)
        self.speech_text = line
        self.speech_until = now_s + duration_s
        self.speech_cooldown_until = max(self.speech_cooldown_until, now_s + cooldown_s)
        if ignore_cooldown:
            self._last_zone_speech_at = now_s
        self._recent_speech.append(line)
        if len(self._recent_speech) > 6:
            self._recent_speech.pop(0)
        return line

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
    def characteristics(self) -> tuple[MercenaryCharacteristic, ...]:
        """Return this mercenary's structured innate characteristics."""
        return MERCENARY_CHARACTERISTICS.get(self.species_id, ())

    def has_characteristic(self, char_id: str) -> bool:
        """Return True if this mercenary possesses the characteristic `char_id`."""
        return any(c.id == char_id for c in self.characteristics)

    def characteristic_value(self, char_id: str, default: float = 0.0) -> float:
        """Return the numeric value associated with characteristic `char_id`, or `default`."""
        for c in self.characteristics:
            if c.id == char_id:
                return float(c.value)
        return float(default)

    @property
    def can_pick_locks(self) -> bool:
        return self.has_characteristic("lockpicking") and self.lockpick_chance > 0.0

    @property
    def lockpick_chance(self) -> float:
        return max(0.0, min(1.0, self.characteristic_value("lockpicking", 0.0)))

    def can_attempt_lockpick(self, *, hostiles_engaged: bool = False) -> tuple[bool, str]:
        """Check whether this mercenary can currently attempt picking a locked chest."""
        if not self.can_pick_locks:
            return False, f"{self.name} does not know how to pick locks."
        if not self.alive or self.removed:
            return False, f"{self.name} is not alive to pick the lock."
        if self.is_stopped:
            return False, f"{self.name} is frozen in time and cannot pick locks!"
        if self.engaged or hostiles_engaged:
            return False, f"{self.name} cannot pick locks while in combat!"
        return True, ""

    def roll_lockpick(self, *, rng: random.Random | None = None) -> bool:
        """Roll lockpicking success (e.g. 75% for Vex)."""
        r = rng if rng is not None else self._rng
        return r.random() < self.lockpick_chance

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

    def get_equipped_weapon(self):
        """Return the runtime `Weapon` adapter for this mercenary's equipped weapon slot, or `None` if unarmed."""
        eq_w = self.inventory.get_equipped("weapon")
        if eq_w is None:
            return None
        from assets.weapons import weapon_from_inventory_item

        return weapon_from_inventory_item(eq_w)

    def get_equipped_ranged_weapon(self):
        """Return the equipped `RangedWeapon` if this mercenary is wielding a ranged weapon, else `None`."""
        from assets.weapons import RangedWeapon

        wpn = self.get_equipped_weapon()
        return wpn if isinstance(wpn, RangedWeapon) else None

    @property
    def has_ranged_weapon_equipped(self) -> bool:
        return self.get_equipped_ranged_weapon() is not None

    def get_equipped_staff_caster(self):
        """Return the equipped magic staff if it still holds charges of a ranged offensive spell
        (Magic Bolt family or Adept's Bolt), else `None`."""
        from assets.magic.spells import MagicBolt
        from assets.weapons import InventoryStaffWeapon

        wpn = self.get_equipped_weapon()
        if not isinstance(wpn, InventoryStaffWeapon) or not wpn.can_cast_spell:
            return None
        sp = wpn.get_active_spell()
        if sp is not None and (isinstance(sp, MagicBolt) or sp.id == "adept_bolt"):
            return wpn
        return None

    @property
    def has_depleted_ranged_staff(self) -> bool:
        """True when the equipped staff is bound to a ranged offensive spell but has no charges left."""
        from assets.magic.spells import MagicBolt
        from assets.weapons import InventoryStaffWeapon

        wpn = self.get_equipped_weapon()
        if not isinstance(wpn, InventoryStaffWeapon) or not wpn.has_active_spell or wpn.can_cast_spell:
            return False
        sp = wpn.get_active_spell()
        return sp is not None and (isinstance(sp, MagicBolt) or sp.id == "adept_bolt")

    def ranged_standoff_range(self) -> float | None:
        """Firing range for the equipped ranged weapon / charged staff, or `None` when fighting in melee."""
        r_wpn = self.get_equipped_ranged_weapon()
        if r_wpn is not None:
            return float(r_wpn.reach)
        staff = self.get_equipped_staff_caster()
        if staff is not None:
            sp = staff.get_active_spell()
            return min(12.5, float(getattr(sp, "cast_range", 12.5)))
        return None

    def swap_to_melee_weapon(self) -> str | None:
        """Sheathe the current ranged weapon/spent staff and equip the best carried melee weapon.

        Returns the equipped melee weapon's name, or `None` if no melee weapon is carried.
        """
        from assets.weapons import InventoryStaffWeapon, MeleeWeapon, RangedWeapon, weapon_from_inventory_item
        from core.inventory import equip_slot_key

        best_idx: int | None = None
        best_score = -1.0
        for idx, it in enumerate(self.inventory.active_bag.slots):
            if it is None or it.equipped or equip_slot_key(it) != "weapon":
                continue
            try:
                w = weapon_from_inventory_item(it)
            except Exception:
                continue
            if isinstance(w, RangedWeapon) or not isinstance(w, MeleeWeapon):
                continue
            if isinstance(w, InventoryStaffWeapon) and w.has_active_spell:
                continue
            score = (float(w.min_damage) + float(w.max_damage)) / 2.0
            if score > best_score:
                best_idx, best_score = idx, score
        if best_idx is None:
            return None
        prev = self.inventory.get_equipped("weapon")
        ok, _msg = self.inventory.equip_slot(best_idx)
        if not ok:
            return None
        self._stowed_ranged_item = prev
        self._swapped_melee_item = self.inventory.get_slot(best_idx)
        self.sync_gear_stats()
        return self._swapped_melee_item.name

    def try_resume_ranged_weapon(self) -> str | None:
        """Re-draw the ranged weapon/staff stowed by `swap_to_melee_weapon` once it is usable again
        (ammo restocked or staff recharged). Returns its name, or `None` if nothing changed."""
        stowed = getattr(self, "_stowed_ranged_item", None)
        melee = getattr(self, "_swapped_melee_item", None)
        if stowed is None:
            return None
        slots = self.inventory.active_bag.slots
        if stowed not in slots or melee is None or not melee.equipped or stowed.equipped:
            # Gear was moved/changed by the player: forget the stowed weapon.
            self._stowed_ranged_item = None
            self._swapped_melee_item = None
            return None
        from assets.magic.spells import MagicBolt
        from assets.weapons import InventoryStaffWeapon, RangedWeapon, weapon_from_inventory_item

        try:
            w = weapon_from_inventory_item(stowed)
        except Exception:
            return None
        if isinstance(w, RangedWeapon):
            usable = self.inventory.has_ammo(w.ammo_type, 1)
        elif isinstance(w, InventoryStaffWeapon):
            sp = w.get_active_spell()
            usable = w.can_cast_spell and sp is not None and (isinstance(sp, MagicBolt) or sp.id == "adept_bolt")
        else:
            usable = False
        if not usable:
            return None
        ok, _msg = self.inventory.equip_slot(slots.index(stowed))
        if not ok:
            return None
        self._stowed_ranged_item = None
        self._swapped_melee_item = None
        self.sync_gear_stats()
        return stowed.name

    @property
    def has_ammo_for_equipped_weapon(self) -> bool:
        r_wpn = self.get_equipped_ranged_weapon()
        if r_wpn is None:
            return True
        return self.inventory.has_ammo(r_wpn.ammo_type, 1)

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

    def take_damage(
        self,
        amount: int,
        from_x: float = 0.0,
        from_z: float = 0.0,
        knockback: float = 0.0,
    ) -> tuple[int, bool]:
        """While its shield is raised, a mercenary may block a frontal blow (Dexterity roll) and soften it."""
        effective_dmg = max(1, int(amount))
        block_red = int(getattr(self._gear_stats, "shield_block_reduction", 0))
        kb = knockback
        self.guard_hold_timer = max(self.guard_hold_timer, 1.5)
        self.last_blocked = False
        if block_red > 0 and self.try_block(from_x, from_z):
            effective_dmg = max(1, effective_dmg - block_red)
            kb = knockback * 0.75
            self.last_blocked = True
        return super().take_damage(effective_dmg, from_x, from_z, kb)

    @property
    def has_shield_equipped(self) -> bool:
        return int(getattr(self._gear_stats, "shield_block_reduction", 0)) > 0

    @property
    def block_dexterity(self) -> int:
        return int(getattr(self._gear_stats, "dexterity", 10))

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
        standoff = self.ranged_standoff_range()
        if standoff is not None:
            return standoff
        return 2.15

    @property
    def attack_cooldown(self) -> float:
        r_wpn = self.get_equipped_ranged_weapon()
        if r_wpn is not None:
            return max(0.42, float(r_wpn.cooldown) * self._gear_stats.attack_cooldown_multiplier)
        return max(0.55, 1.15 * self._gear_stats.attack_cooldown_multiplier)

    @property
    def collision_radius(self) -> float:
        return 0.52

    SCROUNGE_TRIGGER_CHANCE: float = 0.05
    SCROUNGE_FIND_CHANCE: float = 0.10
    SCROUNGE_RANGE: float = 16.0

    def roll_scrounge_trigger(self, rng: random.Random | None = None) -> bool:
        """Innate passive (not a spell): 5% chance after combat ends to rummage a fallen foe."""
        if not self.alive or self.removed:
            return False
        return (rng or random).random() < self.SCROUNGE_TRIGGER_CHANCE

    def try_whirlwind(self, dt: float, hostiles: list[Monster]) -> list[tuple[Monster, int]]:
        """Periodically spin 360 degrees with the battle-axe, cleaving all hostile enemies within 2.85u."""
        if self.whirlwind_timer > 0.0:
            self.whirlwind_timer = max(0.0, self.whirlwind_timer - dt)
            self.whirlwind_spin_deg = (self.whirlwind_spin_deg + dt * 960.0) % 360.0
        if self.whirlwind_cooldown_timer > 0.0:
            self.whirlwind_cooldown_timer = max(0.0, self.whirlwind_cooldown_timer - dt)
        if not self.alive or self.whirlwind_cooldown_timer > 0.0 or self.has_ranged_weapon_equipped:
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
        self.town_lay_low_cooldown: float = 14.0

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
        standoff = self.ranged_standoff_range()
        if standoff is not None:
            return standoff
        return 1.90

    @property
    def attack_cooldown(self) -> float:
        r_wpn = self.get_equipped_ranged_weapon()
        if r_wpn is not None:
            return max(0.42, float(r_wpn.cooldown) * self._gear_stats.attack_cooldown_multiplier)
        return max(0.45, 0.85 * self._gear_stats.attack_cooldown_multiplier)

    @property
    def collision_radius(self) -> float:
        return 0.44

    def trigger_town_phase(self, duration_s: float = 8.0) -> None:
        """Slip into shadow-stealth while laying low in town or civilized interiors."""
        if not self.alive or self.removed:
            return
        self.stealth_active = True
        self.stealth_timer = max(self.stealth_timer, duration_s)
        self.stealth_cooldown = max(self.stealth_cooldown, duration_s + 6.0)

    def tick_stealth(
        self,
        dt: float,
        *,
        target_enemy: Monster | None = None,
        in_town: bool = False,
    ) -> str | None:
        """Conditionally trigger stealth phase on ambush, low health, or laying low in town."""
        if self.stealth_flash_timer > 0.0:
            self.stealth_flash_timer = max(0.0, self.stealth_flash_timer - dt)
        if self.stealth_cooldown > 0.0:
            self.stealth_cooldown = max(0.0, self.stealth_cooldown - dt)
        if self.town_lay_low_cooldown > 0.0:
            self.town_lay_low_cooldown = max(0.0, self.town_lay_low_cooldown - dt)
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

        # 3. Persona behavior: Vex occasionally phases into shadow-stealth to lay low while in town
        if in_town and target_enemy is None and self.town_lay_low_cooldown <= 0.0:
            self.town_lay_low_cooldown = self._rng.uniform(28.0, 48.0)
            if self._rng.random() < 0.55:
                self.trigger_town_phase(8.0)
                return "lay_low"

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
