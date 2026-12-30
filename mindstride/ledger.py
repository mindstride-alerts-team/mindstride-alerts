"""Persistent event reservations. Each operation owns one SQLite transaction."""

import hashlib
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


def _read(db: sqlite3.Connection, event_id: str) -> DeliveryRecord:
    row = db.execute(
        "SELECT status, created_at, updated_at, sanitized_error, message_id "
        "FROM deliveries WHERE event_id = ?", (event_id,),
    ).fetchone()
    if row is None:
        raise KeyError("Unknown delivery")
    return DeliveryRecord(event_id, DeliveryStatus(row[0]), datetime.fromisoformat(row[1]),
                          datetime.fromisoformat(row[2]), row[3], row[4])


class Ledger:
    """File-backed ledger. Only pending or definitely failed events can be claimed."""

    def __init__(self, path: Path = Path("runtime/ledger.sqlite3")) -> None:
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS deliveries (
                    event_id TEXT PRIMARY KEY NOT NULL,
                    status TEXT NOT NULL CHECK(status IN
                        ('pending','sending','sent','failed','uncertain')),
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    sanitized_error TEXT, message_id TEXT NOT NULL
                )
            """)

    def register(self, event_id: str) -> DeliveryRecord:
        """Create a pending entry once, preserving any prior outcome and ID."""
        now = _now()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "INSERT INTO deliveries (event_id,status,created_at,updated_at,message_id) "
                "VALUES (?, 'pending', ?, ?, ?) ON CONFLICT(event_id) DO NOTHING",
                (event_id, now, now, message_id(event_id)),
            )
            return _read(db, event_id)

    def get(self, event_id: str) -> DeliveryRecord:
        """Read a registered event without changing its state."""
        with closing(sqlite3.connect(self.path)) as db:
            return _read(db, event_id)

    def claim(self, event_id: str) -> bool:
        """Atomically reserve an explicit send and commit before any network I/O."""
        with closing(sqlite3.connect(self.path)) as db, db:
            return db.execute(
                "UPDATE deliveries SET status='sending', updated_at=?, sanitized_error=NULL "
                "WHERE event_id=? AND status IN ('pending','failed')", (_now(), event_id),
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
