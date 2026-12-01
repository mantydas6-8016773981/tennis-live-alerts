# Tennis watchlist — Skyfair247

## Watchlist and intake
- `Matches.txt` is the master list.
- Submit a fresh batch through `NewMatches.txt`.
- Every match must include its tournament heading or use `Tournament | Player One | Player Two`.
- Incoming batches are archived byte-for-byte under `incoming/batches/` before validation.
- Duplicate player pairs within the same tournament are rejected; the same pair in different tournaments is allowed.

## Skyfair247 provider
The selected provider is `https://www.faire247.live/d/dash/inplay`. Its public API host discovered during inspection is `https://sky.api247.live`; `/api8/tennisData` exposes fixtures and odds.

The public event list and tested `/api8/getEventData` response did not provide verified tennis set/game scores. An explicit completed-match winner/results feed has also not been verified. Odds must never be treated as scores or confirmed winners.

## Resource A — deciding-set Telegram alerts
The production workflow is intentionally paused until a Skyfair247 live-score feed is verified. Required fields: unique event/player pairing, live status, match format, sets won and current third-set score. Once integrated, the rule is one Telegram alert when a BO3 match reaches 1–1 and the third-set score is visible.

## Resource B — completed-match cleanup
The production workflow is intentionally paused until Skyfair247 exposes explicit completed results with both player identities and a verified winner. No match may be removed based on odds, market suspension or inferred settlement.

## Current safety state
- Both production schedules are disabled.
- Telegram secrets remain in GitHub Actions; do not paste tokens into files or chat.
- The old legacy SkyFair source adapter and its tests have been removed.
- Only watchlist intake, identity/validation, resource compilation, and Skyfair247 diagnostics remain.
- A successful workflow run is not proof that scores/results are available.
