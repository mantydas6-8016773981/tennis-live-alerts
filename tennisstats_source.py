"""TennisStats247 live-board adapter. Fails closed when page structure is unknown."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.tennisstats247.com/"
TIMEOUT = 25
USER_AGENT = "Mozilla/5.0 (compatible; TennisStats247Monitor/1.0)"
PLAYER_PATH_RE = re.compile(r"/players?/|/player-profile/", re.I)
SET_RE = re.compile(r"\(\s*(\d+)\s*-\s*(\d+)(?:\s*\(\d+\))?\s*\)")
DATE_RE = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
SET_STATUS_RE = re.compile(r"\bSet\s*(\d+)\b", re.I)
GRAND_SLAM_RE = re.compile(r"Australian Open|Roland Garros|French Open|Wimbledon|US Open", re.I)


@dataclass(frozen=True)
class TennisStatsMatch:
    event_key: str
    player1: str
    player2: str
    status: str
    sets: str
    set_scores: tuple[str, ...]
    match_format: str
    tournament_name: str
    match_date: str = ""


def _get(session, url):
    response = session.get(url, timeout=TIMEOUT)
    response.raise_for_status()
    if not response.text or len(response.text) < 300:
        raise RuntimeError(f"TennisStats247 returned an unexpectedly short page: {url}")
    return response.text


def _is_completed_set(a, b):
    return max(a, b) >= 6 and abs(a - b) >= 2 or max(a, b) >= 7 and abs(a - b) >= 1


def _sets_won(scores):
    wins = [0, 0]
    for raw in scores:
        match = SET_RE.search(raw)
        if not match:
            continue
        a, b = map(int, match.groups())
        if not _is_completed_set(a, b):
            break
        wins[0 if a > b else 1] += 1
    return f"{wins[0]}-{wins[1]}"


def is_deciding_set_started(match):
    """True only when a BO3 match is actively playing an incomplete third set."""
    if match.match_format != "BO3" or match.sets != "1-1" or len(match.set_scores) < 3:
        return False
    if re.search(r"FT|finished|cancel|ret\\.?|walkover|\\bw/o\\b", str(match.status or ""), re.I):
        return False
    third = SET_RE.search(str(match.set_scores[2]))
    if not third:
        return False
    a, b = map(int, third.groups())
    # A completed third set cannot trigger a "deciding set started" alert.
    if _is_completed_set(a, b):
        return False
    status_set = SET_STATUS_RE.search(str(match.status or ""))
    return not status_set or int(status_set.group(1)) == 3



def is_confirmed_finished(match):
    """Require a complete BO3 score proving that one player won two sets."""
    if match.match_format != "BO3":
        return False
    if re.search(r"cancel|ret\.?|walkover|\bw/o\b", str(match.status or ""), re.I):
        return False
    if not match.set_scores or len(match.set_scores) not in (2, 3):
        return False
    wins = [0, 0]
    for raw in match.set_scores:
        score = SET_RE.search(raw)
        if not score:
            return False
        a, b = map(int, score.groups())
        if not _is_completed_set(a, b):
            return False
        wins[0 if a > b else 1] += 1
    return max(wins) == 2 and wins[0] != wins[1] and match.sets in {"2-0", "0-2", "2-1", "1-2"}

def _tournament_links(html):
    soup = BeautifulSoup(html, "html.parser")
    found = []
    seen = set()
    for anchor in soup.find_all("a", href=True):
        href = urljoin(BASE_URL, anchor["href"])
        parsed = urlparse(href)
        if parsed.netloc.lower() != urlparse(BASE_URL).netloc.lower():
            continue
        if "/tournaments/" not in parsed.path.lower():
            continue
        if len([part for part in parsed.path.split("/") if part]) < 4:
            continue
        clean = parsed._replace(query="", fragment="").geturl()
        if clean not in seen:
            seen.add(clean)
            found.append(clean)
    return found


def _row_candidates(soup):
    """Return individual match containers, never whole tables with many matches."""
    def is_single_match(node):
        names = []
        for anchor in node.find_all("a", href=True):
            href = urlparse(anchor["href"]).path
            name = anchor.get_text(" ", strip=True)
            if PLAYER_PATH_RE.search(href) and name and name not in names:
                names.append(name)
        score_count = len(SET_RE.findall(node.get_text(" ", strip=True)))
        return len(names) == 2 and 0 <= score_count <= 5

    table_rows = [row for row in soup.find_all("tr") if is_single_match(row)]
    if table_rows:
        return table_rows

    # Alternate mobile/card layout. Require exactly two player links and a
    # plausible number of set scores so a parent tournament panel is not
    # mistaken for one enormous match row.
    candidates = [
        node for node in soup.find_all(["article", "li", "div"])
        if is_single_match(node)
    ]
    result, seen = [], set()
    for node in sorted(candidates, key=lambda item: len(item.get_text(" ", strip=True))):
        value = node.get_text(" ", strip=True)
        if value not in seen:
            seen.add(value)
            result.append(node)
    return result

def _parse_tournament_page(url, html):
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.find("h1")
    tournament = heading.get_text(" ", strip=True) if heading else urlparse(url).path.rstrip("/").split("/")[-1].replace("-", " ")
    matches = []
    candidate_rows = _row_candidates(soup)
    if not candidate_rows:
        player_anchors = [
            (a.get_text(" ", strip=True), a.get("href", ""))
            for a in soup.find_all("a", href=True)
            if PLAYER_PATH_RE.search(urlparse(a["href"]).path)
        ]
        row_samples = []
        for tr in soup.find_all("tr")[:8]:
            tr_text = tr.get_text(" ", strip=True)
            tr_players = [
                a.get_text(" ", strip=True) for a in tr.find_all("a", href=True)
                if PLAYER_PATH_RE.search(urlparse(a["href"]).path)
            ]
            row_samples.append({"text": tr_text[:260], "players": tr_players[:4]})
        print("TENNISSTATS247_PAGE_SCHEMA", url, "html_chars=", len(html),
              "table_rows=", len(soup.find_all("tr")),
              "player_anchors=", len(player_anchors),
              "player_anchor_sample=", player_anchors[:4],
              "row_samples=", row_samples,
              "body_text=", soup.get_text(" ", strip=True)[:350])
    for node in candidate_rows:
        links = []
        for anchor in node.find_all("a", href=True):
            href = urlparse(anchor["href"]).path
            name = anchor.get_text(" ", strip=True)
            if PLAYER_PATH_RE.search(href) and name and name not in links:
                links.append(name)
        if len(links) < 2:
            continue
        player1, player2 = links[0], links[1]
        text = node.get_text(" ", strip=True)
        # Only singles rows are eligible; doubles names contain a slash.
        if "/" in player1 or "/" in player2:
            continue
        score_matches = list(SET_RE.finditer(text))
        set_scores = tuple(m.group(0) for m in score_matches)
        status_match = SET_STATUS_RE.search(text)
        if re.search(r"\\b(Cancelled|Canc\\.|Ret\\.|W/O|Walkover)\\b", text, re.I):
            status = "Cancelled"
        elif re.search(r"\\b(FT|Finished)\\b", text, re.I):
            status = "FT"
        elif not set_scores:
            # Fixtures are listed as "Player vs Player" before first serve.
            status = "Scheduled"
        elif status_match:
            status = f"Set {status_match.group(1)}"
        elif len(set_scores) >= 3:
            third = SET_RE.search(set_scores[2])
            if third:
                a, b = map(int, third.groups())
                status = "Set 3" if not _is_completed_set(a, b) else "FT"
            else:
                status = "LIVE"
        elif re.search(r"\\bLIVE\\b", text, re.I):
            status = "LIVE"
        else:
            provisional = TennisStatsMatch(
                event_key="temporary", player1=player1, player2=player2,
                status="", sets=_sets_won(set_scores), set_scores=set_scores,
                match_format="BO5" if GRAND_SLAM_RE.search(tournament) else "BO3",
                tournament_name=tournament,
            )
            status = "FT" if is_confirmed_finished(provisional) else "LIVE"
        date_match = DATE_RE.search(text)
        match_date = date_match.group(1) if date_match else ""
        match_format = "BO5" if GRAND_SLAM_RE.search(tournament) else "BO3"
        identity = "|".join((url, match_date, *sorted((player1.casefold(), player2.casefold()))))
        event_key = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        matches.append(TennisStatsMatch(
            event_key=event_key,
            player1=player1,
            player2=player2,
            status=status,
            sets=_sets_won(set_scores),
            set_scores=set_scores,
            match_format=match_format,
            tournament_name=tournament,
            match_date=match_date,
        ))
    return matches



def _deduplicate_matches(matches):
    """Collapse the same player pair/date/tournament repeated on linked pages."""
    from match_identity import pair_key, normalize_tournament

    unique = {}
    for match in matches:
        identity = (
            normalize_tournament(match.tournament_name),
            match.match_date,
            pair_key(match.player1, match.player2),
        )
        if not identity[2]:
            continue
        previous = unique.get(identity)
        rank = (
            int(is_confirmed_finished(match)),
            len(match.set_scores),
            int(bool(SET_STATUS_RE.search(str(match.status or "")))),
        )
        if previous is None:
            unique[identity] = match
        else:
            previous_rank = (
                int(is_confirmed_finished(previous)),
                len(previous.set_scores),
                int(bool(SET_STATUS_RE.search(str(previous.status or "")))),
            )
            if rank > previous_rank:
                unique[identity] = match
    return list(unique.values())

def fetch_board(wanted_pairs, include_tournament_history=True):
    """Fetch the current TennisStats247 tournament pages and return watched pairs."""
    session = requests.Session()
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Cache-Control": "no-cache",
    })
    home_html = _get(session, BASE_URL)
    urls = _tournament_links(home_html)
    if not urls:
        raise RuntimeError("No TennisStats247 tournament links were found on the homepage; refusing an empty-board result.")
    # The homepage links current tournament boards. The flag is retained as part
    # of the public adapter interface for the monitor script.
    matches = []
    page_errors = []
    for url in urls:
        try:
            page_matches = _parse_tournament_page(url, _get(session, url))
            matches.extend(page_matches)
        except requests.RequestException as exc:
            page_errors.append(f"{url}: {type(exc).__name__}: {exc}")
    if not matches and page_errors:
        raise RuntimeError("All TennisStats247 tournament pages failed: " + " | ".join(page_errors[:5]))
    matches = _deduplicate_matches(matches)
    # Return the complete parsed board, not only exact watchlist hits. The
    # caller performs strict identity matching; keeping unmatched rows is
    # essential for useful near-match diagnostics and safe alias review.
    from match_identity import pair_key
    wanted = {tuple(pair) for pair in wanted_pairs}
    exact_hits = [
        match for match in matches
        if pair_key(match.player1, match.player2) in wanted
    ]
    print(
        "TENNISSTATS247_SOURCE_DIAGNOSTICS",
        f"tournament_pages={len(urls)}",
        f"deduplicated_match_rows={len(matches)}",
        f"watched_pair_hits={len(exact_hits)}",
        f"page_errors={len(page_errors)}",
    )
    for error in page_errors[:10]:
        print("TENNISSTATS247_PAGE_WARNING", error)
    return matches
