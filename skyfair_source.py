"""SkyFair public in-play tennis board adapter for Resource A."""
from __future__ import annotations

import re
from dataclasses import dataclass

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://skyxch.vip/in-play"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"


@dataclass(frozen=True)
class SkyFairMatch:
    player1: str
    player2: str
    tournament_name: str
    status: str
    sets: tuple[int, int]
    set_scores: tuple[str, ...]
    match_format: str
    event_key: str


def _parse_score(value):
    match = re.fullmatch(r"\s*(\d+)\)\s*(\d+)\s*-\s*(\d+)\s*\((\d+)\)\s*", str(value or ""))
    if not match:
        return None
    sets1, games1, games2, sets2 = (int(part) for part in match.groups())
    if sets1 > 2 or sets2 > 2 or games1 > 7 or games2 > 7:
        return None
    return (sets1, sets2), (f"{sets1}-{sets2}", f"{games1}-{games2}")


def parse_live_board(html):
    """Parse only rows inside the Tennis section, never other sports or upcoming fixtures."""
    soup = BeautifulSoup(html, "html.parser")
    parsed = []
    sections = soup.select("section.match-list")
    for section in sections:
        heading = section.select_one("h2.list-title")
        if not heading or "tennis" not in heading.get_text(" ", strip=True).casefold():
            continue
        for row in section.select(".match-row"):
            status = row.select_one(".match-status.live")
            info = row.select_one("a.match-info")
            strong = row.select_one(".match-name strong")
            score_node = strong.select_one("span.score") if strong else None
            if not status or not info or not strong or not score_node:
                continue
            direct_text = [
                str(node).strip()
                for node in strong.find_all(string=True, recursive=False)
                if str(node).strip()
            ]
            if len(direct_text) < 2:
                continue
            player1, player2 = direct_text[0], direct_text[-1]
            if not player1 or not player2:
                continue
            score = _parse_score(score_node.get_text(" ", strip=True))
            sets, set_scores = score if score else ((0, 0), ())
            event_id = str(row.get("data-game") or "").strip()
            if not event_id:
                continue
            parsed.append(SkyFairMatch(
                player1=player1,
                player2=player2,
                tournament_name="",
                status="live",
                sets=sets,
                set_scores=set_scores,
                match_format="BO3",
                event_key="skyfair:" + event_id,
            ))
    return parsed


def fetch_live_matches(session=requests):
    response = session.get(
        BASE_URL,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
        timeout=30,
    )
    if response.status_code == 403:
        raise RuntimeError("SkyFair denied the public in-play page (403).")
    if response.status_code == 429:
        raise RuntimeError("SkyFair rate-limited the in-play request (429).")
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    tennis_sections = [
        section for section in soup.select("section.match-list")
        if (section.select_one("h2.list-title") and
            "tennis" in section.select_one("h2.list-title").get_text(" ", strip=True).casefold())
    ]
    if not tennis_sections:
        raise RuntimeError("SkyFair page loaded but the Tennis section is missing; refusing to treat it as a valid feed.")
    matches = parse_live_board(response.text)
    print("SKYFAIR LIVE TENNIS ROWS:", len(matches))
    if not matches:
        print("SKYFAIR STATUS: Tennis section found; there are currently no live tennis rows.")
    return matches


def source_player_matches(watchlist_name, source_label):
    """Match full watchlist names to SkyFair's shortened surname/initial labels conservatively."""
    def words(value):
        return re.findall(r"[a-z0-9]+", str(value or "").casefold())

    wanted, source = words(watchlist_name), words(source_label)
    if not wanted or not source or source[-1] != wanted[-1] or len(source) > len(wanted):
        return False
    if len(source) == 1:
        return source[0] == wanted[-1]
    if len(source) == 2:
        first = source[0]
        # Providers use either a surname pair (e.g. "Guillen Meza") or first-name initial/prefix + surname.
        surname_pair = len(wanted) >= 2 and first == wanted[-2]
        first_name_prefix = wanted[0].startswith(first) and len(first) <= len(wanted[0])
        return surname_pair or first_name_prefix
    return source == wanted[-len(source):]


def is_deciding_set_started(match, tournament_name=""):
    """Fail closed on visible best-of-five tournaments and incomplete score rows."""
    tournament = re.sub(r"[^a-z0-9]+", " ", str(tournament_name or "").casefold()).strip()
    best_of_five_event = any(name in tournament for name in (
        "australian open", "roland garros", "french open", "wimbledon", "us open",
    ))
    return (
        not best_of_five_event
        and match.status == "live"
        and match.match_format == "BO3"
        and match.sets == (1, 1)
        and len(match.set_scores) == 2
        and bool(re.fullmatch(r"\d+-\d+", match.set_scores[1]))
    )


@dataclass(frozen=True)
class SkyFairResult:
    player1: str
    player2: str
    winner: str
    result_date: str
    status: str = "finished"
    event_key: str = ""


def parse_result_board(html):
    """Parse explicit Winner records from SkyFair's Result page."""
    soup = BeautifulSoup(html, "html.parser")
    results = []
    for card in soup.select("summary.results-event"):
        teams = card.select_one(".results-event-team")
        title = card.select_one(".results-event-score-title")
        winner_node = card.select_one(".results-event-score")
        date_node = card.select_one(".results-event-team-date")
        if not teams or not title or not winner_node or not date_node:
            continue
        if title.get_text(" ", strip=True).casefold() != "winner":
            continue
        pair = re.split(r"\s+v\s+", teams.get_text(" ", strip=True), maxsplit=1, flags=re.IGNORECASE)
        if len(pair) != 2 or not all(part.strip() for part in pair):
            continue
        winner = winner_node.get_text(" ", strip=True)
        if winner not in pair:
            continue
        result_date = date_node.get_text(" ", strip=True)
        results.append(SkyFairResult(
            player1=pair[0].strip(), player2=pair[1].strip(), winner=winner,
            result_date=result_date,
            event_key="skyfair-result:" + result_date + ":" + "|".join(pair),
        ))
    return results


def fetch_recent_results(session=requests):
    """Fetch SkyFair tennis results for today and yesterday (site-local dates)."""
    combined, seen = [], set()
    for day in ("today", "yesterday"):
        url = BASE_URL + "?tab=result&day=" + day + "&sport=tennis"
        response = session.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            timeout=30,
        )
        if response.status_code == 403:
            raise RuntimeError("SkyFair denied the tennis results page (403).")
        if response.status_code == 429:
            raise RuntimeError("SkyFair rate-limited the tennis results request (429).")
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        if not soup.title or "result" not in soup.title.get_text(" ", strip=True).casefold():
            raise RuntimeError("SkyFair returned an unexpected page instead of the Result board.")
        rows = parse_result_board(response.text)
        print("SKYFAIR RESULTS DAY:", day, "| ROWS:", len(rows))
        for row in rows:
            identity = (row.result_date, row.player1.casefold(), row.player2.casefold(), row.winner.casefold())
            if identity not in seen:
                seen.add(identity)
                combined.append(row)
    print("SKYFAIR COMPLETED TENNIS RESULTS:", len(combined))
    return combined


def is_confirmed_finished_result(result):
    return (
        result.status == "finished"
        and bool(result.player1.strip()) and bool(result.player2.strip())
        and result.winner in {result.player1, result.player2}
        and bool(result.result_date.strip()) and bool(result.event_key.strip())
    )
