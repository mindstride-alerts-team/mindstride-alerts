# Mindstride Alerts — Technical Architecture

**Task:** T02 | **Status:** Approved by user — implementation gated by task prompts

## 1. Scope and constraints
Based on VISION.md (T01). Prioritize M01–M09, then S01–S04; defer C01–C02. Local fictional-data prototype only. No implementation or Git operations authorized by this document. Deadline: December 30, 2026, noon ET. Official workbook, AGENTS.md and separate judging rubric must be checked before implementation; this proposal has not independently inspected them.

## 2. Stack and repository
Python 3.11+, Streamlit, openpyxl, Plotly, Matplotlib (Agg backend), standard-library dataclasses, Decimal/Fraction, sqlite3, smtplib and EmailMessage, OpenAI Python SDK, python-dotenv, pytest. No separate web server, authentication or deployment required. Pin tested dependency versions after environment setup. Select a structured-output-capable OpenAI model through OPENAI_MODEL; verify account access rather than assuming it. Use a dedicated SMTP test account and inbox; verify credentials and TLS before integration.

```text
mindstride-alerts/
  AGENTS.md
  README.md
  requirements.txt
  .env.example
  .gitignore
  app.py
  docs/VISION.md
  docs/ARCHITECTURE.md
  data/                 # approved fictional workbook only
  mindstride/
    __init__.py
    models.py
    ingestion.py
    engine.py
    summaries.py
    delivery.py
    ledger.py
    charts.py
    email_charts.py
    config.py
  tests/
    test_ingestion.py
    test_engine.py
    test_regression.py
    test_summaries.py
    test_delivery.py
    test_email_charts.py
    test_ui.py
  runtime/              # ignored SQLite state
../documentation/TXX-REPORT.md
```
Preserve existing repository conventions if AGENTS.md requires them. Ignore .env, runtime, virtual environments, caches and local credentials. No personal data, secrets or licence file in public submission. Verify permission to distribute workbook before committing it; otherwise document local placement.

## 3. Data contracts
- Patient: patient_id, optional context fields actually present in workbook.
- CheckIn: stable checkin_id, patient_id, date, nullable mood/pain/sleep_hours, symptoms. Validate references, dates and numeric values; reject ambiguous duplicate patient/date rows unless official schema provides stable ordering. No zero imputation. Use canonical ISO dates and exact numeric parsing.
- Baseline: patient_id, first three check-in IDs, nullable metric means, per-metric sample counts. Use Fraction from decimal text for exact comparisons; round only display values.
- RuleHit: rule code (PAIN, MOOD, SLEEP, EMERGENCY), current and baseline values where applicable, signed deterioration, threshold, supporting check-in dates/values, matched emergency phrases. No fabricated values.
- AlertEvent: stable event_id derived from patient/check-in identity, patient_id, checkin_id, date, ordered rule hits. One event per triggering check-in.
- Evaluation: baselines, events, per-check-in outcomes, historical and latest-check-in status. Latest no-alert does not imply recovery.
- SummaryResult: text, source (verified_ai or factual_fallback), verification outcome. DeliveryRecord: event_id unique, status (pending/sending/sent/failed/uncertain), timestamps, sanitized error, message ID and trailing optional `evidence_fingerprint: str | None = None`.

Public interfaces (proposed): load_workbook_data(source) -> Dataset; `evaluate(dataset: Dataset) -> tuple[Evaluation, ...]` (one Evaluation per patient, including patients without alerts, ordered by patient ID); generate_summary(event) -> SummaryResult; send_event(event, summary, history, config, ledger) -> DeliveryRecord. Pure engine has no UI, network or persistence dependencies.

## 4. Processing and deterministic rules
Load Patients and Check-ins; never use the Alerts sheet as application output. Validate input and expose useful errors. Sort by patient/date. First three actual check-ins form fixed baseline, averaging nonmissing values independently. Fewer than three means no numeric baseline. Evaluate numeric rules only from fourth check-in onward. Pain deterioration >=3; mood deterioration >=2; sleep deterioration >=2.5 hours in both current and immediately previous actual check-in (previous may be a baseline observation). Missing days do not break sequence; missing sleep in either observation prevents the rule. Missing baseline/current metric prevents its numeric rule. Emergency phrases chest pain, can't breathe, fainted match case-insensitively with normalized curly apostrophes on every day, including baseline days; literal substring matching, no negation inference. Combine all hits in one event; do not suppress later legitimate events. These edge conventions are approved, not additional official rules.

