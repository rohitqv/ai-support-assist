# Past Ticket PageIndex Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert 279 past tickets into individual LLM-cleaned markdown files organized by category, with two-stage PageIndex retrieval replacing keyword matching.

**Architecture:** Build script reads `user_access_kb.json`, calls nano LLM to classify/summarize each ticket, writes markdown files into category subfolders with `doc_index.json` at root and per-subfolder levels. Context provider gains a new `_retrieve_past_ticket_examples()` function implementing two-stage retrieval (category selection then ticket selection). Orchestrator and prompt template updated to wire it through.

**Tech Stack:** Python 3.12, Azure OpenAI (nano model), pytest

**Spec:** `docs/superpowers/specs/2026-04-17-past-ticket-pageindex-design.md`

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Create | `scripts/build_past_ticket_index.py` | Build script: classify, summarize, write ticket .md files and doc_index.json |
| Modify | `backend/products/periop/context.py:512-557` | Add `past_tickets_path`, `_retrieve_past_ticket_examples()`, update `get_context()` |
| Modify | `backend/products/periop/orchestrator.py:44-52` | Pass `past_tickets_path` to context provider, wire `past_ticket_examples` into prompt |
| Modify | `backend/products/periop/prompts/draft_response.txt:62` | Add guidance for using past ticket examples |
| Create | `tests/test_past_ticket_retrieval.py` | Tests for two-stage retrieval and context provider integration |
| Create | `tests/test_build_past_ticket_index.py` | Tests for build script functions |

---

### Task 1: Build script — ticket processing functions

**Files:**
- Create: `scripts/build_past_ticket_index.py`
- Create: `tests/test_build_past_ticket_index.py`

- [ ] **Step 1: Write tests for `_build_ticket_prompt` and `_parse_llm_ticket_result`**

```python
# tests/test_build_past_ticket_index.py
"""Tests for the past ticket index build script."""

import json
import pytest


def test_build_ticket_prompt_includes_all_fields():
    from scripts.build_past_ticket_index import _build_ticket_prompt

    entry = {
        "zendesk_id": "44324",
        "zendesk_url": "https://analyticsmd.zendesk.com/agent/tickets/44324",
        "organization": "Allina::All Hospitals",
        "subject": "[Support] Login Issues",
        "description_excerpt": "Having difficulty logging in.",
        "agent_public_replies": ["I have triggered a password reset."],
        "internal_agent_notes": ["Checked Okta logs."],
        "customer_public_messages": ["I can't log in."],
    }
    prompt = _build_ticket_prompt(entry)
    assert "44324" in prompt
    assert "Allina" in prompt
    assert "Login Issues" in prompt
    assert "Having difficulty logging in" in prompt
    assert "triggered a password reset" in prompt
    assert "Checked Okta logs" in prompt
    assert "I can't log in" in prompt


def test_build_ticket_prompt_handles_empty_fields():
    from scripts.build_past_ticket_index import _build_ticket_prompt

    entry = {
        "zendesk_id": "99999",
        "zendesk_url": "",
        "organization": "",
        "subject": "Test",
        "description_excerpt": "",
        "agent_public_replies": [],
        "internal_agent_notes": [],
        "customer_public_messages": [],
    }
    prompt = _build_ticket_prompt(entry)
    assert "99999" in prompt
    assert "Test" in prompt


def test_parse_llm_ticket_result_valid_json():
    from scripts.build_past_ticket_index import _parse_llm_ticket_result

    raw = json.dumps({
        "category": "password_reset",
        "title": "Login Issues",
        "summary": "User locked out.",
        "symptoms": ["can't log in"],
        "problem": "Locked out after password change.",
        "resolution_steps": ["Reset password via Okta"],
        "key_details": ["Client URL: https://example.com"],
        "sample_agent_response": "I have reset your password.",
    })
    result = _parse_llm_ticket_result(raw)
    assert result["category"] == "password_reset"
    assert result["title"] == "Login Issues"
    assert len(result["symptoms"]) == 1


def test_parse_llm_ticket_result_invalid_category_defaults_to_other():
    from scripts.build_past_ticket_index import _parse_llm_ticket_result, CATEGORIES

    raw = json.dumps({
        "category": "made_up_category",
        "title": "T",
        "summary": "S",
        "symptoms": [],
        "problem": "P",
        "resolution_steps": [],
        "key_details": [],
        "sample_agent_response": "",
    })
    result = _parse_llm_ticket_result(raw)
    assert result["category"] == "other"


def test_parse_llm_ticket_result_rejects_invalid_json():
    from scripts.build_past_ticket_index import _parse_llm_ticket_result

    result = _parse_llm_ticket_result("not json at all {{{")
    assert result is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_build_past_ticket_index.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'scripts.build_past_ticket_index'`

- [ ] **Step 3: Implement `_build_ticket_prompt`, `_parse_llm_ticket_result`, and `CATEGORIES`**

