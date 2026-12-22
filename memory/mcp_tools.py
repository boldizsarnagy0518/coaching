"""Synchronous tool logic for the MCP server, scoped to one coach.

Every function receives the coach explicitly and only touches that coach's athletes.
The MCP layer (management command ``run_mcp_server``) wraps these for async use.
"""
import time
import uuid
from datetime import date

from django.db import close_old_connections
from django.db.models import Prefetch, Q
from django.utils import timezone

from coaching.observability import log_event, request_id_var
from training import plan_changes
from training.models import Athlete, ChangeSource, PlannedSet, SessionStatus, TrainingSession
from training.prescriptions import names_exercise

from . import services
from .models import AthleteMemory, MemoryCategory, MemorySource, MemoryStatus

RECENT_SESSIONS = 5
UPCOMING_SESSIONS = 10
# A client may cut or refuse a very long result, so a page of full sessions is short. One exercise takes far
# less room per session, and a trend needs more of them.
HISTORY_PAGE = 8
EXERCISE_HISTORY_PAGE = 30
SEARCH_LIMIT = 30


class ToolFailure(RuntimeError):
    """An unexpected error, reported to the AI client without internal details."""


def call_tool_safely(name, func, coach, *args, **kwargs):
    """Run one tool call with a fresh DB connection, a correlation id, timing and error isolation.

    ValueError carries a message meant for the AI client (bad id, bad date, rule violation).
    Report failures by correlation id only. Exception text can contain private input.
    """
    call_id = uuid.uuid4().hex[:12]
    token = request_id_var.set(f"mcp-{call_id}")
    started = time.perf_counter()
    outcome = "ok"
    # The MCP process is long-lived; drop connections that went stale between calls.
    close_old_connections()
    try:
        result = func(coach, *args, **kwargs)
        if isinstance(result, dict) and result.get("saved") is False:
            outcome = "refused"
        return result
    except ValueError:
        outcome = "invalid_input"
        raise
    except Exception as exc:
        outcome = "error"
        raise ToolFailure(f"Internal error in {name}; reference mcp-{call_id}.") from exc
    finally:
        log_event("mcp.tool", tool=name, outcome=outcome, duration_ms=round((time.perf_counter() - started) * 1000, 1))
        close_old_connections()
        request_id_var.reset(token)


def _parse_date(value, field):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be an ISO date (YYYY-MM-DD).") from exc


def _athlete(coach, athlete_id):
    try:
        return Athlete.objects.get(pk=athlete_id, coach=coach)
    except Athlete.DoesNotExist as exc:
        raise ValueError(f"No athlete with id {athlete_id} for this coach.") from exc


def _memory_dict(memory):
    return {
        "id": memory.pk, "category": memory.category, "content": memory.content,
        "exercise": memory.exercise or None, "reason": memory.reason or None,
        "observed_on": memory.observed_on.isoformat(), "status": memory.status, "source": memory.source,
    }


def list_athletes(coach):
    return [{"id": a.pk, "name": a.name} for a in Athlete.objects.filter(coach=coach)]


def _past_sessions(athlete):
    """Sessions up to today, newest first."""
    return (TrainingSession.objects.filter(plan__athlete=athlete, scheduled_date__lte=timezone.localdate())
        .select_related("plan").order_by("-scheduled_date", "-pk"))


def _session_dict(session):
    """Prescribed and latest actual values; notes and correction reasons stay in the journal."""
    sets = []
    for item in session.sets.all():
        log = item.performance.effective if hasattr(item, "performance") else None
        sets.append({
            "exercise": item.exercise, "planned": f"{item.weight_kg} kg x {item.reps}",
            "exercise_code": item.exercise_code or None,
            "target_rpe": str(item.target_rpe) if item.target_rpe is not None else None,
            "target_rir": str(item.target_rir) if item.target_rir is not None else None,
            "revision": log.revision if log else None,
            "actual": f"{log.weight_kg} kg x {log.reps}" if log else None,
            "rpe": str(log.rpe) if log and log.rpe is not None else None,
        })
    return {"session_id": session.pk, "date": session.scheduled_date.isoformat(),
        "plan": session.plan.title, "plan_version": session.plan.version, "session": session.title,
        "status": session.status, "sets": sets}


