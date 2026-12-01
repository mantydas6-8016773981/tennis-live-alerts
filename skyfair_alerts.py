"""SkyFair-only Resource A: alert once when a BO3 deciding set starts."""
import json
import os
from pathlib import Path

import requests

from match_processing import compile_match_outputs, load_resource_matches
from skyfair_source import (
    fetch_live_matches,
    is_deciding_set_started,
    source_player_matches,
)

HISTORY = Path("alerted_matches.json")


def load_alert_watchlist():
    return [
        {
            "line": (item.get("tournament_name") + " | " if item.get("tournament_name") else "")
                    + item["player1"] + " | " + item["player2"],
            "tournament": item.get("tournament_name", ""),
            "p1": item["player1"],
            "p2": item["player2"],
            "key": tuple(item["identity_key"]),
            "match_id": item["match_id"],
        }
        for item in load_resource_matches("alert")
    ]


def _same_pair(row, match):
    return (
        (source_player_matches(row["p1"], match.player1)
         and source_player_matches(row["p2"], match.player2))
        or (source_player_matches(row["p1"], match.player2)
            and source_player_matches(row["p2"], match.player1))
    )


def assign_source_matches(watchlist, board):
    """Assign each SkyFair event to exactly one master row; reject ambiguity."""
    assigned, ambiguous = {}, set()
    for match in board:
        owners = [row for row in watchlist if _same_pair(row, match)]
        if len(owners) == 1:
            assigned.setdefault(owners[0]["match_id"], []).append(match)
        elif len(owners) > 1:
            ambiguous.update(row["match_id"] for row in owners)
    return assigned, ambiguous


def send_telegram_message(token, chat_id, message, session=requests):
    response = session.post(
        "https://api.telegram.org/bot" + token + "/sendMessage",
        data={"chat_id": chat_id, "text": message},
        timeout=8,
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


def _load_history():
    try:
        data = json.loads(HISTORY.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("Alert history must be a JSON list.")
        return set(str(item) for item in data)
    except FileNotFoundError:
        return set()


def _save_history(alerted):
    HISTORY.write_text(json.dumps(sorted(alerted), indent=2) + "\n", encoding="utf-8")


def _score_text(match):
    sets = getattr(match, "sets", ())
    scores = getattr(match, "set_scores", ())
    current = scores[-1] if scores else "not shown"
    return "Sets " + str(sets[0]) + "-" + str(sets[1]) + " | Current set " + current


def main():
    compile_match_outputs("Matches.txt")
    watchlist = load_alert_watchlist()
    if not watchlist:
        raise SystemExit("Resource A is empty; no alerts to check.")
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise SystemExit("Missing Telegram bot token or chat ID; no alerts sent.")

    try:
        board = fetch_live_matches()
        print("PROVIDER HEALTH: skyfair OK | live rows:", len(board))
    except Exception as exc:
        raise SystemExit("SKYFAIR LIVE BOARD FAILED; no absence/finished conclusion is valid: " + repr(exc))

    assigned, ambiguous = assign_source_matches(watchlist, board)
    matched_event_objects = {id(match) for matches in assigned.values() for match in matches}
    for match in board:
        if id(match) not in matched_event_objects:
            print(
                "UNMATCHED SKYFAIR LIVE EVENT:",
                repr(match.player1), "vs", repr(match.player2),
                "| sets:", getattr(match, "sets", ()),
                "| set_scores:", getattr(match, "set_scores", ()),
                "| format:", getattr(match, "match_format", "unknown"),
                "| event:", getattr(match, "event_key", ""),
            )
    alerted = _load_history()
    sent = checked = not_visible = ambiguous_count = 0

    for row in watchlist:
        if row["match_id"] in ambiguous:
            ambiguous_count += 1
            print("SKIP: SKYFAIR MATCH IDENTITY AMBIGUOUS:", row["line"])
            continue
        hits = assigned.get(row["match_id"], [])
        if len(hits) != 1:
            not_visible += 1
            print("NOT VISIBLE ON SKYFAIR LIVE BOARD:", row["line"], "| hits:", len(hits))
            continue

        checked += 1
        match = hits[0]
        event_key = str(getattr(match, "event_key", "") or "")
        if row["match_id"] in alerted or (event_key and event_key in alerted):
            print("SKIP ALREADY ALERTED:", row["line"])
            continue
        if not is_deciding_set_started(match, row.get("tournament", "")):
            print(
                "NO VERIFIED DECIDER:", row["line"],
                "| sets:", getattr(match, "sets", ()),
                "| set_scores:", getattr(match, "set_scores", ()),
            )
            continue

        message = (
            "🎾 DECIDING SET STARTED\n\n"
            + row["p1"] + " vs " + row["p2"]
            + "\nScore: " + _score_text(match)
            + "\nTournament: " + (row.get("tournament") or "Unspecified")
            + "\nVerified source: SkyFair"
        )
        send_telegram_message(token, chat_id, message)
        alerted.add(row["match_id"])
        if event_key:
            alerted.add(event_key)
        _save_history(alerted)
        sent += 1
        print("TELEGRAM CONFIRMED SENT:", row["line"], "| source: skyfair")

    _save_history(alerted)
    print(
        "RESOURCE A SUMMARY:",
        "watchlist =", len(watchlist),
        "| provider = skyfair",
        "| matched watched events =", checked,
        "| not visible =", not_visible,
        "| ambiguous =", ambiguous_count,
        "| alerts API-confirmed =", sent,
    )


if __name__ == "__main__":
    main()
