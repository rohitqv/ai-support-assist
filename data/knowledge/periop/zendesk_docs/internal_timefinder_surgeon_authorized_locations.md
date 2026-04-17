---
zendesk_doc_scope: conditional
zendesk_doc_target_category: timefinder
zendesk_doc_target_tier: 2
zendesk_doc_target_issue_type: Hospital Not Available
zendesk_doc_match_text_any: authorized location|surgeon authorized|Surgeon Authorized Locations|or_cases|or_ehr_surgeon_info|location not appearing|missing hospital|hospital not showing|facility not|Tenet|/atc
---

# Internal | Periop | TimeFinder | Surgeon's Authorized Locations

## Article type

Internal support runbook (Tier 1 / Tier 2).

## When to use

End users report that a **surgeon’s location or hospital** is **missing** in TimeFinder, or **authorized locations** do not match what they expect (often aligns with **Hospital Not Available**–style issues).

---

## Summary

The facilities a surgeon is authorized to perform cases in — and what **ultimately** appears in TimeFinder — come from **two data sources**. Depending on the age of the client stack, it may be **one or a combination** of both.

**Official product documentation (Surgeon Authorized Location filter):**  
[Feature — Surgeon Authorization Filter](https://www.notion.so/qventus/Feature-Surgeon-Authorization-Filter-60465f220d214c0cab716f1b729e9a78)

### 1. `or_cases`

We derive locations from surgeries the surgeon has performed in the **past 365 days** (historical cases). This was originally how all client stacks obtained authorized locations.

### 2. `or_ehr_surgeon_info`

This file **explicitly** lists locations the surgeon is authorized to operate in — an export of **Epic or Cerner** configuration. For newer customers where we receive this file, we **supplement** it with `or_cases` to determine locations.

---

## Issue and impacted groups

Users often say a **surgeon’s location is not appearing**. Two common causes:

- The surgeon is **missing from one or both** of the files above.

**If the surgeon is missing from `or_cases`:**  
Instruct the user to have the surgeon **manually schedule a case** with the OR Scheduling team. After that, the surgeon should appear in the file.

**If the surgeon is missing from `or_ehr_surgeon_info`:**  
Request that **client IT** add the surgeon to the file or **investigate** why the surgeon does not appear in the export.

---

## Prerequisites

- **Tier 1:** `/atc` access  
- **Tier 2:** Snowflake, DBeaver access  

---

## Tier 1 — Step-by-step

### 1. Access the ATC section

Add **`/atc`** to the end of the stack link.  
Example: `https://nm.qventus.com/atc`

### 2. Navigate to the Periop section

On the **right** side of the page, find the **Periop** section.

### 3. Open Surgeon Authorized Locations

Look for **Surgeon Authorized Locations** within Periop.

**Tip:** Use **Ctrl+F** (Windows) or **Command+F** (Mac) to search the page for `Surgeon Authorized Locations`.

### 4. Search for the surgeon

Use the browser search (**Ctrl+F** / **Command+F**) to find the surgeon’s **name**.

### 5. Review the results

When you open the right section, the surgeon’s name is isolated so you can see **which hospitals** they are authorized to schedule cases at.

### 6. Compare to TimeFinder

Ensure the locations listed under **Surgeon Authorized Locations** **match** those shown in **TimeFinder** search results (locations / facilities).

### When to escalate

Escalate if the surgeon **does not appear** in `/atc` **or** in **TimeFinder → Locations** (per your team’s routing).

---

## Tier 2 — Step-by-step

### 1. Confirm client stack configuration

- Is the client receiving the **`or_ehr_surgeon_info`** file? Check the reference spreadsheet below.
- Is the client on **legacy Snowflake (SSV)** or **Databricks (FDM)?** That determines **where** you query next.

**Client reference (spreadsheet):**  
[Google Sheet — client stack details](https://docs.google.com/spreadsheets/d/1D38ewV9gJC7rGrM7bYALr62scy0AEubdWQ1dPZy9o18/edit?gid=0#gid=0)

### 2. Query database tables for the surgeon

Adjust queries for the **data model** at that stack.

#### `or_cases` — sample query

```sql
SELECT
    a.primary_surgeon_name,
    b.name AS hospital,
    a.room_name,
    a.location_name_client,
    MIN(a.scheduled_surgery_date),
    MAX(a.scheduled_surgery_date),
    COUNT(DISTINCT a.case_id)
FROM or_cases a
JOIN main_hospital b ON a.hospital = b.id
WHERE primary_surgeon_name ILIKE '%{surgeon_name}%'
GROUP BY ALL;
```

Check **`location_name_client`** and **`hospital`** to see whether the missing location appears. If not, continue to the next source (and step 3).

#### `or_ehr_surgeon_info` — sample query

```sql
SELECT DISTINCT
    surgeon_name,
    hospital,
    authorized_location_list
FROM or_ehr_surgeon_info
WHERE surgeon_name ILIKE '%{surgeon_name}%';
```

Check **`authorized_location_list`** and **`hospital`** for the missing location. If still not found, proceed to step 3.

### 3. Location not found in either file

**Resolution (same as Tier 1 overview):**

- **Missing from `or_cases`:** Have the user get the surgeon to **manually schedule a case** with OR Scheduling; the surgeon should then appear in `or_cases` over time.
- **Missing from `or_ehr_surgeon_info`:** **Client IT** must **add** the surgeon to the export or **investigate** the feed.

**Closing the ticket:** Tier 2 should confirm that resolution steps **1 and 2** were completed by the client team and that the location **appears in TimeFinder** before closing.

---

## Tenet-specific notes

When a surgeon has **not performed any cases yet** and/or has **just started** scheduling, their name may still appear on the **Surgeon** tab.

**Location/facility autofiltering** is based on **12 months** of case history and **future** bookings. After they book a case, filtering typically normalizes **the following day**.
