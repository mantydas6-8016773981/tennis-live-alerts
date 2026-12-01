"""Skyfair247 live tennis deciding-set Telegram monitor."""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

from match_processing import load_resource_matches
from match_identity import pair_key, same_tournament

FEED_URL = "https://sky.api247.live/api8/getskyfairallevents/2"
STATE_PATH = Path("resource_a/alerted_events.json")
SCORE_RE = re.compile(r"^\s*\((\d+)\)\s*(\d+)\s*-\s*(\d+)\s*\((\d+)\)\s*$")


def fetch_live_rows():
    request = urllib.request.Request(
        FEED_URL,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "Origin": "https://www.faire247.live",
            "Referer": "https://www.faire247.live/d/dash/inplay",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or not isinstance(payload.get("2"), list):
        raise RuntimeError("Skyfair247 tennis feed schema changed; refusing to alert.")
    return payload["2"]


def parse_score(value):
    match = SCORE_RE.fullmatch(str(value or ""))
    if not match:
        return None
    left_sets, left_games, right_games, right_sets = map(int, match.groups())
    return left_sets, left_games, right_games, right_sets


def is_live(value):
    return value is True or str(value).strip().lower() in {"1", "true", "yes"}


def load_state():
    if not STATE_PATH.exists():
        return {"schema_version": 1, "sent_event_ids": []}
    data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or not isinstance(data.get("sent_event_ids"), list):
        raise RuntimeError("Alert state file is invalid; refusing to risk duplicate notifications.")
    return data


def telegram_send(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID GitHub secret.")
    body = json.dumps({"chat_id": chat_id, "text": message, "disable_web_page_preview": True}).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        result = json.load(response)
    if not result.get("ok"):
        raise RuntimeError("Telegram rejected the alert.")
    return True


def find_watchlist_match(row, watchlist):
    source_pair = pair_key(row.get("runnerName1"), row.get("runnerName2"))
    if not source_pair:
        return None

    candidates = [
        item for item in watchlist
        if pair_key(item["player1"], item["player2"]) == source_pair
    ]
    source_tournament = str(row.get("CompetionName") or "").strip()
    if source_tournament:
        candidates = [
            item for item in candidates
            if same_tournament(item.get("tournament_name", ""), source_tournament)
        ]

    # Fail closed: only alert when the player pair and, when supplied by the
    # feed, the tournament identify exactly one watchlist entry.
    return candidates[0] if len(candidates) == 1 else None


def scan_once(dry_run=False):
    watchlist = load_resource_matches("alert")
    state = load_state()
    sent = set(str(x) for x in state["sent_event_ids"])
    rows = fetch_live_rows()
    seen_live = 0
    eligible = []
    for row in rows:
        if not isinstance(row, dict) or str(row.get("sportId")) != "2" or not is_live(row.get("isInPlay")):
            continue
        seen_live += 1
        parsed = parse_score(row.get("score"))
        if not parsed:
            continue
        left_sets, left_games, right_games, right_sets = parsed
        if (left_sets, right_sets) != (1, 1):
            continue
        event_id = str(row.get("eventId") or "").strip()
        if not event_id or event_id in sent:
            continue
        matched = find_watchlist_match(row, watchlist)
        if not matched:
            continue
        eligible.append((event_id, row, matched, left_games, right_games))

    print("WATCHLIST_MATCHES", len(watchlist))
    print("LIVE_TENNIS_ROWS", seen_live)
    print("DECIDING_SET_WATCHLIST_MATCHES", len(eligible))
    for event_id, row, matched, left_games, right_games in eligible:
        message = (
            "🎾 DECIDING SET STARTED\n"
            f"{row.get('runnerName1')} vs {row.get('runnerName2')}\n"
            f"Tournament: {row.get('CompetionName') or matched.get('tournament_name')}\n"
            f"Score: 1 set each | {left_games}-{right_games} games\n"
            f"Skyfair247 event: {event_id}"
        )
        if dry_run:
            print("DRY_RUN_ALERT", message.replace("\n", " | "))
        else:
            telegram_send(message)
            sent.add(event_id)
            state["sent_event_ids"] = sorted(sent)
            STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            STATE_PATH.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
            print("TELEGRAM_SENT_EVENT", event_id)
    return len(eligible)


def main():
    dry_run = "--dry-run" in sys.argv
    minutes = 0 if "--once" in sys.argv or dry_run else int(os.environ.get("POLL_MINUTES", "4"))
    interval = int(os.environ.get("POLL_INTERVAL_SECONDS", "30"))
    deadline = time.monotonic() + minutes * 60
    total = 0
    while True:
        total += scan_once(dry_run=dry_run)
        if time.monotonic() >= deadline:
            break
        time.sleep(max(10, interval))
    print("MONITOR_COMPLETE_ALERTS_SENT", total)


if __name__ == "__main__":
    main()
