# Skyfair247 full-feed tennis Telegram alerts

## Monitoring mode

No manual match list is required. Resource A reads the latest Skyfair247 all-events tennis feed and evaluates every valid event returned by that feed. It does not filter matches through `Matches.txt`, `RetainedMatches.txt`, or a Resource B manifest.

Source endpoint:

`https://sky.api247.live/api8/getskyfairallevents/2`

The feed adapter validates player names, tournament identity, score format, and current-board date. The monitoring count is the number of valid matches in the latest successful provider snapshot. It is a feed count, not a count of matches manually selected by the user.

## Alert rule

Send one Telegram notification only when all of these conditions are met:

- The match is best-of-three and the set score is exactly 1–1.
- The third set has started.
- The current third-set game score is exactly 0–0.

Do not alert for 1–1 between sets, a third set already underway (for example 1–0 or 4–0), a completed match, malformed/unknown scores, or any other set score.

Alert identity is derived from the tournament and both player names. The event is recorded in persistent state after Telegram accepts the alert. If Telegram delivery outcome is ambiguous, the event is consumed rather than automatically resent, preventing duplicate alerts.

## Continuous monitoring and limitations

Resource A runs a chained GitHub Actions monitoring cycle. Each cycle polls the feed repeatedly for 220 seconds at a 10-second interval, then queues the next cycle. A five-minute scheduled workflow is the recovery watchdog if a chained run fails or is delayed.

This is continuous best-effort monitoring, not a guaranteed always-on service. GitHub Actions queue/startup delays, workflow dispatch delays, upstream feed update latency, outages, and Telegram delivery can create gaps. It cannot guarantee an exact ten-second or one-minute alert SLA.

The adapter currently uses the Skyfair247 all-events endpoint. Monitoring every valid row returned by this endpoint does not independently prove that the endpoint contains every competition or every match shown anywhere on the Skyfair247 website. Provider coverage must be validated against the website separately.

## State and diagnostics

- `resource_a/alerted_events.json` stores persistent per-match alert deduplication state on the `runtime-state` branch.
- `logs/watchlist_diag.jsonl` records the full-feed scan count and the deciding-set decision for each returned match.
- Workflow artifacts retain the diagnostic log for 14 days.
- Resource A no longer depends on the Resource B watchlist refresh or cleanup workflow.

## Required GitHub Actions secrets

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Keep both values only in GitHub Actions repository secrets. Never commit them to source files or logs.

## Health checks

A successful workflow run should show:

- `RESOURCE_A_MONITORING_MODE FULL_SKYFAIR247_FEED`
- `RESOURCE_A_LIVE_FEED_MATCHES` with the count from that poll
- `FULL_FEED_SCAN` diagnostic records
- `TELEGRAM_SENT_DECIDING_SET` only when a qualifying match is accepted by Telegram

A successful workflow run proves only that the code ran. It does not prove that the upstream feed is complete, that a match was eligible, or that an iPhone displayed a notification. Check Telegram receipt on the device when an alert is sent.


## Betfair tennis matched-side volume and Telegram updates

Skyfair247 remains the sole deciding-set trigger. The first Telegram message is sent when a BO3 match is 1–1 in sets and the third set has started. The same Telegram message is edited every 120 seconds while the match remains live. When Skyfair247 explicitly marks the match finished, the same message is edited with the finished status and periodic edits stop. A match temporarily missing from one feed snapshot is not treated as finished.

The required calculation is:

- Player A Volume = Player A BACKED amount + Player B LAYED amount.
- Player B Volume = Player B BACKED amount + Player A LAYED amount.
- Total Match Volume = Player A Volume + Player B Volume.

The data adapter treats Betfair runner-level `matched` / `totalMatched` as matched back stake and derives lay liability from the Betfair `EX_TRADED` price/size ladder by summing `price × matched size`. It explicitly refuses to substitute `backSize`, `laySize`, `backLadder`, or `layLadder`, because those are available unmatched offers, not historical matched volume.

**Current provider limitations:** the documented `betfair-odds.com` livemap schema exposes `matched` and available back/lay ladders, but does not currently document the `EX_TRADED` ladder required for the lay calculation. The current implementation also does not yet subtract a pre-match baseline, so it cannot guarantee that the volume counter begins at the actual match start. Until both the traded ladder and a persisted match-start baseline are available, the bot must report the volume as unavailable rather than invent a value. The Telegram message-edit lifecycle is implemented independently of these data limitations.

The monitor uses REST rather than opening a second WebSocket connection, so it does not interfere with the separate cricket service. The Telegram message ID and next-edit time are stored with Resource A's persistent alert state on the `runtime-state` branch. Cricket code and services are not modified.
