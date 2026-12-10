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
