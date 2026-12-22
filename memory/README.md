# Athlete memory and MCP server

[Project overview](../README.md) · Updated 21 December 2026

## Responsibility

A curated, per-athlete "second memory" for the coach: durable facts such as pain, recurring technique issues, preferences, constraints, typical responses to training, goals and coach decisions. All writes use the same service. Only a direct coach entry in the journal can start active. Training numbers stay in the [training log](../training/README.md) and are not copied here.

## Current state

| Part | Works | Still missing |
|---|---|---|
| Data model | `AthleteMemory`: category, content, optional exercise and reason, observation date, status, source, creator, reviewer | Free-form tags, attachments, links to a specific session or plan version |
| Coach entry (web) | **Emlékek** page from the athlete page; entries are active immediately; active and proposed entries can be edited under the same rules (marked "szerkesztve") | Side-by-side revision comparison |
| Coach review | Approve / reject AI proposals; resolve and reactivate active entries | Bulk review, notifications |
| Selection rules | Fixed categories, 12–300 characters, near-duplicate rejection, AI proposals on a category and exercise that already has an open entry are marked "possible repeat" for the coach, reason required for unsolicited suggestions, max 10 pending proposals per athlete | Expiry dates, automatic review reminders for old entries |
| MCP server | Local stdio server for one coach: list athletes, athlete context, search, propose, queue an explicit request, propose session changes and batch reschedules | Remote/hosted access, athlete-side AI, in-app chat |

Main files: [models.py](models.py), [services.py](services.py) (write and review rules), [views.py](views.py), [mcp_tools.py](mcp_tools.py) (tool logic), [run_mcp_server.py](management/commands/run_mcp_server.py) (MCP wiring and AI instructions), [tests.py](tests.py). Screen: [athlete_memory.html](../templates/memory/athlete_memory.html).

## How entries get in

| Path | Source | Status after saving |
|---|---|---|
| Coach types it on the Emlékek page | `coach` | Active |
| Coach tells the AI "remember that…" → `save_memory_on_coach_request` | `ai_coach_request` | Pending until reviewed in the journal |
| AI notices a durable fact on its own → `propose_memory` (reason required) | `ai_proposal` | Proposed; becomes active only after coach approval |

Both MCP memory tools queue proposals, share the same pending limit and can flag a similar topic. A successful `saved` result means that the proposal was stored. The client cannot authenticate a coach's intent by choosing a tool name. Previously active chat entries retain their original status. No automatic retroactive approval was recorded.

Each edit or decision checks ownership and revision under lock. A stale form requires a fresh review. `MemoryRevision` stores the old fields for edits and the actor, time and statuses for every subsequent change. The journal shows earlier wording and transitions to the owning coach. Prior wording cannot be recovered for edits made before this migration. Revision history and set notes are excluded from MCP context. The unscoped model editor was removed from Django admin.

Resolved entries stay visible as history and can be reactivated. Rejected proposals are kept in the database for traceability but are hidden.

## Using the MCP server with an AI client

The server runs locally over stdio and exposes only the given coach's athletes. Example for Claude Desktop (`claude_desktop_config.json`); replace the path and the username:

```json
{
  "mcpServers": {
    "coaching-memory": {
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\Coaching", "run", "python", "manage.py",
               "run_mcp_server", "--coach", "YOUR_USERNAME"]
    }
  }
}
```

Tools: `list_athletes`, `get_athlete_context` (active memories, pending count, last 5 sessions up to today with `session_id`, status and prescribed vs actual sets, next 10 planned sessions), `search_memories`, `propose_memory`, `save_memory_on_coach_request`, `propose_session_change` (move, skip or move the remaining sets of one session) and `propose_reschedule` (several sessions of one plan as one batch). The last two tools create plan change proposals that the coach approves in the app, see the [training module](../training/README.md). The server's instructions tell the AI what is worth storing and what is not.

**Data protection** — A connected client can send tool output to its AI provider. Use the [synthetic trial](../docs/mcp-trial.md). Keep personal and health information out of test data and tool calls.

## Decisions and reasoning

| Decision | Why? | Consequence / limit |
|---|---|---|
| Separate `memory` app | Memory is its own responsibility and is reused by the UI and MCP | `training` views count memories for the athlete page |
| Fixed categories, no "other" | Forces each entry to be a specific, durable coaching fact | Something that fits no category is not stored |
| Unsolicited AI suggestions need a reason and approval | The AI must not fill the memory with low-value or wrong items | The coach has to review proposals regularly |
| Explicit requests still require in-app approval | Client intent is unverified | Existing clients retain the same tool signature and receive a pending status |
| Near-duplicate check (normalised text, containment, similarity ≥ 0.85) within open entries of the same category | Rephrased repeats should not pile up | Very different wording of the same fact can still get through; this is a heuristic |
| An AI proposal on the same category and exercise (case-insensitive) as an open entry is kept but marked `possible_duplicate_of`; the AI is told, and the memory page shows "Lehetséges ismétlés" with the existing entry | The 6 November dry run showed a rephrased shoulder complaint passing the text check. Refusing it outright (first fix) would also drop a genuinely new problem on the same exercise, e.g. a second technique issue in the squat; replaced by a hint on 8 November at the user's decision | The coach has to judge these proposals; without an exercise only the text check applies |
| Recent sessions carry their `session_id` | `move_rest` targets today's partly logged session, which is not among the upcoming ones | – |
| Pending proposal cap (10 per athlete) | An over-eager AI cannot flood the review queue | Further proposals are refused until the coach reviews |
| Limited edit and decision history | Preserve context across a wording change, approval or resolution | Historical memory text is sensitive and requires the same protections as the original |
| Resolve instead of delete | History stays visible ("the knee problem in spring") | A final data-protection deletion process is separate work |
| MCP instead of an in-app chat first | The idea can be tried in an existing AI client without building a chat UI or managing API keys | Requires a desktop AI client; not usable by athletes |
| Business rules in `services.py`, thin MCP layer | The web UI and the AI follow exactly the same rules | New write paths must call the services, not the model directly |
| ORM calls wrapped with `sync_to_async` | FastMCP runs tools in an event loop; Django's ORM is synchronous | Tool logic stays testable as plain functions |
| Every tool call goes through `call_tool_safely` | A long-running process needs fresh DB connections, a correlation id, timing and error isolation | Unexpected errors reach the AI only as a generic message with a reference; see [operations](../ops/README.md) |

## Verification

`uv run python manage.py test memory` covers coach isolation, stale revisions, selection rules, transitions and tool calls through FastMCP. See [current verification](../docs/implementation-status.md) and [error isolation tests](../ops/tests.py).

A manual stdio smoke test with the official MCP Python client (initialize, list tools, call `list_athletes`) succeeded against a temporary local account that was removed afterwards. On 6 November 2026 the ten trial scenarios were run against the demo database from Claude Code (not Claude Desktop), with the same model writing the coach messages and answering, so the AI-behaviour scores are self-assessed. Server-side findings: a rephrased duplicate proposal was accepted (fixed by the same-topic rule) and today's session id was missing from the context (fixed). The earlier plan-wide staleness and session-ordering issues were subsequently addressed by per-session version checks and explicit ordering. The Claude Desktop run with a real coach has not been done yet.

## Next step

1. Run the [Claude Desktop trial](../docs/mcp-trial.md) with synthetic data and check whether the AI proposes useful entries and leaves out the noise; tune the instructions and rules based on what you see.
2. Consider a review date for temporary issues.
