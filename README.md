# Tennis match intake, alerting and cleanup

## Master list and incoming archive

`Matches.txt` is the single authoritative match list. Each row uses:

`Full Player One | Full Player Two`

New lists are submitted through `NewMatches.txt`. Before validation or merging, the exact submitted text is archived under `incoming/batches/<sha256>.txt`. This archive is immutable/idempotent: retrying the same batch does not create duplicates or overwrite a different batch.

Intake is source-neutral. It validates player-pair syntax and identity, skips reversed duplicates, and appends new matches without requiring TennisStats247 (or any live-score provider) to be available. Invalid batches remain in the inbox and in the archive; the master list is not changed.

## Match Processing: one master, two compiled outputs

`match_processing.py` reads only `Matches.txt` and produces:

- `resource_a/deciding_set_matches.json`: Resource A's alert-specific schema, including canonical match ID, player lookup fields, deciding-set trigger policy, and one-alert policy.
- `resource_b/completed_match_cleanup.json`: Resource B's cleanup-specific schema, including canonical match ID, competitor lookup fields, and conservative completion/removal policy.

The schemas are intentionally different because the resources have different jobs. Before writing either output, the compiler verifies that both contain exactly the same ordered canonical match IDs and player identities. Each output includes the same master SHA-256 and match count. Duplicate or malformed master rows fail closed.

The resource files are generated artifacts; do not edit them manually. Resource A and Resource B recompile their own input from `Matches.txt` before running. Resource B recompiles both outputs after any confirmed removal.

## Resource A — deciding-set Telegram alerts

`.github/workflows/tennis-alert.yml` runs every five minutes (GitHub may delay scheduled starts). It reads Resource A's compiled input and sends a Telegram message only when a uniquely identified BO3 match is tied 1-1 and a live third-set score is visible. Explicit BO5 matches are excluded. Alert history prevents repeat notifications for the same provider event.

## Resource B — completed-match cleanup

`.github/workflows/cleanup-completed-matches.yml` runs every 15 minutes (GitHub may delay scheduled starts). It reads Resource B's separately compiled input. It removes a row only when exactly one source match is identified and the source confirms finished status with a complete, internally consistent final score. Missing or ambiguous matches are retained.

The intake and cleanup workflows share a writer lock so they cannot modify `Matches.txt` concurrently. Resource A is read-only with respect to the master list.

## Important source limitation — not yet provider-independent

The **intake and compilation layer no longer depends on TennisStats247**. However, the current live-score adapter used by both Resource A and Resource B is still `tennisstats_source.py` (TennisStats247). Therefore, the two automation roles and their compiled inputs are now separated, but independent provider redundancy has **not** yet been achieved.

A second provider must be validated for the user's actual match mix, especially ITF/Challenger singles, live third-set scores, and reliable completed results. A free API that only covers top-tier ATP/WTA, or has a daily request cap incompatible with the polling schedule, is not a safe replacement. Do not claim the system is provider-independent until the second adapter passes real-match coverage and parser tests.

## Verification

A green GitHub Actions run proves only that the workflow completed. It does not prove that every match was found or that a real Telegram deciding-set alert was delivered. Logs must report identical Resource A/B match counts and hashes, source coverage, and confirmed Telegram delivery separately.
