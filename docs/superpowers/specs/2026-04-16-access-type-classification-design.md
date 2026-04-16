# Access Type & Timefinder Classification Design

**Date:** 2026-04-16
**Status:** Draft

## Overview

Replace the current generic Classification section (Tier badge + issue_type label) in the Zendesk sidebar with a category-aware display that identifies the specific access type or Timefinder issue type, shows a required-info checklist, and incorporates missing-info requests into the suggested reply.

## Ticket Categories

Tickets are classified into two categories based on Zendesk tags:

### 1. User Access (tags containing `user_access`)

| Access Type | Tier | Required Info |
|---|---|---|
| New user access | 2 | Name, Organization, Email, Job Title |
| Updating existing user | 2 | Name, Organization, Email, Job Title |
| Remove existing user access | 2 | Name, Organization, Email, Job Title |
| Trouble logging in | 1 | Name, Organization, Email, Job Title |
| Other | 2 | Name, Organization, Email, Job Title |

### 2. Timefinder (tags containing `timefinder`)

| Issue Type | Tier | Required Info |
|---|---|---|
| Cannot find Block time or Open Time | 2 | Surgeon Name, Surgery Date, Procedure Name, Service Line, Case Length, Time Slot Type (surgeon-owned block / group-owned block / open time) |
| Hospital Not Available | 2 | Which hospitals missing, Surgeon Name, Surgery Date, Procedure Name, Service Line, Case Length, Time Slot Type |
| Scheduling Form | 1 | *(none specified)* |
| Missing CPT codes or Procedures | 2 | Procedure name, Whether used before without issues |
| Surgeon Provider Not Listed | 2 | Surgeon/provider name, Scheduled at hospital within previous 365 days |
| Other | 2 | *(general detail about the issue)* |

## Architecture

### Detection Flow

1. **Tag hint extraction** (deterministic): Parse Zendesk tags for `user_access__*` or `timefinder__*` prefixes to determine category. Pass this as a hint to the LLM.
2. **LLM classification** (intelligent): The LLM receives the tag hint + ticket content and returns:
   - `category`: `"user_access"` or `"timefinder"`
   - `issue_type`: One of the specific types listed above
   - `tier`: Derived from the issue type priority
   - `required_info`: Object mapping each required field name to `{ "present": bool, "value": string|null }`
   - `summary`: One sentence describing the core issue
   - `drafted_response`: Professional reply that asks for any missing required info
   - `suggested_steps`: Array of next steps for the support agent

### Files to Modify

#### 1. Prompt Template (`backend/products/periop/prompts/draft_response.txt`)

Replace the current generic classification instructions with category-aware instructions:

- Define the two categories and their issue types
- Define the required info fields per issue type
- Instruct the LLM to extract required info from ticket text (subject, description, comments)
- Instruct the LLM to include missing required info in the drafted_response
- Update the JSON return schema to include `category` and `required_info`

**New LLM JSON output schema:**
```json
{
  "category": "user_access | timefinder",
  "tier": 1 | 2,
  "issue_type": "string (from the defined lists)",
  "summary": "one sentence",
  "required_info": {
    "Field Name": { "present": true, "value": "extracted value" },
    "Another Field": { "present": false, "value": null }
  },
  "drafted_response": "string (includes request for missing info)",
  "suggested_steps": ["step1", "step2"]
}
```

#### 2. Periop Orchestrator (`backend/products/periop/orchestrator.py`)

- Extract tag hints from ticket tags (look for `user_access__*` and `timefinder__*` patterns)
- Pass the tag hint to the prompt template as `{tag_hint}`
- Forward `required_info` from LLM result into the response dict

#### 3. Ticket Service (`backend/shared/ticket_service.py`)

- Store `category` in the ticket classification update
- Pass `required_info` through in the `ai_response` dict
- Add `required_info` to the cached AI response (store as JSON string in a new column, or embed in `suggested_steps` JSON — see DB section)

#### 4. Database Schema (`backend/db/schema.sql`)

- Add `category TEXT` column to `tickets` table
- Add `required_info TEXT` column to `ai_responses` table (JSON string)

#### 5. Database Operations (`backend/db/database.py`)

- Update `update_ticket_classification()` to accept and store `category`
- Update `save_ai_response()` to accept and store `required_info`
- Update `get_ai_response()` to return `required_info`

#### 6. Sidebar UI (`zendesk_app/assets/iframe.html`)

**Replace the Classification section** (lines 243-267) with:

**a) Category & Issue Type row:**
- Tier badge (existing style: blue for T1, orange for T2)
- Issue type label badge (existing gray style)

**b) Required Info checklist:**
- Compact table/list below the badges
- Each row: icon + field name + extracted value or "Missing"
- Present fields: green checkmark icon, value shown in normal text
- Missing fields: red X icon, "Missing" in muted/italic text
- CSS: minimal, fits the existing design language

**Visual layout (text representation):**
```
Classification
[Tier 1] [Trouble Logging In]

Required Info
  [check] Name .............. John Smith
  [check] Organization ...... Allina Health
  [x]     Email ............. Missing
  [x]     Job Title ......... Missing

Summary
User reports being unable to log into Periop...

Suggested Reply
Hi John, thank you for reaching out...
Could you also provide your email address and job title
so we can assist you more quickly?
[Copy]

Suggested Steps
1. Check if user exists in system
2. ...
```

## Data Flow

```
Zendesk Ticket (tags, subject, description, comments)
  |
  v
Tag Hint Extraction (registry or orchestrator)
  |  -> category hint: "user_access" or "timefinder" or null
  v
LLM Prompt (includes category hint + required info definitions)
  |
  v
LLM Response JSON
  |  -> category, tier, issue_type, summary, required_info, drafted_response, suggested_steps
  v
ticket_service caches response (ai_responses table + tickets table)
  |
  v
API response to sidebar
  |
  v
iframe.html renderTicket() displays:
  - Tier badge + Issue type label
  - Required info checklist
  - Summary
  - Suggested reply (includes missing info request)
  - Suggested steps
```

## Edge Cases

1. **No category tag found**: LLM classifies based on ticket content alone. Tag hint is "unknown".
2. **Tag conflicts with content**: LLM uses its judgment; tag is a hint, not binding.
3. **All required info present**: Checklist shows all green checks. Drafted reply doesn't ask for info.
4. **No required info for issue type** (e.g., Timefinder > Scheduling Form): Checklist section is hidden.
5. **Cached responses**: Existing cached responses won't have `required_info`. Sidebar handles gracefully — hides checklist if missing.

## Migration

- Add columns via `ALTER TABLE` (SQLite supports adding columns)
- Existing cached AI responses continue to work (new fields default to NULL)
- No data migration needed; old tickets will get new format on next refresh
