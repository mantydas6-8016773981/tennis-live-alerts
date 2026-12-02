"""Resource A: one Telegram alert when a watched Skyfair247 match enters set three."""
from __future__ import annotations
import json, os, sys, time, urllib.request
from pathlib import Path
from match_identity import pair_key, same_tournament
from match_processing import load_resource_matches
from skyfair247_source import fetch_board, is_deciding_set_started

STATE_PATH = Path("resource_a/alerted_events.json")

def load_state():
    if not STATE_PATH.exists():
        return {"schema_version": 2, "sent_event_ids": [], "final_alerted_event_ids": [], "deciding_set_alerted_event_ids": []}
    data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if data.get("schema_version") not in (1, 2):
        raise RuntimeError("Resource A alert state is invalid; refusing duplicate-risk notifications.")
    for key in ("sent_event_ids", "final_alerted_event_ids", "deciding_set_alerted_event_ids"):
        if not isinstance(data.get(key, []), list):
            raise RuntimeError(f"Invalid alert state field: {key}")
        data.setdefault(key, [])
    data["schema_version"] = 2
    return data

def telegram_send(message):
    token, chat_id = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(), os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID GitHub secret.")
    body = json.dumps({"chat_id": chat_id, "text": message, "disable_web_page_preview": True}).encode()
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.load(response)
    if not result.get("ok"):
        raise RuntimeError("Telegram rejected the alert.")
    return True

def find_watchlist_match(source, watchlist):
    pair = pair_key(source.player1, source.player2)
    candidates = [item for item in watchlist
                  if pair_key(item["player1"], item["player2"]) == pair
                  and same_tournament(item.get("tournament_name", ""), source.tournament_name)]
    return candidates[0] if len(candidates) == 1 else None

def scan_once(dry_run=False):
    watchlist, board, state = load_resource_matches("alert"), fetch_board(), load_state()
    alerted = set(str(value) for value in state["deciding_set_alerted_event_ids"])
    eligible, matched_ids = [], set()
    for source in board:
        matched = find_watchlist_match(source, watchlist)
        if not matched:
            continue
        matched_ids.add(matched["match_id"])
        if is_deciding_set_started(source) and source.event_key not in alerted:
            eligible.append((source, matched))
    print("RESOURCE_A_WATCHLIST_MATCHES", len(watchlist))
    print("RESOURCE_A_SNAPSHOT_MATCHES", len(board))
    print("RESOURCE_A_WATCHLIST_MATCHED", len(matched_ids))
    print("RESOURCE_A_DECIDING_SET_ALERTS_PENDING", len(eligible))
    for source, matched in eligible:
        sets_text = f"{source.sets[0]}-{source.sets[1]}" if source.sets else "not supplied"
        score_text = ", ".join(source.set_scores) if source.set_scores else "not supplied"
        message = ("🎾 DECIDING SET STARTED\n"
                   f"{matched['player1']} vs {matched['player2']}\n"
                   f"Sets: {sets_text}\nSet scores: {score_text}\n"
                   f"Tournament: {matched['tournament_name']}")
        if os.environ.get("GITHUB_REF_NAME") == "controlled-e2e-test":
            message = "🧪 CONTROLLED TEST — not a live match alert\\n" + message
        if dry_run:
            print("DRY_RUN_DECIDING_SET_ALERT", message.replace("\n", " | "))
            continue
        telegram_send(message)
        alerted.add(source.event_key)
        state["deciding_set_alerted_event_ids"] = sorted(alerted)
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        print("TELEGRAM_SENT_DECIDING_SET", source.event_key)
    return len(eligible)

def main():
    dry_run = "--dry-run" in sys.argv
    once = "--once" in sys.argv or dry_run
    minutes = 0 if once else int(os.environ.get("POLL_MINUTES", "4"))
    interval = max(10, int(os.environ.get("POLL_INTERVAL_SECONDS", "30")))
    deadline = time.monotonic() + minutes * 60
    total = 0
    while True:
        total += scan_once(dry_run=dry_run)
        if time.monotonic() >= deadline:
            break
        time.sleep(interval)
    print("RESOURCE_A_MONITOR_COMPLETE", total)

if __name__ == "__main__":
    main()
