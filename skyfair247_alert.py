"""Skyfair247 live tennis deciding-set Telegram monitor."""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path
from datetime import datetime, timezone

from match_processing import load_resource_matches
from match_identity import normalize_name, pair_key, same_tournament

FEED_URL = "https://sky.api247.live/api8/getskyfairallevents/2"
STATE_PATH = Path("resource_a/alerted_events.json")
FINAL_RESULTS_PATH = Path("resource_a/final_results.json")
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


def _truthy(value):
    return value is True or str(value or "").strip().lower() in {"1", "true", "yes", "live", "in_play", "in-play"}


def live_signal_details(row):
    """Classify live rows using provider status, active score, and in-play markets.

    A plain OPEN market or pre-match odds are not sufficient. Terminal set
    scores are not live. This classification is telemetry only; final-result
    processing remains independent so completed rows are still caught.
    """
    if not isinstance(row, dict):
        return {"explicit_status": False, "active_score": False,
                "inplay_market_with_elapsed": False, "live": False}
    explicit_status = any(_truthy(row.get(key)) for key in (
        "isInPlay", "inPlay", "isLive", "live", "status", "eventStatus"
    ))
    parsed = parse_score(row.get("score"))
    active_score = bool(parsed and (parsed[0], parsed[3]) not in
                        {(2, 0), (0, 2), (2, 1), (1, 2)})
    inplay_market = any(_truthy(row.get(key)) for key in (
        "hasInPlayBookMakerMarkets", "hasInPlayFancyBetMarkets"
    ))
    try:
        elapsed = float(row.get("timeElapsed") or 0)
    except (TypeError, ValueError):
        elapsed = 0
    inplay_market_with_elapsed = inplay_market and elapsed > 0
    return {
        "explicit_status": explicit_status,
        "active_score": active_score,
        "inplay_market_with_elapsed": inplay_market_with_elapsed,
        "live": explicit_status or active_score or inplay_market_with_elapsed,
    }


def is_live(row):
    """Accept a full feed row or a legacy scalar status value."""
    if isinstance(row, dict):
        return live_signal_details(row)["live"]
    return _truthy(row)


def load_state():
    if not STATE_PATH.exists():
        return {"schema_version": 1, "sent_event_ids": [], "final_alerted_event_ids": []}
    data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    if (data.get("schema_version") != 1
            or not isinstance(data.get("sent_event_ids", []), list)
            or not isinstance(data.get("final_alerted_event_ids", []), list)):
        raise RuntimeError("Alert state file is invalid; refusing to risk duplicate notifications.")
    data.setdefault("sent_event_ids", [])
    data.setdefault("final_alerted_event_ids", [])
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


def load_final_results():
    if not FINAL_RESULTS_PATH.exists():
        return {"schema_version": 1, "provider": "skyfair247", "results": []}
    data = json.loads(FINAL_RESULTS_PATH.read_text(encoding="utf-8"))
    if (data.get("schema_version") != 1 or data.get("provider") != "skyfair247"
            or not isinstance(data.get("results"), list)):
        raise RuntimeError("Resource A final-results file is invalid; refusing to overwrite it.")
    return data


