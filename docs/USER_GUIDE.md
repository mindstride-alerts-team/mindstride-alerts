# User guide

> Use fictional workbooks only. Start with [Setup](SETUP.md).

## 1. Load the sample

With **Local** selected, the app looks for `data/Project 5 sample data.xlsx`. Use **Retry local workbook** after placing the file there. Alternatively choose **Upload** under **Dataset** and select the organizer's XLSX file.

If validation fails, check the worksheet names and the indicated row or field. Correct the source copy and load it again. See the [workbook requirements](SETUP.md). Changing the source clears the current dataset, selections, summaries and previews before validation. Even a failed replacement requires you to reload the previous file to see it again.

Use the top-right menu to choose Light or Dark.

## 2. Read Overview

For the organizer's sample, six people have at least one historical event and four have none. The latest check-in for each of the ten people triggers no rule. These counts answer different questions.

| Measure | How to count it |
| --- | --- |
| Historical alert patients | Count a person once if any visit triggered a rule. |
| Patients without historical alerts | Count a person once if no recorded visit triggered a rule. |
| Latest check-in triggers | Check each person's most recent actual visit only. |
| Alert events | Count each triggering visit once, even when two rules match. |
| Rule hits | Count every triggered rule within every event. |

Switch the activity chart between events and rule hits. Select a rule under **Rule distribution** to see matching events, or open a row under **Recent alerts**.

## 3. Review a patient

Open **Patients**, search by ID and narrow the list with **Alert history**. Select a row. Read **Check-in history** for the recorded values and symptoms. Compare blanks on a recorded visit with dates when there was no visit.

Choose **Explore trend** for Mood, Pain or Sleep. Shading marks the baseline period. Compare the baseline line with the trigger threshold. Drag to zoom, double-click to reset and use **Inspect observation** to examine a date. Open an **Alert timeline** row for the evidence behind that event.

## 4. Trace an alert

In **Alert center**, search by patient, date or rule. Set **Triggered rule** and choose **Newest first** or **Emergency first** under **Sort events**. Emergency matches describe historical text. The sort order does not establish current urgency.

Select P005 on December 5. Under **Why this alert was triggered**, compare each observed value with the fixed baseline. Deterioration is the change in the adverse direction. The threshold is the minimum change required. Check the two dated sleep observations, then select **Together** or one metric. Event charts stop at the alert date. Open the patient ID for the full record, including later visits. Use the in-app back control to return to the filtered list.

For P010 on December 2, read the original symptoms and matched phrase first. The match occurred before baseline collection finished.

## 5. Understand the rules

The first three actual check-ins establish separate fixed averages. Each average excludes blanks for that metric. A completely missing metric has no usable baseline. Numeric rules start at visit four and use unrounded values.

| Rule | Inclusive condition |
| --- | --- |
| Pain | At least 3 points above baseline. |
| Mood | At least 2 points below baseline. |
| Sleep | At least 2.5 hours below baseline on **both** the current and previous actual check-ins. |
| Emergency | Symptoms contain `chest pain`, `can't breathe` or `fainted`, including during baseline collection. |

A missed day creates no observation. A blank measurement is never zero. A recorded blank sleep value prevents that pair from qualifying. Multiple hits at one visit form a single event. Phrase matching cannot determine clinical meaning. Absence of a trigger cannot establish recovery or clinical safety.

## 6. Generate and review a summary

Choose **Generate summary** in **Alert details**. Compare each sentence with the evidence above it.

- **Verified AI summary** means the response matched the application's templates and evidence checks.
- **Deterministic factual fallback** means the application assembled the facts locally. This is expected without API configuration.

Use **Regenerate summary** to request a fresh result for that event. This clears its previous preview even if the text stays the same. If a summary is unavailable, review the evidence directly.

## 7. Preview the message

After either summary result, choose **Preview email**. The subject follows `Mindstride alert — <patient ID> — <YYYY-MM-DD>`. Without usable SMTP settings, the preview uses a non-deliverable placeholder. With delivery configured, the preview uses the configured sender and recipient and hides the actual address. Check the body for the patient ID, date, rule details, summary source and disclaimer.

Inspect the inline PNGs against the event date. Each triggered numeric metric gets a chart. An emergency-only event uses available numeric trends for context. With no readings there may be no chart. The HTML source is available for inspection. Previewing never sends mail.

## 8. Send one test email

1. Follow [Email settings](SETUP.md#email-settings). Verify the effective **TEST_EMAIL_RECIPIENT** privately, including any environment override. Proceed only if it is a dedicated test inbox you control.
2. Open the exact alert and review its summary and preview. Changes to delivery settings or summary regeneration require a fresh preview.
3. Under **Test email delivery**, check the recipient confirmation box. Select **Send test email** once. This action can submit a real message when configured.
4. Read the returned status. Check the test inbox separately for receipt, accuracy and inline images. If an error obscures the outcome, inspect **Delivery** before doing anything else.

## 9. Interpret delivery history

Open **Delivery** even without a workbook loaded. Counts cover saved event records. Use **Delivery status** to filter. A detected alert alone creates no delivery record. Creation and last update times describe the reservation, not every individual attempt. The ledger does not store summary provenance.

| State | Meaning and next step |
| --- | --- |
| Pending | Reserved without a recorded acceptance. Review and confirm before proceeding. |
| Sending | In progress or interrupted. Sending is blocked. Confirm the sender stopped before an operator uses the backend recovery procedure, which marks the outcome uncertain. |
| Sent | SMTP acceptance recorded. Verify inbox receipt separately. Duplicate sends are blocked. |
| Failed | Failure before acceptance. Resolve the cause and explicitly confirm a new attempt. |
| Uncertain | Acceptance is unknown. Inspect the inbox manually. Resending is blocked. |

Records persist across sessions and workbook replacement on the same local installation. **Open alert details** appears only when the current event ID and evidence fingerprint match the record. Changed evidence or a legacy record without a fingerprint blocks delivery for that ID. Absent events remain in history. Older or unfamiliar identifiers may lack a readable date. Rebuilding the summary cannot bypass the ledger.

Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.
