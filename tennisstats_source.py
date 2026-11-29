"""Single-source TennisStats247 parser and conservative event identity.

This module is deliberately read-only. It does not edit Matches.txt or send alerts.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup

BOARD_URL = "https://www.tennisstats247.com/"
USER_AGENT = "Mozilla/5.0 (compatible; TennisAlerts/1.0)"


@dataclass(frozen=True)
class TennisStatsMatch:
    player1: str
    player2: str
    player_ids: tuple[str, str]
    tournament_name: str
    tournament_path: str
    match_date: str
    status: str
    sets: tuple[int, ...]
    set_scores: tuple[str, ...]
    match_format: str
    event_key: str
    source_url: str


def _text(node):
    return node.get_text(" ", strip=True) if node else ""


def _event_dates(soup):
    """Map order-independent player names + tournament to JSON-LD event date."""
    result = {}
    for node in soup.select('script[type="application/ld+json"]'):
        try:
            payload = json.loads(node.string or node.get_text())
        except (json.JSONDecodeError, TypeError):
            continue
        for obj in (payload if isinstance(payload, list) else [payload]):
            if not isinstance(obj, dict) or obj.get("@type") != "SportsEvent":
                continue
            competitors = obj.get("competitor") or []
            names = sorted(
                str(p.get("name", "")).strip().casefold()
                for p in competitors if isinstance(p, dict)
            )
            tournament = str((obj.get("superEvent") or {}).get("name", "")).strip().casefold()
            start = str(obj.get("startDate", ""))[:10]
            if len(names) == 2 and all(names) and start:
                result[(tuple(names), tournament)] = start
    return result


def _status(card):
    status_node = card.select_one(".match-time-col span")
    if not status_node:
        return "unknown"
    classes = " ".join(status_node.get("class", [])).lower()
    label = _text(status_node).lower()
    if "match-status--ft" in classes or label in {"ft", "finished", "ended"}:
        return "finished"
    if "match-status--abnormal" in classes or label in {
        "cancelled", "canceled", "walkover", "retired", "abandoned", "postponed"
    }:
        return "abnormal"
    if "match-status--live" in classes or label in {"live", "in play", "in-play"}:
        return "live"
    if status_node.select_one(".local-time") or re.search(r"\b\d{1,2}:\d{2}\b", label):
        return "scheduled"
    return "unknown"


def _h2h_player_ids(card):
    links = card.select('a[href*="/h2h/"]')
    for link in links:
        path = urlparse(link.get("href", "")).path
        match = re.search(r"/h2h/[^/]*-(\d+)-(\d+)/?$", path)
        if match:
            return tuple(sorted((match.group(1), match.group(2))))
    return None


def _score(card):
    score_node = card.select_one(".set-scores")
    if not score_node:
        return (), ()
    raw = re.findall(r"(\d+)\s*[-:]\s*(\d+)", _text(score_node))
    scores = tuple(f"{a}-{b}" for a, b in raw)
    # Player set wins are derived from displayed set scores; tie-break points
    # are not represented as additional sets.
    wins = [0, 0]
    for a, b in raw:
        ga, gb = int(a), int(b)
        # A live partial set (for example 5-3 or 6-5) must remain in
        # set_scores for state detection, but must not count as a won set.
        completed = (max(ga, gb) >= 6 and abs(ga - gb) >= 2) or (
            max(ga, gb) == 7 and min(ga, gb) == 6
        )
        if not completed:
            continue
        if ga > gb:
            wins[0] += 1
        elif gb > ga:
            wins[1] += 1
    return tuple(wins), scores


def parse_board_html(html: str, source_url: str = BOARD_URL):
    soup = BeautifulSoup(html, "html.parser")
    dates = _event_dates(soup)
    parsed = []
    for card in soup.select("div.league-panel div.match-player-row"):
        card = card.parent.parent
        rows = card.select("div.match-player-row")
        if len(rows) != 2:
            continue
        names = [_text(row.select_one("span.truncate")) for row in rows]
        if not all(names) or "/" in names[0] or "/" in names[1]:
            continue
        ids = _h2h_player_ids(card)
        panel = card.find_parent("div", class_="league-panel")
        tournament_link = panel.select_one("a.tournament-link") if panel else None
        tournament_name = _text(tournament_link)
        tournament_path = urlparse(tournament_link.get("href", "")).path if tournament_link else ""
        if not ids or not tournament_path or not tournament_name:
            # No guessed player identity or tournament identity.
            continue
        tournament_slug = tournament_path.rstrip("/")
        pair = tuple(sorted(name.casefold() for name in names))
        match_date = dates.get((pair, tournament_name.casefold()), "")
        # A date is required to prevent collisions when the same players meet
        # more than once in the same event/tournament series.
        if not match_date:
            # The visible tournament label includes event-type suffixes while
            # JSON-LD superEvent often contains only the short tournament name.
            # Accept a date only when this player pair maps to exactly one date
            # across the entire board snapshot.
            candidates = [d for (p, _t), d in dates.items() if set(p) == set(pair)]
            if len(set(candidates)) == 1:
                match_date = candidates[0]
        if not match_date:
            continue
        event_key = "|".join((match_date, tournament_slug, *ids))
        sets, set_scores = _score(card)
        parsed.append(TennisStatsMatch(
            player1=names[0],
            player2=names[1],
            player_ids=ids,
            tournament_name=tournament_name,
            tournament_path=tournament_slug,
            match_date=match_date,
            status=_status(card),
            sets=sets,
            set_scores=set_scores,
            match_format="unknown",
            event_key=event_key,
            source_url=source_url,
        ))
    # Avoid duplicated card nodes caused by selecting each player row.
    unique = {}
    for match in parsed:
        unique[match.event_key] = match
    return list(unique.values())


def fetch_board(session=None):
    client = session or requests.Session()
    response = client.get(BOARD_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    return parse_board_html(response.text, response.url)


def is_deciding_set_started(match: TennisStatsMatch) -> bool:
    """Fail closed: format is not exposed, so no match can pass this gate."""
    return (
        match.match_format == "BO3"
        and match.status == "live"
        and match.sets == (1, 1)
        and len(match.set_scores) >= 3
    )


def is_confirmed_finished(match: TennisStatsMatch) -> bool:
    return match.status == "finished" and len(match.set_scores) >= 2
