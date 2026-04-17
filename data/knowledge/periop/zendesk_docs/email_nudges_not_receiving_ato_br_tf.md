---
zendesk_doc_scope: conditional
zendesk_doc_target_category: email_nudges
zendesk_doc_target_issue_type: Not receiving ATO, BR, or TF nudges
zendesk_doc_match_tag_substring: nudge
zendesk_doc_match_text_any: not receiving|nudge|ATO|block release|timefinder request|email notification|periop notification|available time outreach
---

# Periop | Email Nudges | Not receiving ATO, BR, TF

## Article type

Zendesk knowledge base article (internal support / investigation).

## When to use

Tickets where the end user reports **not receiving** nudges for **Available Time Outreach (ATO)**, **Block Release (BR)**, or **Timefinder (TF)** requests.

---

## Summary

There are three standard types of nudges sent to users:

- **Available Time Outreach (ATO)**
- **Block Release (BR)**
- **Timefinder Requests (TF)**

Note: There are several sub-varieties of these nudges. There are also **custom nudges** specific to other features.

---

## Context

At a high level, **nudges** are a way of notifying end users. Most notifications require some action from the user. For example, **Block Release** nudges ask a block owner whether they would like to release their surgeon, group, or service-line block time for other use.

### How nudges are generated

There are two main mechanisms:

1. **Decision Planned Actions (Decision Modules)** — Older, legacy approach: a decision module contains logic; when triggered, an **email** nudge is sent to end users.
2. **In-App Notifications** — Newer, preferred approach: nudging logic runs in the **Qventus webapp**. Nudges are self-contained in the app and **no longer require email**.

---

## Issue and impacted groups

The end user claims they are **not receiving** a nudge.

---

## Prerequisites

Nudges need the following to trigger.

### ATO

- Surgeons must have **schedulers mapped** to them (surgeon–scheduler mapping).
- Schedulers must be part of a **nudge group** (a.k.a. `periop_notificationgroup`).
- **Periop notification** must be mapped to a **periop notification group**.

*(BR/TF prerequisites: align with your stack documentation for those nudge types.)*

---

## Tier 1 — Step-by-step

1. **Determine which type of nudge** the user is not receiving (ATO, BR, or TF).
2. Go to the **Account Provisioning** page, look up the **client stack**, then check which **nudge groups** exist for that environment.
3. Look up the user in **`/atc/auth/user`**.
4. Confirm they are in the **correct nudge groups**, for example:
   - `"Periop - ATO"` for ATO nudges  
   - `"Periop - BR"` for BR nudges  
   - `"Periop - TF"` for TF nudges  
5. In **`/atc/decision/plannedactionmembership`**, check:
   - User profile and/or group **and** nudge name have **not** been **opted out**.  
   - **Note:** If **one** member of a group membership opts out, **all** members in that group are opted out.

### When to escalate (Tier 1)

*[Document team routing: queue, product, or engineering — add your standard escalation path here.]*

### Tips (Tier 1)

*[Add tips or common mistakes to avoid.]*

### Troubleshooting — investigation query (legacy / Decision Module path)

```sql
SELECT DISTINCT
    b.NAME,
    b.PUSHCONSTRAINT,
    MAX(a.WHEN),
    D.last_name,
    D.first_name,
    c.TITLE,
    D.is_active,
    LISTAGG(DISTINCT f.NAME, ' | ') WITHIN GROUP (ORDER BY f.NAME ASC) AS groups
FROM DECISION_PLANNEDACTIONLOG a
JOIN DECISION_PLANNEDACTION b ON a.PLANNEDACTION_ID = b.id
JOIN MAIN_USERPROFILE c ON a.USERPROFILE_ID = c.id
JOIN AUTH_USER D ON D.id = c.USER_ID
JOIN AUTH_USER_GROUPS e ON D.id = e.USER_ID
JOIN AUTH_GROUP f ON e.GROUP_ID = f.id
WHERE
    -- D.FIRST_NAME ILIKE '%karla%' AND D.LAST_NAME ILIKE '%davis%' AND a.FULLTEXT ILIKE '%ortho%'
    b.NAME ILIKE ANY ('%block release request%', '%surgeon block release request%')
    AND D.is_active = 1
    AND YEAR(a.WHEN) >= 2026
GROUP BY ALL
ORDER BY 2;
```

---

## Tier 2 — Step-by-step

*[Fill in detailed Tier 2 steps for your team. Placeholder structure:]*

1. **[Step 1 title]** — *[Detailed explanation; add screenshots if applicable.]*
2. **[Step 2 title]** — *[Detailed explanation.]*
3. **[Step 3 title]** — *[Continue until the process is complete.]*

### When to escalate (Tier 2)

*[Document when to escalate and to which team.]*

### Tips (Tier 2)

*[Additional tips or common mistakes.]*

### Troubleshooting (Tier 2)

*[Common issues, error messages, and resolutions.]*

#### Sample analysis query (ATO / decision model output)

```sql
WITH dm_w_users AS (
    SELECT
        main_hospital.name AS hospital_name,
        TRY_PARSE_JSON(dm.meta):surgeon_id AS surgeon_id,
        COUNT(DISTINCT IFF(
            notif.enabled = 1
            AND notif.key = 'ATO_OUTREACH'
            AND NOT user_details.is_qventus_employee
            AND NOT user_details.is_training_account
            AND user_details.is_active,
            user_details.user_profile_id,
            NULL
        )) AS n_distinct_users_in_group,
        COUNT(DISTINCT TRY_PARSE_JSON(dm.meta):unique_showable_available_slot_id) AS n_slots_recommended
    FROM decision_modeloutput dm
    LEFT JOIN main_hospital
        ON dm.hospital_id = main_hospital.id
    LEFT JOIN user_details_golden_view user_details
        ON ARRAY_CONTAINS(
            TRY_PARSE_JSON(dm.meta):surgeon_id::VARIANT,
            user_details.identity_map:surgeon_ehr_id
        )
    LEFT JOIN periop_periopnotificationgroup notif_group
        ON user_details.user_group_ids ILIKE CONCAT('%|', notif_group.group_id, '|%')
    LEFT JOIN periop_periopnotification notif
        ON notif.id = notif_group.notification_id
    LEFT JOIN auth_group
        ON notif_group.group_id = auth_group.id
    WHERE
        TRY_PARSE_JSON(dm.meta):solution_value = 1
        AND DATEDIFF('days', DATE(model_output_time), CURRENT_DATE) < 8
    GROUP BY 1, 2
    ORDER BY 1
)
SELECT
    hospital_name,
    COUNT(1),
    AVG(TO_NUMBER(n_distinct_users_in_group > 0)) AS pcnt_w_users_in_group
FROM dm_w_users
GROUP BY 1
ORDER BY 1;
```
