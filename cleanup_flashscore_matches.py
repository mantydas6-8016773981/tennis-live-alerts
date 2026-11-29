import re
import sys
import unicodedata

SCRAPER_DIR = "/tmp/flashscore-scraper"
sys.path.insert(0, SCRAPER_DIR)
from flashscore.matches import get_matches


def tokens(value):
    value = unicodedata.normalize("NFKD", value or "")
    value = value.encode("ascii", "ignore").decode("ascii").lower()
    return re.findall(r"[a-z]+", value)


def player_matches(wanted, source_names):
    w = tokens(wanted)
    if len(w) < 2:
        return False
    wanted_pairs = {(w[-1], w[0][0]), (w[0], w[1][0])}
    for source in source_names:
        a = tokens(source)
        if len(a) < 2:
            continue
        source_pairs = set()
        if len(a[-1]) == 1:
            source_pairs.add((a[-2], a[-1]))
        else:
            source_pairs.add((a[-1], a[0][0]))
            source_pairs.add((a[0], a[1][0]))
        if wanted_pairs & source_pairs:
            return True
    return False


def collect(day):
    payload = get_matches("tennis", day=day, timezone="Asia/Kolkata")
    rows = []
    for group in payload.get("competitions", []):
        for match in group.get("matches", []):
            home, away = match.get("home") or {}, match.get("away") or {}
            if not home.get("name") or not away.get("name"):
                continue
            rows.append({
                "id": match.get("id"),
                "status": (match.get("status") or "").lower(),
                "stage": (match.get("stage") or "").lower(),
                "home": [home.get("full_name"), home.get("name")],
                "away": [away.get("full_name"), away.get("name")],
                "score": (match.get("home_score"), match.get("away_score")),
                "competition": (group.get("competition") or {}).get("name", ""),
            })
    return rows


def main():
    with open("Matches.txt", encoding="utf-8") as f:
        original = [line.strip() for line in f if line.strip()]

    # Current day plus yesterday; both are single public feed requests.
    all_rows = collect(0) + collect(-1)
    by_id = {m["id"]: m for m in all_rows if m.get("id")}
    all_rows = list(by_id.values())

    kept, removed = [], []
    for line in original:
        parts = re.split(r"\s*-\s*", line, maxsplit=1)
        if len(parts) != 2:
            kept.append(line)
            print("KEEP malformed row:", line)
            continue
        p1, p2 = parts
        hits = []
        for match in all_rows:
            direct = player_matches(p1, match["home"]) and player_matches(p2, match["away"])
            reverse = player_matches(p1, match["away"]) and player_matches(p2, match["home"])
            if direct or reverse:
                hits.append(match)

        finished = [m for m in hits if m["status"] == "finished"]
        if len(finished) == 1:
            removed.append((line, finished[0]))
        else:
            kept.append(line)
            if len(finished) > 1:
                print("KEEP ambiguous:", line, "finished candidates:", len(finished))
            elif hits:
                print("KEEP not finished:", line, [(m["status"], m["stage"]) for m in hits])
            else:
                print("KEEP not found in today's/yesterday's Flashscore feed:", line)

    print("SOURCE: self-hosted Flashscore scraper (no paid API)")
    print("FEED MATCHES:", len(all_rows))
    print("WATCHLIST BEFORE:", len(original))
    print("CONFIRMED FINISHED REMOVALS:", len(removed))
    print("WATCHLIST AFTER:", len(kept))
    for line, m in removed:
        print("REMOVE:", line, "|", m["status"], m["stage"], "|", m["score"], "|", m["competition"], "|", m["id"])

    if removed:
        with open("Matches.txt", "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(line + "\n" for line in kept))
        print("APPLIED: uniquely matched finished rows removed.")
    else:
        print("NO CHANGE: no uniquely confirmed finished rows.")


if __name__ == "__main__":
    main()
