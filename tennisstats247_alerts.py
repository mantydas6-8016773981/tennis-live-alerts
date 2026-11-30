"""Deciding-set Telegram monitor consuming Resource A's compiled match input."""
import json
import os
from pathlib import Path

import requests

from match_identity import same_match, same_tournament
from match_processing import compile_match_outputs, load_resource_matches
from tennisstats_source import fetch_board, is_deciding_set_started

HISTORY = Path("alerted_matches.json")


def load_alert_watchlist():
    """Adapt Resource A's alert-specific schema to the monitor's internal model."""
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
    """Match both complete player identities and, when supplied, tournament identity."""
    return same_match(row["p1"], row["p2"], match.player1, match.player2) and (
        not row.get("tournament")
        or same_tournament(row["tournament"], getattr(match, "tournament_name", ""))
    )


def is_alert_candidate(match):
    """Require an explicitly verified BO3 deciding set and a stable event key.

    Unknown match formats fail closed: a visible third set alone cannot distinguish
    a BO3 decider from an earlier set in a BO5 match.
    """
    return (
        match.match_format == "BO3"
        and bool(str(match.event_key or "").strip())
        and is_deciding_set_started(match)
    )


def fetch_watchlist_matches(watchlist):
    """Search all linked tournament match records; live-board scores override stale snapshots."""
    # Search linked tournament records as well as live cards. This finds
    # watched matches that are scheduled or active but not currently rendered
    # as a live-board card. Live-card scores remain authoritative in fetch_board.
    return fetch_board(
        wanted_pairs={row["key"] for row in watchlist},
        include_tournament_history=False,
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
    compile_match_outputs("Matches.txt")
    watchlist = load_alert_watchlist()
    if not watchlist:
        print("Resource A is empty; no alerts to check.")
        return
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
    not_on_board = 0
    ambiguous = 0
    for row in watchlist:
        hits = [m for m in board if watchlist_row_matches(row, m)]
        if len(hits) != 1:
            if not hits:
                not_on_board += 1
                print("NOT ON CURRENT LIVE BOARD:", row["line"])
            else:
                ambiguous += 1
                print("SKIP: ambiguous tournament/player match for", row["line"], "| candidates:", len(hits))
            continue
        match = hits[0]
        checked += 1
        if match.match_format == "BO5":
            print("BLOCKED: match is explicitly BO5:", row["line"])
            continue
        if match.match_format != "BO3":
            print("BLOCKED: match format is not explicitly verified BO3:", row["line"], "| format:", match.match_format)
            continue
        alert_id = row["match_id"]
        # Accept legacy event keys during migration, then persist the canonical master ID.
        if not is_alert_candidate(match) or alert_id in alerted or match.event_key in alerted:
            print("NO ALERT:", row["line"], "| format:", match.match_format, "| status:", match.status, "| sets:", match.sets, "| set scores:", match.set_scores)
            continue
        message = (
            "🎾 DECIDING SET STARTED\n\n"
            + match.player1 + " vs " + match.player2
            + "\nScore: " + " | ".join(match.set_scores)
            + "\nTournament: " + match.tournament_name
            + "\nSource: TennisStats247 (Resource A)"
        )
        send_telegram_message(token, chat_id, message)
        alerted.add(alert_id)
        sent += 1
        print("TELEGRAM CONFIRMED SENT:", row["line"], "|", match.event_key)
    HISTORY.write_text(json.dumps(sorted(alerted), indent=2) + "\n", encoding="utf-8")
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if ambiguous:
        warning = (
            "Ambiguous source matches: " + str(ambiguous)
            + " watchlist entries matched more than one live event; those entries were skipped."
        )
        print("::warning::" + warning)
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as summary:
                summary.write("## Ambiguous live-board matches\n\n" + warning + "\n")
    if not_on_board and summary_path:
        with open(summary_path, "a", encoding="utf-8") as summary:
            summary.write(
                "## Not currently on the live board\n\n"
                + str(not_on_board)
                + " watched matches are not listed as live right now. They remain on the watchlist and will be checked on later runs.\n"
            )
    print("RESOURCE: A (DECIDING-SET ALERTS)")
    print(
        "WATCHLIST:", len(watchlist),
        "| BOARD MATCHES:", len(board),
        "| UNIQUE MATCHES CHECKED:", checked,
        "| NOT ON LIVE BOARD:", not_on_board,
        "| AMBIGUOUS:", ambiguous,
        "| ALERTS CONFIRMED SENT:", sent,
    )


if __name__ == "__main__":
    main()
