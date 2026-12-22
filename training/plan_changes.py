"""Propose, preview and apply session changes with plan versioning.

Rules:
- only sessions without any logged set can be moved or skipped (logged work is never rewritten);
- a partially logged session can only have its remaining (unlogged) sets moved to a new
  continuation session; the logged sets stay where they are;
- several moves can be proposed together as one batch (e.g. a new weekly schedule); a batch is
  approved or rejected as a whole and produces a single new plan version;
- a proposal records the plan version it was based on; it goes stale only if one of its own
  sessions was changed by another approved change since then (other sessions may change freely);
- applying a change increments the plan version and keeps the before/after values on the record.
"""
import hashlib
import json
import uuid
from dataclasses import dataclass, field

from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from coaching.observability import log_event

from .ingestion import csv_v1
from .models import (
    Athlete,
    ChangeKind,
    ChangeSource,
    ChangeStatus,
    ImportedSet,
    PlanChange,
    PlannedSet,
    SessionStatus,
    SetCorrection,
    SetLog,
    TrainingImport,
    TrainingPlan,
    TrainingSession,
)
from .prescriptions import exercise_code

MAX_PENDING_CHANGES = 10
MAX_BATCH_SIZE = 20
MIN_AI_REASON = 12


class PlanChangeError(ValueError):
    """Raised when a change breaks a rule; the message is user-facing (Hungarian)."""


class ReviewRequired(PlanChangeError):
    """A still-open proposal requires a new explicit review."""


@dataclass(frozen=True)
class RemainingReview:
    sets: tuple
    digest: str
    proof: str

    @property
    def moving(self):
        return [s.pk for s in self.sets if not s.logged]


def remaining_review(coach, change):
    """Use one set of rows for the visible list, counts and signed state."""
    _review(coach, change)
    session = change.session
    sets = tuple(session.sets.annotate(logged=Count("performance")).order_by("pk"))
    state = [
        change.plan_id, change.base_version, change.kind, change.old_date, change.new_date,
        session.pk, session.scheduled_date, session.status,
        [(s.pk, s.exercise, s.exercise_code, s.reps, s.weight_kg, s.target_rpe, s.target_rir,
            s.percent, s.reference_kind, s.reference_kg, s.logged) for s in sets],
    ]
    digest = hashlib.sha256(json.dumps(state, default=str).encode()).hexdigest()
    proof = signing.dumps([coach.pk, change.pk, digest], salt="training.move_rest")
    return RemainingReview(sets, digest, proof)


def _check_proof(coach, change, proof):
    try:
        owner, proposal, digest = signing.loads(proof or "", salt="training.move_rest")
        if (owner, proposal) == (coach.pk, change.pk):
            return digest
    except signing.BadSignature:
        pass
    raise ReviewRequired("A jóváhagyási nézet érvénytelen. Ellenőrizd újra a sorozatokat.")


def _writable_session(coach, session):
    plan = TrainingPlan.objects.select_for_update().get(pk=session.plan_id)
    if plan.athlete.coach_id != coach.pk:
        raise PermissionError("Session does not belong to this coach.")
    current = plan.sessions.get(pk=session.pk)
    if current.status == SessionStatus.SKIPPED:
        raise PlanChangeError("Ez az edzés már ki van hagyva.")
    return current


def _owned_athlete(coach, athlete):
    current = Athlete.objects.select_for_update().get(pk=athlete.pk)
    if current.coach_id != coach.pk:
        raise PermissionError("Athlete does not belong to this coach.")
    return current


@transaction.atomic
def create_plan(coach, athlete, *, title, block_code=""):
    athlete = _owned_athlete(coach, athlete)
    block_code = block_code.strip()
    if block_code and athlete.plans.filter(block_code=block_code).exists():
        raise PlanChangeError("Ez a blokkazonosító már szerepel a sportoló tervei között.")
    plan = TrainingPlan(athlete=athlete, title=title, block_code=block_code)
    plan.full_clean()
    plan.save(force_insert=True)
    log_event("plan.created", plan=plan.pk, athlete=athlete.pk)
    return plan


