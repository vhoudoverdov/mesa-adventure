"""The quick form of every mechanics audit in `tools/qa/` (see `tools/qa/run_all.py` for the full form)."""
from __future__ import annotations

import unittest

from tools.qa.common import format_findings, load_baseline, split_findings
from tools.qa.run_all import AUDITS, run_audit


class QaAuditTests(unittest.TestCase):
    def _check(self, name: str) -> None:
        new, _accepted = split_findings(run_audit(name, quick=True))
        self.assertFalse(new, f"{name} audit:\n{format_findings(new)}")

    def test_money_loops(self) -> None:
        self._check("money")

    def test_walls_and_height(self) -> None:
        self._check("walls")

    def test_reachability(self) -> None:
        self._check("reach")

    def test_promise_vs_effect(self) -> None:
        self._check("effects")

    def test_sides_and_immunities(self) -> None:
        self._check("sides")

    def test_interrupted_states(self) -> None:
        self._check("interrupts")

    def test_progression_dead_ends(self) -> None:
        self._check("progress")

    def test_monster_behaviour(self) -> None:
        self._check("behaviour")

    def test_baseline_entries_name_a_known_audit_and_a_reason(self) -> None:
        for key, reason in load_baseline().items():
            self.assertIn(key.split(":", 1)[0], AUDITS)
            self.assertTrue(reason.strip(), key)


if __name__ == "__main__":
    unittest.main()
