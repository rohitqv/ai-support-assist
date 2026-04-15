# Multi-Product Refactoring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor ai-support-assist so tickets are routed to product-specific modules (Periop, Inpatient, PCC) based on the Zendesk "Solution" field, with decoupled knowledge base providers and a consistent response contract.

**Architecture:** Product registry maps Zendesk Solution field to product modules. Each product exposes `handle_ticket()` and a context provider for KB retrieval. Shared infrastructure (Zendesk client, Azure OpenAI, DB, caching) remains untouched. Coming-soon products return a structured response with `status: "coming_soon"`.

**Tech Stack:** Python 3.11+, Flask 3.0+, SQLite, Azure OpenAI, pytest

**Spec:** `docs/superpowers/specs/2026-04-15-multi-product-refactor-design.md`

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Create | `backend/products/__init__.py` | Package marker |
| Create | `backend/products/registry.py` | Map Solution field → product module |
| Create | `backend/products/base.py` | `BaseContextProvider` interface |
| Create | `backend/products/periop/__init__.py` | Package marker |
| Create | `backend/products/periop/orchestrator.py` | `handle_ticket()` — classify + draft via LLM |
| Create | `backend/products/periop/context.py` | `PeriopContextProvider` — keyword search + playbook |
| Move | `prompts/tickets/draft_response.txt` → `backend/products/periop/prompts/draft_response.txt` | Periop-specific prompt |
| Create | `backend/products/inpatient/__init__.py` | Package marker |
| Create | `backend/products/inpatient/orchestrator.py` | `handle_ticket()` → coming soon |
| Create | `backend/products/pcc/__init__.py` | Package marker |
| Create | `backend/products/pcc/orchestrator.py` | `handle_ticket()` → coming soon |
| Modify | `backend/db/schema.sql` | Add `product` column to both tables |
| Modify | `backend/db/database.py` | Connection factory, product-scoped queries |
| Modify | `backend/shared/ticket_service.py` | Thin dispatcher using registry |
| Modify | `backend/shared/responder.py` | Remove KB coupling, accept prompt + context |
| Modify | `backend/routes/tickets.py` | No changes needed (delegates to ticket_service) |
| Modify | `config.py` | Remove product-specific KB paths, add knowledge base dir |
| Delete | `backend/shared/knowledge_base.py` | Logic moves to `base.py` + `periop/context.py` |
| Move | `data/knowledge/user_access_kb.json` → `data/knowledge/periop/user_access_kb.json` | Periop KB |
| Move | `data/knowledge/user_access_ai_playbook.json` → `data/knowledge/periop/user_access_ai_playbook.json` | Periop playbook |
| Create | `tests/test_registry.py` | Product routing tests |
| Modify | `tests/test_database.py` | Update for product column |
| Modify | `tests/test_responder.py` | Update for new responder interface |

---

### Task 1: Database — Add Product Column and Connection Factory

**Files:**
- Modify: `backend/db/schema.sql`
- Modify: `backend/db/database.py`
- Modify: `tests/test_database.py`

- [ ] **Step 1: Update schema.sql**

Replace the full contents of `backend/db/schema.sql`:

```sql
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zendesk_id TEXT UNIQUE NOT NULL,
    product TEXT,
    subject TEXT NOT NULL,
    description TEXT,
    organization TEXT,
    status TEXT,
    tier INTEGER,
    issue_type TEXT,
    summary TEXT,
    zendesk_url TEXT,
    created_at TEXT,
    updated_at TEXT,
    fetched_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ai_responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    product TEXT,
    drafted_response TEXT NOT NULL,
    suggested_steps TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
```

- [ ] **Step 2: Update database.py with connection factory and product-scoped queries**

Replace the full contents of `backend/db/database.py`:

```python
import os
import sqlite3

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def get_connection(db_path):
    """Connection factory. Returns a DB connection.

    Currently SQLite. When migrating to Postgres, change this function
    and update placeholder syntax (? -> %s) in queries.
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


# Keep old name as alias for backwards compatibility during migration
get_db = get_connection


def close_db(conn):
    if conn:
        conn.close()


def init_db(db_path):
    os.makedirs(os.path.dirname(os.path.abspath(db_path)) or ".", exist_ok=True)
    conn = get_connection(db_path)
    with open(SCHEMA_PATH, "r") as f:
        conn.executescript(f.read())
    conn.close()


def upsert_ticket(conn, ticket):
    conn.execute(
        """INSERT INTO tickets (zendesk_id, product, subject, description, organization, status, zendesk_url, created_at, updated_at)
        VALUES (:zendesk_id, :product, :subject, :description, :organization, :status, :zendesk_url, :created_at, :updated_at)
        ON CONFLICT(zendesk_id) DO UPDATE SET
            product=excluded.product,
            subject=excluded.subject,
            description=excluded.description,
            organization=excluded.organization,
            status=excluded.status,
            updated_at=excluded.updated_at,
            fetched_at=CURRENT_TIMESTAMP
        """,
        ticket,
    )
    conn.commit()


def update_ticket_classification(conn, zendesk_id, tier, issue_type, summary):
    conn.execute(
        "UPDATE tickets SET tier=?, issue_type=?, summary=? WHERE zendesk_id=?",
        (tier, issue_type, summary, zendesk_id),
    )
    conn.commit()


def get_ticket_by_id(conn, ticket_id):
    row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return dict(row) if row else None


def get_ticket_by_zendesk_id(conn, zendesk_id):
    row = conn.execute(
        "SELECT * FROM tickets WHERE zendesk_id = ?",
        (str(zendesk_id),),
    ).fetchone()
    return dict(row) if row else None


def get_ai_response(conn, ticket_id, product=None):
    if product:
        row = conn.execute(
            "SELECT * FROM ai_responses WHERE ticket_id = ? AND product = ? ORDER BY created_at DESC LIMIT 1",
            (ticket_id, product),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM ai_responses WHERE ticket_id = ? ORDER BY created_at DESC LIMIT 1",
            (ticket_id,),
        ).fetchone()
    return dict(row) if row else None


def save_ai_response(conn, ticket_id, drafted_response, suggested_steps, product=None):
    conn.execute(
        "INSERT INTO ai_responses (ticket_id, product, drafted_response, suggested_steps) VALUES (?, ?, ?, ?)",
        (ticket_id, product, drafted_response, suggested_steps),
    )
    conn.commit()


def clear_ai_responses(conn):
    """Remove all cached LLM drafts so the next view regenerates with current prompts/playbook."""
    cur = conn.execute("DELETE FROM ai_responses")
    conn.commit()
    return cur.rowcount


def clear_ai_response_for_ticket(conn, ticket_id):
    """Remove cached AI response for a single ticket so it regenerates on next view."""
    cur = conn.execute("DELETE FROM ai_responses WHERE ticket_id = ?", (ticket_id,))
    conn.commit()
    return cur.rowcount
```

