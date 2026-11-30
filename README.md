# Tennis match intake, alerting and cleanup

## Master list and incoming archive

`Matches.txt` is the single authoritative match list. Each row uses:

`Full Player One | Full Player Two`

New lists are submitted through `NewMatches.txt`. Before validation or merging, the exact submitted text is archived under `incoming/batches/<sha256>.txt`. The archive is immutable/idempotent.

## Both resources use SkyFair

Resource A reads SkyFair's public Tennis In-Play board for live deciding-set alerts. Resource B reads SkyFair's public Result board for completed-match cleanup. No external API key is required.

## Resource A — deciding-set Telegram alerts

Resource A polls SkyFair's public In-Play page every 15 minutes. It parses only live rows in the Tennis section, matches shortened player labels conservatively against full names in Matches.txt, and alerts when a unique BO3 match is tied 1-1 with a visible current-set score. SkyFair's live rows do not include tournament labels, so the alert uses the tournament name from the master list. Grand Slam events are excluded conservatively because the board does not expose match format.

## Resource B — completed-match cleanup

Resource B fetches SkyFair's Result page for today and yesterday, filtered to tennis. It removes a watchlist row only when SkyFair publishes an explicit Winner record, both player names match the master pair, and that result maps uniquely to one master row. SkyFair's Result cards do not publish tournament names or full set scores; if the same player pair appears in multiple tournament groups, the result is ambiguous and the rows are retained. Missing, duplicate, invalid or ambiguous results are also retained. Results older than yesterday are not searched.

## Provider limitations

SkyFair's public pages are HTML rather than a documented API. Resource A runs every 15 minutes and is not an instant push feed. Resource B checks today's and yesterday's tennis result pages only. Both resources depend on SkyFair's page availability and its published coverage.

## Verification

A green workflow run proves the job completed, not that every match was found. Check logs for SkyFair live-board coverage, unique result matching, confirmed removals, and identical compiled master hashes. Both resources use separate input schemas but the same provider and master watchlist.
