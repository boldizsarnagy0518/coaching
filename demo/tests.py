"""Fixture invariants and isolation from the Hungarian journal."""
import csv
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from training.models import Athlete

from .dataset import sample_csv


class SampleTests(SimpleTestCase):
    def test_public_page_is_read_only_without_database_access(self):
        page = self.client.get(reverse("weekly-review"))
        self.assertContains(page, 'lang="en"')
        self.assertContains(page, "<title>SetPrism · Training analytics for strength coaches</title>")
        self.assertContains(page, '<div class="brand"><i aria-hidden="true"></i>SetPrism</div>', html=True)
        self.assertContains(page, "Synthetic demo")
        self.assertEqual(page.context["sheet"], sample_csv())
        self.assertEqual(self.client.post(reverse("weekly-review")).status_code, 405)
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

    def test_csv_matches_generator_with_stable_keys(self):
        sample = Path(__file__).with_name("sample.csv").read_text(encoding="utf-8")
        self.assertEqual(sample_csv(), sample)
        rows = list(csv.DictReader(sample.splitlines()))
        self.assertEqual(len(rows), 2400)
        self.assertEqual(len({r["athlete_id"] for r in rows}), 25)
        self.assertEqual(len({(r["athlete_id"], r["date"], r["set"]) for r in rows}), len(rows))
        self.assertEqual({r["status"] for r in rows}, {"done", "missed", "skipped", "unfinished", ""})


class IsolationTests(TestCase):
    def test_demo_cannot_see_authenticated_coach_data(self):
        coach = get_user_model().objects.create_user(username="synthetic-owner")
        Athlete.objects.create(coach=coach, name="Synthetic isolation marker")
        public = self.client.get(reverse("weekly-review")).content
        self.client.force_login(coach)
        self.assertContains(self.client.get(reverse("dashboard")), "Synthetic isolation marker")
        self.assertEqual(public, self.client.get(reverse("weekly-review")).content)
        self.assertEqual(Athlete.objects.count(), 1)
