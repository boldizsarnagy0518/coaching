from datetime import date, timedelta

from asgiref.sync import async_to_sync
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from training import plan_changes
from training.models import Athlete, PlannedSet, SetLog, TrainingPlan, TrainingSession
from training.prescriptions import ALIASES, Exercise, names_exercise

from . import mcp_tools, services
from .management.commands.run_mcp_server import build_server
from .models import AthleteMemory, MemorySource, MemoryStatus

PAIN = "pain_injury"


def entry(content="Jobb térd fáj mély guggolásnál", category=PAIN, **extra):
    return services.MemoryInput(category=category, content=content, **extra)


class MemoryRuleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coach = get_user_model().objects.create_user(username="coach-a")
        cls.other = get_user_model().objects.create_user(username="coach-b")
        cls.athlete = Athlete.objects.create(coach=cls.coach, name="Szintetikus")

    def test_coach_entry_is_active_and_normalised(self):
        memory = services.create_memory(self.coach, self.athlete, entry("  Jobb térd   fáj mély guggolásnál "),
            MemorySource.COACH)
        self.assertEqual(memory.status, MemoryStatus.ACTIVE)
        self.assertEqual(memory.content, "Jobb térd fáj mély guggolásnál")

    def test_rejects_short_unknown_and_foreign(self):
        for data in [entry("térd"), entry(category="mood"), entry("x" * 301)]:
            with self.subTest(data=data), self.assertRaises(services.MemoryRuleError):
                services.create_memory(self.coach, self.athlete, data, MemorySource.COACH)
        with self.assertRaises(PermissionError):
            services.create_memory(self.other, self.athlete, entry(), MemorySource.COACH)
        self.assertFalse(AthleteMemory.objects.exists())

    def test_only_the_same_statement_is_refused(self):
        services.create_memory(self.coach, self.athlete, entry(exercise="Guggolás"), MemorySource.COACH)
        for text in ["jobb térd fáj mély guggolásnál!", " Jobb térd  fáj mély guggolásnál. "]:
            for source in MemorySource.values:
                with self.subTest(text=text, source=source), self.assertRaises(services.DuplicateMemoryError):
                    services.create_memory(self.coach, self.athlete,
                        entry(text, exercise=" guggolás", reason="Visszatérő térdpanasz"), source)
        # The same words about another category, exercise or athlete are separate facts.
        second = Athlete.objects.create(coach=self.coach, name="Szintetikus B")
        for athlete, data in [(self.athlete, entry(category="technique", exercise="Guggolás")),
                (self.athlete, entry(exercise="Szünetes guggolás")), (second, entry(exercise="Guggolás"))]:
            with self.subTest(athlete=athlete.pk, data=data):
                services.create_memory(self.coach, athlete, data, MemorySource.COACH)
        self.assertEqual(AthleteMemory.objects.count(), 4)

    def test_changed_observation_is_kept_with_a_hint(self):
        cases = [
            ("Bal térd fáj guggolásnál", "Bal térd fáj guggolásnál, már lépcsőzésnél és éjszaka is"),
            ("Bal térd fáj guggolásnál, főleg reggel", "Bal térd fáj guggolásnál"),
            ("Bal térd fáj mély guggolásnál", "Jobb térd fáj mély guggolásnál"),
            ("Bal térd fájdalom guggolásnál 3/10", "Bal térd fájdalom guggolásnál 8/10"),
            ("Bal térd fáj guggolásnál", "Bal térd nem fáj guggolásnál"),
            ("Térdfájdalom <140 kg guggolásnál", "Térdfájdalom >140 kg guggolásnál"),
        ]
        for source in MemorySource.values:
            for before, after in cases:
                with self.subTest(source=source, after=after):
                    athlete = Athlete.objects.create(coach=self.coach, name="Szintetikus eset")
                    first = services.create_memory(self.coach, athlete, entry(before), MemorySource.COACH)
                    changed = services.create_memory(self.coach, athlete,
                        entry(after, reason="Változott a korábbi panasz"), source)
                    self.assertEqual((changed.content, changed.possible_duplicate_of), (after, first))
                    first.refresh_from_db()
                    self.assertEqual((first.content, first.status), (before, MemoryStatus.ACTIVE))

    def test_hint_points_to_the_closest_entry(self):
        closest = services.create_memory(self.coach, self.athlete, entry("Bal térd fáj mély guggolásnál 3/10"),
            MemorySource.COACH)
        services.create_memory(self.coach, self.athlete, entry("Bal térd fáj mély guggolásnál 8/10"),
            MemorySource.COACH)
        changed = services.create_memory(self.coach, self.athlete, entry("Jobb térd fáj mély guggolásnál 3/10"),
            MemorySource.COACH)
        self.assertEqual(changed.possible_duplicate_of, closest)

    def test_changed_proposal_can_replace_the_earlier_entry(self):
        first = services.create_memory(self.coach, self.athlete, entry("Bal térd fáj guggolásnál 3/10"),
            MemorySource.COACH)
        result = mcp_tools.propose_memory(self.coach, self.athlete.pk, PAIN, "Bal térd fáj guggolásnál 8/10",
            "Romlott a korábbi panasz")
        self.assertTrue(result["saved"])
        self.assertEqual(result["possible_duplicate_of"]["id"], first.pk)
        self.assertIn("possible repeat", result["note"])
        services.approve(self.coach, AthleteMemory.objects.get(pk=result["memory"]["id"]))
        services.resolve(self.coach, first)
        active = mcp_tools.get_athlete_context(self.coach, self.athlete.pk)["active_memories"]
        self.assertEqual([m["content"] for m in active], ["Bal térd fáj guggolásnál 8/10"])

    def test_same_exercise_ai_proposal_is_kept_as_possible_duplicate(self):
        reason = "Visszatérő vállpanasz fekvenyomásnál"
        first = services.create_memory(self.coach, self.athlete,
            entry("Harmadik hete húzódik a bal válla a fekvenyomás alján", exercise="Fekvenyomás", reason=reason),
            MemorySource.AI_PROPOSAL)
        rephrased = services.create_memory(self.coach, self.athlete,
            entry("Már három hete húzódik a bal válla, amikor leengedi a rudat a mellére",
                exercise=" fekvenyomás ", reason=reason), MemorySource.AI_PROPOSAL)
        # Not refused: a real new problem on the same exercise must not be lost; the coach decides.
        self.assertEqual((rephrased.status, rephrased.possible_duplicate_of), (MemoryStatus.PROPOSED, first))
        # Coach entries, other exercises and other categories get no hint.
        coach_entry = services.create_memory(self.coach, self.athlete,
            entry("Bal váll fájdalma csak nehéz fekvenyomásnál jelentkezik", exercise="Fekvenyomás"),
            MemorySource.COACH)
        other_exercise = services.create_memory(self.coach, self.athlete,
            entry("Bal könyöke fáj szűk fogású nyomásnál", exercise="Szűk fekvenyomás", reason=reason),
            MemorySource.AI_PROPOSAL)
        other_category = services.create_memory(self.coach, self.athlete,
            entry("Fekvenyomásnál a könyök túl korán nyílik", category="technique", exercise="Fekvenyomás",
                reason=reason), MemorySource.AI_PROPOSAL)
        self.assertEqual([m.possible_duplicate_of for m in (coach_entry, other_exercise, other_category)],
            [None, None, None])
        # Resolved entries are not offered as a possible duplicate.
        AthleteMemory.objects.filter(exercise__iexact="fekvenyomás", category=PAIN).update(
            status=MemoryStatus.RESOLVED)
        fresh = services.create_memory(self.coach, self.athlete,
            entry("Jobb vállában szúró érzés a rúd leengedésekor", exercise="Fekvenyomás", reason=reason),
            MemorySource.AI_PROPOSAL)
        self.assertIsNone(fresh.possible_duplicate_of)

    def test_possible_duplicate_is_reported_to_ai_and_shown_to_coach(self):
        services.create_memory(self.coach, self.athlete, entry("Jobb térd fáj mély guggolásnál", exercise="Guggolás"),
            MemorySource.COACH)
        result = mcp_tools.propose_memory(self.coach, self.athlete.pk, PAIN, "Guggolás alján szúr a térde kétoldalt",
            "Visszatérő térdpanasz", exercise="guggolás")
        self.assertTrue(result["saved"])
        self.assertEqual(result["possible_duplicate_of"]["content"], "Jobb térd fáj mély guggolásnál")
        self.client.force_login(self.coach)
        self.assertContains(self.client.get(reverse("athlete-memory", args=[self.athlete.pk])), "Lehetséges ismétlés")

    def test_ai_proposal_needs_reason_and_review(self):
        with self.assertRaises(services.MemoryRuleError):
            services.create_memory(self.coach, self.athlete, entry(reason="fontos"), MemorySource.AI_PROPOSAL)
        memory = services.create_memory(self.coach, self.athlete,
            entry(reason="Visszatérő panasz, a guggolás mélységét befolyásolja"), MemorySource.AI_PROPOSAL)
        self.assertEqual(memory.status, MemoryStatus.PROPOSED)
        services.approve(self.coach, memory)
        self.assertEqual(memory.status, MemoryStatus.ACTIVE)
        self.assertEqual(memory.reviewed_by, self.coach)
        with self.assertRaises(services.MemoryRuleError):
            services.reject(self.coach, memory)

    def test_pending_proposals_are_capped(self):
        facts = ["Guggolásnál a térd befelé dől", "Fekvenyomásnál elemeli a fenekét", "Felhúzásban kerekedik a hát",
            "Hétfőn csak negyven perce van", "Otthon nincs fekvenyomópad", "Versenyre márciusban készül",
            "Szereti a szünetes variációkat", "Nagy volumen után két napig fáradt", "Délutáni edzésen erősebb",
            "Edző döntése: nincs maximális kísérlet decemberig"]
        self.assertEqual(len(facts), services.MAX_PENDING_PROPOSALS)
        for fact in facts:
            services.create_memory(self.coach, self.athlete, entry(fact, category="response",
                reason="Hosszabb távon is releváns"), MemorySource.AI_PROPOSAL)
        with self.assertRaises(services.MemoryRuleError):
            services.create_memory(self.coach, self.athlete, entry("Teljesen más új megfigyelés",
                category="goal", reason="Hosszabb távon is releváns"), MemorySource.AI_PROPOSAL)

        self.assertFalse(mcp_tools.save_memory_on_coach_request(self.coach, self.athlete.pk,
            "goal", "További javaslat erre a hétre")["saved"])

    def test_invalid_source_and_category_never_reach_the_log(self):
        with self.assertLogs("coaching.events") as events:
            for category, source in [("goal", "private-source"), ("private-category", MemorySource.COACH)]:
                with self.assertRaises(services.MemoryRuleError):
                    services.create_memory(self.coach, self.athlete, entry(category=category), source)
        self.assertNotIn("private", str(events.output))
        with self.assertRaises(services.MemoryRuleError):
            services.create_memory(self.coach, self.athlete, entry("!" * 18), MemorySource.COACH)
        self.assertFalse(AthleteMemory.objects.exists())

    def test_resolve_and_reactivate(self):
        memory = services.create_memory(self.coach, self.athlete, entry(), MemorySource.COACH)
        services.resolve(self.coach, memory)
        services.create_memory(self.coach, self.athlete, entry(), MemorySource.COACH)  # resolved is not a duplicate
        with self.assertRaises(PermissionError):
            services.reactivate(self.other, memory)
        with self.assertRaises(services.DuplicateMemoryError):
            services.reactivate(self.coach, memory)


class MemoryViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coach = get_user_model().objects.create_user(username="coach-a")
        cls.other = get_user_model().objects.create_user(username="coach-b")
        cls.athlete = Athlete.objects.create(coach=cls.coach, name="Szintetikus")

    def setUp(self):
        self.client.force_login(self.coach)
        self.url = reverse("athlete-memory", args=[self.athlete.pk])

    def test_coach_adds_entry_and_sees_it(self):
        response = self.client.post(self.url, {"category": PAIN, "content": "Bal váll fáj fekvenyomásnál",
            "observed_on": "2026-10-17"}, follow=True)
        self.assertContains(response, "Bal váll fáj fekvenyomásnál")
        memory = AthleteMemory.objects.get()
        self.assertEqual((memory.status, memory.source), (MemoryStatus.ACTIVE, MemorySource.COACH))
        self.assertContains(self.client.get(reverse("athlete", args=[self.athlete.pk])), "1 aktív")

    def test_rule_errors_are_shown_not_saved(self):
        response = self.client.post(self.url, {"category": PAIN, "content": "rövid", "observed_on": "2026-10-17"})
        self.assertContains(response, "Túl rövid bejegyzés")
        self.assertFalse(AthleteMemory.objects.exists())

    def test_coach_is_told_about_a_similar_entry(self):
        data = {"category": PAIN, "content": "Bal térd fáj mély guggolásnál", "observed_on": "2026-10-17"}
        self.assertNotContains(self.client.post(self.url, data, follow=True), "Hasonló bejegyzés")
        response = self.client.post(self.url, {**data, "content": "Jobb térd fáj mély guggolásnál"}, follow=True)
        self.assertContains(response, "Hasonló bejegyzés már van: „Bal térd fáj mély guggolásnál”")
        self.assertEqual(AthleteMemory.objects.filter(status=MemoryStatus.ACTIVE).count(), 2)
        memory = AthleteMemory.objects.get(content__startswith="Jobb")
        response = self.client.post(reverse("memory-edit", args=[memory.pk]), {**data, "expected_revision": 0,
            "content": "Bal térd nem fáj mély guggolásnál"}, follow=True)
        self.assertContains(response, "Hasonló bejegyzés már van: „Bal térd fáj mély guggolásnál”")
        response = self.client.post(self.url, data)
        self.assertContains(response, "Már van ugyanilyen bejegyzés")
        self.assertEqual(AthleteMemory.objects.count(), 2)

    def test_review_actions(self):
        memory = services.create_memory(self.coach, self.athlete, entry(reason="Visszatérő, fontos panasz"),
            MemorySource.AI_PROPOSAL)
        self.assertContains(self.client.get(self.url), "Jóváhagyásra váró javaslatok (1)")
        self.assertEqual(self.client.get(reverse("memory-review", args=[memory.pk, "approve"])).status_code, 405)
        self.assertEqual(self.client.post(reverse("memory-review", args=[memory.pk, "delete"])).status_code, 404)
        self.client.post(reverse("memory-review", args=[memory.pk, "approve"]), {"expected_revision": 0})
        memory.refresh_from_db()
        self.assertEqual(memory.status, MemoryStatus.ACTIVE)

    def test_other_coach_is_blocked(self):
        memory = services.create_memory(self.coach, self.athlete, entry(), MemorySource.COACH)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.post(reverse("memory-review", args=[memory.pk, "resolve"])).status_code, 404)
        memory.refresh_from_db()
        self.assertEqual(memory.status, MemoryStatus.ACTIVE)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)


class McpToolTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coach = get_user_model().objects.create_user(username="coach-a")
        cls.other = get_user_model().objects.create_user(username="coach-b")
        cls.athlete = Athlete.objects.create(coach=cls.coach, name="Szintetikus")
        cls.foreign = Athlete.objects.create(coach=cls.other, name="Idegen")
        plan = TrainingPlan.objects.create(athlete=cls.athlete, title="Blokk")
        session = TrainingSession.objects.create(plan=plan, title="A nap", scheduled_date=date(2026, 10, 1))
        item = PlannedSet.objects.create(session=session, exercise="Guggolás", reps=5, weight_kg=100)
        SetLog.objects.create(planned_set=item, reps=4, weight_kg=100, rpe=9)
        services.create_memory(cls.coach, cls.athlete, entry(), MemorySource.COACH)

    def test_scoped_listing_and_context(self):
        self.assertEqual(mcp_tools.list_athletes(self.coach), [{"id": self.athlete.pk, "name": "Szintetikus"}])
        context = mcp_tools.get_athlete_context(self.coach, self.athlete.pk)
        self.assertEqual(context["active_memories"][0]["content"], "Jobb térd fáj mély guggolásnál")
        recent = context["recent_sessions"][0]
        self.assertEqual(recent["sets"][0]["actual"], "100.00 kg x 4")
        self.assertEqual(recent["session_id"], TrainingSession.objects.get(plan__athlete=self.athlete).pk)
        self.assertEqual((recent["status"], recent["plan_version"]), ("planned", 1))
        with self.assertRaises(ValueError):
            mcp_tools.get_athlete_context(self.coach, self.foreign.pk)

    def test_search_only_own_memories(self):
        services.create_memory(self.other, self.foreign, entry(), MemorySource.COACH)
        results = mcp_tools.search_memories(self.coach, "térd")
        self.assertEqual([r["athlete_id"] for r in results], [self.athlete.pk])

    def test_writes_follow_selection_rules(self):
        duplicate = mcp_tools.propose_memory(self.coach, self.athlete.pk, PAIN, "jobb térd fáj mély guggolásnál",
            "Visszatérő panasz")
        self.assertEqual(duplicate["reason"], "duplicate")
        proposal = mcp_tools.propose_memory(self.coach, self.athlete.pk, "preference",
            "Reggeli edzést preferál hétköznap", "Ütemezésnél számít")
        self.assertEqual(proposal["memory"]["status"], MemoryStatus.PROPOSED)
        saved = mcp_tools.save_memory_on_coach_request(self.coach, self.athlete.pk, "goal",
            "Márciusi országos bajnokság a fő cél")
        self.assertEqual(saved["memory"]["status"], MemoryStatus.PROPOSED)
        self.assertEqual(saved["memory"]["source"], MemorySource.AI_COACH_REQUEST)

    def test_server_exposes_tools_end_to_end(self):
        server = build_server(self.coach)
        names = {tool.name for tool in async_to_sync(server.list_tools)()}
        self.assertEqual(names, {"list_athletes", "get_athlete_context", "get_training_history", "search_memories", "propose_memory",
            "save_memory_on_coach_request", "propose_session_change", "propose_reschedule"})
        result = async_to_sync(server.call_tool)("list_athletes", {})
        self.assertIn("Szintetikus", str(result))
        result = async_to_sync(server.call_tool)("save_memory_on_coach_request",
            {"athlete_id": self.athlete.pk, "category": "goal", "content": "Synthetic goal for January"})
        self.assertIn("proposed", str(result))
        self.assertEqual(AthleteMemory.objects.get(content="Synthetic goal for January").status, "proposed")
        self.assertFalse(admin.site.is_registered(AthleteMemory))


class TrainingHistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coach = get_user_model().objects.create_user(username="coach-a")
        cls.other = get_user_model().objects.create_user(username="coach-b")
        cls.athlete = Athlete.objects.create(coach=cls.coach, name="Szintetikus")
        cls.foreign = Athlete.objects.create(coach=cls.other, name="Idegen")
        cls.plan = TrainingPlan.objects.create(athlete=cls.athlete, title="Blokk")
        cls.today = timezone.localdate()
        # One session a week, the first one 22 weeks ago, plus one that is still ahead.
        cls.sessions = [cls.add_session(cls.today - timedelta(weeks=22 - week), ("Guggolás", "squat", 100 + week))
            for week in range(23)]
        cls.add_session(cls.today + timedelta(days=1), ("Guggolás", "squat", 200))

    @classmethod
    def add_session(cls, day, *sets):
        session = TrainingSession.objects.create(plan=cls.plan, title="Edzés", scheduled_date=day)
        for exercise, code, weight in sets:
            item = PlannedSet.objects.create(session=session, exercise=exercise, exercise_code=code, reps=5,
                weight_kg=weight)
            SetLog.objects.create(planned_set=item, reps=5, weight_kg=weight, notes="Private note")
        return session

    def history(self, **filters):
        return mcp_tools.get_training_history(self.coach, self.athlete.pk, **filters)

    def ids(self, **filters):
        return [s["session_id"] for s in self.history(**filters)["sessions"]]

    def test_context_stays_small_and_reports_older_sessions(self):
        context = mcp_tools.get_athlete_context(self.coach, self.athlete.pk)
        self.assertEqual([s["session_id"] for s in context["recent_sessions"]],
            [s.pk for s in reversed(self.sessions[-5:])])
        self.assertEqual(context["older_session_count"], 18)
        empty = Athlete.objects.create(coach=self.coach, name="Szintetikus B")
        self.assertEqual(mcp_tools.get_athlete_context(self.coach, empty.pk)["older_session_count"], 0)

    def test_pages_cover_every_past_session_once(self):
        with self.assertNumQueries(6):
            pages = [self.history()]
        while pages[-1]["next_offset"] is not None:
            pages.append(self.history(offset=pages[-1]["next_offset"]))
        self.assertEqual([(page["total"], len(page["sessions"])) for page in pages], [(23, 8), (23, 8), (23, 7)])
        self.assertEqual([s["session_id"] for page in pages for s in page["sessions"]],
            [s.pk for s in reversed(self.sessions)])
        past_the_end = self.history(offset=40)
        self.assertEqual((past_the_end["sessions"], past_the_end["next_offset"]), ([], None))
        self.assertNotIn("Private note", str(pages))
        # One exercise fits a longer period on a page.
        self.assertEqual(len(self.ids(exercise="squat")), 23)

    def test_date_range_is_inclusive(self):
        start, end = self.sessions[2].scheduled_date, self.sessions[4].scheduled_date
        self.assertEqual(self.ids(date_from=start.isoformat(), date_to=end.isoformat()),
            [s.pk for s in reversed(self.sessions[2:5])])
        # A later end date does not turn future plans into history.
        self.assertEqual(self.ids(date_from=self.today.isoformat(), date_to="2099-01-01"), [self.sessions[-1].pk])

    def test_exercise_filter_finds_names_codes_and_variants(self):
        mixed = self.add_session(self.today - timedelta(days=400), ("Szünetes guggolás", "paused_squat", 90),
            ("Érintéses fekvenyomás", "", 70))
        for query in ("guggolás", "squat", " SQUAT "):
            with self.subTest(query=query):
                self.assertEqual(self.history(exercise=query)["total"], 24)
        # An alias names exactly one exercise, so it leaves the variants out.
        self.assertEqual(self.history(exercise="back squat")["total"], 23)
        for query in ("érintéses", "ÉRINTÉSES fekvenyomás"):
            with self.subTest(query=query):
                found = self.history(exercise=query)["sessions"]
                self.assertEqual([(s["session_id"], [x["exercise"] for x in s["sets"]]) for s in found],
                    [(mixed.pk, ["Érintéses fekvenyomás"])])
        unknown = self.history(exercise="evezés")
        self.assertEqual((unknown["total"], unknown["sessions"]), (0, []))
        self.assertEqual(unknown["known_exercises"], ["Guggolás", "Szünetes guggolás", "Érintéses fekvenyomás"])
        self.assertNotIn("known_exercises", self.history(exercise="squat"))

    def add_uncoded_history(self):
        """Sets saved before exercise codes existed, next to a coded one."""
        sets = [("Szünetes guggolás", "paused_squat", 91), ("Szünetes guggolás", "", 92), ("Pause squat", "", 93),
            ("GUGGOLÁS", "", 94), ("Front squat elölguggolás", "", 95), ("RDL", "", 96)]
        return [self.add_session(self.today - timedelta(days=500 + n), item) for n, item in enumerate(sets)]

    def test_search_finds_sets_saved_without_a_code(self):
        athlete = Athlete.objects.create(coach=self.coach, name="Szintetikus B")
        plan = TrainingPlan.objects.create(athlete=athlete, title="Régi és új blokk")
        # Older sets have no code. A label that is spelled the same as a coded one would hide the gap.
        for days, label, code in [(400, "Guggolás", ""), (7, "Squat", "squat")]:
            session = TrainingSession.objects.create(plan=plan, title="Edzés",
                scheduled_date=self.today - timedelta(days=days))
            PlannedSet.objects.create(session=session, exercise=label, exercise_code=code, reps=5, weight_kg=90)
        for query in ("squat", "guggolás", "back squat"):
            with self.subTest(query=query):
                found = mcp_tools.get_training_history(self.coach, athlete.pk, exercise=query)
                self.assertEqual([s["sets"][0]["exercise"] for s in found["sessions"]], ["Squat", "Guggolás"])
                self.assertEqual((found["total"], found["unmatched_exercises"]), (2, []))
        self.assertEqual(PlannedSet.objects.get(session__plan=plan, exercise="Guggolás").exercise_code, "")

    def test_names_of_one_exercise_find_the_same_sets(self):
        paused, uncoded, alias, plain, front, _ = (s.pk for s in self.add_uncoded_history())
        until = (self.today - timedelta(days=500)).isoformat()
        for queries, expected in [
            (("squat", "guggolás"), [paused, uncoded, alias, plain, front]),
            (("paused squat", "paused_squat", "pause squat", "szünetes guggolás"), [paused, uncoded, alias]),
            (("back squat",), [plain]),
        ]:
            for query in queries:
                with self.subTest(query=query):
                    self.assertEqual(self.ids(exercise=query, date_to=until), expected)

    def test_code_and_hungarian_name_agree_on_every_known_label(self):
        for code, title in Exercise.choices:
            by_code, by_title = ({label for label in ALIASES if names_exercise(query, label, "")}
                for query in (code, title))
            with self.subTest(code=code):
                self.assertEqual(by_code, by_title)
                self.assertLessEqual({label for label, known in ALIASES.items() if known == code}, by_code)

    def test_search_names_the_labels_it_left_out(self):
        self.add_uncoded_history()
        self.add_session(self.today - timedelta(days=3), ("Felhúzás", "deadlift", 150))
        for query, expected in [
            ("squat", ["Felhúzás", "RDL"]),
            # An unknown label is reported, not guessed to be a deadlift.
            ("deadlift", ["Front squat elölguggolás", "GUGGOLÁS", "Guggolás", "Pause squat", "RDL",
                "Szünetes guggolás"]),
            ("back squat", ["Felhúzás", "Front squat elölguggolás", "Pause squat", "RDL", "Szünetes guggolás"]),
        ]:
            with self.subTest(query=query):
                found = self.history(exercise=query)
                self.assertGreater(found["total"], 0)
                self.assertEqual(found["unmatched_exercises"], expected)
        self.assertEqual(self.history(exercise="rdl")["total"], 1)
        self.assertNotIn("unmatched_exercises", self.history())

    def test_search_never_shows_labels_of_other_athletes(self):
        second = Athlete.objects.create(coach=self.coach, name="Szintetikus B")
        for coach, athlete in [(self.other, self.foreign), (self.coach, second)]:
            plan = TrainingPlan.objects.create(athlete=athlete, title="Másik blokk")
            session = TrainingSession.objects.create(plan=plan, title="Edzés", scheduled_date=self.today)
            for label in ("Guggolás", "Idegen gyakorlat"):
                PlannedSet.objects.create(session=session, exercise=label, reps=5, weight_kg=60)
            found = mcp_tools.get_training_history(coach, athlete.pk, exercise="squat")
            self.assertEqual((found["total"], found["unmatched_exercises"]), (1, ["Idegen gyakorlat"]))
        found = self.history(exercise="squat")
        self.assertEqual((found["total"], found["unmatched_exercises"]), (23, []))
        with self.assertRaises(ValueError):
            mcp_tools.get_training_history(self.coach, self.foreign.pk, exercise="squat")

    def test_history_shows_corrections_and_skipped_sessions(self):
        old = self.sessions[0]
        plan_changes.correct_set(self.coach, old.sets.get(), expected_revision=0, reason="Elírás", reps=3,
            weight_kg=95, rpe=None, notes="")
        TrainingSession.objects.filter(pk=self.sessions[1].pk).update(status="skipped")
        skipped, corrected = self.history(date_to=self.sessions[1].scheduled_date.isoformat())["sessions"]
        self.assertEqual((skipped["status"], corrected["status"]), ("skipped", "planned"))
        self.assertEqual((corrected["sets"][0]["actual"], corrected["sets"][0]["revision"]), ("95.00 kg x 3", 1))

    def test_other_coach_and_invalid_input_are_refused(self):
        for coach, athlete in [(self.other, self.athlete), (self.coach, self.foreign)]:
            with self.subTest(coach=coach.pk), self.assertRaises(ValueError):
                mcp_tools.get_training_history(coach, athlete.pk)
        for filters in ({"date_from": "2026/01/01"}, {"date_from": "2026-02-01", "date_to": "2026-01-01"},
                {"offset": -1}):
            with self.subTest(filters=filters), self.assertRaises(ValueError):
                self.history(**filters)

    def test_history_is_a_read_only_server_tool(self):
        server = build_server(self.coach)
        tool = {t.name: t for t in async_to_sync(server.list_tools)()}["get_training_history"]
        self.assertTrue(tool.annotations.readOnlyHint)
        for text in (server.instructions, tool.description):
            self.assertIn("unmatched_exercises", text)
        result = async_to_sync(server.call_tool)("get_training_history",
            {"athlete_id": self.athlete.pk, "exercise": "squat", "offset": 20})
        self.assertIn("100.00 kg x 5", str(result))


class MemoryEditTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coach = get_user_model().objects.create_user(username="coach-a")
        cls.other = get_user_model().objects.create_user(username="coach-b")
        cls.athlete = Athlete.objects.create(coach=cls.coach, name="Szintetikus")

    def setUp(self):
        self.memory = services.create_memory(self.coach, self.athlete, entry(), MemorySource.COACH)
        self.second = services.create_memory(self.coach, self.athlete,
            entry("Bal váll húzódik fekvenyomás alján"), MemorySource.COACH)

    def test_edit_keeps_rules_and_ignores_itself_as_duplicate(self):
        services.update_memory(self.coach, self.memory, entry("Jobb térd fáj mély guggolásnál, főleg hétfőn"))
        self.memory.refresh_from_db()
        self.assertEqual(self.memory.edited_by, self.coach)
        self.assertIn("hétfőn", self.memory.content)
        self.assertIsNone(self.memory.possible_duplicate_of)
        with self.assertRaises(services.DuplicateMemoryError):
            services.update_memory(self.coach, self.second, entry("jobb térd fáj mély guggolásnál, főleg hétfőn"))
        services.update_memory(self.coach, self.second, entry("Jobb térd fáj mély guggolásnál"))
        self.assertEqual(self.second.possible_duplicate_of, self.memory)
        with self.assertRaises(services.MemoryRuleError):
            services.update_memory(self.coach, self.second, entry("rövid"))
        with self.assertRaises(PermissionError):
            services.update_memory(self.other, self.second, entry("Bal váll húzódik nyomásoknál"))

    def test_closed_entries_cannot_be_edited(self):
        services.resolve(self.coach, self.memory)
        with self.assertRaises(services.MemoryRuleError):
            services.update_memory(self.coach, self.memory, entry("Jobb térd már nem fáj guggolásnál"))

    def test_edit_view(self):
        self.client.force_login(self.coach)
        url = reverse("memory-edit", args=[self.memory.pk])
        self.assertContains(self.client.get(url), "Jobb térd fáj mély guggolásnál")
        response = self.client.post(url, {"expected_revision": 0, "category": PAIN, "content": "Jobb térd csak 140 kg felett fáj",
            "observed_on": "2026-10-17"}, follow=True)
        self.assertContains(response, "szerkesztve")
        response = self.client.post(url, {"expected_revision": 1, "category": PAIN, "content": "Bal váll húzódik fekvenyomás alján",
            "observed_on": "2026-10-17"})
        self.assertContains(response, "Már van ugyanilyen bejegyzés")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_request_needs_review_of_the_current_wording(self):
        result = mcp_tools.save_memory_on_coach_request(self.coach, self.athlete.pk, "goal", "Decemberi tesztverseny")
        proposal = AthleteMemory.objects.get(pk=result["memory"]["id"])
        stale = AthleteMemory.objects.get(pk=proposal.pk)
        self.assertFalse(mcp_tools.search_memories(self.coach, "Decemberi"))
        services.update_memory(self.coach, proposal, entry("Januári tesztverseny", category="goal"))
        with self.assertRaises(services.MemoryRuleError):
            services.approve(self.coach, stale)
        self.client.force_login(self.coach)
        url = reverse("memory-review", args=[proposal.pk, "approve"])
        for data in ({}, {"expected_revision": 0}):
            self.client.post(url, data)
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, MemoryStatus.PROPOSED)
        self.client.post(url, {"expected_revision": 1})
        with self.assertRaises(services.MemoryRuleError):
            services.reject(self.coach, proposal)
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, MemoryStatus.ACTIVE)
        services.resolve(self.coach, proposal)
        services.reactivate(self.coach, proposal)
        revisions = list(proposal.revisions.order_by("number"))
        self.assertEqual(revisions[0].previous_fields["content"], "Decemberi tesztverseny")
        self.assertEqual([r.after_status for r in revisions], ["proposed", "active", "resolved", "active"])
        self.assertTrue(all(r.actor == self.coach for r in revisions))
        url = reverse("athlete-memory", args=[self.athlete.pk])
        self.assertContains(self.client.get(url), "Korábbi szöveg · Decemberi tesztverseny")
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_old_edit_form_and_cached_ownership_cannot_overwrite(self):
        self.client.force_login(self.coach)
        services.update_memory(self.coach, self.memory, entry("Pénteki technikai gyakorlás"))
        self.client.post(reverse("memory-edit", args=[self.memory.pk]), {"category": PAIN,
            "content": "Elavult változat", "observed_on": "2026-10-17", "expected_revision": 0})
        self.memory.refresh_from_db()
        self.assertEqual(self.memory.content, "Pénteki technikai gyakorlás")
        Athlete.objects.filter(pk=self.athlete.pk).update(coach=self.other)
        with self.assertRaises(PermissionError):
            services.create_memory(self.coach, self.athlete, entry(), MemorySource.COACH)
        with self.assertRaises(PermissionError):
            services.resolve(self.coach, self.memory)
        self.assertEqual(self.memory.revisions.count(), 1)
