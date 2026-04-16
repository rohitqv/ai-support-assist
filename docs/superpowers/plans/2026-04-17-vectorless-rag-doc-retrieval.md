# Vectorless RAG Document Retrieval — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace keyword/tag matching for investigation docs with LLM-driven semantic retrieval using a pre-built doc index and gpt-5.4-nano.

**Architecture:** A build script generates `doc_index.json` with LLM-generated summaries and symptom phrases for each doc. At query time, `context.py` sends the ticket text plus lightweight index to gpt-5.4-nano which returns relevant doc IDs. Full doc content is loaded only for matched IDs. Existing keyword matching is kept as fallback.

**Tech Stack:** Python 3.11+, openai SDK (AzureOpenAI), pytest

**Spec:** `docs/superpowers/specs/2026-04-17-vectorless-rag-doc-retrieval-design.md`

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `config.py` | Modify | Add NANO model env vars |
| `.env.example` | Modify | Document new NANO env vars |
| `backend/products/periop/context.py` | Modify | Add `_load_doc_index()`, `_retrieve_relevant_docs()`, wire into `get_context()` |
| `backend/products/periop/orchestrator.py` | Modify | Pass nano config to context provider |
| `scripts/build_doc_index.py` | Create | Offline index builder |
| `data/knowledge/periop/zendesk_docs/doc_index.json` | Create (generated) | LLM-enriched doc index |
| `tests/test_doc_retrieval.py` | Create | Tests for retrieval logic |
| `tests/test_build_doc_index.py` | Create | Tests for index builder |

---

### Task 1: Add nano model config

**Files:**
- Modify: `config.py:14-40`
- Modify: `.env.example`

- [ ] **Step 1: Add nano config vars to `config.py`**

Add after line 30 (`AZURE_MODEL_NAME`):

```python
    # Lightweight model for doc retrieval (vectorless RAG)
    NANO_API_KEY = os.getenv("GPT_5_4_NANO_API_KEY")
    NANO_MODEL_NAME = os.getenv("MODEL_NAME", "gpt-5.4-nano")
```

Note: `NANO_ENDPOINT` and `NANO_API_VERSION` reuse `AZURE_ENDPOINT` and `AZURE_API_VERSION` — the nano deployment lives on the same Azure resource.

- [ ] **Step 2: Update `.env.example`**

Add after the `AZURE_MODEL_NAME=` line:

```
# Lightweight model for semantic doc retrieval (vectorless RAG)
GPT_5_4_NANO_API_KEY=
MODEL_NAME=gpt-5.4-nano
```

- [ ] **Step 3: Commit**

```bash
git add config.py .env.example
git commit -m "config: add nano model env vars for doc retrieval"
```

---

### Task 2: Write and test `_load_doc_index()` cache function

**Files:**
- Modify: `backend/products/periop/context.py`
- Create: `tests/test_doc_retrieval.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_doc_retrieval.py`:

