# SetPrism

**Training analytics for strength coaches.**

SetPrism helps coaches review a week of training, find missing logs and compare planned effort with what athletes reported. Follow a change in performance back to the exact sets behind the chart.

The interactive demo is a synthetic engineering prototype with eight weeks of fictional powerlifting data. The spreadsheet workflow is simulated. No account or Google connection is required.

[Run locally](#run-setprism-locally) · [Visual walkthrough](docs/visual-review.md) · [Data contract](demo/README.md#spreadsheet-contract) · [Static export](demo/EXPORT.md) · [Technical status](docs/implementation-status.md)

![SetPrism in dark mode. Ten athletes need review. The selected lifter completed all four sessions but exceeded target RPE by 1.5 on a squat set.](docs/screenshots/setprism/weekly-dark.png)

## Follow one finding

1. **Start with the review queue.** In the fictional week of 7–13 December, 93 of 99 due sessions were logged as complete. Ten of 25 lifters still have something to check.
2. **Open Nora’s squat.** Row 2103 in the [sample CSV](demo/sample.csv) records 125 kg for five reps. The target rating of perceived exertion (RPE) was 7.5. The reported effort was 9. That difference of +1.5 explains the flag.
3. **Check the trend.** Select squat, bench press or deadlift. Every plotted load opens its original set. Missing or unmatched weeks break the line.
4. **Choose Review & next.** Liam’s Friday log is blank. The coach can see that the report is missing, while attendance remains unknown. Review marks stay in the current tab and can be reopened.

<p>
  <a href="docs/screenshots/setprism/roster.png"><img alt="Phone queue with missing, partial and confirmed missed sessions" width="30%" src="docs/screenshots/setprism/roster.png"></a>
  <a href="docs/screenshots/setprism/mobile-light.png"><img alt="Light theme athlete detail and planned versus actual effort" width="30%" src="docs/screenshots/setprism/mobile-light.png"></a>
  <a href="docs/screenshots/setprism/mobile-analytics.png"><img alt="Eight weeks of comparable squat triples on a phone" width="30%" src="docs/screenshots/setprism/mobile-analytics.png"></a>
</p>

[Light desktop](docs/screenshots/setprism/weekly-light.png) · [Source inspection](docs/screenshots/setprism/rpe-source.png) · [Chart detail](docs/screenshots/setprism/squat-trend.png) · [Before and after](docs/visual-review.md#before-and-after)

## Run SetPrism locally

From the repository root, use Python 3.12+ and [uv](https://docs.astral.sh/uv/). The first sync downloads the locked dependencies.

```sh
uv run --locked --no-dev python -m demo.export
uv run --locked --no-dev python -m http.server 8894 --bind 127.0.0.1 --directory dist/setprism
```

Open [http://127.0.0.1:8894/](http://127.0.0.1:8894/). No account, migration, API key or Google connection is required. Stop with Ctrl+C. The generated folder is ignored by Git and can be rebuilt from source. [Static hosting instructions](demo/EXPORT.md) explain what can be published independently.

## Two interfaces, separate data

| | SetPrism demo | Coaching journal |
|---|---|---|
| Audience | A reviewer exploring an English training workflow | A signed-in coach using the Hungarian local prototype |
| Entry | Standalone static site or Django `/demo/` | Django `/` |
| Source | 25 fictional lifters, eight completed weeks, 800 sessions and 2,400 sets | Coach-owned athletes, plans, prescriptions and performance logs |
| Writes | Local file parsing and temporary tab state | Django services, ownership checks and SQLite transactions |
| Boundary | No journal queries or server uploads | Login required for journal records. Never include the journal in a static deployment. |

### Architecture

```mermaid
flowchart TD
    F["Python synthetic fixture"] --> T["Shared SetPrism template and assets"]
    T --> B["Static export"]
    T --> D["Django /demo/"]
    B --> V["Browser review"]
    D --> V
    C["Edited sample CSV"] --> V
    V --> R["Validate and reconcile sets"]
    R --> Q["Review queue, lift trends and source rows"]
    subgraph Journal["Separate local journal"]
      J["Signed-in coach"] --> S["Django views and services"]
      M["Optional MCP proposals and reads"] --> S
      I["Local block CSV"] --> N["Validate and normalize"]
      N -->|Explicit import| S
      S --> DB[("SQLite")]
    end
```

The [exporter](demo/export.py) uses a standalone Django template engine at build time. The static site runs on plain HTML, CSS, ES modules, SVG and local fonts. The journal uses Django 5.2, server-rendered forms and SQLite. An optional local MCP server exposes coach-scoped tools. No model or external AI service is needed to run either interface.

### From sheet to evidence

| Step | How the result is produced |
|---|---|
| Validate | Match the header, row order and fixed prescription columns against the [generated fixture](demo/dataset.py). Reject invalid statuses, contradictory actuals and out-of-range numbers before replacing the current view. |
| Reconcile | The prescribed rows establish expected sessions. Separate missing reports, partially reported logs, explicitly unfinished work and confirmed misses. Skips are excluded from the completion denominator. |
| Compare | Subtract target RPE from actual on each set with both values. Flag absolute differences of at least one point. Count affected sessions once and queue each athlete once. |
| Visualise | Compare the first set of the same lift with exactly three recorded reps at RPE 8. Show kilograms and dates, preserve zero, and retain the CSV row number for drill-down. |

[Calculation code](demo/static/demo/metrics.js) · [Rendering](demo/static/demo/visuals.js) · [Browser interactions](demo/static/demo/review.js) · [Design decisions](docs/visual-review.md)

## Run the private journal locally

Use a fresh development database and synthetic data. After `uv sync --locked`, run the following in PowerShell.

```powershell
$env:COACHING_DB_PATH = ".local/reviewer.sqlite3"
uv run python manage.py migrate
uv run python manage.py createsuperuser --username reviewer
uv run python manage.py seed_demo --username reviewer
uv run python manage.py runserver 127.0.0.1:8893
```

Choose a local password interactively. Create the account and seed it once. Open [the journal](http://127.0.0.1:8893/) or [the English demo](http://127.0.0.1:8893/demo/) on this server. Keep the development server on loopback.

The journal stores planned work separately from logged performance. Coaches approve schedule changes. The [approval regressions](docs/plan-change-regressions.md) cover two important cases. A changed set list requires renewed review. A closed decision displays the stored outcome even after later edits.

### Inspect a synthetic import

The [local block import](training/ingestion/README.md) validates one athlete's training block. Try it without saving records in the journal environment above.

```powershell
uv run python manage.py import_block training/ingestion/synthetic.csv
```

The [fixture](training/ingestion/synthetic.csv) contains eight prescribed sets across three sessions. Five have results, including a zero-rep attempt. An explicit import preserves the source line for each set. Coaches can correct performances with a reason while keeping the original. MCP memory requests always await review. See the [engineering review](docs/engineering-review.md) for the architecture and limits.

## Verification

The local run passed **151 Django tests** with **97% Python coverage including branches**, plus **9 JavaScript tests**. Ruff, Django checks and the migration drift check passed. The Python coverage gate is 85%. JavaScript tests use Node.js 24 and its built-in runner. Six additional [local browser regressions](demo/README.md#optional-browser-regressions) passed in Chrome. They cover keyboard focus, consecutive reviews, navigation, chart targets, search and repeated imports.

```sh
uv run ruff check .
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run coverage run manage.py test
uv run coverage report
node --test demo/metrics.test.mjs
```

[GitHub Actions](https://github.com/boldizsarnagy0518/coaching/actions/workflows/tests.yml) · [Workflow definition](.github/workflows/tests.yml) · [Browser review](docs/visual-review.md#browser-checks)

## Limits and next steps

The demo accepts only edits to the supplied synthetic CSV template. Sheets connectivity is simulated. Reloading clears imported values and review marks. The example uses closed weeks and a fixed matching rule. It makes no prediction about injury, readiness or maximum strength. The default queue groups flagged athletes first. [Coach-defined priorities by severity](demo/README.md#next-steps) are a future research question.

The journal remains a local prototype. Neither interface has been validated as a production service. Next steps are to observe coaches checking unfamiliar records, test the mobile flow on physical devices and evaluate how different sheet layouts affect reconciliation. No customer adoption or time savings are claimed.

## AI assistance

AI coding agents wrote most of the code, tests and documentation in this repository under my direction. I set the goals and constraints, made the product decisions and review the results.

## Module index

| Area | Technical guides |
|---|---|
| SetPrism | [Demo and calculations](demo/README.md) · [Static export](demo/EXPORT.md) · [Visual review](docs/visual-review.md) |
| Journal | [Configuration and login](coaching/README.md) · [Plans and logging](training/README.md) · [Migrations](training/migrations/README.md) · [Synthetic seed commands](training/management/README.md) |
| Interface | [Hungarian templates](templates/README.md) · [Journal styling](static/README.md) |
| Data | [Local block import](training/ingestion/README.md) · [Journal CSV transfer](docs/data-transfer/README.md) · [Athlete memory and MCP](memory/README.md) |
| Maintenance | [Engineering review](docs/engineering-review.md) · [Operations and backups](ops/README.md) · [Automated checks](.github/workflows/README.md) · [Documentation conventions](docs/README.md) · [Implementation status](docs/implementation-status.md) |
