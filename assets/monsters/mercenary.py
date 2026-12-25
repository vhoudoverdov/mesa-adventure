"""Hireable permanent Mercenary companions (`BarbarianMercenary`, `RogueMercenary` & `HedgeMageMercenary`).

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
from core.economy import MERCENARY_COST_SCALE
from core.inventory import Inventory, InventoryItem
from core.leveling import CharacterProgression
from core.stats import BASE_STAT_VALUE, STAT_KEYS, CharacterStats, compute_character_stats
from core.diagnostics import note_swallowed


@dataclass(frozen=True)
class MercenaryCharacteristic:
    """Innate class capability carried by a hired mercenary (mechanics only; never shown as UI text)."""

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
    "merc_hedge_mage": (
        MercenaryCharacteristic(
            id="self_taught_grimoire",
            name="Self-Taught Grimoire",
            description=(
                "Knows every Apprentice, Adept and Archmage spell (never Wizard-rank), each with its own "
                "charge pool that he is slow to refill."
            ),
            value=3.0,
        ),
        MercenaryCharacteristic(
            id="streak_of_brilliance",
            name="Streak of Brilliance",
            description="Every 4th cast, or whenever the party is in trouble, he locks in and lands a clean Adept/Archmage spell.",
            value=4.0,
        ),
        MercenaryCharacteristic(
            id="scatterbrained",
            name="Scatterbrained (31%)",
            description=(
                "Fizzles, forgets his notes, grabs the wrong-rank spell or burns extra charges "
                "(about 31% of casts), then insists it technically worked."
            ),
            value=0.31,
        ),
    ),
    "merc_bard": (
        MercenaryCharacteristic(
            id="bardic_repertoire",
            name="Bardic Repertoire",
            description=(
                "Equips Musical Instrument trinkets in his Charm slot to sustain one persistent "
                "Song aura across the player and all friendly companions while alive and present."
            ),
            value=1.0,
        ),
        MercenaryCharacteristic(
            id="crossbow_skirmisher",
            name="Crossbow Skirmisher",
            description="Fights from mid-range with a crossbow and bolts while keeping his Song ringing.",
            value=1.0,
        ),
    ),
}

# Mercenaries level like the player (1 stat point per level, same XP curve) but spend their own points.
# Hires and pre-leveling saves both start at `MERC_START_LEVEL`; points go to the class's favoured stats.
MERC_START_LEVEL: int = 5
MERC_STAT_FOCUS: dict[str, tuple[str, ...]] = {
    "merc_barbarian": ("strength", "vitality"),
    "merc_rogue": ("dexterity", "vitality"),
    "merc_hedge_mage": ("magic", "vitality"),
    "merc_bard": ("dexterity", "magic"),
}


def merc_start_stats(species_id: str) -> dict[str, int]:
    """Core stat totals (STR/DEX/MAG/VIT) of a freshly hired `species_id` mercenary before any gear."""
    prog = CharacterProgression(focus=MERC_STAT_FOCUS.get(species_id, ()))
    prog.set_level(MERC_START_LEVEL)
    prog.auto_spend()
    return {k: BASE_STAT_VALUE + int(prog.allocated_stats.get(k, 0)) for k in STAT_KEYS}


# Three hireables (Torvald `merc_barbarian`, Vex `merc_rogue`, Fennick `merc_hedge_mage`); one is hired at a time and
# their `MONSTER_LEVEL_XP` entries grant 0 XP. Locked `LootChest`s are opened only by Vex (the sole lockpicking mercenary) or by `LockSpell`s
# (`adept_fiddle`, `wizard_disengage`); every attempt springs the trap. Fennick's miscast/brilliance log lines and
# quirk speech are deliberately sparse (`take_log_flavor()` / `_take_speech_flavor()` throttle them; mechanics unchanged).
# Legacy hire prices; `core.economy.MERCENARY_COST_SCALE` lifts them to 2.5k/2.5k/3k (about one Magic item).
MERCENARY_HIRE_BASE_COPPER: dict[str, int] = {
    "merc_barbarian": 250,
    "merc_rogue": 250,
    "merc_hedge_mage": 300,
    "merc_bard": 275,
}

MERCENARY_CATALOG: dict[str, dict] = {
    "merc_barbarian": {
        "species_id": "merc_barbarian",
        "name": "Torvald the Barbarian",
        "class_label": "Barbarian",
        "cost_copper": MERCENARY_HIRE_BASE_COPPER["merc_barbarian"] * MERCENARY_COST_SCALE,
        "characteristics": MERCENARY_CHARACTERISTICS["merc_barbarian"],
        "summary": "Fur-clad northern bruiser wielding a massive battle-axe. Periodically unleashes a 360-degree Whirlwind cleave hitting all nearby foes.",
    },
    "merc_rogue": {
        "species_id": "merc_rogue",
        "name": "Vex the Shadow-Rogue",
        "class_label": "Rogue",
        "cost_copper": MERCENARY_HIRE_BASE_COPPER["merc_rogue"] * MERCENARY_COST_SCALE,
        "characteristics": MERCENARY_CHARACTERISTICS["merc_rogue"],
        "summary": "Agile hooded cutthroat moving in shadow-stealth. Phases through 25% of attacks and picks locked chests out of combat (75% chance).",
    },
    "merc_hedge_mage": {
        "species_id": "merc_hedge_mage",
        "name": "Fennick the Prodigy",
        "class_label": "Hedge-Mage",
        "cost_copper": MERCENARY_HIRE_BASE_COPPER["merc_hedge_mage"] * MERCENARY_COST_SCALE,
        "base_hp": 16,
        "base_atk": 2,
        "characteristics": MERCENARY_CHARACTERISTICS["merc_hedge_mage"],
        "summary": "Self-taught caster who knows every non-Wizard spell. Brilliant when it counts, but fizzles and forgets.",
    },
    "merc_bard": {
        "species_id": "merc_bard",
        "name": "Lirael the Bard",
        "class_label": "Bard",
        "cost_copper": MERCENARY_HIRE_BASE_COPPER["merc_bard"] * MERCENARY_COST_SCALE,
        "base_hp": 20,
        "base_atk": 4,
        "characteristics": MERCENARY_CHARACTERISTICS["merc_bard"],
        "summary": "Fast-talking merry-man wielding a crossbow and musical instruments. Performs persistent party-wide Song buffs while alive and present.",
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
    # Fennick (`merc_hedge_mage`): self-taught prodigy (skimmed restricted tomes in the Crownwatch Library, washed out of
    # Cantor Orin's apprenticeship at the Grand Merchant Faire, pieced his staff together from dungeon salvage).
    # Ambitious, overconfident about "theory", forgetful, and always blames the damp air, the crystal's mood,
    # or a target that "moved out of the mathematical ideal".
    "merc_hedge_mage": {
        "hired": (
            "Fennick, self-taught, Archmage-adjacent! Ignore the 'adjacent'. I've got my notes... somewhere.",
            "Finally, a patron with ambition! Stay behind me and mind the sparks. And the eyebrows.",
        ),
        "enter_tavern": (
            "Ah, a tavern! Perfect for revising my spell notes. Is this ale on my sleeve or my incantation?",
            "Cantor Orin said I'd 'never make a real mage'. Funny, he's not here to see me conjure free soup.",
        ),
        "enter_temple": (
            "Lots of glowing, very little theory. I could improve that blessing in three afternoons.",
            "Brother Aldric's wards are tidy. Mine are... experimental. Please don't stand next to one.",
        ),
        "enter_library": (
            "The Crownwatch Library! I borrowed a restricted tome from here once. Permanently. Don't tell the archivists.",
            "Row after row of footnotes... and I wrote half the good ones on my sleeve. Now where is my sleeve?",
        ),
        "enter_fortress": (
            "A hollow tree with a stash chest? Efficient. Almost as efficient as my spell notes, which are lost.",
        ),
        "enter_bell_shrine": (
            "Bell plus bog water equals terrible acoustics for incantations. I'll whisper everything twice.",
        ),
        "enter_castle": (
            "Royal court wizards have towers and funding. I have a staff made of dungeon salvage and enthusiasm.",
        ),
        "enter_tomb_general": (
            "Tombs! Dusty, damp, and full of free practice targets. Everybody stand back, but not too far back.",
            "Twenty-five chambers? I only remember about fourteen spells. Between us, that's plenty.",
        ),
        "enter_tomb_caverns": (
            "Glowing blue rock... possibly a conductor. Possibly a very bad idea. Let's find out!",
        ),
        "enter_tomb_grotto": (
            "Smuggler's Grotto. The air in here is a disaster for spellcasting. Just so we're clear in advance.",
        ),
        "enter_tomb_arcane": (
            "Astral stonework! Oh, this is nothing like the apprentice exercises. Good. Those were dull.",
            "Floating bells and blinking walls... I want to take notes. Where did I put the notes?",
        ),
        "biome_crownwatch": (
            "Back at the Grand Merchant Faire. Cantor Orin's stall is that way. Let's go the other way.",
            "Lovely cobblestones. Terrible ley-lines. I've been meaning to write a letter about that.",
        ),
        "biome_cold": (
            "Cold air makes the crystal sulk. It's a known thing. I know it because I just made it up.",
        ),
        "biome_arid": (
            "Dry heat is ideal for fire magic. I'd demonstrate, but the last time my eyebrows left.",
        ),
        "biome_hollow_fen": (
            "Lantern Fen! Air thick enough to chew. Any fizzle from here on is entirely the humidity's fault.",
            "Spore-mist is basically free mana. Nobody has proven otherwise. Nobody has tried.",
        ),
        "biome_coast": (
            "Salt air. Terrible for parchment, great for dramatic robes.",
        ),
        "biome_dwarven": (
            "Mountain folk and their rails! Not one footnote in sight. I respect the confidence.",
        ),
        "biome_wilds": (
            "Open skies, clear lines of fire, excellent ambient mana. This is where theory becomes practice!",
            "I'd normally consult my notes now. Let's call it 'improvisation' instead.",
        ),
        "notice_board": (
            "A bounty board! Fine print is not my strength, but I excel at overreading.",
            "Don't accept the one that needs 'precise spell work'. Pick the one with a lot of large targets.",
        ),
        "notice_claimed": (
            "Payment! Excellent, I can finally buy the second half of this staff's crystal.",
        ),
        "loot_chest": (
            "A chest! Probably trapped. Which I'd have known if I hadn't lost my notes on trap runes.",
            "Stand aside, I'll open it with a small, controlled, Adept-grade... never mind, the lid is open.",
        ),
        "locked_chest_blocked": (
            "Locked. Lockpicking is Vex's department; my Fiddle is strictly a staff-and-notes affair. Mostly notes.",
        ),
        "enemy_flee": (
            "Running away? That's the intended result of a very carefully chosen spell. Yes.",
            "See that? Strategic intimidation. I'm told that's an Archmage thing.",
        ),
        "enemy_mercy": (
            "Mercy? I think my notes covered that. I think they said 'accept it'.",
        ),
        "spot_fiend_alien": (
            "A genuine arcane entity! I've read about that. I think I read about that. Let me find the page...",
            "Don't panic, nobody panic. I have a spell for this. I have eleven. One of them is for this.",
        ),
        # --- Combat quirks (emitted by the hedge-mage's casting AI) ---
        "cast_brilliant": (
            "AH! There it is! Look at the clean casting on that! Archmage-tier, I told you!",
            "Everything just clicked into place! This is what the Library tomes were all about!",
            "Perfect cadence, perfect rhythm! Somebody write this down, since I can't find my notes.",
        ),
        "cast_fizzle": (
            "That technically worked! The target simply moved out of the mathematical ideal.",
            "It fizzled as intended. I wanted to see how it fizzles. For research.",
            "The crystal's in a mood. Don't look at it, it gets worse.",
        ),
        "cast_fizzle_damp": (
            "It's the damp air! Anyone can see the damp air. A proper dry room and that would have gone off.",
            "Too much humidity in this place, the incantation went limp. Completely the humidity's fault.",
            "In a dry chamber that would have been devastating. Truly. Look at the air in here!",
        ),
        "cast_forgot": (
            "Hold on, hold on... I wrote this one on my sleeve... it says... 'buy lamp oil'?",
            "Give me a moment, it's on this parchment. Somewhere. In this very pocket. No, the other pocket.",
            "Hmm... was it three syllables or four? Don't move anybody, I'll check my notes.",
        ),
        "cast_wrong_rank_under": (
            "That was the introductory version! I was warming up. Obviously.",
            "A tiny bolt? Deliberate. Conserving arcane momentum. It's a method.",
            "Wrong spell! Right spell? Nobody check the notes, let's just say that was a scalpel.",
        ),
        "cast_wrong_rank_over": (
            "Yes, it was a full Archmage blast on one little thing. It's called thoroughness!",
            "Was that too big for it? No such thing. A mouse needs to learn respect.",
            "I only meant to use the small one! The crystal got ideas of its own!",
        ),
        "cast_wrong_element": (
            "Different element than planned. But have you tested the planned one? Exactly.",
            "Water instead of fire? Bold, creative, entirely intended. No refunds.",
        ),
        "cast_singe": (
            "My sleeve! That's my notes sleeve! Well, was.",
            "Ow-ow-ow, smoke on the cuff. Totally within tolerances.",
        ),
        "cast_overchannel": (
            "I may have poured in a bit extra. You cannot over-prepare a spell! Only under-store it.",
            "Went through the charges a little quick. I'm saving the momentum for later. Somewhere.",
        ),
        "staff_empty": (
            "Come on, you temperamental thing! Don't give me the silent treatment now!",
            "Empty already? Shaking it usually helps. Please don't ask me how often that actually works.",
            "The crystal's sulking. Not out of charges. Sulking. There's a difference. Mostly.",
        ),
        "melee_fallback": (
            "Conserving arcane momentum! The staff also works as a staff!",
            "Whack! Pure theory in motion! Applied wooden theory!",
            "Charges are resting. The staff itself is still perfectly cast-iron. Well, wooden.",
        ),
        "staff_recharged": (
            "Recharged! Right on schedule, exactly as I planned and forgot to say!",
            "She's back! The crystal's mood has improved. Positive reinforcement, you see.",
        ),
        "low_hp_clutch": (
            "Okay, this is the part where I stop messing around! Focus, Fennick, focus!",
            "Right, enough, everyone's in danger, and I remember the incantation! For once!",
        ),
    },
    "merc_bard": {
        "hired": (
            "Lirael at your service! Keep the bolts coming and I'll keep the whole company singing.",
            "Coin accepted, chord struck—let's go make a story worth telling at the tavern!",
            "Don't worry about the trouble ahead; I've talked my way out of worse with half a lute string.",
        ),
        "enter_tavern": (
            "Ah, warm hearth, clinking tankards, and an audience that hasn't heard my latest ballad yet!",
            "If the innkeeper asks about last autumn's tab, tell him I'm my own twin brother.",
        ),
        "enter_temple": (
            "Lovely acoustics in here—shame the clerics frown on a jaunty lute solo.",
            "Mind your step, friend. Brother Aldric has a sharper ear for fibs than most magistrates.",
        ),
        "enter_library": (
            "All these dusty histories and not a single stanza about my escape from the sheriff's cellar!",
            "Shhh—I'm whispering, see? Even a minstrel knows not to cross a librarian.",
        ),
        "enter_fortress": (
            "Now this is proper woodland style! Green canopies, hidden walkways, and honest merry-men.",
        ),
        "enter_bell_shrine": (
            "A sunken bell tower in the fen? Bet that bronze bell rings a haunting fifth.",
        ),
        "enter_castle": (
            "High arches, royal banners, and guards who take themselves far too seriously. I love it already.",
        ),
        "enter_tomb_general": (
            "Damp stone, rattling bones, and terrible lighting—nothing a good marching tune won't fix!",
            "Stay in earshot, friend. My song keeps our nerves steady even when the crypts groan.",
        ),
        "enter_tomb_caverns": (
            "Hear that echo off the dwarven rails? Finest natural concert hall under the mountain!",
        ),
        "enter_tomb_grotto": (
            "Salt spray and smugglers' coves—careful, this place practically writes its own sea shanty.",
        ),
        "enter_tomb_arcane": (
            "Floating stone and humming starlight... even I might struggle to talk our way past that.",
        ),
        "biome_crownwatch": (
            "Ah, Crownwatch! Fine markets, finer hats, and at least three bailiffs I'd rather nod to from across the square.",
            "Keep an eye on Vespera's trinket stall—she occasionally tucks a rare instrument behind the charms.",
        ),
        "biome_cold": (
            "Brrr! Cold air's murder on gut strings—let's keep moving before my fingers freeze to the trigger.",
        ),
        "biome_arid": (
            "Dry heat warps good ashwood, friend. Point us toward some shade—or a very lucrative canyon.",
        ),
        "biome_hollow_fen": (
            "Lanterns bobbing over bog water... feels like the opening verse of a cautionary folk song.",
        ),
        "biome_coast": (
            "Warm breeze, bright surf, and not a tax collector in sight. Care for a ballad by the tide?",
        ),
        "biome_dwarven": (
            "Hammer-song on the ridge! Say what you will about mountain folk, they keep impeccable rhythm.",
        ),
        "biome_wilds": (
            "Tall oaks, mossy trails, and a feathered cap—now this is where a merry-man belongs!",
            "Greenwood air always puts a spring in my step and a tune on my strings.",
        ),
        "notice_board": (
            "Let's see who's paying gold for heroics today—and whether they'll pay double for a poem about it.",
        ),
        "notice_claimed": (
            "Heavy purse, clean getaway, and not a scratch on the feather. Drinks are on us!",
        ),
        "loot_chest": (
            "A chest! Let's hope there's a fine instrument or a velvet doublet tucked inside.",
        ),
        "locked_chest_blocked": (
            "I can talk a guard out of his keys, friend, but that iron padlock isn't listening.",
        ),
        "enemy_flee": (
            "Off you go, then! Tell your friends Lirael sends his warmest regards!",
            "See? Half of winning a fight is looking dashing enough to make them reconsider!",
        ),
        "spot_fiend_alien": (
            "Right—I'm fairly certain that thing doesn't speak Common. Crossbow it is!",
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
    uses_character_progression: bool = True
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
        # Like the player: gear on the Equipment page leaves the backpack grid (frees its slot).
        self.inventory.set_paper_doll(True)
        # Own level/XP/stat points, spent automatically on the class's favoured stats.
        self.progress: CharacterProgression = CharacterProgression(focus=MERC_STAT_FOCUS.get(self.species_id, ()))
        self.progress.set_level(MERC_START_LEVEL)
        self.progress.auto_spend()
        self.inventory.requirement_provider = lambda: (self.progress.level, self.progress.allocated_stats)
        self._gear_stats: CharacterStats = compute_character_stats(
            self.inventory, None, allocated_stats=self.progress.allocated_stats
        )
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
    def char_level(self) -> int:
        """Character level (distinct from `Monster.level`, the difficulty tier used for XP scaling)."""
        return self.progress.level

    @property
    def stat_totals(self) -> dict[str, int]:
        """Live STR/DEX/MAG/VIT totals (baseline + spent points + equipped gear)."""
        return self._gear_stats.as_dict()

    def set_char_level(self, level: int) -> None:
        """Reset to `level` (1 stat point per level beyond 1), re-spending every point on the class focus stats."""
        self.progress.set_level(level)
        self.progress.auto_spend()
        self.sync_gear_stats()

    def award_xp(self, amount: int):
        """Grant XP, auto-assign any new stat points, and refresh derived stats. Returns the `LevelUpResult`."""
        res = self.progress.add_xp(amount)
        if res.levels_gained > 0:
            self.progress.auto_spend()
            self.sync_gear_stats()
        return res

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
    def level(self) -> int:
        return self.progress.level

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
            if self.inventory.unmet_requirements(it):
                continue  # too heavy / too advanced for this mercenary right now
            try:
                w = weapon_from_inventory_item(it)
            except Exception:
                note_swallowed()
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
        self._gear_stats = compute_character_stats(
            self.inventory, None, allocated_stats=self.progress.allocated_stats
        )
        new_max = self.max_hp
        if preserve_hp_ratio and old_hp > 0:
            diff = new_max - old_max
            self.hp = max(1, min(new_max, old_hp + max(0, diff)))
        else:
            self.hp = min(new_max, old_hp) if old_hp > 0 else new_max

    def feed_dish(self, dish_item: object) -> tuple[int, str]:
        """Feed a cooked `DishItem` to this mercenary: restores HP and grants Well-Fed combat morale."""
        if not self.alive:
            return 0, f"{self.name} cannot eat right now."
        heal = max(1, int(getattr(dish_item, "heal_hp", 10)))
        before = self.hp
        self.hp = min(self.max_hp, self.hp + heal)
        gained = self.hp - before
        is_mw = bool(getattr(dish_item, "_masterwork", False))
        dur = 360.0 if is_mw else 240.0
        dmg_bonus = 5 if is_mw else 3
        regen_hp = 3 if is_mw else 2
        self.bless_timer = max(self.bless_timer, dur)
        self.bless_damage_bonus = max(self.bless_damage_bonus, dmg_bonus)
        self.regen_timer = max(self.regen_timer, dur)
        self.regen_tick_hp = max(self.regen_tick_hp, regen_hp)
        dname = str(getattr(dish_item, "name", "stew"))
        hp_part = f"+{gained} HP" if gained > 0 else "HP full"
        return gained, f"Fed {dname} ({hp_part}, Well-Fed +{dmg_bonus} dmg for {int(dur)}s)."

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
        """Remove and return every equipped and bagged item (used when a roster-less hire swaps mercs)."""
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
            **self.progress.to_dict(),
        }

    @classmethod
    def from_save_dict(cls, data: dict, x: float, z: float, y: float = 0.0) -> "Mercenary | None":
        if not isinstance(data, dict):
            return None
        sp_id = str(data.get("species_id", "") or "")
        inv = Inventory.from_dict(data.get("inventory") or {}, ensure_starters=False)
        m_cls = MERCENARY_CLASSES.get(sp_id)
        if m_cls is None:
            return None
        merc = m_cls(f"hired_{sp_id}", x=x, z=z, y=y, inventory=inv, seed=42)
        if "level" in data:
            merc.progress.load_dict(data)
        # else: pre-leveling save -> keeps the level-`MERC_START_LEVEL` defaults from construction.
        merc.sync_gear_stats(preserve_hp_ratio=False)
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

    SCROUNGE_TRIGGER_CHANCE: float = 0.10
    SCROUNGE_RANGE: float = 16.0

    def roll_scrounge_trigger(self, rng: random.Random | None = None) -> bool:
        """Innate passive (not a spell): 10% chance after combat ends to scrounge loot from a fallen foe."""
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


# ---------------------------------------------------------------------------
# Fennick the Prodigy (`merc_hedge_mage`) — ambitious, forgetful, all-spells caster
# ---------------------------------------------------------------------------

_HM_DAMAGE: tuple[str, ...] = (
    "apprentice_magic_bolt",
    "apprentice_tidal_bolt",
    "adept_magic_bolt",
    "apprentice_ember_bolt",
    "adept_fireball",
    "apprentice_ice_shard",
    "adept_frost_burst",
    "apprentice_stone_shard",
    "adept_boulder",
    "apprentice_shadow_bolt",
    "adept_shadow_burst",
    "adept_arcane_burst",
    "adept_bolt",
    "adept_void",
    "apprentice_envenom",
)
_HM_CONTROL: tuple[str, ...] = ("adept_slow", "adept_hex_of_frailty", "adept_lullaby", "adept_dread", "apprentice_dispel")
_HM_HEALS: tuple[str, ...] = ("apprentice_heal", "apprentice_regen", "apprentice_bless")
_HM_ELEMENTS: tuple[str, ...] = ("fire", "water", "shadow", "lightning", "nature", "holy")
_HM_WARDS: tuple[str, ...] = tuple(f"{rk}_ward_{el}" for rk in ("apprentice", "adept") for el in _HM_ELEMENTS)
_HM_BUFFS: tuple[str, ...] = ("apprentice_haste", "adept_enrage", "adept_fervor")
_HM_SUMMONS: tuple[str, ...] = (
    "apprentice_summon_skeleton",
    "apprentice_summon_zombie",
    "adept_summon_werebear",
    "adept_summon_gargoyle",
)
_HM_UTILITY: tuple[str, ...] = ("adept_fiddle",)

_HM_KIND_BY_ID: dict[str, str] = {
    "apprentice_magic_bolt": "bolt",
    "apprentice_tidal_bolt": "bolt",
    "adept_magic_bolt": "bolt",
    "apprentice_ember_bolt": "bolt",
    "adept_fireball": "bolt",
    **{sid: "bolt" for sid in ("apprentice_ice_shard", "adept_frost_burst", "apprentice_stone_shard", "adept_boulder",
                               "apprentice_shadow_bolt", "adept_shadow_burst", "adept_arcane_burst")},
    "adept_bolt": "sky",
    "adept_void": "void",
    "adept_slow": "slow",
    "apprentice_envenom": "bolt",
    "adept_hex_of_frailty": "status",
    "adept_lullaby": "status",
    "adept_dread": "status",
    "apprentice_dispel": "status",
    "apprentice_heal": "heal",
    "apprentice_regen": "regen",
    "apprentice_bless": "bless",
    "apprentice_haste": "haste",
    "adept_enrage": "enrage",
    "adept_fervor": "fervor",
    "adept_fiddle": "utility",
    **{sid: "ward" for sid in _HM_WARDS},
    **{sid: "summon" for sid in _HM_SUMMONS},
}


# Every spell Fennick knows: Apprentice and Adept spells only (no Archmage, Wizard or mace-only holy spells; Fiddle included for locked chests).
HEDGE_MAGE_SPELL_IDS: frozenset[str] = frozenset(_HM_KIND_BY_ID)


def hedge_mage_spell_kind(spell_id: str) -> str:
    """Execution category of a spell in Fennick's grimoire (`bolt`, `sky`, `nova`, `ward`, `summon`, ...)."""
    return _HM_KIND_BY_ID.get(spell_id, "")


