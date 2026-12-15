"""Read-only public demo route. Never resolve a journal athlete or session."""
from functools import lru_cache

from django.shortcuts import render
from django.views.decorators.http import require_safe

from .dataset import sample_csv

fixture = lru_cache(maxsize=1)(sample_csv)


@require_safe
def review(request):
    return render(request, "demo/review.html", {"sheet": fixture()})