Regression oracle: P001/P002/P004/P006 no events; P003 Dec 5/6 pain; P005 Dec 5 mood+sleep, Dec 6 mood; P007 Dec 6 pain; P008 Dec 6 sleep; P009 Dec 4 mood; P010 Dec 2 emergency. All dates December 2026. Assert 10 patients, 69 check-ins, 6 historical-alert patients, 4 non-alert patients, 8 events, 9 hits; compare all baseline values to T01 display precision and test exact arithmetic separately. Test P007 missing pain, P008 missing day, P009 missing baseline mood, P010 baseline emergency. Never hardcode oracle into runtime.

## 5. AI and verification
Provide only canonical event evidence, not raw symptom instructions; emergency evidence contains matched phrases. Request structured JSON containing 2–3 sentence summary as constrained sentence objects: each has an approved template ID and references to canonical evidence fields, plus rendered sentence text. AI chooses emphasis/order and approved wording variants; deterministic renderer resolves facts. Require exact equality of returned text to rendering of approved template and referenced facts, correct patient/date, coverage of every rule hit, both sleep observations, and no unsupported fields or extra prose. Templates must allow concise combined-rule summaries and emergency-only events. Numeric display formatting is canonical and consistent with UI/email. Reject unknown templates, invalid references, missing rules, altered numbers, unsupported clinical claims or advice. This intentionally limits free-form AI creativity to enable reliable verification. One retry maximum, then clearly labeled factual fallback from canonical evidence. Never claim fallback is AI. No model call decides alerts or recipients. Mock API in tests; separately record a genuine verified AI response in live demo. Use bounded request timeout; no secrets in logs.

## 6. Email and persistence
Explicit user action sends pending historical events or a selected event; importing, refreshing and Streamlit reruns never send automatically. Synthetic check-in shows outcome and explicit send action if triggered. Dedicated configured test recipient only; no patient-derived addresses or editable recipient field. Validate exact allowlisted recipient and use authenticated TLS SMTP (SSL or STARTTLS according to provider). Include patient ID, date, every rule, evidence, verified summary/source label and exact disclaimer:

> Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.

Same disclaimer always visible in UI. SQLite unique event_id prevents normal duplicate sends across reruns/reimports. Reserve sending state atomically before SMTP; record sent only on server acceptance. A crash or ambiguous timeout becomes uncertain; do not auto-retry uncertain events; inspect inbox manually. SMTP acceptance is not proof of inbox delivery; demonstrate actual inbox receipt. No claim of exactly-once delivery across SMTP failures. Dry-run/mock is not live delivery.

### Delivery history and evidence identity

The event ID remains the unique delivery key and determines the stable message ID. `evidence_fingerprint(event, context)` requires the same event in the ChartContext. Version 1 hashes an object containing version 1, event ID, trigger, ordered rule hits with all values, observations and phrases, chronological event-time history and the available baseline with IDs, exact means and counts. Each visit includes IDs, ISO date, exact measurements and symptom text. Encode fractions as integer [numerator, denominator] arrays and missing values as null. Sort JSON keys, preserve sequence order, use compact comma and colon separators and UTF-8 without ASCII escaping. Store only `v1:` plus the lowercase SHA-256 hex digest. Exclude future observations, generated text, PNGs, timestamps and service settings.

`Ledger.list_records() -> tuple[DeliveryRecord, ...]` reads every row independently of loaded data, ordered by created_at descending then event_id ascending. Initialization uses BEGIN IMMEDIATE before schema inspection and adds a nullable TEXT column only when absent. Legacy rows remain visible with NULL fingerprints. Never infer historical evidence from a replacement dataset.

`register(event_id, evidence_fingerprint)` and `claim(event_id, evidence_fingerprint)` require a supported fingerprint. Each verifies the binding inside its own write transaction. Different evidence raises EvidenceMismatchError and NULL raises UnverifiableEvidenceError without changing the row. Registration creates pending or returns the matching record unchanged. Only an explicit send can claim pending or failed. Missing or otherwise ineligible compatible records return false on claim. The sender verifies registration before composing and commits the matching claim before SMTP. UI comparisons are informational. Sending, sent and uncertain cannot be reclaimed. Interrupted sending remains blocked until explicit recovery after confirming the sender stopped. Recovery marks uncertain for manual inbox inspection.

### M09 — Email evidence charts (Must; team-added requirement)
Generate deterministic PNG charts with Matplotlib Agg from the patient's check-ins through the event date only. Pass an explicit immutable history snapshot to delivery (or an equivalent typed chart context); never use future observations. Include a chart for each triggered numeric metric, with baseline, threshold, missing-data gaps and triggering points; mark both supporting sleep observations. For emergency-only events show available metric trends and the matched phrase, without inventing a numeric threshold or unavailable values. Do not imply a baseline was available on an early emergency date. Embed PNGs in multipart HTML email using matching CID references, with plain-text evidence as fallback. Test PNG generation, date cutoff, missing values, combined rules, MIME structure and actual inbox rendering. No external image hosting or AI-generated chart data.

