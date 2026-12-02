"""TennisStats247-only conservative cleanup of Matches.txt."""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from match_identity import load_watchlist, normalize_tournament, pair_key, same_match
from tennisstats_source import fetch_board, is_confirmed_finished

MASTER = Path("Matches.txt")


def _line_identity(line, current_tournament):
    parts = [part.strip() for part in line.strip().split("|")]
    if len(parts) == 2 and all(parts):
        tournament, p1, p2 = current_tournament, parts[0], parts[1]
    elif len(parts) == 3 and all(parts):
        tournament, p1, p2 = parts
    else:
        return None
    key = pair_key(p1, p2)
    if key is None:
        return None
    return normalize_tournament(tournament), key


def _preserve_watchlist_structure(original_text, removed_identities):
    """Remove only selected match rows; preserve headings, comments and blank lines."""
    output = []
    current_tournament = ""
    removed_count = 0
    for raw_line in original_text.splitlines(keepends=True):
        stripped = raw_line.strip()
        section = re.fullmatch(r"===\\s*(.*?)\\s*===", stripped)
        if section:
            current_tournament = section.group(1).strip()
            output.append(raw_line)
            continue
        identity = _line_identity(raw_line, current_tournament)
        if identity in removed_identities:
            removed_count += 1
            continue
        output.append(raw_line)
    return "".join(output), removed_count


def main():
    parser = argparse.ArgumentParser(description="Clean up confirmed-finished TennisStats247 matches")
    parser.add_argument(
        "--prune-missing",
        action="store_true",
        help="Also remove rows with 0 hits on current board + tournament history (off by default).",
    )
    args = parser.parse_args()

    if not MASTER.exists() or not MASTER.read_text(encoding="utf-8").strip():
        print("Matches.txt is empty or missing; no cleanup required.")
        return

    original_text = MASTER.read_text(encoding="utf-8")
    watchlist = load_watchlist(str(MASTER))
    board = fetch_board(
        wanted_pairs={row["key"] for row in watchlist},
        include_tournament_history=True,
    )

    removed = []
    for row in watchlist:
        hits = [m for m in board if same_match(row["p1"], row["p2"], m.player1, m.player2)]
        finished = [m for m in hits if is_confirmed_finished(m)]

        if len(hits) == 1 and len(finished) == 1:
            removed.append((row, finished[0], "CONFIRMED_FINISHED"))
        elif args.prune_missing and len(hits) == 0:
            removed.append((row, None, "PRUNED_MISSING"))
        else:
            if len(hits) > 1:
                print("KEEP AMBIGUOUS:", row["line"], "| source candidates:", len(hits))
            elif len(hits) == 1:
                print("KEEP NOT CONFIRMED FINISHED:", row["line"], "|", hits[0].status, "|", hits[0].set_scores)
            else:
                print("KEEP NOT FOUND ON CURRENT BOARD:", row["line"])

    print("SOURCE: TennisStats247")
    print("BOARD MATCHES PARSED:", len(board))
    print("WATCHLIST BEFORE:", len(watchlist))
    print("REMOVALS:", len(removed))
    for row, match, reason in removed:
        if match is not None:
            print(f"REMOVE [{reason}]:", row["line"], "|", match.status, "|", match.set_scores, "|", match.event_key)
        else:
            print(f"REMOVE [{reason}]:", row["line"])

    if removed:
        removed_identities = {
            (row["tournament_key"], row["key"])
            for row, _match, _reason in removed
        }
        updated_text, actual_removed = _preserve_watchlist_structure(original_text, removed_identities)
        if actual_removed != len(removed):
            raise RuntimeError(
                f"Safety check failed: expected to remove {len(removed)} rows, "
                f"but matched {actual_removed} source lines. Matches.txt was not changed."
            )
        temporary = MASTER.with_suffix(MASTER.suffix + ".tmp")
        temporary.write_text(updated_text, encoding="utf-8")
        temporary.replace(MASTER)
        print("APPLIED: Matches.txt updated; tournament headings preserved.")
    else:
        print("NO CHANGE: Matches.txt preserved.")


if __name__ == "__main__":
    main()
