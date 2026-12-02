# Resource B — Skyfair247 explicit-finished cleanup

Resource B reads only `skyfair_board.txt`. It removes a master-list row only when that snapshot explicitly marks the exact tournament and player pair as `finished`. Missing, ambiguous, absent, or malformed data never removes a match. Both resource manifests are rebuilt and validated after cleanup.