## 7. UI
Dashboard shows counts, all ten patients, historical alert status and latest status separately. Patient detail: three Plotly charts with dates, baseline and applicable threshold lines, explicit null gaps (connectgaps=False), missing-day gaps via calendar reindexing, actual triggering markers; sleep markers only when rule fires and explain supporting observations. Baseline lines are reference levels, not clinical targets. Show evidence and dated history, emergency phrase prominence without invented severity. S01 append-only fictional check-in after latest date; validate and recompute using same engine; session state acceptable for synthetic input. Keep delivery state persistent. No real patient input. Optional filters after core works.

## 8. Testing and implementation tasks
All tasks require AGENTS.md review, narrow scope, actual test commands/results and report at ../documentation/TXX-REPORT.md relative to Git root. Include changed files, decisions, limitations, sanitized human–AI exchanges. For each task, verify clean main and AGENTS.md, create the explicitly authorized task branch, implement and test, review the diff, and create one clearly named local Conventional Commit after tests pass. Document public interfaces with English docstrings and type hints; explain non-obvious decisions and update relevant documentation. Record branch, commit hash, commands and results in the report. Stop after report; no push, PR or merge without separate approval. Human must supply each report before task validation. Parallel work may start only on approved contracts and disjoint files, with authorized isolated branches/workspaces. Task assignments are managed separately.

| Task | Scope / acceptance / tests | Depends on |
|---|---|---|
| T03 | Read AGENTS.md, inspect official workbook schema and environment; create approved skeleton, config, models and dependency setup; verify imports, ignored secrets, model construction and exact disclaimer. Run pytest model/config smoke tests. | T02 approval |
| T04 | Implement ingestion only; validate schema, nullable fields, dates, IDs and duplicates. Test invalid input and official 10/69 counts. | T03 |
| T05 | Implement pure engine and regression suite; all oracle events/baselines; exact inclusive and just-below thresholds, blanks, short baseline, missed days, missing sleep, emergency baseline, combined rules. Run engine/regression tests. | T04 |
| T06 | Implement structured AI adapter and independent verifier using T03 contract; mocked valid output, wrong numbers, wrong patient/date, missing hit, injection, advice, malformed response, timeout and fallback. No SMTP. | T03 |
| T07 | Implement SMTP adapter, deterministic PNG email charts and SQLite ledger; mock recipient enforcement, TLS config, combined email, disclaimer, duplicate suppression, failure/uncertain state, CID image references and PNG content, event-date cutoff and missing-data gaps. No live send without explicit approval. | T06 |
| T08 | Dashboard and charts; all patients, historical/latest distinction, three charts, evidence and disclaimer. Test chart traces/gaps and Streamlit smoke test. | T05 |
| T09 | Wire UI to summary/delivery, explicit send, verify genuine AI and real test inbox with approved credentials; test all eight events and combined rule email with visible charts, rerun/reimport dedupe. | T07,T08 |
| T10 | Add synthetic check-in and filters if time permits; validate append-only input and test tricky combined or missing-data case; reuse engine. | T09 |
| T11 | Run full pytest, reproduce official demo, check anonymous README/startup and disclosure, verify public repo eligibility and remote access, prepare 1–3 minute video. No unauthorized Git changes. | T09; T10 optional |

Before each task, issue a dedicated English Codex prompt expanding exact file scope, acceptance criteria and test commands from this plan; do not send a whole-project implementation prompt. Request report before advancing that workstream. T03 contract review is the parallelization gate. Use python -m pytest -q and streamlit run app.py once available. Record failures honestly.

## 9. Timebox and release gates
06:15–06:35 architecture approval, credentials feasibility, rubric and T03; 06:35–08:00 ingestion/engine and AI/email; 08:00–09:15 dashboard and integration; 09:15–10:00 live verification and optional check-in; 10:00–11:00 regression and demo rehearsal; 11:00–12:00 submission buffer. Estimates, not guarantees. If delayed, drop Could then optional Should; preserve official four demo steps. No changes after deadline.

## 10. Approval and unresolved items
User approved stack, edge conventions, constrained AI strategy, explicit test-only sending, task workflow and M09. Confirm API key/model access, SMTP test inbox, AGENTS.md, workbook schema/distribution permission, separate rubric and organization repository eligibility. No live credentials or tests verified in T02. No implementation, repository changes or Git operations performed. Architecture installation in repository is authorized in T03; external checks remain outstanding.
