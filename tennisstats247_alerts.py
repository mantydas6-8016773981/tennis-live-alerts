"""TennisStats247-only deciding-set Telegram monitor."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import requests

from match_identity import load_watchlist, normalize_name, same_match
from tennisstats_source import fetch_board, is_deciding_set_started

HISTORY = Path("alerted_matches.json")
MASTER = Path("Matches.txt")
MAX_HISTORY = 500


def is_alert_candidate(match):
    """Require a confirmed/inferred BO3 deciding set and a stable event key."""
    return bool(str(match.event_key or "").strip()) and is_deciding_set_started(match)


def fetch_watchlist_matches(watchlist):
    """Search the live board and linked tournament records for every watched pair."""
    return fetch_board(
        wanted_pairs={row["key"] for row in watchlist},
        include_tournament_history=True,
    )


def _suggest_candidates(row, board, limit=3):
    """Find near-token-overlap board matches to help spot missing aliases."""
    wanted_tokens = set(normalize_name(row["p1"]).split()) | set(normalize_name(row["p2"]).split())
    if not wanted_tokens:
        return []
    scored = []
    for match in board:
        board_tokens = set(normalize_name(match.player1).split()) | set(normalize_name(match.player2).split())
        overlap = len(wanted_tokens & board_tokens)
        if overlap >= 2:
            scored.append((overlap, f"{match.player1} | {match.player2} [{match.status}]"))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [label for _, label in scored[:limit]]


def send_telegram_message(token, chat_id, message, session=requests, retries=2):
    """Send a Telegram message with bounded retry and explicit API confirmation."""
    if not token or not chat_id:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID.")
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    last_error = None
    for attempt in range(retries + 1):
        payload = {}
        try:
            response = session.post(
                url,
                data={"chat_id": chat_id, "text": message, "disable_web_page_preview": True},
                timeout=20,
            )
            try:
                payload = response.json()
            except ValueError:
                response.raise_for_status()
                raise RuntimeError("Telegram returned non-JSON; delivery is unconfirmed.")
            if payload.get("ok") is True:
                response.raise_for_status()
                return payload
            code = int(payload.get("error_code") or response.status_code or 0)
            description = str(payload.get("description") or "Telegram rejected the message")
            error = RuntimeError(f"Telegram API error {code}: {description}")
            # Retry rate limits and server failures only. Permanent 4xx errors
            # should fail immediately instead of wasting the workflow window.
            if code and code < 500 and code != 429:
                raise error
            last_error = error
        except requests.RequestException as exc:
            last_error = exc
        except RuntimeError:
            raise
        if attempt < retries:
            retry_after = 0
            try:
                retry_after = int((payload.get("parameters") or {}).get("retry_after", 0))
            except (NameError, TypeError, ValueError):
                pass
            time.sleep(max(retry_after, min(2 ** attempt, 8)))
    raise RuntimeError(f"Telegram delivery failed after {retries + 1} attempts: {last_error}")


def _load_alerted_history(path: Path) -> list[str]:
    """Load a valid history file; fail closed on corruption to avoid duplicate alerts."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{path} is not valid JSON; refusing to reset deduplication history.") from exc
    if not isinstance(data, list) or any(not isinstance(item, str) or not item.strip() for item in data):
        raise RuntimeError(f"{path} must contain a JSON list of non-empty event keys.")
    # Preserve insertion order while removing old duplicate keys.
    return list(dict.fromkeys(data))[-MAX_HISTORY:]


def _save_alerted_history(path: Path, keys: list[str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = list(dict.fromkeys(str(key).strip() for key in keys if str(key).strip()))[-MAX_HISTORY:]
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(cleaned, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main():
    if not MASTER.exists() or not MASTER.read_text(encoding="utf-8").strip():
        print("Matches.txt is empty or missing; no alerts to check.")
        return

    watchlist = load_watchlist(str(MASTER))
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    dry_run = os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    if not dry_run and (not token or not chat_id):
        raise SystemExit("Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID; no alerts sent.")

    alerted_list = _load_alerted_history(HISTORY)
    alerted = set(alerted_list)
    board = fetch_watchlist_matches(watchlist)

    checked = sent = unmatched = ambiguous = deciding = 0
    skipped_rows = []
    newly_alerted = []

    for row in watchlist:
        hits = [match for match in board if same_match(row["p1"], row["p2"], match.player1, match.player2)]
        if len(hits) != 1:
            if not hits:
                unmatched += 1
                reason = "NOT_FOUND"
            else:
                ambiguous += 1
                reason = f"AMBIGUOUS({len(hits)})"
            hints = _suggest_candidates(row, board)
            hint_str = f" | near board hits: {hints}" if hints else ""
            msg = f"SKIP [{reason}]: {row['line']}{hint_str}"
            print(msg)
            skipped_rows.append(msg)
            continue

        match = hits[0]
        checked += 1
        if match.match_format == "BO5":
            print("BLOCKED [BO5]:", row["line"])
            continue
        if match.match_format == "unknown":
            print("FORMAT UNKNOWN [BLOCKED]:", row["line"], "| status:", match.status, "| sets:", match.sets)
            continue
        if match.event_key in alerted:
            print("ALREADY ALERTED:", row["line"], "|", match.event_key)
            continue
        if not is_alert_candidate(match):
            print(
                "NO ALERT:", row["line"],
                "| status:", match.status,
                "| sets:", match.sets,
                "| set scores:", match.set_scores,
            )
            continue

        deciding += 1
        scores_text = " | ".join(match.set_scores) if match.set_scores else "N/A"
        tournament_text = match.tournament_name or "Unknown Tournament"
        message = (
            "🎾 DECIDING SET STARTED\n\n"
            f"{match.player1} vs {match.player2}\n"
            f"Score: {scores_text}\n"
            f"Tournament: {tournament_text}\n"
            "Source: TennisStats247"
        )
        if dry_run:
            print("DRY_RUN ALERT:", row["line"], "|", match.event_key, "|", scores_text)
            sent += 1
        else:
            send_telegram_message(token, chat_id, message)
            alerted.add(match.event_key)
            newly_alerted.append(match.event_key)
            sent += 1
            print("TELEGRAM CONFIRMED SENT:", row["line"], "|", match.event_key)

    if not dry_run and newly_alerted:
        _save_alerted_history(HISTORY, alerted_list + newly_alerted)
    elif not dry_run:
        # Normalize an existing history file without changing its dedupe meaning.
        _save_alerted_history(HISTORY, alerted_list)

    if unmatched or ambiguous:
        warning = (
            f"Incomplete TennisStats247 coverage: {checked} of {len(watchlist)} "
            f"watched pairs uniquely matched; {unmatched} not found; {ambiguous} ambiguous."
        )
        print("::warning::" + warning)
        summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as summary:
                summary.write("## TennisStats247 watchlist coverage warning\n\n" + warning + "\n")
                if skipped_rows:
                    summary.write("\n### Skipped pairs\n")
                    for skipped in skipped_rows[:25]:
                        summary.write(f"- `{skipped}`\n")

    print("SOURCE: TennisStats247")
    print(
        "WATCHLIST:", len(watchlist),
        "| BOARD MATCHES:", len(board),
        "| UNIQUE MATCHES CHECKED:", checked,
        "| NOT FOUND:", unmatched,
        "| AMBIGUOUS:", ambiguous,
        "| DECIDING SET CANDIDATES:", deciding,
        "| ALERTS CONFIRMED SENT:", sent,
        "| HISTORY KEYS:", len(_load_alerted_history(HISTORY)) if HISTORY.exists() else 0,
    )


if __name__ == "__main__":
    main()
