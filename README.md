# Tennis live Telegram alerts — operational status

## Current status: PAUSED

Automatic Resource A alerts and Resource B cleanup are disabled. Both workflows currently support manual dispatch only. The master watchlist and both resource manifests are intentionally empty, so no match alerts will be sent until a verified match list is restored.

Do not treat a successful integrity audit or offline test as proof that live monitoring or Telegram delivery is running.

## Target behavior

- **Resource A:** one Telegram alert when a watched best-of-three match reaches 1–1 sets and the third set has started, including a 0–0 third-set score. Never alert a completed match.
- **Resource B:** remove only a match with an explicit, verified finished status. Retain live, unknown, ambiguous, and missing-status matches.
- Keep alert-delivery state durable and mark an alert delivered only after Telegram confirms acceptance.
- Never put Telegram bot tokens or chat IDs in source files; keep them in GitHub Actions secrets.

## Live-feed verification blocker

The current Python adapter contains a hard-coded API endpoint and request headers that have not been verified against the current user-confirmed website. The request's origin/referer host values do not match that website. The current API payload and field schema have not been independently confirmed from the live site.

Until the endpoint, request headers, response schema, match coverage (including ITF), and score/status semantics are verified against live examples, do not enable scheduled alerts or automatic cleanup. An HTTP success alone is not enough; verify actual event rows and compare them with the visible live scoreboard.

## Current GitHub Actions limitations

- `.github/workflows/tennis-alert.yml`: manual dispatch only; automatic schedule is disabled.
- `.github/workflows/cleanup-completed-matches.yml`: manual dispatch only; automatic schedule is disabled.
- GitHub Actions scheduled workflows have a minimum five-minute interval and can be delayed or dropped under load. A 10-second loop inside one workflow run does not provide continuous 24/7 monitoring.
- The existing Resource A script polls every 10 seconds only while its workflow process is running. It does not remain alive after the workflow ends.

## Safe reactivation checklist

1. Verify the live endpoint and request headers from the current site.
2. Capture and validate real response examples, including an in-progress deciding set at 0–0, a progressed third set, and a completed match.
3. Confirm every relevant competition and ITF coverage.
4. Run offline regression tests and a live-feed read-only diagnostic.
5. Verify a Telegram test message and a real Resource A delivery log.
6. Restore only confirmed upcoming/live fixtures with tournament labels, then rebuild and audit both manifests.
7. Enable Resource A first; enable Resource B only after its finished-status rule is proven safe.

## Recent offline verification

The repository's latest offline regression run completed successfully on 2026-12-02: 46 tests passed. The latest watchlist integrity audit also passed and confirmed that the master list and both manifests contain zero matches. These are code/integrity checks only; they do not verify live-feed access or live Telegram delivery.
