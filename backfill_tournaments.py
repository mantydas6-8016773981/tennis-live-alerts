"""Backfill legacy master rows only from unique TennisStats247 tournament evidence."""
from pathlib import Path

from match_identity import load_watchlist, pair_key
from match_processing import compile_match_outputs
from tennisstats_source import fetch_board

MASTER = Path("Matches.txt")


def serialize_grouped(rows):
    lines = []
    active = None
    for row in rows:
        tournament = row["tournament"]
        if tournament != active:
            lines.append("=== " + tournament + " ===")
            active = tournament
        lines.append(row["p1"] + " | " + row["p2"])
    return "\n".join(lines) + "\n"


def backfill():
    rows = load_watchlist(MASTER)
    missing = [row for row in rows if not row["tournament"]]
    if not missing:
        print("TOURNAMENT BACKFILL: nothing to do; every master row is labeled.")
        return 0, 0

    source_matches = fetch_board(
        wanted_pairs={row["key"] for row in missing},
        include_tournament_history=True,
    )
    by_pair = {}
    for match in source_matches:
        key = pair_key(match.player1, match.player2)
        tournament = str(getattr(match, "tournament_name", "") or "").strip()
        if key and tournament:
            by_pair.setdefault(key, {})[tournament] = match

    updated = 0
    unresolved = []
    for row in rows:
        if row["tournament"]:
            continue
        candidates = by_pair.get(row["key"], {})
        if len(candidates) == 1:
            row["tournament"] = next(iter(candidates))
            updated += 1
            print("BACKFILLED:", row["tournament"], "|", row["p1"], "|", row["p2"])
        else:
            unresolved.append(row)
            print(
                "UNRESOLVED:",
                row["p1"], "|", row["p2"],
                "| unique tournament candidates:", len(candidates),
            )

    if updated:
        # All rows are emitted under real, source-proven tournament headings.
        MASTER.write_text(serialize_grouped(rows), encoding="utf-8")
    print("TOURNAMENT BACKFILL UPDATED:", updated)
    print("TOURNAMENT BACKFILL UNRESOLVED:", len(unresolved))
    return updated, len(unresolved)


if __name__ == "__main__":
    updated, unresolved = backfill()
    if updated:
        compile_match_outputs(MASTER)
    if unresolved:
        print("WARNING: unresolved rows were preserved without fabricated tournament labels.")
