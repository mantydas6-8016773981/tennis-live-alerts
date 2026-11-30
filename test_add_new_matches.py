"""Regression tests for source-neutral, canonical match intake."""
import unittest

from add_new_matches import merge_new_matches
from match_identity import parse_rows


class IntakeTests(unittest.TestCase):
    def test_additions_are_accepted_without_provider_metadata(self):
        existing, additions, duplicates = merge_new_matches(
            ["Player One | Player Two"],
            ["Player Three | Player Four"],
        )
        self.assertEqual(len(existing), 1)
        self.assertEqual(len(additions), 1)
        self.assertEqual(duplicates, 0)

    def test_reversed_duplicate_is_skipped(self):
        existing, additions, duplicates = merge_new_matches(
            ["Player One | Player Two"],
            ["Player Two | Player One"],
        )
        self.assertEqual(len(existing), 1)
        self.assertEqual(additions, [])
        self.assertEqual(duplicates, 1)

    def test_malformed_rows_fail_closed(self):
        with self.assertRaises(ValueError):
            parse_rows(["Player One vs Player Two"], source_name="NewMatches.txt")


if __name__ == "__main__":
    unittest.main()
