"""Concise in-world flavor descriptions for every bestiary species.

Kept separate from class docstrings so engineers can document implementation
details, constants, and AI mechanics in Python docstrings while the Wiki
presents consistent, atmospheric lore.

Monster subclasses may also define a ``lore`` class attribute, which takes
precedence over this mapping during Wiki export.
"""

from __future__ import annotations

MONSTER_LORE: dict[str, str] = {
    # Undead & Catacombs
    "skeleton": (
        "A rattling assembly of sun-bleached bones animated by stubborn malice, "
        "prowling forgotten ruins and canyon crypts."
    ),
    "zombie": (
        "A lurching, hollow-eyed corpse that shambles relentlessly toward the living, "
        "shrugging off blows that would fell a mortal."
    ),
    "dweller": (
        "A hulking, red-eyed revenant from the deepest vaults of Crownwatch. "
        "Slow to lumber forward, yet a single crushing blow can shatter shield and bone alike."
    ),
    "embalmed": (
        "A linen-swathed corpse steeped in caustic alchemical brine rather than dry resin, "
        "hurling stoppered vials of sizzling acid at intruders who dare its halls."
    ),
    "gravestepper": (
        "A withered, blue-green assassin of the dark vaults that keeps to the shadows "
        "and flings venom-tipped stars from beyond blade's reach."
    ),
    "ectoplasm": (
        "A luminescent green apparition haunting the Crownwatch Catacombs, shifting between "
        "a drifting mist that blades slip through and a dense core that turns aside sorcery."
    ),
    "rotten": (
        "A swollen, mouldering corpse too far gone to be called a zombie, heavier in the arm "
        "and far harder to put down."
    ),
    "lich": (
        "A crowned sorcerer who refused the grave, drifting above the flagstones of the Sunken Tomb "
        "in orange and gold while the bones around it get to their feet."
    ),
    "revenant": (
        "A greater lich wrapped in purple and gold, gliding through the Desecrated Fane and calling "
        "its rotting congregation up in fives."
    ),
    "mummy": (
        "An ancient, linen-wrapped guardian of the Sunken Tomb whose ember-red eyes "
        "glow beneath centuries of desert dust."
    ),
    "ghost": (
        "A pale, hunched spectre drifting through the Sunken Tomb. "
        "It blinks silently across chambers, and ordinary steel often passes straight through its form."
    ),
    "mage": (
        "A crowned skeletal arcanist draped in tattered violet silk, keeping its distance "
        "while flinging bolts of cold eldritch light."
    ),
    "undead_cleric": (
        "An armored skeletal prelate in battered plate and helm, murmuring grim litanies "
        "that knit shattered bones and bolster nearby undead."
    ),
    "dread_skull": (
        "A colossal disembodied skull drifting through the Ossuary, conjuring slow, "
        "pulsing orbs of entropic shadow that sap the vitality of all they touch."
    ),
    "zombie_dwarf": (
        "A frost-pale, decayed dwarven delver still clutching its rusted pickaxe "
        "in the echoing dark beneath the mountains."
    ),
    "drowned_deckhand": (
        "A waterlogged buccaneer in salt-bleached rags, dragging barnacles and a rusted "
        "cutlass through the flooded coves of Smuggler's Grotto."
    ),

    # Forsaken Chapel & Cultists
    "acolyte": (
        "A hunched, shadow-faced initiate in crimson-and-gold vestments, "
        "murmuring dark wards and hurling bolts of chapel sorcery."
    ),
    "hierophant": (
        "An upright cult prelate in black-and-gold robes clutching a gilded tome, "
        "chanting zealot hymns that drive nearby followers into fearless devotion."
    ),
    "congregation": (
        "Five hooded kneeling acolytes bound into a single hushed choir. "
        "Rooted in solemn prayer, their chorus whips every nearby foe into blinding speed and fury."
    ),
    "censer_bearer": (
        "A hooded guardian of the Forsaken Chapel who swings a heavy, smoking brass censer "
        "on iron chains like a thunderous flail."
    ),
    "cultist": (
        "A tall, gaunt zealot of Old Cinderstead draped in floor-length robes and a stark square hood. "
        "Its smoking chained censer tears open rifts that intermittently summon Brimstone Imps and Cobalt Demons."
    ),
    "chapel_guardian": (
        "A towering winged gargoyle carved from weathered grey stone, watching silently "
        "over the Forsaken Chapel before descending with a massive battle axe."
    ),
    "candelabra_wraith": (
        "A hovering tarnished-brass candelabra crowned with five crooked tapers burning "
        "in spectral flame; as each candle snuffs out in arcane fire, the wraith closes in."
    ),
    "sconce_crawler": (
        "A cunning fiend disguised as an ordinary brass candle saucer on the chapel floor, "
        "unfolding spindly iron legs to scuttle at anyone who draws too near."
    ),

    # Fiends & Astral Anomalies
    "brimstone_imp": (
        "A darting crimson devil with curled horns, leathery bat wings, and a forked tail, "
        "cackling as it pelts travelers with bolts of brimstone."
    ),
    "cobalt_demon": (
        "A squat, fanged cobalt fiend beating heavy wings just above the stones. "
        "Its mirror-hard hide turns hostile sorcery straight back upon the caster."
    ),
    "soot_imp": (
        "A jet-black little devil with glowing cyan eyes that delights in darting in "
        "for a quick nip before zig-zagging out of reach."
    ),
    "seer": (
        "A floating, veiny eldritch eyeball drifting through the Forsaken Chapel, "
        "calling down searing bolts of golden light from above."
    ),
    "overseer": (
        "A hovering triad of eldritch eyes bound to one will in the Astral Realm. "
        "As each eye falls, the survivors swell larger and channel crackling chains of lightning."
    ),
    "tesseract": (
        "A four-dimensional hypercube anomaly of nested, counter-rotating frames that "
        "blinks across astral chambers, shielding allies in shadow while firing arcane bolts."
    ),
    "arch_tesseract": (
        "The apex anomaly of the Astral Realm's deepest sanctum, ringed by orbiting "
        "obsidian-and-gold comet shards and spoken of in the Crownwatch Chronicle."
    ),
    "sun_pharaoh": (
        "The entombed king of the Sunken Sun Tomb, whose sarcophagus floats before a burning sun disc while severed hands bear the crook and flail."
    ),
    "anvil_warden": (
        "A walking furnace that carries the Eternal Anvil on its back and strikes with a piston hammer."
    ),
    "petrified_titan": (
        "A knuckle-walking ribcage around an amber heart, with a fossil beast's skull and tombstones in its back."
    ),
    "shattered_sentinel": (
        "An empty suit of armour with a broken keep tower for a shoulder, still guarding its throne with a snapped greatsword."
    ),
    "drowned_captain": (
        "The smuggler captain who went down beside the hoard and came back on tentacles, swinging his ship's anchor."
    ),
    "profaned_seraph": (
        "A masked, six-winged effigy that hangs over the Forsaken Chapel's altar, weeping ink."
    ),
    "drowned_abbot": (
        "Head of the Desecrated Fane's drowned order, who wields a great silver bell on his staff and tolls it over the shambling dead."
    ),
    "last_dweller": (
        "A huge painted skull on a long neck over eight stilt limbs, the last thing left awake beneath Crownwatch."
    ),
    "machine_elf": (
        "A diminutive, ever-shifting geometric fiend of spinning polyhedra that shies from "
        "steel, freezing pursuers in time before slipping away."
    ),
    "echo_shade": (
        "A silent, double-bodied void doppelganger haunting the Astral Realm; "
        "its out-of-phase afterimage lets most physical blows pass harmlessly through it."
    ),

    # Wilderness Beasts & Humanoids
    "green_dragon": (
        "A full-grown green dragon of the far southern savannah, where it is nothing special. It bites, and it "
        "plants its feet to sweep the grass with fire."
    ),
    "ember_cobra": (
        "A hooded cobra as long as a longboat. It rears back before it spits, and both its spit and its bite "
        "carry venom."
    ),
    "scavenger": (
        "A hulking, spotted carrion dog of the savannah. Where one sees you the whole pack comes, from more than "
        "one side."
    ),
    "ironhorn": (
        "A vast horned grazer with a hide like plate. Leave it be and it ignores you; strike it and it paws the "
        "ground, then charges in a straight line."
    ),
    "grass_python": (
        "A giant constrictor that lies unseen in the tall grass far inland. It waits for you to walk close, then "
        "strikes and throws a coil round you."
    ),
    "raptor": (
        "A swift, two-legged hunter of the Primeval Jungle with sickle claws and a feathered crest. One cry brings "
        "the whole pack flanking through the ferns, leaping in from the sides."
    ),
    "spitter": (
        "A crested, two-legged jungle lizard that snaps open a bright neck frill before spitting blinding, "
        "venomous globs from the undergrowth."
    ),
    "thornback": (
        "A towering, four-legged armored herbivore lined with twin rows of dorsal plates. Peaceable while grazing, "
        "but provoked it coils and swings its four-spiked tail like a war-flail."
    ),
    "tyrant_rex": (
        "The colossal two-legged apex predator of the Primeval Jungle. When it throws its head back and roars, "
        "step out of its path before the jaws come crashing down."
    ),
    "reef_lobster": (
        "A lobster the size of a pony, slow on mud and far quicker than you in water. When it lifts its claws clear, "
        "step aside, or be held for the rest of them."
    ),
    "mud_crayfish": (
        "Breathing holes in the bare mud mark its burrow. It bursts out in a straight line, and one good blow sends "
        "it flicking backwards out of reach."
    ),
    "sea_scorpion": (
        "A hunter from before the great lizards. The ebb traps it in the pools; the flood gives it the whole of the "
        "Flats. It circles until its tail breaks the surface, then it stabs."
    ),
    "trapjaw_worm": (
        "Nothing shows but a ring of ripples where you stand. Keep moving: it bites where you were. Island rock and "
        "ship's timber are the only floors it cannot come up through."
    ),
    "tidemother": (
        "The oldest thing in the Drowning Flats. Low water pens her in her pit behind her armour; high water sets her "
        "loose without it. When the sea draws back towards her, get out of its path or up onto an island."
    ),
    "badger": (
        "A squat, fearless woodland badger patrolling grassy meadows with a sharp trident "
        "and an iron-rimmed shield."
    ),
    "hedgehog": (
        "A stout meadow soldier with a long pike. Struck up close, it curls into a spiny ball that blades "
        "can barely scratch; wait for it to uncurl or pepper it from range."
    ),
    "bear": (
        "A broad-shouldered Boreal Taiga bear that roams the snowy pines in peace, "
        "yet answers any threat with thunderous paw swipes."
    ),
    "brown_bear": (
        "A dark-coated giant of the Dark Forest, heftier than its northern kin, "
        "lumbering along mossy trails beneath the ancient canopy."
    ),
    "yeti": (
        "A towering woolly white-and-slate brute of the Alpine Peaks that needs neither "
        "blade nor spell, relying on bone-rattling strength alone."
    ),
    "yeti_patriarch": (
        "An ancient, scar-knotted alpha of the frozen summits whose fury erupts when "
        "wounded, shrugging off blows that would stagger lesser beasts."
    ),
    "snow_wolf": (
        "A swift silver-and-white Alpine wolf that courses along windswept snow ridges "
        "in tightly coordinated packs."
    ),
    "brown_horse": (
        "A warm bay mare with dark mane and stockings, keeping steady watch beside "
        "the Royal Forest Road wagon."
    ),
    "mushroom": (
        "A plump wandering toadstool of Mushroom Hollow ringed by drifting golden motes, "
        "placid until disturbed, when it looses glowing spore bolts."
    ),
    "red_salamander": (
        "A fierce crimson-and-black marsh salamander that slithers near cypress roots "
        "and murky waters in Lantern Fen."
    ),
    "goblin": (
        "A scrappy green-skinned Caldera raider clad in soot-stained rags, "
        "prowling the volcanic slopes in chattering packs with a crude club."
    ),
    "orc": (
        "A broad-shouldered dark-green warrior in forged iron plate, "
        "patrolling the Obsidian Caldera alone with a heavy greatsword."
    ),
    "ogre": (
        "A towering, crimson-mohawked brute of the Petrified Badlands armed with a "
        "massive club, grown deadlier still under a shaman's war-chant."
    ),
    "ogre_mage": (
        "A bald, crimson-caped ogre shaman that whips nearby kin into a frenzy "
        "while hurling arcane bolts at intruders."
    ),
    "ogre_warlord": (
        "A colossal, battle-scarred chieftain of the badlands whose towering frame "
        "and ironclad resilience dwarf even its fellow ogres."
    ),
    "pirate": (
        "A swaggering buccaneer of Smuggler's Grotto complete with tricorn hat, "
        "wooden peg leg, bright shoulder parrot, and curved cutlass."
    ),
    "barnacled_hulk": (
        "A monstrous crab crusted in coral and salt-worn barnacles, "
        "scuttling through Smuggler's Grotto with crushing pincers."
    ),
    "sea_hag": (
        "A hunched, kelp-draped brine witch bearing a glowing tide-lantern stave "
        "to hurl surging seawater and weigh intruders down with sluggish hexes."
    ),
    "keep_sapper": (
        "A pint-sized goblin grenadier in brass blast-goggles with a strapped powder keg, "
        "darting in to lob explosive bombs before scampering back to safety."
    ),
    "banner_shaman": (
        "A scarred siege-shaman of Shattered Keep hoisting a crimson-and-bone war banner "
        "whose chants surge every nearby ally with speed and battle fury."
    ),
    "petrified_golem": (
        "A towering colossus fused from badlands sandstone, fossilized timber, and "
        "glowing amber resin, standing vigil within the Ossuary."
    ),
    "flame_totem": (
        "A carved wooden jungle tiki planted by Archwizard magic, painted with "
        "bright ochre, emerald, and ember markings. Brittle if struck, yet it spits "
        "Adept's Fireballs tirelessly until its five-minute enchantment burns away."
    ),
    "runeforge_sentinel": (
        "An ancient dwarven bronze-and-basalt automaton awakened in the Sunken Runeforge Hold, "
        "its furnace core flaring into searing overdrive when battered."
    ),
    "forestman": (
        "A nimble green-tunicked outlaw of the Dark Forest wearing a feathered cap and quiver, "
        "courteous enough to travelers who pay the dusk Toll of the Greenwood."
    ),
    "crownwatch_guard": (
        "An armored royal-blue escort sworn to the Royal Forest Road wagon, "
        "peaceful toward wayfarers unless provoked or the royal horses are harmed."
    ),
    "wyrd_hound": (
        "A gaunt, ash-pelted stray hound of Cinderstead with jagged glowing green Wyrdstone "
        "spines erupting along its ridge, prowling the ruined lanes in restless pairs."
    ),
    "cinder_flagellant": (
        "A tattered, soot-daubed Cinderstead zealot driven mad by the falling comet, "
        "swinging a glowing wyrdstone-crusted bell-censer through the shattered square."
    ),
    "plague_scavenger": (
        "A beaked-mask warband raider picking over Cinderstead's crater for shards, "
        "lobbing volatile green wyrd-flasks before darting back into the rubble."
    ),

    # Mercenaries
    "merc_barbarian": (
        "A fur-clad northern sellsword who wades into the thick of battle, "
        "sweeping a massive battle axe in wide, punishing whirlwinds."
    ),
    "merc_rogue": (
        "A hooded shadow-blade for hire whose nimble footwork and cloak-craft "
        "leave incoming strikes cutting through empty air."
    ),
    "merc_hedge_mage": (
        "A self-taught wanderer with grand arcane instincts and ragged discipline—prone to "
        "botched incantations, yet capable of flashes of uncanny brilliance when the party needs it most."
    ),
    "merc_bard": (
        "A fast-talking, feathered-cap merry-man who keeps a loaded crossbow on one hip and a tuned "
        "instrument on the other, weaving persistent protective ballads for every companion in earshot."
    ),

    # Oozes
    "ozone": (
        "A squat, amber-gold ooze sliding across dungeon stone, "
        "weighing down intruders with syrupy slowness."
    ),
    "ink_blot": (
        "A pitch-black gelatinous ooze with stark white eyes that glides over metallic decks "
        "and tears open gaping patches of void beneath unwary feet."
    ),
    "magma": (
        "A molten red ooze creeping across the Obsidian Caldera under a half-cooled cap, "
        "lobbing gouts of fire from its glowing body."
    ),
    "quicksilver": (
        "A gleaming liquid-chrome ooze of the Astral Realm that splits into twin "
        "faster droplets when battered, hastening itself and nearby allies."
    ),
    "cosmic_tear": (
        "A translucent indigo ooze swirling with starlight, nebula wisps, and a tiny "
        "ringed planet, erupting in radial bursts of astral force."
    ),
    "seaweed": (
        "A clear sea-green jelly drifting along Coral Cove with bright shells and a starfish "
        "suspended inside—placid unless provoked, when it answers with tide and healing waters."
    ),

    # Critters & Props
    "penguin": (
        "A plump little Alpine penguin waddling cheerfully along frozen lakeshores."
    ),
    "butterfly": (
        "A bright-winged Golden Prairie butterfly drifting lazily over sunlit wildflowers."
    ),
    "squirrel": (
        "A nimble, bushy-tailed Emerald Valley squirrel darting between towering pine trunks."
    ),
    "stoat": (
        "A sleek winter-white Boreal Taiga stoat with a black-tipped tail, weaving through snowy pines."
    ),
    "frog": (
        "An emerald-green Lantern Fen frog hopping among mossy hummocks and lily pads."
    ),
    "lantern_turtle": (
        "A rare, gentle marsh turtle of Lantern Fen whose mossy shell bears a warm, "
        "bioluminescent fungus crest."
    ),
    "lizard": (
        "A zippy Petrified Badlands lizard basking on sun-baked sandstone and fossilized logs."
    ),
    "crab": (
        "A coral-red beach crab scuttling sideways across the warm sands of Coral Cove."
    ),
    "glow_moth": (
        "A luminous floating moth drifting softly between the giant glowing toadstools of Mushroom Hollow."
    ),
    "firefly": (
        "A tiny golden Lantern Fen firefly bobbing above the reeds, winking its lantern on and off."
    ),
    "rattlesnake": (
        "A diamond-backed snake sunning itself among the Red-Rock Mesa cacti, buzzing its rattle at anyone who strays too near."
    ),
    "snake": (
        "A slender crimson marsh snake gliding quietly along the mossy banks of Lantern Fen."
    ),
    "sara": (
        "A small black-and-brown tortoiseshell cat who calls the Pinecrest Inn home, "
        "lounging on the upper gallery or curling up downstairs by the hearth."
    ),
    "church_mouse": (
        "A tiny, skittish mouse darting in small groups across the flagstones of the Forsaken Chapel, "
        "bolting at the slightest footstep or clash of steel."
    ),
    "wyrd_rat": (
        "A skittish, soot-furred sewer rat of Cinderstead whose eyes glow sickly green "
        "from nesting beside fallen Wyrdstone shards."
    ),
    "three_eyed_crow": (
        "A ruffled charcoal crow perched among Cinderstead's broken rafters, watching passersby "
        "with a faintly glowing green third eye."
    ),
    "loot_chest": (
        "A heavy iron-bound treasure chest tucked away in forgotten chambers, "
        "waiting to be cracked open for the spoils within."
    ),
}
