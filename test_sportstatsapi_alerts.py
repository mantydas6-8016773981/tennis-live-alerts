import unittest
from types import SimpleNamespace

from sportstatsapi_alerts import assign_board_matches, alert_skip_reason, is_alert_candidate, watchlist_row_matches


class SkyFairAlertMatchingTests(unittest.TestCase):
    def make_match(self, **updates):
        values = dict(
            player1="Player One",
            player2="Player Two",
            tournament_name="",
            match_format="BO3",
            event_key="skyfair:123",
            status="live",
            sets=(1, 1),
            set_scores=("1-1", "0-0"),
        )
        values.update(updates)
        return SimpleNamespace(**values)

    def test_live_deciding_set_at_zero_zero_is_alertable(self):
        self.assertTrue(is_alert_candidate(self.make_match(), "Bogota Challenger"))

    def test_skip_reason_identifies_already_sent_alert(self):
        match = self.make_match()
        self.assertEqual(alert_skip_reason(match, "Bogota Challenger", "row-id", {"row-id"}), "already_alerted")

    def test_skip_reason_identifies_non_deciding_match(self):
        match = self.make_match(sets=(0, 1))
        self.assertEqual(alert_skip_reason(match, "Bogota Challenger", "row-id", set()), "not_deciding_set")

    def test_skip_reason_allows_new_deciding_set_alert(self):
        match = self.make_match()
        self.assertEqual(alert_skip_reason(match, "Bogota Challenger", "row-id", set()), "")

    def test_grand_slam_tournament_is_blocked_conservatively(self):
        self.assertFalse(is_alert_candidate(self.make_match(), "Wimbledon Men"))

    def test_unknown_format_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(match_format="unknown")))

    def test_not_live_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(status="finished")))

    def test_not_one_set_each_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(sets=(2, 0))))

    def test_missing_current_set_score_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(set_scores=("1-1",))))

    def test_shortened_source_names_match_master_names(self):
        row = {"p1": "Alvaro Guillen Meza", "p2": "Stefan Horia Haita", "tournament": "Bogota Challenger"}
        self.assertTrue(watchlist_row_matches(row, self.make_match(
            player1="Guillen Meza", player2="S Haita"
        )))
        self.assertFalse(watchlist_row_matches(row, self.make_match(
            player1="Guillen Meza", player2="S Jarry"
        )))

    def test_provider_has_no_tournament_label_master_tournament_is_retained(self):
        row = {"p1": "Player One", "p2": "Player Two", "tournament": "Bogota Challenger", "match_id": "id1"}
        # SkyFair's live row omits tournament; the master list remains the tournament authority.
        self.assertTrue(watchlist_row_matches(row, self.make_match(tournament_name="")))

    def test_same_pair_in_two_master_tournaments_is_ambiguous(self):
        first = {"p1": "Player One", "p2": "Player Two", "tournament": "Event A", "match_id": "id1"}
        second = {"p1": "Player One", "p2": "Player Two", "tournament": "Event B", "match_id": "id2"}
        assigned, ambiguous = assign_board_matches([first, second], [self.make_match()])
        self.assertEqual(assigned, {})
        self.assertEqual(ambiguous, {"id1", "id2"})


if __name__ == "__main__":
    unittest.main()
