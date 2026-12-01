"""SkyFair public in-play tennis board adapter for Resource A."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

from match_identity import normalize_name

BASE_URL = "https://fair247.live/in-play"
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


def _event_id_from_link(link):
    href = str(link.get("href") or "")
    query = parse_qs(urlparse(href).query)
    event_id = (query.get("id") or query.get("eventId") or [""])[0]
    if not event_id:
        event_id = str(link.get("data-game") or "").strip()
    if not event_id:
        for parent in link.parents:
            event_id = str(parent.get("data-game") or "").strip()
            if event_id:
                break
            if parent.name in ("section", "body"):
                break
    return event_id


def _parse_generic_live_link(link):
    text = re.sub(r"\s+", " ", link.get_text(" ", strip=True))
    if not re.search(r"\b(in[ -]?play|live)\b", text, re.IGNORECASE):
        return None
    event_id = _event_id_from_link(link)
    match = re.search(r"(.+?)\s+(\d+)\)\s*(\d+)\s*[-:]\s*(\d+)\s*\((\d+)\)\s+(.+)$", text, re.IGNORECASE)
    if not match:
        # Some SkyFair mirror rows identify an event as In-Play but omit the
        # score on the board. Keep the live event for pair coverage, while
        # leaving format/score unknown so it can never trigger a decider alert.
        names = re.match(r"^(?:in[ -]?play|live)\s+(.+?)\s+v\s+(.+?)$", text, re.IGNORECASE)
        if not names or not event_id:
            return None
        return SkyFairMatch(
            names.group(1).strip(), names.group(2).strip(), "", "live",
            (0, 0), (), "unknown", "skyfair:" + event_id
        )
    prefix, sets1, games1, games2, sets2, suffix = match.groups()
    player1 = re.sub(r"^.*?\b(?:in[ -]?play|live)\b\s*", "", prefix, flags=re.IGNORECASE).strip(" :-")
    suffix_tokens = suffix.strip(" :-").split()
    while suffix_tokens and re.fullmatch(r"(?:\d+(?:\.\d+)?){1,}", suffix_tokens[-1]):
        suffix_tokens.pop()
    player2 = " ".join(suffix_tokens).strip(" :-")
    if not player1 or not player2 or not event_id:
        return None
    score = _parse_score(f"{sets1}) {games1} - {games2} ({sets2})")
    if not score:
        return None
    sets, set_scores = score
    return SkyFairMatch(player1, player2, "", "live", sets, set_scores, "BO3", "skyfair:" + event_id)


def parse_live_board(html):
    """Parse live tennis rows using legacy classes or current heading/link structure."""
    soup = BeautifulSoup(html, "html.parser")
    parsed, seen = [], set()
    for section in soup.select("section.match-list"):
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
            direct_text = [str(node).strip() for node in strong.find_all(string=True, recursive=False) if str(node).strip()]
            event_id = str(row.get("data-game") or "").strip()
            score = _parse_score(score_node.get_text(" ", strip=True))
            if len(direct_text) < 2 or not event_id:
                continue
            sets, set_scores = score if score else ((0, 0), ())
            match_format = "BO3" if score else "unknown"
            parsed.append(SkyFairMatch(direct_text[0], direct_text[-1], "", "live", sets, set_scores, match_format, "skyfair:" + event_id))
            seen.add(event_id)
    heading_tags = {"h1", "h2", "h3", "h4", "h5", "h6"}
    for heading in soup.find_all(list(heading_tags)):
        if heading.get_text(" ", strip=True).casefold() != "tennis":
            continue
        for node in heading.next_elements:
            if getattr(node, "name", None) in heading_tags:
                break
            if getattr(node, "name", None) != "a":
                continue
            match = _parse_generic_live_link(node)
            if match and match.event_key.split(":", 1)[-1] not in seen:
                parsed.append(match)
                seen.add(match.event_key.split(":", 1)[-1])
    return parsed

def fetch_live_matches(session=requests, sleep=time.sleep):
    """Fetch the live board with bounded retries for transient network/provider failures."""
    response = None
    last_error = None
    for attempt in range(2):
        try:
            response = session.get(
                BASE_URL + "?tab=in-play&_ts=" + str(time.time_ns()),
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml",
                    "Cache-Control": "no-cache, no-store, max-age=0",
                    "Pragma": "no-cache",
                },
                timeout=5,
            )
        except requests.RequestException as exc:
            last_error = exc
            if attempt == 1:
                raise RuntimeError("SkyFair in-play request failed after 2 attempts: " + str(exc)) from exc
            print("SKYFAIR RETRY: network error on attempt", attempt + 1)
            sleep(1)
            continue

        if response.status_code == 403:
            raise RuntimeError("SkyFair denied the public in-play page (403).")
        if response.status_code in (429, 500, 502, 503, 504):
            last_error = RuntimeError("HTTP " + str(response.status_code))
            if attempt == 1:
                if response.status_code == 429:
                    raise RuntimeError("SkyFair rate-limited the in-play request after 2 attempts (429).")
                response.raise_for_status()
            print("SKYFAIR RETRY: transient HTTP", response.status_code, "on attempt", attempt + 1)
            sleep(1)
            continue
        response.raise_for_status()
        break
    else:
        raise RuntimeError("SkyFair in-play request failed after 2 attempts: " + str(last_error))
    print(
        "SKYFAIR RESPONSE FRESHNESS:",
        "Date =", getattr(response, "headers", {}).get("Date", "unreported"),
        "| Age =", getattr(response, "headers", {}).get("Age", "unreported"),
        "| Cache =", getattr(response, "headers", {}).get("X-Cache", "unreported"),
    )
    soup = BeautifulSoup(response.text, "html.parser")
    tennis_heading = any(
        heading.get_text(" ", strip=True).casefold() == "tennis"
        for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
    )
    if not tennis_heading:
        # A navigation link labelled "Tennis" is not proof that the live board
        # contains a Tennis section. When the normal In-Play board is present
        # but currently lists other sports only, report zero exposed tennis
        # rows instead of claiming that a Tennis section was found.
        page_title = soup.title.get_text(" ", strip=True).casefold() if soup.title else ""
        other_sport_headings = {
            heading.get_text(" ", strip=True).casefold()
            for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
        }
        if "in-play" in page_title and other_sport_headings.intersection({"cricket", "soccer", "football"}):
            raise RuntimeError(
                "SkyFair In-Play board loaded, but its Tennis section is absent. "
                "This is a provider/feed-coverage failure, not proof that zero watched matches are live. "
                "No alerts or cleanup decisions can be verified from this response."
            )
        preview = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:240]
        raise RuntimeError("SkyFair response is not a recognisable In-Play board; page text starts: " + preview)
    matches = parse_live_board(response.text)
    print("SKYFAIR LIVE TENNIS ROWS:", len(matches))
    if not matches:
        print("SKYFAIR STATUS: Tennis section found; there are currently no live tennis rows.")
    return matches

def source_player_matches(watchlist_name, source_label):
    """Match full watchlist names to SkyFair's shortened surname/initial labels conservatively."""
    def words(value):
        return re.findall(r"[a-z0-9]+", str(value or "").casefold())

    wanted = words(normalize_name(watchlist_name))
    raw_source = str(source_label or "").strip()
    # Apply only explicit, reviewed provider aliases. This handles provider
    # name-order variants (for example "Teodor Pieleanu Rares") without
    # weakening the conservative abbreviated-name matcher.
    canonical_source = normalize_name(raw_source)
    raw_normalized = " ".join(words(raw_source))
    if canonical_source != raw_normalized:
        source = words(canonical_source)
    elif "," in raw_source:
        # Some scoreboards use "Surname, Initial" (for example,
        # "Castagnola, L"). Convert that to the same token order as the
        # canonical full name before applying the conservative matcher.
        surname, given = raw_source.split(",", 1)
        source = words(given) + words(surname)
    else:
        source = words(raw_source)
    if not wanted or not source or source[-1] != wanted[-1] or len(source) > len(wanted):
        return False
    if len(source) == 1:
        return source[0] == wanted[-1]
    first = source[0]
    # Providers use surname tails (e.g. "Guillen Meza") or an initial/
    # abbreviated first name followed by one or more surname tokens
    # (e.g. "J Martin Manzano", "Ol Prihodko").
    surname_tail = source == wanted[-len(source):]
    if len(source) >= 2:
        first_name_prefix = (
            wanted[0].startswith(first)
            and len(first) <= len(wanted[0])
            and source[1:] == wanted[-(len(source) - 1):]
        )
        surname_pair = len(source) == 2 and len(wanted) >= 2 and first == wanted[-2]
        return surname_tail or first_name_prefix or surname_pair
    return source[0] == wanted[-1]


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


