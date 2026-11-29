"""Regression tests for fail-closed BO3-only watchlist intake."""
import unittest
from types import SimpleNamespace
from add_new_matches import verify_additions


class IntakeFormatTests(unittest.TestCase):
    def setUp(self):
        self.row = {"p1": "Player One", "p2": "Player Two", "line": "Player One | Player Two"}

    def match(self, match_format):
        return SimpleNamespace(player1="Player One", player2="Player Two", match_format=match_format)

    def test_explicit_bo3_is_accepted(self):
        self.assertEqual(verify_additions([self.row], [self.match("BO3")]), [self.row])

    def test_unknown_format_is_blocked(self):
        with self.assertRaisesRegex(SystemExit, "does not explicitly confirm BO3"):
            verify_additions([self.row], [self.match("unknown")])

    def test_bo5_is_blocked(self):
        with self.assertRaisesRegex(SystemExit, "Unknown/BO5 formats are not added"):
            verify_additions([self.row], [self.match("BO5")])

    def test_ambiguous_pair_is_blocked(self):
        with self.assertRaisesRegex(SystemExit, "found 2"):
            verify_additions([self.row], [self.match("BO3"), self.match("BO3")])


if __name__ == "__main__":
    unittest.main()
