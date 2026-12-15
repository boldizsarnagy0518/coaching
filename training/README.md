# Athletes, plans and training log

[Project overview](../README.md) · Updated: 13 December 2026

## Responsibility

The athlete → plan → session → prescribed set → actual performance workflow, plus versioned session changes with a before/after view and coach approval: move or skip a session, move the remaining sets of a partially logged session, or reschedule several sessions at once. Currently the coach records the data; athletes have no account of their own.

## Current state

| Sub-part | Works | Still missing |
|---|---|---|
| Athlete | Name, assignment to a coach, own list | Detailed profile, athlete login |
| Plan and session | Plan title, session name, scheduled date, session status (planned/skipped), plan version number | Adding or removing sessions as part of a change |
| Plan changes | Move or skip one unlogged session; move the unlogged sets of a partial session to a new continuation session; reschedule several unlogged sessions as one batch (e.g. 3 → 4 training days). Proposal → before/after view → approve or reject; a batch is approved or rejected as a whole and creates one version; a proposal whose own session was changed meanwhile is refused as stale | Load, volume and exercise changes; automatic suggestions of a new weekly pattern |
| Prescribed set | Free-text exercise variant, reps, kg | Exercise catalogue, swaps and target RPE |
| Actual performance | Reps, kg, optional RPE, recording time | Later correction, separate actual session time |
| Submission | An identical repeated request does not duplicate; conflicts return a 409 page with a link back to the session; every outcome is logged as an event | Log correction workflow |
| Access | Every app view filters by the logged-in coach | Shared coaching, athlete role |
| CSV transfer | Export and read-only CSV / Google Sheets preview | Column mapping and approved import, see [data transfer](../docs/data-transfer/README.md) |
| Athlete page | Link to the athlete memory with active and pending counts | The memory itself lives in the [memory module](../memory/README.md) |

Main files: [models.py](models.py) data, [forms.py](forms.py) input, [views.py](views.py) workflow and permissions, [urls.py](urls.py) routes, [transfers.py](transfers.py) CSV reading and restricted download, [plan_changes.py](plan_changes.py) change rules and versioning, [tests.py](tests.py), [test_transfers.py](test_transfers.py) and [test_plan_changes.py](test_plan_changes.py) checks.

## December reliability changes

Closed changes use the dates, status, result version, continuation ID and moved count recorded with each decision. They never project current sessions through the pending preview. Unavailable history stays unknown.

A remaining-set review now displays each prescription and whether it moves. The service signs a digest of those exact IDs, values and logging states bound to the proposal and coach. Submit the proof returned by `remaining_review` with `approve`. Missing or changed evidence requires a fresh review while still eligible. An ineligible session closes as stale. Other sessions can still change. Plan-first transactions recheck set creation and logging alongside approvals, and an unexpected transfer count rolls back the operation. See the [regression notes](../docs/plan-change-regressions.md).

## Data relations

`User → Athlete → TrainingPlan → TrainingSession → PlannedSet → SetLog`

`TrainingPlan → PlanChange → TrainingSession` (each change records the plan version it was based on, the old and new date or status, and the version it produced; batch items share a `batch` id; a remaining-sets move records the continuation session and the number of moved sets)

At most one performance record can belong to a prescribed set. Prescribed and actual values are kept in separate fields and separate records. Creating a log entry does not modify the prescription. Plan history is kept as an event log of approved changes (with before/after values), not as full snapshots of every plan version; prescribed sets themselves are not versioned yet.

## Decisions and reasoning

