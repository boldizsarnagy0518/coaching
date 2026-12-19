# Implementation status

[Project overview](../README.md) · [Documentation conventions](README.md) · Updated 19 December 2026

## English demonstration

[SetPrism](../demo/README.md) runs in the browser with eight weeks of synthetic training. The [static export](../demo/EXPORT.md) and Django `/demo/` route share the same template, fixture and calculation code. CSV changes and review marks live only in the open tab. [Visual walkthrough](visual-review.md).

The exporter builds `dist/setprism`. [Netlify configuration](../netlify.toml) limits publishing to that directory. The CSV reader accepts edits to the synthetic template only. There is no live Google Sheets connection. The queue puts flagged lifters first in sheet order. Coach-configurable prioritisation by severity remains a [proposal](../demo/README.md#next-steps).

## Hungarian journal

**Training log prototype**

- Django 5.2, local SQLite, versioned database migrations.
- Login and server-side coach data isolation in all journal views.
- Creating athletes, plans, sessions and prescribed sets.
- Actual performance in a separate record: reps, kg, optional set RPE.
- Mobile-friendly server-rendered UI, save feedback and partial logging status.
- Repeating an identical submission does not duplicate; a different submission does not overwrite the earlier performance.
- Synthetic demo data for an existing account, without changing passwords.
- Automated functional and access tests, GitHub Actions workflow.

**CSV and Google Sheets transfer**

CSV export, plus a structural preview of an uploaded CSV or a published Google Sheets CSV link. Nothing is imported yet. No private Google authentication. [State and decisions](data-transfer/README.md).

**Athlete memory and MCP server**

Per-athlete curated memory with fixed categories, near-duplicate rejection, reasoned AI proposals that need coach approval, and resolve/reactivate. A local stdio MCP server exposes one coach's athletes, memory and recent sessions to an AI client. [State and decisions](../memory/README.md).

**Plan versions and session changes**

Plans have a version number; a session without logged sets can be moved or skipped, the remaining sets of a partially logged session can be moved to a new continuation session, and several sessions can be rescheduled as one batch (one version, all or nothing), always through a proposal with a before/after view and coach approval. Memory entries can be edited under the same rules as new ones. A proposal goes stale only if one of its own sessions changed after it was made (per-session check); AI memory proposals that overlap an open entry are marked as a possible repeat instead of being refused; skipped sessions cannot be logged. The AI can propose such changes through the MCP server, but cannot apply them. [State and decisions](../training/README.md).

Reopening a closed decision now shows the stored event. Remaining-set approvals compare the signed reviewed set list with the current source inside the write transaction. A change that is still eligible requires a new decision. An ineligible proposal becomes stale.

**Testability, observability and stability**

Lint (ruff) and branch coverage with an 85% gate in CI; request IDs, request and domain event logs without personal text; public `/healthz`; SQLite WAL with busy timeout and immediate write transactions for the web and MCP processes; verified backups with retention and a timeout; error-isolated MCP tool calls; Hungarian 404/500 pages and a 409 conflict page; basic security headers. [State and decisions](../ops/README.md).

Restore command with a safety copy and a recorded restore drill; a backup scheduling script (tried, then unregistered at the user's request; backups are manual); a demo login command; a browser check of the main flows at phone width.

**Interface redesign**

A "training logbook" look chosen to avoid generic AI-generated UI patterns: paper-and-ink colours with one signal colour for pending items, condensed headings, tabular figures, lists and a real set table instead of card grids, concrete wording, light and dark mode. The dashboard now shows how many changes and memory proposals wait per athlete. [State and decisions](../static/README.md).

**Verification** covered 113 passing Django tests with 97% coverage including branches, alongside nine passing JavaScript tests. Ruff, Django checks and the migration check passed. The English demo was inspected in a browser including phone viewports. The earlier multi-process check and manual stdio MCP smoke test were not repeated in this phase. Journal downloads use a simulated response in tests. An independent trial with a coach remains open.

## Current limits

The journal targets local, coach-operated use. The authenticated transfer screen previews external data and cannot apply a workbook to a plan. Athlete logins, load or exercise changes through proposals, editing past logs and a private Google connection are outside the current implementation. A production rollout would require separate operational, privacy, access and concurrency reviews.

## Next technical checks

- Recheck [approval behaviour](plan-change-regressions.md) under simultaneous writers before changing database backends.
- Exercise the [MCP guide](mcp-trial.md) with synthetic data if evaluating a third-party client.
- Verify the static demonstration on physical phones and additional browser engines.
