# Investigation Docs & Reference Tickets Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the LLM access to Zendesk investigation documentation (how-to guides) and surface reference tickets with clickable links in the sidebar UI.

**Architecture:** Add a `zendesk_docs/` folder under `data/knowledge/periop/` for investigation documents (markdown files). The context provider loads and includes these as LLM context alongside the existing playbook and KB. The LLM prompt is updated to reference these docs when suggesting investigation steps, and to return `reference_tickets` (zendesk_id + url pairs from matched KB entries). The response pipeline plumbs `reference_tickets` through to the UI, which renders them as clickable links.

**Tech Stack:** Python/Flask backend, vanilla JS Zendesk sidebar app, SQLite, Azure OpenAI

---

## File Structure

| Action | File | Responsibility |
|--------|------|---------------|
| Create | `data/knowledge/periop/zendesk_docs/` | Folder for investigation documentation (markdown files) |
| Create | `data/knowledge/periop/zendesk_docs/README.md` | Instructions for adding docs to this folder |
| Modify | `backend/products/periop/context.py` | Load zendesk_docs folder, return as new context key |
| Modify | `backend/products/periop/orchestrator.py` | Pass investigation_docs to system prompt |
| Modify | `backend/products/periop/prompts/draft_response.txt` | Add investigation docs section + reference_tickets output |
| Modify | `backend/shared/responder.py` | Extract reference_tickets from LLM JSON response |
| Modify | `backend/shared/ticket_service.py` | Plumb reference_tickets through cache layer |
| Modify | `backend/db/database.py` | Add reference_tickets column to ai_responses |
| Modify | `backend/db/schema.sql` | Add reference_tickets column |
| Modify | `zendesk_app/assets/iframe.html` | Render reference tickets as clickable links |
| Create | `tests/test_context_zendesk_docs.py` | Tests for doc loading + reference ticket formatting |
| Modify | `tests/test_responder.py` | Test reference_tickets extraction |

---

### Task 1: Add zendesk_docs loader to context provider

**Files:**
- Create: `data/knowledge/periop/zendesk_docs/README.md`
- Modify: `backend/products/periop/context.py`
- Create: `tests/test_context_zendesk_docs.py`

- [ ] **Step 1: Create the zendesk_docs folder with a README**

```markdown
# Zendesk Investigation Docs

Place investigation documentation files here (`.md` or `.txt`).
These documents teach the AI assistant HOW to investigate specific issue types.

## Naming convention

Use descriptive filenames, e.g.:
- `password_reset_investigation.md`
- `new_user_provisioning.md`
- `timefinder_troubleshooting.md`

## Format

Each file should contain:
- When this doc applies (what kind of ticket)
- Step-by-step investigation procedure
- What to check and where
- Common pitfalls

The AI will use these docs to suggest investigation steps to support agents.
```

- [ ] **Step 2: Write the failing test for zendesk_docs loading**

Create `tests/test_context_zendesk_docs.py`:

