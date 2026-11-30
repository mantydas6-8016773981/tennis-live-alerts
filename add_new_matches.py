"""Archive incoming batches, merge the master list, and compile both resource inputs."""
from pathlib import Path

from match_identity import merge_new_matches
from match_processing import archive_incoming_batch, compile_match_outputs

MASTER = Path("Matches.txt")
INBOX = Path("NewMatches.txt")
EMPTY_INBOX = (
    "# Preferred format: group rows under a tournament heading.\n"
    "# === Tournament Name ===\n"
    "# Player One | Player Two\n"
    "# Or use one row: Tournament Name | Player One | Player Two\n"
)


def serialize_master(rows):
    """Write canonical tournament sections without losing inherited section labels."""
    lines = []
    active_tournament = None
    for row in rows:
        tournament = str(row.get("tournament") or "").strip()
        if tournament != active_tournament:
            if tournament:
                lines.append("=== " + tournament + " ===")
            active_tournament = tournament
        lines.append(row["p1"] + " | " + row["p2"])
    return "\n".join(lines) + ("\n" if lines else "")


def validate_new_matches_have_tournaments(additions):
    """Reject new rows without a tournament; never infer an event from names alone."""
    unlabeled = [row for row in additions if not row.get("tournament")]
    if unlabeled:
        preview = "; ".join(row["line"] for row in unlabeled[:5])
        raise ValueError(
            "Every new match must include its tournament name. "
            "Use a === Tournament Name === section or Tournament | Player 1 | Player 2. "
            f"Unlabeled rows: {preview}"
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
    # Every newly submitted match must carry a tournament identity. Legacy
    # rows are preserved until their tournament can be backfilled from a source.
    try:
        validate_new_matches_have_tournaments(additions)
    except ValueError as exc:
        raise SystemExit("REJECTED: " + str(exc))

    if additions:
        MASTER.write_text(
            serialize_master(combined),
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
