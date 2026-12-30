"""Dashboard screens. Only the domain engine determines triggers."""

import re
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from functools import partial

import streamlit as st

from mindstride.engine import chart_context
from mindstride.models import AlertEvent, Baseline, CheckIn, Dataset, Evaluation, RuleCode, RuleHit
from .charts import METRICS, OFFSETS, UNITS, activity, combined, number, trend, value_of
from .navigation import back, go, period

FILTERS = ("All patients", "With historical alerts", "Without historical alerts", "Latest triggers")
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
            and (group == FILTERS[0] or (group == FILTERS[3] and r.latest_has_alert is True)
                 or (group in FILTERS[1:3] and r.has_historical_alert == (group == FILTERS[1])))]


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


def _back() -> None:
    routes = st.session_state.get("routes", [])
    if routes:
        parent = routes[-1]["page"]
        st.button("Back to " + parent.lower(), icon=":material/arrow_back:", type="tertiary",
                  key="back", on_click=back)


def _events(events: list[AlertEvent], prefix: str) -> None:
    if not events:
        st.caption("No matching historical events.")
    with st.container(key=prefix):
        for event in events:
            emergency = any(h.code == RuleCode.EMERGENCY for h in event.hits)
            label = f"**{_escape(event.patient_id)}**  *{event.date:%b %d, %Y}*  "
            label += (":red[Historical event]" if emergency else ":orange[Historical alert]")
            label += " · " + _rules(event)
            st.button(label, key=prefix + event.event_id, width="stretch",
                      icon=":material/priority_high:" if emergency else ":material/history:",
                      on_click=go, args=("Alert details",), kwargs={"event": event.event_id})


def _open_directory(group: str) -> None:
    go("Patients", group=group, search="")


def _open_alerts(rule: str) -> None:
    go("Alert center", rule=rule, event_search="", ordering="Newest first")


def _overview(results: tuple[Evaluation, ...], events: list[AlertEvent], days: list[date]) -> None:
    counts = statistics(results)
    with st.container(key="hero"):
        title, pulse = st.columns([3, 1], vertical_alignment="center")
        title.header("Overview")
        title.caption(f"{period(days)}  ·  {counts[0] - counts[1]} patients without historical alerts")
        pulse.image(str(Path(__file__).with_name("pulse.svg")), width="stretch")
    labels = ("Total patients", "Patients with alerts", "Latest triggers", "Alert events")
    icons = ("group", "history", "notifications_active", "event_note")
    with st.container(key="kpis"):
        for i, col in enumerate(st.columns(4)):
            col.button(f"**{counts[i]}** {labels[i]}  ›", key=f"kpi-{i}",
                       icon=f":material/{icons[i]}:", width="stretch",
                       on_click=_open_directory if i < 3 else _open_alerts,
                       args=((FILTERS[0], FILTERS[1], FILTERS[3], "All rules")[i],))
    left, right = st.columns([2, 1])
    with left.container(border=True):
        st.subheader("Alert activity")
        choices = ["Alert events", "Rule hits"]
        mode = st.radio("Activity", choices, horizontal=True,
                        index=choices.index(st.session_state.get("activity", choices[0])),
                        label_visibility="collapsed", key="activity_mode")
        st.session_state.activity = mode
        st.plotly_chart(activity(events, days, mode == "Rule hits", _dark()),
                        config={"displayModeBar": False})
    with right.container(border=True):
        hits = Counter(h.code for e in events for h in e.hits)
        st.subheader("Rule distribution")
        st.caption(f"{hits.total()} individual hits · {len(events)} events")
        with st.container(key="rules"):
            for code, icon in zip(RuleCode, ("bolt", "mood", "bedtime", "priority_high")):
                name = code.value.title()
                st.button(f"**{name}** · {hits[code]} hit{'s' if hits[code] != 1 else ''}", key="rule-" + name,
                          icon=f":material/{icon}:", width="stretch", on_click=_open_alerts,
                          args=(name,))
    st.subheader("Recent alerts")
    _events(events[:4], "recent")
    st.button("All alert events", on_click=_open_alerts, args=("All rules",), type="tertiary")


