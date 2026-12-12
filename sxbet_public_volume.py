"""Read-only SX Bet public trade-tape adapter.

This reports native USDC stake by binary outcome. It is deliberately separate
from Betfair BACK/LAY matched volume and is not wired into production alerts.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

BASE_URL = "https://api.sx.bet/trades-v3/public"
USDC_SCALE = Decimal("1000000")


class SXBetError(RuntimeError):
    pass


@dataclass(frozen=True)
class SXBetVolume:
    market_hash: str
    outcome_one_name: str
    outcome_two_name: str
    outcome_one_usdc: Decimal
    outcome_two_usdc: Decimal
    total_usdc: Decimal
    trade_count: int
    pages: int


def _request(params: dict[str, str], timeout: float = 15.0) -> dict[str, Any]:
    url = BASE_URL + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "market-volume-monitor/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SXBetError(f"SX Bet public trade request failed: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise SXBetError("SX Bet returned an unsuccessful or malformed trade response.")
    return payload


def fetch_market_volume(
    market_hash: str,
    outcome_one_name: str,
    outcome_two_name: str,
    *,
    per_page: int = 100,
    max_pages: int = 100,
    request_fn=_request,
) -> SXBetVolume:
    """Fetch and aggregate every available page for one exact binary market."""
    market_hash = str(market_hash).strip().lower()
    if len(market_hash) != 66 or not market_hash.startswith("0x"):
        raise ValueError("market_hash must be a 32-byte 0x-prefixed hex string")
    if not outcome_one_name.strip() or not outcome_two_name.strip():
        raise ValueError("Both outcome names are required")
    if outcome_one_name.strip().casefold() == outcome_two_name.strip().casefold():
        raise ValueError("Outcome names must be distinct")
    if not 1 <= per_page <= 100 or max_pages < 1:
        raise ValueError("Invalid pagination limits")

    totals = {True: Decimal("0"), False: Decimal("0")}
    seen: set[str] = set()
    cursor = ""
    pages = 0
    trade_count = 0

    for _ in range(max_pages):
        params = {"marketHash": market_hash, "perPage": str(per_page)}
        if cursor:
            params["nextKey"] = cursor
        payload = request_fn(params)
        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("trades"), list):
            raise SXBetError("SX Bet response is missing data.trades.")
        pages += 1
        for trade in data["trades"]:
            if not isinstance(trade, dict):
                raise SXBetError("Malformed trade row.")
            if str(trade.get("marketHash", "")).lower() != market_hash:
                raise SXBetError("Trade row marketHash mismatch; refusing to aggregate.")
            if trade.get("isParlay") is True:
                continue
            trade_id = str(trade.get("tradeId", "")).strip()
            if not trade_id:
                raise SXBetError("Trade row has no tradeId; cannot deduplicate safely.")
            if trade_id in seen:
                continue
            side = trade.get("isBettingOutcomeOne")
            if not isinstance(side, bool):
                raise SXBetError("Trade row has no boolean isBettingOutcomeOne.")
            raw_stake = trade.get("totalStake")
            try:
                stake = Decimal(str(raw_stake))
            except Exception as exc:
                raise SXBetError("Trade row has invalid totalStake.") from exc
            if not stake.is_finite() or stake < 0:
                raise SXBetError("Trade row has invalid totalStake.")
            seen.add(trade_id)
            totals[side] += stake / USDC_SCALE
            trade_count += 1

        next_cursor = data.get("nextKey") or payload.get("nextKey")
        if not next_cursor:
            break
        next_cursor = str(next_cursor)
        if next_cursor == cursor:
            raise SXBetError("SX Bet pagination cursor repeated; stopping to avoid double counting.")
        cursor = next_cursor
    else:
        raise SXBetError("SX Bet pagination exceeded max_pages; totals are incomplete.")

    a = totals[True]
    b = totals[False]
    return SXBetVolume(
        market_hash=market_hash,
        outcome_one_name=outcome_one_name.strip(),
        outcome_two_name=outcome_two_name.strip(),
        outcome_one_usdc=a,
        outcome_two_usdc=b,
        total_usdc=a + b,
        trade_count=trade_count,
        pages=pages,
    )
