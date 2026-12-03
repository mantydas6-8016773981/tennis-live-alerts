# Tennis live Telegram alerts — operational status

## Current audited watchlist (2026-12-03)

- **25 watched matches across 7 tournaments.**
- Resource A and Resource B each contain 25 entries with identical match identities and the same master-list SHA-256: `f6f621272e6b9be2f23a12f2818c5d7bab4e8a3e1bd8525a802379529897909a`.
- The master list and both manifests were checked for missing, extra, and duplicate identities: none found.
- Tournament counts:
  - Bogota Challenger 2026: 4
  - Hersonissos Challenger 2026: 8
  - Soma Bay Challenger 2026: 1
  - Temuco Challenger 2026: 2
  - Trnava Challenger 2026: 2
  - WTA Angers 2026: 3
  - WTA Quito 2026: 5
- Two matches were restored after the audit found that earlier refreshes had removed them merely because they were absent from one feed snapshot: **Oceane Dodin vs Mina Hodzic** and **Veronika Podrez vs Weronika Falkowska**. Neither appears in `resource_b/completed_results.json`, so there is no recorded explicit-finished verification for either. They must remain watched until Resource B obtains exact completion evidence.
- `resource_b/completed_results.json` currently records two separately verified removals: Nicolas Jarry vs Ignacio Monzon and Elena Pridankina vs Lisa Pigato.

## Important refresh/cleanup rule

The refresh path now **merges** newly discovered Skyfair247 matches into the existing watchlist. A match missing from one live-feed response is not considered finished and is not deleted. Only Resource B may remove an existing match, and only after its exact tournament/player identity is matched to an explicitly verified finished result. Unknown, ambiguous, missing, or temporarily absent matches are retained.

The refresh regression tests cover:
- adding newly discovered matches;
- retaining existing matches omitted from a feed snapshot;
- retaining the full watchlist when the feed returns zero eligible rows;
- excluding rows explicitly marked finished from new-match discovery;
- rejecting duplicate tournament/player identities.

## Monitoring behavior

- **Resource A:** deciding-set Telegram alerts for best-of-three matches when the score reaches 1–1 sets and the third set has started, including a 0–0 third-set score. It polls for 220 seconds at 10-second intervals, persists only Telegram alert state, requests a Resource B refresh after success, and then queues its next monitor cycle. It also has a five-minute scheduled recovery cadence.
- **Resource B:** the sole writer of `Matches.txt` and the cleanup audit; it rebuilds both resource manifests. It is dispatched after successful Resource A cycles and also runs on `4-49/15 * * * *` (minutes 4, 19, 34, and 49 each hour) as a fallback. It removes only explicitly verified finished matches.
- The standalone resource compiler shares Resource B's `skyfair247-watchlist-writer` concurrency group. Resource A uses a separate monitoring group and no longer commits the master list or manifests, preventing cross-workflow write conflicts.
- GitHub Actions queue and startup delays mean this is best-effort monitoring, not an exact five-minute alert SLA or an always-on service.
- Resource A and Resource B use separate concurrency groups by design. Their commits use pull/rebase before push; a conflicting update can still fail and must be retried rather than force-pushed.

## Live-feed coverage limitations

The adapter reads the Skyfair247 all-events endpoint and maps the observed fields `runnerName1`, `runnerName2`, and `CompetionName`. It filters rows without valid player/tournament identity and rows whose supplied market flags are all false. This verifies parsing of the feed rows returned to the workflow; it does **not** prove that Skyfair247 exposes every competition, every ITF match, or every market shown in the iPhone website. ITF and full-site coverage remain unproven until the feed is compared against representative website listings.

A successful workflow or Telegram API acceptance does not by itself prove that an iPhone notification was displayed. Confirm actual delivery on the device separately.

## Validation snapshot

- Offline regression workflow run #57 completed successfully and includes the new `test_refresh_watchlist.py` retention tests.
- Resource B workflow run #405 completed successfully after restoration: the live feed returned 24 matches, the master watchlist remained at 25, zero matches were verified finished, and zero were deleted. The one watchlist entry absent from that feed snapshot was retained.
- The resource compiler workflow run #63 completed successfully after the two omitted matches were restored, rebuilding both manifests from the 25-entry master list.
- The revised integrity audit workflow run #64 completed successfully after the writer workflow. It verified the master/resource identity and manifest consistency.
- Resource A run #579 completed its 220-second monitor but failed while persisting because Resource A and Resource B had both modified the master list/manifests. The workflow has since been changed so Resource A persists only alert state and dispatches Resource B for list refresh. Run #580 is still using the previous workflow revision; run #581 is queued on the revised workflow and is the first run that can verify the new writer separation.

## Secrets and repository visibility

- Keep `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` only in GitHub Actions secrets; never commit them to source files.
- This repository is public. Public visibility exposes source files and repository history. A current-file scan is not a complete historical secret audit.

