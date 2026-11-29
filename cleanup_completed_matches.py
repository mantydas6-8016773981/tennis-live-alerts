import datetime as dt
import os
import re
import unicodedata
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

BASE = "https://www.tennisexplorer.com/results/"
TOURS = ("atp-single", "wta-single", "challenger-single", "itf-men-single", "itf-women-single")
LOCAL_TZ = ZoneInfo("Europe/Prague")


def tokens(value):
    value = unicodedata.normalize("NFKD", value or "")
    value = value.encode("ascii", "ignore").decode("ascii").lower()
    return re.findall(r"[a-z]+", value)


def wanted_signatures(full_name):
    t = tokens(full_name)
    signatures = set()
    if len(t) < 2:
        return signatures

    # Standard full-name order: given name(s), then surname.
    if len(t[0]) == 1:
        signatures.add((t[-1], t[0]))
    elif len(t[-1]) == 1 and len(t) >= 3:
        # Some names include the surname's initial as a final token.
        signatures.add((t[-2], t[-1]))
        if len(t) >= 4:
            signatures.add((" ".join(t[-3:-1]), t[-1]))
    else:
        signatures.add((t[-1], t[0][0]))
        if len(t) >= 3:
            signatures.add((" ".join(t[-2:]), t[0][0]))

    # A few source watchlists write surname before given name.
    signatures.add((t[0], t[1][0]))
    return signatures


def actual_signatures(source_name):
    t = tokens(source_name)
    signatures = set()
    if len(t) < 2:
        return signatures

    # TennisExplorer's title attribute can contain either "Surname N."
    # or a full name such as "Niklas Guttau". Support both formats.
    if len(t[-1]) == 1:
        signatures.add((" ".join(t[:-1]), t[-1]))
        if len(t) >= 3:
            signatures.add((" ".join(t[-3:-1]), t[-1]))
    else:
        # Given-name first: "Niklas Guttau" or "Michael Alejandro Beltr".
        signatures.add((t[-1], t[0][0]))
        if len(t) >= 3:
            signatures.add((" ".join(t[-2:]), t[0][0]))
        # Surname first: "Guttau Niklas" or "Beltr Michael Alejandro".
        signatures.add((t[0], t[1][0]))
        if len(t) >= 3:
            signatures.add((" ".join(t[:2]), t[2][0]))
    return signatures


def player_matches(wanted, actual):
    """
    Match watchlist names against TennisExplorer's "Surname Initial."
    format, including watchlist entries written either Given Surname
    or Surname Given. Require both a surname token and a matching initial.
    """
    w = tokens(wanted)
    a = tokens(actual)
    if len(w) < 2 or len(a) < 2:
        return False

    # Support both watchlist orientations:
    # "Niklas Guttau" -> surname Guttau, initial N
    # "Castaneda Jairo" -> surname Castaneda, initial J
    candidates = [
        (w[0][0], [x for x in w[1:] if len(x) > 1]),
        (w[1][0], [x for x in [w[0]] + w[2:] if len(x) > 1]),
    ]

    # TennisExplorer commonly displays "Surname [compound] Initial."
    if len(a[-1]) == 1:
        actual_initial = a[-1]
        actual_surname = a[:-1]
        for initial, surname_tokens in candidates:
            if initial != actual_initial or not surname_tokens:
                continue
            # Require the final surname token to agree. This supports
            # abbreviated compound surnames without matching on a given name.
            if surname_tokens[-1] == actual_surname[-1]:
                return True
        return False

    # Full-name source titles: compare all tokens, allowing either order.
    return tuple(w) == tuple(a) or tuple(w) == tuple(reversed(a))


def extract_completed_rows(html, day, tour):
    soup = BeautifulSoup(html, "html.parser")
    found = []

    # Each singles match is represented by two adjacent rows:
    # the first player's row contains the match-detail link.
    for row in soup.select("tr.fRow"):
        detail = row.select_one('a[href*="match-detail"]')
        first_cell = row.select_one("td.t-name")
        if not detail or not first_cell:
            continue

        opponent_row = row.find_next_sibling("tr")
        second_cell = opponent_row.select_one("td.t-name") if opponent_row else None
        if not second_cell:
            continue

        p1 = first_cell.get("title") or first_cell.get_text(" ", strip=True)
        p2 = second_cell.get("title") or second_cell.get_text(" ", strip=True)
        result1 = row.select_one("td.result")
        result2 = opponent_row.select_one("td.result")
        if not result1 or not result2:
            continue

        try:
            sets1 = int(result1.get_text(" ", strip=True))
            sets2 = int(result2.get_text(" ", strip=True))
        except ValueError:
            continue

        # Require a completed match result (at least two sets won by one
        # player) and scores for at least two played sets. This deliberately
        # leaves walkovers and incomplete/ambiguous scorelines untouched.
        score_cells = row.select("td.score") + opponent_row.select("td.score")
        scored_cells = sum(
            bool(re.search(r"\d", cell.get_text(" ", strip=True)))
            for cell in score_cells
        )
        if max(sets1, sets2) < 2 or sets1 + sets2 < 2 or scored_cells < 4:
            continue

        found.append({
            "p1": p1,
            "p2": p2,
            "date": day.isoformat(),
            "tour": tour,
            "match_id": detail.get("href", ""),
            "sets": (sets1, sets2),
        })
    return found