| Decision | Why? | Consequence / limit |
|---|---|---|
| Separate prescription and performance | What the coach asked for and what happened remain comparable | Plan adjustment will need a link to plan versions |
| One log record per set | A clear first logging model with a uniqueness constraint enforced by the database | Extra attempts and corrections cannot yet be handled as separate events |
| Unique submission UUID | A network retry must not create a new performance record | Repeating the same UUID with the same data is accepted; different content is a conflict |
| Database transaction and uniqueness constraint | Duplication is prevented not only by the UI | Load testing of concurrent requests is still missing |
| Server-side coach filtering | An athlete ID sent by the client is not a permission | Every new read/write view needs the same filter |
| Actual reps may be zero, RPE optional | Failed sets and missing estimates can also be recorded | A logged set is not necessarily a successful set |
| Weight as decimal kg | Prescription and performance are exactly comparable | No pounds or unit conversion |
| `PROTECT` on relations | History cannot be deleted accidentally by cascading | The final data-protection deletion process is separate work |
| Changes are proposals first, also for the coach | The core of the product is the reviewable before/after step | Two clicks instead of one for simple moves |
| Version number + change records instead of full plan snapshots | Small, readable history that covers moves and skips | Load or exercise changes will need prescription versioning |
| Staleness per session (`changed_in_version` vs the proposal's `base_version`) | An approval must not overwrite a session that changed after the proposal was made; changes to other sessions are irrelevant to it. Decided on 8 November, replacing the earlier plan-wide check that made every other pending proposal stale | A batch goes stale if any of its sessions changed. New same-day collisions are not a staleness reason; the before/after view shows them |
| Only unlogged sessions can be moved or skipped; skipped sessions cannot be logged | Logged work is never rewritten or duplicated | A partial session uses the remaining-sets move instead |
| Remaining sets move to a new continuation session | Logged sets stay with the day they were done; the rest gets its own date | The continuation is a separate session titled "… (folytatás)" |
| Batch reschedule: all or nothing, one version | A new weekly pattern must not be half applied | If any session got logged meanwhile, the whole batch goes stale |
| "Today" is `timezone.localdate()` everywhere (views, MCP tools, demo data, tests) | `date.today()` follows the operating system's zone on Windows, so after a move abroad "upcoming" and "movable" sessions could differ from the app's configured zone around midnight | The app's day is the one in `TIME_ZONE` (currently Europe/Budapest) |
| A session may appear only once in a batch; a skipped session accepts no new sets | Two moves of one session in a batch would silently apply the last one (possible through the AI tool); sets added to a skipped session could never be logged | The AI tool also rejects a move without a date instead of ignoring it |
| Pending-proposal cap counts a batch once | A reschedule of many sessions is one decision for the coach | A batch is limited to 20 sessions |
| AI can only propose (`source=ai`, reason required) | The coach keeps control of the plan | Proposals still have to be reviewed in the app |

The ranges 1–100 target reps, 0–100 actual reps and 1–10 RPE are **input limits**, not professional load recommendations. Formal validity does not prove that a training plan is appropriate.

## Verification

Run `uv run python manage.py test training` from the project root. The module's three test files contain 64 tests in total:

- [tests.py](tests.py), 16 tests: the `--weeks` demo option, the full creation path, blocking another coach's access, resubmission, conflicts, invalid values, optional RPE, partial logging, CSRF, HTML escaping, repeatable demo data with ASCII-only output, and the demo coach command.
- [test_transfers.py](test_transfers.py), 12 tests: CSV export and preview, URL and redirect restrictions, access control, and that the preview page shows no error on first load.
- [test_plan_changes.py](test_plan_changes.py), 36 tests, including approval drift, rollback, scoped historical outcomes, replay, permissions and fresh review. Other cases include a session only once per batch, a date for every AI reschedule move, form back links and no new sets on a skipped session, per-session staleness (other sessions changing keeps a proposal valid, its own session changing makes it stale, batches), list ordering after changes (annotated querysets ignore Meta.ordering), dashboard and athlete-page counts that treat a batch as one item, remaining-sets moves (result, rules, staleness, session-page button), batches (one version, all-or-nothing staleness, rules, reject, view and plan listing, AI tool), the change form's link back to the session, move and skip with versioning, stale proposals, logged sessions, input rules, same-day conflict in the preview, the full view flow, access isolation and the AI proposal tool.

All 64 training tests passed locally. The [project checks](../.github/workflows/README.md) cover the full suite.

## Next step

1. Versioned prescriptions, so load and exercise swaps can go through the same approval.
2. Adding or removing sessions inside a proposal (e.g. when going from 3 to 4 days needs a new session, not only new dates).

The module does not re-plan automatically, does not call AI itself and gives no injury-management advice.

Related details: [database migrations](migrations/README.md), [demo data](management/README.md), [user interface](../templates/README.md).
