# Skyfair247 live tennis alerts

## Live data source
Both resources now read the public Skyfair247 tennis feed directly:
`https://sky.api247.live/api8/getskyfairallevents/2`

The adapter reads the fixture's player names, competition, in-play flag, event ID and live scoreboard. It does not use a manually copied snapshot as its production input. Transient network, timeout, rate-limit and server failures are retried with bounded exponential backoff. If a poll still fails, Resource A records the failure and continues the remaining monitoring window. Unknown payload shapes fail closed rather than using stale data.

The scoreboard format observed in the feed is:
`(sets won by player 1) current games - current games (sets won by player 2)`
For example, `(1) 0 - 0 (1)` means one set each and the third set has started.

## Resource A — deciding-set alerts
- Runs automatically every five minutes and polls the live Skyfair247 feed for up to four minutes and 40 seconds per run.
- Matches the live feed to `Matches.txt` by canonical player pair and tournament.
- Sends one Telegram alert when the live feed is in play and reports one set won by each player. A current score of 0–0 is a valid third-set start and triggers immediately.
- Stores the stable match key in `resource_a/alerted_events.json` to prevent duplicate alerts.
- Alert layout: players, sets, live score, tournament last.

## Resource B — explicit finished cleanup
- Runs automatically every five minutes.
- Removes a match only when Skyfair247 says it is no longer in play AND the live scoreboard explicitly shows a best-of-three terminal set count: 2–0, 0–2, 2–1 or 1–2.
- Requires an exact player-pair and tournament match in `Matches.txt`; ambiguous or missing identities are retained.
- Missing scores, unknown score formats, and matches still marked in play are never treated as finished.

## Telegram
GitHub repository secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are required. Keep both values in GitHub Secrets; never commit them to files.

## Timing
Resource A and Resource B are scheduled every five minutes. Resource A polls every 10 seconds during a four-minute-and-40-second monitoring window. GitHub Actions schedules have a five-minute minimum interval and are not hard real-time; platform queueing can delay starts, so exact-second alerts cannot be guaranteed.

## Operational verification

The Telegram diagnostic workflow is `.github/workflows/telegram-test.yml`. Run it from **Actions → Telegram Connection Test → Run workflow** to verify the repository's Telegram secrets and see Telegram's exact rejection reason if delivery is refused. A successful Resource A workflow run alone does not prove a Telegram message was sent; check for a `TELEGRAM_SEND_SUCCESS` log entry or use the diagnostic workflow.

Resource A diagnostics report how many watchlist matches were found in the Skyfair247 feed. A successful poll cannot alert on a fixture the provider omits or whose player/tournament identity cannot be matched. Check `RESOURCE_A_WATCHLIST_UNMATCHED` and the `WATCHLIST_ITEM_RESULT` records after each run. GitHub Actions starts on a five-minute schedule but is not real-time, so exact-second alerts cannot be guaranteed.
