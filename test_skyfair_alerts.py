import unittest
from types import SimpleNamespace

from skyfair_alerts import assign_source_matches
from skyfair_source import is_deciding_set_started


def row(match_id="id1", p1="Luca Castagnola", p2="Ioannis Kountourakis"):
    return {"match_id": match_id, "p1": p1, "p2": p2}


class SkyFairAlertTests(unittest.TestCase):
    def test_abbreviated_names_match_master_row(self):
        match = SimpleNamespace(player1="Castagnola, L", player2="Kountourakis, I")
        assigned, ambiguous = assign_source_matches([row()], [match])
        self.assertFalse(ambiguous)
        self.assertEqual(len(assigned["id1"]), 1)

    def test_reversed_player_order_matches_master_row(self):
        match = SimpleNamespace(player1="Kountourakis, I", player2="Castagnola, L")
        assigned, ambiguous = assign_source_matches([row()], [match])
        self.assertFalse(ambiguous)
        self.assertEqual(len(assigned["id1"]), 1)

    def test_same_pair_in_two_master_rows_is_rejected_as_ambiguous(self):
        match = SimpleNamespace(player1="Castagnola, L", player2="Kountourakis, I")
        assigned, ambiguous = assign_source_matches([row("id1"), row("id2")], [match])
        self.assertEqual(assigned, {})
        self.assertEqual(ambiguous, {"id1", "id2"})


    def test_paldanius_ivanov_pair_matches_master_watchlist(self):
        match = SimpleNamespace(player1="Paldanius, O", player2="Ivanov, I")
        watch = row("pal-ivan", "Oskari Paldanius", "Ivan Ivanov")
        assigned, ambiguous = assign_source_matches([watch], [match])
        self.assertFalse(ambiguous)
        self.assertEqual(len(assigned["pal-ivan"]), 1)

    def test_skyfair_bo3_decider_candidate(self):
        match = SimpleNamespace(
            status="live", match_format="BO3", sets=(1, 1),
            set_scores=("1-1", "0-0"), event_key="skyfair:123",
        )
        self.assertTrue(is_deciding_set_started(match, "Challenger"))

    def test_non_decider_rejected(self):
        match = SimpleNamespace(
            status="live", match_format="BO3", sets=(1, 0),
            set_scores=("6-3", "0-0"), event_key="skyfair:123",
        )
        self.assertFalse(is_deciding_set_started(match, "Challenger"))


if __name__ == "__main__":
    unittest.main()
