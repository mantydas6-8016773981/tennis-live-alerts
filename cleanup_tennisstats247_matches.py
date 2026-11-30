"""Completed-match cleanup using TennisPrediction date results (Resource B)."""
from pathlib import Path

from match_processing import compile_match_outputs, load_resource_matches
from match_identity import normalize_name, same_tournament
from tennisprediction_source import fetch_matches, is_confirmed_finished\nfrom tennisexplorer_source import fetch_matches as fetch_tennisexplorer_matches, is_confirmed_finished as tennisexplorer_is_confirmed_finished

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


def _source_name_matches(wanted, source):
    source = " ".join(str(source or "").split())
    variants = {normalize_name(source)}
    words = source.split()
    if len(words) > 1:
        variants.add(normalize_name(" ".join(reversed(words))))
    return normalize_name(wanted) in variants


def fetch_verified_matches(watchlist):
    """Re-check full player identities and tournament after the source lookup."""
    found = fetch_matches(watchlist)
    grouped = {}
    for match_id, match in found:
        grouped.setdefault(match_id, []).append(match)
    verified = {}
    for row in watchlist:
        candidates = [
            match for match in grouped.get(row["match_id"], [])
            if same_tournament(row["tournament"], match.tournament_name)
            and (
                (_source_name_matches(row["p1"], match.player1)
                 and _source_name_matches(row["p2"], match.player2))
                or (_source_name_matches(row["p1"], match.player2)
                    and _source_name_matches(row["p2"], match.player1))
            )
        ]
        if len(candidates) != 1:
            print("KEEP NOT FOUND OR AMBIGUOUS:", row["line"], "| candidates:", len(candidates))
            continue
        verified[row["match_id"]] = candidates[0]
    print(source_label + " FULL-NAME/TOURNAMENT VERIFIED:", len(verified), "/", len(watchlist))
    return verified

def serialize_grouped(rows):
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
    print("RESOURCE: B (TENNISPREDICTION PRIMARY; TENNISEXPLORER FALLBACK COMPLETED-MATCH CLEANUP)")
    print("WATCHLIST BEFORE:", len(watchlist))
    print("FULL-NAME VERIFIED MATCHES:", len(verified))
    print("CONFIRMED FINISHED REMOVALS:", len(removed))
    for line, match in removed:
        print("REMOVE:", line, "|", match.status, "|", match.set_scores, "|", match.event_key)
    if removed:
        MASTER.write_text(serialize_grouped(kept), encoding="utf-8")
        compile_match_outputs(MASTER)
        print("APPLIED: uniquely matched, confirmed finished rows removed.")
    else:
        print("NO CHANGE: Matches.txt preserved.")


if __name__ == "__main__":
    main()
