"""Completed-match cleanup using TennisStats247 tournament records (Resource B)."""
from pathlib import Path

from match_processing import compile_match_outputs, load_resource_matches
from match_identity import pair_key, same_tournament
from tennisstats_source import fetch_board, is_confirmed_finished

MASTER = Path("Matches.txt")


def load_cleanup_watchlist():
    return [
        {
            "line": (item.get("tournament_name") + " | " if item.get("tournament_name") else "") + item["competitor_a"] + " | " + item["competitor_b"],
            "tournament": item.get("tournament_name", ""),
            "p1": item["competitor_a"],
            "p2": item["competitor_b"],
            "key": tuple(item["identity_key"]),
            "match_id": item["match_id"],
        }
        for item in load_resource_matches("cleanup")
    ]


def fetch_verified_matches(watchlist):
    """Use TennisStats247's full-name tournament records; fail closed on ambiguity."""
    wanted_pairs = {
        pair_key(row["p1"], row["p2"])
        for row in watchlist
    }
    wanted_pairs.discard(None)
    if not wanted_pairs:
        return {}

    source_matches = fetch_board(
        wanted_pairs=wanted_pairs,
        include_tournament_history=True,
    )
    verified = {}
    for row in watchlist:
        expected_pair = pair_key(row["p1"], row["p2"])
        candidates = [
            match for match in source_matches
            if pair_key(match.player1, match.player2) == expected_pair
            and same_tournament(row["tournament"], match.tournament_name)
        ]
        if len(candidates) != 1:
            print(
                "KEEP NOT FOUND OR NOT UNIQUELY VERIFIED:",
                row["line"], "| candidates:", len(candidates),
            )
            continue
        match = candidates[0]
        # pair_key compares complete normalized names, not initials. The
        # tournament record is the source of full names and final scores.
        if {
            pair_key(match.player1, match.player2),
        } != {expected_pair}:
            print("KEEP FULL-NAME MISMATCH:", row["line"])
            continue
        verified[row["match_id"]] = match

    print("TENNISSTATS247 TOURNAMENT RECORDS:", len(source_matches))
    print("TENNISSTATS247 FULL-NAME VERIFIED:", len(verified), "/", len(watchlist))
    return verified


def serialize_grouped(rows):
    """Rewrite retained matches without losing their tournament sections."""
    grouped = {}
    for row in rows:
        tournament = str(row.get("tournament") or "").strip()
        if not tournament:
            raise ValueError("Refusing to rewrite Matches.txt with an unlabeled match.")
        grouped.setdefault(tournament, []).append(row)
    lines = []
    for tournament in sorted(grouped, key=str.casefold):
        lines.append("=== " + tournament + " ===")
        for row in sorted(grouped[tournament], key=lambda item: (item["p1"].casefold(), item["p2"].casefold())):
            lines.append(row["p1"] + " | " + row["p2"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main():
    compile_match_outputs(MASTER)
    watchlist = load_cleanup_watchlist()
    if not watchlist:
        print("Resource B is empty; no cleanup required.")
        return

    verified = fetch_verified_matches(watchlist)
    kept, removed = [], []
    for row in watchlist:
        match = verified.get(row["match_id"])
        if match is not None and is_confirmed_finished(match):
            removed.append((row["line"], match))
        else:
            kept.append(row)
            if match is not None:
                print("KEEP NOT CONFIRMED FINISHED:", row["line"], "|", match.status, "|", match.set_scores)

    print("RESOURCE: B (TENNISSTATS247 COMPLETED-MATCH CLEANUP)")
    print("WATCHLIST BEFORE:", len(watchlist))
    print("FULL-NAME VERIFIED MATCHES:", len(verified))
    print("CONFIRMED FINISHED REMOVALS:", len(removed))
    for line, match in removed:
        print("REMOVE:", line, "|", match.status, "|", match.set_scores, "|", match.event_key)
    if removed:
        MASTER.write_text(serialize_grouped(kept), encoding="utf-8")
        compile_match_outputs(MASTER)
        print("APPLIED: uniquely matched, confirmed finished rows removed.")
        print("RESOURCE A AND RESOURCE B RECOMPILED FROM UPDATED MASTER.")
    else:
        print("NO CHANGE: Matches.txt preserved.")


if __name__ == "__main__":
    main()