```python
"""Tests for investigation docs loading in PeriopContextProvider."""

import json
import os
import tempfile

import pytest

from backend.products.periop.context import PeriopContextProvider


@pytest.fixture()
def tmp_knowledge_dir():
    """Create a temporary knowledge directory with KB, playbook, and zendesk_docs."""
    with tempfile.TemporaryDirectory() as d:
        # Minimal KB
        kb = {
            "meta": {"ticket_count_ok": 1},
            "entries": [
                {
                    "zendesk_id": "111",
                    "zendesk_url": "https://analyticsmd.zendesk.com/agent/tickets/111",
                    "organization": "TestOrg",
                    "subject": "Login issue",
                    "description_excerpt": "Cannot log in",
                    "agent_public_replies": ["Reset password sent."],
                    "internal_agent_notes": [],
                    "customer_public_messages": ["I cannot log in"],
                }
            ],
        }
        kb_path = os.path.join(d, "user_access_kb.json")
        with open(kb_path, "w") as f:
            json.dump(kb, f)

        # Minimal playbook
        playbook = {"meta": {"title": "Test playbook"}, "issue_types": []}
        pb_path = os.path.join(d, "user_access_ai_playbook.json")
        with open(pb_path, "w") as f:
            json.dump(playbook, f)

        # Zendesk docs folder with sample docs
        docs_dir = os.path.join(d, "zendesk_docs")
        os.makedirs(docs_dir)
        with open(os.path.join(docs_dir, "password_reset.md"), "w") as f:
            f.write("# Password Reset Investigation\n\nStep 1: Check Okta status.\nStep 2: Verify email domain.\n")
        with open(os.path.join(docs_dir, "new_user.md"), "w") as f:
            f.write("# New User Provisioning\n\nStep 1: Confirm org.\nStep 2: Create account.\n")
        # Non-doc file should be ignored
        with open(os.path.join(docs_dir, "notes.json"), "w") as f:
            f.write("{}")

        yield d


def test_get_context_includes_investigation_docs(tmp_knowledge_dir):
    provider = PeriopContextProvider(
        kb_path=os.path.join(tmp_knowledge_dir, "user_access_kb.json"),
        playbook_path=os.path.join(tmp_knowledge_dir, "user_access_ai_playbook.json"),
        docs_path=os.path.join(tmp_knowledge_dir, "zendesk_docs"),
    )
    ctx = provider.get_context("login issue password reset", organization="TestOrg")
    assert "investigation_docs" in ctx
    assert "Password Reset Investigation" in ctx["investigation_docs"]
    assert "New User Provisioning" in ctx["investigation_docs"]


def test_get_context_no_docs_folder():
    """When docs_path doesn't exist, investigation_docs should be empty string."""
    with tempfile.TemporaryDirectory() as d:
        kb = {"meta": {}, "entries": []}
        kb_path = os.path.join(d, "kb.json")
        with open(kb_path, "w") as f:
            json.dump(kb, f)
        pb = {"meta": {"title": "t"}, "issue_types": []}
        pb_path = os.path.join(d, "pb.json")
        with open(pb_path, "w") as f:
            json.dump(pb, f)

        provider = PeriopContextProvider(
            kb_path=kb_path,
            playbook_path=pb_path,
            docs_path=os.path.join(d, "nonexistent"),
        )
        ctx = provider.get_context("test", organization=None)
        assert ctx["investigation_docs"] == ""


def test_get_context_empty_docs_folder():
    """When docs folder exists but is empty, investigation_docs should be empty string."""
    with tempfile.TemporaryDirectory() as d:
        kb = {"meta": {}, "entries": []}
        kb_path = os.path.join(d, "kb.json")
        with open(kb_path, "w") as f:
            json.dump(kb, f)
        pb = {"meta": {"title": "t"}, "issue_types": []}
        pb_path = os.path.join(d, "pb.json")
        with open(pb_path, "w") as f:
            json.dump(pb, f)
        docs_dir = os.path.join(d, "zendesk_docs")
        os.makedirs(docs_dir)

        provider = PeriopContextProvider(
            kb_path=kb_path,
            playbook_path=pb_path,
            docs_path=docs_dir,
        )
        ctx = provider.get_context("test", organization=None)
        assert ctx["investigation_docs"] == ""
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist && python -m pytest tests/test_context_zendesk_docs.py -v`
Expected: FAIL — `PeriopContextProvider.__init__() got an unexpected keyword argument 'docs_path'`

- [ ] **Step 4: Implement investigation docs loading in context.py**

Add the `_load_investigation_docs` helper and update `PeriopContextProvider`:

In `backend/products/periop/context.py`, add after the `_playbook_prompt_section` function (around line 149):