```python
# scripts/build_past_ticket_index.py
#!/usr/bin/env python3
"""Build past_tickets/ folder from user_access_kb.json — LLM-classified and summarized.

Reads the raw ticket JSON, calls nano LLM to classify each ticket into a category
and produce a clean markdown summary, then writes individual ticket .md files
and doc_index.json files for two-stage PageIndex retrieval.

Usage:
  python scripts/build_past_ticket_index.py
  python scripts/build_past_ticket_index.py --source path/to/kb.json
  python scripts/build_past_ticket_index.py --dry-run
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CATEGORIES = {
    "password_reset": "Password Reset / Login — can't log in, password expired, locked out, temporary password needed",
    "user_provisioning": "User Provisioning — new user setup, account creation, mirroring another user's access",
    "access_update": "Access / Permission Update — add/remove surgeons, locations, providers, or features for existing users",
    "account_deactivation": "Account Deactivation — remove access for departed staff, disable accounts",
    "other": "Other — edge cases that don't cleanly fit the above categories",
}

_CLASSIFY_SYSTEM_PROMPT = """\
You are processing a past Zendesk support ticket for indexing.

Given the ticket below, produce JSON with exactly these keys:
- "category": one of: {categories}
- "title": short descriptive title (under 60 chars, no ticket number)
- "summary": 1-2 sentences on what happened and how it was resolved
- "symptoms": list of 3-5 short phrases a customer might use when they have this problem (natural language, not jargon)
- "problem": 1-2 sentences describing the core issue (strip email signatures, disclaimers, HTML artifacts)
- "resolution_steps": ordered list of strings, each a concrete step the agent took to resolve
- "key_details": list of strings with important specifics (URLs, tools, portals used)
- "sample_agent_response": one representative agent reply, cleaned of HTML artifacts — keep the full text

Rules:
- Strip all email signatures, confidentiality notices, forwarded chains, and HTML entities (&nbsp; etc.)
- Focus on actionable content: what the problem was, how it was solved
- If the ticket has no clear resolution, set resolution_steps to ["Ticket resolved without documented steps"]
- Return ONLY valid JSON, no markdown fencing."""


def _build_ticket_prompt(entry: dict) -> str:
    """Build the user message for the nano classification/summary call."""
    parts = [
        f"Ticket #{entry.get('zendesk_id', 'unknown')}",
        f"Organization: {entry.get('organization', '')}",
        f"Subject: {entry.get('subject', '')}",
        f"\nDescription:\n{entry.get('description_excerpt', '')}",
    ]
    replies = entry.get("agent_public_replies") or []
    if replies:
        parts.append("\nAgent replies:")
        for i, r in enumerate(replies, 1):
            parts.append(f"  Reply {i}: {r}")
    notes = entry.get("internal_agent_notes") or []
    if notes:
        parts.append("\nInternal notes:")
        for i, n in enumerate(notes, 1):
            parts.append(f"  Note {i}: {n}")
    msgs = entry.get("customer_public_messages") or []
    if msgs:
        parts.append("\nCustomer messages:")
        for i, m in enumerate(msgs, 1):
            parts.append(f"  Message {i}: {m}")
    return "\n".join(parts)


def _parse_llm_ticket_result(raw: str) -> dict | None:
    """Parse and validate the LLM JSON response for a ticket.

    Returns the parsed dict with category validated against CATEGORIES,
    or None if JSON is invalid.
    """
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    # Validate category
    if data.get("category") not in CATEGORIES:
        data["category"] = "other"
    return data
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_build_past_ticket_index.py -v`
Expected: All 5 tests PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/build_past_ticket_index.py tests/test_build_past_ticket_index.py
git commit -m "feat: add ticket prompt builder and LLM result parser for past ticket index"
```

---

### Task 2: Build script — markdown generation and index writing

**Files:**
- Modify: `scripts/build_past_ticket_index.py`
- Modify: `tests/test_build_past_ticket_index.py`

- [ ] **Step 1: Write tests for `_render_ticket_markdown` and `_build_category_index`**

```python
# Append to tests/test_build_past_ticket_index.py

def test_render_ticket_markdown_has_frontmatter_and_sections():
    from scripts.build_past_ticket_index import _render_ticket_markdown

    entry = {
        "zendesk_id": "44324",
        "zendesk_url": "https://analyticsmd.zendesk.com/agent/tickets/44324",
        "organization": "Allina::All Hospitals",
    }
    llm_result = {
        "category": "password_reset",
        "title": "Login Issues — Password Reset",
        "problem": "User unable to log in after setup.",
        "resolution_steps": ["Triggered Okta reset", "Generated temp password"],
        "key_details": ["Client URL: https://allinahealth.qventus.com/"],
        "sample_agent_response": "I have triggered a password reset for your account.",
    }
    md = _render_ticket_markdown(entry, llm_result)
    assert 'zendesk_id: "44324"' in md
    assert 'category: "password_reset"' in md
    assert "# Login Issues" in md
    assert "**Problem:**" in md
    assert "**Resolution path:**" in md
    assert "Triggered Okta reset" in md
    assert "**Key details:**" in md
    assert "**Sample agent response:**" in md
    assert "I have triggered a password reset" in md


def test_render_ticket_markdown_handles_empty_sections():
    from scripts.build_past_ticket_index import _render_ticket_markdown

    entry = {"zendesk_id": "99", "zendesk_url": "", "organization": ""}
    llm_result = {
        "category": "other",
        "title": "Misc Ticket",
        "problem": "Unknown issue.",
        "resolution_steps": [],
        "key_details": [],
        "sample_agent_response": "",
    }
    md = _render_ticket_markdown(entry, llm_result)
    assert 'zendesk_id: "99"' in md
    assert "# Misc Ticket" in md


def test_build_category_index_schema():
    from scripts.build_past_ticket_index import _build_category_index

    tickets = [
        {
            "zendesk_id": "111",
            "llm": {
                "title": "Login Issue",
                "summary": "User locked out.",
                "symptoms": ["can't log in", "locked out"],
                "category": "password_reset",
            },
        },
        {
            "zendesk_id": "222",
            "llm": {
                "title": "Another Login",
                "summary": "Password expired.",
                "symptoms": ["password expired"],
                "category": "password_reset",
            },
        },
    ]
    index = _build_category_index("password_reset", tickets)
    assert index["category_id"] == "password_reset"
    assert len(index["tickets"]) == 2
    assert index["tickets"][0]["id"] == "ticket_111"
    assert index["tickets"][0]["file"] == "ticket_111.md"
    assert "title" in index["tickets"][0]
    assert "summary" in index["tickets"][0]
    assert "symptoms" in index["tickets"][0]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_build_past_ticket_index.py::test_render_ticket_markdown_has_frontmatter_and_sections tests/test_build_past_ticket_index.py::test_build_category_index_schema -v`
Expected: FAIL — `ImportError` for missing functions

- [ ] **Step 3: Implement `_render_ticket_markdown` and `_build_category_index`**

Add to `scripts/build_past_ticket_index.py`:

```python
def _render_ticket_markdown(entry: dict, llm_result: dict) -> str:
    """Render a single ticket as a markdown file with frontmatter."""
    zid = entry.get("zendesk_id", "unknown")
    url = entry.get("zendesk_url", "")
    org = entry.get("organization", "")
    cat = llm_result.get("category", "other")
    title = llm_result.get("title", "Untitled")
    problem = llm_result.get("problem", "")
    steps = llm_result.get("resolution_steps") or []
    details = llm_result.get("key_details") or []
    sample = llm_result.get("sample_agent_response", "")

    lines = [
        "---",
        f'zendesk_id: "{zid}"',
        f'zendesk_url: "{url}"',
        f'organization: "{org}"',
        f'category: "{cat}"',
        "---",
        "",
        f"# {title}",
        "",
        f"**Problem:** {problem}",
        "",
    ]
    if steps:
        lines.append("**Resolution path:**")
        for i, step in enumerate(steps, 1):
            lines.append(f"{i}. {step}")
        lines.append("")
    if details:
        lines.append("**Key details:**")
        for d in details:
            lines.append(f"- {d}")
        lines.append("")
    if sample:
        lines.append("**Sample agent response:**")
        lines.append(f"> {sample}")
        lines.append("")
    return "\n".join(lines)


