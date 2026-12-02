# Skyfair247 live tennis alerts

## Live data source
Both resources now read the public Skyfair247 tennis feed directly:
`https://sky.api247.live/api8/getskyfairallevents/2`

The adapter reads the fixture's player names, competition, in-play flag, event ID and live scoreboard. It does not use a manually copied snapshot as its production input. If the live API is unavailable or its payload changes, the run fails closed rather than using stale data.

The scoreboard format observed in the feed is:
`(sets won by player 1) current games - current games (sets won by player 2)`
For example, `(1) 0 - 0 (1)` means one set each and the third set has started.

## Resource A — deciding-set alerts
- Runs automatically every minute and checks the live Skyfair247 feed.
- Matches the live feed to `Matches.txt` by canonical player pair and tournament.
- Sends one Telegram alert when the live feed reports one set won by each player and the third-set scoreboard is present.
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
Resource A is scheduled at one-minute intervals by GitHub Actions. GitHub-hosted schedules are not hard real-time and can start late during platform load; this is the fastest practical scheduled polling configuration here. Resource B runs every five minutes.
