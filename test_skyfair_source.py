import unittest
from skyfair_source import SkyFairMatch, parse_live_board, source_player_matches, is_deciding_set_started, fetch_live_matches


HTML = """
<html><body>
<section class="match-list">
<h2 class="list-title">Cricket</h2>
<div class="match-row" data-game="wrong"><span class="match-status live">In-Play</span><span class="match-name"><strong>Player A <span class="score">1) 4 - 3 (1)</span> Player B</strong></span></div>
</section>
<section class="match-list">
<h2 class="list-title">Tennis</h2>
<div class="match-row" data-game="123">
<a class="match-info" href="/event?id=123"><span class="match-status live">In-Play</span><span class="match-name"><strong>Guillen Meza <span class="score">1) 5 - 4 (1)</span> S Haita</strong></span></a>
</div>
<div class="match-row" data-game="124">
<a class="match-info" href="/event?id=124"><span class="match-status live">In-Play</span><span class="match-name"><strong>Player C <span class="score">v</span> Player D</strong></span></a>
</div>
<div class="match-row" data-game="125">
<a class="match-info" href="/event?id=125"><span class="match-status">14:00</span><span class="match-name"><strong>Player E <span class="score">v</span> Player F</strong></span></a>
</div>
</section></body></html>
"""


class SkyFairSourceTests(unittest.TestCase):
    def test_live_request_bypasses_provider_and_cdn_cache(self):
        class FakeResponse:
            status_code = 200
            text = HTML
            headers = {"Date": "Tue, 01 Dec 2026 10:00:00 GMT", "Age": "0", "X-Cache": "Miss"}
            def raise_for_status(self):
                return None
        class FakeSession:
            def __init__(self):
                self.args = None
            def get(self, *args, **kwargs):
                self.args = (args, kwargs)
                return FakeResponse()
        session = FakeSession()
        fetch_live_matches(session=session, sleep=lambda seconds: None)
        args, kwargs = session.args
        self.assertIn("_ts=", args[0])
        self.assertEqual(kwargs["headers"]["Cache-Control"], "no-cache, no-store, max-age=0")
        self.assertEqual(kwargs["headers"]["Pragma"], "no-cache")

    def test_live_feed_retries_transient_http_failure(self):
        class FakeResponse:
            def __init__(self, status_code, text):
                self.status_code = status_code
                self.text = text
            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError("HTTP " + str(self.status_code))
        class FakeSession:
            def __init__(self):
                self.responses = [FakeResponse(503, ""), FakeResponse(200, HTML)]
                self.calls = 0
            def get(self, *args, **kwargs):
                self.calls += 1
                return self.responses.pop(0)
        session = FakeSession()
        matches = fetch_live_matches(session=session, sleep=lambda seconds: None)
        self.assertEqual(session.calls, 2)
        self.assertEqual(len(matches), 2)

    def test_live_feed_retries_transient_network_failure(self):
        import requests
        class FakeResponse:
            status_code = 200
            text = HTML
            def raise_for_status(self):
                return None
        class FakeSession:
            def __init__(self):
                self.calls = 0
            def get(self, *args, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    raise requests.ConnectionError("temporary disconnect")
                return FakeResponse()
        session = FakeSession()
        matches = fetch_live_matches(session=session, sleep=lambda seconds: None)
        self.assertEqual(session.calls, 2)
        self.assertEqual(len(matches), 2)

    def test_navigation_tennis_link_is_not_mistaken_for_live_tennis_section(self):
        html = """
        <html><head><title>In-Play | SkyFair</title></head><body>
        <nav><a href="/sports?type=2">Tennis</a></nav>
        <h2>Cricket</h2><h2>Soccer</h2>
        </body></html>
        """

        class FakeResponse:
            status_code = 200
            text = html

            def raise_for_status(self):
                return None

        class FakeSession:
            def get(self, *args, **kwargs):
                return FakeResponse()

        with self.assertRaisesRegex(RuntimeError, "Tennis section is absent"):
            fetch_live_matches(session=FakeSession())

    def test_only_live_tennis_rows_are_parsed(self):
        matches = parse_live_board(HTML)
        self.assertEqual(len(matches), 2)
        self.assertEqual(matches[0].event_key, "skyfair:123")
        self.assertEqual((matches[0].player1, matches[0].player2), ("Guillen Meza", "S Haita"))
        self.assertEqual(matches[0].sets, (1, 1))
        self.assertEqual(matches[0].set_scores, ("1-1", "5-4"))


    def test_legacy_live_row_without_score_has_unknown_format(self):
        html = """
        <html><body><section class="match-list">
        <h2 class="list-title">Tennis</h2>
        <div class="match-row" data-game="126">
        <a class="match-info" href="/event?id=126"><span class="match-status live">In-Play</span>
        <span class="match-name"><strong>Player A <span class="score">v</span> Player B</strong></span></a>
        </div></section></body></html>
        """
        match = parse_live_board(html)[0]
        self.assertEqual(match.match_format, "unknown")
        self.assertEqual(match.set_scores, ())
        self.assertFalse(is_deciding_set_started(match, "Challenger"))

    def test_current_heading_and_event_link_layout(self):
        html = """
        <html><body>
        <h2>Tennis</h2>
        <a href="/event?id=98765">In-Play I Marcondes 1) 3 - 2 (1) Gu Justo</a>
        <h2>Basketball</h2>
        <a href="/event?id=98766">In-Play Other Player 1) 3 - 2 (1) Another Player</a>
        </body></html>
        """
        matches = parse_live_board(html)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].event_key, "skyfair:98765")
        self.assertEqual((matches[0].player1, matches[0].player2), ("I Marcondes", "Gu Justo"))
        self.assertEqual(matches[0].sets, (1, 1))
        self.assertEqual(matches[0].set_scores, ("1-1", "3-2"))

    def test_live_event_without_visible_score_is_kept_but_unverified(self):
        html = """
        <html><body><h2>Tennis</h2>
        <a href="/event?id=555">In-Play Aid McHugh v R Pieleanu</a>
        </body></html>
        """
        matches = parse_live_board(html)
        self.assertEqual(len(matches), 1)
        self.assertEqual((matches[0].player1, matches[0].player2), ("Aid McHugh", "R Pieleanu"))
        self.assertEqual(matches[0].status, "live")
        self.assertEqual(matches[0].match_format, "unknown")
        self.assertEqual(matches[0].set_scores, ())
        self.assertFalse(is_deciding_set_started(matches[0], "Chisinau Challenger"))


    def test_paldanius_ivanov_live_third_set_score_is_parsed(self):
        html = """
        <html><body><h2>Tennis</h2>
        <a href="/event?id=pal-ivan">In-Play Paldanius, O 1) 0 - 0 (1) Ivanov, I</a>
        </body></html>
        """
        match = parse_live_board(html)[0]
        self.assertEqual((match.player1, match.player2), ("Paldanius, O", "Ivanov, I"))
        self.assertEqual(match.sets, (1, 1))
        self.assertEqual(match.set_scores, ("1-1", "0-0"))
        self.assertTrue(is_deciding_set_started(match, "ATP Challenger Trnava"))
        self.assertTrue(source_player_matches("Oskari Paldanius", match.player1))
        self.assertTrue(source_player_matches("Ivan Ivanov", match.player2))

    def test_short_names_match_full_names(self):
        self.assertTrue(source_player_matches("Alvaro Guillen Meza", "Guillen Meza"))
        self.assertTrue(source_player_matches("Stefan Horia Haita", "S Haita"))
        self.assertTrue(source_player_matches("Rares Teodor Pieleanu", "Teodor Pieleanu Rares"))
        self.assertTrue(source_player_matches("Stefan Horia Haita", "Horia Haita Stefan"))
        self.assertTrue(source_player_matches("Darya Khamutsianskaya", "Daria Khomutsianskaya"))
        self.assertTrue(source_player_matches("Nicolas Villalon Valdes", "Villalon, N"))
        self.assertTrue(source_player_matches("Teodora Kostovic", "Te Kostovic"))
        self.assertTrue(source_player_matches("Manon Leonard", "M Leonard"))
        self.assertTrue(source_player_matches("Nicolas Jarry", "Jarry"))
        self.assertFalse(source_player_matches("Nicolas Jarry", "Jarrys"))
        self.assertTrue(source_player_matches("Juan Cruz Martin Manzano", "J Martin Manzano"))
        self.assertTrue(source_player_matches("Oleg Prihodko", "Ol Prihodko"))
        self.assertTrue(source_player_matches("Johannus Monday", "Joh Monday"))
        self.assertTrue(source_player_matches("Rares Teodor Pieleanu", "R Pieleanu"))
        self.assertTrue(source_player_matches("Luca Castagnola", "Castagnola, L"))
        self.assertTrue(source_player_matches("Ioannis Kountourakis", "Kountourakis, I"))
        self.assertTrue(source_player_matches("Alexandre Muller", "Muller, A"))

    def test_alert_only_when_sets_are_tied_and_third_set_score_visible(self):
        match = parse_live_board(HTML)[0]
        self.assertTrue(is_deciding_set_started(match, "Bogota Challenger"))
        self.assertFalse(is_deciding_set_started(match, "Wimbledon Men"))
        wrong = SkyFairMatch("A", "B", "", "live", (2, 0), ("2-0", "4-1"), "BO3", "skyfair:wrong")
        self.assertFalse(is_deciding_set_started(wrong, "Bogota Challenger"))

    def test_unscored_or_upcoming_rows_do_not_trigger(self):
        self.assertEqual(len(parse_live_board(HTML)), 2)
        self.assertFalse(is_deciding_set_started(parse_live_board(HTML)[1], "Bogota Challenger"))


