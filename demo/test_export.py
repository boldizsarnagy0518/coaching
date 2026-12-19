"""The standalone build shares SetPrism's public page and has no journal dependencies."""

import json
import os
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
        self.enterContext(patch.dict(os.environ, {"NETLIFY": "false"}))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.output = self.root / "public"

    def test_build_reuses_page_and_can_be_repeated_without_a_database(self):
        self.assertEqual(export.build(self.output), self.output)
        index = self.output / "index.html"
        html = index.read_text(encoding="utf-8")
        rendered = self.client.get(reverse("weekly-review")).content.decode("utf-8")
        self.assertEqual(html, rendered.replace('"/static/demo/', '"./static/demo/'))
        self.assertNotIn("og:url", html)
        self.assertEqual((self.output / "robots.txt").read_bytes(), b"User-agent: *\nAllow: /\n")
        data = re.search(r'<script id="fixture" type="application/json">(.*?)</script>', html)
        self.assertEqual(json.loads(data[1]), sample_csv())
        for name in export.ASSETS:
            asset = Path("static/demo") / name
            self.assertEqual((self.output / asset).read_bytes(), (export.DEMO / asset).read_bytes())
        index.write_text(html + "<!-- previous export -->", encoding="utf-8")
        export.build(self.output)
        self.assertEqual(index.read_text(encoding="utf-8"), html)

    def test_public_build_uses_production_url_and_one_synthetic_preview(self):
        self.assertEqual(export.DEFAULT_OUTPUT, export.DEMO.parent / "dist" / "setprism")
        with patch.dict(os.environ, NETLIFY="true", URL="https://review.example.org", DEPLOY_URL="https://preview.example.org"):
            export.build(self.output)
        html = (self.output / "index.html").read_text(encoding="utf-8")
        self.assertIn('rel="canonical" href="https://review.example.org/"', html)
        self.assertIn('property="og:url" content="https://review.example.org/"', html)
        self.assertIn('property="og:image" content="https://review.example.org/preview.png"', html)
        self.assertIn('property="og:site_name" content="SetPrism"', html)
        self.assertIn('name="twitter:image" content="https://review.example.org/preview.png"', html)
        for field in ('property="og:title"', 'name="twitter:title"'):
            self.assertIn(f'{field} content="SetPrism · Training analytics for strength coaches"', html)
        self.assertNotIn("preview.example.org", html)
        png = (self.output / "preview.png").read_bytes()
        self.assertEqual(png, (export.DEMO.parent / "docs/screenshots/setprism/sharing.png").read_bytes())
        width, height = int.from_bytes(png[16:20]), int.from_bytes(png[20:24])
        self.assertEqual((width, height), (1714, 900))
        self.assertIn(f'property="og:image:width" content="{width}"', html)
        self.assertIn(f'property="og:image:height" content="{height}"', html)
        export.build(self.output, site_url="https://demo.example.org/")
        self.assertIn('content="https://demo.example.org/preview.png"', (self.output / "index.html").read_text(encoding="utf-8"))

    def test_invalid_or_missing_public_origin_cannot_replace_the_site(self):
        export.build(self.output)
        original = (self.output / "index.html").read_bytes()
        for origin in ("", "http://example.org", "https://user@example.org", "https://example.org/path",
                       "https://example.org?x=1", "https://example.org#fragment"):
            with self.subTest(origin=origin), self.assertRaisesRegex(ValueError, "HTTPS origin"):
                export.build(self.output, site_url=origin)
        with patch.dict(os.environ, NETLIFY="true", URL=""), self.assertRaisesRegex(ValueError, "HTTPS origin"):
            export.build(self.output)
        self.assertEqual((self.output / "index.html").read_bytes(), original)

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
        with self.assertRaisesRegex(ValueError, "SetPrism export"):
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
        preview = self.root / "docs/screenshots/setprism/sharing.png"
        preview.parent.mkdir(parents=True)
        preview.write_bytes(b"fixture")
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
                    "preview.png",
                    "robots.txt",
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

    def test_redirected_preview_is_rejected(self):
        resolve = Path.resolve

        def redirected(path):
            return self.root / "outside" if path.name == "sharing.png" else resolve(path)

        with patch.object(Path, "resolve", redirected), self.assertRaisesRegex(ValueError, "Linked social preview"):
            export.build(self.output)
        self.assertFalse(self.output.exists())