def _directory(results: tuple[Evaluation, ...]) -> None:
    _back()
    st.header("Patients")
    a, b = st.columns(2)
    state = st.session_state
    state.search = a.text_input("Search patient ID", value=state.get("search", ""), key="query")
    state.group = b.selectbox("Alert history", FILTERS,
                              index=FILTERS.index(state.get("group", FILTERS[0])), key="filter")
    rows = filtered(results, state.search, state.group)
    st.caption(f"{len(rows)} of {len(results)} patients · No trigger does not establish recovery.")
    with st.container(key="rows"):
        if not rows:
            st.write("No matching patients.")
        for row in rows:
            count = len(row.events)
            history = f"{count} historical alert{'s' if count != 1 else ''}" if count else "No historical alerts"
            label = f"**{_escape(row.patient_id)}**  *{history}*  {_latest(row)}"
            st.button(label, key="patient-" + row.patient_id, icon=":material/person_outline:",
                      width="stretch", on_click=go, args=("Patient",), kwargs={"patient": row.patient_id})


def _reading(visit: CheckIn, metric: str) -> str:
    value = value_of(visit, metric)
    if value is None:
        return "Missing"
    return number(value).rstrip("0").rstrip(".") + " " + UNITS[metric]


def _inspect_point(metric: str, visits: tuple[CheckIn, ...]) -> None:
    """Navigate from a plotted point to its recorded date, including sleep support."""
    points = st.session_state["preview-point-" + metric].selection.points
    if points:
        day = str(points[-1].get("x", ""))[:10]
        for i, visit in enumerate(visits):
            if visit.date.isoformat() == day:
                st.session_state["inspect-" + visit.patient_id] = i
                break
        go("Trend", metric=metric)


