import json
import unittest
from unittest.mock import MagicMock, patch

from tennis_betfair_volume import BetfairTennisVolumeMonitor, format_volume_snapshot


def sample_event():
    return {
        "team1": "Player One",
        "team2": "Player Two",
        "sport": "tennis",
        "tournament": "ATP Test",
        "markets": [
            {"marketId": "1.123", "marketType": "MATCH_ODDS", "runner": "Player One",
             "handicap": 0, "matched": 125.50},
            {"marketId": "1.123", "marketType": "MATCH_ODDS", "runner": "Player Two",
             "handicap": 0, "matched": 98.25},
        ],
    }


def response_for(live_map, *, stale=False, age_ms=500):
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps({
        "meta": {"feed": "live", "stale": stale, "age_ms": age_ms,
                 "event_count": len(live_map), "receivedAt": "2026-12-08T12:00:00Z"},
        "liveMap": live_map,
    }).encode("utf-8")
    return response


class TennisBetfairVolumeTests(unittest.TestCase):
    def setUp(self):
        self.monitor = BetfairTennisVolumeMonitor("test-key")

    @patch("urllib.request.urlopen")
    def test_fetches_live_tennis_board_and_returns_each_runners_aggregate_matched_volume(self, urlopen):
        urlopen.return_value = response_for({"event-1": sample_event()})
        self.assertTrue(self.monitor.refresh())
        snapshot = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertEqual(snapshot["player_a_volume"], 125.50)
        self.assertEqual(snapshot["player_b_volume"], 98.25)
        self.assertEqual(snapshot["total_match_volume"], 223.75)
        self.assertEqual(snapshot["currency"], "GBP")
        self.assertIn("totalMatched", snapshot["provider"])
        request = urlopen.call_args.args[0]
        self.assertIn("feed=live", request.full_url)
        self.assertIn("sports=tennis", request.full_url)
        self.assertEqual(request.get_header("X-portal-apikey"), "test-key")

    @patch("urllib.request.urlopen")
    def test_rejects_stale_feed(self, urlopen):
        urlopen.return_value = response_for({"event-1": sample_event()}, stale=True)
        self.assertFalse(self.monitor.refresh())
        self.assertIn("marked stale", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_rejects_invalid_negative_change_age(self, urlopen):
        urlopen.return_value = response_for({"event-1": sample_event()}, age_ms=-1)
        self.assertFalse(self.monitor.refresh())
        self.assertIn("negative age_ms", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_rejects_stale_cached_board(self, urlopen):
        urlopen.return_value = response_for({"event-1": sample_event()})
        self.assertTrue(self.monitor.refresh())
        self.monitor._fetched_at_monotonic -= 20
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("cache is stale", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_refresh_failure_clears_previous_cache(self, urlopen):
        urlopen.return_value = response_for({"event-1": sample_event()})
        self.assertTrue(self.monitor.refresh())
        urlopen.side_effect = OSError("network down")
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    def test_alert_section_identifies_aggregate_player_volumes_as_unavailable_when_no_snapshot(self):
        message = format_volume_snapshot(None, reason="no verified live market")
        self.assertIn("BETFAIR PLAYER VOLUMES: UNAVAILABLE", message)
        self.assertIn("no verified live market", message)

    def test_formats_player_a_player_b_and_total_aggregate_volumes(self):
        message = format_volume_snapshot({
            "player_a": "Player One",
            "player_b": "Player Two",
            "player_a_volume": 125.5,
            "player_b_volume": 98.25,
            "total_match_volume": 223.75,
            "currency": "GBP",
            "captured_at": "2026-12-08T12:00:00+00:00",
        })
        self.assertIn("PLAYER A VOLUME (Player One): £125.50", message)
        self.assertIn("PLAYER B VOLUME (Player Two): £98.25", message)
        self.assertIn("TOTAL MATCH VOLUME: £223.75", message)


if __name__ == "__main__":
    unittest.main()
