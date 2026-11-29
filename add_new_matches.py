"""Safely append a new batch to Matches.txt without replacing unfinished rows."""
from pathlib import Path
from match_identity import merge_new_matches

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

    # Validate both complete files before writing either one. Invalid input is
    # left untouched for correction; no partial merge is performed.
    existing, additions, duplicates = merge_new_matches(
        MASTER.read_text(encoding="utf-8").splitlines(),
        INBOX.read_text(encoding="utf-8").splitlines(),
    )

    combined = existing + additions
    if additions:
        MASTER.write_text(
            "\n".join(row["line"] for row in combined) + "\n",
            encoding="utf-8",
        )

    # Clear the inbox only after a successful merge (including duplicate-only batches).
    INBOX.write_text(EMPTY_INBOX, encoding="utf-8")

    print("EXISTING MATCHES PRESERVED:", len(existing))
    print("NEW MATCHES ADDED:", len(additions))
    print("DUPLICATES SKIPPED:", duplicates)
    print("FINAL MATCHES.TXT COUNT:", len(combined))
    for row in additions:
        print("ADDED:", row["line"])
    print("INBOX CLEARED FOR NEXT BATCH.")


if __name__ == "__main__":
    main()
