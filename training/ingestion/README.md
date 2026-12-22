# Local training block import

[Training journal](../README.md) · [Synthetic CSV](synthetic.csv) · [Reader](csv_v1.py) · [Command](../management/commands/import_block.py) · Updated 21 December 2026

## Responsibility

Validate one local CSV for one athlete and one new training block. This prototype runs in the private Django project. The browser demo, the ten-column journal download and the structural upload preview each have a separate contract.

## Try it with synthetic data

Run in a fresh PowerShell session from the repository root with the project environment installed. This example selects a new disposable SQLite path before Django starts. Close the shell when finished. The file stays in the temporary directory.

```powershell
$env:COACHING_DB_PATH = Join-Path $env:TEMP ("setprism-" + [guid]::NewGuid().ToString("N") + ".sqlite3")
$env:DJANGO_SECRET_KEY = [guid]::NewGuid().ToString("N")
$env:COACHING_LOG_FILE = "false"
$env:PYTHONUTF8 = "1"
uv run python manage.py import_block training/ingestion/synthetic.csv
```

Expected output without any database queries from the command

```text
block-csv-v1 mode=validate sessions=3 sets=8 logged=5 missing=3
```

Optional persistence exercise for that **fresh, empty database only**. Both IDs are 1 for the first records in this example. The local operator controls the database. IDs scope the write and do not authenticate a remote caller.

```powershell
uv run python manage.py migrate
uv run python manage.py shell -c "from django.contrib.auth import get_user_model; from training.models import Athlete; c = get_user_model().objects.create_user(username='synthetic'); a = Athlete.objects.create(coach=c, name='Synthetic'); print(c.pk, a.pk)"
uv run python manage.py import_block training/ingestion/synthetic.csv --coach-id 1 --athlete-id 1 --apply
uv run python manage.py import_block training/ingestion/synthetic.csv --coach-id 1 --athlete-id 1 --apply
```

The first write returns `status=created`. The repeat returns `status=replayed` with the same import and plan IDs. Row 3 stores a 75% prescription against a 180 kg 1RM, yielding 135.00 kg. Row 6 is an unsuccessful logged attempt. Row 7 has no performance.

## Current state and schema

`block-csv-v1` requires an exact ordered header. UTF-8 with optional BOM, commas, one record per physical line, decimal point, kg, up to 1,000,000 bytes and 2,000 data rows. Quote commas in notes. Blank lines, merged or multiline values, exponent notation, locale-dependent dates and unknown exercise names are rejected.

```text
block,session,date,set_no,exercise,planned_reps,planned_kg,target_rpe,target_rir,percent,reference,reference_kg,actual_reps,actual_kg,actual_rpe,notes
```

| Fields | Rule |
|---|---|
| `block`, `session` | Case-sensitive identifiers, 1–48 ASCII letters, digits, underscores or hyphens, beginning with a letter or digit. The block is fixed across the file. Each session has a single ISO date. |
| `date`, `set_no` | YYYY-MM-DD and integer 1–9999, unique set number within a session across exercises. Gaps are allowed. |
| `exercise` | [Exercise codes, Hungarian labels and explicit aliases](../prescriptions.py). English codes also accept spaces. Case and whitespace normalize. The first accepted spelling is retained after spacing and Unicode normalization. |
| `planned_reps`, `planned_kg` | 1–100 reps. 0–9999.99 kg to two decimal places. Weight may be empty only for a complete percentage prescription. |
| `target_rpe`, `target_rir` | Independently optional, 1–10 and 0–10 respectively, up to one decimal place. No inferred conversion. |
| `percent`, `reference`, `reference_kg` | All blank or all present. Percent 0.01–999.99, basis `1rm` or `tm`, positive reference up to 9999.99 kg. Decimal half-up to 0.01 kg. Reject an inconsistent or oversized result. These are storage limits. |
| `actual_reps`, `actual_kg` | Both blank or both present, 0–100 reps and 0–9999.99 kg. Zero is observed. No inferred attendance or failure reason. |
| `actual_rpe`, `notes` | Optional with a logged performance only. RPE 1–10 to one decimal place and a single observation up to 500 characters. |

## Decisions and reasoning

- Raw bytes stay in the operator's file. The database keeps a SHA-256 fingerprint, format version, operator, import time and per-set source coordinates. Keep the original file separately for exact reproduction. No file path, credentials or raw payload are copied into the database.
- Parse the whole file before writing. Errors identify the row and field or structural issue without echoing cell contents. One issue per rejected row is reported where parsing can continue. A structural CSV error can terminate the report. Any issue blocks the whole import.
- Sort normalized rows by date, session key and set number. Fingerprint canonical values and the format version. Equivalent aliases, row order, BOM and numeric padding may change without creating another block. Replays preserve the first import's line numbers, subsequent session moves and corrections.
- An existing manual block or different content under the same athlete and block ID is a conflict. An explicit new block ID creates a separate plan. No cross-block deduplication or update synchronization is attempted.
- [The service](../plan_changes.py) verifies the active command user’s athlete assignment under lock and inserts a fresh plan, sessions, prescriptions, source links and original performances in one transaction. Batch inserts depend on SQLite support for returning primary keys. The recorded time is the import time, not an observed workout time.

## Verification

[Parser and database tests](../test_ingestion.py) cover malformed input, missing versus zero, mapping, duplicates, replay, ownership, corrections, continuation sessions and rollback after a late failure. Run `uv run python manage.py test training.test_ingestion`. See the [verification summary](../../docs/implementation-status.md).

## Next step

A future Google Sheets adapter could read a coach-selected range with revocable read-only access. Require explicit locale, units and header mapping, normalize typed dates and numbers, and pass the same columns through this validator. Retain the source range, row offset and spreadsheet revision with the import. Show the coach the report before applying. A changed revision would require a fresh read and decision. No Google account, OAuth, scheduled refresh or write-back is implemented here.
