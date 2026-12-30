# AI and third-party disclosure

> Alert decisions are reproducible without an AI service.

## What the model can change

Application code calculates baselines, applies thresholds, detects phrases and groups rule hits. The model can select approved wording and organize supplied facts into two or three sentences. It cannot change the decision, diagnose a patient or recommend treatment through the accepted sentence templates.

1. **Request.** Only **Generate summary** or **Regenerate summary** initiates generation. With valid settings, the application sends the OpenAI API prepared openings containing the fictional ID and date, evidence templates and keyed facts for that event. These can include measurements, baseline, change, threshold, supporting sleep dates and matched phrases. The workbook itself stays local.
2. **Structure.** Chat Completions receives a strict JSON Schema. Each sentence must specify a template, fact references and text. The first identifies the patient and date. The remaining sentences must cover each hit exactly once.
3. **Verification.** Local code rejects duplicate JSON keys, unexpected fields, unknown or repeated references, omissions and text that differs from the locally reconstructed sentence. Only a single completed, non-refused choice passing these checks earns **Verified AI summary**.
4. **Failure handling.** Invalid output gets one more attempt, for at most two calls. The SDK has a 10-second timeout setting and automatic retries disabled. Missing settings, handled service errors or exhausted verification attempts produce **Deterministic factual fallback** from local evidence. An unexpected application error can instead show an unavailable message.

Verification establishes agreement with supplied facts. It cannot validate the original measurements or the clinical relevance of the rules. Compare every summary with its evidence.

## Development assistance

ChatGPT assisted planning, architecture, coordination, review and documentation. Codex assisted implementation, automated testing and development work. These activities are separate from optional runtime API requests.

## Ready-made software

| Direct dependency | Role |
| --- | --- |
| Streamlit | Dashboard, session controls and UI test harness |
| openpyxl | Workbook reading and test workbook construction |
| Plotly | Interactive trends and evidence charts |
| Matplotlib | Static PNG charts for email preview |
| OpenAI SDK (`openai`) | Structured summary requests |
| python-dotenv | Local configuration parsing |
| pytest | Automated tests and fixtures |

See [pinned dependencies](../requirements.txt). Each package retains its own license and notices. Preserve applicable notices and meet redistribution obligations when packaging third-party software.

Python’s standard library provides email composition, SMTP transport and SQLite storage. The delivery service uses the reviewed summary without requesting another generation. Live service checks remain pending. See [Validation](VALIDATION.md).
