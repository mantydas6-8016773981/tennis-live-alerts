# Skyfair247 full-feed tennis Telegram alerts

## Monitoring mode

No manual match list is required. Resource A reads the latest Skyfair247 all-events tennis feed and evaluates every valid event returned by that feed. It does not filter matches through `Matches.txt`, `RetainedMatches.txt`, or a Resource B manifest.

Source endpoint:

`https://sky.api247.live/api8/getskyfairallevents/2`

The feed adapter validates player names, tournament identity, score format, and current-board date. The monitoring count is the number of valid matches in the latest successful provider snapshot. It is a feed count, not a count of matches manually selected by the user.

## Alert rule

Send one Telegram notification only when all of these conditions are met:

- The match is best-of-three and the set score is exactly 1–1.
- Skyfair247 confirms the match is live in set three.
- The current third-set game score is exactly 0–0.

Do not alert for 1–1 between sets, a third set already underway (for example 1–0 or 4–0), a completed match, malformed/unknown scores, or any other set score. If the feed skips the opening 0–0 snapshot, the system deliberately does not send a late alert.

Alert identity is derived from the tournament and both player names. The event is recorded in persistent state after Telegram accepts the alert. If Telegram delivery outcome is ambiguous, the event is consumed rather than automatically resent, preventing duplicate alerts.

## Continuous monitoring and limitations

Resource A runs a chained GitHub Actions monitoring cycle. Each cycle polls the feed repeatedly for 220 seconds at a 5-second interval, then queues the next cycle. A five-minute scheduled workflow is the recovery watchdog if a chained run fails or is delayed.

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

## Three-hour deep-audit recovery loop

The Production Regression Guard runs every three hours and compiles production modules before running the alert, identity, cleanup, and watchlist regression tests. When a scheduled audit fails, the separate Deep Audit Failure Recovery workflow automatically retries only the failed jobs once. If the retry also fails, it creates or updates one persistent GitHub issue with the failing job names, run link, commit, and a repair checklist. This avoids silently ignoring recurring failures and prevents an unlimited retry loop.

The recovery workflow is deliberately bounded: it can retry a failed audit, but it does not autonomously rewrite application code or merge speculative patches. A persistent code defect must be corrected on a separate branch/PR, then pass the full regression suite before merge. Provider outages, missing upstream data, and external service failures are reported rather than disguised as code repairs. Strict player/tournament identity, exact Betfair runner attribution, stale-data rejection, and duplicate-alert safeguards must never be weakened to make a test pass.

This loop applies only to the tennis repository. It does not modify the separate cricket monitor.

## Betfair tennis volume snapshots

Skyfair247 remains the only deciding-set trigger. The tennis workflow continuously refreshes the Betfair live tennis board through REST at the same five-second polling interval used by Skyfair247. When Skyfair247 identifies a qualifying alert, the alert process reads the latest cached Betfair snapshot (maximum cache age 15 seconds). This deliberately avoids opening a second WebSocket connection with the same API key: the provider allows only one concurrent WebSocket connection per key, and the separate cricket service may already use it. REST polling stays within the provider's published request-rate limits on the Pro / Pro + WS plans.

The first deciding-set Telegram alert is sent once. The same Telegram message is then edited with the latest Betfair volumes every 2 minutes while the match remains active, and receives a final edit when Skyfair247 explicitly marks the match finished. Message IDs and update timestamps are persisted on the `runtime-state` branch so chained workflow runs continue editing the original message. If Telegram delivery does not return a message ID, the alert is not duplicated and automated edits for that message are unavailable.

The alert includes:
- Player A's own cumulative runner-level `matched` amount from the Betfair Match Odds market.
- Player B's own cumulative runner-level `matched` amount from the same market.
- Total market volume calculated with the cricket formula: Player A matched + Player B matched.
- The local capture timestamp and provider freshness metadata in the internal snapshot.

The integration requires a unique match by both player names and tournament, exactly two Match Odds runners, numeric non-negative matched amounts, and a provider board not marked stale. A quiet market is still valid when the provider's board freshness flag is healthy; `age_ms` is recorded as time since the last market change, not treated as a board heartbeat. If the Betfair request fails or the match cannot be verified uniquely, the Skyfair247 alert still sends and labels Betfair volume as unavailable. Skyfair247 alert detection and duplicate suppression do not depend on Betfair.

### Required additional GitHub Actions secret

Add `BETFAIR_ODDS_API_KEY` in repository Settings → Secrets and variables → Actions. This is the same provider key used by the separate cricket Betfair feed, but must be added to this tennis repository's secret store; secret values are not copied between projects automatically.

The tennis REST board is refreshed continuously during each active Resource A monitoring cycle and the alert uses the latest verified cache. This does not consume the API key's WebSocket connection. The account must have an active Betfair REST live-data entitlement. Pro + WebSocket also includes REST access.

Cricket's Railway service and code are not modified by this tennis integration.
