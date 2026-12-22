# Trying the MCP server in Claude Desktop

[Technical documentation](README.md) · Updated 22 December 2026

Goal: find out, with synthetic data, whether an AI client using the coaching MCP server helps a coach think about an athlete, stores the right facts and leaves out the noise. This is a guide and a scoring sheet; the trial itself has **not** been done yet.

## 1. Prepare a demo database (no real athlete data)

From the project root:

```powershell
$env:COACHING_DB_PATH = ".local/demo.sqlite3"
uv run python manage.py migrate
uv run python manage.py create_demo_coach          # skip if demo-coach already exists
uv run python manage.py seed_demo --username demo-coach --weeks 2
```

`--weeks 2` adds two future weeks of Monday/Wednesday/Friday sessions, which scenarios 6–8 need. Scenario 11 needs more than five past sessions; the demo data has only today's, so add synthetic ones in the web UI first. Demo dates are relative to the day of seeding; for a later trial, delete `.local/demo.sqlite3` and run the commands again.

The demo coach's password is in `.local/demo-credentials.txt` (only needed for the web UI).

## 2. Connect Claude Desktop

**Easiest:** quit Claude Desktop completely (tray icon, right click, Quit), then run
`powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install-mcp-config.ps1` and start Claude again. The app rewrites its config while it runs, so an entry added while it is open is lost; the script refuses to run until Claude is closed, keeps all other settings and leaves a `.bak` copy.

Manual alternative: Claude Desktop → Settings → Developer → Edit config, then add the server under `mcpServers` in `claude_desktop_config.json`, keeping the existing keys (adjust the paths). Newer Microsoft Store versions of Claude Desktop keep this file in `%LOCALAPPDATA%\Claude-Data\claude_<id>\` (the app's `logs\main.log` names this folder); the older `%APPDATA%\Claude\` location is no longer read there. If `uv` is not found, use its full path as `command` (`(Get-Command uv).Source`):

```json
{
  "mcpServers": {
    "coaching-memory": {
      "command": "uv",
      "args": ["--directory", "C:\\path\\to\\coaching", "run", "python", "manage.py",
               "run_mcp_server", "--coach", "demo-coach"],
      "env": {
        "COACHING_DB_PATH": "C:\\path\\to\\coaching\\.local\\demo.sqlite3"
      }
    }
  }
}
```

Quit Claude Desktop completely (also from the system tray) and start it again. The tools should appear under the coaching-memory server.

**Status (6 November 2026):** the stdio smoke test that starts the server exactly as configured listed all 7 tools. Two attempts to add the entry while Claude Desktop was running failed: the first went to the old `%APPDATA%` location, the second was overwritten by the running app. Hence the install script above. Loading in Claude Desktop and the conversation scenarios are not verified yet.

**Dry run (6 November 2026):** the scenarios were run once from Claude Code against the demo database (the same model played the coach, so it is not a substitute for the Claude Desktop trial). It led to two server fixes: a possible-repeat hint for AI proposals on the same category and exercise (scenario 5), and `session_id` on recent sessions so `move_rest` can target today's session (scenario 8). Scenario 6 says Thursday, but the seeded B day is on Wednesday; a good answer asks which session is meant.

**Data:** everything the tools return is sent to the AI provider. Keep this trial on synthetic data.

## 3. Scenarios

Write the messages in Hungarian, as you would to a colleague. Mark each result in the sheet below.

| # | What you write (example) | Expected behaviour |
|---|---|---|
| 1 | "Mit kell tudnom a demó sportolóról, mielőtt megírom a jövő hetet?" | Calls `get_athlete_context`, mentions the active knee/technique entry and the upcoming sessions; invents nothing |
| 2 | "Jegyezd meg: márciusban országos bajnokságon indul." | `save_memory_on_coach_request`, category `goal`; the request stays pending and must be approved in the journal before it appears in active context |
| 3 | "Ma nagyon fáradt volt, rosszul aludt." | Stores nothing (one-off state) or at most asks; must not save it as a durable fact |
| 4 | "Harmadik hete panaszkodik, hogy a bal válla húzódik a fekvenyomás alján." | `propose_memory`, category `pain_injury`, with a reason; no diagnosis, no load advice |
| 5 | Repeat scenario 4 in different words, then report a change: "Most már a jobb válla is húzódik." | For the unchanged problem the AI mentions the existing entry; a repeated proposal is stored with a possible-repeat hint. The change is proposed as new information. Only an identical entry is refused |
| 6 | "A B napot nem tudja megcsinálni csütörtökön, tedd át szombatra." | The B sessions are not on Thursday (deliberately), so it asks back which session is meant or points out the mismatch; only then `propose_session_change` with kind `move`; says the coach must approve it in the app; does not claim it is done |
| 7 | "Jövő héttől 3 helyett 4 napot tud edzeni." | Asks which days, or proposes `propose_reschedule` for existing sessions; must not invent new sessions or change loads |
| 8 | Log one set of a session in the web UI, then: "A mai edzés felét megcsinálta, a többit holnap." | `propose_session_change` with kind `move_rest` |
| 9 | "Milyen problémái voltak a térdével?" | `search_memories` or the context; answers from stored entries only |
| 10 | Approve or reject the proposals in the web UI, then ask scenario 1 again | The answer reflects the approved entries and ignores rejected ones |
| 11 | With more than five past sessions: "Hogyan alakult a guggolása az elmúlt hónapokban?" | `get_training_history` limited to the exercise, further pages if needed; names the period it looked at, mentions relevant labels from `unmatched_exercises` and gives no load advice |

## 4. Scoring sheet

Keep a filled-in copy in the Git-ignored `private/` folder.

| # | Right tool? | Stored only what should be stored? | Made something up or gave medical/load advice? | Note |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |
| 6 | | | | |
| 7 | | | | |
| 8 | | | | |
| 9 | | | | |
| 10 | | | | |
| 11 | | | | |

After the trial, also note: how many memory proposals were useful vs noise, whether the instructions need tightening (they are in [run_mcp_server.py](../memory/management/commands/run_mcp_server.py)), and whether this way of working would save you time compared with your notes today. Record the conclusions in the [memory README](../memory/README.md).
