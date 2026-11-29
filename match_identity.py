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


def parse_rows(lines, source_name="match list", reject_duplicates=True):
    """Validate rows and reject duplicate canonical player pairs."""
    rows = []
    for line_number, raw in enumerate(lines, start=1):
        line = str(raw).strip()
        if not line or line.startswith("#"):
            continue
        parsed = parse_watchlist_line(line)
        if parsed is None:
            raise ValueError(
                f"Invalid {source_name} row {line_number}: {line!r}. "
                f"Expected exactly one {WATCHLIST_DELIMITER!r} delimiter."
            )
        p1, p2 = parsed
        rows.append({"line": line, "p1": p1, "p2": p2, "key": pair_key(p1, p2)})
    keys = [row["key"] for row in rows]
    if reject_duplicates and len(keys) != len(set(keys)):
        raise ValueError(f"{source_name} contains duplicate player-pair entries.")
    return rows


def load_watchlist(path="Matches.txt"):
    """Load valid watchlist entries and fail closed on malformed nonblank rows."""
    with open(path, encoding="utf-8") as handle:
        rows = parse_rows(handle, source_name=str(path))
    if not rows:
        raise ValueError(f"{path} contains no valid match rows.")
    return rows


def merge_new_matches(existing_lines, incoming_lines):
    """Append unique incoming pairs; never replace or reorder existing watchlist rows."""
    existing = parse_rows(existing_lines, source_name="Matches.txt")
    incoming = parse_rows(
        incoming_lines, source_name="NewMatches.txt", reject_duplicates=False
    )
    seen = {row["key"] for row in existing}
    additions = []
    duplicates = 0
    for row in incoming:
        if row["key"] in seen:
            duplicates += 1
            continue
        additions.append(row)
        seen.add(row["key"])
    return existing, additions, duplicates


def same_match(p1, p2, q1, q2):
    """The only allowed cross-source match comparison rule."""
    wanted = pair_key(p1, p2)
    return wanted is not None and wanted == pair_key(q1, q2)
