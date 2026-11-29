"""Append only new singles matches verified on the TennisStats247 board."""
from pathlib import Path
from match_identity import merge_new_matches, same_match
from tennisstats_source import fetch_board

MASTER = Path("Matches.txt")
INBOX = Path("NewMatches.txt")
EMPTY_INBOX = (
    "# Add new matches below in this format:\n"
    "# Full Player One | Full Player Two\n"
)


def main():
    if not MASTER.exists():
        raise SystemExit("Matches.txt is missing; refusing to create/replace the master list.")
    if not INBOX.exists():
        raise SystemExit("NewMatches.txt is missing; nothing was changed.")

    existing_lines = MASTER.read_text(encoding="utf-8").splitlines()
    incoming_lines = INBOX.read_text(encoding="utf-8").splitlines()
    existing, additions, duplicates = merge_new_matches(existing_lines, incoming_lines)

    if additions:
        board = fetch_board(wanted_pairs={row["key"] for row in additions})
        verified = []
        for row in additions:
            hits = [m for m in board if same_match(row["p1"], row["p2"], m.player1, m.player2)]
            if len(hits) != 1:
                raise SystemExit(
                    "INTAKE BLOCKED: expected exactly one TennisStats247 singles match for "
                    + row["line"] + "; found " + str(len(hits))
                    + ". Matches.txt and NewMatches.txt were not changed."
                )
            verified.append(row)

        combined = existing + verified
        MASTER.write_text(
            "\n".join(row["line"] for row in combined) + "\n",
            encoding="utf-8",
        )
    else:
        combined = existing

    # Clear only after validation and successful master write.
    INBOX.write_text(EMPTY_INBOX, encoding="utf-8")
    print("SOURCE: TennisStats247")
    print("EXISTING MATCHES PRESERVED:", len(existing))
    print("NEW MATCHES VERIFIED AND ADDED:", len(additions))
    print("DUPLICATES SKIPPED:", duplicates)
    print("FINAL MATCHES.TXT COUNT:", len(combined))
    for row in additions:
        print("ADDED:", row["line"])
    print("INBOX CLEARED.")


if __name__ == "__main__":
    main()
