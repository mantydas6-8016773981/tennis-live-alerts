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
        """Refuse to label aggregate runner totals as directional BACK/LAY volume.

        This provider exposes totalMatched per runner, not matched BACK and
        matched LAY separately. Available-to-back/lay sizes are resting liquidity,
        not executed volume, so they cannot be substituted for the requested formula.
        """
        with self._lock:
            if self._live_map is None:
                self._last_error = self._last_error or "Betfair tennis board has not been loaded"
                return None
            cache_age = time.monotonic() - self._fetched_at_monotonic
            if cache_age > MAX_CACHED_BOARD_AGE_SECONDS:
                self._last_error = f"Betfair tennis board cache is stale ({cache_age:.1f} seconds old)"
                return None
        self._last_error = (
            "Exact BACK/LAY matched split unavailable: provider supplies only "
            "aggregate totalMatched per runner, not directional matched BACK and LAY"
        )
        return None


def format_volume_snapshot(snapshot: dict[str, Any] | None, *, reason: str = "") -> str:
    if snapshot is None:
        detail = reason or "exact directional BACK/LAY matched volume is not supplied by the data source"
        return f"EXACT PLAYER BACK/LAY VOLUME: UNAVAILABLE ({detail})"
    a, b = snapshot["player_a"], snapshot["player_b"]
    va, vb = snapshot["volume_a"], snapshot["volume_b"]
    total = snapshot["total_market_volume"]
    captured = datetime.fromisoformat(snapshot["captured_at"]).astimezone(
        ZoneInfo("Asia/Kolkata")
    ).strftime("%d %b %Y, %I:%M:%S %p IST")
    return (
        "BETFAIR LIVE VOLUME (latest snapshot)\n"
        f"{a} Volume: £{va:,.2f}\n"
        f"{b} Volume: £{vb:,.2f}\n"
        f"TOTAL MARKET VOLUME (A + B): £{total:,.2f}\n"
        f"Volume captured: {captured}"
    )
