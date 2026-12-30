"""Offline append and evaluation tests with fictional check-ins."""

from copy import deepcopy
from dataclasses import replace
from datetime import date
from fractions import Fraction as F
from unittest.mock import Mock

import pytest

from mindstride.engine import chart_context, evaluate
from mindstride.models import CheckIn, Dataset, Patient, RuleCode
from mindstride.synthetic import append_checkin


def _visit(day: int, patient: str = "A") -> CheckIn:
    return CheckIn(f"{patient}-{day}", patient, date(2026, 1, day), F(4), F(1), F(7))


PATIENTS = (Patient("A", (("group", "fixture"),)), Patient("B"))
BASE = Dataset(PATIENTS, (_visit(1), _visit(2), _visit(3), _visit(9, "B")))


def test_append_is_patient_local_and_immutable() -> None:
    before = deepcopy(BASE)
    visit = replace(_visit(4), mood=F(11, 3), pain=None, sleep_hours=F(20, 3),
                    symptoms="  fictional note  ")
    updated = append_checkin(BASE, visit)
    assert BASE == before and updated is not BASE
    assert updated.patients == before.patients
    assert updated.checkins == before.checkins + (visit,)
    assert updated.checkins[-1] is visit
    assert evaluate(updated)[1] == evaluate(before)[1]


@pytest.mark.parametrize("visit,error", [
    (_visit(5, "C"), "Unknown patient"),
    (replace(_visit(5), checkin_id="B-9"), "Duplicate check-in ID"),
    (replace(_visit(3), checkin_id="fresh"), "patient date"),
    (replace(_visit(4), symptoms=None), "Symptoms"),
])
def test_invalid_visit(visit: CheckIn, error: str) -> None:
    with pytest.raises((ValueError, TypeError), match=error):
        append_checkin(BASE, visit)


def test_retroactive_in_unordered_history() -> None:
    data = Dataset(PATIENTS, (_visit(5), _visit(1)))
    with pytest.raises(ValueError, match="latest"):
        append_checkin(data, _visit(4))


def test_contract_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="IDs"):
        replace(_visit(4), checkin_id=" ")
    with pytest.raises(TypeError, match="Fraction"):
        replace(_visit(4), pain=0.5)
    with pytest.raises(TypeError, match="CheckIn"):
        append_checkin(BASE, None)


@pytest.mark.parametrize("field,low,high,label", [
    ("mood", 1, 5, "Mood"), ("pain", 0, 10, "Pain"), ("sleep_hours", 0, 24, "Sleep"),
])
def test_exact_limits(field: str, low: int, high: int, label: str) -> None:
    epsilon = F(1, 10**30)
    for value in (low - epsilon, high + epsilon):
        with pytest.raises(ValueError, match=label):
            append_checkin(BASE, replace(_visit(4), **{field: value}))
    for value in (F(low), F(high), None):
        visit = replace(_visit(4), **{field: value})
        assert getattr(append_checkin(BASE, visit).checkins[-1], field) == value


@pytest.mark.parametrize("visit,expected", [
    (replace(_visit(4), pain=F(4)), RuleCode.PAIN),
    (replace(_visit(4), mood=F(2)), RuleCode.MOOD),
    (replace(_visit(4), symptoms="CAN’T BREATHE"), RuleCode.EMERGENCY),
])
def test_new_alerts(visit: CheckIn, expected: RuleCode) -> None:
    event, = evaluate(append_checkin(BASE, visit))[0].events
    assert event.checkin == visit
    assert [hit.code for hit in event.hits] == [expected]


def test_combined_sleep_history_and_later_non_alert() -> None:
    first = replace(_visit(4), sleep_hours=F("4.5"))
    second = replace(_visit(6), mood=F(2), sleep_hours=F(4))
    data = append_checkin(BASE, first)
    assert not evaluate(data)[0].events
    data = append_checkin(data, second)
    previous = evaluate(data)[0]
    event, = previous.events
    assert [h.code for h in event.hits] == [RuleCode.MOOD, RuleCode.SLEEP]
    assert event.hits[1].observations == (first, second)
    snapshot = chart_context(previous, event)

    later = append_checkin(data, _visit(7))
    result = evaluate(later)[0]
    assert result.baseline == previous.baseline == evaluate(BASE)[0].baseline
    assert result.events == previous.events
    assert result.events[0].event_id == event.event_id
    assert chart_context(result, result.events[0]) == snapshot
    assert result.outcomes[:-1] == previous.outcomes
    assert result.latest_has_alert is False
    assert [visit.date.day for visit, _ in result.outcomes] == [1, 2, 3, 4, 6, 7]


def test_missing_sleep_breaks_support() -> None:
    data = BASE
    for day, sleep in enumerate((F(3), None, F(3)), start=4):
        data = append_checkin(data, replace(_visit(day), sleep_hours=sleep))
    assert not evaluate(data)[0].events
    assert data.checkins[-2].sleep_hours is None


def test_third_actual_visit_establishes_baseline() -> None:
    data = Dataset(PATIENTS, ())
    data = append_checkin(data, replace(_visit(1), mood=None, symptoms="fainted"))
    data = append_checkin(data, _visit(4))
    early = evaluate(data)[0]
    assert early.baseline is None and len(early.events) == 1
    data = append_checkin(data, replace(_visit(7), mood=F(3)))
    result = evaluate(data)[0]
    assert result.baseline is not None
    assert result.baseline.checkin_ids == ("A-1", "A-4", "A-7")
    assert result.baseline.mood_count == 2 and result.baseline.mood == F(7, 2)
    assert result.events == early.events
    assert chart_context(result, result.events[0]).baseline is None


def test_no_services(monkeypatch: pytest.MonkeyPatch) -> None:
    forbidden = Mock(side_effect=AssertionError("Unexpected service call"))
    for target in ("mindstride.summaries.generate_summary", "mindstride.summaries.OpenAI",
                   "mindstride.delivery.send_event", "smtplib.SMTP", "smtplib.SMTP_SSL"):
        monkeypatch.setattr(target, forbidden)
    data = append_checkin(BASE, replace(_visit(4), symptoms="chest pain"))
    assert evaluate(data)[0].latest_has_alert
    forbidden.assert_not_called()
