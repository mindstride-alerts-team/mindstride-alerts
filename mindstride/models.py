"""Immutable domain records. No rule evaluation or external I/O."""

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from fractions import Fraction

Measurement = Fraction | None


@dataclass(frozen=True)
class Patient:
    """Fictional patient with optional workbook field/value pairs."""

    patient_id: str
    context: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class CheckIn:
    """Actual observation with exact measurements and explicit blanks."""

    checkin_id: str
    patient_id: str
    date: date
    mood: Measurement
    pain: Measurement
    sleep_hours: Measurement
    symptoms: str = ""

    def __post_init__(self) -> None:
        if not self.checkin_id.strip() or not self.patient_id.strip():
            raise ValueError("Check-in and patient IDs are required")
        if type(self.date) is not date:
            raise ValueError("Expected a calendar date")
        for value in (self.mood, self.pain, self.sleep_hours):
            if value is not None and not isinstance(value, Fraction):
                raise TypeError("Use Fraction or None for measurements")


@dataclass(frozen=True)
class Dataset:
    """Patients and unambiguous observations linked by stable IDs."""

    patients: tuple[Patient, ...]
    checkins: tuple[CheckIn, ...]

    def __post_init__(self) -> None:
        ids = {p.patient_id for p in self.patients}
        if len(ids) != len(self.patients) or any(not i.strip() for i in ids):
            raise ValueError("Missing or duplicate patient ID")
        if any(c.patient_id not in ids for c in self.checkins):
            raise ValueError("Unknown patient")
        if len({c.checkin_id for c in self.checkins}) != len(self.checkins):
            raise ValueError("Duplicate check-in ID")
        if len({(c.patient_id, c.date) for c in self.checkins}) != len(self.checkins):
            raise ValueError("Ambiguous patient date")


@dataclass(frozen=True)
class Baseline:
    """Fixed first three observations, exact means and nonblank counts."""

    patient_id: str
    checkin_ids: tuple[str, str, str]
    mood: Measurement
    pain: Measurement
    sleep_hours: Measurement
    mood_count: int
    pain_count: int
    sleep_count: int


class RuleCode(StrEnum):
    """Approved rule identifiers."""

    PAIN = "PAIN"
    MOOD = "MOOD"
    SLEEP = "SLEEP"
    EMERGENCY = "EMERGENCY"


@dataclass(frozen=True)
class RuleHit:
    """Evidence for a single rule, ordered from oldest to current."""

    code: RuleCode
    observations: tuple[CheckIn, ...]
    current: Measurement = None
    baseline: Measurement = None
    deterioration: Measurement = None
    threshold: Measurement = None
    matched_phrases: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.code == RuleCode.SLEEP:
            if len(self.observations) != 2 or any(
                c.sleep_hours is None for c in self.observations
            ):
                raise ValueError("Sleep requires two recorded observations")
            if self.observations[0].date >= self.observations[1].date:
                raise ValueError("Sleep evidence must be chronological")


@dataclass(frozen=True)
class AlertEvent:
    """One triggering check-in with all its ordered hits."""

    checkin: CheckIn
    hits: tuple[RuleHit, ...]

    def __post_init__(self) -> None:
        if not self.hits:
            raise ValueError("An alert requires a hit")
        for hit in self.hits:
            if not hit.observations or hit.observations[-1] != self.checkin:
                raise ValueError("Evidence must end at the triggering check-in")
            if any(c.patient_id != self.patient_id for c in hit.observations):
                raise ValueError("Evidence belongs to another patient")

    @property
    def patient_id(self) -> str:
        """Patient owning the event."""
        return self.checkin.patient_id

    @property
    def checkin_id(self) -> str:
        """Stable ID of the trigger."""
        return self.checkin.checkin_id

    @property
    def date(self) -> date:
        """Inclusive evidence cutoff."""
        return self.checkin.date

    @property
    def event_id(self) -> str:
        """Length prefix keeps IDs containing separators unambiguous."""
        return f"{len(self.patient_id)}:{self.patient_id}:{self.checkin_id}"


@dataclass(frozen=True)
class ChartContext:
    """Single-patient snapshot through the alert, including missing values."""

    event: AlertEvent
    history: tuple[CheckIn, ...]
    baseline: Baseline | None = None

    def __post_init__(self) -> None:
        if not self.history or self.history[-1] != self.event.checkin:
            raise ValueError("History must end at the event")
        if any(c.patient_id != self.event.patient_id for c in self.history):
            raise ValueError("Mixed patient history")
        if any(a.date >= b.date for a, b in zip(self.history, self.history[1:])):
            raise ValueError("History must be strictly chronological")
        for hit in self.event.hits:
            if self.history[-len(hit.observations):] != hit.observations:
                raise ValueError("Evidence must match the latest observations")
        if self.baseline is not None:
            first = tuple(c.checkin_id for c in self.history[:3])
            if (self.baseline.patient_id != self.event.patient_id
                    or len(first) != 3 or self.baseline.checkin_ids != first):
                raise ValueError("Baseline unavailable for this history")


@dataclass(frozen=True)
class Evaluation:
    """One patient's complete outcomes, including non-triggering visits."""

    patient_id: str
    baseline: Baseline | None
    events: tuple[AlertEvent, ...]
    outcomes: tuple[tuple[CheckIn, AlertEvent | None], ...]
    has_historical_alert: bool
    latest_has_alert: bool | None


class SummarySource(StrEnum):
    """Provenance of summary text."""

    VERIFIED_AI = "verified_ai"
    FACTUAL_FALLBACK = "factual_fallback"


@dataclass(frozen=True)
class SummaryResult:
    """Summary and outcome of AI verification."""

    text: str
    source: SummarySource
    ai_verified: bool

    def __post_init__(self) -> None:
        if self.ai_verified != (self.source == SummarySource.VERIFIED_AI):
            raise ValueError("Inconsistent summary provenance")


class DeliveryStatus(StrEnum):
    """Lifecycle states including ambiguous transport outcomes."""

    PENDING = "pending"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True)
class DeliveryRecord:
    """Ledger entry keyed by event ID with sanitized diagnostics only."""

    event_id: str
    status: DeliveryStatus
    created_at: datetime
    updated_at: datetime
    sanitized_error: str | None = None
    message_id: str | None = None
    evidence_fingerprint: str | None = None
