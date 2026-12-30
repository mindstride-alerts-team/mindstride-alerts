"""Session-local routing and explicit dataset replacement."""

from datetime import date
from pathlib import Path
from typing import BinaryIO

import streamlit as st

from mindstride.config import DISCLAIMER
from mindstride.engine import evaluate
from mindstride.ingestion import IngestionError, load_workbook_data
from mindstride.models import Dataset, Evaluation

LOCAL = Path(__file__).resolve().parents[2] / "data" / "Project 5 sample data.xlsx"
PAGES = {"Overview": "space_dashboard", "Patients": "group",
         "Alert center": "notifications", "Delivery": "outgoing_mail"}


def go(page: str, **selection: str) -> None:
    """Change screen before rendering, keeping directory preferences separate."""
    state = st.session_state
    if page in PAGES and not selection:
        state.routes = []
    else:
        route = {k: state[k] for k in ("page", "event", "patient", "metric") if k in state}
        state.routes = [*state.get("routes", []), route]
    state.update(page=page, **selection)


def back() -> None:
    """Restore the calling screen, including its selected event or patient."""
    state = st.session_state
    state.update(state.routes.pop())


def replace_dataset(source: Path | BinaryIO | None, label: str) -> None:
    """Invalidate all dataset-specific state, including on failed imports."""
    state = st.session_state
    for key in list(state):
        if key not in ("upload", "source"):
            del state[key]
    state.update(page="Overview", dataset=None, results=(), error="", label=label)
    if source is None:
        return
    try:
        data = load_workbook_data(source)
        state.update(dataset=data, results=evaluate(data))
    except IngestionError as exc:
        state.error = str(exc)
    except Exception:
        # Never expose parser traces or uploaded content to the browser.
        state.error = "Unable to open this workbook. Check the XLSX format and source sheets."


def _source_changed() -> None:
    if st.session_state.source == "Local":
        replace_dataset(LOCAL, "Local workbook")
    else:
        replace_dataset(st.session_state.get("upload"), "Uploaded workbook")


def period(days: list[date]) -> str:
    """Show the actual first and last visit dates."""
    return f"{min(days):%b %d, %Y} – {max(days):%b %d, %Y}" if days else "No check-ins"


def sidebar() -> tuple[Dataset | None, tuple[Evaluation, ...]]:
    """Render persistent navigation and dataset controls on every screen."""
    state = st.session_state
    if "dataset" not in state:
        replace_dataset(LOCAL, "Local workbook")
    with st.sidebar:
        with st.container(key="brand"):
            st.title("Mindstride Alerts")
        st.caption("FICTIONAL DATA   /   PROTOTYPE")
        active = "Patients" if state.page in ("Patient", "Trend", "Combined") else state.page
        if active == "Alert details":
            active = "Alert center"
        for page, icon in PAGES.items():
            st.button(page, icon=f":material/{icon}:", width="stretch", key=f"nav-{page}",
                      type="primary" if active == page else "tertiary",
                      on_click=go, args=(page,))
        st.divider()
        st.markdown("**Dataset**")
        choice = st.radio("Data source", horizontal=True, options=["Local", "Upload"],
                          key="source", on_change=_source_changed,
                          label_visibility="collapsed")
        if choice == "Upload":
            st.file_uploader("Fictional XLSX only", type=["xlsx"], key="upload",
                             on_change=_source_changed)
        elif state.error:
            st.button("Retry local workbook", on_click=_source_changed)
        if state.dataset:
            data = state.dataset
            st.badge(f"{state.label} loaded", icon=":material/check_circle:", color="green")
            st.write(f"{len(data.patients)} patients · {len(data.checkins)} check-ins")
            st.caption(period([v.date for v in data.checkins]))
        else:
            st.caption("No workbook loaded")
        st.caption("Theme · Open the top-right menu and choose Light or Dark.")
        st.info(DISCLAIMER)
    return state.dataset, state.results
