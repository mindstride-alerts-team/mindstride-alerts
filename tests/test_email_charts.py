"""Inspect Agg artists before cleanup and verify rendered PNGs."""

from dataclasses import replace
from datetime import date
from fractions import Fraction as F
from math import isnan

import pytest
from matplotlib.figure import Figure

from mindstride.email_charts import _draw, render_charts
from mindstride.engine import chart_context, evaluate
from mindstride.models import ChartContext, CheckIn, Dataset, Patient, RuleCode


def _visit(day: int, mood: int | None, sleep: str, pain: int = 1) -> CheckIn:
    return CheckIn(str(day), "A", date(2026, 1, day),
                   None if mood is None else F(mood), F(pain), F(sleep))


VISITS = (_visit(1, 4, "8.25"), _visit(2, None, "8.25"), _visit(3, 4, "4.5"),
          _visit(5, 2, "4.5", 4), _visit(6, 5, "9"))
RESULT = evaluate(Dataset((Patient("A"),), VISITS))[0]
CONTEXT = chart_context(RESULT, RESULT.events[0])


@pytest.mark.parametrize("code,base,limit,markers", [
    (RuleCode.PAIN, 1, 4, [4]), (RuleCode.MOOD, 4, 2, [2]),
    (RuleCode.SLEEP, 7, 4.5, [4.5, 4.5]),
])
def test_numeric_artists(code: RuleCode, base: int, limit: float, markers: list[float]) -> None:
    fig = Figure()
    hit = next(h for h in CONTEXT.event.hits if h.code == code)
    _draw(fig, CONTEXT, code, hit)
    ax = fig.axes[0]
    trend, baseline, threshold = ax.lines
    assert list(baseline.get_ydata()) == [base, base]
    assert list(threshold.get_ydata()) == [limit, limit]
    assert list(trend.get_xdata()) == [date(2026, 1, i) for i in range(1, 6)]
    assert isnan(trend.get_ydata()[3])
    if code == RuleCode.MOOD:
        assert isnan(trend.get_ydata()[1])
    assert list(ax.collections[0].get_offsets()[:, 1]) == markers
    assert list(ax.collections[0].get_offsets()[:, 0]) == [
        ax.convert_xunits(c.date) for c in hit.observations
    ]
    with pytest.raises(ValueError):
        replace(CONTEXT, history=VISITS)


def test_png_and_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    figures = []
    draw = Figure.draw

    def inspect(fig: Figure, renderer: object) -> None:
        figures.append(fig)
        draw(fig, renderer)

    monkeypatch.setattr(Figure, "draw", inspect)
    images = render_charts(CONTEXT)
    assert set(images) == {RuleCode.PAIN, RuleCode.MOOD, RuleCode.SLEEP}
    assert all(data.startswith(b"\x89PNG\r\n\x1a\n") for data in images.values())
    assert figures and all(not fig.axes for fig in figures)


def test_early_emergency() -> None:
    for mood in (None, F(2)):
        visit = replace(VISITS[0], mood=mood, sleep_hours=None, pain=None, symptoms="fainted")
        result = evaluate(Dataset((Patient("A"),), (visit,)))[0]
        context = ChartContext(result.events[0], (visit,))
        assert list(render_charts(context)) == ([] if mood is None else [RuleCode.MOOD])
        if mood:
            fig = Figure()
            _draw(fig, context, RuleCode.MOOD, None)
            assert [line.get_label() for line in fig.axes[0].lines] == ["Recorded", "Emergency match"]
