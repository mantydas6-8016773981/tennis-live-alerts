"""Read Betfair exchange runner traded volume via Odds-API.net for Skyfair alerts.

Skyfair247 remains the only deciding-set trigger. This module supplies volume
snapshots only; it never derives or estimates volume from prices or liquidity.
"""
from __future__ import annotations

import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from match_identity import normalize_name, same_tournament

BASE_URL = "https://api.odds-api.net/v1"
MAX_CACHE_AGE_SECONDS = 180.0


def _norm(value: Any) -> str:
    return normalize_name(str(value or ""))


def _valid_money(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= 0
    )


def _sum_traded_prices(selection: dict[str, Any]) -> float | None:
    """Read one runner's published cumulative matched volume.

    Odds-API.net may return the runner aggregate as totalMatched, or the
    equivalent traded-volume-by-price ladder. Prefer the aggregate when
    present; never substitute available BACK/LAY liquidity.
    """
    for key in ("totalMatched", "total_matched", "total_matched_volume", "matched_volume"):
        if key in selection:
            value = selection.get(key)
            return float(value) if _valid_money(value) else None

    rows = selection.get("traded_volume_by_price")
    if not isinstance(rows, list) or not rows:
        return None
    amounts = []
    for row in rows:
        if not isinstance(row, dict) or not _valid_money(row.get("size")):
            return None
        amounts.append(float(row["size"]))
    return sum(amounts)


