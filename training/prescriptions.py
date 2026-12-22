"""Small, explicit vocabulary and deterministic load calculation shared with the CSV importer."""
import unicodedata
from decimal import ROUND_HALF_UP, Decimal

from django.db import models


class Exercise(models.TextChoices):
    SQUAT = "squat", "Guggolás"
    PAUSED_SQUAT = "paused_squat", "Szünetes guggolás"
    BENCH = "bench_press", "Fekvenyomás"
    PAUSED_BENCH = "paused_bench_press", "Szünetes fekvenyomás"
    DEADLIFT = "deadlift", "Felhúzás"
    SUMO = "sumo_deadlift", "Szumó felhúzás"


class Reference(models.TextChoices):
    ONE_RM = "1rm", "Egyismétléses maximum (1RM)"
    TRAINING_MAX = "tm", "Edzésmaximum (TM)"


def _key(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().replace("_", " ").split())


ALIASES = {_key(alias): code for code, title in Exercise.choices for alias in (code, title)}
ALIASES.update({"bench": Exercise.BENCH, "back squat": Exercise.SQUAT, "pause squat": Exercise.PAUSED_SQUAT})


def exercise_code(label):
    """Unrecognised manual variants retain their original label and no inferred identity."""
    return ALIASES.get(_key(label), "")


def names_exercise(query, label, code):
    """Match a search by label, code or Hungarian name, including variants such as paused squat.

    Sets saved before codes existed have none, so it is derived here from an exactly known label.
    Compared in Python, because SQLite ignores case only for ASCII letters.
    """
    code = code or exercise_code(label)
    title = Exercise(code).label if code else ""
    return (any(_key(query) in _key(name) for name in (label, code, title))
        or bool(code) and exercise_code(query) == code)


def percentage_load(percent, reference_kg):
    return (percent * reference_kg / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
