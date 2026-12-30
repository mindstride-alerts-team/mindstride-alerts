"""Official T05 oracle, exercised only with the local fictional workbook."""

from collections import Counter
from datetime import date
from fractions import Fraction as F
from pathlib import Path

import pytest

from mindstride.engine import chart_context, evaluate
from mindstride.ingestion import load_workbook_data

WORKBOOK = Path(__file__).resolve().parents[1] / "data" / "Project 5 sample data.xlsx"


@pytest.mark.skipif(not WORKBOOK.exists(), reason="Local official workbook unavailable")
def test_official_alerts() -> None:
    """Check every baseline, triggering date, rule combination and exception."""
    dataset = load_workbook_data(WORKBOOK)
    results = evaluate(dataset)
    assert len(results) == len(dataset.patients) == 10
    assert len(dataset.checkins) == sum(len(r.outcomes) for r in results) == 69
    assert all(r.baseline is not None for r in results)
    assert {
        r.patient_id: (r.baseline.mood, r.baseline.pain, r.baseline.sleep_hours)
        for r in results if r.baseline is not None
    } == {
        "P001": (F(11, 3), F(8, 3), F(43, 6)),
        "P002": (F(10, 3), F(13, 3), F(13, 2)),
        "P003": (4, 2, 7),
        "P004": (3, 3, 6),
        "P005": (4, 1, F(22, 3)),
        "P006": (3, F(22, 3), F(37, 6)),
        "P007": (4, 4, F(13, 2)),
        "P008": (F(10, 3), 1, 7),
        "P009": (4, F(16, 3), F(37, 6)),
        "P010": (3, 4, 7),
    }
    assert {r.patient_id for r in results if not r.has_historical_alert} == {
        "P001", "P002", "P004", "P006"
    }
    assert sum(r.has_historical_alert for r in results) == 6
    events = [event for r in results for event in r.events]
    assert len(events) == len({e.event_id for e in events}) == 8
    assert [(e.patient_id, e.date.isoformat(), tuple(h.code for h in e.hits))
            for e in events] == [
        ("P003", "2026-12-05", ("PAIN",)),
        ("P003", "2026-12-06", ("PAIN",)),
        ("P005", "2026-12-05", ("MOOD", "SLEEP")),
        ("P005", "2026-12-06", ("MOOD",)),
        ("P007", "2026-12-06", ("PAIN",)),
        ("P008", "2026-12-06", ("SLEEP",)),
        ("P009", "2026-12-04", ("MOOD",)),
        ("P010", "2026-12-02", ("EMERGENCY",)),
    ]
    counts = Counter(h.code for e in events for h in e.hits)
    assert counts == {"PAIN": 3, "MOOD": 3, "SLEEP": 2, "EMERGENCY": 1}
    assert counts.total() == 9
    by_id = {r.patient_id: r for r in results}
    for result in results:
        for event in result.events:
            snapshot = chart_context(result, event)
            assert all(c.patient_id == result.patient_id and c.date <= event.date
                       for c in snapshot.history)
    assert by_id["P007"].outcomes[4][0].pain is None
    sleep = by_id["P008"].events[0].hits[0]
    assert [c.date for c in sleep.observations] == [date(2026, 12, 4), date(2026, 12, 6)]
    assert by_id["P009"].baseline.mood_count == 2
    early = by_id["P010"].events[0]
    assert early.hits[0].matched_phrases == ("fainted",)
    assert chart_context(by_id["P010"], early).baseline is None
