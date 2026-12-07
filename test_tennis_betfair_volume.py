import time
import unittest

from tennis_betfair_volume import BetfairTennisVolumeMonitor, format_volume_snapshot


def runner(name, runner_id, matched, market="1.123"):
    return {
        "marketId": market, "marketType": "MATCH_ODDS", "runner": name,
        "runnerId": runner_id, "handicap": 0, "matched": matched,
    }


class TennisBetfairVolumeTests(unittest.TestCase):
    def make_monitor(self):
        monitor = BetfairTennisVolumeMonitor("test-key")
        monitor._authenticated = True
        monitor.apply_snapshot({
            "feed": "live",
            "seq": 1,
            "liveMap": {
                "tennis-event": {
                    "team1": "Player One", "team2": "Player Two",
                    "sport": "tennis", "tournament": "ATP Test",
                    "markets": [
                        runner("Player One", 1, 125.50),
                        runner("Player Two", 2, 98.25),
                    ],
                }
            },
        })
        monitor._book["live:tennis-event"]["statuses"]["1.123"] = "OPEN"
        monitor._last_frame = time.monotonic()
        return monitor

    def test_uses_each_runner_matched_amount_and_sum_as_market_total(self):
        monitor = self.make_monitor()
        result = monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertIsNotNone(result)
        self.assertEqual(result["volume_a"], 125.50)
        self.assertEqual(result["volume_b"], 98.25)
        self.assertEqual(result["total_market_volume"], 223.75)

    def test_new_snapshot_sequence_replaces_old_feed_events(self):
        monitor = self.make_monitor()
        monitor.apply_snapshot({
            "feed": "live",
            "seq": 2,
            "liveMap": {
                "different-event": {
                    "team1": "Other One", "team2": "Other Two",
                    "sport": "tennis", "tournament": "ATP Other",
                    "markets": [
                        runner("Other One", 3, 20.0),
                        runner("Other Two", 4, 30.0),
                    ],
                }
            },
        })
        self.assertNotIn("live:tennis-event", monitor._book)
        self.assertIn("live:different-event", monitor._book)


    def test_rejects_other_sports(self):
        monitor = self.make_monitor()
        monitor._book["live:tennis-event"]["head"]["sport"] = "cricket"
        self.assertIsNone(monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    def test_rejects_non_open_market(self):
        monitor = self.make_monitor()
        monitor._book["live:tennis-event"]["statuses"]["1.123"] = "SUSPENDED"
        self.assertIsNone(monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    def test_rejects_missing_runner_volume(self):
        monitor = self.make_monitor()
        monitor._book["live:tennis-event"]["rows"][("1.123", "2", "0")]["matched"] = None
        self.assertIsNone(monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    def test_rejects_stale_stream(self):
        monitor = self.make_monitor()
        monitor._last_frame = time.monotonic() - 60
        self.assertIsNone(monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    def test_alert_section_displays_both_runners_and_sum(self):
        snapshot = {
            "player_a": "Player One", "player_b": "Player Two",
            "volume_a": 125.5, "volume_b": 98.25,
            "total_market_volume": 223.75,
            "captured_at": "2026-12-07T12:00:00+00:00",
        }
        text = format_volume_snapshot(snapshot)
        self.assertIn("Player One Matched: £125.50", text)
        self.assertIn("Player Two Matched: £98.25", text)
        self.assertIn("TOTAL MARKET VOLUME (A + B): £223.75", text)


if __name__ == "__main__":
    unittest.main()