- [ ] **Step 3: Update tests/test_database.py**

Replace the full contents of `tests/test_database.py`:

```python
import os
import tempfile
import pytest
from backend.db.database import (
    init_db, get_connection, close_db, upsert_ticket,
    get_ticket_by_zendesk_id, save_ai_response, get_ai_response,
)


@pytest.fixture
def db_path():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield path
    os.unlink(path)


def test_init_db_creates_tables(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    tables = [row[0] for row in cursor.fetchall()]
    close_db(conn)
    assert "tickets" in tables
    assert "ai_responses" in tables


def test_upsert_ticket_with_product(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    upsert_ticket(conn, {
        "zendesk_id": "12345",
        "product": "periop",
        "subject": "Test ticket",
        "description": "A test",
        "organization": "TestOrg",
        "status": "open",
        "zendesk_url": "https://example.com/12345",
        "created_at": "2026-04-13T10:00:00Z",
        "updated_at": "2026-04-13T10:00:00Z",
    })
    row = conn.execute("SELECT * FROM tickets WHERE zendesk_id = '12345'").fetchone()
    close_db(conn)
    assert row is not None
    assert row["subject"] == "Test ticket"
    assert row["product"] == "periop"


def test_ai_response_scoped_by_product(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    upsert_ticket(conn, {
        "zendesk_id": "99",
        "product": "periop",
        "subject": "Test",
        "description": "Test",
        "organization": "Org",
        "status": "open",
        "zendesk_url": "https://example.com/99",
        "created_at": "2026-04-13T10:00:00Z",
        "updated_at": "2026-04-13T10:00:00Z",
    })
    ticket = get_ticket_by_zendesk_id(conn, "99")
    save_ai_response(conn, ticket["id"], "Periop draft", '["step1"]', product="periop")
    save_ai_response(conn, ticket["id"], "Inpatient draft", '["step2"]', product="inpatient")

    periop_resp = get_ai_response(conn, ticket["id"], product="periop")
    assert periop_resp["drafted_response"] == "Periop draft"

    inpatient_resp = get_ai_response(conn, ticket["id"], product="inpatient")
    assert inpatient_resp["drafted_response"] == "Inpatient draft"

    any_resp = get_ai_response(conn, ticket["id"])
    assert any_resp is not None
    close_db(conn)
```

- [ ] **Step 4: Run tests to verify**

Run: `pytest tests/test_database.py -v`
Expected: All 3 tests PASS

- [ ] **Step 5: Delete old database file so schema is recreated**

Run: `rm -f data/tickets.db`

- [ ] **Step 6: Commit**

```bash
git add backend/db/schema.sql backend/db/database.py tests/test_database.py
git commit -m "refactor: add product column to DB schema and connection factory"
```

---

### Task 2: Base Context Provider and Periop Context

**Files:**
- Create: `backend/products/__init__.py`
- Create: `backend/products/base.py`
- Create: `backend/products/periop/__init__.py`
- Create: `backend/products/periop/context.py`
- Delete: `backend/shared/knowledge_base.py`

- [ ] **Step 1: Create package markers**

Create `backend/products/__init__.py`:
```python
"""Product modules — one sub-package per Zendesk Solution."""
```

Create `backend/products/periop/__init__.py`:
```python
"""Periop product module — handles tickets with Solution containing 'Periop'."""
```

- [ ] **Step 2: Create backend/products/base.py**

```python
"""Base context provider — interface for knowledge base retrieval.

Each product implements get_context() to return relevant KB context for
the LLM. Today this is keyword search over JSON files; tomorrow it could
be a vector database query. The orchestrator only calls get_context() and
doesn't know the implementation details.
"""

from __future__ import annotations


class BaseContextProvider:
    """Abstract base for product-specific knowledge retrieval."""

    def get_context(self, ticket_text: str, organization: str | None = None) -> dict:
        """Return context for LLM prompt construction.

        Args:
            ticket_text: Combined ticket subject + description + comments.
            organization: Zendesk organization name (for relevance scoring).

        Returns:
            dict with keys:
                "relevant_tickets": formatted string of similar past tickets
                "playbook": formatted playbook section for system prompt
        """
        raise NotImplementedError
```

