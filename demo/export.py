"""Build the public example using only its template, synthetic data and allowlisted assets."""

import argparse
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from django.template import Context, Engine, Library

from .dataset import sample_csv

DEMO = Path(__file__).resolve().parent
DEFAULT_OUTPUT = DEMO.parent / "dist" / "setline"
ASSETS = (
    "mark.svg", "review.css", "review.js", "metrics.js", "visuals.js",
    "fonts/barlow-condensed-latin-700-normal.woff2",
    "fonts/geist-latin-wght-normal.woff2",
    "fonts/geist-latin-ext-wght-normal.woff2",
    "fonts/LICENSE-Barlow.txt", "fonts/LICENSE-Geist.txt",
)


def public_origin(site_url=None):
    """Use the production address for sharing, never a per-deploy preview or request Host."""
    if site_url is None:
        if os.environ.get("NETLIFY") != "true":
            return ""
        site_url = os.environ.get("URL", "")
    if not re.fullmatch(r"https://(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}/?", site_url, re.I):
        raise ValueError("Expected a public HTTPS origin with no path, credentials or parameters.")
    return site_url.rstrip("/") + "/"


def _bundle(origin):
    assets = DEMO / "static" / "demo"
    files = [assets / name for name in ASSETS]
    bundle = {}
    for path in files:
        if path.resolve() != path:
            raise ValueError(f"Linked asset is not allowed: {path.name}")
        bundle[path.relative_to(DEMO).as_posix()] = path.read_bytes()

    preview = DEMO.parent / "docs" / "screenshots" / "setline" / "weekly-dark.png"
    if preview.resolve() != preview:
        raise ValueError("Linked social preview is not allowed.")
    bundle["preview.png"] = preview.read_bytes()
    bundle["robots.txt"] = b"User-agent: *\nAllow: /\n"

    # This engine has no project settings, request context, ORM or private static file finders.
    engine = Engine(dirs=[DEMO / "templates"])
    static_tags = Library()

    @static_tags.simple_tag
    def static(name):
        if f"static/{name}" not in bundle:
            raise ValueError(f"Unknown demo asset: {name}")
        return f"./static/{name}"

    engine.template_libraries["static"] = static_tags
    context = Context({"sheet": sample_csv(), "origin": origin}, use_l10n=False, use_tz=False)
    html = engine.get_template("demo/review.html").render(context)
    bundle["index.html"] = html.encode("utf-8")
    return bundle


def build(output=DEFAULT_OUTPUT, *, site_url=None):
    """Replace only known output files. Refuse mixed directories and filesystem redirects."""
    bundle = _bundle(public_origin(site_url))
    output = Path(output).absolute()
    allowed = {output / name for name in bundle}
    directories = {output, *(path.parent for path in allowed), output / "static"}
    if output.resolve() != output:
        raise ValueError("Choose a direct, dedicated output path without links or parent traversal.")
    for path in (output, *output.rglob("*")):
        if (
            path.is_symlink()
            or path.is_junction()
            or (path.exists() and path not in (directories if path.is_dir() else allowed))
        ):
            raise ValueError(f"Use an empty, dedicated export directory. Unexpected path: {path}")
    if output.exists() and any(output.iterdir()):
        page = output / "index.html"
        if not page.is_file() or b"./static/demo/review.js" not in page.read_bytes():
            raise ValueError("Existing files do not appear to be a Setline export.")

    output.parent.mkdir(parents=True, exist_ok=True)
    # Write all bytes before replacing any previous assets. Publish the HTML last.
    with TemporaryDirectory(dir=output.parent) as temp:
        for name, data in bundle.items():
            path = Path(temp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        for name in bundle:
            target = output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            (Path(temp) / name).replace(target)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--site-url", help="Canonical HTTPS origin. Uses Netlify's URL on a hosted build.")
    args = parser.parse_args()
    print(build(args.output, site_url=args.site_url))