def _build_category_index(category_id: str, tickets: list[dict]) -> dict:
    """Build a doc_index.json for a single category subfolder.

    Args:
        category_id: The category key (e.g. "password_reset").
        tickets: List of dicts, each with "zendesk_id" and "llm" (the parsed LLM result).

    Returns:
        Dict matching the per-category doc_index.json schema.
    """
    entries = []
    for t in tickets:
        zid = t["zendesk_id"]
        llm = t["llm"]
        entries.append({
            "id": f"ticket_{zid}",
            "file": f"ticket_{zid}.md",
            "title": llm.get("title", ""),
            "summary": llm.get("summary", ""),
            "symptoms": llm.get("symptoms") or [],
            "category": category_id,
        })
    return {
        "schema_version": 1,
        "category_id": category_id,
        "category_description": CATEGORIES.get(category_id, ""),
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tickets": entries,
    }
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_build_past_ticket_index.py -v`
Expected: All 8 tests PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/build_past_ticket_index.py tests/test_build_past_ticket_index.py
git commit -m "feat: add markdown renderer and category index builder for past tickets"
```

---

### Task 3: Build script — root index and main() CLI

**Files:**
- Modify: `scripts/build_past_ticket_index.py`
- Modify: `tests/test_build_past_ticket_index.py`

- [ ] **Step 1: Write tests for `_build_root_index` and end-to-end `build_past_ticket_index`**

```python
# Append to tests/test_build_past_ticket_index.py

def test_build_root_index_aggregates_categories():
    from scripts.build_past_ticket_index import _build_root_index

    category_data = {
        "password_reset": {
            "tickets": [
                {"llm": {"symptoms": ["can't log in", "locked out"]}},
                {"llm": {"symptoms": ["password expired", "can't log in"]}},
            ],
        },
        "access_update": {
            "tickets": [
                {"llm": {"symptoms": ["need access to surgeon"]}},
            ],
        },
    }
    index = _build_root_index(category_data)
    assert len(index["categories"]) == 2
    pr = next(c for c in index["categories"] if c["id"] == "password_reset")
    assert pr["ticket_count"] == 2
    # Symptoms should be deduplicated
    assert "can't log in" in pr["symptoms"]
    au = next(c for c in index["categories"] if c["id"] == "access_update")
    assert au["ticket_count"] == 1


def test_build_root_index_empty_input():
    from scripts.build_past_ticket_index import _build_root_index

    index = _build_root_index({})
    assert index["categories"] == []


import os
import tempfile
from unittest.mock import MagicMock


def test_build_past_ticket_index_end_to_end():
    """End-to-end: process a small KB and verify folder structure."""
    from scripts.build_past_ticket_index import build_past_ticket_index

    source = {
        "meta": {"ticket_count_ok": 2},
        "entries": [
            {
                "zendesk_id": "100",
                "zendesk_url": "https://example.com/100",
                "organization": "TestOrg",
                "subject": "Can't log in",
                "description_excerpt": "Password not working",
                "agent_public_replies": ["Reset sent."],
                "internal_agent_notes": [],
                "customer_public_messages": ["Help!"],
            },
            {
                "zendesk_id": "200",
                "zendesk_url": "https://example.com/200",
                "organization": "TestOrg",
                "subject": "Need new user",
                "description_excerpt": "Please set up access for John",
                "agent_public_replies": ["Done."],
                "internal_agent_notes": [],
                "customer_public_messages": ["New hire."],
            },
        ],
    }

    mock_client = MagicMock()
    # First call: classify ticket 100 as password_reset
    # Second call: classify ticket 200 as user_provisioning
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=MagicMock(content=json.dumps({
            "category": "password_reset",
            "title": "Login Issue",
            "summary": "User locked out.",
            "symptoms": ["can't log in"],
            "problem": "Password not working.",
            "resolution_steps": ["Reset password"],
            "key_details": [],
            "sample_agent_response": "Reset sent.",
        })))]),
        MagicMock(choices=[MagicMock(message=MagicMock(content=json.dumps({
            "category": "user_provisioning",
            "title": "New User Setup",
            "summary": "Set up new user.",
            "symptoms": ["new user"],
            "problem": "Need access for new hire.",
            "resolution_steps": ["Created account"],
            "key_details": [],
            "sample_agent_response": "Done.",
        })))]),
    ]

    with tempfile.TemporaryDirectory() as out_dir:
        build_past_ticket_index(source, out_dir, mock_client, "nano-model")

        # Root index
        root_index_path = os.path.join(out_dir, "doc_index.json")
        assert os.path.isfile(root_index_path)
        root_index = json.load(open(root_index_path))
        assert len(root_index["categories"]) == 2

        # Category subfolders
        pr_dir = os.path.join(out_dir, "password_reset")
        assert os.path.isdir(pr_dir)
        assert os.path.isfile(os.path.join(pr_dir, "ticket_100.md"))
        assert os.path.isfile(os.path.join(pr_dir, "doc_index.json"))

        up_dir = os.path.join(out_dir, "user_provisioning")
        assert os.path.isdir(up_dir)
        assert os.path.isfile(os.path.join(up_dir, "ticket_200.md"))

        # Verify ticket markdown content
        md = open(os.path.join(pr_dir, "ticket_100.md")).read()
        assert 'zendesk_id: "100"' in md
        assert "Login Issue" in md
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_build_past_ticket_index.py::test_build_root_index_aggregates_categories tests/test_build_past_ticket_index.py::test_build_past_ticket_index_end_to_end -v`
Expected: FAIL — `ImportError` for missing functions

