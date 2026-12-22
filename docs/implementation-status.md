# Implementation status

[Project overview](../README.md) · [Documentation conventions](README.md) · Updated 22 December 2026

[Engineering review and evidence](engineering-review.md) · [Local import example](../training/ingestion/README.md)

## English demonstration

[SetPrism](../demo/README.md) is a synthetic engineering prototype running in the browser with eight weeks of fictional training. The [static export](../demo/EXPORT.md) and Django `/demo/` route share the same template, fixture and calculation code. CSV changes and review marks live only in the open tab. The local interface keeps the roster selection, review actions and exercise switch in place across athlete changes. A phone returns to the filtered list when the athlete is absent after a week change. See the [visual walkthrough and measurements](visual-review.md).

The exporter builds `dist/setprism`. [Netlify configuration](../netlify.toml) limits publishing to that directory. The CSV reader accepts edits to the synthetic template only. There is no live Google Sheets connection. The queue puts flagged lifters first in sheet order. Coach-configurable prioritisation by severity remains a [proposal](../demo/README.md#next-steps).

## Hungarian journal

**Training log prototype**

- Django 5.2, local SQLite, versioned database migrations.
- Login and server-side coach data isolation in all journal views.
- Creating athletes, plans, sessions and prescribed sets.
- Optional block codes, structured exercise identities, prescribed RPE and RIR and explicit percentage references with decimal rounding.
- Separate original performance with reps, kg, optional RPE and notes. Coach corrections append snapshots and preserve the original.
- Mobile-friendly server-rendered UI, save feedback and partial logging status.
- Repeating an identical submission does not duplicate; a different submission does not overwrite the earlier performance.
- Synthetic demo data for an existing account, without changing passwords.
- Automated functional and access tests, GitHub Actions workflow.

**CSV and Google Sheets transfer**

CSV export, plus a structural preview of an uploaded CSV or a published Google Sheets CSV link. These web previews are read-only. A separate local CSV command validates a versioned block format and optionally saves one new block with row lineage and replay protection. No private Google authentication. [State and decisions](data-transfer/README.md).

**Athlete memory and MCP server**

Per-athlete memory uses fixed categories and revision-checked edits and decisions. An identical open entry is refused. Similar wording is saved with a possible-repeat hint, so a changed complaint is not lost. Both MCP memory tools require in-app approval, even when a client reports an explicit request. A local stdio MCP server exposes one coach's athletes, memory and training log to an AI client. The athlete context holds the last five sessions and the number of older ones, which a read-only paged tool returns by date range and exercise. [State and decisions](../memory/README.md).

**Plan versions and session changes**

Plans have a version number; a session without logged sets can be moved or skipped, the remaining sets of a partially logged session can be moved to a new continuation session, and several sessions can be rescheduled as one batch (one version, all or nothing), always through a proposal with a before/after view and coach approval. Memory entries can be edited under the same rules as new ones. A proposal goes stale only if one of its own sessions changed after it was made (per-session check); AI memory proposals that overlap an open entry are marked as a possible repeat instead of being refused; skipped sessions cannot be logged. The AI can propose such changes through the MCP server, but cannot apply them. [State and decisions](../training/README.md).

Reopening a closed decision shows the stored event. New partial transfers retain the exact moved set IDs. Remaining-set approvals compare the signed reviewed set list with the current source inside the write transaction. A change that is still eligible requires a new decision. An ineligible proposal becomes stale.

**Testability, observability and stability**

Lint (ruff) and branch coverage with an 85% gate in CI; request IDs, request and domain event logs without personal text; public `/healthz`; SQLite WAL with busy timeout and immediate write transactions for the web and MCP processes; verified backups with retention and a timeout; error-isolated MCP tool calls; Hungarian 404/500 pages and a 409 conflict page; basic security headers. [State and decisions](../ops/README.md).

Restore command with a safety copy and a recorded restore drill; a backup scheduling script (tried, then unregistered at the user's request; backups are manual); a demo login command; a browser check of the main flows at phone width.

**Interface redesign**

A "training logbook" look chosen to avoid generic AI-generated UI patterns: paper-and-ink colours with one signal colour for pending items, condensed headings, tabular figures, lists and a real set table instead of card grids, concrete wording, light and dark mode. The dashboard now shows how many changes and memory proposals wait per athlete. [State and decisions](../static/README.md).

## Local verification

- 151 Django tests passed with 97% combined statement and branch coverage under the repository configuration. Ruff, Django system checks and migration drift checks passed. The [migration test](../training/test_migrations.py) exercises legacy data on the Django test database.
- A separate fresh synthetic SQLite database returned `created` then `replayed` for the same file. Counts remained one plan, three sessions, eight prescriptions, five original performances and eight source links.
- Six local processes ran 50 synthetic operations each. The existing web/MCP concurrency check reported no unexpected errors or invariant failures.
- A separate manual check used two threads with independent connections to a disposable SQLite database. Simultaneous imports produced one creation and one replay. Two corrections for revision zero produced one saved correction. Competing approval and rejection produced one memory decision. In each revision conflict the second write was refused. These three cases are local observations outside the automated suite.
- Nine JavaScript tests and six [local Chrome regressions](../demo/review.browser.mjs) passed on the synthetic demo. The private journal's rendered session with expanded history, correction form and prescription form also fit 375 px and 1280 px in headless Chrome with the local stylesheet.
- Published sheet downloads use simulated responses in tests. No third-party AI client, live spreadsheet, personal database, hosted CI run or public deployment was used for this verification.

## Current limits

The journal targets local, coach-operated use. The authenticated transfer screen previews external data and cannot apply a workbook to a plan. Athlete logins, load or exercise changes through proposals, editing original prescriptions, updating existing blocks from spreadsheets and a private Google connection are outside the current implementation. A production rollout would require separate operational, privacy, access and concurrency reviews.

## Next technical checks

- Recheck [approval behaviour](plan-change-regressions.md) under simultaneous writers before changing database backends.
- Exercise the [MCP guide](mcp-trial.md) with synthetic data if evaluating a third-party client.
- Verify the static demonstration on physical phones and additional browser engines.
