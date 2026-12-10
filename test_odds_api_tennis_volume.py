import unittest
from unittest.mock import patch
import json
from odds_api_tennis_volume import OddsApiTennisVolumeMonitor, _fresh, format_volume_snapshot


class OddsApiTennisVolumeTests(unittest.TestCase):
    def setUp(self):
        self.monitor = OddsApiTennisVolumeMonitor("test-key")

    def test_requires_api_key(self):
        with self.assertRaises(ValueError):
            OddsApiTennisVolumeMonitor(" ")

    def test_freshness_rejects_missing_and_stale_timestamps(self):
        self.assertFalse(_fresh({}, {}))
        self.assertFalse(_fresh({"as_of_ts_ms": 1}, {}))

    def test_exact_live_market_maps_published_runner_totals(self):
        now_ms =  int(__import__("time").time() * 1000)
        event = {"event_id":"e1","home_team":"Player One","away_team":"Player Two","league":"ATP Challenger"}
        snapshot = {"as_of_ts_ms":now_ms,"items":[{
            "exchange":"betfair","market_name":"Match Odds","exchange_market_id":"m1",
            "status":"open","in_play":True,"currency":"GBP","observed_at":__import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
            "selections":[
                {"selection_name":"Player One","traded_volume_by_price":[{"price":1.5,"size":100.0},{"price":1.6,"size":20.5}]},
                {"selection_name":"Player Two","traded_volume_by_price":[{"price":2.5,"size":50.0},{"price":2.6,"size":30.25}]}
            ]
        }]}
        with patch.object(self.monitor, "_discover_events", return_value=[event]), patch.object(self.monitor, "_get", return_value=snapshot) as mocked_get:
            result = self.monitor.snapshot_for_match("Player One","Player Two","ATP Challenger")
        self.assertTrue(mocked_get.call_args.kwargs["refresh"])
        self.assertEqual(result["player_a_volume"],120.5)
        self.assertEqual(result["player_b_volume"],80.25)
        self.assertEqual(result["total_match_volume"],200.75)
        self.assertIn("TOTAL MATCH VOLUME: £200.75",format_volume_snapshot(result))

    def test_available_liquidity_is_never_counted_as_matched_volume(self):
        now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
        event = {"event_id":"e1","home_team":"Player One","away_team":"Player Two","league":"ATP"}
        snapshot = {"as_of_ts_ms":int(__import__("time").time()*1000),"items":[{
            "exchange":"betfair","market_name":"Match Odds","status":"open","in_play":True,
            "observed_at":now,"selections":[
                {"selection_name":"Player One","available_to_back":[{"size":999}]},
                {"selection_name":"Player Two","available_to_lay":[{"size":888}]}
            ]
        }]}
        with patch.object(self.monitor, "_discover_events", return_value=[event]), patch.object(self.monitor, "_get", return_value=snapshot):
            result = self.monitor.snapshot_for_match("Player One","Player Two","ATP")
        self.assertIsNone(result)
        self.assertIn("runner-level traded totals",self.monitor.last_error)


    def test_market_total_is_not_substituted_for_missing_runner_total(self):
        now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
        event = {"event_id":"e1","home_team":"Player One","away_team":"Player Two","league":"ATP"}
        snapshot = {"as_of_ts_ms":int(__import__("time").time()*1000),"items":[{
            "exchange":"betfair","market_name":"Match Odds","status":"open","in_play":True,
            "observed_at":now,"total_matched":5000,
            "selections":[
                {"selection_name":"Player One","traded_volume_by_price":[{"price":1.5,"size":120}]},
                {"selection_name":"Player Two"}
            ]
        }]}
        with patch.object(self.monitor, "_discover_events", return_value=[event]), patch.object(self.monitor, "_get", return_value=snapshot):
            result = self.monitor.snapshot_for_match("Player One","Player Two","ATP")
        self.assertIsNone(result)
        self.assertIn("runner-level traded totals", self.monitor.last_error)

    def test_event_discovery_requests_only_in_play_tennis_and_does_not_cache_misses(self):
        with patch.object(self.monitor, "_get", return_value={"items": [], "next_cursor": None}) as mocked_get:
            self.monitor._discover_events("Player One", "Player Two", "ATP")
            self.monitor._discover_events("Player One", "Player Two", "ATP")
        self.assertEqual(mocked_get.call_count, 2)
        self.assertEqual(mocked_get.call_args.kwargs["sport"], "tennis")
        self.assertEqual(mocked_get.call_args.kwargs["event_states"], "in_play")


    def test_runner_volume_requires_valid_traded_price_sizes(self):
        from odds_api_tennis_volume import _selection_traded_volume
        self.assertEqual(_selection_traded_volume({
            "traded_volume_by_price":[{"price":1.5,"size":10},{"price":1.6,"size":12.5}]
        }),22.5)
        self.assertEqual(_selection_traded_volume({"traded_volume_by_price":[]}),0.0)
        self.assertIsNone(_selection_traded_volume({
            "traded_volume_by_price":[{"price":1.5,"size":10},{"price":1.6}]
        }))
        self.assertIsNone(_selection_traded_volume({"available_to_back":[{"price":1.5,"size":999}]}))

    def test_runner_volume_rejects_boolean_or_negative_sizes(self):
        from odds_api_tennis_volume import _selection_traded_volume
        self.assertIsNone(_selection_traded_volume({
            "traded_volume_by_price":[{"price":1.5,"size":True}]
        }))
        self.assertIsNone(_selection_traded_volume({
            "traded_volume_by_price":[{"price":1.5,"size":-1}]
        }))


    def test_transient_missing_live_book_is_retried_until_provider_recovers(self):
        valid = {
            "player_a": "Player One", "player_b": "Player Two",
            "player_a_volume": 10.0, "player_b_volume": 20.0,
            "total_match_volume": 30.0, "currency": "GBP",
        }
        outcomes = [None, None, valid]
        errors = [
            "No fresh, in-play Betfair Match Odds book matched both players.",
            "No fresh, in-play Betfair Match Odds book matched both players.",
            "",
        ]
        def fake_attempt(*args):
            self.monitor._last_error = errors.pop(0)
            return outcomes.pop(0)
        with patch.object(self.monitor, "_snapshot_for_match_once", side_effect=fake_attempt), \
             patch("odds_api_tennis_volume.time.sleep") as sleeper:
            result = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP")
        self.assertEqual(result, valid)
        self.assertEqual(sleeper.call_count, 2)
        sleeper.assert_called_with(5)

    def test_non_transient_volume_failures_are_not_retried(self):
        self.monitor._last_error = "Multiple exact events matched; refusing ambiguous volume."
        with patch.object(self.monitor, "_snapshot_for_match_once", return_value=None) as attempt, \
             patch("odds_api_tennis_volume.time.sleep") as sleeper:
            result = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP")
        self.assertIsNone(result)
        attempt.assert_called_once()
        sleeper.assert_not_called()


    def test_stale_market_is_rejected(self):
        event = {"event_id":"e1","home_team":"Player One","away_team":"Player Two","league":"ATP"}
        snapshot = {"as_of_ts_ms":1,"items":[{
            "exchange":"betfair","market_name":"Match Odds","status":"open","in_play":True,
            "selections":[{"selection_name":"Player One","traded_volume_by_price":[{"price":1.5,"size":1}]},{"selection_name":"Player Two","traded_volume_by_price":[{"price":2.0,"size":2}]}]
        }]}
        with patch.object(self.monitor, "_discover_events", return_value=[event]), patch.object(self.monitor, "_get", return_value=snapshot):
            self.assertIsNone(self.monitor.snapshot_for_match("Player One","Player Two","ATP"))


if __name__ == "__main__":
    unittest.main()
