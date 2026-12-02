"""Strict Skyfair247 snapshot reader. No network requests are made here."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import re
from pathlib import Path
from match_identity import normalize_tournament, pair_key

SKYFAIR_FEED = Path("skyfair_board.txt")
VALID_STATUSES = {
    "active": "active", "scheduled": "active", "upcoming": "active",
    "live": "live", "in_play": "live", "in-play": "live",
    "deciding": "deciding_set", "deciding_set": "deciding_set",
    "finished": "finished", "settled": "finished", "completed": "finished",
    "ended": "finished", "ft": "finished",
}
SET_PAIR_RE = re.compile(r"^(\d+)\s*-\s*(\d+)$")

@dataclass(frozen=True)
class SkyfairMatch:
    player1: str
    player2: str
    status: str
    sets: tuple[int, int] | None
    set_scores: tuple[str, ...]
    tournament_name: str
    event_key: str

def _parse_sets_tuple(raw_sets):
    raw = str(raw_sets or "").strip()
    if not raw:
        return None
    match = SET_PAIR_RE.fullmatch(raw)
    if not match:
        raise ValueError(f"Invalid sets value {raw!r}; expected '1-1'.")
    values = tuple(map(int, match.groups()))
    if max(values) > 2:
        raise ValueError(f"Invalid best-of-three set count {raw!r}.")
    return values

def _parse_set_scores(raw_scores):
    raw = str(raw_scores or "").strip()
    if not raw:
        return ()
    items = [part.strip() for part in raw.replace("|", ",").split(",")]
    if any(not item for item in items):
        raise ValueError(f"Invalid empty set score in {raw!r}.")
    normalized = []
    for item in items:
        match = SET_PAIR_RE.fullmatch(item)
        if not match:
            raise ValueError(f"Invalid set score {item!r}; expected '6-4'.")
        normalized.append(f"{int(match.group(1))}-{int(match.group(2))}")
    if len(normalized) > 3:
        raise ValueError("Best-of-three snapshot cannot contain more than three set scores.")
    return tuple(normalized)

def _stable_event_key(tournament, p1, p2):
    pair = pair_key(p1, p2)
    if pair is None:
        raise ValueError("Invalid or identical player names.")
    identity = "|".join(("skyfair247", normalize_tournament(tournament), *pair))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()

def parse_skyfair_lines(lines):
    """Parse: P1 | P2 | status | sets | set scores | tournament."""
    matches, seen = [], set()
    for line_number, raw in enumerate(lines, start=1):
        line = str(raw).strip()
        if not line or line.startswith("#"):
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) not in (2, 3, 4, 5, 6) or not parts[0] or not parts[1]:
            raise ValueError(f"Invalid skyfair_board.txt row {line_number}: expected six-column snapshot format.")
        p1, p2 = parts[:2]
        if pair_key(p1, p2) is None:
            raise ValueError(f"Invalid player pair on skyfair_board.txt row {line_number}.")
        raw_status = parts[2].lower() if len(parts) >= 3 else ""
        status = VALID_STATUSES.get(raw_status or "active")
        if status is None:
            raise ValueError(f"Unknown status {raw_status!r} on skyfair_board.txt row {line_number}.")
        sets = _parse_sets_tuple(parts[3]) if len(parts) >= 4 else None
        set_scores = _parse_set_scores(parts[4]) if len(parts) >= 5 else ()
        tournament = parts[5].strip() if len(parts) >= 6 else ""
        if not tournament:
            raise ValueError(f"Missing tournament on skyfair_board.txt row {line_number}.")
        if sets is not None and set_scores and len(set_scores) < sum(sets):
            raise ValueError(f"Set-score count conflicts with sets value on row {line_number}.")
        key = _stable_event_key(tournament, p1, p2)
        if key in seen:
            raise ValueError(f"Duplicate tournament/player pair on skyfair_board.txt row {line_number}.")
        seen.add(key)
        matches.append(SkyfairMatch(p1, p2, status, sets, set_scores, tournament, key))
    return matches

def fetch_board(feed_path=SKYFAIR_FEED, wanted_pairs=None, include_tournament_history=False):
    """Read only the supplied local snapshot. Missing input is a hard error."""
    feed_path = Path(feed_path)
    if not feed_path.is_file():
        raise FileNotFoundError(f"{feed_path} is missing; refusing to treat it as an empty/finished board.")
    matches = parse_skyfair_lines(feed_path.read_text(encoding="utf-8").splitlines())
    if wanted_pairs is None:
        return matches
    return [m for m in matches if pair_key(m.player1, m.player2) in wanted_pairs]

def is_deciding_set_started(match):
    if match.status == "deciding_set":
        return match.sets in (None, (1, 1)) and (not match.set_scores or len(match.set_scores) >= 2)
    if match.status != "live" or match.sets != (1, 1) or len(match.set_scores) != 3:
        return False
    third = SET_PAIR_RE.fullmatch(match.set_scores[2])
    return bool(third and (int(third.group(1)) > 0 or int(third.group(2)) > 0))

def is_confirmed_finished(match):
    return match.status == "finished"
