# Emergent Features of Mesa Adventure

Beyond its dungeons, combat, and crafting, **Mesa Adventure** runs an interconnected living-world simulation designed to make the valley feel inhabited, responsive, and unpredictable. Markets drift with supply and demand, wildlife populations rise and fall across four seasons, hundreds of fellow explorers chase profitable zones, and townsfolk gossip about real events happening across the realm.

Everything below happens organically in the background as in-game time passes—and your own hunting, gathering, trading, and adventuring feed directly back into the same systems.

---

## How the Living World Connects

```mermaid
flowchart TD
    CAL["World Calendar & 4 Seasons\n(Spring, Summer, Autumn, Winter)"] --> ECO["Realm Ecology & Food Web\n(Wildlife, Fish, Herbs, Ore)"]
    CAL --> MKT["Living Market & Prices\n(9-Good Supply Chain & Shocks)"]
    ECO -->|"Abundance, regrowth,\nroad safety"| MKT
    ECO -->|"Depleted or lush biomes"| EXP["Roaming & Virtual Explorers\n(24 Visible + ~300 Background)"]
    MKT -->|"Price spikes & gluts"| EXP
    EXP -->|"Harvest pressure &\nmigration waves"| ECO
    EXP -->|"Raw supply &\nstale bounty turnover"| MKT
    EXP -->|"Gossip & Economy chat"| STORY["Rumors, Dialogue & Chronicle\n(Tavern, Chat Tabs, Library Book)"]
    MKT -->|"Passing merchant remarks\n& trade ledger entries"| STORY
    ECO -->|"Seasonal shifts &\ncollapse notices"| STORY
    PLAYER["The Player\n(Hunting, Gathering, Trading, Questing)"] <--> ECO
    PLAYER <--> MKT
    PLAYER <--> INN["Pinecrest Inn & World Pulses\n(Pantry, Notice Board, Regional Buffs)"]
    INN <--> STORY
```

---

## 1. The Living Market, Economy Shifts & Price Patterns

At the heart of the realm's economy is a continuous, NPC-driven trade loop layered over every item's fair appraised value. Merchants do not trade at static prices; instead, the valley's markets breathe in response to gathering, crafting, seasons, random disruptions, and your own transactions.

### Fair Value vs. Merchant Spread
Every item has a baseline **fair appraised value** in copper (scaled by rarity and quality rolls). Vendors always buy below fair value and sell above it:
- **Gear** carries a wider buy/sell spread than **commodities** (potions, ammo, ingredients), so buying an item and immediately selling it back always loses coin.
- Profit comes from real adventuring, gathering, crafting, and **timing the market**—selling into shortages and buying during gluts.

### The Nine-Good Supply Chain
The market tracks nine linked commodities across three tiers, worked by named explorers, artisans, and Faire merchants:
1. **Raw Goods:** *Ore*, *Wild Herbs*, and *Fresh Fish*. Wild herbs and fresh fish are **perishable** and slowly spoil if left sitting in stock.
2. **Processed Goods:** Smiths (including Doran) smelt **Ore → Forged Steel**; apothecaries (Mireille and Sable) brew **Herbs → Potions & Tonics**; cooks and innkeepers (Bramwell, Tomas, and Marta) turn **Fish & Herbs → Hot Meals** (which also spoil over time).
3. **Finished Goods:** Master Garrick forges **Steel → Weapons**, Toren crafts **Steel → Armor**, and Vespera shapes **Ore → Charms & Trinkets**. Meanwhile, the valley's population steadily consumes weapons, armor, charms, tonics, and hot meals every hour.

Because the tiers are chained, a disruption at the bottom ripples upward. An ore shortage eventually makes forged steel scarce, which drives up the price of weapons and armor at the Grand Merchant Faire.

### Drifting Price Patterns & Self-Correction
Each of the nine goods carries a live **price index** ranging from roughly **60% to 190%** of fair value:
- **Gradual Drift:** Prices never teleport wildly from one minute to the next. Instead, each price chases a scarcity target gradually over in-game hours and days, creating readable waves and trends.
- **Self-Correcting Loops:** When a good becomes expensive, gatherers and crafters push harder to produce it while townsfolk cut back on buying it, pulling stock back up. When a good floods the market and turns cheap, production slows and townsfolk buy more, clearing the glut.
- **Unified Buy & Sell Scaling:** Both what a vendor charges and what they pay move together with the live index. Selling a haul of weapons during a military shortage pays noticeably more; buying potions during a herb glut costs noticeably less.

