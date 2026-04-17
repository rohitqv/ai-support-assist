---
zendesk_doc_scope: conditional
zendesk_doc_target_category: activity_center
zendesk_doc_target_issue_type: Automation Error — Unable to Save Surgical Panel (procedure/location/surgeon)
zendesk_doc_match_text_any: Automation Error|Activity Center|Surgical Panel|UNABLE TO SAVE|OR_EHR_PROCEDURE_LIST|AUTHORIZED_LOCATION|DEAR macro|Northwestern|nmperiopinformatics|procedure not valid
---

# Periop | Activity Center | Automation Errors

## Article type

Internal support runbook (Northwestern-focused; other clients — see client links).

## Summary

This error appears when trying to **approve** an existing case. Example pattern:

```text
ERROR:: AN ERROR OCCURRED WHILE EXECUTING THE COMMAND: DEFAULT DETAILS:
UNABLE TO SAVE SURGICAL PANEL 1: [SURGEON'S NAME] AND [LOCATION DETAILS] NOT VALID FOR [PROCEDURE].
```

---

## Issue and impacted groups

- **Northwestern OR Schedulers** (and similar roles) who **cannot** change or **approve** an existing case due to the automation error above.

---

## Prerequisites

The OR Scheduler should be in:

- **Periop OR Schedulers**

---

## Tier 1 — Step-by-step

1. **Acknowledge** the end user.
2. Collect:
   - **Surgeon’s name**
   - **Slot date** (date the case is to be performed)
   - **Patient initials**
   - **Submitter’s name**
3. In **Activity Center**, find the case and **search/filter** as needed.
4. **Hover** over the red **“Automation Error”** to read the **specific** error text.
5. **Follow up** — explain that you are **escalating** per process.
6. Send details to Tier 2 using the **DEAR** macro (or your team’s standard handoff template).

---

## Tier 2 — Step-by-step

1. Review the **case**, **error text**, and any **client-specific** writeback / procedure documentation (see **Client links** below).
2. **Before** contacting NM Periop Informatics, run a procedure lookup (adjust procedure name):

```sql
SELECT *
FROM or_ehr_procedure_list
WHERE procedure_name ILIKE '%{procedure_name}%';
```

3. **Validate CPT / location authorization** using **`AUTHORIZED_LOCATION_NAME_LIST`** (and related fields) from **`OR_EHR_PROCEDURE_LIST`**.
4. Check **Epic’s authorization** configuration to confirm the **surgeon + CPT + location** combination is **valid** for that client.
5. If the combination is **not** authorized:
   - Escalate to **NM Periop Informatics**: [nmperiopinformatics@nm.org](mailto:nmperiopinformatics@nm.org)  
   - **CC:** [Marc Iraola](mailto:marc.iraola@nm.org)

### Common root causes

- **Unauthorized procedure / location:** CPT cannot be performed at the chosen site.
- **Invalid surgeon mapping:** Surgeon ID or location missing or inconsistent.
- **Form data mismatch:** New or unverified procedure wording in the form.
- **Reprocessing:** After authorization is corrected, **re-run automation** from a **test account** as appropriate.

---

## Example automation error (Northwestern-style)

```text
ERROR:: AN ERROR OCCURRED WHILE EXECUTING THE COMMAND: DEFAULT DETAILS:
UNABLE TO SAVE SURGICAL PANEL 1: SURGEON TAITZ, ARI D., MD [40011] AND LOCATION LFH OR LOCATION [50211] NOT VALID FOR PROCEDURE(S) BRANCHIAL CLEFT CYST EXCISION [793].
```

*(Original ticket text sometimes shows `OT VALID`; treat as **`NOT VALID`**.)*

---

## Contacts (Northwestern / NM)

| Role | Contact |
| --- | --- |
| **NM Periop Informatics** | [nmperiopinformatics@nm.org](mailto:nmperiopinformatics@nm.org) |
| **CC** | [Marc Iraola](mailto:marc.iraola@nm.org) |

---

## Client-specific links

| Client | Link / reference |
| --- | --- |
| **Banner** | [Google Doc — Banner writebacks / scheduling](https://docs.google.com/document/d/1VZtwaPmy5qzEpe3yybBjOsTy-3efJy9_Aun86qO7v_A/edit?tab=t.0) |
| **Northwestern** | *NM Writeback Failures: Central Schedulers* (internal doc — link in your KB if available) |
| **Piedmont** | *OR Schedulers — Intelligent Patient Lookup & Scheduling Form Writebacks to Epic Instructional Guide* (internal doc — link in your KB if available) |

---

## Reference tickets

- [Zendesk #29616](https://analyticsmd.zendesk.com/agent/tickets/29616)  
- [Zendesk #29354](https://analyticsmd.zendesk.com/agent/tickets/29354)  
- [Zendesk #31653](https://analyticsmd.zendesk.com/agent/tickets/31653)
