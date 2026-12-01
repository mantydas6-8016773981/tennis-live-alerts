import unittest
from types import SimpleNamespace
from bs4 import BeautifulSoup
from match_identity import pair_key
from tennisstats_source import (
    parse_board_html,
    fetch_board,
    fetch_live_board,
    _format_from_number_of_sets,
    _format_from_tournament_metadata,
    is_deciding_set_started,
    is_confirmed_finished,
)

FIXTURE = """
<html><body>
<div class="league-panel">
  <div><a class="tournament-link" href="/tournaments/men/Chile/temuco/Challenger-Singles/">Temuco - Challenger - Singles</a></div>
  <div class="flex">
    <div class="match-time-col"><span class="match-status--live">LIVE</span></div>
    <div>
      <div class="match-player-row"><span class="truncate">Nicolas Villalon Valdes</span><span>1</span></div>
      <div class="match-player-row"><span class="truncate">Benjamin Perez Mora</span><span>1</span></div>
      <div class="set-scores"><span>(4-6)</span><span>(6-3)</span><span>(5-3)</span></div>
    </div>
    <div class="match-action-col"><a href="/h2h/N-Villalon-B-Perez-Mora-127923-4745/">H2H</a></div>
  </div>
</div>
</body></html>
"""

TOURNAMENT_FIXTURE = """
<html><body><script>
{"matches":[{"id":987654,"tournamentId":123,"p1Id":127923,"p2Id":4745,"date":"2026-11-30","status":"Live","p1TotalScore":1,"p2TotalScore":1,"p1s1":"4","p2s1":"6","p1s2":"6","p2s2":"3","p1s3":"5","p2s3":"3","numberOfSets":2,"p1Name":"Nicolas Villalon Valdes","p1Url":"N-Villalon","p2Name":"Benjamin Perez Mora","p2Url":"B-Perez-Mora","stageName":null}]}
</script></body></html>
"""
NO_CARD_BOARD_FIXTURE = """
<html><body><div class="league-panel">
<a class="tournament-link" href="/tournaments/men/Chile/temuco/Challenger-Singles/">Temuco - Challenger - Singles</a>
</div></body></html>
"""

class FakeEmptyBoardSession:
    def get(self, url, **kwargs):
        if url == "https://www.tennisstats247.com/":
            return FakeResponse(NO_CARD_BOARD_FIXTURE, url)
        return FakeResponse(TOURNAMENT_FIXTURE, url)


class FakeResponse:
    def __init__(self, text, url):
        self.text = text
        self.url = url

    def raise_for_status(self):
        return None


class FakeSession:
    def get(self, url, **kwargs):
        if url == "https://www.tennisstats247.com/":
            return FakeResponse(FIXTURE, url)
        return FakeResponse(TOURNAMENT_FIXTURE, url)


class FakeDivergentScoreSession:
    def get(self, url, **kwargs):
        if url == "https://www.tennisstats247.com/":
            # Live board has advanced to 2-1 in set three while the
            # tournament's embedded object below remains stale at 5-3.
            return FakeResponse(FIXTURE.replace("(5-3)", "(2-1)"), url)
        return FakeResponse(TOURNAMENT_FIXTURE, url)


