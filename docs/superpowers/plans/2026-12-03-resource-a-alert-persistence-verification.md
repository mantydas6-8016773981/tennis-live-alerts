# Resource A Alert Persistence Verification Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prove that Resource A sends a deciding-set alert once, persists delivery state safely, and does not lose or duplicate alerts when GitHub Actions runs concurrently or refreshes tracked files.

**Architecture:** Keep the current Skyfair247.live feed adapter, Resource A matcher, Telegram sender, and GitHub Actions workflow. First verify the latest persistence change against the exact previous failure; then add narrowly scoped regression coverage for the commit/rebase/push path and delivery idempotency. Do not redesign the feed or change Resource B in this plan.

**Tech Stack:** Python, pytest, GitHub Actions YAML, GitHub Contents/Actions APIs, Telegram Bot API.

**Spec:** Existing Resource A behavior and constraints in `README.md`, `skyfair247_alert.py`, `skyfair247_source.py`, `.github/workflows/tennis-alert.yml`, and `resource_a/alerted_events.json`.

## Global Constraints

- Use only Skyfair247.live as the tennis feed source.
- Do not expose or request Telegram bot tokens or chat IDs.
- Alert only when a best-of-three match is live at 1–1 sets and the third set has started, including 0–0; recover if first observed after the third set has progressed.
- Never alert a completed match.
- Send at most one successful alert per match across workflow runs and restarts.
- Persist delivery state only after Telegram confirms success.
- Failed sends remain retryable; a confirmed send must not be resent on the next run.
- Preserve Resource A and Resource B as separate resources; this plan changes Resource A only.
- GitHub Actions scheduled polling is not exact-second or guaranteed 24/7 monitoring.

## Review Focus

- A Telegram send succeeds but the state commit/push fails: verify next run does not send a duplicate.
- A Telegram send fails transiently: verify delivery state is not marked complete and retry occurs.
- A run refreshes tracked watchlist files before persisting alert state: verify persistence does not fail due to unrelated worktree edits.
- Two workflow runs overlap: verify they cannot both send the same match alert.
- A match is already completed when first observed: verify no alert is sent.

---

### Task 1: Verify the latest persistence commit against the original failure

**Files:**
- Inspect: `.github/workflows/tennis-alert.yml`
- Inspect: `resource_a/alerted_events.json`
- Inspect: `skyfair247_alert.py`
- Inspect: workflow run logs for the original failed run and any run on commit `76b2513aa2bce58c9f3eaacc19a9b30b2e34b3a9`

**Interfaces:**
- Consumes: current Resource A workflow and persisted alert-state JSON.
- Produces: a documented pass/fail result for the exact persistence path.

- [ ] Confirm whether a workflow run actually executed on commit `76b2513aa2bce58c9f3eaacc19a9b30b2e34b3a9`.
- [ ] If no run exists, manually dispatch Resource A from GitHub Actions; do not infer success from the commit alone.
- [ ] Inspect every step, especially Telegram send and Persist alert state.
- [ ] Verify the remote `resource_a/alerted_events.json` contains the delivered event only after Telegram success.
- [ ] Record run ID, commit SHA, Telegram response evidence (without secrets), and final state-file contents.

**Pass condition:** the workflow completes successfully, state is pushed to the repository, and the delivered event is present exactly once. If the run fails, stop and return to root-cause investigation before editing more code.

### Task 2: Add a regression test for dirty-worktree persistence

**Files:**
- Modify: the Resource A persistence helper or workflow script identified in Task 1.
- Test: existing Resource A test suite; add a focused test file only if no suitable test module exists.

**Interfaces:**
- Consumes: the actual persistence implementation identified in Task 1.
- Produces: an automated regression test proving runtime watchlist edits do not block alert-state persistence.

- [ ] Write a failing test that stages the alert-state file while leaving a separate tracked watchlist file modified.
- [ ] Run the focused test and confirm it reproduces the original failure mode.
- [ ] Implement the smallest correction that commits/pushes only the intended alert-state change without silently discarding required data.
- [ ] Run the focused test and the full offline regression suite.
- [ ] Commit the test and minimal implementation separately from unrelated changes.

**Pass condition:** the regression test fails before the correction and passes afterward; all existing offline tests pass.

### Task 3: Prove delivery idempotency across restart and retry

**Files:**
- Inspect/modify: `skyfair247_alert.py`
- Inspect/modify: Resource A alert-delivery tests.
- Inspect: `resource_a/alerted_events.json`

**Interfaces:**
- Consumes: Telegram sender result and persisted alert identity.
- Produces: deterministic one-successful-alert-per-match behavior.

- [ ] Test Telegram timeout/connection failure: state must remain pending and retry on the next run.
- [ ] Test Telegram explicit rejection: state must not be marked delivered.
- [ ] Test Telegram success: state must be persisted after success.
- [ ] Restart the alert process with persisted state and prove the same match is not sent again.
- [ ] Test two overlapping runs against the same match; if the current design cannot serialize claims, document the race and design a minimal atomic claim/lock before implementing it.

**Pass condition:** all delivery-state transitions are tested, and the same match cannot produce two confirmed Telegram sends under the supported execution model.

### Task 4: Verify deciding-set boundaries and completed-match exclusion

**Files:**
- Inspect/modify: `skyfair247_source.py`
- Inspect/modify: `skyfair247_alert.py`
- Test: `test_skyfair247_source.py`, `test_alert_delivery.py`, and existing Resource A matching tests.

**Interfaces:**
- Consumes: parsed live score/status from the existing feed adapter.
- Produces: a strict eligibility decision for Resource A.

- [ ] Test 1–1 sets with third-set score 0–0 and live status: alert eligible.
- [ ] Test 1–1 sets with third-set score progressed and live status: alert eligible.
- [ ] Test 1–0 sets: not eligible.
- [ ] Test terminal/completed status: not eligible, even if score text resembles a third set.
- [ ] Test unknown or malformed status: fail closed; do not send.
- [ ] Test an event first seen after completion: do not send.

**Pass condition:** only explicitly live third-set matches are eligible; all ambiguous or completed states are excluded.

### Task 5: Verify scheduled execution separately from code correctness

**Files:**
- Inspect: `.github/workflows/tennis-alert.yml`
- Inspect: GitHub Actions run history and schedule-triggered events.

- [ ] Confirm the Resource A schedule is present on the default branch.
- [ ] Observe at least two distinct schedule-triggered runs, not only push or manual runs.
- [ ] Verify both runs complete and the polling step executes.
- [ ] Verify Telegram credentials are present only as GitHub Secrets (report SET/UNSET, never values).
- [ ] Compare actual run start times and document the polling delay/limitations.

**Pass condition:** at least two scheduled executions are evidenced. Do not describe GitHub Actions as continuous 24/7 or exact-second monitoring.

## Final acceptance criteria

- The original dirty-worktree persistence failure is reproduced by a regression test and prevented by a tested correction.
- Telegram success is followed by durable state persistence.
- Failed Telegram sends remain retryable.
- A delivered match is not alerted again after restart or overlapping execution.
- Deciding-set eligibility and completed-match exclusion pass their boundary tests.
- At least two scheduled runs are verified independently of manual runs.
- The final report separates code/test evidence, workflow execution evidence, and actual Telegram delivery evidence.
