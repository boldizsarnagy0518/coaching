# User interface and forms

[Project overview](../README.md) · Updated 21 December 2026

This module serves the Hungarian journal. Its review and history pages share the same access checks.

## Responsibility

The HTML screens served by Django. Input validation and data isolation are the backend's job; templates are not a permission boundary. UI text is Hungarian by design (see [AGENTS.md](../AGENTS.md)).

## Current state

| File | Screen |
|---|---|
| [base.html](base.html) | Header with brand, athlete link and logout, prototype note, status messages |
| [404.html](404.html), [500.html](500.html) | Error pages; the 500 page is standalone so it renders even if the layout fails |
| [training/conflict.html](training/conflict.html) | 409 page when a log submission would overwrite earlier data or the session is skipped |
| [registration/login.html](registration/login.html) | Coach login with a one-line description of what the app holds |
| [training/dashboard.html](training/dashboard.html) | Athlete list with plan and memory counts and red tags for pending changes and memory proposals; total items waiting in the header |
| [training/athlete.html](training/athlete.html) | One athlete: memory button, plan list with session count, version and pending changes, CSV links |
| [training/plan.html](training/plan.html) | Dated session list with logged/total or status tags, version number, reschedule button, pending changes (a batch listed once), change history |
| [training/session.html](training/session.html) | [Targets](training/targets.html), current results, source rows, notes and [correction history](training/performance.html) alongside session actions |
| [training/change_history.html](training/change_history.html) | Read-only closed decisions from stored outcomes, with no pending controls or simulated continuations |
| [training/plan_change.html](training/plan_change.html) | Pending review with a signed set list for partial moves and a before/after table with notes (kept/moved sets, new continuation session), same-day conflict, approve/reject |
| [training/form.html](training/form.html) | Shared data entry form; views can set the back link, an intro line and the submit label (also used for the reschedule form, one date per session) |
| [training/transfer.html](training/transfer.html) | CSV / Google Sheets structural preview |
| [memory/athlete_memory.html](memory/athlete_memory.html) | Athlete memory: pending AI proposals, active entries by category, new entry form, revision checks and [previous wording](memory/revisions.html) |

**Not done:** athlete self-service UI, drag-and-drop weekly planner, offline drafts. "Partially completed" is derived from the number of log records; it is not a separate session status model.

## Decisions and reasoning

| Decision | Why? | Consequence / limit |
|---|---|---|
| Lists and tables instead of card grids; concrete wording instead of slogans | Coaches scan and compare; generic card grids and slogans read as template/AI output (see [static](../static/README.md)) | Each new screen needs its own specific wording |
| Server-rendered HTML | The first data path of a side project needs fewer separate technologies | Every action currently needs a server connection |
| Every form links back to the page it was opened from (athlete, plan or session) | Review found that new-plan, new-session and new-set forms all led back to the athlete list | Views pass `back_url` and `back_label` |
| Shared layout and form template | New screens stay consistent with less duplicated code | A specialised logging experience is a later refinement |
| Prescription and actual value shown together | The difference can be checked | No trend or professional evaluation yet |
| Redirect after save | The user sees the saved state | Protection against resubmission is provided by the backend in addition |
| Success message only after a save or an identical resubmission | Invalid data must not look successfully recorded | A conflict shows a 409 page with a link back |

## Verification

[Correction tests](../training/test_performance.py) exercise the forms, history and conflicts. The [functional tests](../training/tests.py) and the [memory tests](../memory/tests.py) check responses, the displayed saved state, partial logging and HTML escaping. Browser checks on the demo database: the main flows at 375 px (17 October 2026), and after the redesign the dashboard, plan, session table, memory page and change preview at 375 px light/dark and 1280 px. A real-device and accessibility audit has not been done.

## Next step

A separate usability trial is needed to measure whether logging on a phone can be completed without help. Styling decisions: [static](../static/README.md).
