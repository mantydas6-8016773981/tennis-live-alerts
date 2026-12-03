# Tennis live Telegram alerts — operational status

## Current status: LIVE RUN VERIFIED; CONTINUOUS CHAIN PENDING VERIFICATION

The repository is public. The live alert service must not be described as active or reliable until GitHub Actions execution, Skyfair247 feed access, and Telegram delivery have all been verified end to end.

## Current repository state (2026-12-03 audit)

- `Matches.txt` currently contains 48 match entries.
- Resource A and Resource B manifests each contain 48 entries and share the same master-list SHA-256 digest.
- `resource_a/alerted_events.json` contains five persisted deciding-set event IDs.
- Resource A is enabled and has started successfully (run #471, push-triggered). Its offline tests and live watchlist refresh steps passed. The 220-second monitoring step is still running; the next-cycle self-dispatch has not yet been verified.
- Resource A now uses a self-dispatch chain after successful runs, with an hourly cron at `2 * * * *` as a recovery watchdog. This is best-effort; GitHub queue delays can still extend the interval. Resource B retains its `4-49/15 * * * *` schedule.
- The last completed Resource A monitor (run #469) parsed 48 feed rows, matched all 48 watchlist entries, and found zero deciding-set alerts pending. This confirms feed retrieval/parsing and watchlist matching for that run, not that every match on the website was covered or that an alert arrived on the iPhone.
- A scan of current high-risk source/configuration files found no common Telegram bot-token, GitHub-token, PEM private-key, AWS access-key, or credential-assignment patterns. The full Git history has not been completely scanned; do not treat this as proof that no historical secret was ever committed.

Do not treat offline tests, matching manifest counts, or Telegram API acceptance as proof that a user received an iPhone notification.

## Target behavior

- **Resource A:** one Telegram alert when a watched best-of-three match reaches 1–1 sets and the third set has started, including a 0–0 third-set score. Never alert a completed match.
- **Resource B:** remove only a match with an explicit, verified finished status. Retain live, unknown, ambiguous, and missing-status matches.
- Keep alert-delivery state durable and mark an alert delivered only after Telegram confirms acceptance.
- Never put Telegram bot tokens or chat IDs in source files; keep them in GitHub Actions secrets.

## Live-feed verification blocker

The current Python adapter successfully fetched and parsed 48 feed rows in the latest completed monitor, and all 48 current watchlist entries matched. However, the API payload and score/status semantics have not yet been independently compared row-by-row with the live website, and complete competition coverage (including ITF) is not yet proven. Continue treating coverage and score interpretation as a verification item; a successful HTTP response alone is not proof of complete coverage.

## GitHub Actions limitations

- Resource A runs a 220-second polling window, then requests its successor through `workflow_dispatch`; an hourly scheduled run is the recovery watchdog. Resource B retains its fifteen-minute cron.
- GitHub Actions can delay queued jobs. The chain improves continuity after a successful run but does not provide an exact 5-minute SLA or true always-on monitoring.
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
