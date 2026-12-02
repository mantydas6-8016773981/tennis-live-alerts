import tempfile
import unittest
from pathlib import Path

from resource_b import cleanup_completed_matches as cleanup


class ResourceBCleanupTests(unittest.TestCase):
    def test_all_four_terminal_best_of_three_scores(self):
        expected = {
            "(2) 6 - 4 (0)": (2, 0),
            "(0) 4 - 6 (2)": (0, 2),
            "(2) 3 - 4 (1)": (2, 1),
            "(1) 4 - 6 (2)": (1, 2),
        }
        for raw, sets in expected.items():
            with self.subTest(raw=raw):
                parsed = cleanup.parse_terminal_score(raw)
                self.assertIsNotNone(parsed)
                self.assertEqual(parsed[:2], sets)

    def test_nonterminal_and_invalid_scores_are_rejected(self):
        for raw in ("(1) 5 - 4 (1)", "(0) 2 - 3 (1)", "", "unknown"):
            with self.subTest(raw=raw):
                self.assertIsNone(cleanup.parse_terminal_score(raw))

    def test_resource_a_handoff_requires_exact_pair_tournament_and_winner(self):
        watchlist = [{
            "match_id": "match-1",
            "competitor_a": "Player One",
            "competitor_b": "Player Two",
            "tournament_name": "ATP Challenger Temuco — Chile",
        }]
        source = {
            "event_id": "event-1",
            "match_id": "match-1",
            "feed_player1": "Player One",
            "feed_player2": "Player Two",
            "feed_tournament": "ATP Challenger Temuco — Chile",
            "tournament_name": "ATP Challenger Temuco — Chile",
            "player1": "Player One",
            "player2": "Player Two",
            "set_score": "2-1",
            "raw_score": "(2) 4 - 6 (1)",
            "winner": "Player One",
        }
        self.assertEqual(len(cleanup.resolve_candidates([source], watchlist)), 1)
        source["winner"] = "Player Two"
        self.assertEqual(cleanup.resolve_candidates([source], watchlist), [])

    def test_cleanup_accepts_canonical_winner_from_shortened_feed_name(self):
        watchlist = [{
            "match_id": "match-temuco",
            "competitor_a": "Ryan Dickerson",
            "competitor_b": "Paulo Andre Saraiva Dos Santos",
            "tournament_name": "Temuco Challenger",
        }]
        source = {
            "event_id": "event-temuco",
            "match_id": "match-temuco",
            "feed_player1": "Ryan Dickerson",
            "feed_player2": "Paulo Andre Saraiva Dos",
            "feed_tournament": "Temuco Challenger 2026",
            "tournament_name": "Temuco Challenger",
            "player1": "Ryan Dickerson",
            "player2": "Paulo Andre Saraiva Dos Santos",
            "set_score": "0-2",
            "raw_score": "(0) 4 - 6 (2)",
            "winner": "Paulo Andre Saraiva Dos Santos",
        }
        self.assertEqual(len(cleanup.resolve_candidates([source], watchlist)), 1)
        source["winner"] = "Paulo Andre Saraiva Dos"
        self.assertEqual(cleanup.resolve_candidates([source], watchlist), [])

    def test_remove_exact_rows_only_removes_matching_tournament_pair(self):
        original_path = cleanup.MASTER_PATH
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Matches.txt"
            path.write_text(
                "=== ATP Challenger Temuco — Chile ===\n"
                "Player One | Player Two\n"
                "Other Player | Another Player\n"
                "=== ATP Challenger Bogota 2 — Colombia ===\n"
                "Player One | Player Two\n",
                encoding="utf-8",
            )
            cleanup.MASTER_PATH = path
            try:
                removed = cleanup.remove_exact_rows([{
                    "tournament_name": "ATP Challenger Temuco — Chile",
                    "player1": "Player One",
                    "player2": "Player Two",
                    "winner": "Player One",
                    "set_score": "2-0",
                }])
            finally:
                cleanup.MASTER_PATH = original_path
            remaining = path.read_text(encoding="utf-8")
            self.assertEqual(len(removed), 1)
            self.assertNotIn("Player One | Player Two\n", remaining.split("=== ATP Challenger Bogota 2")[0])
            self.assertIn("Other Player | Another Player", remaining)
            self.assertIn("=== ATP Challenger Bogota 2 — Colombia ===\nPlayer One | Player Two", remaining)


if __name__ == "__main__":
    unittest.main()
