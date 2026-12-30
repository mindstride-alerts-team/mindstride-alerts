# Setup and configuration

> Run locally with fictional data. You can review alerts and preview messages without credentials.

## Install and launch

Use Python 3.11 or newer. Streamlit and Matplotlib set the minimum among the direct pins. The reviewed environment used Python 3.15.3. Other interpreter and operating system combinations have not all been tested.

From the repository root on macOS or Linux, check the interpreter and create an isolated environment.

```sh
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Open the local URL printed by Streamlit. Stop the server with Ctrl+C in its terminal. For subsequent sessions, activate the environment and repeat the launch command. Windows instructions await verification.

## Supply the workbook

Place the separately supplied file at `data/Project 5 sample data.xlsx` for automatic loading or select **Upload** in the sidebar. Keep the workbook out of Git. Uploading in the browser does not install the file for regression tests.

Keep the four required sheets **Read first**, **Patients**, **Check-ins** and **Alerts**. The application computes events from the two source sheets. Keep these headers in order.

| Sheet | Columns |
| --- | --- |
| Patients | Patient, About them |
| Check-ins | Patient, Date, Mood (1 to 5), Pain (0 to 10), Sleep (hours), Symptoms |

Use a known patient ID and one row per patient and date. Use Excel dates or ISO dates such as `2026-12-05`. Keep sleep between 0 and 24 hours. Leave missing measurements blank. Avoid formulas and Excel errors in source cells.

## Optional local settings

For a new configuration, run `cp -n .env.example .env` in the repository root. Edit the local copy privately. Existing process variables take precedence, including empty values. Restart after changing settings. Never commit credentials or share configuration screenshots.

### OpenAI summaries

Set **OPENAI_API_KEY** to a private service key and **OPENAI_MODEL** to a model available to that account supporting strict JSON Schema responses through Chat Completions. Both must be nonblank. Select **Generate summary** to request a result. Without configuration the application uses **Deterministic factual fallback**. See [AI disclosure](AI_DISCLOSURE.md) for what leaves the machine and how output is checked.

### Email settings

For offline review, leave SMTP settings unconfigured. For delivery, configure all seven fields below. The dashboard rejects placeholder domains ending in `.invalid`. It requires a current preview, explicit confirmation and a separate send action.

| Variable | Requirement |
| --- | --- |
| `SMTP_HOST` | Provider's server hostname |
| `SMTP_PORT` | Provider's numeric port from 1 through 65535 |
| `SMTP_USERNAME` | Dedicated test account login |
| `SMTP_PASSWORD` | Private test account credential |
| `SMTP_SECURITY` | `ssl` for implicit TLS or `starttls` for a TLS upgrade |
| `SMTP_FROM` | One authorized sender address |
| `TEST_EMAIL_RECIPIENT` | One dedicated test inbox only |

Match the port and security mode to the provider. Keep certificate verification enabled. Address validation checks syntax only. Never use a patient address. Mailpit compatibility is unverified. A settings indicator checks local configuration only. It cannot establish connectivity or ownership of the recipient.

### Local persistence

Launch from the same repository root each time. SQLite stores delivery state in `runtime/ledger.sqlite3`. The application needs write access to the runtime directory. Keep this file private and out of Git. Changing the working directory or deleting the database can remove access to duplicate protection. Never clear a reservation to force another send.

## Check the installation

Run from the root with the virtual environment active.

```sh
python -m pytest -q
python -m pip check
python -m compileall -q mindstride app.py
```

The commands exercise tests, check installed dependency compatibility and compile Python sources. Official workbook cases may skip when the local sample is absent. Compare results with [Validation](VALIDATION.md).

## Troubleshooting

- **Module missing** — Confirm the environment is active and repeat the pinned installation with the same interpreter.
- **Workbook unavailable** — Check the exact filename and capitalization. Select **Retry local workbook** or upload a fresh copy.
- **Workbook rejected** — Check the named sheet, ordered headers, duplicate visits, unknown IDs and measurement ranges.
- **Fallback persists** — Check both AI settings and model support privately. A rejected response can also produce fallback.
- **Preview disabled** — Generate a summary for the selected event first. Regeneration clears the previous preview.
