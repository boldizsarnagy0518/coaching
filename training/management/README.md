# Management commands and demo data

[Training module](../README.md) · Updated 21 December 2026

## Responsibility

Manually started, reproducible helper operations. [seed_demo](commands/seed_demo.py) creates synthetic examples. [import_block](commands/import_block.py) validates or imports a local block.

## Current state

For an existing user, `seed_demo` creates one synthetic athlete, one plan, two sessions (today and in three days) with three prescribed sets each, and two memory entries (one active coach entry, one pending AI proposal). It does not create users, does not change passwords and does not log performance. It reports an error if the user does not exist. A demo login can be created with `create_demo_coach` from the [operations module](../../ops/README.md).

```powershell
uv run python manage.py seed_demo --username YOUR_USERNAME
uv run python manage.py seed_demo --username YOUR_USERNAME --weeks 2   # plus two future weeks, Mon/Wed/Fri
```

Run the command from the project root. The session dates are relative to the current date of the machine running it.

`uv run python manage.py import_block training/ingestion/synthetic.csv` validates the example without saving it. The [v1 contract and isolated example](../ingestion/README.md) explain destination IDs, explicit application, conflict behaviour and replay. The generic web preview stays read-only.

## Decisions and reasoning

| Decision | Why? | Consequence / limit |
|---|---|---|
| Synthetic data only | The data flow can be demonstrated without real client data | The example weights are not personalised training advice |
| Existing account required | Loading test data must not change authentication | The account has to be created separately |
| Reuse existing demo items | Running it again must not duplicate the example | Matching is by name/title; renamed data can lead to a new example |
| Sets are only created for a new session | Re-running must not overwrite a demo already in use | Not a general repair or reset command |
| One transaction | A failed run must not leave half-created data | Does not replace an operational backup |
| ASCII seed output and import summaries | A cp1252 console crashed on Hungarian letters and rolled the run back | Demo data itself stays Hungarian |

## Verification

The `test_seed_demo_is_repeatable_and_scoped_to_user` test runs the command repeatedly and checks that it creates data scoped to the given coach; `test_seed_demo_future_weeks` checks the `--weeks` option and its limit (0–8). Full suite: `uv run python manage.py test training`.

## Next step

Evaluate another spreadsheet layout only after checking how it identifies blocks, sessions and individual sets. No automatic repair or recurring sync is provided.
