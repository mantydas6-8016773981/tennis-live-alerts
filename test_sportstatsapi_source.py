import unittest

from sportstatsapi_source import is_deciding_set_started, parse_live_matches


class SportStatsAPITests(unittest.TestCase):
    def payload(self, sets=(1, 1), third="0-0", tour="challenger", status="live"):
        return {
            "success": True,
            "data": [{
                "match_id": 123,
                "category_name": "Bogota Challenger - Singles",
                "tour": tour,
                "status_code": status,
                "competitor1": {"name": "Player One", "sets_won": sets[0]},
                "competitor2": {"name": "Player Two", "sets_won": sets[1]},
                "set_scores": {
                    "s1": {"score": "6-4"},
                    "s2": {"score": "4-6"},
                    "s3": {"score": third},
                },
            }],
        }

    def test_live_bo3_third_set_zero_zero_is_alertable(self):
        match = parse_live_matches(self.payload())[0]
        self.assertEqual(match.set_scores, ("6-4", "4-6", "0-0"))
        self.assertTrue(is_deciding_set_started(match))

    def test_not_tied_after_two_sets_is_not_alertable(self):
        match = parse_live_matches(self.payload(sets=(2, 0)))[0]
        self.assertFalse(is_deciding_set_started(match))

    def test_bo5_mens_grand_slam_is_not_alertable(self):
        payload = self.payload(tour="atp")
        payload["data"][0]["category_name"] = "Wimbledon Men Singles"
        match = parse_live_matches(payload)[0]
        self.assertEqual(match.match_format, "BO5")
        self.assertFalse(is_deciding_set_started(match))

    def test_finished_match_is_not_in_live_results(self):
        self.assertEqual(parse_live_matches(self.payload(status="final")), [])

    def test_missing_event_id_is_ignored(self):
        payload = self.payload()
        payload["data"][0]["match_id"] = None
        payload["data"][0]["id"] = None
        self.assertEqual(parse_live_matches(payload), [])

    def test_invalid_payload_fails_closed(self):
        with self.assertRaises(RuntimeError):
            parse_live_matches({"success": False, "data": []})


if __name__ == "__main__":
    unittest.main()
