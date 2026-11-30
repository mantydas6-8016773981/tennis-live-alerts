import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tennisstats247_alerts import (
    fetch_watchlist_matches,
    is_alert_candidate,
    send_telegram_message,
    watchlist_row_matches,
)


class AlertSafetyTests(unittest.TestCase):
    def test_watchlist_fetch_includes_tournament_history_for_full_coverage(self):
        watchlist = [{"key": ("alice", "bob")}]
        with patch("tennisstats247_alerts.fetch_board", return_value=[]) as fetch:
            self.assertEqual(fetch_watchlist_matches(watchlist), [])
        fetch.assert_called_once_with(
            wanted_pairs={("alice", "bob")},
            include_tournament_history=False,
        )

    def make_match(self, **overrides):
        values = dict(
            event_key="/tournaments/men/event|12345",
            match_format="BO3",
            status="live",
            sets=(1, 1),
            set_scores=("6-4", "4-6", "0-0"),
            tournament_name="ITF Men",
            tournament_path="/tournaments/men/itf/",
        )
        values.update(overrides)
        return SimpleNamespace(**values)

    def test_verified_bo3_decider_with_stable_event_id_is_alertable(self):
        self.assertTrue(is_alert_candidate(self.make_match()))

    def test_missing_event_id_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(event_key="")))

    def test_unknown_format_with_live_third_set_is_alertable_when_safely_inferred(self):
        self.assertTrue(is_alert_candidate(self.make_match(match_format="unknown")))

    def test_missing_format_is_blocked(self):
        self.assertFalse(is_alert_candidate(self.make_match(match_format="")))

    def test_explicit_bo3_decider_remains_alertable(self):
        self.assertTrue(is_alert_candidate(self.make_match(match_format="BO3")))

    def test_explicit_bo5_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(match_format="BO5")))

    def test_not_live_match_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(status="finished")))

    def test_not_tied_after_two_sets_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(sets=(2, 0))))

    def test_telegram_delivery_requires_api_ok(self):
        session = Mock()
        response = session.post.return_value
        response.json.return_value = {"ok": True, "result": {"message_id": 77}}
        result = send_telegram_message("token", "chat", "test", session=session)
        self.assertTrue(result["ok"])
        session.post.assert_called_once_with(
            "https://api.telegram.org/bottoken/sendMessage",
            data={"chat_id": "chat", "text": "test"},
            timeout=20,
        )
        response.raise_for_status.assert_called_once()

    def test_telegram_api_negative_acknowledgement_fails(self):
        session = Mock()
        session.post.return_value.json.return_value = {"ok": False, "description": "bad request"}
        with self.assertRaises(RuntimeError):
            send_telegram_message("token", "chat", "test", session=session)

    def test_telegram_http_error_propagates(self):
        session = Mock()
        session.post.return_value.raise_for_status.side_effect = RuntimeError("HTTP failure")
        with self.assertRaisesRegex(RuntimeError, "HTTP failure"):
            send_telegram_message("token", "chat", "test", session=session)

    def test_resource_a_requires_tournament_when_master_has_one(self):
        row = {"p1": "Alice Player", "p2": "Bob Player", "tournament": "ITF M25 Antalya"}
        correct = self.make_match(
            player1="Alice Player", player2="Bob Player",
            tournament_name="ITF M25 Antalya",
        )
        wrong = self.make_match(
            player1="Alice Player", player2="Bob Player",
            tournament_name="ATP Challenger Temuco",
        )
        missing = self.make_match(
            player1="Alice Player", player2="Bob Player",
            tournament_name="",
        )
        self.assertTrue(watchlist_row_matches(row, correct))
        self.assertFalse(watchlist_row_matches(row, wrong))
        self.assertFalse(watchlist_row_matches(row, missing))

    def test_resource_a_legacy_pair_only_row_still_requires_unique_pair_elsewhere(self):
        row = {"p1": "Alice Player", "p2": "Bob Player", "tournament": ""}
        match = self.make_match(player1="Alice Player", player2="Bob Player")
        self.assertTrue(watchlist_row_matches(row, match))


if __name__ == "__main__":
    unittest.main()
