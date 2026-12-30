"""Convert local Excel workbooks into validated, ordered domain records."""

import re
from collections.abc import Iterator
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from io import BytesIO
from os import PathLike
from pathlib import Path
from typing import BinaryIO
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.worksheet import Worksheet

from .models import CheckIn, Dataset, Measurement, Patient

PATIENT_COLUMNS = ("Patient", "About them")
CHECKIN_COLUMNS = (
    "Patient", "Date", "Mood (1 to 5)", "Pain (0 to 10)", "Sleep (hours)", "Symptoms"
)


class IngestionError(ValueError):
    """Workbook or field validation failure safe to display without row contents."""


def _rows(sheet: Worksheet, columns: tuple[str, ...]) -> Iterator[tuple[int, list]]:
    rows = iter(sheet.iter_rows())
    header = [cell.value for cell in next(rows, ())]
    while header and header[-1] is None:
        header.pop()
    if header != list(columns):
        raise IngestionError(f"{sheet.title} row 1: expected headers {', '.join(columns)}")
    found = False
    for number, cells in enumerate(rows, 2):
        if all(cell.value is None for cell in cells):
            continue
        for index, cell in enumerate(cells):
            if cell.value is None:
                continue
            if index >= len(columns):
                raise IngestionError(f"{sheet.title} row {number}: unexpected column {index + 1}")
            if cell.data_type in {"f", "e"}:
                raise IngestionError(
                    f"{sheet.title} row {number}, {columns[index]}: formula or Excel error"
                )
        found = True
        yield number, [cell.value for cell in cells[:len(columns)]]
    if not found:
        raise IngestionError(f"{sheet.title}: expected at least one data row")


def _identifier(value: object, location: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise IngestionError(f"{location}, Patient: expected a nonblank text identifier")
    return value.strip()


def _text(value: object, location: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise IngestionError(f"{location}: expected text")
    return value


def _patients(sheet: Worksheet) -> dict[str, Patient]:
    patients = {}
    for number, (raw_id, context) in _rows(sheet, PATIENT_COLUMNS):
        location = f"Patients row {number}"
        identifier = _identifier(raw_id, location)
        if identifier in patients:
            raise IngestionError(f"{location}, Patient: duplicate identifier")
        about = _text(context, f"{location}, About them")
        patients[identifier] = Patient(identifier, (("About them", about),) if about else ())
    return patients


def _day(value: object, location: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise IngestionError(f"{location}, Date: expected YYYY-MM-DD or an Excel date")


def _measurement(value: object, location: str, low: int, high: int) -> Measurement:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    # Parse the decimal rendering, never the float's exact binary expansion.
    text = str(value).strip()
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise IngestionError(f"{location}: expected a decimal number") from None
    # Bound denominator growth from exponent notation to Excel's cell text limit.
    if not number.is_finite() or "_" in text or number.as_tuple().exponent < -32767:
        raise IngestionError(f"{location}: expected a finite Excel decimal")
    if not low <= number <= high:
        raise IngestionError(f"{location}: expected a value from {low} to {high}")
    return Fraction(number)


def _checkins(sheet: Worksheet, patients: dict[str, Patient]) -> tuple[CheckIn, ...]:
    records = {}
    for number, row in _rows(sheet, CHECKIN_COLUMNS):
        location = f"Check-ins row {number}"
        identifier = _identifier(row[0], location)
        if identifier not in patients:
            raise IngestionError(f"{location}, Patient: unknown identifier")
        day = _day(row[1], location)
        key = (identifier, day)
        if key in records:
            raise IngestionError(f"{location}, Patient and Date: duplicate check-in")
        records[key] = CheckIn(
            checkin_id=f"{identifier}:{day.isoformat()}",
            patient_id=identifier,
            date=day,
            mood=_measurement(row[2], f"{location}, Mood", 1, 5),
            pain=_measurement(row[3], f"{location}, Pain", 0, 10),
            sleep_hours=_measurement(row[4], f"{location}, Sleep", 0, 24),
            symptoms=_text(row[5], f"{location}, Symptoms"),
        )
    return tuple(records[key] for key in sorted(records))


def _read_source(source: str | PathLike[str] | BinaryIO) -> bytes:
    if isinstance(source, (str, PathLike)):
        return Path(source).read_bytes()
    position = source.tell()
    try:
        source.seek(0)
        return source.read()
    finally:
        source.seek(position)


def load_workbook_data(source: str | PathLike[str] | BinaryIO) -> Dataset:
    """Read an XLSX path or seekable binary upload without consuming the caller's stream.

    Require the four template sheets and ordered source headers. Return patients
    by text ID and visits by patient then date. Raise IngestionError on failure.
    """
    try:
        with BytesIO(_read_source(source)) as stream, closing(load_workbook(stream)) as book:
            for name in ("Read first", "Patients", "Check-ins", "Alerts"):
                if name not in book.sheetnames:
                    raise IngestionError(f"Missing worksheet: {name}")
            patients = _patients(book["Patients"])
            visits = _checkins(book["Check-ins"], patients)
            return Dataset(tuple(patients[key] for key in sorted(patients)), visits)
    except IngestionError:
        raise
    except FileNotFoundError:
        raise IngestionError("Workbook not found. Check the local path.") from None
    except (BadZipFile, InvalidFileException, ParseError, OSError, ValueError,
            KeyError, TypeError, IndexError, OverflowError, SyntaxError):
        raise IngestionError("Cannot read workbook. Supply a valid XLSX file.") from None
