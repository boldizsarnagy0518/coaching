import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .prescriptions import Exercise, Reference, percentage_load


class Athlete(models.Model):
    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    name = models.CharField("Sportoló neve", max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name


class TrainingPlan(models.Model):
    athlete = models.ForeignKey(Athlete, related_name="plans", on_delete=models.PROTECT)
    title = models.CharField("Terv neve", max_length=120)
    block_code = models.CharField("Blokkazonosító (opcionális)", max_length=48, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Incremented by every approved PlanChange; proposals record the version they were based on.
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(fields=["athlete", "block_code"], condition=~models.Q(block_code=""),
                name="athlete_named_block"),
        ]

    def __str__(self):
        return f"{self.title} (v{self.version})"


class SessionStatus(models.TextChoices):
    PLANNED = "planned", "Tervezett"
    SKIPPED = "skipped", "Kihagyva"


class TrainingSession(models.Model):
    plan = models.ForeignKey(TrainingPlan, related_name="sessions", on_delete=models.PROTECT)
    title = models.CharField("Edzés neve", max_length=120)
    scheduled_date = models.DateField("Tervezett dátum")
    status = models.CharField(max_length=10, choices=SessionStatus.choices, default=SessionStatus.PLANNED)
    # Plan version in which an approved change last touched this session; a proposal for this session
    # based on an older plan version is stale.
    changed_in_version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["scheduled_date", "pk"]

    def __str__(self):
        return f"{self.title} · {self.scheduled_date.isoformat()}"


class ChangeKind(models.TextChoices):
    MOVE = "move", "Áthelyezés"
    SKIP = "skip", "Kihagyás"
    MOVE_REST = "move_rest", "Hátralévő sorozatok áthelyezése"


class ChangeStatus(models.TextChoices):
    PROPOSED = "proposed", "Jóváhagyásra vár"
    APPROVED = "approved", "Jóváhagyva"
    REJECTED = "rejected", "Elutasítva"
    STALE = "stale", "Elavult – a terv közben megváltozott"


class ChangeSource(models.TextChoices):
    COACH = "coach", "Edző"
    AI = "ai", "AI-javaslat"


class PlanChange(models.Model):
    """A proposed change to one session; approved changes form the plan's version history.

    The before/after values are stored on the record, so history stays readable even after
    later changes, and logged performance is never touched.
    """
    plan = models.ForeignKey(TrainingPlan, related_name="changes", on_delete=models.PROTECT)
    session = models.ForeignKey(TrainingSession, related_name="changes", on_delete=models.PROTECT)
    kind = models.CharField(max_length=10, choices=ChangeKind.choices)
    # Changes proposed together (e.g. a new weekly schedule) share a batch id and are approved as one version.
    batch = models.UUIDField(null=True, blank=True, db_index=True)
    status = models.CharField(max_length=10, choices=ChangeStatus.choices, default=ChangeStatus.PROPOSED)
    source = models.CharField(max_length=10, choices=ChangeSource.choices, default=ChangeSource.COACH)
    base_version = models.PositiveIntegerField()
    old_date = models.DateField()
    new_date = models.DateField(null=True, blank=True)
    reason = models.CharField("Indoklás", max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, related_name="+", null=True, blank=True,
        on_delete=models.PROTECT)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    # Plan version created by this change when approved.
    result_version = models.PositiveIntegerField(null=True, blank=True)
    # For move_rest: the continuation session created on approval and the number of sets moved there.
    created_session = models.ForeignKey(TrainingSession, related_name="+", null=True, blank=True,
        on_delete=models.PROTECT)
    moved_sets = models.PositiveSmallIntegerField(null=True, blank=True)
    moved_set_ids = models.JSONField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(kind__in=["move", "move_rest"], new_date__isnull=False)
                    | models.Q(kind="skip", new_date__isnull=True)),
                name="plan_change_new_date_matches_kind_v2"),
        ]

    def __str__(self):
        return f"#{self.pk} {self.kind} session={self.session_id} ({self.status})"


