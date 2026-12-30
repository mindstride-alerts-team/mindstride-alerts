"""Offline navigation, dashboard and event-cutoff checks."""

from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest
from openpyxl import Workbook
from streamlit.testing.v1 import AppTest

from mindstride.engine import chart_context, evaluate
from mindstride.models import CheckIn, Dataset, Patient
from mindstride.ui import navigation
from mindstride.ui.charts import activity, trend
from mindstride.ui.views import FILTERS, filtered, statistics

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture
def sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Provide two isolated histories and one patient without visits."""
    path = tmp_path / "fictional.xlsx"
    book = Workbook()
    book.active.title = "Read first"
    people = book.create_sheet("Patients")
    people.append(["Patient", "About them"])
    for key in "ABC":
        people.append([key, f"Context {key}"])
    sheet = book.create_sheet("Check-ins")
    sheet.append(["Patient", "Date", "Mood (1 to 5)", "Pain (0 to 10)", "Sleep (hours)", "Symptoms"])
    for day, mood, pain, sleep in [(1, 4, 1, 7), (2, None, 1, 7), (3, 4, 1, 7),
                                   (4, 4, None, 4), (6, 2, 1, 4), (7, 4, 1, 8)]:
        sheet.append(["A", date(2026, 1, day), mood, pain, sleep])
    for day in range(1, 4):
        sheet.append(["B", date(2026, 1, day), 4, 1, 7, "fainted" if day == 1 else None])
    book.create_sheet("Alerts")
    book.save(path)
    book.close()
    monkeypatch.setattr(navigation, "LOCAL", path)
    return path


def test_counts_and_search(sample: Path) -> None:
    results = evaluate(navigation.load_workbook_data(sample))
    assert statistics(results) == (3, 2, 0, 2)
    a, b, c = results
    assert filtered(results, " a ", FILTERS[1]) == [a]
    assert filtered(results, "", FILTERS[2]) == [c]
    assert filtered(results, "B", FILTERS[0]) == [b]
    assert statistics(()) == (0, 0, 0, 0)
    latest = CheckIn("x", "X", date(2026, 1, 1), None, None, None, "chest pain")
    assert statistics(evaluate(Dataset((Patient("X"),), (latest,)))) == (1, 1, 1, 1)
    events = list(a.events + b.events)
    days = [b.events[0].date, a.events[0].date]
    assert list(activity(events, days, False, False).data[0].y) == [1, 1]
    assert list(activity(events, days, True, True).data[0].y) == [1, 2]


def test_series_and_cutoff(sample: Path) -> None:
    a, b, _ = evaluate(navigation.load_workbook_data(sample))
    visits = tuple(c for c, _ in a.outcomes)
    pain = trend("Pain", visits, a.baseline, a.events)
    assert list(pain.data[0].y) == [1, 1, 1, None, None, 1, 1]
    assert pain.data[0].connectgaps is False and len(pain.data) == 1
    assert [s.y0 for s in pain.layout.shapes if s.name] == [1, 4]
    event, = a.events
    assert [h.code.value for h in event.hits] == ["MOOD", "SLEEP"]
    context = chart_context(a, event)
    sleep = trend("Sleep", context.history, context.baseline, (event,))
    assert [t.name for t in sleep.data] == ["Sleep", "Sleep support", "Alert trigger"]
    assert sleep.data[1].x == (date(2026, 1, 4),)
    assert sleep.data[2].x == (date(2026, 1, 6),)
    assert all(day <= event.date for trace in sleep.data for day in trace.x)
    early = chart_context(b, b.events[0])
    chart = trend("Mood", early.history, early.baseline, b.events)
    assert not any(s.name for s in chart.layout.shapes)
    assert chart.data[0].x == (date(2026, 1, 1),)
    assert early.baseline is None and b.baseline is not None


def test_offline_navigation(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    network = Mock(side_effect=AssertionError("Unexpected service call"))
    for target in ("mindstride.summaries.OpenAI", "smtplib.SMTP", "smtplib.SMTP_SSL"):
        monkeypatch.setattr(target, network)
    app = AppTest.from_file(APP).run(timeout=10)
    assert not app.exception and [m.value for m in app.metric] == ["3", "2", "0", "2"]
    app.button(key="nav-Patients").click().run()
    app.text_input[0].input("a").run()
    app.selectbox[0].select(FILTERS[1]).run()
    app.button(key="patient-A").click().run()
    assert not app.text_input and app.header[0].value == "Patient A"
    assert "Context A" in [t.value for t in app.text]
    assert "Context B" not in [t.value for t in app.text]
    next(b for b in app.button if b.label == "Explore pain").click().run()
    assert app.header[0].value == "Pain detail"
    app.radio(key="switch-Pain").set_value("Sleep").run()
    assert app.header[0].value == "Sleep detail"
    next(b for b in app.button if b.label == "Back to patient").click().run()
    next(b for b in app.button if b.label == "Back to patients").click().run()
    assert app.text_input[0].value == "a" and app.selectbox[0].value == FILTERS[1]
    app.button(key="nav-Alert center").click().run()
    assert any("2026-01-04" in x.value and "2026-01-06" in x.value for x in app.caption)
    next(b for b in app.button if "Emergency" in b.label).click().run()
    assert any("unavailable" in x.value for x in app.caption)
    app.button(key="nav-Delivery").click().run()
    assert next(b for b in app.button if b.label == "Send email").disabled
    app.radio(key="source").set_value("Upload").run()
    assert app.session_state["results"] == () and "patient" not in app.session_state
    assert "event" not in app.session_state and not app.exception
    network.assert_not_called()


@pytest.mark.parametrize("missing", [True, False])
def test_invalid_workbook(sample: Path, missing: bool) -> None:
    if missing:
        sample.unlink()
    else:
        sample.write_bytes(b"not a workbook")
    app = AppTest.from_file(APP).run()
    assert app.error and not app.exception and not app.metric
    assert app.header[0].value == "Load a workbook"


def test_replacement_clears_stale_event(sample: Path) -> None:
    app = AppTest.from_file(APP).run()
    app.radio(key="source").set_value("Upload").run()
    app.file_uploader[0].upload("fixture.xlsx", sample.read_bytes()).run()
    assert not app.exception and app.metric[0].value == "3"
    app.button(key="nav-Alert center").click().run()
    next(b for b in app.button if "Emergency" in b.label).click().run()
    assert "event" in app.session_state
    app.file_uploader[0].upload("broken.xlsx", b"invalid").run()
    assert app.error and not app.exception and app.session_state["results"] == ()
    assert "event" not in app.session_state
    app.radio(key="source").set_value("Local").run()
    assert not app.error and app.metric[0].value == "3"


def test_extreme_threshold_and_missing_baseline() -> None:
    from fractions import Fraction

    visits = tuple(CheckIn(str(n), "X", date(2026, 2, n), None, Fraction(10), Fraction(22))
                   for n in range(1, 5))
    result, = evaluate(Dataset((Patient("X"),), visits))
    pain = trend("Pain", visits, result.baseline, result.events)
    assert [(s.name, s.y0) for s in pain.layout.shapes if s.name] == [("Baseline", 10)]
    mood = trend("Mood", visits, result.baseline, result.events)
    assert all(v is None for v in mood.data[0].y)
    assert not any(s.name for s in mood.layout.shapes)
    sleep = trend("Sleep", visits, result.baseline, result.events)
    assert sleep.layout.yaxis.range[1] > 22
