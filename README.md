# Tennis live alerts

Free Telegram alerts for selected tennis matches.

## One master match list

`Matches.txt` is the only selection list. Telegram deciding-set alerts are sent only for matches listed there.

Each row must use this exact, unambiguous format:

`Full Player One | Full Player Two`

Use the literal separator ` | ` (space, vertical bar, space). Do not use a hyphen as the player separator because hyphens can occur inside player names.

## One identity rule across every source

All scripts must import the functions in `match_identity.py`. Explicit provider-name variants are maintained in `source_name_aliases.json` and are applied centrally by the shared normalizer:

- `normalize_name()`: normalize accents, case, and punctuation while retaining all name tokens.
- `pair_key()`: create an order-independent key from both complete player names.
- `same_match()`: the only permitted cross-source comparison.
- `load_watchlist()`: strictly parse and validate `Matches.txt`.
- `source_name_aliases.json`: verified source-specific abbreviations/spellings mapped to the corresponding master-list name.

A match is identical only when both players resolve to the same canonical full-name pair. Player order may be reversed. Provider abbreviations and spelling variants are accepted only when explicitly listed in `source_name_aliases.json`; there is no fuzzy matching or automatic surname/initial guessing. Flashscore IDs and LiveTennisAPI IDs are provider-specific.

## Workflows

- `.github/workflows/tennis-alert.yml`: reads `Matches.txt`, checks the LiveTennisAPI live feed, and sends one Telegram alert when a listed best-of-three match reaches 1-1 sets and the deciding set is live.
- `.github/workflows/cleanup-completed-matches.yml`: checks Flashscore results and removes only uniquely matched, confirmed finished rows from `Matches.txt`.
- `compare_match_identity.py`: reports whether each master-list match is found in Flashscore and/or LiveTennisAPI using the shared identity rule.
- `cleanup_flashscore_matches.py`: the Flashscore cleanup implementation, using the same shared identity rule.

## Safety rules

- Never send email. Telegram is the notification channel.
- Never remove a row because it is merely absent from a feed.
- Never remove ambiguous or unconfirmed matches.
- A missing match in LiveTennisAPI's live-only feed is not proof that it is completed.
- If a watchlist row is malformed, fail closed and send no alerts rather than guessing.
