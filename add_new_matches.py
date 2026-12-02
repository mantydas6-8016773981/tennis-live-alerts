"""Append only new singles matches verified as BO3 on the TennisStats247 board.

Unready or ambiguous rows stay in NewMatches.txt for a later run. Malformed
rows and duplicate identities inside one submitted batch fail before any write.
"""
from pathlib import Path

from match_identity import (
    merge_new_matches,
    normalize_tournament,
    parse_rows,
    same_match,
    same_tournament,
)
from match_processing import archive_incoming_batch, compile_match_outputs
from tennisstats_source import fetch_board

MASTER = Path("Matches.txt")
INBOX = Path("NewMatches.txt")
EMPTY_INBOX = (
    "# Add new matches below in this format:\\n"
    "# Full Player One | Full Player Two\\n"
    "# Optional explicit event: Tournament Name | Full Player One | Full Player Two\\n"
)


def partition_additions(additions, board):
    """Return source-verified BO3 rows and original rows that must be retried."""
    verified, deferred = [], []
    for row in additions:
        hits = [
            match for match in board
            if same_match(row["p1"], row["p2"], match.player1, match.player2)
            and (
                not row.get("tournament")
                or same_tournament(row["tournament"], match.tournament_name)
            )
        ]
        if len(hits) != 1:
            print(
                f"DEFER: expected exactly one TennisStats247 match for "
                f"{row['line']!r}; found {len(hits)} after tournament filtering"
            )
            deferred.append(row)
            continue
        match = hits[0]
        if match.match_format != "BO3":
            print(
                f"DEFER: {row['line']!r} is reported as {match.match_format!r}; "
                "only confirmed BO3 rows are added"
            )
            deferred.append(row)
            continue
        if not match.tournament_name.strip():
            print(f"DEFER: TennisStats247 did not provide a tournament for {row['line']!r}")
            deferred.append(row)
            continue

        verified_row = dict(row)
        verified_row["tournament"] = match.tournament_name.strip()
        verified_row["tournament_key"] = normalize_tournament(match.tournament_name)
        verified_row["line"] = (
            f"{match.tournament_name.strip()} | {row['p1']} | {row['p2']}"
        )
        verified.append(verified_row)
    return verified, deferred


def _serialize_deferred(rows):
    """Keep pending rows in a valid, retryable inbox representation."""
    lines = [EMPTY_INBOX.rstrip()]
    for row in rows:
        tournament = str(row.get("tournament") or "").strip()
        if tournament:
            lines.append(f"{tournament} | {row['p1']} | {row['p2']}")
        else:
            lines.append(f"{row['p1']} | {row['p2']}")
    return "\\n".join(lines) + "\\n"


def main():
    if not MASTER.exists():
        raise SystemExit("Matches.txt is missing; refusing to create/replace the master list.")
    if not INBOX.exists():
        raise SystemExit("NewMatches.txt is missing; nothing was changed.")

    incoming_text = INBOX.read_text(encoding="utf-8")
    incoming_lines = incoming_text.splitlines()
    if not any(line.strip() and not line.strip().startswith("#") for line in incoming_lines):
        print("NewMatches.txt contains no submitted match rows; nothing to do.")
        return

    # Validate the complete submitted batch before contacting the provider.
    # This fails hard for malformed rows, repeated pairs, and bad section syntax.
    parse_rows(incoming_lines, source_name="NewMatches.txt", reject_duplicates=True)
    existing_lines = MASTER.read_text(encoding="utf-8").splitlines()
    existing, additions, duplicates = merge_new_matches(
        existing_lines, incoming_lines
    )

    # Existing master entries are duplicates and are skipped; duplicates within
    # the incoming batch have already failed validation above.
    if not additions:
        INBOX.write_text(EMPTY_INBOX, encoding="utf-8")
        print("NO NEW MATCHES. EXISTING-MASTER DUPLICATES SKIPPED:", duplicates)
        return

    archive = archive_incoming_batch(incoming_text)
    wanted_pairs = {row["key"] for row in additions}
    board = fetch_board(wanted_pairs=wanted_pairs)
    verified, deferred = partition_additions(additions, board)

    if verified:
        combined = existing + verified
        master_backup = MASTER.read_text(encoding="utf-8")
        MASTER.write_text(
            "\\n".join(
                (["=== " + row["tournament"] + " ==="] if row.get("tournament") != (
                    combined[i - 1].get("tournament") if i else None
                ) and row.get("tournament") else [])
                + [row["p1"] + " | " + row["p2"]]
                for i, row in enumerate(combined)
            ) + "\\n",
            encoding="utf-8",
        )
        try:
            compile_match_outputs(MASTER)
        except Exception:
            MASTER.write_text(master_backup, encoding="utf-8")
            raise
    else:
        combined = existing

    INBOX.write_text(
        _serialize_deferred(deferred) if deferred else EMPTY_INBOX,
        encoding="utf-8",
    )

    print("SOURCE: TennisStats247")
    print("ARCHIVED SUBMITTED BATCH:", archive.as_posix())
    print("EXISTING MATCHES PRESERVED:", len(existing))
    print("NEW BO3 MATCHES VERIFIED AND ADDED:", len(verified))
    print("PENDING / AMBIGUOUS / NON-BO3 ROWS RETAINED:", len(deferred))
    print("DUPLICATES ALREADY IN MASTER SKIPPED:", duplicates)
    print("FINAL MATCHES.TXT COUNT:", len(combined))
    print("RESOURCE A AND RESOURCE B RECOMPILED:", "YES" if verified else "NO")
    for row in verified:
        print("ADDED:", row["line"])
    for row in deferred:
        print("RETAINED FOR RETRY:", row["line"])


if __name__ == "__main__":
    main()
