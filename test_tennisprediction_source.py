import unittest
from datetime import date
from tennisprediction_source import _date_urls, parse_results_html, is_confirmed_finished


class TennisPredictionTests(unittest.TestCase):
    def test_date_window(self):
        urls = _date_urls(1, 1, date(2026, 12, 1))
        self.assertEqual(len(urls), 3)
        self.assertIn("year=2026&month=11&day=30", urls[0])
        self.assertIn("year=2026&month=12&day=02", urls[-1])

    def test_parses_board_and_final_score(self):
        html = """
        <table>
          <tr><td><a href="/event/temuco">Temuco Challenger</a></td></tr>
          <tr><td>00:10</td><td><a href="/player/a">Braga Breno</a></td><td>2</td><td>7</td><td>6</td></tr>
          <tr><td><a href="/player/b">Janvier Maxime</a></td><td>0</td><td>6 (3)</td><td>4</td></tr>
        </table>
        """
        found = parse_results_html(html, "https://www.tennisprediction.com/")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].tournament_name, "Temuco Challenger")
        self.assertEqual(found[0].set_scores, ("7-6", "6-4"))
        self.assertTrue(is_confirmed_finished(found[0]))

    def test_incomplete_score_not_finished(self):
        html = """
        <table>
          <tr><td><a href="/event/x">Test Challenger</a></td></tr>
          <tr><td>10:00</td><td><a href="/player/a">Braga Breno</a></td><td>1</td><td>6</td><td>3</td></tr>
          <tr><td><a href="/player/b">Janvier Maxime</a></td><td>1</td><td>4</td><td>2</td></tr>
        </table>
        """
        found = parse_results_html(html)
        self.assertEqual(len(found), 1)
        self.assertFalse(is_confirmed_finished(found[0]))


if __name__ == "__main__":
    unittest.main()
