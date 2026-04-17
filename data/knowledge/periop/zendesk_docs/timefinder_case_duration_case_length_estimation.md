---
zendesk_doc_scope: conditional
zendesk_doc_target_category: timefinder
zendesk_doc_target_issue_type: Case Duration (Case Length Estimation)
zendesk_doc_match_text_any: case duration|case length|duration suggestion|wheels in|wheels out|0 minutes|CPT|case length estimation|suggested duration|duration model|recalculate duration|surgeon-procedure
---

# Periop | Timefinder | Case Duration (Case Length Estimation)

## Article type

Zendesk knowledge base article (scheduler-facing guidance).

## When to use

Tickets or questions about **how case duration / case length is suggested in TimeFinder**, **why duration shows 0 minutes**, **why suggestions change**, or **duration accuracy** for a surgeon–procedure combination.

---

## How case duration works in TimeFinder

The suggested case duration in TimeFinder is powered by a **data science model** that analyzes historical operating room data. Here is what schedulers need to know.

### Understanding the duration suggestion

- **It is a prediction, not a requirement** — The system suggests a duration based on historical data, but schedulers can always override it and enter any duration needed.
- **Updated weekly** — The duration model recalculates every **Sunday at 1:00 AM** using the latest historical case data.
- **Based on real cases** — The suggestion reflects actual **“wheels in to wheels out”** times from past procedures performed by **that specific surgeon**.

### Why durations change or vary

- **Different CPT codes = different durations** — A single procedure may have multiple CPT codes associated with it, each with different typical case lengths.
- **Data evolves** — As surgeons perform more cases, the model incorporates that new data and predictions may adjust to reflect current operating patterns.
- **Recent changes take time** — If a surgeon’s name changed or they were recently added to the system, durations may not populate until the **next Sunday 1:00 AM** sync.

### Pro tips for schedulers

- **Fewer slots than expected?** If you select a longer duration and do not see enough availability, try searching with **“0 minutes”** first to see all available slots, then manually enter the actual duration you need.
- **Duration shows 0 minutes?** This usually means the surgeon–procedure combination does not have enough historical data yet, or there is a **name mismatch** in the system. Manually enter the expected duration and contact Support if this persists for high-volume surgeons.

### What happens after you book

- The duration you enter (whether suggested or manual) helps the system calculate the full case timeline.
- The system factors in setup time, wheels in/out, and cleanup time when multiple procedures are selected.
- Final timing details appear in **Activity Center** once the time request is submitted to the OR scheduling team.

---

## Need help?

If a surgeon’s duration consistently shows **0 minutes** or seems **inaccurate**, submit a Support ticket with the **surgeon’s name** and the **procedure**. Our team can investigate and manually trigger a **duration recalculation** if needed.

---

## Reference links (Notion)

- [Feature — Booking Time](https://www.notion.so/qventus/Feature-Booking-Time-67b6583ab4ad4e43b845d85b3b9e8ce2#b5ebba3b007347e897abff00cf62bd9c)
- [Troubleshooting Guide — Surgeon Case Duration Not Populating in TimeFinder](https://www.notion.so/qventus/Troubleshooting-Guide-Surgeon-Case-Duration-Not-Populating-in-TimeFinder-fabfc53bb4ac45b0abcbbea121fe8ca9)
