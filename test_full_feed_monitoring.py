import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from skyfair247_alert import scan_once, _update_active_messages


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
                self.assertEqual(scan_once(), 2)
                self.assertEqual(send.call_count, 2)
                self.assertIn("Player One vs Player Two", send.call_args.args[0])
                self.assertIn("Tournament: ATP Test", send.call_args.args[0])
                state = json.loads(state_path.read_text(encoding="utf-8"))
                self.assertEqual(
                    set(state["deciding_set_alerted_event_ids"]),
                    {"event-qualifies", "event-progressed"},
                )


    def test_active_telegram_message_is_edited_after_two_minutes(self):
        live = self.match("event-active", "(1) 2 - 1 (1)")
        record = {"message_id": 777, "next_update_epoch": 1000}
        state = {"active_deciding_messages": {"event-active": record}}
        with patch("skyfair247_alert.telegram_edit") as edit:
            changed = _update_active_messages([live], state, None, now=1001)
        self.assertTrue(changed)
        edit.assert_called_once()
        self.assertEqual(edit.call_args.args[0], 777)
        self.assertIn("DECIDING SET LIVE", edit.call_args.args[1])
        self.assertEqual(record["next_update_epoch"], 1121)

    def test_active_message_stops_and_marks_same_message_finished(self):
        finished = self.match("event-finished", "(1) 0 - 0 (1)")
        finished.status = "finished"
        state = {"active_deciding_messages": {
            "event-finished": {"message_id": 778, "next_update_epoch": 999999}
        }}
        with patch("skyfair247_alert.telegram_edit") as edit:
            changed = _update_active_messages([finished], state, None, now=1000)
        self.assertTrue(changed)
        edit.assert_called_once()
        self.assertEqual(edit.call_args.args[0], 778)
        self.assertIn("MATCH FINISHED", edit.call_args.args[1])
        self.assertEqual(state["active_deciding_messages"], {})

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
                self.assertIn("Player A Volume (Player One): £125.50", message)
                self.assertIn("Player B Volume (Player Two): £98.25", message)
                self.assertIn("TOTAL MATCH VOLUME: £223.75", message)


if __name__ == "__main__":
    unittest.main()
