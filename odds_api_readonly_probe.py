"""Read-only Odds-API.net Betfair tennis exchange probe.

Manual-dispatch only. GET requests only; no Telegram, no bets, and no changes
to the production tennis alert workflow or its Skyfair247 trigger.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.odds-api.net/v1"
API_KEY = os.getenv("ODDS_API_KEY", "").strip()
TIMEOUT = 25


def get(path: str, params: dict | None = None) -> tuple[int, dict, dict]:
    query = urllib.parse.urlencode(params or {})
    url = f"{BASE}{path}" + (f"?{query}" if query else "")
    req = urllib.request.Request(
        url,
        headers={"X-API-Key": API_KEY, "Accept": "application/json",
                 "User-Agent": "Tennis-Odds-API-ReadOnly-Probe/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            raw = response.read().decode("utf-8")
            data = json.loads(raw) if raw else {}
            return response.status, data if isinstance(data, dict) else {}, dict(response.headers)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {"detail": raw[:200]}
        return exc.code, data if isinstance(data, dict) else {}, dict(exc.headers or {})


def error_summary(status: int, data: dict, headers: dict) -> dict:
    detail = data.get("detail") or data.get("message") or data.get("code")
    return {"http_status": status, "code": data.get("code"),
            "detail": str(detail)[:200] if detail is not None else None,
            "request_id": headers.get("X-Request-ID") or data.get("request_id")}


def is_betfair(event: dict) -> bool:
    rows = event.get("bookmakers") or {}
    if isinstance(rows, dict):
        return any(str(k).casefold() == "betfair" for k in rows)
    if isinstance(rows, list):
        return any(
            (str(x.get("key") or x.get("bookmaker") or x.get("name") or "").casefold() == "betfair")
            if isinstance(x, dict) else str(x).casefold() == "betfair"
            for x in rows
        )
    return False


def volume(selection: dict) -> tuple[float | None, str]:
    # Available BACK/LAY size is liquidity, not matched volume.
    for key in ("traded_volume", "total_matched", "matched"):
        value = selection.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
            return float(value), key
    levels = selection.get("traded_volume_by_price")
    if isinstance(levels, list) and levels and all(
        isinstance(row, dict) and isinstance(row.get("size"), (int, float))
        and not isinstance(row.get("size"), bool) and row["size"] >= 0
        for row in levels
    ):
        return sum(float(row["size"]) for row in levels), "sum_traded_volume_by_price"
    return None, "not_supplied"


def main() -> int:
    if not API_KEY:
        print("PROBE_RESULT=BLOCKED_MISSING_ODDS_API_KEY")
        return 2

    status, live, headers = get("/events/live", {"sport": "tennis", "limit": 100})
    if status != 200:
        print("LIVE_TENNIS_DISCOVERY_ERROR=" + json.dumps(error_summary(status, live, headers)))
        print("PROBE_RESULT=" + ("INVALID_API_KEY" if status == 401 else "LIVE_TENNIS_DISCOVERY_FAILED"))
        return 1

    events = live.get("items") or []
    source = "events_live"
    if not events:
        bf_status, bf_live, bf_headers = get(
            "/exchange/betfair/events", {"sport": "tennis", "in_play": "true", "limit": 100}
        )
        if bf_status != 200:
            print("BETFAIR_DIRECT_DISCOVERY_ERROR=" + json.dumps(error_summary(bf_status, bf_live, bf_headers)))
            print("PROBE_RESULT=BETFAIR_DIRECT_DISCOVERY_FAILED")
            return 1
        events = []
        for row in bf_live.get("items") or []:
            if not isinstance(row, dict):
                continue
            eid = row.get("betfair_event_id") or row.get("event_id")
            if not eid:
                continue
            eid = str(eid).removeprefix("betfair:")
            events.append({
                "event_id": eid,
                "home_team": row.get("event_name") or row.get("name") or "Betfair tennis event",
                "away_team": "",
                "league": row.get("competition_name"),
                "bookmakers": {"betfair": True},
            })
        source = "betfair_direct"

    covered = [e for e in events if isinstance(e, dict) and e.get("event_id") and is_betfair(e)]
    print("LIVE_TENNIS_DISCOVERY_SOURCE=" + source)
    print("LIVE_TENNIS_EVENT_COUNT=" + str(len(events)))
    print("BETFAIR_COVERED_LIVE_TENNIS_EVENTS=" + str(len(covered)))
    print("LIVE_TENNIS_EVENT_SAMPLE=" + json.dumps([
        {"event_id": e.get("event_id"), "event": e.get("home_team"),
         "league": e.get("league"), "betfair_covered": is_betfair(e)}
        for e in events[:10] if isinstance(e, dict)
    ], ensure_ascii=True))

    if not covered:
        print("PROBE_RESULT=NO_LIVE_TENNIS_EVENT_WITH_BETFAIR_COVERAGE")
        return 1

    books_found, errors, missing_volume = [], [], []
    for event in covered[:10]:
        event_id = str(event["event_id"]).removeprefix("betfair:")
        cat_path = "/exchange/betfair/events/" + urllib.parse.quote(event_id, safe="") + "/markets"
        c_status, catalogue, c_headers = get(cat_path, {"market_types": "MATCH_ODDS"})
        if c_status == 200:
            markets = catalogue.get("markets") or []
            print("BETFAIR_TENNIS_MARKET_CATALOGUE=" + json.dumps({
                "event_id": event_id,
                "available_market_types": catalogue.get("available_market_types"),
                "market_count": catalogue.get("count", len(markets)),
                "markets": [{k: m.get(k) for k in ("market_id", "market_name", "market_type", "market_key")
                             if k in m} for m in markets[:8] if isinstance(m, dict)]
            }, ensure_ascii=True))
        else:
            print("BETFAIR_TENNIS_MARKET_CATALOGUE_ERROR=" +
                  json.dumps(error_summary(c_status, catalogue, c_headers)))

        path = "/events/" + urllib.parse.quote(event_id, safe="") + "/exchange/orderbook/snapshot"
        b_status, snapshot, b_headers = get(
            path, {"exchanges": "betfair", "depth": 3, "refresh": "true", "include_source": "true"}
        )
        if b_status != 200:
            errors.append({"event_id": event_id, **error_summary(b_status, snapshot, b_headers)})
            continue
        items = snapshot.get("items") or []
        print("TENNIS_ORDERBOOK_RESPONSE=" + json.dumps({
            "event_id": event_id, "item_count": len(items),
            "markets": [{k: b.get(k) for k in ("market_name", "market_key", "status", "in_play")
                         if k in b} for b in items[:10] if isinstance(b, dict)]
        }, ensure_ascii=True))

        for book in items:
            if not isinstance(book, dict):
                continue
            name = str(book.get("market_name") or "").casefold()
            key = str(book.get("market_key") or "").casefold()
            if not ("match odds" in name or "match winner" in name or key in {"moneyline", "match_odds"}):
                continue
            runners = []
            for selection in book.get("selections") or []:
                if not isinstance(selection, dict):
                    continue
                matched, source_field = volume(selection)
                runners.append({
                    "player": selection.get("selection_name"),
                    "matched_volume": matched,
                    "volume_field": source_field,
                    "last_traded_price": selection.get("last_traded_price"),
                    "available_to_back": selection.get("available_to_back", [])[:3],
                    "available_to_lay": selection.get("available_to_lay", [])[:3],
                })
            row = {
                "event": event.get("home_team", ""),
                "event_id": event_id,
                "market_name": book.get("market_name"),
                "market_key": book.get("market_key"),
                "status": book.get("status"),
                "in_play": book.get("in_play"),
                "currency": book.get("currency"),
                "market_total_matched": book.get("total_matched"),
                "observed_at": book.get("observed_at"),
                "runners": runners,
            }
            books_found.append(row)
            if len(runners) != 2 or any(x["matched_volume"] is None for x in runners):
                missing_volume.append({"event_id": event_id, "runner_count": len(runners),
                                       "volume_fields": [x["volume_field"] for x in runners]})

    print("ORDERBOOK_ERRORS=" + json.dumps(errors[:10], ensure_ascii=True))
    print("TENNIS_MATCH_ODDS_SAMPLES=" + json.dumps(books_found[:10], ensure_ascii=True))
    valid = [b for b in books_found if str(b.get("status") or "").casefold() == "open" and b.get("in_play") is True
             and b.get("currency") and len(b.get("runners") or []) == 2
             and all(r.get("matched_volume") is not None for r in b["runners"])]
    if valid:
        print("PROBE_RESULT=PASS_LIVE_TENNIS_MATCH_ODDS_WITH_RUNNER_VOLUME")
        print("NOTE=Runner matched volume is reported only from explicit traded/matched fields. Available BACK/LAY size is not counted as matched. This does not establish separate BACK-initiated versus LAY-initiated matched amounts.")
        return 0
    if books_found:
        print("PROBE_RESULT=TENNIS_ORDERBOOK_FOUND_BUT_RUNNER_VOLUME_INCOMPLETE")
    elif errors:
        print("PROBE_RESULT=BETFAIR_TENNIS_ORDERBOOK_ACCESS_OR_DATA_FAILURE")
    else:
        print("PROBE_RESULT=BETFAIR_TENNIS_MATCH_ODDS_NOT_RETURNED")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