def _validate_set(record):
    try:
        # Keep duplicate submission handling at the unique database boundary.
        record.full_clean(validate_unique=False, validate_constraints=False)
    except ValidationError as exc:
        raise PlanChangeError("A sorozat adatai érvénytelenek.") from exc


@transaction.atomic
def add_set(coach, session, item):
    item.session = _writable_session(coach, session)
    item.exercise_code = exercise_code(item.exercise)
    _validate_set(item)
    item.save(force_insert=True)
    log_event("planned_set.created", session=session.pk, set=item.pk)


@transaction.atomic
def record_set(coach, item, data, expected_session):
    session = _writable_session(coach, item.session)
    if str(session.pk) != str(expected_session) or not PlannedSet.objects.filter(pk=item.pk, session=session).exists():
        raise PlanChangeError("A sorozat másik edzéshez került. Nyisd meg újra a naplózáshoz.")
    original = SetLog(planned_set=item, **data)
    _validate_set(original)
    original.save(force_insert=True)


@transaction.atomic
def correct_set(coach, item, *, expected_revision, reason, reps, weight_kg, rpe, notes):
    """Append a complete snapshot while holding the same plan lock as first submission."""
    session = _writable_session(coach, item.session)
    original = SetLog.objects.select_for_update().filter(planned_set_id=item.pk, planned_set__session=session).first()
    if original is None:
        raise PlanChangeError("Hiányzik az eredeti teljesítés.")
    current = original.effective
    if current.revision != expected_revision:
        raise PlanChangeError("A teljesítést közben javították. Nyisd meg újra a sorozatot.")
    correction = SetCorrection(original=original, coach=coach, revision=current.revision + 1,
        reason=reason.strip(), reps=reps, weight_kg=weight_kg, rpe=rpe, notes=notes.strip())
    _validate_set(correction)
    if all(getattr(correction, key) == getattr(current, key) for key in ("reps", "weight_kg", "rpe", "notes")):
        raise PlanChangeError("A teljesítés nem változott.")
    correction.save(force_insert=True)
    log_event("set_log.corrected", set=item.pk, revision=correction.revision, coach=coach.pk)
    return correction


@dataclass(frozen=True)
class PreviewRow:
    session: TrainingSession
    before: object
    after: object
    skipped_after: bool
    changed: bool
    same_day_conflict: bool
    note: str = ""
    is_new: bool = field(default=False)


def _logged_counts(session):
    counts = session.sets.aggregate(total=Count("pk"), logged=Count("pk", filter=Q(performance__isnull=False)))
    return counts["total"], counts["logged"]


def _check_session(session, kind):
    if session.status == SessionStatus.SKIPPED:
        raise PlanChangeError("Ez az edzés már ki van hagyva.")
    total, logged = _logged_counts(session)
    if kind == ChangeKind.MOVE_REST:
        if logged == 0:
            raise PlanChangeError("Még nincs naplózott sorozat; az egész edzést helyezd át.")
        if logged == total:
            raise PlanChangeError("Nincs hátralévő, naplózatlan sorozat.")
    elif logged:
        raise PlanChangeError("Már naplózott edzés nem helyezhető át és nem hagyható ki; "
            "a hátralévő sorozatokat külön áthelyezheted. A teljesítés megmarad.")


def _pending_groups(plan):
    pending = plan.changes.filter(status=ChangeStatus.PROPOSED)
    return pending.filter(batch__isnull=True).count() + pending.exclude(batch__isnull=True).values("batch").distinct().count()


def _current_moves(plan, moves):
    # Resolve before filtering unchanged dates. Cached callers may have an older schedule.
    current = plan.sessions.in_bulk([session.pk for session, _ in moves])
    try:
        return [(current[session.pk], day) for session, day in moves]
    except KeyError as exc:
        raise PlanChangeError("Az edzés nem ehhez a tervhez tartozik.") from exc


