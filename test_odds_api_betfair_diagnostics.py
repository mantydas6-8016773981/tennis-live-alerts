import unittest
from unittest.mock import patch

from odds_api_tennis_volume import OddsApiTennisVolumeMonitor
from odds_api_betfair_diagnostics import diagnose_live_market


class OddsApiBetfairDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.monitor = OddsApiTennisVolumeMonitor("test-key")

    def test_catalogue_absence_is_distinguished_without_market_guessing(self):
        with patch.object(self.monitor, "_get", return_value={"items": []}) as get:
            result = diagnose_live_market(
                self.monitor, "event-1", "Player One", "Player Two", "ATP Challenger"
            )
        self.assertEqual(result["diagnosis"], "not_listed_in_betfair_in_play_catalogue")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.args[0], "/exchange/betfair/events")

    def test_documented_runner_array_matches_exact_pair_in_either_order(self):
        live = {"items": [{
            "betfair_event_id": "native-1",
            "event_name": "Player Two v Player One",
            "competition_name": "ATP Challenger",
            "in_play": True,
            "match_odds_market_id": "opaque-1",
            "runners": ["Player Two", "Player One"],
            "stale": False,
            "source_age_seconds": 4,
        }]}
        markets = {"items": [{
            "market_type": "MATCH_ODDS",
            "market_id": "opaque-1",
        }]}
        with patch.object(self.monitor, "_get", side_effect=[live, markets]) as get:
            result = diagnose_live_market(
                self.monitor, "event-1", "Player One", "Player Two", "ATP Challenger"
            )
        self.assertEqual(
            result["diagnosis"], "match_odds_catalogued_but_snapshot_book_unavailable"
        )
        self.assertEqual(result["catalogue_pair_matches"], 1)
        self.assertEqual(result["match_odds_markets"], 1)
        self.assertTrue(result["match_odds_market_id_present"])
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args_list[1].args[0], "/events/event-1/exchange/markets")
        self.assertEqual(get.call_args_list[1].kwargs["market_types"], "MATCH_ODDS")

    def test_malformed_runner_array_does_not_fall_back_to_event_name_guess(self):
        live = {"items": [{
            "event_name": "Player One v Player Two",
            "competition_name": "ATP Challenger",
            "runners": ["Player One"],
        }]}
        with patch.object(self.monitor, "_get", return_value=live) as get:
            result = diagnose_live_market(
                self.monitor, "event-1", "Player One", "Player Two", "ATP Challenger"
            )
        self.assertEqual(result["diagnosis"], "not_listed_in_betfair_in_play_catalogue")
        get.assert_called_once()

    def test_exact_live_pair_and_market_catalogue_are_reported(self):
        live = {"items": [{
            "betfair_event_id": "native-1",
            "home_team": "Player One",
            "away_team": "Player Two",
            "competition_name": "ATP Challenger",
            "match_odds_market_id": "opaque-1",
            "stale": False,
            "source_age_seconds": 4,
        }]}
        markets = {"items": [{
            "market_type": "MATCH_ODDS",
            "market_id": "opaque-1",
        }]}
        with patch.object(self.monitor, "_get", side_effect=[live, markets]) as get:
            result = diagnose_live_market(
                self.monitor, "event-1", "Player One", "Player Two", "ATP Challenger"
            )
        self.assertEqual(result["diagnosis"], "match_odds_catalogued_but_snapshot_book_unavailable")
        self.assertEqual(result["match_odds_markets"], 1)
        self.assertTrue(result["match_odds_market_id_present"])
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args_list[1].args[0],
                         "/events/event-1/exchange/markets")
        self.assertEqual(get.call_args_list[1].kwargs["market_types"], "MATCH_ODDS")

    def test_tournament_conflict_does_not_accept_pair(self):
        live = {"items": [{
            "betfair_event_id": "native-1",
            "runners": ["Player One", "Player Two"],
            "competition_name": "WTA",
        }]}
        with patch.object(self.monitor, "_get", return_value=live) as get:
            result = diagnose_live_market(
                self.monitor, "event-1", "Player One", "Player Two", "ATP Challenger"
            )
        self.assertEqual(result["diagnosis"], "betfair_in_play_catalogue_tournament_conflict")
        self.assertEqual(result["catalogue_pair_matches"], 0)
        get.assert_called_once()


if __name__ == "__main__":
    unittest.main()
