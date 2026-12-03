"""Refresh the active watchlist from the current Skyfair247.live snapshot only.

The source snapshot is authoritative: matches absent from the latest successful
Skyfair feed are removed. A failed fetch/parse never reaches the write step.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from match_identity import parse_rows, pair_key
from match_processing import archive_incoming_batch, compile_match_outputs, load_resource_matches
from skyfair247_source import fetch_live_board

MASTER_PATH = Path("Matches.txt")


def _format_rows(rows):
    grouped = defaultdict(list)
    for row in rows:
        tournament = str(row.get("tournament") or "").strip()
        p1, p2 = str(row.get("p1") or "").strip(), str(row.get("p2") or "").strip()
        identity = (tournament.casefold(), pair_key(p1, p2))
        if not tournament or not p1 or not p2 or identity[1] is None:
            raise ValueError("Cannot write a master row without a tournament and valid player pair.")
        grouped[tournament].append((p1, p2))

    lines = []
    for tournament in sorted(grouped, key=str.casefold):
        lines.append(f"=== {tournament} ===")
        for p1, p2 in sorted(grouped[tournament], key=lambda pair: (pair[0].casefold(), pair[1].casefold())):
            lines.append(f"{p1} | {p2}")
        lines.append("")
    return "\n".join(lines).rstrip() + ("\n" if lines else "")


def build_master_text(board, allow_empty=False):
    """Build the active snapshot from all valid non-finished Skyfair feed rows."""
    grouped = defaultdict(list)
    seen = set()
    for match in board:
        if match.status == "finished":
            continue
        tournament = str(match.tournament_name or "").strip()
        p1, p2 = str(match.player1 or "").strip(), str(match.player2 or "").strip()
        identity = (tournament.casefold(), pair_key(p1, p2))
        if not tournament or not p1 or not p2 or identity[1] is None:
            continue
        if identity in seen:
            raise ValueError(f"Duplicate tournament/player identity in live feed: {tournament}: {p1} vs {p2}")
        seen.add(identity)
        grouped[tournament].append((p1, p2))

    if not grouped:
        if allow_empty:
            return ""
        raise RuntimeError("Skyfair feed produced zero eligible tennis matches.")

    rows = [
        {"tournament": tournament, "p1": p1, "p2": p2}
        for tournament, pairs in grouped.items()
        for p1, p2 in pairs
    ]
    return _format_rows(rows)


def replace_master_text(existing_content, incoming_content):
    """Replace historical identities with exactly the latest Skyfair snapshot."""
    existing_rows = parse_rows(str(existing_content or "").splitlines(), source_name="existing Matches.txt") if str(existing_content or "").strip() else []
    current_rows = parse_rows(str(incoming_content or "").splitlines(), source_name="current Skyfair snapshot") if str(incoming_content or "").strip() else []

    existing_ids = {(row["tournament_key"], row["key"]) for row in existing_rows}
    current_ids = {(row["tournament_key"], row["key"]) for row in current_rows}
    added = len(current_ids - existing_ids)
    removed = len(existing_ids - current_ids)
    retained = len(existing_ids & current_ids)

    # Reformat only current source rows. No historical or third-party rows survive.
    return _format_rows(current_rows), retained, added, removed


def refresh():
    # Fetch/parse first. Any network or schema failure raises before files are changed.
    board = fetch_live_board()
    incoming = build_master_text(board, allow_empty=True)
    existing = MASTER_PATH.read_text(encoding="utf-8") if MASTER_PATH.is_file() else ""
    # A zero-row response can mean a genuinely empty board, but it can also
    # mean a partial/schema-shifted feed whose rows were all skipped. Never let
    # that ambiguous snapshot erase a previously populated watchlist.
    if not incoming and str(existing).strip():
        raise RuntimeError(
            "Skyfair snapshot contains zero eligible matches while the master "
            "watchlist is populated; refusing to erase Matches.txt. Retry on "
            "the next feed poll and inspect SKYFAIR_RAW_ROW_DIAG records."
        )
    content, retained, added, removed = replace_master_text(existing, incoming)

    archive_incoming_batch(content)
    MASTER_PATH.write_text(content, encoding="utf-8")
    alert = compile_match_outputs(str(MASTER_PATH))
    alert_rows = load_resource_matches("alert")
    cleanup_rows = load_resource_matches("cleanup")
    if len(alert_rows) != len(cleanup_rows) or len(alert_rows) != alert[0]["match_count"]:
        raise AssertionError("Refreshed Resource A/B coverage does not match the current Skyfair snapshot.")

    print("SKYFAIR_WATCHLIST_RETAINED_CURRENT_SOURCE", retained)
    print("SKYFAIR_WATCHLIST_ADDED_FROM_CURRENT_SOURCE", added)
    print("SKYFAIR_WATCHLIST_REMOVED_NOT_IN_CURRENT_SOURCE", removed)
    print("SKYFAIR_WATCHLIST_CURRENT_SOURCE_MATCHES", len(alert_rows))
    print("SKYFAIR_WATCHLIST_TOURNAMENTS", len(alert[0]["tournament_groups"]))
    print("SKYFAIR_WATCHLIST_FINISHED_EXCLUDED", "yes")
    print("SKYFAIR_WATCHLIST_SOURCE_OF_TRUTH", "skyfair247.live")
    print("SKYFAIR_WATCHLIST_RESOURCE_PARITY", "PASS")
    return len(alert_rows)


if __name__ == "__main__":
    refresh()
