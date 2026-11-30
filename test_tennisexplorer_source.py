import unittest
from datetime import date

from tennisexplorer_source import (
    _daily_results_urls,
    _abbrev_matches,
    _same_player,
    _same_tournament_context,
    is_complete_final_score,
    parse_match_detail_html,
    parse_results_html,
    fetch_matches,
)


class TennisExplorerSourceTests(unittest.TestCase):
    def test_results_rows_are_paired_and_detail_link_extracted(self):
        html = """
        <table>
          <tr class="one fRow"><td class="t-name"><a href="/player/loge/">Loge J.</a></td>
            <td><a href="/match-detail/?id=123">info</a></td></tr>
          <tr class="one"><td class="t-name"><a href="/player/braun/">Braun M.</a></td></tr>
        </table>
        """
        cards = parse_results_html(html)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["abbrev1"], "Loge J.")
        self.assertTrue(cards[0]["detail_url"].endswith("id=123"))

    def test_daily_results_urls_cover_all_tours_and_rolling_dates(self):
        urls = _daily_results_urls(days_back=7, future_days=1, today=date(2026, 12, 1))
        self.assertEqual(len(urls), 9)
        self.assertIn("type=all", urls[0])
        self.assertIn("year=2026&month=11&day=24", urls[0])
        self.assertIn("year=2026&month=12&day=02", urls[-1])

    def test_daily_results_urls_reject_negative_window(self):
        with self.assertRaises(ValueError):
            _daily_results_urls(days_back=-1, today=date(2026, 12, 1))
        with self.assertRaises(ValueError):
            _daily_results_urls(future_days=-1, today=date(2026, 12, 1))

    def test_full_names_match_in_either_name_order(self):
        self.assertTrue(_abbrev_matches("Luca Castagnola", "Luca Castagnola"))
        self.assertTrue(_abbrev_matches("Luca Castagnola", "Castagnola Luca"))
        self.assertTrue(_abbrev_matches("Ioannis Kountourakis", "Kountourakis Ioannis"))
        self.assertFalse(_abbrev_matches("Luca Castagnola", "Luca Kountourakis"))

    def test_result_parser_does_not_require_frow_class(self):
        html = """
        <table>
          <tr class="one"><td class="t-name"><a href="/player/misolic/">Misolic F.</a></td>
            <td><a href="/match-detail/?id=987">info</a></td></tr>
          <tr class="one"><td class="t-name"><a href="/player/lazarov/">Lazarov G.</a></td></tr>
        </table>
        """
        cards = parse_results_html(html)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["abbrev1"], "Misolic F.")
        self.assertEqual(cards[0]["abbrev2"], "Lazarov G.")

    def test_surname_first_abbreviations_match_full_names(self):
        self.assertTrue(_abbrev_matches("Jack Loge", "Loge J. (5)"))
        self.assertTrue(_abbrev_matches("Mathys Braun", "Braun M."))
        self.assertFalse(_abbrev_matches("John Smith", "Loge J."))
        self.assertTrue(_abbrev_matches("Nicolas Villalon Valdes", "Villalon N."))
        self.assertTrue(_abbrev_matches("Mario Gonzalez Fernande", "Gonzalez Fernandez M."))
        self.assertTrue(_abbrev_matches("Alessio Vasquez", "Vasquez Gehrke A."))
        self.assertTrue(_abbrev_matches("Juan Pablo Ficovich", "Ficovich J.P."))

    def test_full_name_verification_allows_extra_source_surname(self):
        self.assertTrue(_same_player("Alessio Vasquez Gehrke", "Alessio Vasquez"))
        self.assertTrue(_same_player("Vasquez Gehrke Alessio", "Alessio Vasquez"))
        self.assertFalse(_same_player("Alessio Vasquez", "Alessio Vasquez Gehrke"))
        self.assertFalse(_same_player("Alessio Garcia", "Alessio Vasquez"))

    def test_detail_page_extracts_full_names_and_score(self):
        html = """
        <h1>Loge - Braun</h1>
        <a href="/player/loge/">Loge Jack</a>
        <a href="/player/braun/">Braun Mathys</a>
        <div>(6-1, 6-2)</div>
        """
        match = parse_match_detail_html(html, "https://www.tennisexplorer.com/match-detail/?id=123")
        self.assertEqual(match.player1, "Loge Jack")
        self.assertEqual(match.player2, "Braun Mathys")
        self.assertEqual(match.set_scores, ("6-1", "6-2"))
        self.assertEqual(match.status, "finished")

    def test_only_complete_match_scores_are_finished(self):
        self.assertTrue(is_complete_final_score(("6-4", "3-6", "6-2")))
        self.assertFalse(is_complete_final_score(("6-4", "3-6", "4-3")))
        self.assertFalse(is_complete_final_score(("6-4", "6-2", "0-0")))
        self.assertTrue(is_complete_final_score(("6-4", "6-4", "6-4")))  # valid BO5 final

    def test_detail_parser_extracts_tournament_label(self):
        html = """
        <a href="/player/loge/">Loge Jack</a>
        <a href="/player/braun/">Braun Mathys</a>
        <a href="/tournament/itf-m25-antalya/">ITF M25 Antalya</a>
        <div>(6-1, 6-2)</div>
        """
        match = parse_match_detail_html(html, "https://www.tennisexplorer.com/match-detail/?id=123")
        self.assertEqual(match.tournament_name, "ITF M25 Antalya")

    def test_results_parser_carries_tournament_heading_into_match_card(self):
        html = """
        <table>
          <tr><td><a href="/trnava-challenger/2026/atp-men/">Trnava challenger</a></td></tr>
          <tr><td class="t-name"><a href="/player/catry/">Catry R.</a></td>
            <td><a href="/match-detail/?id=456">info</a></td></tr>
          <tr><td class="t-name"><a href="/player/barton/">Barton H.</a></td></tr>
        </table>
        """
        cards = parse_results_html(html)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["tournament_name"], "Trnava challenger")

    def test_tournament_context_handles_provider_suffixes_and_round_numbers(self):
        self.assertTrue(_same_tournament_context("Trnava", "Trnava challenger"))
        self.assertTrue(_same_tournament_context("Bogota 2", "Bogotá challenger"))
        self.assertTrue(_same_tournament_context("Soma Bay", "Soma Bay 2 challenger"))
        self.assertFalse(_same_tournament_context("Hersonissos 5", "Hersonissos 7 challenger"))
        self.assertFalse(_same_tournament_context("Temuco", "Chisinau 2 challenger"))

    def test_result_group_tournament_can_verify_detail_without_tournament_label(self):
        class Response:
            def __init__(self, text, url):
                self.text, self.url = text, url
            def raise_for_status(self):
                return None

        class Session:
            def get(self, url, **kwargs):
                if "/results/" in url:
                    return Response("""
                    <table>
                      <tr><td><a href="/trnava-challenger/2026/atp-men/">Trnava challenger</a></td></tr>
                      <tr><td class="t-name"><a href="/player/catry/">Catry R.</a></td>
                        <td><a href="/match-detail/?id=456">info</a></td></tr>
                      <tr><td class="t-name"><a href="/player/barton/">Barton H.</a></td></tr>
                    </table>
                    """, url)
                return Response("""
                    <a href="/player/catry/">Robin Catry</a>
                    <a href="/player/barton/">Hynek Barton</a>
                    <div>(6-4, 6-3)</div>
                    """, url)

        watchlist = [{
            "line": "Trnava | Robin Catry | Hynek Barton",
            "p1": "Robin Catry", "p2": "Hynek Barton",
            "tournament": "Trnava", "match_id": "id-2",
        }]
        found = fetch_matches(watchlist, session=Session())
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][0], "id-2")
        self.assertEqual(found[0][1].tournament_name, "Trnava challenger")

    def test_resource_b_rejects_tournament_mismatch(self):
        class Response:
            def __init__(self, text, url):
                self.text, self.url = text, url
            def raise_for_status(self):
                return None

        class Session:
            def get(self, url, **kwargs):
                if url.endswith("/results/"):
                    return Response("""
                    <table>
                      <tr><td class="t-name"><a href="/player/loge/">Loge J.</a></td>
                        <td><a href="/match-detail/?id=123">info</a></td></tr>
                      <tr><td class="t-name"><a href="/player/braun/">Braun M.</a></td></tr>
                    </table>
                    """, url)
                return Response("""
                    <a href="/player/loge/">Loge Jack</a>
                    <a href="/player/braun/">Braun Mathys</a>
                    <a href="/tournament/itf-m25-antalya/">ITF M25 Antalya</a>
                    <div>(6-1, 6-2)</div>
                    """, url)

        watchlist = [{
            "line": "ATP Challenger Temuco | Jack Loge | Mathys Braun",
            "p1": "Jack Loge", "p2": "Mathys Braun",
            "tournament": "ATP Challenger Temuco", "match_id": "id-1",
        }]
        self.assertEqual(fetch_matches(watchlist, session=Session()), [])


if __name__ == "__main__":
    unittest.main()

# Explicit tournament mismatch coverage is part of the Resource B release gate.
