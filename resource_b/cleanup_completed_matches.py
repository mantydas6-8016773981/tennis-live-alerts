"""Resource B: remove only exact watchlist matches with a terminal best-of-three set score."""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from match_identity import normalize_name, pair_key, normalize_tournament, same_tournament
from match_processing import compile_match_outputs, load_resource_matches

FEED_URL = "https://sky.api247.live/api8/getskyfairallevents/2"
MASTER_PATH = Path("Matches.txt")
AUDIT_PATH = Path("resource_b/completed_results.json")
SCORE_RE = re.compile(r"^\s*\((\d+)\)\s*(\d+)\s*-\s*(\d+)\s*\((\d+)\)\s*$")
PLAIN_SCORE_RE = re.compile(r"^\s*(\d+)\s*-\s*(\d+)\s*$")
FINAL_SET_COUNTS = {(2, 0), (0, 2), (2, 1), (1, 2)}


FINAL_RESULTS_PATH = Path("resource_a/final_results.json")


def load_resource_a_results():
    if not FINAL_RESULTS_PATH.exists():
        return []
    data = json.loads(FINAL_RESULTS_PATH.read_text(encoding="utf-8"))
    if (data.get("schema_version") != 1 or data.get("provider") != "skyfair247"
            or not isinstance(data.get("results"), list)):
        raise RuntimeError("Resource A final-results handoff is invalid; no matches were removed.")
    return data["results"]


def parse_terminal_score(value):
    """Return (left_sets, right_sets, raw_score) only for a completed BO3 result."""
    raw = str(value or "").strip()
    match = SCORE_RE.fullmatch(raw)
    if match:
        left_sets, _left_games, _right_games, right_sets = map(int, match.groups())
    else:
        plain = PLAIN_SCORE_RE.fullmatch(raw)
        if not plain:
            return None
        left_sets, right_sets = map(int, plain.groups())
    if (left_sets, right_sets) not in FINAL_SET_COUNTS:
        return None
    return left_sets, right_sets, raw


