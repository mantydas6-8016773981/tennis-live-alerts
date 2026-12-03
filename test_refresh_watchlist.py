import tempfile
import io
from contextlib import redirect_stdout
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

    def test_empty_feed_does_not_erase_existing_watchlist(self):
        self.assertEqual(build_master_text([], allow_empty=True), "")
        existing = "=== ITF M15 Example ===\nPlayer One | Player Two\n"
        merged, retained, added, removed = replace_master_text(existing, "")
        self.assertEqual(merged, existing)
        self.assertEqual((retained, added, removed), (0, 0, 0))

    def test_refresh_adds_new_matches_but_keeps_rows_missing_from_feed(self):
        existing = (
            "=== ITF M15 Example ===\n"
            "Live Match One | Live Match Two\n"
            "Temporarily Missing One | Temporarily Missing Two\n"
        )
        incoming = (
            "=== ITF M15 Example ===\n"
            "Live Match One | Live Match Two\n"
            "New Match One | New Match Two\n"
        )
        merged, retained, added, removed = replace_master_text(existing, incoming)
        self.assertIn("Live Match One | Live Match Two", merged)
        self.assertIn("New Match One | New Match Two", merged)
        self.assertIn("Temporarily Missing One | Temporarily Missing Two", merged)
        self.assertEqual((retained, added, removed), (1, 1, 0))

    def test_merge_preserves_old_tournaments_and_adds_new_tournaments(self):
        existing = "=== Old Tournament ===\nOld Player A | Old Player B\n"
        incoming = "=== Current Tournament ===\nCurrent Player A | Current Player B\n"
        merged, retained, added, removed = replace_master_text(existing, incoming)
        self.assertIn("Old Tournament", merged)
        self.assertIn("Current Tournament", merged)
        self.assertEqual((retained, added, removed), (0, 1, 0))

    def test_full_refresh_with_empty_feed_preserves_retained_watchlist(self):
        import refresh_watchlist

        with tempfile.TemporaryDirectory() as folder:
            master = Path(folder) / "Matches.txt"
            retained_path = Path(folder) / "RetainedMatches.txt"
            original = "=== ITF M15 Example ===\\nPlayer One | Player Two\\n"
            retained_path.write_text(original, encoding="utf-8")
            manifest = [{"match_count": 1, "tournament_groups": [{"tournament_name": "ITF M15 Example"}]}]
            with patch.object(refresh_watchlist, "MASTER_PATH", master), \\
                 patch.object(refresh_watchlist, "RETAINED_PATH", retained_path), \\
                 patch.object(refresh_watchlist, "fetch_live_board", return_value=[]), \\
                 patch.object(refresh_watchlist, "archive_incoming_batch"), \\
                 patch.object(refresh_watchlist, "compile_match_outputs", return_value=manifest), \\
                 patch.object(refresh_watchlist, "load_resource_matches", return_value=[{"match_id": "kept"}]):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(refresh_watchlist.refresh(), 0)
            self.assertEqual(master.read_text(encoding="utf-8"), "")
            self.assertEqual(retained_path.read_text(encoding="utf-8"), original)

    def test_refresh_returns_current_feed_count_and_keeps_retained_watchlist(self):
        import refresh_watchlist

        with tempfile.TemporaryDirectory() as folder:
            master = Path(folder) / "Matches.txt"
            retained_path = Path(folder) / "RetainedMatches.txt"
            retained_path.write_text(
                "=== ITF M15 Example ===\\nPlayer One | Player Two\\n"
                "Temporarily Missing One | Temporarily Missing Two\\n"
                "Temporarily Missing Three | Temporarily Missing Four\\n",
                encoding="utf-8",
            )
            board = [row("Player One", "Player Two", "ITF M15 Example", "live")]
            manifest = [{"match_count": 3, "tournament_groups": [{"tournament_name": "ITF M15 Example"}]}]
            with patch.object(refresh_watchlist, "MASTER_PATH", master), \\
                 patch.object(refresh_watchlist, "RETAINED_PATH", retained_path), \\
                 patch.object(refresh_watchlist, "fetch_live_board", return_value=board), \\
                 patch.object(refresh_watchlist, "archive_incoming_batch"), \\
                 patch.object(refresh_watchlist, "compile_match_outputs", return_value=manifest), \\
                 patch.object(refresh_watchlist, "load_resource_matches", return_value=[
                     {"match_id": "1"}, {"match_id": "2"}, {"match_id": "3"}
                 ]):
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(refresh_watchlist.refresh(), 1)
            self.assertEqual(master.read_text(encoding="utf-8").count(" | "), 1)
            self.assertEqual(retained_path.read_text(encoding="utf-8").count(" | "), 3)

    def test_duplicate_tournament_pair_fails_closed(self):
        board = [
            row("Player A", "Player B", "ITF W15 Example"),
            row("Player B", "Player A", "ITF W15 Example"),
        ]
        with self.assertRaises(ValueError):
            build_master_text(board)


if __name__ == "__main__":
    unittest.main()
