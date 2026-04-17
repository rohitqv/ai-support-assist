---
zendesk_doc_scope: conditional
zendesk_doc_target_category: anytime_block_release
zendesk_doc_target_issue_type: Surgeon's Block Time Not Visible in ABR
zendesk_doc_match_text_any: Anytime Block Release|ABR|Block Release tab|Block Releaser|Periop Block Releasers|First Come First Serve|FCFS|surgeon-group|Surgeon Setup|Management and Configuration|block owner
---

# Periop | Anytime Block Release | Surgeon's Block Time Not Visible

## Article type

Internal support runbook (Tier 1 / Tier 2).

## Summary

**Clinic Schedulers** cannot see a surgeon’s **block time** in the **Anytime Block Release (ABR)** experience, but **can** see availability when searching for **open time** in TimeFinder.

---

## Issue and impacted groups

- **Clinic Schedulers** cannot see a surgeon’s block time in the **Anytime Block Release** tab (while TimeFinder search may still show slots).

---

## Prerequisites

Clinic Schedulers need membership in:

- **Periop Clinic Schedulers**
- **Periop Block Releasers**

---

## Tier 1 — Step-by-step

### Confirm scheduler ↔ surgeon mapping

1. Go to **Management and Configuration**.
2. Open **Surgeon Setup** (or equivalent) and **search** for the **surgeon**.
3. **Confirm** the **Clinic Scheduler** is **mapped** to that surgeon as expected.

After these steps, the scheduler should be able to view the surgeon’s **block time** in **Anytime Block Release** (**Block Release** tab), assuming group-level rules below are satisfied.

---

## Northwestern-specific — surgeon / surgical group block release

If the surgeon participates in a **Surgeon-Group-Block**:

1. **Confirm** the Clinic Scheduler is mapped to the **surgeon** (steps above).
2. **Confirm** the **surgeon** is mapped to the **surgical group** correctly.

### First Come First Serve (FCFS) schedulers for the group block

The Clinic Scheduler must be added as a **“First Come First Serve”** scheduler for the **Surgeon-Group-Block** the surgeon belongs to:

1. Click **Edit** next to **No. Of Schedulers** (or equivalent) in the **Block Owner** section.
2. Enable **First-Come-First-Serve-Blocks** (or the checkbox labeled similarly) for that **Clinic Scheduler**.

After these steps, the scheduler should see **surgeon** and/or **surgical group** block time in **Anytime Block Release** (**Block Release** tab).

---

## When to escalate (Tier 1 → Tier 2)

If **all** Tier 1 steps are complete and the user **still** cannot find **Surgeon** or **Group** blocks in the **dropdown**, **escalate to Tier 2**.

---

## Tier 2 — Step-by-step

Assume Tier 1 is complete. Then:

### 1. Validate block data exists

Search **block** data tables for **active** blocks for the **surgeon** and/or **group** block. Match on:

- **Block owner name**
- **Hospital** *(owner names can repeat across hospitals — always scope by hospital)*
- **Room name**
- **Block dates**

### 2. Surgeon vs group block presentation

If a block is **missing** from ABR for a **surgeon**, they may be represented only through a **GROUP** block (no standalone surgeon block). Re-check **surgeon group block** mappings from Tier 1.

If appropriate, clarify with the end user: the surgeon may **not** have a **solo** block — what they see may be the **group** block.

### 3. Reproduce with a test account

If blocks still do not appear:

1. Map a **test user** to the **surgeon** and **group block** in question.
2. Ensure the test user is a **Block Releaser** (and has required groups).
3. **Favorite** the surgeon via the **Timefinder** surgeon drop-down.

### 4. Mapping migration check (Apps)

If reproduction fails, verify **user ↔ surgeon** mapping migrated correctly — inspect joins across:

- `auth_user`
- `main_userprofile` (join on **`user_profile_pk`**; treat **`user_profile_id`** as deprecated per your stack)
- `periop_surgeonschedulermapping`

---

## When to escalate (Tier 2 → CES)

After **all** steps above and after reviewing the **Notion** product page, escalate to **CES** (per your routing).

**Product reference — Anytime Block Release:**  
[Product: Anytime Block Release](https://www.notion.so/qventus/Product-Anytime-Block-Release-f748c531284b471c9983c22e7ead0d10)