```python
def _load_investigation_docs(docs_path: str | None, max_chars: int = 8000) -> str:
    """Load all .md and .txt files from the investigation docs folder.

    Returns a single string with all docs concatenated, separated by headers,
    or empty string if folder is missing/empty.
    """
    if not docs_path:
        return ""
    p = Path(docs_path)
    if not p.is_dir():
        return ""

    parts: list[str] = []
    total = 0
    for fp in sorted(p.iterdir()):
        if fp.suffix.lower() not in (".md", ".txt"):
            continue
        try:
            content = fp.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not content:
            continue
        block = f"--- {fp.stem} ---\n{content}\n"
        if total + len(block) > max_chars:
            break
        parts.append(block)
        total += len(block)

    if not parts:
        return ""
    return "## Investigation Documentation\n\n" + "\n".join(parts)
```

Update `PeriopContextProvider.__init__` and `get_context`:

```python
class PeriopContextProvider(BaseContextProvider):
    """Keyword-search context provider for the Periop product."""

    def __init__(self, kb_path: str, playbook_path: str, docs_path: str | None = None) -> None:
        self.kb_path = kb_path
        self.playbook_path = playbook_path
        self.docs_path = docs_path

    def get_context(self, ticket_text: str, organization: str | None = None) -> dict:
        """Return relevant KB context, playbook, and investigation docs for LLM prompts."""
        return {
            "relevant_tickets": _relevant_kb_context(ticket_text, organization, self.kb_path),
            "playbook": _playbook_prompt_section(self.playbook_path),
            "investigation_docs": _load_investigation_docs(self.docs_path),
        }
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist && python -m pytest tests/test_context_zendesk_docs.py -v`
Expected: All 3 tests PASS

- [ ] **Step 6: Commit**

```bash
git add data/knowledge/periop/zendesk_docs/README.md backend/products/periop/context.py tests/test_context_zendesk_docs.py
git commit -m "feat: add investigation docs loader to periop context provider"
```

---

### Task 2: Add reference_tickets to KB context output

The LLM needs to know which KB entries were matched so it can suggest them as reference tickets. We'll modify `_relevant_kb_context` to also return structured data (zendesk_id + url) alongside the formatted string.

**Files:**
- Modify: `backend/products/periop/context.py`
- Modify: `tests/test_context_zendesk_docs.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_context_zendesk_docs.py`:

```python
def test_get_context_returns_kb_references(tmp_knowledge_dir):
    """get_context should return kb_references with zendesk_id and url for matched entries."""
    provider = PeriopContextProvider(
        kb_path=os.path.join(tmp_knowledge_dir, "user_access_kb.json"),
        playbook_path=os.path.join(tmp_knowledge_dir, "user_access_ai_playbook.json"),
        docs_path=os.path.join(tmp_knowledge_dir, "zendesk_docs"),
    )
    ctx = provider.get_context("login issue cannot log in", organization="TestOrg")
    assert "kb_references" in ctx
    assert isinstance(ctx["kb_references"], list)
    assert len(ctx["kb_references"]) > 0
    ref = ctx["kb_references"][0]
    assert ref["zendesk_id"] == "111"
    assert "zendesk_url" in ref
    assert "subject" in ref
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist && python -m pytest tests/test_context_zendesk_docs.py::test_get_context_returns_kb_references -v`
Expected: FAIL — `KeyError: 'kb_references'`

- [ ] **Step 3: Implement — refactor _relevant_kb_context to also return structured refs**

In `backend/products/periop/context.py`, change `_relevant_kb_context` to return a tuple, and update `get_context` to unpack it.

Replace the `_relevant_kb_context` function signature and return:

```python
def _relevant_kb_context(
    ticket_text: str,
    organization: str | None,
    kb_path: str | None,
    limit: int = 5,
    max_chars: int = 6000,
) -> tuple[str, list[dict]]:
    """Return (formatted_string, list_of_references) for matched KB entries."""
    data = _load_kb_json(kb_path)
    if not data:
        return "", []

    org = (organization or "").lower()
    q_tokens = _tokenize(ticket_text)

    scored: list[tuple[int, dict]] = []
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

    # Build structured references
    kb_references = [
        {
            "zendesk_id": e.get("zendesk_id", ""),
            "zendesk_url": e.get("zendesk_url", ""),
            "subject": e.get("subject", ""),
            "organization": e.get("organization", ""),
        }
        for e in picked
    ]

    # Build formatted string (unchanged logic)
    lines: list[str] = []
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

    formatted = ""
    if lines:
        formatted = (
            "Past user-access tickets (reference for tone, steps, and solutions — adapt to the current case):\n"
            + "\n---\n".join(lines)
        )

    return formatted, kb_references
```

