---
zendesk_doc_scope: conditional
zendesk_doc_target_category: insights
zendesk_doc_target_issue_type: Northwestern — Surgeon Insights and Service Line Leader Report (hardcoding)
zendesk_doc_match_text_any: Insights|Service Line Leader|surgeon insights|Northwestern|Looker|PA-|hardcoding|Periop Nudges|Lead Scheduler|manifest.lkml|service line report
---

# Periop | Insights | Northwestern — Surgeon Insights and Service Line Leader Report Hardcoding

## Article type

Internal runbook (Northwestern / Insights / PA hardcoding workflow).

## Internal note

**To Phong:** Make **hospital** a **required** field on the relevant forms.

---

## Summary

Surgeons must exist and be linked correctly in ATC:

- **`/atc/auth/user`**
- **`/atc/periop/surgeon/`**
- The **two accounts must be linked**.

Surgeons’ **`/atc/auth/user`** profiles **must** list **all hospitals** they are allowed to operate at. That ensures data appears correctly when the report is sent.

**Surgeon authorized locations (example stack):**  
[NM — Surgeon Authorized Locations](https://nm.qventus.com/atc/periop/surgeonauthorizedlocation/)

---

## Issue and impacted groups

**Who is affected**

- **Service Line Lead Schedulers**
- **OR Schedulers**

---

## Prerequisites

- **Service Line Lead Schedulers** must be **mapped** to the surgeons in the **Service Line group** they need **Insights** reports for.
- **Service Line Lead Schedulers** must have the group **`Periop Nudges - BR - Lead Scheduler`** on their **`/atc`** profile.
- **Service Line Lead Schedulers** should have access **only** to the **facility** where they will receive **Insights** reports.

---

## Tier 1 — Step-by-step

1. **Confirm the request channel**  
   Confirm the request comes from **Lydia VanZalen**, **Madeline Schimp**, or **Clair Sofronas**. If the request came **directly from the end user**, verify with the **location-specific analyst** before proceeding.

2. **Clarify role and sites**  
   Confirm whether the requester is a **service line leader** or **OR leader**, and which **facilities** they work at.

3. **Surgeon mapping**  
   Verify the **scheduler** is mapped to the surgeons for the **Service Line** requested. If not, map them to the appropriate **surgeons** and **service group block**.

4. **Spreadsheet**  
   Complete the spreadsheet using the **Template** tab instructions:  
   [Service Line mapping spreadsheet](https://docs.google.com/spreadsheets/d/14jx-XFNVp0XfPFft-YQk-VIc8EXUeAmVZlSQ5-BuDpM/edit?pli=1&gid=0#gid=0)

5. **Jira (PA)**  
   Create a Jira ticket following the pattern in **[PA-7843](https://qventus.atlassian.net/browse/PA-7843)**.

6. **Traceability**  
   Link the **PA** ticket back to **Zendesk** or add an **internal note** on the Zendesk ticket.

7. **Routing**  
   Set **Module/Solution** to **Periop** in Jira so the ticket routes correctly.

8. **Follow-up**  
   Follow up as needed and communicate an **ETA** for **Service Line Insight** access to the **NM** team.

### Additional notes

- If a user **does not see** the Insight report or asks to be **mirrored** after someone who already has Service Line Insight access, but they **do not** appear mapped to any Service Line/surgeon in **`/atc`**, always check the **history of Service Line mapping requests** in the spreadsheet to see whether this user was **already granted** access before.
- If they **were** granted before, confirm they still have access to the **Service Line Insights** group in **`/atc`**.

**Reference ticket:** [Zendesk #36894](https://analyticsmd.zendesk.com/agent/tickets/36894)

---

## PA / Looker reference

Looker Hub manifest (line context as used by your team):  
[manifest.lkml (Looker Hub)](https://dev.looker.qventus.com/projects/looker_hub/files/manifest.lkml?line=1858)

---

## When to escalate — and to whom

**After** the PA ticket is **done** and **hardcoding** is **deployed**, if the scheduler **still** cannot see the correct **service lines** in the reports:

1. **Tier 1:** Confirm **NM ID** matches between the **report** and **`/atc`**.
2. **Tier 1:** Confirm the **Lead Scheduler** is mapped to the **Service Line / surgeons** and **facilities** requested.
3. If everything above is correct, **escalate to Tier 2** (per your Insights/PA escalation path).

---

## Troubleshooting placeholder

*[Capture common failures (wrong facility scope, stale mapping, Looker cache) as your team documents them.]*
