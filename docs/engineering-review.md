# SetPrism engineering review

[Project](../README.md) · [Verification](implementation-status.md) · 21 December 2026

This review compares the local journal with the synthetic weekly demonstration. Findings describe code paths and synthetic tests. They provide no evidence of commercial use or suitability for individual training decisions.

## Audit findings and changes

| Question | Finding before this work | Local result |
|---|---|---|
| Is the demo disconnected? | **Intentional isolation.** The static export and Django `/demo/` share a template, generated data and browser rules. Neither reads a journal. No authenticated weekly review of journal records exists. | Preserve the boundary. The import CLI belongs solely to the private journal. [Demo contract](../demo/README.md) |
| Could spreadsheets populate the application? | **Partly implemented.** The browser accepted edits to one fixed synthetic dataset. The journal downloaded CSV and previewed uploaded or published CSV with structural checks only. | [One local input schema](../training/ingestion/README.md) adds validation, canonicalization, provenance and an explicit transactional write. No automatic mapping or live connection. |
| Were effort targets missing? | **Confirmed in the journal.** Only actual RPE existed. The demo already had target RPE. | Optional target RPE and RIR, percentage plus frozen reference type and kg, deterministic decimal load. No inferred equivalence between RPE and RIR. |
| Were exercises and blocks identifiable? | **Partly.** Sets had a label and a plan ID. Comparable exercise identity and operator-defined block keys were missing. | [Six explicit exercise codes](../training/prescriptions.py), original labels and optional block codes unique within an athlete. No global ontology or historical guessing. |
| Could the coach record observations? | **Missing at set level.** Athlete memory already captured durable facts. | Optional observations on original and corrected performance. Text stays out of exports, MCP performance responses and domain events. |
| Could a coach correct errors? | **Partial.** Memory edits and schedule decisions existed. A second performance submission correctly conflicted but offered no repair path. | One immutable original through supported services plus numbered [correction snapshots](../training/test_performance.py). No editing of the original prescription. |
| Was athlete memory unreliable? | **Mixed.** Categories, open-entry similarity checks, proposal limits and review states existed. Edits lost wording. A cached decision could race a later edit or review. | Lock, reload and verify coach and revision. Keep previous fields and status transitions. Similarity is still heuristic. [Memory rules](../memory/README.md) |
| Could AI approve its own work? | **One confirmed path.** `save_memory_on_coach_request` trusted client intent and activated a fact. No MCP plan approval tool was found. Generic memory admin editing was a separate privileged path around the service. | Both memory tools now queue proposals. Only the authenticated coach can decide through the application. Remove the generic editor and reject unknown sources. Historical statuses remain unchanged. |
| Was history absent? | **Overstated.** Plan versions, dates, result, continuation and moved count were already recorded. Old wording, exact transferred IDs and performance corrections were missing. | New decisions include moved set IDs. Signed review includes prescription fields. No reconstructed history. [Regression details](plan-change-regressions.md) |
| Were counts incorrect or inefficient? | **Inefficient query shape confirmed.** Independent reverse joins multiplied intermediate rows. Distinct counts masked that cost. No wrong displayed count was reproduced. | [Correlated counts](../training/views.py) separate memories from changes and session totals from decisions. The [fixture](../training/test_integrity.py) checks one aggregate query and four queries for the authenticated athlete page. No latency or production scaling claim. |
| Was documentation inconsistent? | **Confirmed.** Previous guidance described immediate AI activation, missing corrections, obsolete test totals and plan-wide staleness. | Updated module guides separate browser simulation, journal features, import prototype, past checks and remaining work. |
| Other data integrity issues? | **Reproduced.** A cached session could supply a wrong original date. Unescaped URI characters could break verification of an otherwise valid SQLite backup. | Resolve the plan's current sessions before comparing dates. Recheck before approval. Encode read-only backup URIs and test an actual path with `#` and `%`. |

## Architecture before and after

Previously, browser analytics and journal records used separate data models. Journal writes included an original log and versioned schedule proposals. Manual CSV workflows stopped after structural inspection. The public-facing prototype remains a self-contained synthetic artifact.

The journal now has three independently inspectable paths.

1. A local file goes through [bounded validation](../training/ingestion/csv_v1.py) and a normalized report. The [write service](../training/plan_changes.py) binds one new block to an owned athlete. A source receipt and per-set coordinates survive movement and correction.
2. Coach input creates a prescription, then an original performance. Corrections append a new effective observation under the plan lock. A retry of the original submission still compares against the original UUID and values. The session, export and MCP use the latest revision.
3. MCP can submit a request. The [memory service](../memory/services.py) decides its initial status independent of client claims. The coach reviews the current revision. History is transactional. The server has no tool to approve, import or correct results.

## Migration and operational boundaries

[Training 0005 and 0006](../training/migrations/README.md) and [memory 0004](../memory/migrations/0004_revision_history.py) are forward schema changes. The [migration regression](../training/test_migrations.py) constructs records on the previous schema and upgrades them in an isolated test database. A separate disposable SQLite run exercised a fresh install and two imports of the same CSV. The personal database was neither opened nor upgraded.

Use a separate database until an upgrade is authorized. An older database requires the new schema before this code can serve the journal. Verify backup and restore, stop writers, run the migration on a copy and compare counts and IDs before any live change. Table rebuilds can take time and disk space. Direct database modification is outside the service guarantees.

## Limits and decisions left open

- The CLI accepts new blocks only. File ownership, later updates to imported sheets and automatic reconciliation need a separate design. The raw source must be retained separately to reproduce exact bytes.
- The small vocabulary is a mapping aid. Cross-block comparability, exercise substitutions, multiple attempts, historical prescription edits and athlete-level longitudinal modeling remain open.
- No recommendation engine, retrieval system, AI-generated plan, private Google account connection, hosted service or new frontend was added. The existing MCP client boundary can disclose tool results to a configured provider. No external client was used for this review.
- Keep the next validation practical. Ask a coach to trace a missed set, correct a result and distinguish a pending suggestion from an approved fact using only fictional examples. Check whether their sheet has stable row and session identities before adding another adapter.
