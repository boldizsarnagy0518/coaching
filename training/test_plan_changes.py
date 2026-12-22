import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from memory import mcp_tools

from . import plan_changes
from .models import Athlete, ChangeStatus, PlanChange, PlannedSet, SessionStatus, SetLog, TrainingPlan, TrainingSession

TODAY = timezone.localdate()


class PlanChangeRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coach = get_user_model().objects.create_user(username="coach-a")
        cls.other = get_user_model().objects.create_user(username="coach-b")
        cls.athlete = Athlete.objects.create(coach=cls.coach, name="Szintetikus")
        cls.plan = TrainingPlan.objects.create(athlete=cls.athlete, title="Blokk")
        cls.monday = TrainingSession.objects.create(plan=cls.plan, title="Hétfő",
            scheduled_date=TODAY + timedelta(days=3))
        cls.friday = TrainingSession.objects.create(plan=cls.plan, title="Péntek",
            scheduled_date=TODAY + timedelta(days=7))
        cls.item = PlannedSet.objects.create(session=cls.monday, exercise="Guggolás", reps=5, weight_kg=100)

    def test_move_is_proposed_then_applied_with_new_version(self):
        new_date = TODAY + timedelta(days=4)
        change = plan_changes.propose(self.coach, self.monday, "move", new_date, "Hétfőn nem ér rá")
        self.monday.refresh_from_db()
        self.assertEqual(self.monday.scheduled_date, TODAY + timedelta(days=3))  # nothing applied yet
        plan_changes.approve(self.coach, change)
        self.monday.refresh_from_db()
        self.plan.refresh_from_db()
        self.assertEqual((self.monday.scheduled_date, self.plan.version), (new_date, 2))
        self.assertEqual((change.status, change.result_version, change.old_date),
            (ChangeStatus.APPROVED, 2, TODAY + timedelta(days=3)))

    def test_skip_blocks_logging(self):
        plan_changes.approve(self.coach, plan_changes.propose(self.coach, self.monday, "skip"))
        self.monday.refresh_from_db()
        self.assertEqual(self.monday.status, SessionStatus.SKIPPED)
        self.client.force_login(self.coach)
        response = self.client.post(reverse("log-set", args=[self.item.pk]),
            {"submission_id": str(uuid.uuid4()), "reps": 5, "weight_kg": "100"})
        self.assertEqual(response.status_code, 409)
        self.assertFalse(SetLog.objects.exists())

    def test_logged_session_cannot_change(self):
        SetLog.objects.create(planned_set=self.item, reps=5, weight_kg=100)
        for kind, new_date in [("move", TODAY + timedelta(days=5)), ("skip", None)]:
            with self.subTest(kind=kind), self.assertRaises(plan_changes.PlanChangeError):
                plan_changes.propose(self.coach, self.monday, kind, new_date)

    def test_changes_to_other_sessions_do_not_make_a_proposal_stale(self):
        first = plan_changes.propose(self.coach, self.monday, "move", TODAY + timedelta(days=4))
        second = plan_changes.propose(self.coach, self.friday, "skip")
        plan_changes.approve(self.coach, first)
        plan_changes.approve(self.coach, second)
        self.plan.refresh_from_db()
        self.friday.refresh_from_db()
        self.assertEqual((self.plan.version, self.friday.status), (3, SessionStatus.SKIPPED))
        self.assertEqual(self.friday.changed_in_version, 3)

    def test_proposal_goes_stale_when_its_own_session_changed(self):
        # Two pending proposals cannot target one session, so the session is changed through a batch
        # proposed before the single change and approved after it was created.
        batch = plan_changes.propose_batch(self.coach, self.plan, [(self.monday, TODAY + timedelta(days=5))])
        plan_changes.reject(self.coach, batch[0])
        older = plan_changes.propose(self.coach, self.monday, "skip")
        newer = plan_changes.propose_batch(self.coach, self.plan, [(self.friday, TODAY + timedelta(days=8))])
        plan_changes.approve(self.coach, newer[0])
        plan_changes.approve(self.coach, older)  # friday changed, monday did not: still valid
        self.monday.refresh_from_db()
        self.assertEqual(self.monday.status, SessionStatus.SKIPPED)
        late = plan_changes.propose(self.coach, self.friday, "skip")
        TrainingSession.objects.filter(pk=self.friday.pk).update(changed_in_version=99)  # touched meanwhile
        self.assertTrue(plan_changes.is_outdated(late))
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.approve(self.coach, late)
        late.refresh_from_db()
        self.assertEqual(late.status, ChangeStatus.STALE)

    def test_proposal_goes_stale_if_session_gets_logged(self):
        change = plan_changes.propose(self.coach, self.monday, "skip")
        SetLog.objects.create(planned_set=self.item, reps=5, weight_kg=100)
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.approve(self.coach, change)
        change.refresh_from_db()
        self.assertEqual(change.status, ChangeStatus.STALE)

    def test_input_rules(self):
        for kind, new_date in [("move", None), ("move", TODAY + timedelta(days=3)), ("rename", None)]:
            with self.subTest(kind=kind, new_date=new_date), self.assertRaises(plan_changes.PlanChangeError):
                plan_changes.propose(self.coach, self.monday, kind, new_date)
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.propose(self.coach, self.monday, "skip", source="ai")  # AI needs a reason
        plan_changes.propose(self.coach, self.monday, "skip")
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.propose(self.coach, self.monday, "move", TODAY + timedelta(days=5))  # one pending per session
        with self.assertRaises(PermissionError):
            plan_changes.propose(self.other, self.friday, "skip")

    def test_preview_flags_same_day_conflict(self):
        change = plan_changes.propose(self.coach, self.monday, "move", self.friday.scheduled_date)
        rows = {row.session.pk: row for row in plan_changes.preview(change)}
        self.assertTrue(rows[self.monday.pk].same_day_conflict)
        self.assertEqual(rows[self.monday.pk].after, self.friday.scheduled_date)
        self.assertFalse(rows[self.friday.pk].changed)


class PlanChangeViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coach = get_user_model().objects.create_user(username="coach-a")
        cls.other = get_user_model().objects.create_user(username="coach-b")
        athlete = Athlete.objects.create(coach=cls.coach, name="Szintetikus")
        cls.plan = TrainingPlan.objects.create(athlete=athlete, title="Blokk")
        cls.session = TrainingSession.objects.create(plan=cls.plan, title="Hétfő",
            scheduled_date=TODAY + timedelta(days=3))

    def setUp(self):
        self.client.force_login(self.coach)

    def test_full_flow_through_views(self):
        new_date = TODAY + timedelta(days=5)
        response = self.client.post(reverse("session-change", args=[self.session.pk, "move"]),
            {"new_date": new_date.isoformat(), "reason": "Időpontváltozás"}, follow=True)
        self.assertContains(response, "Előtte / utána")
        change = PlanChange.objects.get()
        self.assertContains(self.client.get(reverse("plan", args=[self.plan.pk])), "Jóváhagyásra váró módosítások (1)")
        self.client.post(reverse("plan-change-review", args=[change.pk, "approve"]))
        self.session.refresh_from_db()
        self.assertEqual(self.session.scheduled_date, new_date)
        self.assertContains(self.client.get(reverse("plan", args=[self.plan.pk])), "2. verzió")

    def test_change_form_links_back_to_session(self):
        response = self.client.get(reverse("session-change", args=[self.session.pk, "move"]))
        self.assertContains(response, f'href="{reverse("session", args=[self.session.pk])}"')
        self.assertContains(response, "Előtte / utána megtekintése")

    def test_move_requires_date_and_access_is_scoped(self):
        response = self.client.post(reverse("session-change", args=[self.session.pk, "move"]), {"reason": "x"})
        self.assertTrue(response.context["form"].errors)
        change = plan_changes.propose(self.coach, self.session, "skip")
        self.client.force_login(self.other)
        for url in [reverse("session-change", args=[self.session.pk, "skip"]), reverse("plan-change", args=[change.pk])]:
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(reverse("plan-change-review", args=[change.pk, "approve"])).status_code, 404)
        change.refresh_from_db()
        self.assertEqual(change.status, ChangeStatus.PROPOSED)

    def test_ai_proposal_tool_only_proposes(self):
        result = mcp_tools.propose_session_change(self.coach, self.plan.athlete_id, self.session.pk, "skip",
            "A sportoló jelezte, hogy beteg")
        self.assertTrue(result["saved"])
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, SessionStatus.PLANNED)
        context = mcp_tools.get_athlete_context(self.coach, self.plan.athlete_id)
        self.assertEqual(context["upcoming_sessions"][0]["session_id"], self.session.pk)
        with self.assertRaises(ValueError):
            mcp_tools.propose_session_change(self.other, self.plan.athlete_id, self.session.pk, "skip", "x" * 20)


class PartialAndBatchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coach = get_user_model().objects.create_user(username="coach-a")
        cls.other = get_user_model().objects.create_user(username="coach-b")
        cls.athlete = Athlete.objects.create(coach=cls.coach, name="Szintetikus")
        cls.plan = TrainingPlan.objects.create(athlete=cls.athlete, title="Blokk")
        cls.days = [TrainingSession.objects.create(plan=cls.plan, title=f"Nap {index}",
            scheduled_date=TODAY + timedelta(days=index * 2 + 1)) for index in range(3)]
        cls.sets = [PlannedSet.objects.create(session=cls.days[0], exercise=name, reps=5, weight_kg=100)
            for name in ["Guggolás", "Fekvenyomás", "Evezés"]]

    def setUp(self):
        self.client.force_login(self.coach)

    def partial_proposal(self):
        SetLog.objects.create(planned_set=self.sets[0], reps=5, weight_kg=100)
        change = plan_changes.propose(self.coach, self.days[0], "move_rest", TODAY + timedelta(days=2))
        self.detail = reverse("plan-change", args=[change.pk])
        self.action = reverse("plan-change-review", args=[change.pk, "approve"])
        self.page = self.client.get(self.detail)
        self.proof = self.page.context.get("proof", "")
        return change

    def test_partial_log_after_review_requires_fresh_approval(self):
        change = self.partial_proposal()
        self.assertContains(self.page, "2 átkerül")
        self.client.post(reverse("log-set", args=[self.sets[1].pk]), {
            "submission_id": str(uuid.uuid4()), "reps": 5, "weight_kg": "100"})
        with self.assertLogs("coaching.events", level="INFO") as events:
            page = self.client.post(self.action, {"proof": self.proof}, follow=True)
        self.assertEqual([r.getMessage() for r in events.records],
                         [f"event=plan_change.review_required change={change.pk} plan={self.plan.pk}"])
        change.refresh_from_db()
        self.plan.refresh_from_db()
        self.assertEqual((change.status, self.plan.version, change.reviewed_at), ("proposed", 1, None))
        self.assertEqual(self.plan.sessions.count(), 3)
        self.assertContains(page, "1 átkerül")
        self.assertContains(page, "Ellenőrizd újra")
        self.client.post(self.action, {"proof": page.context["proof"]})
        change.refresh_from_db()
        self.assertEqual((change.result_version, change.moved_sets), (2, 1))
        self.assertEqual(change.created_session.sets.get(), self.sets[2])
        self.assertEqual(SetLog.objects.filter(planned_set__session=self.days[0]).count(), 2)

    def test_closed_history_reports_one_real_continuation(self):
        change = self.partial_proposal()
        self.client.post(self.action, {"proof": self.proof})
        change.refresh_from_db()
        self.assertEqual(change.moved_sets, 2)
        self.assertEqual(change.moved_set_ids, [s.pk for s in self.sets[1:]])
        self.assertContains(self.client.get(reverse("plan", args=[self.plan.pk])), self.detail)
        for later in (False, True):
            if later:
                plan_changes.approve(self.coach, plan_changes.propose(self.coach, change.created_session,
                    "move", TODAY + timedelta(days=8)))
                SetLog.objects.create(planned_set=self.sets[1], reps=5, weight_kg=100)
            page = self.client.get(self.detail)
            self.assertNotContains(page, "ugyanerre a napra")
            self.assertNotContains(page, "0 átkerül")
            self.assertContains(page, f"Folytatás #{change.created_session_id}", count=1)
            self.assertContains(page, "2 sorozat")
            self.assertContains(page, change.new_date.strftime("%Y. %m. %d."))
            self.assertNotContains(page, self.action)
            self.assertEqual(self.plan.sessions.count(), 4)
        PlanChange.objects.filter(pk=change.pk).update(moved_sets=None, created_session=None)
        self.assertContains(self.client.get(self.detail), "A sorozatok száma nem ismert")

    def test_prescribed_effort_is_part_of_the_signed_review(self):
        change = self.partial_proposal()
        PlannedSet.objects.filter(pk=self.sets[1].pk).update(target_rir=0)
        with self.assertRaises(plan_changes.ReviewRequired):
            plan_changes.approve(self.coach, change, proof=self.proof)
        self.assertContains(self.client.get(self.detail), "RIR 0")

    def test_unseen_set_and_changed_prescription_block_approval(self):
        change = self.partial_proposal()
        self.assertContains(self.page, f'name="proof" value="{self.proof}"')
        self.client.post(reverse("set-create", args=[self.days[0].pk]),
            {"exercise": "Guggolás", "reps": 3, "weight_kg": 100})
        page = self.client.post(self.action, {"proof": self.proof}, follow=True)
        self.assertContains(page, "3 átkerül")
        for mutation in ("weight", "identity"):
            proof = plan_changes.remaining_review(self.coach, change).proof
            if mutation == "weight":
                PlannedSet.objects.filter(pk=self.sets[2].pk).update(weight_kg=95)
            else:
                PlannedSet.objects.filter(pk=self.sets[2].pk).update(session=self.days[2])
                PlannedSet.objects.create(session=self.days[0], exercise="Evezés", reps=5, weight_kg=95)
            with self.assertRaises(plan_changes.ReviewRequired):
                plan_changes.approve(self.coach, change, proof=proof)
        change.refresh_from_db()
        self.assertEqual((change.status, change.created_session_id), ("proposed", None))

    def test_invalid_missing_misbound_and_unauthorised_review(self):
        change = self.partial_proposal()
        for proof in (None, "altered", self.proof + "x"):
            with self.assertRaises(plan_changes.ReviewRequired):
                plan_changes.approve(self.coach, change, proof=proof)
        self.assertRedirects(self.client.post(self.action), self.detail)
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.action, {"proof": self.proof}).status_code, 404)
        with self.assertRaises(PermissionError):
            plan_changes.approve(self.other, change, proof=self.proof)
        with self.assertRaises(PermissionError):
            plan_changes.add_set(self.other, self.days[0], PlannedSet())
        with self.assertRaises(PermissionError):
            plan_changes.record_set(self.other, self.sets[2], {}, self.days[0].pk)
        plan_changes.reject(self.coach, change)
        replacement = plan_changes.propose(self.coach, self.days[0], "move_rest", change.new_date)
        with self.assertRaises(plan_changes.ReviewRequired):
            plan_changes.approve(self.coach, replacement, proof=self.proof)

    def test_unrelated_change_replay_and_stale_logging_form(self):
        self.partial_proposal()
        url = reverse("log-set", args=[self.sets[2].pk])
        self.assertContains(self.client.get(url), 'name="expected_session"')
        plan_changes.approve(self.coach, plan_changes.propose(self.coach, self.days[1], "skip"))
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.add_set(self.coach, self.days[1], PlannedSet())
        for _ in range(2):
            self.client.post(self.action, {"proof": self.proof})
        self.plan.refresh_from_db()
        self.assertEqual((self.plan.version, self.plan.sessions.count()), (3, 4))
        res = self.client.post(url, {"submission_id": str(uuid.uuid4()), "reps": 5,
            "expected_session": self.days[0].pk, "weight_kg": 100})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(SetLog.objects.count(), 1)

    def test_set_creation_conflict_does_not_save_or_report_success(self):
        with patch.object(plan_changes, "add_set", side_effect=plan_changes.PlanChangeError("Kihagyva")):
            response = self.client.post(reverse("set-create", args=[self.days[0].pk]),
                {"exercise": "Guggolás", "reps": 5, "weight_kg": 100})
        self.assertContains(response, "Kihagyva", status_code=409)
        self.assertEqual(self.days[0].sets.count(), 3)

    def test_short_transfer_rolls_back(self):
        change = self.partial_proposal()
        with patch("django.db.models.query.QuerySet.update", return_value=0), self.assertRaises(plan_changes.ReviewRequired):
            plan_changes.approve(self.coach, change, proof=self.proof)
        self.plan.refresh_from_db()
        change.refresh_from_db()
        self.assertEqual((self.plan.version, self.plan.sessions.count(), change.status), (1, 3, "proposed"))
        self.assertEqual(self.days[0].sets.count(), 3)

    def test_history_batch_is_plan_scoped_and_closed_decisions_never_preview(self):
        batch = plan_changes.propose_batch(self.coach, self.plan, [
            (self.days[0], TODAY + timedelta(days=2)), (self.days[1], TODAY + timedelta(days=4))])
        alien = TrainingPlan.objects.create(athlete=Athlete.objects.create(coach=self.other, name="X"), title="Y")
        other_day = TrainingSession.objects.create(plan=alien, title="Z", scheduled_date=TODAY)
        other = plan_changes.propose(self.other, other_day, "skip")
        PlanChange.objects.filter(pk=other.pk).update(batch=batch[0].batch)
        plan_changes.approve(self.coach, batch[0])
        first_date = batch[0].new_date
        self.days[0].refresh_from_db()
        plan_changes.approve(self.coach, plan_changes.propose(self.coach, self.days[0], "move", TODAY))
        other.refresh_from_db()
        self.assertEqual(other.status, "proposed")
        with patch.object(plan_changes, "preview", side_effect=AssertionError):
            for entry in batch:
                page = self.client.get(reverse("plan-change", args=[entry.pk]))
                self.assertEqual(len(page.context["items"]), 2)
                self.assertContains(page, first_date.strftime("%Y. %m. %d."))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("plan-change", args=[batch[0].pk])).status_code, 404)

    def test_skip_rejected_and_stale_outcomes(self):
        for day, expected in zip(self.days, ("rejected", "approved", "stale"), strict=True):
            change = plan_changes.propose(self.coach, day, "skip")
            if expected == "rejected":
                plan_changes.reject(self.coach, change)
            elif expected == "approved":
                plan_changes.approve(self.coach, change)
            else:
                TrainingSession.objects.filter(pk=day.pk).update(changed_in_version=88)
                with self.assertRaises(plan_changes.PlanChangeError):
                    plan_changes.approve(self.coach, change)
            page = self.client.get(reverse("plan-change", args=[change.pk]))
            self.assertContains(page, "Kihagyva" if expected == "approved" else "nem lépett életbe")
            self.assertNotContains(page, "Előtte / utána")

    def test_move_rest_keeps_logged_sets_and_creates_continuation(self):
        SetLog.objects.create(planned_set=self.sets[0], reps=5, weight_kg=100)
        new_date = TODAY + timedelta(days=2)
        change = plan_changes.propose(self.coach, self.days[0], "move_rest", new_date, "Elfogyott az idő")
        rows = plan_changes.preview(change)
        self.assertTrue(any(row.is_new and row.after == new_date for row in rows))
        plan_changes.approve(self.coach, change, proof=plan_changes.remaining_review(self.coach, change).proof)
        change.refresh_from_db()
        continuation = change.created_session
        self.assertEqual((change.moved_sets, continuation.scheduled_date), (2, new_date))
        self.assertEqual(list(self.days[0].sets.values_list("exercise", flat=True)), ["Guggolás"])
        self.assertEqual(sorted(continuation.sets.values_list("exercise", flat=True)), ["Evezés", "Fekvenyomás"])
        self.assertEqual(SetLog.objects.get().planned_set.session, self.days[0])
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.version, 2)

    def test_move_rest_rules(self):
        with self.assertRaisesMessage(plan_changes.PlanChangeError, "egész edzést"):
            plan_changes.propose(self.coach, self.days[0], "move_rest", TODAY + timedelta(days=2))
        for item in self.sets:
            SetLog.objects.create(planned_set=item, reps=5, weight_kg=100)
        with self.assertRaisesMessage(plan_changes.PlanChangeError, "Nincs hátralévő"):
            plan_changes.propose(self.coach, self.days[0], "move_rest", TODAY + timedelta(days=2))

    def test_move_rest_goes_stale_when_everything_gets_logged(self):
        change = self.partial_proposal()
        for item in self.sets[1:]:
            SetLog.objects.create(planned_set=item, reps=5, weight_kg=100)
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.approve(self.coach, change, proof=self.proof)
        change.refresh_from_db()
        self.assertEqual((change.status, change.created_session), (ChangeStatus.STALE, None))

    def test_batch_is_one_version_and_all_or_nothing(self):
        moves = [(self.days[1], TODAY + timedelta(days=4)), (self.days[2], TODAY + timedelta(days=6)),
            (self.days[0], self.days[0].scheduled_date)]  # an unchanged date is ignored
        changes = plan_changes.propose_batch(self.coach, self.plan, moves, "Négy edzésnap")
        self.assertEqual(len(changes), 2)
        self.assertEqual(len({change.batch for change in changes}), 1)
        plan_changes.approve(self.coach, changes[1])
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.version, 2)
        self.assertEqual(set(PlanChange.objects.values_list("status", "result_version")), {("approved", 2)})
        self.days[2].refresh_from_db()
        self.assertEqual(self.days[2].scheduled_date, TODAY + timedelta(days=6))

    def test_batch_goes_stale_when_one_of_its_sessions_was_changed(self):
        changes = plan_changes.propose_batch(self.coach, self.plan,
            [(self.days[1], TODAY + timedelta(days=4)), (self.days[2], TODAY + timedelta(days=6))])
        other = plan_changes.propose(self.coach, self.days[0], "move", TODAY + timedelta(days=10))
        plan_changes.approve(self.coach, other)  # a different session: the batch stays valid
        self.assertFalse(plan_changes.is_outdated(changes[0]))
        TrainingSession.objects.filter(pk=self.days[2].pk).update(changed_in_version=99)
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.approve(self.coach, changes[0])
        self.assertEqual(set(PlanChange.objects.filter(batch=changes[0].batch).values_list("status", flat=True)),
            {"stale"})

    def test_batch_goes_stale_as_a_whole(self):
        changes = plan_changes.propose_batch(self.coach, self.plan,
            [(self.days[1], TODAY + timedelta(days=4)), (self.days[2], TODAY + timedelta(days=6))])
        late_set = PlannedSet.objects.create(session=self.days[2], exercise="Felhúzás", reps=3, weight_kg=120)
        SetLog.objects.create(planned_set=late_set, reps=3, weight_kg=120)
        with self.assertRaises(plan_changes.PlanChangeError):
            plan_changes.approve(self.coach, changes[0])
        self.assertEqual(set(PlanChange.objects.values_list("status", flat=True)), {"stale"})
        self.days[1].refresh_from_db()
        self.assertEqual(self.days[1].scheduled_date, TODAY + timedelta(days=3))  # nothing applied

    def test_batch_rules_and_reject(self):
        with self.assertRaisesMessage(plan_changes.PlanChangeError, "Egyetlen dátum sem változott"):
            plan_changes.propose_batch(self.coach, self.plan, [(self.days[1], self.days[1].scheduled_date)])
        with self.assertRaises(PermissionError):
            plan_changes.propose_batch(self.other, self.plan, [(self.days[1], TODAY + timedelta(days=9))])
        changes = plan_changes.propose_batch(self.coach, self.plan, [(self.days[1], TODAY + timedelta(days=9)),
            (self.days[2], TODAY + timedelta(days=10))])
        with self.assertRaisesMessage(plan_changes.PlanChangeError, "már van jóváhagyásra váró"):
            plan_changes.propose(self.coach, self.days[1], "skip")
        plan_changes.reject(self.coach, changes[0])
        self.assertEqual(set(PlanChange.objects.values_list("status", flat=True)), {"rejected"})

    def test_reschedule_view_and_plan_listing(self):
        url = reverse("plan-reschedule", args=[self.plan.pk])
        self.assertContains(self.client.get(url), "Nap 1")
        data = {f"date_{day.pk}": day.scheduled_date.isoformat() for day in self.days}
        data[f"date_{self.days[1].pk}"] = (TODAY + timedelta(days=8)).isoformat()
        data[f"date_{self.days[2].pk}"] = (TODAY + timedelta(days=9)).isoformat()
        response = self.client.post(url, data, follow=True)
        self.assertContains(response, "Átütemezés · 2 edzés")
        plan_page = self.client.get(reverse("plan", args=[self.plan.pk]))
        self.assertContains(plan_page, "Jóváhagyásra váró módosítások (1)")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_session_page_offers_move_rest_only_when_partial(self):
        url = reverse("session", args=[self.days[0].pk])
        self.assertNotContains(self.client.get(url), "Hátralévő sorozatok áthelyezése")
        SetLog.objects.create(planned_set=self.sets[0], reps=5, weight_kg=100)
        self.assertContains(self.client.get(url), "Hátralévő sorozatok áthelyezése")

    def test_ai_reschedule_tool(self):
        moves = [{"session_id": self.days[1].pk, "new_date": (TODAY + timedelta(days=4)).isoformat()},
            {"session_id": self.days[2].pk, "new_date": (TODAY + timedelta(days=6)).isoformat()}]
        result = mcp_tools.propose_reschedule(self.coach, self.athlete.pk, moves, "A sportoló négy napot tud edzeni")
        self.assertEqual((result["saved"], result["moves"]), (True, 2))
        self.assertEqual(set(PlanChange.objects.values_list("source", flat=True)), {"ai"})
        refused = mcp_tools.propose_reschedule(self.coach, self.athlete.pk, moves[:1], "rövid")
        self.assertFalse(refused["saved"])
        for bad in [[], [{"session_id": 999999, "new_date": "2026-11-01"}], [{"new_date": "2026-11-01"}]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                mcp_tools.propose_reschedule(self.coach, self.athlete.pk, bad, "Elég hosszú indoklás")

    def test_dashboard_counts_a_batch_once(self):
        from memory import services
        from memory.models import MemorySource

        plan_changes.propose_batch(self.coach, self.plan, [(self.days[1], TODAY + timedelta(days=8)),
            (self.days[2], TODAY + timedelta(days=9))])
        services.create_memory(self.coach, self.athlete, services.MemoryInput("goal", "Márciusi verseny a fő cél",
            reason="Tervezéshez kell"), MemorySource.AI_PROPOSAL)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "1 módosítás")
        self.assertContains(response, "1 emlékjavaslat")
        self.assertContains(response, "2 tétel vár rád")
        self.assertContains(self.client.get(reverse("athlete", args=[self.athlete.pk])), "1 módosítás vár")

    def test_lists_stay_sorted_after_changes(self):
        # Annotated (GROUP BY) querysets ignore Meta.ordering; the views must order explicitly.
        plan_changes.approve(self.coach, plan_changes.propose(self.coach, self.days[2], "move", TODAY))
        Athlete.objects.create(coach=self.coach, name="Aladár")
        TrainingPlan.objects.create(athlete=self.athlete, title="Újabb blokk")
        plan_page = self.client.get(reverse("plan", args=[self.plan.pk]))
        self.assertEqual([s.pk for s in plan_page.context["sessions"]],
            [self.days[2].pk, self.days[0].pk, self.days[1].pk])
        names = [a.name for a in self.client.get(reverse("dashboard")).context["athletes"]]
        self.assertEqual(names, sorted(names))
        titles = [p.title for p in self.client.get(reverse("athlete", args=[self.athlete.pk])).context["plans"]]
        self.assertEqual(titles, ["Újabb blokk", "Blokk"])

    def test_batch_refuses_the_same_session_twice(self):
        moves = [(self.days[1], TODAY + timedelta(days=8)), (self.days[1], TODAY + timedelta(days=9))]
        with self.assertRaisesMessage(plan_changes.PlanChangeError, "csak egyszer"):
            plan_changes.propose_batch(self.coach, self.plan, moves)
        self.assertFalse(PlanChange.objects.exists())

    def test_ai_reschedule_needs_a_date_for_every_move(self):
        with self.assertRaisesMessage(ValueError, "new_date is missing"):
            mcp_tools.propose_reschedule(self.coach, self.athlete.pk, [{"session_id": self.days[1].pk}],
                "A sportoló négy napot tud edzeni")

    def test_forms_link_back_and_skipped_session_takes_no_new_sets(self):
        for name, target, back in [("plan-create", self.athlete.pk, reverse("athlete", args=[self.athlete.pk])),
                ("session-create", self.plan.pk, reverse("plan", args=[self.plan.pk])),
                ("set-create", self.days[1].pk, reverse("session", args=[self.days[1].pk]))]:
            with self.subTest(view=name):
                self.assertContains(self.client.get(reverse(name, args=[target])), f'href="{back}"')
        plan_changes.approve(self.coach, plan_changes.propose(self.coach, self.days[1], "skip"))
        url = reverse("set-create", args=[self.days[1].pk])
        response = self.client.post(url, {"exercise": "Guggolás", "reps": 5, "weight_kg": "100"})
        self.assertEqual(response.status_code, 409)
        self.assertFalse(self.days[1].sets.exists())
        self.assertNotContains(self.client.get(reverse("session", args=[self.days[1].pk])), url)

