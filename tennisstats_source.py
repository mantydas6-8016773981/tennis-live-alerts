"""TennisStats247 board + tournament match-data parser (single source)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from urllib.parse import urlparse
import requests
from bs4 import BeautifulSoup
from match_identity import pair_key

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


def _status(card):
    # TennisStats247 uses different status nodes for live and finished cards.
    classes = " ".join(" ".join(node.get("class", [])) for node in card.select("[class]")).lower()
    if "match-status--ft" in classes:
        return "finished"
    if "match-status--abnormal" in classes:
        return "abnormal"
    if card.select_one(".match-status--live, .match-status--live-label, .live-text"):
        return "live"
    status_node = card.select_one(".match-time-col span")
    label = _text(status_node).lower()
    if label in {"ft", "finished", "ended"}:
        return "finished"
    if label in {"cancelled", "canceled", "walkover", "retired", "abandoned", "postponed"}:
        return "abnormal"
    if label in {"live", "in play", "in-play", "in progress", "in_progress", "playing"}:
        return "live"
    if status_node and (status_node.select_one(".local-time") or re.search(r"\b\d{1,2}:\d{2}\b", label)):
        return "scheduled"
    return "unknown"

def _h2h_player_ids(card):
    for link in card.select('a[href*="/h2h/"]'):
        path = urlparse(link.get("href", "")).path
        match = re.search(r"/h2h/[^/]*-(\d+)-(\d+)/?$", path)
        if match:
            return tuple(sorted((match.group(1), match.group(2))))
    return ()


def _score(card):
    score_node = card.select_one(".set-scores")
    if not score_node:
        return (), ()
    raw = re.findall(r"(\d+)\s*[-:]\s*(\d+)", _text(score_node))
    scores = tuple(f"{a}-{b}" for a, b in raw)
    wins = [0, 0]
    for a, b in raw:
        ga, gb = int(a), int(b)
        completed = (max(ga, gb) >= 6 and abs(ga - gb) >= 2) or (
            max(ga, gb) == 7 and min(ga, gb) == 6
        )
        if completed:
            if ga > gb:
                wins[0] += 1
            elif gb > ga:
                wins[1] += 1
    return tuple(wins), scores


def parse_board_html(html: str, source_url: str = BOARD_URL):
    soup = BeautifulSoup(html, "html.parser")
    parsed = []
    seen_cards = set()
    for row in soup.select("div.league-panel div.match-player-row"):
        card = row.parent.parent
        # Process each card once without collapsing separate same-pair matches.
        card_identity = id(card)
        if card_identity in seen_cards:
            continue
        seen_cards.add(card_identity)
        rows = card.select("div.match-player-row")
        if len(rows) != 2:
            continue
        names = [_text(item.select_one("span.truncate")) for item in rows]
        if not all(names) or "/" in names[0] or "/" in names[1]:
            continue
        panel = card.find_parent("div", class_="league-panel")
        tournament_link = panel.select_one("a.tournament-link") if panel else None
        tournament_name = _text(tournament_link)
        tournament_path = urlparse(tournament_link.get("href", "")).path.rstrip("/") if tournament_link else ""
        if not tournament_path or not tournament_name:
            continue
        ids = _h2h_player_ids(card)
        event_key = "|".join([tournament_path, *ids]) if ids else (
            tournament_path + "|" + "|".join(pair_key(names[0], names[1]) or ())
        )
        sets, set_scores = _score(card)
        parsed.append(TennisStatsMatch(
            player1=names[0],
            player2=names[1],
            player_ids=ids,
            tournament_name=tournament_name,
            tournament_path=tournament_path,
            match_date="",
            status=_status(card),
            sets=sets,
            set_scores=set_scores,
            match_format="unknown",
            event_key=event_key,
            source_url=source_url,
        ))
    return parsed


def _extract_tournament_match_objects(html):
    """Extract flat match records embedded in TennisStats247's RSC payload.

    The site serializes match objects inside escaped React server-component
    strings. Normalize escaped quotes, then scan every flat JSON object rather
    than assuming a particular property order or surrounding wrapper shape.
    """
    decoded = re.sub(r'\\+"', '"', html)
    objects = []
    seen = set()
    for found in re.finditer(r"\{[^{}]*\}", decoded, re.DOTALL):
        fragment = found.group(0)
        if '"p1Name"' not in fragment or '"p2Name"' not in fragment:
            continue
        try:
            item = json.loads(fragment)
        except json.JSONDecodeError:
            continue
        if not isinstance(item, dict) or not item.get("p1Name") or not item.get("p2Name"):
            continue
        match_id = str(item.get("id") or "").strip()
        if not match_id or match_id in seen:
            continue
        seen.add(match_id)
        objects.append(item)
    return objects

def _format_from_number_of_sets(value):
    # TennisStats247 may serialize numberOfSets as either a JSON number or
    # a numeric string. It is the sets-to-win target: 2 => BO3; 3 => BO5.
    try:
        target = int(str(value).strip())
    except (TypeError, ValueError):
        return "unknown"
    if target == 2:
        return "BO3"
    if target == 3:
        return "BO5"
    return "unknown"


def _format_from_tournament_metadata(number_of_sets, tournament_path, tournament_name=""):
    """Use explicit source format first, then conservative circuit metadata.

    Men's Grand Slam singles are BO5; women's Grand Slam, ITF and Challenger
    singles are BO3. Unknown/exhibition formats remain unknown.
    """
    explicit = _format_from_number_of_sets(number_of_sets)
    if explicit != "unknown":
        return explicit
    path = str(tournament_path or "").casefold()
    name = str(tournament_name or "").casefold()
    metadata = path + " " + name
    is_women = "/women/" in path or "women" in name or "wta" in path
    is_men = "/men/" in path or "men" in name or "atp" in path
    grand_slam_markers = (
        "australian-open", "australian open", "roland-garros",
        "french-open", "french open", "wimbledon", "us-open", "us open",
    )
    is_grand_slam = any(marker in metadata for marker in grand_slam_markers)
    if is_grand_slam:
        if is_women:
            return "BO3"
        if is_men:
            return "BO5"
        return "unknown"
    bo3_markers = ("itf", "challenger", "futures", "atp-tour", "wta-tour")
    if any(marker in metadata for marker in bo3_markers):
        return "BO3"
    return "unknown"


def _status_from_detail(value):
    label = str(value or "").strip().casefold()
    if label in {"finished", "ft", "ended", "completed"}:
        return "finished"
    if label in {"live", "in play", "in-play", "in progress", "in_progress", "playing"}:
        return "live"
    if label in {"cancelled", "canceled", "walkover", "retired", "abandoned", "postponed"}:
        return "abnormal"
    if label in {"scheduled", "not started", "upcoming"}:
        return "scheduled"
    return "unknown"


def _match_from_tournament_object(item, tournament_path, source_url):
    def integer(value):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return 0
    set_scores = []
    for index in range(1, 6):
        p1 = item.get(f"p1s{index}")
        p2 = item.get(f"p2s{index}")
        if p1 is None or p2 is None:
            continue
        p1_match = re.match(r"\s*(\d+)", str(p1))
        p2_match = re.match(r"\s*(\d+)", str(p2))
        if p1_match and p2_match:
            set_scores.append(f"{p1_match.group(1)}-{p2_match.group(1)}")
    ids = tuple(sorted((str(item.get("p1Id", "")), str(item.get("p2Id", "")))))
    ids = tuple(value for value in ids if value)
    match_id = str(item.get("id", "")).strip()
    event_key = f"{tournament_path}|{match_id}" if match_id else (
        tournament_path + "|" + "|".join(pair_key(item.get("p1Name"), item.get("p2Name")) or ())
    )
    return TennisStatsMatch(
        player1=str(item.get("p1Name") or ""),
        player2=str(item.get("p2Name") or ""),
        player_ids=ids,
        tournament_name=str(item.get("tournamentName") or tournament_path.rsplit("/", 1)[-1]),
        tournament_path=tournament_path,
        match_date=str(item.get("date") or ""),
        status=_status_from_detail(item.get("status")),
        sets=(integer(item.get("p1TotalScore")), integer(item.get("p2TotalScore"))),
        set_scores=tuple(set_scores),
        match_format=_format_from_tournament_metadata(
            item.get("numberOfSets"), tournament_path,
            item.get("tournamentName") or tournament_path.rsplit("/", 1)[-1],
        ),
        event_key=event_key,
        source_url=source_url,
    )


def _enrich_with_tournament_data(matches, client):
    enriched = []
    by_tournament = {}
    for match in matches:
        by_tournament.setdefault(match.tournament_path, []).append(match)

    for tournament_path, tournament_matches in by_tournament.items():
        page_url = BOARD_URL.rstrip("/") + tournament_path + "/"
        response = client.get(page_url, headers={"User-Agent": USER_AGENT}, timeout=30)
        response.raise_for_status()
        source_matches = _extract_tournament_match_objects(response.text)
        source_by_pair = {}
        for item in source_matches:
            key = pair_key(item.get("p1Name"), item.get("p2Name"))
            if key:
                source_by_pair.setdefault(key, []).append(item)

        for match in tournament_matches:
            candidates = []
            if match.player_ids:
                candidates = [
                    item for item in source_matches
                    if tuple(sorted((str(item.get("p1Id", "")), str(item.get("p2Id", "")))))
                    == tuple(sorted(match.player_ids))
                ]
            if not candidates:
                candidates = source_by_pair.get(pair_key(match.player1, match.player2), [])
            if len(candidates) != 1:
                enriched.append(match)
                continue
            item = candidates[0]
            number_of_sets = item.get("numberOfSets")
            ids = tuple(sorted((str(item.get("p1Id", "")), str(item.get("p2Id", "")))))
            ids = tuple(value for value in ids if value)
            match_id = str(item.get("id", "")).strip()
            event_key = f"{tournament_path}|{match_id}" if match_id else match.event_key
            scores = match.set_scores
            sets = match.sets
            # Use source detail status where available; board scores remain the
            # display source for partial deciding-set progress.
            detail_status = _status_from_detail(item.get("status"))
            status = match.status  # The current live-board card is authoritative; never revive stale tournament-page status.
            enriched.append(replace(
                match,
                player1=str(item.get("p1Name") or match.player1),
                player2=str(item.get("p2Name") or match.player2),
                player_ids=ids or match.player_ids,
                match_date=str(item.get("date") or match.match_date),
                status=status,
                sets=sets,
                set_scores=scores,
                match_format=_format_from_tournament_metadata(
                    number_of_sets, tournament_path,
                    item.get("tournamentName") or match.tournament_name,
                ),
                event_key=event_key,
                source_url=page_url,
            ))
    return enriched


def fetch_live_board(session=None, wanted_pairs=None):
    """Fetch only the current live-board cards; reject unrecognised/blocked HTML."""
    client = session or requests.Session()
    response = client.get(BOARD_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    # A successful HTTP response is not enough: a block page or redesign can
    # otherwise look like a valid empty live board and silently hide watched matches.
    soup = BeautifulSoup(response.text, "html.parser")
    if not soup.select_one("a.tournament-link[href]"):
        preview = re.sub(r"\\s+", " ", soup.get_text(" ", strip=True))[:220]
        raise RuntimeError(
            "TennisStats247 response is not a recognisable tennis board "
            "(no tournament links); refusing to treat it as an empty live feed. "
            "Page text starts: " + preview
        )
    matches = parse_board_html(response.text, response.url)
    if wanted_pairs is None:
        return matches
    wanted = set(wanted_pairs)
    return [match for match in matches if pair_key(match.player1, match.player2) in wanted]


def fetch_board(session=None, wanted_pairs=None, include_tournament_history=False):
    client = session or requests.Session()
    response = client.get(BOARD_URL, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    board_matches = parse_board_html(response.text, response.url)
    if wanted_pairs is None:
        return _enrich_with_tournament_data(board_matches, client) if board_matches else []
    wanted = set(wanted_pairs)
    if not wanted:
        return []
    visible = [m for m in board_matches if pair_key(m.player1, m.player2) in wanted]
    if not include_tournament_history:
        return _enrich_with_tournament_data(visible, client) if visible else []
    # Cleanup also searches every tournament page linked from the board HTML,
    # even when there are no active match cards. A finished match can disappear
    # from the live board while its final result remains in tournament records.
    soup = BeautifulSoup(response.text, "html.parser")
    paths = {m.tournament_path for m in board_matches}
    for link in soup.select("a.tournament-link[href]"):
        path = urlparse(link.get("href", "")).path.rstrip("/")
        if path:
            paths.add(path)
    paths = sorted(paths)
    found = []
    for tournament_path in paths:
        page_url = BOARD_URL.rstrip("/") + tournament_path + "/"
        detail = client.get(page_url, headers={"User-Agent": USER_AGENT}, timeout=30)
        detail.raise_for_status()
        for item in _extract_tournament_match_objects(detail.text):
            if pair_key(item.get("p1Name"), item.get("p2Name")) in wanted:
                found.append(_match_from_tournament_object(item, tournament_path, page_url))
    # Tournament pages provide full event coverage and stable event IDs/format.
    # When a matching board card exists, its current status and score are authoritative.
    # Never let an older embedded tournament snapshot overwrite the live board score.
    merged = []
    for detail_match in found:
        card_hits = [
            card for card in visible
            if pair_key(card.player1, card.player2)
            == pair_key(detail_match.player1, detail_match.player2)
        ]
        if len(card_hits) == 1:
            card = card_hits[0]
            detail_match = replace(
                detail_match,
                player1=card.player1,
                player2=card.player2,
                status=card.status if card.status != "unknown" else detail_match.status,
                sets=card.sets if card.set_scores else detail_match.sets,
                set_scores=card.set_scores if card.set_scores else detail_match.set_scores,
                source_url=card.source_url,
            )
        merged.append(detail_match)
    found = merged
    found_pairs = {pair_key(match.player1, match.player2) for match in found}
    missing_visible = [
        match for match in visible
        if pair_key(match.player1, match.player2) not in found_pairs
    ]
    if missing_visible:
        found.extend(_enrich_with_tournament_data(missing_visible, client))
    return found


def _is_known_bo5_event(match: TennisStatsMatch) -> bool:
    """Exclude men's Grand Slam singles without accidentally excluding women's BO3."""
    name = str(getattr(match, "tournament_name", "")).casefold()
    path = str(getattr(match, "tournament_path", "")).casefold()
    event = name + " " + path
    grand_slam = any(term in event for term in (
        "australian-open", "australian open", "roland-garros", "roland garros",
        "french-open", "french open", "wimbledon", "us-open", "us open",
    ))
    women = bool(re.search(r"\\bwomen(?:'s)?\\b|\\bwomens\\b", event) or "/women/" in path)
    men = bool(re.search(r"\\bmen(?:'s)?\\b|\\bmens\\b", event) or "/men/" in path)
    return grand_slam and men and not women


def is_deciding_set_started(match: TennisStatsMatch) -> bool:
    """Detect BO3 deciding sets when TennisStats247 omits numberOfSets.

    Missing format is inferred as BO3 only after a live third set is visible
    with the match tied 1-1, excluding known men's Grand Slam singles events.
    Explicit BO5 is always rejected; this supports ITF/Challenger records
    whose numberOfSets field is null.
    """
    if (
        match.status not in {"live", "unknown"}
        or tuple(match.sets) != (1, 1)
        or len(match.set_scores) < 3
    ):
        return False
    third = re.fullmatch(r"(\d+)-(\d+)", str(match.set_scores[2]).strip())
    if match.status == "unknown":
        # TennisStats247 sometimes omits the live-status label even when the
        # board has published a third-set score slot. With two completed sets
        # and a 1-1 match score, an explicit third score of 0-0 is the deciding
        # set's start and must trigger the alert; two set scores alone never do.
        if not third:
            return False
        p1, p2 = int(third.group(1)), int(third.group(2))
        completed = (
            (max(p1, p2) >= 6 and abs(p1 - p2) >= 2)
            or (p1, p2) in {(7, 6), (6, 7)}
        )
        if completed:
            return False
    if match.match_format == "BO5" or _is_known_bo5_event(match):
        return False
    return match.match_format in {"BO3", "unknown"}


def is_confirmed_finished(match: TennisStatsMatch) -> bool:
    """Require a finished status and a complete, internally consistent final score."""
    if match.status != "finished" or len(match.set_scores) < 2:
        return False
    completed_sets = [0, 0]
    for score in match.set_scores:
        parsed = re.fullmatch(r"(\d+)-(\d+)", str(score).strip())
        if not parsed:
            return False
        p1, p2 = (int(parsed.group(1)), int(parsed.group(2)))
        # A set is complete only when won by two games at 6+, or by 7-6.
        if not ((max(p1, p2) >= 6 and abs(p1 - p2) >= 2) or (p1, p2) in {(7, 6), (6, 7)}):
            return False
        if p1 > p2:
            completed_sets[0] += 1
        else:
            completed_sets[1] += 1
    reported_sets = tuple(match.sets)
    return tuple(completed_sets) == reported_sets and max(completed_sets) >= 2
