"""Memory write rules shared by the web UI and the MCP tools.

Selection rules keep the memory small and useful:
- every entry needs a known category and a short, specific statement;
- AI-initiated entries are only proposals and need a reason and coach approval;
- only a repeat of the same statement about the same exercise in an open entry is rejected;
- similar wording is kept and marked as a possible duplicate, because a change (other side, worse, better)
  often differs by one word; an AI proposal on a category and exercise that an open entry already covers
  gets the same mark, so the coach decides and new information is not lost;
- the number of pending proposals per athlete is capped.
"""
import re
from dataclasses import dataclass
from datetime import date
from difflib import SequenceMatcher

from django.db import transaction
from django.utils import timezone

from coaching.observability import log_event
from training.models import Athlete

from .models import AthleteMemory, MemoryCategory, MemoryRevision, MemorySource, MemoryStatus

MIN_CONTENT_LENGTH = 12
MAX_CONTENT_LENGTH = 300
MIN_REASON_LENGTH = 12
MAX_PENDING_PROPOSALS = 10
HINT_SIMILARITY = 0.85
OPEN_STATUSES = (MemoryStatus.PROPOSED, MemoryStatus.ACTIVE)


class MemoryRuleError(ValueError):
    """Raised when an entry does not meet the selection rules; the message is user-facing (Hungarian)."""


class DuplicateMemoryError(MemoryRuleError):
    def __init__(self, existing):
        self.existing = existing
        super().__init__(f"Már van ugyanilyen bejegyzés (#{existing.pk}): {existing.content}")


@dataclass(frozen=True)
class MemoryInput:
    category: str
    content: str
    exercise: str = ""
    reason: str = ""
    observed_on: date | None = None


def normalize(text):
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


def _statement(text):
    """Only case, spacing and closing punctuation are ignored; any other difference can carry meaning."""
    return " ".join(text.casefold().split()).rstrip(" .!")


def find_duplicate(athlete, category, content, exercise="", exclude_pk=None):
    """Return an open entry in the same category with the same statement about the same exercise."""
    target = (_statement(content), _statement(exercise))
    for existing in athlete.memories.filter(category=category, status__in=OPEN_STATUSES).exclude(pk=exclude_pk):
        if (_statement(existing.content), _statement(existing.exercise)) == target:
            return existing
    return None


def find_similar(athlete, category, content, exclude_pk=None):
    """Return the closest open entry in the same category, for a hint and never for a refusal.

    Text similarity cannot tell a repeat from a change: "left" and "right", 3/10 and 8/10, or "hurts" and
    "no longer hurts" all read almost the same.
    """
    target = normalize(content)
    closest, best = None, 0
    for existing in athlete.memories.filter(category=category, status__in=OPEN_STATUSES).exclude(pk=exclude_pk):
        other = normalize(existing.content)
        if not other:
            continue
        score = 1 if target in other or other in target else SequenceMatcher(None, target, other).ratio()
        if score > best:
            closest, best = existing, score
    return closest if best >= HINT_SIMILARITY else None


def find_same_topic(athlete, category, exercise, exclude_pk=None):
    """Return an open entry with the same category and exercise.

    A rephrased report of the same problem passes the text similarity check, but so does a genuinely
    new problem on the same exercise; the match is therefore a hint for the coach, not a refusal.
    """
    exercise = exercise.strip()
    if not exercise:
        return None
    return athlete.memories.filter(category=category, exercise__iexact=exercise,
        status__in=OPEN_STATUSES).exclude(pk=exclude_pk).order_by("pk").first()


def _possible_duplicate(athlete, data, content, status, exclude_pk=None):
    """Similar wording is worth a hint for every entry, a shared topic only for a proposal under review."""
    similar = find_similar(athlete, data.category, content, exclude_pk)
    if similar or status != MemoryStatus.PROPOSED:
        return similar
    return find_same_topic(athlete, data.category, data.exercise, exclude_pk)


def _validate(athlete, data, source, exclude_pk=None):
    if source not in MemorySource.values:
        raise MemoryRuleError("Ismeretlen forrás.")
    if data.category not in MemoryCategory.values:
        raise MemoryRuleError("Ismeretlen kategória. Válassz a megadott kategóriák közül.")
    content = " ".join(data.content.split())
    if len(content) < MIN_CONTENT_LENGTH or not normalize(content):
        raise MemoryRuleError("Túl rövid bejegyzés: írd le konkrétan, mit kell megjegyezni.")
    if len(content) > MAX_CONTENT_LENGTH:
        raise MemoryRuleError("Legfeljebb 300 karakteres, tömör bejegyzés menthető.")
    reason = " ".join(data.reason.split())
    if source != MemorySource.COACH:
        if source == MemorySource.AI_PROPOSAL and len(reason) < MIN_REASON_LENGTH:
            raise MemoryRuleError("AI-javaslathoz indoklás kell: miért lesz ez később is fontos?")
        pending = athlete.memories.filter(status=MemoryStatus.PROPOSED).exclude(pk=exclude_pk).count()
        if exclude_pk is None and pending >= MAX_PENDING_PROPOSALS:
            raise MemoryRuleError("Túl sok jóváhagyásra váró javaslat; előbb az edző nézze át őket.")
    duplicate = find_duplicate(athlete, data.category, content, data.exercise, exclude_pk)
    if duplicate:
        raise DuplicateMemoryError(duplicate)
    return content, reason[:MAX_CONTENT_LENGTH]


