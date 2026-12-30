"""Compose multipart alternatives offline. Only send_event starts SMTP."""

import re
import smtplib
import ssl
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from html import escape

from .config import Config, DISCLAIMER
from .email_charts import render_charts
from .evidence import evidence_fingerprint
from .ledger import Ledger, message_id
from .models import (
    AlertEvent, ChartContext, DeliveryRecord, DeliveryStatus, Measurement,
    RuleCode, RuleHit, SummaryResult, SummarySource,
)


def _number(value: Measurement) -> str:
    if value is None:
        return "unavailable"
    cents = round(value * 100)
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100}.{abs(cents) % 100:02}"


def _detail(hit: RuleHit) -> str:
    if hit.code == RuleCode.EMERGENCY:
        return "EMERGENCY — matched phrases: " + ", ".join(hit.matched_phrases)
    unit = " hours" if hit.code == RuleCode.SLEEP else " points"
    readings = ", ".join(
        f"{c.date}: {_number(c.sleep_hours)} hours" for c in hit.observations
    ) if hit.code == RuleCode.SLEEP else f"current {_number(hit.current)}{unit}"
    return (
        f"{hit.code.value} — {readings}, baseline {_number(hit.baseline)}{unit}, "
        f"deterioration {_number(hit.deterioration)}{unit}, "
        f"change threshold {_number(hit.threshold)}{unit}"
    )


def _validate(event: AlertEvent, history: ChartContext, config: Config) -> None:
    if history.event != event:
        raise ValueError("Evidence does not match event")
    config.validate_smtp()
    for address in (config.smtp_from, config.test_email_recipient):
        # Accept a single bare mailbox only, without display names or routing syntax.
        if not re.fullmatch(r"[A-Za-z0-9_+.-]+@[A-Za-z0-9.-]+", address):
            raise ValueError("Expected one plain mailbox")
        try:
            parsed = Address(addr_spec=address)
        except (ValueError, IndexError, HeaderParseError):
            raise ValueError("Invalid mailbox") from None
        if parsed.addr_spec != address:
            raise ValueError("Invalid mailbox")
    if not event.patient_id.isprintable():
        raise ValueError("Invalid patient identifier")


def compose_email(event: AlertEvent, summary: SummaryResult, history: ChartContext,
                  config: Config) -> EmailMessage:
    """Build plain text and related HTML with inline CID images, without sending."""
    _validate(event, history, config)
    message = EmailMessage()
    message["From"] = config.smtp_from
    message["To"] = config.test_email_recipient
    message["Subject"] = f"Mindstride alert — {event.patient_id} — {event.date}"
    message["Date"] = formatdate(usegmt=True)
    message["Message-ID"] = message_id(event.event_id)
    label = ("Verified AI summary" if summary.ai_verified and
             summary.source == SummarySource.VERIFIED_AI else "Deterministic factual fallback")
    title = f"Patient {event.patient_id} • {event.date}"
    details = [_detail(hit) for hit in event.hits]
    message.set_content("\n\n".join([title, *details, f"{label}: {summary.text}", DISCLAIMER]))
    charts = [(code.value, make_msgid(domain="mindstride.invalid"), data)
              for code, data in render_charts(history).items()]
    items = "".join(f"<li>{escape(line)}</li>" for line in details)
    images = "".join(
        f'<p><img src="cid:{cid[1:-1]}" alt="{code} evidence" style="max-width:100%"></p>'
        for code, cid, _ in charts
    )
    message.add_alternative(
        f"<html><body><h2>{escape(title)}</h2><ul>{items}</ul>"
        f"<h3>{label}</h3><p>{escape(summary.text)}</p>{images}"
        f"<p>{DISCLAIMER}</p></body></html>", subtype="html",
    )
    related = message.get_payload(1)
    for code, cid, data in charts:
        related.add_related(data, maintype="image", subtype="png", cid=cid,
                            disposition="inline", filename=f"{code.lower()}.png")
    return message


def _submit(message: EmailMessage, config: Config) -> DeliveryStatus:
    """Keep ambiguous submission separate from preflight or explicit rejection."""
    submitting = False
    client = None
    try:
        tls = ssl.create_default_context()
        host, port = config.smtp_host, int(config.smtp_port)
        if config.smtp_security.lower() == "ssl":
            client = smtplib.SMTP_SSL(host, port, timeout=15, context=tls)
        else:
            client = smtplib.SMTP(host, port, timeout=15)
            client.starttls(context=tls)
        client.login(config.smtp_username, config.smtp_password)
        submitting = True
        refused = client.send_message(message, from_addr=config.smtp_from,
                                      to_addrs=[config.test_email_recipient])
        return DeliveryStatus.FAILED if refused else DeliveryStatus.SENT
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPResponseException):
        return DeliveryStatus.FAILED
    except (OSError, UnicodeError):
        return DeliveryStatus.UNCERTAIN if submitting else DeliveryStatus.FAILED
    finally:
        if client is not None:
            try:
                client.close()
            except OSError:
                # Closing the socket cannot undo an already acknowledged DATA command.
                pass


def send_event(event: AlertEvent, summary: SummaryResult, history: ChartContext,
               config: Config, ledger: Ledger) -> DeliveryRecord:
    """Explicitly submit one event to the configured test inbox.

    Invalid input raises before claiming. Only a fresh explicit call may retry
    a definite failure. A crash leaves a blocked reservation for manual recovery.
    SENT means SMTP acceptance only, not inbox receipt.
    """
    _validate(event, history, config)
    key = event.event_id
    fingerprint = evidence_fingerprint(event, history)
    record = ledger.register(key, fingerprint)
    if record.status not in (DeliveryStatus.PENDING, DeliveryStatus.FAILED):
        return record
    message = compose_email(event, summary, history, config)
    if not ledger.claim(key, fingerprint):
        return ledger.get(key)
    return ledger.finish(key, _submit(message, config))
