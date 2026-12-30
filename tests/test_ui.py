"""Offline navigation, dashboard and event-cutoff checks."""

from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest
from openai import OpenAIError
from openpyxl import Workbook, load_workbook
from streamlit.testing.v1 import AppTest

from mindstride import summaries
from mindstride.config import Config
from mindstride.engine import chart_context, evaluate
from mindstride.models import AlertEvent, CheckIn, Dataset, Patient, SummaryResult, SummarySource
from mindstride.ui import navigation
from mindstride.ui.charts import activity, combined, trend
from mindstride.ui.views import FILTERS, filtered, history_rows, statistics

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
    assert not app.exception and [app.button(key=f"kpi-{i}").label.split("**")[1] for i in range(4)] == ["3", "2", "0", "2"]
    app.button(key="nav-Patients").click().run()
    app.text_input[0].input("a").run()
    app.selectbox[0].select(FILTERS[1]).run()
    app.button(key="patient-A").click().run()
    assert not app.text_input and app.header[0].value == "Patient A"
    assert "Context A" in [t.value for t in app.text]
    assert "Context B" not in [t.value for t in app.text]
    app.button(key="explore-Pain").click().run()
    assert app.header[0].value == "Pain detail"
    app.radio(key="switch-Pain").set_value("Sleep").run()
    assert app.header[0].value == "Sleep detail"
    next(b for b in app.button if b.label == "Back to patient").click().run()
    next(b for b in app.button if b.label == "Back to patients").click().run()
    assert app.text_input[0].value == "a" and app.selectbox[0].value == FILTERS[1]
    app.button(key="nav-Alert center").click().run()
    next(b for b in app.button if "Mood + Sleep" in b.label).click().run()
    assert any("2026-01-04" in x.value and "2026-01-06" in x.value for x in app.caption)
    app.button(key="back").click().run()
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
    assert not app.exception and "**3**" in app.button(key="kpi-0").label
    app.button(key="nav-Alert center").click().run()
    next(b for b in app.button if "Emergency" in b.label).click().run()
    assert "event" in app.session_state
    app.file_uploader[0].upload("broken.xlsx", b"invalid").run()
    assert app.error and not app.exception and app.session_state["results"] == ()
    assert "event" not in app.session_state
    app.radio(key="source").set_value("Local").run()
    assert not app.error and "**3**" in app.button(key="kpi-0").label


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


def test_shared_dates_independent_scales(sample: Path) -> None:
    result = evaluate(navigation.load_workbook_data(sample))[0]
    visits = tuple(v for v, _ in result.outcomes)
    fig = combined(visits, result.baseline, result.events)
    assert fig.layout.xaxis.matches == fig.layout.xaxis2.matches == "x3"
    axes = (fig.layout.yaxis, fig.layout.yaxis2, fig.layout.yaxis3)
    assert len({axis.range for axis in axes}) == 3
    assert [axis.title.text for axis in axes] == ["Points", "Points", "Hours"]
    assert {s.yref for s in fig.layout.shapes if s.type == "rect"} == {
        "y domain", "y2 domain", "y3 domain"
    }
    assert len([s for s in fig.layout.shapes if s.name == "Threshold"]) == 3
    assert [t.yaxis for t in fig.data if t.name == "Alert trigger"] == ["y", "y3"]
    assert next(t for t in fig.data if t.name == "Sleep support").x == (date(2026, 1, 4),)
    assert all(t.y[4] is None and not t.connectgaps for t in fig.data if t.mode == "lines+markers")


def test_history_and_patient_routes(sample: Path) -> None:
    result = evaluate(navigation.load_workbook_data(sample))[0]
    rows = history_rows(result)
    assert rows[1]["Mood"] == "Missing" and rows[3]["Pain"] == "Missing"
    assert rows[4]["Triggered rules"] == "Mood + Sleep"
    assert len(rows) == 6 and "2026-01-05" not in [r["Date"] for r in rows]
    app = AppTest.from_file(APP).run()
    app.button(key="kpi-1").click().run()
    assert app.selectbox[0].value == FILTERS[1]
    app.button(key="patient-A").click().run()
    assert app.dataframe and any(x.value == "Check-in history" for x in app.subheader)
    next(b for b in app.button if b.label == "Combined trends").click().run()
    assert app.header[0].value == "Combined trends" and not app.exception
    app.button(key="back").click().run()
    next(b for b in app.button if (b.key or "").startswith("timeline")).click().run()
    assert app.header[0].value.startswith("Alert details")
    for title in ("Patient A", "Patients", "Overview"):
        app.button(key="back").click().run()
        assert app.header[0].value == title
    app.button(key="kpi-2").click().run()
    assert not any(b.key and b.key.startswith("patient-") for b in app.button)


