import unittest
from types import SimpleNamespace
from unittest.mock import patch

from skyfair_alerts import assign_source_matches, is_source_candidate


def row(match_id="id1", p1="Luca Castagnola", p2="Ioannis Kountourakis"):
    return {"match_id": match_id, "p1": p1, "p2": p2, "key": ("ioannis kountourakis", "luca castagnola")}


class MultiSourceAlertTests(unittest.TestCase):
    def test_skyfair_abbreviated_names_match_master_row(self):
        match = SimpleNamespace(player1="Castagnola, L", player2="Kountourakis, I")
        assigned, ambiguous = assign_source_matches([row()], [match], "skyfair")
        self.assertFalse(ambiguous)
        self.assertEqual(len(assigned["id1"]), 1)

    def test_tennisstats_full_names_match_master_row(self):
        match = SimpleNamespace(player1="Luca Castagnola", player2="Ioannis Kountourakis")
        assigned, ambiguous = assign_source_matches([row()], [match], "tennisstats247")
        self.assertFalse(ambiguous)
        self.assertEqual(len(assigned["id1"]), 1)

    def test_same_pair_in_two_master_rows_is_rejected_as_ambiguous(self):
        first, second = row("id1"), row("id2")
        match = SimpleNamespace(player1="Luca Castagnola", player2="Ioannis Kountourakis")
        assigned, ambiguous = assign_source_matches([first, second], [match], "tennisstats247")
        self.assertEqual(assigned, {})
        self.assertEqual(ambiguous, {"id1", "id2"})

    def test_tennisstats_bo3_decider_candidate(self):
        match = SimpleNamespace(
            status="live", sets=(1, 1), set_scores=("6-3", "3-6", "0-0"),
            match_format="BO3", tournament_name="ITF Men", tournament_path="/itf/men/",
        )
        self.assertTrue(is_source_candidate("tennisstats247", match))

    def test_tennisstats_non_decider_rejected(self):
        match = SimpleNamespace(
            status="live", sets=(1, 0), set_scores=("6-3", "0-0"),
            match_format="BO3", tournament_name="ITF Men", tournament_path="/itf/men/",
        )
        self.assertFalse(is_source_candidate("tennisstats247", match))

    def test_skyfair_decider_candidate(self):
        match = SimpleNamespace(
            status="live", match_format="BO3", sets=(1, 1),
            set_scores=("1-1", "0-0"), event_key="skyfair:123",
        )
        self.assertTrue(is_source_candidate("skyfair", match, "Challenger"))

if __tests__ == "__main__":
    unittest.main()
