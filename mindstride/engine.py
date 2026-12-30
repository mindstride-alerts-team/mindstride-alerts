"""Pure, exact evaluation of fictional patient check-ins."""

from collections.abc import Iterable, Iterator
from fractions import Fraction

from .models import (
    AlertEvent, Baseline, ChartContext, CheckIn, Dataset, Evaluation,
    Measurement, RuleCode, RuleHit,
)

_EMERGENCY = ("chest pain", "can't breathe", "fainted")
_SLEEP_DROP = Fraction(5, 2)


def _mean(values: Iterable[Measurement]) -> tuple[Measurement, int]:
    present = [value for value in values if value is not None]
    if not present:
        return None, 0
    return sum(present, Fraction(0)) / len(present), len(present)


def _baseline(visits: list[CheckIn]) -> Baseline | None:
    if len(visits) < 3:
        return None
    window = visits[:3]
    mood, moods = _mean(c.mood for c in window)
    pain, pains = _mean(c.pain for c in window)
    sleep, sleeps = _mean(c.sleep_hours for c in window)
    a, b, c = window
    return Baseline(
        a.patient_id, (a.checkin_id, b.checkin_id, c.checkin_id),
        mood, pain, sleep, moods, pains, sleeps,
    )


def _numeric_hits(base: Baseline, previous: CheckIn, current: CheckIn) -> Iterator[RuleHit]:
    if current.pain is not None and base.pain is not None:
        rise = current.pain - base.pain
        if rise >= 3:
            yield RuleHit(RuleCode.PAIN, (current,), current.pain, base.pain, rise, Fraction(3))

    if current.mood is not None and base.mood is not None:
        drop = base.mood - current.mood
        if drop >= 2:
            yield RuleHit(RuleCode.MOOD, (current,), current.mood, base.mood, drop, Fraction(2))

    # The previous actual visit may be the third baseline visit. Never skip a blank.
    if (base.sleep_hours is not None and previous.sleep_hours is not None
            and current.sleep_hours is not None):
        drop = base.sleep_hours - current.sleep_hours
        if drop >= _SLEEP_DROP and base.sleep_hours - previous.sleep_hours >= _SLEEP_DROP:
            yield RuleHit(
                RuleCode.SLEEP, (previous, current), current.sleep_hours,
                base.sleep_hours, drop, _SLEEP_DROP,
            )


def _evaluate_patient(patient_id: str, visits: list[CheckIn]) -> Evaluation:
    visits.sort(key=lambda visit: visit.date)
    base = _baseline(visits)
    events: list[AlertEvent] = []
    outcomes: list[tuple[CheckIn, AlertEvent | None]] = []
    for index, visit in enumerate(visits):
        hits: list[RuleHit] = []
        if index >= 3 and base is not None:
            hits.extend(_numeric_hits(base, visits[index - 1], visit))

        text = visit.symptoms.casefold().replace("’", "'").replace("‘", "'")
        matches = tuple(phrase for phrase in _EMERGENCY if phrase in text)
        if matches:
            hits.append(RuleHit(RuleCode.EMERGENCY, (visit,), matched_phrases=matches))
        event = AlertEvent(visit, tuple(hits)) if hits else None
        if event is not None:
            events.append(event)
        outcomes.append((visit, event))

    latest = outcomes[-1][1] is not None if outcomes else None
    return Evaluation(patient_id, base, tuple(events), tuple(outcomes), bool(events), latest)


def evaluate(dataset: Dataset) -> tuple[Evaluation, ...]:
    """Return one evaluation per patient in ID order, including empty histories.

    Outcomes are chronological. A missing event means no rule fired on that
    visit. Latest status is None only when the patient has no recorded visits.
    """
    grouped: dict[str, list[CheckIn]] = {p.patient_id: [] for p in dataset.patients}
    for visit in dataset.checkins:
        grouped[visit.patient_id].append(visit)
    return tuple(_evaluate_patient(key, grouped[key]) for key in sorted(grouped))


def chart_context(result: Evaluation, event: AlertEvent) -> ChartContext:
    """Build an event-time snapshot without exposing later visits or baseline data."""
    if event not in result.events:
        raise ValueError("Event does not belong to this evaluation")
    history = tuple(c for c, _ in result.outcomes if c.date <= event.date)
    return ChartContext(event, history, result.baseline if len(history) >= 3 else None)
