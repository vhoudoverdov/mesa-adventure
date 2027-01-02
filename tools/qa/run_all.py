"""Run every game-mechanics audit (run this after adding or changing monsters, spells, items, recipes or zones).

Usage (from the repo root; exit code 1 on any finding not accepted in `tools/qa/baseline.json`):
    .venv\\Scripts\\python.exe tools\\qa\\run_all.py
    .venv\\Scripts\\python.exe tools\\qa\\run_all.py --quick
    .venv\\Scripts\\python.exe tools\\qa\\run_all.py --only walls --only behaviour --verbose

The spell-targeting audit (`tools/audit_spells.py`) runs as part of the full set.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import importlib
import os
import pathlib
import subprocess
import sys
import time

if __package__ in (None, ""):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tools.qa.common import REPO_ROOT, format_findings, split_findings, stale_keys

AUDITS = ("money", "walls", "reach", "effects", "sides", "interrupts", "progress", "behaviour")


def run_audit(name: str, quick: bool = False):
    return importlib.import_module(f"tools.qa.audit_{name}").run(quick=quick)


def _run_one(name: str, quick: bool, verbose: bool) -> tuple[str, bool, str]:
    """Execute one audit in a worker process and return `(name, failed, output)`."""
    start = time.perf_counter()
    lines: list[str] = []
    if name == "spells":
        done = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tools" / "audit_spells.py"), "--strict"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        failed = done.returncode != 0
        lines.append(f"spells: {'FAIL' if failed else 'ok'} ({time.perf_counter() - start:.1f}s)")
        if failed:
            lines.append(done.stdout[-3000:] + done.stderr[-3000:])
        return name, failed, "\n".join(lines)
    findings = run_audit(name, quick)
    new, accepted = split_findings(findings)
    failed = bool(new)
    lines.append(f"{name}: {len(new)} new, {len(accepted)} accepted ({time.perf_counter() - start:.1f}s)")
    if new:
        lines.append(format_findings(new))
    if verbose and accepted:
        lines.append(format_findings(accepted))
    if not quick:
        for key in stale_keys(name, findings):
            lines.append(f"  stale baseline entry (remove it): {key}")
    return name, failed, "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true", help="shorter simulations and fewer dungeon seeds")
    parser.add_argument("--only", action="append", choices=(*AUDITS, "spells"), help="run just these")
    parser.add_argument("--verbose", action="store_true", help="also list accepted findings")
    parser.add_argument("--serial", action="store_true", help="run audits sequentially in one process")
    parser.add_argument("-j", "--jobs", type=int, default=0, help="parallel worker count (0 = auto)")
    args = parser.parse_args()
    selected = list(args.only or (*AUDITS, "spells"))
    jobs = 1 if args.serial else (args.jobs if args.jobs > 0 else min(len(selected), max(1, os.cpu_count() or 1)))
    failed = False
    if jobs <= 1 or len(selected) <= 1:
        for name in selected:
            _n, is_fail, out = _run_one(name, args.quick, args.verbose)
            failed = failed or is_fail
            print(out, flush=True)
    else:
        # Dispatch heaviest audits first (`reach`, `money`, `progress`) so workers finish together.
        priority = {"reach": 0, "money": 1, "progress": 2, "spells": 3}
        ordered = sorted(selected, key=lambda n: priority.get(n, 10))
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futs = [pool.submit(_run_one, name, args.quick, args.verbose) for name in ordered]
            for fut in as_completed(futs):
                _n, is_fail, out = fut.result()
                failed = failed or is_fail
                print(out, flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
