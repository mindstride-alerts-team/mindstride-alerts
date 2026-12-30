"""Explicit test delivery and history. Only the backend reserves events."""

from collections import Counter
from datetime import date
from pathlib import Path
from uuid import uuid4

import streamlit as st

from mindstride import delivery
from mindstride.config import Config, load_config
from mindstride.engine import chart_context
from mindstride.evidence import evidence_fingerprint
from mindstride.ledger import EvidenceMismatchError, Ledger, UnverifiableEvidenceError
from mindstride.models import ChartContext, DeliveryRecord, DeliveryStatus, Evaluation, SummaryResult
from .navigation import go

LEDGER_PATH = Path("runtime/ledger.sqlite3")
MESSAGES = {
    DeliveryStatus.PENDING: "Reserved. No acceptance recorded.",
    DeliveryStatus.SENDING: "In progress or interrupted. Confirm the sender stopped before manual recovery.",
    DeliveryStatus.SENT: "SMTP accepted the message. Inbox receipt is unconfirmed.",
    DeliveryStatus.FAILED: "Failed before acceptance. A new confirmed attempt is permitted.",
    DeliveryStatus.UNCERTAIN: "Acceptance unknown. Check the test inbox manually. Resending is blocked.",
}


def settings() -> Config | None:
    try:
        config = load_config()
        config.validate_smtp()
        # Only the isolated Mailpit profile may use fictional .invalid addresses.
        if config.smtp_host == "127.0.0.1":
            if (config.smtp_port == "1025" and config.smtp_security.lower() == "ssl"
                    and config.smtp_from.endswith("@mindstride.invalid")
                    and config.test_email_recipient.endswith("@mindstride.invalid")):
                return config
            return None
        for value in (config.smtp_host, config.smtp_from, config.test_email_recipient):
            domain = value.rsplit("@", 1)[-1].strip().lower().rstrip(".")
            if domain == "invalid" or domain.endswith(".invalid"):
                return None
        return config
    except Exception:
        return None


def _compatibility(record: DeliveryRecord, context: ChartContext | None) -> str:
    if not record.evidence_fingerprint:
        return "Legacy record · evidence unverifiable"
    if context is None:
        return "Absent from current dataset"
    if record.evidence_fingerprint != evidence_fingerprint(context.event, context):
        return "Evidence mismatch"
    return "Matched"


def _lookup(context: ChartContext) -> DeliveryRecord | None:
    if not LEDGER_PATH.exists():
        return None
    ledger = Ledger(LEDGER_PATH)
    try:
        return ledger.get(context.event.event_id)
    except KeyError:
        return None


def delivery_panel(context: ChartContext, summary: SummaryResult | None,
                   config: Config | None, preview_id: str | None) -> None:
    event = context.event
    with st.container(border=True):
        st.subheader("Test email delivery")
        st.caption("Delivery settings present · Test inbox only" if config else
                   "Delivery unavailable · Check SMTP and test inbox settings. Preview only.")
        try:
            record = _lookup(context)
            match = _compatibility(record, context) if record else None
        except Exception:
            st.error("Delivery status unavailable. Sending is blocked.")
            return
        if record:
            st.write(f"**{record.status.value.title()}** · {MESSAGES[record.status]}")
            if match != "Matched":
                st.warning(f"{match}. This status belongs to historical evidence. Sending is blocked.")
        else:
            st.caption("No delivery recorded.")
        allowed = not record or (match == "Matched" and record.status in
                                 (DeliveryStatus.PENDING, DeliveryStatus.FAILED))
        ready = bool(config and summary and preview_id and allowed)
        if config and allowed and not preview_id:
            st.caption("Generate a summary and preview the current message before confirming.")
        # New consent for each preview and each attempt, even on a definite failure.
        nonce = st.session_state.setdefault("delivery_nonce", uuid4().hex)
        key = f"{event.event_id}-{preview_id}-{nonce}"
        confirmed = st.checkbox("I checked TEST_EMAIL_RECIPIENT and confirm this dedicated test inbox.",
                                disabled=not ready, key="confirm-" + key)
        clicked = st.button("Send test email", key="send-" + key, disabled=not (ready and confirmed))
        if not (clicked and ready and confirmed):
            return
        st.session_state.delivery_nonce = uuid4().hex
        try:
            with st.spinner("Submitting to the confirmed test inbox…"):
                delivery.send_event(event, summary, context, config, Ledger(LEDGER_PATH))
        except (EvidenceMismatchError, UnverifiableEvidenceError):
            st.error("Cannot verify the saved evidence. Delivery blocked.")
        except Exception:
            st.error("Could not confirm the outcome. Review delivery history before retrying.")
        else:
            st.rerun()


def _identity(key: str) -> str:
    """Recover only canonical workbook IDs. Other check-in IDs may be opaque."""
    try:
        length, rest = key.split(":", 1)
        size = int(length)
        patient = rest[:size]
        if size <= 0 or not patient.isprintable():
            raise ValueError
        prefix = f"{size}:{patient}:{patient}:"
        if rest[size:].startswith(":" + patient + ":") and key.startswith(prefix):
            return f"{patient} · {date.fromisoformat(key[len(prefix):])}"
        if rest[size:].startswith(":"):
            return f"{patient} · Date unavailable"
    except (ValueError, OverflowError):
        pass
    return "Patient or date unavailable"


def history(results: tuple[Evaluation, ...]) -> None:
    st.header("Delivery")
    st.caption("Recorded email reservations and outcomes only. Sent means SMTP acceptance. "
               "Summary source and inbox receipt are not recorded.")
    try:
        records = Ledger(LEDGER_PATH).list_records() if LEDGER_PATH.exists() else ()
    except Exception:
        st.error("Delivery history unavailable. Check local ledger access.")
        return
    counts = Counter(r.status for r in records)
    for column, status in zip(st.columns(len(DeliveryStatus)), DeliveryStatus):
        column.metric(status.value.title(), counts[status])
    if not records:
        st.info("No delivery attempts recorded. Open an alert to preview its email.")
        return
    selected = st.selectbox("Delivery status", ["All", *(s.value.title() for s in DeliveryStatus)])
    current = {e.event_id: (r, e) for r in results for e in r.events}
    if selected != "All" and not counts[selected.lower()]:
        st.info("No records match this status.")
    for record in records:
        if selected not in ("All", record.status.value.title()):
            continue
        pair = current.get(record.event_id)
        context = chart_context(*pair) if pair else None
        match = _compatibility(record, context)
        with st.container(border=True):
            if match == "Matched":
                event = context.event
                st.text(f"{event.patient_id} · {event.date}")
                st.button("Open alert details", key="history-" + record.event_id, on_click=go,
                          args=("Alert details",), kwargs={"event": record.event_id})
            else:
                st.text(_identity(record.event_id))
            st.write(f"**{record.status.value.title()}** · {match}")
            st.caption(MESSAGES[record.status])
            st.caption(f"Created {record.created_at.isoformat(timespec='seconds')} · "
                       f"Updated {record.updated_at.isoformat(timespec='seconds')}")
