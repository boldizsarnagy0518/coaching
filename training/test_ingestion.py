from datetime import date
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from . import plan_changes
from .ingestion import csv_v1
from .models import Athlete, ImportedSet, PlannedSet, SetLog, TrainingImport, TrainingPlan

FIXTURE = Path(csv_v1.__file__).with_name("synthetic.csv")
RAW = FIXTURE.read_bytes()
LINES = RAW.decode().splitlines()


def sample(**changes):
    cells = dict(zip(csv_v1.HEADER, LINES[1].split(","), strict=True))
    cells.update(changes)
    return (LINES[0] + "\n" + ",".join(cells.values())).encode()


class ValidationTests(SimpleTestCase):
    def test_command_dry_run_uses_no_database(self):
        out = StringIO()
        call_command("import_block", str(FIXTURE), stdout=out)
        self.assertIn("mode=validate sessions=3 sets=8 logged=5 missing=3", out.getvalue())
        with self.assertRaises(CommandError):
            call_command("import_block", str(FIXTURE), "--apply")
        with self.assertRaises(CommandError):
            call_command("import_block", str(FIXTURE.with_suffix(".missing")))
        with self.assertRaises(CommandError):
            call_command("import_block", __file__)

    def test_mapped_values_missing_zero_and_stable_digest(self):
        report = csv_v1.validate(RAW)
        self.assertFalse(report.errors)
        self.assertEqual(len(report.rows), 8)
        row = report.rows[1]
        self.assertEqual((row.line, row.code, row.reference, row.planned_kg, row.target_rpe),
            (3, "squat", "1rm", Decimal("135.00"), Decimal("7.5")))
        self.assertEqual(report.rows[4].actual_reps, 0)
        self.assertEqual(report.rows[4].target_rir, 0)
        self.assertIsNone(report.rows[5].actual_reps)
        self.assertEqual(report.rows[2].code, "paused_bench_press")
        revised = "\ufeff" + "\r\n".join([LINES[0], *reversed(LINES[1:])])
        replay = csv_v1.validate(revised.replace("Squat", " Back  Squat ").replace("140", "140.00").encode())
        self.assertNotEqual(report.raw_digest, replay.raw_digest)
        self.assertEqual(report.digest, replay.digest)
        self.assertNotEqual(report.digest, csv_v1.validate(RAW.replace(b"Stable depth", b"Different")).digest)

    def test_invalid_files_and_bounds(self):
        for data in (b"", b"\xff", b"missing", LINES[0].encode(), b"x" * (csv_v1.MAX_BYTES + 1),
                (LINES[0] + '\n"unclosed').encode(), sample(notes='"line\nbreak"'), RAW.replace(b"SYN", b"\x00"),
                RAW.replace(b"session,", b"block,"), (LINES[0] + "\nx,y").encode()):
            with self.subTest(length=len(data)):
                report = csv_v1.validate(data)
                self.assertTrue(report.errors)
                with self.assertRaises(ValueError):
                    _ = report.digest
        with patch.object(csv_v1, "MAX_ROWS", 2):
            self.assertTrue(csv_v1.validate(RAW).errors)

    def test_row_validation(self):
        cases = [{"planned_kg": val} for val in ("", "NaN", "2e2", "-1", "1.555", "10000", "=1+1")]
        cases += [{"block": " "}, {"session": "=cmd"}, {"exercise": "unknown"}, {"planned_reps": "0"},
            {"date": "20260901"}, {"date": "2026-02-29"}, {"set_no": "1.0"}, {"target_rpe": "11"},
            {"target_rir": "-1"}, {"actual_reps": ""}, {"actual_kg": ""}, {"actual_rpe": "0"},
            {"actual_reps": "", "actual_kg": ""}, {"notes": "x"*501}, {"percent": "85"},
            {"percent": "70", "reference": "tm", "reference_kg": "180"}]
        for changes in cases:
            with self.subTest(changes=changes):
                errors = csv_v1.validate(sample(**changes)).errors
                self.assertEqual(len(errors), 1)
                self.assertIn("2. sor", errors[0])

    def test_duplicate_mixed_block_and_conflicting_days_reported_together(self):
        data = [LINES[0], LINES[1], LINES[1], LINES[2].replace("09-07", "09-08"),
            LINES[2].replace("SYN-01", "SYN-02"), LINES[2].replace("Guggolás", "private text")]
        report = csv_v1.validate("\n".join(data).encode())
        self.assertEqual([e.split(".")[0] for e in report.errors], ["3", "4", "5", "6"])
        self.assertIn("2. sor", report.errors[0])
        self.assertNotIn("private text", str(report.errors))


