# Resource A — Skyfair247 final-winner alerts

`deciding_set_matches.json` is generated from `Matches.txt` by `match_processing.py`.

Provider: Skyfair247.

Resource A scans the tennis feed for the four terminal best-of-three set scores:
- `2-0`: feed Player 1 wins
- `0-2`: feed Player 2 wins
- `2-1`: feed Player 1 wins
- `1-2`: feed Player 2 wins

A result is accepted only when the event ID, complete player pair, and tournament match one unique watchlist entry. Resource A sends one Telegram final-result alert per event and writes the verified result to `resource_a/final_results.json` for Resource B. If Telegram delivery fails, the unalerted result remains pending for retry.

A 1-1 set score is not a final result and does not trigger a winner alert.
