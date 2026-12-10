import json
import time
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from tennis_betfair_volume import BetfairTennisVolumeMonitor, format_volume_snapshot


def response(payload):
    result = MagicMock()
    result.__enter__.return_value.read.return_value = json.dumps(payload).encode("utf-8")
    return result


def event(
    *,
    team1="Player One",
    team2="Player Two",
    tournament="ATP Test",
    sport="tennis",
    market_id="1.123",
    volume_a=125.50,
    volume_b=98.25,
):
    return {
        "team1": team1,
        "team2": team2,
        "sport": sport,
        "tournament": tournament,
        "markets": [
            {
                "marketId": market_id, "marketType": "MATCH_ODDS",
                "runner": team1, "runnerId": 1, "handicap": 0,
                "matched": volume_a,
                "backSize": 9999, "laySize": 8888,
            },
            {
                "marketId": market_id, "marketType": "MATCH_ODDS",
                "runner": team2, "runnerId": 2, "handicap": 0,
                "matched": volume_b,
                "backSize": 7777, "laySize": 6666,
            },
        ],
    }


def board_payload(live_map, *, stale=False, age_ms=500, received_at="2026-12-09T00:00:00Z"):
    return {
        "meta": {
            "feed": "live", "stale": stale, "age_ms": age_ms,
            "event_count": len(live_map), "receivedAt": received_at,
        },
        "liveMap": live_map,
    }


