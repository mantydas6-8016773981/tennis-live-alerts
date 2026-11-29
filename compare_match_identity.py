import os
import sys
from match_identity import load_watchlist, normalize_name, pair_key, same_match

import requests

API = "https://api.livetennisapi.com/api/public/v1"
API_KEY = os.environ.get("LIVETENNISAPI_KEY", "").strip()
SCRAPER_DIR = "/tmp/flashscore-scraper"
sys.path.insert(0, SCRAPER_DIR)
from flashscore.matches import get_matches


def parse_watchlist():
    return load_watchlist("Matches.txt")

def flashscore_rows():
    rows, seen = [], set()
    for day in (0, -1):
        payload = get_matches("tennis", day=day, timezone="Asia/Kolkata")
        for group in payload.get("competitions", []):
            for match in group.get("matches", []):
                home, away = match.get("home") or {}, match.get("away") or {}
                p1 = home.get("full_name") or home.get("name")
                p2 = away.get("full_name") or away.get("name")
                mid = str(match.get("id") or "")
                if p1 and p2 and mid and mid not in seen:
                    seen.add(mid)
                    rows.append({
                        "id": mid, "p1": str(p1), "p2": str(p2),
                        "status": str(match.get("status") or ""),
                        "event": str((group.get("competition") or {}).get("name") or ""),
                        "source": "Flashscore",
                    })
    return rows


def livetennis_rows():
    if not API_KEY:
        raise SystemExit("Missing LIVETENNISAPI_KEY; comparison stopped.")
    session = requests.Session()
    session.headers.update({"X-API-Key": API_KEY})
    rows, seen, offset = [], set(), 0
    while True:
        response = session.get(
            API + "/matches",
            params={"status": "live", "limit": 200, "offset": offset},
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise SystemExit("LiveTennisAPI returned an unexpected response shape.")
        for match in payload["data"]:
            players = match.get("players") or {}
            p1 = (players.get("p1") or {}).get("name")
            p2 = (players.get("p2") or {}).get("name")
            mid = str(match.get("id") or "")
            if p1 and p2 and mid and mid not in seen:
                seen.add(mid)
                rows.append({
                    "id": mid, "p1": str(p1), "p2": str(p2),
                    "status": str(match.get("status") or ""),
                    "event": str(match.get("tournament") or ""),
                    "source": "LiveTennisAPI",
                })
        meta = payload.get("meta") or {}
        if not meta.get("has_more"):
            break
        next_offset = int(meta.get("offset", offset)) + int(meta.get("limit", 200))
        if next_offset <= offset:
            raise SystemExit("LiveTennisAPI pagination did not advance.")
        offset = next_offset
    return rows


def exact_candidates(p1, p2, rows):
    return [row for row in rows if same_match(p1, p2, row["p1"], row["p2"])]


def diagnostic_name_score(left, right):
    """Candidate-ranking aid only; never authorizes an identity match."""
    a = set(normalize_name(left).split())
    b = set(normalize_name(right).split())
    if not a or not b:
        return 0.0
    overlap = len(a & b) / max(len(a), len(b))
    initials = sum(1 for token in a if len(token) == 1 and any(t.startswith(token) for t in b))
    initials += sum(1 for token in b if len(token) == 1 and any(t.startswith(token) for t in a))
    return min(1.0, overlap + 0.12 * initials)

def candidate_pairs(p1, p2, rows):
    """Show possible spelling/abbreviation candidates for manual review only."""
    ranked = []
    for row in rows:
        direct = (diagnostic_name_score(p1, row["p1"]) + diagnostic_name_score(p2, row["p2"])) / 2
        reverse = (diagnostic_name_score(p1, row["p2"]) + diagnostic_name_score(p2, row["p1"])) / 2
        score = max(direct, reverse)
        if score >= 0.20:
            ranked.append((score, row))
    return sorted(ranked, key=lambda item: item[0], reverse=True)[:5]

def main():
    watch = parse_watchlist()
    fs = flashscore_rows()
    lt = livetennis_rows()
    print("STRICT CROSS-SOURCE IDENTITY REPORT")
    print("Rule: shared same_match() implementation; exact normalized complete player names only, order-independent.")
    print("Normalization removes accents and punctuation only; player-name tokens and surnames must otherwise match exactly.")
    print("Provider IDs are provider-specific and are shown separately; this report never pretends they are equal.")
    print("MATCHES.TXT:", len(watch), "| FLASHSCORE:", len(fs), "| LIVETENNISAPI LIVE:", len(lt))

    both, fs_only, lt_only, neither, ambiguous = [], [], [], [], []
    for row in watch:
        f = exact_candidates(row["p1"], row["p2"], fs)
        l = exact_candidates(row["p1"], row["p2"], lt)
        item = (row, f, l)
        if len(f) > 1 or len(l) > 1:
            ambiguous.append(item)
        elif len(f) == 1 and len(l) == 1:
            both.append(item)
        elif len(f) == 1:
            fs_only.append(item)
        elif len(l) == 1:
            lt_only.append(item)
        else:
            neither.append(item)

    def show(title, items):
        print("\n=== " + title + " ===")
        print("COUNT:", len(items))
        for row, f, l in items:
            print("MATCHES.TXT:", row["line"])
            print("  SHARED PLAYER-PAIR KEY:", pair_key(row["p1"], row["p2"]))
            if f:
                for m in f:
                    print("  FLASHSCORE ID:", m["id"], "|", m["p1"], "vs", m["p2"], "| event:", m["event"], "| status:", m["status"])
            else:
                print("  FLASHSCORE: no exact full-name match")
            if l:
                for m in l:
                    print("  LIVETENNISAPI ID:", m["id"], "|", m["p1"], "vs", m["p2"], "| event:", m["event"], "| status:", m["status"])
            else:
                print("  LIVETENNISAPI: no exact full-name match")

    show("EXACT PLAYER-NAME MATCH IN BOTH RESOURCES", both)
    show("EXACT MATCH IN FLASHSCORE ONLY", fs_only)
    show("EXACT MATCH IN LIVETENNISAPI LIVE ONLY", lt_only)
    show("AMBIGUOUS — MORE THAN ONE EXACT CANDIDATE", ambiguous)
    show("NOT FOUND EXACTLY IN EITHER RESOURCE", neither)

    print("\\n=== POSSIBLE SOURCE-NAME VARIANTS — DIAGNOSTIC ONLY, NOT MATCHES ===")
    for row in watch:
        missing_sources = []
        if not exact_candidates(row["p1"], row["p2"], fs):
            missing_sources.append(("FLASHSCORE", fs))
        if not exact_candidates(row["p1"], row["p2"], lt):
            missing_sources.append(("LIVETENNISAPI", lt))
        if not missing_sources:
            continue
        print("WATCHLIST:", row["line"])
        for source_name, source_rows in missing_sources:
            candidates = candidate_pairs(row["p1"], row["p2"], source_rows)
            print(" ", source_name, "candidate spellings:")
            if not candidates:
                print("   none")
            for score, candidate in candidates:
                print("   SCORE:", round(score, 3), "|", candidate["p1"], "vs", candidate["p2"], "| ID:", candidate["id"], "| EVENT:", candidate["event"], "| STATUS:", candidate["status"])
    print("WARNING: Candidate scores are for human review only. They are never used by alerts or cleanup.")
    print("\nNOTE: LiveTennisAPI is queried for live matches only. A future or completed match can therefore be absent there.")
    print("REPORT ONLY: Matches.txt is not modified by this comparison.")


if __name__ == "__main__":
    main()
