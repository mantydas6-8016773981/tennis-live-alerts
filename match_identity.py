"""One canonical match-identity implementation shared by all tennis sources."""
import re
import unicodedata


def normalize_name(value):
    """Normalize a full player name; never reduce it to initials or surname."""
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = value.encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.findall(r"[a-z0-9]+", value))


def pair_key(p1, p2):
    """Order-independent identity key based on both complete player names."""
    names = sorted((normalize_name(p1), normalize_name(p2)))
    if not all(names):
        return None
    return tuple(names)


def parse_watchlist_line(line):
    """Parse 'Player One - Player Two' without accepting incomplete identities."""
    parts = re.split(r"\s*-\s*", str(line or "").strip(), maxsplit=1)
    if len(parts) != 2 or not all(normalize_name(part) for part in parts):
        return None
    return parts[0].strip(), parts[1].strip()


def same_match(p1, p2, q1, q2):
    """The sole player-pair comparison rule used by every source."""
    wanted = pair_key(p1, p2)
    return wanted is not None and wanted == pair_key(q1, q2)
