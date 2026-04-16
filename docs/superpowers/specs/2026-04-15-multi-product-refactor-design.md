# Multi-Product Refactoring Design

**Date:** 2026-04-15
**Status:** Approved
**Goal:** Refactor ai-support-assist for multi-product support with decoupled, modular architecture.

## Context

The app currently serves a single product (Periop) as a Zendesk sidebar app. Future products (Inpatient, PCC) will each have their own knowledge bases, playbooks, prompt templates, and potentially different ticket categories. The refactoring must:

- Route tickets to the correct product based on Zendesk's "Solution" custom field
- Allow adding new products by creating a new folder, not editing shared code
- Abstract the knowledge base retrieval layer so vector DB can replace keyword search later
- Keep shared infrastructure (Zendesk client, Azure OpenAI, DB, caching) untouched
- Return a consistent JSON response shape across all products (including "coming soon")

## Directory Structure

```
ai-support-assist/
├── app.py                              # Entry point (unchanged)
├── config.py                           # Global config (unchanged)
├── backend/
│   ├── __init__.py                     # App factory (unchanged)
│   ├── db/
│   │   ├── database.py                 # Add 'product' column, connection factory
│   │   └── schema.sql                  # Updated schema
│   ├── routes/
│   │   └── tickets.py                  # Calls product registry instead of ticket_service directly
│   ├── shared/
│   │   ├── zendesk.py                  # Unchanged — generic Zendesk API client
│   │   ├── responder.py                # Unchanged — generic Azure OpenAI caller
│   │   └── ticket_service.py           # Thin dispatcher: Zendesk fetch, caching, product delegation
│   └── products/
│       ├── registry.py                 # Maps Zendesk Solution field -> product module
│       ├── base.py                     # BaseContextProvider interface for KB retrieval
│       ├── periop/
│       │   ├── __init__.py
│       │   ├── orchestrator.py         # handle_ticket() — full classification + drafting
│       │   ├── context.py              # PeriopContextProvider — keyword search + playbook
│       │   └── prompts/
│       │       └── draft_response.txt  # Periop-specific system prompt
│       ├── inpatient/
│       │   ├── __init__.py
│       │   └── orchestrator.py         # handle_ticket() -> returns "coming soon"
│       └── pcc/
│           ├── __init__.py
│           └── orchestrator.py         # handle_ticket() -> returns "coming soon"
├── data/
│   └── knowledge/
│       └── periop/                     # Moved from data/knowledge/
│           ├── user_access_kb.json
│           └── user_access_ai_playbook.json
├── config/
│   └── client_access_delegation.json   # Stays shared (clients span products)
├── prompts/
│   └── __init__.py                     # Shared prompt loader (unchanged)
└── tests/
    ├── test_database.py
    ├── test_responder.py
    └── test_registry.py                # New: product routing tests
```

## Component Design

### 1. Product Registry (`backend/products/registry.py`)

Maps Zendesk ticket tags to a product module. The "Solution" dropdown value (e.g., "Periop") appears as a lowercase tag on the ticket, so tag-based routing is simpler and avoids needing a custom field ID.

- Maintains a mapping: `{"periop": periop_module, "inpatient": inpatient_module, "pcc": pcc_module}`
- Exposes `resolve_product(ticket) -> (product_key, module)`:
  - Scans ticket tags for known product keywords
  - Normalizes tags (lowercase, strip whitespace)
  - Returns the first matching product module
  - Returns `None` if no match (ticket_service returns "unknown_product" status)

### 2. Response Contract

All products return the same JSON shape:

```json
{
    "status": "ok | coming_soon",
    "product": "periop",
    "classification": {
        "tier": "Tier 1",
        "issue_type": "Login Issue",
        "summary": "..."
    },
    "drafted_response": "...",
    "suggested_steps": ["..."]
}
```

When `status` is `"coming_soon"`, `classification`, `drafted_response`, and `suggested_steps` are `null`.

