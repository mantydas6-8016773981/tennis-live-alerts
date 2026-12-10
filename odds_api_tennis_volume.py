"""Odds-API.net Betfair exchange matched-volume adapter for Skyfair tennis alerts.

Skyfair247 remains the sole deciding-set trigger. This module reads only
provider-published runner traded/matched totals from an exact live Match Odds
market; available back/lay liquidity is never counted as traded volume.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from tennis_betfair_volume import _provider_name_matches, _tournament_conflicts, _valid_money

BASE_URL = "https://api.odds-api.net/v1"
MAX_FRESHNESS_SECONDS = 120
EVENT_CACHE_SECONDS = 60
SNAPSHOT_RETRIES = 4
SNAPSHOT_RETRY_DELAY_SECONDS = 5


def _norm(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def _timestamp_age_seconds(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # API timestamp fields may be epoch seconds or milliseconds.
        stamp = float(value) / 1000 if float(value) > 10_000_000_000 else float(value)
    elif isinstance(value, str) and value.strip():
        try:
            stamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    else:
        return None
    return time.time() - stamp


def _selection_traded_volume(selection: dict[str, Any]) -> float | None:
    """Sum Betfair runner traded sizes across price points.

    Odds-API.net documents per-runner matched volume as
    traded_volume_by_price: [{price, size}, ...]. The sum of the sizes is
    that runner's cumulative traded amount. Never use available ladders or
    the market-level total_matched as a substitute.
    """
    levels = selection.get("traded_volume_by_price")
    if not isinstance(levels, list):
        return None
    total = 0.0
    for level in levels:
        if not isinstance(level, dict) or not _valid_money(level.get("size")):
            return None
        total += float(level["size"])
    return total


def _fresh(snapshot: dict[str, Any], market: dict[str, Any]) -> bool:
    for source in (market, snapshot):
        age = source.get("source_age_seconds")
        if isinstance(age, (int, float)) and not isinstance(age, bool):
            return 0 <= float(age) <= MAX_FRESHNESS_SECONDS
        for key in ("observed_at", "source_ts", "synced_at", "as_of_ts_ms"):
            if key in source:
                age = _timestamp_age_seconds(source.get(key))
                return age is not None and -30 <= age <= MAX_FRESHNESS_SECONDS
    return False


class OddsApiTennisVolumeMonitor:
    """Resolve a unique tennis event and read its live Betfair Match Odds book."""

    def __init__(self, api_key: str, *, timeout_seconds: float = 15.0):
        if not api_key or not api_key.strip():
            raise ValueError("ODDS_API_KEY is required for Odds-API.net.")
        self.api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds
        self._lock = threading.RLock()
        self._last_error = ""
        self._last_meta: dict[str, Any] = {}
        self._event_cache: dict[tuple[str, str, str], tuple[float, list[dict[str, Any]]]] = {}

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error

    @property
    def last_meta(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._last_meta)

    def _get(self, path: str, **params: Any) -> dict[str, Any]:
        query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        url = f"{BASE_URL}{path}" + (f"?{query}" if query else "")
        request = urllib.request.Request(
            url, headers={"X-API-Key": self.api_key, "Accept": "application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # Do not expose request headers or the secret in logs.
            raise RuntimeError(f"Odds-API.net returned HTTP {exc.code} for {path}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Odds-API.net request failed for {path}: {type(exc).__name__}.") from exc
        if not isinstance(payload, dict):
            raise RuntimeError(f"Odds-API.net returned an invalid object for {path}.")
        return payload

    def probe(self) -> bool:
        """Validate key authentication without requiring a live tennis fixture."""
        try:
            account = self._get("/me")
            with self._lock:
                self._last_meta = {
                    "provider": "Odds-API.net",
                    "authenticated": True,
                    "membership_tier": account.get("membership_tier"),
                }
                self._last_error = ""
            print("ODDS_API_NET_ACCOUNT_PROBE PASS", json.dumps(self.last_meta, sort_keys=True))
            return True
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            print("ODDS_API_NET_ACCOUNT_PROBE FAILED", str(exc)[:220])
            return False

    def _discover_events(self, player_a: str, player_b: str, tournament: str) -> list[dict[str, Any]]:
        cache_key = tuple(sorted((_norm(player_a), _norm(player_b)))) + (_norm(tournament),)
        cached = self._event_cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < EVENT_CACHE_SECONDS:
            return list(cached[1])

        now = int(time.time())
        cursor = None
        matches: list[dict[str, Any]] = []
        # Bounded discovery window; do not scan unrelated sports or old events.
        for _ in range(5):
            payload = self._get(
                "/events", sport="tennis", event_states="in_play",
                limit=1000, cursor=cursor,
            )
            items = payload.get("items") or []
            if not isinstance(items, list):
                raise RuntimeError("Odds-API.net event discovery returned an invalid items list.")
            for event in items:
                if not isinstance(event, dict):
                    continue
                home = event.get("home_team") or event.get("home") or event.get("player1")
                away = event.get("away_team") or event.get("away") or event.get("player2")
                direct = _provider_name_matches(player_a, home) and _provider_name_matches(player_b, away)
                reverse = _provider_name_matches(player_a, away) and _provider_name_matches(player_b, home)
                if not (direct or reverse):
                    continue
                league = event.get("league") or event.get("tournament") or ""
                if _tournament_conflicts(tournament, league):
                    continue
                matches.append(event)
            cursor = payload.get("next_cursor")
            if not cursor:
                break

        # More than one exact event is ambiguous; caller will reject it.
        if matches:
            self._event_cache[cache_key] = (time.monotonic(), matches)
        return matches

    def _snapshot_for_match_once(self, player_a: str, player_b: str, tournament: str) -> dict[str, Any] | None:
        try:
            events = self._discover_events(player_a, player_b, tournament)
            if len(events) != 1:
                reason = (
                    "No exact Odds-API.net tennis event matched both players."
                    if not events else
                    "Multiple exact Odds-API.net tennis events matched; refusing ambiguous volume."
                )
                with self._lock:
                    self._last_error = reason
                print("ODDS_API_NET_EVENT_MATCH", len(events), reason)
                return None

            event = events[0]
            event_id = str(event.get("event_id") or "").strip()
            if not event_id:
                raise RuntimeError("Matched Odds-API.net event has no canonical event_id.")
            snapshot = self._get(
                f"/events/{urllib.parse.quote(event_id, safe='')}/exchange/orderbook/snapshot",
                exchanges="betfair", depth=1, refresh=True,
            )
            books = snapshot.get("items") or []
            candidates = []
            missing_runner_volume = False
            for book in books:
                if not isinstance(book, dict) or _norm(book.get("exchange")) != "betfair":
                    continue
                market_name = _norm(book.get("market_name") or book.get("name"))
                market_key = _norm(book.get("market_key"))
                if market_name and market_name != "match odds":
                    continue
                if not market_name and market_key not in {"moneyline", "match_odds"}:
                    continue
                if book.get("status") and _norm(book.get("status")) not in {"open", "active"}:
                    continue
                if book.get("in_play") is not True:
                    continue
                if not _fresh(snapshot, book):
                    continue
                selections = book.get("selections") or []
                mapped: dict[str, dict[str, Any]] = {}
                for selection in selections:
                    if not isinstance(selection, dict):
                        continue
                    name = selection.get("selection_name") or selection.get("name")
                    if _provider_name_matches(player_a, name):
                        key = "a"
                    elif _provider_name_matches(player_b, name):
                        key = "b"
                    else:
                        continue
                    if key in mapped:
                        mapped = {}
                        break
                    mapped[key] = selection
                if set(mapped) != {"a", "b"}:
                    continue
                amount_a = _selection_traded_volume(mapped["a"])
                amount_b = _selection_traded_volume(mapped["b"])
                if amount_a is None or amount_b is None:
                    missing_runner_volume = True
                    continue
                candidates.append({
                    "player_a": player_a, "player_b": player_b,
                    "player_a_volume": amount_a, "player_b_volume": amount_b,
                    "total_match_volume": amount_a + amount_b,
                    "currency": str(book.get("currency") or "GBP").upper(),
                    "market_id": str(book.get("exchange_market_id") or book.get("id") or ""),
                    "event_id": event_id,
                    "tournament": event.get("league") or event.get("tournament") or tournament,
                    "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "provider": "Odds-API.net Betfair Match Odds runner traded volume",
                })

            if len(candidates) != 1:
                if not candidates and missing_runner_volume:
                    reason = "Exact live Match Odds found, but runner-level traded totals were not supplied."
                elif not candidates:
                    reason = "No fresh, in-play Betfair Match Odds book matched both players."
                else:
                    reason = "Multiple fresh Betfair Match Odds books matched; refusing ambiguous volume."
                with self._lock:
                    self._last_error = reason
                print("ODDS_API_NET_VOLUME_UNAVAILABLE", event_id, reason)
                return None

            result = candidates[0]
            with self._lock:
                self._last_error = ""
                self._last_meta = {
                    "provider": "Odds-API.net", "event_id": event_id,
                    "market_id": result["market_id"], "fresh": True,
                }
            print("ODDS_API_NET_VOLUME_AVAILABLE", json.dumps({
                "event_id": event_id, "market_id": result["market_id"],
                "player_a_volume": result["player_a_volume"],
                "player_b_volume": result["player_b_volume"],
                "total_match_volume": result["total_match_volume"],
                "currency": result["currency"],
            }, sort_keys=True))
            return result
        except Exception as exc:
            with self._lock:
                self._last_error = str(exc)
            print("ODDS_API_NET_LOOKUP_FAILED", type(exc).__name__, str(exc)[:220])
            return None



    def snapshot_for_match(self, player_a: str, player_b: str, tournament: str) -> dict[str, Any] | None:
        """Retry transient missing live books before declaring the volume unavailable.

        Only the transient 'no fresh in-play book' condition is retried. Authentication,
        entitlement, ambiguous-event, identity, and incomplete-runner-volume failures
        remain fail-closed and are not disguised by retries.
        """
        for attempt in range(1, SNAPSHOT_RETRIES + 1):
            result = self._snapshot_for_match_once(player_a, player_b, tournament)
            if result is not None:
                if attempt > 1:
                    print("ODDS_API_NET_TRANSIENT_BOOK_RECOVERED", player_a, player_b,
                          "attempt", attempt)
                return result
            reason = self.last_error
            if "No fresh, in-play Betfair Match Odds book matched both players." not in reason:
                return None
            if attempt == SNAPSHOT_RETRIES:
                print("ODDS_API_NET_TRANSIENT_BOOK_RETRIES_EXHAUSTED", player_a, player_b,
                      "attempts", SNAPSHOT_RETRIES, reason)
                # One bounded provider-side diagnosis after the normal snapshot
                # retries. This never supplies volume or relaxes identity/freshness
                # checks; it only distinguishes catalogue coverage from book failure.
                try:
                    from odds_api_betfair_diagnostics import diagnose_live_market
                    events = self._discover_events(player_a, player_b, tournament)
                    if len(events) == 1 and events[0].get("event_id"):
                        diagnose_live_market(
                            self, str(events[0]["event_id"]), player_a, player_b, tournament
                        )
                    else:
                        print("ODDS_API_NET_BETFAIR_DIAGNOSTIC_SKIPPED",
                              "event_resolution_not_unique", len(events))
                except Exception as diagnostic_error:
                    print("ODDS_API_NET_BETFAIR_DIAGNOSTIC_FAILED",
                          type(diagnostic_error).__name__, str(diagnostic_error)[:160])
                return None
            print("ODDS_API_NET_TRANSIENT_BOOK_RETRY", player_a, player_b,
                  "attempt", attempt + 1, "after_seconds", SNAPSHOT_RETRY_DELAY_SECONDS)
            time.sleep(SNAPSHOT_RETRY_DELAY_SECONDS)
        return None


def format_volume_snapshot(snapshot: dict[str, Any] | None, *, reason: str = "") -> str:
    """Display only published runner totals; never infer traded volume from liquidity."""
    if snapshot is None:
        return f"PLAYER VOLUMES: UNAVAILABLE ({reason or 'no unique, fresh live Betfair Match Odds runner-volume market'})"
    currency = str(snapshot.get("currency") or "GBP").upper()
    symbol = "£" if currency == "GBP" else f"{currency} "
    amount_a = float(snapshot["player_a_volume"])
    amount_b = float(snapshot["player_b_volume"])
    total = float(snapshot["total_match_volume"])
    return (
        f"{snapshot.get('player_a') or 'Player A'}\n{symbol}{amount_a:,.2f}\n"
        f"{snapshot.get('player_b') or 'Player B'}\n{symbol}{amount_b:,.2f}\n"
        f"TOTAL MATCH VOLUME: {symbol}{total:,.2f}"
    )
