"""Regression tests for partial-batch BO3 match intake."""
import unittest
from types import SimpleNamespace

from add_new_matches import (
    _serialize_deferred,
    _serialize_master,
    partition_additions,
)
from match_identity import parse_rows, same_match


def row(p1="Player One", p2="Player Two", tournament=""):
    from match_identity import pair_key, normalize_tournament
    return {
        "line": f"{p1} | {p2}",
        "p1": p1,
        "p2": p2,
        "tournament": tournament,
        "tournament_key": normalize_tournament(tournament),
        "key": pair_key(p1, p2),
    }


def board_match(p1="Player One", p2="Player Two", fmt="BO3",
                tournament="ITF M25 Antalya"):
    return SimpleNamespace(
        player1=p1, player2=p2, match_format=fmt,
        tournament_name=tournament,
    )


class PartialBatchTests(unittest.TestCase):
    def test_valid_bo3_row_is_added_while_unready_row_is_deferred(self):
        candidates = [row(), row("Player Three", "Player Four")]
        board = [board_match()]
        verified, deferred = partition_additions(candidates, board)
        self.assertEqual(len(verified), 1)
        self.assertEqual(verified[0]["tournament"], "ITF M25 Antalya")
        self.assertEqual([item["p1"] for item in deferred], ["Player Three"])

    def test_non_bo3_row_is_deferred(self):
        verified, deferred = partition_additions(
            [row()], [board_match(fmt="BO5")]
        )
        self.assertEqual(verified, [])
        self.assertEqual(len(deferred), 1)

    def test_ambiguous_pair_is_deferred(self):
        verified, deferred = partition_additions(
            [row()],
            [
                board_match(tournament="ITF M25 Antalya"),
                board_match(tournament="ITF M15 Antalya"),
            ],
        )
        self.assertEqual(verified, [])
        self.assertEqual(len(deferred), 1)

    def test_explicit_tournament_filters_matches(self):
        candidate = row(tournament="ITF M25 Antalya")
        verified, deferred = partition_additions(
            [candidate], [board_match(tournament="ITF M15 Antalya")]
        )
        self.assertEqual(verified, [])
        self.assertEqual(len(deferred), 1)

    def test_malformed_rows_fail_hard(self):
        with self.assertRaises(ValueError):
            parse_rows(["Player One vs Player Two"], source_name="NewMatches.txt")

    def test_duplicate_rows_in_batch_fail_hard(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            parse_rows(
                ["Player One | Player Two", "Player Two | Player One"],
                source_name="NewMatches.txt",
                reject_duplicates=True,
            )

    def test_deferred_rows_remain_retryable(self):
        text = _serialize_deferred([row(), row("Player Three", "Player Four")])
        parsed = parse_rows(text.splitlines(), source_name="NewMatches.txt")
        self.assertEqual(len(parsed), 2)

    def test_master_serialization_keeps_tournament_for_each_added_row(self):
        text = _serialize_master([
            row(tournament="ITF M25 Antalya"),
            row("Player Three", "Player Four", "ATP Challenger Temuco"),
        ])
        parsed = parse_rows(text.splitlines(), source_name="Matches.txt")
        self.assertEqual(
            [item["tournament"] for item in parsed],
            ["ITF M25 Antalya", "ATP Challenger Temuco"],
        )


if __name__ == "__main__":
    unittest.main()