- [ ] **Step 3: Implement `_build_root_index`, `build_past_ticket_index`, and `main`**

Add to `scripts/build_past_ticket_index.py`:

```python
def _build_root_index(category_data: dict[str, dict]) -> dict:
    """Build the root doc_index.json with one entry per category.

    Args:
        category_data: Dict mapping category_id -> {"tickets": [{"llm": {...}}, ...]}.

    Returns:
        Dict matching the root doc_index.json schema.
    """
    categories = []
    for cat_id, data in sorted(category_data.items()):
        tickets = data.get("tickets") or []
        # Aggregate and deduplicate symptoms
        all_symptoms: list[str] = []
        seen: set[str] = set()
        for t in tickets:
            for s in (t.get("llm") or {}).get("symptoms") or []:
                sl = s.lower().strip()
                if sl not in seen:
                    seen.add(sl)
                    all_symptoms.append(s)
        categories.append({
            "id": cat_id,
            "title": CATEGORIES.get(cat_id, cat_id),
            "summary": CATEGORIES.get(cat_id, ""),
            "symptoms": all_symptoms[:20],  # cap at 20 to keep index prompt small
            "ticket_count": len(tickets),
        })
    return {
        "schema_version": 1,
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "categories": categories,
    }


def _summarize_ticket(client, model: str, entry: dict) -> dict | None:
    """Call LLM to classify and summarize a single ticket."""
    categories_str = ", ".join(CATEGORIES.keys())
    system_prompt = _CLASSIFY_SYSTEM_PROMPT.format(categories=categories_str)
    user_prompt = _build_ticket_prompt(entry)

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
    )
    raw = response.choices[0].message.content
    return _parse_llm_ticket_result(raw)


def build_past_ticket_index(
    source_data: dict,
    output_dir: str,
    client,
    model: str,
) -> dict:
    """Process all tickets and write markdown files + indexes.

    Args:
        source_data: Parsed user_access_kb.json content.
        output_dir: Path to the past_tickets/ output folder.
        client: AzureOpenAI client instance.
        model: Model deployment name.

    Returns:
        Dict with processing stats.
    """
    out = Path(output_dir)
    entries = source_data.get("entries") or []

    # Group processed tickets by category
    by_category: dict[str, list[dict]] = {}
    ok_count = 0
    skip_count = 0

    for entry in entries:
        zid = entry.get("zendesk_id", "unknown")
        try:
            llm_result = _summarize_ticket(client, model, entry)
        except Exception as e:
            print(f"  SKIPPED #{zid}: {e}", file=sys.stderr)
            skip_count += 1
            continue
        if llm_result is None:
            print(f"  SKIPPED #{zid}: invalid LLM response", file=sys.stderr)
            skip_count += 1
            continue

        cat = llm_result["category"]
        by_category.setdefault(cat, []).append({
            "zendesk_id": zid,
            "entry": entry,
            "llm": llm_result,
        })
        ok_count += 1
        print(f"  Processed #{zid} -> {cat}", file=sys.stderr)

    # Write category subfolders, ticket .md files, and per-category indexes
    for cat_id, tickets in by_category.items():
        cat_dir = out / cat_id
        cat_dir.mkdir(parents=True, exist_ok=True)

        for t in tickets:
            md = _render_ticket_markdown(t["entry"], t["llm"])
            ticket_path = cat_dir / f"ticket_{t['zendesk_id']}.md"
            ticket_path.write_text(md, encoding="utf-8")

        cat_index = _build_category_index(cat_id, tickets)
        with open(cat_dir / "doc_index.json", "w", encoding="utf-8") as f:
            json.dump(cat_index, f, ensure_ascii=False, indent=2)

    # Write root index
    root_index = _build_root_index(by_category)
    with open(out / "doc_index.json", "w", encoding="utf-8") as f:
        json.dump(root_index, f, ensure_ascii=False, indent=2)

    return {"ok": ok_count, "skipped": skip_count, "categories": len(by_category)}


def main():
    parser = argparse.ArgumentParser(description="Build past_tickets/ index from user_access_kb.json")
    parser.add_argument(
        "--source",
        type=Path,
        default=ROOT / "data" / "knowledge" / "periop" / "user_access_kb.json",
        help="Path to source user_access_kb.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "data" / "knowledge" / "periop" / "past_tickets",
        help="Output directory for past_tickets/",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print stats without writing files")
    args = parser.parse_args()

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")

    from config import Config
    from openai import AzureOpenAI

    if not Config.NANO_API_KEY:
        print("GPT_5_4_NANO_API_KEY not set in .env", file=sys.stderr)
        sys.exit(1)

    client = AzureOpenAI(
        azure_endpoint=Config.AZURE_ENDPOINT,
        api_key=Config.NANO_API_KEY,
        api_version=Config.AZURE_API_VERSION,
    )

    with open(args.source, "r", encoding="utf-8") as f:
        source_data = json.load(f)

    print(f"Processing {len(source_data.get('entries', []))} tickets...", file=sys.stderr)

    if args.dry_run:
        print("Dry run — would process tickets to:", args.output_dir, file=sys.stderr)
        return

    stats = build_past_ticket_index(source_data, str(args.output_dir), client, Config.NANO_MODEL_NAME)
    print(
        f"Done: {stats['ok']} processed, {stats['skipped']} skipped, {stats['categories']} categories",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run all build script tests**

Run: `python -m pytest tests/test_build_past_ticket_index.py -v`
Expected: All 11 tests PASS

- [ ] **Step 5: Commit**

```bash
git add scripts/build_past_ticket_index.py tests/test_build_past_ticket_index.py
git commit -m "feat: add root index builder and CLI for past ticket index generation"
```

---

### Task 4: Two-stage retrieval in context provider

**Files:**
- Modify: `backend/products/periop/context.py:24,512-557`
- Create: `tests/test_past_ticket_retrieval.py`

- [ ] **Step 1: Write tests for `_retrieve_past_ticket_examples`**

```python
# tests/test_past_ticket_retrieval.py
"""Tests for two-stage past ticket retrieval."""

