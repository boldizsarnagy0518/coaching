"""Only the Django test database is moved between historical and current states."""
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class LegacyMigrationTests(TransactionTestCase):
    def test_existing_journal_and_memory_survive_without_inferred_values(self):
        coach = get_user_model().objects.create_user(username="migration-fixture")
        old = [("training", "0004_session_change_version"), ("memory", "0003_possible_duplicate_hint")]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        try:
            executor.migrate(old)
            legacy = executor.loader.project_state(old).apps
            athlete = legacy.get_model("training", "Athlete").objects.create(coach_id=coach.pk, name="Synthetic")
            plan = legacy.get_model("training", "TrainingPlan").objects.create(athlete=athlete, title="A", version=3)
            legacy.get_model("training", "TrainingPlan").objects.create(athlete=athlete, title="B")
            day = date(2026, 8, 3)
            session = legacy.get_model("training", "TrainingSession").objects.create(plan=plan,
                title="Day 1", scheduled_date=day, changed_in_version=3)
            item = legacy.get_model("training", "PlannedSet").objects.create(session=session, exercise="Squat",
                weight_kg=Decimal("137.50"), reps=3)
            log = legacy.get_model("training", "SetLog").objects.create(planned_set=item,
                weight_kg=Decimal("135.25"), reps=0, rpe=10)
            change = legacy.get_model("training", "PlanChange").objects.create(plan=plan, session=session,
                kind="move_rest", old_date=day, new_date=date(2026, 8, 4), base_version=2, result_version=3,
                status="approved", moved_sets=2, created_by_id=coach.pk)
            memory = legacy.get_model("memory", "AthleteMemory").objects.create(athlete=athlete, created_by_id=coach.pk,
                content="Synthetic historical request", source="ai_coach_request", category="goal", status="active")
        finally:
            MigrationExecutor(connection).migrate(latest)

        apps = MigrationExecutor(connection).loader.project_state(latest).apps
        restored = apps.get_model("training", "SetLog").objects.get(pk=log.pk)
        self.assertEqual((restored.submission_id, restored.recorded_at, restored.reps, restored.weight_kg, restored.rpe,
            restored.notes), (log.submission_id, log.recorded_at, 0, Decimal("135.25"), 10, ""))
        self.assertFalse(restored.corrections.exists())
        prescription = restored.planned_set
        self.assertEqual((prescription.pk, prescription.exercise, prescription.weight_kg, prescription.exercise_code,
            prescription.target_rpe, prescription.target_rir, prescription.percent, prescription.reference_kg,
            prescription.reference_kind), (item.pk, "Squat", Decimal("137.50"), "", None, None, None, None, ""))
        self.assertEqual(prescription.session.plan.version, 3)
        self.assertEqual(prescription.session.plan.athlete.plans.filter(block_code="").count(), 2)
        decision = apps.get_model("training", "PlanChange").objects.get(pk=change.pk)
        self.assertEqual((decision.moved_sets, decision.moved_set_ids), (2, None))
        entry = apps.get_model("memory", "AthleteMemory").objects.get(pk=memory.pk)
        self.assertEqual((entry.content, entry.source, entry.status, entry.revision),
            (memory.content, "ai_coach_request", "active", 0))
        self.assertFalse(entry.revisions.exists())
