# Visual review · Setline

[Product overview](../README.md) · [Local setup](../demo/EXPORT.md) · [Calculations](../demo/README.md#definitions-and-trade-offs)

All captures use the same [fictional training block](../demo/dataset.py). The names, loads and exceptions are generated. Open the original PNGs for full-resolution inspection.

## One week, two decisions

[![Dark weekly review showing Nora’s four sessions and two effort flags](screenshots/setline/weekly-dark.png)](screenshots/setline/weekly-dark.png)

**Does complete mean on target?** Open the squat row. The second set shows 125 kg × 5 at a reported RPE of 9 against a target of 7.5. The coloured bar is centred on zero. The signed difference carries the same information without colour. Row numbers include the CSV header.

[![Source range for Nora’s squat with row 2103 highlighted](screenshots/setline/rpe-source.png)](screenshots/setline/rpe-source.png)

**Did the athlete miss a session?** Choose **Review & next** and then **Deadlift**. Liam’s Friday report is absent. His chart dates the last comparable load and leaves the current week unmatched. Open the gap to inspect all three rows. Compare Emma’s partial bench session and Adam’s explicitly missed session.

[![Deadlift history with a gap in the last week and the last matching date](screenshots/setline/deadlift-gap.png)](screenshots/setline/deadlift-gap.png)

## Training analytics

[![A focused squat point exposes its load, date, set and source row](screenshots/setline/squat-trend.png)](screenshots/setline/squat-trend.png)

The plotted exercise, set position, reps and reported effort must match. A heavier triple is a recorded observation. It does not establish a new maximum. Changing lifts rescales the axis. The table control exposes every value and unmatched week without hover.

## Phone and light theme

| Queue | Athlete | Trend |
|---|---|---|
| [![Phone queue](screenshots/setline/roster.png)](screenshots/setline/roster.png) | [![Phone athlete](screenshots/setline/athlete.png)](screenshots/setline/athlete.png) | [![Phone trend](screenshots/setline/mobile-analytics.png)](screenshots/setline/mobile-analytics.png) |

Desktop keeps the athlete beside the queue. On a phone the detail replaces the list, review controls stay within reach and the back button returns to the selected position. [Light phone detail](screenshots/setline/mobile-light.png) · [Light desktop at 1920 px](screenshots/setline/weekly-light.png).

## Before and after

| Earlier interface | Current interface |
|---|---|
| [![Original desktop overview and six metrics](screenshots/setline/before-weekly.png)](screenshots/setline/before-weekly.png) | [![Current desktop queue and evidence](screenshots/setline/weekly-dark.png)](screenshots/setline/weekly-dark.png) |
| [Original phone overview](screenshots/setline/before-roster.png) | [Current phone queue](screenshots/setline/roster.png) |

The old overview gave completion and each exception similar prominence. With 94% completion, an important effort deviation could be easy to overlook. The queue opens on the ten flagged lifters and puts the first set comparison one click away. The full roster and weekly totals remain available. A trade-off is that issue filters now sit behind an icon.

A spreadsheet-style expanding ledger kept rows familiar but shifted the next athlete out of place. A trend-first layout gave more room to history but hid missing reports. The split view supports quick changes of athlete while keeping the session evidence in a consistent place.

## Browser checks

Chrome with Playwright, 15 December 2026. Both themes were captured at 320, 390, 768, 1024, 1366, 1440 and 1920 CSS pixels. Checks included keyboard navigation, touch emulation, reduced motion, return focus and scroll, file handling, isolated tabs, empty results, long synthetic names, zero loads and 600 kg extremes. The final initial-view axe scans reported no violations. A contrast check on a partially visible row was incomplete. Scrolling the row into view and retesting it at 1440 px passed in both themes.

These are browser checks. Physical devices, other browser engines, assistive technology sessions and independent coaching trials remain unverified.
