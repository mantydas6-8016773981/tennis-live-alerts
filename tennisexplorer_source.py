"""Independent TennisExplorer result-detail adapter for Resource B.

The results board supplies candidate match links. Match-detail pages supply
full player names and set scores. A candidate is returned only when both
full names match the requested pair and the score is complete.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

from match_identity import normalize_name, same_tournament

RESULTS_URL = "https://www.tennisexplorer.com/results/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
}


@dataclass(frozen=True)
class TennisExplorerMatch:
    player1: str
    player2: str
    set_scores: tuple[str, ...]
    event_key: str
    source_url: str
    status: str
    tournament_name: str = ""


def _session_with_retries():
    """Create a modest retrying GET session for transient source failures."""
    client = requests.Session()
    retry = Retry(
        total=3,
        connect=3,
        read=3,
        status=3,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    client.mount("https://", adapter)
    client.mount("http://", adapter)
    return client


def _tokens(name):
    return sorted(normalize_name(name).split())


def _same_player(source_name, requested_name):
    """Conservatively compare full names, allowing source-only surname extensions."""
    left, right = _tokens(source_name), _tokens(requested_name)
    if not right or len(left) < len(right):
        return False
    # A provider may include an extra surname token absent from the watchlist.
    # Every requested token must still match a distinct source token.
    remaining = list(left)
    for wanted in sorted(right, key=len, reverse=True):
        found = None
        for index, candidate in enumerate(remaining):
            if candidate == wanted or (
                min(len(candidate), len(wanted)) >= 5
                and (candidate.startswith(wanted) or wanted.startswith(candidate))
            ):
                found = index
                break
        if found is None:
            return False
        remaining.pop(found)
    return True

def _same_tournament_context(wanted, source):
    """Compare event labels after removing provider circuit words and round numbers.

    This is used only after both abbreviated player names identify one unique
    result card, and the full names are verified on its detail page.
    """
    if same_tournament(wanted, source):
        return True

    ignored = {
        "atp", "wta", "itf", "challenger", "futures", "tennis",
        "men", "mens", "women", "womens", "singles", "doubles",
        "qualifying", "qualification",
    }

    def signature(value):
        tokens = normalize_name(value).split()
        numbers = {token for token in tokens if token.isdigit()}
        core = {
            token for token in tokens
            if token not in ignored
            and not token.isdigit()
            and not re.fullmatch(r"[mw]\d+", token)
        }
        return core, numbers

    (left, left_numbers), (right, right_numbers) = signature(wanted), signature(source)
    # Compare edition numbers when both providers expose them. Some provider
    # labels omit the edition, so unique player/detail verification remains
    # necessary in that case.
    if left_numbers and right_numbers and left_numbers != right_numbers:
        return False
    return bool(left and right and (left == right or left.issubset(right) or right.issubset(left)))


def _abbrev_matches(full_name, abbreviated):
    """Match TE full names and surname/initial rows, including compound surnames.

    The listing may include only one surname token or may include an additional
    surname absent from the master list. This stage is candidate discovery only;
    the full detail-page names are checked again before accepting a match.
    """
    value = re.sub(r"\s*\([^)]*\)\s*$", "", str(abbreviated or "")).strip()
    short = normalize_name(value).split()
    full = normalize_name(full_name).split()
    if len(short) < 2 or not full:
        return False

    if len(short) == len(full):
        left, right = sorted(short), sorted(full)
        if all(
            a == b or (min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a)))
            for a, b in zip(left, right)
        ):
            return True

    # TennisExplorer commonly formats initials as "Ficovich J.P.".
    # Match one-to-three initials against given-name initials and require
    # every surname token to match a distinct full-name token.
    for initial_index, initials in enumerate(short):
        if not (1 <= len(initials) <= 3 and initials.isalpha()):
            continue
        surname = short[:initial_index] + short[initial_index + 1:]
        if not surname:
            continue
        remaining = list(enumerate(full))
        matched_surnames = 0
        for wanted in sorted(surname, key=len, reverse=True):
            found = next((
                index for index, candidate in remaining
                if candidate == wanted or (
                    min(len(candidate), len(wanted)) >= 5
                    and (candidate.startswith(wanted) or wanted.startswith(candidate))
                )
            ), None)
            if found is not None:
                matched_surnames += 1
                remaining = [(index, candidate) for index, candidate in remaining if index != found]
        # Listings may include an extra surname; one surname plus initials
        # is enough for candidate discovery. Detail-page names are verified later.
        if matched_surnames:
            given_initials = "".join(full[index][0] for index, _ in remaining)
            if len(initials) == 1 and any(full[index][0] == initials for index, _ in remaining):
                return True
            if len(initials) > 1 and given_initials.startswith(initials):
                return True
    return False

def parse_results_html(html, base_url=RESULTS_URL):
    """Extract result cards and inherit the tournament heading above each group."""
    soup = BeautifulSoup(html, "html.parser")
    cards = []
    seen = set()
    current_tournament = ""
    for first in soup.select("tr"):
        heading = first.select_one("a[href]")
        if (
            heading
            and not first.select_one("td.t-name a[href*='/player/']")
            and not first.select_one("a[href*='/match-detail/']")
        ):
            current_tournament = heading.get_text(" ", strip=True)
            continue
        second = first.find_next_sibling("tr")
        if second is None:
            continue
        a = first.select_one("td.t-name a[href*='/player/']")
        b = second.select_one("td.t-name a[href*='/player/']")
        detail = first.select_one("a[href*='/match-detail/']")
        if not (a and b and detail):
            continue
        url = urljoin(base_url, detail.get("href", ""))
        if url in seen:
            continue
        seen.add(url)
        cards.append({
            "abbrev1": a.get_text(" ", strip=True),
            "abbrev2": b.get_text(" ", strip=True),
            "tournament_name": current_tournament,
            "detail_url": url,
        })
    return cards


def parse_match_detail_html(html, source_url, fallback_tournament_name=""):
    """Read full player names, scores and tournament; use the results-board group as fallback."""
    soup = BeautifulSoup(html, "html.parser")
    players = []
    for link in soup.select("a[href*='/player/']"):
        name = link.get_text(" ", strip=True)
        if len(name.split()) >= 2 and name not in players:
            players.append(name)
        if len(players) == 2:
            break
    if len(players) != 2:
        raise ValueError("TennisExplorer detail page did not expose two full player names.")

    text = soup.get_text(" ", strip=True)
    score_match = re.search(
        r"\((\d+\s*-\s*\d+(?:\s*,\s*\d+\s*-\s*\d+){1,4})\)",
        text,
    )
    scores = ()
    if score_match:
        scores = tuple(
            re.sub(r"\s+", "", item)
            for item in score_match.group(1).split(",")
        )
    tournament_node = soup.select_one("a[href*='/tournament/'], a[href*='/tournaments/'], .tournament-name, .tournament")
    tournament_name = tournament_node.get_text(" ", strip=True) if tournament_node else str(fallback_tournament_name or "").strip()
    event_match = re.search(r"[?&]id=(\d+)", source_url)
    event_key = "tennisexplorer:" + event_match.group(1) if event_match else source_url
    status = "finished" if is_complete_final_score(scores) else "unknown"
    return TennisExplorerMatch(
        player1=players[0],
        player2=players[1],
        set_scores=scores,
        event_key=event_key,
        source_url=source_url,
        status=status,
        tournament_name=tournament_name,
    )


def is_complete_final_score(scores):
    """True only for a full match score with all sets complete and a valid winner."""
    if len(scores) not in {2, 3, 4, 5}:
        return False
    wins = [0, 0]
    for score in scores:
        found = re.fullmatch(r"(\d+)-(\d+)", str(score).strip())
        if not found:
            return False
        a, b = map(int, found.groups())
        completed = (
            (max(a, b) >= 6 and abs(a - b) >= 2)
            or (a, b) in {(7, 6), (6, 7)}
        )
        if not completed or a == b:
            return False
        wins[0 if a > b else 1] += 1
    return max(wins) >= 2 and wins[0] != wins[1]


def is_confirmed_finished(match):
    return match.status == "finished" and is_complete_final_score(match.set_scores)


def _daily_results_urls(days_back=7, future_days=1, today=None):
    """Build a rolling all-tour results window, including timezone-edge dates.

    GitHub Actions runners use UTC while the user and tournament feeds may
    use a later local calendar date. Include one day ahead to avoid missing
    same-day results near the UTC date boundary, and retain a full week of
    past result pages so delayed cleanup runs can still find completed matches.
    """
    if days_back < 0:
        raise ValueError("days_back must be zero or greater.")
    if future_days < 0:
        raise ValueError("future_days must be zero or greater.")
    current = today or date.today()
    return [
        RESULTS_URL + f"?type=all&year={day.year}&month={day.month:02d}&day={day.day:02d}"
        for offset in range(days_back, -future_days - 1, -1)
        for day in [current - timedelta(days=offset)]
    ]


def fetch_matches(watchlist, session=None, days_back=7, future_days=1, today=None):
    """Find candidates across recent daily boards and verify exact full-name pairs."""
    client = session or _session_with_retries()
    cards, seen_detail_urls = [], set()
    successful_boards = 0
    for results_url in _daily_results_urls(days_back=days_back, future_days=future_days, today=today):
        try:
            response = client.get(results_url, headers=HEADERS, timeout=30)
            response.raise_for_status()
        except requests.RequestException as exc:
            print("TENNISEXPLORER RESULTS PAGE FAILED:", results_url, "|", repr(exc))
            continue
        successful_boards += 1
        for card in parse_results_html(response.text, response.url):
            if card["detail_url"] in seen_detail_urls:
                continue
            seen_detail_urls.add(card["detail_url"])
            cards.append(card)

    print("TENNISEXPLORER DAILY BOARDS:", successful_boards, "/", days_back + future_days + 1)
    print("TENNISEXPLORER UNIQUE RESULT CARDS:", len(cards))
    print("TENNISEXPLORER CARD SAMPLE:", [
        (card["abbrev1"], card["abbrev2"], card["tournament_name"], card["detail_url"])
        for card in cards[:40]
    ])
    output = []
    for row in watchlist:
        p1, p2 = row["p1"], row["p2"]
        candidates = [
            card for card in cards
            if (
                _abbrev_matches(p1, card["abbrev1"])
                and _abbrev_matches(p2, card["abbrev2"])
            ) or (
                _abbrev_matches(p1, card["abbrev2"])
                and _abbrev_matches(p2, card["abbrev1"])
            )
        ]
        wanted_tournament = str(row.get("tournament") or "").strip()
        if len(candidates) > 1 and wanted_tournament:
            candidates = [
                card for card in candidates
                if _same_tournament_context(wanted_tournament, card.get("tournament_name", ""))
            ]
        if len(candidates) != 1:
            print("TENNISEXPLORER CANDIDATE COUNT:", row["line"], "|", len(candidates))
            continue
        card = candidates[0]
        card_tournament = str(card.get("tournament_name") or "").strip()
        if wanted_tournament and card_tournament and not _same_tournament_context(
            wanted_tournament, card_tournament
        ):
            print("TENNISEXPLORER TOURNAMENT MISMATCH:", row["line"], "| source:", card_tournament)
            continue
        try:
            detail_response = client.get(card["detail_url"], headers=HEADERS, timeout=30)
            detail_response.raise_for_status()
            match = parse_match_detail_html(
                detail_response.text, detail_response.url,
                fallback_tournament_name=card_tournament,
            )
        except (requests.RequestException, ValueError) as exc:
            print("TENNISEXPLORER DETAIL FETCH/PARSE FAILED:", row["line"], "|", repr(exc))
            continue
        source_tournament = match.tournament_name or card_tournament
        if wanted_tournament and not _same_tournament_context(wanted_tournament, source_tournament):
            print("TENNISEXPLORER TOURNAMENT MISMATCH/UNKNOWN:", row["line"], "| source:", source_tournament or "not exposed")
            continue
        exact_pair = (
            (_same_player(match.player1, p1) and _same_player(match.player2, p2))
            or (_same_player(match.player1, p2) and _same_player(match.player2, p1))
        )
        if not exact_pair:
            print("TENNISEXPLORER FULL-NAME MISMATCH:", row["line"], "|",
                  match.player1, "vs", match.player2)
            continue
        output.append((row["match_id"], match))
    print("TENNISEXPLORER WATCHLIST MATCHES VERIFIED:", len(output), "/", len(watchlist))
    return output