import json
import os
import tempfile

import pytest
from unittest.mock import MagicMock


@pytest.fixture()
def past_tickets_dir():
    """Create a past_tickets/ folder with root index, one category subfolder, and ticket files."""
    with tempfile.TemporaryDirectory() as d:
        # Root index
        root_index = {
            "schema_version": 1,
            "built_at": "2026-04-17T00:00:00Z",
            "categories": [
                {
                    "id": "password_reset",
                    "title": "Password Reset / Login",
                    "summary": "Can't log in, password expired, locked out",
                    "symptoms": ["can't log in", "password not working", "locked out"],
                    "ticket_count": 2,
                },
                {
                    "id": "access_update",
                    "title": "Access / Permission Update",
                    "summary": "Add/remove surgeons, locations, providers",
                    "symptoms": ["need access to surgeon", "can't see provider"],
                    "ticket_count": 1,
                },
            ],
        }
        with open(os.path.join(d, "doc_index.json"), "w") as f:
            json.dump(root_index, f)

        # password_reset subfolder
        pr_dir = os.path.join(d, "password_reset")
        os.makedirs(pr_dir)
        pr_index = {
            "schema_version": 1,
            "category_id": "password_reset",
            "tickets": [
                {
                    "id": "ticket_100",
                    "file": "ticket_100.md",
                    "title": "Login Issue — Okta Reset",
                    "summary": "User locked out, reset via Okta.",
                    "symptoms": ["can't log in", "locked out"],
                    "category": "password_reset",
                },
                {
                    "id": "ticket_200",
                    "file": "ticket_200.md",
                    "title": "Expired Reset Link",
                    "summary": "Reset link expired, generated temp password.",
                    "symptoms": ["reset link expired", "password not working"],
                    "category": "password_reset",
                },
            ],
        }
        with open(os.path.join(pr_dir, "doc_index.json"), "w") as f:
            json.dump(pr_index, f)
        with open(os.path.join(pr_dir, "ticket_100.md"), "w") as f:
            f.write('---\nzendesk_id: "100"\ncategory: "password_reset"\n---\n\n# Login Issue\n\n**Problem:** Locked out.\n\n**Resolution path:**\n1. Reset via Okta\n')
        with open(os.path.join(pr_dir, "ticket_200.md"), "w") as f:
            f.write('---\nzendesk_id: "200"\ncategory: "password_reset"\n---\n\n# Expired Link\n\n**Problem:** Link expired.\n\n**Resolution path:**\n1. Generated temp password\n')

        # access_update subfolder
        au_dir = os.path.join(d, "access_update")
        os.makedirs(au_dir)
        au_index = {
            "schema_version": 1,
            "category_id": "access_update",
            "tickets": [
                {
                    "id": "ticket_300",
                    "file": "ticket_300.md",
                    "title": "Add Surgeon Access",
                    "summary": "Added surgeon to user's provider list.",
                    "symptoms": ["need access to surgeon"],
                    "category": "access_update",
                },
            ],
        }
        with open(os.path.join(au_dir, "doc_index.json"), "w") as f:
            json.dump(au_index, f)
        with open(os.path.join(au_dir, "ticket_300.md"), "w") as f:
            f.write('---\nzendesk_id: "300"\ncategory: "access_update"\n---\n\n# Add Surgeon\n\n**Problem:** User needs surgeon access.\n\n**Resolution path:**\n1. Updated provider mapping\n')

        yield d


def test_two_stage_retrieval_selects_category_then_tickets(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    # Stage 1: select password_reset category
    # Stage 2: select ticket_100
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": ["password_reset"]}'
        ))]),
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_100"]}'
        ))]),
    ]

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="I can't log into Qventus",
        ticket={"subject": "Login Issues", "organization": "TestOrg", "tags": []},
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert "Login Issue" in result
    assert "Locked out" in result
    assert "Expired Link" not in result  # ticket_200 was not selected
    assert len(refs) == 1
    assert refs[0]["zendesk_id"] == "100"
    assert mock_client.chat.completions.create.call_count == 2


def test_two_stage_retrieval_multiple_categories(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    # Stage 1: select both categories
    # Stage 2 call 1: select ticket_200 from password_reset
    # Stage 2 call 2: select ticket_300 from access_update
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": ["password_reset", "access_update"]}'
        ))]),
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_200"]}'
        ))]),
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_300"]}'
        ))]),
    ]

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="password issue and need surgeon access",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert "Expired Link" in result
    assert "Add Surgeon" in result
    assert len(refs) == 2
    assert mock_client.chat.completions.create.call_count == 3  # 1 stage-1 + 2 stage-2


def test_two_stage_retrieval_returns_empty_when_no_categories_match(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = MagicMock(
        choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": []}'
        ))]
    )

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="billing question",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert result == ""
    assert refs == []


def test_two_stage_retrieval_falls_back_on_api_error(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = Exception("API timeout")

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="login issue",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    # Fallback returns empty (no legacy KB to fall back to from this path)
    assert result == ""
    assert refs == []


def test_two_stage_retrieval_respects_max_chars(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": ["password_reset"]}'
        ))]),
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_100", "ticket_200"]}'
        ))]),
    ]

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="login issue",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
        max_chars=200,  # very small budget
    )

    # Should include at least the first ticket but respect budget
    assert "Login Issue" in result