def _plot(metric: str, visits: tuple[CheckIn, ...], base: Baseline | None,
          events: tuple[AlertEvent, ...], large: bool = False, preview: bool = False) -> None:
    mean = value_of(base, metric)
    if mean is None:
        st.caption("Baseline and threshold unavailable")
    else:
        limit = mean + OFFSETS[metric]
        outside = limit < (1 if metric == "Mood" else 0) or (metric == "Pain" and limit > 10)
        st.caption(f"Baseline {number(mean)} {UNITS[metric]}  ·  Threshold {number(limit)}"
                   + (" (outside scale)" if outside else ""))
    # Point selection complements the keyboard-accessible full-width heading.
    select = partial(_inspect_point, metric, visits) if preview else "ignore"
    st.plotly_chart(trend(metric, visits, base, events, _dark(), large), theme="streamlit",
                    key="preview-point-" + metric if preview else None,
                    on_select=select, selection_mode="points",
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


def _missing_days(visits: tuple[CheckIn, ...]) -> list[str]:
    gaps = []
    for a, b in zip(visits, visits[1:]):
        if (b.date - a.date).days > 1:
            start, end = a.date + timedelta(days=1), b.date - timedelta(days=1)
            gaps.append(str(start) if start == end else f"{start} to {end}")
    return gaps


def history_rows(result: Evaluation) -> list[dict[str, str]]:
    """Display real visits only, leaving absent days out of the observation table."""
    return [{"Date": str(visit.date), **{m: _reading(visit, m) for m in METRICS},
             "Symptoms": visit.symptoms or "—", "Triggered rules": _rules(event) if event else "None"}
            for visit, event in result.outcomes]


def _patient(result: Evaluation, data: Dataset) -> None:
    visits = tuple(v for v, _ in result.outcomes)
    st.text(f"Patients  /  {result.patient_id}")
    _back()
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
    left, right = st.columns([3, 1], vertical_alignment="center")
    left.subheader("Full patient history")
    right.button("Combined trends", icon=":material/stacked_line_chart:",
                 on_click=go, args=("Combined",), width="stretch")
    _legend()
    with st.container(horizontal=True, wrap=True, key="cards"):
        for metric in METRICS:
            with st.container(border=True, width=335):
                st.button(f"**{metric}** · Explore trend", key="explore-" + metric,
                          icon=":material/open_in_full:", on_click=go, args=("Trend",),
                          kwargs={"metric": metric}, width="stretch")
                _plot(metric, visits, result.baseline, result.events, preview=True)
    st.subheader("Alert timeline")
    _events(list(reversed(result.events)), "timeline")
    st.subheader("Check-in history")
    for gap in _missing_days(visits):
        st.caption(f"No check-in · {gap}")
    st.dataframe(history_rows(result), hide_index=True, height=min(355, 40 + 35 * len(visits)),
                 width="stretch")


def _stack(visits: tuple[CheckIn, ...], base: Baseline | None,
           events: tuple[AlertEvent, ...], metrics: tuple[str, ...]) -> None:
    _legend()
    st.plotly_chart(combined(visits, base, events, metrics, _dark()),
                    config={"displaylogo": False, "scrollZoom": True, "doubleClick": "reset"})
    st.caption("Drag across dates to zoom all panels. Double-click to reset.")
    for gap in _missing_days(visits):
        st.caption(f"No check-in · {gap}")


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
    _back()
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
    inspect_key = "inspect-" + result.patient_id
    if inspect_key not in state:
        state[inspect_key] = len(visits) - 1
    index = st.selectbox("Inspect observation", range(len(visits)),
                         format_func=lambda i: visits[i].date.isoformat(),
                         key=inspect_key)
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


def _alerts(events: list[AlertEvent]) -> None:
    _back()
    st.header("Alert center")
    state = st.session_state
    emergencies = sum(any(h.code == RuleCode.EMERGENCY for h in e.hits) for e in events)
    st.caption(f"{len(events)} historical events  ·  {sum(len(e.hits) for e in events)} rule hits  ·  "
               f"Historical emergency matches · {emergencies}")
    rules = ["All rules", *(code.value.title() for code in RuleCode)]
    orders = ["Newest first", "Emergency first"]
    a, b, c = st.columns([2, 1, 1])
    state.event_search = a.text_input("Search patient, date or rule", state.get("event_search", ""),
                                      key="event-query")
    state.rule = b.selectbox("Triggered rule", rules, index=rules.index(state.get("rule", rules[0])),
                             key="event-rule")
    state.ordering = c.selectbox("Sort events", orders,
                                 index=orders.index(state.get("ordering", orders[0])), key="order")
    rows = [e for e in events if (state.rule == rules[0] or state.rule in _rules(e))
            and state.event_search.strip().casefold() in
            f"{e.patient_id} {e.date} {e.date:%b %d, %Y} {_rules(e)}".casefold()]
    if state.ordering == orders[1]:
        rows.sort(key=lambda e: not any(h.code == RuleCode.EMERGENCY for h in e.hits))
    st.subheader(f"Event history · {len(rows)}")
    _events(rows, "events")


def _details(result: Evaluation, event: AlertEvent) -> None:
    context = chart_context(result, event)
    st.caption("Alert center  /  Alert details")
    _back()
    heading, patient = st.columns([3, 1], vertical_alignment="center")
    heading.header(f"Alert details · {event.date:%b %d, %Y}")
    patient.button(f"Patient {_escape(event.patient_id)}  ›", icon=":material/person:",
                   key="event-patient", on_click=go, args=("Patient",),
                   kwargs={"patient": event.patient_id}, width="stretch")
    st.caption("Historical event · Recorded at the selected check-in")
    _badge(event)
    st.subheader("Why this alert was triggered")
    for hit in event.hits:
        if hit.code == RuleCode.EMERGENCY:
            with st.container(border=True):
                st.error("Historical emergency phrase · " + ", ".join(hit.matched_phrases))
                st.markdown("**Original symptoms**")
                st.text(event.checkin.symptoms)
                st.write("The recorded text contains an approved phrase. This rule applies on every visit.")
                if context.baseline is None:
                    st.caption("Numeric baseline unavailable. Fewer than three check-ins had been recorded.")
    numeric = [h for h in event.hits if h.code != RuleCode.EMERGENCY]
    if numeric:
        for col, hit in zip(st.columns(len(numeric)), numeric):
            with col.container(border=True):
                _numeric_card(hit)
    if not numeric:
        st.caption(f"Recorded through {event.date} · Numeric readings did not determine this event.")
    else:
        st.subheader(f"Evidence through {event.date}")
    metrics = tuple(h.code.value.title() for h in numeric) or METRICS
    options = (("Together",) if len(metrics) > 1 else ()) + metrics
    if not numeric:
        options = ("Symptoms only",) + options
    choice = st.radio("View evidence", options, horizontal=True, key="preview-" + event.event_id,
                      label_visibility="collapsed") if len(options) > 1 else options[0]
    if choice == "Together":
        _stack(context.history, context.baseline, (event,), metrics)
    elif choice != "Symptoms only":
        _plot(choice, context.history, context.baseline, (event,), True)
        _legend()
    st.caption("Verified AI summary and source · Awaiting integration")
    st.caption("Email preview, inline charts and delivery status · Sending disabled")


def _numeric_card(hit: RuleHit) -> None:
    name = hit.code.value.title()
    rising = hit.code == RuleCode.PAIN
    limit = hit.baseline + hit.threshold if rising else hit.baseline - hit.threshold
    unit = "h" if name == "Sleep" else "points"
    st.markdown(f"**{name} · {'Increase' if rising else 'Decrease'} ({unit})**")
    for col, label, value in zip(st.columns(3), ("Observed", "Baseline", "Deterioration"),
                                 (hit.current, hit.baseline, hit.deterioration)):
        col.metric(label, number(value))
    st.write(f"Required change ≥ {number(hit.threshold)} {unit} · "
             f"Threshold {'≥' if rising else '≤'} {number(limit)} {unit}")
    st.caption("   /   ".join(f"{v.date} · {_reading(v, name)}" for v in hit.observations))
    if name == "Sleep":
        st.write("Both consecutive recorded visits met the sleep decrease threshold.")
        for gap in _missing_days(hit.observations):
            st.caption(f"No check-in · {gap}. The two recorded visits are consecutive.")
    else:
        st.write(f"{name} was {number(hit.deterioration)} {unit} "
                 f"{'above' if rising else 'below'} baseline, meeting the required change.")


def dashboard(data: Dataset, results: tuple[Evaluation, ...]) -> None:
    """Render exactly one screen, with contextual routes outside the directory."""
    page = st.session_state.page
    events = sorted((e for r in results for e in r.events),
                    key=lambda e: (-e.date.toordinal(), e.patient_id))
    if page == "Overview":
        _overview(results, events, sorted({v.date for v in data.checkins}))
    elif page == "Patients":
        _directory(results)
    elif page in ("Patient", "Trend", "Combined"):
        result = next(r for r in results if r.patient_id == st.session_state.patient)
        if page == "Patient":
            _patient(result, data)
        elif page == "Combined":
            st.text(f"Patients  /  {result.patient_id}  /  Combined trends")
            _back()
            st.header("Combined trends")
            _stack(tuple(v for v, _ in result.outcomes), result.baseline, result.events, METRICS)
        else:
            _expanded(result)
    elif page == "Alert center":
        _alerts(events)
    elif page == "Alert details":
        event = next(e for e in events if e.event_id == st.session_state.event)
        _details(next(r for r in results if r.patient_id == event.patient_id), event)
    else:
        st.header("Delivery")
        with st.container(border=True):
            st.subheader("Email delivery is disabled")
            st.write("Email preview and inline evidence charts will be available after integration.")
            st.button("Send email", disabled=True, icon=":material/mail:")
        st.subheader("Delivery status and history")
        st.caption("The dashboard is not connected to the delivery ledger.")
