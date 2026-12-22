"""Validate a local v1 block by default. Applying it requires a scoped destination."""
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from training import plan_changes
from training.ingestion import csv_v1
from training.models import Athlete


class Command(BaseCommand):
    help = "Helyi edzésblokk ellenőrzése. Mentés csak az --apply kapcsolóval."

    def add_arguments(self, parser):
        parser.add_argument("file", type=Path)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--coach-id", type=int)
        parser.add_argument("--athlete-id", type=int)

    def handle(self, *args, **options):
        try:
            with options["file"].open("rb") as stream:
                raw = stream.read(csv_v1.MAX_BYTES + 1)
        except OSError as exc:
            raise CommandError("A helyi CSV nem olvasható.") from exc
        if not options["apply"]:
            report = csv_v1.validate(raw)
            if report.errors:
                raise CommandError("\n".join(report.errors))
            logged = sum(row.actual_reps is not None for row in report.rows)
            sessions = len({row.session for row in report.rows})
            # Keep machine-readable summaries safe on redirected Windows consoles.
            self.stdout.write(f"{csv_v1.VERSION} mode=validate sessions={sessions} sets={len(report.rows)} "
                f"logged={logged} missing={len(report.rows) - logged}")
            return
        if not options["coach_id"] or not options["athlete_id"]:
            raise CommandError("Mentéshez --coach-id és --athlete-id szükséges.")
        try:
            coach = get_user_model().objects.get(pk=options["coach_id"], is_active=True)
            athlete = Athlete.objects.get(pk=options["athlete_id"], coach=coach)
            source, created = plan_changes.import_block(coach, athlete, raw)
        except (get_user_model().DoesNotExist, Athlete.DoesNotExist, PermissionError) as exc:
            raise CommandError("Érvénytelen edző vagy sportoló.") from exc
        except plan_changes.PlanChangeError as exc:
            raise CommandError(str(exc)) from exc
        status = "created" if created else "replayed"
        self.stdout.write(f"status={status} import={source.pk} plan={source.plan_id} sets={source.rows.count()}")
