# Matches.txt format

`Matches.txt` is the single master watchlist. Resource A (TennisStats247) and Resource B (TennisExplorer) are compiled independently from it; do not edit the generated JSON files by hand.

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

Every **new** match must include its tournament name. Use a tournament section or a three-column row. New two-column rows without a tournament are rejected by intake. Tournament names are not guessed from player names.

Older two-column rows already in the master are temporarily retained while they are safely backfilled from source records. They are explicitly counted as unresolved and are not considered tournament-grouped. The goal is zero unlabeled rows; a single "Tournament not specified" bucket is not an acceptable final state.

## Matching and safety

- Tournament labels are compared conservatively after normalization.
- A supplied tournament must match the source tournament; missing or mismatched source tournament metadata is not accepted.
- Both resources receive the same master match identities, but in their own provider-specific schemas.
- The same player pair may appear in different tournaments and receives a distinct match ID.
- Resource B removes a row only after full player-name verification, tournament verification when provided, and a complete final score.
