# Tennis match intake, alerting and cleanup

## Master list and incoming archive

\`Matches.txt\` is the single authoritative match list. Each row uses:

\`Full Player One | Full Player Two\`

New lists are submitted through \`NewMatches.txt\`. Before validation or merging, the exact submitted text is archived under \`incoming/batches/<sha256>.txt\`. The archive is immutable/idempotent.

## Match Processing: one master, two provider-specific inputs

`Matches.txt` is compiled into two distinct inputs with identical match identities and tournament groups:
- Resource A uses SkyFair for the live singles scoreboard.
- Resource B uses SportStatsAPI for completed results and conservative cleanup.

## Resource A — deciding-set Telegram alerts

Resource A reads SkyFair's public In-Play page every 15 minutes. It parses only live rows in the Tennis section, matches shortened player labels conservatively against full names in Matches.txt, and alerts when a unique BO3 match is tied 1-1 with a visible current-set score. SkyFair's list rows do not include tournament labels, so the alert uses the tournament name from the master list. Grand Slam events are excluded conservatively because the board does not expose match format. No SkyFair API key is required.

## Resource B — completed-match cleanup

Resource B uses SportStatsAPI's completed-results endpoint. It verifies both full player names and tournament and removes a row only when final status, winner and score are complete and consistent. Missing, ambiguous or incomplete records are retained. The GitHub Actions secret SPORTSTATS_KEY must contain the complete API key without Bearer, quotes, spaces or placeholder ellipses. The current saved secret is malformed, so Resource B cannot run until it is replaced.

## Provider limitations

SkyFair's public in-play page is HTML rather than a documented API. It is accessible from GitHub Actions in the latest probe, but it may omit events or abbreviated names; unmatched or ambiguous watchlist rows are not alerted. GitHub's 15-minute schedule is not an instant push feed. SkyFair's result page returned no completed tennis rows in the last check, so it is not being used for Resource B. SportStatsAPI remains the cleanup source, pending a valid secret.

## Verification

A green workflow run proves the job completed, not that every match was found. Check the logs for provider match coverage, full-name verification, confirmed removals, and identical compiled master hashes. Resource A and Resource B use separate providers and separate input schemas, but both remain dependent on third-party website availability and GitHub schedule timing.
