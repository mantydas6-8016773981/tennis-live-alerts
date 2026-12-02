import unittest
from types import SimpleNamespace

from refresh_watchlist import build_master_text, merge_master_text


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

    def test_empty_feed_fails_closed_for_standalone_build(self):
        with self.assertRaises(RuntimeError):
            build_master_text([])

    def test_empty_active_feed_can_preserve_existing_master_rows(self):
        self.assertEqual(build_master_text([], allow_empty=True), "")
        existing = "=== ITF M15 Example ===\nPlayer One | Player Two\n"
        merged, retained, added, duplicates = merge_master_text(existing, "")
        self.assertIn("Player One | Player Two", merged)
        self.assertEqual((retained, added, duplicates), (1, 0, 0))

    def test_refresh_keeps_existing_match_missing_from_current_feed(self):
        existing = (
            "=== ITF M15 Example ===\n"
            "Live Match One | Live Match Two\n"
            "Unknown Match One | Unknown Match Two\n"
        )
        incoming = (
            "=== ITF M15 Example ===\n"
            "Live Match One | Live Match Two\n"
            "New Match One | New Match Two\n"
        )
        merged, retained, added, duplicates = merge_master_text(existing, incoming)
        self.assertIn("Unknown Match One | Unknown Match Two", merged)
        self.assertIn("New Match One | New Match Two", merged)
        self.assertEqual((retained, added, duplicates), (2, 1, 1))

    def test_duplicate_tournament_pair_fails_closed(self):
        board = [
            row("Player A", "Player B", "ITF W15 Example"),
            row("Player B", "Player A", "ITF W15 Example"),
        ]
        with self.assertRaises(ValueError):
            build_master_text(board)


if __name__ == "__main__":
    unittest.main()
