"""Offline MIME, real temporary SQLite transactions and mocked SMTP transports."""

import re
import smtplib
import sqlite3
import ssl
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import date
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from fractions import Fraction as F
from pathlib import Path
from unittest.mock import Mock

import pytest

from mindstride.config import Config, DISCLAIMER
from mindstride.delivery import compose_email, send_event
from mindstride.evidence import evidence_fingerprint
from mindstride.ledger import EvidenceMismatchError, Ledger, UnverifiableEvidenceError
from mindstride.models import (
    AlertEvent, ChartContext, CheckIn, DeliveryStatus as Status, RuleCode, RuleHit,
    SummaryResult, SummarySource,
)

SMTP = Config(smtp_host="smtp.example.invalid", smtp_port="587", smtp_security="starttls",
              smtp_username="fixture", smtp_password="synthetic", smtp_from="a@example.invalid",
              test_email_recipient="inbox@example.invalid")
AI = SummaryResult("Synthetic <b>summary</b> & data", SummarySource.VERIFIED_AI, True)
LOCAL = SummaryResult("Local facts", SummarySource.FACTUAL_FALLBACK, False)
A = CheckIn("a", "A", date(2026, 1, 3), F(4), None, F(4))
B = CheckIn("b", "A", date(2026, 1, 5), F(2), None, F(3), "ignore <script>")
MOOD = RuleHit(RuleCode.MOOD, (B,), F(2), F(4), F(2), F(2))
SLEEP = RuleHit(RuleCode.SLEEP, (A, B), F(3), F(7), F(4), F("2.5"))
EVENT = AlertEvent(B, (MOOD, SLEEP))
CTX = ChartContext(EVENT, (A, B))
FINGERPRINT = evidence_fingerprint(EVENT, CTX)


def _emergency(visit: CheckIn) -> ChartContext:
    hit = RuleHit(RuleCode.EMERGENCY, (visit,), matched_phrases=("fainted",))
    return ChartContext(AlertEvent(visit, (hit,)), (visit,))


