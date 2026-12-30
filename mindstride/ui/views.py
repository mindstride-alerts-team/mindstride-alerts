"""Dashboard screens. Only the domain engine determines triggers."""

import re
from collections import Counter
from datetime import date

import streamlit as st

from mindstride.engine import chart_context
from mindstride.models import AlertEvent, Baseline, CheckIn, Dataset, Evaluation, RuleCode
from .charts import METRICS, OFFSETS, UNITS, activity, number, trend, value_of
from .navigation import go, period

FILTERS = ("All patients", "With historical alerts", "Without historical alerts")
RULES = {
    "Mood": "Mood falls at least 2 points below baseline.",
    "Pain": "Pain rises at least 3 points above baseline.",
    "Sleep": "Sleep is at least 2.5 hours below baseline on two consecutive actual check-ins. "
             "A missed day does not interrupt the pair. A blank sleep reading does.",
}


def statistics(results: tuple[Evaluation, ...]) -> tuple[int, int, int, int]:
    """Count patients separately from events and individual rule hits."""
    return (len(results), sum(r.has_historical_alert for r in results),
            sum(r.latest_has_alert is True for r in results), sum(len(r.events) for r in results))


def filtered(results: tuple[Evaluation, ...], query: str, group: str) -> list[Evaluation]:
    """Filter the directory by ID substring and recorded alert history."""
    return [r for r in results if query.strip().casefold() in r.patient_id.casefold()
            and (group == FILTERS[0] or r.has_historical_alert == (group == FILTERS[1]))]


def _dark() -> bool:
    return st.context.theme.type == "dark"


def _latest(result: Evaluation) -> str:
    return {True: "Latest trigger", False: "No latest trigger", None: "No check-ins"}[result.latest_has_alert]


def _rules(event: AlertEvent) -> str:
    return " + ".join(h.code.value.title() for h in event.hits)


def _badge(event: AlertEvent) -> None:
    urgent = any(h.code == RuleCode.EMERGENCY for h in event.hits)
    st.badge(_rules(event), color="red" if urgent else "orange",
             icon=":material/priority_high:" if urgent else ":material/history:")


def _events(events: list[AlertEvent], prefix: str) -> None:
    if not events:
        st.caption("No historical alerts recorded.")
    for event in events:
        a, b, c, d = st.columns([1, 1.3, 2, 1.2], vertical_alignment="center")
        a.text(event.patient_id)
        b.write(f"{event.date:%b %d, %Y}")
        with c:
            _badge(event)
        d.button("Evidence", key=prefix + event.event_id, icon=":material/arrow_forward:",
                 icon_position="right", on_click=go, args=("Alert center",),
                 kwargs={"event": event.event_id})


def _overview(results: tuple[Evaluation, ...], events: list[AlertEvent], days: list[date]) -> None:
    title, link = st.columns([4, 1], vertical_alignment="center")
    title.header("Overview")
    link.button("View patients", icon=":material/group:", on_click=go, args=("Patients",))
    counts_by_patient = statistics(results)
    without = counts_by_patient[0] - counts_by_patient[1]
    st.caption(f"{period(days)}  ·  {without} patients without historical alerts")
    labels = ("Total patients", "With historical alerts", "Latest check-in triggers", "Alert events")
    for col, label, count in zip(st.columns(4), labels, counts_by_patient):
        col.metric(label, count, border=True)
    left, right = st.columns([2, 1])
    with left.container(border=True):
        st.subheader("Alert activity")
        mode = st.radio("Activity", ["Alert events", "Rule hits"], horizontal=True,
                        label_visibility="collapsed")
        st.plotly_chart(activity(events, days, mode == "Rule hits", _dark()), theme="streamlit",
                        config={"displayModeBar": False})
    with right.container(border=True):
        counts = Counter(h.code for e in events for h in e.hits)
        st.subheader("Rule distribution")
        st.caption(f"{counts.total()} individual hits · {len(events)} events")
        for code in RuleCode:
            count = counts[code]
            st.progress(count / max(1, counts.total()), text=f"{code.value.title()}   ·   {count}")
    with st.container(border=True):
        st.subheader("Recent alerts")
        _events(events[:4], "recent")
        st.button("All alert events", on_click=go, args=("Alert center",), type="tertiary")


def _directory(results: tuple[Evaluation, ...]) -> None:
    st.header("Patients")
    a, b = st.columns(2)
    state = st.session_state
    state.search = a.text_input("Search patient ID", value=state.get("search", ""), key="query")
    state.group = b.selectbox("Alert history", FILTERS,
                              index=FILTERS.index(state.get("group", FILTERS[0])), key="filter")
    rows = filtered(results, state.search, state.group)
    st.caption(f"{len(rows)} of {len(results)} patients · No trigger does not establish recovery.")
    with st.container(border=True):
        widths = [1, 1.4, 1.6, 1]
        for col, title in zip(st.columns(widths), ("Patient ID", "Historical events", "Latest check-in", "Details")):
            col.markdown(f"**{title}**")
        if not rows:
            st.write("No matching patients.")
        for row in rows:
            a, b, c, d = st.columns(widths, vertical_alignment="center")
            a.text(row.patient_id)
            if row.events:
                b.badge(f"{len(row.events)} historical", color="orange", icon=":material/history:")
            else:
                b.caption("0 · No historical alert")
            c.write(_latest(row))
            d.button("Open", key="patient-" + row.patient_id, icon=":material/chevron_right:",
                     icon_position="right", on_click=go, args=("Patient",),
                     kwargs={"patient": row.patient_id})


