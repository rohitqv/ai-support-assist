# Past Ticket PageIndex — Design Spec

**Date:** 2026-04-17
**Status:** Approved

## Goal

Convert 279 past support tickets from `user_access_kb.json` into individual LLM-cleaned markdown files organized by category, with a two-stage PageIndex retrieval system. These past tickets provide resolution paths and tone examples for handling new incoming tickets.

## Context

- `data/knowledge/periop/zendesk_docs/` contains 14 curated investigation runbooks with LLM-driven `doc_index.json` retrieval (built in vectorless RAG work).
- `data/knowledge/periop/user_access_kb.json` contains 279 raw past ticket entries, currently matched via keyword scoring in `_relevant_kb_context()`.
- Zendesk docs answer "how to solve a type of problem"; past tickets answer "how a specific ticket was solved." Both are valuable but serve different purposes and belong in separate folders.

## Folder Structure

```
data/knowledge/periop/
├── zendesk_docs/               # curated runbooks (unchanged)
│   ├── doc_index.json
│   └── *.md
├── past_tickets/               # NEW
│   ├── doc_index.json          # category-level index (stage 1)
│   ├── password_reset/
│   │   ├── doc_index.json      # ticket-level index (stage 2)
│   │   ├── ticket_44324.md
│   │   └── ...
│   ├── user_provisioning/
│   │   ├── doc_index.json
│   │   └── ...
│   ├── access_update/
│   │   ├── doc_index.json
│   │   └── ...
│   ├── account_deactivation/
│   │   ├── doc_index.json
│   │   └── ...
│   └── other/
│       ├── doc_index.json
│       └── ...
└── user_access_kb.json         # kept as source-of-truth, not used at runtime
```

## Pre-defined Categories

| Category | Subfolder | Description |
|---|---|---|
| Password Reset / Login | `password_reset` | Can't log in, password expired, locked out, temporary password needed |
| User Provisioning | `user_provisioning` | New user setup, account creation, mirroring another user's access |
| Access / Permission Update | `access_update` | Add/remove surgeons, locations, providers, or features for existing users |
| Account Deactivation | `account_deactivation` | Remove access for departed staff, disable accounts |
| Other | `other` | Edge cases that don't cleanly fit above; can be manually reclassified later |

Expected rough distribution: password_reset ~40%, access_update ~30%, user_provisioning ~15%, account_deactivation ~10%, other ~5%.

## Build Script

**File:** `scripts/build_past_ticket_index.py`

**Inputs:** `data/knowledge/periop/user_access_kb.json`

**Process:**
1. Read all 279 entries from the source JSON.
2. For each entry, call nano LLM with a prompt that:
   - Classifies the ticket into exactly one of the 5 pre-defined categories.
   - Strips email signatures, disclaimers, forwarded chains, HTML artifacts (`&nbsp;`, etc.).
   - Extracts the core problem and resolution steps.
   - Pulls out key details (URLs, tools used, escalation points).
   - Includes one representative agent response as a tone/template example.
   - Generates a short title, 1-2 sentence summary, and 3-5 customer symptom phrases.
3. Write each ticket as `ticket_{zendesk_id}.md` into the appropriate category subfolder.
4. Generate a **root `doc_index.json`** with one entry per category:
   - `id`, `title`, `summary`, `symptoms` (aggregated common phrases), `ticket_count`
5. Generate a **per-subfolder `doc_index.json`** with one entry per ticket:
   - `id`, `file`, `title`, `summary`, `symptoms`, `category`

**CLI flags:** `--dry-run` (print to stdout), `--source` (override source JSON path).

**LLM output format per ticket:**
```json
{
  "category": "password_reset",
  "title": "Login Issues — Password Reset",
  "summary": "User unable to log in after setup. Reset link expired, required temporary password.",
  "symptoms": ["can't log in", "password not working", "locked out after setup"],
  "problem": "User unable to log in after initial setup email. Reset link had expired.",
  "resolution_steps": [
    "Triggered Okta password reset (automated email)",
    "User reported reset link expired — generated temporary password manually",
    "Directed to https://qventus.okta.com to set new password"
  ],
  "key_details": [
    "Client URL: https://allinahealth.qventus.com/",
    "Okta reset portal: https://qventus.okta.com",
    "Check spam/junk folder for automated emails"
  ],
  "sample_agent_response": "I have triggered a password reset for your account..."
}
```