class ImportTests(TestCase):
    def setUp(self):
        self.coach = get_user_model().objects.create_user(username="synthetic")
        self.other = get_user_model().objects.create_user(username="other")
        self.athlete = Athlete.objects.create(coach=self.coach, name="Synthetic")
        self.args = [str(FIXTURE), "--apply", "--coach-id", str(self.coach.pk), "--athlete-id", str(self.athlete.pk)]

    def test_replay_preserves_first_source_and_later_edits(self):
        output = StringIO()
        call_command("import_block", *self.args, stdout=output)
        call_command("import_block", *self.args, stdout=output)
        self.assertIn("status=replayed", output.getvalue())
        source = TrainingImport.objects.get()
        self.assertEqual((source.coach, source.plan.athlete, source.raw_digest),
            (self.coach, self.athlete, csv_v1.validate(RAW).raw_digest))
        self.assertEqual((source.plan.sessions.count(), source.rows.count(), SetLog.objects.count()), (3, 8, 5))
        item = source.rows.get(line=6).item
        self.assertEqual(item.performance.reps, 0)
        plan_changes.correct_set(self.coach, item, expected_revision=0, reason="Review", reps=1,
            weight_kg=110, rpe=10, notes="")
        session = item.session
        change = plan_changes.propose(self.coach, session, "move_rest", date(2026, 9, 10))
        plan_changes.approve(self.coach, change, proof=plan_changes.remaining_review(self.coach, change).proof)
        moved = ImportedSet.objects.get(line=7)
        self.assertEqual((moved.session_key, moved.set_no, moved.item.session_id), ("W1-B", 3, change.created_session_id))
        self.client.force_login(self.coach)
        self.assertContains(self.client.get(reverse("session", args=[moved.item.session_id])), "7. sor · W1-B / 3")
        replay, created = plan_changes.import_block(self.coach, self.athlete, RAW.replace(b"Squat", b"back squat"))
        self.assertFalse(created)
        self.assertEqual((replay, replay.raw_digest, item.performance.effective.reps), (source, source.raw_digest, 1))
        self.assertEqual((PlannedSet.objects.count(), SetLog.objects.count()), (8, 5))

    def test_reject_conflicts_ownership_and_malformed_input(self):
        with self.assertRaises(PermissionError):
            plan_changes.import_block(self.other, self.athlete, RAW)
        with self.assertRaises(CommandError):
            call_command("import_block", *self.args[:3], str(self.other.pk), *self.args[4:])
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.import_block(self.coach, self.athlete, RAW.replace(b"Deadlift", b"Unknown"))
        self.assertFalse(TrainingPlan.objects.exists())
        plan_changes.create_plan(self.coach, self.athlete, title="Manual", block_code="SYN-01")
        with self.assertRaises(CommandError):
            call_command("import_block", *self.args)
        self.assertFalse(TrainingImport.objects.exists())
        second = Athlete.objects.create(coach=self.coach, name="Synthetic B")
        with self.assertLogs("coaching.events") as events:
            plan_changes.import_block(self.coach, second, RAW)
        self.assertNotIn("Stable depth", str(events.output))
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.import_block(self.coach, second, RAW.replace(b"140", b"141"))
        self.assertEqual(TrainingImport.objects.get().rows.get(line=2).item.weight_kg, 140)

    def test_late_failure_rolls_back_even_the_plan(self):
        with patch.object(SetLog.objects, "bulk_create", side_effect=IntegrityError), self.assertRaises(IntegrityError):
            plan_changes.import_block(self.coach, self.athlete, RAW)
        for model in (TrainingPlan, TrainingImport, ImportedSet, PlannedSet, SetLog):
            self.assertFalse(model.objects.exists())
