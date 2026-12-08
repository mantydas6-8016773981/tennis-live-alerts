"""Continuously cache Betfair tennis volume data for Skyfair247 trigger snapshots.

This deliberately uses REST rather than a second WebSocket connection:
the provider permits one concurrent WebSocket per API key, and cricket may
already own that connection. REST refreshes the live tennis board without
disturbing cricket; alerts read the latest cache, never an expired snapshot.
"""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
import time
import threading
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from match_identity import names_compatible, same_tournament

LIVEMAP_URL = "https://betfair-odds.com/betfair/v1/livemap"
MAX_CACHED_BOARD_AGE_SECONDS = 15.0

def _norm(value: Any) -> str:
    return " ".join(str(value or "").casefold().split())


def _zero_handicap(value: Any) -> bool:
    try:
        return float(value if value is not None else 0) == 0.0
    except (TypeError, ValueError):
        return False


def _valid_money(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= 0
    )


class BetfairTennisVolumeMonitor:
    """Continuously refresh the live tennis board for deciding-set alerts."""

    def __init__(
        self,
        api_key: str,
        *,
        timeout_seconds: float = 15.0,
    ):
        if not api_key or not api_key.strip():
            raise ValueError("A Betfair Odds API key is required.")
        self.api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_error = ""
        self._last_meta: dict[str, Any] = {}
        self._live_map: dict[str, Any] | None = None
        self._fetched_at_monotonic = 0.0

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error

    @property
    def last_meta(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._last_meta)

    def start(self, *, interval_seconds: float = 5.0) -> None:
        """Refresh Betfair independently so REST latency cannot delay Skyfair polling."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._refresh_loop,
            args=(max(1.0, float(interval_seconds)),),
            name="tennis-betfair-rest-refresh",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def _refresh_loop(self, interval_seconds: float) -> None:
        while not self._stop_event.is_set():
            self.refresh()
            self._stop_event.wait(interval_seconds)

    def _fetch_live_tennis_board(self) -> dict[str, Any]:
        query = urllib.parse.urlencode({"feed": "live", "sports": "tennis"})
        payload = None
        last_error = None
        # The provider documents both header aliases; use the same fallback as
        # the workflow entitlement probe, without ever logging the secret.
        for auth_header in ("x-portal-apikey", "x-api-key"):
            request = urllib.request.Request(
                f"{LIVEMAP_URL}?{query}",
                headers={auth_header: self.api_key, "Accept": "application/json"},
                method="GET",
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                last_error = f"Betfair REST returned HTTP {exc.code} using {auth_header}."
                # Try the alternate documented header only for auth/entitlement failures.
                if exc.code not in (401, 403):
                    raise RuntimeError(last_error) from exc
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                raise RuntimeError(
                    f"Betfair REST request failed: {type(exc).__name__}."
                ) from exc
        if payload is None:
            raise RuntimeError(last_error or "Betfair REST authentication failed.")

        if not isinstance(payload, dict):
            raise RuntimeError("Betfair REST returned an invalid response.")
        meta = payload.get("meta") or {}
        if not isinstance(meta, dict):
            raise RuntimeError("Betfair REST response has invalid freshness metadata.")
        with self._lock:
            self._last_meta = {
                "feed": meta.get("feed"),
                "stale": meta.get("stale"),
                "age_ms": meta.get("age_ms"),
                "event_count": meta.get("event_count"),
                "receivedAt": meta.get("receivedAt"),
            }
        if meta.get("stale") is True:
            raise RuntimeError("Betfair live tennis feed is marked stale.")
        age_ms = meta.get("age_ms")
        if not isinstance(age_ms, (int, float)) or isinstance(age_ms, bool):
            raise RuntimeError("Betfair response did not provide valid age_ms freshness.")
        if age_ms < 0:
            raise RuntimeError("Betfair response reported an invalid negative age_ms.")
        live_map = payload.get("liveMap")
        if not isinstance(live_map, dict):
            raise RuntimeError("Betfair REST response did not contain a liveMap.")
        self._last_error = ""
        return live_map

    def refresh(self) -> bool:
        """Continuously refresh the tennis board without opening another WebSocket."""
        try:
            live_map = self._fetch_live_tennis_board()
        except Exception as exc:
            with self._lock:
                self._live_map = None
                self._fetched_at_monotonic = 0.0
                self._last_error = str(exc)
            return False
        with self._lock:
            self._live_map = live_map
            self._fetched_at_monotonic = time.monotonic()
            self._last_error = ""
        return True

    def snapshot_for_match(
        self, player_a: str, player_b: str, tournament: str
    ) -> dict[str, Any] | None:
        """Return each player's own cumulative Match Odds runner matched total.

        The provider's `matched` field is Betfair's cumulative totalMatched
        for that runner. It is not a directional BACK/LAY split.
        """
        with self._lock:
            live_map = self._live_map
            if live_map is None:
                self._last_error = self._last_error or "Betfair tennis board has not been loaded"
                return None
            cache_age = time.monotonic() - self._fetched_at_monotonic
            if cache_age > MAX_CACHED_BOARD_AGE_SECONDS:
                self._last_error = f"Betfair tennis board cache is stale ({cache_age:.1f} seconds old)"
                return None

        wanted = {_norm(player_a), _norm(player_b)}
        candidates: list[tuple[str, dict[str, Any], list[dict[str, Any]]]] = []
        for event_id, event in live_map.items():
            if not isinstance(event, dict):
                continue
            if _norm(event.get("sport")) != "tennis":
                continue
            if not same_tournament(tournament, str(event.get("tournament") or "")):
                continue
            event_players = {_norm(event.get("team1")), _norm(event.get("team2"))}
            if event_players != wanted:
                continue
            markets = event.get("markets")
            if not isinstance(markets, list):
                continue
            match_odds = [
                row for row in markets
                if isinstance(row, dict)
                and (
                    _norm(row.get("marketType")) == "match_odds"
                    or _norm(row.get("name")) == "match odds"
                )
                and _zero_handicap(row.get("handicap"))
            ]
            if match_odds:
                candidates.append((str(event_id), event, match_odds))

        if len(candidates) != 1:
            self._last_error = (
                "no unique verified Betfair tennis event/Match Odds market "
                f"for {player_a} vs {player_b} ({len(candidates)} candidates)"
            )
            return None

        event_id, event, markets = candidates[0]
        if len(markets) != 2:
            self._last_error = (
                "Betfair Match Odds market did not contain exactly two runners "
                f"({len(markets)} found)"
            )
            return None

        totals: dict[str, float] = {}
        for row in markets:
            runner_name = _norm(row.get("runner"))
            matched = row.get("matched")
            if runner_name not in wanted or runner_name in totals:
                self._last_error = "Betfair Match Odds runner names were missing or ambiguous"
                return None
            if not _valid_money(matched):
                self._last_error = f"Betfair matched amount was invalid for runner {row.get('runner')}"
                return None
            totals[runner_name] = float(matched)

        if set(totals) != wanted:
            self._last_error = "Betfair Match Odds runners did not match both players exactly"
            return None

        player_a_volume = totals[_norm(player_a)]
        player_b_volume = totals[_norm(player_b)]
        self._last_error = ""
        return {
            "event_id": event_id,
            "player_a": player_a,
            "player_b": player_b,
            "player_a_volume": player_a_volume,
            "player_b_volume": player_b_volume,
            "total_match_volume": player_a_volume + player_b_volume,
            "currency": "GBP",
            "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "provider": "Betfair totalMatched per Match Odds runner",
        }


def format_volume_snapshot(snapshot: dict[str, Any] | None, *, reason: str = "") -> str:
    """Format aggregate per-player matched totals; never imply a BACK/LAY split."""
    if snapshot is None:
        detail = reason or "no unique, verified live Match Odds market for this match"
        return f"BETFAIR PLAYER VOLUMES: UNAVAILABLE ({detail})"

    player_a = str(snapshot.get("player_a") or "Player A")
    player_b = str(snapshot.get("player_b") or "Player B")
    currency = str(snapshot.get("currency") or "GBP")
    symbol = "£" if currency == "GBP" else f"{currency} "
    amount_a = float(snapshot["player_a_volume"])
    amount_b = float(snapshot["player_b_volume"])
    total = float(snapshot["total_match_volume"])
    captured = str(snapshot.get("captured_at") or "")
    return (
        f"PLAYER A VOLUME ({player_a}): {symbol}{amount_a:,.2f}\\n"
        f"PLAYER B VOLUME ({player_b}): {symbol}{amount_b:,.2f}\\n"
        f"TOTAL MATCH VOLUME: {symbol}{total:,.2f}"
        + (f"\\nBetfair updated: {captured}" if captured else "")
    )
