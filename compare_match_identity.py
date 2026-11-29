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


def main():
    watch = watchlist()
    fs = flashscore_rows()
    lt = livetennis_rows()
    print("IDENTITY COMPARISON: watchlist vs both independent feeds")
    print("WATCHLIST ROWS:", len(watch))
    print("FLASHSCORE MATCHES:", len(fs))
    print("LIVETENNISAPI LIVE MATCHES:", len(lt))
    print("NOTE: provider match IDs are source-specific; never compare IDs as if they were shared.")
    print("MATCHING RULE: compare both player names, allow player order reversal, then report each source ID separately.")

    for line, p1, p2 in watch:
        print("\nWATCHLIST:", line)
        for source_rows in (fs, lt):
            ranked = []
            for match in source_rows:
                score, reason = pair_score(p1, p2, match["p1"], match["p2"])
                if score >= 0.72:
                    ranked.append((score, reason, match))
            ranked.sort(key=lambda item: item[0], reverse=True)
            if not ranked:
                print("  ", source_rows[0]["source"] if source_rows else "SOURCE",
                      "| NO CANDIDATE >= 0.72")
                continue
            best = ranked[0][0]
            top = [item for item in ranked if best - item[0] <= 0.035]
            if len(top) > 1:
                print("  AMBIGUOUS:", len(top), "near-equal candidates")
            for score, reason, match in ranked[:3]:
                label = "HIGH" if score >= 0.90 else "REVIEW"
                print("  ", match["source"], "|", label,
                      "| similarity={:.3f}".format(score),
                      "|", reason,
                      "| ID=", match["id"],
                      "|", match["p1"], "vs", match["p2"],
                      "| status=", match["status"])


if __name__ == "__main__":
    main()
