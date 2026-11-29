# Tennis live alerts

Free Telegram alerts for selected tennis matches.

## One master match list and additive intake

`Matches.txt` is the only master selection list. Telegram alerts and cleanup always read this file.

Each row must use this exact format:

`Full Player One | Full Player Two`

Use the literal separator ` | ` (space, vertical bar, space).

For each new batch, put only the new rows in `NewMatches.txt`. The **Add New Tennis Matches** workflow runs `add_new_matches.py`, validates the complete batch, and appends only new player pairs to `Matches.txt`.

- Existing rows are preserved in their existing order.
- Duplicate pairs are skipped, including reversed player order and explicit verified aliases.
- Invalid rows stop the merge; the inbox is not cleared and the master list is not changed. Repeated pairs within the incoming batch are skipped.
- After a successful merge, `NewMatches.txt` is reset for the next batch.
- Do not manually replace `Matches.txt` when adding a new batch.

Only the cleanup workflow may remove rows, and only after a uniquely matched Flashscore result confirms the match is finished. Missing or ambiguous source results never authorize removal.

## One identity rule across every source

All scripts import the functions in `match_identity.py`:

- `normalize_name()`: normalize accents, case, and punctuation while retaining all name tokens.
- `pair_key()`: create an order-independent key from both complete player names.
- `same_match()`: the only permitted cross-source match comparison.
- `load_watchlist()`: strictly parse and validate `Matches.txt`.
- `merge_new_matches()`: validate and append new pairs without replacing existing rows.
- `source_name_aliases.json`: explicit verified provider-name variants mapped to master-list names.

There is no fuzzy matching, surname-only matching, or automatic initials guessing. Provider IDs remain provider-specific.

## Workflows

- `.github/workflows/add-new-matches.yml`: merges a submitted batch from `NewMatches.txt`.
- `.github/workflows/tennis-alert.yml`: reads `Matches.txt`, checks LiveTennisAPI, and sends one Telegram alert when a listed best-of-three match reaches 1-1 sets and the deciding set is live.
- `.github/workflows/cleanup-completed-matches.yml`: checks Flashscore and removes only uniquely matched, confirmed finished rows.
- `compare_match_identity.py`: reports cross-source exact player-pair matches; it never modifies the master list.
- `cleanup_flashscore_matches.py`: the confirmed-finish cleanup implementation.

The intake and cleanup workflows share a concurrency lock so they do not write `Matches.txt` at the same time. Telegram is the only notification channel; no email is sent.
