"""Headless War Table balance report: the AI plays both sides of many practice battles.

    .venv\\Scripts\\python.exe tools\\sim_war_table.py [battles_per_row]

Prints the garrison's win rate per fort tier and difficulty, per region, and what each regiment class dealt and
how often it survived. A second table covers real raids (`raid_battle`): the win rate and what a win costs, for
a full garrison, a worn one (every regiment at half strength) and none at all, by day and on a stormy night. Run it after changing stats or rules in `core/war_table.py`. Rows run in parallel on at
most `MAX_WORKERS` processes; results do not depend on the worker count.
"""
from __future__ import annotations

import os
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.frontier_outposts_site import OUTPOST_SITES  # noqa: E402
from core.fort_garrison import (  # noqa: E402
    CADRE_STRENGTH, DESTROYED_LOSS_CHANCE, DESTROYED_LOSS_CHANCE_MEDIC, FULL_STRENGTH, TROOP_BY_ID, refit_cost,
)
from core.frontier_outposts import RAID_NIGHT, RAID_STORM  # noqa: E402
from core.frontier_outposts_site import pick_skirmish_raiders  # noqa: E402
from core.war_table import DIFFICULTIES, GARRISON, WarTableAI, practice_battle, raid_battle  # noqa: E402

MAX_WORKERS: int = 5

# A plausible full garrison for each fort tier (see BARRACKS_CAPACITY).
ROSTERS: dict[int, dict[str, int]] = {
    1: {"militia": 2},
    2: {"militia": 2, "crossbowman": 2},
    3: {"militia": 2, "crossbowman": 2, "outrider": 1, "medic": 1},
    4: {"militia": 1, "crossbowman": 2, "outrider": 1, "medic": 1, "shieldwall": 3, "sapper": 1},
    5: {"crossbowman": 2, "outrider": 2, "medic": 1, "shieldwall": 3, "sapper": 1, "ballista": 2, "captain": 1},
}


def run_row(job: tuple[int, str, int]) -> Counter:
    """Play one tier / difficulty row and return its tallies."""
    tier, diff, n = job
    c: Counter = Counter()
    for i in range(n):
        site = OUTPOST_SITES[i % len(OUTPOST_SITES)]
        b = practice_battle(site.site_id, tier=tier, troops=ROSTERS[tier], difficulty=diff, serial=i)
        won = int(WarTableAI.play_out(b) == GARRISON)
        c["row", tier, diff] += won
        c["region_won", site.site_id] += won
        c["region_n", site.site_id] += 1
        c["reason", b.reason] += 1
        c["rounds"] += b.round
        for ev in b.events:
            if ev.kind in ("attack", "shoot"):
                c["dealt", b.units[ev.uid].cls.class_id] += ev.amount
        for u in b.units:
            c["fielded", u.cls.class_id] += 1
            c["survived", u.cls.class_id] += int(not u.routed)
    return c


RAID_CASES: tuple[str, ...] = ("full", "worn", "none", "full, bad night")


def run_raids(job: tuple[int, str, int]) -> Counter:
    """Real raids for one tier and `RAID_CASES` entry, with the average copper a won raid costs in refits and losses."""
    tier, case, n = job
    c: Counter = Counter()
    troops = {} if case == "none" else ROSTERS[tier]
    strengths = {u: [5] * k for u, k in troops.items()} if case == "worn" else {}
    medic = "medic" in troops
    lose = DESTROYED_LOSS_CHANCE_MEDIC if medic else DESTROYED_LOSS_CHANCE
    for i in range(n):
        site = OUTPOST_SITES[i % len(OUTPOST_SITES)]
        band = pick_skirmish_raiders(site, serial=i, n_explorers=2 + i % 2, tier=tier)
        b = raid_battle(site.site_id, tier=tier, troops=troops, strengths=strengths, heroes=("A", "B", "C")[:2 + i % 2],
                        band_label=band.label, species=band.species, seed=i * 7919 + tier,
                        raider_scale=1.0 + (RAID_NIGHT[1] + RAID_STORM[1] if "night" in case else 0.0))
        if WarTableAI.play_out(b) != GARRISON:
            continue
        c["won"] += 1
        for u, finals in b.fielded_troops().items():
            for k, s in enumerate(finals):
                begin = strengths.get(u, [FULL_STRENGTH] * len(finals))[k]
                refit = refit_cost(u, medic)
                c["cost"] += (refit * max(0, begin - s) if s > 0
                              else lose * TROOP_BY_ID[u].hire_copper + (1 - lose) * refit * max(0, begin - CADRE_STRENGTH))
                c["destroyed"] += int(s <= 0)
    return c


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    t0 = time.time()
    # The slowest rows (high tiers) go first so the workers finish together.
    jobs = [(t, d, n) for t in sorted(ROSTERS, reverse=True) for d in DIFFICULTIES]
    c: Counter = Counter()
    with ProcessPoolExecutor(max_workers=min(MAX_WORKERS, max(1, (os.cpu_count() or 2) - 1))) as pool:
        for part in pool.map(run_row, jobs):
            c.update(part)
        raid_jobs = [(t, case, n) for t in ROSTERS for case in RAID_CASES]
        raids = dict(zip([j[:2] for j in raid_jobs], pool.map(run_raids, raid_jobs)))
    print("Garrison win rate (AI plays both sides)")
    for t in ROSTERS:
        print(f"  T{t}: " + "   ".join(f"{d} {100 * c['row', t, d] / n:3.0f}%" for d in DIFFICULTIES))
    print("By region: " + ", ".join(
        f"{s.site_id} {100 * c['region_won', s.site_id] / max(1, c['region_n', s.site_id]):.0f}%" for s in OUTPOST_SITES))
    ends = sorted(((v, k[1]) for k, v in c.items() if k[0] == "reason"), reverse=True)
    print("Endings:   " + ", ".join(f"{k} {v}" for v, k in ends))
    print("Class: damage dealt per regiment per battle, survival")
    fielded = {k[1]: v for k, v in c.items() if k[0] == "fielded"}
    for k, f in sorted(fielded.items(), key=lambda kv: -c["dealt", kv[0]] / kv[1]):
        print(f"  {k:12s} {c['dealt', k] / f:5.1f}  {100 * c['survived', k] / f:3.0f}%")
    print("Real raids: garrison win rate (average cost of a win, regiments destroyed per win)")
    for t in ROSTERS:
        cells = []
        for case in RAID_CASES:
            r = raids[t, case]
            w = max(1, r["won"])
            cells.append(f"{case} {100 * r['won'] / n:3.0f}% ({r['cost'] / w:.0f}c, {r['destroyed'] / w:.1f})")
        print(f"  T{t}: " + "   ".join(cells))
    battles = n * len(jobs)
    print(f"{battles} battles, {c['rounds'] / battles:.1f} rounds on average, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
