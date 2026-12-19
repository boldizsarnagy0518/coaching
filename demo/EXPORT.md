# Publish the standalone SetPrism demo

[Demo guide](README.md) · [Build settings](../netlify.toml) · Updated 19 December 2026

## Build from a clean checkout

Use Python 3.12 and uv 0.8.14 at the repository root. This single command installs the locked runtime dependencies into a local environment and writes the site to **`dist/setprism`**. The first run may download packages.

```sh
uv run --locked --no-dev python -m demo.export
```

For local review, run `uv run --locked --no-dev python -m http.server 8894 --bind 127.0.0.1 --directory dist/setprism` and open [the preview](http://127.0.0.1:8894/). Use HTTP for ES modules. Stop with Ctrl+C. This server does not emulate Netlify response headers.

The [exporter](export.py) renders the demo template with a standalone Django template engine and the deterministic [fixture](dataset.py). It does not initialise the journal, access its database or collect project-wide assets. The output contains **13 files**.

- `index.html` includes the synthetic CSV. `robots.txt` permits indexing. `preview.png` is a copy of the [wide sharing image](../docs/screenshots/setprism/sharing.png). Capture the synthetic opening view at 1714 × 900 in dark mode to refresh it.
- `static/demo/` contains the icon, stylesheet, three JavaScript modules, three WOFF2 fonts and their two licences. Each filename is listed explicitly.

Only publish `dist/setprism`. Never serve a parent folder. Unexpected contents, linked destinations and unrelated pages stop the export. For diagnosis, use `--output` with a new empty directory. Edit the source and rebuild. The static files need no server-side code, Node, Python, secrets, database, Google account or login at runtime.

## Connect the GitHub repository

1. On a Netlify Free team, import [coaching](https://github.com/boldizsarnagy0518/coaching) from GitHub with access limited to this repository. Select `main` for production. Use the repository root as the base, the free Netlify subdomain and the checked-in [configuration](../netlify.toml). Confirm the publish directory is exactly `dist/setprism` before the first build.
2. The Netlify command installs pinned uv, runs `python manage.py test demo` in the locked environment and `node --test demo/metrics.test.mjs`, then builds the site only on success. [GitHub Actions](../.github/workflows/README.md) independently checks the full project. Netlify does not wait for Actions.
3. Netlify supplies the [production URL](https://docs.netlify.com/build/configure-builds/environment-variables/) for canonical and social links. Preview deploys use that same origin. A local build omits these absolute links. To reproduce a hosted build elsewhere, append `--site-url` and the real HTTPS site root. Rebuild after a hostname change.
4. Keep server functions, extensions, injected scripts, analytics and form handling out of the site. No app environment secrets are required. The content security policy limits scripts to this origin and blocks fetch, form posts and framing. A static host may still record normal HTTP requests.

## Release and rollback

- **Update.** Run the [local checks](../README.md#verification) and inspect the export before merging into `main`. With Git publishing enabled, the push triggers an independent Netlify build. Check the commit SHA and status in both Actions and Netlify. Check the primary HTTPS URL in a fresh browser session.
- **Verify.** Inspect the canonical URL, sharing image, favicon and response headers. Check both themes, phone and desktop layouts, filters, keyboard navigation, chart points and source rows. Try an invalid file and the [sample CSV edit](README.md#spreadsheet-contract). Confirm there is no upload, reset and refresh restore the fixture, and a second session is unchanged. Check for console errors, cookies, unexpected origins and journal routes. Unknown paths such as `/admin/` should return 404.
- **Rollback.** In Netlify **Deploys**, select a retained successful production build and choose **Publish Deploy**. Lock publishing to prevent an automatic replacement. Verify the restored URL. Revert the faulty change in a new Git commit or fix it, check the replacement build and unlock publishing when ready. [Netlify deploy management](https://docs.netlify.com/deploy/manage-deploys/manage-deploys-overview/) describes these controls. No history rewrite is needed.

## Free plan budget

The additional spend limit for SetPrism is €0. Before connecting GitHub, verify that the selected team is on Free with a hard usage limit and no automatic purchases. Use only a free Netlify subdomain. Stop if the team requires payment details, a trial, a paid plan or a billable add-on.

Netlify [permits commercial use](https://www.netlify.com/platform/) within the plan limits. The [credit-based Free plan](https://www.netlify.com/pricing/pro-vs-free/) has one concurrent build and 300 credits per month shared across team projects. Exhausting the cap pauses projects until the next cycle. [Current rates](https://docs.netlify.com/manage/billing/billing-for-credit-based-plans/how-credits-work/) include 15 credits per successful production deploy, 20 per GB of bandwidth and 2 per 10,000 web requests. Failed deploys and republishing a prior production deploy cost no deployment credits. Check the team's actual plan and remaining usage before release. Legacy accounts can have different limits. Keep paid upgrades and automatic top-ups off.