def fetch_recent_results(session=requests, sleep=time.sleep):
    """Fetch today/yesterday results with bounded retries for transient provider failures."""
    combined, seen = [], set()
    for day in ("today", "yesterday"):
        url = BASE_URL + "?tab=result&day=" + day + "&sport=tennis"
        response = None
        last_error = None
        for attempt in range(3):
            try:
                response = session.get(
                    url,
                    headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
                    timeout=30,
                )
            except requests.RequestException as exc:
                last_error = exc
                if attempt == 2:
                    raise RuntimeError(
                        "SkyFair " + day + " results request failed after 3 attempts: " + str(exc)
                    ) from exc
                print("SKYFAIR RESULTS RETRY:", day, "| network error | attempt", attempt + 1)
                sleep(2 ** attempt)
                continue

            if response.status_code == 403:
                raise RuntimeError("SkyFair denied the tennis results page (403).")
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = RuntimeError("HTTP " + str(response.status_code))
                if attempt == 2:
                    if response.status_code == 429:
                        raise RuntimeError("SkyFair rate-limited the " + day + " results request after 3 attempts (429).")
                    response.raise_for_status()
                print("SKYFAIR RESULTS RETRY:", day, "| HTTP", response.status_code, "| attempt", attempt + 1)
                sleep(2 ** attempt)
                continue
            response.raise_for_status()
            break
        else:
            raise RuntimeError("SkyFair " + day + " results request failed: " + str(last_error))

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
