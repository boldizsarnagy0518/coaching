# SetPrism · training analytics for strength coaches

[Project overview](../README.md) · Updated 21 December 2026 · [Visual walkthrough](../docs/visual-review.md) · [Synthetic spreadsheet](sample.csv)

## Responsibility

SetPrism turns a fictional training week into an athlete review queue. Check missing logs, compare planned and reported effort, and inspect the source sets behind a trend. Use the [standalone preview](http://127.0.0.1:8894/) or [Django route](http://127.0.0.1:8893/demo/). The Hungarian journal, its users and its approval workflow remain separate.

![Weekly review](../docs/screenshots/setprism/weekly-dark.png)

[Source record](../docs/screenshots/setprism/rpe-source.png) · [Mobile roster](../docs/screenshots/setprism/roster.png) · [Mobile athlete](../docs/screenshots/setprism/athlete.png) · [Design decisions and comparisons](../docs/visual-review.md)

## Local startup

For a standalone review, use the [static export](EXPORT.md). Build from the repository root with `uv run --locked --no-dev python -m demo.export`. Serve the result with `uv run --locked --no-dev python -m http.server 8894 --bind 127.0.0.1 --directory dist/setprism`. Only that directory belongs on the static host.

### Optional Django development preview

From the repository root in a fresh PowerShell window, use the project's installed Python 3.12+ and uv. The first dependency sync may require internet. The demo itself needs no external requests, account, API key, subscriptions or paid services.

```powershell
uv sync --locked
$env:COACHING_DB_PATH = ".local/setprism-preview.sqlite3"
$env:COACHING_LOG_FILE = "false"
uv run python manage.py migrate --noinput
uv run python manage.py runserver 127.0.0.1:8893 --noreload
```

Open **/demo/**. No seed command or login is required. The database override isolates the other Django routes during a presentation. The demo view itself performs zero database queries. Use Ctrl+C to stop the server. Close the temporary terminal to drop its environment settings. If a preview is already listening on 8893, use that instance or choose a free loopback port.

## Current state

| Capability | Implemented behaviour |
|---|---|
| Weekly review | Eight completed Monday–Sunday weeks, 25 fictional lifters, 800 sessions and 2,400 prescribed sets. Start on 7–13 December 2026. Every planned session in each week is due except explicit skips. |
| Navigation | Select any week, filter the current queue by finding, sort by name, completion or flags, and search without accents. Use All to include unflagged athletes. Arrow keys move through desktop rows. Enter focuses the first session. Phone layouts use separate list and detail views with a fixed action bar and a return button. |
| Evidence | Open a session, training log entry, chart point or value list entry for the three source rows and the exact spreadsheet range. The training log lists all 100 weekly sessions, including skips. |
| Workflow | Review & next advances through the filtered queue. Reopen from Reviewed. Review marks are per athlete and week. The summary is computed from all rows for that week even when the roster is filtered. Copy it locally. Nothing is sent. |
| Reset | Reset restores the sample, latest week, squat trend and filters and clears all review marks. Theme is independent and starts from the browser's colour preference on reload. |
| Spreadsheet handoff | Real template download and local CSV processing. The Sheets tab and cell references describe a simulated workflow. No Google account, published link, live connection or remote write. |

## Spreadsheet contract

[dataset.py](dataset.py) deterministically generates [sample.csv](sample.csv). The public [view](views.py) embeds the same CSV with Django's JSON script filter. The [calculation module](static/demo/metrics.js) reads that fixture and optional edits in memory. [Rendering](static/demo/visuals.js), [interaction](static/demo/review.js) and [styles](static/demo/review.css) are local. The same assets serve both previews. Geist and Barlow Condensed are served locally with their [Geist](static/demo/fonts/LICENSE-Geist.txt) and [Barlow](static/demo/fonts/LICENSE-Barlow.txt) licences. No frontend packages run on a server.

1. Choose **Sheets CSV → Sample CSV** to download `setprism-training.csv`. For a completely offline run, use a UTF-8 text editor. In a separate optional Sheets exercise, import this fictional file into a blank tab named `Training`. Keep ISO dates and decimal points. Avoid automatic date reformatting.
2. Keep the exact header, row order and columns A–G. These define the complete expected set list. Change H–L only. The reader accepts comma separators, simple quoted fields, UTF-8 with or without BOM and LF or CRLF. Embedded commas and multiline fields are outside this template. Maximum 500,000 bytes.
3. Set H to target RPE. I is `done`, `unfinished`, `missed`, `skipped` or empty. For `done`, J is integer reps from 0 to 100 and K is kg from 0 to 600. L is optional actual RPE. Both RPEs accept 1–10 or blank. No actuals are allowed on other statuses. Use `missed` or `skipped` across all three sets. Empty I–L means unreported.
4. Save as CSV and choose **Open CSV**. Test by changing L2103 from 9 to 7.5. Five sessions with RPE deviations become four. Nora still has a separate Saturday flag. An invalid file preserves the previous state. No file leaves the browser. Use synthetic data only.

## Definitions and trade-offs

- **Session completion** counts sessions with every set marked done divided by due sessions. A logged zero is a report and a rep shortfall is separately flagged. A skipped session contributes to neither count. A week with no due sessions shows a dash.
- **Missing log** means all three statuses are blank. **Partial log** means some statuses are blank. Both leave completion uncertain. **Partial session** means there are explicit unfinished sets with no blanks. **Missed** requires an explicit missed status across the session. None of these meanings is inferred from dates alone.
- **Effort** is actual minus target rating of perceived exertion (RPE), on the same set. Flag an absolute difference ≥1 in either direction. Both values must exist. The metric counts affected sessions once. Each session shows a flagged set, favouring the active finding filter, or the largest observed absolute difference when no specific set is flagged. Ties follow sheet order. Open the source for every flag and all three sets. Signed bars use a shared half-span of the greater of 2 or the largest absolute deviation in the athlete’s week. RPE flags can overlap completion categories.
- **Trend** compares first-set loads for the same athlete and lift with exactly three logged reps at RPE 8. No matching entry means a gap. The displayed change uses the first and last matching entries through the selected week. If the latest week is missing, the headline dates the last available match. The axis adapts to each series. Compare loads by value. It is descriptive, with no estimated max, injury judgement or programme recommendation.
- **Review** flags an athlete once for any issue. Marking someone reviewed changes the pending list only. The sheet, flags and completion counts remain intact.
- **Default order** puts athletes with a flag first and keeps spreadsheet order within each group. Sorting by flag count is a separate choice. Neither order measures severity.

The fixed schedule makes omissions detectable and keeps every row traceable. It deliberately rules out general parsing, separate athlete workbooks, different calendars, open-week cutoffs and arbitrary CSV layouts. The journal's [transfer preview](../docs/data-transfer/README.md) is a separate, authenticated workflow. Its export lacks the fields and stable keys needed by this example. There is no persistent storage, live client data, billing, MCP change or Google OAuth.

## Interaction and rendering

The template keeps the review controls and four session buttons mounted. Choosing another athlete changes two roster selections, the detail and the trend. Filtering reconciles the ordered buttons by athlete ID. A surviving selected athlete keeps their chart when searching or sorting. A week change that drops the selected athlete from the filtered list closes the phone detail. An explicit review still advances to the next task. The training log reuses the current week’s rows and removes unmatched records from the displayed list. Loading a new sample invalidates the previous data, even when its IDs match.

The figure shows the last comparable load. Focus or hover a column for the exact value and source, or select it to inspect the set. A missing value has a clickable × below the scale. The table view exposes all values. Reduced motion skips the selection, dialog and content transitions.

## Verification

Run the following checks from the repository root. The JavaScript tests use Node 24 and its built-in test runner, with no npm install. Node is needed only for these checks.

```powershell
uv run ruff check .
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run coverage run manage.py test
uv run coverage report
node --test demo/metrics.test.mjs
```

See the [current local verification results](../docs/implementation-status.md). [Python tests](tests.py) cover fixture equality, stable keys, method restrictions, no database access and isolation from signed-in coaches. [Export tests](test_export.py) cover the publish directory, canonical origin, social image, exact file list and path checks. [JavaScript tests](metrics.test.mjs) cover counts, alert thresholds, missingness, trend eligibility, dates, source keys and valid and invalid CSV edits. Coverage reported by Python excludes browser JavaScript.

Browser checks included the desktop and phone layouts, week and athlete changes, accents in search, filters, marking and reset, summary, chart drill-down, an invalid file and a corrected RPE value. See [the verification record](../docs/visual-review.md#browser-checks) for what was exercised. Responsive checks used browser viewport emulation. Physical devices remain untested. No real Sheets account, private connection or hosted instance was tested.

### Optional browser regressions

With the standalone site running on port 8894, run [the browser suite](review.browser.mjs) in another terminal. It needs Chrome and Playwright for development only. If needed, put Playwright in an ignored tools folder.

```powershell
npm install --prefix .local/browser-check --no-save playwright@1.66.0
$env:NODE_PATH = (Resolve-Path .local/browser-check/node_modules).Path
node --test demo/review.browser.mjs
```

All six browser tests passed locally. They exercise keyboard focus, consecutive reviews, week changes, real coordinate taps on an emulated phone, motion preferences, search and repeated imports. These optional checks run separately from the dependency-free JavaScript tests and the deployment build.

## Next steps

Repeat the [visual walkthrough](../docs/visual-review.md) on physical devices and test how reliably a reviewer can trace an unfamiliar flag.

**Roadmap only.** Ask coaches which findings they would review first and why. Evaluate severity-based ordering with coach-configurable thresholds and tie-breaks against the current list. No severity score or custom prioritisation is implemented.