Update `get_context`:

```python
def get_context(self, ticket_text: str, organization: str | None = None) -> dict:
    """Return relevant KB context, playbook, investigation docs, and KB references."""
    relevant_text, kb_references = _relevant_kb_context(ticket_text, organization, self.kb_path)
    return {
        "relevant_tickets": relevant_text,
        "playbook": _playbook_prompt_section(self.playbook_path),
        "investigation_docs": _load_investigation_docs(self.docs_path),
        "kb_references": kb_references,
    }
```

- [ ] **Step 4: Run all context tests to verify they pass**

Run: `cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist && python -m pytest tests/test_context_zendesk_docs.py -v`
Expected: All 4 tests PASS

- [ ] **Step 5: Commit**

```bash
git add backend/products/periop/context.py tests/test_context_zendesk_docs.py
git commit -m "feat: return structured kb_references from context provider"
```

---

### Task 3: Update orchestrator to pass investigation docs and collect reference tickets

**Files:**
- Modify: `backend/products/periop/orchestrator.py`

- [ ] **Step 1: Update _get_context_provider to include docs_path**

In `backend/products/periop/orchestrator.py`, modify `_get_context_provider`:

```python
def _get_context_provider() -> PeriopContextProvider:
    kb_dir = os.path.join(Config.KNOWLEDGE_BASE_DIR, "periop")
    return PeriopContextProvider(
        kb_path=os.path.join(kb_dir, "user_access_kb.json"),
        playbook_path=os.path.join(kb_dir, "user_access_ai_playbook.json"),
        docs_path=os.path.join(kb_dir, "zendesk_docs"),
    )
```

- [ ] **Step 2: Update handle_ticket to append investigation docs to system prompt and return reference_tickets**

In `handle_ticket`, after the line `system_prompt += "\n\n" + context["playbook"]` (line 85), add investigation docs. Also pass `kb_references` through the return dict:

```python
def handle_ticket(ticket: dict, client_info: dict[str, Any] | None, conn) -> dict:
    """Classify and draft a response for a Periop ticket."""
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
    tag_hint = _extract_tag_hint(ticket)
    system_prompt = prompt_template.format(
        organization=ticket.get("organization", "Unknown"),
        access_managed_by=access_managed_by,
        ehr=ehr,
        tag_hint=tag_hint,
    )
    if context["playbook"]:
        system_prompt += "\n\n" + context["playbook"]
    if context["investigation_docs"]:
        system_prompt += "\n\n" + context["investigation_docs"]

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
            "category": result.get("category"),
            "tier": result.get("tier"),
            "issue_type": result.get("issue_type"),
            "summary": result.get("summary"),
        },
        "required_info": result.get("required_info", {}),
        "drafted_response": result.get("drafted_response", ""),
        "suggested_steps": result.get("suggested_steps", []),
        "reference_tickets": context.get("kb_references", []),
    }
```

Note: `reference_tickets` comes from the KB search results (the most relevant past tickets), not from the LLM. This is more reliable — the LLM doesn't need to guess ticket IDs.

- [ ] **Step 3: Run existing tests to ensure nothing broke**

Run: `cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist && python -m pytest tests/ -v`
Expected: All existing tests PASS

- [ ] **Step 4: Commit**

```bash
git add backend/products/periop/orchestrator.py
git commit -m "feat: pass investigation docs to LLM and return reference tickets"
```

---

### Task 4: Update prompt template to use investigation docs

**Files:**
- Modify: `backend/products/periop/prompts/draft_response.txt`