@transaction.atomic
def create_memory(coach, athlete, data, source):
    """Only direct coach input can activate an entry without review."""
    athlete = Athlete.objects.select_for_update().get(pk=athlete.pk)
    if athlete.coach_id != coach.pk:
        raise PermissionError("Athlete does not belong to this coach.")
    try:
        content, reason = _validate(athlete, data, source)
    except MemoryRuleError as exc:
        rule = "duplicate" if isinstance(exc, DuplicateMemoryError) else "invalid"
        log_event("memory.refused", athlete=athlete.pk, rule=rule)
        raise
    status = MemoryStatus.ACTIVE if source == MemorySource.COACH else MemoryStatus.PROPOSED
    related = _possible_duplicate(athlete, data, content, status)
    memory = AthleteMemory.objects.create(
        athlete=athlete, category=data.category, content=content, exercise=data.exercise.strip()[:120],
        reason=reason, observed_on=data.observed_on or timezone.localdate(), status=status, source=source,
        created_by=coach, possible_duplicate_of=related,
    )
    log_event("memory.created", memory=memory.pk, athlete=athlete.pk, source=source, status=status,
        category=data.category, possible_duplicate="yes" if related else "no")
    return memory


def _lock_current(coach, memory):
    expected = memory.revision
    athlete = Athlete.objects.select_for_update().get(pk=memory.athlete_id)
    memory.refresh_from_db(from_queryset=AthleteMemory.objects.select_for_update())
    if athlete.coach_id != coach.pk or memory.athlete_id != athlete.pk:
        raise PermissionError("Memory does not belong to this coach.")
    if expected != memory.revision:
        raise MemoryRuleError("A bejegyzés közben megváltozott. Nyisd meg újra.")


def _remember(coach, memory, status, **fields):
    memory.revision += 1
    MemoryRevision.objects.create(memory=memory, number=memory.revision, actor=coach,
        before_status=memory.status, after_status=status, previous_fields=fields)


@transaction.atomic
def update_memory(coach, memory, data):
    """Keep the original fields and the coach's edit in the same transaction."""
    _lock_current(coach, memory)
    if memory.status not in OPEN_STATUSES:
        raise MemoryRuleError("Csak aktív vagy jóváhagyásra váró bejegyzés szerkeszthető.")
    try:
        content, reason = _validate(memory.athlete, data, memory.source, exclude_pk=memory.pk)
    except MemoryRuleError as exc:
        rule = "duplicate" if isinstance(exc, DuplicateMemoryError) else "invalid"
        log_event("memory.edit_refused", memory=memory.pk, rule=rule)
        raise
    _remember(coach, memory, memory.status, category=memory.category, content=memory.content,
        reason=memory.reason, exercise=memory.exercise, observed_on=memory.observed_on.isoformat(),
        possible_duplicate_of=memory.possible_duplicate_of_id)
    memory.possible_duplicate_of = _possible_duplicate(memory.athlete, data, content, memory.status, memory.pk)
    memory.category, memory.content, memory.reason = data.category, content, reason
    memory.exercise = data.exercise.strip()[:120]
    memory.observed_on = data.observed_on or memory.observed_on
    memory.edited_by, memory.edited_at = coach, timezone.now()
    memory.save()
    log_event("memory.edited", memory=memory.pk, athlete=memory.athlete_id, status=memory.status)
    return memory


@transaction.atomic
def _review(coach, memory, allowed_from, new_status):
    _lock_current(coach, memory)
    if memory.status not in allowed_from:
        raise MemoryRuleError("Ez a bejegyzés ebben az állapotban nem módosítható.")
    if new_status == MemoryStatus.ACTIVE:
        duplicate = find_duplicate(memory.athlete, memory.category, memory.content, memory.exercise, memory.pk)
        if duplicate:
            raise DuplicateMemoryError(duplicate)
    _remember(coach, memory, new_status)
    memory.status = new_status
    memory.reviewed_by = coach
    memory.reviewed_at = timezone.now()
    memory.save(update_fields=["status", "reviewed_by", "reviewed_at", "revision"])
    log_event("memory.reviewed", memory=memory.pk, athlete=memory.athlete_id, status=new_status)
    return memory


def approve(coach, memory):
    return _review(coach, memory, [MemoryStatus.PROPOSED], MemoryStatus.ACTIVE)


def reject(coach, memory):
    return _review(coach, memory, [MemoryStatus.PROPOSED], MemoryStatus.REJECTED)


def resolve(coach, memory):
    """Mark an active entry as no longer current; it stays visible as history."""
    return _review(coach, memory, [MemoryStatus.ACTIVE], MemoryStatus.RESOLVED)


def reactivate(coach, memory):
    return _review(coach, memory, [MemoryStatus.RESOLVED], MemoryStatus.ACTIVE)
