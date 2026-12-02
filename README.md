# Tennis final-winner alerts — Skyfair247

## Active design
- `Matches.txt` is the single master watchlist.
- Resource A monitors the Skyfair247 tennis feed and detects only completed best-of-three results: `2-0`, `0-2`, `2-1`, or `1-2`.
- Resource A sends one Telegram winner alert per event, including the final set score and tournament name at the end of the message.
- Resource A records verified final results for Resource B. It also retries a pending Telegram alert if a previous delivery failed.
- Resource B starts automatically after a successful Resource A workflow and also runs on its five-minute fallback schedule. It removes only the exact tournament/player match after validating Resource A's final-result handoff.
- Both resource manifests are compiled from the same master list and must have identical match coverage.
- Skyfair247 is the only live-score provider.

## Timing and feed limitations
- GitHub Actions scheduled runs are not guaranteed to start exactly on the cron minute. The monitor polls the feed every 10 seconds during its four-minute run window.
- A final-winner alert can only be sent after the provider exposes a terminal score for a watched match. If the provider omits a completed match from its feed, the workflow cannot infer its result.
- This is the fastest polling configuration within the current free GitHub Actions design; it is not a guaranteed instant push feed.

## Telegram
- Required GitHub Actions secrets: `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
- Never put either secret in source files or chat.

## Scope
- No odds-based winner inference.
- No Skyfair247 event numbers in the user-facing alert.
- No removal of a match without a verified final score, exact player pair, and matching tournament.
