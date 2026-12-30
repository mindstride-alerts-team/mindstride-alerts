"""Synthetic boundary and evidence tests independent of the local workbook."""

from copy import deepcopy
from datetime import date
from fractions import Fraction as F

import pytest

from mindstride.engine import chart_context, evaluate
from mindstride.models import CheckIn, Dataset, Evaluation, Measurement, Patient, RuleCode


def visit(day: int, *, mood: Measurement = F(4), pain: Measurement = F(1),
          sleep: Measurement = F(7), symptoms: str = "", patient: str = "A") -> CheckIn:
    """Build a synthetic visit with stable identity."""
    return CheckIn(f"{patient}-{day}", patient, date(2026, 1, day), mood, pain, sleep, symptoms)


def single(*visits: CheckIn) -> Evaluation:
    """Evaluate one synthetic patient."""
    return evaluate(Dataset((Patient("A"),), visits))[0]


INITIAL = (visit(1), visit(2), visit(3))


def test_fixed_sparse_baseline() -> None:
    result = single(
        visit(8, pain=F(10), mood=F(1), sleep=F(0)),
        visit(1, mood=None, pain=F(0), sleep=F(0)),
        visit(4, mood=None, pain=F(1), sleep=None),
        visit(6, mood=None, pain=F(0), sleep=F(5)),
    )
    base = result.baseline
    assert base is not None
    assert base.checkin_ids == ("A-1", "A-4", "A-6")
    assert (base.mood, base.pain, base.sleep_hours) == (None, F(1, 3), F(5, 2))
    assert (base.mood_count, base.pain_count, base.sleep_count) == (0, 3, 2)
    assert [hit.code for hit in result.events[0].hits] == [RuleCode.PAIN]
    assert result.events[0].hits[0].deterioration == F(29, 3)


def test_no_numeric_alerts_during_collection() -> None:
    visits = (visit(1), visit(2), visit(3, mood=F(1), pain=F(10), sleep=F(0)))
    assert single(*visits[:2]).baseline is None
    assert single(*visits).events == ()


@pytest.mark.parametrize(("pain", "mood", "codes"), [
    (F(4), F(2), ("PAIN", "MOOD")),
    (F("3.999999"), F("2.000001"), ()),
    (None, None, ()),
    (None, F(2), ("MOOD",)),
    (F(4), None, ("PAIN",)),
])
def test_thresholds(pain: Measurement, mood: Measurement, codes: tuple[str, ...]) -> None:
    result = single(*INITIAL, visit(4, pain=pain, mood=mood))
    assert tuple(h.code for e in result.events for h in e.hits) == codes


@pytest.mark.parametrize("middle", [None, F(7), F("4.500001")])
def test_low_sleep_requires_two_adjacent_actual_readings(middle: Measurement) -> None:
    result = single(*INITIAL, visit(4, sleep=F(4)), visit(5, sleep=middle), visit(6, sleep=F(4)))
    assert not result.events


def test_sleep_boundary_gap_repeats_and_combined_evidence() -> None:
    # The third visit is exactly 2.5 hours below the first-three mean of 7.
    result = single(
        visit(1, sleep=F("8.25")), visit(2, sleep=F("8.25")), visit(3, sleep=F("4.5")),
        visit(5, pain=F(4), mood=F(2), sleep=F("4.5"), symptoms="FAINTED"),
        visit(6, pain=F(4), mood=F(2), sleep=F(0)), visit(7),
    )
    first, second = result.events
    assert tuple(h.code for h in first.hits) == tuple(RuleCode)
    assert tuple(h.code for h in second.hits) == ("PAIN", "MOOD", "SLEEP")
    assert first.event_id != second.event_id
    assert [(h.current, h.baseline, h.deterioration, h.threshold) for h in first.hits[:3]] == [
        (4, 1, 3, 3), (2, 4, 2, 2), (F("4.5"), 7, F("2.5"), F("2.5"))
    ]
    assert [c.checkin_id for c in first.hits[2].observations] == ["A-3", "A-5"]
    assert [c.checkin_id for c in second.hits[2].observations] == ["A-5", "A-6"]
    snapshot = chart_context(result, first)
    assert snapshot.baseline == result.baseline
    assert snapshot.history == tuple(c for c, _ in result.outcomes[:4])
    assert result.has_historical_alert and result.latest_has_alert is False


@pytest.mark.parametrize(("text", "expected"), [
    ("CHEST pain", ("chest pain",)), ("Can't breathe", ("can't breathe",)),
    ("CAN’T BREATHE", ("can't breathe",)), ("FaInTeD", ("fainted",)),
    ("No chest pain", ("chest pain",)), ("", ()), ("  ", ()), ("tired", ()),
    ("fainted, chest pain, FAINTED, can’t breathe", ("chest pain", "can't breathe", "fainted")),
])
def test_literal_emergency(text: str, expected: tuple[str, ...]) -> None:
    result = single(visit(1, symptoms=text))
    assert result.baseline is None
    assert result.latest_has_alert is bool(expected)
    if expected:
        event, = result.events
        hit, = event.hits
        assert hit.code == RuleCode.EMERGENCY and hit.matched_phrases == expected
        assert hit.observations == (event.checkin,) and hit.baseline is None
    else:
        assert not result.events


def test_independent_histories_and_early_event() -> None:
    early = visit(2, symptoms="fainted")
    data = Dataset(
        (Patient("C"), Patient("B"), Patient("A")),
        (visit(4), early, visit(1, patient="B"), visit(3), visit(1)),
    )
    original = deepcopy(data)
    a, b, c = evaluate(data)
    assert (a.patient_id, b.patient_id, c.patient_id) == ("A", "B", "C")
    assert evaluate(data) == (a, b, c) and data == original
    assert a.baseline is not None
    event, = a.events
    assert event == single(visit(1), early).events[0]
    assert event.event_id == evaluate(data)[0].events[0].event_id
    snapshot = chart_context(a, event)
    assert snapshot.history == (visit(1), early) and snapshot.baseline is None
    assert not b.has_historical_alert and b.latest_has_alert is False
    assert c.outcomes == () and c.latest_has_alert is None
    with pytest.raises(ValueError):
        chart_context(b, event)
