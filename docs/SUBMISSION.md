# Mindstride Alerts

Detect changes. Understand evidence. Keep care teams informed.

Care teams can miss changes across daily check-ins. This local Streamlit dashboard compares each fictional patient with their own baseline and shows which observations triggered an alert.

## Start locally

Use Python 3.11 or newer. Run from the repository root on macOS or Linux.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Choose Upload in the sidebar and select the organizer's workbook. For automatic loading, place it at data/Project 5 sample data.xlsx before launch.

## Trace one alert

In Alert center, open P005 on December 5. Compare Mood and Sleep against the first three visits. Two rules triggered one event. Choose Generate summary, then Preview email to see the source label and charts through that date. Without credentials the app builds a local factual summary.

For optional services, copy .env.example to .env and follow docs/SETUP.md. Verify the dedicated test inbox, confirm the recipient and select Send test email. SQLite records the outcome and guards against duplicates. Sending is always manual.

## AI and ready-made code

Python rules decide alerts. The OpenAI SDK requests structured wording on demand. The app checks every sentence against approved facts and falls back to local text if verification fails.

ChatGPT assisted planning, coordination, architecture, review and documentation. Codex assisted implementation and tests. Streamlit provides the interface, openpyxl reads Excel, Plotly and Matplotlib draw charts, python-dotenv loads settings and pytest runs checks.

## Validation and limits

The delivery build passed 208 automated tests. The sample produced eight events and nine rule hits across 69 check-ins. Six of ten patients had historical alerts. No latest visit triggered a rule. Separate backend checks validated authenticated SMTP delivery to local Mailpit, inbox receipt, five inline charts rendered in Chrome and persistent duplicate protection. Dashboard-triggered SMTP, external SMTP delivery and live OpenAI generation remain unvalidated.

Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.
