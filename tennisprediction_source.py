"""TennisPrediction date-results adapter used by Resource B."""
import re
from dataclasses import dataclass
from datetime import date, timedelta
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

from match_identity import normalize_name, same_tournament

BASE = "https://tennisprediction.com/"
NUM = re.compile(r"^\s*(\d+)")


@dataclass(frozen=True)
class TennisPredictionMatch:
    player1: str
    player2: str
    tournament_name: str
    set_scores: tuple
    status: str
    event_key: str
    source_url: str


def _date_urls(days_back=7, future_days=1, today=None):
    if days_back < 0 or future_days < 0:
        raise ValueError("Date window cannot be negative")
    today = today or date.today()
    return [
        f"{BASE}index.php?year={(today + timedelta(days=n)).year}"
        f"&month={(today + timedelta(days=n)).month:02d}"
        f"&day={(today + timedelta(days=n)).day:02d}"
        for n in range(-days_back, future_days + 1)
    ]


def _player(row):
    for anchor in row.find_all("a", href=True):
        name = " ".join(anchor.get_text(" ", strip=True).split())
        if "/player" in anchor["href"].lower() and len(name.split()) >= 2:
            return anchor
    return None


def _clean(name):
    name = re.sub(r"\([^)]*\)|\[[^]]*\]", "", name)
    name = re.sub(r"\b(?:BYE|WC|Q|LL)\b", "", name, flags=re.I)
    return " ".join(name.split()).strip()


def _variants(name):
    name = _clean(name)
    result = {normalize_name(name)}
    words = name.split()
    if len(words) > 1:
        result.add(normalize_name(" ".join(reversed(words))))
    return result


def _row_scores(row, anchor):
    cells = row.find_all(["td", "th"])
    try:
        start = cells.index(anchor.find_parent(["td", "th"])) + 1
    except (ValueError, AttributeError):
        return []
    numbers = []
    for cell in cells[start:]:
        m = NUM.match(cell.get_text(" ", strip=True))
        if m:
            numbers.append(int(m.group(1)))
    return numbers[1:] if len(numbers) >= 2 else []


def _complete(scores):
    if len(scores) not in (2, 3):
        return False
    won = [0, 0]
    for score in scores:
        try:
            a, b = map(int, score.split("-", 1))
        except (ValueError, AttributeError):
            return False
        if not ((a == 7 and b == 6) or (a == 6 and b == 7)
                or (max(a, b) >= 6 and abs(a - b) >= 2)):
            return False
        won[0 if a > b else 1] += 1
    return max(won) == 2 and min(won) <= 1


def parse_results_html(html, source_url=""):
    soup = BeautifulSoup(html, "html.parser")
    rows = soup.find_all("tr")
    tournament, matches, i = "", [], 0
    while i < len(rows):
        first = _player(rows[i])
        if first is None:
            links = rows[i].find_all("a")
            label = " ".join(links[0].get_text(" ", strip=True).split()) if links else ""
            if label and len(label) < 100 and not re.search(r"\d{1,2}:\d{2}", label):
                tournament = label
            i += 1
            continue
        if i + 1 >= len(rows):
            break
        second = _player(rows[i + 1])
        if second is None:
            i += 1
            continue
        p1 = _clean(first.get_text(" ", strip=True))
        p2 = _clean(second.get_text(" ", strip=True))
        a, b = _row_scores(rows[i], first), _row_scores(rows[i + 1], second)
        scores = tuple(f"{a[j]}-{b[j]}" for j in range(min(len(a), len(b))))
        if p1 and p2 and tournament:
            matches.append(TennisPredictionMatch(
                p1, p2, tournament, scores,
                "finished" if _complete(scores) else "unknown",
                f"{p1}|{p2}|{tournament}", source_url,
            ))
        i += 2
    return matches


def _get_boards(session, url):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.tennisprediction.com/",
        "Cache-Control": "no-cache",
    }
    candidates = [
        ("direct", url, headers),
        ("www", url.replace("https://tennisprediction.com/", "https://www.tennisprediction.com/"), headers),
        ("jina-reader", "https://r.jina.ai/http://" + url.removeprefix("https://"), {
            "Accept": "*/*", "X-Return-Format": "html", "X-Timeout": "30",
        }),
        ("google-translate", (
            "https://www-tennisprediction-com.translate.goog/"
            + url.split("/", 3)[-1]
            + "&_x_tr_sl=auto&_x_tr_tl=en&_x_tr_hl=en"
        ), headers),
    ]
    for label, target, request_headers in candidates:
        try:
            response = session.get(target, timeout=18, headers=request_headers)
            response.raise_for_status()
            content = response.text
            if label == "jina-reader" and "<html" not in content.lower():
                print("TENNISPREDICTION ROUTE REJECTED:", label, "non-HTML")
                continue
            if "Request blocked" in content or "403 ERROR" in content[:2000]:
                print("TENNISPREDICTION ROUTE REJECTED:", label, "block page")
                continue
            print("TENNISPREDICTION ACCESS:", label, response.status_code,
                  "bytes:", len(content), "content-type:", response.headers.get("Content-Type", "unknown"))
            yield response, label
        except requests.RequestException as exc:
            print("TENNISPREDICTION ROUTE FAILED:", label, str(exc)[:180])


def fetch_matches(watchlist, session=None, days_back=7, future_days=1, today=None):
    session = session or requests.Session()
    verified = []
    for url in _date_urls(days_back, future_days, today):
        board = []
        used_route = None
        for response, route in _get_boards(session, url):
            parsed = parse_results_html(response.text, getattr(response, "url", url) or url)
            print("TENNISPREDICTION BOARD:", url, "| route:", route, "| parsed:", len(parsed))
            if not parsed:
                # A 200 response is not sufficient: show a short diagnostic so
                # the next adapter change is based on the actual returned page.
                sample = re.sub(r"\\s+", " ", response.text[:650]).strip()
                print("TENNISPREDICTION EMPTY PAGE SAMPLE:", route, sample)
                continue
            board, used_route = parsed, route
            break
        if not board:
            print("TENNISPREDICTION NO USABLE BOARD:", url)
            continue
        for row in watchlist:
            wanted1, wanted2 = normalize_name(row["p1"]), normalize_name(row["p2"])
            candidates = [
                m for m in board
                if ((wanted1 in _variants(m.player1) and wanted2 in _variants(m.player2))
                    or (wanted1 in _variants(m.player2) and wanted2 in _variants(m.player1)))
                and same_tournament(row["tournament"], m.tournament_name)
            ]
            if len(candidates) == 1:
                verified.append((row["match_id"], candidates[0]))
    return verified

def is_confirmed_finished(match):
    return match.status == "finished" and _complete(match.set_scores)
