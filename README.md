# Mindstride Alerts

Mindstride Alerts is a local hackathon prototype for reviewing fictional daily
check-ins. The dashboard explains deterministic alerts against personal baselines.
AI summaries and email delivery are not connected to the dashboard.

Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.

## Run locally

Use Python 3.11 or newer. The scaffold was tested with Python 3.15.3.
From the repository root on macOS or Linux, run the following commands.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Stop the server with Ctrl+C. Run the offline checks in the active environment.

```sh
python -m pytest -q
python -m compileall -q mindstride app.py
```

## Optional configuration

The startup screen and tests need no credentials. For future integrations,
copy `.env.example` to `.env` locally. Process variables override file values.

- Set `OPENAI_API_KEY` and `OPENAI_MODEL` for AI validation.
- Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`,
  `SMTP_SECURITY` (ssl or starttls), `SMTP_FROM` and a single
  `TEST_EMAIL_RECIPIENT` for email validation. Use dedicated test accounts only.

Keep secrets out of Git. Only use fictional data. Place the official workbook
locally in `data/` when available. Distribution permission is unconfirmed.

## Dashboard

The local sample loads automatically from `data/Project 5 sample data.xlsx`.
Alternatively select **Upload** in the sidebar and choose a fictional XLSX
with the same four sheets and ordered source headers. Replacing the workbook
clears the previous patient and event selections, even if the new file fails.
The official regression tests skip when the sample is absent.

- **Overview** separates historical alerts from latest check-in triggers.
  Switch between events and rule hits to count combined alerts differently.
- **Patients** supports ID search and history filters. Open a patient and use
  **Explore** to zoom, switch metrics and inspect a dated visit. Double-click
  the chart to reset zoom. Shading marks the first three actual visits.
- **Alert center** shows the selected event's evidence only through its date.
  Open full patient history separately to see subsequent observations.
- **Delivery** is disabled pending integration. No credentials are needed.

Use the top-right menu to select Light or Dark. Streamlit can start in System
mode and follow the device preference. The configured base is light.
A missing value is unavailable. Absence of a trigger does not establish recovery.
See [vision](docs/VISION.md) and [architecture](docs/ARCHITECTURE.md).
