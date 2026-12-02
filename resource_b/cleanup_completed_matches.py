"""Resource B: remove only exact watchlist rows explicitly marked finished in snapshot."""
from __future__ import annotations
import json, re, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from match_identity import normalize_tournament, pair_key, pairs_compatible, same_tournament
from match_processing import compile_match_outputs, load_resource_matches
from skyfair247_source import fetch_live_board, is_confirmed_finished

MASTER_PATH = Path("Matches.txt")
AUDIT_PATH = Path("resource_b/completed_results.json")

TERMINAL_SET_COUNTS = {(2, 0), (0, 2), (2, 1), (1, 2)}


def summarize_feed(board):
    """Explain which feed rows can and cannot support safe cleanup."""
    terminal = [match for match in board if match.sets in TERMINAL_SET_COUNTS]
    terminal_in_play = [
        match for match in terminal
        if str((match.raw_payload or {}).get("isInPlay", "")).strip().lower() in {"1", "true", "yes"}
    ]
    return {
        "rows_total": len(board),
        "rows_with_score": sum(bool(match.raw_score or match.set_scores) for match in board),
        "rows_in_play": sum(
            str((match.raw_payload or {}).get("isInPlay", "")).strip().lower() in {"1", "true", "yes"}
            for match in board
        ),
        "terminal_score_rows": len(terminal),
        "terminal_score_still_in_play": len(terminal_in_play),
        "confirmed_finished_rows": sum(is_confirmed_finished(match) for match in board),
        "terminal_score_events": [
            {
                "event_id": match.source_event_id,
                "players": [match.player1, match.player2],
                "sets": list(match.sets),
                "is_in_play": str((match.raw_payload or {}).get("isInPlay", "")).strip().lower() in {"1", "true", "yes"},
            }
            for match in terminal
        ],
    }

def resolve_finished(board, watchlist):
    candidates = {}
    for source in board:
        if not is_confirmed_finished(source):
            continue
        pair = pair_key(source.player1, source.player2)
        matches = [item for item in watchlist
                   if pairs_compatible(item["competitor_a"], item["competitor_b"], source.player1, source.player2)
                   and same_tournament(item.get("tournament_name", ""), source.tournament_name)]
        if len(matches) != 1:
            print("RESOURCE_B_KEEP_AMBIGUOUS_OR_UNMATCHED", source.player1, source.player2, source.tournament_name)
            continue
        item = matches[0]
        record = {"event_id": source.event_key, "match_id": item["match_id"],
                  "tournament_name": item["tournament_name"], "player1": item["competitor_a"],
                  "player2": item["competitor_b"], "status": "finished",
                  "snapshot_sets": list(source.sets) if source.sets else None,
                  "snapshot_set_scores": list(source.set_scores)}
        prior = candidates.get(item["match_id"])
        if prior and prior != record:
            candidates[item["match_id"]] = None
            print("RESOURCE_B_KEEP_CONFLICTING_FINISHED_ROWS", item["match_id"])
        elif item["match_id"] not in candidates:
            candidates[item["match_id"]] = record
    return [record for record in candidates.values() if record is not None]

def remove_exact_rows(records):
    targets = {(normalize_tournament(r["tournament_name"]), pair_key(r["player1"], r["player2"])): r for r in records}
    kept, removed, current_tournament = [], [], ""
    section_re = re.compile(r"^===\s*(.*?)\s*===$")
    for raw in MASTER_PATH.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        section = section_re.fullmatch(stripped)
        if section:
            current_tournament = section.group(1).strip()
            kept.append(raw)
            continue
        if not stripped or stripped.startswith("#"):
            kept.append(raw)
            continue
        parts = [part.strip() for part in stripped.split("|")]
        if len(parts) == 3 and all(parts):
            tournament, p1, p2 = parts
        elif len(parts) == 2 and all(parts):
            tournament, (p1, p2) = current_tournament, parts
        else:
            kept.append(raw)
            continue
        key = (normalize_tournament(tournament), pair_key(p1, p2))
        if key in targets:
            removed.append(targets.pop(key))
            print("RESOURCE_B_REMOVE_FINISHED", p1, "vs", p2, "|", tournament)
        else:
            kept.append(raw)
    if targets:
        print("RESOURCE_B_KEEP_MISSING_MASTER_IDENTITIES", len(targets))
    if not removed:
        return []
    MASTER_PATH.write_text("\n".join(kept).rstrip() + "\n", encoding="utf-8")
    return removed

def load_audit():
    if not AUDIT_PATH.exists():
        return {"schema_version": 2, "provider": "skyfair247", "removed_matches": []}
    data = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    if data.get("schema_version") != 2 or data.get("provider") != "skyfair247" or not isinstance(data.get("removed_matches"), list):
        raise RuntimeError("Resource B cleanup audit is invalid; refusing cleanup.")
    return data

def main():
    dry_run = "--dry-run" in sys.argv
    if not MASTER_PATH.is_file():
        raise FileNotFoundError("Matches.txt is missing; Resource B will not create an empty master list.")
    board, watchlist = fetch_live_board(), load_resource_matches("cleanup")
    candidates = resolve_finished(board, watchlist)
    feed_summary = summarize_feed(board)
    print("RESOURCE_B_LIVE_FEED_MATCHES", len(board))
    print("RESOURCE_B_FEED_DIAGNOSTICS", json.dumps(feed_summary, ensure_ascii=False, sort_keys=True))
    print("RESOURCE_B_VERIFIED_FINISHED_MATCHES", len(candidates))
    if not candidates:
        print("RESOURCE_B_ACTION KEEP_ALL_MATCHES")
        return
    if dry_run:
        for item in candidates:
            print("DRY_RUN_FINISHED_MATCH", json.dumps(item, ensure_ascii=False, sort_keys=True))
        print("RESOURCE_B_ACTION DRY_RUN_NO_DELETION")
        return
    audit = load_audit()
    known = {str(item.get("event_id")) for item in audit["removed_matches"]}
    fresh = [item for item in candidates if item["event_id"] not in known]
    if not fresh:
        print("RESOURCE_B_ACTION ALREADY_PROCESSED")
        return
    removed = remove_exact_rows(fresh)
    if not removed:
        print("RESOURCE_B_ACTION KEEP_ALL_MATCHES")
        return
    timestamp = datetime.now(timezone.utc).isoformat()
    for item in removed:
        item["removed_at_utc"] = timestamp
        audit["removed_matches"].append(item)
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_PATH.write_text(json.dumps(audit, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    compile_match_outputs(str(MASTER_PATH))
    load_resource_matches("alert")
    load_resource_matches("cleanup")
    print("RESOURCE_B_REMOVED_MATCHES", len(removed))
    print("RESOURCE_B_REMAINING_MASTER_MATCHES", len(load_resource_matches("cleanup")))
    print("RESOURCE_B_ACTION CLEANUP_COMPLETE")

if __name__ == "__main__":
    main()
