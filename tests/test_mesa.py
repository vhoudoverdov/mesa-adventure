r"""Aggregated headless unit test runner for mesa-adventure.

Auto-discovers every headless `tests/test_*.py` module (excluding `*smoke.py` offscreen
OpenGL suites and `test_mesa.py` itself) so newly added test files and `TestCase` classes
are never orphaned during pre-PR verification:
    .venv\Scripts\python.exe -m unittest -q -b tests/test_mesa.py

Or run an individual subsystem module directly (~0.2-0.8s):
    .venv\Scripts\python.exe -m unittest -q -f -b tests/test_items_economy.py
"""
from __future__ import annotations

import importlib
import os
from pathlib import Path
import unittest


def load_tests(
    loader: unittest.TestLoader,
    standard_tests: unittest.TestSuite,
    pattern: str | None,
) -> unittest.TestSuite:
    """Auto-discover every headless `tests/test_*.py` suite (skipping `*smoke.py` and self).

    `unittest discover` passes a `pattern` and already collects each module itself, so add nothing then.
    Set `MESA_SKIP_QA_AUDITS=1` when `tools/qa/run_all.py` is already running in the same pre-PR pass.
    """
    if pattern is not None:
        return unittest.TestSuite()
    skip_qa = os.environ.get("MESA_SKIP_QA_AUDITS", "").strip().lower() in ("1", "true", "yes")
    tests_dir = Path(__file__).resolve().parent
    suite = unittest.TestSuite()
    for py_path in sorted(tests_dir.glob("test_*.py")):
        stem = py_path.stem
        if stem == "test_mesa" or stem.endswith("smoke") or (skip_qa and stem == "test_qa_audits"):
            continue
        mod = importlib.import_module(f"tests.{stem}")
        suite.addTests(loader.loadTestsFromModule(mod))
    return suite


if __name__ == "__main__":
    unittest.main()
