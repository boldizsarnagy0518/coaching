"""Parse one immutable block without ORM queries, writes, network calls or implicit locale rules."""
import csv
import hashlib
import io
import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal

from training.prescriptions import Reference, exercise_code, percentage_load
from training.transfers import MAX_BYTES, MAX_ROWS

VERSION = "block-csv-v1"
HEADER = ("block", "session", "date", "set_no", "exercise", "planned_reps", "planned_kg", "target_rpe",
          "target_rir", "percent", "reference", "reference_kg", "actual_reps", "actual_kg", "actual_rpe", "notes")


@dataclass(frozen=True)
class Row:
    line: int
    block: str
    session: str
    day: date
    set_no: int
    exercise: str
    code: str
    planned_reps: int
    planned_kg: Decimal
    target_rpe: Decimal | None
    target_rir: Decimal | None
    percent: Decimal | None
    reference: str
    reference_kg: Decimal | None
    actual_reps: int | None
    actual_kg: Decimal | None
    actual_rpe: Decimal | None
    notes: str


@dataclass(frozen=True)
class Report:
    raw_digest: str
    rows: tuple[Row, ...]
    errors: tuple[str, ...]

    @property
    def digest(self):
        if self.errors:
            raise ValueError("Invalid input has no normalized digest.")
        records = []
        for row in self.rows:
            fields = asdict(row)
            # Original line numbers and equivalent spellings belong to provenance only.
            del fields["line"], fields["exercise"]
            records.append(fields)
        data = json.dumps([VERSION, records], default=str, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(data.encode()).hexdigest()


def _number(fields, name, minimum, maximum, places=0, optional=False):
    value = fields[name]
    if not value and optional:
        return None
    pattern = r"[0-9]{1,6}" + (rf"(?:\.[0-9]{{1,{places}}})?" if places else "")
    if not re.fullmatch(pattern, value) or not minimum <= Decimal(value) <= maximum:
        raise ValueError(f"{name} · {minimum} és {maximum} közötti érték kell, legfeljebb {places} tizedesjeggyel")
    return Decimal(value).quantize(Decimal(1).scaleb(-places)) if places else int(value)


def _parse(line, cells):
    if len(cells) != len(HEADER):
        raise ValueError("hibás oszlopszám")
    if any("\n" in cell or "\r" in cell or "\x00" in cell for cell in cells):
        raise ValueError("többsoros vagy hibás mező")
    data = {key: unicodedata.normalize("NFC", value.strip()) for key, value in zip(HEADER, cells, strict=True)}
    for key in ("block", "session"):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}", data[key]):
            raise ValueError(f"{key} · hibás azonosító")
    try:
        day = date.fromisoformat(data["date"])
        if day.isoformat() != data["date"]:
            raise ValueError
    except ValueError as exc:
        raise ValueError("date · ÉÉÉÉ-HH-NN formátumú dátum kell") from exc
    label = " ".join(data["exercise"].split())
    code = exercise_code(label)
    if not code or len(label) > 120:
        raise ValueError("exercise · ismeretlen gyakorlat")
    kg_max = Decimal("9999.99")
    percent = _number(data, "percent", Decimal("0.01"), Decimal("999.99"), 2, True)
    kind = data["reference"].lower()
    ref = _number(data, "reference_kg", Decimal("0.01"), kg_max, 2, True)
    weight = _number(data, "planned_kg", 0, kg_max, 2, True)
    if percent or kind or ref:
        if not percent or kind not in Reference.values or not ref:
            raise ValueError("percent, reference, reference_kg · hiányos vagy hibás százalékos előírás")
        calculated = percentage_load(percent, ref)
        if calculated > kg_max or (weight is not None and weight != calculated):
            raise ValueError("planned_kg · eltérő vagy túl nagy számított súly")
        weight = calculated
    if weight is None:
        raise ValueError("planned_kg · hiányzó előírás")
    reps = _number(data, "actual_reps", 0, 100, optional=True)
    actual = _number(data, "actual_kg", 0, kg_max, 2, True)
    rpe = _number(data, "actual_rpe", 1, 10, 1, True)
    if (reps is None) != (actual is None) or (reps is None and (rpe or data["notes"])):
        raise ValueError("actual_reps, actual_kg · a teljesítéshez mindkét adat kell")
    if len(data["notes"]) > 500:
        raise ValueError("notes · legfeljebb 500 karakter")
    return Row(line, data["block"], data["session"], day, _number(data, "set_no", 1, 9999),
        label, code, _number(data, "planned_reps", 1, 100), weight, _number(data, "target_rpe", 1, 10, 1, True),
        _number(data, "target_rir", 0, 10, 1, True), percent, kind, ref, reps, actual, rpe, data["notes"])


def validate(raw):
    """Collect one issue per rejected row, without copying private cell contents into reports."""
    digest = hashlib.sha256(raw).hexdigest()
    if len(raw) > MAX_BYTES:
        return Report(digest, (), ("A fájl túl nagy.",))
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return Report(digest, (), ("UTF-8 kódolás szükséges.",))
    reader = csv.reader(io.StringIO(content, newline=""), strict=True)
    rows, errors, seen, days = [], [], {}, {}
    try:
        if tuple(next(reader, [])) != HEADER:
            return Report(digest, (), ("1. sor · hibás fejléc",))
        for index, cells in enumerate(reader, 1):
            if index > MAX_ROWS:
                errors.append(f"Legfeljebb {MAX_ROWS} adatsor olvasható be.")
                break
            try:
                row = _parse(reader.line_num, cells)
                if rows and rows[0].block != row.block:
                    raise ValueError("block · egy fájlban egy blokk lehet")
                key = (row.session, row.set_no)
                if key in seen:
                    raise ValueError(f"session, set_no · ismétlődés, első előfordulás a(z) {seen[key]}. sorban")
                if days.setdefault(row.session, row.day) != row.day:
                    raise ValueError("session, date · eltérő dátum ugyanahhoz az edzéshez")
                seen[key] = row.line
                rows.append(row)
            except ValueError as exc:
                errors.append(f"{reader.line_num}. sor · {exc}")
    except csv.Error:
        errors.append(f"{reader.line_num}. sor · hibás CSV")
    if not rows and not errors:
        errors.append("Nincs adatsor.")
    rows.sort(key=lambda row: (row.day, row.session, row.set_no))
    return Report(digest, tuple(rows), tuple(errors))
