# Build plan: "The Letter That Never Arrived"

A 15-quest, one-time story chain from Emerald Valley to the Crownwatch Catacombs.
Status: all 15 quests are built (`core/story_quests.py`). This was the build plan; the code is the authority.

## 1. Rules

- One story quest is active at a time. Turning it in offers the next one.
- A quest that asks for an item needs that item **in your own pack** to turn in or to advance any step. Clearing a
  dungeon is not enough, and an item sitting in the stash does not count.
- Quest items **may be kept in the Inn stash** and withdrawn later. They cannot be sold, discarded, traded,
  auctioned, salvaged or given to the mercenary.
- A source stays available while its quest is active and the item is in **neither the pack nor the stash**. A full
  pack, a reload or an earlier clear of the dungeon can never strand the chain, and stashing cannot duplicate it.
- If the item you need is in the stash, the giver and the journal say so.
- Dungeon items come from a pickup in the sanctum that unlocks when the sanctum guardians are dead (or kneeling).
  It is not a chest roll or a monster drop, so existing dungeon seeds do not change.
- The mercenary errand skips story quests.
- No rare spawns or weekly world bosses are required.

## 2. Quests

"Item" is what turn-in checks for. It is taken at turn-in unless marked *kept*.

### Act I: The Satchel

**1. Something Left Behind**
Source: a satchel by a road in Emerald Valley. Turn in: Bramwell. Item: Weathered Satchel.
Bramwell hands back the **Sealed Letter** (kept until quest 12).
> *The strap is broken, not cut. Whoever carried this meant to come back for it. The flap bears an inn's ring of
> spilled cider.*

**2. The Room at the Top of the Stairs**
Source: Bramwell. Turn in: Bramwell. Item: Torn Star Chart, East (*kept*), found in an empty upstairs room.
> *"Paid for two nights, slept one. Left before the kettle boiled. I don't go prying... but you might."*

**3. Red Sands**
Source: a journal page at the Sunken Sun Tomb. Turn in: Old Halvar. Items: both halves of the Star Chart (*kept*
until quest 4).
West half: sanctum pickup, past the two Liches.
> *"Took the low road to spare my knees. Something under the sand is awake. If I don't come out, the chart goes to
> the one who watches from the top of the world."*

### Act II: The Astronomer

**4. Never Climb Empty-Handed**
Source: Old Halvar. Turn in: Astrid. Items: Glacial Char ×1 (fished) and the chart.
> *"She forgets to eat when the sky's doing something. It's been doing something for weeks."*

**5. A Cracked Eye**
Source: Astrid. Turn in: Ysolde Kask. Item: Wolf Pelt ×1. Ysolde gives a **Lens Wrapping**.
> *"I counted one light falling. Then I counted again. I need a better eye before I say the number out loud."*

**6. Glass from the Deep**
Source: Ysolde Kask. Turn in: Brokk Ironvein. Items: Anvil-Fused Glass (Echoing Caverns sanctum) and the Lens
Wrapping. Brokk gives **Astrid's Lens**.
> *"Sand goes to glass in a hot enough forge. Ours has been cold an age. So why is there glass in it?"*

**7. The Number**
Source: Brokk. Turn in: Astrid. Item: Astrid's Lens.
> *"Carry it like an egg. And if she goes quiet when she looks through it, don't ask. Just wait."*

### Act III: What the Dead Know

