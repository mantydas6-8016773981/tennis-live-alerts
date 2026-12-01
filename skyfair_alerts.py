"""SkyFair Resource A: deciding-set Telegram alerts."""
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


def alert_skip_reason(match, tournament, alert_id, alerted):
    """Explain why a live match did not produce a new Telegram message."""
    if not is_alert_candidate(match, tournament):
        return "not_deciding_set"
    if alert_id in alerted or match.event_key in alerted:
        return "already_alerted"
    return ""


def assign_board_matches(watchlist, board):
    """Assign each source event to one master row only; skip cross-row ambiguity."""
    assigned = {}
    ambiguous = set()
    for match in board:
        owners = [row for row in watchlist if watchlist_row_matches(row, match)]
        if len(owners) == 1:
            assigned.setdefault(owners[0]["match_id"], []).append(match)
        elif len(owners) > 1:
            ambiguous.update(row["match_id"] for row in owners)
    return assigned, ambiguous


def fetch_watchlist_matches(watchlist):
    # One public page request returns the live tennis board; filter locally.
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
    assigned, ambiguous_rows = assign_board_matches(watchlist, board)
    sent = checked = not_on_board = ambiguous = 0
    for row in watchlist:
        if row["match_id"] in ambiguous_rows:
            ambiguous += 1
            print("SKIP: SkyFair pair matches multiple master rows:", row["line"])
            continue
        hits = assigned.get(row["match_id"], [])
        if len(hits) != 1:
            if not hits:
                not_on_board += 1
                print("NOT CURRENTLY VISIBLE ON SKYFAIR LIVE BOARD (may be upcoming or finished):", row["line"])
            else:
                ambiguous += 1
                print("SKIP: ambiguous SkyFair match:", row["line"], "| candidates:", len(hits))
            continue
        match = hits[0]
        checked += 1
        alert_id = row["match_id"]
        skip_reason = alert_skip_reason(match, row.get("tournament", ""), alert_id, alerted)
        if skip_reason == "already_alerted":
            print("SKIP ALREADY ALERTED (duplicate prevented):", row["line"], "| event:", match.event_key)
            continue
        if skip_reason == "not_deciding_set":
            print("NO ALERT - NOT A VERIFIED DECIDING SET:", row["line"], "| format:", match.match_format, "| sets:", match.sets, "| set scores:", match.set_scores)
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
    scored_rows = sum(
        1 for match in board
        if match.match_format == "BO3" and len(match.set_scores) == 2
    )
    print(
        "SKYFAIR LIVE FEED SNAPSHOT:",
        "live rows =", len(board),
        "| rows with visible scores =", scored_rows,
        "| watched matches currently matched =", checked,
        "| watched matches not currently visible =", not_on_board,
        "| ambiguous watched matches =", ambiguous,
        "| confirmed Telegram alerts =", sent,
    )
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