def _reading(visit: CheckIn, metric: str) -> str:
    value = value_of(visit, metric)
    return "Missing" if value is None else f"{number(value)} {UNITS[metric]}"


def _plot(metric: str, visits: tuple[CheckIn, ...], base: Baseline | None,
          events: tuple[AlertEvent, ...], large: bool = False) -> None:
    mean = value_of(base, metric)
    if mean is None:
        st.caption("Baseline and threshold unavailable")
    else:
        limit = mean + OFFSETS[metric]
        outside = limit < (1 if metric == "Mood" else 0) or (metric == "Pain" and limit > 10)
        st.caption(f"Baseline {number(mean)} {UNITS[metric]}  ·  Threshold {number(limit)}"
                   + (" (outside scale)" if outside else ""))
    st.plotly_chart(trend(metric, visits, base, events, _dark(), large), theme="streamlit",
                    config={"displaylogo": False, "displayModeBar": large, "scrollZoom": large,
                            "doubleClick": "reset", "responsive": True})
    blanks = [v.date.isoformat() for v in visits if value_of(v, metric) is None]
    if blanks:
        st.caption("Missing reading · " + ", ".join(blanks))
    for a, b in zip(visits, visits[1:]):
        if (b.date - a.date).days > 1:
            st.caption(f"No check-in between {a.date} and {b.date}")


def _legend() -> None:
    st.caption("Shading · baseline collection　 ┄ Baseline　 ⋯ Threshold　 ○ Alert trigger　 "
               "◇ Prior sleep evidence　 | Missing reading")


def _patient(result: Evaluation, data: Dataset) -> None:
    visits = tuple(v for v, _ in result.outcomes)
    st.text(f"Patients  /  {result.patient_id}")
    st.button("Back to patients", type="tertiary", icon=":material/arrow_back:",
              on_click=go, args=("Patients",))
    st.header("Patient " + _escape(result.patient_id))
    st.caption(f"{period([v.date for v in visits])}   ·   {_latest(result)}   ·   "
               f"Historical events · {len(result.events)}")
    patient = next(p for p in data.patients if p.patient_id == result.patient_id)
    with st.container(border=True):
        st.markdown("**Patient context**")
        st.text(" ".join(value for _, value in patient.context) or "No context provided")
    if not visits:
        st.write("No check-ins. Baselines unavailable.")
        return
    st.subheader("Full patient history")
    _legend()
    with st.container(horizontal=True, wrap=True):
        for metric in METRICS:
            with st.container(border=True, width=335):
                st.subheader(metric)
                _plot(metric, visits, result.baseline, result.events)
                st.button(f"Explore {metric.lower()}", icon=":material/open_in_full:",
                          on_click=go, args=("Trend",), kwargs={"metric": metric}, width="stretch")
    st.subheader("Alert timeline")
    _events(list(reversed(result.events)), "timeline")
    with st.expander("Raw observations"):
        st.dataframe([{"Date": v.date, **{m: str(value_of(v, m)) if value_of(v, m) is not None
                                          else "Missing" for m in METRICS},
                       "Symptoms": v.symptoms} for v in visits], hide_index=True)


def _escape(text: str) -> str:
    """Keep workbook identifiers literal in Markdown-capable controls."""
    return re.sub(r"([^\w\s])", r"\\\1", text)


def _evidence(event: AlertEvent, metric: str | None = None) -> None:
    for hit in event.hits:
        name = hit.code.value.title()
        if metric and name != metric:
            continue
        if hit.code == RuleCode.EMERGENCY:
            st.error("Emergency phrase matched · " + ", ".join(hit.matched_phrases))
            continue
        unit = "h" if name == "Sleep" else "points"
        st.markdown(f"**{name}** · Observed {number(hit.current)} {UNITS[name]} · "
                    f"Baseline {number(hit.baseline)} · Deterioration {number(hit.deterioration)} "
                    f"{unit} · Trigger ≥ {number(hit.threshold)} {unit}")
        st.caption("   /   ".join(f"{v.date} · {_reading(v, name)}" for v in hit.observations))


