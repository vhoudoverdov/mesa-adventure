r"""Parallel pre-PR verification runner for mesa-adventure.

Runs the full headless unit suite (`tests/test_*.py`), offscreen OpenGL smoke suite
(`tests/test_*_smoke.py` + `tests/test_smoke.py`), and optionally `wiki.export` and
`tools/qa/run_all.py` concurrently across isolated OS processes.

Usage (from repo root):
    .venv\Scripts\python.exe tools\run_pre_pr.py            # parallel unit + offscreen smoke
    .venv\Scripts\python.exe tools\run_pre_pr.py --full     # wiki.export -> parallel full QA + unit + smoke
    .venv\Scripts\python.exe tools\run_pre_pr.py --unit-only
    .venv\Scripts\python.exe tools\run_pre_pr.py --smoke-only
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import importlib
import io
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = REPO_ROOT / "tests"

# Approximate module weights (seconds) for Longest-Processing-Time bin-packing.
# Newly added modules are auto-discovered and assigned weight 1.0 automatically.
_UNIT_WEIGHTS: dict[str, float] = {
    "test_qa_audits.QaAuditTests.test_reachability": 52.0,
    "test_qa_audits!test_reachability": 38.0,
    "test_frontier_outposts": 29.0,
    "test_ecology": 21.0,
    "test_monsters_companions": 13.0,
    "test_living_world_tooling": 12.5,
    "test_world_biomes": 11.0,
    "test_cinder_wards": 10.5,
    "test_combat_spells": 7.5,
    "test_card_meets": 7.0,
    "test_dungeons_interiors": 6.5,
    "test_fort_works": 5.2,
    "test_card_tournament": 4.5,
    "test_auction_house": 3.5,
    "test_war_tide": 3.3,
    "test_drowning_flats": 3.1,
    "test_item_market": 3.0,
    "test_blood_moon": 2.8,
    "test_items_economy": 2.7,
}

# Modules sharing `_mesa_base.get_shared_emergence_year_run()` (~20s cached soak) stay in one shard.
_UNIT_AFFINITY_GROUPS: tuple[tuple[str, ...], ...] = (
    ("test_ecology", "test_virtual_explorers", "test_market"),
)

_SMOKE_WEIGHTS: dict[str, float] = {
    "test_smoke": 18.5,
    "test_cinder_wards_smoke": 14.5,
    "test_crown_invasion_smoke": 6.6,
    "test_map_modes_smoke": 5.3,
    "test_crown_seat_smoke": 4.2,
    "test_war_tide_smoke": 4.0,
    "test_card_table_smoke": 3.9,
    "test_fort_works_smoke": 2.9,
    "test_pets_smoke": 2.8,
    "test_vendors_smoke": 2.8,
    "test_story_quests_smoke": 12.0,
}


def discover_unit_modules(skip_qa_audits: bool = False) -> list[str]:
    mods: list[str] = []
    for py_path in sorted(TESTS_DIR.glob("test_*.py")):
        stem = py_path.stem
        if stem == "test_mesa" or stem.endswith("smoke"):
            continue
        if stem == "test_qa_audits":
            if not skip_qa_audits:
                # Split the ~51s reachability audit from the other 8 quick audits so they run concurrently.
                mods.append("test_qa_audits.QaAuditTests.test_reachability")
                mods.append("test_qa_audits!test_reachability")
            continue
        mods.append(stem)
    return mods


def discover_smoke_modules(include_story: bool = False) -> list[str]:
    mods = ["test_smoke"]
    for py_path in sorted(TESTS_DIR.glob("test_*_smoke.py")):
        stem = py_path.stem
        if stem == "test_story_quests_smoke" and not include_story:
            continue
        mods.append(stem)
    return mods


def pack_shards(
    modules: list[str],
    num_shards: int,
    weights: dict[str, float],
    affinity_groups: tuple[tuple[str, ...], ...] = (),
) -> list[list[str]]:
    """Distribute modules across `num_shards` buckets using LPT scheduling while honoring affinity groups."""
    if not modules:
        return []
    remaining = set(modules)
    items: list[tuple[float, list[str]]] = []
    for group in affinity_groups:
        present = [m for m in group if m in remaining]
        if present:
            for m in present:
                remaining.remove(m)
            items.append((sum(weights.get(m, 1.0) for m in present), present))
    for m in sorted(remaining):
        items.append((weights.get(m, 1.0), [m]))

    items.sort(key=lambda pair: (-pair[0], pair[1][0]))
    k = max(1, min(num_shards, len(items)))
    buckets: list[tuple[float, list[str]]] = [(0.0, []) for _ in range(k)]
    for w, group_mods in items:
        idx = min(range(k), key=lambda i: buckets[i][0])
        cur_w, cur_mods = buckets[idx]
        buckets[idx] = (cur_w + w, cur_mods + group_mods)
    return [mods for _w, mods in buckets if mods]


def _run_unit_worker(modules: list[str]) -> int:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for spec in modules:
        if "!" in spec:
            stem, skip_method = spec.split("!", 1)
            mod = importlib.import_module(f"tests.{stem}")
            for group in loader.loadTestsFromModule(mod):
                for test in group:
                    if getattr(test, "_testMethodName", "") != skip_method:
                        suite.addTest(test)
        elif "." in spec:
            suite.addTests(loader.loadTestsFromName(f"tests.{spec}"))
        else:
            mod = importlib.import_module(f"tests.{spec}")
            suite.addTests(loader.loadTestsFromModule(mod))
    buf = io.StringIO()
    runner = unittest.TextTestRunner(stream=buf, verbosity=1, buffer=True)
    res = runner.run(suite)
    print(f"SHARD_SUMMARY tests={res.testsRun} failures={len(res.failures)} errors={len(res.errors)}", flush=True)
    if not res.wasSuccessful():
        print(buf.getvalue(), file=sys.stderr, flush=True)
        return 1
    return 0


def _run_smoke_worker(modules: list[str]) -> int:
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()
    for stem in modules:
        mod = importlib.import_module(f"tests.{stem}")
        if stem == "test_smoke":
            # Collect local TestCase classes only (TestOffscreenStartupSmoke first); do not invoke load_tests().
            startup = getattr(mod, "TestOffscreenStartupSmoke", None)
            if startup is not None:
                suite.addTests(loader.loadTestsFromTestCase(startup))
            for obj in vars(mod).values():
                if (
                    isinstance(obj, type)
                    and issubclass(obj, unittest.TestCase)
                    and obj is not unittest.TestCase
                    and obj is not startup
                ):
                    suite.addTests(loader.loadTestsFromTestCase(obj))
        else:
            suite.addTests(loader.loadTestsFromModule(mod))
    buf = io.StringIO()
    runner = unittest.TextTestRunner(stream=buf, verbosity=1, buffer=True)
    res = runner.run(suite)
    print(f"SHARD_SUMMARY tests={res.testsRun} failures={len(res.failures)} errors={len(res.errors)}", flush=True)
    if not res.wasSuccessful():
        print(buf.getvalue(), file=sys.stderr, flush=True)
        return 1
    return 0


def _parse_summary(stdout: str) -> tuple[int, int, int]:
    for line in reversed(stdout.splitlines()):
        if line.startswith("SHARD_SUMMARY "):
            parts = dict(tok.split("=", 1) for tok in line.split()[1:] if "=" in tok)
            return int(parts.get("tests", 0)), int(parts.get("failures", 0)), int(parts.get("errors", 0))
    return 0, 0, 0


def _run_subprocess(label: str, cmd: list[str]) -> tuple[str, int, float, str, str]:
    t0 = time.perf_counter()
    done = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True)
    return label, done.returncode, time.perf_counter() - t0, done.stdout, done.stderr


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--full", action="store_true", help="rebuild wiki/data.json and run full QA + unit + smoke")
    parser.add_argument("--wiki", action="store_true", help="rebuild wiki/data.json before tests")
    parser.add_argument("--qa", action="store_true", help="run full tools/qa/run_all.py in parallel (skips duplicate test_qa_audits)")
    parser.add_argument("--unit-only", action="store_true", help="run only headless unit tests")
    parser.add_argument("--smoke-only", action="store_true", help="run only offscreen smoke tests")
    parser.add_argument("--qa-only", action="store_true", help="run only tools/qa/run_all.py")
    parser.add_argument("--story-smoke", action="store_true", help="also include test_story_quests_smoke.py")
    parser.add_argument("--unit-workers", type=int, default=0, help="parallel unit test workers (0 = auto)")
    parser.add_argument("--smoke-workers", type=int, default=3, help="parallel offscreen smoke workers (default: 3)")
    parser.add_argument("--qa-workers", type=int, default=0, help="parallel QA audit workers (0 = auto)")
    parser.add_argument("--_unit-worker", nargs="+", help=argparse.SUPPRESS)
    parser.add_argument("--_smoke-worker", nargs="+", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args._unit_worker:
        return _run_unit_worker(args._unit_worker)
    if args._smoke_worker:
        return _run_smoke_worker(args._smoke_worker)

    wall_start = time.perf_counter()
    only_flags = args.unit_only or args.smoke_only or args.qa_only
    do_wiki = args.wiki or args.full
    do_qa = args.qa or args.full or args.qa_only
    do_unit = args.unit_only or not only_flags
    do_smoke = args.smoke_only or not only_flags

    # Stage 1: Wiki export must complete before tests that read wiki/data.json.
    if do_wiki:
        label, rc, dt, out, err = _run_subprocess("wiki.export", [sys.executable, "-m", "wiki.export"])
        status = "ok" if rc == 0 else "FAIL"
        print(f"[{label}] {status} ({dt:.1f}s)", flush=True)
        if rc != 0:
            print((out + "\n" + err)[-4000:], file=sys.stderr, flush=True)
            return 1

    # Stage 2: Launch QA, unit shards, and smoke shards concurrently.
    cpus = max(1, os.cpu_count() or 1)
    smoke_workers = max(1, args.smoke_workers) if do_smoke else 0
    unit_workers = (
        args.unit_workers
        if args.unit_workers > 0
        else max(1, min(6, cpus - (smoke_workers if do_smoke else 0) - (2 if do_qa else 0)))
    )
    qa_workers = args.qa_workers if args.qa_workers > 0 else max(1, min(6, cpus // 2))

    script = str(Path(__file__).resolve())
    jobs: list[tuple[str, list[str]]] = []

    if do_qa:
        jobs.append(("qa.run_all", [sys.executable, str(REPO_ROOT / "tools" / "qa" / "run_all.py"), "-j", str(qa_workers)]))

    if do_unit:
        unit_mods = discover_unit_modules(skip_qa_audits=do_qa)
        for i, shard in enumerate(pack_shards(unit_mods, unit_workers, _UNIT_WEIGHTS, _UNIT_AFFINITY_GROUPS), 1):
            jobs.append((f"unit-{i}", [sys.executable, script, "--_unit-worker", *shard]))

    if do_smoke:
        smoke_mods = discover_smoke_modules(include_story=args.story_smoke)
        for i, shard in enumerate(pack_shards(smoke_mods, smoke_workers, _SMOKE_WEIGHTS), 1):
            jobs.append((f"smoke-{i}", [sys.executable, script, "--_smoke-worker", *shard]))

    if not jobs:
        print("Nothing selected to run.")
        return 0

    failures: list[tuple[str, str, str]] = []
    unit_tests_total = 0
    smoke_tests_total = 0
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futs = [pool.submit(_run_subprocess, label, cmd) for label, cmd in jobs]
        for fut in as_completed(futs):
            label, rc, dt, out, err = fut.result()
            status = "ok" if rc == 0 else "FAIL"
            if label.startswith(("unit-", "smoke-")):
                n, n_fail, n_err = _parse_summary(out)
                if label.startswith("unit-"):
                    unit_tests_total += n
                else:
                    smoke_tests_total += n
                extra = f" {n} tests" + (f" ({n_fail}F/{n_err}E)" if n_fail or n_err else "")
            else:
                extra = ""
            print(f"[{label:<10}] {status:<4}{extra} ({dt:.1f}s)", flush=True)
            if label == "qa.run_all" and out.strip():
                for line in out.strip().splitlines():
                    print(f"  {line}", flush=True)
            if rc != 0:
                failures.append((label, out, err))

    total_dt = time.perf_counter() - wall_start
    if failures:
        print(f"\nFAILED ({len(failures)} shard(s)) in {total_dt:.1f}s:", file=sys.stderr, flush=True)
        for label, out, err in failures:
            print(f"\n--- {label} ---", file=sys.stderr, flush=True)
            combined = (err or out).strip()
            print(combined[-4000:], file=sys.stderr, flush=True)
        return 1

    parts = []
    if do_unit:
        parts.append(f"{unit_tests_total} unit")
    if do_smoke:
        parts.append(f"{smoke_tests_total} smoke")
    if do_qa:
        parts.append("full QA")
    if do_wiki:
        parts.append("wiki.export")
    print(f"\nALL PASSED ({', '.join(parts)}) in {total_dt:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
