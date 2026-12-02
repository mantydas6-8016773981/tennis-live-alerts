# Resource A — Skyfair247 deciding-set alerts

Resource A reads only `skyfair_board.txt`, matches exact player pairs and tournament names against `Matches.txt`, and sends one Telegram alert after the third set has actually started. It stores stable event keys in `resource_a/alerted_events.json`. Missing or malformed snapshots fail closed.
