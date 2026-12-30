"""Synthetic examples of domain contracts without computing alerts."""

from dataclasses import replace
from datetime import UTC, date, datetime
from fractions import Fraction as F

import pytest

from mindstride.models import (
    AlertEvent, Baseline, ChartContext, CheckIn, Dataset, DeliveryRecord,
    DeliveryStatus, Evaluation, Patient, RuleCode, RuleHit, SummaryResult, SummarySource,
)

VISITS = tuple(
    CheckIn(str(day), "A", date(2026, 1, day), F(mood), None, F(sleep))
    for day, mood, sleep in [(1, 5, 9), (2, 5, 9), (3, 4, 3), (5, 2, 4), (6, 5, 9)]
)
BASE = Baseline("A", ("1", "2", "3"), F(14, 3), None, F(7), 3, 0, 3)


def test_dataset() -> None:
    data = Dataset((Patient("A"),), VISITS)
    assert data.checkins[0].pain is None
    assert BASE.mood == F(14) / 3
    with pytest.raises(ValueError):
        Dataset((), VISITS)
    with pytest.raises(ValueError):
        replace(data, checkins=VISITS + (replace(VISITS[0], checkin_id="x"),))
    with pytest.raises(TypeError):
        replace(VISITS[0], pain=0.1)


def test_combined_event_and_cutoff() -> None:
    current = VISITS[3]
    mood = RuleHit(RuleCode.MOOD, (current,), F(2), BASE.mood, F(8, 3), F(2))
    sleep = RuleHit(RuleCode.SLEEP, VISITS[2:4], F(4), F(7), F(3), F("2.5"))
    event = AlertEvent(current, (mood, sleep))
    snapshot = ChartContext(event, VISITS[:4], BASE)
    assert snapshot.event.hits[1].observations == (VISITS[2], current)
    assert snapshot.history[0].pain is None
    with pytest.raises(ValueError):
        replace(snapshot, history=VISITS)
    with pytest.raises(ValueError):
        replace(snapshot, history=(replace(VISITS[0], patient_id="B"),) + VISITS[1:4])
    with pytest.raises(ValueError):
        replace(sleep, observations=(current,))
    outcomes = tuple((c, event if c == current else None) for c in VISITS)
    result = Evaluation("A", BASE, (event,), outcomes, True, False)
    assert result.has_historical_alert and not result.latest_has_alert


def test_emergency_before_baseline() -> None:
    first = replace(VISITS[0], symptoms="fainted")
    hit = RuleHit(RuleCode.EMERGENCY, (first,), matched_phrases=("fainted",))
    event = AlertEvent(first, (hit,))
    assert ChartContext(event, (first,)).baseline is None
    with pytest.raises(ValueError):
        ChartContext(event, (first,), BASE)
    now = datetime.now(UTC)
    record = DeliveryRecord(event.event_id, DeliveryStatus.PENDING, now, now)
    assert record.event_id == replace(event).event_id
    assert set(DeliveryStatus) == {"pending", "sending", "sent", "failed", "uncertain"}


def test_summary_provenance() -> None:
    ai = SummaryResult("Fixture", SummarySource.VERIFIED_AI, True)
    fallback = SummaryResult("Fixture", SummarySource.FACTUAL_FALLBACK, False)
    assert ai.source != fallback.source
    with pytest.raises(ValueError):
        replace(fallback, ai_verified=True)