def test_two_stage_retrieval_none_path():
    from backend.products.periop.context import _retrieve_past_ticket_examples

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=None,
        ticket_text="anything",
        ticket=None,
        nano_client=MagicMock(),
        nano_model="gpt-5.4-nano",
    )

    assert result == ""
    assert refs == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_past_ticket_retrieval.py -v`
Expected: FAIL — `ImportError: cannot import name '_retrieve_past_ticket_examples'`

- [ ] **Step 3: Implement `_retrieve_past_ticket_examples` in context.py**

Add new cache and function after the `_doc_index_cache` line (line 24) and before the existing `_RETRIEVAL_SYSTEM_PROMPT` (line 133) in `backend/products/periop/context.py`:

Add after line 24:
```python
_past_tickets_root_cache: dict = {"path": None, "mtime": None, "data": None}
_past_tickets_cat_cache: dict[str, dict] = {}
```

Add before the `_playbook_prompt_section` function (before line 251):

```python
_STAGE1_SYSTEM_PROMPT = """\
You select which past-ticket categories are relevant to a Zendesk support ticket.
Return JSON: {"relevant_category_ids": ["id1", "id2"]}
Rules:
- Include only categories that contain tickets similar to the incoming one.
- Return an empty list if no categories match.
- Err on inclusion when uncertain."""

_STAGE2_SYSTEM_PROMPT = """\
You select which specific past tickets are most relevant to a Zendesk support ticket.
Return JSON: {"relevant_ticket_ids": ["id1", "id2"]}
Rules:
- Pick up to 3 tickets that best match the incoming ticket's problem.
- Prefer tickets from the same organization when available.
- Return an empty list if none are relevant."""


