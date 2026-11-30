"""Live Tennis API Resource A: deciding-set Telegram alerts."""
import json
import os
from pathlib import Path

import requests

from match_processing import compile_match_outputs, load_resource_matches
from skyfair_source import fetch_live_matches, is_deciding_set_started, source_player_matches

HISTORY = Path("alerted_matches.json")


def load_alert_watchlist():
    return [
        {
            "line": (item.get("tournament_name") + " | " if item.get("tournament_name") else "") + item["player1"] + " | " + item["player2"],
            "tournament": item.get("tournament_name", ""),
            "p1": item["player1"],
            "p2": item["player2"],
            "key": tuple(item["identity_key"]),
            "match_id": item["match_id"],
        }
        for item in load_resource_matches("alert")
    ]


def watchlist_row_matches(row, match):
    return (
        (source_player_matches(row["p1"], match.player1) and source_player_matches(row["p2"], match.player2))
        or (source_player_matches(row["p1"], match.player2) and source_player_matches(row["p2"], match.player1))
    )


def is_alert_candidate(match, tournament=""):
    return (
        match.match_format == "BO3"
        and bool(str(match.event_key or "").strip())
        and is_deciding_set_started(match, tournament)
    )


def fetch_watchlist_matches(watchlist):
    # One API request returns the current live tennis board; filter locally.
    return fetch_live_matches()


def send_telegram_message(token, chat_id, message, session=requests):
    response = session.post(
        "https://api.telegram.org/bot" + token + "/sendMessage",
        data={"chat_id": chat_id, "text": message},
        timeout=20,
    )
    try:
        payload = response.json()
    except ValueError:
        response.raise_for_status()
        raise RuntimeError("Telegram returned a non-JSON response; delivery is unconfirmed.")
    if not payload.get("ok"):
        raise RuntimeError(
            "Telegram rejected the message (HTTP "
            + str(payload.get("error_code", response.status_code))
            + "): " + str(payload.get("description") or "no error description")
        )
    response.raise_for_status()
    return payload


def main():
    compile_match_outputs("Matches.txt")
    watchlist = load_alert_watchlist()
    if not watchlist:
        raise SystemExit("Resource A is empty; no alerts to check.")
    board = fetch_watchlist_matches(watchlist)
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise SystemExit("Missing Telegram bot token or chat ID; no alerts sent.")
    try:
        alerted = set(json.loads(HISTORY.read_text(encoding="utf-8")))
    except (FileNotFoundError, json.JSONDecodeError):
        alerted = set()
    sent = checked = not_on_board = ambiguous = 0
    for row in watchlist:
        hits = [match for match in board if watchlist_row_matches(row, match)]
        if len(hits) != 1:
            if not hits:
                not_on_board += 1
                print("NOT ON SKYFAIR LIVE BOARD:", row["line"])
            else:
                ambiguous += 1
                print("SKIP: ambiguous SkyFair match:", row["line"], "| candidates:", len(hits))
            continue
        match = hits[0]
        checked += 1
        alert_id = row["match_id"]
        if not is_alert_candidate(match, row.get("tournament", "")) or alert_id in alerted or match.event_key in alerted:
            print("NO ALERT:", row["line"], "| format:", match.match_format, "| sets:", match.sets, "| set scores:", match.set_scores)
            continue
        message = (
            "🎾 DECIDING SET STARTED\n\n"
            + match.player1 + " vs " + match.player2
            + "\nScore: Sets " + str(match.sets[0]) + "-" + str(match.sets[1])
            + (" | Current set " + match.set_scores[1] if len(match.set_scores) > 1 else "")
            + "\nTournament: " + row.get("tournament", "Unknown")
            + "\nSource: SkyFair (Resource A)"
        )
        send_telegram_message(token, chat_id, message)
        alerted.add(alert_id)
        sent += 1
        print("TELEGRAM CONFIRMED SENT:", row["line"], "|", match.event_key)
    HISTORY.write_text(json.dumps(sorted(alerted), indent=2) + "\n", encoding="utf-8")
    print("RESOURCE A PROVIDER: SKYFAIR")
    print(
        "WATCHLIST:", len(watchlist),
        "| LIVE BOARD MATCHES:", len(board),
        "| UNIQUE MATCHES CHECKED:", checked,
        "| NOT ON LIVE BOARD:", not_on_board,
        "| AMBIGUOUS:", ambiguous,
        "| ALERTS CONFIRMED SENT:", sent,
    )


if __name__ == "__main__":
    main()