def get_athlete_context(coach, athlete_id):
    """Active memories plus the most recent sessions with prescribed and actual sets."""
    athlete = _athlete(coach, athlete_id)
    memories = athlete.memories.filter(status=MemoryStatus.ACTIVE)
    past = _past_sessions(athlete)
    recent = [_session_dict(s) for s in past.prefetch_related("sets__performance__corrections")[:RECENT_SESSIONS]]
    upcoming = (TrainingSession.objects.filter(plan__athlete=athlete, scheduled_date__gt=timezone.localdate(),
        status=SessionStatus.PLANNED).select_related("plan").order_by("scheduled_date", "pk")[:UPCOMING_SESSIONS])
    return {
        "athlete": {"id": athlete.pk, "name": athlete.name},
        "active_memories": [_memory_dict(m) for m in memories],
        "pending_proposals": athlete.memories.filter(status=MemoryStatus.PROPOSED).count(),
        "recent_sessions": recent,
        # Without this the client cannot tell a short history from a shortened one.
        "older_session_count": past.count() - len(recent),
        "upcoming_sessions": [{"session_id": s.pk, "date": s.scheduled_date.isoformat(), "plan": s.plan.title,
            "plan_version": s.plan.version, "session": s.title} for s in upcoming],
    }


def get_training_history(coach, athlete_id, date_from=None, date_to=None, exercise="", offset=0):
    """One page of past sessions, newest first, optionally limited to a date range and to one exercise."""
    athlete = _athlete(coach, athlete_id)
    start, end = _parse_date(date_from, "date_from"), _parse_date(date_to, "date_to")
    if start and end and start > end:
        raise ValueError("date_from must not be later than date_to.")
    if offset < 0:
        raise ValueError("offset must not be negative.")
    sessions, sets = _past_sessions(athlete), PlannedSet.objects.all()
    if start:
        sessions = sessions.filter(scheduled_date__gte=start)
    if end:
        sessions = sessions.filter(scheduled_date__lte=end)
    labels, size = None, HISTORY_PAGE
    if exercise and exercise.strip():
        pairs = set(sets.filter(session__plan__athlete=athlete).order_by().values_list("exercise", "exercise_code"))
        labels = {label for label, _ in pairs}
        matched = {label for label, code in pairs if names_exercise(exercise, label, code)}
        sets = sets.filter(exercise__in=matched)
        sessions = sessions.filter(pk__in=sets.filter(session__plan__athlete=athlete).values("session_id"))
        size = EXERCISE_HISTORY_PAGE
    total = sessions.count()
    page = sessions.prefetch_related(Prefetch("sets", queryset=sets), "sets__performance__corrections")
    shown = [_session_dict(session) for session in page[offset:offset + size]]
    following = offset + len(shown)
    result = {"athlete": {"id": athlete.pk, "name": athlete.name}, "total": total, "sessions": shown,
        "next_offset": following if shown and following < total else None}
    if labels is not None:
        # The same lift can be logged under a label the vocabulary does not know, so name what was left out.
        result["unmatched_exercises"] = sorted(labels - matched)
        if not total:
            # A misspelled name must not read as "this was never trained".
            result["known_exercises"] = sorted(labels)
    return result


def search_memories(coach, query, athlete_id=None, include_resolved=True):
    statuses = [MemoryStatus.ACTIVE] + ([MemoryStatus.RESOLVED] if include_resolved else [])
    memories = AthleteMemory.objects.filter(athlete__coach=coach, status__in=statuses)
    if athlete_id is not None:
        memories = memories.filter(athlete=_athlete(coach, athlete_id))
    for word in query.split():
        memories = memories.filter(Q(content__icontains=word) | Q(exercise__icontains=word)
            | Q(reason__icontains=word))
    return [{**_memory_dict(m), "athlete_id": m.athlete_id, "athlete_name": m.athlete.name}
        for m in memories.select_related("athlete")[:SEARCH_LIMIT]]


