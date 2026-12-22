# Visual review · SetPrism

[Product overview](../README.md) · [Local setup](../demo/EXPORT.md) · [Calculations](../demo/README.md#definitions-and-trade-offs)

All captures use the same [fictional training block](../demo/dataset.py). The names, loads and exceptions are generated. Open the original PNGs for full-resolution inspection.

The SetPrism wordmark uses the original S emblem, lime accent and slanted Barlow Condensed type. Slightly wider letter spacing separates the middle letters in SETPRISM. At phone widths the navigation keeps a full row so the demo disclosure stays clear of the training log.

## One week, two decisions

[![Dark weekly review showing Nora’s four sessions and two effort flags](screenshots/setprism/weekly-dark.png)](screenshots/setprism/weekly-dark.png)

**Does complete mean on target?** Open the squat row. The second set shows 125 kg × 5 at a reported RPE of 9 against a target of 7.5. The coloured bar is centred on zero. The signed difference carries the same information without colour. Row numbers include the CSV header.

[![Source range for Nora’s squat with row 2103 highlighted](screenshots/setprism/rpe-source.png)](screenshots/setprism/rpe-source.png)

**Did the athlete miss a session?** Choose **Review & next** and then **Deadlift**. Liam’s Friday report is absent. His chart dates the last comparable load and leaves the current week unmatched. Open the gap to inspect all three rows. Compare Emma’s partial bench session and Adam’s explicitly missed session.

[![Deadlift history with a gap in the last week and the last matching date](screenshots/setprism/deadlift-gap.png)](screenshots/setprism/deadlift-gap.png)

## Training analytics

[![A focused squat point exposes its load, date, set and source row](screenshots/setprism/squat-trend.png)](screenshots/setprism/squat-trend.png)

The plotted exercise, set position, reps and reported effort must match. A heavier triple is a recorded observation. It does not establish a new maximum. Changing lifts rescales the axis. The table control exposes every value and unmatched week without hover.

## Phone and light theme

| Queue | Athlete | Trend |
|---|---|---|
| [![Phone queue](screenshots/setprism/roster.png)](screenshots/setprism/roster.png) | [![Phone athlete](screenshots/setprism/athlete.png)](screenshots/setprism/athlete.png) | [![Phone trend](screenshots/setprism/mobile-analytics.png)](screenshots/setprism/mobile-analytics.png) |

Desktop keeps the athlete beside the queue. On a phone the detail replaces the list, review controls stay within reach and the back button returns to the selected position. [Light phone detail](screenshots/setprism/mobile-light.png) · [Light desktop at 1920 px](screenshots/setprism/weekly-light.png).

## Before and after

The earlier views come from the archived layout with the same synthetic CSV. The captures start below its retired header so the comparison focuses on how the coach finds exceptions.

| Earlier interface | Current interface |
|---|---|
| [![Original desktop overview and six metrics](screenshots/setprism/before-weekly.png)](screenshots/setprism/before-weekly.png) | [![Current desktop queue and evidence](screenshots/setprism/weekly-dark.png)](screenshots/setprism/weekly-dark.png) |
| [Original phone overview](screenshots/setprism/before-roster.png) | [Current phone queue](screenshots/setprism/roster.png) |

The old overview gave completion and each exception similar prominence. With 94% completion, an important effort deviation could be easy to overlook. The queue opens on the ten flagged lifters and puts the first set comparison one click away. The full roster and weekly totals remain available. A trade-off is that issue filters now sit behind an icon.

A spreadsheet-style expanding ledger kept rows familiar but shifted the next athlete out of place. A trend-first layout gave more room to history but hid missing reports. The split view supports quick changes of athlete while keeping the session evidence in a consistent place.

## Local refinement · 20 December 2026

A quieter list and a condensed sports treatment were compared using the same week. Removing the roster rules helped group each name with its finding. Thin dividers still help link session dates and RPE deltas across the wide table. Geist keeps the numbers legible. Barlow Condensed stays in the wordmark. The slanted marks show which of four sessions needs attention. At 390 × 844 the queue now starts at y = 248 instead of 325, showing eight complete rows instead of six.

The latest measured point stays highlighted. Other values appear on hover, focus or in the list. An unmatched week no longer sits midway up the weight axis. Its × below the scale and the corresponding date both open the source record. The control and tab transitions are interruptible. The view updates synchronously and skips motion when requested.

## Browser checks

Chrome 159, 20 December 2026. A local comparison used the synthetic eighth week, normal motion, a 1440 × 900 viewport and 60 scripted selections over the first five pending athletes. Each selection ran on the next animation frame. Video recording was separate. The table gives the median of three runs of each version. The baseline was commit `9917c9e`.

| Per run | Before | Refined |
|---|---:|---:|
| Median synchronous click handling | 30.8 ms | 9.5 ms |
| 95th percentile click handling | 39.2 ms | 13.2 ms |
| Roster buttons removed | 600 | 0 |
| Layout passes | 179 | 120 |
| Frame intervals over 25 ms | 56 | 3 |
| Observed layout shift sum during the sequence | 0.0041 | 0 |

Click timing ends when the handler returns. Frame intervals come from `requestAnimationFrame` and only indicate scheduling gaps. These measurements depend on the machine and exclude input latency and display presentation. No production traffic or customer data was used.

The [optional browser suite](../demo/review.browser.mjs) passed. The wider interaction review included completing all ten tasks, invalid and corrected CSV files, isolated tabs, source return, 12 responsive detail sizes and 31 header widths in each theme. Eight automated accessibility scans found no violations. The contrast scan could not assess a clipped roster name and an active counter automatically. Scrolling the name fully into view cleared its finding. Computed counter text contrast against the roster surface was 6.4 to 1 in the light theme and 14.6 to 1 in the dark theme. No accessibility certification is implied.

On 19 December 2026 the standalone SetPrism header was checked at 31 widths from 320 to 1920 CSS pixels in both themes. At 680 px the navigation had shared the same space as the demo disclosure. Keeping the second row fixed resolved that collision. The training log and demo disclosure were opened again on both sides of the breakpoint. The [sharing image](screenshots/setprism/sharing.png) uses a wider viewport to include the wordmark and full graph in a landscape preview.

Chrome with Playwright, 15 December 2026. Both themes were captured at 320, 390, 768, 1024, 1366, 1440 and 1920 CSS pixels. Checks included keyboard navigation, touch emulation, reduced motion, return focus and scroll, file handling, isolated tabs, empty results, long synthetic names, zero loads and 600 kg extremes. The final initial-view axe scans reported no violations. A contrast check on a partially visible row was incomplete. Scrolling the row into view and retesting it at 1440 px passed in both themes.

These are browser checks. Physical devices, other browser engines, assistive technology sessions and independent coaching trials remain unverified.