def _validate_item(session, kind, new_date):
    if kind not in ChangeKind.values:
        raise PlanChangeError("Ismeretlen módosítástípus.")
    _check_session(session, kind)
    if kind in (ChangeKind.MOVE, ChangeKind.MOVE_REST):
        if new_date is None:
            raise PlanChangeError("Áthelyezéshez új dátum kell.")
        if new_date == session.scheduled_date:
            raise PlanChangeError("Az új dátum megegyezik a jelenlegivel.")
        return new_date
    return None


def _validate_common(plan, coach, reason, source, sessions):
    if plan.athlete.coach_id != coach.pk:
        raise PermissionError("Session does not belong to this coach.")
    if source not in ChangeSource.values:
        raise PlanChangeError("Ismeretlen forrás.")
    reason = " ".join(reason.split())
    if source == ChangeSource.AI and len(reason) < MIN_AI_REASON:
        raise PlanChangeError("AI-javaslathoz indoklás kell.")
    if _pending_groups(plan) >= MAX_PENDING_CHANGES:
        raise PlanChangeError("Túl sok jóváhagyásra váró módosítás; előbb nézd át őket.")
    if plan.changes.filter(status=ChangeStatus.PROPOSED, session__in=sessions).exists():
        raise PlanChangeError("Erre az edzésre már van jóváhagyásra váró módosítás.")
    return reason[:300]


@transaction.atomic
def propose(coach, session, kind, new_date=None, reason="", source=ChangeSource.COACH):
    plan = TrainingPlan.objects.select_for_update().get(pk=session.plan_id)
    reason = _validate_common(plan, coach, reason, source, [session])
    [(session, new_date)] = _current_moves(plan, [(session, new_date)])
    new_date = _validate_item(session, kind, new_date)
    change = PlanChange.objects.create(plan=plan, session=session, kind=kind, new_date=new_date,
        old_date=session.scheduled_date, base_version=plan.version, reason=reason, source=source, created_by=coach)
    log_event("plan_change.proposed", change=change.pk, plan=plan.pk, session=session.pk, kind=kind, source=source,
        base_version=plan.version)
    return change


@transaction.atomic
def propose_batch(coach, plan, moves, reason="", source=ChangeSource.COACH):
    """Propose several session moves at once; ``moves`` is a list of (session, new_date).

    Unchanged dates are ignored. Returns the created changes (all sharing one batch id).
    """
    plan = TrainingPlan.objects.select_for_update().get(pk=plan.pk)
    if plan.athlete.coach_id != coach.pk:
        raise PermissionError("Session does not belong to this coach.")
    moves = [(session, day) for session, day in _current_moves(plan, list(moves)) if day and day != session.scheduled_date]
    if not moves:
        raise PlanChangeError("Egyetlen dátum sem változott.")
    if len({session.pk for session, _ in moves}) != len(moves):
        raise PlanChangeError("Egy edzés csak egyszer szerepelhet az átütemezésben.")
    if len(moves) > MAX_BATCH_SIZE:
        raise PlanChangeError(f"Egyszerre legfeljebb {MAX_BATCH_SIZE} edzés helyezhető át.")
    reason = _validate_common(plan, coach, reason, source, [session for session, _ in moves])
    batch = uuid.uuid4()
    changes = []
    for session, new_date in moves:
        _validate_item(session, ChangeKind.MOVE, new_date)
        changes.append(PlanChange.objects.create(plan=plan, session=session, kind=ChangeKind.MOVE, new_date=new_date,
            old_date=session.scheduled_date, base_version=plan.version, reason=reason, source=source,
            created_by=coach, batch=batch))
    log_event("plan_change.batch_proposed", plan=plan.pk, size=len(changes), source=source, base_version=plan.version)
    return changes


def group(change):
    """The change itself, or every change of its batch."""
    if change.batch is None:
        return [change]
    return list(change.plan.changes.filter(batch=change.batch).select_related("session").order_by("old_date", "pk"))