def _load_past_tickets_root_index(past_tickets_path: str) -> dict | None:
    """Load the root doc_index.json from past_tickets/."""
    p = Path(past_tickets_path) / "doc_index.json"
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _past_tickets_root_cache
    if (
        _past_tickets_root_cache["path"] == str(p.resolve())
        and _past_tickets_root_cache["mtime"] == mtime
        and _past_tickets_root_cache["data"] is not None
    ):
        return _past_tickets_root_cache["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data.get("categories"), list):
        return None
    _past_tickets_root_cache = {"path": str(p.resolve()), "mtime": mtime, "data": data}
    return data


def _load_past_tickets_category_index(past_tickets_path: str, category_id: str) -> dict | None:
    """Load a per-category doc_index.json from past_tickets/{category_id}/."""
    p = Path(past_tickets_path) / category_id / "doc_index.json"
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _past_tickets_cat_cache
    cache_key = str(p.resolve())
    cached = _past_tickets_cat_cache.get(cache_key)
    if cached and cached["mtime"] == mtime and cached["data"] is not None:
        return cached["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    _past_tickets_cat_cache[cache_key] = {"mtime": mtime, "data": data}
    return data


def _build_stage1_user_prompt(ticket_text: str, ticket: dict | None, categories: list[dict]) -> str:
    """Build user message for stage 1 (category selection)."""
    subject = (ticket or {}).get("subject", "")
    organization = (ticket or {}).get("organization", "")
    tags = ", ".join((ticket or {}).get("tags") or [])
    lines = [
        "## Ticket",
        f"Subject: {subject}",
        f"Organization: {organization}",
        f"Tags: {tags}",
        f"Description:\n{ticket_text[:_MAX_TICKET_CHARS_FOR_RETRIEVAL]}",
        "",
        "## Available Categories",
    ]
    for c in categories:
        symptoms = ", ".join(c.get("symptoms") or [])
        lines.append(f"ID: {c['id']}")
        lines.append(f"Title: {c['title']}")
        lines.append(f"Summary: {c['summary']}")
        lines.append(f"Symptoms: {symptoms}")
        lines.append(f"Ticket count: {c.get('ticket_count', 0)}")
        lines.append("")
    return "\n".join(lines)


def _build_stage2_user_prompt(ticket_text: str, ticket: dict | None, tickets: list[dict]) -> str:
    """Build user message for stage 2 (ticket selection within a category)."""
    subject = (ticket or {}).get("subject", "")
    organization = (ticket or {}).get("organization", "")
    lines = [
        "## Ticket",
        f"Subject: {subject}",
        f"Organization: {organization}",
        f"Description:\n{ticket_text[:_MAX_TICKET_CHARS_FOR_RETRIEVAL]}",
        "",
        "## Available Past Tickets",
    ]
    for t in tickets:
        symptoms = ", ".join(t.get("symptoms") or [])
        lines.append(f"ID: {t['id']}")
        lines.append(f"Title: {t['title']}")
        lines.append(f"Summary: {t['summary']}")
        lines.append(f"Symptoms: {symptoms}")
        lines.append("")
    return "\n".join(lines)


def _retrieve_past_ticket_examples(
    past_tickets_path: str | None,
    ticket_text: str,
    ticket: dict | None,
    nano_client,
    nano_model: str,
    max_chars: int = 8000,
) -> tuple[str, list[dict]]:
    """Retrieve relevant past ticket examples using two-stage LLM-driven matching.

    Stage 1: Select relevant categories from root doc_index.json.
    Stage 2: For each matched category, select specific tickets.

    Returns (formatted_examples, ticket_references).
    """
    if not past_tickets_path:
        return "", []

    root_index = _load_past_tickets_root_index(past_tickets_path)
    if root_index is None:
        return "", []

    categories = root_index.get("categories") or []
    if not categories:
        return "", []

    # Stage 1: category selection
    try:
        stage1_prompt = _build_stage1_user_prompt(ticket_text, ticket, categories)
        response = nano_client.chat.completions.create(
            model=nano_model,
            messages=[
                {"role": "system", "content": _STAGE1_SYSTEM_PROMPT},
                {"role": "user", "content": stage1_prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        parsed = json.loads(content)
        category_ids = parsed.get("relevant_category_ids") or []
    except Exception:
        _logger.warning("Past ticket stage-1 retrieval failed", exc_info=True)
        return "", []

    if not category_ids:
        return "", []

    # Stage 2: ticket selection within each matched category
    all_ticket_ids: list[tuple[str, str]] = []  # (category_id, ticket_id)
    for cat_id in category_ids:
        cat_index = _load_past_tickets_category_index(past_tickets_path, cat_id)
        if not cat_index:
            continue
        cat_tickets = cat_index.get("tickets") or []
        if not cat_tickets:
            continue
        try:
            stage2_prompt = _build_stage2_user_prompt(ticket_text, ticket, cat_tickets)
            response = nano_client.chat.completions.create(
                model=nano_model,
                messages=[
                    {"role": "system", "content": _STAGE2_SYSTEM_PROMPT},
                    {"role": "user", "content": stage2_prompt},
                ],
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content
            parsed = json.loads(content)
            ticket_ids = parsed.get("relevant_ticket_ids") or []
        except Exception:
            _logger.warning("Past ticket stage-2 retrieval failed for %s", cat_id, exc_info=True)
            continue
        for tid in ticket_ids:
            all_ticket_ids.append((cat_id, tid))

    if not all_ticket_ids:
        return "", []

    # Load full markdown for matched tickets
    p = Path(past_tickets_path)
    parts: list[str] = []
    refs: list[dict] = []
    total = 0

    # Build lookup: category_id -> {ticket_id: ticket_entry}
    ticket_lookups: dict[str, dict[str, dict]] = {}
    for cat_id, tid in all_ticket_ids:
        if cat_id not in ticket_lookups:
            cat_index = _load_past_tickets_category_index(past_tickets_path, cat_id)
            if cat_index:
                ticket_lookups[cat_id] = {t["id"]: t for t in (cat_index.get("tickets") or [])}
        lookup = ticket_lookups.get(cat_id, {})
        ticket_entry = lookup.get(tid)
        if not ticket_entry:
            continue
        fp = p / cat_id / ticket_entry["file"]
        try:
            raw = fp.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not raw:
            continue
        _, body = _parse_simple_frontmatter(raw)
        if not body:
            continue
        block = f"--- {fp.stem} ---\n{body}\n"
        if total + len(block) > max_chars:
            break
        parts.append(block)
        total += len(block)
        # Extract zendesk_id from ticket_entry id (ticket_XXXXX -> XXXXX)
        zid = tid.replace("ticket_", "") if tid.startswith("ticket_") else tid
        refs.append({
            "zendesk_id": zid,
            "zendesk_url": f"https://analyticsmd.zendesk.com/agent/tickets/{zid}",
            "subject": ticket_entry.get("title", ""),
            "organization": "",
        })

    if not parts:
        return "", []
    formatted = "## Past Ticket Examples\n\nUse these past resolutions to inform your approach and tone. Adapt — do not copy verbatim.\n\n" + "\n".join(parts)
    return formatted, refs
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_past_ticket_retrieval.py -v`
Expected: All 7 tests PASS

- [ ] **Step 5: Commit**

```bash
git add backend/products/periop/context.py tests/test_past_ticket_retrieval.py
git commit -m "feat: add two-stage past ticket retrieval with LLM-driven category and ticket selection"
```

---

### Task 5: Wire past ticket retrieval into context provider and orchestrator

**Files:**
- Modify: `backend/products/periop/context.py:512-557`
- Modify: `backend/products/periop/orchestrator.py:44-52,104-112`
- Modify: `backend/products/periop/prompts/draft_response.txt:62`
- Create: `tests/test_past_ticket_retrieval.py` (append integration test)

- [ ] **Step 1: Write integration test for context provider with past_tickets_path**

Append to `tests/test_past_ticket_retrieval.py`:

```python
def test_context_provider_returns_past_ticket_examples(past_tickets_dir):
    """PeriopContextProvider.get_context() should return past_ticket_examples."""
    from backend.products.periop.context import PeriopContextProvider

    mock_client = MagicMock()
    # Stage 1 (for past tickets)
    # The doc retrieval call for zendesk_docs
    # Stage 1 for past tickets: select password_reset
    # Stage 2 for past tickets: select ticket_100
    mock_client.chat.completions.create.side_effect = [
        # zendesk_docs retrieval (no index, falls back to legacy — but docs_path is None so empty)
        # past tickets stage 1
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": ["password_reset"]}'
        ))]),
        # past tickets stage 2
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_100"]}'
        ))]),
    ]

    # Minimal KB and playbook
    kb = {"meta": {}, "entries": []}
    kb_path = os.path.join(past_tickets_dir, "kb.json")
    with open(kb_path, "w") as f:
        json.dump(kb, f)
    pb = {"meta": {"title": "t"}, "issue_types": []}
    pb_path = os.path.join(past_tickets_dir, "pb.json")
    with open(pb_path, "w") as f:
        json.dump(pb, f)

    provider = PeriopContextProvider(
        kb_path=kb_path,
        playbook_path=pb_path,
        past_tickets_path=past_tickets_dir,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )
    ctx = provider.get_context("I can't log in", organization="TestOrg")

    assert "past_ticket_examples" in ctx
    assert "Login Issue" in ctx["past_ticket_examples"]
    assert "relevant_tickets" in ctx
    assert ctx["relevant_tickets"] == ""  # deprecated, should be empty
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_past_ticket_retrieval.py::test_context_provider_returns_past_ticket_examples -v`
Expected: FAIL — `PeriopContextProvider.__init__() got an unexpected keyword argument 'past_tickets_path'`

- [ ] **Step 3: Update `PeriopContextProvider` to accept `past_tickets_path` and return `past_ticket_examples`**

In `backend/products/periop/context.py`, replace the `PeriopContextProvider` class (lines 512-557):

```python
class PeriopContextProvider(BaseContextProvider):
    """Context provider for the Periop product with optional LLM-driven doc retrieval."""

    def __init__(
        self,
        kb_path: str,
        playbook_path: str,
        docs_path: str | None = None,
        past_tickets_path: str | None = None,
        nano_client=None,
        nano_model: str = "gpt-5.4-nano",
    ) -> None:
        self.kb_path = kb_path
        self.playbook_path = playbook_path
        self.docs_path = docs_path
        self.past_tickets_path = past_tickets_path
        self.nano_client = nano_client
        self.nano_model = nano_model

    def get_context(
        self,
        ticket_text: str,
        organization: str | None = None,
        ticket: dict | None = None,
    ) -> dict:
        """Return relevant context for LLM prompts.

        Returns dict with: relevant_tickets (deprecated, empty), playbook,
        investigation_docs, past_ticket_examples, kb_references.
        """
        if self.nano_client:
            investigation_docs = _retrieve_relevant_docs(
                self.docs_path,
                ticket_text=ticket_text,
                ticket=ticket,
                nano_client=self.nano_client,
                nano_model=self.nano_model,
            )
        else:
            investigation_docs = _load_investigation_docs(
                self.docs_path, ticket=ticket, ticket_text=ticket_text
            )

        # Two-stage past ticket retrieval (replaces old keyword matching)
        past_ticket_text = ""
        past_ticket_refs: list[dict] = []
        if self.nano_client and self.past_tickets_path:
            past_ticket_text, past_ticket_refs = _retrieve_past_ticket_examples(
                self.past_tickets_path,
                ticket_text=ticket_text,
                ticket=ticket,
                nano_client=self.nano_client,
                nano_model=self.nano_model,
            )
        elif not self.past_tickets_path:
            # Legacy fallback: use old keyword matching if past_tickets not configured
            relevant_text, past_ticket_refs = _relevant_kb_context(
                ticket_text, organization, self.kb_path
            )
            past_ticket_text = relevant_text

        return {
            "relevant_tickets": "",  # deprecated
            "playbook": _playbook_prompt_section(self.playbook_path),
            "investigation_docs": investigation_docs,
            "past_ticket_examples": past_ticket_text,
            "kb_references": past_ticket_refs,
        }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_past_ticket_retrieval.py::test_context_provider_returns_past_ticket_examples -v`
Expected: PASS

- [ ] **Step 5: Update orchestrator to pass `past_tickets_path` and wire `past_ticket_examples`**

In `backend/products/periop/orchestrator.py`, update `_get_context_provider` (lines 44-52):

```python
def _get_context_provider() -> PeriopContextProvider:
    kb_dir = os.path.join(Config.KNOWLEDGE_BASE_DIR, "periop")
    return PeriopContextProvider(
        kb_path=os.path.join(kb_dir, "user_access_kb.json"),
        playbook_path=os.path.join(kb_dir, "user_access_ai_playbook.json"),
        docs_path=os.path.join(kb_dir, "zendesk_docs"),
        past_tickets_path=os.path.join(kb_dir, "past_tickets"),
        nano_client=_get_nano_client(),
        nano_model=Config.NANO_MODEL_NAME,
    )
