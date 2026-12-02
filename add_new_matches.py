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
    "# Add new matches below in this format:\n"
    "# Full Player One | Full Player Two\n"
    "# Optional explicit event: Tournament Name | Full Player One | Full Player Two\n"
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


def _serialize_master(rows):
    """Write each verified match with its own explicit tournament identity."""
    return "".join(
        f"{row['tournament']} | {row['p1']} | {row['p2']}\\n"
        for row in rows
    )
        MASTER.write_text(_serialize_master(combined), encoding="utf-8")

