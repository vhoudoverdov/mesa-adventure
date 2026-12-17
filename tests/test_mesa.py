r"""Aggregated headless unit test runner for mesa-adventure.

Run all headless suites (~4.5s):
    .venv\Scripts\python.exe -m unittest -q -b tests/test_mesa.py

Or run an individual subsystem module directly (~0.2-0.8s):
    .venv\Scripts\python.exe -m unittest -q -f -b tests/test_items_economy.py
"""
from __future__ import annotations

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


if __name__ == "__main__":
    unittest.main()
