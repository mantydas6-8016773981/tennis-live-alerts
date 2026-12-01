# Tennis match intake, alerting and cleanup

## Master list and incoming archive

`Matches.txt` is the single authoritative match list. Each row uses:

`Full Player One | Full Player Two`

New lists are submitted through `NewMatches.txt`. Before validation or merging, the exact submitted text is archived under `incoming/batches/<sha256>.txt`. The archive is immutable/idempotent.

## Resource A — SkyFair deciding-set Telegram alerts

Resource A polls SkyFair's public Tennis In-Play board every 5 minutes. It matches live rows conservatively against the full player names in `Matches.txt` and alerts when a unique BO3 match is tied 1-1 and a current third-set score is visible. The alert is sent once per master match/event. Grand Slam events are excluded conservatively when match format cannot be verified.

The live alert monitor uses SkyFair only; no second live-score provider is queried.

## Resource B — completed-match cleanup

Resource B uses TennisExplorer as its primary independent results source and SkyFair as a secondary source. A match is removed only after the adapter verifies a completed match, both players, tournament context where available, and a complete final score or an explicit unique SkyFair Winner record. Missing, duplicate, invalid or ambiguous results are retained.

## Intake and tournament identity

Every newly submitted match must include a tournament heading or a three-column tournament/player/player row. Tournament names are never guessed from player names. Legacy rows remain in the master list; tournament names are not backfilled from an external live-score provider.

## Provider limitations and verification

SkyFair's public pages are HTML rather than a documented API. Resource A runs every 5 minutes and is not an instant push feed. Resource B depends on TennisExplorer and SkyFair result coverage. A green workflow run proves the job completed, not that every match was found. Check logs for source health, unique match matching, confirmed removals, and identical compiled master hashes.
