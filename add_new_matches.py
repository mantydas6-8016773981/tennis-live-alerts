"""Merge a new batch of matches into Matches.txt without replacing unfinished rows.

Put incoming rows in NewMatches.txt using:
Full Player One | Full Player Two

Only exact canonical player-pair identities from match_identity.py are used.
"""
from pathlib import Path
from match_identity import pair_key, parse_watchlist_line

MASTER = Path("Matches.txt")
INBOX = Path("NewMatches.txt")


def read_rows(path, *, allow_empty=False):
    rows = []
    if not path.exists():
        if allow_empty:
            return rows
        raise SystemExit(f"Required file is missing: {path}")
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parsed = parse_watchlist_line(line)
        if parsed is None:
            raise SystemExit(
                f"Invalid row in {path} line {line_no}: {line!r}. "
                "Expected exactly: Full Player One | Full Player Two"
            )
        p1, p2 = parsed
        rows.append((line, pair_key(p1, p2)))
    keys = [key for _, key in rows]
    if len(keys) != len(set(keys)):
        raise SystemExit(f"Duplicate player pair found inside {path}; no files changed.")
    if not rows and not allow_empty:
        raise SystemExit(f"{path} contains no valid match rows.")
    return rows


def main():
    existing = read_rows(MASTER, allow_empty=True)
    incoming = read_rows(INBOX, allow_empty=True)

    existing_keys = {key for _, key in existing}
    additions = []
    skipped = 0
    for row, key in incoming:
        if key in existing_keys:
            skipped += 1
            continue
        additions.append((row, key))
        existing_keys.add(key)

    combined = existing + additions
    if combined:
        MASTER.write_text("\n".join(row for row, _ in combined) + "\n", encoding="utf-8")
    else:
        MASTER.write_text("", encoding="utf-8")

    # Clear the inbox only after the master list has been written successfully.
    INBOX.write_text(
        "# Add new matches below in this format:\n"
        "# Full Player One | Full Player Two\n",
        encoding="utf-8",
    )

    print("EXISTING MATCHES PRESERVED:", len(existing))
    print("NEW MATCHES ADDED:", len(additions))
    print("DUPLICATES SKIPPED:", skipped)
    print("FINAL MATCHES.TXT COUNT:", len(combined))
    print("INBOX CLEARED FOR NEXT BATCH.")
    for row, _ in additions:
        print("ADDED:", row)


if __name__ == "__main__":
    main()