@dataclass
class ArcaneCastPlan:
    """One decided cast of the Hedge-Mage: what he meant, what actually happens, and what he mutters about it."""

    intended_id: str
    spell_id: str  # spell actually released ("" when nothing comes out: fizzles & forgotten incantations)
    outcome: str  # clean | brilliant | fizzle | forgot | wrong_rank | wrong_element | singe
    target: str = "enemy"  # enemy | player | self
    speech: tuple[str, ...] = ()
    burn_extra: int = 0

    @property
    def kind(self) -> str:
        return hedge_mage_spell_kind(self.spell_id)


class HedgeMageMercenary(Mercenary):
    """Self-taught caster: Archmage-tier instincts, Apprentice-tier discipline.

    Carries an individual `SpellSlot` charge pool for every non-Wizard spell. He casts from a standoff range,
    sometimes fizzles / forgets his notes / grabs the wrong-rank spell / over-channels charges, and every
    `BRILLIANCE_EVERY`th cast (or when the party is in trouble) he locks in and lands a clean spell.
    Out of damage charges he whacks foes with his staff until a couple of charges have trickled back.
    """

    follow_leash: float = 5.0
    spot_range: float = 15.0
    STANDOFF_RANGE: float = 8.6
    RESUME_CHARGES: int = 2
    BRILLIANCE_EVERY: int = 4
    EXTRA_BURN_CHANCE: float = 0.30
    NOTE_PAUSE_S: float = 1.6
    MAX_SUMMONS: int = 2
    # Wards are sporadic: only a small share of support rolls even consider one, and a cast ward shuts the door for a while.
    WARD_CONSIDER_CHANCE: float = 0.12
    WARD_COOLDOWN_S: tuple[float, float] = (35.0, 60.0)
    # Cumulative probability bands of the miscast table (31% of un-inspired casts go wrong).
    MISCAST_BANDS: tuple[tuple[str, float], ...] = (
        ("fizzle", 0.09),
        ("forgot", 0.16),
        ("wrong_rank", 0.26),
        ("wrong_element", 0.29),
        ("singe", 0.31),
    )
    _arcane_spent: bool = False
    _support_cd: float = 0.0
    _summon_cd: float = 0.0
    _ward_cd: float = 0.0
    cast_count: int = 0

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
        """Hire the hedge mage: give a starting staff if none is carried and set up slow spell pools and remark timers."""
        if inventory is None:
            from assets.items import make_inventory_item

            inventory = Inventory()
            staff_item = make_inventory_item("simple_wooden_staff")
            slot_idx = inventory.add_item(staff_item)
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
        from assets.items.rolls import MACE_ONLY_SPELL_IDS
        from assets.magic.spells import MONSTER_ONLY_SPELL_IDS, SPELL_CATALOG, SpellRank, SpellSlot

        self.spell_slots: dict[str, SpellSlot] = {}
        for sid, atk in SPELL_CATALOG.items():
            if (
                atk.rank in (SpellRank.WIZARD, SpellRank.ARCHMAGE)
                or sid in MACE_ONLY_SPELL_IDS
                or sid in MONSTER_ONLY_SPELL_IDS
                or getattr(atk, "is_song", False)
                or getattr(atk, "aura_style", "") == "candlelight"
                or getattr(atk, "player_only", False)
            ):
                continue  # Archmage/Wizard-rank, mace-only holy, monster-only, Bardic Song and player-only light spells
            base_recharge = atk.recharge_seconds
            # He is slow to refill his pools: 60% longer than a regular caster.
            recharge = float(base_recharge) * 1.6 if base_recharge else 16.0
            self.spell_slots[sid] = SpellSlot(atk, recharge_seconds=recharge)
        self.cast_anim_timer: float = 0.0
        self.notes_timer: float = 0.0
        self.staff_shake_timer: float = 0.0
        self.misfire_flash_timer: float = 0.0
        self.pending_speech: list[str] = []
        # Flavor cadence: casting-quirk remarks / miscast log lines are occasional, not every cast.
        self._speech_flavor_cd: float = self._rng.uniform(10.0, 25.0)
        self._log_flavor_cd: float = 0.0
        self.summoned_minions: list[Monster] = []
        self.last_cast_outcome: str = ""
        self.last_cast_spell_id: str = ""
        self.cast_count = 0
        self._arcane_spent = False
        self._support_cd = 0.0
        self._summon_cd = 0.0
        self._ward_cd = 0.0

    # --- identity & stats -------------------------------------------------
    @property
    def species_id(self) -> str:
        return "merc_hedge_mage"

    @property
    def name(self) -> str:
        return "Fennick the Prodigy"

    @property
    def base_max_hp(self) -> int:
        return 16

    @property
    def base_attack_damage(self) -> int:
        return 2

    @property
    def move_speed(self) -> float:
        base = 3.20 * self._gear_stats.move_speed_multiplier
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def attack_range(self) -> float:
        if self.arcane_standoff_active:
            return self.STANDOFF_RANGE
        standoff = self.ranged_standoff_range()
        if standoff is not None:
            return standoff
        return 1.95

    @property
    def attack_cooldown(self) -> float:
        return max(0.55, 1.10 * self._gear_stats.attack_cooldown_multiplier)

    @property
    def collision_radius(self) -> float:
        return 0.46

    # --- grimoire ----------------------------------------------------------

    def damage_charges(self) -> int:
        """Total remaining uses across his offensive spell pools."""
        return sum(self.spell_slots[sid].uses_remaining for sid in _HM_DAMAGE if sid in self.spell_slots)

    @property
    def arcane_standoff_active(self) -> bool:
        """True while he still has offensive charges and keeps casting from range instead of meleeing."""
        return bool(self.alive and not self._arcane_spent)

    def is_magic_exhausted(self) -> bool:
        return bool(self._arcane_spent)

    def _queue_speech(self, key: str) -> None:
        if not key:
            return
        self.pending_speech.append(key)
        if len(self.pending_speech) > 3:
            self.pending_speech.pop(0)

    FLAVOR_SPEECH_GAP_S = (45.0, 80.0)
    FLAVOR_LOG_GAP_S = (30.0, 55.0)

    def take_log_flavor(self) -> bool:
        """True (and re-arm a long cooldown) when a miscast/brilliance log line may be shown."""
        if self._log_flavor_cd > 0.0:
            return False
        self._log_flavor_cd = self._rng.uniform(*self.FLAVOR_LOG_GAP_S)
        return True

    def _take_speech_flavor(self) -> bool:
        if self._speech_flavor_cd > 0.0:
            return False
        self._speech_flavor_cd = self._rng.uniform(*self.FLAVOR_SPEECH_GAP_S)
        return True

    def pop_speech(self) -> list[str]:
        """Drain the dialogue keys queued by casting quirks (the controller turns them into remarks)."""
        out = list(self.pending_speech)
        self.pending_speech.clear()
        return out

    def tick_arcane(self, dt: float) -> None:
        """Advance every spell pool, quirk timer and the spent/resumed staff state."""
        dt = max(0.0, min(float(dt), 0.05))
        if not self.alive:
            return
        for slot in self.spell_slots.values():
            slot.tick(dt)
        self.notes_timer = max(0.0, self.notes_timer - dt)
        self._speech_flavor_cd = max(0.0, self._speech_flavor_cd - dt)
        self._log_flavor_cd = max(0.0, self._log_flavor_cd - dt)
        self.staff_shake_timer = max(0.0, self.staff_shake_timer - dt)
        self.cast_anim_timer = max(0.0, self.cast_anim_timer - dt)
        self.misfire_flash_timer = max(0.0, self.misfire_flash_timer - dt)
        self._support_cd = max(0.0, self._support_cd - dt)
        self._summon_cd = max(0.0, self._summon_cd - dt)
        self._ward_cd = max(0.0, self._ward_cd - dt)
        if self.summoned_minions:
            self.summoned_minions = [m for m in self.summoned_minions if m.alive and not m.removed]
        charges = self.damage_charges()
        if charges <= 0 and not self._arcane_spent:
            self._arcane_spent = True
            self.staff_shake_timer = 1.4
            self._queue_speech("staff_empty")
        elif self._arcane_spent and charges >= self.RESUME_CHARGES:
            self._arcane_spent = False
            self._queue_speech("staff_recharged")

    def _ready(self, sid: str) -> bool:
        slot = self.spell_slots.get(sid)
        return slot is not None and slot.can_cast

    def _tier(self, sid: str) -> int:
        slot = self.spell_slots.get(sid)
        return int(slot.attack.rank.tier) if slot is not None else 0

    def _cast_reach(self, sid: str) -> float:
        slot = self.spell_slots.get(sid)
        if slot is None:
            return 0.0
        reach = float(getattr(slot.attack, "cast_range", 12.5))
        if hedge_mage_spell_kind(sid) == "nova":
            reach = min(reach, 7.0)
        return reach

    def _pick_weighted(self, ids: list[str], weights: dict[str, float]) -> str:
        w = [max(0.05, float(weights.get(sid, 1.0))) for sid in ids]
        return self._rng.choices(ids, weights=w, k=1)[0]

    def _pick_damage_spell(self, enemy: Monster, hostiles: list[Monster], dist: float) -> str | None:
        cands = [
            sid
            for sid in _HM_DAMAGE
            if self._ready(sid) and (hedge_mage_spell_kind(sid) == "nova" or dist <= self._cast_reach(sid))
        ]
        if not cands:
            return None
        if enemy.hp <= 4:
            weak = [sid for sid in cands if self._tier(sid) == 1] or cands
            return self._rng.choice(weak)
        if enemy.hp >= 30:
            return self._pick_weighted(
                cands,
                {
                    "adept_bolt": 3.0,
                    "adept_void": 3.0,
                    "adept_magic_bolt": 3.0,
                    "apprentice_magic_bolt": 0.4,
                    "apprentice_tidal_bolt": 0.4,
                },
            )
        return self._pick_weighted(
            cands,
            {
                "adept_bolt": 3.0,
                "adept_magic_bolt": 3.0,
                "adept_void": 1.0,
                "apprentice_magic_bolt": 2.0,
                "apprentice_tidal_bolt": 1.0,
            },
        )

    def _pick_brilliant_spell(self, enemy: Monster, hostiles: list[Monster], dist: float) -> str | None:
        """The clean, overpowered pick of a streak of brilliance: Adept damage that fits the fight."""

        def ok(sid: str) -> bool:
            return self._ready(sid) and (hedge_mage_spell_kind(sid) == "nova" or dist <= self._cast_reach(sid))

        order: list[str] = ["adept_bolt", "adept_void", "adept_magic_bolt"]
        for sid in order:
            if ok(sid):
                return sid
        return None

    def choose_cast(
        self,
        *,
        enemy: Monster,
        hostiles: list[Monster],
        dist: float,
        player_hp_ratio: float = 1.0,
        dist_player: float = 0.0,
        player_effect_ids: frozenset[str] | set[str] = frozenset(),
        damp_air: bool = False,
    ) -> ArcaneCastPlan | None:
        """Decide what Fennick tries to cast now (and what really comes out). Returns `None` when idle/not ready."""
        if not self.alive or self.is_stopped or self.is_silenced or self.notes_timer > 0.0 or self.attack_cooldown_timer > 0.0:
            return None
        if not self.arcane_standoff_active and not any(self._ready(s) for s in _HM_HEALS):
            return None
        r = self._rng
        own_ratio = self.hp / max(1, self.max_hp)
        in_trouble = own_ratio <= 0.40 or player_hp_ratio <= 0.40
        intended: str | None = None
        target = "enemy"

        # 1. Healing when someone is hurt (player first if in reach).
        heal_target = ""
        if player_hp_ratio <= 0.55 and dist_player <= 10.0:
            heal_target = "player"
        elif own_ratio <= 0.55:
            heal_target = "self"
        if heal_target and r.random() < 0.85:
            if self._ready("apprentice_heal"):
                intended, target = "apprentice_heal", heal_target
            elif self._ready("apprentice_regen") and "apprentice_regen" not in player_effect_ids:
                intended, target = "apprentice_regen", heal_target

        # 2. Opening wards/buffs, then summons for crowds & heavies, then control for tough foes.
        if intended is None and self._support_cd <= 0.0 and r.random() < 0.45:
            # Wards are sporadic: rarely considered at all, on their own long cooldown, and light-weighted when they are.
            ward_ids: list[str] = []
            if self._ward_cd <= 0.0 and r.random() < self.WARD_CONSIDER_CHANCE:
                ward_ids = [s for s in _HM_WARDS if self._ready(s) and s not in player_effect_ids]
            buff_ids = [s for s in _HM_BUFFS + ("apprentice_bless",) if self._ready(s) and s not in player_effect_ids]
            pool = ward_ids + buff_ids
            if pool:
                intended = self._pick_weighted(pool, {s: float(self._tier(s)) * (0.5 if s in ward_ids else 1.0) for s in pool})
                target = "player" if (hedge_mage_spell_kind(intended) in ("ward", "haste", "bless") and r.random() < 0.65) else "self"
        if intended is None and self._summon_cd <= 0.0 and len(self.summoned_minions) < self.MAX_SUMMONS:
            if (len(hostiles) >= 2 or enemy.hp >= 18) and r.random() < 0.35:
                s_ids = [s for s in _HM_SUMMONS if self._ready(s)]
                if s_ids:
                    intended = self._pick_weighted(s_ids, {s: 4.0 - float(self._tier(s)) for s in s_ids})
                    target = "self"
        if intended is None and enemy.hp >= 24 and r.random() < 0.30:
            c_ids = [s for s in _HM_CONTROL if self._ready(s) and dist <= self._cast_reach(s)]
            if c_ids:
                intended = r.choice(c_ids)

        # 3. Damage (the bread and butter).
        if intended is None:
            if not self.arcane_standoff_active:
                return None
            intended = self._pick_damage_spell(enemy, hostiles, dist)
            if intended is None:
                return None
        kind = hedge_mage_spell_kind(intended)
        is_damage = intended in _HM_DAMAGE

        # Streak of brilliance: every Nth cast, or when the party is in real trouble.
        brilliant = ((self.cast_count + 1) % self.BRILLIANCE_EVERY == 0) or (in_trouble and r.random() < 0.6)
        if brilliant:
            # Locked in: any Apprentice-grade or offensive intent is upgraded to a clean Adept/Archmage strike.
            if is_damage or (kind != "heal" and self._tier(intended) <= 1):
                better = self._pick_brilliant_spell(enemy, hostiles, dist)
                if better is not None:
                    intended = better
                    target = "enemy"
            speech = ("low_hp_clutch",) if in_trouble else ("cast_brilliant",)
            return ArcaneCastPlan(intended, intended, "brilliant", target, speech)

        # Miscast table.
        roll = r.random()
        outcome = "clean"
        # Overkill instinct: he can never resist a massive blast against a 1-HP mouse.
        overkill_forced = is_damage and enemy.hp <= 4 and r.random() < 0.30
        if overkill_forced:
            outcome = "wrong_rank"
        else:
            for name, limit in self.MISCAST_BANDS:
                if roll < limit:
                    outcome = name
                    break
        spell_id = intended
        speech: tuple[str, ...] = ()
        if outcome == "fizzle":
            spell_id = ""
            speech = ("cast_fizzle_damp" if damp_air else "cast_fizzle",)
        elif outcome == "forgot":
            spell_id = ""
            speech = ("cast_forgot",)
        elif outcome == "wrong_rank":
            if not is_damage:
                outcome = "fizzle"
                spell_id = ""
                speech = ("cast_fizzle_damp" if damp_air else "cast_fizzle",)
            elif self._tier(intended) >= 2 and not overkill_forced:
                if self._ready("apprentice_magic_bolt") and dist <= self._cast_reach("apprentice_magic_bolt"):
                    spell_id = "apprentice_magic_bolt"
                    speech = ("cast_wrong_rank_under",)
                else:
                    outcome = "clean"
            else:
                big = [
                    s
                    for s in ("adept_bolt", "adept_void", "adept_magic_bolt")
                    if self._ready(s) and dist <= self._cast_reach(s)
                ]
                if big:
                    spell_id = r.choice(big)
                    speech = ("cast_wrong_rank_over",)
                else:
                    outcome = "clean"
        elif outcome == "wrong_element":
            swapped = self._swap_element(intended, dist)
            if swapped is not None:
                spell_id = swapped
                speech = ("cast_wrong_element",)
            else:
                outcome = "clean"
        elif outcome == "singe":
            speech = ("cast_singe",)

        burn_extra = 0
        if spell_id in _HM_DAMAGE and outcome in ("clean", "wrong_rank") and r.random() < self.EXTRA_BURN_CHANCE:
            if self.spell_slots[spell_id].uses_remaining > 1:
                burn_extra = 1
                if not speech:
                    speech = ("cast_overchannel",)
        return ArcaneCastPlan(intended, spell_id, outcome, target, speech, burn_extra)

    def _swap_element(self, spell_id: str, dist: float) -> str | None:
        """Same-rank spell of a different element (Magic<->Tidal bolts, ward elements)."""
        if spell_id == "apprentice_magic_bolt":
            alt = "apprentice_tidal_bolt"
            return alt if self._ready(alt) and dist <= self._cast_reach(alt) else None
        if spell_id == "apprentice_tidal_bolt":
            alt = "apprentice_magic_bolt"
            return alt if self._ready(alt) and dist <= self._cast_reach(alt) else None
        if hedge_mage_spell_kind(spell_id) == "ward":
            rank_prefix, _, element = spell_id.partition("_ward_")
            options = [f"{rank_prefix}_ward_{el}" for el in _HM_ELEMENTS if el != element]
            options = [o for o in options if self._ready(o)]
            return self._rng.choice(options) if options else None
        return None

    def commit_cast(self, plan: ArcaneCastPlan) -> None:
        """Spend the charge(s), start the cooldown & quirk timers, and queue the muttered excuse."""
        if plan.outcome == "forgot":
            self.notes_timer = self.NOTE_PAUSE_S
            self.attack_cooldown_timer = 0.4
            self.attack_swing_timer = 0.0
        else:
            sid = plan.spell_id or plan.intended_id
            slot = self.spell_slots.get(sid)
            if slot is not None:
                slot.uses_remaining = max(0, slot.uses_remaining - 1 - max(0, plan.burn_extra))
                slot.cooldown_timer = float(slot.attack.cooldown)
            self.attack_cooldown_timer = self._rng.uniform(1.0, 1.7)
            self.attack_swing_timer = 0.38
            self.cast_anim_timer = 0.50
            if plan.outcome in ("fizzle", "wrong_rank", "wrong_element"):
                self.misfire_flash_timer = 0.6
            if plan.outcome == "singe" and self.hp > 4:
                self.hp -= 1
                self.hit_flash_timer = 0.24
                self.misfire_flash_timer = 0.6
            kind = hedge_mage_spell_kind(sid)
            if kind in ("ward", "haste", "bless", "enrage", "fervor", "regen"):
                self._support_cd = self._rng.uniform(7.0, 12.0)
                if kind == "ward":
                    self._ward_cd = self._rng.uniform(*self.WARD_COOLDOWN_S)
            elif kind == "summon":
                self._summon_cd = self._rng.uniform(14.0, 24.0)
            self.cast_count += 1
        self.last_cast_outcome = plan.outcome
        self.last_cast_spell_id = plan.spell_id
        if plan.speech and self._take_speech_flavor():
            for key in plan.speech:
                self._queue_speech(key)


