"""Live Tennis API adapter for Resource A (free live scoreboard)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

import requests

BASE_URL = "https://api.livetennisapi.com/api/public/v1"


@dataclass(frozen=True)
class LiveTennisMatch:
    player1: str
    player2: str
    tournament_name: str
    status: str
    sets: tuple[int, int]
    set_scores: tuple[str, ...]
    match_format: str
    event_key: str


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def parse_matches(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise RuntimeError("Live Tennis API returned an invalid matches payload.")
    parsed = []
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        players = item.get("players") or {}
        p1 = str((players.get("p1") or {}).get("name") or "").strip()
        p2 = str((players.get("p2") or {}).get("name") or "").strip()
        event_id = item.get("id")
        tournament = str(item.get("tournament") or "").strip()
        if not p1 or not p2 or event_id is None or not tournament:
            continue
        score = item.get("score") or {}
        sets = score.get("sets") or []
        games = score.get("games")
        set_scores = []
        if isinstance(games, list) and len(games) == 2 and all(isinstance(x, list) for x in games):
            for a, b in zip(games[0], games[1]):
                if a is None or b is None:
                    continue
                set_scores.append(f"{_int(a)}-{_int(b)}")
        parsed.append(LiveTennisMatch(
            player1=p1,
            player2=p2,
            tournament_name=tournament,
            status=str(item.get("status") or "").casefold(),
            sets=(
                _int(sets[0]) if len(sets) > 0 else 0,
                _int(sets[1]) if len(sets) > 1 else 0,
            ),
            set_scores=tuple(set_scores),
            match_format=str(item.get("format") or "").upper(),
            event_key="livetennisapi:" + str(event_id),
        ))
    return parsed


def _api_key(api_key=None):
    key = (api_key if api_key is not None else os.environ.get("LIVETENNISAPI_KEY", "")).strip()
    if not key or "…" in key or "..." in key:
        raise RuntimeError("LIVETENNISAPI_KEY is missing or malformed; save the complete free API key in GitHub Secrets.")
    return key


def fetch_live_matches(api_key=None, session=requests):
    response = session.get(
        BASE_URL + "/matches",
        headers={"X-API-Key": _api_key(api_key), "Accept": "application/json"},
        params={"status": "live", "draw": "singles"},
        timeout=25,
    )
    if response.status_code == 401:
        raise RuntimeError("Live Tennis API rejected LIVETENNISAPI_KEY (401).")
    if response.status_code == 403:
        raise RuntimeError("Live Tennis API denied the free live endpoint (403).")
    if response.status_code == 429:
        raise RuntimeError("Live Tennis API request quota reached (429).")
    response.raise_for_status()
    payload = response.json()
    matches = [m for m in parse_matches(payload) if m.status == "live"]
    print("LIVETENNISAPI LIVE ROWS:", len(matches))
    print("LIVETENNISAPI COVERAGE: ATP, WTA, Challenger and ITF are listed as supported; actual board coverage is measured per run.")
    return matches


def is_deciding_set_started(match):
    return (
        match.status == "live"
        and match.match_format == "BO3"
        and match.sets == (1, 1)
        and len(match.set_scores) >= 3
        and bool(re.fullmatch(r"\d+-\d+", match.set_scores[2]))
    )
