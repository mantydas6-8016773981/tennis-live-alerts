"""Read native Betfair Match Odds runner matched volume for Skyfair alerts.

Skyfair247 remains the sole deciding-set trigger. This adapter reads only the
provider's explicit runner-level `matched` field; it never treats available
BACK/LAY offers as matched volume or derives directional side totals.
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

from match_identity import names_compatible, normalize_name, normalize_tournament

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


def _tournament_circuit(value: Any) -> str | None:
    """Identify only explicit ATP/WTA circuit labels; do not infer from city names."""
    tokens = set(normalize_tournament(value).split())
    if "wta" in tokens:
        return "wta"
    if "atp" in tokens or "challenger" in tokens:
        return "atp"
    return None


def _tournament_conflicts(requested: Any, provider: Any) -> bool:
    """Reject a clear men's/women's tour contradiction; unknown labels remain neutral."""
    left = _tournament_circuit(requested)
    right = _tournament_circuit(provider)
    return left is not None and right is not None and left != right


def _provider_name_matches(requested: Any, provider: Any) -> bool:
    """Match abbreviated provider labels without allowing surname-only matches.

    Some Betfair live-board labels shorten first names to initials/short prefixes
    and may omit a middle name. Require a compatible first-name prefix plus the
    provider's complete remaining token sequence to match the requested name's
    suffix. Surname tokens must be exact or a >=4-character prefix match.
    """
    if names_compatible(requested, provider):
        return True

    wanted = normalize_name(requested).split()
    source = normalize_name(provider).split()
    if len(wanted) < 2 or len(source) < 2:
        return False

    first_ok = (
        wanted[0].startswith(source[0])
        if len(source[0]) <= len(wanted[0])
        else source[0].startswith(wanted[0])
    )
    if not first_ok:
        return False

    wanted_tail = wanted[1:]
    source_tail = source[1:]
    if len(source_tail) > len(wanted_tail):
        return False
    wanted_suffix = wanted_tail[-len(source_tail):]
    for requested_token, source_token in zip(wanted_suffix, source_tail):
        if requested_token == source_token:
            continue
        if min(len(requested_token), len(source_token)) < 4:
            return False
        if not (
            requested_token.startswith(source_token)
            or source_token.startswith(requested_token)
        ):
            return False
    return True


class BetfairTennisVolumeMonitor:
    """Continuously refresh Betfair's live tennis board over REST."""

    def __init__(self, api_key: str, *, timeout_seconds: float = 15.0):
        if not api_key or not api_key.strip():
            raise ValueError("A Betfair live-data provider API key is required.")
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

    def _fetch_live_tennis_board(self) -> dict[str, Any]:
        query = urllib.parse.urlencode({"feed": "live", "sports": "tennis"})
        request = urllib.request.Request(
            f"{LIVEMAP_URL}?{query}",
            headers={
                "x-portal-apikey": self.api_key,
                "Accept": "application/json",
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # Never include request headers or the API key in diagnostics.
            raise RuntimeError(f"Betfair live-data REST returned HTTP {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                f"Betfair live-data REST request failed: {type(exc).__name__}."
            ) from exc

        if not isinstance(payload, dict):
            raise RuntimeError("Betfair live-data REST returned an invalid response.")
        meta = payload.get("meta") or {}
        if not isinstance(meta, dict):
            raise RuntimeError("Betfair live-data response has invalid freshness metadata.")

        age_ms = meta.get("age_ms")
        safe_meta = {
            "feed": meta.get("feed"),
            "stale": meta.get("stale"),
            "age_ms": age_ms,
            "event_count": meta.get("event_count"),
            "receivedAt": meta.get("receivedAt"),
        }
        with self._lock:
            self._last_meta = safe_meta

        if meta.get("stale") is True:
            raise RuntimeError("Betfair live tennis feed is marked stale.")
        if not isinstance(age_ms, (int, float)) or isinstance(age_ms, bool) or age_ms < 0:
            raise RuntimeError("Betfair live-data response did not provide valid age_ms freshness.")
        live_map = payload.get("liveMap")
        if not isinstance(live_map, dict):
            raise RuntimeError("Betfair live-data response did not contain a liveMap.")
        return live_map

    def refresh(self) -> bool:
        """Refresh and atomically replace the board; discard stale data on failure."""
        try:
            live_map = self._fetch_live_tennis_board()
        except Exception as exc:
            with self._lock:
                self._live_map = None
                self._fetched_at_monotonic = 0.0
                self._last_error = str(exc)
            print("BETFAIR_TENNIS_VOLUME_REFRESH_FAILED", type(exc).__name__, str(exc)[:180])
            return False

        with self._lock:
            self._live_map = live_map
            self._fetched_at_monotonic = time.monotonic()
            self._last_error = ""
        print("BETFAIR_TENNIS_VOLUME_REFRESH", json.dumps(self.last_meta, sort_keys=True))
        return True

    def start(self, *, interval_seconds: float = 5.0) -> None:
        """Refresh in the background so provider latency never delays Skyfair polling."""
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

    def _refresh_loop(self, interval_seconds: float) -> None:
        while not self._stop_event.wait(interval_seconds):
            self.refresh()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def snapshot_for_match(
        self, player_a: str, player_b: str, tournament: str
    ) -> dict[str, Any] | None:
        """Return one exact, fresh Match Odds snapshot with runner matched totals."""
        with self._lock:
            live_map = self._live_map
            fetched_at = self._fetched_at_monotonic
            meta = dict(self._last_meta)
            if live_map is None:
                self._last_error = self._last_error or "Betfair live tennis board has not been loaded."
                return None
            cache_age = time.monotonic() - fetched_at
            if cache_age > MAX_CACHED_BOARD_AGE_SECONDS:
                self._last_error = f"Betfair tennis board cache is stale ({cache_age:.1f} seconds old)."
                return None

        matches: list[dict[str, Any]] = []
        missing_runner_volume = False
        for event_id, event in live_map.items():
            if not isinstance(event, dict) or _norm(event.get("sport")) != "tennis":
                continue
            event_tournament = str(event.get("tournament") or "")
            # Tournament labels are not stable across data vendors. Use both
            # player identities as the primary event key, but reject explicit
            # ATP/WTA contradictions and later require one unique live market
            # across the entire tennis board.
            if _tournament_conflicts(tournament, event_tournament):
                continue
            team1, team2 = event.get("team1"), event.get("team2")
            direct = _provider_name_matches(player_a, team1) and _provider_name_matches(player_b, team2)
            reverse = _provider_name_matches(player_a, team2) and _provider_name_matches(player_b, team1)
            if not (direct or reverse):
                continue

            grouped: dict[str, list[dict[str, Any]]] = {}
            for row in event.get("markets") or []:
                if isinstance(row, dict):
                    market_type = str(row.get("marketType") or "").strip().upper()
                    market_name = _norm(row.get("name"))
                    # Some provider rows omit marketType while retaining the
                    # canonical display name. Accept that fallback only when
                    # the structured type is absent; never override a different
                    # explicit marketType such as SET_WINNER or CORRECT_SCORE.
                    is_match_odds = (
                        market_type == "MATCH_ODDS"
                        or (not market_type and market_name == "match odds")
                    )
                    if not is_match_odds or not _zero_handicap(row.get("handicap", 0)):
                        continue
                    market_id = str(row.get("marketId") or "").strip()
                    if market_id:
                        grouped.setdefault(market_id, []).append(row)

            for market_id, rows in grouped.items():
                # A tennis Match Odds book normally has two participant rows.
                # Some provider snapshots can retain an additional structural
                # row (for example a draw/placeholder). Betfair sortPriority is
                # the authoritative participant order: 1 = event team1, 2 =
                # event team2. Select exactly one of each and ignore unrelated
                # priorities; never add a third runner to either player's total.
                participant_rows = rows
                priorities: dict[int, dict[str, Any]] = {}
                for row in rows:
                    priority = row.get("sortPriority")
                    if (
                        isinstance(priority, bool)
                        or not isinstance(priority, (int, float))
                        or int(priority) != priority
                        or int(priority) not in (1, 2)
                        or int(priority) in priorities
                    ):
                        continue
                    priorities[int(priority)] = row
                if set(priorities) == {1, 2}:
                    participant_rows = [priorities[1], priorities[2]]
                elif len(rows) != 2:
                    continue

                mapped: dict[str, dict[str, Any]] = {}
                for row in participant_rows:
                    runner = str(row.get("runner") or "")
                    if _provider_name_matches(player_a, runner):
                        key = "a"
                    elif _provider_name_matches(player_b, runner):
                        key = "b"
                    else:
                        mapped = {}
                        break
                    if key in mapped:
                        mapped = {}
                        break
                    mapped[key] = row

                # Betfair's Match Odds sortPriority is structural: 1 = event
                # participant A and 2 = participant B (a third draw runner is
                # not expected for tennis). Some feeds abbreviate runner labels
                # more aggressively than the event head. If the event pair has
                # already matched uniquely, use this documented ordering only
                # when the market contains exactly those two distinct runners.
                if set(mapped) != {"a", "b"}:
                    # Confirm any recognisable runner label agrees with the
                    # event's participant order before relying on sortPriority.
                    if set(priorities) != {1, 2}:
                        continue
                    expected_a_priority = 1 if direct else 2
                    expected_b_priority = 2 if direct else 1
                    row_a = priorities[expected_a_priority]
                    row_b = priorities[expected_b_priority]
                    runner_a = str(row_a.get("runner") or "")
                    runner_b = str(row_b.get("runner") or "")
                    if (
                        (_provider_name_matches(player_b, runner_a))
                        or (_provider_name_matches(player_a, runner_b))
                    ):
                        continue
                    mapped = {"a": row_a, "b": row_b}

                if set(mapped) != {"a", "b"}:
                    continue

                matched_a = mapped["a"].get("matched")
                matched_b = mapped["b"].get("matched")
                volume_available = _valid_money(matched_a) and _valid_money(matched_b)
                if not volume_available:
                    missing_runner_volume = True
                    amount_a = amount_b = None
                else:
                    amount_a, amount_b = float(matched_a), float(matched_b)

                matches.append({
                    "player_a": player_a,
                    "player_b": player_b,
                    "player_a_volume": amount_a,
                    "player_b_volume": amount_b,
                    "total_match_volume": amount_a + amount_b if volume_available else None,
                    "currency": str(event.get("currency") or "GBP").upper(),
                    "market_id": market_id,
                    "event_id": str(event_id),
                    "tournament": event_tournament,
                    "captured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "provider": "Betfair live Match Odds runner matched",
                    "source_received_at": meta.get("receivedAt"),
                    "source_age_ms": meta.get("age_ms"),
                    "_volume_available": volume_available,
                })

        # Player-pair identity is the cross-vendor primary key. Accept a
        # provider tournament-label mismatch only when that pair resolves to
        # exactly one live Match Odds market across the full tennis board.
        # Duplicate events/markets remain ambiguous and are rejected.
        candidates = matches
        if len(candidates) != 1:
            if not candidates and missing_runner_volume:
                reason = "Betfair Match Odds was found, but explicit runner-level matched amounts were missing."
            elif not candidates:
                reason = "No exact live Betfair Match Odds market matched both players."
            else:
                reason = "Multiple Betfair Match Odds markets matched; refusing an ambiguous volume snapshot."
            # Safe, compact diagnostics: enough to identify a provider schema or
            # participant-mapping mismatch without logging prices, credentials,
            # or the complete live board.
            diagnostics = []
            for event_id, event in live_map.items():
                if not isinstance(event, dict) or _norm(event.get("sport")) != "tennis":
                    continue
                t1, t2 = event.get("team1"), event.get("team2")
                direct_pair = _provider_name_matches(player_a, t1) and _provider_name_matches(player_b, t2)
                reverse_pair = _provider_name_matches(player_a, t2) and _provider_name_matches(player_b, t1)
                if not (direct_pair or reverse_pair):
                    continue
                market_rows = []
                for row in event.get("markets") or []:
                    if not isinstance(row, dict):
                        continue
                    if str(row.get("marketType") or "").strip().upper() == "MATCH_ODDS" or _norm(row.get("name")) == "match odds":
                        market_rows.append({
                            "market_id": row.get("marketId"),
                            "market_type": row.get("marketType"),
                            "runner": row.get("runner"),
                            "sort_priority": row.get("sortPriority"),
                            "handicap": row.get("handicap"),
                            "matched_present": "matched" in row,
                        })
                diagnostics.append({
                    "event_id": str(event_id),
                    "team1": t1, "team2": t2,
                    "tournament": event.get("tournament"),
                    "pair_order": "direct" if direct_pair else "reverse",
                    "match_odds_rows": market_rows[:8],
                })
            print("BETFAIR_TENNIS_MATCH_DIAGNOSTIC", json.dumps({
                "requested_players": [player_a, player_b],
                "requested_tournament": tournament,
                "candidate_events": diagnostics[:5],
                "reason": reason,
            }, ensure_ascii=False, sort_keys=True, default=str))
            with self._lock:
                self._last_error = reason
            return None

        selected = candidates[0]
        if not selected["_volume_available"]:
            with self._lock:
                self._last_error = "Betfair Match Odds was found, but explicit runner-level matched amounts were missing."
            return None

        selected.pop("_volume_available", None)
        print("BETFAIR_TENNIS_MATCH_VOLUME_MATCHED", json.dumps({
            "event_id": selected.get("event_id"),
            "market_id": selected.get("market_id"),
            "player_a": player_a,
            "player_b": player_b,
            "player_a_volume": selected.get("player_a_volume"),
            "player_b_volume": selected.get("player_b_volume"),
            "currency": selected.get("currency"),
        }, ensure_ascii=False, sort_keys=True))
        with self._lock:
            self._last_error = ""
        return selected


def format_volume_snapshot(snapshot: dict[str, Any] | None, *, reason: str = "") -> str:
    """Display only provider-published runner matched totals."""
    if snapshot is None:
        detail = reason or "no unique, fresh Betfair Match Odds runner-volume market"
        return f"PLAYER VOLUMES: UNAVAILABLE ({detail})"
    player_a = str(snapshot.get("player_a") or "Player A")
    player_b = str(snapshot.get("player_b") or "Player B")
    currency = str(snapshot.get("currency") or "GBP").upper()
    symbol = "£" if currency == "GBP" else f"{currency} "
    amount_a = float(snapshot["player_a_volume"])
    amount_b = float(snapshot["player_b_volume"])
    total = float(snapshot["total_match_volume"])
    captured = str(snapshot.get("captured_at") or "")
    return (
        f"{player_a}\n{symbol}{amount_a:,.2f}\n"
        f"{player_b}\n{symbol}{amount_b:,.2f}\n"
        f"TOTAL MATCH VOLUME: {symbol}{total:,.2f}"
    )