- [ ] **Step 3: Create backend/products/periop/context.py**

This moves all logic from `backend/shared/knowledge_base.py` into the Periop context provider. The file paths now point to `data/knowledge/periop/`.

```python
"""Periop knowledge base context provider — keyword search + playbook."""

from __future__ import annotations

import json
import re
from pathlib import Path

from backend.products.base import BaseContextProvider


def _tokenize(text):
    if not text:
        return set()
    words = re.findall(r"[a-zA-Z0-9]{3,}", (text or "").lower())
    return set(words)


def _clip(text, max_len):
    if not text:
        return ""
    t = text.strip()
    if len(t) <= max_len:
        return t
    return t[: max_len - 3] + "..."


_cache = {"path": None, "mtime": None, "data": None}
_playbook_cache = {"path": None, "mtime": None, "data": None}


def _load_kb_json(path):
    """Load KB JSON. Returns None if missing or invalid."""
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _cache
    if _cache["path"] == str(p.resolve()) and _cache["mtime"] == mtime and _cache["data"] is not None:
        return _cache["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    entries = data.get("entries")
    if not isinstance(entries, list):
        return None
    _cache = {"path": str(p.resolve()), "mtime": mtime, "data": data}
    return data


def _load_playbook_json(path):
    """Load playbook JSON. Returns None if missing or invalid."""
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _playbook_cache
    if (
        _playbook_cache["path"] == str(p.resolve())
        and _playbook_cache["mtime"] == mtime
        and _playbook_cache["data"] is not None
    ):
        return _playbook_cache["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    _playbook_cache = {"path": str(p.resolve()), "mtime": mtime, "data": data}
    return data


def _playbook_prompt_section(playbook_path, max_chars=12000):
    """Return a compact playbook string for LLM system/user context, or empty string."""
    data = _load_playbook_json(playbook_path)
    if not data:
        return ""

    lines = []
    meta = data.get("meta") or {}
    title = meta.get("title", "User access playbook")
    lines.append(f"## {title}\n")
    lines.append(
        "Map the ticket to the patterns below when helpful; combine with past ticket examples. "
        "Do not invent passwords or credentials.\n\n"
    )
    for note in meta.get("notes", []):
        lines.append(f"- {note}\n")
    lines.append("\n")

    gp = data.get("global_principles") or {}
    if gp.get("tone"):
        lines.append(f"**Tone:** {gp['tone']}\n")
    collect = gp.get("first_response_collect")
    if collect:
        lines.append("**Often collect first:** " + "; ".join(collect) + "\n")
    ctp = gp.get("common_technical_paths") or []
    if ctp:
        lines.append("**Common paths:**\n")
        for p in ctp:
            name = p.get("name") or ""
            when = p.get("when") or ""
            lines.append(f"- {name}: {when}\n")
    lines.append("\n### Issue patterns\n")

    for it in data.get("issue_types") or []:
        iid = it.get("id", "")
        lines.append(f"\n**{iid}** — {it.get('summary', '')}\n")
        sig = it.get("signals") or []
        if sig:
            lines.append(f"Signals: {', '.join(sig)}\n")
        for step in it.get("resolution_path") or []:
            lines.append(f"  - {step}\n")

    eh = data.get("escalation_hints") or {}
    when_esc = eh.get("when_to_escalate")
    if when_esc:
        lines.append("\n### When to escalate\n")
        for w in when_esc:
            lines.append(f"  - {w}\n")

    text = "".join(lines)
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3] + "..."


def _relevant_kb_context(ticket_text, kb_path, organization=None, limit=5, max_chars=6000):
    """Return a string of past ticket resolutions for the LLM, or empty string."""
    data = _load_kb_json(kb_path)
    if not data:
        return ""

    org = (organization or "").lower()
    q_tokens = _tokenize(ticket_text)

    scored = []
    for e in data.get("entries", []):
        e_org = (e.get("organization") or "").lower()
        score = 0
        if org and e_org and (org in e_org or e_org in org):
            score += 5
        elif org and e_org:
            o1 = org.split("::")[0].strip()
            o2 = e_org.split("::")[0].strip()
            if o1 and o2 and (o1 in o2 or o2 in o1):
                score += 3

        e_text = " ".join(
            [
                e.get("subject") or "",
                " ".join(e.get("customer_public_messages") or [])[:1500],
            ]
        )
        overlap = len(q_tokens & _tokenize(e_text))
        score += min(overlap, 12)

        if score > 0:
            scored.append((score, e))

    scored.sort(key=lambda x: -x[0])
    picked = [e for _, e in scored[:limit]]

    lines = []
    total = 0
    for e in picked:
        block_parts = [
            f"Ticket #{e.get('zendesk_id')} ({e.get('organization', '')}) — {e.get('subject', '')}",
        ]
        for i, rep in enumerate(e.get("agent_public_replies") or [], 1):
            block_parts.append(f"  Agent reply {i}: {_clip(rep, 900)}")
        for i, note in enumerate(e.get("internal_agent_notes") or [], 1):
            block_parts.append(f"  Internal note {i}: {_clip(note, 500)}")
        block = "\n".join(block_parts)
        if total + len(block) > max_chars:
            break
        lines.append(block)
        total += len(block) + 1

    if not lines:
        return ""

    return (
        "Past user-access tickets (reference for tone, steps, and solutions — adapt to the current case):\n"
        + "\n---\n".join(lines)
    )


class PeriopContextProvider(BaseContextProvider):
    """Periop knowledge base: keyword search over resolved tickets + playbook."""

    def __init__(self, kb_path: str, playbook_path: str):
        self.kb_path = kb_path
        self.playbook_path = playbook_path

    def get_context(self, ticket_text: str, organization: str | None = None) -> dict:
        return {
            "relevant_tickets": _relevant_kb_context(
                ticket_text, self.kb_path, organization=organization
            ),
            "playbook": _playbook_prompt_section(self.playbook_path),
        }
```

