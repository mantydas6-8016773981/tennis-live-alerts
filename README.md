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
- `.github/workflows/tennis-alert.yml`: reads `Matches.txt`, searches tournament match records linked from the current TennisStats247 board, and prefers live-board scores/status whenever the same match appears in both places. It sends one Telegram alert when a uniquely matched BO3 (or cautiously inferred BO3) has a live third set. Explicit BO5 is blocked. Missing and ambiguous matches are reported as incomplete coverage.
- `.github/workflows/cleanup-completed-matches.yml`: checks TennisStats247 and removes only uniquely matched, confirmed finished rows.
- `cleanup_tennisstats247_matches.py`: the confirmed-finish cleanup implementation.

The intake and cleanup workflows share a concurrency lock so they do not write `Matches.txt` at the same time. Telegram is the only notification channel; no email is sent.


## TennisStats247 single-source safety

Intake verification, Telegram alert monitoring, and completed-match cleanup are three workflows/processes, not three independent data providers. All currently use TennisStats247 through `tennisstats_source.py` and the same exact, order-independent player-pair identity (`match_identity.py`). The TennisStats247 tournament match ID plus tournament path form the provider-scoped event key; H2H player IDs are used as a fallback identity when the match ID is unavailable. The `Matches.txt` master file remains name-pair based.

**Format safety:** TennisStats247 tournament match objects expose `numberOfSets` for some events: `2` is treated as BO3 and `3` as BO5. When format is missing, the alert code only infers BO3 if the match is live, the set count is 1-1, and a third-set score is visible; known men's Grand Slam singles and explicit BO5 are excluded. This inference is cautious, but it is not the same as provider-confirmed format. The cleanup workflow also searches tournament result pages linked from the board so completed matches can still be confirmed after they leave the live board; absent or ambiguous results are kept.


**Coverage limitation:** the monitor searches tournament pages linked from the current TennisStats247 board, but the provider may not expose every watched match. The Actions run reports uniquely matched, missing, and ambiguous pairs; a green run means the script completed, not that every row was covered. This repository currently uses one provider only.
