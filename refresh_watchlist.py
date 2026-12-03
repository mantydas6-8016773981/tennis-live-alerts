"""Refresh active monitoring inputs from the latest Skyfair247 feed.

Matches.txt and RetainedMatches.txt are the active feed snapshot. Rows absent
from a successful non-empty snapshot are quarantined, not deleted, and are
automatically reactivated if they reappear in the feed.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import json
import os

from match_identity import parse_rows, pair_key
from match_processing import archive_incoming_batch, compile_match_outputs, load_resource_matches
from skyfair247_source import fetch_live_board

MASTER_PATH = Path("Matches.txt")
RETAINED_PATH = Path("RetainedMatches.txt")
QUARANTINE_PATH = Path("resource_b/unmatched_watchlist.json")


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


def _load_quarantine():
    if not QUARANTINE_PATH.exists():
        return {"schema_version": 1, "provider": "skyfair247", "unmatched_matches": []}
    data = json.loads(QUARANTINE_PATH.read_text(encoding="utf-8"))
    if (data.get("schema_version") != 1 or data.get("provider") != "skyfair247"
            or not isinstance(data.get("unmatched_matches"), list)):
        raise RuntimeError("Unmatched-watchlist quarantine is invalid; refusing refresh.")
    return data


def reconcile_watchlist(existing_content, incoming_content, quarantine_doc, observed_at):
    """Make active watchlist equal the current feed; preserve absent rows in quarantine."""
    existing_rows = parse_rows(str(existing_content or "").splitlines(),
                               source_name="existing RetainedMatches.txt") if str(existing_content or "").strip() else []
    current_rows = parse_rows(str(incoming_content or "").splitlines(),
                               source_name="current Skyfair snapshot") if str(incoming_content or "").strip() else []

    if not current_rows:
        raise RuntimeError("Refusing to reconcile against an empty Skyfair feed snapshot.")

    existing_by_id = {(row["tournament_key"], row["key"]): row for row in existing_rows}
    current_by_id = {(row["tournament_key"], row["key"]): row for row in current_rows}

    if (quarantine_doc.get("schema_version") != 1
            or quarantine_doc.get("provider") != "skyfair247"
            or not isinstance(quarantine_doc.get("unmatched_matches"), list)):
        raise ValueError("Invalid unmatched-watchlist quarantine document.")

    quarantined = {}
    for item in quarantine_doc["unmatched_matches"]:
        if not isinstance(item, dict) or not item.get("tournament_key") or not isinstance(item.get("identity_key"), list):
            raise ValueError("Malformed row in unmatched-watchlist quarantine.")
        identity = (item["tournament_key"], tuple(item["identity_key"]))
        if identity in quarantined:
            raise ValueError("Duplicate identity in unmatched-watchlist quarantine.")
        quarantined[identity] = dict(item)

    # A quarantined match that reappears in the provider snapshot is reactivated.
    for identity in current_by_id:
        quarantined.pop(identity, None)

    newly_quarantined = 0
    for identity, row in existing_by_id.items():
        if identity in current_by_id:
            continue
        record = quarantined.get(identity)
        if record is None:
            record = {
                "tournament_name": row["tournament"],
                "tournament_key": row["tournament_key"],
                "player1": row["p1"],
                "player2": row["p2"],
                "identity_key": list(row["key"]),
                "first_quarantined_utc": observed_at,
            }
            newly_quarantined += 1
        record["last_seen_in_retained_watchlist_utc"] = observed_at
        record["status"] = "feed_absent_not_confirmed_finished"
        quarantined[identity] = record

    quarantine_out = {
        "schema_version": 1,
        "provider": "skyfair247",
        "updated_at_utc": observed_at,
        "unmatched_matches": sorted(
            quarantined.values(),
            key=lambda item: (item["tournament_name"].casefold(),
                              item["player1"].casefold(), item["player2"].casefold()),
        ),
    }
    overlap = len(existing_by_id.keys() & current_by_id.keys())
    added = len(current_by_id.keys() - existing_by_id.keys())
    moved_to_quarantine = len(existing_by_id.keys() - current_by_id.keys())
    return incoming_content, overlap, added, moved_to_quarantine, newly_quarantined, quarantine_out


def refresh():
    # Fetch and validate before any file mutation. Empty/failed feeds never erase active state.
    board = fetch_live_board()
    snapshot_at_utc = datetime.now(timezone.utc).isoformat()
    incoming = build_master_text(board, allow_empty=True)
    if not incoming.strip():
        raise RuntimeError("Skyfair returned zero eligible matches; preserving existing active lists.")

    existing = RETAINED_PATH.read_text(encoding="utf-8") if RETAINED_PATH.is_file() else (
        MASTER_PATH.read_text(encoding="utf-8") if MASTER_PATH.is_file() else ""
    )
    quarantine = _load_quarantine()
    active_content, overlap, added, moved, newly_quarantined, quarantine_out = reconcile_watchlist(
        existing, incoming, quarantine, snapshot_at_utc
    )

    archive_incoming_batch(incoming)
    MASTER_PATH.write_text(incoming, encoding="utf-8")
    RETAINED_PATH.write_text(active_content, encoding="utf-8")
    QUARANTINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QUARANTINE_PATH.write_text(json.dumps(quarantine_out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    alert = compile_match_outputs(str(RETAINED_PATH))
    alert_rows = load_resource_matches("alert", str(RETAINED_PATH))
    cleanup_rows = load_resource_matches("cleanup", str(RETAINED_PATH))
    if len(alert_rows) != len(cleanup_rows) or len(alert_rows) != alert[0]["match_count"]:
        raise AssertionError("Refreshed Resource A/B coverage does not match active RetainedMatches.txt.")

    current_source_count = len(parse_rows(incoming.splitlines(), source_name="current Skyfair snapshot"))
    active_count = len(parse_rows(active_content.splitlines(), source_name="active RetainedMatches.txt"))
    quarantine_count = len(quarantine_out["unmatched_matches"])
    if current_source_count != active_count or active_count != len(alert_rows):
        raise AssertionError("Current feed, active watchlist, and Resource A/B counts must be identical.")

    print("SKYFAIR_WATCHLIST_RETAINED_CURRENT_SOURCE", overlap)
    print("SKYFAIR_WATCHLIST_ADDED_FROM_CURRENT_SOURCE", added)
    print("SKYFAIR_WATCHLIST_MOVED_TO_QUARANTINE", moved)
    print("SKYFAIR_WATCHLIST_NEWLY_QUARANTINED", newly_quarantined)
    print("SKYFAIR_WATCHLIST_CURRENT_SOURCE_MATCHES", current_source_count)
    print("SKYFAIR_WATCHLIST_RETAINED_MATCHES", active_count)
    print("SKYFAIR_WATCHLIST_QUARANTINED_MATCHES", quarantine_count)
    print("SKYFAIR_MATCHES_TXT_CURRENT_ENTRIES", current_source_count)
    print("SKYFAIR_ACTIVE_MATCHES_LEFT", current_source_count)
    print("SKYFAIR_COUNT_SNAPSHOT_UTC", snapshot_at_utc)
    print("SKYFAIR_COUNT_SOURCE", "fresh_skyfair247_api_snapshot_non_finished")
    print("SKYFAIR_ACTIVE_COUNT_PARITY", "PASS")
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
                f"- Current feed: **{current_source_count}**\n"
                f"- Active Resource A/B watchlist: **{active_count}**\n"
                f"- Feed-absent quarantined entries: **{quarantine_count}** (not deleted; not active until they reappear)\n"
                f"- Snapshot time (UTC): `{snapshot_at_utc}`\n"
                "- Empty feed snapshots fail closed and never erase active lists.\n"
            )
    print("SKYFAIR_WATCHLIST_TOURNAMENTS", len(alert[0]["tournament_groups"]))
    print("SKYFAIR_WATCHLIST_FINISHED_EXCLUDED", "yes")
    print("SKYFAIR_WATCHLIST_SOURCE_OF_TRUTH", "fresh Skyfair247 non-finished feed snapshot")
    print("SKYFAIR_WATCHLIST_RESOURCE_PARITY", "PASS")
    return current_source_count


if __name__ == "__main__":
    refresh()
