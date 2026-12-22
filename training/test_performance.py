import csv
import uuid
from datetime import date
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from memory.mcp_tools import get_athlete_context

from . import plan_changes
from .forms import PlannedSetForm
from .models import Athlete, PlannedSet, SetLog, TrainingPlan, TrainingSession


class PerformanceTests(TestCase):
    def setUp(self):
        self.coach = get_user_model().objects.create_user(username="synthetic")
        self.other = get_user_model().objects.create_user(username="other")
        self.athlete = Athlete.objects.create(coach=self.coach, name="Synthetic")
        self.plan = TrainingPlan.objects.create(athlete=self.athlete, title="Block A")
        self.session = TrainingSession.objects.create(plan=self.plan, title="Day A", scheduled_date=date(2025, 1, 1))
        self.client.force_login(self.coach)
        self.add = reverse("set-create", args=[self.session.pk])
        self.base = {"exercise": "Szünetes fekvenyomás", "reps": 5, "weight_kg": "80"}
        self.percent = {"percent": "72.50", "reference_kind": "tm", "reference_kg": "130.20"}

    def test_block_unique_only_for_named_blocks_of_same_athlete(self):
        url = reverse("plan-create", args=[self.athlete.pk])
        self.assertEqual(self.client.post(url, {"title": "B", "block_code": "Q2"}).status_code, 302)
        self.assertContains(self.client.post(url, {"title": "C", "block_code": " Q2 "}), "már szerepel")
        another = Athlete.objects.create(coach=self.coach, name="Synthetic B")
        plan_changes.create_plan(self.coach, another, title="B", block_code="Q2")
        with self.assertRaises(PermissionError):
            plan_changes.create_plan(self.other, self.athlete, title="C")
        self.assertEqual(self.athlete.plans.count(), 2)

    def test_percentage_half_up_effort_and_free_text(self):
        response = self.client.post(self.add, {**self.base, **self.percent, "weight_kg": "", "target_rpe": "8.5",
            "target_rir": "0"}, follow=True)
        self.assertContains(response, "RIR 0")
        item = self.session.sets.get()
        self.assertEqual((item.exercise_code, item.weight_kg, item.target_rpe, item.target_rir),
            ("paused_bench_press", Decimal("94.40"), Decimal("8.5"), 0))
        self.client.post(self.add, {**self.base, "exercise": "Custom press"})
        self.assertEqual(self.session.sets.last().exercise_code, "")

    def test_incomplete_or_inconsistent_prescription_rejected(self):
        for fields in ({"target_rpe": 0}, {"target_rir": -1}, {"target_rir": 11},
                {"weight_kg": ""}, {"reference_kg": 100}, {"reference_kind": "tm"},
                self.percent, {**self.percent, "percent": 0}, {**self.percent, "reference_kind": "other"},
                {**self.percent, "percent": 999, "reference_kg": 9999, "weight_kg": ""}):
            with self.subTest(fields=fields):
                self.assertFalse(PlannedSetForm({**self.base, **fields}).is_valid())
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.add_set(self.coach, self.session, PlannedSet(**self.base, **self.percent))
        for fields in ({"reference_kind": "tm"}, {"target_rpe": 11}, {"target_rir": -1}, {"exercise_code": "foo"}):
            with self.subTest(fields=fields), self.assertRaises(IntegrityError), transaction.atomic():
                PlannedSet.objects.create(session=self.session, **self.base, **fields)
        self.assertFalse(self.session.sets.exists())

    def _log(self):
        self.client.post(self.add, self.base)
        self.item = self.session.sets.get()
        self.log_url = reverse("log-set", args=[self.item.pk])
        self.url = reverse("correct-set", args=[self.item.pk])
        self.initial = {"submission_id": str(uuid.uuid4()), "weight_kg": "80", "reps": 3, "rpe": 9,
            "notes": "Initial private note"}
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.log_url, self.initial).status_code, 302)
        self.correction = {"expected_revision": 0, "weight_kg": "82.5", "reps": 4, "rpe": None,
            "notes": "Revised private note", "reason": "Synthetic typo"}

    def test_correction_snapshots_and_consistent_readers(self):
        self._log()
        self.assertContains(self.client.get(self.url), "Initial private note")
        payload = {**self.correction, "rpe": ""}
        with self.assertLogs("coaching.events") as events:
            page = self.client.post(self.url, payload, follow=True)
        self.assertNotIn("private note", str(events.output))
        self.assertNotIn("Synthetic typo", str(events.output))
        for text in ("Teljesítési előzmények", "Initial private note", "Revised private note", "Synthetic typo"):
            self.assertContains(page, text)
        self.assertEqual(self.client.post(self.url, payload).status_code, 409)
        self.assertEqual(self.client.post(self.log_url, self.initial).status_code, 302)
        self.assertEqual(self.client.post(self.log_url, {**self.initial, "notes": "changed"}).status_code, 409)
        log = SetLog.objects.get()
        self.assertEqual((log.reps, log.weight_kg, log.rpe, log.planned_set.reps), (3, 80, 9, 5))
        self.assertEqual((log.effective.reps, log.effective.rpe, log.effective.coach), (4, None, self.coach))
        csv_data = self.client.get(reverse("export-csv", args=[self.athlete.pk])).content.decode("utf-8-sig")
        row = next(csv.DictReader(StringIO(csv_data)))
        self.assertEqual((row["actual_reps"], row["actual_weight_kg"], row["rpe"]), ("4", "82.50", ""))
        self.assertEqual(row["recorded_at"], log.effective.recorded_at.isoformat())
        context = get_athlete_context(self.coach, self.athlete.pk)
        work = context["recent_sessions"][0]["sets"][0]
        self.assertEqual((work["actual"], work["revision"], work["rpe"]), ("82.50 kg x 4", 1, None))
        self.assertNotIn("private note", csv_data + str(context))
        self.assertNotIn("Synthetic typo", csv_data + str(context))
        plan_changes.correct_set(self.coach, self.item, **{**self.correction, "expected_revision": 1, "reps": 0})
        self.assertEqual([r.reps for r in log.corrections.all()], [0, 4])
        self.assertEqual(log.effective.reps, 0)

    def test_ownership_noop_and_invalid_changes(self):
        self._log()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(self.url, {}).status_code, 404)
        with self.assertRaises(PermissionError):
            plan_changes.correct_set(self.other, self.item, **self.correction)
        for override in ({"reason": "  "}, {"reps": 101}, {"weight_kg": "-1"}, {"rpe": "0"}, {"notes": "x"*501},
                {"reps": 3, "weight_kg": "80", "rpe": 9, "notes": "Initial private note"}):
            with self.subTest(override=override), self.assertRaises(plan_changes.PlanChangeError):
                plan_changes.correct_set(self.coach, self.item, **{**self.correction, **override})
        self.assertFalse(self.item.performance.corrections.exists())

    def test_missing_original_and_stale_or_invalid_correction_forms(self):
        self._log()
        payload = {**self.correction, "rpe": ""}
        self.assertEqual(self.client.post(self.url, payload).status_code, 302)
        page = self.client.get(self.url)
        self.assertContains(page, 'name="expected_revision" value="1"')
        self.assertContains(page, "Revised private note")
        self.assertContains(self.client.post(self.url, {**payload, "reason": ""}), "kötelező")
        empty = PlannedSet.objects.create(session=self.session, **self.base)
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.correct_set(self.coach, empty, **self.correction)
