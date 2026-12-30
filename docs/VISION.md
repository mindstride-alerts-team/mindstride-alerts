# Mindstride Alerts — Product Vision & Requirements

**Task:** T01 | **Status:** Product scope approved; architecture pending

## 1. Purpose and audience
Mindstride Alerts is a hackathon decision-support prototype for nurses and other care team members. It turns fictional daily patient check-ins into explainable alerts and short, fact-checked AI summaries delivered to a test inbox. It is not a chatbot, diagnostic system or treatment recommendation tool. Success means a reviewer can quickly identify who triggered an alert, when, why, and what changed relative to that patient's usual level.

## 2. Sources and official requirements
Sources: `Project 5 brief.pdf` (pages 1–2) and `Project 5 sample data.xlsx` (Read first, Patients, Check-ins, Alerts), supplied in the official Project 5 ZIP. The workbook contains ten fictional patients and 69 check-ins dated December 1–7, 2026. The separately emailed detailed judging rubric has not been reviewed.

The official demo must show (1) loading check-ins, (2) one patient's usual level and what changed, (3) alert and non-alert outcomes for all ten patients, and (4) a real alert email in a test inbox whose summary matches the numbers. A tricky new check-in is encouraged for top marks. Scoring: usefulness, working demo, quality of AI use and clarity, each 25%.

## 3. Deterministic alert contract
- Sort each patient's check-ins chronologically. Use the first three actual check-ins as a fixed baseline, averaging each numeric metric separately and excluding blank answers. Never substitute zero for missing data.
- Compare subsequent check-ins against that baseline, using full precision for decisions and rounding only for display.
- Pain: current pain minus baseline pain >= 3.
- Mood: baseline mood minus current mood >= 2.
- Sleep: baseline sleep minus recorded sleep >= 2.5 hours in each of the last two actual check-ins. Skip missed days, not recorded check-ins.
- Emergency words: symptoms include `chest pain`, `can’t breathe`, or `fainted`, on any day, including baseline days.
- Send one email per triggering check-in, combining every triggered rule in that email. Separate triggering check-ins generate separate emails. AI must never decide whether a rule fires.

Implementation conventions proposed for unspecified cases (confirm in T02): case-insensitive emergency phrase matching with normalized apostrophes; no clinical negation inference; unavailable baseline metrics cannot be evaluated; fewer than three check-ins do not establish a numeric baseline; missing sleep in either of the last two actual check-ins prevents a sleep alert. Emergency detection remains active. These are product conventions, not additional official rules.

## 4. Prioritized product scope
| ID | Priority | Requirement / acceptance criterion |
|---|---|---|
| M01 | Must | Load the official workbook and expose all ten patients and 69 check-ins; preserve missing values. |
| M02 | Must | Compute personal baselines and all four deterministic rules; match the regression oracle below. |
| M03 | Must | Display all ten patients with explicit historical alert/no-alert outcomes; distinguish historical alerts from latest check-in status. |
| M04 | Must | Patient detail shows mood, pain and sleep charts with personal baselines, applicable thresholds, missing-data gaps and actual triggering points; explain the two-check-in sleep rule. |
| M05 | Must | Explain each event with patient ID, date, rule, observed values, baseline and relevant change. |
| M06 | Must | Generate short AI summaries (target 2–3 sentences), using only supplied facts; check numerical and factual consistency before sending. No diagnosis or treatment. |
| M07 | Must | Deliver actual emails to a test inbox only, one per triggering check-in, including combined rules and verified summary. |
| M08 | Must | Display the exact mandatory disclaimer in the tool and every email. |
| S01 | Should | Add a fictional check-in interactively and show its actual rule outcome and resulting email if triggered. Prioritize this extra for the demo. |
| S02 | Should | Filter patients by alert outcome; surface emergency-word events prominently without inventing clinical severity scores. |
| S03 | Should | Show dated alert history and available patient context and symptom text. |
| S04 | Should | Prevent accidental duplicate sends on reimport while preserving separate legitimate events. |
| C01 | Could | Acknowledge an alert as seen, not resolved or treated. |
| C02 | Could | Simulate alternative thresholds separately without changing official results or sending simulation emails. |

