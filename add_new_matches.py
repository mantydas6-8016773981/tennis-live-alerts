"""Archive incoming batches, merge the master list, and compile both resource inputs."""
from pathlib import Path

from match_identity import merge_new_matches
from match_processing import archive_incoming_batch, compile_match_outputs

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

    incoming_text = INBOX.read_text(encoding="utf-8")
    incoming_lines = incoming_text.splitlines()
    has_batch_rows = any(line.strip() and not line.strip().startswith("#") for line in incoming_lines)
    archived = archive_incoming_batch(incoming_text) if has_batch_rows else None
    existing_lines = MASTER.read_text(encoding="utf-8").splitlines()

    # Validation is source-neutral: a provider outage or incomplete board must
    # never prevent the user's exact match list from entering the master list.
    existing, additions, duplicates = merge_new_matches(existing_lines, incoming_lines)
    combined = existing + additions
    if additions:
        MASTER.write_text(
            "\n".join(row["line"] for row in combined) + "\n",
            encoding="utf-8",
        )

    # Do not clear the inbox until both resource-specific outputs compile.
    compile_match_outputs(MASTER)
    INBOX.write_text(EMPTY_INBOX, encoding="utf-8")

    if archived:
        print("ARCHIVED INCOMING BATCH:", archived.as_posix())
    else:
        print("NO SUBMITTED MATCH ROWS; NO EMPTY BATCH ARCHIVED.")
    print("EXISTING MATCHES PRESERVED:", len(existing))
    print("NEW MATCHES ADDED:", len(additions))
    print("DUPLICATES SKIPPED:", duplicates)
    print("FINAL MATCHES.TXT COUNT:", len(combined))
    for row in additions:
        print("ADDED:", row["line"])
    print("RESOURCE A AND RESOURCE B COMPILED WITH IDENTICAL COVERAGE.")
    print("INBOX CLEARED.")


if __name__ == "__main__":
    main()