### 3. Context Provider (`backend/products/base.py`)

Abstract interface for knowledge base retrieval:

```python
class BaseContextProvider:
    def get_context(self, ticket_text, organization=None) -> dict:
        """Returns context for LLM prompt construction.

        Returns:
            {
                "relevant_tickets": "...formatted string of similar past tickets...",
                "playbook": "...formatted playbook section...",
            }
        """
        raise NotImplementedError
```

**`backend/products/periop/context.py`** implements `PeriopContextProvider`:
- Moves current keyword search logic from `backend/shared/knowledge_base.py`
- Loads from `data/knowledge/periop/user_access_kb.json` and `user_access_ai_playbook.json`
- Same scoring/retrieval logic as today

When vector DB is introduced, a new provider (e.g., `VectorContextProvider`) replaces the keyword search internals while returning the same dict shape. The orchestrator doesn't change.

### 4. Periop Orchestrator (`backend/products/periop/orchestrator.py`)

```python
def handle_ticket(ticket, client_info, conn) -> dict:
```

- Creates `PeriopContextProvider`, calls `get_context(ticket_text, org)`
- Loads the Periop prompt template from `products/periop/prompts/draft_response.txt`
- Calls `ResponseDrafter` (shared) with the prompt + context
- Parses classification fields (tier, issue_type, summary)
- Returns the standard response dict with `"status": "ok"`

### 5. Coming Soon Orchestrators (`inpatient/`, `pcc/`)

```python
def handle_ticket(ticket, client_info, conn) -> dict:
    return {
        "status": "coming_soon",
        "product": "inpatient",  # or "pcc"
        "classification": None,
        "drafted_response": None,
        "suggested_steps": None,
    }
```

### 6. Ticket Service Changes (`backend/shared/ticket_service.py`)

Becomes a thin dispatcher. Retains:
- Zendesk ticket fetching (via `ZendeskClient`)
- Client/organization matching (from `client_access_delegation.json`)
- DB caching — check for cached AI response (now scoped by product), store new ones

Delegates AI work:
```
ticket_service → registry.resolve_product(ticket) → product.handle_ticket()
```

### 7. Database Changes (`backend/db/`)

**Schema:** Add `product TEXT` column to both `tickets` and `ai_responses` tables.
- Cache lookups become scoped: find AI response for this zendesk_id AND this product
- `clear-ai-cache` endpoint can optionally clear per-product or all

**Connection factory:** Add a `get_connection()` function that abstracts connection creation.
- Currently returns SQLite connection
- When swapping to Postgres (via Colima), change this one function + fix placeholder syntax
- Rest of the code calls `get_connection()` and uses standard SQL

**Migration:** Since this is a POC with SQLite, update `schema.sql` and let the app recreate the DB. No migration tooling needed.

## Files Deleted

- `backend/shared/knowledge_base.py` — logic split into `backend/products/base.py` (interface) + `backend/products/periop/context.py` (implementation)

## Files Unchanged

- `app.py` — Flask entry point
- `config.py` — global config
- `backend/shared/zendesk.py` — generic Zendesk API client
- `backend/shared/responder.py` — generic Azure OpenAI caller
- `zendesk_app/` — Zendesk sidebar frontend
- `config/client_access_delegation.json` — shared client metadata
- `scripts/build_user_access_kb.py` — KB builder script

## Future Considerations

- **Vector DB:** Swap `PeriopContextProvider` internals or create a new provider class. The `get_context()` interface stays the same.
- **Postgres via Colima:** Change `get_connection()` in `database.py`, adjust placeholder syntax (`?` -> `%s`), remove PRAGMA statements.
- **Common prompts:** When a second product goes active, extract shared prompt fragments into a `prompts/common/` folder if needed.
- **Pydantic models:** Can be added later for request validation, config validation, and structured AI outputs (following ai-config-assist patterns).
