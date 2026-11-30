import unittest
from sportstatsapi_source import (
    is_confirmed_finished,
    is_deciding_set_started,
    parse_matches,
)


class SportStatsAPITests(unittest.TestCase):
    def payload(self, sets=(1, 1), third="0-0", tour="challenger", status="live", winners=(False, False)):
        return {
            "success": True,
            "data": [{
                "match_id": 123,
                "category_name": "Bogota Challenger - Singles",
                "tour": tour,
                "status_code": status,
                "competitor1": {"name": "Player One", "sets_won": sets[0], "winner": winners[0]},
                "competitor2": {"name": "Player Two", "sets_won": sets[1], "winner": winners[1]},
                "set_scores": {
                    "s1": {"score": "6-4"},
                    "s2": {"score": "4-6"},
                    "s3": {"score": third},
                },
            }],
        }

    def test_live_bo3_third_set_zero_zero_is_alertable(self):
        match = parse_matches(self.payload())[0]
        self.assertEqual(match.set_scores, ("6-4", "4-6", "0-0"))
        self.assertTrue(is_deciding_set_started(match))

    def test_not_tied_after_two_sets_is_not_alertable(self):
        match = parse_matches(self.payload(sets=(2, 0)))[0]
        self.assertFalse(is_deciding_set_started(match))

    def test_bo5_mens_grand_slam_is_not_alertable(self):
        payload = self.payload(tour="atp")
        payload["data"][0]["category_name"] = "Wimbledon Men Singles"
        match = parse_matches(payload)[0]
        self.assertEqual(match.match_format, "BO5")
        self.assertFalse(is_deciding_set_started(match))

    def test_finished_bo3_requires_one_winner_and_complete_score(self):
        match = parse_matches(self.payload(
            sets=(2, 0), status="finished", winners=(True, False), third="",
        ))[0]
        self.assertTrue(is_confirmed_finished(match))

    def test_finished_match_without_winner_is_not_confirmed(self):
        match = parse_matches(self.payload(
            sets=(2, 0), status="finished", winners=(False, False), third="",
        ))[0]
        self.assertFalse(is_confirmed_finished(match))

    def test_live_match_is_not_finished(self):
        match = parse_matches(self.payload(
            sets=(2, 0), status="live", winners=(True, False), third="",
        ))[0]
        self.assertFalse(is_confirmed_finished(match))

    def test_missing_event_id_is_ignored(self):
        payload = self.payload()
        payload["data"][0]["match_id"] = None
        payload["data"][0]["id"] = None
        self.assertEqual(parse_matches(payload), [])

    def test_invalid_payload_fails_closed(self):
        with self.assertRaises(RuntimeError):
            parse_matches({"success": False, "data": []})


if __name__ == "__main__":
    unittest.main()
