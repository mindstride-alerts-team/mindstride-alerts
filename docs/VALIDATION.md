# Validation and limitations

> The following checks describe separate development snapshots. Final integrated validation is pending.

## Reproduce the sample

Follow [Setup](SETUP.md) and place the official workbook at the default local path. Run `python -m pytest -q`. For a focused check of import, decisions and supporting evidence, run the following three tests.

```sh
python -m pytest -q tests/test_ingestion.py::test_official_workbook tests/test_regression.py tests/test_ui.py::test_official_details
```

Verify that the cases ran. A skipped test supplies no evidence of a match. Compare **Overview** and **Alert center** with these expected results.

| Measure | Expected |
| --- | ---: |
| Patients | 10 |
| Check-ins | 69 |
| Historical alert patients | 6 |
| Patients without historical alerts | 4 |
| Latest check-in triggers | 0 |
| Alert events | 8 |
| Rule hits | 9 |

Historical counts cover the entire workbook. Latest counts use only the last actual visit per patient. A person can have several past events and no latest trigger.

## Five checks that expose common errors

| Patient | What to verify in the December 2026 sample |
| --- | --- |
| P005 | December 5 triggers Mood and Sleep together. Count one event and two hits. Preview both charts without including December 6. |
| P008 | December 6 uses December 4 as the previous actual sleep reading. December 5 has no visit. |
| P010 | The December 2 emergency phrase triggers during baseline collection. Later measurements cannot explain that event. |
| P007 | The fifth visit has no pain value. Leave it missing when reviewing the December 6 pain alert. |
| P009 | Only two baseline mood values are available. Their mean is 4. A blank contributes neither a value nor a count. |

## Reported automated results

| Implementation snapshot | Passed | Failed | Skipped | Focused workbook checks |
| --- | ---: | ---: | ---: | ---: |
| T09.1 · Summary generation (`206d1a8`) | 147 | 0 | 0 | 3 passed |
| T09.2 · Email preview (`a61c242`) | 155 | 0 | 0 | 3 passed |
| T09.3-R · Explicit delivery and history (`6078357`) | 208 | 0 | 0 | 3 passed |

These are separate runs of overlapping suites. The focused checks also run within the full suite. Read each row independently.

The delivery build used isolated SQLite databases and mocked transport. Tests covered confirmed submission, acceptance responses, failures, uncertain outcomes, changes to recipient settings, summary regeneration and duplicate prevention. History checks included fresh sessions, workbook replacement, mismatched evidence and legacy records. Browser review covered light and dark themes using simulated records. Dependency and compilation checks passed.

The synthetic check-in backend validates a later observation for an existing patient and returns a new in-memory dataset. It has no dashboard form and sends no notifications.

## Limits of the evidence

- **AI** — Mocked responses exercise verification and fallback. A real OpenAI response still needs to be checked against every recorded fact.
- **Email** — Separate backend checks validated authenticated SMTP delivery to local Mailpit, inbox receipt, five inline charts rendered in Chrome and persistent duplicate protection. Dashboard-triggered SMTP, external SMTP delivery and live OpenAI generation remain unvalidated.
- **Persistence** — Duplicate prevention depends on retaining the same local ledger. History records the latest state per event, without a full attempt log.
- **Interpretation** — A historical match describes one observation. The absence of a latest trigger cannot establish clinical safety.

Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.
