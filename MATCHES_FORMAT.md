# Matches.txt format

`Matches.txt` is the latest current Skyfair247 feed snapshot. `RetainedMatches.txt` is the durable master watchlist compiled into Resource A and Resource B inputs.

## Preferred format
```text
=== ITF M25 Antalya ===
Player One | Player Two
Player Three | Player Four

=== ATP Challenger Temuco ===
Player Five | Player Six
```

Or use one row per match:
```text
Tournament Name | Player One | Player Two
```

Tournament names are mandatory for new matches. Blank lines and comment lines beginning with `#` are ignored.

## Identity rules
- Player pairs are order-independent.
- The same pair may appear in different tournaments.
- Duplicate entries within the same tournament are rejected.
- Tournament names are never inferred from player names.
- New batches are submitted through `NewMatches.txt` and archived before processing. Resource B removes rows only from `RetainedMatches.txt` after exact finished-result verification.

## Provider status
Both compiled resource files are prepared for Skyfair247. Alerting and automatic cleanup remain paused until Skyfair247 live set scores and explicit completed winners are verified. Never infer either from odds.