def main():
    with open("Matches.txt", encoding="utf-8") as handle:
        original_lines = [line.rstrip("\n\r") for line in handle if line.strip()]

    now = dt.datetime.now(LOCAL_TZ)
    today = now.date()
    full_scan = os.environ.get("FULL_SCAN", "false").lower() == "true"
    apply_changes = os.environ.get("APPLY_CHANGES", "false").lower() == "true"
    lookback = 14 if full_scan else 2
    dates = [today - dt.timedelta(days=i) for i in range(lookback)]

    session = requests.Session()
    # Retry transient TennisExplorer connection failures and rate/server errors.
    retry = Retry(
        total=5,
        connect=5,
        read=3,
        status=5,
        backoff_factor=1.5,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
        respect_retry_after_header=True,
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=10, pool_maxsize=10)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Connection": "keep-alive",
    })

    completed = []
    for day in dates:
        for tour in TOURS:
            response = session.get(
                BASE,
                params={
                    "type": tour,
                    "year": day.year,
                    "month": f"{day.month:02d}",
                    "day": f"{day.day:02d}",
                },
                timeout=(15, 45),
            )
            print(f"FETCH {day} {tour}: HTTP {response.status_code}, {len(response.content)} bytes")
            response.raise_for_status()
            if len(response.content) < 10000 or "tennis" not in response.text.lower():
                raise RuntimeError(
                    f"Unexpected/blocked TennisExplorer page for {day} {tour}; no watchlist changes made."
                )
            completed.extend(extract_completed_rows(response.text, day, tour))

    print("CONFIRMED COMPLETED RESULTS:", len(completed))
    print("RESULT NAME SAMPLE (first 20):")
    for sample in completed[:20]:
        print("SOURCE NAMES:", repr(sample["p1"]), "vs", repr(sample["p2"]))
    print("WATCHLIST SIGNATURE CHECK (first 5):")
    for line in original_lines[:5]:
        parts = re.split(r"\s*-\s*", line, maxsplit=1)
        if len(parts) == 2:
            print("WANTED:", repr(parts[0]), sorted(wanted_signatures(parts[0])),
                  "|", repr(parts[1]), sorted(wanted_signatures(parts[1])))
    removals = []
    keep = []

    for line in original_lines:
        parts = re.split(r"\s*-\s*", line, maxsplit=1)
        if len(parts) != 2:
            keep.append(line)
            continue
        wanted_a, wanted_b = parts
        hits = []
        for match in completed:
            direct = player_matches(wanted_a, match["p1"]) and player_matches(wanted_b, match["p2"])
            reverse = player_matches(wanted_a, match["p2"]) and player_matches(wanted_b, match["p1"])
            if direct or reverse:
                hits.append(match)

        # The same TennisExplorer result can appear in more than one
        # category page. Collapse exact duplicate result rows before deciding.
        unique_hits = {}
        for hit in hits:
            key = (hit["date"], hit["match_id"] or
                   "|".join(sorted((tokens(hit["p1"]).__str__(), tokens(hit["p2"]).__str__()))))
            unique_hits[key] = hit
        hits = list(unique_hits.values())

        if len(hits) == 1:
            removals.append((line, hits[0]))
        else:
            if len(hits) > 1:
                print(f"AMBIGUOUS - keeping: {line} ({len(hits)} distinct completed results)")
                for hit in hits:
                    print("  CANDIDATE:", hit["date"], hit["tour"], repr(hit["p1"]), "vs", repr(hit["p2"]), hit["match_id"])
            keep.append(line)

    print(f"WATCHLIST BEFORE: {len(original_lines)}")
    print(f"SAFE COMPLETED MATCHES FOUND: {len(removals)}")
    print(f"WATCHLIST REMAINING: {len(keep)}")
    for line, match in removals:
        print(
            "REMOVE CANDIDATE:",
            line,
            "=>",
            f'{match["p1"]} vs {match["p2"]}',
            f'| {match["date"]} | {match["tour"]} | {match["match_id"]} | sets {match["sets"]}',
        )

    if not apply_changes:
        print("DRY RUN ONLY: Matches.txt was not modified.")
        return

    if removals:
        with open("Matches.txt", "w", encoding="utf-8", newline="\n") as handle:
            for line in keep:
                handle.write(line + "\n")
        print("APPLIED: removed only uniquely matched completed results.")
    else:
        print("No confirmed completed matches to remove.")


if __name__ == "__main__":
    main()
