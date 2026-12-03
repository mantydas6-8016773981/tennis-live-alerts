# Resource B — Skyfair247 confirmed-completion cleanup

Resource B rebuilds both manifests from `RetainedMatches.txt`, validates the live-feed parser, previews removals, and removes only an exact tournament/player pair when the feed explicitly confirms a terminal best-of-three result and the match is no longer live. Missing, ambiguous, malformed, or still-live matches are retained. Confirmed removals are recorded in `resource_b/completed_results.json`; both resource manifests are rebuilt after cleanup.
