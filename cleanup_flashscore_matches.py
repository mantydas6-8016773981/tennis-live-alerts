import sys
from match_identity import load_watchlist, same_match

SCRAPER_DIR = "/tmp/flashscore-scraper"
sys.path.insert(0, SCRAPER_DIR)
from flashscore.matches import get_matches


def collect(day):
    payload = get_matches("tennis", day=day, timezone="Asia/Kolkata")
    rows = []
    for group in payload.get("competitions", []):
        for match in group.get("matches", []):
            home, away = match.get("home") or {}, match.get("away") or {}
            p1 = home.get("full_name") or home.get("name")
            p2 = away.get("full_name") or away.get("name")
            if not p1 or not p2:
                continue
            rows.append({
                "id": str(match.get("id") or ""),
                "status": str(match.get("status") or "").lower(),
                "stage": str(match.get("stage") or "").lower(),
                "p1": str(p1), "p2": str(p2),
                "score": (match.get("home_score"), match.get("away_score")),
                "competition": str((group.get("competition") or {}).get("name") or ""),
            })
    return rows


def main():
    watchlist = load_watchlist("Matches.txt")
    original = [row["line"] for row in watchlist]

    all_rows = collect(0) + collect(-1)
    unique = {}
    for match in all_rows:
        if match["id"]:
            unique[match["id"]] = match
    all_rows = list(unique.values())

    kept, removed = [], []
    for line in original:
        parsed = next(row for row in watchlist if row["line"] == line)
        hits = [m for m in all_rows if same_match(parsed["p1"], parsed["p2"], m["p1"], m["p2"])]
        finished = [m for m in hits if m["status"] == "finished"]

        if len(finished) == 1 and len(hits) == 1:
            removed.append((line, finished[0]))
        else:
            kept.append(line)
            if len(hits) > 1:
                print("KEEP ambiguous exact-name candidates:", line, "| candidates:", len(hits))
            elif len(hits) == 1:
                print("KEEP not finished:", line, "| status:", hits[0]["status"], "| ID:", hits[0]["id"])
            else:
                print("KEEP no exact full-name match in today's/yesterday's Flashscore feed:", line)

    print("MATCH RULE: shared same_match() implementation; exact normalized complete player names only, order-independent.")
    print("FEED MATCHES:", len(all_rows))
    print("WATCHLIST BEFORE:", len(original))
    print("CONFIRMED FINISHED REMOVALS:", len(removed))
    print("WATCHLIST AFTER:", len(kept))
    for line, m in removed:
        print("REMOVE:", line, "|", m["status"], m["stage"], "|", m["score"], "|", m["competition"], "| Flashscore ID:", m["id"])

    if removed:
        with open("Matches.txt", "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(line + "\n" for line in kept))
        print("APPLIED: only uniquely matched, exactly named finished rows removed.")
    else:
        print("NO CHANGE: no uniquely confirmed exactly named finished matches.")


if __name__ == "__main__":
    main()
