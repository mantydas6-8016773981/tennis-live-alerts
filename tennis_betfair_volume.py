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


def _traded_lay_liability(row: dict[str, Any]) -> float | None:
    """Return matched lay liability from Betfair EX_TRADED price/size points.

    Betfair's traded ladder reports matched stake by price. The lay-side
    liability is the sum of price * matched stake. This is not laySize or
    layLadder, which are still-available offers. The current third-party
    livemap does not document this field; accept only an explicit ladder.
    """
    ladder = row.get("tradedVolume")
    if ladder is None:
        ladder = row.get("traded")
    if ladder is None:
        ladder = row.get("trd")
    if not isinstance(ladder, list):
        return None
    total = 0.0
    for point in ladder:
        if isinstance(point, dict):
            price, size = point.get("price"), point.get("size")
        elif isinstance(point, (list, tuple)) and len(point) == 2:
            price, size = point
        else:
            return None
        if not (_valid_money(price) and _valid_money(size)) or float(price) <= 0:
            return None
        total += float(price) * float(size)
    return total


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
        request = urllib.request.Request(
            f"{LIVEMAP_URL}?{query}",
            headers={
                "x-portal-apikey": self.api_key,
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # Do not include request headers or the API key in diagnostics.
            raise RuntimeError(f"Betfair REST returned HTTP {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Betfair REST request failed: {type(exc).__name__}."
            ) from exc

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
        # age_ms is time since the last market change, not board-snapshot age.
        # A quiet market can legitimately have a high age_ms while meta.stale is false.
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
        """Return exactly one verified market from a recent cached board, or None."""
        with self._lock:
            live_map = self._live_map
            fetched_at = self._fetched_at_monotonic
            last_meta = dict(self._last_meta)
            if live_map is None:
                self._last_error = self._last_error or "Betfair tennis board has not been loaded yet"
                return None
            cache_age = time.monotonic() - fetched_at
            if cache_age > MAX_CACHED_BOARD_AGE_SECONDS:
                self._last_error = f"Betfair tennis board cache is stale ({cache_age:.1f} seconds old)"
                return None
        try:
            matches: list[dict[str, Any]] = []
            missing_traded_ladder = False
            for event_id, event in live_map.items():
                if not isinstance(event, dict) or _norm(event.get("sport")) != "tennis":
                    continue
                event_tournament = event.get("tournament") or ""
                if not same_tournament(tournament, event_tournament):
                    continue
                team1, team2 = event.get("team1"), event.get("team2")
                direct = names_compatible(player_a, team1) and names_compatible(player_b, team2)
                reverse = names_compatible(player_a, team2) and names_compatible(player_b, team1)
                if not (direct or reverse):
                    continue

                grouped: dict[str, list[dict[str, Any]]] = {}
                for row in event.get("markets") or []:
                    if (
                        isinstance(row, dict)
                        and row.get("marketType") == "MATCH_ODDS"
                        and _zero_handicap(row.get("handicap", 0))
                    ):
                        grouped.setdefault(str(row.get("marketId")), []).append(row)

                for market_id, rows in grouped.items():
                    # A tennis Match Odds market must contain exactly these two runners.
                    if len(rows) != 2:
                        continue
                    mapped: dict[str, dict[str, Any]] = {}
                    for row in rows:
                        runner_name = str(row.get("runner") or "")
                        if names_compatible(player_a, runner_name):
                            runner_key = "a"
                        elif names_compatible(player_b, runner_name):
                            runner_key = "b"
                        else:
                            mapped = {}
                            break
                        if runner_key in mapped:
                            mapped = {}
                            break
                        mapped[runner_key] = row
                    if set(mapped) != {"a", "b"}:
                        continue

                    backed_a = mapped["a"].get("matched")
                    backed_b = mapped["b"].get("matched")
                    layed_a = _traded_lay_liability(mapped["a"])
                    layed_b = _traded_lay_liability(mapped["b"])
                    # The user's cross-runner formula needs true matched-side
                    # data. Available backSize/laySize must never be substituted.
                    if not (
                        _valid_money(backed_a) and _valid_money(backed_b)
                        and layed_a is not None and layed_b is not None
                    ):
                        missing_traded_ladder = True
                        continue
                    volume_a = float(backed_a) + float(layed_b)
                    volume_b = float(backed_b) + float(layed_a)
                    matches.append({
                        "player_a": player_a,
                        "player_b": player_b,
                        "backed_a": float(backed_a),
                        "layed_a": float(layed_a),
                        "backed_b": float(backed_b),
                        "layed_b": float(layed_b),
                        "volume_a": volume_a,
                        "volume_b": volume_b,
                        "total_market_volume": volume_a + volume_b,
                        "currency": "GBP",
                        "market_id": market_id,
                        "event_id": str(event_id),
                        "tournament": str(event_tournament),
                        "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "source_received_at": last_meta.get("receivedAt"),
                        "source_age_ms": last_meta.get("age_ms"),
                    })

            if len(matches) != 1:
                reason = (
                    "Betfair feed lacks the EX_TRADED tradedVolume ladder needed to calculate "
                    "matched lay liability; refusing to substitute available liquidity."
                    if not matches and missing_traded_ladder
                    else "no verified live Match Odds market matched this player pair and tournament"
                    if not matches
                    else "multiple Betfair markets matched; refusing an ambiguous volume snapshot"
                )
                self._last_error = reason
                return None
            return matches[0]
        except Exception as exc:
            self._last_error = str(exc)
            return None


def format_volume_snapshot(snapshot: dict[str, Any] | None, *, reason: str = "") -> str:
    if snapshot is None:
        detail = reason or "no unique, fresh Betfair live Match Odds market"
        return f"BETFAIR VOLUME SNAPSHOT: UNAVAILABLE ({detail})"
    a, b = snapshot["player_a"], snapshot["player_b"]
    va, vb = snapshot["volume_a"], snapshot["volume_b"]
    total = snapshot["total_market_volume"]
    captured = datetime.fromisoformat(snapshot["captured_at"]).astimezone(
        ZoneInfo("Asia/Kolkata")
    ).strftime("%d %b %Y, %I:%M:%S %p IST")
    return (
        "BETFAIR MATCH VOLUME\n"
        f"Player A Volume ({a}): £{va:,.2f}\n"
        f"Player B Volume ({b}): £{vb:,.2f}\n"
        f"TOTAL MATCH VOLUME: £{total:,.2f}\n"
        f"Updated: {captured}"
    )
