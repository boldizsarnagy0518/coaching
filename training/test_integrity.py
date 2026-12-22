from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from memory.models import AthleteMemory

from . import plan_changes
from .models import Athlete, TrainingPlan, TrainingSession
from .views import _with_counts


class PlanIntegrityTests(TestCase):
    def setUp(self):
        self.coach = get_user_model().objects.create_user(username="synthetic")
        self.athlete = Athlete.objects.create(coach=self.coach, name="Synthetic")
        self.plan = TrainingPlan.objects.create(athlete=self.athlete, title="A")
        self.day = date(2026, 6, 1)
        self.sessions = [TrainingSession.objects.create(plan=self.plan, title=str(n),
            scheduled_date=self.day + timedelta(days=n)) for n in range(5)]

    def test_counts_are_independent_and_bounded(self):
        TrainingPlan.objects.create(athlete=self.athlete, title="B")
        for i in range(12):
            AthleteMemory.objects.create(athlete=self.athlete, content=f"Synthetic {i}", category="goal",
                created_by=self.coach, status="active" if i < 9 else "proposed")
        plan_changes.propose(self.coach, self.sessions[0], "skip")
        plan_changes.propose_batch(self.coach, self.plan,
            [(s, s.scheduled_date + timedelta(days=7)) for s in self.sessions[1:]])
        with self.assertNumQueries(1):
            athletes = _with_counts(Athlete.objects.all())
            self.assertNotIn('JOIN "memory_athletememory"', str(athletes.query))
            row = athletes.get()
        self.assertEqual((row.plan_count, row.active_memory_count, row.proposed_memory_count,
            row.pending_single_count, row.pending_batch_count), (2, 9, 3, 1, 1))
        self.client.force_login(self.coach)
        with self.assertNumQueries(4):
            detail = self.client.get(reverse("athlete", args=[row.pk]))
        self.assertEqual([(p.session_count, p.pending_count) for p in detail.context["plans"]], [(0, 0), (5, 2)])

    def test_authoritative_dates_and_source(self):
        session = self.sessions[0]
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.propose(self.coach, session, "skip", source="unknown")
        tomorrow = self.day + timedelta(days=1)
        TrainingSession.objects.filter(pk=session.pk).update(scheduled_date=tomorrow)
        change = plan_changes.propose(self.coach, session, "skip")
        self.assertEqual(change.old_date, tomorrow)
        TrainingSession.objects.filter(pk=session.pk).update(scheduled_date=self.day)
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.approve(self.coach, change)
        change.refresh_from_db()
        self.assertEqual(change.status, "stale")

    def test_batch_compares_dates_with_current_owned_sessions(self):
        session = self.sessions[0]
        tomorrow = self.day + timedelta(days=1)
        TrainingSession.objects.filter(pk=session.pk).update(scheduled_date=tomorrow)
        change, = plan_changes.propose_batch(self.coach, self.plan, [(session, self.day)])
        self.assertEqual((change.old_date, change.new_date), (tomorrow, self.day))
        other = TrainingPlan.objects.create(athlete=self.athlete, title="Other")
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.propose_batch(self.coach, other, [(session, tomorrow)])
