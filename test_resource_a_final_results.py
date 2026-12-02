import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import skyfair247_alert as alert


class ResourceAFinalResultTests(unittest.TestCase):
    def test_multi_signal_live_detection(self):
        cases = [
            ({"isInPlay": True}, True),
            ({"status": "IN_PLAY"}, True),
            ({"score": "(1) 3 - 2 (0)"}, True),
            ({"hasInPlayBookMakerMarkets": True, "timeElapsed": 45}, True),
            ({"hasInPlayFancyBetMarkets": "true", "timeElapsed": "12"}, True),
            ({"isInPlay": False, "score": "", "runner1BackRate1": 2.1}, False),
            ({"isInPlay": False, "score": "(2) 6 - 4 (0)"}, False),
            ({"hasInPlayBookMakerMarkets": True, "timeElapsed": 0}, False),
            ({"marketStatus": "OPEN"}, False),
        ]
        for row, expected in cases:
            with self.subTest(row=row):
                self.assertEqual(alert.is_live(row), expected)

    def _run_terminal_row(self, raw_score, is_in_play=True):
        watchlist = [{
            "match_id": "match-1",
            "player1": "Player One",
            "player2": "Player Two",
            "tournament_name": "ATP Challenger Temuco — Chile",
        }]
        row = {
            "sportId": "2",
            "isInPlay": is_in_play,
            "eventId": "event-1",
            "runnerName1": "Player One",
            "runnerName2": "Player Two",
            "CompetionName": "ATP Challenger Temuco — Chile",
            "score": raw_score,
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "final_results.json"
            state_path = Path(directory) / "alerted_events.json"
            sent = []
            with (
                patch.object(alert, "FINAL_RESULTS_PATH", output),
                patch.object(alert, "STATE_PATH", state_path),
                patch.object(alert, "load_resource_matches", return_value=watchlist),
                patch.object(alert, "fetch_live_rows", return_value=[row]),
                patch.object(alert, "telegram_send", side_effect=lambda message: sent.append(message) or True),
            ):
                alert.scan_once(dry_run=False)
            result = json.loads(output.read_text(encoding="utf-8"))["results"][0]
            state = json.loads(state_path.read_text(encoding="utf-8"))
            return result, sent, state

    def test_feed_short_player_name_and_tournament_alias_match_watchlist(self):
        watchlist = [{
            "match_id": "match-temuco",
            "player1": "Ryan Dickerson",
            "player2": "Paulo Andre Saraiva Dos Santos",
            "tournament_name": "Temuco Challenger",
        }]
        row = {
            "sportId": "2",
            "runnerName1": "Ryan Dickerson",
            "runnerName2": "Paulo Andre Saraiva Dos",
            "CompetionName": "Temuco Challenger 2026",
            "score": "",
            "isInPlay": False,
        }
        self.assertEqual(
            alert.find_watchlist_match(row, watchlist)["match_id"],
            "match-temuco",
        )

    def test_shortened_feed_winner_is_alerted_with_full_watchlist_name(self):
        watchlist = [{
            "match_id": "match-temuco",
            "player1": "Ryan Dickerson",
            "player2": "Paulo Andre Saraiva Dos Santos",
            "tournament_name": "Temuco Challenger",
        }]
        row = {
            "sportId": "2",
            "isInPlay": False,
            "eventId": "event-temuco",
            "runnerName1": "Ryan Dickerson",
            "runnerName2": "Paulo Andre Saraiva Dos",
            "CompetionName": "Temuco Challenger 2026",
            "score": "(0) 4 - 6 (2)",
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "final_results.json"
            sent = []
            with (
                patch.object(alert, "FINAL_RESULTS_PATH", output),
                patch.object(alert, "STATE_PATH", Path(directory) / "alerted_events.json"),
                patch.object(alert, "load_resource_matches", return_value=watchlist),
                patch.object(alert, "fetch_live_rows", return_value=[row]),
                patch.object(alert, "telegram_send", side_effect=lambda message: sent.append(message) or True),
            ):
                alert.scan_once(dry_run=False)
            result = json.loads(output.read_text(encoding="utf-8"))["results"][0]
            self.assertEqual(result["winner"], "Paulo Andre Saraiva Dos Santos")
            self.assertIn("Winner: Paulo Andre Saraiva Dos Santos", sent[0])

    def test_all_four_terminal_scores_send_the_correct_winner_alert(self):
        cases = {
            "(2) 6 - 4 (0)": ("2-0", "Player One"),
            "(0) 4 - 6 (2)": ("0-2", "Player Two"),
            "(2) 3 - 4 (1)": ("2-1", "Player One"),
            "(1) 4 - 6 (2)": ("1-2", "Player Two"),
        }
        for raw_score, expected in cases.items():
            with self.subTest(raw_score=raw_score):
                result, sent, state = self._run_terminal_row(raw_score)
                self.assertEqual((result["set_score"], result["winner"]), expected)
                self.assertEqual(len(sent), 1)
                self.assertIn(f"Final sets: {expected[0]}", sent[0])
                self.assertIn(f"Winner: {expected[1]}", sent[0])
                self.assertTrue(sent[0].rstrip().endswith("Tournament: ATP Challenger Temuco — Chile"))
                self.assertEqual(state["final_alerted_event_ids"], ["event-1"])

    def test_completed_non_live_feed_row_still_sends_final_winner_alert(self):
        result, sent, _state = self._run_terminal_row("(1) 4 - 6 (2)", is_in_play=False)
        self.assertEqual(result["winner"], "Player Two")
        self.assertEqual(len(sent), 1)

    def test_one_set_each_does_not_publish_or_alert_a_final_result(self):
        watchlist = [{
            "match_id": "match-1",
            "player1": "Player One",
            "player2": "Player Two",
            "tournament_name": "ATP Challenger Temuco — Chile",
        }]
        row = {
            "sportId": "2",
            "isInPlay": True,
            "eventId": "event-1",
            "runnerName1": "Player One",
            "runnerName2": "Player Two",
            "CompetionName": "ATP Challenger Temuco — Chile",
            "score": "(1) 5 - 4 (1)",
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "final_results.json"
            with (
                patch.object(alert, "FINAL_RESULTS_PATH", output),
                patch.object(alert, "STATE_PATH", Path(directory) / "alerted_events.json"),
                patch.object(alert, "load_resource_matches", return_value=watchlist),
                patch.object(alert, "fetch_live_rows", return_value=[row]),
                patch.object(alert, "telegram_send") as send,
            ):
                alert.scan_once(dry_run=False)
            self.assertFalse(output.exists())
            send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
