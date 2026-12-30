"""Synthetic Excel fixtures and optional local sample regression."""

from datetime import date, datetime
from fractions import Fraction
from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook

from mindstride.ingestion import IngestionError, load_workbook_data
from mindstride.models import Patient


@pytest.fixture
def book() -> Workbook:
    """Create an intentionally unsorted miniature workbook."""
    workbook = Workbook()
    workbook.active.title = "Read first"
    patients = workbook.create_sheet("Patients")
    patients.append(["Patient", "About them"])
    patients.append(["002", None])
    patients.append(["001", "  Original context  "])
    visits = workbook.create_sheet("Check-ins")
    visits.append(["Patient", "Date", "Mood (1 to 5)", "Pain (0 to 10)",
                   "Sleep (hours)", "Symptoms"])
    visits.append(["002", "2025-01-02", 1, 10, 24, None])
    visits.append(["001", "2025-01-03", None, 0, 0, "  Unchanged text  "])
    visits.append(["001", datetime(2025, 1, 1), 5, None, 7.1, None])
    visits.append([None] * 6)
    workbook.create_sheet("Alerts").append(["Ignored reference material"])
    return workbook


def _upload(book: Workbook) -> BytesIO:
    stream = BytesIO()
    book.save(stream)
    return stream


def test_round_trip(book: Workbook, tmp_path: Path) -> None:
    stream = _upload(book)
    original = stream.getvalue()
    path = tmp_path / "sample.xlsx"
    path.write_bytes(original)
    result = load_workbook_data(path)
    assert result == load_workbook_data(stream) == load_workbook_data(stream)
    assert stream.tell() == len(original)
    assert path.read_bytes() == original == stream.getvalue()
    assert result.patients == (
        Patient("001", (("About them", "  Original context  "),)), Patient("002")
    )
    first, third, other = result.checkins
    assert [c.checkin_id for c in result.checkins] == [
        "001:2025-01-01", "001:2025-01-03", "002:2025-01-02"
    ]
    assert first.date == date(2025, 1, 1) and third.date == date(2025, 1, 3)
    assert (first.mood, first.pain, first.sleep_hours) == (5, None, Fraction(71, 10))
    assert first.symptoms == ""
    assert third.symptoms == "  Unchanged text  "
    assert (third.mood, third.pain, third.sleep_hours) == (None, 0, 0)
    assert (other.mood, other.pain, other.sleep_hours) == (1, 10, 24)


@pytest.mark.parametrize("name", ["Read first", "Patients", "Check-ins", "Alerts"])
def test_missing_sheet(book: Workbook, name: str) -> None:
    del book[name]
    with pytest.raises(IngestionError, match=name):
        load_workbook_data(_upload(book))


@pytest.mark.parametrize("name", ["Patients", "Check-ins"])
def test_empty_sheet(book: Workbook, name: str) -> None:
    book[name].delete_rows(2, 10)
    with pytest.raises(IngestionError, match=name):
        load_workbook_data(_upload(book))


@pytest.mark.parametrize(("sheet", "cell", "value", "message"), [
    ("Patients", "B1", None, "headers"),
    ("Patients", "B1", "Patient", "headers"),
    ("Check-ins", "B1", "Day", "headers"),
    ("Check-ins", "G2", "extra", "unexpected column"),
    ("Patients", "A3", "002", "duplicate"),
    ("Patients", "A3", None, "Patient"),
    ("Patients", "A2", 123, "Patient"),
    ("Patients", "A2", True, "Patient"),
    ("Patients", "B3", "=1+1", "About them"),
    ("Check-ins", "A2", "missing", "unknown"),
    ("Check-ins", "A2", "  ", "Patient"),
    ("Check-ins", "B4", "2025-01-03", "duplicate"),
    ("Check-ins", "B2", "2025-02-29", "Date"),
    ("Check-ins", "B2", None, "Date"),
    ("Check-ins", "B2", 123, "Date"),
    ("Check-ins", "C2", True, "Mood"),
    ("Check-ins", "C2", 0, "Mood"),
    ("Check-ins", "C2", 6, "Mood"),
    ("Check-ins", "D2", -1, "Pain"),
    ("Check-ins", "D2", 11, "Pain"),
    ("Check-ins", "D2", "NaN", "Pain"),
    ("Check-ins", "D2", "#VALUE!", "Pain"),
    ("Check-ins", "E2", "Infinity", "Sleep"),
    ("Check-ins", "E2", "invalid", "Sleep"),
    ("Check-ins", "E2", -0.1, "Sleep"),
    ("Check-ins", "E2", 24.1, "Sleep"),
    ("Check-ins", "F2", 42, "Symptoms"),
])
def test_invalid_cell(book: Workbook, sheet: str, cell: str, value: object, message: str) -> None:
    book[sheet][cell] = value
    with pytest.raises(IngestionError, match=f"{sheet} row {cell[1]}.*{message}") as error:
        load_workbook_data(_upload(book))
    assert "Original context" not in str(error.value)


def test_missing_sleep_and_decimal_text(book: Workbook) -> None:
    book["Check-ins"]["E2"] = None
    book["Check-ins"]["D2"] = "0.125"
    visit = load_workbook_data(_upload(book)).checkins[-1]
    assert visit.sleep_hours is None and visit.pain == Fraction(1, 8)


def test_bad_sources(tmp_path: Path) -> None:
    closed = BytesIO()
    closed.close()
    for source in (tmp_path / "absent.xlsx", tmp_path, BytesIO(b"invalid"), closed):
        with pytest.raises(IngestionError):
            load_workbook_data(source)


def test_official_workbook() -> None:
    path = Path(__file__).resolve().parents[1] / "data" / "Project 5 sample data.xlsx"
    if not path.exists():
        pytest.skip("Local official workbook unavailable")
    data = load_workbook_data(path)
    patients = {p.patient_id for p in data.patients}
    assert len(patients) == len(data.patients) == 10
    visits = {(c.patient_id, c.date): c for c in data.checkins}
    assert len(visits) == len(data.checkins) == 69
    assert all(patient in patients for patient, _ in visits)
    assert {day for _, day in visits} == {date(2026, 12, n) for n in range(1, 8)}
    assert ("P008", date(2026, 12, 5)) not in visits
    assert visits["P007", date(2026, 12, 5)].pain is None
    assert visits["P009", date(2026, 12, 2)].mood is None
    assert sum(c.pain is None for c in data.checkins) == 1
    assert sum(c.mood is None for c in data.checkins) == 1
    assert all(c.sleep_hours is not None for c in data.checkins)