class BardMercenary(Mercenary):
    """Lirael the Bard (`merc_bard`) — fast-talking merry-man skirmisher with crossbow & persistent Songs."""

    follow_leash: float = 4.6
    spot_range: float = 15.0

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
            inventory.can_equip_instruments = True
            rng_init = random.Random(int(seed) if seed else 42)
            xbow = make_inventory_item("crossbow", rng=rng_init)
            xbow_slot = inventory.add_item(xbow)
            if xbow_slot is not None:
                inventory.equip_slot(xbow_slot)
            bolts = make_inventory_item("bolts", quantity=50, rng=rng_init)
            inventory.add_item(bolts)
            lyre = make_inventory_item("travelers_lyre", rng=rng_init)
            lyre_slot = inventory.add_item(lyre)
            if lyre_slot is not None:
                inventory.equip_slot(lyre_slot)
        else:
            inventory.can_equip_instruments = True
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
        self.inventory.can_equip_instruments = True
        self._last_announced_song_id: str = ""
        from assets.magic.spells import SONG_SPELL_IDS, SPELL_CATALOG, SpellSlot
        self._song_slots: dict[str, SpellSlot] = {
            sid: SpellSlot(SPELL_CATALOG[sid]) for sid in SONG_SPELL_IDS if sid in SPELL_CATALOG
        }

    @property
    def species_id(self) -> str:
        return "merc_bard"

    @property
    def name(self) -> str:
        return "Lirael the Bard"

    @property
    def base_max_hp(self) -> int:
        return 20

    @property
    def base_attack_damage(self) -> int:
        return 4

    @property
    def move_speed(self) -> float:
        base = 3.55 * self._gear_stats.move_speed_multiplier
        if self.is_hasted:
            base *= self.haste_speed_multiplier
        if self.is_enraged:
            base *= self.enrage_speed_multiplier
        return base

    @property
    def attack_range(self) -> float:
        if self.has_ranged_weapon_equipped:
            return 10.5
        return 2.0

    @property
    def attack_cooldown(self) -> float:
        base = 1.05
        if self.is_hasted:
            base *= 0.80
        if self.is_enraged:
            base *= 0.85
        return max(0.45, base)

    @property
    def collision_radius(self) -> float:
        return 0.44

    def get_equipped_instrument(self):
        """Return the currently equipped musical instrument trinket, or None."""
        return self.inventory.get_equipped("trinket", "instrument")

    def equipped_song_spell(self):
        """Return the `SongSpell` bound to Lirael's equipped instrument, or None."""
        inst = self.get_equipped_instrument()
        if inst is None or not getattr(inst, "spell_id", None):
            return None
        from assets.magic.spells import SPELL_CATALOG

        sp = SPELL_CATALOG.get(str(inst.spell_id))
        if sp is not None and getattr(sp, "is_song", False):
            return sp
        return None

    def sync_party_song(self, player_effects, allies=()) -> tuple[str | None, str | None]:
        """Keep the party-wide persistent Song in sync with Lirael's life & equipped instrument.

        Returns `(started_song_name, stopped_song_name)` when a transition occurs.
        """
        sp = self.equipped_song_spell() if (self.alive and not self.removed) else None
        party_allies = [self]
        for a in (allies or ()):
            if a is not None and a is not self and getattr(a, "is_player_ally", False):
                party_allies.append(a)
        if sp is not None:
            started_name: str | None = None
            cur_eff = player_effects.active_song() if player_effects is not None else None
            if cur_eff is None or cur_eff.spell_id != sp.id:
                if player_effects is not None:
                    player_effects.apply_song(sp, caster_name=self.name)
                if self._last_announced_song_id != sp.id:
                    started_name = sp.name
                    self._last_announced_song_id = sp.id
            for a in party_allies:
                if getattr(a, "alive", False) and not getattr(a, "removed", False):
                    if getattr(a, "active_song_id", "") != sp.id:
                        a.apply_song_aura(sp)
            return started_name, None
        # No active song (dead, dismissed, or instrument unequipped)
        stopped_name: str | None = None
        if player_effects is not None:
            removed = player_effects.clear_songs()
            if removed:
                stopped_name = removed[0]
        for a in party_allies:
            if getattr(a, "active_song_id", ""):
                a.clear_song_aura()
        self._last_announced_song_id = ""
        return None, stopped_name


MERCENARY_CLASSES: dict[str, type[Mercenary]] = {
    "merc_barbarian": BarbarianMercenary,
    "merc_rogue": RogueMercenary,
    "merc_hedge_mage": HedgeMageMercenary,
    "merc_bard": BardMercenary,
}


def create_mercenary(merc_id: str, x: float, y: float, z: float, *, seed: int = 42) -> Mercenary:
    """Instantiate a new hired `Mercenary` by `merc_id` (`merc_barbarian`, `merc_rogue`, `merc_hedge_mage` or `merc_bard`)."""
    cls = MERCENARY_CLASSES.get(merc_id)
    if cls is None:
        raise ValueError(f"Unknown mercenary id: {merc_id}")
    return cls(f"hired_{merc_id}", x=x, z=z, y=y, seed=seed)