### Merchant Purses & Working Capital
Merchants and crafters operate with real, persistent coin purses:
- Artisans pay out of their own purses to buy raw inputs and earn coin when selling finished goods.
- If a merchant or crafter runs short of coin—for example, if you sell them a massive pile of dungeon loot—their buying power and crafting output temporarily dip, creating knock-on ripples in their supply chain.
- Over several in-game days, merchant purses gradually recover toward their normal baseline through guild credit and stall trade.

### Market Shocks
Periodically (with at most two active at once), the valley experiences **10-to-20-hour supply or demand shocks** that bend prices until the event passes:
- **Supply Disruptions & Booms:** Rockslides choking ore carts in the Dwarven Mountains, rich seams struck at Ironpeak Minehead, bumper herb blooms, creeping herb blights, silver fish runs off Coral Cove, squalls keeping boats off the water, dwarven steel caravans arriving at Crownwatch, and road bandits stalling apothecary wagons in the Dark Forest.
- **Demand Surges:** Crownwatch garrison musters buying blades by the crate, Crownwatch Escorts ordering wagonloads of plate armor, festival crowds snapping up charms at the Faire, harvest feasts doubling kitchen demand, and fever scares sending everyone to stock up on tonics.

### Your Footprint in the Economy
You are an active market participant, not an outside observer:
- **Dumping Loot:** Selling large stacks of weapons, armor, fish, or herbs adds directly to local stock and pushes that category's price downward.
- **Buying Out Stock:** Purchasing gear or consumables drains stock and nudges prices upward.

### Hearing About Shifts Organically
Price changes and market shocks **never** interrupt gameplay with pop-up alert banners. Instead, you read the economy the way an adventurer would:
- **Passing NPC Remarks:** When a good is notably dear or cheap (roughly 8%+ off fair value), merchants, innkeepers, and librarians casually mention markups, bargains, empty purses, or ledger trends in conversation.
- **The Economy Chat Tab:** Roaming and background explorers comment on real price swings in chat, highlighted in **dark green** and filterable in their own dedicated **Economy** chat tab.
- **The Library Chronicle:** Major market shocks are logged as trade entries in the Crownwatch Library Chronicle.

---

## 2. The Unified Explorer Population ("Latent MMO" World)

Even in single-player, the valley feels shared with an active community of fellow adventurers operating on two seamless layers:

### 24 Visible Roaming Explorers
Twenty-four named explorers patrol all 13 biomes—casting real fishing lines along shorelines, gathering herbs and ore, camping, and wandering trade roads:
- Each has a distinct home biome, appearance, fishing skill, and personality (*chill*, *hype*, or *zen*).
- **Natural Greeting Pacing:** Explorers don't swarm you with dialogue the instant you walk by or fast-travel in. They give you space and only strike up a greeting if you linger nearby.
- **No Double-Presence:** When a roaming explorer hikes into **The Pinecrest Inn** for a drink and a rest, they physically leave the overworld for the duration of their visit so the same character is never in two places at once.

### ~300 Background Virtual Explorers
Beyond the characters you see on screen, roughly **300 background explorers** roam the 13 biomes continuously:
- They account for the majority of the realm's raw ore, herb, and fish gathering, carrying individual skill levels, preferred resources, and coin purses.
- **Profit- and Abundance-Driven Migration:** Explorers evaluate both **live Faire prices** and **local biome abundance**. If a biome's fishing waters are fished out, herbs are picked clean, or ore runs thin—or if another resource surges in price—explorers pack up and migrate to better zones.
- **Migration Waves:** When a noticeable crowd of prospectors, anglers, or foragers converges on a single biome, townsfolk begin spreading rumors about the rush, and major migration waves are recorded in the world chronicle.
- **Stale Notice-Board Turnover:** If a bounty or gathering posting sits untouched on The Pinecrest Inn's Notice Board for several days (~72 in-game hours), a background explorer will eventually claim and complete it themselves, keeping the board fresh and reinforcing that you aren't the only adventurer working the valley.
- **Event-Grounded Chatter:** Chat-eligible explorers speak up only when something real occurs—claiming a stale posting, leaving a depleted biome, spotting a big price move at the Faire, or landing a trophy catch—and nearby explorers occasionally chime back with a brief two-beat reply.

