# Mindstride Alerts

**Detect changes. Understand evidence. Keep care teams informed.**

> **Quick evaluation** · Follow one combined alert from the workbook to a chart-backed email preview without service credentials.

A care team reviewing daily check-ins needs to see what changed for each person. Mindstride Alerts compares fictional patients with their own usual mood, pain and sleep. Open a historical alert to trace each decision back to the observations that triggered it.

**Deterministic rules decide when to flag a check-in.** AI can help communicate the evidence. You can inspect every decision without an API key.

## Quick start

From the repository root on macOS or Linux, use Python 3.11 or newer. The reviewed environment used Python 3.15.3.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Choose **Upload** in the sidebar and select the organizer's Excel workbook. For automatic loading, place it at `data/Project 5 sample data.xlsx` before launch. The workbook is distributed separately.

**Try one event.** Open **Alert center**, search for **P005** and select December 5. Compare Mood and Sleep together. Choose **Generate summary**, then **Preview email**. With no credentials, the app builds a labeled factual summary locally and shows the message with two inline charts.

## How it works

Excel workbook → validation → personal baselines → deterministic rules → alert evidence → verified AI summary or factual fallback → email preview → explicit test-inbox confirmation → delivery status

| Where to look | What you can check |
| --- | --- |
| **Overview** | Compare patients with historical alerts against those whose latest check-in triggered a rule. Switch between event and rule counts. |
| **Patients** | Search the directory, inspect raw check-ins and zoom into mood, pain and sleep trends. Gaps distinguish missed days from missing measurements. |
| **Alert center** | Filter historical events, inspect emergency phrase matches and compare combined rule evidence through the event date. |
| **Alert details** | Request a summary, check its source and inspect the email body and inline charts. |
| **Delivery** | Filter local SQLite records by status. Reopen evidence only when the event ID and recorded evidence both match. |

Sending requires [SMTP configuration](docs/SETUP.md#email-settings), a current preview, confirmation of the dedicated test recipient and **Send test email**. No messages go out automatically. A persistent reservation protects against duplicate submission across reruns and workbook reloads. The sole exception to the placeholder rule in Setup is isolated Mailpit on `127.0.0.1:1025` with authenticated implicit TLS, a trusted local certificate, both mailboxes under `mindstride.invalid` and a server restricted to the dedicated fictional recipient with no relay.

## What has been tested

The delivery build passed **208 automated tests**, including the official workbook checks. Separate backend checks validated authenticated SMTP delivery to local Mailpit, inbox receipt, five inline charts rendered in Chrome and persistent duplicate protection. Dashboard-triggered SMTP, external SMTP delivery and live OpenAI generation remain unvalidated. The synthetic check-in backend supports validated additions in memory. The dashboard has no check-in entry form.

## Documentation

- **Judges** · [One-page submission](docs/SUBMISSION.md) · [Printable PDF](docs/SUBMISSION.pdf)
- **Operators** · [User guide](docs/USER_GUIDE.md) · [Setup and configuration](docs/SETUP.md)
- **Reviewers** · [AI and third-party disclosure](docs/AI_DISCLOSURE.md) · [Validation and limitations](docs/VALIDATION.md)
- **Design references** · [Vision](docs/VISION.md) · [Architecture](docs/ARCHITECTURE.md) describe intended scope, including work still awaiting integration.

## Demo

**Video pending.** The final demonstration link will be added after release validation.

## Safety and limitations

Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.

A historical match says what was recorded on that date. A check-in without a trigger cannot establish recovery. Review the evidence before relying on a summary.
