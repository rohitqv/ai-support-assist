---
zendesk_doc_scope: conditional
zendesk_doc_target_category: timefinder
zendesk_doc_target_tier: 2
zendesk_doc_target_issue_type: Surgeon Provider Not Listed
zendesk_doc_match_text_any: surgeon not visible|not in TimeFinder|surgeon dropdown|drop-down|master file|periop/surgeon|Is Hidden|first case|Surgical Provider|scheduling resource|or_ehr_surgeon_info|365 days|Surginet|IU Health|IUH
---

# Periop | Timefinder | Surgeon not Visible in TimeFinder

## Article type

Internal support runbook (Tier 1 / Tier 2).

## When to use

**Tier 2 · Timefinder · Surgeon Provider Not Listed** — surgeon’s name **does not appear** in the TimeFinder surgeon list / drop-down (including **first case** scheduling and **hidden** surgeon records).

---

## Summary

When attempting to schedule a surgeon’s **first** case using Qventus, the surgeon’s name may **not appear** in the **drop-down** list in TimeFinder.

**Note:** In some cases, a surgeon’s name may **disappear** from the list after roughly **a year** of not submitting cases through Qventus.

---

## Issue and impacted groups

This may affect:

- **Clinic schedulers**
- **Surgeons** who schedule their own cases

---

## Prerequisites

In **ATC** (`/atc/auth/user/`), confirm the user scheduling the case has the correct **groups**:

| Role | Group |
| --- | --- |
| Clinic schedulers | **Periop Clinic Schedulers** |
| Surgeons | **Periop Surgeons** |

---

## Data flow overview (general and Cerner)

- Qventus receives a **surgeon master file** from the stacks **daily at approximately 4:00 AM UTC** (timing may vary by client).
- This file is the **only source** Qventus uses to decide which surgeons are **active** and **allowed to appear** in TimeFinder.
- Even if surgeons have scheduled cases in the EHR, they **will not** appear in TimeFinder until they are included in this **master file** (Cerner and other stacks follow the same principle for feed-driven visibility).
- After **Cerner** (or EHR) configuration changes, allow up to **24 hours** for the next data feed to reflect updates.

---

## Tier 1 — Step-by-step

### Questions to ask first

Always collect:

- Surgeon’s **full name**
- Whether the surgeon has **scheduled cases in Epic or Cerner** before

**Note:** If the user says the surgeon has **never** scheduled a case in Epic or Cerner, they need to contact the **OR team** so the case can be scheduled **manually** first.

### Quick TimeFinder check

Perform a quick search in **TimeFinder** for the surgeon.

### ATC — Surgeons

1. Open **`/atc/periop/surgeon`** and search for the surgeon.
2. If the surgeon **appears**, check the **Is Hidden** column — if **hidden**, that explains missing from TimeFinder in some flows.

### Customer communication

Acknowledge the customer and state that the issue may be **escalated** for deeper checks (per your process).

### When to escalate

Escalate when:

- The surgeon has **already** had a **first case** scheduled manually with the OR team **and** still **cannot** be found in TimeFinder, **or**
- The surgeon **exists** in `/atc/periop/surgeon` but is marked **hidden** (and that is not expected).

*[Add your team’s “escalate to” routing here.]*

---

## Tier 2 — Step-by-step

### 1. Client stack: Epic vs Cerner and data model

Determine:

- **Epic vs Cerner**
- **Data model:** **SSV** (Snowflake) vs **FDM** (Databricks), including **Epic–SSV**, **Cerner–SSV**, **Cerner–FDM**, **Epic–FDM**

---

### For SSV customers (Snowflake)

1. Run the appropriate query against **case** tables for that client stack. Example pattern (adjust schema/table names per stack):

```sql
SELECT *
FROM or_cases
WHERE primary_surgeon_name ILIKE '%{surgeon_name}%';
```

2. If **rows exist:** check **`MAX(scheduled_surgery_date)`** (or your stack’s equivalent scheduled surgery date column) for the last scheduled surgery.

   - If the last surgery is **more than 365 days** ago, the surgeon may **not** appear in TimeFinder per visibility rules. Instruct the end user to **schedule manually** via the OR; after a new case flows through, the surgeon should appear again in TimeFinder.

