import unittest
from types import SimpleNamespace
from skyfair247_alert import find_watchlist_match, possible_changed_fixtures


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

    def test_possible_changed_fixture_is_review_only_signal_for_one_shared_player(self):
        item = {"player1": "Nicolas Jarry", "player2": "Ignacio Monzon",
                "tournament_name": "Bogota Challenger 2026"}
        source = SimpleNamespace(player1="Nicolas Jarry", player2="Felipe Meligeni Alves",
                                tournament_name="Bogota Challenger 2026", status="active",
                                raw_score="", source_event_id="36392990")
        found = possible_changed_fixtures(item, [source])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["feed_player2"], "Felipe Meligeni Alves")
        self.assertEqual(found[0]["shared_watched_players"], 1)

    def test_possible_changed_fixture_requires_same_tournament_and_one_shared_player(self):
        item = {"player1": "Nicolas Jarry", "player2": "Ignacio Monzon",
                "tournament_name": "Bogota Challenger 2026"}
        wrong_tournament = SimpleNamespace(player1="Nicolas Jarry", player2="Felipe Meligeni Alves",
                                           tournament_name="Temuco Challenger", status="active",
                                           raw_score="", source_event_id="1")
        exact_pair = SimpleNamespace(player1="Nicolas Jarry", player2="Ignacio Monzon",
                                     tournament_name="Bogota Challenger 2026", status="live",
                                     raw_score="(1) 0 - 0 (1)", source_event_id="2")
        self.assertEqual(possible_changed_fixtures(item, [wrong_tournament, exact_pair]), [])


if __name__ == "__main__":
    unittest.main()
