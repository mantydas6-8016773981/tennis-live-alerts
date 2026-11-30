"""SportStatsAPI shared tennis feed adapter for Resource A and B."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date, timedelta

import requests

BASE_URL = "https://api.sportstatsapi.com/api/v1/tennis/matches"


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
    winner1: bool = False
    winner2: bool = False
    source_url: str = BASE_URL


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
        if re.fullmatch(r"\d+\s*[-:]\s*\d+(?:\(\d+\))?", score):
            scores.append(re.sub(r"\s*[-:]\s*", "-", score))
    return tuple(scores)


def _format(item, tournament):
    text = (str(tournament or "") + " " + str(item.get("tour") or "")).casefold()
    is_mens_slam = any(term in text for term in (
        "australian open", "roland-garros", "roland garros", "french open",
        "wimbledon", "us open",
    )) and ("men" in text or str(item.get("tour") or "").casefold() == "atp")
    if is_mens_slam:
        return "BO5"
    if item.get("tour") or any(term in text for term in ("itf", "challenger", "wta", "atp")):
        return "BO3"
    return "unknown"


def parse_matches(payload):
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise RuntimeError("SportStatsAPI did not return success=true.")
    parsed = []
    for item in payload.get("data") or []:
        if not isinstance(item, dict):
            continue
        first, second = item.get("competitor1") or {}, item.get("competitor2") or {}
        p1, p2 = str(first.get("name") or "").strip(), str(second.get("name") or "").strip()
        event_id = item.get("match_id") or item.get("id")
        tournament = str(item.get("category_name") or "").strip()
        if not p1 or not p2 or not event_id or not tournament:
            continue
        status_code = str(item.get("status_code") or "").casefold()
        status = "live" if status_code == "live" else (
            "finished" if status_code in {"finished", "final"} else
            "retired" if status_code == "retired" else
            str(item.get("status") or status_code or "unknown")
        )
        parsed.append(SportStatsMatch(
            player1=p1,
            player2=p2,
            tournament_name=tournament,
            status=status,
            sets=(_sets(first.get("sets_won")), _sets(second.get("sets_won"))),
            set_scores=_scores(item),
            match_format=_format(item, tournament),
            event_key="sportstatsapi:" + str(event_id),
            winner1=first.get("winner") is True,
            winner2=second.get("winner") is True,
        ))
    return parsed


def _api_key(api_key=None):
    key = (api_key if api_key is not None else os.environ.get("SPORTSTATS_KEY", "")).strip()
    if not key or "…" in key or "..." in key:
        raise RuntimeError(
            "SPORTSTATS_KEY is missing or contains an ellipsis. Replace it in GitHub Secrets with the full key."
        )
    return key


def _get(url, params=None, api_key=None, session=requests):
    response = session.get(
        url,
        headers={"Authorization": "Bearer " + _api_key(api_key), "Accept": "application/json"},
        params=params or {},
        timeout=25,
    )
    if response.status_code == 401:
        raise RuntimeError("SportStatsAPI rejected SPORTSTATS_KEY (401). Check the saved secret.")
    if response.status_code == 403:
        raise RuntimeError("SportStatsAPI denied this endpoint (403); check free-plan access.")
    if response.status_code == 429:
        raise RuntimeError("SportStatsAPI daily quota reached (429).")
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise RuntimeError("SportStatsAPI returned an unsuccessful response.")
    return payload


def fetch_live_matches(api_key=None, session=requests):
    payload = _get(BASE_URL + "/live", api_key=api_key, session=session)
    matches = [m for m in parse_matches(payload) if m.status == "live"]
    print("SPORTSTATSAPI LIVE ROWS:", len(matches))
    print("SPORTSTATSAPI LIVE DATA AGE: free-plan feed may be delayed up to 15 minutes")
    return matches


def fetch_recent_results(days_back=14, api_key=None, session=requests):
    today = date.today()
    params = {
        "date_from": (today - timedelta(days=days_back)).isoformat(),
        "date_to": today.isoformat(),
        "status": "Finished",
        "limit": 100,
        "offset": 0,
    }
    payload = _get(BASE_URL, params=params, api_key=api_key, session=session)
    rows = parse_matches(payload)
    meta = payload.get("meta") or {}
    if meta.get("has_more") or int(meta.get("total") or len(rows)) > len(rows):
        raise RuntimeError(
            "SportStatsAPI result window exceeds one 100-row page. No cleanup applied; narrow or page the result window."
        )
    finished = [m for m in rows if m.status == "finished"]
    print("SPORTSTATSAPI FINISHED RESULTS:", len(finished))
    print("SPORTSTATSAPI RESULT WINDOW:", params["date_from"], "to", params["date_to"])
    return finished


def is_deciding_set_started(match):
    if match.status != "live" or match.match_format != "BO3" or match.sets != (1, 1):
        return False
    return len(match.set_scores) >= 3 and bool(
        re.fullmatch(r"\d+-\d+(?:\(\d+\))?", match.set_scores[2])
    )


def is_confirmed_finished(match):
    if match.status != "finished" or match.match_format not in {"BO3", "BO5"}:
        return False
    if match.winner1 == match.winner2 or len(match.set_scores) < 2:
        return False
    if match.sets not in {(2, 0), (0, 2), (2, 1), (1, 2), (3, 0), (0, 3), (3, 1), (1, 3), (3, 2), (2, 3)}:
        return False
    return all(bool(re.fullmatch(r"\d+-\d+(?:\(\d+\))?", score)) for score in match.set_scores)