- [ ] **Step 4: Delete backend/shared/knowledge_base.py**

Run: `rm backend/shared/knowledge_base.py`

- [ ] **Step 5: Commit**

```bash
git add backend/products/__init__.py backend/products/base.py \
       backend/products/periop/__init__.py backend/products/periop/context.py
git rm backend/shared/knowledge_base.py
git commit -m "refactor: create BaseContextProvider and PeriopContextProvider

Moves knowledge base logic from shared/knowledge_base.py into
products/base.py (interface) and products/periop/context.py (implementation)."
```

---

### Task 3: Move Knowledge Files and Prompt Template

**Files:**
- Move: `data/knowledge/user_access_kb.json` → `data/knowledge/periop/user_access_kb.json`
- Move: `data/knowledge/user_access_ai_playbook.json` → `data/knowledge/periop/user_access_ai_playbook.json`
- Move: `prompts/tickets/draft_response.txt` → `backend/products/periop/prompts/draft_response.txt`
- Modify: `config.py`

- [ ] **Step 1: Move knowledge files**

```bash
mkdir -p data/knowledge/periop
git mv data/knowledge/user_access_kb.json data/knowledge/periop/user_access_kb.json
git mv data/knowledge/user_access_ai_playbook.json data/knowledge/periop/user_access_ai_playbook.json
```

- [ ] **Step 2: Move prompt template**

```bash
mkdir -p backend/products/periop/prompts
git mv prompts/tickets/draft_response.txt backend/products/periop/prompts/draft_response.txt
```

- [ ] **Step 3: Update config.py**

Replace the full contents of `config.py`:

```python
"""Central configuration — env vars and repo-root paths."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

_BASE_DIR = Path(__file__).resolve().parent
load_dotenv(_BASE_DIR / ".env", override=False)


class Config:
    """Application settings from environment."""

    BASE_DIR: str = str(_BASE_DIR)
    PROMPTS_DIR: str = str(_BASE_DIR / "prompts")

    ZENDESK_API_TOKEN = os.getenv("ZENDESK_API_TOKEN")
    ZENDESK_URL = os.getenv("ZENDESK_URL")
    ZENDESK_EMAIL = os.getenv("ZENDESK_EMAIL")

    AZURE_ENDPOINT = os.getenv("azure_endpoint")
    AZURE_API_KEY = os.getenv("api_key")
    AZURE_API_VERSION = os.getenv("api_version")
    AZURE_MODEL_NAME = os.getenv("AZURE_MODEL_NAME")

    DB_PATH = os.getenv("DB_PATH", str(_BASE_DIR / "data" / "tickets.db"))

    # Base directory for per-product knowledge files
    KNOWLEDGE_BASE_DIR = str(_BASE_DIR / "data" / "knowledge")

    # Per-client metadata (display name, EHR, access_managed_by: qventus vs client).
    CLIENTS_JSON_PATH = os.getenv(
        "CLIENTS_JSON_PATH",
        str(_BASE_DIR / "config" / "client_access_delegation.json"),
    )

    LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY")
    LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY")
    LANGFUSE_HOST = os.getenv("LANGFUSE_HOST")
```

- [ ] **Step 4: Commit**

```bash
git add config.py data/knowledge/periop/ backend/products/periop/prompts/
git rm prompts/tickets/draft_response.txt
git commit -m "refactor: move knowledge files and prompt to periop product directory"
```

---

### Task 4: Product Registry

**Files:**
- Create: `backend/products/registry.py`
- Create: `tests/test_registry.py`

- [ ] **Step 1: Write failing test for registry**

Create `tests/test_registry.py`:

```python
import pytest
from backend.products.registry import resolve_product, COMING_SOON_RESPONSE


def _make_ticket(solution_value):
    """Build a minimal ticket dict with a Solution custom field."""
    return {
        "zendesk_id": "100",
        "subject": "Test",
        "custom_fields": [
            {"id": 12345, "value": solution_value},
        ],
    }


def test_resolve_periop():
    product_key, module = resolve_product({"tags": ["periop"]})
    assert product_key == "periop"
    assert hasattr(module, "handle_ticket")


def test_resolve_inpatient():
    product_key, module = resolve_product({"tags": ["inpatient"]})
    assert product_key == "inpatient"
    assert hasattr(module, "handle_ticket")


def test_resolve_pcc():
    product_key, module = resolve_product({"tags": ["pcc"]})
    assert product_key == "pcc"
    assert hasattr(module, "handle_ticket")


def test_resolve_unknown_returns_none():
    result = resolve_product({"tags": ["billing"]})
    assert result is None


def test_resolve_no_tags_returns_none():
    result = resolve_product({"tags": []})
    assert result is None


def test_resolve_case_insensitive():
    product_key, _ = resolve_product({"tags": ["Periop", "qventus"]})
    assert product_key == "periop"


def test_coming_soon_response_shape():
    resp = COMING_SOON_RESPONSE("inpatient")
    assert resp["status"] == "coming_soon"
    assert resp["product"] == "inpatient"
    assert resp["classification"] is None
    assert resp["drafted_response"] is None
    assert resp["suggested_steps"] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_registry.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'backend.products.registry'`

