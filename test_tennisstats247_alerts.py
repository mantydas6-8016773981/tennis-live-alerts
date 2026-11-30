import unittest
from types import SimpleNamespace
from tennisstats247_alerts import is_alert_candidate


class AlertSafetyTests(unittest.TestCase):
    def test_verified_bo3_decider_with_stable_event_id_is_alertable(self):
        match = SimpleNamespace(
            event_key="/tournaments/men/event|12345",
            match_format="BO3", status="live", sets=(1, 1),
            set_scores=("6-4", "4-6", "0-0"),
        )
        self.assertTrue(is_alert_candidate(match))

    def test_missing_event_id_is_not_alertable(self):
        match = SimpleNamespace(
            event_key="", match_format="BO3", status="live", sets=(1, 1),
            set_scores=("6-4", "4-6", "0-0"),
        )
        self.assertFalse(is_alert_candidate(match))

    def test_unknown_format_with_live_third_set_is_alertable(self):
        match = SimpleNamespace(
            event_key="/tournaments/men/event|12345",
            tournament_name="ITF Men",
            tournament_path="/tournaments/men/itf/",
            match_format="unknown", status="live", sets=(1, 1),
            set_scores=("6-4", "4-6", "0-0"),
        )
        self.assertTrue(is_alert_candidate(match))

    def test_explicit_bo5_is_not_alertable(self):
        match = SimpleNamespace(
            event_key="/tournaments/men/event|12345",
            tournament_name="Men's Singles",
            tournament_path="/tournaments/men/event/",
            match_format="BO5", status="live", sets=(1, 1),
            set_scores=("6-4", "4-6", "0-0"),
        )
        self.assertFalse(is_alert_candidate(match))


if __name__ == "__main__":
    unittest.main()
