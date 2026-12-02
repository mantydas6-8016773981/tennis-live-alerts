import unittest

from tennisstats_source import (
    TennisStatsMatch,
    _parse_tournament_page,
    _deduplicate_matches,
    is_confirmed_finished,
    is_deciding_set_started,
)
from tennisstats247_cleanup import _preserve_watchlist_structure
from match_identity import normalize_tournament, pair_key


class TennisStatsSourceTests(unittest.TestCase):
    def make_match(self, scores, sets, status="FT", match_format="BO3"):
        return TennisStatsMatch("key", "Player One", "Player Two", status, sets,
                                tuple(scores), match_format, "ITF M25")

    def test_live_deciding_set_is_alert_candidate_not_finished(self):
        match = self.make_match(["(6-4)", "(3-6)", "(1-2)"], "1-1", "Set 3")
        self.assertTrue(is_deciding_set_started(match))
        self.assertFalse(is_confirmed_finished(match))

    def test_finished_bo3_two_zero(self):
        match = self.make_match(["(6-4)", "(7-5)"], "2-0")
        self.assertTrue(is_confirmed_finished(match))

    def test_finished_bo3_two_one(self):
        match = self.make_match(["(6-4)", "(3-6)", "(6-2)"], "2-1")
        self.assertTrue(is_confirmed_finished(match))

    def test_incomplete_third_set_is_not_finished(self):
        match = self.make_match(["(6-4)", "(3-6)", "(4-3)"], "1-1", "Set 3")
        self.assertFalse(is_confirmed_finished(match))

    def test_completed_third_set_does_not_trigger_deciding_set_started(self):
        match = self.make_match(["(6-4)", "(3-6)", "(6-2)"], "1-1", "Set 3")
        self.assertFalse(is_deciding_set_started(match))

    def test_deciding_set_requires_set_three_status_when_status_is_specific(self):
        match = self.make_match(["(6-4)", "(3-6)", "(1-2)"], "1-1", "Set 2")
        self.assertFalse(is_deciding_set_started(match))

    def test_bo5_is_never_removed_by_bo3_cleanup(self):
        match = self.make_match(["(6-4)", "(6-2)"], "2-0", "FT", "BO5")
        self.assertFalse(is_confirmed_finished(match))

    def test_cancelled_or_retired_is_not_confirmed_finished(self):
        match = self.make_match(["(6-4)", "(3-6)"], "1-1", "Ret.")
        self.assertFalse(is_confirmed_finished(match))

    def test_tournament_parser_keeps_scheduled_and_first_set_rows(self):
        html = """
        <h1>ITF M25 Sample</h1>
        <table>
          <tr><td>02/12/2026</td>
          <td><a href="/players/player-one/">Player One</a></td>
          <td>vs</td>
          <td><a href="/players/player-two/">Player Two</a></td></tr>
          <tr><td>02/12/2026</td>
          <td><a href="/players/player-three/">Player Three</a></td>
          <td>1 - 0 (6-4)</td>
          <td><a href="/players/player-four/">Player Four</a></td></tr>
        </table>
        """
        rows = _parse_tournament_page("https://www.tennisstats247.com/tournaments/men/test/", html)
        self.assertEqual(len(rows), 2)
        by_pair = {(row.player1, row.player2): row for row in rows}
        scheduled = by_pair[("Player One", "Player Two")]
        self.assertEqual(scheduled.status, "Scheduled")
        self.assertEqual(scheduled.sets, "0-0")
        self.assertEqual(scheduled.set_scores, ())
        first_set = by_pair[("Player Three", "Player Four")]
        self.assertEqual(first_set.status, "LIVE")
        self.assertEqual(first_set.sets, "1-0")
        self.assertEqual(first_set.set_scores, ("(6-4)",))

    def test_tournament_parser_keeps_finished_row(self):
        html = """
        <h1>ITF M25 Sample</h1>
        <table><tr><td>02/12/2026</td>
        <td><a href="/players/player-one/">Player One</a></td>
        <td>2 - 0 (6-4) (7-5) FT</td>
        <td><a href="/players/player-two/">Player Two</a></td></tr>
        <tr><td>02/12/2026</td>
        <td><a href="/players/player-three/">Player Three</a></td>
        <td>0 - 2 (3-6) (4-6) FT</td>
        <td><a href="/players/player-four/">Player Four</a></td></tr></table>
        """
        rows = _parse_tournament_page("https://www.tennisstats247.com/tournaments/men/test/", html)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(len(row.set_scores) == 2 for row in rows))
        self.assertTrue(all(is_confirmed_finished(row) for row in rows))


    def test_duplicate_tournament_page_records_are_collapsed(self):
        first = TennisStatsMatch("url-a", "Player One", "Player Two", "FT", "2-0",
                                 ("(6-4)", "(6-3)"), "BO3", "ITF M25", "02/12/2026")
        duplicate = TennisStatsMatch("url-b", "Player Two", "Player One", "FT", "2-0",
                                     ("(6-4)", "(6-3)"), "BO3", "ITF M25", "02/12/2026")
        different_event = TennisStatsMatch("url-c", "Player One", "Player Two", "FT", "2-0",
                                           ("(6-4)", "(6-3)"), "BO3", "ITF M15", "02/12/2026")
        result = _deduplicate_matches([first, duplicate, different_event])
        self.assertEqual(len(result), 2)

    def test_cleanup_preserves_sections_and_keeps_other_rows(self):
        original = (
            "=== Event A ===\n"
            "Player One | Player Two\n"
            "Player Three | Player Four\n"
            "\n=== Event B ===\n"
            "Player One | Player Two\n"
        )
        removed = {(normalize_tournament("Event A"), pair_key("Player One", "Player Two"))}
        updated, count = _preserve_watchlist_structure(original, removed)
        self.assertEqual(count, 1)
        self.assertIn("=== Event A ===", updated)
        self.assertIn("Player Three | Player Four", updated)
        self.assertIn("=== Event B ===", updated)
        self.assertEqual(updated.count("Player One | Player Two"), 1)


if __name__ == "__main__":
    unittest.main()