---

## 3. Realm Ecology & Four-Season Cycles

The wilderness is governed by a shared ecological simulation tied to the **World Calendar**, so hunting, gathering, and the passing of the year visibly reshape the landscape and the economy.

### Four Seasons on the World Calendar
Each in-game year spans **100 days** divided into four 25-day seasons:
- **Spring:** Herbs bloom, small game breeds, and pollinators return to the meadows.
- **Summer:** Pollinators peak, herds fatten, and warm-weather wildlife thrives.
- **Autumn:** Harvests thin, predators fatten up, raiding bands grow bold, and demand for arms rises.
- **Winter:** Herbs wither, cold-biome fishing slows sharply, hibernating creatures (frogs, lizards, snakes, butterflies, fireflies) disappear until spring, cold-weather predators (snow wolves, yetis, penguins) become more active, and town demand rises for hot meals and warming tonics.

### The Shared Food Web
Wild creatures, fish, herbs, and mineral veins belong to regional guilds that grow toward natural carrying capacities and depend on one another:
- **Predators** *(wolves, bears, badgers, salamanders, snakes, yetis)* depend on **small game** and **grazers**.
- **Small Game & Grazers** *(frogs, squirrels, lizards, stoats, wild horses)* depend on **herbs**—and surge if predators are overhunted, which can lead to **overgrazing** that thins out local herbs.
- **Herbs** depend on **pollinators** *(butterflies, fireflies, glow moths)*; culling pollinators starves the flower patches.
- **Shore Creatures** *(crabs, penguins, lantern turtles, coastal raiders)* depend on **fish**.
- **Raiding Bands** *(goblins, orcs, ogres)* thrive on livestock and pressure the valley's trade roads.

*(Dungeon undead, town guards, and bosses are outside the wild food web and unaffected by ecological cycles.)*

### How Ecology Shapes Gameplay & Prices
Both player harvesting and NPC gathering draw from the exact same pools:
- **Slower Regrowth & Bites:** Depleted herb patches and ore veins take longer to regrow or reform; fished-out waters take longer to produce a bite.
- **Rares Disappear First:** Catching or mining rare and mythic specimens draws more heavily on a pool, and depleted pools lose their rare and mythic odds first.
- **Lasting Culls & Seasonal Respawns:** Defeated wild creatures return at rates governed by season and pool health. Slow-breeding guilds like predators, grazers, and raiders take weeks of in-game time to recover from heavy hunting, and hibernating species will not return at all during winter.
- **Road Safety & Caravan Supply:** Letting raiding bands multiply threatens the valley's roads and cuts into the supply of **steel** and **tonics**; culling raiders frees the roads and boosts caravan output.
- **Ecological Collapse Notices:** If a guild collapses or recovers, the shift is logged in the World Chronicle and surfaces as natural explorer and townsfolk gossip—never as a pop-up alert.

---

## 4. Regional World Pulses

Alongside seasons and ecology, rotating **World Pulses** sweep through individual biomes, creating short-term windows of opportunity that reward paying attention to tavern rumors and explorer chatter:

| Pulse Effect | Gameplay Bonus | Example Pulses |
| :--- | :--- | :--- |
| **Fast Fishing** | Quicker fishing bites | *Glassy Waters* (Coral Cove), *Mayfly Hatch* (Emerald Valley), *Still Channels* (Lantern Fen), *Crystal Clear Ice* (Alpine Peaks), *Canyon Current* (Red-Rock Mesa) |
| **Shiny Herbs** | Boosted chance of Shiny wild herbs | *Bioluminescent Bloom* (Mushroom Hollow), *Luminous Mist* (Lantern Fen), *Sunlit Wildflower Surge* (Golden Prairie), *Frostberry Flush* (Boreal Taiga), *Dappled Canopy Dew* (Dark Forest) |
| **Fast Mining** | Faster ore-vein chipping | *Exposed Ore Seams* (Dwarven Mountains), *Cooling Lava Seams* (Obsidian Caldera), *Cracked Amber Ridges* (Petrified Badlands), *Canyon Sunburst* (Red-Rock Mesa) |
| **Bonus Copper** | Extra copper dropped by local monsters | *Washed-Up Contraband* (Coral Cove), *Restless Badlands* (Petrified Badlands), *Siege Hoarders* (Obsidian Caldera), *Heavy Toll Pouches* (Dark Forest) |

