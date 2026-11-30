import unittest
from unittest.mock import patch
from cleanup_tennisstats247_matches import fetch_verified_matches


class FakeMatch:
    def __init__(self, p1="Breno Braga", p2="Maxime Janvier", tournament="Temuco Challenger"):
        self.player1 = p1
        self.player2 = p2
        self.tournament_name = tournament


def row(p1="Breno Braga", p2="Maxime Janvier", tournament="Temuco Challenger", match_id="id1"):
    return {"line": f"{tournament} | {p1} | {p2}", "p1": p1, "p2": p2, "tournament": tournament, "match_id": match_id}


class ResourceBCleanupTests(unittest.TestCase):
    @patch("cleanup_tennisstats247_matches.fetch_recent_results")
    def test_full_names_and_tournament_verified(self, fetch):
        fetch.return_value = [FakeMatch()]
        verified = fetch_verified_matches([row()])
        self.assertEqual(list(verified), ["id1"])

    @patch("cleanup_tennisstats247_matches.fetch_recent_results")
    def test_tournament_mismatch_not_verified(self, fetch):
        fetch.return_value = [FakeMatch(tournament="Quito Open")]
        self.assertEqual(fetch_verified_matches([row()]), {})

    @patch("cleanup_tennisstats247_matches.fetch_recent_results")
    def test_ambiguous_matches_are_not_verified(self, fetch):
        fetch.return_value = [FakeMatch(), FakeMatch()]
        self.assertEqual(fetch_verified_matches([row()]), {})

    @patch("cleanup_tennisstats247_matches.fetch_recent_results", return_value=[])
    def test_missing_match_is_not_verified(self, fetch):
        self.assertEqual(fetch_verified_matches([row()]), {})

    @patch("cleanup_tennisstats247_matches.fetch_recent_results")
    def test_reversed_player_order_is_verified(self, fetch):
        fetch.return_value = [FakeMatch("Maxime Janvier", "Breno Braga")]
        self.assertEqual(list(fetch_verified_matches([row()])), ["id1"])


if __name__ == "__main__":
    unittest.main()
