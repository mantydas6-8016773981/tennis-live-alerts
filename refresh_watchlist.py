"""Refresh the master tennis watchlist from the current Skyfair247 tennis feed.

Only replace the watchlist after a successful, non-empty, fully parsed feed.
Finished matches are excluded; Resource B independently confirms and records
finished matches before removal from the master list.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from match_identity import pair_key
from match_processing import archive_incoming_batch, compile_match_outputs, load_resource_matches
from skyfair247_source import fetch_live_board

MASTER_PATH = Path("Matches.txt")


def build_master_text(board):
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
        raise RuntimeError("Skyfair feed produced zero eligible tennis matches; preserving the existing master list.")

    lines = []
    for tournament in sorted(grouped, key=str.casefold):
        lines.append(f"=== {tournament} ===")
        for p1, p2 in sorted(grouped[tournament], key=lambda pair: (pair[0].casefold(), pair[1].casefold())):
            lines.append(f"{p1} | {p2}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def refresh():
    board = fetch_live_board()
    content = build_master_text(board)
    archive_incoming_batch(content)
    MASTER_PATH.write_text(content, encoding="utf-8")
    alert = compile_match_outputs(str(MASTER_PATH))[0]
    # Reload both resources through the strict master-hash and identity validator.
    alert_rows = load_resource_matches("alert")
    cleanup_rows = load_resource_matches("cleanup")
    if len(alert_rows) != len(cleanup_rows) or len(alert_rows) != alert["match_count"]:
        raise AssertionError("Refreshed Resource A/B coverage does not match the master watchlist.")
    print("SKYFAIR_WATCHLIST_REFRESHED", len(alert_rows))
    print("SKYFAIR_WATCHLIST_TOURNAMENTS", len(alert["tournament_groups"]))
    print("SKYFAIR_WATCHLIST_FINISHED_EXCLUDED", "yes")
    print("SKYFAIR_WATCHLIST_RESOURCE_PARITY", "PASS")
    return len(alert_rows)


if __name__ == "__main__":
    refresh()
