"""Compose a preview bound to the current evidence, summary and routing."""

from dataclasses import dataclass, replace
from email.message import EmailMessage
from hashlib import sha256
from html.parser import HTMLParser
from uuid import uuid4

import streamlit as st

from mindstride import delivery
from mindstride.config import Config
from mindstride.evidence import evidence_fingerprint
from mindstride.models import AlertEvent, ChartContext, SummaryResult
from .delivery import delivery_panel, settings


@dataclass(frozen=True)
class _Preview:
    summary: SummaryResult
    subject: str
    recipient: str
    body: str
    html: str
    images: tuple[tuple[str, bytes], ...]
    binding: bytes = b""
    preview_id: str = ""


class _ImageRefs(HTMLParser):
    """Collect only local image references, in the HTML alternative's order."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "img":
            src = dict(attrs).get("src") or ""
            if not src.startswith("cid:"):
                raise ValueError("Expected an embedded image")
            self.ids.append(src[4:])


def _extract(message: EmailMessage, summary: SummaryResult) -> _Preview:
    plain = message.get_body(("plain",))
    rich = message.get_body(("html",))
    if plain is None or rich is None:
        raise ValueError("Missing message alternative")
    html = rich.get_content()
    refs = _ImageRefs()
    refs.feed(html)
    refs.close()
    images = {}
    for part in message.walk():
        if part.get_content_type() != "image/png" or part.get_content_disposition() != "inline":
            continue
        cid = str(part.get("Content-ID", "")).strip("<>")
        data = part.get_payload(decode=True)
        if not cid or cid in images or not data or not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid embedded image")
        images[cid] = (part.get_filename() or "Evidence", data)
    if len(refs.ids) != len(images) or set(refs.ids) != images.keys():
        raise ValueError("Mismatched embedded evidence")
    return _Preview(summary, str(message["Subject"]), str(message["To"]), plain.get_content(),
                    html, tuple(images[cid] for cid in refs.ids))


def _compose(context: ChartContext, summary: SummaryResult, config: Config | None) -> _Preview:
    offline = Config(smtp_host="preview.invalid", smtp_port="587", smtp_security="starttls",
                     smtp_username="preview-only", smtp_password="unused-preview-only",
                     smtp_from="sender@preview.invalid", test_email_recipient="test@preview.invalid")
    message = delivery.compose_email(context.event, summary, context, config or offline)
    preview = _extract(message, summary)
    if config:
        if preview.recipient != config.test_email_recipient or str(message["From"]) != config.smtp_from:
            raise ValueError("Unexpected message routing")
        preview = replace(preview, recipient="Configured test inbox · Address hidden")
    return preview


def _request(event: AlertEvent, summary: SummaryResult | None) -> None:
    st.session_state.preview_request = (event, summary)


def email_preview(context: ChartContext, summary: SummaryResult | None) -> None:
    """Compose only on demand and reuse this dataset's exact event and summary."""
    config = settings()
    # Keep SMTP secrets out of session state and widget identifiers.
    salt = st.session_state.setdefault("preview_salt", uuid4().bytes)
    routing = tuple(v for k, v in vars(config).items() if not k.startswith("openai")) if config else ()
    fingerprint = evidence_fingerprint(context.event, context)
    binding = sha256(salt + fingerprint.encode() + repr(routing).encode()).digest()
    preview = _render(context, summary, config, binding)
    delivery_panel(context, summary, config, preview.preview_id if preview and config else None)


def _render(context: ChartContext, summary: SummaryResult | None,
            config: Config | None, binding: bytes) -> _Preview | None:
    event = context.event
    previews: dict[AlertEvent, _Preview] = st.session_state.setdefault("email_previews", {})
    preview = previews.get(event)
    if preview is not None and (preview.summary != summary or preview.binding != binding):
        previews.pop(event)
        preview = None

    with st.container(border=True):
        title, action = st.columns([2, 1], vertical_alignment="center")
        title.subheader("Email preview")
        requested = st.session_state.pop("preview_request", None)
        if summary is not None and requested == (event, summary) and preview is None:
            with st.spinner("Composing the message and rendering evidence…"):
                try:
                    preview = replace(_compose(context, summary, config), binding=binding,
                                      preview_id=uuid4().hex)
                except Exception:
                    st.error("Email preview unavailable. Try again or review the alert evidence.")
                else:
                    previews[event] = preview
        action.button("Preview email", key="email-" + event.event_id,
                      icon=":material/drafts:", width="stretch", on_click=_request,
                      args=(event, summary), disabled=summary is None or preview is not None)
        if summary is None:
            st.caption("Generate a summary above to preview this event. Sending is disabled.")
            return
        if preview is None:
            st.caption("Use the existing summary and event-time evidence. No email will be sent.")
            return

        st.badge("Message preview" if config else "Preview only · Sending disabled",
                 color="blue", icon=":material/visibility:")
        st.caption("Subject")
        st.text(preview.subject)
        st.caption("Test recipient" if config else "Test recipient · Non-deliverable placeholder")
        st.text(preview.recipient)
        st.divider()
        st.text(preview.body)
        if preview.images:
            st.markdown("**Inline evidence**")
            for name, data in preview.images:
                st.image(data, caption=name, width="content")
        with st.expander("HTML alternative · Source only"):
            st.code(preview.html, language="html", wrap_lines=True)
        return preview
