"""In-memory Agg charts for event-time snapshots. No pyplot or network state."""

from datetime import timedelta
from io import BytesIO
from math import nan

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.dates import DateFormatter
from matplotlib.figure import Figure

from .models import ChartContext, RuleCode, RuleHit

_METRICS = {
    RuleCode.PAIN: ("pain", "Pain (0–10)"),
    RuleCode.MOOD: ("mood", "Mood (1–5)"),
    RuleCode.SLEEP: ("sleep_hours", "Sleep (hours)"),
}


def _draw(fig: Figure, context: ChartContext, code: RuleCode, hit: RuleHit | None) -> None:
    field, label = _METRICS[code]
    ax = fig.subplots()
    dates, values = [], []
    for visit in context.history:
        # One missing point breaks a line even across a long calendar gap.
        if dates and (visit.date - dates[-1]).days > 1:
            dates.append(dates[-1] + timedelta(days=1))
            values.append(nan)
        dates.append(visit.date)
        value = getattr(visit, field)
        values.append(float(value) if value is not None else nan)
    ax.plot(dates, values, "o-", color="#176387", label="Recorded")
    base = hit.baseline if hit else getattr(context.baseline, field, None)
    if base is not None:
        ax.axhline(float(base), ls="--", color="#33735c", label="Baseline")
        if hit and hit.threshold is not None:
            limit = base + hit.threshold if code == RuleCode.PAIN else base - hit.threshold
            ax.axhline(float(limit), ls=":", color="#a65b00", label="Rule threshold")
    if hit:
        points = [(c.date, float(getattr(c, field))) for c in hit.observations
                  if getattr(c, field) is not None]
        if points:
            ax.scatter(*zip(*points), s=110, facecolors="none", edgecolors="#b22222",
                       linewidths=2, zorder=4, label="Trigger evidence")
    else:
        ax.axvline(context.event.date, ls=":", color="#b22222", label="Emergency match")
    ticks = [c.date for c in context.history]
    step = max(1, (len(ticks) + 5) // 6)
    ax.set_xticks(ticks[:-1:step] + [ticks[-1]])
    ax.xaxis.set_major_formatter(DateFormatter("%Y-%m-%d"))
    ax.tick_params(axis="x", labelrotation=25)
    ax.set_ylabel(label)
    ax.set_title(f"{label} through {context.event.date}", loc="left")
    ax.grid(axis="y", alpha=0.2)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.32), ncols=4, fontsize=9)


def render_charts(context: ChartContext) -> dict[RuleCode, bytes]:
    """Render triggered metrics, or all available trends for emergency alone."""
    hits = {h.code: h for h in context.event.hits if h.code in _METRICS}
    images = {}
    for code, (field, _) in _METRICS.items():
        if hits and code not in hits:
            continue
        if not hits and not any(getattr(c, field) is not None for c in context.history):
            continue
        # Standalone figures have no pyplot manager to close.
        fig = Figure(figsize=(8, 4.6), dpi=110, layout="constrained")
        try:
            canvas = FigureCanvasAgg(fig)
            _draw(fig, context, code, hits.get(code))
            with BytesIO() as stream:
                canvas.print_png(stream)
                images[code] = stream.getvalue()
        finally:
            fig.clear()
    return images
