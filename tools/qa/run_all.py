"""Run every game-mechanics audit (run this after adding or changing monsters, spells, items, recipes or zones).

Usage (from the repo root; exit code 1 on any finding not accepted in `tools/qa/baseline.json`):
    .venv\\Scripts\\python.exe tools\\qa\\run_all.py
    .venv\\Scripts\\python.exe tools\\qa\\run_all.py --quick
    .venv\\Scripts\\python.exe tools\\qa\\run_all.py --only walls --only behaviour --verbose

The spell-targeting audit (`tools/audit_spells.py`) runs as part of the full set.
"""
from __future__ import annotations

import argparse
import importlib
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true", help="shorter simulations and fewer dungeon seeds")
    parser.add_argument("--only", action="append", choices=(*AUDITS, "spells"), help="run just these")
    parser.add_argument("--verbose", action="store_true", help="also list accepted findings")
    args = parser.parse_args()
    failed = False
    for name in args.only or (*AUDITS, "spells"):
        start = time.perf_counter()
        if name == "spells":
            done = subprocess.run([sys.executable, str(REPO_ROOT / "tools" / "audit_spells.py"), "--strict"],
                                  cwd=REPO_ROOT, capture_output=True, text=True)
            failed = failed or done.returncode != 0
            print(f"spells: {'FAIL' if done.returncode else 'ok'} ({time.perf_counter() - start:.0f}s)")
            if done.returncode:
                print(done.stdout[-3000:] + done.stderr[-3000:])
            continue
        findings = run_audit(name, args.quick)
        new, accepted = split_findings(findings)
        failed = failed or bool(new)
        print(f"{name}: {len(new)} new, {len(accepted)} accepted ({time.perf_counter() - start:.0f}s)")
        if new:
            print(format_findings(new))
        if args.verbose and accepted:
            print(format_findings(accepted))
        if not args.quick:
            for key in stale_keys(name, findings):
                print(f"  stale baseline entry (remove it): {key}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