class PlannedSet(models.Model):
    session = models.ForeignKey(TrainingSession, related_name="sets", on_delete=models.PROTECT)
    exercise = models.CharField("Gyakorlat és változat", max_length=120)
    exercise_code = models.CharField(max_length=32, choices=Exercise.choices, blank=True, editable=False)
    target_rpe = models.DecimalField("Cél-RPE", max_digits=3, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(10)])
    target_rir = models.DecimalField("Tartalék ismétlés (RIR)", max_digits=3, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(10)])
    percent = models.DecimalField("Terhelés (%)", max_digits=5, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01"))])
    reference_kind = models.CharField("Viszonyítási alap", max_length=3, choices=Reference.choices, blank=True)
    reference_kg = models.DecimalField("Referenciaérték (kg)", max_digits=6, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01"))])
    reps = models.PositiveSmallIntegerField("Célismétlés", validators=[MinValueValidator(1), MaxValueValidator(100)])
    weight_kg = models.DecimalField("Előírt súly (kg)", max_digits=6, decimal_places=2, validators=[MinValueValidator(0)])

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(condition=models.Q(reps__gte=1, reps__lte=100), name="planned_reps_range"),
            models.CheckConstraint(condition=models.Q(weight_kg__gte=0), name="planned_weight_nonnegative"),
            models.CheckConstraint(condition=models.Q(target_rpe__range=(1, 10)), name="target_rpe_range"),
            models.CheckConstraint(condition=models.Q(target_rir__range=(0, 10)), name="target_rir_range"),
            models.CheckConstraint(condition=models.Q(exercise_code__in=["", *Exercise.values]), name="exercise_known_or_free"),
            models.CheckConstraint(condition=(
                models.Q(percent__isnull=True, reference_kind="", reference_kg__isnull=True)
                | models.Q(percent__isnull=False, percent__gt=0, reference_kind__in=Reference.values,
                    reference_kg__isnull=False, reference_kg__gt=0)), name="complete_load_reference"),
        ]

    def __str__(self):
        return f"{self.exercise} {self.weight_kg} kg x {self.reps}"

    def clean(self):
        super().clean()
        if self.percent is None and not self.reference_kind and self.reference_kg is None:
            return
        if self.percent is None or not self.reference_kind or self.reference_kg is None:
            raise ValidationError("Százalékos előíráshoz add meg a százalékot, az alapot és annak súlyát is.")
        # Skip arithmetic when field validation has already failed.
        for value in (self.percent, self.reference_kg):
            if not isinstance(value, Decimal) or not value.is_finite() or not 0 < value <= Decimal("9999.99"):
                return
        if self.weight_kg != percentage_load(self.percent, self.reference_kg):
            raise ValidationError("Az előírt súly nem egyezik meg a százalékos terheléssel.")


class Performance(models.Model):
    """The same complete actual values are validated on first entry and correction."""
    reps = models.PositiveSmallIntegerField("Elvégzett ismétlés", validators=[MaxValueValidator(100)])
    weight_kg = models.DecimalField("Tényleges súly (kg)", max_digits=6, decimal_places=2, validators=[MinValueValidator(0)])
    rpe = models.DecimalField("Sorozat-RPE (opcionális)", max_digits=3, decimal_places=1, null=True, blank=True,
        validators=[MinValueValidator(Decimal("1")), MaxValueValidator(Decimal("10"))])
    notes = models.CharField("Megfigyelés (opcionális)", max_length=500, blank=True)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class SetLog(Performance):
    """One original submission per prescribed set. Corrections never change it."""
    planned_set = models.OneToOneField(PlannedSet, related_name="performance", on_delete=models.PROTECT)
    submission_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    revision = 0

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(reps__gte=0, reps__lte=100), name="actual_reps_range"),
            models.CheckConstraint(condition=models.Q(weight_kg__gte=0), name="actual_weight_nonnegative"),
            models.CheckConstraint(condition=models.Q(rpe__isnull=True) | models.Q(rpe__gte=1, rpe__lte=10), name="actual_rpe_range"),
        ]

    def __str__(self):
        return f"{self.weight_kg} kg x {self.reps} (set {self.planned_set_id})"

    @property
    def effective(self):
        return next(iter(self.corrections.all()), self)


class SetCorrection(Performance):
    original = models.ForeignKey(SetLog, related_name="corrections", on_delete=models.PROTECT)
    revision = models.PositiveIntegerField()
    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField("Javítás indoka", max_length=300)

    class Meta:
        ordering = ["-revision"]
        constraints = [
            models.UniqueConstraint(fields=["original", "revision"], name="unique_set_revision"),
            models.CheckConstraint(condition=models.Q(revision__gt=0) & ~models.Q(reason=""), name="correction_metadata"),
            models.CheckConstraint(condition=models.Q(reps__range=(0, 100)), name="corrected_reps_range"),
            models.CheckConstraint(condition=models.Q(weight_kg__gte=0), name="corrected_weight_nonnegative"),
            models.CheckConstraint(condition=models.Q(rpe__range=(1, 10)), name="corrected_rpe_range"),
        ]

    def __str__(self):
        return f"#{self.original_id} v{self.revision}"


class TrainingImport(models.Model):
    """First accepted source for one named plan. The file stays with its owner."""
    plan = models.OneToOneField(TrainingPlan, related_name="source_import", on_delete=models.PROTECT)
    coach = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    format_version = models.CharField(max_length=32)
    raw_digest = models.CharField(max_length=64)
    normalized_digest = models.CharField(max_length=64)
    imported_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.format_version} #{self.pk}"


class ImportedSet(models.Model):
    source = models.ForeignKey(TrainingImport, related_name="rows", on_delete=models.PROTECT)
    item = models.OneToOneField(PlannedSet, related_name="source_row", on_delete=models.PROTECT)
    line = models.PositiveIntegerField()
    session_key = models.CharField(max_length=48)
    set_no = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["source", "line"], name="unique_source_line"),
            models.UniqueConstraint(fields=["source", "session_key", "set_no"], name="unique_source_set"),
        ]

    def __str__(self):
        return f"#{self.source_id} / {self.line}"
