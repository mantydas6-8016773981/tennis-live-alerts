# Tennis match intake, alerting and cleanup

## Master list and incoming archive

\`Matches.txt\` is the single authoritative match list. Each row uses:

\`Full Player One | Full Player Two\`

New lists are submitted through \`NewMatches.txt\`. Before validation or merging, the exact submitted text is archived under \`incoming/batches/<sha256>.txt\`. The archive is immutable/idempotent.

## Match Processing: one master, two provider-specific inputs

\`match_processing.py\` compiles the master list into two distinct schemas:

- \`resource_a/deciding_set_matches.json\`: Resource A's alert-specific input, with TennisStats247 as its provider.
- \`resource_b/completed_match_cleanup.json\`: Resource B's cleanup-specific input, with TennisExplorer as its provider.

Both outputs retain identical ordered match IDs, identities, counts and master SHA-256. Each consumer validates its own provider field and the shared master hash before processing.

## Resource A — deciding-set Telegram alerts

\`.github/workflows/tennis-alert.yml\` polls TennisStats247 every five minutes, with five one-minute checks per run. It sends only for a uniquely identified BO3 match tied 1-1 with a visible third-set score. Telegram delivery must receive an affirmative API response. The provider's current coverage is not guaranteed to include every watchlist match.

## Resource B — completed-match cleanup

\`.github/workflows/cleanup-completed-matches.yml\` polls TennisExplorer results every 15 minutes. Its adapter first locates candidate rows using abbreviated player names, then opens the match-detail page and verifies both full player names against the exact watchlist pair. It removes a row only when the match-detail page exposes a complete, consistent final score. Missing, ambiguous, incomplete or mismatched records are retained.

## Provider limitations

The provider probe confirmed that TennisExplorer returned an accessible results page with structured match tables and match-detail links. Flashscore returned HTTP 200 but no server-rendered match tables in the probe, so it was not selected. TennisExplorer's adapter is conservative and will retain matches it cannot uniquely identify; coverage must be measured in the live cleanup logs before claiming all matches are covered.

## Verification

A green workflow run proves the job completed, not that every match was found. Check the logs for provider match coverage, full-name verification, confirmed removals, and identical compiled master hashes. Resource A and Resource B use separate providers and separate input schemas, but both remain dependent on third-party website availability and GitHub schedule timing.
