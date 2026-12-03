import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from refresh_watchlist import build_master_text, replace_master_text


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

    def test_empty_feed_can_produce_empty_authoritative_snapshot(self):
        self.assertEqual(build_master_text([], allow_empty=True), "")
        existing = "=== ITF M15 Example ===\nPlayer One | Player Two\n"
        replaced, retained, added, removed = replace_master_text(existing, "")
        self.assertEqual(replaced, "")
        self.assertEqual((retained, added, removed), (0, 0, 1))

    def test_refresh_removes_every_match_absent_from_latest_source_snapshot(self):
        existing = (
            "=== ITF M15 Example ===\n"
            "Live Match One | Live Match Two\n"
            "Stale Match One | Stale Match Two\n"
        )
        incoming = (
            "=== ITF M15 Example ===\n"
            "Live Match One | Live Match Two\n"
            "New Match One | New Match Two\n"
        )
        replaced, retained, added, removed = replace_master_text(existing, incoming)
        self.assertIn("Live Match One | Live Match Two", replaced)
        self.assertIn("New Match One | New Match Two", replaced)
        self.assertNotIn("Stale Match One | Stale Match Two", replaced)
        self.assertEqual((retained, added, removed), (1, 1, 1))

    def test_source_snapshot_replaces_all_tournaments_and_player_pairs(self):
        existing = "=== Old Tournament ===\nOld Player A | Old Player B\n"
        incoming = "=== Current Tournament ===\nCurrent Player A | Current Player B\n"
        replaced, retained, added, removed = replace_master_text(existing, incoming)
        self.assertNotIn("Old Tournament", replaced)
        self.assertIn("Current Tournament", replaced)
        self.assertEqual((retained, added, removed), (0, 1, 1))

    def test_refresh_does_not_erase_existing_watchlist_on_zero_eligible_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            master = Path(folder) / "Matches.txt"
            original = "=== ITF M15 Example ===\\nPlayer One | Player Two\\n"
            master.write_text(original, encoding="utf-8")
            with patch("refresh_watchlist.MASTER_PATH", master), \\
                 patch("refresh_watchlist.fetch_live_board", return_value=[]):
                with self.assertRaisesRegex(RuntimeError, "zero eligible matches"):
                    from refresh_watchlist import refresh
                    refresh()
            self.assertEqual(master.read_text(encoding="utf-8"), original)

    def test_duplicate_tournament_pair_fails_closed(self):
        board = [
            row("Player A", "Player B", "ITF W15 Example"),
            row("Player B", "Player A", "ITF W15 Example"),
        ]
        with self.assertRaises(ValueError):
            build_master_text(board)


if __name__ == "__main__":
    unittest.main()
