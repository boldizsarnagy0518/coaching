# Standalone Setline preview

[Demo guide](README.md) · 15 December 2026

Use the following commands at the repository root with the locked project dependencies installed.

```powershell
uv sync --locked
uv run python -m demo.export
uv run python -m http.server 8894 --bind 127.0.0.1 --directory .local/setline-static
```

Open [the static preview](http://127.0.0.1:8894/). Use HTTP so the browser can load the JavaScript modules. The Django server can stay stopped. Ctrl+C ends the local file server.

## What goes into the build

[The exporter](export.py) uses a standalone Django template engine at build time. It reads the public demo template and generates the synthetic CSV in memory. It does not initialise the project settings, ORM or private application. Relative asset URLs also work in a subdirectory served with a trailing slash.

The output contains `index.html`, the five explicitly named assets under `static/demo/` and any local WOFF or WOFF2 fonts with their OFL or LICENSE text files. Extend `ASSETS` when adding a new JavaScript module, stylesheet or image. Both previews use the same calculations and browser-local CSV processing. The static build requires no backend, shared storage, authentication or secrets at runtime.

Rebuild after changing source files. The command stages files before updating its dedicated output directory. Unexpected contents, linked destinations and unrelated pages cause it to stop. Use `--output` with a fresh directory if the previous output has unrelated or obsolete files.

**Only serve the generated directory.** Its parent can contain private development state. A future host may log HTTP requests independently of the application. Review its settings before publishing. No public deployment is part of this command.

## Check the boundary

Run `uv run python manage.py test demo.test_export`. Tests compare the rendered page, embedded CSV and static assets with the Django version, check repeat builds, and exercise refusal of unrelated files, unexpected assets and redirected paths. The tests use no database.

## Static deployment instructions

These are instructions for a future, separately authorised deployment. The GitHub workflow only runs tests.

1. In a clean checkout, run the checks above. Build with `uv run python -m demo.export --output dist/setline`. This alternative output is useful on hosts that skip hidden folders. The default local build remains `.local/setline-static/`.
2. Inspect the output. Expect `index.html`, the five demo assets, three WOFF2 fonts and two font licences. Serve it locally using the command above with `--directory dist/setline`. Confirm that the queue opens without Django and that the browser makes only same-origin asset requests.
3. Use a separate static origin with no journal cookies, environment secrets, server functions, analytics or upload endpoints. Choose a prebuilt-folder upload with `dist/setline` as the site root. For a build runner use Python 3.12 and uv, install with `uv sync --locked`, run the export command in step 1 and set the publish directory to `dist/setline`. Do not serve the repository root or any parent of the export.
4. Configure HTTPS and normal static file handling for HTML, ES modules, CSS, SVG and WOFF2. Serve unknown paths as 404. If using a subdirectory, ensure the entry URL ends in a slash. Check the host’s request logging and retention independently of the app.
5. In separate browser sessions, check both themes, source rows, chart navigation and the local sample edit in [the CSV guide](README.md#spreadsheet-contract). Verify that import causes no upload, reset affects only the originating tab and requests for `/admin/` and `/accounts/login/` return 404. Retain the previous verified folder for rollback.

The export is disposable. Keep edits in the shared template and assets, then rebuild.
