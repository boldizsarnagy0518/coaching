# Plan review and history regressions

[Training journal](../training/README.md) · [Service](../training/plan_changes.py) · [Regression tests](../training/test_plan_changes.py) · Updated 21 December 2026

## A coach must approve exactly the remaining work they reviewed

With three prescribed sets, log the first and propose moving the rest. Open the approval form. In a second tab log the second set. Previously the first tab could silently approve the transfer of just one set.

The form now presents the set list used to calculate the signed review. The signature binds the coach and proposal to a digest of the affected session, dates, prescribed sets including exercise codes, effort targets and percentage inputs, logged states and proposal version. The service rechecks authority and eligibility and regenerates the digest in the write transaction.

| Change after opening the form | Expected outcome |
|---|---|
| A remaining set is logged, added, replaced or edited, but the session is still eligible | Show the updated list. Require a second decision. Keep the proposal open and leave the plan version unchanged. |
| All work is now logged or the affected session is stale | Store the stale outcome. Do not create a continuation. |
| Another session on this plan changes | The review remains usable if the affected session and reviewed sets still match. |
| Missing, altered or misbound proof | Require a fresh review. Check coach ownership independently. |
| The conditional update moves fewer sets than authorised | Roll back the entire operation, including the version change. |
| A logging form still targets a set that has moved | Reject the old session reference with HTTP 409. Preserve the existing logs. |

The journal coordinates participating writers through the plan service. SQLite uses an immediate write transaction. Review tests exercise the two request orders sequentially. A simultaneous PostgreSQL race remains untested.

## Closed decisions must show the stored outcome

Approve a transfer of two unlogged sets. Later move the continuation again and log a set. Opening the earlier decision used to run a fresh preview and report an empty hypothetical continuation. The [history template](../templates/training/change_history.html) now reads recorded dates, status, result version, continuation ID and moved count. New decisions also store the exact set IDs that moved. Missing historical fields stay unknown. Rejected and stale proposals never claim that a move happened.

Only pending changes use [live previews](../templates/training/plan_change.html). Batches are scoped to a plan as well as a batch ID. A second coach cannot access the decision.

## Verification

Run `uv run python manage.py test training.test_plan_changes`. In `PartialAndBatchTests`, start with `test_partial_log_after_review_requires_fresh_approval` and `test_closed_history_reports_one_real_continuation`. These use the actual HTTP review pages and check persisted results. Further cases exercise other coaches, changed set identities, replay, rollback, missing proof and batch isolation.
