import unittest
from types import SimpleNamespace
from skyfair247_alert import find_watchlist_match, same_tournament_single_player_collisions, _raw_status_filter


class ResourceAMatchingTests(unittest.TestCase):
    def test_inplay_flag_without_valid_score_is_rejected(self):
        accepted, reason = _raw_status_filter(
            {"isInPlay": True, "score": ""}, "active"
        )
        self.assertFalse(accepted)
        self.assertEqual(reason, "inPlay_without_valid_score")

    def test_inplay_flag_with_valid_score_is_accepted(self):
        accepted, reason = _raw_status_filter(
            {"isInPlay": True, "score": "(1) 0 - 0 (1)"}, "live"
        )
        self.assertTrue(accepted)
        self.assertEqual(reason, "accepted:isInPlay_with_score")
    def test_scheduled_market_row_is_accepted_for_coverage_diagnostics(self):
        accepted, reason = _raw_status_filter(
            {"isInPlay": False, "score": "", "marketStartTime": "2026-12-03 20:30"},
            "active"
        )
        self.assertTrue(accepted)
        self.assertEqual(reason, "accepted:scheduled_market")

    def test_short_initial_is_not_accepted_as_exact_match(self):
        watchlist = [{
            "match_id": "m1", "player1": "Mathys Braun", "player2": "Joao Fonseca",
            "tournament_name": "ATP Test"
        }]
        source = SimpleNamespace(player1="João Fonseca", player2="M. Braun", tournament_name="ATP Test")
        self.assertIsNone(find_watchlist_match(source, watchlist))
        source.player2 = "Mathys Braun"
        self.assertEqual(find_watchlist_match(source, watchlist)["match_id"], "m1")

    def test_ambiguous_short_name_keeps_both_matches_unmatched(self):
        watchlist = [
            {"match_id": "m1", "player1": "Alex Smith", "player2": "Player One", "tournament_name": "ATP Test"},
            {"match_id": "m2", "player1": "Andrew Smith", "player2": "Player One", "tournament_name": "ATP Test"},
        ]
        source = SimpleNamespace(player1="A. Smith", player2="Player One", tournament_name="ATP Test")
        self.assertIsNone(find_watchlist_match(source, watchlist))

    def test_same_player_in_another_fixture_is_not_match_identity(self):
        item = {"player1": "Nicolas Jarry", "player2": "Ignacio Monzon",
                "tournament_name": "Bogota Challenger 2026"}
        source = SimpleNamespace(player1="Nicolas Jarry", player2="Felipe Meligeni Alves",
                                tournament_name="Bogota Challenger 2026", status="active",
                                raw_score="", source_event_id="36392990", raw_payload={"marketStartTime": "2026-12-03 21:30", "eventName": "Jarry v Meligeni Alves", "isInPlay": False})
        found = same_tournament_single_player_collisions(item, [source])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["feed_player2"], "Felipe Meligeni Alves")
        self.assertEqual(found[0]["shared_watched_players"], 1)
        self.assertEqual(found[0]["market_start_time"], "2026-12-03 21:30")

    def test_collision_diagnostic_requires_same_tournament_and_one_shared_player(self):
        item = {"player1": "Nicolas Jarry", "player2": "Ignacio Monzon",
                "tournament_name": "Bogota Challenger 2026"}
        wrong_tournament = SimpleNamespace(player1="Nicolas Jarry", player2="Felipe Meligeni Alves",
                                           tournament_name="Temuco Challenger", status="active",
                                           raw_score="", source_event_id="1")
        exact_pair = SimpleNamespace(player1="Nicolas Jarry", player2="Ignacio Monzon",
                                     tournament_name="Bogota Challenger 2026", status="live",
                                     raw_score="(1) 0 - 0 (1)", source_event_id="2")
        self.assertEqual(same_tournament_single_player_collisions(item, [wrong_tournament, exact_pair]), [])


if __name__ == "__main__":
    unittest.main()
