"""Refresh the master tennis watchlist without dropping unconfirmed matches.

Resource B may remove a match only after the live feed explicitly confirms it
finished. A row missing from one feed snapshot is unknown, not finished, so
refreshes merge new feed rows into the persisted master list.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from match_identity import merge_new_matches, pair_key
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
    """Build a deterministic batch from every valid non-finished feed row."""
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
        raise RuntimeError("Skyfair feed produced zero eligible tennis matches; preserving the existing master list.")

    rows = [
        {"tournament": tournament, "p1": p1, "p2": p2}
        for tournament, pairs in grouped.items()
        for p1, p2 in pairs
    ]
    return _format_rows(rows)


def merge_master_text(existing_content, incoming_content):
    """Keep every existing identity and append unique current feed identities."""
    existing_rows, additions, duplicate_count = merge_new_matches(
        str(existing_content or "").splitlines(),
        str(incoming_content or "").splitlines(),
    )
    merged_rows = existing_rows + additions
    if not merged_rows:
        raise RuntimeError("No eligible feed matches and no existing master rows; refusing to publish an empty watchlist.")
    return _format_rows(merged_rows), len(existing_rows), len(additions), duplicate_count


def refresh():
    board = fetch_live_board()
    incoming = build_master_text(board, allow_empty=True)
    existing = MASTER_PATH.read_text(encoding="utf-8") if MASTER_PATH.is_file() else ""
    content, retained, added, duplicates = merge_master_text(existing, incoming)

    archive_incoming_batch(content)
    MASTER_PATH.write_text(content, encoding="utf-8")
    alert = compile_match_outputs(str(MASTER_PATH))
    # Reload both resources through the strict master-hash and identity validator.
    alert_rows = load_resource_matches("alert")
    cleanup_rows = load_resource_matches("cleanup")
    if len(alert_rows) != len(cleanup_rows) or len(alert_rows) != alert[0]["match_count"]:
        raise AssertionError("Refreshed Resource A/B coverage does not match the master watchlist.")
    print("SKYFAIR_WATCHLIST_RETAINED_EXISTING", retained)
    print("SKYFAIR_WATCHLIST_ADDED_NEW", added)
    print("SKYFAIR_WATCHLIST_ALREADY_PRESENT", duplicates)
    print("SKYFAIR_WATCHLIST_REFRESHED", len(alert_rows))
    print("SKYFAIR_WATCHLIST_TOURNAMENTS", len(alert[0]["tournament_groups"]))
    print("SKYFAIR_WATCHLIST_FINISHED_EXCLUDED", "yes")
    print("SKYFAIR_WATCHLIST_UNKNOWN_ABSENCE_POLICY", "KEEP")
    print("SKYFAIR_WATCHLIST_RESOURCE_PARITY", "PASS")
    return len(alert_rows)


if __name__ == "__main__":
    refresh()
