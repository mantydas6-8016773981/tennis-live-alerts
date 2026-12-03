# Tennis live Telegram alerts

## What this repository does

This repository monitors tennis matches discovered from the Skyfair247 live/upcoming feed and sends Telegram alerts when a best-of-three match enters the deciding set.

The system is best-effort. GitHub Actions scheduling, queue/startup delays, network availability, upstream feed delays, and Telegram availability can affect delivery time. It is not an always-on service and does not guarantee an exact alert time.

## Match-count definitions

There are separate lists and their counts must never be substituted for one another:

- **User-submitted batch remaining:** count only matches from the specific batch the user supplied, minus matches whose scheduled time has passed or whose completion is verified. Never add provider-discovered matches. The Dec 2, 2026 submitted batch is audited in [the submitted match-list report](audits/submitted-match-list-2026-12-02.md): 12 submitted, 0 still scheduled in the future as of Dec 4, 9 final results independently located, and 3 result checks unresolved. The machine-readable ledger is `audits/submitted_batches.json`; `audit_submitted_batches.py` validates IDs, duplicate player pairs, dates, result statuses, and expected total. Date-only entries are evaluated using Asia/Kolkata and are reported separately as future dates, today with unknown time, or past dates.
- **Current Skyfair247 feed count:** valid, non-finished matches in the latest successfully fetched provider snapshot. This is a provider-feed count only; it is not the count remaining from a user-submitted batch.
- **Active monitoring count:** rows in `Matches.txt` and `RetainedMatches.txt`. After a successful non-empty refresh these files must contain the same exact tournament/player identities as the current feed, and Resource A/B manifests must match them.
- **Quarantined count:** rows in `resource_b/unmatched_watchlist.json` that were previously retained but are absent from the latest feed. They are preserved for recovery, but are not currently active monitoring entries. If an exact tournament/player identity reappears in the feed, it is automatically reactivated.

When the user asks how many remain from their submitted list, use the dated submitted-batch audit or the exact batch baseline—not `Matches.txt`, `RetainedMatches.txt`, or the provider feed. If the batch identity cannot be established, report the count as unavailable rather than guessing.

The refresh script reports these separately:

- `SKYFAIR_ACTIVE_MATCHES_LEFT` — authoritative current feed count.
- `SKYFAIR_WATCHLIST_RETAINED_MATCHES` — active watchlist count; must equal the current feed count.
- `SKYFAIR_WATCHLIST_QUARANTINED_MATCHES` — preserved feed-absent rows, excluded from active monitoring.
- `SKYFAIR_ACTIVE_COUNT_PARITY` — must report PASS only when feed, active watchlist, and Resource A/B counts agree.

The return value of `refresh_watchlist.refresh()` is the current source count, not the retained watchlist count. A count is only current as of the timestamp of its successful source fetch. If the fetch fails, the count must be treated as unavailable—not replaced with the retained watchlist count or a previous snapshot.

## Source and cleanup rules

- Skyfair247's successfully fetched Live/Upcoming snapshot is the source for the current count.
- Refresh writes the latest eligible non-finished feed snapshot to both `Matches.txt` and the active `RetainedMatches.txt`.
- A row missing from a successful non-empty feed snapshot is **not** marked finished or deleted from history. It is moved to `resource_b/unmatched_watchlist.json` as feed-absent and excluded from active monitoring until it reappears.
- An empty or failed feed snapshot fails closed and cannot clear either active list.
- Resource B is the only workflow permitted to remove rows from `RetainedMatches.txt`.
- Resource B removes a row from the active watchlist only when the feed explicitly and reliably identifies it as finished and the exact tournament/player identity maps to exactly one active entry.
- Feed-absent rows are quarantined, not declared finished or erased; reappearing identities are automatically reactivated.
- Unknown, ambiguous, conflicting, or malformed rows fail closed.
- Resource A and Resource B manifests must remain in identity parity with `RetainedMatches.txt`. A mismatch must fail visibly; do not silently report a healthy state.

## Resource A: deciding-set alerts

Resource A is intended to send one Telegram alert per watched best-of-three match when the set score is 1–1 and the third set has started. A valid third-set score of 0–0 qualifies; a match that is merely between the second and third sets does not qualify unless the feed explicitly identifies the deciding set as started.

