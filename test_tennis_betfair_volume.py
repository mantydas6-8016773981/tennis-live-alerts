import json
import time
import unittest
from unittest.mock import MagicMock, patch

from tennis_betfair_volume import BetfairTennisVolumeMonitor, format_volume_snapshot


def response(payload):
    result = MagicMock()
    result.__enter__.return_value.read.return_value = json.dumps(payload).encode("utf-8")
    return result


def event_payload():
    return {"items": [{
        "event_id": "evt-1", "sport": "tennis",
        "league": "ATP Test", "home_team": "Player One", "away_team": "Player Two"
    }]}


def orderbook_payload(*, old=False):
    as_of = int((time.time() - (600 if old else 1)) * 1000)
    return {
        "event_id": "evt-1", "as_of_ts_ms": as_of, "ttl_seconds": 30,
        "items": [{
            "exchange": "betfair", "market_name": "Match Odds",
            "market_key": "moneyline", "status": "open", "currency": "GBP",
            "observed_at": "2026-12-08T12:00:00Z",
            "selections": [
                {"selection_name": "Player One", "traded_volume_by_price": [
                    {"price": 1.5, "size": 125.5}, {"price": 1.6, "size": 10.0}
                ]},
                {"selection_name": "Player Two", "traded_volume_by_price": [
                    {"price": 2.5, "size": 98.25}
                ]},
            ]
        }]
    }


class TennisOddsApiVolumeTests(unittest.TestCase):
    def setUp(self):
        self.monitor = BetfairTennisVolumeMonitor("test-key")

    @patch("urllib.request.urlopen")
    def test_fetches_exact_live_betfair_match_odds_runner_traded_volume(self, urlopen):
        urlopen.side_effect = [response(event_payload()), response(orderbook_payload())]
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertEqual(snap["player_a_volume"], 135.5)
        self.assertEqual(snap["player_b_volume"], 98.25)
        self.assertEqual(snap["total_match_volume"], 233.75)
        self.assertEqual(snap["currency"], "GBP")
        self.assertIn("Odds-API.net", snap["provider"])
        first_request = urlopen.call_args_list[0].args[0]
        second_request = urlopen.call_args_list[1].args[0]
        self.assertIn("/events/live?sport=tennis", first_request.full_url)
        self.assertIn("/exchange/orderbook/snapshot", second_request.full_url)
        self.assertIn("exchanges=betfair", second_request.full_url)
        self.assertEqual(first_request.get_header("X-api-key"), "test-key")

    @patch("urllib.request.urlopen")
    def test_reads_provider_aggregate_total_matched_for_each_runner(self, urlopen):
        payload = orderbook_payload()
        selections = payload["items"][0]["selections"]
        selections[0] = {"selection_name": "Player One", "totalMatched": 1250.75}
        selections[1] = {"selection_name": "Player Two", "totalMatched": 875.25}
        urlopen.side_effect = [response(event_payload()), response(payload)]
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertEqual(snap["player_a_volume"], 1250.75)
        self.assertEqual(snap["player_b_volume"], 875.25)
        self.assertEqual(snap["total_match_volume"], 2126.0)

    @patch("urllib.request.urlopen")
    def test_rejects_expired_orderbook_snapshot(self, urlopen):
        urlopen.side_effect = [response(event_payload()), response(orderbook_payload(old=True))]
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_rejects_stale_local_cache(self, urlopen):
        urlopen.side_effect = [response(event_payload()), response(orderbook_payload())]
        self.assertTrue(self.monitor.refresh())
        self.monitor._fetched_at -= 200
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("cache is stale", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_refresh_failure_clears_previous_cache(self, urlopen):
        urlopen.side_effect = [response(event_payload()), response(orderbook_payload())]
        self.assertTrue(self.monitor.refresh())
        urlopen.side_effect = OSError("network down")
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_does_not_match_wrong_tournament_or_players(self, urlopen):
        urlopen.side_effect = [response(event_payload()), response(orderbook_payload())]
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "WTA Other"))

    def test_formats_player_a_player_b_and_total_volumes(self):
        message = format_volume_snapshot({
            "player_a": "Player One", "player_b": "Player Two",
            "player_a_volume": 135.5, "player_b_volume": 98.25,
            "total_match_volume": 233.75, "currency": "GBP",
            "captured_at": "2026-12-08T12:00:00+00:00",
        })
        self.assertIn("PLAYER A VOLUME (Player One): £135.50", message)
        self.assertIn("PLAYER B VOLUME (Player Two): £98.25", message)
        self.assertIn("TOTAL MATCH VOLUME: £233.75", message)

    def test_unavailable_message_never_invents_amounts(self):
        message = format_volume_snapshot(None, reason="no verified live market")
        self.assertIn("PLAYER VOLUMES: UNAVAILABLE", message)
        self.assertNotIn("£0.00", message)


if __name__ == "__main__":
    unittest.main()
