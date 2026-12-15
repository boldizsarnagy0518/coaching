"""Build the public example using only its template, synthetic data and allowlisted assets."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from django.template import Context, Engine, Library

from .dataset import sample_csv

DEMO = Path(__file__).resolve().parent
DEFAULT_OUTPUT = DEMO.parent / ".local" / "setline-static"
ASSETS = ("mark.svg", "review.css", "review.js", "metrics.js", "visuals.js")


def _bundle():
    assets = DEMO / "static" / "demo"
    files = [assets / name for name in ASSETS]
    fonts = assets / "fonts"
    if fonts.is_dir():
        files.extend(
            path
            for path in fonts.iterdir()
            if path.suffix.lower() in {".woff", ".woff2"}
            or (path.stem.lower().startswith(("ofl", "license")) and path.suffix.lower() == ".txt")
        )
    bundle = {}
    for path in files:
        if path.resolve() != path:
            raise ValueError(f"Linked asset is not allowed: {path.name}")
        bundle[path.relative_to(DEMO).as_posix()] = path.read_bytes()

    # This engine has no project settings, request context, ORM or private static file finders.
    engine = Engine(dirs=[DEMO / "templates"])
    static_tags = Library()

    @static_tags.simple_tag
    def static(name):
        if f"static/{name}" not in bundle:
            raise ValueError(f"Unknown demo asset: {name}")
        return f"./static/{name}"

    engine.template_libraries["static"] = static_tags
    context = Context({"sheet": sample_csv()}, use_l10n=False, use_tz=False)
    html = engine.get_template("demo/review.html").render(context)
    bundle["index.html"] = html.encode("utf-8")
    return bundle


def build(output=DEFAULT_OUTPUT):
    """Replace only known output files. Refuse mixed directories and filesystem redirects."""
    bundle = _bundle()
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
    print(build(parser.parse_args().output))
