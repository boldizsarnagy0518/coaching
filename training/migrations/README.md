# Database schema and migrations

[Training module](../README.md) · Updated 21 December 2026

## Responsibility

Reproducible creation and later modification of the database structure.

## Current state

[0001_initial.py](0001_initial.py) creates the five training models, their relations, and the uniqueness and value-range constraints. [0002_plan_versions_and_changes.py](0002_plan_versions_and_changes.py) adds the plan version number, the session status and the `PlanChange` table; existing plans start at version 1 and existing sessions as planned. [0003_partial_and_batch_changes.py](0003_partial_and_batch_changes.py) adds the `move_rest` kind, the batch id, the continuation session and the moved-set count, and replaces the date/kind constraint. [0004_session_change_version.py](0004_session_change_version.py) adds `changed_in_version` to sessions and back-fills it from approved changes, for per-session staleness. Login and session tables are created by Django's own migrations.

[0005](0005_prescriptions_and_corrections.py) adds optional exercise codes, target effort, percentage inputs, notes, named blocks, transferred set IDs and an empty correction table. Only nonempty block IDs must be unique per athlete. [0006](0006_import_provenance.py) adds import and row links. [Memory 0004](../../memory/migrations/0004_revision_history.py) starts each existing entry at revision zero and preserves its current activation state and last-review fields.

The new fields default to blank or null. No historical mapping, effort, correction, missing set identity or AI approval is inferred. SQLite may rebuild tables while adding constraints. Schedule an offline window and verify a restorable backup before any separately authorized upgrade of an existing database. A reverse migration drops the new columns and tables. Restore a verified snapshot for rollback and account for writes since that snapshot.

## Decisions and reasoning

| Decision | Why? | Consequence / limit |
|---|---|---|
| Migration files in the repo | The same schema can be built on another machine and in CI | Every model change needs a migration |
| Database constraints also protect the log | Writes outside the forms cannot bypass the basic limits | Professional correctness needs additional rules |
| The local database is not in Git | Athlete or login data must not be uploaded | Git is not a backup; the working database needs a separate backup |

## Verification and usage

For isolated synthetic verification use the [fresh database setup](../ingestion/README.md#try-it-with-synthetic-data) first.

```powershell
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py migrate
uv run python manage.py test training
```

[The migration test](../test_migrations.py) creates synthetic records at training 0004 and memory 0003 and migrates them forward in Django's test database. It checks IDs, original values and times, missing fields, plan version and legacy status. See [results](../../docs/implementation-status.md). No personal database was used.

## Next step

Prescription versioning will need a further migration that keeps earlier logs linked to the prescription they were logged against. Do not rewrite a shared or applied migration afterwards; record the next change in a new file.