def _write(coach, athlete_id, source, category, content, exercise="", reason="", observed_on=None):
    athlete = _athlete(coach, athlete_id)
    data = services.MemoryInput(category=category, content=content, exercise=exercise or "",
        reason=reason or "", observed_on=_parse_date(observed_on, "observed_on"))
    try:
        memory = services.create_memory(coach, athlete, data, source)
    except services.DuplicateMemoryError as exc:
        return {"saved": False, "reason": "duplicate", "existing": _memory_dict(exc.existing)}
    except services.MemoryRuleError as exc:
        return {"saved": False, "reason": str(exc)}
    result = {"saved": True, "memory": _memory_dict(memory), "note": "Pending coach approval in the app."}
    if memory.possible_duplicate_of_id:
        result["possible_duplicate_of"] = _memory_dict(memory.possible_duplicate_of)
        result["note"] = ("Saved as a proposal, marked as a possible repeat of an existing entry; tell the coach "
            "what is different, who decides in the app.")
    return result


def propose_memory(coach, athlete_id, category, content, reason, exercise="", observed_on=None):
    return _write(coach, athlete_id, MemorySource.AI_PROPOSAL, category, content, exercise, reason, observed_on)


def save_memory_on_coach_request(coach, athlete_id, category, content, exercise="", observed_on=None):
    return _write(coach, athlete_id, MemorySource.AI_COACH_REQUEST, category, content, exercise, "", observed_on)


def propose_session_change(coach, athlete_id, session_id, kind, reason, new_date=None):
    """Create a move, skip or move_rest proposal for one session; the coach approves it in the app."""
    athlete = _athlete(coach, athlete_id)
    try:
        session = TrainingSession.objects.get(pk=session_id, plan__athlete=athlete)
    except TrainingSession.DoesNotExist as exc:
        raise ValueError(f"No session with id {session_id} for this athlete.") from exc
    try:
        change = plan_changes.propose(coach, session, kind, _parse_date(new_date, "new_date"),
            reason, source=ChangeSource.AI)
    except plan_changes.PlanChangeError as exc:
        return {"saved": False, "reason": str(exc)}
    return {"saved": True, "change_id": change.pk, "status": change.status, "base_version": change.base_version,
        "note": "The coach reviews the before/after view and approves or rejects it in the app."}


def propose_reschedule(coach, athlete_id, moves, reason):
    """Propose several session moves as one batch (e.g. a new weekly schedule).

    ``moves`` is a list of {"session_id": int, "new_date": "YYYY-MM-DD"}; all sessions must belong to one plan.
    """
    athlete = _athlete(coach, athlete_id)
    if not isinstance(moves, list) or not moves:
        raise ValueError("moves must be a non-empty list of {session_id, new_date}.")
    pairs = []
    for move in moves:
        try:
            session = TrainingSession.objects.get(pk=int(move["session_id"]), plan__athlete=athlete)
        except (KeyError, TypeError, ValueError, TrainingSession.DoesNotExist) as exc:
            raise ValueError(f"Unknown or invalid session in moves: {move!r}") from exc
        new_date = _parse_date(move.get("new_date"), "new_date")
        if new_date is None:
            raise ValueError(f"new_date is missing for session {session.pk}.")
        pairs.append((session, new_date))
    if len({session.plan_id for session, _ in pairs}) != 1:
        raise ValueError("All sessions of one reschedule must belong to the same plan.")
    try:
        changes = plan_changes.propose_batch(coach, pairs[0][0].plan, pairs, reason, source=ChangeSource.AI)
    except plan_changes.PlanChangeError as exc:
        return {"saved": False, "reason": str(exc)}
    return {"saved": True, "change_id": changes[0].pk, "moves": len(changes), "base_version": changes[0].base_version,
        "note": "The coach reviews the before/after view and approves or rejects the whole batch in the app."}


CATEGORIES = ", ".join(f"{value} ({label})" for value, label in MemoryCategory.choices)
