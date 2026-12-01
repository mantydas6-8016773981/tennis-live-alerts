"""Completed-match cleanup using independent TennisExplorer and SkyFair results."""
from pathlib import Path

from match_identity import normalize_name
from match_processing import compile_match_outputs, load_resource_matches
from skyfair_source import fetch_recent_results, is_confirmed_finished_result, source_player_matches
from tennisexplorer_source import fetch_matches as fetch_tennisexplorer_matches, is_confirmed_finished as tennisexplorer_finished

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


def _name_matches(wanted, source):
    """Match full, reversed, surname-tail, and abbreviated provider labels."""
    wanted_norm = normalize_name(wanted)
    source_norm = normalize_name(source)
    if not wanted_norm or not source_norm:
        return False
    words = source_norm.split()
    variants = {source_norm}
    if len(words) > 1:
        variants.add(normalize_name(" ".join(reversed(words))))
    if wanted_norm in variants:
        return True
    return (
        source_player_matches(wanted_norm, source_norm)
        or source_player_matches(source_norm, wanted_norm)
    )


def _same_pair(row, result):
    return (
        (_name_matches(row["p1"], result.player1) and _name_matches(row["p2"], result.player2))
        or (_name_matches(row["p1"], result.player2) and _name_matches(row["p2"], result.player1))
    )


def fetch_verified_matches(watchlist):
    """SkyFair fallback: require a unique full player pair and explicit Winner record."""
    try:
        candidates = fetch_recent_results()
    except Exception as exc:
        # SkyFair is a fallback, not a reason to discard independent
        # TennisExplorer confirmations or fail the entire cleanup run.
        # No SkyFair-derived removals are allowed when its feed is unavailable.
        print("SKYFAIR RESULT FETCH FAILED; retaining unverified matches:", repr(exc))
        return {}
    assigned, ambiguous = {}, set()
    for result in candidates:
        owners = [row for row in watchlist if _same_pair(row, result)]
        if len(owners) == 1:
            assigned.setdefault(owners[0]["match_id"], []).append(result)
        elif len(owners) > 1:
            ambiguous.update(row["match_id"] for row in owners)
    verified = {}
    for row in watchlist:
        hits = assigned.get(row["match_id"], [])
        if row["match_id"] in ambiguous:
            print("SKYFAIR KEEP AMBIGUOUS PLAYER PAIR:", row["line"])
        elif len(hits) == 1 and is_confirmed_finished_result(hits[0]):
            verified[row["match_id"]] = hits[0]
            print("SKYFAIR WINNER VERIFIED:", row["line"], "|", hits[0].winner, "|", hits[0].result_date)
        else:
            print("SKYFAIR KEEP NOT FOUND/AMBIGUOUS:", row["line"], "| candidates:", len(hits))
    print("SKYFAIR RESULT CANDIDATES:", len(candidates))
    print("SKYFAIR UNIQUELY VERIFIED MASTER MATCHES:", len(verified))
    return verified


def fetch_tennisexplorer_verified_matches(watchlist):
    """Primary independent results check: full names, tournament and complete final score."""
    verified = {}
    try:
        candidates = fetch_tennisexplorer_matches(watchlist, days_back=7, future_days=1)
    except Exception as exc:
        print("TENNISEXPLORER FETCH FAILED; continuing with SkyFair fallback:", repr(exc))
        return verified
    for match_id, match in candidates:
        if tennisexplorer_finished(match):
            verified[match_id] = match
            print(
                "TENNISEXPLORER FINISHED VERIFIED:",
                match.player1, "vs", match.player2,
                "|", match.tournament_name,
                "|", ",".join(match.set_scores),
                "|", match.source_url,
            )
        else:
            print("TENNISEXPLORER REJECTED INCOMPLETE SCORE:", match.player1, "vs", match.player2)
    print("TENNISEXPLORER VERIFIED FINISHED MATCHES:", len(verified), "/", len(watchlist))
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

    # TennisExplorer is authoritative only after its adapter verifies the
    # complete score, both full player names, and tournament context.
    verified = fetch_tennisexplorer_verified_matches(watchlist)

    # SkyFair is a secondary source. It can remove only rows not already
    # verified by TennisExplorer, and only on an explicit unique Winner card.
    skyfair_verified = fetch_verified_matches(watchlist)
    for match_id, result in skyfair_verified.items():
        verified.setdefault(match_id, result)

    kept, removed = [], []
    for row in watchlist:
        result = verified.get(row["match_id"])
        if result is not None:
            removed.append((row["line"], result))
        else:
            kept.append(row)

    print("RESOURCE B PROVIDERS: TENNISEXPLORER + SKYFAIR")
    print("WATCHLIST BEFORE:", len(watchlist))
    print("FULL IDENTITY + TOURNAMENT + FINAL SCORE VERIFIED:", len(verified))
    print("CONFIRMED FINISHED REMOVALS:", len(removed))
    for line, result in removed:
        winner = getattr(result, "winner", "verified final score")
        scores = ",".join(getattr(result, "set_scores", ()))
        print("REMOVE:", line, "|", winner, "|", scores, "|", getattr(result, "source_url", getattr(result, "event_key", "")))

    if removed:
        MASTER.write_text(serialize_grouped(kept), encoding="utf-8")
        compile_match_outputs(MASTER)
        print("APPLIED: only uniquely verified completed matches removed.")
        print("FINAL MASTER MATCHES:", len(kept))
    else:
        print("NO CHANGE: no completed match met the verification rules; Matches.txt preserved.")


if __name__ == "__main__":
    main()
