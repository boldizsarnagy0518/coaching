"""Run a local stdio MCP server that exposes one coach's athletes and memory to an AI client."""
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from coaching.observability import log_event
from memory import mcp_tools

INSTRUCTIONS = f"""You assist a powerlifting coach. This server gives access to the coach's athletes,
their recent training log and a curated per-athlete memory.

Before discussing an athlete, call get_athlete_context and use the active memories.
It shows only the last {mcp_tools.RECENT_SESSIONS} sessions; older_session_count tells how many earlier ones exist.
For older training or a trend, call get_training_history. Limit it to one exercise or a date range when the
question allows, and continue with next_offset until it is null or the question is answered. Never conclude
from recent_sessions alone that something was not trained, and say which dates you looked at.
An exercise search returns unmatched_exercises, the athlete's labels it left out. If one of them may belong to the
question (e.g. "RDL" for deadlift), tell the coach it is not included, and search for it too if it is needed.

Memory must stay small and useful. Only store durable, coaching-relevant facts that will matter
in later weeks: pain or injury, a recurring technique issue, a preference, a schedule/equipment
constraint, a typical response to training, a goal or competition, or a coach decision with its reason.
Do NOT store small talk, one-off moods, numbers already in the training log, guesses, or anything
the coach did not confirm or clearly state. Never diagnose; record what was reported.

Both memory tools create pending proposals. Never claim immediate activation.
Use save_memory_on_coach_request only when the coach explicitly asks you to remember something.
Otherwise, if you notice a fact that clearly meets the rules above, call propose_memory with a reason;
the coach reviews proposals in the app. If a tool reports a duplicate, the same entry already exists;
do not retry with a rephrasing. If a known problem changed (worse, better, other side), do propose it and
state what changed. Set exercise when the fact is about one exercise. If an open entry reads similarly or
already covers the same category and exercise, your proposal is kept but marked as a possible repeat; mention
the existing entry to the coach instead of proposing the same unchanged problem again in other words.

For schedule changes (missed session, different training days), use the upcoming_sessions from
get_athlete_context and call propose_session_change, or propose_reschedule when several sessions
move (e.g. a new weekly schedule). If part of a session was already done, use kind="move_rest" for
the remaining sets with that session's session_id from recent_sessions. Never claim a change is applied: the coach
approves it in the app after seeing the before/after view. Do not change loads or exercises.

Categories: {mcp_tools.CATEGORIES}."""

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)


def build_server(coach):
    """Create the FastMCP server with every tool bound to ``coach``."""
    server = FastMCP("coaching-memory", instructions=INSTRUCTIONS)

    def run(func, *args, **kwargs):
        # Django ORM calls must run outside the event loop thread; call_tool_safely adds logging,
        # connection hygiene and error isolation.
        return sync_to_async(mcp_tools.call_tool_safely, thread_sensitive=True)(
            func.__name__, func, coach, *args, **kwargs)

    @server.tool(annotations=READ_ONLY)
    async def list_athletes() -> list[dict]:
        """List the coach's athletes with their ids."""
        return await run(mcp_tools.list_athletes)

    @server.tool(annotations=READ_ONLY)
    async def get_athlete_context(athlete_id: int) -> dict:
        """Active memories, pending proposal count and the last sessions (prescribed vs actual) of one athlete.

        older_session_count is the number of earlier sessions, available through get_training_history.
        """
        return await run(mcp_tools.get_athlete_context, athlete_id)

    @server.tool(annotations=READ_ONLY)
    async def get_training_history(athlete_id: int, date_from: str | None = None, date_to: str | None = None,
            exercise: str = "", offset: int = 0) -> dict:
        """Past sessions up to today (prescribed vs actual), newest first, in pages.

        date_from, date_to: optional inclusive ISO dates (YYYY-MM-DD). exercise: optional part of a name or code,
        in Hungarian or English; variants match too (squat also finds paused squat) and only matching sets are
        returned; unmatched_exercises lists the athlete's other labels, which are not in the result. total counts
        every match. Pass next_offset as offset for the next page; null means the last page.
        """
        return await run(mcp_tools.get_training_history, athlete_id, date_from, date_to, exercise, offset)

    @server.tool(annotations=READ_ONLY)
    async def search_memories(query: str, athlete_id: int | None = None, include_resolved: bool = True) -> list[dict]:
        """Search active (and optionally resolved) memories by words in content, exercise or reason."""
        return await run(mcp_tools.search_memories, query, athlete_id, include_resolved)

    @server.tool(annotations=WRITE)
    async def propose_memory(athlete_id: int, category: str, content: str, reason: str,
            exercise: str = "", observed_on: str | None = None) -> dict:
        """Propose a durable fact for the coach to approve. Requires a reason why it matters later.

        content: one specific statement, max 300 characters. observed_on: ISO date (YYYY-MM-DD), default today.
        """
        return await run(mcp_tools.propose_memory, athlete_id, category, content, reason, exercise, observed_on)

    @server.tool(annotations=WRITE)
    async def save_memory_on_coach_request(athlete_id: int, category: str, content: str,
            exercise: str = "", observed_on: str | None = None) -> dict:
        """Queue an explicit request for in-app coach approval. This never activates a memory."""
        return await run(mcp_tools.save_memory_on_coach_request, athlete_id, category, content, exercise,
            observed_on)

    @server.tool(annotations=WRITE)
    async def propose_session_change(athlete_id: int, session_id: int, kind: str, reason: str,
            new_date: str | None = None) -> dict:
        """Propose a change to one session: kind="move" (whole unlogged session, new_date YYYY-MM-DD),
        "skip" (whole unlogged session) or "move_rest" (only the unlogged sets of a partially logged
        session go to a new continuation session on new_date).

        Nothing is applied until the coach approves it in the app.
        """
        return await run(mcp_tools.propose_session_change, athlete_id, session_id, kind, reason, new_date)

    @server.tool(annotations=WRITE)
    async def propose_reschedule(athlete_id: int, moves: list[dict], reason: str) -> dict:
        """Propose a new schedule for several unlogged sessions of one plan as a single batch.

        moves: [{"session_id": 12, "new_date": "YYYY-MM-DD"}, ...]. Use it when the training days change
        (e.g. from 3 to 4 days a week). The coach approves or rejects the whole batch in the app.
        """
        return await run(mcp_tools.propose_reschedule, athlete_id, moves, reason)

    return server


class Command(BaseCommand):
    help = "Run the coaching-memory MCP server over stdio for one coach account."

    def add_arguments(self, parser):
        parser.add_argument("--coach", required=True, help="Username of the coach whose data is exposed.")

    def handle(self, *args, **options):
        try:
            coach = get_user_model().objects.get(username=options["coach"], is_active=True)
        except get_user_model().DoesNotExist as exc:
            raise CommandError("Unknown or inactive coach username.") from exc
        # stdout carries the MCP protocol; never print anything else to it (logs go to stderr/file).
        log_event("mcp.server_started", coach=coach.pk)
        build_server(coach).run("stdio")
