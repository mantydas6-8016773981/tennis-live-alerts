"""Multi-source Resource A: merge live tennis scores and alert once on BO3 deciders."""
import json
import os
from pathlib import Path

import requests

from match_identity import pair_key
from match_processing import compile_match_outputs, load_resource_matches
from skyfair_source import fetch_live_matches, is_deciding_set_started as skyfair_decider
from skyfair_source import source_player_matches
from tennisstats_source import fetch_live_board
from tennisstats_source import is_deciding_set_started as tennisstats_decider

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


def _same_pair(row, match, source):
    if source == "skyfair":
        return (
            (source_player_matches(row["p1"], match.player1)
             and source_player_matches(row["p2"], match.player2))
            or (source_player_matches(row["p1"], match.player2)
                and source_player_matches(row["p2"], match.player1))
        )
    return pair_key(row["p1"], row["p2"]) == pair_key(match.player1, match.player2)


def assign_source_matches(watchlist, board, source):
    """Assign each provider event to exactly one master row; reject ambiguity."""
    assigned, ambiguous = {}, set()
    for match in board:
        owners = [row for row in watchlist if _same_pair(row, match, source)]
        if len(owners) == 1:
            assigned.setdefault(owners[0]["match_id"], []).append(match)
        elif len(owners) > 1:
            ambiguous.update(row["match_id"] for row in owners)
    return assigned, ambiguous


def is_source_candidate(source, match, tournament=""):
    if source == "skyfair":
        return skyfair_decider(match, tournament)
    if source == "tennisstats247":
        return tennisstats_decider(match)
    return False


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

    wanted_pairs = {tuple(row["key"]) for row in watchlist}
    boards, healthy, failures = {}, [], {}
    # Providers are independent: one provider outage must not suppress the other.
    for source, fetcher, args in (
        ("skyfair", fetch_live_matches, {}),
        ("tennisstats247", fetch_live_board, {"wanted_pairs": wanted_pairs}),
    ):
        try:
            boards[source] = fetcher(**args)
            healthy.append(source)
            print("PROVIDER HEALTH:", source, "OK | live rows:", len(boards[source]))
        except Exception as exc:
            failures[source] = str(exc)
            print("PROVIDER HEALTH:", source, "FAILED |", repr(exc))

    if not healthy:
        raise SystemExit("ALL LIVE SCORE PROVIDERS FAILED; no absence/finished conclusion is valid.")

    assigned = {}
    ambiguous_by_source = {}
    for source in healthy:
        source_assigned, source_ambiguous = assign_source_matches(watchlist, boards[source], source)
        assigned[source] = source_assigned
        ambiguous_by_source[source] = source_ambiguous

    alerted = _load_history()
    sent = checked = not_visible = ambiguous_count = 0
    for row in watchlist:
        match_hits = []
        row_ambiguous = False
        for source in healthy:
            if row["match_id"] in ambiguous_by_source[source]:
                row_ambiguous = True
                print("SOURCE MATCH AMBIGUOUS; OTHER PROVIDERS WILL STILL BE USED:", source, "|", row["line"])
                continue
            hits = assigned[source].get(row["match_id"], [])
            if len(hits) > 1:
                row_ambiguous = True
                print("SOURCE HAS MULTIPLE MATCH HITS; OTHER PROVIDERS WILL STILL BE USED:", source, "|", row["line"])
            elif len(hits) == 1:
                match_hits.append((source, hits[0]))
        if not match_hits:
            if row_ambiguous:
                ambiguous_count += 1
                print("SKIP: NO PROVIDER COULD UNIQUELY IDENTIFY THIS MATCH:", row["line"])
            else:
                not_visible += 1
                print("NOT VISIBLE ON ANY HEALTHY LIVE BOARD:", row["line"])
            continue
        checked += 1
        candidates = [
            (source, match) for source, match in match_hits
            if is_source_candidate(source, match, row.get("tournament", ""))
        ]
        event_keys = {str(getattr(match, "event_key", "")) for _, match in match_hits}
        if row["match_id"] in alerted or any(key and key in alerted for key in event_keys):
            print("SKIP ALREADY ALERTED:", row["line"])
            continue
        if not candidates:
            details = " ; ".join(
                source + ": sets=" + str(getattr(match, "sets", ()))
                + ", set_scores=" + str(getattr(match, "set_scores", ()))
                for source, match in match_hits
            )
            print("NO VERIFIED DECIDER:", row["line"], "|", details)
            continue

        # One trusted provider is sufficient. If both report the decider, include both in the alert.
        source_names = ", ".join(source for source, _ in candidates)
        primary_source, primary = candidates[0]
        message = (
            "🎾 DECIDING SET STARTED\n\n"
            + row["p1"] + " vs " + row["p2"]
            + "\nScore: " + _score_text(primary)
            + "\nTournament: " + (row.get("tournament") or "Unspecified")
            + "\nVerified source: " + source_names
        )
        # Persist the idempotency key immediately after Telegram's positive API acknowledgement.
        send_telegram_message(token, chat_id, message)
        alerted.add(row["match_id"])
        alerted.update(key for key in event_keys if key)
        _save_history(alerted)
        sent += 1
        print("TELEGRAM CONFIRMED SENT:", row["line"], "| sources:", source_names)

    _save_history(alerted)
    print(
        "RESOURCE A SUMMARY:",
        "watchlist =", len(watchlist),
        "| healthy providers =", ",".join(healthy),
        "| failed providers =", ",".join(failures) if failures else "none",
        "| matched watched events =", checked,
        "| not visible =", not_visible,
        "| ambiguous =", ambiguous_count,
        "| alerts API-confirmed =", sent,
    )
    for source, reason in failures.items():
        print("PROVIDER FAILURE DETAIL:", source, "|", reason)


if __name__ == "__main__":
    main()
