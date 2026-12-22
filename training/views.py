import csv
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.db.models import Count, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from coaching.observability import log_event
from memory.models import AthleteMemory, MemoryStatus

from . import plan_changes
from .forms import (
    AthleteForm,
    PlanChangeForm,
    PlanForm,
    PlannedSetForm,
    RescheduleForm,
    SessionForm,
    SetCorrectionForm,
    SetLogForm,
    TransferPreviewForm,
)
from .models import (
    Athlete,
    ChangeKind,
    ChangeStatus,
    PlanChange,
    PlannedSet,
    SessionStatus,
    SetLog,
    TrainingPlan,
    TrainingSession,
)
from .transfers import MAX_BYTES, download_sheet, read_csv, safe_cell


@login_required
def export_csv(request, pk):
    athlete = get_object_or_404(Athlete, pk=pk, coach=request.user)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="athlete-{athlete.pk}-journal.csv"'
    response["Cache-Control"] = "no-store"
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["plan", "session", "scheduled_date", "exercise", "planned_reps", "planned_weight_kg",
        "actual_reps", "actual_weight_kg", "rpe", "recorded_at"])
    items = PlannedSet.objects.filter(session__plan__athlete=athlete).select_related("session__plan", "performance").order_by("session__scheduled_date", "session_id", "pk")
    for item in items.prefetch_related("performance__corrections").iterator(chunk_size=250):
        log = item.performance.effective if hasattr(item, "performance") else None
        writer.writerow([safe_cell(value) for value in [item.session.plan.title, item.session.title,
            item.session.scheduled_date.isoformat(), item.exercise, item.reps, item.weight_kg,
            log.reps if log else None, log.weight_kg if log else None, log.rpe if log else None,
            log.recorded_at.isoformat() if log else None]])
    return response


@login_required
def transfer_preview(request, pk):
    athlete = get_object_or_404(Athlete, pk=pk, coach=request.user)
    is_post = request.method == "POST"
    # Passing request.FILES on GET would bind the form and show errors before any submission.
    form = TransferPreviewForm(request.POST if is_post else None, request.FILES if is_post else None)
    preview = None
    if is_post and form.is_valid():
        try:
            file = form.cleaned_data.get("csv_file")
            preview = read_csv(file.read(MAX_BYTES + 1)) if file else download_sheet(form.cleaned_data["sheet_url"])
        except ValueError as exc:
            form.add_error(None, str(exc))
    response = render(request, "training/transfer.html", {"athlete": athlete, "form": form, "preview": preview})
    response["Cache-Control"] = "no-store"
    return response


def conflict(request, message, session_id=None):
    back_url = reverse("session", args=[session_id]) if session_id else None
    return render(request, "training/conflict.html", {"message": message, "back_url": back_url}, status=409)


@login_required
def dashboard(request):
    athletes = list(_with_counts(Athlete.objects.filter(coach=request.user)).order_by("name", "pk"))
    for athlete in athletes:
        # A batch reschedule is one decision for the coach, so it counts once.
        athlete.pending_change_count = athlete.pending_single_count + athlete.pending_batch_count
    attention_total = sum(a.pending_change_count + a.proposed_memory_count for a in athletes)
    return render(request, "training/dashboard.html", {"athletes": athletes, "attention_total": attention_total})


def _related_count(rows, parent):
    """Count one independent relation without joining it to other one-to-many paths."""
    grouped = rows.filter(**{parent: OuterRef("pk")}).order_by().values(parent).annotate(n=Count("pk"))
    return Coalesce(Subquery(grouped.values("n")), 0)


def _with_counts(athletes):
    pending = Q(plans__changes__status=ChangeStatus.PROPOSED)
    return athletes.annotate(
        plan_count=Count("plans", distinct=True),
        active_memory_count=_related_count(AthleteMemory.objects.filter(status=MemoryStatus.ACTIVE), "athlete_id"),
        proposed_memory_count=_related_count(AthleteMemory.objects.filter(status=MemoryStatus.PROPOSED), "athlete_id"),
        pending_single_count=Count("plans__changes", filter=pending & Q(plans__changes__batch__isnull=True)),
        pending_batch_count=Count("plans__changes__batch", filter=pending, distinct=True),
    )


