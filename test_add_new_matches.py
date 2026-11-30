"""Regression tests for source-neutral, canonical match intake."""
import unittest

from add_new_matches import (
    merge_new_matches,
    serialize_master,
    validate_new_matches_have_tournaments,
)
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


    def test_new_match_without_tournament_is_rejected(self):
        _, additions, _ = merge_new_matches([], ["Player One | Player Two"])
        with self.assertRaisesRegex(ValueError, "must include its tournament name"):
            validate_new_matches_have_tournaments(additions)

    def test_new_matches_with_tournament_are_accepted(self):
        _, additions, _ = merge_new_matches(
            [],
            [
                "=== ITF M25 Antalya ===",
                "Player One | Player Two",
                "ATP Challenger Temuco | Player Three | Player Four",
            ],
        )
        validate_new_matches_have_tournaments(additions)
        self.assertEqual(
            [row["tournament"] for row in additions],
            ["ITF M25 Antalya", "ATP Challenger Temuco"],
        )

    def test_serializer_preserves_existing_unlabeled_rows_without_grouping_them_as_real_event(self):
        rows = parse_rows([
            "=== ITF M25 Antalya ===",
            "Player One | Player Two",
            "Legacy One | Legacy Two",
        ])
        serialized = serialize_master(rows)
        self.assertIn("=== ITF M25 Antalya ===", serialized)
        self.assertIn("Legacy One | Legacy Two", serialized)

    def test_master_serializer_preserves_tournament_sections(self):
        _, additions, _ = merge_new_matches(
            [],
            [
                "=== ITF M25 Antalya ===",
                "Player One | Player Two",
                "=== ATP Challenger Temuco ===",
                "Player Three | Player Four",
            ],
        )
        serialized = serialize_master(additions)
        rows = parse_rows(serialized.splitlines())
        self.assertEqual(
            [row["tournament"] for row in rows],
            ["ITF M25 Antalya", "ATP Challenger Temuco"],
        )

    def test_explicit_tournament_rows_are_serialized_as_grouped_sections(self):
        rows = parse_rows([
            "ITF M25 Antalya | Player One | Player Two",
            "ATP Challenger Temuco | Player Three | Player Four",
        ])
        serialized = serialize_master(rows)
        self.assertIn("=== ITF M25 Antalya ===", serialized)
        self.assertIn("=== ATP Challenger Temuco ===", serialized)


if __name__ == "__main__":
    unittest.main()
