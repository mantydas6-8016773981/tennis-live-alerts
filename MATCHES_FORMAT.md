# Matches.txt format

`Matches.txt` is the single master watchlist. Resource A (SkyFair) and Resource B (TennisExplorer with SkyFair fallback) are compiled from it; do not edit the generated JSON files by hand.

## Preferred format: group rows by tournament

```text
=== ITF M25 Antalya ===
Player One | Player Two
Player Three | Player Four

=== ATP Challenger Temuco ===
Player Five | Player Six
```

You can also put the tournament on each row:

```text
Tournament Name | Player One | Player Two
ITF M25 Antalya | Player One | Player Two
ATP Challenger Temuco | Player Five | Player Six
```

A tournament section applies to subsequent two-column player rows until another section starts. A three-column row carries its own tournament regardless of the current section. Blank lines and lines beginning with `#` are ignored.

## Mandatory tournament identity

Every new match must include its tournament name. Use a tournament section or a three-column row. New two-column rows without a tournament are rejected by intake. Tournament names are not guessed from player names.

Existing legacy rows are retained as written; no TennisStats247 lookup or automated provider-based tournament backfill is performed.

## Matching and safety

- Tournament labels are compared conservatively after normalization.
- A supplied tournament must match source tournament metadata when the source publishes it.
- Both resources receive the same master match identities, but in their own provider-specific schemas.
- The same player pair may appear in different tournaments and receives a distinct match ID.
- Resource B removes a row only after player-name verification, tournament verification when provided, and a complete final score or a unique explicit SkyFair winner record.
