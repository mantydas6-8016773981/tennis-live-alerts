# Resource B — Skyfair247 completed-match cleanup

`completed_match_cleanup.json` is generated from `Matches.txt` by `match_processing.py`.

Provider: Skyfair247.

Resource B starts automatically after every Resource A workflow completion, including a failed run, and can also be started manually. It consumes only the verified final-result handoff at `resource_a/final_results.json`.

A match is removed only when the event ID, exact player pair, tournament, terminal set score, and winner all validate against the master watchlist. Missing, ambiguous, conflicting, or mismatched results are retained. After a removal, Resource B rebuilds and validates both Resource A and Resource B manifests from the updated `Matches.txt`.
