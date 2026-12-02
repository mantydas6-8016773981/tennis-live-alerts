# Skyfair247 snapshot-driven tennis alerts

## Data source
The only match-status input is `skyfair_board.txt`, a manual snapshot copied from Skyfair247. No other provider or website is queried by these scripts.

Format (one match per line):
`Player 1 | Player 2 | status | sets | set scores | tournament`

Statuses:
- `active`: listed, not yet live; no alert.
- `live`: in progress; a deciding-set alert requires sets `1-1` and a non-zero third-set score.
- `deciding_set`: explicitly confirms the third set has started; alerts once.
- `finished`: explicit finished state; Resource B may remove the exact tournament/player pair.

Example:
`Player One | Player Two | live | 1-1 | 6-4,3-6,1-0 | ATP Challenger Temuco`

## Resource A
Resource A matches the snapshot to the master `Matches.txt` by canonical player pair and tournament. It sends one Telegram message when the third set has started and records the stable event key in `resource_a/alerted_events.json`.

## Resource B
Resource B removes a row only when the snapshot explicitly says `finished` and the exact tournament and player pair uniquely match `Matches.txt`. Missing snapshot, malformed rows, unknown statuses, and ambiguous matches fail closed. A missing match from the snapshot never means finished.

## Manual update requirement
GitHub Actions cannot read a text file that exists only on the iPhone. After editing `skyfair_board.txt`, upload/commit it to this repository. A push triggers Resource A and Resource B; the scheduled Resource A run rechecks the latest committed snapshot every five minutes. The workflow cannot independently see new Skyfair247 scores unless the snapshot is updated and committed.

## Telegram
Existing repository secrets remain required: `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Never put either value in source files or the snapshot.
