"""Plotly views of recorded visits and engine evidence, without rule evaluation."""

from collections import Counter
from datetime import date, datetime, time, timedelta
from fractions import Fraction

import plotly.graph_objects as go

from mindstride.models import AlertEvent, Baseline, CheckIn, Measurement, RuleCode

METRICS = ("Mood", "Pain", "Sleep")
FIELDS = {"Mood": "mood", "Pain": "pain", "Sleep": "sleep_hours"}
COLORS = {"Mood": "#8B5CF6", "Pain": "#EA580C", "Sleep": "#2563EB"}
DARK = {"Mood": "#B794FF", "Pain": "#FF9966", "Sleep": "#70ADFF"}
OFFSETS = {"Mood": Fraction(-2), "Pain": Fraction(3), "Sleep": Fraction(-5, 2)}
UNITS = {"Mood": "/ 5", "Pain": "/ 10", "Sleep": "h"}


def number(value: Measurement) -> str:
    """Round only for display, using the same precision as summaries."""
    return "Unavailable" if value is None else f"{round(value * 100) / 100:.2f}"


def value_of(record: CheckIn | Baseline | None, metric: str) -> Measurement:
    """Return the requested measurement without imputing missing data."""
    return getattr(record, FIELDS[metric], None)


def _style(fig: go.Figure, dark: bool, height: int) -> None:
    ink = "#DCE6F2" if dark else "#475569"
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Arial, sans-serif", size=12),
        hoverlabel=dict(bgcolor="#142033" if dark else "white", font_color=ink),
        margin=dict(t=18, l=12, r=16, b=8), height=height, showlegend=False,
        xaxis=dict(type="date", tickformat="%b %d", nticks=6, showgrid=False,
                   automargin=True, tickangle=0),
        yaxis=dict(gridcolor="rgba(128,145,164,0.23)", zeroline=False,
                   automargin=True),
    )


def activity(events: list[AlertEvent], days: list[date], hits: bool, dark: bool) -> go.Figure:
    """Count events or individual hits by date, including inactive visit dates."""
    counts = Counter()
    for event in events:
        counts[event.date] += len(event.hits) if hits else 1
    label = "Rule hits" if hits else "Events"
    fig = go.Figure(go.Bar(
        x=days, y=[counts[d] for d in days], name=label,
        marker_color="#34D399" if dark else "#047857",
        hovertemplate="%{x|%b %d, %Y} · " + label + " %{y}<extra></extra>",
    ))
    _style(fig, dark, 190)
    if len(days) < 8:
        fig.update_xaxes(tickmode="array", tickvals=days)
    fig.update_layout(bargap=.48, barcornerradius=5)
    fig.update_yaxes(rangemode="tozero", tickformat="d", dtick=1 if max(counts.values(), default=0) < 8 else None)
    return fig


def trend(metric: str, visits: tuple[CheckIn, ...], base: Baseline | None,
          events: tuple[AlertEvent, ...], dark: bool = False, large: bool = False) -> go.Figure:
    """Draw one chronological patient history. Events supply every alert marker."""
    fig = go.Figure()
    _style(fig, dark, 360 if large else 210)
    if not visits:
        return fig
    color = (DARK if dark else COLORS)[metric]
    days, values = [], []
    for visit in visits:
        # A single null breaks even a long interval without expanding every day.
        if days and (visit.date - days[-1]).days > 1:
            days.append(days[-1] + timedelta(days=1))
            values.append(None)
        days.append(visit.date)
        value = value_of(visit, metric)
        values.append(float(value) if value is not None else None)
    fig.add_trace(go.Scatter(
        x=days, y=values, mode="lines+markers", name=metric, connectgaps=False,
        line=dict(color=color, width=3, shape="linear"), marker=dict(size=8),
        hovertemplate="%{x|%b %d, %Y}<br>" + metric + " %{y} " + UNITS[metric] + "<extra></extra>",
    ))
    half = timedelta(hours=12)
    start = datetime.combine(days[0], time.min) - half
    end = datetime.combine(days[-1], time.min) + half
    fig.update_xaxes(range=[start, end])
    if len(days) <= 8:
        fig.update_xaxes(tickmode="array", tickvals=days if large or len(days) < 5 else days[::2])
    fig.add_vrect(x0=start, x1=datetime.combine(visits[:3][-1].date, time.min) + half,
                  fillcolor="#94A3B8", opacity=.16, line_width=0, layer="below")
    mean = value_of(base, metric)
    low, high = {"Mood": (1, 5), "Pain": (0, 10), "Sleep": (0, 8)}[metric]
    if metric == "Sleep":
        high = max([high] + [v for v in values if v is not None])
    if mean is not None:
        limit = mean + OFFSETS[metric]
        for level, dash, ink, name in (
            (mean, "dash", "#94A3B8" if dark else "#64748B", "Baseline"),
            (limit, "dot", "#FBBF24" if dark else "#D97706", "Threshold"),
        ):
            # Out-of-scale thresholds are stated in the caption instead of clamped.
            if low <= level <= high:
                fig.add_shape(type="line", name=name, x0=visits[2].date, x1=end,
                              y0=float(level), y1=float(level), line=dict(color=ink, dash=dash, width=2))
    for visit in visits:
        if value_of(visit, metric) is None:
            fig.add_vline(x=visit.date, line_dash="dot", line_color=color, line_width=1)
    triggers, support = {}, {}
    for event in events:
        for hit in event.hits:
            if hit.code == RuleCode(metric.upper()):
                triggers[event.date] = float(hit.current)
                if metric == "Sleep":
                    prior = hit.observations[0]
                    support[prior.date] = float(prior.sleep_hours)
    for points, label, symbol in ((support, "Sleep support", "diamond-open"),
                                  (triggers, "Alert trigger", "circle-open")):
        if points:
            fig.add_scatter(x=list(points), y=list(points.values()), name=label, mode="markers",
                            marker=dict(symbol=symbol, size=15, line_width=2.5,
                                        color="#FDA4AF" if dark else "#DC2626"),
                            hovertemplate=label + " · %{x|%b %d} · %{y}<extra></extra>")
    pad = (high - low) * .08
    fig.update_yaxes(range=[low - pad, high + pad], dtick=1 if metric == "Mood" else None,
                     title_text="Hours" if metric == "Sleep" else "Points")
    return fig


def combined(visits: tuple[CheckIn, ...], base: Baseline | None,
             events: tuple[AlertEvent, ...], metrics: tuple[str, ...] = METRICS,
             dark: bool = False) -> go.Figure:
    """Stack the same evidence traces on linked dates and independent scales."""
    from plotly.subplots import make_subplots

    fig = make_subplots(rows=len(metrics), cols=1, shared_xaxes=True,
                        vertical_spacing=.09, subplot_titles=metrics)
    _style(fig, dark, 215 * len(metrics) + 45)
    fig.update_layout(margin_t=40)
    for row, metric in enumerate(metrics, 1):
        panel = trend(metric, visits, base, events, dark, large=True)
        for trace in panel.data:
            fig.add_trace(trace, row=row, col=1)
        for shape in panel.layout.shapes:
            props = shape.to_plotly_json()
            # Preserve panel-relative shading and vertical lines on each subplot.
            suffix = str(row) if row > 1 else ""
            props["xref"] = "x" + suffix
            props["yref"] = "y" + suffix + (" domain" if shape.yref == "y domain" else "")
            fig.add_shape(**props)
        fig.update_yaxes(panel.layout.yaxis.to_plotly_json(), row=row, col=1)
        fig.update_xaxes(panel.layout.xaxis.to_plotly_json(), row=row, col=1)
    return fig
