import os
import re
import sys
import unicodedata
from difflib import SequenceMatcher

import requests

API = "https://api.livetennisapi.com/api/public/v1"
API_KEY = os.environ.get("LIVETENNISAPI_KEY", "").strip()
SCRAPER_DIR = "/tmp/flashscore-scraper"
sys.path.insert(0, SCRAPER_DIR)
from flashscore.matches import get_matches


def norm_tokens(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = value.encode("ascii", "ignore").decode("ascii").lower()
    return re.findall(r"[a-z0-9]+", value)


def person_score(wanted, actual):
    w, a = norm_tokens(wanted), norm_tokens(actual)
    if not w or not a:
        return 0.0, "no-name"

    # Full-token overlap and surname similarity; tolerate accents, hyphens,
    # compound surnames, and abbreviated first names without trusting IDs
    # across providers.
    surname_w = w[-1]
    surname_a = a[-1]
    surname_ratio = SequenceMatcher(None, surname_w, surname_a).ratio()
    first_initial_match = w[0][0] == a[0][0]
    token_overlap = len(set(w) & set(a)) / max(1, len(set(w) | set(a)))

    if surname_w == surname_a and first_initial_match:
        return 1.0, "surname+first-initial"
    if surname_ratio >= 0.88 and first_initial_match:
        return 0.90, "similar-surname+first-initial"
    if token_overlap >= 0.75:
        return 0.88, "strong-token-overlap"
    return min(0.84, 0.55 * surname_ratio + 0.29 * token_overlap), "partial-name"


def pair_score(w1, w2, a1, a2):
    direct1, why1 = person_score(w1, a1)
    direct2, why2 = person_score(w2, a2)
    reverse1, rwhy1 = person_score(w1, a2)
    reverse2, rwhy2 = person_score(w2, a1)
    direct = (direct1 + direct2) / 2
    reverse = (reverse1 + reverse2) / 2
    if reverse > direct:
        return reverse, "reversed:" + rwhy1 + "/" + rwhy2
    return direct, "direct:" + why1 + "/" + why2


def watchlist():
    with open("Matches.txt", encoding="utf-8") as f:
        rows = []
        for line in f:
            parts = re.split(r"\s*-\s*", line.strip(), maxsplit=1)
            if len(parts) == 2:
                rows.append((line.strip(), parts[0], parts[1]))
        return rows


def flashscore_rows():
    result = []
    seen = set()
    for day in (0, -1):
        payload = get_matches("tennis", day=day, timezone="Asia/Kolkata")
        for group in payload.get("competitions", []):
            for match in group.get("matches", []):
                home = match.get("home") or {}
                away = match.get("away") or {}
                n1 = home.get("full_name") or home.get("name")
                n2 = away.get("full_name") or away.get("name")
                mid = str(match.get("id") or "")
                if not n1 or not n2 or mid in seen:
                    continue
                seen.add(mid)
                result.append({"id": mid, "p1": n1, "p2": n2,
                               "status": match.get("status", ""),
                               "source": "Flashscore"})
    return result


def livetennis_rows():
    if not API_KEY:
        raise SystemExit("Missing LIVETENNISAPI_KEY; comparison stopped.")
    session = requests.Session()
    session.headers.update({"X-API-Key": API_KEY})
    result, seen, offset = [], set(), 0
    while True:
        response = session.get(API + "/matches",
                               params={"status": "live", "limit": 200, "offset": offset},
                               timeout=30)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise SystemExit("LiveTennisAPI returned an unexpected response shape.")
        page = payload["data"]
        for match in page:
            players = match.get("players") or {}
            p1 = (players.get("p1") or {}).get("name")
            p2 = (players.get("p2") or {}).get("name")
            mid = str(match.get("id") or "")
            if p1 and p2 and mid and mid not in seen:
                seen.add(mid)
                result.append({"id": mid, "p1": p1, "p2": p2,
                               "status": match.get("status", ""),
                               "source": "LiveTennisAPI"})
        meta = payload.get("meta") or {}
        if not meta.get("has_more"):
            break
        next_offset = int(meta.get("offset", offset)) + int(meta.get("limit", 200))
        if next_offset <= offset:
            raise SystemExit("LiveTennisAPI pagination did not advance.")
        offset = next_offset
    return result


def best_candidate(p1, p2, rows):
    ranked = []
    for match in rows:
        score, reason = pair_score(p1, p2, match["p1"], match["p2"])
        ranked.append((score, reason, match))
    ranked.sort(key=lambda item: item[0], reverse=True)
    if not ranked or ranked[0][0] < 0.90:
        return None, "NO HIGH-CONFIDENCE MATCH"
    if len(ranked) > 1 and ranked[0][0] - ranked[1][0] <= 0.035:
        return None, "AMBIGUOUS TOP MATCHES"
    return ranked[0], "MATCH"


def main():
    watch = watchlist()
    fs = flashscore_rows()
    lt = livetennis_rows()
    confirmed_both = []
    flashscore_only = []
    livetennis_only = []
    neither = []
    ambiguous = []

    print("MATCHES.TXT CROSS-SOURCE CONSISTENCY REPORT")
    print("Each watchlist row is checked against both sources by both player names.")
    print("Provider IDs are reported separately; IDs are not expected to be equal.")
    print("HIGH CONFIDENCE requires >= 90% name-pair similarity and a unique best candidate.")
    print("WATCHLIST:", len(watch), "| FLASHSCORE:", len(fs), "| LIVETENNISAPI LIVE:", len(lt))

    for line, p1, p2 in watch:
        fmatch, fstatus = best_candidate(p1, p2, fs)
        lmatch, lstatus = best_candidate(p1, p2, lt)
        if fmatch and lmatch:
            confirmed_both.append((line, fmatch, lmatch))
        elif fstatus == "AMBIGUOUS TOP MATCHES" or lstatus == "AMBIGUOUS TOP MATCHES":
            ambiguous.append((line, fstatus, lstatus))
        elif fmatch:
            flashscore_only.append((line, fmatch, lstatus))
        elif lmatch:
            livetennis_only.append((line, fstatus, lmatch))
        else:
            neither.append((line, fstatus, lstatus))

    print("\n=== MATCHES CONFIRMED IN BOTH RESOURCES (NO NAME MISMATCH) ===")
    print("COUNT:", len(confirmed_both))
    for line, f, l in confirmed_both:
        print("MATCHES.TXT:", line)
        print("  FLASHSCORE ID:", f[2]["id"], "|", f[2]["p1"], "vs", f[2]["p2"], "| similarity:", round(f[0], 3))
        print("  LIVETENNISAPI ID:", l[2]["id"], "|", l[2]["p1"], "vs", l[2]["p2"], "| similarity:", round(l[0], 3))

    print("\n=== FOUND IN FLASHSCORE ONLY / NOT CONFIRMED IN LIVETENNISAPI LIVE ===")
    print("COUNT:", len(flashscore_only))
    for line, f, status in flashscore_only:
        print(line, "| Flashscore ID:", f[2]["id"], "| LiveTennisAPI:", status)

    print("\n=== FOUND IN LIVETENNISAPI LIVE ONLY / NOT CONFIRMED IN FLASHSCORE ===")
    print("COUNT:", len(livetennis_only))
    for line, status, l in livetennis_only:
        print(line, "| Flashscore:", status, "| LiveTennisAPI ID:", l[2]["id"])

    print("\n=== AMBIGUOUS — MANUAL REVIEW ===")
    print("COUNT:", len(ambiguous))
    for line, fs_status, lt_status in ambiguous:
        print(line, "| Flashscore:", fs_status, "| LiveTennisAPI:", lt_status)

    print("\n=== NOT FOUND WITH HIGH CONFIDENCE IN EITHER RESOURCE ===")
    print("COUNT:", len(neither))
    for line, fs_status, lt_status in neither:
        print(line, "| Flashscore:", fs_status, "| LiveTennisAPI:", lt_status)

    print("\nREPORT ONLY: Matches.txt is not modified by this comparison.")


if __name__ == "__main__":
    main()