def preview(change, remaining=None):
    """Before/after rows for every session of the plan, with same-day conflicts flagged."""
    items = {item.session_id: item for item in group(change)}
    sessions = list(change.plan.sessions.annotate(
        logged=Count("sets", filter=Q(sets__performance__isnull=False)), total=Count("sets")))
    rows = []
    for session in sessions:
        item = items.get(session.pk)
        after = item.new_date if item and item.kind == ChangeKind.MOVE else session.scheduled_date
        skipped_after = session.status == SessionStatus.SKIPPED or bool(item and item.kind == ChangeKind.SKIP)
        note = ""
        if item and item.kind == ChangeKind.MOVE_REST:
            if remaining is not None:
                session.total = len(remaining.sets)
                session.logged = session.total - len(remaining.moving)
            note = f"{session.logged} naplózott sorozat marad, {session.total - session.logged} átkerül"
        rows.append(PreviewRow(session, session.scheduled_date, after, skipped_after, changed=bool(item),
            same_day_conflict=False, note=note))
        if item and item.kind == ChangeKind.MOVE_REST:
            continuation = TrainingSession(plan=change.plan, title=_continuation_title(session),
                scheduled_date=item.new_date)
            rows.append(PreviewRow(continuation, None, item.new_date, False, changed=True, same_day_conflict=False,
                note=f"új edzés {session.total - session.logged} sorozattal", is_new=True))
    active_dates = [row.after for row in rows if not row.skipped_after]
    rows = [PreviewRow(**{**row.__dict__, "same_day_conflict": row.changed and not row.skipped_after
        and row.after != row.before and active_dates.count(row.after) > 1}) for row in rows]
    return sorted(rows, key=lambda row: (row.after, row.session.pk or 0))


def _continuation_title(session):
    return f"{session.title} (folytatás)"[:120]


def _review(coach, change):
    if change.plan.athlete.coach_id != coach.pk:
        raise PermissionError("Change does not belong to this coach.")
    if change.status != ChangeStatus.PROPOSED:
        raise PlanChangeError("Ez a módosítás már le van zárva.")


def approve(coach, change, *, proof=None):
    """Revalidate the affected sessions and require the exact reviewed remainder."""
    try:
        error = _apply(coach, change, proof)
    except ReviewRequired:
        log_event("plan_change.review_required", change=change.pk, plan=change.plan_id)
        raise
    if error:
        raise PlanChangeError(error)
    return change


def _close(items, coach, status, **extra):
    now = timezone.now()
    for item in items:
        item.status, item.reviewed_by, item.reviewed_at = status, coach, now
        for name, value in extra.items():
            setattr(item, name, value)
        item.save()


def changed_sessions(items):
    """Sessions of these change items that another approved change touched after the proposal."""
    base = items[0].base_version
    return list(TrainingSession.objects.filter(pk__in=[item.session_id for item in items],
        changed_in_version__gt=base))


def is_outdated(change):
    return change.status == ChangeStatus.PROPOSED and bool(changed_sessions(group(change)))


@transaction.atomic
def _apply(coach, change, proof):
    # Returns an error message instead of raising, so the stale status is committed.
    plan = TrainingPlan.objects.select_for_update().get(pk=change.plan_id)
    change.refresh_from_db()
    _review(coach, change)
    if change.kind == ChangeKind.MOVE_REST:
        digest = _check_proof(coach, change, proof)
    items = group(change)
    error = None
    if changed_sessions(items):
        error = "Az érintett edzés a javaslat óta megváltozott; a javaslat elavult, készíts újat."
    else:
        try:
            for item in items:
                current = plan.sessions.filter(pk=item.session_id).first()
                if current is None or current.scheduled_date != item.old_date:
                    raise PlanChangeError("A kiinduló edzés megváltozott.")
                _check_session(current, item.kind)
        except PlanChangeError as exc:
            error = f"{exc} A javaslat elavult."
    if error:
        _close(items, coach, ChangeStatus.STALE)
        log_event("plan_change.stale", change=change.pk, plan=plan.pk, size=len(items),
            base_version=change.base_version, plan_version=plan.version)
        return error
    if change.kind == ChangeKind.MOVE_REST:
        remaining = remaining_review(coach, change)
        if digest != remaining.digest:
            raise ReviewRequired("A sorozatok megváltoztak. Ellenőrizd újra az áthelyezést.")
    plan.version += 1
    plan.save(update_fields=["version"])
    for item in items:
        session = TrainingSession.objects.get(pk=item.session_id)
        extra = {}
        session.changed_in_version = plan.version
        if item.kind == ChangeKind.MOVE:
            session.scheduled_date = item.new_date
            session.save(update_fields=["scheduled_date", "changed_in_version"])
        elif item.kind == ChangeKind.SKIP:
            session.status = SessionStatus.SKIPPED
            session.save(update_fields=["status", "changed_in_version"])
        else:
            session.save(update_fields=["changed_in_version"])
            continuation = TrainingSession.objects.create(plan=plan, title=_continuation_title(session),
                scheduled_date=item.new_date, changed_in_version=plan.version)
            moved = session.sets.filter(pk__in=remaining.moving, performance__isnull=True).update(session=continuation)
            if moved != len(remaining.moving):
                raise ReviewRequired("A sorozatok megváltoztak. Ellenőrizd újra az áthelyezést.")
            extra = {"created_session": continuation, "moved_sets": moved, "moved_set_ids": remaining.moving}
        _close([item], coach, ChangeStatus.APPROVED, result_version=plan.version, **extra)
    log_event("plan_change.approved", change=change.pk, plan=plan.pk, size=len(items), version=plan.version)
    return None