def save_form(request, form_class, title, relation, destination, back=None):
    form = form_class(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        instance = form.save(commit=False)
        for name, value in relation.items():
            setattr(instance, name, value)
        instance.save()
        return redirect(destination, pk=instance.pk)
    context = {"form": form, "title": title}
    if back:
        context["back_url"], context["back_label"] = back
    return render(request, "training/form.html", context)


@login_required
def athlete_create(request):
    return save_form(request, AthleteForm, "Új sportoló", {"coach": request.user}, "athlete")


@login_required
def athlete_detail(request, pk):
    athlete = get_object_or_404(_with_counts(Athlete.objects.all()), pk=pk, coach=request.user)
    pending = Q(changes__status=ChangeStatus.PROPOSED)
    plans = list(athlete.plans.annotate(session_count=_related_count(TrainingSession.objects.all(), "plan_id"),
        pending_singles=Count("changes", filter=pending & Q(changes__batch__isnull=True)),
        pending_batches=Count("changes__batch", filter=pending, distinct=True)).order_by("-created_at", "-pk"))
    for plan in plans:
        plan.pending_count = plan.pending_singles + plan.pending_batches
    return render(request, "training/athlete.html", {"athlete": athlete, "plans": plans})


@login_required
def plan_create(request, pk):
    athlete = get_object_or_404(Athlete, pk=pk, coach=request.user)
    form = PlanForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            plan = plan_changes.create_plan(request.user, athlete, **form.cleaned_data)
        except plan_changes.PlanChangeError as exc:
            form.add_error("block_code", str(exc))
        else:
            return redirect("plan", pk=plan.pk)
    return render(request, "training/form.html", {"form": form, "title": f"Új terv · {athlete.name}",
        "back_url": reverse("athlete", args=[athlete.pk]), "back_label": athlete.name})


@login_required
def plan_detail(request, pk):
    plan = get_object_or_404(TrainingPlan.objects.select_related("athlete"), pk=pk, athlete__coach=request.user)
    changes = list(plan.changes.select_related("session"))
    pending, seen_batches = [], set()
    for change in changes:
        # A batch is listed once, by its first item; the detail page shows every move.
        if change.status == ChangeStatus.PROPOSED and (change.batch is None or change.batch not in seen_batches):
            seen_batches.add(change.batch)
            pending.append(change)
    # Explicit order_by: Django ignores Meta.ordering in GROUP BY (annotated) queries.
    sessions = plan.sessions.annotate(total=Count("sets", distinct=True),
        logged=Count("sets", filter=Q(sets__performance__isnull=False), distinct=True)).order_by("scheduled_date", "pk")
    return render(request, "training/plan.html", {"plan": plan, "pending": pending, "sessions": sessions,
        "history": [c for c in changes if c.status != ChangeStatus.PROPOSED]})


def _movable_sessions(plan):
    """Upcoming planned sessions without any logged set, in date order."""
    return list(plan.sessions.filter(status=SessionStatus.PLANNED, scheduled_date__gte=timezone.localdate())
        .exclude(sets__performance__isnull=False).distinct().order_by("scheduled_date", "pk"))


@login_required
def plan_reschedule(request, pk):
    plan = get_object_or_404(TrainingPlan.objects.select_related("athlete"), pk=pk, athlete__coach=request.user)
    form = RescheduleForm(request.POST if request.method == "POST" else None, sessions=_movable_sessions(plan))
    if request.method == "POST" and form.is_valid():
        try:
            changes = plan_changes.propose_batch(request.user, plan, form.moves(), form.cleaned_data["reason"])
        except plan_changes.PlanChangeError as exc:
            form.add_error(None, str(exc))
        else:
            return redirect("plan-change", pk=changes[0].pk)
    return render(request, "training/form.html", {"form": form, "title": f"Átütemezés · {plan.title}",
        "intro": "Írd át a jövőbeli, még nem naplózott edzések dátumát. A változások egy javaslatként, "
            "előtte/utána nézettel kerülnek jóváhagyásra.",
        "submit_label": "Előtte / utána megtekintése", "back_url": reverse("plan", args=[plan.pk]),
        "back_label": plan.title})


@login_required
def session_create(request, pk):
    plan = get_object_or_404(TrainingPlan, pk=pk, athlete__coach=request.user)
    return save_form(request, SessionForm, f"Új edzés · {plan.title}", {"plan": plan}, "session",
        back=(reverse("plan", args=[plan.pk]), plan.title))


@login_required
def session_detail(request, pk):
    session = get_object_or_404(TrainingSession.objects.select_related("plan__athlete"), pk=pk, plan__athlete__coach=request.user)
    sets = list(session.sets.select_related("performance", "source_row").prefetch_related("performance__corrections"))
    completed = sum(hasattr(item, "performance") for item in sets)
    planned = session.status == SessionStatus.PLANNED
    return render(request, "training/session.html", {"session": session, "sets": sets, "completed": completed,
        "can_change": planned and not completed, "can_move_rest": planned and 0 < completed < len(sets),
        "pending_change": session.changes.filter(status=ChangeStatus.PROPOSED).first()})


@login_required
def set_create(request, pk):
    session = get_object_or_404(TrainingSession, pk=pk, plan__athlete__coach=request.user)
    if session.status == SessionStatus.SKIPPED:
        return conflict(request, "Ez az edzés ki van hagyva, ezért nem bővíthető új sorozattal.", session.pk)
    form = PlannedSetForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        try:
            plan_changes.add_set(request.user, session, item)
        except plan_changes.PlanChangeError as exc:
            return conflict(request, str(exc), session.pk)
        return redirect("session", pk=session.pk)
    return render(request, "training/form.html", {"form": form, "title": f"Előírt sorozat · {session.title}",
        "back_url": reverse("session", args=[session.pk]), "back_label": session.title})


@login_required
def correct_set(request, pk):
    item = get_object_or_404(PlannedSet.objects.select_related("session", "performance"), pk=pk,
        session__plan__athlete__coach=request.user, performance__isnull=False)
    current = item.performance.effective
    form = SetCorrectionForm(request.POST if request.method == "POST" else None,
        initial={"expected_revision": current.revision, "reps": current.reps, "weight_kg": current.weight_kg,
            "rpe": current.rpe, "notes": current.notes})
    if request.method == "POST" and form.is_valid():
        try:
            plan_changes.correct_set(request.user, item, **form.cleaned_data)
        except plan_changes.PlanChangeError as exc:
            return conflict(request, str(exc), item.session_id)
        messages.success(request, "Javítás mentve. Az eredeti teljesítés az előzményekben maradt.")
        return redirect("session", pk=item.session_id)
    return render(request, "training/form.html", {"form": form, "title": f"Teljesítés javítása · {item.exercise}",
        "intro": f"{item.session.title} · Előírás {item.weight_kg} kg × {item.reps}. Az előírás nem változik.",
        "back_url": reverse("session", args=[item.session_id]), "back_label": "Vissza az edzéshez"})


@login_required
def log_set(request, pk):
    item = get_object_or_404(PlannedSet.objects.select_related("session"), pk=pk, session__plan__athlete__coach=request.user)
    if item.session.status == SessionStatus.SKIPPED:
        log_event("set_log.refused", set=item.pk, reason="session_skipped")
        return conflict(request, "Ez az edzés ki van hagyva, ezért nem naplózható.", item.session_id)
    form = SetLogForm(request.POST if request.method == "POST" else None,
        initial={"submission_id": uuid.uuid4(), "reps": item.reps, "weight_kg": item.weight_kg})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            plan_changes.record_set(request.user, item, data, request.POST.get("expected_session", item.session_id))
        except plan_changes.PlanChangeError as exc:
            log_event("set_log.refused", set=item.pk)
            return conflict(request, str(exc), item.session_id)
        except IntegrityError:
            existing = SetLog.objects.filter(planned_set=item).first()
            if not existing or any(getattr(existing, key) != data[key] for key in ["submission_id", "reps", "weight_kg", "rpe", "notes"]):
                log_event("set_log.conflict", set=item.pk)
                return conflict(request, "Ez a sorozat vagy beküldés már mentve van. A korábbi adatot nem írtuk felül.",
                    item.session_id)
            log_event("set_log.duplicate_resubmission", set=item.pk)
        else:
            log_event("set_log.saved", set=item.pk)
        messages.success(request, "A sorozat mentve. Az előírt terv változatlan.")
        return redirect("session", pk=item.session_id)
    return render(request, "training/form.html", {"form": form, "title": f"Teljesítés · {item.exercise}",
        "expected_session": request.POST.get("expected_session", item.session_id),
        "back_url": reverse("session", args=[item.session_id]), "back_label": "Vissza az edzéshez"})


@login_required
def session_change(request, pk, kind):
    if kind not in ChangeKind.values:
        raise Http404
    session = get_object_or_404(TrainingSession.objects.select_related("plan__athlete"), pk=pk,
        plan__athlete__coach=request.user)
    form = PlanChangeForm(request.POST if request.method == "POST" else None, kind=kind)
    if request.method == "POST" and form.is_valid():
        try:
            change = plan_changes.propose(request.user, session, kind, form.cleaned_data.get("new_date"),
                form.cleaned_data["reason"])
        except plan_changes.PlanChangeError as exc:
            form.add_error(None, str(exc))
        else:
            return redirect("plan-change", pk=change.pk)
    title = f"{ChangeKind(kind).label} · {session.title} ({session.scheduled_date:%Y. %m. %d.})"
    return render(request, "training/form.html", {"form": form, "title": title, "submit_label": "Előtte / utána megtekintése",
        "back_url": reverse("session", args=[session.pk]), "back_label": session.title})


@login_required
def change_detail(request, pk):
    change = get_object_or_404(PlanChange.objects.select_related("plan__athlete", "session"), pk=pk,
        plan__athlete__coach=request.user)
    items = plan_changes.group(change)
    context = {"change": change, "items": items}
    if change.status != ChangeStatus.PROPOSED:
        return render(request, "training/change_history.html", context)
    remaining = None
    if change.kind == ChangeKind.MOVE_REST:
        remaining = plan_changes.remaining_review(request.user, change)
        context.update(proof=remaining.proof, reviewed_sets=remaining.sets)
    context.update(rows=plan_changes.preview(change, remaining), outdated=plan_changes.is_outdated(change))
    return render(request, "training/plan_change.html", context)


@login_required
@require_POST
def change_review(request, pk, action):
    handlers = {"approve": (plan_changes.approve, "Módosítás jóváhagyva; új tervverzió jött létre."),
        "reject": (plan_changes.reject, "Módosítás elutasítva; a terv változatlan.")}
    if action not in handlers:
        raise Http404
    change = get_object_or_404(PlanChange.objects.select_related("plan__athlete"), pk=pk,
        plan__athlete__coach=request.user)
    handler, success = handlers[action]
    try:
        handler(request.user, change, **({"proof": request.POST.get("proof")} if action == "approve" else {}))
    except plan_changes.ReviewRequired as exc:
        messages.warning(request, str(exc))
        return redirect("plan-change", pk=change.pk)
    except plan_changes.PlanChangeError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, success)
    return redirect("plan", pk=change.plan_id)
