"""Exact event-time evidence, including independent sessions and synthetic appends."""

import re
import subprocess
import sys
from dataclasses import replace
from datetime import date
from fractions import Fraction as F
from pathlib import Path

import pytest

from mindstride.engine import chart_context, evaluate
from mindstride.evidence import evidence_fingerprint
from mindstride.models import ChartContext, CheckIn, Dataset, Patient, RuleCode
from mindstride.synthetic import append_checkin


def _visit(day: int) -> CheckIn:
    return CheckIn(str(day), "A", date(2026, 1, day), F(4), F(1), F(7))


DATA = Dataset((Patient("A"),), (
    replace(_visit(1), symptoms="fainted"), _visit(2), _visit(3),
    replace(_visit(4), sleep_hours=F(4)),
    replace(_visit(5), mood=F(2), sleep_hours=F(3), symptoms="café"),
))


def _snapshot(data: Dataset = DATA) -> ChartContext:
    result, = evaluate(data)
    return chart_context(result, result.events[-1])


def _digest(ctx: ChartContext) -> str:
    return evidence_fingerprint(ctx.event, ctx)


def test_stable_across_processes() -> None:
    ctx = _snapshot()
    expected = _digest(ctx)
    assert re.fullmatch("v1:[0-9a-f]{64}", expected)
    # Pin the v1 wire format so schema drift cannot invalidate stored records silently.
    assert expected == "v1:d4fce155659c52525507d6ac6dcc837560e87de6c741167c027b9eb5a719b360"
    assert _digest(_snapshot()) == expected
    script = (
        "import runpy; ns = runpy.run_path('tests/test_evidence.py'); "
        "print(ns['_digest'](ns['_snapshot']()))"
    )
    assert subprocess.check_output([sys.executable, "-B", "-c", script], text=True,
                                   cwd=Path(__file__).resolve().parents[1]).strip() == expected


@pytest.mark.parametrize("index,changes", [
    (-1, {"mood": F(2) - F(1, 10**20)}),
    (-1, {"symptoms": "different"}),
    (-2, {"sleep_hours": F(3)}),
    (-1, {"sleep_hours": F(2)}),
    (1, {"symptoms": "earlier note"}),
])
def test_changed_visit(index: int, changes: dict) -> None:
    visits = list(DATA.checkins)
    visits[index] = replace(visits[index], **changes)
    other = _snapshot(replace(DATA, checkins=tuple(visits)))
    ctx = _snapshot()
    assert other.event.event_id == ctx.event.event_id
    assert [h.code for h in other.event.hits] == [RuleCode.MOOD, RuleCode.SLEEP]
    if index == 1:
        assert other.event == ctx.event
    assert _digest(other) != _digest(ctx)


def test_baseline_and_missing_values() -> None:
    ctx = _snapshot()
    assert ctx.baseline is not None
    for change in ({"pain_count": 2}, {"pain": F(1) + F(1, 10**20)}):
        assert _digest(replace(ctx, baseline=replace(ctx.baseline, **change))) != _digest(ctx)
    assert _digest(replace(ctx, baseline=None)) != _digest(ctx)
    first = ctx.history[0]
    missing = replace(ctx, history=(replace(first, pain=None), *ctx.history[1:]))
    zero = replace(ctx, history=(replace(first, pain=F(0)), *ctx.history[1:]))
    assert _digest(missing) != _digest(zero)


def test_event_binding_and_order() -> None:
    ctx = _snapshot()
    event = replace(ctx.event, hits=ctx.event.hits[::-1])
    with pytest.raises(ValueError, match="does not match"):
        evidence_fingerprint(event, ctx)
    assert _digest(replace(ctx, event=event)) != _digest(ctx)
    hit, sleep = ctx.event.hits
    for field in ("threshold", "baseline", "current", "deterioration"):
        changed = replace(hit, **{field: F(123, 101)})
        other = replace(ctx.event, hits=(changed, sleep))
        assert _digest(replace(ctx, event=other)) != _digest(ctx)


def test_future_synthetic_visit_preserves_history() -> None:
    original, = evaluate(DATA)
    later, = evaluate(append_checkin(DATA, replace(_visit(6), pain=F(9))))
    assert len(later.events) == len(original.events) + 1
    for i, event in enumerate(original.events):
        before = chart_context(original, event)
        after = chart_context(later, later.events[i])
        assert _digest(before) == _digest(after)
    early = chart_context(later, later.events[0])
    assert early.baseline is None and len(early.history) == 1
    hit, = early.event.hits
    changed = replace(hit, matched_phrases=("chest pain",))
    assert _digest(replace(early, event=replace(early.event, hits=(changed,)))) != _digest(early)