class TennisBetfairVolumeTests(unittest.TestCase):
    def setUp(self):
        self.monitor = BetfairTennisVolumeMonitor("test-key")

    @patch("urllib.request.urlopen")
    def test_reads_each_exact_runner_matched_amount_and_sums_them(self, urlopen):
        urlopen.return_value = response(board_payload({"event-1": event()}))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")

        self.assertIsNotNone(snap)
        self.assertEqual(snap["player_a_volume"], 125.50)
        self.assertEqual(snap["player_b_volume"], 98.25)
        self.assertEqual(snap["total_match_volume"], 223.75)
        request = urlopen.call_args.args[0]
        self.assertIn("feed=live", request.full_url)
        self.assertIn("sports=tennis", request.full_url)
        self.assertEqual(request.get_header("X-portal-apikey"), "test-key")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 15.0)


    @patch("urllib.request.urlopen")
    def test_recovers_when_filtered_tennis_endpoint_returns_403(self, urlopen):
        target = event(team1="Naoya Honda", team2="Jie Cui", tournament="Nonthaburi Challenger")
        urlopen.side_effect = [
            urllib.error.HTTPError("https://provider.invalid/filtered", 403, "Forbidden", {}, None),
            response(board_payload({"36415439": target})),
        ]
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Naoya Honda", "Jie Cui", "Nonthaburi Challenger")
        self.assertIsNotNone(snap)
        self.assertEqual(snap["event_id"], "36415439")
        self.assertEqual(snap["total_match_volume"], 223.75)
        self.assertEqual(urlopen.call_count, 2)
        self.assertNotIn("sports=", urlopen.call_args_list[1].args[0].full_url)

    @patch("urllib.request.urlopen")
    def test_reports_unavailable_if_all_betfair_live_board_endpoints_are_denied(self, urlopen):
        urlopen.side_effect = [
            urllib.error.HTTPError("https://provider.invalid/filtered", 403, "Forbidden", {}, None),
            urllib.error.HTTPError("https://provider.invalid/unfiltered", 403, "Forbidden", {}, None),
            urllib.error.HTTPError("https://provider.invalid/dedicated", 403, "Forbidden", {}, None),
        ]
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("HTTP 403", self.monitor.last_error)
        self.assertEqual(urlopen.call_count, 3)

    @patch("urllib.request.urlopen")
    def test_falls_back_to_unfiltered_betfair_live_board_when_filtered_board_misses_match(self, urlopen):
        target = event(team1="Naoya Honda", team2="Jie Cui", tournament="Nonthaburi Challenger")
        urlopen.side_effect = [
            response(board_payload({})),
            response(board_payload({"36415439": target})),
        ]
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Naoya Honda", "Jie Cui", "Nonthaburi Challenger")
        self.assertIsNotNone(snap)
        self.assertEqual(snap["event_id"], "36415439")
        self.assertEqual(snap["total_match_volume"], 223.75)
        self.assertEqual(urlopen.call_count, 2)
        self.assertIn("feed=live", urlopen.call_args_list[1].args[0].full_url)
        self.assertNotIn("sports=", urlopen.call_args_list[1].args[0].full_url)

    @patch("urllib.request.urlopen")
    def test_falls_back_to_betfair_dedicated_live_board_after_unfiltered_miss(self, urlopen):
        target = event(team1="Naoya Honda", team2="Jie Cui", tournament="Nonthaburi Challenger")
        urlopen.side_effect = [
            response(board_payload({})),
            response(board_payload({})),
            response(board_payload({"36415439": target})),
        ]
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Naoya Honda", "Jie Cui", "Nonthaburi Challenger")
        self.assertIsNotNone(snap)
        self.assertEqual(snap["event_id"], "36415439")
        self.assertEqual(urlopen.call_count, 3)
        self.assertIn("/betfair/live/v1/livemap?feed=live", urlopen.call_args_list[2].args[0].full_url)

    @patch("urllib.request.urlopen")
    def test_accepts_explicitly_verified_abbreviated_event_and_runner_names(self, urlopen):
        target = event(
            team1="Io Xilas",
            team2="J Martin Manzano",
            tournament="Monastir Challenger 2026",
            market_id="1.266524897",
            volume_a=106493.29,
            volume_b=188252.86,
        )
        target["markets"][0]["runner"] = "Io Xilas"
        target["markets"][1]["runner"] = "J Martin Manzano"
        urlopen.return_value = response(board_payload({"36405285": target}))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match(
            "Ioannis Xilas", "Juan Cruz Martin Manzan", "Monastir Challenger 2026"
        )
        self.assertIsNotNone(snap)
        self.assertEqual(snap["player_a_volume"], 106493.29)
        self.assertEqual(snap["player_b_volume"], 188252.86)
        self.assertAlmostEqual(snap["total_match_volume"], 294746.15, places=2)

    @patch("urllib.request.urlopen")
    def test_recognizes_reversed_full_names_from_betfair(self, urlopen):
        target = event(
            team1="Peliwo Filip",
            team2="Sharipov Marat",
            volume_a=321.10,
            volume_b=654.20,
        )
        target["markets"][0]["runner"] = "Peliwo Filip"
        target["markets"][1]["runner"] = "Sharipov Marat"
        urlopen.return_value = response(board_payload({"event-reversed": target}))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Filip Peliwo", "Marat Sharipov", "ATP Test")
        self.assertIsNotNone(snap)
        self.assertEqual(snap["player_a_volume"], 321.10)
        self.assertEqual(snap["player_b_volume"], 654.20)

    @patch("urllib.request.urlopen")
    def test_recognizes_first_initial_and_surname_in_either_order(self, urlopen):
        target = event(
            team1="F. Peliwo",
            team2="Sharipov M.",
            volume_a=111.25,
            volume_b=222.50,
        )
        target["markets"][0]["runner"] = "Peliwo F"
        target["markets"][1]["runner"] = "M Sharipov"
        urlopen.return_value = response(board_payload({"event-initials": target}))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Filip Peliwo", "Marat Sharipov", "ATP Test")
        self.assertIsNotNone(snap)
        self.assertEqual(snap["player_a_volume"], 111.25)
        self.assertEqual(snap["player_b_volume"], 222.50)

    @patch("urllib.request.urlopen")
    def test_rejects_short_runner_labels_even_when_sort_priority_exists(self, urlopen):
        target = event(
            team1="Ioannis Xilas",
            team2="Juan Cruz Martin Manzan",
            tournament="Trnava 2",
            volume_a=117972.19,
            volume_b=301884.14,
        )
        target["markets"][0]["runner"] = "Xilas"
        target["markets"][0]["sortPriority"] = 1
        target["markets"][1]["runner"] = "Manzano"
        target["markets"][1]["sortPriority"] = 2
        urlopen.return_value = response(board_payload({"event-trnava": target}))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match(
            "Ioannis Xilas", "Juan Cruz Martin Manzan", "Trnava Challenger 2026"
        ))

    @patch("urllib.request.urlopen")
    def test_uses_unique_exact_player_pair_when_provider_tournament_label_differs(self, urlopen):
        target = event(
            team1="Filippo Moroni",
            team2="Aidan Mchugh",
            tournament="Trnava 2",
            market_id="1.900",
            volume_a=117972.19,
            volume_b=301884.14,
        )
        urlopen.return_value = response(board_payload({"event-trnava": target}))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match(
            "Filippo Moroni", "Aidan Mchugh", "Trnava Challenger 2026"
        )
        self.assertIsNotNone(snap)
        self.assertEqual(snap["market_id"], "1.900")
        self.assertEqual(snap["player_a_volume"], 117972.19)
        self.assertEqual(snap["player_b_volume"], 301884.14)
        self.assertEqual(snap["total_match_volume"], 419856.33)
        self.assertNotIn("_tournament_match", snap)

    @patch("urllib.request.urlopen")
    def test_unique_player_pair_survives_completely_different_provider_tournament_label(self, urlopen):
        target = event(
            team1="Filippo Moroni", team2="Aidan Mchugh",
            tournament="M25 Trnava", market_id="1.910",
        )
        urlopen.return_value = response(board_payload({"event-trnava": target}))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match(
            "Filippo Moroni", "Aidan Mchugh", "Trnava Challenger 2026"
        )
        self.assertIsNotNone(snap)
        self.assertEqual(snap["market_id"], "1.910")
        self.assertEqual(snap["total_match_volume"], 223.75)

    @patch("urllib.request.urlopen")
    def test_rejects_explicit_atp_wta_tournament_circuit_conflict(self, urlopen):
        target = event(
            team1="Player One", team2="Player Two", tournament="WTA Other",
        )
        urlopen.return_value = response(board_payload({"event-wta": target}))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match(
            "Player One", "Player Two", "ATP Test"
        ))

    @patch("urllib.request.urlopen")
    def test_tournament_fallback_still_rejects_duplicate_player_pair_markets(self, urlopen):
        first = event(
            team1="Filippo Moroni", team2="Aidan Mchugh",
            tournament="Trnava Challenger", market_id="1.900",
        )
        second = event(
            team1="Filippo Moroni", team2="Aidan Mchugh",
            tournament="Trnava 2 Qualifying", market_id="1.901",
        )
        urlopen.return_value = response(board_payload({
            "event-one": first, "event-two": second,
        }))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match(
            "Filippo Moroni", "Aidan Mchugh", "Trnava Challenger 2026"
        ))
        self.assertIn("Multiple Betfair Match Odds markets", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_abbreviated_name_matching_still_rejects_surname_only_match(self, urlopen):
        target = event(team1="Unknown Xilas", team2="J Martin Manzano")
        urlopen.return_value = response(board_payload({"event-1": target}))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match(
            "Ioannis Xilas", "Juan Cruz Martin Manzan", "ATP Test"
        ))

    @patch("urllib.request.urlopen")
    def test_accepts_explicit_verified_source_aliases(self, urlopen):
        target = event(
            team1="Gonzalez Fernandez M.",
            team2="Player Two",
            tournament="ATP Test",
        )
        target["markets"][0]["runner"] = "Mario Gonzalez Fernandez"
        target["markets"][1]["runner"] = "Player Two"
        urlopen.return_value = response(board_payload({"event-alias": target}))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match(
            "Mario Gonzalez Fernandez", "Player Two", "ATP Test"
        )
        self.assertIsNotNone(snap)
        self.assertEqual(snap["player_a_volume"], 125.50)
        self.assertEqual(snap["player_b_volume"], 98.25)

    @patch("urllib.request.urlopen")
    def test_maps_player_volumes_when_provider_runner_order_is_reversed(self, urlopen):
        urlopen.return_value = response(board_payload({
            "event-1": event(team1="Player Two", team2="Player One", volume_a=98.25, volume_b=125.50)
        }))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertEqual(snap["player_a_volume"], 125.50)
        self.assertEqual(snap["player_b_volume"], 98.25)

    @patch("urllib.request.urlopen")
    def test_never_substitutes_available_back_or_lay_liquidity(self, urlopen):
        row_event = event()
        row_event["markets"][0].pop("matched")
        urlopen.return_value = response(board_payload({"event-1": row_event}))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("runner-level matched amounts were missing", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_rejects_provider_board_marked_stale(self, urlopen):
        urlopen.return_value = response(board_payload({"event-1": event()}, stale=True))
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("marked stale", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_accepts_quiet_market_when_provider_says_board_is_fresh(self, urlopen):
        urlopen.return_value = response(board_payload({"event-1": event()}, age_ms=90_000))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertIsNotNone(snap)
        self.assertEqual(snap["source_age_ms"], 90_000)

    @patch("urllib.request.urlopen")
    def test_rejects_negative_or_missing_feed_age(self, urlopen):
        urlopen.return_value = response(board_payload({"event-1": event()}, age_ms=-1))
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_rejects_other_sports_and_tournaments(self, urlopen):
        urlopen.return_value = response(board_payload({
            "other-sport": event(sport="cricket"),
            "other-tournament": event(tournament="WTA Other"),
        }))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_rejects_non_match_odds_and_nonzero_handicap(self, urlopen):
        row_event = event()
        row_event["markets"][0]["marketType"] = "SET_WINNER"
        row_event["markets"][1]["handicap"] = 1
        urlopen.return_value = response(board_payload({"event-1": row_event}))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_accepts_canonical_match_odds_name_when_market_type_is_omitted(self, urlopen):
        row_event = event()
        for row in row_event["markets"]:
            row.pop("marketType")
            row["name"] = "Match Odds"
        urlopen.return_value = response(board_payload({"event-unnamed-type": row_event}))
        self.assertTrue(self.monitor.refresh())
        snap = self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test")
        self.assertIsNotNone(snap)
        self.assertEqual(snap["player_a_volume"], 125.50)
        self.assertEqual(snap["player_b_volume"], 98.25)
        self.assertEqual(snap["total_match_volume"], 223.75)

    @patch("urllib.request.urlopen")
    def test_explicit_non_match_odds_type_is_not_overridden_by_display_name(self, urlopen):
        row_event = event()
        for row in row_event["markets"]:
            row["marketType"] = "SET_WINNER"
            row["name"] = "Match Odds"
        urlopen.return_value = response(board_payload({"event-wrong-type": row_event}))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_extra_runner_priority_does_not_replace_exact_runner_identity(self, urlopen):
        target = event(
            team1="Ioannis Xilas", team2="Juan Cruz Martin Manzan",
            tournament="Rio de Janeiro Challenger",
            volume_a=117972.19, volume_b=301884.14,
        )
        target["markets"].append({
            "marketId": "1.123", "marketType": "MATCH_ODDS",
            "runner": "Draw/placeholder", "runnerId": 3,
            "handicap": 0, "sortPriority": 3, "matched": 999999.00,
        })
        target["markets"][0]["runner"] = "Xilas"
        target["markets"][0]["sortPriority"] = 1
        target["markets"][1]["runner"] = "Manzano"
        target["markets"][1]["sortPriority"] = 2
        urlopen.return_value = response(board_payload({"event-rio": target}))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match(
            "Ioannis Xilas", "Juan Cruz Martin Manzan",
            "Rio de Janeiro Challenger 2026",
        ))

    @patch("urllib.request.urlopen")
    def test_rejects_ambiguous_duplicate_match_odds_markets(self, urlopen):
        first = event()
        second = event(market_id="1.124")
        urlopen.return_value = response(board_payload({"event-1": first, "event-2": second}))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("Multiple Betfair Match Odds markets", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_rejects_negative_or_non_numeric_runner_matched_amount(self, urlopen):
        invalid = event(volume_a=-1)
        urlopen.return_value = response(board_payload({"event-1": invalid}))
        self.assertTrue(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    @patch("urllib.request.urlopen")
    def test_refuses_cached_board_after_expiry(self, urlopen):
        urlopen.return_value = response(board_payload({"event-1": event()}))
        self.assertTrue(self.monitor.refresh())
        self.monitor._fetched_at_monotonic -= 20
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))
        self.assertIn("cache is stale", self.monitor.last_error)

    @patch("urllib.request.urlopen")
    def test_refresh_failure_clears_previous_board(self, urlopen):
        urlopen.return_value = response(board_payload({"event-1": event()}))
        self.assertTrue(self.monitor.refresh())
        urlopen.side_effect = OSError("network down")
        self.assertFalse(self.monitor.refresh())
        self.assertIsNone(self.monitor.snapshot_for_match("Player One", "Player Two", "ATP Test"))

    def test_formats_player_a_player_b_and_total_volumes(self):
        message = format_volume_snapshot({
            "player_a": "Player One", "player_b": "Player Two",
            "player_a_volume": 125.5, "player_b_volume": 98.25,
            "total_match_volume": 223.75, "currency": "GBP",
            "captured_at": "2026-12-09T00:00:00+00:00",
        })
        self.assertIn("Player One\n£125.50", message)
        self.assertIn("Player Two\n£98.25", message)
        self.assertIn("TOTAL MATCH VOLUME: £223.75", message)

    def test_unavailable_message_never_invents_amounts(self):
        message = format_volume_snapshot(None, reason="no verified live market")
        self.assertIn("PLAYER VOLUMES: UNAVAILABLE", message)
        self.assertNotIn("£0.00", message)


if __name__ == "__main__":
    unittest.main()