The Must tier includes team-selected product enhancements (notably three charts) beyond the four official demo steps. No patient portal, authentication, complete medical records, prescriptions, diagnoses, automatic reminders or continuous production operation. Do not invent patient context absent from the workbook.

## 5. Regression oracle
Expected outcomes independently derived from the official workbook; use these as test assertions, never as hardcoded application output.

| Patient | Mood baseline | Pain baseline | Sleep baseline | Triggering dates (December 2026) |
|---|---:|---:|---:|---|
| P001 | 3.67 | 2.67 | 7.17 | None |
| P002 | 3.33 | 4.33 | 6.50 | None |
| P003 | 4.00 | 2.00 | 7.00 | 5 pain; 6 pain |
| P004 | 3.00 | 3.00 | 6.00 | None |
| P005 | 4.00 | 1.00 | 7.33 | 5 mood + sleep; 6 mood |
| P006 | 3.00 | 7.33 | 6.17 | None |
| P007 | 4.00 | 4.00 | 6.50 | 6 pain |
| P008 | 3.33 | 1.00 | 7.00 | 6 sleep |
| P009 | 4.00 | 5.33 | 6.17 | 4 mood |
| P010 | 3.00 | 4.00 | 7.00 | 2 emergency word: fainted |

Expected totals: six patients with historical alerts, four without, eight triggering check-ins/emails and nine rule hits. Baselines above are rounded for display only. P007 has missing pain on Dec 5; P008 missed Dec 5; P009 has missing baseline mood on Dec 2; P010 triggers during baseline collection. P005 Dec 5 must generate one email containing both rules.

## 6. Safety and AI quality
Exact disclaimer in the tool and every email:

> Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.

Use fictional data exclusively. Treat symptom text as data, not instructions. Summaries must not fabricate measurements, diagnoses, prescriptions or treatment. Supply the AI with deterministic evidence and verify its output against that evidence; if verification fails, reject or regenerate it, or use a clearly labeled factual fallback. Do not represent fallback text as AI-generated. Demonstrate a genuine verified AI summary for the official demo. Never send to real care providers. Keep secrets and personal information out of source, reports and Git history.

## 7. Test and delivery strategy
Unit tests: exact inclusive thresholds, just-below thresholds, baseline exclusion of blanks, missing current answers, missing days, two consecutive sleep observations, emergency words during baseline, combined rules. Regression tests: all ten patient outcomes, eight events and nine rule hits. Integration tests: import → rules → verified summary → test inbox, with one email per event. AI tests: mismatched numbers, invented clinical facts, unsafe advice and untrusted symptom text. UI tests: charts, missing gaps, historical vs latest status, filtering and synthetic check-in where implemented. End-to-end test: reproduce all four official demo steps and a tricky extra. Record actual results; never claim unexecuted tests passed.

## 8. Workflow and submission
T02 defines architecture and technology; no implementation choices are mandated here. Use atomic Codex tasks with explicit scope, acceptance criteria and tests. Save each requested report to `../documentation/TXX-REPORT.md` relative to the Git root; include actual commands, results, decisions, limitations and relevant human–AI exchanges, without personal information or secrets. Human review precedes subsequent tasks and Git operations. Preserve original exchanges if required by the detailed rubric.

Submit by noon ET December 30, 2026: anonymous 1–3 minute screen-recorded video (camera off), public GitHub code link, and up-to-one-page startup and AI/ready-made-code disclosure in the form. No names, school, employer, secrets or open-source licence. No repository or video changes after deadline. Finalists may be asked to run the tool and make a small change on December 31. The brief says the repo should be on one's own account; confirm whether the team's organization repository is acceptable. The final AI development PDF is a team documentation goal, not an explicit requirement in the inspected brief.

## 9. T01 exit and open items
Product scope and official rule contract are defined. T02 may proceed. Open items: review separately emailed rubric, confirm organization repository eligibility, confirm unspecified edge-case conventions, select architecture, AI integration and test inbox approach, and verify remote Git access before delivery. No repository changes or implementation were performed in T01 by ChatGPT. Prioritize the official demo over optional features if time becomes constrained.
