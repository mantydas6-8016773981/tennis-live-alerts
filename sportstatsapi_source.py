"""SportStatsAPI live tennis feed adapter for Resource A."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

import requests

LIVE_URL = "https://api.sportstatsapi.com/api/v1/tennis/matches/live"


@dataclass(frozen=True)
class SportStatsMatch:
    player1: str
    player2: str
    tournament_name: str
    status: str
    sets: tuple[int, int]
    set_scores: tuple[str, ...]
    match_format: str
    event_key: str
    source_url: str = LIVE_URL


def _sets(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _scores(item):
    scores = []
    all_sets = item.get("set_scores") or {}
    for key in ("s1", "s2", "s3", "s4", "s5"):
        part = all_sets.get(key)
        if not isinstance(part, dict):
            continue
        score = str(part.get("score") or "").strip()
        if re.fullmatch(r"\d+\s*[-:]\s*\d+", score):
            scores.append(re.sub(r"\s*[-:]\s*", "-", score))
    return tuple(scores)


def _format(item, tournament):
    text = (str(tournament or "") + " " + str(item.get("tour") or "")).casefold()
    grand_slam = any(term in text for term in (
        "australian open", "australian-open", "roland-garros",
        "roland garros", "french open", "wimbledon", "us open", "us-open",
    ))
    if grand_slam and any(term in text for term in ("men", "atp")):
        return "BO5"
    if item.get("tour") or any(term in text for term in ("itf", "challenger", "wta", "atp")):
        return "BO3"
    return "unknown"


def parse_live_matches(payload):
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise RuntimeError("SportStatsAPI did not return success=true.")
    parsed = []
    for item in payload.get("data") or []:
        if not isinstance(item, dict) or item.get("status_code") != "live":
            continue
        first, second = item.get("competitor1") or {}, item.get("competitor2") or {}
        p1, p2 = str(first.get("name") or "").strip(), str(second.get("name") or "").strip()
        event_id = item.get("match_id") or item.get("id")
        tournament = str(item.get("category_name") or "").strip()
        if not p1 or not p2 or not event_id or not tournament:
            continue
        parsed.append(SportStatsMatch(
            player1=p1,
            player2=p2,
            tournament_name=tournament,
            status="live",
            sets=(_sets(first.get("sets_won")), _sets(second.get("sets_won"))),
            set_scores=_scores(item),
            match_format=_format(item, tournament),
            event_key="sportstatsapi:" + str(event_id),
        ))
    return parsed


def fetch_live_matches(api_key=None, session=requests):
    key = (api_key if api_key is not None else os.environ.get("SPORTSTATS_KEY", "")).strip()
    if not key or "…" in key or "..." in key:
        raise RuntimeError(
            "SPORTSTATS_KEY is missing or contains an ellipsis. Replace it in GitHub Secrets with the full key."
        )
    response = session.get(
        LIVE_URL,
        headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
        timeout=25,
    )
    if response.status_code == 401:
        raise RuntimeError("SportStatsAPI rejected SPORTSTATS_KEY (401). Check the saved secret.")
    if response.status_code == 403:
        raise RuntimeError("SportStatsAPI denied the live tennis endpoint (403); check free-plan access.")
    if response.status_code == 429:
        raise RuntimeError("SportStatsAPI daily or per-minute quota reached (429).")
    response.raise_for_status()
    payload = response.json()
    matches = parse_live_matches(payload)
    age = response.headers.get("Age") or response.headers.get("X-Data-Age")
    print("SPORTSTATSAPI LIVE ROWS:", len(matches))
    if age:
        print("SPORTSTATSAPI DATA AGE HEADER:", age)
    meta = payload.get("meta") or {}
    print("SPORTSTATSAPI TOTAL:", meta.get("total", len(matches)))
    return matches


def is_deciding_set_started(match):
    if match.status != "live" or match.match_format != "BO3" or match.sets != (1, 1):
        return False
    if len(match.set_scores) < 3:
        return False
    return bool(re.fullmatch(r"\d+-\d+", match.set_scores[2]))
