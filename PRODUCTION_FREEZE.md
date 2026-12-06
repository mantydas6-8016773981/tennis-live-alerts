# Production freeze policy — Tennis deciding-set alerts

## Production identity
- Production branch: `main`.
- Protected snapshot: `stable-freeze-2026-12-06`.
- The snapshot is a recovery reference, not a second production branch.

## Behavior that must not change without explicit owner approval
1. Alert only a best-of-three match when the sets are exactly 1–1 and the third set has started.
2. Do not send set-score updates, completed-match alerts, email, or alerts for unselected matches.
3. Keep Telegram as the only notification channel.
4. Keep Resource A (deciding-set monitoring and Telegram delivery) separate from Resource B (verified finished-match cleanup and watchlist reconciliation).
5. Never silently delete a match merely because it is temporarily absent from a feed.
6. Do not change Telegram secrets or print secret values in logs.

## Change control
- No experimental or speculative changes directly on `main`.
- Every proposed code/workflow change must be reviewed against this policy.
- The Production Regression Guard must pass before a proposed change is merged.
- Any change to alert conditions, notification formatting, source mapping, concurrency, polling, or cleanup requires explicit owner approval.
- Keep the dated stable branch unchanged as the rollback reference. Create a new dated snapshot before any approved production change.

## Operational limits
- GitHub Actions scheduling, runner startup, upstream feed availability, network connectivity, and Telegram delivery are external dependencies. No workflow can guarantee zero delay or zero missed alerts.
- A green test suite proves tested logic, not continuous live-feed correctness. Continue checking real workflow runs and Telegram delivery.
- If the live feed is unavailable or its schema is unknown, fail closed and investigate; do not invent score mappings.