---

## 5. Living Wildlife & Faction Reactions

Encounters in the wilds react to context rather than treating every creature as an isolated target.

### Cross-Species & Faction Solidarity
- **Mushroom Hollow:** Attacking a **Will-o'-Wisp** stirs nearby **Mushrooms** to move in and defend it.
- **Dark Forest:**
  - Attacking a **Royal Wagon Horse** immediately draws nearby **Crownwatch Escorts** to draw steel in its defense.
  - Any nearby skirmish startles **Brown Horses**, causing them to bolt away from the fighting.
  - Engaging one **Brown Bear** pulls nearby Brown Bears into the fray.
  - **Forestmen** sound a horn to rally their comrades from afar whenever one of their band is attacked or drawn into combat—including when you refuse their dusk-and-night **Toll of the Greenwood**.
- **Alpine Peaks:** **Snow Wolves** howl and rush in as a coordinated pack when a packmate is attacked.

### Ambient Local Ecosystem
Even when you aren't fighting, wildlife within sight behaves naturally around you:
- Prey creatures flee nearby predators—frogs dart away from Red Salamanders, squirrels bolt from badgers, and crabs scatter from coastal pirates.
- Nocturnal critters like fireflies and glow moths grow livelier and pulse faster after nightfall.
- Wild horses graze near one another, and wild creatures react to campfires and the time of day.

---

## 6. The Pinecrest Inn: Pantry, Records, Personal Arcs & Notice Board

The Pinecrest Inn acts as the valley's social and economic crossroads, where several smaller emergent loops converge:

- **Dynamic Inn Pantry & Daily Special:** Innkeeper Bramwell tracks four slowly depleting kitchen stores—**fish, herbs, ale, and fuel**. When stock runs low, he pays substantially higher copper for fresh supplies, and selling him a catch or ingredient immediately changes tonight's **Daily Special** (e.g., *"Smoked Mirage Koi Stew"*), which patrons then comment on.
- **Tavern Champions:** Regulars hold standing records for **Darts** high scores and **Poker Dice** win streaks and happily brag about them until you beat their marks.
- **NPC Moods, Fatigue & Memories:** Patrons and explorers maintain shifting moods (from grumpy to delighted), fatigue, coin purses, and short-term memories of recent happenings—such as losing coin at Poker Dice—that flavor their dialogue.
- **Pairwise Relationships & Trail Stories:** Explorers maintain friendships, rivalries, and partnerships. When two explorers cross paths out in the valley, they generate new stories about their shared encounters that enter the rumor mill.
- **Multi-Stage Personal Mini-Arcs:** Inn regulars work on ongoing three-stage personal projects over in-game hours—Lyra composing her Shattered Keep ballad, Doran building a wind-proof brass storm lantern, Maren charting a safe Badlands shortcut, Sable perfecting a glowing twilight tea, Tomas carving a cedar fishing rod, and Vesper assembling an eight-dungeon architectural atlas. Each milestone surfaces in conversation and is commemorated in the chronicle upon completion.
- **Organic Notice Board Quests:** The inn's Notice Board continuously posts hunting, fishing, herbalism, mining, and courier jobs rooted in the valley's biomes and NPCs. Explorers gossip about open postings and, as noted above, eventually claim stale ones if you pass them up.

---

## 7. Organic Storytelling: Reactive Dialogue & The World Chronicle

All of these systems tie together through how the world talks to you:

- **Live Context-Aware Dialogue:** Instead of cycling a small list of static lines, NPCs compose speech dynamically from live game state—referencing native fish, herbs, and minerals in their current biome, active World Pulses, market price shifts, depleted ecology pools, tonight's Daily Special, tavern champions, personal arcs, and recent world rumors, all colored by each speaker's personality. Hired mercenaries (**Torvald**, **Vex**, and **Fennick**) likewise react situationally to zones, combat, and town visits (with Vex preferring to lay low in towns).
- **The Crownwatch Library Chronicle:** Every major turn of the living world—new seasons, ecological collapses, market shocks, explorer migration waves, completed NPC projects, tavern milestones, and your own travels—is recorded with Year, Day, and Hour timestamps in the readable **World History Chronicle** at the central lectern inside Crownwatch Library, complete with category filters so you can trace how the valley has evolved over your playthrough.
