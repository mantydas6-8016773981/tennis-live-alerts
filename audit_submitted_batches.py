"""Validate and report user-submitted match batches independently of provider feeds."""
from __future__ import annotations
import argparse, json, os
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path
LEDGER_PATH = Path("audits/submitted_batches.json")
ALLOWED_RESULT_STATUSES = {"verified_completed", "verified_completed_retired", "result_unverified"}
def audit_batch(batch: dict, as_of: date) -> dict:
    if not isinstance(batch, dict) or not batch.get("batch_id"): raise ValueError("Submitted batch must have a non-empty batch_id.")
    entries = batch.get("entries")
    if not isinstance(entries, list) or not entries: raise ValueError("Submitted batch entries must be a non-empty list.")
    expected_total = batch.get("expected_total")
    if not isinstance(expected_total, int) or expected_total != len(entries): raise ValueError("Submitted batch expected_total does not match its entries.")
    ids, identities = [], []
    future = today_unknown = past = verified = 0
    for entry in entries:
        if not isinstance(entry, dict): raise ValueError("Every submitted match must be an object.")
        entry_id = entry.get("id")
        if not isinstance(entry_id, int) or entry_id < 1: raise ValueError("Every match must have a positive integer ID.")
        ids.append(entry_id)
        player_a = " ".join(str(entry.get("player_a", "")).split()).casefold()
        player_b = " ".join(str(entry.get("player_b", "")).split()).casefold()
        if not player_a or not player_b or player_a == player_b: raise ValueError(f"Invalid player identity in entry {entry_id}.")
        identities.append(tuple(sorted((player_a, player_b))))
        try: scheduled = date.fromisoformat(entry["scheduled_date"])
        except (KeyError, TypeError, ValueError) as exc: raise ValueError(f"Invalid scheduled_date in entry {entry_id}.") from exc
        status = entry.get("result_status")
        if status not in ALLOWED_RESULT_STATUSES: raise ValueError(f"Invalid result_status in entry {entry_id}: {status!r}.")
        if scheduled > as_of: future += 1
        elif scheduled == as_of: today_unknown += 1
        else: past += 1
        if status.startswith("verified_completed"): verified += 1
    if len(ids) != len(set(ids)): raise ValueError("Duplicate submitted match IDs.")
    if len(identities) != len(set(identities)): raise ValueError("Duplicate player pair in submitted batch.")
    return {"batch_id": batch["batch_id"], "as_of_date": as_of.isoformat(), "date_basis": "Asia/Kolkata", "total": len(entries), "future_dates": future, "today_time_unknown": today_unknown, "past_dates": past, "verified_completed": verified, "unresolved_results": len(entries) - verified}
def render_report(report: dict) -> str:
    return "\n".join([f"## USER-SUBMITTED BATCH: {report['batch_id']}", f"- Total submitted: **{report['total']}**", f"- Scheduled on future dates: **{report['future_dates']}**", f"- Scheduled today; time unavailable: **{report['today_time_unknown']}**", f"- Scheduled dates passed: **{report['past_dates']}**", f"- Verified completed results: **{report['verified_completed']}**", f"- Result checks unresolved: **{report['unresolved_results']}**", f"- Count evaluated as of Asia/Kolkata date: {report['as_of_date']}", "- Source: audits/submitted_batches.json only; provider feed and retained watchlist are excluded."])
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", help="Date YYYY-MM-DD; defaults to current Asia/Kolkata date.")
    parser.add_argument("--ledger", default=str(LEDGER_PATH))
    args = parser.parse_args()
    as_of = date.fromisoformat(args.as_of) if args.as_of else datetime.now(ZoneInfo('Asia/Kolkata')).date()
    batch = json.loads(Path(args.ledger).read_text(encoding="utf-8"))
    report = audit_batch(batch, as_of)
    print(json.dumps(report, indent=2, sort_keys=True))
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle: handle.write(render_report(report) + "\n")
    return 0
if __name__ == "__main__": raise SystemExit(main())
