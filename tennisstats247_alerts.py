"""TennisStats247-only deciding-set Telegram monitor."""
import json
import os
from pathlib import Path

import requests

from match_identity import load_watchlist, same_match
from tennisstats_source import fetch_board, is_deciding_set_started

HISTORY = Path("alerted_matches.json")


def is_alert_candidate(match):
    """Require a confirmed/inferred BO3 deciding set and a stable event key."""
    return bool(str(match.event_key or "").strip()) and is_deciding_set_started(match)


def fetch_watchlist_matches(watchlist):
    """Search all linked tournament match records; live-board card scores override stale detail snapshots."""
    return fetch_board(
        wanted_pairs={row["key"] for row in watchlist},
        include_tournament_history=True,
    )


def send_telegram_message(token, chat_id, message, session=requests):
    """Send one Telegram message and require an affirmative API response."""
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
        description = str(payload.get("description") or "no error description")
        error_code = payload.get("error_code", response.status_code)
        raise RuntimeError(
            "Telegram rejected the message (HTTP "
            + str(error_code) + "): " + description
        )
    response.raise_for_status()
    return payload


def main():
    if not Path("Matches.txt").read_text(encoding="utf-8").strip():
        print("Matches.txt is empty; no alerts to check.")
        return
    watchlist = load_watchlist("Matches.txt")
    board = fetch_watchlist_matches(watchlist)
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise SystemExit("Missing Telegram bot token or chat ID; no alerts sent.")
    try:
        alerted = set(json.loads(HISTORY.read_text(encoding="utf-8")))
    except (FileNotFoundError, json.JSONDecodeError):
        alerted = set()
    checked = 0
    sent = 0
    unmatched = 0
    ambiguous = 0
    for row in watchlist:
        hits = [m for m in board if same_match(row["p1"], row["p2"], m.player1, m.player2)]
        if len(hits) != 1:
            unmatched += len(hits) == 0
            ambiguous += len(hits) > 1
            print("SKIP: no unique TennisStats247 match for", row["line"], "| candidates:", len(hits))
            continue
        match = hits[0]
        checked += 1
        if match.match_format == "BO5":
            print("BLOCKED: match is explicitly BO5:", row["line"])
            continue
        if match.match_format == "unknown":
            print("FORMAT INFERRED: accepting only if live third set is visible and score is 1-1:", row["line"])
        if not is_alert_candidate(match) or match.event_key in alerted:
            print("NO ALERT:", row["line"], "| status:", match.status, "| sets:", match.sets, "| set scores:", match.set_scores)
            continue
        message = (
            "🎾 DECIDING SET STARTED\n\n"
            + match.player1 + " vs " + match.player2
            + "\nScore: " + " | ".join(match.set_scores)
            + "\nTournament: " + match.tournament_name
            + "\nSource: TennisStats247"
        )
        send_telegram_message(token, chat_id, message)
        alerted.add(match.event_key)
        sent += 1
        print("TELEGRAM CONFIRMED SENT:", row["line"], "|", match.event_key)
    HISTORY.write_text(json.dumps(sorted(alerted), indent=2) + "\n", encoding="utf-8")
    if unmatched or ambiguous:
        warning = (
            "Incomplete TennisStats247 coverage: "
            + str(checked) + " of " + str(len(watchlist))
            + " watched pairs uniquely matched; "
            + str(unmatched) + " not found; "
            + str(ambiguous) + " ambiguous."
        )
        print("::warning::" + warning)
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as summary:
                summary.write("## Watchlist coverage warning\n\n" + warning + "\n")
    print("SOURCE: TennisStats247")
    print(
        "WATCHLIST:", len(watchlist),
        "| BOARD MATCHES:", len(board),
        "| UNIQUE MATCHES CHECKED:", checked,
        "| NOT FOUND:", unmatched,
        "| AMBIGUOUS:", ambiguous,
        "| ALERTS CONFIRMED SENT:", sent,
    )


if __name__ == "__main__":
    main()
