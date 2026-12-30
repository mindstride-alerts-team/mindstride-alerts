"""File-backed SQLite migration and transaction tests using isolated ledgers."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from threading import Barrier

import pytest

from mindstride.ledger import EvidenceMismatchError, Ledger, UnverifiableEvidenceError
from mindstride.models import DeliveryRecord, DeliveryStatus as Status

ONE = "v1:" + "a" * 64
TWO = "v1:" + "b" * 64


def _legacy(path: Path) -> tuple[DeliveryRecord, ...]:
    rows = []
    for i, status in enumerate(Status):
        created = f"2026-01-0{1 + i // 2}T00:00:00+00:00"
        rows.append((str(i), status.value, created, "2026-01-06T00:00:00+00:00",
                     "fixture diagnostic", f"message-{i}"))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE deliveries (
            event_id TEXT PRIMARY KEY NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('pending','sending','sent','failed','uncertain')),
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            sanitized_error TEXT, message_id TEXT NOT NULL)""")
        db.executemany("INSERT INTO deliveries VALUES (?,?,?,?,?,?)", rows)
    return tuple(DeliveryRecord(key, Status(state), datetime.fromisoformat(created),
                                datetime.fromisoformat(updated), error, mid)
                 for key, state, created, updated, error, mid in rows)


def test_concurrent_migration_and_history(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    rows = _legacy(path)
    expected = tuple(rows[i] for i in (4, 2, 3, 0, 1))
    barrier = Barrier(6)

    def open_ledger(_: int) -> tuple[DeliveryRecord, ...]:
        barrier.wait(timeout=10)
        return Ledger(path).list_records()

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(open_ledger, range(6))) == [expected] * 6
    ledger = Ledger(path)
    for row in rows:
        assert ledger.get(row.event_id) == row
        for operation in (ledger.register, ledger.claim):
            with pytest.raises(UnverifiableEvidenceError) as error:
                operation(row.event_id, ONE)
            assert ONE not in str(error.value)
    assert Ledger(path).list_records() == expected
    with closing(sqlite3.connect(path)) as db:
        assert [r[1] for r in db.execute("PRAGMA table_info(deliveries)")].count(
            "evidence_fingerprint") == 1


def test_empty_and_invalid(tmp_path: Path) -> None:
    ledger = Ledger(tmp_path / "new.db")
    assert ledger.list_records() == ()
    assert not ledger.claim("missing", ONE)
    with pytest.raises(KeyError):
        ledger.get("missing")
    for operation in (ledger.register, ledger.claim):
        with pytest.raises(TypeError):
            operation("missing")
        for invalid in (None, "", ONE.upper(), ONE[:-1], ONE + "\n", TWO.replace("v1", "v2"),
                        "v1:" + "z" * 64):
            with pytest.raises(ValueError, match="Invalid evidence fingerprint"):
                operation("missing", invalid)
    assert ledger.list_records() == ()


@pytest.mark.parametrize("state", list(Status))
def test_state_integrity(tmp_path: Path, state: Status) -> None:
    ledger = Ledger(tmp_path / "events.db")
    key = "fixture"
    ledger.register(key, ONE)
    if state != Status.PENDING:
        assert ledger.claim(key, ONE)
        if state != Status.SENDING:
            ledger.finish(key, state)
    before = ledger.get(key)
    assert before.status == state and before.evidence_fingerprint == ONE
    assert Ledger(ledger.path).register(key, ONE) == before
    for operation in (ledger.register, ledger.claim):
        with pytest.raises(EvidenceMismatchError) as error:
            operation(key, TWO)
        assert all(value not in str(error.value) for value in (key, ONE, TWO))
        assert ledger.get(key) == before
    if state != Status.SENDING:
        for target in (Status.SENT, Status.FAILED, Status.UNCERTAIN):
            assert ledger.finish(key, target) == before
    assert ledger.list_records() == (before,)
    assert Ledger(ledger.path).get(key) == before
    assert ledger.claim(key, ONE) == (state in (Status.PENDING, Status.FAILED))


@pytest.mark.parametrize("competing", [False, True])
def test_competing_writers(tmp_path: Path, competing: bool) -> None:
    ledger = Ledger(tmp_path / "race.db")
    inputs = [ONE, TWO if competing else ONE] * 4
    barrier = Barrier(len(inputs))

    def register(fp: str) -> DeliveryRecord | None:
        barrier.wait(timeout=10)
        try:
            return ledger.register("event", fp)
        except EvidenceMismatchError:
            return None

    def claim(fp: str) -> bool | None:
        barrier.wait(timeout=10)
        try:
            return ledger.claim("event", fp)
        except EvidenceMismatchError:
            return None

    with ThreadPoolExecutor(max_workers=len(inputs)) as pool:
        records = list(pool.map(register, inputs))
        winner = ledger.get("event")
        assert winner.evidence_fingerprint in inputs
        assert records == [winner if fp == winner.evidence_fingerprint else None for fp in inputs]
        results = list(pool.map(claim, inputs))
    assert results.count(True) == 1
    for fp, result in zip(inputs, results):
        assert (result is None) == (fp != winner.evidence_fingerprint)
    final = ledger.get("event")
    assert final.status == Status.SENDING
    assert final.evidence_fingerprint == winner.evidence_fingerprint
