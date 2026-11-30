"""Completed-match cleanup using the independent TennisExplorer adapter (Resource B)."""
from pathlib import Path

from match_processing import compile_match_outputs, load_resource_matches
from tennisexplorer_source import fetch_matches, is_confirmed_finished

MASTER = Path("Matches.txt")


def load_cleanup_watchlist():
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
    matches = fetch_matches(watchlist)
    kept, removed = [], []
    for row in watchlist:
        hits = [
            match for match in matches
            if (
                match.player1 and match.player2
                and (
                    (match.player1 and match.player2)
                )
            )
            and (
                # The adapter has already verified both full player names
                # against this watchlist pair before returning a match.
                True
            )
        ]
        # Match detail results are emitted only after full-name verification.
        # Use the provider event's candidate order-independent identity by
        # matching the verified row's names against this exact watchlist row.
        from tennisexplorer_source import _same_player
        hits = [
            match for match in hits
            if (
                (_same_player(match.player1, row["p1"]) and _same_player(match.player2, row["p2"]))
                or (_same_player(match.player1, row["p2"]) and _same_player(match.player2, row["p1"]))
            )
        ]
        finished = [match for match in hits if is_confirmed_finished(match)]
        if len(hits) == 1 and len(finished) == 1:
            removed.append((row["line"], finished[0]))
        else:
            kept.append(row["line"])
            if len(hits) > 1:
                print("KEEP AMBIGUOUS:", row["line"], "| TennisExplorer matches:", len(hits))
            elif len(hits) == 1:
                print("KEEP NOT CONFIRMED FINISHED:", row["line"], "|", hits[0].set_scores)
            else:
                print("KEEP NOT FOUND OR NOT UNIQUELY VERIFIED:", row["line"])
    print("RESOURCE: B (TENNISEXPLORER COMPLETED-MATCH CLEANUP)")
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
