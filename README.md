# Tennis match intake, alerting and cleanup

## Master list and incoming archive

\`Matches.txt\` is the single authoritative match list. Each row uses:

\`Full Player One | Full Player Two\`

New lists are submitted through \`NewMatches.txt\`. Before validation or merging, the exact submitted text is archived under \`incoming/batches/<sha256>.txt\`. The archive is immutable/idempotent.

## Match Processing: one master, two provider-specific inputs

`Matches.txt` is compiled into two distinct inputs with identical match identities and tournament groups:
- Resource A uses Live Tennis API for the live singles scoreboard.
- Resource B uses SportStatsAPI for completed results and conservative cleanup.

## Resource A — deciding-set Telegram alerts

`.github/workflows/tennis-alert.yml` polls Live Tennis API's free `GET /matches?status=live&draw=singles` endpoint every 20 minutes. It sends only for a uniquely identified BO3 match tied 1-1 with a visible third-set score. Add the free API key as the GitHub Actions secret `LIVETENNISAPI_KEY`. The free plan is documented as covering ATP, WTA, Challenger and ITF live scores, with 100 requests/day; actual matches found are reported in each run.

## Resource B — completed-match cleanup

`.github/workflows/cleanup-completed-matches.yml` uses SportStatsAPI's completed-results endpoint. It verifies both full player names and tournament and removes a row only when the final status, winner and score are complete and consistent. Missing, ambiguous or incomplete records are retained. Add the full API key as `SPORTSTATS_KEY`.

## Provider limitations

Live Tennis API's free plan provides live and upcoming matches, but completed-match history is a paid feature. SportStatsAPI remains Resource B because its free plan includes current-season fixtures, results and live scores, up to 15 minutes delayed. Both services have request limits. GitHub schedule timing also adds delay; this is not an instant push feed.

## Verification

A green workflow run proves the job completed, not that every match was found. Check the logs for provider match coverage, full-name verification, confirmed removals, and identical compiled master hashes. Resource A and Resource B use separate providers and separate input schemas, but both remain dependent on third-party website availability and GitHub schedule timing.
