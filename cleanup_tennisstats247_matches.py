"""Completed-match cleanup using the independent TennisExplorer adapter (Resource B)."""
from pathlib import Path

from match_processing import compile_match_outputs, load_resource_matches
from tennisexplorer_source import fetch_matches, is_confirmed_finished

MASTER = Path("Matches.txt")


def load_cleanup_watchlist():
    return [
        {
            "line": (item.get("tournament_name") + " | " if item.get("tournament_name") else "") + item["competitor_a"] + " | " + item["competitor_b"],
            "tournament": item.get("tournament_name", ""),
            "p1": item["competitor_a"],
            "p2": item["competitor_b"],
            "key": tuple(item["identity_key"]),
            "match_id": item["match_id"],
        }
        for item in load_resource_matches("cleanup")
    ]


def main():
    compile_match_outputs(MASTER)
    watchlist = load_cleanup_watchlist()
    if not watchlist:
        print("Resource B is empty; no cleanup required.")
        return

    verified = dict(fetch_matches(watchlist))
    kept, removed = [], []
    for row in watchlist:
        match = verified.get(row["match_id"])
        if match is not None and is_confirmed_finished(match):
            removed.append((row["line"], match))
        else:
            kept.append(row["line"])
            if match is None:
                print("KEEP NOT FOUND OR NOT UNIQUELY VERIFIED:", row["line"])
            else:
                print("KEEP NOT CONFIRMED FINISHED:", row["line"], "|", match.set_scores)

    print("RESOURCE: B (TENNISEXPLORER COMPLETED-MATCH CLEANUP)")
    print("WATCHLIST BEFORE:", len(watchlist))
    print("FULL-NAME VERIFIED MATCHES:", len(verified))
    print("CONFIRMED FINISHED REMOVALS:", len(removed))
    for line, match in removed:
        print("REMOVE:", line, "|", match.status, "|", match.set_scores, "|", match.event_key)
    if removed:
        MASTER.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
        compile_match_outputs(MASTER)
        print("APPLIED: uniquely matched, confirmed finished rows removed.")
        print("RESOURCE A AND RESOURCE B RECOMPILED FROM UPDATED MASTER.")
    else:
        print("NO CHANGE: Matches.txt preserved.")


if __name__ == "__main__":
    main()