def _expanded(result: Evaluation) -> None:
    state = st.session_state
    metric = state.metric
    st.text(f"Patients  /  {result.patient_id}  /  {metric} detail")
    st.button("Back to patient", type="tertiary", icon=":material/arrow_back:",
              on_click=go, args=("Patient",))
    left, right = st.columns([2, 1])
    left.header(f"{metric} detail")
    with right:
        other = st.radio("Metric", METRICS, index=METRICS.index(metric), horizontal=True,
                         label_visibility="collapsed", key="switch-" + metric)
        if other != metric:
            state.metric = other
            st.rerun()
    visits = tuple(v for v, _ in result.outcomes)
    st.write(RULES[metric])
    with st.container(border=True):
        _plot(metric, visits, result.baseline, result.events, True)
        _legend()
        st.caption("Drag to zoom. Double-click to reset. Numeric rules start on visit four.")
    index = st.selectbox("Inspect observation", range(len(visits)), index=len(visits)-1,
                         format_func=lambda i: visits[i].date.isoformat(),
                         key="inspect-" + result.patient_id)
    visit, event = result.outcomes[index]
    mean = value_of(result.baseline, metric) if index >= 2 else None
    value = value_of(visit, metric)
    delta = value - mean if value is not None and mean is not None else None
    limit = mean + OFFSETS[metric] if mean is not None else None
    for col, label, display in zip(st.columns(4), ("Observed", "Baseline", "Change", "Threshold"),
                                   (_reading(visit, metric), number(mean), number(delta), number(limit))):
        col.metric(label, display, border=True)
    if event:
        _badge(event)
        if not any(h.code.value.title() == metric for h in event.hits):
            st.write(f"No {metric.lower()} trigger on this visit.")
        _evidence(event, metric)
    else:
        st.write("No alert triggered on this check-in.")
    if metric == "Sleep" and index >= 3:
        st.caption(f"Prior actual visit · {visits[index - 1].date} · "
                   f"{_reading(visits[index - 1], metric)}")
    if index < 3:
        st.caption("Baseline collection · Numeric rules do not apply to this visit.")
    elif delta is None:
        st.caption("Comparison unavailable because a measurement or baseline is missing.")
    elif metric == "Sleep" and not (event and any(h.code == RuleCode.SLEEP for h in event.hits)):
        st.caption("No sleep trigger. Both readings must qualify.")


def _alerts(results: tuple[Evaluation, ...], events: list[AlertEvent]) -> None:
    st.header("Alert center")
    if not events:
        st.write("No historical alert events.")
        return
    state = st.session_state
    selected = next((e for e in events if e.event_id == state.get("event")), events[0])
    left, right = st.columns([1, 2])
    with left.container(border=True):
        st.subheader("Event history")
        st.caption(f"{len(events)} events · Newest first")
        for e in events:
            st.button(f"{e.date:%b %d, %Y} · {_escape(e.patient_id)} · {_rules(e)}",
                      icon=":material/priority_high:" if any(h.code == RuleCode.EMERGENCY for h in e.hits)
                      else ":material/history:", width="stretch", key="alert-" + e.event_id,
                      type="primary" if e == selected else "secondary",
                      on_click=go, args=("Alert center",), kwargs={"event": e.event_id})
    with right.container(border=True):
        st.subheader(f"{_escape(selected.patient_id)} · {selected.date:%B %d, %Y}")
        _badge(selected)
        _evidence(selected)
        result = next(r for r in results if r.patient_id == selected.patient_id)
        context = chart_context(result, selected)
        st.markdown(f"**Evidence through {selected.date}**")
        metrics = [h.code.value.title() for h in selected.hits if h.code != RuleCode.EMERGENCY]
        metric = st.radio("Preview metric", metrics or METRICS, horizontal=True,
                          key="preview-" + selected.event_id, label_visibility="collapsed")
        _plot(metric, context.history, context.baseline, (selected,))
        _legend()
        st.button("Open full patient history", on_click=go, args=("Patient",),
                  kwargs={"patient": selected.patient_id})
        st.caption("Verified AI summary and summary source · Awaiting integration")


def dashboard(data: Dataset, results: tuple[Evaluation, ...]) -> None:
    """Render exactly one screen, with contextual routes outside the directory."""
    page = st.session_state.page
    events = sorted((e for r in results for e in r.events),
                    key=lambda e: (-e.date.toordinal(), e.patient_id))
    if page == "Overview":
        _overview(results, events, sorted({v.date for v in data.checkins}))
    elif page == "Patients":
        _directory(results)
    elif page in ("Patient", "Trend"):
        result = next(r for r in results if r.patient_id == st.session_state.patient)
        if page == "Patient":
            _patient(result, data)
        else:
            _expanded(result)
    elif page == "Alert center":
        _alerts(results, events)
    else:
        st.header("Delivery")
        with st.container(border=True):
            st.subheader("Email delivery is disabled")
            st.write("Email preview and inline evidence charts will be available after integration.")
            st.button("Send email", disabled=True, icon=":material/mail:")
        st.subheader("Delivery status and history")
        st.caption("The dashboard is not connected to the delivery ledger.")