3. If **no** case data is found: instruct the end user to **schedule the case manually** via the OR first; afterward the surgeon should appear in TimeFinder once feeds catch up.

---

### For FDM customers (Databricks)

1. Query **`or_ehr_surgeon_info`** (or equivalent) for the client’s **bronze/medallion** path in Databricks. Example only — **replace** with your client’s actual catalog/schema:

```sql
SELECT *
FROM prod_example_client.medallion_epic_2_0.bronze_a_raw_or_ehr_surgeon_info
WHERE surgeon_name ILIKE '%{surgeon_name}%';
```

**Note:** If the surgeon is **not** in `or_ehr_surgeon_info`, instruct the end user to **schedule manually** via the OR; after master-file updates, the surgeon should appear in TimeFinder.

2. If a **row exists**, still check **case history** for last activity:

```sql
SELECT *
FROM or_cases
WHERE primary_surgeon_name ILIKE '%{surgeon_name}%';
```

Check **`MAX(scheduled_surgery_date)`**. If **greater than 365 days**, same guidance: manual OR scheduling first, then visibility should recover as data updates.

---

### Cerner — FDM / SSV

- Follow the **FDM** or **SSV** troubleshooting paths above as appropriate.
- Use **Databricks** or **Snowflake** queries matching the **Cerner** data model for that stack.
- Pay attention to how **surgeon identity** is stored in Cerner feeds.

#### Required Cerner configuration

**Critical:** **“Surgical Provider”** designation — a common reason surgeons do not appear in Qventus is missing **Surgical Provider** setup in Cerner.

**In Cerner (summary):**

1. Open the **Scheduling OR Resource Tool**.
2. Open the surgeon’s profile.
3. Under **Type**, ensure **Surgical Provider** is selected (not only Personal, Service Resource, or General).
4. **Save**.

**Also typically required:**

- Surgeon is a **schedulable resource** in Cerner  
- Correct **credentials / privileges**  
- Profile is **active**

*(Screenshot or internal doc link: “Cerner Surgical Provider Setting” — attach in Zendesk if available.)*

---

## Tenet-specific

If the surgeon does **not** appear in **`or_ehr_surgeon_info`**, **Tenet IT** may need to add the surgeon as a **scheduling resource** in **Surginet**. Internal reference: **SurgiNet Scheduling Block Maintenance Job Aid 04032020.docx** (use your current Tenet runbook if superseded).

---

## IU Health (IUH) specific — surgeon visibility and workflow

If a surgeon is **missing from the master file**, they must be designated as a **“Surgical Provider”** in **Cerner** to appear in the Qventus feed (see Cerner section above).

### 1. Resolution paths

- **Option A — External schedulers:** If the request comes from an **external** clinic, **Qventus** owns the ticket. Email the **IUH Helpdesk** directly and CC relevant teams.
- **Option B — Internal IUH staff:** If reported by **IUH** personnel, provide **surgeon name, ID, and NPI**, and ask them to open an internal ticket via their **Helpdesk portal**.

### 2. Contact information

| Role | Contact |
| --- | --- |
| To | [helpdesk@iuhealth.org](mailto:helpdesk@iuhealth.org) (Cerner Scheduling Team) |
| CC | [iuhmgtemplateteam@iuhealth.org](mailto:iuhmgtemplateteam@iuhealth.org) (Template Team) |
| CC | [thunt8@iuhealth.org](mailto:thunt8@iuhealth.org) (Tricia Hunt) |

### 3. Proactive monitoring

- **Weekly Snowflake check:** Run a proactive check to find surgeons with **future cases** who are **missing** from the master file before schedulers report it.
- **SOP:** Use your internal **Investigating Missing Surgeons in TimeFinder (IUHealth)** SOP for Databricks queries, SQL, and email templates.

---

## Troubleshooting

*[Add common error messages, edge cases, and resolutions as your team standardizes them.]*

---

## Additional resources

- Internal reference ticket (example): [Zendesk #31502](https://analyticsmd.zendesk.com/agent/tickets/31502)