```python
"""Tests for LLM-driven investigation doc retrieval."""

import json
import os
import tempfile

import pytest


@pytest.fixture()
def doc_index_dir():
    """Create temp dir with a doc_index.json and two sample .md docs."""
    with tempfile.TemporaryDirectory() as d:
        index = {
            "schema_version": 2,
            "built_at": "2026-04-17T00:00:00Z",
            "model_used": "gpt-5.4-nano",
            "articles": [
                {
                    "id": "password_reset",
                    "file": "password_reset.md",
                    "title": "Password Reset Investigation",
                    "summary": "How to investigate login failures and password resets via Okta.",
                    "symptoms": ["cannot log in", "password not working", "locked out"],
                    "categories": ["user_access"],
                    "char_count": 120,
                },
                {
                    "id": "case_duration",
                    "file": "case_duration.md",
                    "title": "Case Duration Estimation",
                    "summary": "How TimeFinder estimates surgery duration using wheels-in/out data.",
                    "symptoms": ["surgery time wrong", "duration shows zero", "case length off"],
                    "categories": ["timefinder"],
                    "char_count": 150,
                },
            ],
        }
        with open(os.path.join(d, "doc_index.json"), "w") as f:
            json.dump(index, f)
        with open(os.path.join(d, "password_reset.md"), "w") as f:
            f.write("# Password Reset\n\nStep 1: Check Okta.\nStep 2: Verify email.\n")
        with open(os.path.join(d, "case_duration.md"), "w") as f:
            f.write("# Case Duration\n\nStep 1: Check CPT.\nStep 2: Wheels in/out.\n")
        yield d


def test_load_doc_index_returns_articles(doc_index_dir):
    from backend.products.periop.context import _load_doc_index

    result = _load_doc_index(doc_index_dir)
    assert result is not None
    assert len(result["articles"]) == 2
    assert result["articles"][0]["id"] == "password_reset"


def test_load_doc_index_caches_by_mtime(doc_index_dir):
    from backend.products.periop.context import _load_doc_index

    result1 = _load_doc_index(doc_index_dir)
    result2 = _load_doc_index(doc_index_dir)
    assert result1 is result2  # same object = cache hit


def test_load_doc_index_returns_none_for_missing_dir():
    from backend.products.periop.context import _load_doc_index

    assert _load_doc_index("/nonexistent/path") is None


def test_load_doc_index_returns_none_for_missing_file():
    with tempfile.TemporaryDirectory() as d:
        from backend.products.periop.context import _load_doc_index

        assert _load_doc_index(d) is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_doc_retrieval.py -v`
Expected: FAIL — `_load_doc_index` does not exist yet.

- [ ] **Step 3: Implement `_load_doc_index()` in context.py**

Add to `backend/products/periop/context.py` after the existing `_playbook_cache` (around line 20):

```python
_doc_index_cache: dict = {"path": None, "mtime": None, "data": None}
```

Add the function after `_load_playbook_json()` (around line 94):

```python
def _load_doc_index(docs_path: str | None) -> dict | None:
    """Load doc_index.json from the docs folder. Returns None if missing/invalid.

    Uses mtime-based caching identical to _load_kb_json / _load_playbook_json.
    """
    if not docs_path:
        return None
    p = Path(docs_path) / "doc_index.json"
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _doc_index_cache
    if (
        _doc_index_cache["path"] == str(p.resolve())
        and _doc_index_cache["mtime"] == mtime
        and _doc_index_cache["data"] is not None
    ):
        return _doc_index_cache["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data.get("articles"), list):
        return None
    _doc_index_cache = {"path": str(p.resolve()), "mtime": mtime, "data": data}
    return data
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_doc_retrieval.py -v`
Expected: All 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/products/periop/context.py tests/test_doc_retrieval.py
git commit -m "feat: add _load_doc_index with mtime caching for vectorless RAG"
```

---

### Task 3: Write and test `_retrieve_relevant_docs()`

**Files:**
- Modify: `backend/products/periop/context.py`
- Modify: `tests/test_doc_retrieval.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_doc_retrieval.py`:

```python
from unittest.mock import MagicMock, patch


def test_retrieve_relevant_docs_calls_nano_and_loads_matched_files(doc_index_dir):
    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices = [
        MagicMock(message=MagicMock(content='{"relevant_doc_ids": ["case_duration"]}'))
    ]

    ticket_text = "The surgery time estimate looks completely wrong"
    ticket = {"tags": ["timefinder__duration"], "subject": "surgery time wrong"}

    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text=ticket_text,
        ticket=ticket,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert "Case Duration" in result
    assert "Password Reset" not in result
    mock_client.chat.completions.create.assert_called_once()


def test_retrieve_relevant_docs_returns_empty_when_no_docs_relevant(doc_index_dir):
    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices = [
        MagicMock(message=MagicMock(content='{"relevant_doc_ids": []}'))
    ]

    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text="billing inquiry about invoice",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert result == ""