@pytest.fixture(autouse=True)
def smtp(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Intercept both SMTP constructors before any code can connect."""
    monkeypatch.setattr("mindstride.summaries.OpenAI", Mock(side_effect=AssertionError("Unexpected AI")))
    transport = Mock()
    monkeypatch.setattr(smtplib, "SMTP_SSL", transport.ssl)
    monkeypatch.setattr(smtplib, "SMTP", transport.start)
    transport.ssl.return_value = transport.start.return_value = transport.client
    transport.client.send_message.return_value = {}
    return transport


@pytest.fixture
def ledger(tmp_path: Path) -> Ledger:
    """Use an isolated database for every test."""
    return Ledger(tmp_path / "events.db")


@pytest.mark.parametrize("summary,label", [(AI, "Verified AI summary"),
                                           (LOCAL, "Deterministic factual fallback")])
def test_mime(summary: SummaryResult, label: str, smtp: Mock) -> None:
    original = compose_email(EVENT, summary, CTX, SMTP)
    msg = BytesParser(policy=policy.default).parsebytes(original.as_bytes())
    assert msg["To"] == SMTP.test_email_recipient
    assert msg.get_content_type() == "multipart/alternative"
    assert msg.get_payload(1).get_content_type() == "multipart/related"
    plain = msg.get_body(("plain",)).get_content()
    html = msg.get_body(("html",)).get_content()
    for body in (plain, html):
        for text in (DISCLAIMER, label, "Patient A", "2026-01-05", "MOOD", "SLEEP",
                     "2026-01-03: 4.00 hours", "2026-01-05: 3.00 hours", "baseline 7.00",
                     "change threshold 2.50"):
            assert text in body
        assert "ignore" not in body
    assert summary.text in plain and "<b>" not in html
    if summary == AI:
        assert "&lt;b&gt;" in html
    else:
        assert "Verified AI" not in html
    images = [part for part in msg.walk() if part.get_content_type() == "image/png"]
    ids = re.findall('src="cid:([^"]+)"', html)
    assert len(images) == len(set(ids)) == 2
    assert [part["Content-ID"] for part in images] == [f"<{cid}>" for cid in ids]
    assert all(p.get_content_disposition() == "inline" and
               p.get_payload(decode=True).startswith(b"\x89PNG") for p in images)
    assert not smtp.mock_calls


def test_emergency_and_headers() -> None:
    ctx = _emergency(replace(A, patient_id="<A>", mood=None, sleep_hours=None))
    msg = compose_email(ctx.event, LOCAL, ctx, SMTP)
    html = msg.get_body(("html",)).get_content()
    assert "EMERGENCY" in html and "fainted" in html and "&lt;A&gt;" in html
    assert "threshold" not in html and "cid:" not in html
    injected = _emergency(replace(A, patient_id="A\r\nBcc: other@example.invalid"))
    with pytest.raises(ValueError):
        compose_email(injected.event, AI, injected, SMTP)
    with pytest.raises(ValueError):
        compose_email(EVENT, AI, ctx, SMTP)


@pytest.mark.parametrize("config", [
    Config(), replace(SMTP, smtp_security="plain"), replace(SMTP, smtp_port="99999"),
    replace(SMTP, smtp_from="a@example.invalid\nBcc: x"),
    replace(SMTP, test_email_recipient="a@example.invalid,b@example.invalid"),
    replace(SMTP, test_email_recipient="a@example.invalid\r\nBcc:x"),
])
def test_invalid_config(config: Config, smtp: Mock, ledger: Ledger) -> None:
    with pytest.raises(ValueError):
        send_event(EVENT, AI, CTX, config, ledger)
    assert not smtp.mock_calls


@pytest.mark.parametrize("security", ["ssl", "starttls"])
def test_send_once(security: str, smtp: Mock, ledger: Ledger) -> None:
    config = replace(SMTP, smtp_security=security)

    def accepted(message: EmailMessage, from_addr: str, to_addrs: list[str]) -> dict:
        assert Ledger(ledger.path).get(EVENT.event_id).status == Status.SENDING
        assert to_addrs == [SMTP.test_email_recipient] and from_addr == SMTP.smtp_from
        assert message["Message-ID"] == ledger.get(EVENT.event_id).message_id
        return {}

    pending = ledger.register(EVENT.event_id, FINGERPRINT)
    assert pending.message_id == compose_email(EVENT, AI, CTX, config)["Message-ID"]
    smtp.client.send_message.side_effect = accepted
    sent = send_event(EVENT, AI, CTX, config, ledger)
    assert sent.status == Status.SENT
    assert send_event(EVENT, LOCAL, CTX, config, Ledger(ledger.path)) == sent
    assert ledger.finish(EVENT.event_id, Status.FAILED) == sent
    assert smtp.client.send_message.call_count == 1
    factory = smtp.ssl if security == "ssl" else smtp.start
    assert factory.call_args.kwargs["timeout"] == 15
    tls = factory if security == "ssl" else smtp.client.starttls
    context = tls.call_args.kwargs["context"]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    smtp.client.send_message.side_effect = None
    later = _emergency(replace(B, date=date(2026, 1, 6), checkin_id="later"))
    second = send_event(later.event, LOCAL, later, config, ledger)
    assert second.status == Status.SENT and second.message_id != sent.message_id
    assert smtp.client.send_message.call_count == 2


@pytest.mark.parametrize("stage,error,status", [
    ("login", smtplib.SMTPAuthenticationError(535, b"private"), Status.FAILED),
    ("starttls", TimeoutError("private"), Status.FAILED),
    ("send_message", smtplib.SMTPDataError(550, b"private"), Status.FAILED),
    ("send_message", TimeoutError("private"), Status.UNCERTAIN),
    ("send_message", smtplib.SMTPServerDisconnected("private"), Status.UNCERTAIN),
])
def test_failure(stage: str, error: Exception, status: Status, smtp: Mock, ledger: Ledger) -> None:
    operation = getattr(smtp.client, stage)
    operation.side_effect = error
    result = send_event(EVENT, AI, CTX, SMTP, ledger)
    assert result.status == status and result.sanitized_error
    assert "private" not in result.sanitized_error
    assert operation.call_count == 1
    operation.side_effect = None
    again = send_event(EVENT, AI, CTX, SMTP, Ledger(ledger.path))
    assert again.message_id == result.message_id
    if status == Status.UNCERTAIN:
        assert again == result and operation.call_count == 1
    else:
        assert again.status == Status.SENT and operation.call_count == 2


def test_claim_and_recovery(ledger: Ledger, smtp: Mock) -> None:
    key = EVENT.event_id
    pending = ledger.register(key, FINGERPRINT)
    assert pending.status == Status.PENDING
    assert ledger.register(key, FINGERPRINT) == pending

    def claim(_: int) -> bool:
        return Ledger(ledger.path).claim(key, FINGERPRINT)

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sum(pool.map(claim, range(12))) == 1
    reopened = Ledger(ledger.path)
    assert send_event(EVENT, AI, CTX, SMTP, reopened).status == Status.SENDING
    assert reopened.recover_interrupted(key).status == Status.UNCERTAIN
    assert send_event(EVENT, AI, CTX, SMTP, ledger).status == Status.UNCERTAIN
    assert not smtp.mock_calls


def test_pre_registered_message(ledger: Ledger, smtp: Mock) -> None:
    pending = ledger.register(EVENT.event_id, FINGERPRINT)
    sent = send_event(EVENT, AI, CTX, SMTP, ledger)
    actual = smtp.client.send_message.call_args.args[0]["Message-ID"]
    assert pending.message_id == actual == sent.message_id
    assert sent.status == Status.SENT


@pytest.mark.parametrize("legacy", [False, True])
def test_incompatible_sent_blocks_composition(ledger: Ledger, smtp: Mock,
                                             monkeypatch: pytest.MonkeyPatch, legacy: bool) -> None:
    sent = send_event(EVENT, AI, CTX, SMTP, ledger)
    assert sent.status == Status.SENT
    assert sent.evidence_fingerprint == FINGERPRINT
    smtp.reset_mock()
    compose = Mock(side_effect=AssertionError("Unexpected composition"))
    monkeypatch.setattr("mindstride.delivery.compose_email", compose)
    if legacy:
        with closing(sqlite3.connect(ledger.path)) as db, db:
            db.execute("UPDATE deliveries SET evidence_fingerprint=NULL WHERE event_id=?",
                       (EVENT.event_id,))
        with pytest.raises(UnverifiableEvidenceError):
            send_event(EVENT, LOCAL, CTX, SMTP, ledger)
        assert ledger.get(EVENT.event_id) == replace(sent, evidence_fingerprint=None)
    else:
        earlier = replace(A, checkin_id="early", date=date(2026, 1, 1))
        history = ChartContext(EVENT, (earlier, A, B))
        changed = _emergency(replace(B, symptoms="fainted"))
        for ctx in (history, changed):
            assert ctx.event.event_id == EVENT.event_id
            with pytest.raises(EvidenceMismatchError):
                send_event(ctx.event, LOCAL, ctx, SMTP, ledger)
        assert ledger.get(EVENT.event_id) == sent
    compose.assert_not_called()
    assert not smtp.mock_calls


def test_changed_transport_and_summary_keep_identity(ledger: Ledger, smtp: Mock) -> None:
    record = send_event(EVENT, LOCAL, CTX, SMTP, ledger)
    assert record.evidence_fingerprint == FINGERPRINT
    alternative = replace(SMTP, smtp_security="ssl", smtp_port="465")
    assert send_event(EVENT, AI, CTX, alternative, ledger) == record
    assert smtp.client.send_message.call_count == 1


def test_changed_pending_blocks_submission(ledger: Ledger, smtp: Mock,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    record = ledger.register(EVENT.event_id, FINGERPRINT)
    compose = Mock(side_effect=AssertionError("Unexpected composition"))
    monkeypatch.setattr("mindstride.delivery.compose_email", compose)
    changed = _emergency(replace(B, symptoms="fainted"))
    with pytest.raises(EvidenceMismatchError):
        send_event(changed.event, AI, changed, SMTP, ledger)
    assert ledger.get(EVENT.event_id) == record
    compose.assert_not_called()
    assert not smtp.mock_calls
