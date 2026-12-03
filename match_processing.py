"""Compile the single master list into independent, tournament-aware provider inputs."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from match_identity import parse_rows

INCOMING = Path("incoming/batches")
ALERT_OUTPUT = Path("resource_a/deciding_set_matches.json")
CLEANUP_OUTPUT = Path("resource_b/completed_match_cleanup.json")
SCHEMA_VERSION = 2


def archive_incoming_batch(content: str) -> Path:
    raw = content.encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    destination = INCOMING / (digest + ".txt")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.read_bytes() != raw:
        raise RuntimeError("Incoming batch hash collision; refusing to overwrite archive.")
    if not destination.exists():
        destination.write_bytes(raw)
    return destination


def _match_id(row):
    identity = json.dumps(
        [row.get("tournament_key", ""), *row["key"]],
        ensure_ascii=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _tournament_groups(matches, player_a, player_b):
    """Build deterministic, complete tournament groups for either resource."""
    grouped = {}
    for item in matches:
        tournament = str(item.get("tournament_name") or "").strip()
        if not tournament:
            raise ValueError("Every master match must have a verified tournament before resource compilation.")
        group = grouped.setdefault(tournament, [])
        group.append(item["match_id"])
    return [
        {"tournament_name": tournament, "match_ids": sorted(ids)}
        for tournament, ids in sorted(grouped.items(), key=lambda pair: pair[0].casefold())
    ]


def compile_match_outputs(master_path="RetainedMatches.txt"):
    """Build distinct resource schemas with exactly the same master identities."""
    master = Path(master_path)
    if not master.exists():
        raise FileNotFoundError("RetainedMatches.txt is missing; refusing to compile empty outputs.")
    raw = master.read_bytes()
    rows = parse_rows(raw.decode("utf-8").splitlines(), source_name=str(master))
    unlabeled = [row for row in rows if not str(row.get("tournament") or "").strip()]
    if unlabeled:
        sample = "; ".join(row["p1"] + " vs " + row["p2"] for row in unlabeled[:5])
        raise ValueError(
            f"Refusing to compile resources: {len(unlabeled)} master matches lack tournament labels. "
            + sample
        )

    alert_matches, cleanup_matches = [], []
    for row in rows:
        match_id = _match_id(row)
        tournament = row["tournament"]
        alert_matches.append({
            "match_id": match_id,
            "tournament_name": tournament,
            "tournament_group": tournament,
            "tournament_key": row["tournament_key"],
            "player1": row["p1"],
            "player2": row["p2"],
            "identity_key": list(row["key"]),
            "provider": "skyfair247",
            "lookup": {
                "tournament_name": tournament,
                "require_tournament_match_when_provided": bool(tournament),
                "player_names": [row["p1"], row["p2"]],
                "require_unique_match": True,
            },
            "alert_rule": {
                "event": "bo3_final_winner",
                "terminal_set_scores": [[2, 0], [0, 2], [2, 1], [1, 2]],
                "one_set_each_is_not_final": True,
                "send_once_per_event": True,
            },
        })
        cleanup_matches.append({
            "match_id": match_id,
            "tournament_name": tournament,
            "tournament_group": tournament,
            "tournament_key": row["tournament_key"],
            "competitor_a": row["p1"],
            "competitor_b": row["p2"],
            "identity_key": list(row["key"]),
            "provider": "skyfair247",
            "lookup": {
                "tournament_name": tournament,
                "require_tournament_match_when_provided": bool(tournament),
                "competitor_names": [row["p1"], row["p2"]],
                "require_unique_match": True,
                "verify_full_names_on_results_board": True,
            },
            "removal_rule": {
                "explicit_winner_record_required": True,
                "winner_must_match_player_pair": True,
                "source": "resource_a_final_results",
                "source_publishes_tournament_name": True,
                "source_publishes_final_score": True,
                "ambiguous_or_missing_matches_must_be_kept": True,
            },
        })

    alert_ids = [
        (m["match_id"], m["tournament_key"], m["player1"], m["player2"], m["identity_key"])
        for m in alert_matches
    ]
    cleanup_ids = [
        (m["match_id"], m["tournament_key"], m["competitor_a"], m["competitor_b"], m["identity_key"])
        for m in cleanup_matches
    ]
    if alert_ids != cleanup_ids or len(set(x[0] for x in alert_ids)) != len(alert_ids):
        raise AssertionError("Resource outputs do not have identical, unique match coverage.")

    master_digest = hashlib.sha256(raw).hexdigest()
    ALERT_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    CLEANUP_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    alert_doc = {
        "schema_version": SCHEMA_VERSION,
        "resource": "deciding_set_alerts",
        "provider": "skyfair247",
        "master_sha256": master_digest,
        "match_count": len(alert_matches),
        "tournament_groups": _tournament_groups(alert_matches, "player1", "player2"),
        "matches": alert_matches,
    }
    cleanup_doc = {
        "schema_version": SCHEMA_VERSION,
        "resource": "completed_match_cleanup",
        "provider": "skyfair247",
        "master_sha256": master_digest,
        "match_count": len(cleanup_matches),
        "tournament_groups": _tournament_groups(cleanup_matches, "competitor_a", "competitor_b"),
        "matches": cleanup_matches,
    }
    for document in (alert_doc, cleanup_doc):
        if document["match_count"] != len(document["matches"]):
            raise AssertionError("Compiled output count mismatch.")
    ALERT_OUTPUT.write_text(json.dumps(alert_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    CLEANUP_OUTPUT.write_text(json.dumps(cleanup_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    specified = sum(bool(row["tournament"]) for row in rows)
    print("RETAINED WATCHLIST MATCHES:", len(rows))
    print("TOURNAMENT-LABELED MATCHES:", specified)
    print("UNLABELED MATCHES:", len(rows) - specified)
    print("TOURNAMENT GROUPS:", len(alert_doc["tournament_groups"]))
    print("RESOURCE A MATCHES:", len(alert_matches), "| PROVIDER: SKYFAIR247")
    print("RESOURCE B MATCHES:", len(cleanup_matches), "| PROVIDER: SKYFAIR247")
    print("IDENTICAL COVERAGE:", "PASS")
    print("MASTER SHA256:", master_digest)
    return alert_doc, cleanup_doc


def load_resource_matches(resource, master_path="RetainedMatches.txt"):
    path = ALERT_OUTPUT if resource == "alert" else CLEANUP_OUTPUT if resource == "cleanup" else None
    if path is None:
        raise ValueError("resource must be 'alert' or 'cleanup'")
    master = Path(master_path)
    if not master.exists():
        raise FileNotFoundError("RetainedMatches.txt is missing; refusing to use stale resource inputs.")
    raw = master.read_bytes()
    expected_digest = hashlib.sha256(raw).hexdigest()
    expected_rows = parse_rows(raw.decode("utf-8").splitlines(), source_name=str(master))
    expected = [
        (_match_id(row), row["tournament"], row["tournament_key"], row["p1"], row["p2"], list(row["key"]))
        for row in expected_rows
    ]

    def read_and_validate(output_path, expected_resource, expected_provider):
        document = json.loads(output_path.read_text(encoding="utf-8"))
        matches = document.get("matches")
        if document.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("Unsupported resource manifest schema; recompile from Matches.txt.")
        if document.get("resource") != expected_resource or document.get("provider") != expected_provider:
            raise ValueError("Resource manifest type/provider does not match its consumer.")
        if document.get("master_sha256") != expected_digest:
            raise ValueError("Resource manifest is stale: its master hash differs from Matches.txt.")
        if not isinstance(matches, list) or document.get("match_count") != len(matches):
            raise ValueError("Resource manifest count does not match its contents.")
        if len(matches) != len(expected):
            raise ValueError("Resource manifest does not cover every master match.")
        actual = []
        for item in matches:
            if expected_resource == "deciding_set_alerts":
                names = (item.get("player1"), item.get("player2"))
            else:
                names = (item.get("competitor_a"), item.get("competitor_b"))
            actual.append((
                item.get("match_id"), item.get("tournament_name") or "",
                item.get("tournament_key") or "", names[0], names[1], item.get("identity_key"),
            ))
            if item.get("provider") != expected_provider:
                raise ValueError("Compiled match row has the wrong provider.")
            if item.get("lookup", {}).get("tournament_name", "") != (item.get("tournament_name") or ""):
                raise ValueError("Compiled tournament lookup does not match its master identity.")
        if actual != expected:
            raise ValueError("Resource manifest identities/order differ from RetainedMatches.txt.")
        return document

    a = read_and_validate(ALERT_OUTPUT, "deciding_set_alerts", "skyfair247")
    b = read_and_validate(CLEANUP_OUTPUT, "completed_match_cleanup", "skyfair247")
    if a["master_sha256"] != b["master_sha256"] or [
        (m["match_id"], m["identity_key"], m.get("tournament_key", "")) for m in a["matches"]
    ] != [
        (m["match_id"], m["identity_key"], m.get("tournament_key", "")) for m in b["matches"]
    ]:
        raise ValueError("Resource A and Resource B do not have identical match coverage.")
    selected = a if resource == "alert" else b
    return selected["matches"]


if __name__ == "__main__":
    compile_match_outputs()