- [ ] **Step 1: Add investigation docs instructions to the prompt**

Add the following block at the end of `draft_response.txt`, before the final "Return ONLY valid JSON" line:

```
When an "Investigation Documentation" section is included below, use it to guide your suggested investigation steps. These are internal procedures for how the support team should investigate specific issue types. Incorporate relevant investigation steps into your "suggested_steps" output.
```

This is all that's needed — the actual docs content gets appended dynamically by the orchestrator. The prompt just needs to tell the LLM what to do with it.

- [ ] **Step 2: Commit**

```bash
git add backend/products/periop/prompts/draft_response.txt
git commit -m "feat: update prompt to reference investigation documentation"
```

---

### Task 5: Plumb reference_tickets through the cache and API layer

**Files:**
- Modify: `backend/db/schema.sql`
- Modify: `backend/db/database.py`
- Modify: `backend/shared/ticket_service.py`

- [ ] **Step 1: Add reference_tickets column to schema.sql**

In `backend/db/schema.sql`, add to the `ai_responses` table definition:

```sql
reference_tickets TEXT,  -- JSON array of {zendesk_id, zendesk_url, subject, organization}
```

Add it after the `required_info` column.

- [ ] **Step 2: Add migration in database.py**

In `backend/db/database.py`, find the `migrate_db` function and add a migration to add the column if it doesn't exist. Look at the existing migration pattern and follow it:

```python
# In migrate_db(), add:
_add_column_if_missing(conn, "ai_responses", "reference_tickets", "TEXT")
```

- [ ] **Step 3: Update save_ai_response to accept reference_tickets**

In `backend/db/database.py`, update `save_ai_response`:

```python
def save_ai_response(conn, ticket_id, drafted_response, suggested_steps, product=None, required_info=None, reference_tickets=None):
    conn.execute(
        """INSERT INTO ai_responses (ticket_id, product, drafted_response, suggested_steps, required_info, reference_tickets)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (ticket_id, product, drafted_response, suggested_steps, required_info, reference_tickets),
    )
    conn.commit()
```

- [ ] **Step 4: Update get_ai_response to return reference_tickets**

Ensure the SELECT in `get_ai_response` includes `reference_tickets`. Since it likely uses `SELECT *` or a column list, add `reference_tickets` to the returned dict.

- [ ] **Step 5: Update ticket_service.py to pass reference_tickets through**

In `backend/shared/ticket_service.py`, in the `ticket_with_ai_response` function:

When reading from cache (around line 84), add:
```python
ref_tickets_raw = ai_resp.get("reference_tickets")
# ...inside the ai_response dict:
"reference_tickets": json.loads(ref_tickets_raw) if ref_tickets_raw else [],
```

When saving new response (around line 163), add:
```python
reference_tickets = result.get("reference_tickets", [])
save_ai_response(
    conn,
    ticket_id,
    result.get("drafted_response", ""),
    json.dumps(result.get("suggested_steps", [])),
    product=product_key,
    required_info=json.dumps(required_info) if required_info else None,
    reference_tickets=json.dumps(reference_tickets) if reference_tickets else None,
)
# ...inside the ai_response dict:
"reference_tickets": reference_tickets,
```

- [ ] **Step 6: Run all tests**

Run: `cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist && python -m pytest tests/ -v`
Expected: All tests PASS

- [ ] **Step 7: Commit**

```bash
git add backend/db/schema.sql backend/db/database.py backend/shared/ticket_service.py
git commit -m "feat: plumb reference_tickets through DB cache and API response"
```

---

### Task 6: Render reference tickets in the Zendesk sidebar UI

**Files:**
- Modify: `zendesk_app/assets/iframe.html`

- [ ] **Step 1: Add CSS for reference ticket links**

Add to the `<style>` block in `iframe.html`:

