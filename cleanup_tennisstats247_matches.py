"""TennisStats247-only conservative cleanup of Matches.txt."""
from pathlib import Path
from match_identity import load_watchlist, same_match
from tennisstats_source import fetch_board, is_confirmed_finished

MASTER = Path("Matches.txt")

def main():
    if not MASTER.read_text(encoding="utf-8").strip():
        print("Matches.txt is empty; no cleanup required.")
        return
    watchlist = load_watchlist(str(MASTER))
    board = fetch_board(wanted_pairs={row["key"] for row in watchlist}, include_tournament_history=True)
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
    print("SOURCE: TennisStats247")
    print("BOARD MATCHES PARSED:", len(board))
    print("WATCHLIST BEFORE:", len(watchlist))
    print("CONFIRMED FINISHED REMOVALS:", len(removed))
    for line, match in removed:
        print("REMOVE:", line, "|", match.status, "|", match.set_scores, "|", match.event_key)
    if removed:
        MASTER.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
        print("APPLIED: uniquely matched TennisStats247 finished rows removed.")
    else:
        print("NO CHANGE: Matches.txt preserved.")

if __name__ == "__main__":
    main()