```

In `backend/products/periop/orchestrator.py`, update the context wiring (lines 104-112) to use `past_ticket_examples` instead of `relevant_tickets`:

```python
    # Build context block for user message
    context_block = ""
    if context.get("past_ticket_examples"):
        context_block = context["past_ticket_examples"]
    elif context["relevant_tickets"]:
        context_block = context["relevant_tickets"]
```

- [ ] **Step 6: Update prompt template to reference past ticket examples**

In `backend/products/periop/prompts/draft_response.txt`, replace line 62:

```
When the user message includes a "Past user-access tickets" section, treat it as real examples from your team: mirror successful resolution patterns and tone, and adapt steps to the current ticket.
```

with:

```
When the user message includes a "Past Ticket Examples" section, treat it as real examples from your team: mirror successful resolution patterns and tone, adapt resolution steps to the current ticket. Do not copy agent responses verbatim — adapt them to the current customer's context, name, and organization.

When the user message includes a "Past user-access tickets" section (legacy format), treat it the same way: mirror successful resolution patterns and tone, and adapt steps to the current ticket.
```

- [ ] **Step 7: Run all tests to verify nothing is broken**

Run: `python -m pytest tests/ -v`
Expected: All tests PASS

- [ ] **Step 8: Commit**

```bash
git add backend/products/periop/context.py backend/products/periop/orchestrator.py backend/products/periop/prompts/draft_response.txt tests/test_past_ticket_retrieval.py
git commit -m "feat: wire past ticket PageIndex retrieval into context provider and orchestrator"
```

---

### Task 6: Run the build script to generate past_tickets/

**Files:**
- Run: `scripts/build_past_ticket_index.py`

- [ ] **Step 1: Run the build script**

Run: `python scripts/build_past_ticket_index.py`

Expected output (stderr):
```
Processing 279 tickets...
  Processed #44324 -> password_reset
  Processed #44266 -> password_reset
  ...
Done: ~270+ processed, ~0-5 skipped, 5 categories
```

- [ ] **Step 2: Verify folder structure**

Run: `find data/knowledge/periop/past_tickets -type f | head -20 && echo "---" && cat data/knowledge/periop/past_tickets/doc_index.json | python -m json.tool | head -30`

Expected: Category subfolders with ticket .md files and doc_index.json files at each level.

- [ ] **Step 3: Spot-check a generated ticket markdown**

Run: `cat data/knowledge/periop/past_tickets/password_reset/ticket_44324.md`

Expected: Clean markdown with frontmatter, problem, resolution path, key details, and sample agent response — no email signatures or HTML artifacts.

- [ ] **Step 4: Add past_tickets/ to .gitignore (generated files)**

Add to `.gitignore`:
```
# Generated past ticket index (rebuild with scripts/build_past_ticket_index.py)
data/knowledge/periop/past_tickets/
```

- [ ] **Step 5: Commit**

```bash
git add .gitignore
git commit -m "chore: add past_tickets/ to gitignore (generated from build script)"
```

---

### Task 7: Final verification

- [ ] **Step 1: Run full test suite**

Run: `python -m pytest tests/ -v`
Expected: All tests PASS

- [ ] **Step 2: Verify existing zendesk_docs tests still pass**

Run: `python -m pytest tests/test_context_zendesk_docs.py tests/test_doc_retrieval.py -v`
Expected: All tests PASS — existing functionality untouched

- [ ] **Step 3: Verify the build script with --dry-run**

Run: `python scripts/build_past_ticket_index.py --dry-run`
Expected: Prints stats without writing files