if __name__ == "__main__":
    unittest.main()


RESULT_HTML = """
<html><body><details class="rs-event"><summary class="results-event">
<span class="results-event-team-wrap">
<span class="results-event-team-date">2026/11/30 02:48</span>
<span class="results-event-team">Legout v Lu Alvarez Valdes</span></span>
<span class="results-event-score-wrap">
<span class="results-event-score-title">Winner</span>
<span class="results-event-score">Lu Alvarez Valdes</span></span>
</summary></details></body></html>
"""


class SkyFairResultTests(unittest.TestCase):
    def test_parse_explicit_winner(self):
        from skyfair_source import parse_result_board, is_confirmed_finished_result
        results = parse_result_board(RESULT_HTML)
        self.assertEqual(len(results), 1)
        self.assertEqual((results[0].player1, results[0].player2), ("Legout", "Lu Alvarez Valdes"))
        self.assertEqual(results[0].winner, "Lu Alvarez Valdes")
        self.assertTrue(is_confirmed_finished_result(results[0]))

    def test_ignore_non_winner_result_card(self):
        from skyfair_source import parse_result_board
        bad = RESULT_HTML.replace("Winner", "Score")
        self.assertEqual(parse_result_board(bad), [])

    def test_reject_winner_not_in_pair(self):
        from skyfair_source import parse_result_board
        bad = RESULT_HTML.replace('<span class="results-event-score">Lu Alvarez Valdes</span>', '<span class="results-event-score">Other Player</span>')
        self.assertEqual(parse_result_board(bad), [])
