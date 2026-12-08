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
    def test_fetches_live_tennis_board_but_refuses_to_invent_directional_volume(self, urlopen):
        urlopen.return_value = response_for({"event-1": sample_event()})
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("aggregate totalMatched", self.monitor.last_error)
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

    def test_alert_section_says_exact_back_lay_volume_unavailable(self):
        message = format_volume_snapshot(None, reason="provider only returns aggregate matched totals")
        self.assertIn("EXACT PLAYER BACK/LAY VOLUME: UNAVAILABLE", message)
        self.assertIn("aggregate matched totals", message)


if __name__ == "__main__":
    unittest.main()
