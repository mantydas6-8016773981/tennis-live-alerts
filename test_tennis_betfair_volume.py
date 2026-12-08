import json
import unittest
from unittest.mock import MagicMock, patch

from tennis_betfair_volume import BetfairTennisVolumeMonitor, format_volume_snapshot


def event(
    *,
    team1="Player One",
    team2="Player Two",
    tournament="ATP Test",
    sport="tennis",
    market_id="1.123",
    volume_a=125.50,
    volume_b=98.25,
):
    return {
        "team1": team1,
        "team2": team2,
        "sport": sport,
        "tournament": tournament,
        "markets": [
            {
                "marketId": market_id, "marketType": "MATCH_ODDS",
                "runner": team1, "runnerId": 1, "handicap": 0,
                "matched": volume_a,
            },
            {
                "marketId": market_id, "marketType": "MATCH_ODDS",
                "runner": team2, "runnerId": 2, "handicap": 0,
                "matched": volume_b,
            },
        ],
    }


def response_for(live_map, *, stale=False, age_ms=500, received_at="2026-12-07T12:00:00Z"):
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps({
        "meta": {
            "feed": "live", "stale": stale, "age_ms": age_ms,
            "event_count": len(live_map), "receivedAt": received_at,
        },
        "liveMap": live_map,
    }).encode("utf-8")
    return response


class TennisBetfairVolumeTests(unittest.TestCase):
    def setUp(self):
        self.monitor = BetfairTennisVolumeMonitor("test-key")

    @patch("urllib.request.urlopen")
    def test_fetches_live_tennis_board_but_refuses_to_invent_directional_volume(self, urlopen):
        urlopen.return_value = response_for({"event-1": event()})
        self.assertTrue(self.monitor.refresh())
        result = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertIsNone(result)
        self.assertIn("aggregate totalMatched", self.monitor.last_error)
        request = urlopen.call_args.args[0]
        self.assertIn("feed=live", request.full_url)
        self.assertIn("sports=tennis", request.full_url)
        self.assertEqual(request.get_header("X-portal-apikey"), "test-key")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 15.0)

    @patch("urllib.request.urlopen")
    def test_rejects_stale_feed(self, urlopen):
        urlopen.return_value = response_for({"event-1": event()}, stale=True)
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("marked stale", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_accepts_quiet_market_when_provider_confirms_board_is_not_stale(self, urlopen):
        # age_ms measures time since the last change, not the board heartbeat.
        urlopen.return_value = response_for({"event-1": event()}, age_ms=90_000)
        self.assertTrue(self.monitor.refresh())
        result = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertIsNotNone(result)
        self.assertEqual(result["source_age_ms"], 90_000)

    @patch("urllib.request.urlopen")
    def test_rejects_invalid_negative_change_age(self, urlopen):
        urlopen.return_value = response_for({"event-1": event()}, age_ms=-1)
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("negative age_ms", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_rejects_other_sports_and_tournaments(self, urlopen):
        urlopen.return_value = response_for({
            "cricket": event(sport="cricket"),
            "other-tournament": event(tournament="WTA Other"),
        })
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_rejects_non_match_odds_and_missing_volume(self, urlopen):
        row_event = event()
        row_event["markets"][0]["marketType"] = "SET_WINNER"
        row_event["markets"][1]["matched"] = None
        urlopen.return_value = response_for({"event-1": row_event})
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_rejects_ambiguous_duplicate_markets(self, urlopen):
        first = event()
        second = event(market_id="1.124")
        urlopen.return_value = response_for({"event-1": first, "event-2": second})
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("multiple Betfair markets", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_rejects_negative_or_non_numeric_runner_volume(self, urlopen):
        invalid = event(volume_a=-1)
        urlopen.return_value = response_for({"event-1": invalid})
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))


    @patch("urllib.request.urlopen")
    def test_refuses_cached_volume_after_cache_expiry(self, urlopen):
        urlopen.return_value = response_for({"event-1": event()})
        self.assertTrue(self.monitor.refresh())
        self.monitor._fetched_at_monotonic -= 20
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("cache is stale", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_refresh_failure_clears_previous_cache(self, urlopen):
        urlopen.return_value = response_for({"event-1": event()})
        self.assertTrue(self.monitor.refresh())
        urlopen.side_effect = OSError("network down")
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    def test_alert_section_says_exact_back_lay_volume_unavailable(self):
        text = format_volume_snapshot(None, reason="provider only returns aggregate matched totals")
        self.assertIn("EXACT PLAYER BACK/LAY VOLUME: UNAVAILABLE", text)
        self.assertIn("aggregate matched totals", text)



if __name__ == "__main__":
    unittest.main()
    @patch("urllib.request.urlopen")
    def test_rejects_stale_feed(self, urlopen):
        urlopen.return_value = response_for({"event-1": event()}, stale=True)
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("marked stale", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_accepts_quiet_market_when_provider_confirms_board_is_not_stale(self, urlopen):
        # age_ms measures time since the last change, not the board heartbeat.
        urlopen.return_value = response_for({"event-1": event()}, age_ms=90_000)
        self.assertTrue(self.monitor.refresh())
        result = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertIsNotNone(result)
        self.assertEqual(result["source_age_ms"], 90_000)

    @patch("urllib.request.urlopen")
    def test_rejects_invalid_negative_change_age(self, urlopen):
        urlopen.return_value = response_for({"event-1": event()}, age_ms=-1)
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("negative age_ms", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_rejects_other_sports_and_tournaments(self, urlopen):
        urlopen.return_value = response_for({
            "cricket": event(sport="cricket"),
            "other-tournament": event(tournament="WTA Other"),
        })
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_rejects_non_match_odds_and_missing_volume(self, urlopen):
        row_event = event()
        row_event["markets"][0]["marketType"] = "SET_WINNER"
        row_event["markets"][1]["matched"] = None
        urlopen.return_value = response_for({"event-1": row_event})
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_rejects_ambiguous_duplicate_markets(self, urlopen):
        first = event()
        second = event(market_id="1.124")
        urlopen.return_value = response_for({"event-1": first, "event-2": second})
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("multiple Betfair markets", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_rejects_negative_or_non_numeric_runner_volume(self, urlopen):
        invalid = event(volume_a=-1)
        urlopen.return_value = response_for({"event-1": invalid})
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))


    @patch("urllib.request.urlopen")
    def test_refuses_cached_volume_after_cache_expiry(self, urlopen):
        urlopen.return_value = response_for({"event-1": event()})
        self.assertTrue(self.monitor.refresh())
        self.monitor._fetched_at_monotonic -= 20
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("cache is stale", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_refresh_failure_clears_previous_cache(self, urlopen):
        urlopen.return_value = response_for({"event-1": event()})
        self.assertTrue(self.monitor.refresh())
        urlopen.side_effect = OSError("network down")
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    def test_alert_section_displays_both_runners_and_sum(self):
        snapshot = {
            "player_a": "Player One", "player_b": "Player Two",
            "volume_a": 125.5, "volume_b": 98.25,
            "total_market_volume": 223.75,
            "captured_at": "2026-12-07T12:00:00+00:00",
        }
        text = format_volume_snapshot(snapshot)
        self.assertIn("Player One Volume: £125.50", text)
        self.assertIn("Player Two Volume: £98.25", text)
        self.assertIn("TOTAL MARKET VOLUME (A + B): £223.75", text)


if __name__ == "__main__":
    unittest.main()
