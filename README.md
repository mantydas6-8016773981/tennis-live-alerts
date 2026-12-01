# Tennis watchlist — fresh Skyfair247 restart

## Fresh watchlist
- `Matches.txt` is the new empty master watchlist.
- The previous watchlist is preserved at `incoming/archive/pre-skyfair247-reset-2026-12-01.txt`.
- `alerted_matches.json` has been reset so old match/event IDs cannot suppress alerts for the new list.
- Submit the new list through `NewMatches.txt`; use tournament headings and `Player One | Player Two` rows.

## Provider migration status
The selected provider is Skyfair247 (`https://www.faire247.live/d/dash/inplay`). Its public API host `https://sky.api247.live` exposes a tennis event listing at `/api8/tennisData`, with fixtures and odds.

**Important feed limitation:** the verified public listing does not expose set/game scores, and the tested `/api8/getEventData` response did not expose them either. No explicit completed-match winner/results feed has been verified. Odds are not a safe substitute for scores or winners.

## Resource A — deciding-set Telegram alerts
Paused pending a verified live score endpoint. It must supply player pairing, match status, set count and current-set score before a 1–1 BO3 deciding-set alert can be sent. Telegram secrets remain configured; no credentials need to be re-entered.

## Resource B — completed-match cleanup
Paused pending a verified explicit winner endpoint. It must uniquely identify both players and the winner. Until then, no automation may remove matches from the master list.

## Automation safety
The Resource A and Resource B scheduled workflows have been disabled. The manual workflows now report the exact missing feed requirement and do not query the old provider or alter the watchlist. Intake remains available for the new list.

A successful provider listing request is not proof of score or result coverage. Do not re-enable either production workflow until its required fields are verified against real matches.
