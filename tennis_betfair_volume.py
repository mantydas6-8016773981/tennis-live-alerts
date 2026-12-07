"""Independent Betfair tennis runner-volume snapshot for Skyfair247 alerts.

Uses the same runner-level matched-volume semantics as cricket_monitor:
each runner's own cumulative matched amount; market total is Player A + Player B.
No market-level total is split or inferred.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import math
import threading
import time
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from match_identity import names_compatible, same_tournament

WS_URL = "wss://betfair-odds.com/betfair/v1/stream"
LOG = logging.getLogger("tennis-betfair-volume")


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
    """Maintains a live Betfair tennis book in a background WebSocket thread."""

    def __init__(self, api_key: str, *, max_frame_age_seconds: float = 45.0):
        if not api_key or not api_key.strip():
            raise ValueError("A Betfair Odds API key is required.")
        self.api_key = api_key.strip()
        self.max_frame_age_seconds = max_frame_age_seconds
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._book: dict[str, dict[str, Any]] = {}
        self._snapshot_seq_by_feed: dict[str, Any] = {}
        self._last_frame = 0.0
        self._last_error = ""
        self._authenticated = False

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._thread_main, name="betfair-tennis-volume", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def wait_for_initial_frame(self, timeout: float = 8.0) -> bool:
        """Wait briefly for the initial subscription snapshot; never block indefinitely."""
        deadline = time.monotonic() + max(0.0, timeout)
        while time.monotonic() < deadline:
            with self._lock:
                if self._authenticated and self._last_frame:
                    return True
            if self._stop.wait(0.1):
                break
        return False

    @property
    def last_error(self) -> str:
        with self._lock:
            return self._last_error

    def _thread_main(self) -> None:
        delay = 2
        while not self._stop.is_set():
            try:
                asyncio.run(self._socket_session())
                if not self._stop.is_set():
                    raise RuntimeError("Betfair tennis WebSocket closed.")
            except Exception as exc:
                with self._lock:
                    self._last_error = str(exc)
                    self._authenticated = False
                LOG.warning("Betfair tennis volume stream disconnected: %s", exc)
                self._stop.wait(delay)
                delay = min(delay * 2, 60)
            else:
                delay = 2

    async def _socket_session(self) -> None:
        import websockets

        # Reconnects always begin with a clean book; do not carry stale runner values.
        with self._lock:
            self._book.clear()
            self._snapshot_seq_by_feed.clear()
            self._last_frame = 0.0
            self._authenticated = False

        async with websockets.connect(
            WS_URL, open_timeout=15, close_timeout=5,
            ping_interval=20, ping_timeout=20, max_size=32 * 1024 * 1024,
        ) as ws:
            await ws.send(json.dumps({
                "action": "authenticate", "apiKey": self.api_key
            }))
            async for raw in ws:
                if self._stop.is_set():
                    return
                frame = json.loads(raw)
                kind = frame.get("type")
                if kind == "authenticated":
                    capabilities = set(frame.get("capabilities") or [])
                    required = {"ws_live", "ws_prematch"}
                    if frame.get("ws_addon") is not True or not required.issubset(capabilities):
                        raise RuntimeError(
                            "Betfair account needs live and prematch WebSocket entitlements."
                        )
                    with self._lock:
                        self._authenticated = True
                        self._last_error = ""
                    await ws.send(json.dumps({
                        "action": "subscribe",
                        "feeds": ["live", "prematch"],
                        "sports": ["tennis"],
                        "mode": "delta",
                    }))
                elif kind == "subscribed":
                    LOG.info("BETFAIR_TENNIS_WS_SUBSCRIBED feed=%s", frame.get("feed"))
                elif kind == "snapshot":
                    self.apply_snapshot(frame)
                elif kind == "delta":
                    self.apply_delta(frame)
                elif kind == "ping":
                    with self._lock:
                        self._last_frame = time.monotonic()
                    await ws.send(json.dumps({"action": "pong"}))
                elif kind == "stale":
                    raise RuntimeError("Betfair provider marked tennis stream stale.")
                elif kind == "error":
                    raise RuntimeError(
                        f"Betfair provider error: {frame.get('code')} {frame.get('message')}"
                    )

    @staticmethod
    def _event_key(feed: str, event_id: str) -> str:
        return f"{feed}:{event_id}"

    @staticmethod
    def _row_key(row: dict) -> tuple[str, str, str]:
        return (
            str(row.get("marketId")),
            str(row.get("runnerId")),
            str(row.get("handicap", 0)),
        )

    def apply_snapshot(self, frame: dict) -> None:
        feed = str(frame.get("feed") or "live")
        seq = frame.get("seq")
        with self._lock:
            previous_seq = self._snapshot_seq_by_feed.get(feed)
            if seq is None or previous_seq != seq:
                prefix = f"{feed}:"
                for key in [key for key in self._book if key.startswith(prefix)]:
                    self._book.pop(key, None)
            self._snapshot_seq_by_feed[feed] = seq
            for event_id, raw in (frame.get("liveMap") or {}).items():
                if not isinstance(raw, dict):
                    continue
                rows = {
                    self._row_key(row): row
                    for row in (raw.get("markets") or [])
                    if isinstance(row, dict)
                }
                self._book[self._event_key(feed, str(event_id))] = {
                    "feed": feed, "event_id": str(event_id),
                    "head": {
                        key: raw.get(key) for key in
                        ("team1", "team2", "sport", "tournament", "openTimestamp")
                    },
                    "rows": rows,
                    "statuses": {},
                }
            self._last_frame = time.monotonic()

    def apply_delta(self, frame: dict) -> None:
        feed = str(frame.get("feed") or "live")
        with self._lock:
            for event_id in frame.get("removed") or []:
                self._book.pop(self._event_key(feed, str(event_id)), None)
            for event_id, patch in (frame.get("events") or {}).items():
                key = self._event_key(feed, str(event_id))
                if patch.get("new"):
                    event = {
                        "feed": feed, "event_id": str(event_id), "head": patch.get("head") or {},
                        "rows": {}, "statuses": {},
                    }
                    self._book[key] = event
                else:
                    event = self._book.setdefault(key, {
                        "feed": feed, "event_id": str(event_id), "head": {}, "rows": {}, "statuses": {},
                    })
                if patch.get("head"):
                    event["head"].update(patch["head"])
                for row in patch.get("rows") or []:
                    if isinstance(row, dict):
                        event["rows"][self._row_key(row)] = row
                for removed in patch.get("removedRows") or []:
                    parts = str(removed).split()
                    if len(parts) == 3:
                        event["rows"].pop((parts[0], parts[1], parts[2]), None)
                market_ids = {
                    str(row.get("marketId")) for row in patch.get("rows") or []
                    if isinstance(row, dict) and row.get("marketId") is not None
                }
                market_ids.update(
                    str(str(item).split()[0])
                    for item in patch.get("removedRows") or [] if str(item).split()
                )
                if patch.get("status") is not None:
                    for market_id in market_ids:
                        event["statuses"][market_id] = str(patch["status"]).upper()
            self._last_frame = time.monotonic()

    def snapshot_for_match(
        self, player_a: str, player_b: str, tournament: str
    ) -> dict[str, Any] | None:
        """Return one uniquely matched, OPEN live Match Odds market; otherwise None."""
        now = time.monotonic()
        with self._lock:
            if not self._authenticated:
                return None
            if not self._last_frame or now - self._last_frame > self.max_frame_age_seconds:
                return None
            events = copy.deepcopy(list(self._book.values()))

        matches = []
        for event in events:
            head = event["head"]
            if event["feed"] != "live" or _norm(head.get("sport")) != "tennis":
                continue
            if not same_tournament(tournament, head.get("tournament") or ""):
                continue
            if not (
                names_compatible(player_a, head.get("team1"))
                and names_compatible(player_b, head.get("team2"))
                or names_compatible(player_a, head.get("team2"))
                and names_compatible(player_b, head.get("team1"))
            ):
                continue

            grouped: dict[str, list[dict]] = {}
            for row in event["rows"].values():
                if row.get("marketType") == "MATCH_ODDS" and _zero_handicap(row.get("handicap", 0)):
                    grouped.setdefault(str(row.get("marketId")), []).append(row)

            for market_id, rows in grouped.items():
                if len(rows) != 2 or event["statuses"].get(market_id) != "OPEN":
                    continue
                mapped: dict[str, dict] = {}
                for row in rows:
                    runner = str(row.get("runner") or "")
                    if names_compatible(player_a, runner):
                        key = "a"
                    elif names_compatible(player_b, runner):
                        key = "b"
                    else:
                        mapped = {}
                        break
                    if key in mapped:
                        mapped = {}
                        break
                    mapped[key] = row
                if set(mapped) != {"a", "b"}:
                    continue
                va, vb = mapped["a"].get("matched"), mapped["b"].get("matched")
                if not (_valid_money(va) and _valid_money(vb)):
                    continue
                matches.append({
                    "player_a": player_a, "player_b": player_b,
                    "volume_a": float(va), "volume_b": float(vb),
                    "total_market_volume": float(va) + float(vb),
                    "currency": "GBP", "market_id": market_id,
                    "event_id": event["event_id"],
                    "tournament": str(head.get("tournament") or ""),
                    "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                })

        return matches[0] if len(matches) == 1 else None


def format_volume_snapshot(snapshot: dict[str, Any] | None, *, reason: str = "") -> str:
    if snapshot is None:
        detail = reason or "no unique, verified live Betfair Match Odds market"
        return f"BETFAIR VOLUME SNAPSHOT: UNAVAILABLE ({detail})"
    a, b = snapshot["player_a"], snapshot["player_b"]
    va, vb = snapshot["volume_a"], snapshot["volume_b"]
    total = snapshot["total_market_volume"]
    captured = datetime.fromisoformat(snapshot["captured_at"]).astimezone(
        ZoneInfo("Asia/Kolkata")
    ).strftime("%d %b %Y, %I:%M:%S %p IST")
    return (
        "BETFAIR VOLUME SNAPSHOT (at deciding-set alert)\n"
        f"{a} Matched: £{va:,.2f}\n"
        f"{b} Matched: £{vb:,.2f}\n"
        f"TOTAL MARKET VOLUME (A + B): £{total:,.2f}\n"
        f"Volume captured: {captured}"
    )
