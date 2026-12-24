"""Shared plumbing for the game-mechanics QA audits in `tools/qa/`.

Each audit module exposes `run(quick: bool = False) -> list[Finding]`, driven entirely from the live catalogs so new
or changed monsters, items, recipes and zones are covered without editing the audit. `tools/qa/run_all.py` runs them
from the command line and `tests/test_qa_audits.py` runs the quick form in the unit suite.

A finding whose `key` is listed in `tools/qa/baseline.json` (with a reason) is accepted: it is reported but does not
fail the run. A baseline entry that no longer fires is reported as stale so it can be removed.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

BASELINE_PATH = Path(__file__).with_name("baseline.json")


@dataclass(frozen=True)
class Finding:
    audit: str       # audit name, e.g. "money"
    code: str        # rule that broke, e.g. "brew-profit"
    subject: str     # what broke it (stable id, never a number that drifts)
    detail: str = ""

    @property
    def key(self) -> str:
        return f"{self.audit}:{self.code}:{self.subject}"


def load_baseline() -> dict[str, str]:
    if not BASELINE_PATH.exists():
        return {}
    return dict(json.loads(BASELINE_PATH.read_text(encoding="utf-8")))


def split_findings(findings: list[Finding], baseline: dict[str, str] | None = None) -> tuple[list[Finding], list[Finding]]:
    """Return `(new, accepted)`."""
    base = load_baseline() if baseline is None else baseline
    return [f for f in findings if f.key not in base], [f for f in findings if f.key in base]


def stale_keys(audit: str, findings: list[Finding], baseline: dict[str, str] | None = None) -> list[str]:
    base = load_baseline() if baseline is None else baseline
    seen = {f.key for f in findings}
    return sorted(k for k in base if k.split(":", 1)[0] == audit and k not in seen)


def format_findings(findings: list[Finding]) -> str:
    return "\n".join(f"  [{f.code}] {f.subject}: {f.detail}" for f in findings)


def main_for(audit: str, run) -> int:
    """`__main__` body shared by the audit modules."""
    quick = "--quick" in sys.argv
    findings = run(quick=quick)
    new, accepted = split_findings(findings)
    print(f"{audit}: {len(new)} new, {len(accepted)} accepted")
    if new:
        print(format_findings(new))
    if accepted and "--verbose" in sys.argv:
        print("accepted:\n" + format_findings(accepted))
    return 1 if new else 0
