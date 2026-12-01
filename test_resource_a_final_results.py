import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import skyfair247_alert as alert


class ResourceAFinalResultTests(unittest.TestCase):
    def _run_terminal_row(self, raw_score):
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
            "score": raw_score,
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "final_results.json"
            with (
                patch.object(alert, "FINAL_RESULTS_PATH", output),
                patch.object(alert, "load_resource_matches", return_value=watchlist),
                patch.object(alert, "load_state", return_value={"schema_version": 1, "sent_event_ids": []}),
                patch.object(alert, "load_final_results", return_value={"schema_version": 1, "provider": "skyfair247", "results": []}),
                patch.object(alert, "fetch_live_rows", return_value=[row]),
            ):
                alert.scan_once(dry_run=False)
            return json.loads(output.read_text(encoding="utf-8"))["results"][0]

    def test_resource_a_publishes_each_terminal_set_score_and_correct_winner(self):
        cases = {
            "(2) 6 - 4 (0)": ("2-0", "Player One"),
            "(0) 4 - 6 (2)": ("0-2", "Player Two"),
            "(2) 3 - 4 (1)": ("2-1", "Player One"),
            "(1) 4 - 6 (2)": ("1-2", "Player Two"),
        }
        for raw_score, expected in cases.items():
            with self.subTest(raw_score=raw_score):
                record = self._run_terminal_row(raw_score)
                self.assertEqual((record["set_score"], record["winner"]), expected)

    def test_one_set_each_does_not_publish_a_final_result(self):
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
                patch.object(alert, "load_resource_matches", return_value=watchlist),
                patch.object(alert, "load_state", return_value={"schema_version": 1, "sent_event_ids": []}),
                patch.object(alert, "load_final_results", return_value={"schema_version": 1, "provider": "skyfair247", "results": []}),
                patch.object(alert, "fetch_live_rows", return_value=[row]),
            ):
                alert.scan_once(dry_run=False)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
