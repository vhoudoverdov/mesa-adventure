"""Tests for the Pinecrest Inn "Lodge '74" carpet weave."""
from __future__ import annotations

import unittest

from world.tavern_carpet import RUNNER_HALF_ROWS, hall_weave, merged_cells, odd_cell_count, runner_weave


class TestTavernCarpet(unittest.TestCase):
    def test_merged_rectangles_cover_every_cell_once_in_the_weave_colour(self) -> None:
        for weave, hi, hj in ((hall_weave, 52, 40), (runner_weave, 43, RUNNER_HALF_ROWS)):
            seen: set[tuple[int, int]] = set()
            for i0, i1, j0, j1, rgb in merged_cells(weave, hi, hj):
                for i in range(i0, i1 + 1):
                    for j in range(j0, j1 + 1):
                        self.assertNotIn((i, j), seen)
                        self.assertEqual(weave(i, j), rgb)
                        seen.add((i, j))
            self.assertEqual(len(seen), (2 * hi + 1) * (2 * hj + 1))

    def test_hallway_runner_width_matches_its_weave(self) -> None:
        self.assertEqual(odd_cell_count(1.95), 2 * RUNNER_HALF_ROWS + 1)


if __name__ == "__main__":
    unittest.main()