def load_audit():
    if not AUDIT_PATH.exists():
        return {"schema_version": 1, "removed_matches": []}
    data = json.loads(AUDIT_PATH.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or not isinstance(data.get("removed_matches"), list):
        raise RuntimeError("Resource B result history is invalid; refusing cleanup.")
    return data


def resolve_candidates(results, watchlist):
    """Validate Resource A's final-result handoff against Resource B's exact master identity."""
    by_id = {item["match_id"]: item for item in watchlist}
    found = {}
    for source in results:
        event_id = str(source.get("event_id") or "").strip()
        match_id = str(source.get("match_id") or "").strip()
        player1 = str(source.get("feed_player1") or "").strip()
        player2 = str(source.get("feed_player2") or "").strip()
        tournament = str(source.get("feed_tournament") or "").strip()
        terminal = parse_terminal_score(source.get("raw_score"))
        item = by_id.get(match_id)
        if not event_id or not item or not player1 or not player2 or not tournament or not terminal:
            print("RESOURCE_B_KEEP_INVALID_RESOURCE_A_RESULT", event_id or "NO_EVENT_ID", match_id)
            continue
        left_sets, right_sets, raw_score = terminal
        expected_set_score = f"{left_sets}-{right_sets}"
        if normalize_name(player1) == normalize_name(item["competitor_a"]):
            left_winner, right_winner = item["competitor_a"], item["competitor_b"]
        else:
            left_winner, right_winner = item["competitor_b"], item["competitor_a"]
        expected_winner = left_winner if left_sets > right_sets else right_winner
        if (pair_key(player1, player2) != pair_key(item["competitor_a"], item["competitor_b"])
                or not same_tournament(item.get("tournament_name", ""), tournament)
                or source.get("set_score") != expected_set_score
                or source.get("winner") != expected_winner
                or pair_key(source.get("player1"), source.get("player2")) != pair_key(item["competitor_a"], item["competitor_b"])
                or not same_tournament(item.get("tournament_name", ""), source.get("tournament_name", ""))):
            print("RESOURCE_B_KEEP_IDENTITY_OR_RESULT_MISMATCH", event_id, item["competitor_a"], item["competitor_b"])
            continue
        record = {
            "event_id": event_id,
            "match_id": item["match_id"],
            "tournament_name": item["tournament_name"],
            "player1": item["competitor_a"],
            "player2": item["competitor_b"],
            "feed_player1": player1,
            "feed_player2": player2,
            "set_score": expected_set_score,
            "raw_score": raw_score,
            "winner": expected_winner,
        }
        prior = found.get(match_id)
        if prior and (prior["event_id"] != event_id or prior["set_score"] != expected_set_score or prior["winner"] != expected_winner):
            found[match_id] = None
            print("RESOURCE_B_KEEP_CONFLICTING_RESOURCE_A_RESULTS", item["competitor_a"], item["competitor_b"])
        elif match_id not in found:
            found[match_id] = record
    return [record for record in found.values() if record is not None]


def remove_exact_rows(records):
    """Remove only rows whose canonical tournament and unordered player pair match."""
    targets = {
        (normalize_tournament(r["tournament_name"]), pair_key(r["player1"], r["player2"])): r
        for r in records
    }
    lines = MASTER_PATH.read_text(encoding="utf-8").splitlines()
    kept = []
    current_tournament = ""
    removed_keys = set()
    section_re = re.compile(r"^===\s*(.*?)\s*===$")
    for raw in lines:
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
            tournament, player1, player2 = parts
        elif len(parts) == 2 and all(parts):
            tournament, (player1, player2) = current_tournament, parts
        else:
            kept.append(raw)
            continue
        key = (normalize_tournament(tournament), pair_key(player1, player2))
        if key in targets and key not in removed_keys:
            removed_keys.add(key)
            record = targets[key]
            print("RESOURCE_B_REMOVE", record["player1"], "vs", record["player2"],
                  "| winner:", record["winner"], "| sets:", record["set_score"],
                  "| tournament:", record["tournament_name"])
            continue
        kept.append(raw)

    missing = set(targets) - removed_keys
    if missing:
        print("RESOURCE_B_KEEP_MISSING_MASTER_IDENTITIES", len(missing))
    if not removed_keys:
        return []
    MASTER_PATH.write_text("\n".join(kept).rstrip() + "\n", encoding="utf-8")
    return [targets[key] for key in removed_keys]


def main():
    dry_run = "--dry-run" in sys.argv
    if not MASTER_PATH.exists():
        raise FileNotFoundError("Matches.txt is missing; Resource B will not create an empty master list.")

    watchlist = load_resource_matches("cleanup")
    results = load_resource_a_results()
    print("RESOURCE_B_RESOURCE_A_FINAL_RESULTS", len(results))
    candidates = resolve_candidates(results, watchlist)
    print("RESOURCE_B_VERIFIED_FINAL_RESULTS", len(candidates))
    if not candidates:
        print("RESOURCE_B_ACTION KEEP_ALL_MATCHES")
        return

    if dry_run:
        for item in candidates:
            print("DRY_RUN_FINAL_RESULT", json.dumps(item, ensure_ascii=False, sort_keys=True))
        print("RESOURCE_B_ACTION DRY_RUN_NO_DELETION")
        return

    audit = load_audit()
    known = {str(item.get("event_id")) for item in audit["removed_matches"]}
    fresh = [item for item in candidates if item["event_id"] not in known]
    if not fresh:
        print("RESOURCE_B_ACTION ALREADY_PROCESSED")
        return

    removed_records = remove_exact_rows(fresh)
    if not removed_records:
        print("RESOURCE_B_ACTION KEEP_ALL_MATCHES")
        return

    timestamp = datetime.now(timezone.utc).isoformat()
    removed_event_ids = {item["event_id"] for item in removed_records}
    for item in fresh:
        if item["event_id"] in removed_event_ids and item["event_id"] not in known:
            item["removed_at_utc"] = timestamp
            audit["removed_matches"].append(item)
    AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_PATH.write_text(json.dumps(audit, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    compile_match_outputs(str(MASTER_PATH))
    # Reloading both resources validates identical coverage and the new master hash.
    load_resource_matches("alert")
    load_resource_matches("cleanup")
    print("RESOURCE_B_REMOVED_MATCHES", len(removed_records))
    print("RESOURCE_B_REMAINING_MASTER_MATCHES", len(load_resource_matches("cleanup")))
    print("RESOURCE_B_ACTION CLEANUP_COMPLETE")


if __name__ == "__main__":
    main()
