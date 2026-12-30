"""Versioned identity for immutable, event-time delivery evidence."""

import hashlib
import json

from .models import AlertEvent, Baseline, ChartContext, CheckIn, Measurement, RuleHit


def _number(value: Measurement) -> list[int] | None:
    return None if value is None else [value.numerator, value.denominator]


def _visit(visit: CheckIn) -> dict[str, object]:
    return {
        "checkin_id": visit.checkin_id,
        "patient_id": visit.patient_id,
        "date": visit.date.isoformat(),
        "mood": _number(visit.mood),
        "pain": _number(visit.pain),
        "sleep_hours": _number(visit.sleep_hours),
        "symptoms": visit.symptoms,
    }


def _hit(hit: RuleHit) -> dict[str, object]:
    return {
        "code": hit.code.value,
        "observations": [_visit(c) for c in hit.observations],
        "current": _number(hit.current),
        "baseline": _number(hit.baseline),
        "deterioration": _number(hit.deterioration),
        "threshold": _number(hit.threshold),
        "matched_phrases": hit.matched_phrases,
    }


def _baseline(base: Baseline | None) -> dict[str, object] | None:
    if base is None:
        return None
    return {
        "patient_id": base.patient_id,
        "checkin_ids": base.checkin_ids,
        "mood": _number(base.mood),
        "pain": _number(base.pain),
        "sleep_hours": _number(base.sleep_hours),
        "mood_count": base.mood_count,
        "pain_count": base.pain_count,
        "sleep_count": base.sleep_count,
    }


def evidence_fingerprint(event: AlertEvent, context: ChartContext) -> str:
    """Bind an event to its exact chart snapshot. Changes to this schema require a new version."""
    if context.event != event:
        raise ValueError("Evidence does not match event")
    payload = {
        "version": 1,
        "event_id": event.event_id,
        "checkin": _visit(event.checkin),
        "hits": [_hit(hit) for hit in event.hits],
        "history": [_visit(c) for c in context.history],
        "baseline": _baseline(context.baseline),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "v1:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
