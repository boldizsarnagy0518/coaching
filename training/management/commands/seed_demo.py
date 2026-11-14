from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from memory import services
from memory.models import MemorySource
from training.models import Athlete, PlannedSet, TrainingPlan, TrainingSession


class Command(BaseCommand):
    help = "Create synthetic training and memory examples for an existing coach; never changes credentials."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--weeks", type=int, default=0,
            help="Also create this many future weeks of three sessions (Mon/Wed/Fri), e.g. for the MCP trial.")

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            coach = get_user_model().objects.get(username=options["username"])
        except get_user_model().DoesNotExist as exc:
            raise CommandError("Create the user first: python manage.py createsuperuser") from exc
        athlete, _ = Athlete.objects.get_or_create(coach=coach, name="Demó sportoló · szintetikus")
        plan, _ = TrainingPlan.objects.get_or_create(athlete=athlete, title="Demó alapozó blokk")
        today = timezone.localdate()
        sessions = [
            ("A nap · erőalap", today, [("Szünetes fekvenyomás", 5, 60), ("Szünetes fekvenyomás", 5, 60),
                ("Guggolás", 5, 80)]),
            ("B nap · felhúzás", today + timedelta(days=3), [("Felhúzás", 3, 110), ("Felhúzás", 3, 110),
                ("Evezés", 8, 50)]),
        ]
        if not 0 <= options["weeks"] <= 8:
            raise CommandError("--weeks must be between 0 and 8.")
        next_monday = today + timedelta(days=7 - today.weekday())
        pattern = [("A nap · guggolás", 0, [("Guggolás", 5, 100), ("Guggolás", 5, 100), ("Szünetes fekvenyomás", 6, 62.5)]),
            ("B nap · felhúzás", 2, [("Felhúzás", 3, 120), ("Felhúzás", 3, 120), ("Evezés", 8, 50)]),
            ("C nap · fekvenyomás", 4, [("Érintéses fekvenyomás", 5, 70), ("Érintéses fekvenyomás", 5, 70),
                ("Guggolás", 3, 110)])]
        for week in range(options["weeks"]):
            for title, offset, sets in pattern:
                sessions.append((f"{week + 1}. hét · {title}", next_monday + timedelta(days=7 * week + offset), sets))
        for title, scheduled, sets in sessions:
            session, created = TrainingSession.objects.get_or_create(plan=plan, title=title,
                defaults={"scheduled_date": scheduled})
            if created:  # re-running must not change a demo session already in use
                PlannedSet.objects.bulk_create([PlannedSet(session=session, exercise=exercise, reps=reps,
                    weight_kg=weight) for exercise, reps, weight in sets])
        if not athlete.memories.exists():
            services.create_memory(coach, athlete, services.MemoryInput("technique",
                "Guggolásnál a jobb térd befelé dől nehéz sorozatokon", exercise="Guggolás"), MemorySource.COACH)
            services.create_memory(coach, athlete, services.MemoryInput("preference",
                "Hétköznap csak reggel tud edzeni", reason="Ütemezési javaslatoknál számít"),
                MemorySource.AI_PROPOSAL)
        # Command output stays ASCII: a cp1252 console cannot print Hungarian letters such as "ő".
        self.stdout.write(self.style.SUCCESS("Synthetic demo data ready; existing data was not changed."))