**8. The Second Light**
Source: Astrid. Turn in: Navigator Orlan. Item: Tide-Worn Shard (Smuggler's Grotto sanctum).
> *"One went south. The sailor on the cove watches the water more than is healthy. Ask what the tide brought."*

**9. Ring for the Ferry**
Source: Orlan, then Old Wick points the way. Turn in: Bog-Witch Maren.
Items: Redcap Toadstool ×3. Then pull the Bell-Shrine rope.
> *"Nobody's rung it in years. Lately it doesn't wait to be rung."*

**10. A Page for a Page**
Source: Morrow Ashgrave. Turn in: Tamsin Rook. Item: Bone-Bound Page (Ossuary sanctum).
Tamsin gives a **Shelf Mark**.
> *"You want to know why they're getting up. We want something the Ossuary has been keeping. Neither of us need
> say please."*

### Act IV: The Sealed Warning

**11. Restricted Shelves**
Source: Tamsin. Turn in: Brother Aldric. Item: Shelf Mark, shown to Archivist Aldous first, who trades it for the
**Unopened Copy**.
> *"Where did you get that number? ...No. Don't tell me. Take it to the Temple, and don't read it on the way."*

**12. Return to Sender**
Source: Brother Aldric. Turn in: Watchman Malachi. Items: the Sealed Letter and a Cinder Shard (crater pickup).
> *The letter is addressed to a house on a street that is no longer there.*

**13. Notes on a Planning Table**
Source: explorer notes in the Hollow Tree Fortress. Turn in: the same table.
Item: Reliquary (Forsaken Chapel sanctum).
> *"They aren't robbing graves. They're putting things back in them. Count the green ones."*

### Act V: The Falling Stars

**14. What Remains**
Source: Astrid. Turn in: Astrid. Items: Keep Shard, Drowned Shard and Starless Shard (Shattered Keep,
Desecrated Fane and Astral Realm sanctums), in any order.
> *"Three left. One in fire, one under a bell, one somewhere my lens insists is not a place."*

**15. Under the Crown**
Source: Captain Aldric. Turn in: Astrid. Item: the Cold Heart (Crownwatch Catacombs sanctum).
> *"We keep that door shut for a reason. I was never told the reason. I'd like to hear it, if you come back up."*

## 3. Implementation

### Phase 1: Core logic (headless, testable)

| Change | Where |
|---|---|
| Quest definitions, order and flavor text | new `core/story_quests.py` |
| Lazy quest items (`category="quest"`, value 0, not stackable), outside `ITEM_CATALOG` | new `assets/items/quest_items.py`, `all_items_catalog()` |
| `have_item` objective synced from the pack, `talk` objective, `term="story"` | `core/quests.py` |
| Atomic turn-in: check all items, check room for the reward item, then take and grant | `core/story_quests.py` |
| Chain progress from `completed_counts` (not `completed_ids`, which is trimmed at 200) | `core/story_quests.py` |

`Quest.__post_init__` currently forces any unknown `term` to `"short"`, so `"story"` must be added there.

### Phase 2: Protect quest items

One `is_quest_item` check, applied in: `ui/merchant_shop_ui.py` (selling), `core/explorer_trade.py`
(`add_player_slot`, which also serves the fence), the discard prompt in `main.py`, mercenary bag transfers,
`core/auction_house.py` and salvage. The last two may already refuse them; test rather than assume.

Stash transfers (`ui/tavern_lodging_ui.py`) stay as they are. Turn-in and step checks read only the pack
(`profile.inventory`); pickup availability reads the pack and `profile.inn_stash`. The Inn's refining stations only
consume herbs, ores and potions, so they leave quest items alone.

### Phase 3: World and UI

| Change | Where |
|---|---|
| Story note window (title, flavor text, Accept / Turn in) | new `ui/story_note_ui.py` |
| Quest option on each giver's menu or dialog | `main.py` and the dialog UIs |
| Pickups and found notes (`[F]`), spawned only while needed | `core/interactions.py`, overworld, tavern, fortress and tomb scenes |
| Bell rope step | `world/bell_shrine_data.py` |
| Story entry pinned at the top of the journal | `ui/character_screens.py` |
| Leave story quests out of the mercenary errand | `main.py` (`_errand_button_state`, `_start_merc_errand`) |

### Phase 4: Tests and release

- New `tests/test_story_quests.py`: chain order, save and load midway, turn-in refused without the item, turn-in
  refused while it is stashed and accepted once withdrawn, no second pickup while stashed, full pack, every removal
  path refused, every item has a reachable source.
- A smoke test that walks all 15 quests with items granted.
- Full pre-PR pipeline, then play Act I in the game before building Acts II to V.

Build Phases 1 and 2 first, then ship Act I end to end as the first pull request.

## 4. Open choices (defaults in use)

- **Rewards:** coin and XP rise from 40 XP / 20c (quest 1) to 1500 XP / 9s (quest 15), which also grants the
  Charm of the Last Light (Renowned, level 10+).
- **Level gates:** none. The dungeons already gate by difficulty.
- **Ending:** Orlan's southern-driftwood epilogue is left for a later chain.
