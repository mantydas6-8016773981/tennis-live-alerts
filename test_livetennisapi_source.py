import unittest
from livetennisapi_source import parse_matches, is_deciding_set_started


class LiveTennisAPITests(unittest.TestCase):
    def payload(self, sets=(1, 1), games=([6, 4, 0], [4, 6, 0]), fmt="BO3", status="live"):
        return {"data": [{
            "id": 456,
            "tournament": "Bogota Challenger",
            "tour": "challenger",
            "format": fmt,
            "status": status,
            "players": {"p1": {"name": "Player One"}, "p2": {"name": "Player Two"}},
            "score": {"sets": list(sets), "games": [list(games[0]), list(games[1])]},
        }]}

    def test_bo3_tied_after_two_sets_with_third_set_visible(self):
        match = parse_matches(self.payload())[0]
        self.assertEqual(match.set_scores, ("6-4", "4-6", "0-0"))
        self.assertTrue(is_deciding_set_started(match))

    def test_bo5_is_not_alertable(self):
        match = parse_matches(self.payload(fmt="BO5"))[0]
        self.assertFalse(is_deciding_set_started(match))

    def test_missing_third_set_is_not_alertable(self):
        match = parse_matches(self.payload(games=([6, 4], [4, 6])))[0]
        self.assertFalse(is_deciding_set_started(match))

    def test_not_live_is_not_alertable(self):
        match = parse_matches(self.payload(status="completed"))[0]
        self.assertFalse(is_deciding_set_started(match))

    def test_missing_identity_is_skipped(self):
        payload = self.payload()
        payload["data"][0]["players"]["p2"]["name"] = ""
        self.assertEqual(parse_matches(payload), [])


if __name__ == "__main__":
    unittest.main()