- [ ] **Step 3: Create backend/products/registry.py**

```python
"""Product registry — maps Zendesk ticket to the correct product module.

Resolution strategy: check ticket tags for known product keywords.
The Zendesk "Solution" field (e.g., "Periop") typically appears as a
lowercase tag on the ticket.
"""

from __future__ import annotations

from typing import Any


# Lazy imports to avoid circular dependencies
_PRODUCT_MAP: dict[str, Any] = {}


def _get_product_map():
    """Lazily load product modules."""
    if not _PRODUCT_MAP:
        from backend.products.periop import orchestrator as periop_mod
        from backend.products.inpatient import orchestrator as inpatient_mod
        from backend.products.pcc import orchestrator as pcc_mod

        _PRODUCT_MAP["periop"] = periop_mod
        _PRODUCT_MAP["inpatient"] = inpatient_mod
        _PRODUCT_MAP["pcc"] = pcc_mod
    return _PRODUCT_MAP


# Tag keywords that identify each product
_TAG_TO_PRODUCT = {
    "periop": "periop",
    "inpatient": "inpatient",
    "pcc": "pcc",
}


def resolve_product(ticket: dict) -> tuple[str, Any] | None:
    """Determine which product module handles this ticket.

    Checks ticket tags for known product keywords.
    Returns (product_key, module) or None if no match.
    """
    tags = [t.lower().strip() for t in (ticket.get("tags") or [])]
    product_map = _get_product_map()

    for tag in tags:
        if tag in _TAG_TO_PRODUCT:
            product_key = _TAG_TO_PRODUCT[tag]
            module = product_map.get(product_key)
            if module:
                return (product_key, module)

    return None


def COMING_SOON_RESPONSE(product: str) -> dict:
    """Standard response for products not yet implemented."""
    return {
        "status": "coming_soon",
        "product": product,
        "classification": None,
        "drafted_response": None,
        "suggested_steps": None,
    }
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_registry.py -v`
Expected: All 7 tests PASS

