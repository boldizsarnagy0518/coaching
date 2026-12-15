"""One repeatable eight-week spreadsheet. No journal records or credentials are used."""
import csv
from datetime import date, timedelta
from io import StringIO

ATHLETES = (
    "Nora Kovács", "Liam Byrne", "Emma Varga", "Adam Farkas", "Hannah Walsh",
    "Daniel Szabó", "Mia Nolan", "Jakub Nowak", "Sofia Costa", "Aron Tóth",
    "Clara Bell", "Finn O’Shea", "Zoe Nagy", "Leo Martin", "Eva Horváth",
    "Ethan Reid", "Lena Simon", "Hugo Silva", "Anna Kelly", "Max Bauer",
    "Iris Molnár", "Owen King", "Tara Quinn", "Noah Bakos", "Julia Fischer",
)
LIFTS = ("Squat", "Bench press", "Deadlift", "Paused squat")
HEADER = ("athlete_id", "athlete", "date", "lift", "set", "target_reps", "target_kg", "target_rpe",
          "status", "reps", "kg", "rpe")
FIRST_MONDAY = date(2026, 10, 19)
# Athlete index, session index, event. Rotate these cases across earlier weeks.
CASES = (
    (0, 0, "high"), (1, 2, "blank"), (2, 1, "partial"), (3, 3, "missed"), (4, 2, "low"),
    (5, 0, "blank"), (6, 3, "partial"), (7, 1, "high"), (8, 3, "incomplete"), (9, 0, "high"),
    (14, 3, "skipped"), (0, 3, "low"),
)


def _events(week):
    return {((index + (7 - week) * 3) % len(ATHLETES), day): event
            for index, day, event in CASES[:len(CASES) - (7 - week) % 4]}


def _result(event, number, kg, reps, target, variation):
    if event in ("skipped", "missed"):
        return event, "", "", ""
    if event == "blank" or (event == "incomplete" and number == 3):
        return "", "", "", ""
    if event == "partial" and number == 3:
        return "unfinished", "", "", ""
    if number == 2 and event in ("high", "low"):
        variation = 1.5 if event == "high" else -1
    return "done", reps, kg, target + variation


def sample_csv():
    """Emit in sheet order so physical spreadsheet row numbers remain stable."""
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(HEADER)
    for week in range(8):
        events = _events(week)
        for index, name in enumerate(ATHLETES):
            base = 125 + (index * 17 % 42) * 2.5
            for day, offset in enumerate((0, 2, 4, 5)):
                when = FIRST_MONDAY + timedelta(weeks=week, days=offset)
                scale = (1, 0.62, 1.18, 0.8)[day]
                step = (0, 1, 1, 3, 2, 4, 3, 5)[week]
                if index or day:
                    step += ((index + day) * week % 5) - 2
                top = round(base * scale / 2.5) * 2.5 + step * 2.5
                for number in (1, 2, 3):
                    reps, kg, target = (3, top, 8) if number == 1 else (5, top - 12.5, 7.5)
                    variation = 0 if number == 1 else ((index + week + number + day) % 3 - 1) / 2
                    result = _result(events.get((index, day)), number, kg, reps, target, variation)
                    writer.writerow((f"A{index + 1:02d}", name, when, LIFTS[day], number, reps, kg, target, *result))
    return output.getvalue()


if __name__ == "__main__":
    import sys

    sys.stdout.buffer.write(sample_csv().encode("utf-8"))
