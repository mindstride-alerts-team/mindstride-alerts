"""Append fictional observations in memory without changing workbook data."""

from .models import CheckIn, Dataset


def append_checkin(dataset: Dataset, checkin: CheckIn) -> Dataset:
    """Return a new dataset with a later check-in for an existing patient.

    CheckIn validates dates and exact measurement types. Dataset enforces patient
    membership, globally unique IDs and unique patient dates. Pass the returned
    dataset to engine.evaluate to obtain updated outcomes.
    """
    if not isinstance(checkin, CheckIn):
        raise TypeError("Expected a CheckIn")
    if not isinstance(checkin.symptoms, str):
        raise TypeError("Symptoms must be text")
    for label, value, low, high in (
        ("Mood", checkin.mood, 1, 5),
        ("Pain", checkin.pain, 0, 10),
        ("Sleep hours", checkin.sleep_hours, 0, 24),
    ):
        if value is not None and not low <= value <= high:
            raise ValueError(f"{label} must be between {low} and {high}")

    updated = Dataset(dataset.patients, dataset.checkins + (checkin,))
    # Dataset permits unordered input, so the final row may not be the latest.
    if any(old.patient_id == checkin.patient_id and old.date > checkin.date
           for old in dataset.checkins):
        raise ValueError("Check-in must follow the patient's latest observation")
    return updated
