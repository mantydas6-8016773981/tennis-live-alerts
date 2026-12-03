"""Refresh the retained watchlist and report the current Skyfair247 snapshot count.

New source rows are added, but absent rows remain retained until Resource B
confirms an exact finished result. Report current-feed and retained counts separately.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import os

from match_identity import parse_rows, pair_key
from match_processing import archive_incoming_batch, compile_match_outputs, load_resource_matches
from skyfair247_source import fetch_live_board

MASTER_PATH = Path("Matches.txt")
RETAINED_PATH = Path("RetainedMatches.txt")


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
    """Merge newly discovered Skyfair rows; absence is never proof of completion."""
    existing_rows = parse_rows(str(existing_content or "").splitlines(), source_name="existing Matches.txt") if str(existing_content or "").strip() else []
    current_rows = parse_rows(str(incoming_content or "").splitlines(), source_name="current Skyfair snapshot") if str(incoming_content or "").strip() else []

    existing_by_id = {
        (row["tournament_key"], row["key"]): row
        for row in existing_rows
    }
    current_by_id = {
        (row["tournament_key"], row["key"]): row
        for row in current_rows
    }
    retained = len(existing_by_id.keys() & current_by_id.keys())
    added = len(current_by_id.keys() - existing_by_id.keys())

    # Preserve every existing watch entry when the live board omits it. A feed
    # omission may be caused by visibility, market availability, or a partial
    # response; only Resource B's exact, verified-finished rule may delete it.
    merged = dict(existing_by_id)
    merged.update(current_by_id)
    return _format_rows(list(merged.values())), retained, added, 0


def refresh():
    # Fetch/parse first. Any network or schema failure raises before files are changed.
    board = fetch_live_board()
    snapshot_at_utc = datetime.now(timezone.utc).isoformat()
    incoming = build_master_text(board, allow_empty=True)
    # Matches.txt is the exact latest feed snapshot. RetainedMatches.txt is
    # the durable watchlist used by Resource A/B; feed absence alone never deletes.
    existing = RETAINED_PATH.read_text(encoding="utf-8") if RETAINED_PATH.is_file() else (
        MASTER_PATH.read_text(encoding="utf-8") if MASTER_PATH.is_file() else ""
    )
    retained_content, retained, added, removed = replace_master_text(existing, incoming)

    archive_incoming_batch(incoming)
    MASTER_PATH.write_text(incoming, encoding="utf-8")
    RETAINED_PATH.write_text(retained_content, encoding="utf-8")
    alert = compile_match_outputs(str(RETAINED_PATH))
    alert_rows = load_resource_matches("alert", str(RETAINED_PATH))
    cleanup_rows = load_resource_matches("cleanup", str(RETAINED_PATH))
    if len(alert_rows) != len(cleanup_rows) or len(alert_rows) != alert[0]["match_count"]:
        raise AssertionError("Refreshed Resource A/B coverage does not match the current Skyfair snapshot.")

    current_source_count = len(parse_rows(incoming.splitlines(), source_name="current Skyfair snapshot")) if incoming.strip() else 0
    print("SKYFAIR_WATCHLIST_RETAINED_CURRENT_SOURCE", retained)
    print("SKYFAIR_WATCHLIST_ADDED_FROM_CURRENT_SOURCE", added)
    print("SKYFAIR_WATCHLIST_REMOVED_NOT_IN_CURRENT_SOURCE", removed)
    print("SKYFAIR_WATCHLIST_CURRENT_SOURCE_MATCHES", current_source_count)
    print("SKYFAIR_WATCHLIST_RETAINED_MATCHES", len(alert_rows))
    print("SKYFAIR_MATCHES_TXT_CURRENT_ENTRIES", current_source_count)
    print("SKYFAIR_CURRENT_FEED_MATCH_COUNT", current_source_count)
    # This is the single authoritative operational count for the fetched snapshot.
    print("SKYFAIR_ACTIVE_MATCHES_LEFT", current_source_count)
    print("SKYFAIR_COUNT_SNAPSHOT_UTC", snapshot_at_utc)
    print("SKYFAIR_COUNT_SOURCE", "fresh_skyfair247_api_snapshot_non_finished")
    # Expose this fresh snapshot as named GitHub Actions outputs so the
    # workflow can print a final, unambiguous count after all refresh steps.
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as output:
            output.write(f"active_matches={current_source_count}\n")
            output.write(f"snapshot_utc={snapshot_at_utc}\n")
    github_summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if github_summary:
        with open(github_summary, "a", encoding="utf-8") as summary:
            summary.write(
                "## Authoritative Skyfair247 active-match count\n"
                f"- Active matches in this fresh feed snapshot: **{current_source_count}**\n"
                f"- Snapshot time (UTC): `{snapshot_at_utc}`\n"
                "- Count excludes finished matches; Matches.txt is this current snapshot.\n"
                "- RetainedMatches.txt is the separate durable alert/cleanup watchlist.\n"
            )
    print("SKYFAIR_WATCHLIST_TOURNAMENTS", len(alert[0]["tournament_groups"]))
    print("SKYFAIR_WATCHLIST_FINISHED_EXCLUDED", "yes")
    print("SKYFAIR_WATCHLIST_SOURCE_OF_TRUTH", "skyfair247.live discovery; Resource B verified-finished removal")
    print("SKYFAIR_WATCHLIST_RESOURCE_PARITY", "PASS")
    # Operational matches-left count is the current feed snapshot, not retained rows.
    return current_source_count


if __name__ == "__main__":
    refresh()
