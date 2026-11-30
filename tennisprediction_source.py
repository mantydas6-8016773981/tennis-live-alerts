"""TennisPrediction date-results adapter used by Resource B."""
import re
from dataclasses import dataclass
from datetime import date, timedelta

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


def fetch_matches(watchlist, session=None, days_back=7, future_days=1, today=None):
    session = session or requests.Session()
    verified = []
    for url in _date_urls(days_back, future_days, today):
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml",
                "Referer": "https://tennisprediction.com/",
            }
            response = session.get(url, timeout=25, headers=headers)
            response.raise_for_status()
        except requests.RequestException as first_error:
            alternate = url.replace("https://tennisprediction.com/", "https://www.tennisprediction.com/")
            try:
                response = session.get(alternate, timeout=25, headers=headers)
                response.raise_for_status()
            except requests.RequestException as exc:
                print("TENNISPREDICTION FETCH FAILED:", url, first_error, "| fallback:", exc)
                continue
        board = parse_results_html(response.text, getattr(response, "url", url) or url)
        print("TENNISPREDICTION BOARD:", url, "| parsed:", len(board))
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