Completed matches must not trigger a deciding-set alert. Unknown or malformed scores fail closed rather than being guessed.

Telegram delivery state must be marked as sent only after Telegram accepts the message. A successful GitHub workflow, or Telegram API acceptance, does not alone prove that the iPhone displayed a notification; verify receipt on the device.

## Resource B: verified completion cleanup

Resource B owns writes to `Matches.txt`, `RetainedMatches.txt`, the completion audit, and the Resource A/B manifests. It may remove only exact rows backed by verified finished status. It must not infer completion from:

- absence from the current feed;
- an empty or partial feed response;
- missing score/status fields;
- an ambiguous player or tournament match;
- a transient request or parsing failure.

If the feed cannot be fetched or parsed safely, cleanup must stop without deleting rows.

## Data source and coverage limitations

The adapter uses the Skyfair247 all-events endpoint:

`https://sky.api247.live/api8/getskyfairallevents/2`

The parser currently maps observed fields including `runnerName1`, `runnerName2`, and `CompetionName`, plus score, in-play, market-visibility, and start-time fields when present. It filters invalid identities and non-current-board-day upcoming fixtures, but does not exclude a valid event just because its market-visibility flags are false. Market flags remain diagnostics; they are not the definition of a tennis match. The operational count therefore includes valid current-board-day tennis events regardless of whether markets are already exposed.

Parsing the endpoint response does not prove that it contains every competition, every ITF match, or every match visible on the Skyfair247 website. Full-site and ITF coverage remain unproven until representative website listings are systematically compared with the feed.

## Workflow coordination and persistence

- Resource A is the monitor and persists only its Telegram alert-delivery state.
- Resource B is the sole writer of the master watchlist and both resource manifests.
- Resource A and Resource B use separate concurrency groups to avoid competing writes.
- Resource A queues Resource B after a successful monitoring cycle, and then queues its next monitoring cycle. Resource B also has a scheduled fallback run.
- Push/rebase conflicts must fail visibly and be retried safely. Never force-push over another workflow's changes.

GitHub Actions queue and startup latency mean polling cadence is not a guaranteed notification SLA.

## Required secrets

Store these only as GitHub Actions repository secrets:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Never put secret values in source files, workflow logs, README text, commits, or issue comments.

## Operational checklist

When checking whether the system is healthy, verify each layer independently:

1. **Source fetch:** latest run fetched a non-empty, structurally valid Skyfair247 response. A legitimate zero-match board must be distinguishable from a failed/blocked/partial fetch.
2. **Count:** read `SKYFAIR_ACTIVE_MATCHES_LEFT` from that successful run. Verify exact identity parity across `Matches.txt`, `RetainedMatches.txt`, and both Resource A/B manifests.
3. **Quarantine:** inspect `resource_b/unmatched_watchlist.json`; feed-absent rows are preserved there and must not be counted as active until they reappear.
4. **Cleanup:** inspect Resource B's verified-finished candidate and removal logs; every deletion must map to an exact tournament/player identity.
5. **Parity:** verify Resource A, Resource B, and `Matches.txt` have matching identities and hashes after Resource B completes.
6. **Alert decision:** inspect raw payload diagnostics and the deciding-set decision for any missed alert. Do not relax score parsing without a real captured payload and a regression test.
7. **Delivery:** distinguish alert eligibility, Telegram API acceptance, persisted sent-state, and actual iPhone notification receipt.

## Regression coverage

The test suite should continue to cover at least:

- current feed, active watchlist, and Resource A/B identity parity;
- empty and failed feed behavior preserving the last valid active state;
- feed-absent matches quarantined without being marked completed;
- quarantined matches automatically reactivated when they reappear;
- newly discovered matches added;
- explicitly finished matches excluded from new discovery;
- exact finished-match cleanup only;
- duplicate and ambiguous identities rejected or retained safely;
- best-of-three transition cases (1–0, 1–1 between sets, 1–1 with third-set 0–0, third set underway, and completed);
- malformed/unknown score handling;
- Telegram delivery-state persistence only after API acceptance;
- concurrent Resource A/Resource B workflow writes and retry behavior.

A passing test suite validates tested code paths only; it does not prove upstream feed completeness, live alert latency, or device notification delivery.
