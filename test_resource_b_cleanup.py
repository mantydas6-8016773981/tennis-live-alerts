import unittest
from unittest.mock import patch
from cleanup_tennisstats247_matches import fetch_verified_matches
from tennisprediction_source import TennisPredictionMatch


def match(p1="Braga Breno", p2="Janvier Maxime", tournament="Temuco Challenger", status="unknown", scores=("7-6", "6-4")):
    return TennisPredictionMatch(p1, p2, tournament, scores, status, "event-1", "https://www.tennisprediction.com/")


def row(p1="Breno Braga", p2="Maxime Janvier", tournament="Temuco Challenger", match_id="id1"):
    return {"line": f"{tournament} | {p1} | {p2}", "p1": p1, "p2": p2, "tournament": tournament, "match_id": match_id}


class ResourceBCleanupTests(unittest.TestCase):
    @patch("cleanup_tennisstats247_matches.fetch_tennisexplorer_matches", return_value=[])
    @patch("cleanup_tennisstats247_matches.fetch_matches")
    def test_full_names_and_tournament_verified(self, fetch, fallback):
        fetch.return_value = [("id1", match())]
        verified, providers = fetch_verified_matches([row()])
        self.assertEqual(list(verified), ["id1"])
        self.assertEqual(providers["id1"], "tennisprediction")
        fallback.assert_not_called()

    @patch("cleanup_tennisstats247_matches.fetch_tennisexplorer_matches", return_value=[])
    @patch("cleanup_tennisstats247_matches.fetch_matches")
    def test_tournament_mismatch_not_verified_by_source_adapter_contract(self, fetch, fallback):
        fetch.return_value = [("id1", match(tournament="Quito Open"))]
        verified, _ = fetch_verified_matches([row()])
        self.assertEqual(verified, {})
        fallback.assert_called_once()

    @patch("cleanup_tennisstats247_matches.fetch_tennisexplorer_matches", return_value=[])
    @patch("cleanup_tennisstats247_matches.fetch_matches")
    def test_ambiguous_matches_are_kept(self, fetch, fallback):
        fetch.return_value = [("id1", match()), ("id1", match())]
        verified, _ = fetch_verified_matches([row()])
        self.assertEqual(verified, {})

    @patch("cleanup_tennisstats247_matches.fetch_tennisexplorer_matches", return_value=[])
    @patch("cleanup_tennisstats247_matches.fetch_matches", return_value=[])
    def test_missing_match_is_kept_without_network_in_test(self, fetch, fallback):
        verified, _ = fetch_verified_matches([row()])
        self.assertEqual(verified, {})
        fallback.assert_called_once()

    @patch("cleanup_tennisstats247_matches.fetch_tennisexplorer_matches")
    @patch("cleanup_tennisstats247_matches.fetch_matches", return_value=[])
    def test_fallback_can_verify_missing_match(self, fetch, fallback):
        from tennisexplorer_source import TennisExplorerMatch
        fallback.return_value = [("id1", TennisExplorerMatch(
            "Breno Braga", "Maxime Janvier", ("7-6", "6-4"),
            "tennisexplorer:123", "https://www.tennisexplorer.com/match-detail/?id=123",
            "finished", "ATP Challenger Temuco",
        ))]
        verified, providers = fetch_verified_matches([row()])
        self.assertEqual(list(verified), ["id1"])
        self.assertEqual(providers["id1"], "tennisexplorer")


if __name__ == "__main__":
    unittest.main()
