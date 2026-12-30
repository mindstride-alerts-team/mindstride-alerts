"""Persistent event reservations. Each operation owns one SQLite transaction."""

import hashlib
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .models import DeliveryRecord, DeliveryStatus


def message_id(event_id: str) -> str:
    """Return the stable RFC message identifier without exposing patient data."""
    token = hashlib.sha256(event_id.encode()).hexdigest()
    return f"<{token}@mindstride.invalid>"


def _now() -> str:
    return datetime.now(UTC).isoformat()


class EvidenceMismatchError(ValueError):
    """The event ID is already associated with different evidence."""


class UnverifiableEvidenceError(ValueError):
    """A historical record has no evidence fingerprint."""


def _validate(fingerprint: str) -> None:
    if not isinstance(fingerprint, str) or not re.fullmatch(r"v1:[0-9a-f]{64}", fingerprint):
        raise ValueError("Invalid evidence fingerprint")


def _verify(record: DeliveryRecord, fingerprint: str) -> None:
    if record.evidence_fingerprint is None:
        raise UnverifiableEvidenceError("Historical evidence cannot be verified")
    if record.evidence_fingerprint != fingerprint:
        raise EvidenceMismatchError("Delivery evidence has changed")


_SELECT = (
    "SELECT event_id, status, created_at, updated_at, sanitized_error, message_id, "
    "evidence_fingerprint FROM deliveries"
)


def _record(row: tuple) -> DeliveryRecord:
    return DeliveryRecord(row[0], DeliveryStatus(row[1]), datetime.fromisoformat(row[2]),
                          datetime.fromisoformat(row[3]), row[4], row[5], row[6])


def _read(db: sqlite3.Connection, event_id: str) -> DeliveryRecord:
    row = db.execute(_SELECT + " WHERE event_id = ?", (event_id,)).fetchone()
    if row is None:
        raise KeyError("Unknown delivery")
    return _record(row)


class Ledger:
    """File-backed ledger. Only pending or definitely failed events can be claimed."""

    def __init__(self, path: Path = Path("runtime/ledger.sqlite3")) -> None:
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            # Serialize schema inspection with migration across concurrent openers.
            db.execute("BEGIN IMMEDIATE")
            db.execute("""
                CREATE TABLE IF NOT EXISTS deliveries (
                    event_id TEXT PRIMARY KEY NOT NULL,
                    status TEXT NOT NULL CHECK(status IN
                        ('pending','sending','sent','failed','uncertain')),
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    sanitized_error TEXT, message_id TEXT NOT NULL,
                    evidence_fingerprint TEXT
                )
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(deliveries)")}
            if "evidence_fingerprint" not in columns:
                db.execute("ALTER TABLE deliveries ADD COLUMN evidence_fingerprint TEXT")

    def list_records(self) -> tuple[DeliveryRecord, ...]:
        """Read all records newest first, ordering ties by ascending event ID."""
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(_SELECT + " ORDER BY created_at DESC, event_id ASC")
            return tuple(_record(row) for row in rows)

    def register(self, event_id: str, evidence_fingerprint: str) -> DeliveryRecord:
        """Bind new evidence once or require an exact match, including for sent events."""
        _validate(evidence_fingerprint)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = _now()
            db.execute(
                "INSERT INTO deliveries (event_id,status,created_at,updated_at,message_id,"
                "evidence_fingerprint) VALUES (?, 'pending', ?, ?, ?, ?) "
                "ON CONFLICT(event_id) DO NOTHING",
                (event_id, now, now, message_id(event_id), evidence_fingerprint),
            )
            record = _read(db, event_id)
            _verify(record, evidence_fingerprint)
            return record

    def get(self, event_id: str) -> DeliveryRecord:
        """Read a registered event without changing its state."""
        with closing(sqlite3.connect(self.path)) as db:
            return _read(db, event_id)

    def claim(self, event_id: str, evidence_fingerprint: str) -> bool:
        """Verify and reserve one pending or failed event in a single transaction."""
        _validate(evidence_fingerprint)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            try:
                record = _read(db, event_id)
            except KeyError:
                return False
            _verify(record, evidence_fingerprint)
            return db.execute(
                "UPDATE deliveries SET status='sending', updated_at=?, sanitized_error=NULL "
                "WHERE event_id=? AND evidence_fingerprint=? AND status IN ('pending','failed')",
                (_now(), event_id, evidence_fingerprint),
            ).rowcount == 1

    def finish(self, event_id: str, status: DeliveryStatus) -> DeliveryRecord:
        """Resolve a sending record using fixed diagnostics only."""
        errors = {
            DeliveryStatus.SENT: None,
            DeliveryStatus.FAILED: "SMTP delivery failed before acceptance.",
            DeliveryStatus.UNCERTAIN: "Acceptance unknown. Inspect the test inbox manually.",
        }
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE deliveries SET status=?, updated_at=?, sanitized_error=? "
                "WHERE event_id=? AND status='sending'",
                (status.value, _now(), errors[status], event_id),
            )
            return _read(db, event_id)

    def recover_interrupted(self, event_id: str) -> DeliveryRecord:
        """After confirming the sender stopped, quarantine its unfinished attempt.

        Never infer a crash merely from opening a second connection or elapsed time.
        A quarantined event cannot be reclaimed by send_event.
        """
        return self.finish(event_id, DeliveryStatus.UNCERTAIN)