class TennisStatsSourceTests(unittest.TestCase):
    def test_tournament_object_extraction_ignores_json_property_order(self):
        from tennisstats_source import _extract_tournament_match_objects
        item = {
            "p1Name": "Luca Castagnola",
            "p2Name": "Ioannis Kountourakis",
            "numberOfSets": 2,
            "id": 123456,
            "status": "Live",
            "p1TotalScore": 1,
            "p2TotalScore": 1,
        }
        html = "<script>" + __import__("json").dumps({"matches": [item]}) + "</script>"
        found = _extract_tournament_match_objects(html)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["id"], 123456)
        self.assertEqual(found[0]["numberOfSets"], 2)


    def test_unrecognised_html_is_not_misreported_as_empty_live_board(self):
        class FakeBlockedSession:
            def get(self, url, **kwargs):
                return FakeResponse("<html><title>Access denied</title><body>blocked</body></html>", url)
        with self.assertRaisesRegex(RuntimeError, "not a recognisable tennis board"):
            fetch_live_board(session=FakeBlockedSession())

    def test_extracts_board_card(self):
        matches = parse_board_html(FIXTURE)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].status, "live")
        self.assertEqual(matches[0].sets, (1, 1))
        self.assertEqual(len(matches[0].set_scores), 3)

    def test_tournament_detail_supplies_explicit_bo3_and_stable_event_id(self):
        wanted = {pair_key("Nicolas Villalon Valdes", "Benjamin Perez Mora")}
        matches = fetch_board(session=FakeSession(), wanted_pairs=wanted)
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match.match_format, "BO3")
        self.assertEqual(match.event_key, "/tournaments/men/Chile/temuco/Challenger-Singles|987654")
        self.assertEqual(match.match_date, "2026-11-30")
        self.assertTrue(is_deciding_set_started(match))

    def test_live_status_label_in_action_column_is_detected(self):
        action_live = FIXTURE.replace(
            '<span class="match-status--live">LIVE</span>',
            '<span class="match-status--live-label">LIVE</span>',
        )
        match = parse_board_html(action_live)[0]
        self.assertEqual(match.status, "live")
    def test_live_board_third_set_score_overrides_stale_tournament_score(self):
        wanted = {pair_key("Nicolas Villalon Valdes", "Benjamin Perez Mora")}
        matches = fetch_board(
            session=FakeDivergentScoreSession(),
            wanted_pairs=wanted,
            include_tournament_history=True,
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].status, "live")
        self.assertEqual(matches[0].sets, (1, 1))
        self.assertEqual(matches[0].set_scores, ("4-6", "6-3", "2-1"))
        self.assertTrue(is_deciding_set_started(matches[0]))


    def test_finished_live_board_card_cannot_be_revived_by_stale_live_tournament_status(self):
        finished_board = FIXTURE.replace(
            '<span class="match-status--live">LIVE</span>',
            '<span class="match-status--ft">FT</span>',
        )
        class FakeFinishedBoardSession:
            def get(self, url, **kwargs):
                if url == "https://www.tennisstats247.com/":
                    return FakeResponse(finished_board, url)
                return FakeResponse(TOURNAMENT_FIXTURE, url)
        wanted = {pair_key("Nicolas Villalon Valdes", "Benjamin Perez Mora")}
        matches = fetch_board(
            session=FakeFinishedBoardSession(),
            wanted_pairs=wanted,
            include_tournament_history=False,
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].status, "finished")
        self.assertFalse(is_deciding_set_started(matches[0]))

    def test_live_board_status_and_score_override_stale_tournament_snapshot(self):
        class FakeStaleDetailSession:
            def get(self, url, **kwargs):
                if url == "https://www.tennisstats247.com/":
                    return FakeResponse(FIXTURE, url)
                stale = TOURNAMENT_FIXTURE.replace(
                    '"p1s3":"5","p2s3":"3"', '"p1s3":"2","p2s3":"5"'
                )
                return FakeResponse(stale, url)
        wanted = {pair_key("Nicolas Villalon Valdes", "Benjamin Perez Mora")}
        matches = fetch_board(
            session=FakeStaleDetailSession(),
            wanted_pairs=wanted,
            include_tournament_history=True,
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].status, "live")
        self.assertEqual(matches[0].sets, (1, 1))
        self.assertEqual(matches[0].set_scores, ("4-6", "6-3", "5-3"))
        self.assertTrue(is_deciding_set_started(matches[0]))

    def test_tournament_history_contains_final_score_and_format(self):
        wanted = {pair_key("Nicolas Villalon Valdes", "Benjamin Perez Mora")}
        matches = fetch_board(
            session=FakeSession(),
            wanted_pairs=wanted,
            include_tournament_history=True,
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].event_key.endswith("|987654"), True)
        self.assertEqual(matches[0].match_format, "BO3")
        self.assertEqual(matches[0].sets, (1, 1))
        self.assertEqual(matches[0].set_scores, ("4-6", "6-3", "5-3"))
    def test_cleanup_finds_tournament_result_after_live_card_disappears(self):
        wanted = {pair_key("Nicolas Villalon Valdes", "Benjamin Perez Mora")}
        matches = fetch_board(
            session=FakeEmptyBoardSession(),
            wanted_pairs=wanted,
            include_tournament_history=True,
        )
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].status, "live")
        self.assertEqual(matches[0].set_scores, ("4-6", "6-3", "5-3"))
    def test_number_of_sets_is_explicit_and_fail_closed(self):
        self.assertEqual(_format_from_number_of_sets(2), "BO3")
        self.assertEqual(_format_from_number_of_sets("2"), "BO3")
        self.assertEqual(_format_from_number_of_sets("3"), "BO5")
        self.assertEqual(_format_from_number_of_sets(3), "BO5")
        self.assertEqual(_format_from_number_of_sets(None), "unknown")
        self.assertEqual(_format_from_number_of_sets(0), "unknown")

    def test_tournament_metadata_fallback_classifies_common_formats(self):
        self.assertEqual(
            _format_from_tournament_metadata(None, "/tournaments/men/Chile/Temuco/Challenger-Singles/"),
            "BO3",
        )
        self.assertEqual(
            _format_from_tournament_metadata(None, "/tournaments/men/France/Roland-Garros/Mens-Singles/"),
            "BO5",
        )
        self.assertEqual(
            _format_from_tournament_metadata(None, "/tournaments/women/France/Roland-Garros/Womens-Singles/"),
            "BO3",
        )
        self.assertEqual(
            _format_from_tournament_metadata(None, "/tournaments/men/Some-Exhibition/"),
            "unknown",
        )

    def test_unknown_status_with_advancing_third_set_score_is_alertable(self):
        match = parse_board_html(FIXTURE)[0]
        match = SimpleNamespace(**{
            **match.__dict__,
            "status": "unknown",
            "set_scores": ("4-6", "6-3", "2-1"),
        })
        self.assertTrue(is_deciding_set_started(match))

    def test_unknown_status_with_zero_zero_third_set_is_alertable(self):
        match = parse_board_html(FIXTURE)[0]
        match = SimpleNamespace(**{
            **match.__dict__,
            "status": "unknown",
            "set_scores": ("4-6", "6-3", "0-0"),
        })
        self.assertTrue(is_deciding_set_started(match))

    def test_unknown_status_without_third_set_score_is_not_alertable(self):
        match = parse_board_html(FIXTURE)[0]
        match = SimpleNamespace(**{
            **match.__dict__,
            "status": "unknown",
            "set_scores": ("4-6", "6-3"),
        })
        self.assertFalse(is_deciding_set_started(match))

    def test_unknown_format_infers_bo3_from_live_third_set(self):
        match = parse_board_html(FIXTURE)[0]
        self.assertEqual(match.match_format, "unknown")
        self.assertTrue(is_deciding_set_started(match))

    def test_unknown_format_allows_womens_grand_slam_bo3(self):
        match = parse_board_html(FIXTURE.replace(
            "/tournaments/men/Chile/temuco/Challenger-Singles/",
            "/tournaments/women/France/Roland-Garros/Womens-Singles/",
        ))[0]
        self.assertTrue(is_deciding_set_started(match))

    def test_unknown_format_does_not_infer_bo3_for_mens_grand_slam(self):
        match = parse_board_html(FIXTURE.replace(
            "/tournaments/men/Chile/temuco/Challenger-Singles/",
            "/tournaments/men/United-Kingdom/Wimbledon/Mens-Singles/",
        ).replace("Temuco - Challenger - Singles", "Wimbledon - Mens Singles"))[0]
        self.assertFalse(is_deciding_set_started(match))

    def test_finished_requires_finished_status_and_final_score(self):
        match = parse_board_html(FIXTURE)[0]
        self.assertFalse(is_confirmed_finished(match))

    def test_finished_status_with_partial_set_is_not_final(self):
        match = SimpleNamespace(
            status="finished", sets=(1, 0), set_scores=("6-4", "3-2")
        )
        self.assertFalse(is_confirmed_finished(match))

    def test_complete_final_score_must_match_reported_set_count(self):
        valid = SimpleNamespace(
            status="finished", sets=(2, 0), set_scores=("6-4", "6-4")
        )
        inconsistent = SimpleNamespace(
            status="finished", sets=(1, 1), set_scores=("6-4", "6-4")
        )
        self.assertTrue(is_confirmed_finished(valid))
        self.assertFalse(is_confirmed_finished(inconsistent))

    def test_distinct_same_pair_cards_are_not_collapsed(self):
        soup = BeautifulSoup(FIXTURE, "html.parser")
        panel = soup.select_one("div.league-panel")
        original = soup.select_one("div.league-panel div.flex")
        duplicate = BeautifulSoup(str(original), "html.parser").select_one("div.flex")
        duplicate.select_one('a[href*="/h2h/"]')["href"] = (
            "/h2h/N-Villalon-B-Perez-Mora-127923-4746/"
        )
        panel.append(duplicate)
        matches = parse_board_html(str(soup))
        self.assertEqual(len(matches), 2)
        self.assertEqual(
            pair_key(matches[0].player1, matches[0].player2),
            pair_key(matches[1].player1, matches[1].player2),
        )


if __name__ == "__main__":
    unittest.main()
