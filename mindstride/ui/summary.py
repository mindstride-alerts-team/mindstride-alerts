"""Explicit, session-local summary generation for the selected alert."""

import streamlit as st

from mindstride import summaries
from mindstride.models import AlertEvent, SummaryResult, SummarySource


def _request(event: AlertEvent) -> None:
    # Consume this once in the page body so the spinner appears with the action.
    st.session_state.summary_request = event


def alert_summary(event: AlertEvent) -> SummaryResult | None:
    """Show only this event's result, scoped to the current workbook session."""
    state = st.session_state
    # replace_dataset clears these before parsing, even if the replacement fails.
    # Immutable event keys include the evidence, not just the patient and date.
    results: dict[AlertEvent, SummaryResult] = state.setdefault("alert_summaries", {})
    with st.container(border=True):
        title, action = st.columns([2, 1], vertical_alignment="center")
        title.subheader("Alert summary")
        if state.pop("summary_request", None) == event:
            # Even a regeneration with identical output invalidates the preview.
            state.get("email_previews", {}).pop(event, None)
            with st.spinner("Generating and checking the summary against this alert…"):
                try:
                    results[event] = summaries.generate_summary(event)
                except Exception:
                    # Unexpected service errors may contain sensitive diagnostics.
                    results.pop(event, None)
                    st.error("Summary unavailable. Try again or review the evidence above.")

        result = results.get(event)
        action.button("Regenerate summary" if result else "Generate summary",
                      key="summary-" + event.event_id, on_click=_request, args=(event,),
                      icon=":material/refresh:" if result else ":material/description:",
                      width="stretch")
        if result is None:
            st.caption("Generate a summary for this event only. No email will be sent.")
            return None

        if result.source == SummarySource.VERIFIED_AI and result.ai_verified:
            st.badge("Verified AI summary", icon=":material/verified:", color="green")
        else:
            st.badge("Deterministic factual fallback", icon=":material/fact_check:", color="orange")
            st.caption("No verified AI result was available. This text was built locally "
                       "from the recorded alert evidence.")
        st.text(result.text)
        return result