@transaction.atomic
def reject(coach, change):
    TrainingPlan.objects.select_for_update().get(pk=change.plan_id)
    change.refresh_from_db()
    _review(coach, change)
    items = group(change)
    _close(items, coach, ChangeStatus.REJECTED)
    log_event("plan_change.rejected", change=change.pk, plan=change.plan_id, size=len(items))
    return change


def import_block(coach, athlete, raw):
    """Validate outside the write transaction. Never accept partially validated records."""
    report = csv_v1.validate(raw)
    if report.errors:
        raise PlanChangeError("\n".join(report.errors))
    return _insert_block(coach, athlete, report, report.digest)


@transaction.atomic
def _insert_block(coach, athlete, report, digest):
    athlete = _owned_athlete(coach, athlete)
    block = report.rows[0].block
    existing = athlete.plans.filter(block_code=block).select_related("source_import").first()
    if existing:
        source = getattr(existing, "source_import", None)
        if source and source.normalized_digest == digest:
            log_event("training_import.replayed", source=source.pk, plan=existing.pk)
            return source, False
        raise PlanChangeError("A blokkazonosító már foglalt. A meglévő adatokat nem írtuk felül.")

    plan = TrainingPlan.objects.create(athlete=athlete, title=block, block_code=block)
    source = TrainingImport.objects.create(plan=plan, coach=coach, format_version=csv_v1.VERSION,
        raw_digest=report.raw_digest, normalized_digest=digest)
    # All rows belong to a brand-new plan. No existing session or submission can be re-used.
    days = {row.session: row.day for row in report.rows}
    sessions = TrainingSession.objects.bulk_create([
        TrainingSession(plan=plan, title=key, scheduled_date=day) for key, day in days.items()])
    by_key = {session.title: session for session in sessions}
    items = PlannedSet.objects.bulk_create([
        PlannedSet(session=by_key[row.session], exercise=row.exercise, exercise_code=row.code,
            reps=row.planned_reps, weight_kg=row.planned_kg, target_rpe=row.target_rpe, target_rir=row.target_rir,
            percent=row.percent, reference_kind=row.reference, reference_kg=row.reference_kg)
        for row in report.rows])
    provenance, logs = [], []
    for row, item in zip(report.rows, items, strict=True):
        provenance.append(ImportedSet(source=source, item=item, line=row.line, session_key=row.session, set_no=row.set_no))
        if row.actual_reps is not None:
            logs.append(SetLog(planned_set=item, reps=row.actual_reps, weight_kg=row.actual_kg,
                rpe=row.actual_rpe, notes=row.notes))
    ImportedSet.objects.bulk_create(provenance)
    SetLog.objects.bulk_create(logs)
    log_event("training_import.created", source=source.pk, plan=plan.pk, coach=coach.pk,
        sessions=len(sessions), sets=len(items), logs=len(logs))
    return source, True