def test_retrieve_relevant_docs_respects_max_chars(doc_index_dir):
    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices = [
        MagicMock(
            message=MagicMock(
                content='{"relevant_doc_ids": ["password_reset", "case_duration"]}'
            )
        )
    ]

    # Set max_chars so low only one doc fits
    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text="test",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
        max_chars=150,
    )

    # Should include first doc (password_reset) but not exceed budget
    assert "Password Reset" in result


def test_retrieve_relevant_docs_falls_back_on_api_error(doc_index_dir):
    """When nano call raises, fall back to keyword matching (returns non-empty for always-scoped docs)."""
    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = Exception("API timeout")

    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text="password reset help",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    # Fallback loads all docs (no frontmatter = scope "always")
    assert "Password Reset" in result
    assert "Case Duration" in result


def test_retrieve_relevant_docs_falls_back_when_no_index(doc_index_dir):
    """When doc_index.json is missing, fall back to keyword matching."""
    import os

    os.remove(os.path.join(doc_index_dir, "doc_index.json"))

    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()

    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text="password reset",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    # Fallback should still load the docs
    assert "Password Reset" in result
    # nano should NOT have been called
    mock_client.chat.completions.create.assert_not_called()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_doc_retrieval.py::test_retrieve_relevant_docs_calls_nano_and_loads_matched_files -v`
Expected: FAIL — `_retrieve_relevant_docs` does not exist.

- [ ] **Step 3: Implement `_retrieve_relevant_docs()`**

Add to `backend/products/periop/context.py`, after `_load_doc_index()`. First add the import and constants near the top of the file (after the existing imports around line 7):

```python
import logging

_logger = logging.getLogger(__name__)
```

Then add the functions after `_load_doc_index()`:

```python
_RETRIEVAL_SYSTEM_PROMPT = """\
You select which support documents are relevant to a Zendesk support ticket.
Return JSON: {"relevant_doc_ids": ["id1", "id2"]}
Rules:
- Include only docs that would genuinely help investigate or resolve the ticket.
- Return an empty list if no documents are relevant.
- Err on the side of inclusion when uncertain — missing a relevant doc is worse than including an extra one."""

_MAX_TICKET_CHARS_FOR_RETRIEVAL = 3000


def _build_retrieval_user_prompt(ticket_text: str, ticket: dict | None, articles: list[dict]) -> str:
    """Build the user message for the nano retrieval call."""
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
        "## Available Documents",
    ]
    for a in articles:
        symptoms = ", ".join(a.get("symptoms") or [])
        lines.append(f"ID: {a['id']}")
        lines.append(f"Title: {a['title']}")
        lines.append(f"Summary: {a['summary']}")
        lines.append(f"Symptoms: {symptoms}")
        lines.append("")
    return "\n".join(lines)