def scan_once(dry_run=False):
    watchlist = load_resource_matches("alert")
    state = load_state()
    final_alerted = set(str(x) for x in state.get("final_alerted_event_ids", []))
    final_doc = load_final_results()
    final_by_event = {str(item.get("event_id")): item for item in final_doc["results"]}
    scan_started = datetime.now(timezone.utc).isoformat()
    print("SCAN_STARTED_UTC", scan_started)
    rows = fetch_live_rows()
    print("FEED_ROWS_RECEIVED_UTC", datetime.now(timezone.utc).isoformat())
    tennis_feed_rows = 0
    live_tennis_rows = 0
    live_rows_with_parseable_score = 0
    live_signal_counts = {"explicit_status": 0, "active_score": 0,
                          "inplay_market_with_elapsed": 0}
    watchlist_live_match_ids = set()
    watchlist_feed_match_ids = set()
    new_final_results = []

    for row in rows:
        if not isinstance(row, dict) or str(row.get("sportId")) != "2":
            continue
        tennis_feed_rows += 1
        matched = find_watchlist_match(row, watchlist)
        if matched:
            watchlist_feed_match_ids.add(matched["match_id"])
        signals = live_signal_details(row)
        row_is_live = signals["live"]
        for signal_name in live_signal_counts:
            if signals[signal_name]:
                live_signal_counts[signal_name] += 1
        if row_is_live:
            live_tennis_rows += 1
            if matched:
                watchlist_live_match_ids.add(matched["match_id"])
        parsed = parse_score(row.get("score"))
        if not parsed:
            continue
        if row_is_live:
            live_rows_with_parseable_score += 1

        left_sets, left_games, right_games, right_sets = parsed
        event_id = str(row.get("eventId") or "").strip()
        tournament = str(row.get("CompetionName") or "").strip()

        # Terminal BO3 scores are processed even if the provider has already
        # changed isInPlay to false. This is required for final-result handoff.
        if (left_sets, right_sets) in {(2, 0), (0, 2), (2, 1), (1, 2)}:
            if not event_id or not matched or not tournament:
                print("RESOURCE_A_KEEP_UNVERIFIED_FINAL_ROW", event_id or "NO_EVENT_ID",
                      row.get("runnerName1"), row.get("runnerName2"), tournament, row.get("score"))
                continue
            feed_player1 = str(row.get("runnerName1") or "").strip()
            feed_player2 = str(row.get("runnerName2") or "").strip()
            if normalize_name(feed_player1) == normalize_name(matched["player1"]):
                left_winner, right_winner = matched["player1"], matched["player2"]
            else:
                left_winner, right_winner = matched["player2"], matched["player1"]
            winner = left_winner if left_sets > right_sets else right_winner
            record = {
                "event_id": event_id,
                "match_id": matched["match_id"],
                "tournament_name": matched["tournament_name"],
                "feed_tournament": tournament,
                "player1": matched["player1"],
                "player2": matched["player2"],
                "feed_player1": feed_player1,
                "feed_player2": feed_player2,
                "set_score": f"{left_sets}-{right_sets}",
                "raw_score": str(row.get("score") or "").strip(),
                "winner": str(winner or "").strip(),
                "observed_at_utc": datetime.now(timezone.utc).isoformat(),
            }
            prior = final_by_event.get(event_id)
            if prior:
                if any(prior.get(key) != record.get(key) for key in
                       ("match_id", "set_score", "winner", "feed_player1", "feed_player2")):
                    print("RESOURCE_A_KEEP_CONFLICTING_FINAL_RESULT", event_id)
                continue
            final_doc["results"].append(record)
            final_by_event[event_id] = record
            new_final_results.append(record)
            print("RESOURCE_A_FINAL_RESULT", json.dumps(record, ensure_ascii=False, sort_keys=True))
            continue

    if new_final_results and not dry_run:
        FINAL_RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        FINAL_RESULTS_PATH.write_text(json.dumps(final_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Send pending final-winner alerts, including results saved by a previous
    # run whose Telegram delivery failed. A result is marked sent only after
    # Telegram confirms acceptance.
    pending = [
        item for item in final_doc["results"]
        if str(item.get("event_id") or "").strip()
        and str(item.get("event_id")) not in final_alerted
    ]
    print("WATCHLIST_MATCHES", len(watchlist))
    print("WATCHLIST_FEED_MATCHES", len(watchlist_feed_match_ids))
    print("WATCHLIST_FEED_UNMATCHED", len(watchlist) - len(watchlist_feed_match_ids))
    print("TENNIS_FEED_ROWS", tennis_feed_rows)
    print("LIVE_TENNIS_ROWS", live_tennis_rows)
    print("LIVE_TENNIS_ROWS_WITH_PARSEABLE_SCORE", live_rows_with_parseable_score)
    print("LIVE_SIGNAL_EXPLICIT_STATUS", live_signal_counts["explicit_status"])
    print("LIVE_SIGNAL_ACTIVE_SCORE", live_signal_counts["active_score"])
    print("LIVE_SIGNAL_INPLAY_MARKET_WITH_ELAPSED", live_signal_counts["inplay_market_with_elapsed"])
    print("WATCHLIST_LIVE_MATCHES", len(watchlist_live_match_ids))
    print("RESOURCE_A_FINAL_RESULTS_ADDED", len(new_final_results) if not dry_run else 0)
    print("RESOURCE_A_PENDING_WINNER_ALERTS", len(pending))

    for item in pending:
        message = (
            "🎾 FINAL MATCH RESULT\n"
            f"{item['player1']} vs {item['player2']}\n"
            f"Final sets: {item['set_score']}\n"
            f"Winner: {item['winner']}\n"
            f"Tournament: {item['tournament_name']}\n"
        )
        event_id = str(item["event_id"])
        if dry_run:
            print("DRY_RUN_FINAL_WINNER_ALERT", message.replace("\n", " | "))
        else:
            telegram_send(message)
            final_alerted.add(event_id)
            state["final_alerted_event_ids"] = sorted(final_alerted)
            STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            STATE_PATH.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
            print("TELEGRAM_SENT_FINAL_WINNER", event_id)

    return len(pending)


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