def test_event_filters_and_nested_back(sample: Path) -> None:
    app = AppTest.from_file(APP).run()
    app.button(key="rule-Sleep").click().run()
    assert app.selectbox(key="event-rule").value == "Sleep"
    app.selectbox(key="event-rule").select("All rules").run()
    app.selectbox(key="order").select("Emergency first").run()
    assert "Emergency" in next(b.label for b in app.button if (b.key or "").startswith("events"))
    app.text_input(key="event-query").input("mood").run()
    next(b for b in app.button if "Mood + Sleep" in b.label).click().run()
    assert any(h.value == "Why this alert was triggered" for h in app.subheader)
    assert len(app.metric) == 6
    assert any("2026-01-05" in c.value for c in app.caption)
    app.button(key="event-patient").click().run()
    assert app.header[0].value == "Patient A"
    app.button(key="back").click().run()
    assert app.header[0].value.startswith("Alert details")
    app.button(key="back").click().run()
    assert app.text_input(key="event-query").value == "mood"
    assert app.selectbox(key="order").value == "Emergency first"
    app.button(key="back").click().run()
    next(b for b in app.button if (b.key or "").startswith("recent")).click().run()
    app.button(key="back").click().run()
    assert app.header[0].value == "Overview"


@pytest.mark.skipif(not navigation.LOCAL.exists(), reason="Local workbook unavailable")
def test_official_details() -> None:
    data = navigation.load_workbook_data(navigation.LOCAL)
    results = evaluate(data)
    assert statistics(results) == (10, 6, 0, 8)
    assert len(data.checkins) == 69 and len(filtered(results, "", FILTERS[2])) == 4
    assert sum(len(e.hits) for r in results for e in r.events) == 9
    app = AppTest.from_file(APP).run(timeout=10)
    app.button(key="nav-Alert center").click().run()
    for patient, day in [("P005", 5), ("P008", 6), ("P010", 2)]:
        result = next(r for r in results if r.patient_id == patient)
        event = next(e for e in result.events if e.date.day == day)
        app.button(key="events" + event.event_id).click().run()
        assert not app.exception
        captions = " ".join(c.value for c in app.caption)
        if patient == "P005":
            assert len(app.metric) == 6 and app.radio[0].options == ["Together", "Mood", "Sleep"]
            assert "2026-12-06" not in captions
        elif patient == "P008":
            assert all(f"2026-12-0{n}" in captions for n in (4, 5, 6))
        else:
            assert event.checkin.symptoms in [t.value for t in app.text]
            assert "fainted" in app.error[0].value and "baseline unavailable" in captions
            assert not app.metric
        app.button(key="back").click().run()


def test_history_decimal_and_zero() -> None:
    from fractions import Fraction as F

    visit = CheckIn("X1", "X", date(2026, 1, 1), None, F(0), F(15, 2))
    result, = evaluate(Dataset((Patient("X"),), (visit,)))
    row, = history_rows(result)
    assert (row["Mood"], row["Pain"], row["Sleep"]) == ("Missing", "0 / 10", "7.5 h")


def _open_alert(app: AppTest, event: AlertEvent) -> None:
    app.button(key="nav-Alert center").click().run()
    app.button(key="events" + event.event_id).click().run()
    assert not app.exception and any(s.value == "Alert summary" for s in app.subheader)


def _generate(app: AppTest, event: AlertEvent) -> None:
    app.button(key="summary-" + event.event_id).click().run()
    assert not app.exception


