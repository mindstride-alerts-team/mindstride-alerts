"""Local prototype startup screen."""

import streamlit as st

from mindstride.config import DISCLAIMER

st.title("Mindstride Alerts")
st.info(DISCLAIMER)
st.caption("Prototype preview. Check-in analysis and email delivery are not available yet.")
