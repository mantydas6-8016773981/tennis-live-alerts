import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from skyfair247_alert import scan_once


class FullFeedMonitoringTests(unittest.TestCase):
    def match(self, event_key, score, sets=(1, 1)):
        return SimpleNamespace(
            player1="Player One",
            player2="Player Two",
            tournament_name="ATP Test",
            event_key=event_key,
            source_event_id=event_key,
            status="live",
            sets=sets,
            set_scores=(),
            raw_score=score,
            raw_payload={},
        )

    def test_scan_alerts_qualifying_feed_event_without_any_watchlist(self):
        qualifying = self.match("event-qualifies", "(1) 0 - 0 (1)")
        progressed = self.match("event-progressed", "(1) 2 - 0 (1)")
        with tempfile.TemporaryDirectory() as folder:
            state_path = Path(folder) / "alerted_events.json"
            with (
                patch("skyfair247_alert.STATE_PATH", state_path),
                patch("skyfair247_alert.fetch_live_board", return_value=[qualifying, progressed]),
                patch("skyfair247_alert.diagnose_live_feed"),
                patch("skyfair247_alert.telegram_send") as send,
            ):
                self.assertEqual(scan_once(), 1)
                self.assertEqual(send.call_count, 1)
                self.assertIn("Player One vs Player Two", send.call_args.args[0])
                self.assertIn("Tournament: ATP Test", send.call_args.args[0])
                state = json.loads(state_path.read_text(encoding="utf-8"))
                self.assertEqual(
                    set(state["deciding_set_alerted_event_ids"]),
                    {"event-qualifies"},
                )
                self.assertNotIn("event-progressed", state["deciding_set_alerted_event_ids"])

    def test_same_feed_event_is_not_sent_twice(self):
        qualifying = self.match("event-once-only", "(1) 0 - 0 (1)")
        with tempfile.TemporaryDirectory() as folder:
            state_path = Path(folder) / "alerted_events.json"
            with (
                patch("skyfair247_alert.STATE_PATH", state_path),
                patch("skyfair247_alert.fetch_live_board", return_value=[qualifying]),
                patch("skyfair247_alert.diagnose_live_feed"),
                patch("skyfair247_alert.telegram_send") as send,
            ):
                self.assertEqual(scan_once(), 1)
                self.assertEqual(scan_once(), 0)
                send.assert_called_once()

    def test_deciding_set_alert_includes_both_betfair_runner_volumes(self):
        qualifying = self.match("event-with-volume", "(1) 0 - 0 (1)")

        class VolumeStub:
            last_error = ""

            def snapshot_for_match(self, player_a, player_b, tournament):
                return {
                    "player_a": player_a,
                    "player_b": player_b,
                    "volume_a": 125.5,
                    "volume_b": 98.25,
                    "total_market_volume": 223.75,
                    "captured_at": "2026-12-07T12:00:00+00:00",
                }

        with tempfile.TemporaryDirectory() as folder:
            state_path = Path(folder) / "alerted_events.json"
            with (
                patch("skyfair247_alert.STATE_PATH", state_path),
                patch("skyfair247_alert.fetch_live_board", return_value=[qualifying]),
                patch("skyfair247_alert.diagnose_live_feed"),
                patch("skyfair247_alert.telegram_send") as send,
            ):
                scan_once(volume_monitor=VolumeStub())
                message = send.call_args.args[0]
                self.assertIn("Player One Volume: £125.50", message)
                self.assertIn("Player Two Volume: £98.25", message)
                self.assertIn("TOTAL MARKET VOLUME (A + B): £223.75", message)


    def test_existing_alert_is_edited_with_latest_volume_after_two_minutes(self):
        active = self.match("event-live-update", "(1) 3 - 2 (1)")
        state = {
            "schema_version": 3,
            "sent_event_ids": [],
            "final_alerted_event_ids": [],
            "deciding_set_alerted_event_ids": ["event-live-update"],
            "active_alerts": {
                "event-live-update": {
                    "message_id": 777,
                    "last_update_epoch": 1,
                    "finished": False,
                }
            },
        }

        class VolumeStub:
            last_error = ""

            def snapshot_for_match(self, player_a, player_b, tournament):
                return {
                    "player_a": player_a,
                    "player_b": player_b,
                    "volume_a": 150.0,
                    "volume_b": 110.0,
                    "total_market_volume": 260.0,
                    "captured_at": "2026-12-08T12:00:00+00:00",
                }

        with tempfile.TemporaryDirectory() as folder:
            state_path = Path(folder) / "alerted_events.json"
            state_path.write_text(json.dumps(state), encoding="utf-8")
            with (
                patch("skyfair247_alert.STATE_PATH", state_path),
                patch("skyfair247_alert.fetch_live_board", return_value=[active]),
                patch("skyfair247_alert.diagnose_live_feed"),
                patch("skyfair247_alert.telegram_edit", return_value=True) as edit,
            ):
                scan_once(volume_monitor=VolumeStub())
                edit.assert_called_once()
                self.assertEqual(edit.call_args.args[0], 777)
                self.assertIn("TOTAL MARKET VOLUME (A + B): £260.00", edit.call_args.args[1])
                saved = json.loads(state_path.read_text(encoding="utf-8"))
                self.assertGreater(saved["active_alerts"]["event-live-update"]["last_update_epoch"], 1)

    def test_finished_match_gets_final_edit_even_before_two_minutes(self):
        finished = self.match("event-finished-update", "(2) 0 - 0 (1)", sets=(2, 1))
        finished.status = "finished"
        state = {
            "schema_version": 3,
            "sent_event_ids": [],
            "final_alerted_event_ids": [],
            "deciding_set_alerted_event_ids": ["event-finished-update"],
            "active_alerts": {
                "event-finished-update": {
                    "message_id": 778,
                    "last_update_epoch": 9999999999,
                    "finished": False,
                }
            },
        }
        with tempfile.TemporaryDirectory() as folder:
            state_path = Path(folder) / "alerted_events.json"
            state_path.write_text(json.dumps(state), encoding="utf-8")
            with (
                patch("skyfair247_alert.STATE_PATH", state_path),
                patch("skyfair247_alert.fetch_live_board", return_value=[finished]),
                patch("skyfair247_alert.diagnose_live_feed"),
                patch("skyfair247_alert.telegram_edit", return_value=True) as edit,
            ):
                scan_once()
                edit.assert_called_once()
                self.assertIn("DECIDING SET COMPLETED", edit.call_args.args[1])
                saved = json.loads(state_path.read_text(encoding="utf-8"))
                self.assertTrue(saved["active_alerts"]["event-finished-update"]["finished"])


if __name__ == "__main__":
    unittest.main()
