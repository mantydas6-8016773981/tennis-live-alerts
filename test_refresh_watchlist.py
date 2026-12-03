import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

from refresh_watchlist import build_master_text, reconcile_watchlist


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

    def test_reconcile_moves_feed_absent_rows_to_quarantine_not_active_list(self):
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
        doc = {"schema_version": 1, "provider": "skyfair247", "unmatched_matches": []}
        active, overlap, added, moved, new_q, out = reconcile_watchlist(
            existing, incoming, doc, "2026-12-04T00:00:00+00:00"
        )
        self.assertEqual(active, incoming)
        self.assertEqual((overlap, added, moved, new_q), (1, 1, 1, 1))
        self.assertEqual(len(out["unmatched_matches"]), 1)
        self.assertEqual(out["unmatched_matches"][0]["status"], "feed_absent_not_confirmed_finished")

    def test_quarantined_match_is_reactivated_when_it_reappears(self):
        incoming = "=== ITF M15 Example ===\nReturning One | Returning Two\n"
        doc = {
            "schema_version": 1,
            "provider": "skyfair247",
            "unmatched_matches": [{
                "tournament_name": "ITF M15 Example",
                "tournament_key": "itf m15 example",
                "player1": "Returning One",
                "player2": "Returning Two",
                "identity_key": ["returning one", "returning two"],
                "first_quarantined_utc": "2026-12-03T00:00:00+00:00",
                "status": "feed_absent_not_confirmed_finished",
            }],
        }
        active, overlap, added, moved, new_q, out = reconcile_watchlist(
            "", incoming, doc, "2026-12-04T00:00:00+00:00"
        )
        self.assertEqual(active, incoming)
        self.assertEqual((overlap, added, moved, new_q), (0, 1, 0, 0))
        self.assertEqual(out["unmatched_matches"], [])

    def test_prior_quarantine_is_preserved_until_reappearing(self):
        doc = {
            "schema_version": 1,
            "provider": "skyfair247",
            "unmatched_matches": [{
                "tournament_name": "ITF M15 Example",
                "tournament_key": "itf m15 example",
                "player1": "Absent One",
                "player2": "Absent Two",
                "identity_key": ["absent one", "absent two"],
                "first_quarantined_utc": "2026-12-03T00:00:00+00:00",
                "status": "feed_absent_not_confirmed_finished",
            }],
        }
        incoming = "=== ITF M15 Example ===\nCurrent One | Current Two\n"
        _, _, _, _, _, out = reconcile_watchlist(
            "", incoming, doc, "2026-12-04T00:00:00+00:00"
        )
        self.assertEqual(len(out["unmatched_matches"]), 1)
        self.assertEqual(out["unmatched_matches"][0]["player1"], "Absent One")

    def test_empty_feed_refuses_to_reconcile(self):
        with self.assertRaises(RuntimeError):
            reconcile_watchlist(
                "=== ITF M15 Example ===\nPlayer One | Player Two\n",
                "",
                {"schema_version": 1, "provider": "skyfair247", "unmatched_matches": []},
                "2026-12-04T00:00:00+00:00",
            )

    def test_duplicate_tournament_pair_fails_closed(self):
        board = [
            row("Player A", "Player B", "ITF W15 Example"),
            row("Player B", "Player A", "ITF W15 Example"),
        ]
        with self.assertRaises(ValueError):
            build_master_text(board)


if __name__ == "__main__":
    unittest.main()
