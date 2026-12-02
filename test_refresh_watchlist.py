import unittest
from types import SimpleNamespace

from refresh_watchlist import build_master_text


def row(p1, p2, tournament, status="active"):
    return SimpleNamespace(player1=p1, player2=p2, tournament_name=tournament, status=status)


class RefreshWatchlistTests(unittest.TestCase):
    def test_includes_active_and_live_excludes_finished_and_groups_tournaments(self):
        board = [
            row("Player C", "Player D", "ITF W15 Example", "live"),
            row("Player A", "Player B", "ATP Challenger Example", "active"),
            row("Finished A", "Finished B", "ITF W15 Example", "finished"),
        ]
        text = build_master_text(board)
        self.assertIn("=== ATP Challenger Example ===", text)
        self.assertIn("Player A | Player B", text)
        self.assertIn("=== ITF W15 Example ===", text)
        self.assertIn("Player C | Player D", text)
        self.assertNotIn("Finished A", text)

    def test_empty_feed_fails_closed(self):
        with self.assertRaises(RuntimeError):
            build_master_text([])

    def test_duplicate_tournament_pair_fails_closed(self):
        board = [
            row("Player A", "Player B", "ITF W15 Example"),
            row("Player B", "Player A", "ITF W15 Example"),
        ]
        with self.assertRaises(ValueError):
            build_master_text(board)


if __name__ == "__main__":
    unittest.main()
