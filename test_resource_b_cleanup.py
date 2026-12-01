import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests
from cleanup_completed_matches import fetch_verified_matches
from skyfair_source import fetch_recent_results


class FakeResult:
    def __init__(self, p1="Breno Braga", p2="Maxime Janvier", winner="Breno Braga", date="2026/11/30 10:00"):
        self.player1 = p1
        self.player2 = p2
        self.winner = winner
        self.result_date = date
        self.status = "finished"
        self.event_key = "skyfair-result:1"


def row(p1="Breno Braga", p2="Maxime Janvier", tournament="Temuco Challenger", match_id="id1"):
    return {"line": f"{tournament} | {p1} | {p2}", "p1": p1, "p2": p2, "tournament": tournament, "match_id": match_id}


class ResourceBCleanupTests(unittest.TestCase):
    @patch("cleanup_completed_matches.fetch_recent_results")
    def test_explicit_winner_and_unique_player_pair_verified(self, fetch):
        fetch.return_value = [FakeResult()]
        self.assertEqual(list(fetch_verified_matches([row()])), ["id1"])

    @patch("cleanup_completed_matches.fetch_recent_results")
    def test_winner_not_in_player_pair_rejected(self, fetch):
        fetch.return_value = [FakeResult(winner="Other Player")]
        self.assertEqual(fetch_verified_matches([row()]), {})

    @patch("cleanup_completed_matches.fetch_recent_results")
    def test_duplicate_result_rows_are_ambiguous(self, fetch):
        fetch.return_value = [FakeResult(), FakeResult(date="2026/11/29 10:00")]
        self.assertEqual(fetch_verified_matches([row()]), {})

    @patch("cleanup_completed_matches.fetch_recent_results", return_value=[])
    def test_missing_result_is_retained(self, fetch):
        self.assertEqual(fetch_verified_matches([row()]), {})

    @patch("cleanup_completed_matches.fetch_recent_results", side_effect=RuntimeError("SkyFair HTTP 503"))
    def test_skyfair_outage_fails_closed_and_aborts_cleanup(self, fetch):
        with self.assertRaisesRegex(RuntimeError, "Resource B aborted"):
            fetch_verified_matches([row()])

    @patch("cleanup_completed_matches.fetch_recent_results")
    def test_reversed_player_order_verified(self, fetch):
        fetch.return_value = [FakeResult("Maxime Janvier", "Breno Braga", "Breno Braga")]
        self.assertEqual(list(fetch_verified_matches([row()])), ["id1"])

    @patch("cleanup_completed_matches.fetch_recent_results")
    def test_abbreviated_result_names_verified_when_pair_is_unique(self, fetch):
        fetch.return_value = [FakeResult("B Braga", "M Janvier", "B Braga")]
        self.assertEqual(list(fetch_verified_matches([row()])), ["id1"])

    @patch("cleanup_completed_matches.fetch_recent_results")
    def test_short_surname_only_result_is_ambiguous_when_not_unique(self, fetch):
        fetch.return_value = [FakeResult("Braga", "Janvier", "Braga")]
        rows = [
            row(match_id="id1"),
            row(p1="Andre Braga", p2="Maxime Janvier", tournament="Other Event", match_id="id2"),
        ]
        self.assertEqual(fetch_verified_matches(rows), {})

    @patch("cleanup_completed_matches.fetch_recent_results")
    def test_same_pair_in_two_tournaments_is_ambiguous(self, fetch):
        fetch.return_value = [FakeResult()]
        rows = [row(match_id="id1"), row(tournament="Other Event", match_id="id2")]
        self.assertEqual(fetch_verified_matches(rows), {})

    def test_results_fetch_retries_transient_http_failure(self):
        class Response:
            def __init__(self, status, html):
                self.status_code, self.text = status, html
            def raise_for_status(self):
                if self.status_code >= 400:
                    raise requests.HTTPError(str(self.status_code))
        html = "<html><title>Result Board</title><body></body></html>"
        session = SimpleNamespace(get=unittest.mock.Mock(side_effect=[
            Response(503, ""), Response(200, html), Response(200, html)
        ]))
        sleeps = []
        self.assertEqual(fetch_recent_results(session=session, sleep=sleeps.append), [])
        self.assertEqual(session.get.call_count, 3)
        self.assertEqual(sleeps, [1])


if __name__ == "__main__":
    unittest.main()
