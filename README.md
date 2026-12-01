# Tennis deciding-set alerts — Skyfair247

## What is active
- `Matches.txt` is the single master watchlist.
- `resource_a/deciding_set_matches.json` is the alert input generated from that list.
- Skyfair247 is the only live-score provider: `https://www.faire247.live/d/dash/inplay`.
- The monitor reads `https://sky.api247.live/api8/getskyfairallevents/2`.
- A Telegram alert is sent once per event when a watched live tennis match shows one set each.
- The feed provides player names, competition, event ID, in-play status and a score string. Matching requires the player pair and, when supplied, the competition to match the watchlist.
- Sent event IDs are saved in `resource_a/alerted_events.json` to suppress repeat alerts.

## Timing limitation
The GitHub Actions workflow starts on a five-minute schedule. During each run it polls the feed every 30 seconds for up to four minutes. GitHub may delay scheduled starts, so this is not an instant or guaranteed real-time alert service. A persistent push/WebSocket worker is a separate future improvement.

## Telegram
- GitHub Actions secrets: `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
- Never put either secret in source files or chat.

## Not active
- Completed-match cleanup is disabled; no match is automatically removed.
- Resource B is retained only as dormant cleanup data and is not an alert source.
- Feed probes and browser tracing are diagnostic/manual workflows, not alert sources.

## Verified run
On 2026-12-01, the alert workflow completed successfully. Its dry run matched 38 watchlist entries, saw 13 live tennis rows, and identified two watched matches at 1–1 sets. The live step logged successful Telegram sends for both event IDs and persisted those IDs. This verifies that the feed-to-match-to-Telegram path worked for those two events; it does not guarantee future feed freshness or GitHub schedule timing.
