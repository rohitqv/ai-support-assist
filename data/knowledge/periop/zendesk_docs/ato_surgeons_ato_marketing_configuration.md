---
zendesk_doc_scope: conditional
zendesk_doc_target_category: ato
zendesk_doc_target_issue_type: Surgeons ATO Marketing Configuration
zendesk_doc_match_text_any: ATO|Available Time Outreach|time marketing|eligible for time marketing|periop/surgeon|surgeon mapping|Clinic Scheduler|ATO marketing
---

# Periop | ATO | Surgeons ATO Marketing Configuration

## Article type

Internal Tier 1 configuration guide.

## Summary

When handling a **surgeon mapping** request, the surgeon you map should **by default** have **eligible for ATO marketing** enabled in **`/atc/periop/surgeon`**. That helps ensure the **surgeon** and **their schedulers** receive **Available Time Outreach (ATO)** nudge emails.

---

## Impacted groups

- **Surgeons**
- (Schedulers who receive ATO nudges tied to the surgeon’s configuration)

---

## Prerequisites

- The **surgeon’s name** must exist in **`/atc`** (Periop → Surgeons) before you adjust marketing flags.

---

## Tier 1 — Step-by-step

### 1. Open the surgeon in ATC

1. Open the stack’s **Hospital** site and go to **`/atc`**.
2. Navigate **Periop → Surgeons**.
3. Enter the **surgeon’s name** and click **Search**.

### 2. On the surgeon profile — schedulers / marketing

1. Open the surgeon’s profile.
2. Under **Schedulers** (or the equivalent section for scheduler linkage), configure mapping as required for the request.
3. Enable **“Is eligible for time marketing”** (sometimes labeled similarly to **eligible for ATO marketing** in runbooks).

This flag supports **ATO** outreach so the surgeon and mapped **Clinic Scheduler(s)** can receive **Available Time Outreach** notifications per your stack’s nudge setup.

---

## When to escalate

*[Add queue or Tier 2 path if marketing flags cannot be saved or ATO nudges still do not send after verification in notification groups.]*
