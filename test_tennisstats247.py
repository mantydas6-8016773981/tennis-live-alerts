import unittest
from tennisstats_source import TennisStatsMatch, _parse_tournament_page, is_deciding_set_started


class TennisStatsSourceTests(unittest.TestCase):
    def test_only_live_bo3_one_set_each_with_third_set_is_candidate(self):
        match = TennisStatsMatch("k", "Player One", "Player Two", "Set 3", "1-1",
                                 ("(6-4)", "(3-6)", "(1-2)"), "BO3", "ITF M25")
        self.assertTrue(is_deciding_set_started(match))

    def test_one_all_before_third_set_is_not_candidate(self):
        match = TennisStatsMatch("k", "Player One", "Player Two", "Set 2", "1-0",
                                 ("(6-4)", "(1-2)"), "BO3", "ITF M25")
        self.assertFalse(is_deciding_set_started(match))

    def test_bo5_is_never_candidate(self):
        match = TennisStatsMatch("k", "Player One", "Player Two", "Set 3", "1-1",
                                 ("(6-4)", "(3-6)", "(1-2)"), "BO5", "Wimbledon")
        self.assertFalse(is_deciding_set_started(match))

    def test_terminal_or_cancelled_rows_are_not_candidate(self):
        match = TennisStatsMatch("k", "Player One", "Player Two", "FT", "1-1",
                                 ("(6-4)", "(3-6)", "(6-4)"), "BO3", "ITF M25")
        self.assertFalse(is_deciding_set_started(match))

    def test_tournament_parser_reads_live_third_set_row(self):
        html = """
        <h1>ITF M25 Sample</h1>
        <table><tr><td>02/12/2026</td>
        <td><a href="/players/player-one/">Player One</a></td>
        <td>1 - 1 ( 6-4 ) ( 3-6 ) ( 1-2 )</td>
        <td><a href="/players/player-two/">Player Two</a></td></tr></table>
        """
        from tennisstats_source import _parse_tournament_page
        rows = _parse_tournament_page("https://www.tennisstats247.com/tournaments/men/test/", html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].sets, "1-1")
        self.assertEqual(rows[0].status, "Set 3")
        self.assertTrue(is_deciding_set_started(rows[0]))


if __name__ == "__main__":
    unittest.main()
