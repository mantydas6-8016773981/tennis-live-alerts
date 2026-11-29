"""Canonical identity rules shared by the tennis watchlist and every source."""
import json
import re
import unicodedata
from pathlib import Path


_ALIAS_PATH = Path(__file__).with_name("source_name_aliases.json")
with _ALIAS_PATH.open(encoding="utf-8") as _handle:
    _SOURCE_ALIASES_RAW = json.load(_handle)


def _normalize_raw(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = value.encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.findall(r"[a-z0-9]+", value))


SOURCE_NAME_ALIASES = {
    _normalize_raw(alias): _normalize_raw(canonical)
    for alias, canonical in _SOURCE_ALIASES_RAW.items()
}

WATCHLIST_DELIMITER = " | "


def normalize_name(value):
    """Normalize a complete name and apply only explicitly listed source aliases."""
    normalized = _normalize_raw(value)
    return SOURCE_NAME_ALIASES.get(normalized, normalized)

def pair_key(p1, p2):
    """Order-independent key made from both complete normalized player names."""
    names = sorted((normalize_name(p1), normalize_name(p2)))
    if not all(names) or names[0] == names[1]:
        return None
    return tuple(names)


def parse_watchlist_line(line):
    """Parse the unambiguous format: Full Player One | Full Player Two."""
    value = str(line or "").strip()
    if value.count(WATCHLIST_DELIMITER) != 1:
        return None
    p1, p2 = (part.strip() for part in value.split(WATCHLIST_DELIMITER, 1))
    if not normalize_name(p1) or not normalize_name(p2):
        return None
    if pair_key(p1, p2) is None:
        return None
    return p1, p2


def load_watchlist(path="Matches.txt"):
    """Load valid watchlist entries and fail closed on malformed nonblank rows."""
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line_number, raw in enumerate(handle, start=1):
            line = raw.strip()
            if not line:
                continue
            parsed = parse_watchlist_line(line)
            if parsed is None:
                raise ValueError(
                    f"Invalid watchlist row {line_number}: {line!r}. "
                    f"Expected exactly one {WATCHLIST_DELIMITER!r} delimiter."
                )
            rows.append({"line": line, "p1": parsed[0], "p2": parsed[1],
                         "key": pair_key(*parsed)})
    if not rows:
        raise ValueError("Matches.txt contains no valid match rows.")
    keys = [row["key"] for row in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("Matches.txt contains duplicate player-pair entries.")
    return rows


def same_match(p1, p2, q1, q2):
    """The only allowed cross-source match comparison rule."""
    wanted = pair_key(p1, p2)
    return wanted is not None and wanted == pair_key(q1, q2)