def test_explicit_summary_and_regeneration(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    event = evaluate(navigation.load_workbook_data(sample))[0].events[0]
    assert [h.code.value for h in event.hits] == ["MOOD", "SLEEP"]
    verified = SummaryResult("Synthetic verified fixture", SummarySource.VERIFIED_AI, True)
    fallback = SummaryResult("Synthetic local fixture", SummarySource.FACTUAL_FALLBACK, False)
    service = Mock(side_effect=[verified, fallback])
    monkeypatch.setattr(summaries, "generate_summary", service)
    app = AppTest.from_file(APP).run()
    _open_alert(app, event)
    app.run()
    service.assert_not_called()
    assert app.button(key="summary-" + event.event_id).label == "Generate summary"
    _generate(app, event)
    service.assert_called_once_with(event)
    assert verified.text in [t.value for t in app.text]
    assert any("Verified AI summary" in m.value for m in app.markdown)
    app.run()
    app.button(key="event-patient").click().run()
    app.button(key="back").click().run()
    assert verified.text in [t.value for t in app.text]
    service.assert_called_once_with(event)
    assert app.button(key="summary-" + event.event_id).label == "Regenerate summary"
    _generate(app, event)
    assert service.call_count == 2
    assert fallback.text in [t.value for t in app.text]
    assert verified.text not in [t.value for t in app.text]
    assert not any("Verified AI summary" in m.value for m in app.markdown)
    assert any("Deterministic factual fallback" in m.value for m in app.markdown)


@pytest.mark.parametrize("configured", [False, True])
def test_summary_backend_fallback(sample: Path, monkeypatch: pytest.MonkeyPatch,
                                  configured: bool) -> None:
    settings = Config("synthetic", "fixture") if configured else Config()
    monkeypatch.setattr(summaries, "load_config", lambda: settings)
    client = Mock(side_effect=OpenAIError("private diagnostic"))
    monkeypatch.setattr(summaries, "OpenAI", client)
    event = evaluate(navigation.load_workbook_data(sample))[1].events[0]
    app = AppTest.from_file(APP).run()
    _open_alert(app, event)
    client.assert_not_called()
    _generate(app, event)
    assert client.call_count == int(configured)
    assert any("Deterministic factual fallback" in m.value for m in app.markdown)
    assert any("built locally" in c.value for c in app.caption)
    assert any("fainted" in t.value and "baseline" not in t.value for t in app.text)
    assert "private diagnostic" not in str(app.main)


def test_summary_isolation(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    book = load_workbook(sample)
    book["Check-ins"].append(["A", date(2026, 1, 8), 4, 9, 7])
    book.save(sample)
    book.close()
    a, b, _ = evaluate(navigation.load_workbook_data(sample))
    first, later = a.events
    result = SummaryResult("First event only", SummarySource.FACTUAL_FALLBACK, False)
    service = Mock(return_value=result)
    monkeypatch.setattr(summaries, "generate_summary", service)
    app = AppTest.from_file(APP).run()
    _open_alert(app, first)
    _generate(app, first)
    for other in (later, b.events[0]):
        _open_alert(app, other)
        assert result.text not in [t.value for t in app.text]
        assert app.button(key="summary-" + other.event_id).label == "Generate summary"
    _open_alert(app, first)
    assert result.text in [t.value for t in app.text]
    service.assert_called_once_with(first)


def test_summary_replacement(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    event = evaluate(navigation.load_workbook_data(sample))[0].events[0]
    result = SummaryResult("Previous workbook", SummarySource.FACTUAL_FALLBACK, False)
    service = Mock(return_value=result)
    monkeypatch.setattr(summaries, "generate_summary", service)
    app = AppTest.from_file(APP).run()
    app.radio(key="source").set_value("Upload").run()
    app.file_uploader[0].upload("one.xlsx", sample.read_bytes()).run()
    for name, contents in [("two.xlsx", sample.read_bytes()), ("bad.xlsx", b"invalid")]:
        _open_alert(app, event)
        assert result.text not in [t.value for t in app.text]
        _generate(app, event)
        assert result.text in [t.value for t in app.text]
        app.file_uploader[0].upload(name, contents).run()
        assert "alert_summaries" not in app.session_state
        assert "summary_request" not in app.session_state
    assert app.error and service.call_count == 2


def test_summary_unavailable(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    service = Mock(side_effect=RuntimeError("private diagnostic"))
    monkeypatch.setattr(summaries, "generate_summary", service)
    event = evaluate(navigation.load_workbook_data(sample))[0].events[0]
    app = AppTest.from_file(APP).run()
    _open_alert(app, event)
    _generate(app, event)
    assert "Summary unavailable" in app.error[0].value
    assert "private diagnostic" not in str(app.main)
    app.run()
    service.assert_called_once_with(event)
