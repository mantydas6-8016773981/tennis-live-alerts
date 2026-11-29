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

Only the TennisStats247 cleanup workflow may remove rows, and only after a uniquely matched TennisStats247 result confirms the match is finished. Missing or ambiguous source results never authorize removal.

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
- `.github/workflows/tennis-alert.yml`: reads `Matches.txt`, checks TennisStats247, and sends one Telegram alert only when TennisStats247 explicitly identifies a listed match as best-of-three and its deciding set is live. Unknown format is blocked.
- `.github/workflows/cleanup-completed-matches.yml`: checks TennisStats247 and removes only uniquely matched, confirmed finished rows.
- `compare_match_identity.py`: reports cross-source exact player-pair matches; it never modifies the master list.
- `cleanup_tennisstats247_matches.py`: the confirmed-finish cleanup implementation.

The intake and cleanup workflows share a concurrency lock so they do not write `Matches.txt` at the same time. Telegram is the only notification channel; no email is sent.


## TennisStats247 single-source safety

All three paths use the TennisStats247 board parser (`tennisstats_source.py`) and the same exact, order-independent player-pair identity (`match_identity.py`): intake verification, Telegram alert monitoring, and completed-match cleanup. The TennisStats247 H2H player IDs plus tournament path form the provider-scoped event key used for alert deduplication. The `Matches.txt` master file remains name-pair based.

**Important limitation:** the current TennisStats247 board snapshot exposes names, status, set scores, and H2H player IDs, but the inspected data does not expose a reliable current-match best-of format. The alert script therefore fails closed and sends no alert while format is `unknown`; it does not guess BO3 from tour or tournament category. This must be resolved by an authorised source field before deciding-set alerts can be enabled reliably.
