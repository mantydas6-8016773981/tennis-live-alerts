"""Bounded, read-only Odds-API.net Betfair tennis market diagnostics.

This module never creates a volume snapshot. It only classifies why a
previously resolved Odds-API.net event did not yield a fresh Match Odds book.
"""
from __future__ import annotations

import json
import urllib.parse
from typing import Any

from tennis_betfair_volume import _provider_name_matches, _tournament_conflicts


def _items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    value = payload.get("items")
    if not isinstance(value, list):
        value = payload.get("events") or payload.get("markets") or []
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _pair_matches(item: dict[str, Any], player_a: str, player_b: str) -> bool:
    # Odds-API.net's documented /exchange/betfair/events schema exposes tennis
    # participants in a two-name "runners" array, not home_team/away_team.
    runners = item.get("runners")
    if isinstance(runners, list):
        runner_names = []
        for runner in runners:
            if isinstance(runner, str):
                runner_names.append(runner)
            elif isinstance(runner, dict):
                runner_names.append(
                    runner.get("runner_name") or runner.get("selection_name")
                    or runner.get("name")
                )
        runner_names = [name for name in runner_names if isinstance(name, str)]
        if len(runner_names) == 2:
            return (
                _provider_name_matches(player_a, runner_names[0])
                and _provider_name_matches(player_b, runner_names[1])
            ) or (
                _provider_name_matches(player_a, runner_names[1])
                and _provider_name_matches(player_b, runner_names[0])
            )
        return False

    # Retain strict compatibility with event-shaped responses that expose
    # explicit home/away fields. Do not parse event_name heuristically.
    home = (item.get("home_team") or item.get("home") or item.get("player1")
            or item.get("team1") or item.get("runner1"))
    away = (item.get("away_team") or item.get("away") or item.get("player2")
            or item.get("team2") or item.get("runner2"))
    return (
        _provider_name_matches(player_a, home) and _provider_name_matches(player_b, away)
    ) or (
        _provider_name_matches(player_a, away) and _provider_name_matches(player_b, home)
    )


def _is_match_odds(market: dict[str, Any]) -> bool:
    kind = str(market.get("market_type") or market.get("marketType")
               or market.get("type") or "").strip().casefold()
    name = str(market.get("market_name") or market.get("name") or "").strip().casefold()
    return kind in {"match_odds", "match odds"} or name == "match odds"


def diagnose_live_market(
    monitor: Any, event_id: str, player_a: str, player_b: str, tournament: str
) -> dict[str, Any]:
    """Inspect Betfair in-play event and MATCH_ODDS catalogues once per failed match."""
    report: dict[str, Any] = {
        "event_id": str(event_id),
        "catalogue_pair_matches": 0,
        "catalogue_tournament_conflicts": 0,
        "match_odds_markets": None,
    }

    live = monitor._get(
        "/exchange/betfair/events", sport="tennis", in_play="true", limit=1000
    )
    pair_events = [item for item in _items(live) if _pair_matches(item, player_a, player_b)]
    accepted = []
    for item in pair_events:
        league = item.get("competition_name") or item.get("competition") or item.get("league") or item.get("tournament") or ""
        if _tournament_conflicts(tournament, league):
            report["catalogue_tournament_conflicts"] += 1
        else:
            accepted.append(item)
    report["catalogue_pair_matches"] = len(accepted)

    if not accepted:
        report["diagnosis"] = (
            "betfair_in_play_catalogue_tournament_conflict"
            if pair_events else "not_listed_in_betfair_in_play_catalogue"
        )
    elif len(accepted) > 1:
        report["diagnosis"] = "ambiguous_multiple_betfair_in_play_events"
    else:
        live_event = accepted[0]
        native_id = str(live_event.get("betfair_event_id") or live_event.get("event_id") or "")
        report["betfair_event_id_present"] = bool(native_id)
        report["catalogue_stale"] = live_event.get("stale")
        report["catalogue_source_age_seconds"] = live_event.get("source_age_seconds")
        report["match_odds_market_id_present"] = bool(live_event.get("match_odds_market_id"))

        # The Odds-API event catalogue endpoint is intentionally used here:
        # its opaque market IDs are for the multiplexed WS, not the snapshot URL.
        markets = monitor._get(
            f"/events/{urllib.parse.quote(str(event_id), safe='')}/exchange/markets",
            market_types="MATCH_ODDS",
        )
        match_odds = [item for item in _items(markets) if _is_match_odds(item)]
        report["match_odds_markets"] = len(match_odds)
        report["market_catalogue_items"] = len(_items(markets))
        if not match_odds:
            report["diagnosis"] = "betfair_event_listed_but_no_match_odds_market"
        else:
            report["diagnosis"] = "match_odds_catalogued_but_snapshot_book_unavailable"
            report["market_ids_present"] = sum(
                1 for item in match_odds
                if item.get("market_id") or item.get("id")
            )

    print("ODDS_API_NET_BETFAIR_MARKET_DIAGNOSTIC",
          json.dumps(report, sort_keys=True, default=str))
    return report