def _retrieve_relevant_docs(
    docs_path: str | None,
    ticket_text: str,
    ticket: dict | None,
    nano_client,
    nano_model: str,
    max_chars: int = 16000,
) -> str:
    """Retrieve relevant investigation docs using LLM-driven semantic matching.

    1. Load doc_index.json (cached).
    2. Ask nano model which docs are relevant to the ticket.
    3. Load full .md content for matched doc IDs.
    4. On any failure, fall back to _load_investigation_docs().

    Returns formatted string identical in shape to _load_investigation_docs().
    """
    if not docs_path:
        return ""

    index = _load_doc_index(docs_path)

    # Fallback: no index -> use legacy keyword matching
    if index is None:
        return _load_investigation_docs(docs_path, ticket=ticket, ticket_text=ticket_text, max_chars=max_chars)

    articles = index.get("articles") or []
    if not articles:
        return ""

    # Build lookup: id -> article
    articles_by_id = {a["id"]: a for a in articles}

    try:
        user_prompt = _build_retrieval_user_prompt(ticket_text, ticket, articles)
        response = nano_client.chat.completions.create(
            model=nano_model,
            messages=[
                {"role": "system", "content": _RETRIEVAL_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        parsed = json.loads(content)
        doc_ids = parsed.get("relevant_doc_ids") or []
    except Exception:
        _logger.warning("Nano retrieval failed, falling back to keyword matching", exc_info=True)
        return _load_investigation_docs(docs_path, ticket=ticket, ticket_text=ticket_text, max_chars=max_chars)

    if not doc_ids:
        return ""

    # Load full content for each matched doc, respecting char budget
    p = Path(docs_path)
    parts: list[str] = []
    total = 0
    for doc_id in doc_ids:
        article = articles_by_id.get(doc_id)
        if not article:
            continue
        fp = p / article["file"]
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

    if not parts:
        return ""
    return "## Investigation Documentation\n\n" + "\n".join(parts)
```

- [ ] **Step 4: Run all retrieval tests**

Run: `pytest tests/test_doc_retrieval.py -v`
Expected: All 9 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/products/periop/context.py tests/test_doc_retrieval.py
git commit -m "feat: add _retrieve_relevant_docs with nano LLM and fallback"
```

---

### Task 4: Wire retrieval into `PeriopContextProvider` and orchestrator

**Files:**
- Modify: `backend/products/periop/context.py:358-379`
- Modify: `backend/products/periop/orchestrator.py:22-37`
- Modify: `tests/test_doc_retrieval.py`

- [ ] **Step 1: Write the failing integration test**

Append to `tests/test_doc_retrieval.py`:

```python
def test_context_provider_uses_nano_retrieval(doc_index_dir):
    """PeriopContextProvider.get_context() should use nano retrieval when configured."""
    from backend.products.periop.context import PeriopContextProvider

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices = [
        MagicMock(message=MagicMock(content='{"relevant_doc_ids": ["password_reset"]}'))
    ]

    # Create minimal KB and playbook files
    kb = {"meta": {}, "entries": []}
    kb_path = os.path.join(doc_index_dir, "kb.json")
    with open(kb_path, "w") as f:
        json.dump(kb, f)
    pb = {"meta": {"title": "t"}, "issue_types": []}
    pb_path = os.path.join(doc_index_dir, "pb.json")
    with open(pb_path, "w") as f:
        json.dump(pb, f)

    provider = PeriopContextProvider(
        kb_path=kb_path,
        playbook_path=pb_path,
        docs_path=doc_index_dir,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )
    ctx = provider.get_context("locked out of my account", organization="TestOrg")

    assert "Password Reset" in ctx["investigation_docs"]
    mock_client.chat.completions.create.assert_called_once()


def test_context_provider_without_nano_uses_legacy(doc_index_dir):
    """When nano_client is None, fall back to legacy keyword matching."""
    from backend.products.periop.context import PeriopContextProvider

    kb = {"meta": {}, "entries": []}
    kb_path = os.path.join(doc_index_dir, "kb.json")
    with open(kb_path, "w") as f:
        json.dump(kb, f)
    pb = {"meta": {"title": "t"}, "issue_types": []}
    pb_path = os.path.join(doc_index_dir, "pb.json")
    with open(pb_path, "w") as f:
        json.dump(pb, f)

    provider = PeriopContextProvider(
        kb_path=kb_path,
        playbook_path=pb_path,
        docs_path=doc_index_dir,
    )
    ctx = provider.get_context("anything", organization="TestOrg")

    # Legacy path loads all docs without frontmatter gating (scope=always)
    assert "Password Reset" in ctx["investigation_docs"]
    assert "Case Duration" in ctx["investigation_docs"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_doc_retrieval.py::test_context_provider_uses_nano_retrieval -v`
Expected: FAIL — `PeriopContextProvider` does not accept `nano_client` yet.

- [ ] **Step 3: Update `PeriopContextProvider` to accept and use nano client**

In `backend/products/periop/context.py`, replace the `PeriopContextProvider` class with:

```python
class PeriopContextProvider(BaseContextProvider):
    """Context provider for the Periop product with optional LLM-driven doc retrieval."""

    def __init__(
        self,
        kb_path: str,
        playbook_path: str,
        docs_path: str | None = None,
        nano_client=None,
        nano_model: str = "gpt-5.4-nano",
    ) -> None:
        self.kb_path = kb_path
        self.playbook_path = playbook_path
        self.docs_path = docs_path
        self.nano_client = nano_client
        self.nano_model = nano_model

    def get_context(
        self,
        ticket_text: str,
        organization: str | None = None,
        ticket: dict | None = None,
    ) -> dict:
        """Return relevant KB context, playbook, investigation docs, and KB references for LLM prompts."""
        relevant_text, kb_references = _relevant_kb_context(ticket_text, organization, self.kb_path)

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

        return {
            "relevant_tickets": relevant_text,
            "playbook": _playbook_prompt_section(self.playbook_path),
            "investigation_docs": investigation_docs,
            "kb_references": kb_references,
        }
```

- [ ] **Step 4: Update orchestrator to create and pass nano client**

In `backend/products/periop/orchestrator.py`, add the import after the existing imports:

```python
from openai import AzureOpenAI
```

Then replace the existing `_get_context_provider()` function with:

```python
def _get_nano_client():
    """Create AzureOpenAI client for nano model, or None if not configured."""
    if not Config.NANO_API_KEY:
        return None
    return AzureOpenAI(
        azure_endpoint=Config.AZURE_ENDPOINT,
        api_key=Config.NANO_API_KEY,
        api_version=Config.AZURE_API_VERSION,
    )


def _get_context_provider() -> PeriopContextProvider:
    kb_dir = os.path.join(Config.KNOWLEDGE_BASE_DIR, "periop")
    return PeriopContextProvider(
        kb_path=os.path.join(kb_dir, "user_access_kb.json"),
        playbook_path=os.path.join(kb_dir, "user_access_ai_playbook.json"),
        docs_path=os.path.join(kb_dir, "zendesk_docs"),
        nano_client=_get_nano_client(),
        nano_model=Config.NANO_MODEL_NAME,
    )
```

- [ ] **Step 5: Run all tests**

Run: `pytest tests/test_doc_retrieval.py tests/test_context_zendesk_docs.py -v`
Expected: All tests PASS. Existing tests in `test_context_zendesk_docs.py` continue to pass because they don't pass `nano_client`, so they use the legacy path.

- [ ] **Step 6: Commit**

```bash
git add backend/products/periop/context.py backend/products/periop/orchestrator.py tests/test_doc_retrieval.py
git commit -m "feat: wire nano retrieval into context provider and orchestrator"
```

---

### Task 5: Build the index builder script

**Files:**
- Create: `scripts/build_doc_index.py`
- Create: `tests/test_build_doc_index.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_build_doc_index.py`:

```python
"""Tests for scripts/build_doc_index.py index generation."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def sample_docs_dir():
    """Temp dir with two sample .md files."""
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "password_reset.md"), "w") as f:
            f.write(
                "---\n"
                "zendesk_doc_scope: always\n"
                "---\n"
                "# Password Reset Investigation\n\n"
                "Step 1: Check Okta status.\n"
                "Step 2: Verify email domain.\n"
            )
        with open(os.path.join(d, "case_duration.md"), "w") as f:
            f.write(
                "---\n"
                "zendesk_doc_scope: conditional\n"
                "zendesk_doc_target_category: timefinder\n"
                "---\n"
                "# Case Duration\n\n"
                "How duration is estimated.\n"
            )
        # Non-md file should be skipped
        with open(os.path.join(d, "notes.json"), "w") as f:
            f.write("{}")
        yield d


def test_build_index_produces_valid_structure(sample_docs_dir):
    from scripts.build_doc_index import build_index

    mock_client = MagicMock()

    def fake_llm_call(*args, **kwargs):
        resp = MagicMock()
        resp.choices = [
            MagicMock(
                message=MagicMock(
                    content=json.dumps(
                        {
                            "title": "Test Title",
                            "summary": "Test summary of the document.",
                            "symptoms": ["symptom one", "symptom two"],
                            "categories": ["user_access"],
                        }
                    )
                )
            )
        ]
        return resp

    mock_client.chat.completions.create.side_effect = fake_llm_call

    index = build_index(sample_docs_dir, mock_client, "gpt-5.4-nano")

    assert index["schema_version"] == 2
    assert "built_at" in index
    assert index["model_used"] == "gpt-5.4-nano"
    assert len(index["articles"]) == 2

    ids = {a["id"] for a in index["articles"]}
    assert "password_reset" in ids
    assert "case_duration" in ids

    for article in index["articles"]:
        assert "summary" in article
        assert "symptoms" in article
        assert isinstance(article["symptoms"], list)
        assert "char_count" in article
        assert article["char_count"] > 0


def test_build_index_preserves_frontmatter_category(sample_docs_dir):
    """If frontmatter has zendesk_doc_target_category, it should appear in categories."""
    from scripts.build_doc_index import build_index

    mock_client = MagicMock()

    def fake_llm_call(*args, **kwargs):
        resp = MagicMock()
        resp.choices = [
            MagicMock(
                message=MagicMock(
                    content=json.dumps(
                        {
                            "title": "T",
                            "summary": "S",
                            "symptoms": ["s"],
                            "categories": ["other"],
                        }
                    )
                )
            )
        ]
        return resp

    mock_client.chat.completions.create.side_effect = fake_llm_call

    index = build_index(sample_docs_dir, mock_client, "gpt-5.4-nano")

    case_dur = next(a for a in index["articles"] if a["id"] == "case_duration")
    # Frontmatter category "timefinder" should be merged into categories
    assert "timefinder" in case_dur["categories"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_build_doc_index.py -v`
Expected: FAIL — `scripts.build_doc_index` module or `build_index` function not found.

- [ ] **Step 3: Implement `scripts/build_doc_index.py`**

Create `scripts/build_doc_index.py`:

```python
#!/usr/bin/env python3
"""Build doc_index.json -- LLM-enriched index for vectorless RAG retrieval.

Reads all .md files from the zendesk_docs folder, sends each to the LLM
for summary + symptom generation, and writes doc_index.json.

Usage:
  python scripts/build_doc_index.py
  python scripts/build_doc_index.py --docs-dir path/to/docs
  python scripts/build_doc_index.py --dry-run  # print index to stdout
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_INDEX_PROMPT = """\
You are building a search index for support documentation used by a healthcare IT support team.

Given the document below, produce JSON with exactly these keys:
- "title": short descriptive title (under 80 chars)
- "summary": 2-3 sentences on what this doc covers and when a support agent should consult it
- "symptoms": list of 5-8 phrases a customer might use in a support ticket that this doc would help resolve (use natural customer language, not technical jargon)
- "categories": list of product categories this doc relates to (e.g. "timefinder", "user_access", "ato", "insights", "email_nudges", "anytime_block_release", "activity_center", "writebacks")

Return ONLY valid JSON, no markdown fencing."""


def _parse_simple_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    """Parse a leading --- ... --- YAML-like block; return (metadata, body)."""
    s = raw.strip()
    if not s.startswith("---"):
        return {}, raw
    lines = s.splitlines()
    if lines[0].strip() != "---":
        return {}, raw
    meta: dict[str, str] = {}
    end_idx = None
    for i in range(1, len(lines)):
        line = lines[i]
        if line.strip() == "---":
            end_idx = i
            break
        if ":" in line:
            key, _, val = line.partition(":")
            k = key.strip()
            if k:
                meta[k] = val.strip()
    if end_idx is None:
        return {}, raw
    body = "\n".join(lines[end_idx + 1 :]).strip()
    return meta, body


def _summarize_doc(client, model: str, content: str) -> dict:
    """Call LLM to generate summary, symptoms, and categories for a doc."""
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _INDEX_PROMPT},
            {"role": "user", "content": content},
        ],
        response_format={"type": "json_object"},
    )
    raw = response.choices[0].message.content
    return json.loads(raw)


def build_index(docs_dir: str, client, model: str) -> dict:
    """Build the doc index from all .md files in docs_dir.

    Args:
        docs_dir: Path to the zendesk_docs folder.
        client: AzureOpenAI client instance.
        model: Model deployment name.

    Returns:
        Dict matching the doc_index.json schema.
    """
    p = Path(docs_dir)
    articles = []

    for fp in sorted(p.iterdir()):
        if fp.suffix.lower() != ".md":
            continue
        try:
            raw = fp.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not raw:
            continue

        meta, body = _parse_simple_frontmatter(raw)
        if not body:
            continue

        llm_result = _summarize_doc(client, model, body)

        # Merge frontmatter category into LLM-generated categories
        categories = list(set(llm_result.get("categories") or []))
        fm_category = meta.get("zendesk_doc_target_category")
        if fm_category and fm_category not in categories:
            categories.append(fm_category)

        article = {
            "id": fp.stem,
            "file": fp.name,
            "title": llm_result.get("title") or fp.stem.replace("_", " ").title(),
            "summary": llm_result.get("summary", ""),
            "symptoms": llm_result.get("symptoms") or [],
            "categories": categories,
            "char_count": len(body),
        }
        articles.append(article)
        print(f"  Indexed: {fp.name} ({len(body)} chars)", file=sys.stderr)

    return {
        "schema_version": 2,
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model_used": model,
        "articles": articles,
    }


def main():
    parser = argparse.ArgumentParser(description="Build doc_index.json for vectorless RAG")
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=ROOT / "data" / "knowledge" / "periop" / "zendesk_docs",
        help="Path to zendesk_docs folder",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print index to stdout instead of writing file")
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

    print(f"Building index from {args.docs_dir} ...", file=sys.stderr)
    index = build_index(str(args.docs_dir), client, Config.NANO_MODEL_NAME)

    if args.dry_run:
        print(json.dumps(index, indent=2))
    else:
        out_path = args.docs_dir / "doc_index.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=2)
        print(
            f"Wrote {len(index['articles'])} articles to {out_path}",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/test_build_doc_index.py -v`
Expected: All 2 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/build_doc_index.py tests/test_build_doc_index.py
git commit -m "feat: add build_doc_index script for vectorless RAG index generation"
```

---

### Task 6: Generate the actual doc_index.json

**Files:**
- Create: `data/knowledge/periop/zendesk_docs/doc_index.json` (generated)

- [ ] **Step 1: Run the index builder**

```bash
cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist
python scripts/build_doc_index.py
```

Expected: prints `Indexed: <filename>` for each of 14 .md files, writes `doc_index.json`.

- [ ] **Step 2: Verify the generated index**

```bash
python -c "
import json
with open('data/knowledge/periop/zendesk_docs/doc_index.json') as f:
    idx = json.load(f)
print(f'Schema: {idx[\"schema_version\"]}')
print(f'Articles: {len(idx[\"articles\"])}')
for a in idx['articles']:
    print(f'  {a[\"id\"]}: {len(a[\"symptoms\"])} symptoms, {a[\"char_count\"]} chars')
"
```

Expected: 14 articles, each with 5-8 symptoms and non-zero char_count.

- [ ] **Step 3: Commit the generated index**

```bash
git add data/knowledge/periop/zendesk_docs/doc_index.json
git commit -m "data: generate doc_index.json for vectorless RAG retrieval"
```

---

### Task 7: Run full test suite and verify end-to-end

**Files:** None (verification only)

- [ ] **Step 1: Run all tests**

```bash
pytest tests/ -v
```

Expected: All tests PASS, including existing tests in `test_context_zendesk_docs.py` (which use the legacy path since no `nano_client` is passed).

- [ ] **Step 2: Verify existing conditional doc tests still pass**

```bash
pytest tests/test_context_zendesk_docs.py -v
```

Expected: All 7 existing tests PASS unchanged — the legacy keyword path is preserved.

- [ ] **Step 3: Run retrieval tests**

```bash
pytest tests/test_doc_retrieval.py tests/test_build_doc_index.py -v
```

Expected: All 13 tests PASS.
