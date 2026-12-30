"""Offline navigation, dashboard and event-cutoff checks."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import date
import sqlite3
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import Mock

import pytest
from openai import OpenAIError
from openpyxl import Workbook, load_workbook
from streamlit.testing.v1 import AppTest

from mindstride import delivery, summaries
from mindstride.config import DISCLAIMER, Config
from mindstride.engine import chart_context, evaluate
from mindstride.models import AlertEvent, CheckIn, Dataset, Patient, SummaryResult, SummarySource
from mindstride.ui import delivery as mail_ui, navigation
from mindstride.ledger import Ledger
from mindstride.evidence import evidence_fingerprint
from mindstride.models import DeliveryStatus
from mindstride.ui.charts import activity, combined, trend
from mindstride.ui.views import FILTERS, filtered, history_rows, statistics

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture(autouse=True)
def isolate_delivery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mail_ui, "LEDGER_PATH", tmp_path / "ledger.db")
    monkeypatch.setattr(mail_ui, "load_config", Config)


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
    assert any("No delivery attempts" in i.value for i in app.info)
    assert not any("Send" in b.label for b in app.button)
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


@pytest.fixture
def offline_preview(monkeypatch: pytest.MonkeyPatch) -> Iterator[Mock]:
    """Run actual composition with credentials absent and transport boundaries blocked."""
    forbidden = Mock(side_effect=AssertionError("Unexpected external service or ledger access"))
    for target in ("mindstride.summaries.OpenAI", "smtplib.SMTP", "smtplib.SMTP_SSL",
                   "mindstride.delivery.send_event", "mindstride.ledger.Ledger.__init__",
                   "mindstride.ledger.sqlite3.connect", "mindstride.config.dotenv_values"):
        monkeypatch.setattr(target, forbidden)
    monkeypatch.setattr(summaries, "load_config", Config)
    messages = []
    compose = delivery.compose_email

    def record(*args) -> EmailMessage:
        message = compose(*args)
        messages.append(message)
        return message

    spy = Mock(side_effect=record)
    spy.messages = messages
    monkeypatch.setattr(delivery, "compose_email", spy)
    yield spy
    forbidden.assert_not_called()


def _preview(app: AppTest, event: AlertEvent) -> None:
    app.button(key="email-" + event.event_id).click().run(timeout=15)
    assert not app.exception


def test_email_mime_and_persistence(sample: Path, offline_preview: Mock,
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    result = evaluate(navigation.load_workbook_data(sample))[0]
    event = result.events[0]
    renderer = Mock(wraps=delivery.render_charts)
    monkeypatch.setattr(delivery, "render_charts", renderer)
    generator = Mock(wraps=summaries.generate_summary)
    monkeypatch.setattr(summaries, "generate_summary", generator)
    app = AppTest.from_file(APP).run()
    _open_alert(app, event)
    assert app.button(key="email-" + event.event_id).disabled
    _generate(app, event)
    summary = app.session_state["alert_summaries"][event]
    offline_preview.assert_not_called()
    _preview(app, event)
    context = chart_context(result, event)
    assert offline_preview.call_args.args[:3] == (event, summary, context)
    assert context.history[-1] == event.checkin
    message, = offline_preview.messages
    texts = [t.value for t in app.text]
    assert str(message["Subject"]) in texts and str(message["To"]) == "test@preview.invalid"
    assert str(message["To"]) in texts
    body = message.get_body(("plain",)).get_content()
    assert body.strip() in [t.strip() for t in texts]
    assert DISCLAIMER in body and "Deterministic factual fallback" in body
    html = message.get_body(("html",)).get_content()
    assert app.code[0].value.strip() == html.strip()
    images = app.session_state["email_previews"][event].images
    assert [name for name, _ in images] == ["mood.png", "sleep.png"]
    parts = [p for p in message.walk() if p.get_content_type() == "image/png"]
    assert len(parts) == 2
    for part, (_, data) in zip(parts, images):
        assert f'cid:{part["Content-ID"].strip("<>")}' in html
        assert data == part.get_payload(decode=True) and data.startswith(b"\x89PNG")
    app.run()
    app.button(key="event-patient").click().run()
    app.button(key="back").click().run()
    assert body.strip() in [t.value.strip() for t in app.text]
    assert app.button(key="email-" + event.event_id).disabled
    generator.assert_called_once_with(event)
    offline_preview.assert_called_once()
    renderer.assert_called_once_with(context)
    _generate(app, event)
    assert event not in app.session_state["email_previews"]
    assert not app.code and not app.button(key="email-" + event.event_id).disabled


def test_preview_summary_change(sample: Path, offline_preview: Mock,
                                monkeypatch: pytest.MonkeyPatch) -> None:
    event = evaluate(navigation.load_workbook_data(sample))[1].events[0]
    verified = SummaryResult("Synthetic test fixture", SummarySource.VERIFIED_AI, True)
    monkeypatch.setattr(summaries, "generate_summary", Mock(return_value=verified))
    app = AppTest.from_file(APP).run()
    _open_alert(app, event)
    _generate(app, event)
    _preview(app, event)
    assert any("Verified AI summary: Synthetic test fixture" in t.value for t in app.text)
    app.session_state["alert_summaries"][event] = SummaryResult(
        "Updated facts", SummarySource.FACTUAL_FALLBACK, False)
    app.run()
    assert not app.code and event not in app.session_state["email_previews"]
    offline_preview.assert_called_once()


def test_preview_isolation_and_replacement(sample: Path, offline_preview: Mock) -> None:
    book = load_workbook(sample)
    book["Check-ins"].append(["A", date(2026, 1, 8), 4, 9, 7])
    book.save(sample)
    book.close()
    a, b, _ = evaluate(navigation.load_workbook_data(sample))
    first, later = a.events
    app = AppTest.from_file(APP).run()
    app.radio(key="source").set_value("Upload").run()
    app.file_uploader[0].upload("first.xlsx", sample.read_bytes()).run()
    for name, data in [("second.xlsx", sample.read_bytes()), ("broken.xlsx", b"invalid")]:
        _open_alert(app, first)
        _generate(app, first)
        _preview(app, first)
        assert app.code
        for other in (later, b.events[0]):
            _open_alert(app, other)
            _generate(app, other)
            assert not app.code and not app.button(key="email-" + other.event_id).disabled
        app.file_uploader[0].upload(name, data).run()
        assert "email_previews" not in app.session_state
    assert app.error and offline_preview.call_count == 2


def test_preview_failure(sample: Path, offline_preview: Mock) -> None:
    offline_preview.side_effect = ValueError("private diagnostic")
    event = evaluate(navigation.load_workbook_data(sample))[0].events[0]
    app = AppTest.from_file(APP).run()
    _open_alert(app, event)
    _generate(app, event)
    _preview(app, event)
    assert "Email preview unavailable" in app.error[0].value
    assert "private diagnostic" not in str(app.main)
    assert not app.code and not app.session_state["email_previews"]
    app.run()
    offline_preview.assert_called_once()


@pytest.mark.skipif(not navigation.LOCAL.exists(), reason="Local workbook unavailable")
@pytest.mark.parametrize(("patient", "day", "images"), [
    ("P005", 5, ["mood.png", "sleep.png"]),
    ("P008", 6, ["sleep.png"]),
    ("P010", 2, ["pain.png", "mood.png", "sleep.png"]),
])
def test_official_preview(patient: str, day: int, images: list[str], offline_preview: Mock) -> None:
    results = evaluate(navigation.load_workbook_data(navigation.LOCAL))
    result = next(r for r in results if r.patient_id == patient)
    event = next(e for e in result.events if e.date.day == day)
    app = AppTest.from_file(APP).run(timeout=15)
    _open_alert(app, event)
    _generate(app, event)
    _preview(app, event)
    preview = app.session_state["email_previews"][event]
    assert [name for name, _ in preview.images] == images
    context = offline_preview.call_args.args[2]
    assert context == chart_context(result, event)
    assert all(c.date <= event.date and c.patient_id == patient for c in context.history)
    if patient == "P008":
        assert "2026-12-04" in preview.body and "2026-12-06" in preview.body
        assert "2026-12-05" not in preview.body
    if patient == "P010":
        assert context.baseline is None and "fainted" in preview.body
        assert "baseline" not in preview.body and "threshold" not in preview.body


def test_preview_rejects_unmatched_image(sample: Path, offline_preview: Mock) -> None:
    event = evaluate(navigation.load_workbook_data(sample))[0].events[0]
    compose = offline_preview.side_effect

    def mismatched(*args) -> EmailMessage:
        message = compose(*args)
        image = next(p for p in message.walk() if p.get_content_type() == "image/png")
        image.replace_header("Content-ID", "<other@preview.invalid>")
        return message

    offline_preview.side_effect = mismatched
    app = AppTest.from_file(APP).run()
    _open_alert(app, event)
    _generate(app, event)
    _preview(app, event)
    assert "Email preview unavailable" in app.error[0].value
    assert not app.code and not app.session_state["email_previews"]


SMTP = Config(smtp_host="smtp.example.test", smtp_port="587", smtp_username="fixture",
              smtp_password="synthetic", smtp_security="starttls", smtp_from="a@example.test",
              test_email_recipient="box@example.test")


@pytest.fixture
def inbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[Mock]:
    client = Mock()
    client.send_message.return_value = {}
    blocked = Mock(side_effect=AssertionError("External access"))
    monkeypatch.setattr("smtplib.SMTP", Mock(return_value=client))
    monkeypatch.setattr("smtplib.SMTP_SSL", blocked)
    monkeypatch.setattr(summaries, "OpenAI", blocked)
    monkeypatch.setattr(summaries, "load_config", Config)
    monkeypatch.setattr(mail_ui, "load_config", lambda: SMTP)
    yield client
    blocked.assert_not_called()


def _prepared(event: AlertEvent) -> AppTest:
    app = AppTest.from_file(APP, default_timeout=15).run()
    _open_alert(app, event)
    _generate(app, event)
    _preview(app, event)
    return app


def _send(app: AppTest):
    assert not app.exception
    return next(b for b in app.button if b.label == "Send test email")


def _confirm(app: AppTest) -> None:
    assert _send(app).disabled
    app.checkbox[0].check().run()
    assert not _send(app).disabled


def test_confirm_and_persist(sample: Path, inbox: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    result = evaluate(navigation.load_workbook_data(sample))[0]
    event, = result.events
    service = Mock(wraps=delivery.send_event)
    monkeypatch.setattr(delivery, "send_event", service)
    app = _prepared(event)
    assert SMTP.test_email_recipient not in str(app.main)
    summary = app.session_state["alert_summaries"][event]
    _confirm(app)
    app.run()
    service.assert_not_called()
    assert not mail_ui.LEDGER_PATH.exists()
    _send(app).click().run()
    app.run()
    assert _send(app).disabled
    assert service.call_args.args[:4] == (event, summary, chart_context(result, event), SMTP)
    assert service.call_args.args[2].history[-1] == event.checkin
    assert inbox.send_message.call_args.kwargs["to_addrs"] == [SMTP.test_email_recipient]
    _generate(app, event)
    _preview(app, event)
    assert _send(app).disabled
    app.radio(key="source").set_value("Upload").run()
    app.button(key="nav-Delivery").click().run()
    assert any("Absent from current" in x.value for x in app.markdown)
    assert not any(b.label == "Open alert details" for b in app.button)
    app = AppTest.from_file(APP).run()
    app.button(key="nav-Delivery").click().run()
    app.selectbox[0].select("Failed").run()
    assert app.info
    app.selectbox[0].select("Sent").run()
    app.button(key="history-" + event.event_id).click().run()
    assert _send(app).disabled
    assert service.call_count == inbox.send_message.call_count == 1


@pytest.mark.parametrize("config", [Config(), replace(SMTP, smtp_host="preview.invalid"),
                                    replace(SMTP, test_email_recipient="test@preview.invalid")])
def test_preview_only(sample: Path, inbox: Mock, monkeypatch: pytest.MonkeyPatch, config: Config) -> None:
    monkeypatch.setattr(mail_ui, "load_config", lambda: config)
    event = evaluate(navigation.load_workbook_data(sample))[1].events[0]
    app = _prepared(event)
    assert _send(app).disabled and app.checkbox[0].disabled
    inbox.send_message.assert_not_called()


def test_recipient_change(sample: Path, inbox: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    event = evaluate(navigation.load_workbook_data(sample))[0].events[0]
    app = _prepared(event)
    _confirm(app)
    monkeypatch.setattr(mail_ui, "load_config",
                        lambda: replace(SMTP, test_email_recipient="other@example.test"))
    _send(app).click().run()
    assert not app.code and _send(app).disabled
    _preview(app, event)
    assert _send(app).disabled and not app.checkbox[0].value
    inbox.send_message.assert_not_called()


@pytest.mark.parametrize("failed", [True, False])
def test_transport_outcome(sample: Path, inbox: Mock, failed: bool) -> None:
    event = evaluate(navigation.load_workbook_data(sample))[0].events[0]
    app = _prepared(event)
    _confirm(app)
    boundary = inbox.login if failed else inbox.send_message
    boundary.side_effect = OSError("private diagnostic")
    _send(app).click().run()
    app.run()
    assert "private diagnostic" not in str(app.main)
    ledger = Ledger(mail_ui.LEDGER_PATH)
    assert ledger.get(event.event_id).status == ("failed" if failed else "uncertain")
    assert _send(app).disabled and boundary.call_count == 1
    if failed:
        boundary.side_effect = None
        _confirm(app)
        _send(app).click().run()
        assert ledger.get(event.event_id).status == "sent"
    else:
        assert app.checkbox[0].disabled


@pytest.mark.parametrize("case", ["legacy", "changed", "sending", "pending"])
def test_history_guards(sample: Path, inbox: Mock, case: str) -> None:
    result = evaluate(navigation.load_workbook_data(sample))[0]
    event, = result.events
    key = event.event_id
    fp = evidence_fingerprint(event, chart_context(result, event))
    ledger = Ledger(mail_ui.LEDGER_PATH)
    ledger.register(key, fp if case != "changed" else "v1:" + "a" * 64)
    if case == "legacy":
        with sqlite3.connect(mail_ui.LEDGER_PATH) as db:
            db.execute("UPDATE deliveries SET evidence_fingerprint=NULL")
    if case == "sending":
        ledger.claim(key, fp)
    app = _prepared(event)
    assert app.checkbox[0].disabled == (case != "pending")
    app.button(key="nav-Delivery").click().run()
    assert not app.exception
    assert any(b.label == "Open alert details" for b in app.button) == (case in ("pending", "sending"))
    assert ledger.get(key).status == ("sending" if case == "sending" else "pending")
    inbox.send_message.assert_not_called()


@pytest.mark.parametrize("failure", [mail_ui.EvidenceMismatchError,
                                     mail_ui.UnverifiableEvidenceError, RuntimeError])
def test_send_error_is_private(sample: Path, inbox: Mock, monkeypatch: pytest.MonkeyPatch,
                               failure: type[Exception]) -> None:
    event = evaluate(navigation.load_workbook_data(sample))[1].events[0]
    service = Mock(side_effect=failure("private diagnostic"))
    monkeypatch.setattr(delivery, "send_event", service)
    app = _prepared(event)
    _confirm(app)
    _send(app).click().run()
    assert app.error and not app.exception and "private diagnostic" not in str(app.main)
    app.run()
    assert _send(app).disabled
    service.assert_called_once()
    inbox.send_message.assert_not_called()



def test_mailpit_exception_is_scoped(monkeypatch: pytest.MonkeyPatch) -> None:
    local = replace(SMTP, smtp_host="127.0.0.1", smtp_port="1025", smtp_security="ssl",
                    smtp_from="fixture@mindstride.invalid",
                    test_email_recipient="inbox@mindstride.invalid")
    monkeypatch.setattr(mail_ui, "load_config", lambda: local)
    assert mail_ui.settings() == local
    for change in (dict(smtp_host="smtp.example.test"), dict(smtp_port="587"),
                   dict(smtp_security="starttls"), dict(smtp_security="plain"),
                   dict(smtp_password=""), dict(smtp_username=""),
                   dict(test_email_recipient="test@preview.invalid"),
                   dict(test_email_recipient="external@example.test"),
                   dict(smtp_from="sender@preview.invalid")):
        config = replace(local, **change)
        monkeypatch.setattr(mail_ui, "load_config", lambda: config)
        assert mail_ui.settings() is None
