"""Streamlit entry point for the fictional monitoring dashboard."""

import streamlit as st

from mindstride.ui.navigation import sidebar
from mindstride.ui.views import dashboard

st.set_page_config(page_title="Mindstride Alerts", page_icon=":material/monitor_heart:",
                   layout="wide", initial_sidebar_state="expanded")
data, results = sidebar()
if st.session_state.error:
    st.error(st.session_state.error)
if data is None:
    st.header("Load a workbook")
    st.write("Use the sidebar to choose the local sample or upload a fictional XLSX workbook.")
else:
    dashboard(data, results)
