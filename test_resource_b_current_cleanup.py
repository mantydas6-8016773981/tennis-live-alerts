import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from resource_b import cleanup_completed_matches as cleanup
from skyfair247_source import parse_live_rows


class ResourceBCurrentCleanupTests(unittest.TestCase):
    def test_only_confirmed_terminal_feed_rows_resolve(self):
        board = parse_live_rows([
            {"runnerName1": "Player One", "runnerName2": "Player Two", "CompetionName": "ATP Test",
             "eventId": "done-1", "isInPlay": 0, "score": "(2) 6 - 4 (1)"},
            {"runnerName1": "Player Three", "runnerName2": "Player Four", "CompetionName": "ATP Test",
             "eventId": "live-1", "isInPlay": 1, "score": "(1) 2 - 1 (1)"},
        ])
        watchlist = [
            {"match_id": "m1", "competitor_a": "Player One", "competitor_b": "Player Two",
             "tournament_name": "ATP Test"},
            {"match_id": "m2", "competitor_a": "Player Three", "competitor_b": "Player Four",
             "tournament_name": "ATP Test"},
        ]
        resolved = cleanup.resolve_finished(board, watchlist)
        self.assertEqual([item["match_id"] for item in resolved], ["m1"])

    def test_cleanup_removes_only_matching_tournament_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Matches.txt"
            path.write_text(
                "=== ATP Test ===\nPlayer One | Player Two\nPlayer Three | Player Four\n"
                "=== WTA Test ===\nPlayer One | Player Two\n", encoding="utf-8")
            with patch.object(cleanup, "MASTER_PATH", path):
                removed = cleanup.remove_exact_rows([{
                    "tournament_name": "ATP Test", "player1": "Player One", "player2": "Player Two"
                }])
            self.assertEqual(len(removed), 1)
            remaining = path.read_text(encoding="utf-8")
            self.assertIn("Player Three | Player Four", remaining)
            self.assertIn("=== WTA Test ===\nPlayer One | Player Two", remaining)


    def test_feed_diagnostics_distinguish_terminal_scores_from_confirmed_finishes(self):
        board = parse_live_rows([
            {"runnerName1": "Player One", "runnerName2": "Player Two", "CompetionName": "ATP Test",
             "eventId": "terminal-live", "isInPlay": True, "score": "(2) 6 - 4 (1)"},
            {"runnerName1": "Player Three", "runnerName2": "Player Four", "CompetionName": "ATP Test",
             "eventId": "terminal-finished", "isInPlay": False, "score": "(1) 4 - 6 (2)"},
            {"runnerName1": "Player Five", "runnerName2": "Player Six", "CompetionName": "ATP Test",
             "eventId": "no-score", "isInPlay": False, "score": ""},
        ])
        summary = cleanup.summarize_feed(board)
        self.assertEqual(summary["rows_total"], 3)
        self.assertEqual(summary["rows_with_score"], 2)
        self.assertEqual(summary["terminal_score_rows"], 2)
        self.assertEqual(summary["terminal_score_still_in_play"], 1)
        self.assertEqual(summary["confirmed_finished_rows"], 1)

if __name__ == "__main__":
    unittest.main()
