"""Conservative completed-match cleanup consuming Resource B's compiled input."""
from pathlib import Path

from match_identity import same_match
from match_processing import compile_match_outputs, load_resource_matches
from tennisstats_source import fetch_board, is_confirmed_finished

MASTER = Path("Matches.txt")


def load_cleanup_watchlist():
    """Adapt Resource B's cleanup-specific schema to the cleanup engine."""
    return [
        {
            "line": item["competitor_a"] + " | " + item["competitor_b"],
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
    board = fetch_board(
        wanted_pairs={row["key"] for row in watchlist},
        include_tournament_history=True,
    )
    kept, removed = [], []
    for row in watchlist:
        hits = [m for m in board if same_match(row["p1"], row["p2"], m.player1, m.player2)]
        finished = [m for m in hits if is_confirmed_finished(m)]
        if len(hits) == 1 and len(finished) == 1:
            removed.append((row["line"], finished[0]))
        else:
            kept.append(row["line"])
            if len(hits) > 1:
                print("KEEP AMBIGUOUS:", row["line"], "| source candidates:", len(hits))
            elif len(hits) == 1:
                print("KEEP NOT CONFIRMED FINISHED:", row["line"], "|", hits[0].status, "|", hits[0].set_scores)
            else:
                print("KEEP NOT FOUND ON CURRENT BOARD:", row["line"])
    print("RESOURCE: B (COMPLETED-MATCH CLEANUP)")
    print("SOURCE MATCHES PARSED:", len(board))
    print("WATCHLIST BEFORE:", len(watchlist))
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
