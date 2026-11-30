import unittest
from unittest.mock import patch

from cleanup_tennisstats247_matches import fetch_verified_matches
from tennisstats_source import TennisStatsMatch


def source_match(
    player1="Breno Braga",
    player2="Maxime Janvier",
    tournament="Temuco - Challenger - Singles",
    status="live",
    scores=("6-4", "3-6", "2-1"),
    sets=(1, 1),
):
    return TennisStatsMatch(
        player1=player1,
        player2=player2,
        player_ids=("101", "202"),
        tournament_name=tournament,
        tournament_path="/tournaments/men/Chile/Temuco/Challenger-Singles/",
        match_date="2026-12-01",
        status=status,
        sets=sets,
        set_scores=scores,
        match_format="BO3",
        event_key="temuco|12345",
        source_url="https://www.tennisstats247.com/tournaments/temuco/",
    )


def watch_row(
    p1="Breno Braga",
    p2="Maxime Janvier",
    tournament="Temuco Challenger",
    match_id="match-1",
):
    return {
        "line": f"{tournament} | {p1} | {p2}",
        "p1": p1,
        "p2": p2,
        "tournament": tournament,
        "match_id": match_id,
    }


class ResourceBCleanupTests(unittest.TestCase):
    @patch("cleanup_tennisstats247_matches.fetch_board")
    def test_verifies_exact_full_names_and_tournament_from_tournament_record(self, fetch):
        fetch.return_value = [source_match()]
        rows = [watch_row()]
        verified = fetch_verified_matches(rows)
        self.assertEqual(list(verified), ["match-1"])
        fetch.assert_called_once()
        self.assertTrue(fetch.call_args.kwargs["include_tournament_history"])

    @patch("cleanup_tennisstats247_matches.fetch_board")
    def test_reversed_player_order_is_verified(self, fetch):
        fetch.return_value = [source_match("Maxime Janvier", "Breno Braga")]
        verified = fetch_verified_matches([watch_row()])
        self.assertEqual(list(verified), ["match-1"])

    @patch("cleanup_tennisstats247_matches.fetch_board")
    def test_tournament_mismatch_is_not_verified(self, fetch):
        fetch.return_value = [source_match(tournament="Quito Open")]
        self.assertEqual(fetch_verified_matches([watch_row()]), {})

    @patch("cleanup_tennisstats247_matches.fetch_board")
    def test_ambiguous_duplicate_matches_are_not_verified(self, fetch):
        fetch.return_value = [source_match(), source_match(event_key="temuco|67890")]
        self.assertEqual(fetch_verified_matches([watch_row()]), {})

    @patch("cleanup_tennisstats247_matches.fetch_board")
    def test_missing_source_match_is_not_verified(self, fetch):
        fetch.return_value = []
        self.assertEqual(fetch_verified_matches([watch_row()]), {})


if __name__ == "__main__":
    unittest.main()
