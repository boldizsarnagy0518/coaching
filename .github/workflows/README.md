# Automated checks

[Project overview](../../README.md) · Updated 18 December 2026

## Responsibility

The [tests.yml](tests.yml) GitHub Actions workflow checks the project on push and pull request events.

## Current state

The Ubuntu job uses Python 3.12, uv 0.8.14 and Node.js 24. It installs the locked Python dependencies, runs Ruff, checks Django and migration drift, then runs the full Django suite and a coverage report. The minimum combined Python coverage is 85% with branch measurement enabled. Node’s built-in test runner checks the demo calculations and chart output without installing npm dependencies.

The local suite passed 113 Django tests with 97% coverage and 9 JavaScript tests. Check the [Actions page](https://github.com/boldizsarnagy0518/coaching/actions/workflows/tests.yml) for the result on a particular revision. Only read access to repository contents is requested. There is no deployment step in Actions.

**Outside this workflow** — automated browser tests, tests on PostgreSQL and on multiple Python versions, load testing, automatic deployment.

## Decisions and reasoning

| Decision | Why? | Consequence / limit |
|---|---|---|
| Install from the lockfile | Dependencies must not change unnoticed | Dependency updates change the lockfile and tests together |
| A missing migration is a failure | A model change must not be pushed without a schema update | The correctness of data-preserving migrations needs separate review |
| Lint and coverage gate | Catch likely bugs and untested code before merging | Line length is not enforced; the threshold can be raised as coverage grows |
| Functional and permission tests | The real workflow and data isolation are the first risks | They do not prove full security |
| Separate deployment checks | The hosted demo is independent of the private journal | When connected, [Netlify](../../demo/EXPORT.md) runs its own demo checks on the production branch. It does not wait for the full Actions job. |

## Verification

The root [README](../../README.md) lists the local commands. Remote result: the run for the given commit on the repository's Actions page. Never treat a failed check as passing because of an earlier green run.

## Next step

Recheck concurrency against the target database if the journal moves beyond SQLite.