## Ticket Markdown Format

```markdown
---
zendesk_id: "44324"
zendesk_url: "https://analyticsmd.zendesk.com/agent/tickets/44324"
organization: "Allina::All Hospitals"
category: "password_reset"
---

# Login Issues — Password Reset

**Problem:** User unable to log in after initial setup email. Reset link had expired.

**Resolution path:**
1. Triggered Okta password reset (automated email)
2. User reported reset link expired — generated temporary password manually
3. Directed to https://qventus.okta.com to set new password, then client URL to log in

**Key details:**
- Client URL: https://allinahealth.qventus.com/
- Okta reset portal: https://qventus.okta.com
- Reminder to check spam/junk folder for automated emails

**Sample agent response:**
> I have triggered a password reset for your account. You will receive an automated email with instructions shortly — please be sure to check your spam or junk folder. Once you have updated your password, you can access the platform at: https://allinahealth.qventus.com/
```

## Two-Stage Retrieval

### Stage 1 — Category Selection
- Load root `past_tickets/doc_index.json` (5 entries).
- Send to nano: "which categories are relevant to this ticket?"
- Returns list of category IDs, e.g. `["password_reset", "access_update"]`.

### Stage 2 — Ticket Selection
- For each matched category, load its `doc_index.json`.
- Send to nano: "which specific past tickets are most relevant?"
- Returns list of ticket IDs, e.g. `["ticket_44324", "ticket_43775"]`.
- Load full markdown for matched tickets, respecting a char budget (8000 chars).

### Fallback
If nano fails at either stage, fall back to the existing `_relevant_kb_context()` keyword matching.

### Prompt Templates

**Stage 1 system prompt:**
```
You select which past-ticket categories are relevant to a Zendesk support ticket.
Return JSON: {"relevant_category_ids": ["id1", "id2"]}
Rules:
- Include only categories that contain tickets similar to the incoming one.
- Return an empty list if no categories match.
- Err on inclusion when uncertain.
```

**Stage 2 system prompt:**
```
You select which specific past tickets are most relevant to a Zendesk support ticket.
Return JSON: {"relevant_ticket_ids": ["id1", "id2"]}
Rules:
- Pick up to 3 tickets that best match the incoming ticket's problem.
- Prefer tickets from the same organization when available.
- Return an empty list if none are relevant.
```

## Context Provider Changes

**File:** `backend/products/periop/context.py`

### New function: `_retrieve_past_ticket_examples()`
Implements two-stage retrieval. Signature:
```python
def _retrieve_past_ticket_examples(
    past_tickets_path: str | None,
    ticket_text: str,
    ticket: dict | None,
    nano_client,
    nano_model: str,
    max_chars: int = 8000,
) -> tuple[str, list[dict]]:
    """Returns (formatted_examples, ticket_references)."""
```

### Updated `PeriopContextProvider.__init__`
Add `past_tickets_path` parameter.

### Updated `get_context()` return dict
```python
{
    "relevant_tickets": "",           # deprecated, kept empty
    "playbook": "...",                # unchanged
    "investigation_docs": "...",      # unchanged
    "past_ticket_examples": "...",    # NEW — two-stage retrieval results
    "kb_references": [...]            # includes past ticket refs
}
```

## Prompt Template Update

**File:** `backend/products/periop/prompts/draft_response.txt`

Add a section referencing `past_ticket_examples`:
```
{past_ticket_examples}
```
With guidance like: "Use past ticket examples to inform your resolution approach and match the tone of previous agent responses. Adapt — do not copy verbatim."

## What Does NOT Change

- `zendesk_docs/` folder and its `doc_index.json` — untouched.
- `_retrieve_relevant_docs()` — continues to handle zendesk_docs retrieval.
- `_playbook_prompt_section()` — unchanged.
- `user_access_kb.json` — kept as source-of-truth but no longer read at runtime.
- `_relevant_kb_context()` — kept as fallback, no longer called in the happy path.
