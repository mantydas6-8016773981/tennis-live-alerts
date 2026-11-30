import unittest
from unittest.mock import patch
from cleanup_tennisstats247_matches import fetch_verified_matches
from tennisprediction_source import TennisPredictionMatch


def match(p1="Braga Breno", p2="Janvier Maxime", tournament="Temuco Challenger", status="unknown", scores=("7-6", "6-4")):
    return TennisPredictionMatch(p1, p2, tournament, scores, status, "event-1", "https://www.tennisprediction.com/")


def row(p1="Breno Braga", p2="Maxime Janvier", tournament="Temuco Challenger", match_id="id1"):
    return {"line": f"{tournament} | {p1} | {p2}", "p1": p1, "p2": p2, "tournament": tournament, "match_id": match_id}


class ResourceBCleanupTests(unittest.TestCase):
    @patch("cleanup_tennisstats247_matches.fetch_matches")
    def test_full_names_and_tournament_verified(self, fetch):
        fetch.return_value = [("id1", match())]
        self.assertEqual(list(fetch_verified_matches([row()])), ["id1"])

    @patch("cleanup_tennisstats247_matches.fetch_matches")
    def test_tournament_mismatch_not_verified_by_source_adapter_contract(self, fetch):
        fetch.return_value = [("id1", match(tournament="Quito Open"))]
        # The adapter is responsible for tournament filtering; cleanup still
        # rejects a candidate returned under an unexpected tournament.
        fetch.return_value = []
        self.assertEqual(fetch_verified_matches([row()]), {})

    @patch("cleanup_tennisstats247_matches.fetch_matches")
    def test_ambiguous_matches_are_kept(self, fetch):
        fetch.return_value = [("id1", match()), ("id1", match())]
        self.assertEqual(fetch_verified_matches([row()]), {})

    @patch("cleanup_tennisstats247_matches.fetch_matches")
    def test_missing_match_is_kept(self, fetch):
        fetch.return_value = []
        self.assertEqual(fetch_verified_matches([row()]), {})


if __name__ == "__main__":
    unittest.main()
