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
from pathlib import Path
import unittest

from tests.test_world_biomes import TestWorldAndBiomes
from tests.test_dungeons_interiors import TestDungeonsAndInteriors
from tests.test_monsters_companions import TestMonstersAndCompanions
from tests.test_combat_spells import TestCombatAndSpells, TestElements
from tests.test_items_economy import TestItemsAndEconomy
from tests.test_professions import TestProfessions
from tests.test_living_world_tooling import TestLivingWorldAndTooling
from tests.test_fountain_props import TestFountainProps
from tests.test_market import TestMarket
from tests.test_item_market import TestItemMarket
from tests.test_virtual_explorers import TestVirtualExplorers
from tests.test_alchemy import TestAlchemyCatalog, TestBrewing, TestEconomyHooks, TestPotionItemsAndEffects

__all__ = [
    "TestWorldAndBiomes",
    "TestDungeonsAndInteriors",
    "TestMonstersAndCompanions",
    "TestCombatAndSpells",
    "TestElements",
    "TestItemsAndEconomy",
    "TestProfessions",
    "TestLivingWorldAndTooling",
    "TestFountainProps",
    "TestMarket",
    "TestItemMarket",
    "TestVirtualExplorers",
    "TestAlchemyCatalog",
    "TestBrewing",
    "TestPotionItemsAndEffects",
    "TestEconomyHooks",
]


def load_tests(
    loader: unittest.TestLoader,
    standard_tests: unittest.TestSuite,
    pattern: str | None,
) -> unittest.TestSuite:
    """Auto-discover every headless `tests/test_*.py` suite (skipping `*smoke.py` and self).

    `unittest discover` passes a `pattern` and already collects each module itself, so add nothing then.
    """
    if pattern is not None:
        return unittest.TestSuite()
    tests_dir = Path(__file__).resolve().parent
    suite = unittest.TestSuite()
    for py_path in sorted(tests_dir.glob("test_*.py")):
        stem = py_path.stem
        if stem == "test_mesa" or stem.endswith("smoke"):
            continue
        mod = importlib.import_module(f"tests.{stem}")
        suite.addTests(loader.loadTestsFromModule(mod))
    return suite


if __name__ == "__main__":
    unittest.main()
