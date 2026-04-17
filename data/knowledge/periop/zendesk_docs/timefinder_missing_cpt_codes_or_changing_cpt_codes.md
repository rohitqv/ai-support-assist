---
zendesk_doc_scope: conditional
zendesk_doc_target_category: timefinder
zendesk_doc_target_tier: 2
zendesk_doc_target_issue_type: Missing CPT codes or Procedures
zendesk_doc_match_text_any: CPT|CPT code|OR_EHR_PROCEDURE_LIST|procedure list|missing procedure|changing CPT|Central OR Scheduling|APPLICABLE_CPT_CODE|Northwestern|DEAR
---

# Periop | Timefinder | Missing CPT Codes or Changing CPT Codes

## Article type

Internal support runbook (Northwestern / NM procedure feed).

## Summary

Use this path when a **procedure or CPT** is **missing** or **wrong** in TimeFinder / scheduling flows and the issue ties to the **master procedure list** (not clinical authorization alone).

---

## Tier 1

### DEAR method

Follow your team’s **DEAR** workflow (document, evaluate, assign, resolve — or your internal definition).

### Information gathering

- Obtain the **slot request ID** and a direct link: URL from **Activity Center** (or equivalent) for the failing request.

### Confirm / replicate

- Reproduce or **confirm** the issue with the IDs and context collected.

### Routing

- Route to **Tier 2** when the problem is **not** resolved by standard user / mapping checks and **procedure/CPT data** in the stack may be incomplete or stale.

---

## Tier 2

### Data source

We receive **CPT codes** and associated **procedures** in a **daily file** from **NM**. If investigation shows the code is **not** present in **`or_ehr_procedure_list`** (or equivalent for the stack), coordinate with **Central OR Scheduling** to have the code **added** or corrected per NM process.

---

## Northwestern — Snowflake example

```sql
USE northwestern.analyticsmd;

SELECT
    applicable_cpt_code_list,
    procedure_id,
    procedure_name,
    procedure_aliases
FROM or_ehr_procedure_list
WHERE applicable_cpt_code_list ILIKE ANY ('%{cpt_1}%', '%{cpt_2}%');
```

Replace `{cpt_1}`, `{cpt_2}` with the codes under investigation (example pattern used historically: `%31243%`, `%92502%`).

---

## Primary contacts (Northwestern — example distribution)

Use your current contact list; historically this workflow has used:

| Role | Address |
| --- | --- |
| **To** | [Qventus support (Zendesk)](mailto:support+idpjvw51-jrymm@analyticsmd.zendesk.com) |
| **CC** | [Marc Iraola](mailto:marc.iraola@nm.org), [Poorak Varma](mailto:poorak.varma@nm.org), [Mary L. Petersen](mailto:mary.petersen@duly.com), [Lena Callan](mailto:lena.callan@nm.org) |

### Sample note to NM (validate CPT / procedure)

Use/adapt per your macros:

> @Marc Iraola @Lena Callan — looping you in.  
> Can you confirm whether **[CPT / procedure]** is valid for surgeons to book in this context?

---

## Reference

- **Northwestern Support Page (Notion):**  
  [Northwestern Support Page](https://www.notion.so/qventus/Northwestern-Support-Page-5b7bc1c42bf24e9bb4d2f16322473bf3)
