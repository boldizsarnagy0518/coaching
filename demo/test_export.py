"""The standalone build shares Setline's public page and has no journal dependencies."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase
from django.urls import reverse

from . import export
from .dataset import sample_csv


class StaticExportTests(SimpleTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.output = self.root / "public"

    def test_build_reuses_page_and_can_be_repeated_without_a_database(self):
        self.assertEqual(export.build(self.output), self.output)
        index = self.output / "index.html"
        html = index.read_text(encoding="utf-8")
        rendered = self.client.get(reverse("weekly-review")).content.decode("utf-8")
        self.assertEqual(html, rendered.replace('"/static/demo/', '"./static/demo/'))
        data = re.search(r'<script id="fixture" type="application/json">(.*?)</script>', html)
        self.assertEqual(json.loads(data[1]), sample_csv())
        for name in export.ASSETS:
            asset = Path("static/demo") / name
            self.assertEqual((self.output / asset).read_bytes(), (export.DEMO / asset).read_bytes())
        index.write_text(html + "<!-- previous export -->", encoding="utf-8")
        export.build(self.output)
        self.assertEqual(index.read_text(encoding="utf-8"), html)

    def test_mixed_output_directory_is_refused_before_any_changes(self):
        self.output.mkdir()
        unrelated = self.output / "private.txt"
        unrelated.write_bytes(b"untouched")
        with self.assertRaisesRegex(ValueError, "dedicated"):
            export.build(self.output)
        self.assertEqual(list(self.output.iterdir()), [unrelated])
        self.assertEqual(unrelated.read_bytes(), b"untouched")

    def test_existing_unrelated_index_and_indirect_destinations_are_rejected(self):
        self.output.mkdir()
        index = self.output / "index.html"
        index.write_bytes(b"Unrelated page")
        with self.assertRaisesRegex(ValueError, "Setline export"):
            export.build(self.output)
        self.assertEqual(index.read_bytes(), b"Unrelated page")
        with self.assertRaisesRegex(ValueError, "direct"):
            export.build(self.output / ".." / "other")

    def test_allowlist_includes_local_font_license_and_rejects_non_demo_tag(self):
        base = self.root / "demo"
        template = base / "templates/demo/review.html"
        template.parent.mkdir(parents=True)
        assets = base / "static/demo"
        fonts = assets / "fonts"
        fonts.mkdir(parents=True)
        for name in (*export.ASSETS, "notes.txt", "fonts/face.woff2", "fonts/OFL.txt", "fonts/draft.txt"):
            (assets / name).write_bytes(b"fixture")
        with patch.object(export, "DEMO", base):
            template.write_text("{% load static %}{% static 'demo/mark.svg' %}", encoding="utf-8")
            export.build(self.output)
            actual = {p.relative_to(self.output).as_posix() for p in self.output.rglob("*") if p.is_file()}
            self.assertEqual(
                actual,
                {
                    "index.html",
                    "static/demo/fonts/face.woff2",
                    "static/demo/fonts/OFL.txt",
                    *(f"static/demo/{name}" for name in export.ASSETS),
                },
            )
            template.write_text("{% load static %}{% static 'demo/notes.txt' %}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unknown demo asset"):
                export.build(self.output)
            self.assertEqual((self.output / "index.html").read_bytes(), b"./static/demo/mark.svg")

    def test_redirected_asset_is_rejected(self):
        with (
            patch.object(Path, "resolve", return_value=self.root / "outside"),
            self.assertRaisesRegex(ValueError, "Linked asset"),
        ):
            export.build(self.output)
        self.assertFalse(self.output.exists())