```css
/* Reference tickets */
.ref-tickets-list {
  list-style: none;
  padding: 0;
  margin: 4px 0 0 0;
  font-size: 12px;
}
.ref-tickets-list li {
  padding: 3px 0;
  border-bottom: 1px solid #f0f1f2;
}
.ref-tickets-list li:last-child { border-bottom: none; }
.ref-tickets-list a {
  color: #1f73b7;
  text-decoration: none;
  font-weight: 500;
}
.ref-tickets-list a:hover { text-decoration: underline; }
.ref-ticket-org {
  color: #87929d;
  font-size: 11px;
  margin-left: 4px;
}
```

- [ ] **Step 2: Add reference tickets section to renderTicket function**

In the `renderTicket` function in `iframe.html`, add a new section after the "Suggested Steps" section (before the `// Enable refresh button` comment):

```javascript
// Reference Tickets
var refTickets = ai.reference_tickets || [];
if (refTickets.length > 0) {
  var refSec = document.createElement("div");
  refSec.className = "section";
  var refLabel = document.createElement("div");
  refLabel.className = "section-label";
  refLabel.textContent = "Reference Tickets";
  refSec.appendChild(refLabel);
  var refUl = document.createElement("ul");
  refUl.className = "ref-tickets-list";
  refTickets.forEach(function (ref) {
    var li = document.createElement("li");
    var a = document.createElement("a");
    a.href = ref.zendesk_url || "#";
    a.target = "_blank";
    a.rel = "noopener";
    a.textContent = "#" + ref.zendesk_id + " — " + (ref.subject || "");
    li.appendChild(a);
    if (ref.organization) {
      var orgSpan = document.createElement("span");
      orgSpan.className = "ref-ticket-org";
      orgSpan.textContent = "(" + ref.organization + ")";
      li.appendChild(orgSpan);
    }
    refUl.appendChild(li);
  });
  refSec.appendChild(refUl);
  root.appendChild(refSec);
}
```

- [ ] **Step 3: Manual test in Zendesk**

Open a ticket in Zendesk with the sidebar app installed. Verify:
1. The "Reference Tickets" section appears below "Suggested Steps"
2. Each reference ticket shows as a clickable link with ticket number and subject
3. Clicking opens the ticket in a new tab
4. Organization name appears in grey next to each link
5. Section doesn't appear when no reference tickets are returned

- [ ] **Step 4: Commit**

```bash
git add zendesk_app/assets/iframe.html
git commit -m "feat: render reference tickets as clickable links in sidebar UI"
```

---

### Task 7: End-to-end verification

- [ ] **Step 1: Add a sample investigation doc**

Create `data/knowledge/periop/zendesk_docs/password_reset_investigation.md` with a real investigation guide (user will provide actual content — use a placeholder for now):

```markdown
# Password Reset Investigation

## When to use
Ticket involves login issues, password resets, or locked accounts.

## Steps
1. Search for the user in Okta by email address
2. Check if the account is active or suspended
3. Check last login timestamp — if never logged in, this may be an activation issue
4. If account is locked, unlock first, then trigger reset
5. If self-service reset is blocked, use admin reset flow
6. Verify the user's org-specific URL (e.g. {org}.qventus.com)

## Common pitfalls
- User may be on wrong tenant URL
- Activation emails expire after ~24 hours
- Reset links may land in spam/junk folder
```

- [ ] **Step 2: Run full test suite**

Run: `cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist && python -m pytest tests/ -v`
Expected: All tests PASS

- [ ] **Step 3: Start the server and test with a real ticket**

Run: `cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist && python app.py`

Call the API with a test ticket ID:
```bash
curl http://localhost:5001/api/tickets/by-zendesk/44324 | python -m json.tool
```

Verify the response includes:
- `ai_response.reference_tickets` — array of `{zendesk_id, zendesk_url, subject, organization}`
- `ai_response.suggested_steps` — should now reflect investigation doc guidance

- [ ] **Step 4: Commit sample doc**

```bash
git add data/knowledge/periop/zendesk_docs/password_reset_investigation.md
git commit -m "feat: add sample password reset investigation doc"
```
