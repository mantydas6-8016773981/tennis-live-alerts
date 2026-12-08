#!/usr/bin/env python3
"""Read-only capability probe for Matchbook public tennis matched BACK/LAY data.

No login, credentials, bets, or account actions are used. This probe only checks
whether the documented aggregated matched-bets endpoint exposes runner + side
+ matched stake records for currently open/suspended tennis events.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.matchbook.com/edge/rest"
HEADERS = {"Accept": "application/json", "User-Agent": "tennis-live-alerts-readonly-probe/1.0"}


def get_json(path: str, params: dict[str, str]) -> dict:
    url = f"{BASE}{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=HEADERS, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=18) as response:
            raw = response.read()
        payload = json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"MATCHBOOK_HTTP_STATUS={exc.code}")
        print(f"MATCHBOOK_ERROR_BODY={body[:400]}")
        raise
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected non-object API response")
    return payload


def main() -> int:
    try:
        events_payload = get_json("/events", {
            "sport-ids": "9",
            "states": "open,suspended",
            "per-page": "100",
            "offset": "0",
            "include-prices": "false",
        })
    except Exception as exc:
        print(f"MATCHBOOK_EVENT_DISCOVERY_FAILED={type(exc).__name__}")
        return 0

    events = events_payload.get("events") or []
    print(f"MATCHBOOK_OPEN_TENNIS_EVENTS={len(events)}")
    candidates = []
    for event in events:
        if not isinstance(event, dict):
            continue
        markets = event.get("markets") or []
        for market in markets:
            if not isinstance(market, dict):
                continue
            name = str(market.get("name") or "").lower()
            runners = market.get("runners") or []
            if len(runners) >= 2 and (
                "money" in name or "match" in name or market.get("market-type") in ("money_line", "match_odds")
            ):
                candidates.append((event, market))
                break

    print(f"MATCHBOOK_TENNIS_MATCH_MARKET_CANDIDATES={len(candidates)}")
    for event, market in candidates[:3]:
        event_id = str(event.get("id") or market.get("event-id") or "")
        runner_names = [str(r.get("name") or "") for r in (market.get("runners") or [])[:2] if isinstance(r, dict)]
        print(f"MATCHBOOK_SAMPLE_EVENT={event.get('name','')[:120]}|event_id={event_id}|runners={' vs '.join(runner_names)}")
        if not event_id:
            continue
        side_results = {}
        for side in ("back", "lay"):
            try:
                payload = get_json("/v2/matched-bets/aggregated", {
                    "event-ids": event_id,
                    "side": side,
                    "aggregation-type": "summary",
                    "per-page": "1000",
                    "offset": "0",
                })
            except Exception as exc:
                print(f"MATCHBOOK_{side.upper()}_QUERY_FAILED={type(exc).__name__}")
                side_results = {}
                break
            rows = payload.get("matched-bets") or []
            side_results[side] = rows
            print(f"MATCHBOOK_{side.upper()}_RECORDS={len(rows)}")
            if rows:
                print(f"MATCHBOOK_{side.upper()}_SAMPLE_FIELDS={','.join(sorted(rows[0].keys()))}")
                print(f"MATCHBOOK_{side.upper()}_SAMPLE={json.dumps(rows[0], separators=(',', ':'))[:500]}")
        if side_results and all(side in side_results for side in ("back", "lay")):
            valid = all(
                isinstance(row, dict)
                and row.get("runner-id") is not None
                and isinstance(row.get("stake"), (int, float))
                for side in ("back", "lay")
                for row in side_results[side]
            )
            if valid and any(side_results.values()):
                print("MATCHBOOK_DIRECTIONAL_RUNNER_STAKES_SCHEMA=CONFIRMED")
                print("MATCHBOOK_SOURCE_CANDIDATE=REQUIRES_VALIDATION_THAT_DATA_IS_MARKET_WIDE")
                return 0

    print("MATCHBOOK_DIRECTIONAL_RUNNER_STAKES_SCHEMA=NOT_CONFIRMED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
