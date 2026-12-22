# Technical documentation

[Project overview](../README.md) · Updated 21 December 2026

## Responsibility

Keep implementation details and verification evidence close to the code. Keep private data, business research and field notes outside the repository.

## Current state

| Document | Scope |
|---|---|
| [Engineering review](engineering-review.md) | Verified findings, fixes, design boundaries and deferred decisions |
| [Local block import](../training/ingestion/README.md) | Reproducible CSV validation and synthetic application |
| [Implementation status](implementation-status.md) | Working components and open technical questions |
| [SetPrism](../demo/README.md) | Spreadsheet contract, rules and module structure |
| [Visual review](visual-review.md) | Synthetic screenshots, design decisions and browser checks |
| [Static export](../demo/EXPORT.md) | Build and deployment boundary |
| [Plan review regressions](plan-change-regressions.md) | How the journal handles changed work and historical decisions |
| [MCP trial](mcp-trial.md) | Synthetic test scenarios for an optional local client |
| [CSV and Google Sheets](data-transfer/README.md) | Authenticated journal transfers and their limits |

## Decisions and reasoning

Each module owns its README. The project index links to those guides so a reviewer can trace a behaviour to its implementation. Separate observations, limitations and proposals. Keep the documentation in English and the journal interface in Hungarian.

## Documentation rule for further development

1. Every new module with its own responsibility gets a `README.md`. Empty packages or individual files do not need their own description.
2. It contains: **responsibility; current state; what is missing; decision, reason and consequence; verification; next step; date of update**.
3. Rewrite the current state to match the code. When an earlier decision changes, briefly keep what replaced it and why.
4. Do not describe a proposed next step as a finished feature. The existence of a test command does not prove a successful run; record the result that was actually verified.
5. Details live primarily in the module README. Update the root index and the implementation summary only when the overall project state changes.
6. Code, tests and their documentation go into the same change. Use relative links so they also work on GitHub.
7. Never write personal data, passwords or API keys into documentation. A filled-in worksheet containing personal data belongs in the Git-ignored `private/` folder.

### README template for a new module

```markdown
# Module name

Updated: DD Month YYYY

## Responsibility
Which task does it handle, and which other part does it connect to?

## Current state
What actually works? What is missing or limited?

## Decisions and reasoning
| Decision | Why? | Consequence / limit |
|---|---|---|

## Verification
Command, test or manual check; last verified result.

## Next step
The next concrete work package and the open decision.
```

## Verification

For documentation changes, check that the text matches the code, that relative links resolve and review the Git diff. A purely textual change does not require new application tests.

## Next step

Recheck the module index and examples when behaviour changes.
