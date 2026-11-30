"""Compile the master watchlist into two independent resource-specific inputs."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from match_identity import parse_rows

INCOMING = Path("incoming/batches")
ALERT_OUTPUT = Path("resource_a/deciding_set_matches.json")
CLEANUP_OUTPUT = Path("resource_b/completed_match_cleanup.json")
SCHEMA_VERSION = 1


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
    identity = json.dumps(list(row["key"]), ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def compile_match_outputs(master_path="Matches.txt"):
    """Build separate provider-specific schemas with identical canonical match coverage."""
    master = Path(master_path)
    if not master.exists():
        raise FileNotFoundError("Matches.txt is missing; refusing to compile empty outputs.")
    raw = master.read_bytes()
    rows = parse_rows(raw.decode("utf-8").splitlines(), source_name=str(master))
    if not rows:
        raise ValueError("Matches.txt contains no valid matches; outputs were not replaced.")

    alert_matches, cleanup_matches = [], []
    for row in rows:
        match_id = _match_id(row)
        alert_matches.append({
            "match_id": match_id,
            "player1": row["p1"],
            "player2": row["p2"],
            "identity_key": list(row["key"]),
            "provider": "tennisstats247",
            "lookup": {"player_names": [row["p1"], row["p2"]], "require_unique_match": True},
            "alert_rule": {
                "event": "bo3_deciding_set_started",
                "sets_won": [1, 1],
                "third_set_score_must_be_visible": True,
                "send_once_per_event": True,
            },
        })
        cleanup_matches.append({
            "match_id": match_id,
            "competitor_a": row["p1"],
            "competitor_b": row["p2"],
            "identity_key": list(row["key"]),
            "provider": "tennisexplorer",
            "lookup": {"competitor_names": [row["p1"], row["p2"]], "require_unique_match": True,
                       "verify_full_names_on_match_detail": True},
            "removal_rule": {
                "status_must_be_finished": True,
                "final_score_must_be_complete_and_consistent": True,
                "ambiguous_or_missing_matches_must_be_kept": True,
            },
        })

    alert_ids = [(m["match_id"], m["player1"], m["player2"]) for m in alert_matches]
    cleanup_ids = [(m["match_id"], m["competitor_a"], m["competitor_b"]) for m in cleanup_matches]
    if alert_ids != cleanup_ids or len(set(x[0] for x in alert_ids)) != len(alert_ids):
        raise AssertionError("Resource outputs do not have identical, unique match coverage.")

    master_digest = hashlib.sha256(raw).hexdigest()
    ALERT_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    CLEANUP_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    alert_doc = {
        "schema_version": SCHEMA_VERSION,
        "resource": "deciding_set_alerts",
        "provider": "tennisstats247",
        "master_sha256": master_digest,
        "match_count": len(alert_matches),
        "matches": alert_matches,
    }
    cleanup_doc = {
        "schema_version": SCHEMA_VERSION,
        "resource": "completed_match_cleanup",
        "provider": "tennisexplorer",
        "master_sha256": master_digest,
        "match_count": len(cleanup_matches),
        "matches": cleanup_matches,
    }
    for document in (alert_doc, cleanup_doc):
        if document["match_count"] != len(document["matches"]):
            raise AssertionError("Compiled output count mismatch.")
    ALERT_OUTPUT.write_text(json.dumps(alert_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    CLEANUP_OUTPUT.write_text(json.dumps(cleanup_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("MASTER MATCHES:", len(rows))
    print("RESOURCE A MATCHES:", len(alert_matches), "| PROVIDER: TENNISSTATS247")
    print("RESOURCE B MATCHES:", len(cleanup_matches), "| PROVIDER: TENNISEXPLORER")
    print("IDENTICAL COVERAGE:", "PASS")
    print("MASTER SHA256:", master_digest)
    return alert_doc, cleanup_doc


def load_resource_matches(resource, master_path="Matches.txt"):
    path = ALERT_OUTPUT if resource == "alert" else CLEANUP_OUTPUT if resource == "cleanup" else None
    if path is None:
        raise ValueError("resource must be 'alert' or 'cleanup'")
    master = Path(master_path)
    if not master.exists():
        raise FileNotFoundError("Matches.txt is missing; refusing to use stale resource inputs.")
    raw = master.read_bytes()
    expected_digest = hashlib.sha256(raw).hexdigest()
    expected_rows = parse_rows(raw.decode("utf-8").splitlines(), source_name=str(master))
    expected = [(_match_id(row), row["p1"], row["p2"], list(row["key"])) for row in expected_rows]

    def read_and_validate(output_path, expected_resource, expected_provider):
        document = json.loads(output_path.read_text(encoding="utf-8"))
        matches = document.get("matches")
        if document.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("Unsupported resource manifest schema.")
        if document.get("resource") != expected_resource:
            raise ValueError("Resource manifest type does not match its consumer.")
        if document.get("provider") != expected_provider:
            raise ValueError("Resource manifest provider does not match its consumer.")
        if document.get("master_sha256") != expected_digest:
            raise ValueError("Resource manifest is stale: its master hash differs from Matches.txt.")
        if not isinstance(matches, list) or document.get("match_count") != len(matches):
            raise ValueError("Resource manifest count does not match its contents.")
        if len(matches) != len(expected):
            raise ValueError("Resource manifest does not cover every master match.")
        actual = []
        for item in matches:
            if expected_resource == "deciding_set_alerts":
                actual.append((item.get("match_id"), item.get("player1"), item.get("player2"), item.get("identity_key")))
                if item.get("provider") != expected_provider:
                    raise ValueError("Resource A match row has the wrong provider.")
            else:
                actual.append((item.get("match_id"), item.get("competitor_a"), item.get("competitor_b"), item.get("identity_key")))
                if item.get("provider") != expected_provider:
                    raise ValueError("Resource B match row has the wrong provider.")
        if actual != expected:
            raise ValueError("Resource manifest match identities/order differ from Matches.txt.")
        return document

    a = read_and_validate(ALERT_OUTPUT, "deciding_set_alerts", "tennisstats247")
    b = read_and_validate(CLEANUP_OUTPUT, "completed_match_cleanup", "tennisexplorer")
    if a["master_sha256"] != b["master_sha256"] or [
        (m["match_id"], m["identity_key"]) for m in a["matches"]
    ] != [
        (m["match_id"], m["identity_key"]) for m in b["matches"]
    ]:
        raise ValueError("Resource A and Resource B do not have identical match coverage.")
    selected = a if resource == "alert" else b
    return selected["matches"]