(Note: This depends on the orchestrator modules existing. If they don't yet, create stubs first — see Task 5.)

- [ ] **Step 6: Commit**

```bash
git add backend/products/registry.py tests/test_registry.py
git commit -m "feat: add product registry for routing tickets by Solution tag"
```

---

### Task 5: Coming Soon Orchestrators (Inpatient + PCC)

**Files:**
- Create: `backend/products/inpatient/__init__.py`
- Create: `backend/products/inpatient/orchestrator.py`
- Create: `backend/products/pcc/__init__.py`
- Create: `backend/products/pcc/orchestrator.py`

- [ ] **Step 1: Create inpatient package and orchestrator**

Create `backend/products/inpatient/__init__.py`:
```python
"""Inpatient product module — coming soon."""
```

Create `backend/products/inpatient/orchestrator.py`:
```python
"""Inpatient orchestrator — returns coming soon response."""

from __future__ import annotations

from backend.products.registry import COMING_SOON_RESPONSE


def handle_ticket(ticket: dict, client_info: dict | None, conn) -> dict:
    """Handle an Inpatient ticket. Not yet implemented."""
    return COMING_SOON_RESPONSE("inpatient")
```

- [ ] **Step 2: Create PCC package and orchestrator**

Create `backend/products/pcc/__init__.py`:
```python
"""PCC product module — coming soon."""
```

Create `backend/products/pcc/orchestrator.py`:
```python
"""PCC orchestrator — returns coming soon response."""

from __future__ import annotations

from backend.products.registry import COMING_SOON_RESPONSE


def handle_ticket(ticket: dict, client_info: dict | None, conn) -> dict:
    """Handle a PCC ticket. Not yet implemented."""
    return COMING_SOON_RESPONSE("pcc")
```

- [ ] **Step 3: Run registry tests to confirm everything wires up**

Run: `pytest tests/test_registry.py -v`
Expected: All 7 tests PASS

- [ ] **Step 4: Commit**

```bash
git add backend/products/inpatient/ backend/products/pcc/
git commit -m "feat: add coming-soon orchestrators for Inpatient and PCC products"
```

---

### Task 6: Refactor Responder to Accept Prompt and Context

**Files:**
- Modify: `backend/shared/responder.py`
- Modify: `tests/test_responder.py`

- [ ] **Step 1: Update responder.py — remove KB coupling**

The `ResponseDrafter` should no longer load KB/playbook itself. Instead, the orchestrator passes the fully constructed system prompt and context. Replace the full contents of `backend/shared/responder.py`:

```python
"""Azure OpenAI response drafter — generic LLM caller for ticket classification + drafting."""

import json
from openai import AzureOpenAI


class ResponseDrafter:
    def __init__(self, endpoint, api_key, api_version, model):
        self.client = AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
        )
        self.model = model

    def draft_response(self, ticket, system_prompt, context_block=""):
        """Classify ticket and draft response in a single LLM call.

        Args:
            ticket: Dict with zendesk_id, subject, description, organization, status, comments.
            system_prompt: Fully constructed system prompt (including playbook if any).
            context_block: Additional context (e.g., relevant KB entries) appended to user message.

        Returns dict with: tier, issue_type, summary, drafted_response, suggested_steps.
        """
        description = ticket.get("description") or ""
        comments_text = ""
        if ticket.get("comments"):
            comments_text = "\n\nConversation history:\n" + "\n---\n".join(
                c["body"] for c in ticket["comments"] if c.get("body")
            )

        user_message = (
            f"Ticket #{ticket.get('zendesk_id')}\n"
            f"Subject: {ticket.get('subject', '')}\n"
            f"Organization: {ticket.get('organization', '')}\n"
            f"Status: {ticket.get('status', '')}\n\n"
            f"Description:\n{description[:2000]}\n"
            f"{comments_text[:2000]}"
        )

        if context_block:
            user_message += "\n\n" + context_block

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"LLM returned non-JSON content: {content[:200]!r}") from exc
        return {
            "tier": parsed.get("tier"),
            "issue_type": parsed.get("issue_type"),
            "summary": parsed.get("summary"),
            "drafted_response": parsed.get("drafted_response", ""),
            "suggested_steps": parsed.get("suggested_steps", []),
        }
```

- [ ] **Step 2: Update tests/test_responder.py**

Replace the full contents of `tests/test_responder.py`:

```python
import json
import pytest
from unittest.mock import MagicMock, patch


def _make_mock_response(content_dict):
    """Build a mock Azure OpenAI response."""
    mock_choice = MagicMock()
    mock_choice.message.content = json.dumps(content_dict)
    mock_resp = MagicMock()
    mock_resp.choices = [mock_choice]
    return mock_resp


@patch("backend.shared.responder.AzureOpenAI")
def test_draft_response_returns_classification_fields(mock_azure_cls):
    mock_client = MagicMock()
    mock_azure_cls.return_value = mock_client
    mock_client.chat.completions.create.return_value = _make_mock_response({
        "tier": 1,
        "issue_type": "Login Issue",
        "summary": "User cannot log in after password change",
        "drafted_response": "Hi, I can help with your login issue.",
        "suggested_steps": ["Check Okta status", "Reset password"],
    })

    from backend.shared.responder import ResponseDrafter
    drafter = ResponseDrafter(
        endpoint="https://fake.openai.azure.com",
        api_key="fake-key",
        api_version="2024-02-01",
        model="gpt-5-ces",
    )

    result = drafter.draft_response(
        {"zendesk_id": "100", "subject": "Login Issue", "description": "Can't log in",
         "organization": "TestOrg", "status": "open"},
        system_prompt="You are a support assistant.",
        context_block="Past tickets: ...",
    )

    assert result["tier"] == 1
    assert result["issue_type"] == "Login Issue"
    assert result["summary"] == "User cannot log in after password change"
    assert result["drafted_response"] == "Hi, I can help with your login issue."
    assert result["suggested_steps"] == ["Check Okta status", "Reset password"]


@patch("backend.shared.responder.AzureOpenAI")
def test_draft_response_defaults_missing_classification(mock_azure_cls):
    mock_client = MagicMock()
    mock_azure_cls.return_value = mock_client
    mock_client.chat.completions.create.return_value = _make_mock_response({
        "drafted_response": "Hi, let me help.",
        "suggested_steps": ["Step 1"],
    })

    from backend.shared.responder import ResponseDrafter
    drafter = ResponseDrafter(
        endpoint="https://fake.openai.azure.com",
        api_key="fake-key",
        api_version="2024-02-01",
        model="gpt-5-ces",
    )

    result = drafter.draft_response(
        {"zendesk_id": "200", "subject": "Help", "description": "Need help",
         "organization": "Org", "status": "open"},
        system_prompt="You are a support assistant.",
    )

    assert result["tier"] is None
    assert result["issue_type"] is None
    assert result["summary"] is None
    assert result["drafted_response"] == "Hi, let me help."


@patch("backend.shared.responder.AzureOpenAI")
def test_draft_response_raises_on_invalid_json(mock_azure_cls):
    mock_client = MagicMock()
    mock_azure_cls.return_value = mock_client
    mock_choice = MagicMock()
    mock_choice.message.content = "This is not JSON"
    mock_resp = MagicMock()
    mock_resp.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_resp

    from backend.shared.responder import ResponseDrafter
    drafter = ResponseDrafter(
        endpoint="https://fake.openai.azure.com",
        api_key="fake-key",
        api_version="2024-02-01",
        model="gpt-5-ces",
    )

    with pytest.raises(ValueError, match="LLM returned non-JSON"):
        drafter.draft_response(
            {"zendesk_id": "300", "subject": "Test", "description": "Test",
             "organization": "Org", "status": "open"},
            system_prompt="You are a support assistant.",
        )
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/test_responder.py -v`
Expected: All 3 tests PASS

- [ ] **Step 4: Commit**

```bash
git add backend/shared/responder.py tests/test_responder.py
git commit -m "refactor: decouple ResponseDrafter from knowledge base

Responder now accepts system_prompt and context_block parameters
instead of loading KB/playbook internally. Product orchestrators
are responsible for constructing prompts with context."
```

---

### Task 7: Periop Orchestrator

**Files:**
- Create: `backend/products/periop/orchestrator.py`

- [ ] **Step 1: Create backend/products/periop/orchestrator.py**

```python
"""Periop orchestrator — handles ticket classification and AI drafting for Periop product."""

from __future__ import annotations

import os
from typing import Any

from backend.products.periop.context import PeriopContextProvider
from backend.shared.responder import ResponseDrafter
from config import Config

_PROMPTS_DIR = os.path.join(os.path.dirname(__file__), "prompts")


def _load_prompt() -> str:
    """Load the Periop draft_response prompt template."""
    path = os.path.join(_PROMPTS_DIR, "draft_response.txt")
    with open(path, encoding="utf-8") as f:
        return f.read()


def _get_responder() -> ResponseDrafter:
    return ResponseDrafter(
        Config.AZURE_ENDPOINT,
        Config.AZURE_API_KEY,
        Config.AZURE_API_VERSION,
        Config.AZURE_MODEL_NAME,
    )


def _get_context_provider() -> PeriopContextProvider:
    kb_dir = os.path.join(Config.KNOWLEDGE_BASE_DIR, "periop")
    return PeriopContextProvider(
        kb_path=os.path.join(kb_dir, "user_access_kb.json"),
        playbook_path=os.path.join(kb_dir, "user_access_ai_playbook.json"),
    )


def handle_ticket(ticket: dict, client_info: dict[str, Any] | None, conn) -> dict:
    """Classify and draft a response for a Periop ticket.

    Args:
        ticket: Ticket dict with zendesk_id, subject, description, organization, comments, etc.
        client_info: Matched client config (access_managed_by, ehr) or None.
        conn: DB connection (for future use; not used directly here).

    Returns:
        Standard response dict with status, product, classification, drafted_response, suggested_steps.
    """
    access_managed_by = client_info["access_managed_by"] if client_info else "unknown"
    ehr = client_info["ehr"] if client_info else "unknown"

    # Build context from knowledge base
    context_provider = _get_context_provider()
    ticket_text = " ".join([
        ticket.get("subject") or "",
        ticket.get("description") or "",
        " ".join(
            c.get("body", "") for c in (ticket.get("comments") or [])[:3]
        ),
    ])
    context = context_provider.get_context(ticket_text, organization=ticket.get("organization"))

    # Build system prompt
    prompt_template = _load_prompt()
    system_prompt = prompt_template.format(
        organization=ticket.get("organization", "Unknown"),
        access_managed_by=access_managed_by,
        ehr=ehr,
    )
    if context["playbook"]:
        system_prompt += "\n\n" + context["playbook"]

    # Build context block for user message
    context_block = ""
    if context["relevant_tickets"]:
        context_block = context["relevant_tickets"]

    # Call LLM
    responder = _get_responder()
    result = responder.draft_response(ticket, system_prompt, context_block=context_block)

    return {
        "status": "ok",
        "product": "periop",
        "classification": {
            "tier": result.get("tier"),
            "issue_type": result.get("issue_type"),
            "summary": result.get("summary"),
        },
        "drafted_response": result.get("drafted_response", ""),
        "suggested_steps": result.get("suggested_steps", []),
    }
```

- [ ] **Step 2: Commit**

```bash
git add backend/products/periop/orchestrator.py
git commit -m "feat: add Periop orchestrator with context provider integration"
```

---

### Task 8: Refactor ticket_service.py to Use Product Registry

**Files:**
- Modify: `backend/shared/ticket_service.py`

- [ ] **Step 1: Replace backend/shared/ticket_service.py**

```python
"""Orchestration: Zendesk fetch, client matching, product routing, AI draft cache."""

from __future__ import annotations

import json
from typing import Any

from backend.db.database import (
    clear_ai_response_for_ticket,
    clear_ai_responses,
    get_ai_response,
    get_ticket_by_zendesk_id,
    save_ai_response,
    update_ticket_classification,
    upsert_ticket,
)
from backend.products.registry import resolve_product
from backend.shared.zendesk import ZendeskClient
from config import Config

_clients_cache: dict[str, Any] | None = None


def _load_clients() -> dict[str, Any]:
    global _clients_cache
    if _clients_cache is not None:
        return _clients_cache
    path = Config.CLIENTS_JSON_PATH
    with open(path, encoding="utf-8") as f:
        _clients_cache = json.load(f)
    return _clients_cache


def _get_zendesk_client() -> ZendeskClient:
    return ZendeskClient(Config.ZENDESK_URL, Config.ZENDESK_EMAIL, Config.ZENDESK_API_TOKEN)


def match_client(organization: str | None, clients: dict[str, Any]) -> dict[str, Any] | None:
    """Fuzzy match a Zendesk organization string to a client config entry."""
    if not organization:
        return None
    org_lower = organization.lower()
    for key, client in clients.items():
        if client["name"].lower() in org_lower or key in org_lower:
            return client
    return None


def ensure_ticket_from_zendesk(conn, zendesk_id_str: str):
    """Return local ticket row; fetch from Zendesk API and upsert if missing."""
    ticket = get_ticket_by_zendesk_id(conn, zendesk_id_str)
    if ticket:
        return ticket
    zd = _get_zendesk_client()
    full = zd.get_ticket_with_comments(zendesk_id_str)
    full["product"] = _detect_product_from_ticket(full)
    upsert_ticket(conn, full)
    return get_ticket_by_zendesk_id(conn, zendesk_id_str)


def _detect_product_from_ticket(ticket: dict) -> str | None:
    """Extract product key from ticket tags. Returns None if unknown."""
    result = resolve_product(ticket)
    if result:
        return result[0]
    return None


def ticket_with_ai_response(conn, ticket: dict) -> dict:
    """Enrich ticket with client info and AI response (from cache or generated)."""
    ticket_id = ticket["id"]
    product_key = ticket.get("product")
    clients = _load_clients()
    client_info = match_client(ticket.get("organization"), clients)
    ticket["access_managed_by"] = client_info["access_managed_by"] if client_info else "unknown"
    ticket["ehr"] = client_info["ehr"] if client_info else "unknown"

    # Check cache (scoped by product)
    ai_resp = get_ai_response(conn, ticket_id, product=product_key)
    if ai_resp:
        ticket["ai_response"] = {
            "status": "ok",
            "product": product_key,
            "drafted_response": ai_resp["drafted_response"],
            "suggested_steps": json.loads(ai_resp["suggested_steps"]) if ai_resp["suggested_steps"] else [],
            "generated_at": ai_resp["created_at"],
        }
        return ticket

    # Resolve product and delegate
    resolved = resolve_product(ticket)
    if not resolved:
        ticket["ai_response"] = {
            "status": "unknown_product",
            "product": None,
            "classification": None,
            "drafted_response": None,
            "suggested_steps": None,
        }
        return ticket

    product_key, product_module = resolved

    # Fetch full ticket from Zendesk for LLM context
    try:
        zd = _get_zendesk_client()
        full_ticket = zd.get_ticket_with_comments(ticket["zendesk_id"])
        ticket_for_llm = {**ticket, **full_ticket}
    except Exception:
        ticket_for_llm = ticket

    result = product_module.handle_ticket(ticket_for_llm, client_info, conn)

    # Coming soon — don't cache, just return
    if result.get("status") == "coming_soon":
        ticket["ai_response"] = result
        return ticket

    # Cache the AI response
    classification = result.get("classification") or {}
    if classification.get("tier") and not ticket.get("tier"):
        update_ticket_classification(
            conn,
            ticket["zendesk_id"],
            classification["tier"],
            classification.get("issue_type") or "Other",
            classification.get("summary") or "",
        )
        ticket["tier"] = classification.get("tier")
        ticket["issue_type"] = classification.get("issue_type")
        ticket["summary"] = classification.get("summary")

    save_ai_response(
        conn,
        ticket_id,
        result.get("drafted_response", ""),
        json.dumps(result.get("suggested_steps", [])),
        product=product_key,
    )
    ticket["ai_response"] = {
        "status": "ok",
        "product": product_key,
        "drafted_response": result.get("drafted_response", ""),
        "suggested_steps": result.get("suggested_steps", []),
        "generated_at": None,
    }
    return ticket


def refresh_ticket_ai(conn, zendesk_id: str) -> dict | None:
    """Clear cached AI for one ticket, re-fetch from Zendesk, regenerate."""
    ticket = get_ticket_by_zendesk_id(conn, str(zendesk_id))
    if not ticket:
        return None
    clear_ai_response_for_ticket(conn, ticket["id"])
    try:
        zd = _get_zendesk_client()
        full = zd.get_ticket_with_comments(str(zendesk_id))
        full["product"] = _detect_product_from_ticket(full)
        upsert_ticket(conn, full)
        ticket = get_ticket_by_zendesk_id(conn, str(zendesk_id))
    except Exception:
        pass
    return ticket_with_ai_response(conn, ticket)


def clear_all_ai_cache(conn) -> int:
    return clear_ai_responses(conn)
```

- [ ] **Step 2: Run all tests**

Run: `pytest -v`
Expected: All tests PASS

- [ ] **Step 3: Commit**

```bash
git add backend/shared/ticket_service.py
git commit -m "refactor: ticket_service uses product registry for routing

Delegates AI generation to product-specific orchestrators via
resolve_product(). Caching is now product-scoped. Unknown products
return a structured error response."
```

---

### Task 9: Wire Tags from Zendesk API

**Files:**
- Modify: `backend/shared/zendesk.py`

The Zendesk API already returns tags on tickets, but `_normalize_ticket` doesn't include them. We need tags for product routing.

- [ ] **Step 1: Update _normalize_ticket to include tags**

In `backend/shared/zendesk.py`, update the `_normalize_ticket` method to include tags in the returned dict. Find the `return` statement in `_normalize_ticket` and add the `tags` field:

In `backend/shared/zendesk.py` at line 138, replace the return dict:

```python
        return {
            "zendesk_id": str(ticket["id"]),
            "subject": ticket.get("subject", ""),
            "description": ticket.get("description", ""),
            "organization": org_name,
            "status": ticket.get("status", ""),
            "tags": ticket.get("tags", []),
            "zendesk_url": f"{self._agent_base}/agent/tickets/{ticket['id']}",
            "created_at": ticket.get("created_at", ""),
            "updated_at": ticket.get("updated_at", ""),
        }
```

- [ ] **Step 2: Commit**

```bash
git add backend/shared/zendesk.py
git commit -m "feat: include tags in normalized Zendesk ticket for product routing"
```

---

### Task 10: Clean Up Old Prompts Directory

**Files:**
- Remove: `prompts/tickets/` (directory, now empty after moving draft_response.txt)
- Keep: `prompts/__init__.py` (still used as shared loader if needed)

- [ ] **Step 1: Remove empty tickets directory**

```bash
rmdir prompts/tickets 2>/dev/null || rm -rf prompts/tickets
```

- [ ] **Step 2: Run full test suite**

Run: `pytest -v`
Expected: All tests PASS

- [ ] **Step 3: Commit**

```bash
git rm -r prompts/tickets/ 2>/dev/null; git add -A prompts/
git commit -m "chore: remove empty prompts/tickets directory after move to product module"
```

---

### Task 11: Integration Smoke Test

**Files:** None (manual verification)

- [ ] **Step 1: Delete old DB and restart**

```bash
rm -f data/tickets.db
python app.py
```

Expected: Server starts on port 5001 without errors.

- [ ] **Step 2: Verify all tests pass**

Run: `pytest -v`
Expected: All tests pass (test_database, test_responder, test_registry).

- [ ] **Step 3: Final commit with any remaining cleanup**

If any files were missed (e.g., `__pycache__` cleanup, stale imports), fix and commit:

```bash
git add -A
git status
# Only commit if there are meaningful changes
git commit -m "chore: final cleanup after multi-product refactoring"
```
