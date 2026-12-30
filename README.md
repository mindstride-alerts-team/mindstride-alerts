# Mindstride Alerts

Mindstride Alerts is a local hackathon prototype for reviewing fictional daily
check-ins. The planned workflow will explain changes against personal baselines
and send evidence to a dedicated test inbox.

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

## Current scope

The startup screen, immutable records, configuration checks and offline tests
are available. Each evaluation describes one patient. Use `Fraction` from decimal
text for measurements and `None` for blanks. Chart snapshots must end at the
triggering check-in.

Workbook import, rule evaluation, charts, AI summaries, persistence and email
delivery remain future work. See [vision](docs/VISION.md) and
[architecture](docs/ARCHITECTURE.md) for the approved plan.