class OddsApiTennisVolumeMonitor:
    """Refresh exact live tennis events and their Betfair Match Odds order books."""

    def __init__(self, api_key: str, *, timeout_seconds: float = 20.0):
        if not api_key or not api_key.strip():
            raise ValueError("An Odds-API.net API key is required.")
        self.api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._snapshots: dict[tuple[str, str, str], dict[str, Any]] = {}
        self._fetched_at = 0.0
        self._last_error = ""
        self._last_meta: dict[str, Any] = {}

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error

    @property
    def last_meta(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._last_meta)

    def _get_json(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        query = "?" + urllib.parse.urlencode(params) if params else ""
        request = urllib.request.Request(
            BASE_URL + path + query,
            headers={"X-API-Key": self.api_key, "Accept": "application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Odds-API.net HTTP {exc.code}: {detail}") from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Odds-API.net request failed: {type(exc).__name__}") from exc
        if not isinstance(payload, dict):
            raise RuntimeError("Odds-API.net returned a non-object response.")
        return payload

    def _fetch_live_events(self) -> list[dict[str, Any]]:
        payload = self._get_json("/events/live", {"sport": "tennis", "limit": "100"})
        items = payload.get("items")
        if not isinstance(items, list):
            raise RuntimeError("Odds-API.net live tennis response did not contain an items list.")
        return [item for item in items if isinstance(item, dict)]

    def _orderbook_for_event(self, event_id: str) -> dict[str, Any]:
        return self._get_json(
            f"/events/{urllib.parse.quote(event_id, safe='')}/exchange/orderbook/snapshot",
            {"exchanges": "betfair", "depth": "3"},
        )

    def refresh(self) -> bool:
        """Fetch live tennis event discovery and exact-match order books."""
        try:
            events = self._fetch_live_events()
            snapshots: dict[tuple[str, str, str], dict[str, Any]] = {}
            scanned = 0
            orderbook_errors = 0
            skipped_events = 0
            unmatched_markets = 0
            for event in events:
                event_id = str(event.get("event_id") or "").strip()
                player_a = str(event.get("home_team") or "").strip()
                player_b = str(event.get("away_team") or "").strip()
                tournament = str(event.get("league") or event.get("tournament") or "").strip()
                if not event_id or not player_a or not player_b or not tournament:
                    skipped_events += 1
                    continue
                # A single unavailable event must not invalidate all other matches.
                try:
                    orderbook = self._orderbook_for_event(event_id)
                except Exception as exc:
                    orderbook_errors += 1
                    print("ODDS_API_NET_ORDERBOOK_FETCH_FAILED", event_id, type(exc).__name__, str(exc)[:180])
                    continue
                scanned += 1
                as_of = orderbook.get("as_of_ts_ms")
                ttl = orderbook.get("ttl_seconds")
                if not isinstance(as_of, (int, float)) or isinstance(as_of, bool):
                    unmatched_markets += 1
                    continue
                age_seconds = max(0.0, (time.time() * 1000 - float(as_of)) / 1000)
                ttl_limit = float(ttl) if _valid_money(ttl) and ttl > 0 else MAX_CACHE_AGE_SECONDS
                if age_seconds > min(MAX_CACHE_AGE_SECONDS, ttl_limit):
                    unmatched_markets += 1
                    continue
                items = orderbook.get("items")
                if not isinstance(items, list):
                    unmatched_markets += 1
                    continue
                markets = [
                    item for item in items
                    if isinstance(item, dict)
                    and str(item.get("exchange") or "").casefold() == "betfair"
                    and (
                        str(item.get("market_name") or "").casefold() == "match odds"
                        or str(item.get("market_key") or "").casefold() in ("moneyline", "match_odds")
                    )
                    and str(item.get("status") or "").casefold() == "open"
                ]
                if len(markets) != 1:
                    unmatched_markets += 1
                    continue
                market = markets[0]
                selections = market.get("selections")
                if not isinstance(selections, list) or len(selections) != 2:
                    unmatched_markets += 1
                    continue
                totals: dict[str, float] = {}
                valid = True
                for selection in selections:
                    if not isinstance(selection, dict):
                        valid = False
                        break
                    name = _norm(selection.get("selection_name"))
                    volume = _sum_traded_prices(selection)
                    if not name or volume is None or name in totals:
                        valid = False
                        break
                    totals[name] = volume
                if not valid or set(totals) != {_norm(player_a), _norm(player_b)}:
                    unmatched_markets += 1
                    continue
                key = (event_id, _norm(player_a), _norm(player_b))
                snapshots[key] = {
                    "event_id": event_id,
                    "player_a": player_a,
                    "player_b": player_b,
                    "tournament": tournament,
                    "player_a_volume": totals[_norm(player_a)],
                    "player_b_volume": totals[_norm(player_b)],
                    "total_match_volume": totals[_norm(player_a)] + totals[_norm(player_b)],
                    "currency": str(market.get("currency") or "GBP"),
                    "captured_at": str(market.get("observed_at") or datetime.now(timezone.utc).isoformat(timespec="seconds")),
                    "provider": "Odds-API.net Betfair exchange traded_volume_by_price",
                    "as_of_ts_ms": as_of,
                }
            meta = {"live_event_count": len(events), "orderbooks_scanned": scanned,
                    "orderbook_error_count": orderbook_errors, "skipped_event_count": skipped_events,
                    "unmatched_or_stale_count": unmatched_markets, "matched_market_count": len(snapshots)}
            with self._lock:
                self._snapshots = snapshots
                self._fetched_at = time.monotonic()
                self._last_error = "" if snapshots else "No fresh, exact Betfair Match Odds runner-volume markets were parsed."
                self._last_meta = meta
            print("ODDS_API_NET_VOLUME_REFRESH", json.dumps(meta, sort_keys=True))
            return True
        except Exception as exc:
            # A failed event-list refresh means we cannot know which old events
            # remain current; discard the entire previous snapshot cache.
            with self._lock:
                self._snapshots = {}
                self._fetched_at = 0.0
                self._last_error = str(exc)
                self._last_meta = {"refresh_error": type(exc).__name__}
            print("ODDS_API_NET_VOLUME_REFRESH_FAILED", type(exc).__name__, str(exc)[:180])
            return False

    def start(self, *, interval_seconds: float = 110.0) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._refresh_loop,
            args=(max(30.0, float(interval_seconds)),),
            name="tennis-odds-api-net-rest-refresh",
            daemon=True,
        )
        self._thread.start()

    def _refresh_loop(self, interval_seconds: float) -> None:
        # refresh() is called synchronously once during startup; wait here so
        # the worker does not immediately duplicate that initial API request.
        while not self._stop_event.wait(interval_seconds):
            self.refresh()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def snapshot_for_match(self, player_a: str, player_b: str, tournament: str) -> dict[str, Any] | None:
        with self._lock:
            snapshots = list(self._snapshots.values())
            fetched_at = self._fetched_at
            last_error = self._last_error
        if not snapshots:
            self._last_error = last_error or "No fresh verified Betfair tennis Match Odds order book was returned."
            return None
        age = time.monotonic() - fetched_at
        if age > MAX_CACHE_AGE_SECONDS:
            self._last_error = f"Odds-API.net tennis order-book cache is stale ({age:.1f} seconds old)."
            return None
        wanted = {_norm(player_a), _norm(player_b)}
        matches = [
            row for row in snapshots
            if {_norm(row["player_a"]), _norm(row["player_b"])} == wanted
            and same_tournament(tournament, row["tournament"])
        ]
        if len(matches) != 1:
            self._last_error = (
                "No unique exact Odds-API.net Betfair Match Odds market for "
                f"{player_a} vs {player_b} ({len(matches)} candidates)."
            )
            return None
        self._last_error = ""
        return dict(matches[0])


# Preserve the old import name for the existing alert module and callers.
BetfairTennisVolumeMonitor = OddsApiTennisVolumeMonitor


def format_volume_snapshot(snapshot: dict[str, Any] | None, *, reason: str = "") -> str:
    """Format only published aggregate traded volumes; never infer missing values."""
    if snapshot is None:
        detail = reason or "no unique, verified live Match Odds market for this match"
        return f"PLAYER VOLUMES: UNAVAILABLE ({detail})"
    player_a = str(snapshot.get("player_a") or "Player A")
    player_b = str(snapshot.get("player_b") or "Player B")
    currency = str(snapshot.get("currency") or "GBP")
    symbol = "£" if currency == "GBP" else f"{currency} "
    amount_a = float(snapshot["player_a_volume"])
    amount_b = float(snapshot["player_b_volume"])
    total = float(snapshot["total_match_volume"])
    captured = str(snapshot.get("captured_at") or "")
    return (
        f"PLAYER A VOLUME ({player_a}): {symbol}{amount_a:,.2f}\n"
        f"PLAYER B VOLUME ({player_b}): {symbol}{amount_b:,.2f}\n"
        f"TOTAL MATCH VOLUME: {symbol}{total:,.2f}"
        + (f"\nOdds-API.net updated: {captured}" if captured else "")
    )
