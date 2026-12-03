# Tennis live Telegram alerts — operational status

## Current status: NOT VERIFIED — DO NOT RELY ON LIVE ALERTS

The repository is public. The live alert service must not be described as active or reliable until GitHub Actions execution, Skyfair247 feed access, and Telegram delivery have all been verified end to end.

## Current repository state (2026-12-03 audit)

- `Matches.txt` currently contains 48 match entries.
- Resource A and Resource B manifests each contain 48 entries and share the same master-list SHA-256 digest.
- `resource_a/alerted_events.json` contains five persisted deciding-set event IDs.
- The two workflow YAML files contain cron declarations (Resource A: `2-57/5 * * * *`; Resource B: `4-49/15 * * * *`). A cron declaration in a file does not prove the workflow is enabled or that GitHub is dispatching runs. Actual workflow enabled state and current schedule execution were not verified in this audit.
- A scan of current high-risk source/configuration files found no common Telegram bot-token, GitHub-token, PEM private-key, AWS access-key, or credential-assignment patterns. The full Git history has not been completely scanned; do not treat this as proof that no historical secret was ever committed.

Do not treat offline tests, matching manifest counts, or Telegram API acceptance as proof that a user received an iPhone notification.

## Target behavior

- **Resource A:** one Telegram alert when a watched best-of-three match reaches 1–1 sets and the third set has started, including a 0–0 third-set score. Never alert a completed match.
- **Resource B:** remove only a match with an explicit, verified finished status. Retain live, unknown, ambiguous, and missing-status matches.
- Keep alert-delivery state durable and mark an alert delivered only after Telegram confirms acceptance.
- Never put Telegram bot tokens or chat IDs in source files; keep them in GitHub Actions secrets.

## Live-feed verification blocker

The current Python adapter uses a hard-coded API endpoint and request headers that have not been independently verified against the current user-confirmed Skyfair247 website. The request's origin/referer host values may not match that website. The current API payload and field schema, competition coverage (including ITF), and score/status semantics still require verification against live examples.

Until the endpoint, request headers, response schema, match coverage, and score/status semantics are verified against the visible live scoreboard, do not rely on automated alerts or automatic cleanup. An HTTP success alone is not enough.

## GitHub Actions limitations

- Resource A is intended to run on a five-minute cron; Resource B on a fifteen-minute cron. The actual enabled/disabled state must be checked in GitHub Actions.
- GitHub Actions scheduled workflows can be delayed or dropped under load. A 10-second polling loop only runs while its workflow job is alive; it is not continuous 24/7 monitoring.
- A 220-second Resource A poll every five minutes would consume about 31,680 runner-minutes per 30-day month if every scheduled run executes. Private-repository free-tier limits may make that cadence impractical. Public-repository standard runner use is generally free, but public visibility exposes repository contents and history.

## Safe reactivation checklist

1. Verify the live endpoint and request headers from the current site.
2. Capture and validate real response examples, including an in-progress deciding set at 0–0, a progressed third set, and a completed match.
3. Confirm every relevant competition and ITF coverage.
4. Run offline regression tests and a live-feed read-only diagnostic.
5. Verify a Telegram test message and a real Resource A delivery log; separately confirm notification arrival on the iPhone.
6. Confirm the intended upcoming/live fixtures and rebuild/audit both manifests.
7. Verify GitHub Actions workflow enabled state and observe real scheduled executions before relying on automatic alerts.
8. Enable Resource A first; enable Resource B only after its finished-status rule is proven safe.
