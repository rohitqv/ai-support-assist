---
zendesk_doc_scope: conditional
zendesk_doc_target_category: timefinder
zendesk_doc_target_issue_type: Sticky Notes, Block Comments, Holds, Keywords
zendesk_doc_match_text_any: sticky note|Block Comment|Snapboard|ad-hoc block|HonorHealth|map_is_open_despite_note|DP-9940|Closed Room|short-staff|NORA|ENDO|utilization|hashed|solid green
---

# Periop | Timefinder | Sticky Notes, Block Comments, Holds, Keywords

## Article type

Product / support reference (Epic & Cerner; stack-specific notes below).

## Summary

This article explains how **Sticky Notes** and **Block Comments** work, how they affect **block** and **open time** visibility in **TimeFinder**, and where **organization-specific** behavior differs by stack.

---

## Sticky notes (Epic)

**Sticky notes** are an **Epic** feature; Qventus ingests the data. They are placed on an **Epic Snapboard** to signal a **temporary hold**.

Examples include: **“Closed Room”**, **“Short-Staff”**, **“Do Not Use”**, **“Reserved for Dr. Smith”**.

**Effect on TimeFinder:** If we receive a sticky note that **covers the slot date, slot time, and slot room**, the corresponding **block time** or **open time** will **not** show in TimeFinder.

---

## Ad-hoc blocks / non-blocked time (Cerner)

**“Ad-hoc blocks”** or **non-blocked time** in **Cerner** behave similarly: the presence of an ad-hoc block **covers** the underlying block or open time, and it **will not** show in TimeFinder.

---

## Block comments (Epic & Cerner)

**Block comments** attach to a **block schedule** for a **surgeon-owned**, **group**, or **service-line** block. They are used in **Epic** and **Cerner** and are received **daily**. Qventus uses them to reflect **more specific owners or uses** for that block time.

**Example:** A **“GYNECOLOGY”** group block runs every **Wednesday 8:30–9:30**. A block comment **“Dr. Smith”** might apply only to the **last Wednesday** of each month — indicating **Dr. Smith** has priority that day.

**In TimeFinder:**

- That instance can appear as a **solid green** bar (with hover text such as **“Dr. Smith”**).
- **Other** surgeons may still see the broader gynecology block as a **hashed** green bar.

---

## Issue and impacted groups

- **Surgeons** whose **block ownership** or visibility may be affected by **missing**, **misused**, or **misunderstood** sticky notes or comments.

---

## Prerequisites

- Familiarity with **block scheduling** structure (surgeon-owned, group, service-line).

---

## Tier 1 — Step-by-step

### Step 1 — Sticky notes in Epic

Sticky notes on the **Epic Snapboard** indicate holds such as **Closed Room**, **Short-Staff**, **Do Not Use**, or **Reserved for Dr. Smith**. These notes **suppress** display of block or open time in TimeFinder when they cover **date + time + room**.

### Step 2 — Block comments

Block comments are tied to **recurring** block schedules and add **specificity** (for example, a surgeon’s use on **one** occurrence of a recurring pattern).

### Step 3 — How this appears in TimeFinder

- **Sticky notes:** **Suppress** time from appearing when coverage rules are met.
- **Block comments:** **Change how** a block is shown (for example, **solid** green bar vs **hashed**, with hover text).

### When to escalate (Tier 1)

If block time still does not show as expected **after** sticky notes / comments are correctly placed per Epic/Cerner process, escalate to **Epic support** or your **local perioperative system lead** (per your routing).

### Tip (Tier 1)

**Sticky notes alone** do **not** remove a block from **staffed utilization**. Use Epic’s **“Closed Room”** (or equivalent) when the intent is to remove capacity from utilization — not only a sticky note.

---

## Tier 2 — Step-by-step

### Step 1 — Keyword-specific logic (Northwestern)

Only the following **sticky note subjects** are supported in **Northwestern** product logic (per NM — e.g. Lydia / Maddy):

- ENDO  
- NORA  
- IR CASE  
- LUNCH  
- ADD ON  
- ADD-ON  
- GI CASE  
- FLIP ROOM  
- CLOSED  
- HOLIDAY  
- SWAP  
- HOLD -  

**Jira references:** [DP-9940](https://qventus.atlassian.net/browse/DP-9940), [DP-10574](https://qventus.atlassian.net/browse/DP-10574), [DP-10721](https://qventus.atlassian.net/browse/DP-10721)

To **remove** a block from **staffed utilization**, the site **must** use Epic **closed room** functionality. Adding a **comment (sticky note)** to open time **does not** remove it from utilization calculation.

### Step 2 — Backend mapping (HonorHealth)

HonorHealth uses **DBT** mapping for open-time filtering. Reference macro:

- [dbt Cloud — `map_is_open_despite_note`](https://cloud.getdbt.com/explore/104885/projects/395096/environments/production/details/macro.periop_fdm_gold_layer.map_is_open_despite_note?tab=code)

### Step 3 — Utilization rules

Confirm whether the issue is **visibility** (TimeFinder display) vs **utilization** (staffed OR metrics). Sticky notes alone may **not** change utilization; **Closed Room** (Epic) is required where applicable.

### When to escalate (Tier 2)

If **custom logic** (keywords, DBT, stack-specific rules) appears **wrong**, escalate to **analytics** or **DBT modeling** with the Jira references above.

### Tip (Tier 2)

Do **not** assume every sticky note changes visibility or utilization — only **supported keywords** and **configured** behaviors do.

---

## Troubleshooting (quick)

| Issue | What to check |
| --- | --- |
| Block **not visible** in TimeFinder | Sticky note / ad-hoc coverage on **date + time + room**; block comments changing **display** (solid vs hashed). |
| Block **still counts** toward utilization | **Closed Room** (or equivalent) vs sticky note only. |
| Sticky keyword **ignored** (Northwestern) | Compare subject line to **supported list** above; see DP tickets. |

---

## Additional resources

- **DBT macro:** `map_is_open_despite_note` (HonorHealth link above).  
- **Jira:** [DP-9940](https://qventus.atlassian.net/browse/DP-9940), [DP-10574](https://qventus.atlassian.net/browse/DP-10574), [DP-10721](https://qventus.atlassian.net/browse/DP-10721).
