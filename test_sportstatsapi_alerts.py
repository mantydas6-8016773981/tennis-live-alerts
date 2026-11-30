import unittest
from types import SimpleNamespace
from sportstatsapi_alerts import is_alert_candidate, watchlist_row_matches


class SportStatsAPIAlertTests(unittest.TestCase):
    def make_match(self, **updates):
        values = dict(
            player1="Player One",
            player2="Player Two",
            tournament_name="Bogota Challenger",
            match_format="BO3",
            event_key="sportstatsapi:123",
            status="live",
            sets=(1, 1),
            set_scores=("6-4", "4-6", "0-0"),
        )
        values.update(updates)
        return SimpleNamespace(**values)

    def test_live_third_set_at_zero_zero_is_alertable(self):
        self.assertTrue(is_alert_candidate(self.make_match()))

    def test_bo5_is_never_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(match_format="BO5")))

    def test_unknown_format_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(match_format="unknown")))

    def test_not_live_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(status="finished")))

    def test_not_one_set_each_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(sets=(2, 0))))

    def test_missing_third_set_score_is_not_alertable(self):
        self.assertFalse(is_alert_candidate(self.make_match(set_scores=("6-4", "4-6"))))

    def test_tournament_and_players_must_match(self):
        row = {"p1": "Player One", "p2": "Player Two", "tournament": "Bogota Challenger"}
        self.assertTrue(watchlist_row_matches(row, self.make_match()))
        self.assertFalse(watchlist_row_matches(row, self.make_match(tournament_name="Quito Open")))


if __name__ == "__main__":
    unittest.main()
