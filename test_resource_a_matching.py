import unittest
from types import SimpleNamespace
from skyfair247_alert import find_watchlist_match


class ResourceAMatchingTests(unittest.TestCase):
    def test_short_initial_and_diacritic_name_match(self):
        watchlist = [{
            "match_id": "m1", "player1": "Mathys Braun", "player2": "Joao Fonseca",
            "tournament_name": "ATP Test"
        }]
        source = SimpleNamespace(player1="João Fonseca", player2="M. Braun", tournament_name="ATP Test")
        self.assertEqual(find_watchlist_match(source, watchlist)["match_id"], "m1")

    def test_ambiguous_short_name_keeps_both_matches_unmatched(self):
        watchlist = [
            {"match_id": "m1", "player1": "Alex Smith", "player2": "Player One", "tournament_name": "ATP Test"},
            {"match_id": "m2", "player1": "Andrew Smith", "player2": "Player One", "tournament_name": "ATP Test"},
        ]
        source = SimpleNamespace(player1="A. Smith", player2="Player One", tournament_name="ATP Test")
        self.assertIsNone(find_watchlist_match(source, watchlist))


if __name__ == "__main__":
    unittest.main()
