# Error Handling & Surfacing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Surface user-friendly error messages in the QAssist Zendesk sidebar when failures occur, instead of showing blank responses.

**Architecture:** Backend classifies failures into structured `ai_response.status` codes with friendly `message` strings. Frontend renders a warning box for any non-`ok` status. Server-side `logging` captures full tracebacks.

**Tech Stack:** Python/Flask (backend), vanilla JS (iframe frontend), `openai` SDK exceptions, Python `logging`

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `backend/shared/ticket_service.py` | Modify | Add try/except around `handle_ticket()`, enrich error responses with `message`, fix silent `except: pass`, add logging |
| `backend/routes/tickets.py` | Modify | Wrap `ticket_with_ai_response()` in try/except for safety net |
| `backend/products/registry.py` | Modify | Add `message` field to `coming_soon_response()` |
| `zendesk_app/assets/iframe.html` | Modify | Add `.warning-box` CSS, update `renderTicket()` to show warning for non-OK statuses |
| `tests/test_ticket_service_error_handling.py` | Create | Tests for error classification in `ticket_with_ai_response()` |
| `tests/test_routes_error_handling.py` | Create | Tests for route-level error safety net |

---

### Task 1: Add error classification to `ticket_with_ai_response()`

**Files:**
- Create: `tests/test_ticket_service_error_handling.py`
- Modify: `backend/shared/ticket_service.py`

- [ ] **Step 1: Write failing tests for error classification**

Create `tests/test_ticket_service_error_handling.py`:

```python
"""Tests for error handling in ticket_with_ai_response()."""

import json
from unittest.mock import MagicMock, patch

import pytest

from backend.shared.ticket_service import ticket_with_ai_response


def _fake_ticket(product="periop"):
    return {
        "id": 1,
        "zendesk_id": "44476",
        "subject": "Test",
        "description": "Test description",
        "organization": "Test Org",
        "status": "open",
        "tags": json.dumps(["periop"]),
        "product": product,
        "tier": None,
        "issue_type": None,
        "summary": None,
    }


@patch("backend.shared.ticket_service._load_clients", return_value={})
@patch("backend.shared.ticket_service.get_ai_response", return_value=None)
@patch("backend.shared.ticket_service.resolve_product", return_value=None)
def test_unknown_product_returns_message(mock_resolve, mock_ai, mock_clients):
    ticket = _fake_ticket(product=None)
    conn = MagicMock()
    result = ticket_with_ai_response(conn, ticket)
    ai = result["ai_response"]
    assert ai["status"] == "unknown_product"
    assert ai["message"] is not None
    assert "product tag" in ai["message"].lower()
    assert ai["drafted_response"] is None
    assert ai["suggested_steps"] is None


@patch("backend.shared.ticket_service._load_clients", return_value={})
@patch("backend.shared.ticket_service.get_ai_response", return_value=None)
@patch("backend.shared.ticket_service.resolve_product")
@patch("backend.shared.ticket_service._get_zendesk_client")
def test_kb_error_returns_kb_status(mock_zd, mock_resolve, mock_ai, mock_clients):
    mock_module = MagicMock()
    mock_module.handle_ticket.side_effect = FileNotFoundError("user_access_kb.json not found")
    mock_resolve.return_value = ("periop", mock_module)
    mock_zd.return_value = MagicMock()
    mock_zd.return_value.get_ticket_with_comments.return_value = {}

    ticket = _fake_ticket()
    conn = MagicMock()
    result = ticket_with_ai_response(conn, ticket)
    ai = result["ai_response"]
    assert ai["status"] == "kb_error"
    assert "knowledge base" in ai["message"].lower()


@patch("backend.shared.ticket_service._load_clients", return_value={})
@patch("backend.shared.ticket_service.get_ai_response", return_value=None)
@patch("backend.shared.ticket_service.resolve_product")
@patch("backend.shared.ticket_service._get_zendesk_client")
def test_llm_error_returns_llm_status(mock_zd, mock_resolve, mock_ai, mock_clients):
    mock_module = MagicMock()
    mock_module.handle_ticket.side_effect = ValueError("LLM returned non-JSON content")
    mock_resolve.return_value = ("periop", mock_module)
    mock_zd.return_value = MagicMock()
    mock_zd.return_value.get_ticket_with_comments.return_value = {}

    ticket = _fake_ticket()
    conn = MagicMock()
    result = ticket_with_ai_response(conn, ticket)
    ai = result["ai_response"]
    assert ai["status"] == "llm_error"
    assert "unavailable" in ai["message"].lower()


@patch("backend.shared.ticket_service._load_clients", return_value={})
@patch("backend.shared.ticket_service.get_ai_response", return_value=None)
@patch("backend.shared.ticket_service.resolve_product")
@patch("backend.shared.ticket_service._get_zendesk_client")
def test_generic_exception_returns_llm_error(mock_zd, mock_resolve, mock_ai, mock_clients):
    mock_module = MagicMock()
    mock_module.handle_ticket.side_effect = RuntimeError("something unexpected")
    mock_resolve.return_value = ("periop", mock_module)
    mock_zd.return_value = MagicMock()
    mock_zd.return_value.get_ticket_with_comments.return_value = {}

    ticket = _fake_ticket()
    conn = MagicMock()
    result = ticket_with_ai_response(conn, ticket)
    ai = result["ai_response"]
    assert ai["status"] == "llm_error"
    assert ai["drafted_response"] is None
    assert ai["suggested_steps"] is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ticket_service_error_handling.py -v`
Expected: FAIL — `unknown_product` response has no `message` key, `kb_error`/`llm_error` statuses don't exist yet.

- [ ] **Step 3: Implement error classification in `ticket_service.py`**

Add logging import and logger at the top of `backend/shared/ticket_service.py`:

```python
import logging

logger = logging.getLogger(__name__)
```

Update the `unknown_product` block (lines 92-100) to include a `message`:

```python
    if not resolved:
        ticket["ai_response"] = {
            "status": "unknown_product",
            "product": None,
            "message": "No product tag found on this ticket. Add a tag (e.g. 'periop') and refresh.",
            "classification": None,
            "drafted_response": None,
            "suggested_steps": None,
        }
        return ticket
```

Wrap `product_module.handle_ticket()` call (line 112) and everything through cache saving in try/except. Replace lines 112-147 with:

```python
    try:
        result = product_module.handle_ticket(ticket_for_llm, client_info, conn)
    except (FileNotFoundError, OSError) as exc:
        logger.error("Knowledge base error for ticket %s: %s", ticket_id, exc, exc_info=True)
        ticket["ai_response"] = {
            "status": "kb_error",
            "product": product_key,
            "message": "Knowledge base could not be loaded. Contact your admin.",
            "drafted_response": None,
            "suggested_steps": None,
        }
        return ticket
    except Exception as exc:
        logger.error("LLM/AI error for ticket %s: %s", ticket_id, exc, exc_info=True)
        ticket["ai_response"] = {
            "status": "llm_error",
            "product": product_key,
            "message": "AI analysis is temporarily unavailable. Try refreshing in a moment.",
            "drafted_response": None,
            "suggested_steps": None,
        }
        return ticket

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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ticket_service_error_handling.py -v`
Expected: All 4 tests PASS.

- [ ] **Step 5: Run full test suite**

Run: `python -m pytest tests/ -v`
Expected: All existing tests still pass.

- [ ] **Step 6: Commit**

```bash
git add tests/test_ticket_service_error_handling.py backend/shared/ticket_service.py
git commit -m "feat: add error classification to ticket_with_ai_response"
```

---

### Task 2: Fix silent `except: pass` in `refresh_ticket_ai()` and add logging

**Files:**
- Modify: `backend/shared/ticket_service.py`

- [ ] **Step 1: Update `refresh_ticket_ai()` to log warnings**

In `backend/shared/ticket_service.py`, replace the silent `except Exception: pass` block in `refresh_ticket_ai()` (lines 157-163):

```python
    try:
        zd = _get_zendesk_client()
        full = zd.get_ticket_with_comments(str(zendesk_id))
        full["product"] = _detect_product_from_ticket(full)
        upsert_ticket(conn, full)
        ticket = get_ticket_by_zendesk_id(conn, str(zendesk_id))
    except Exception as exc:
        logger.warning("Zendesk re-fetch failed for %s, using stale data: %s", zendesk_id, exc)
```

- [ ] **Step 2: Run full test suite**

Run: `python -m pytest tests/ -v`
Expected: All tests pass (no behavioral change, just logging added).

- [ ] **Step 3: Commit**

```bash
git add backend/shared/ticket_service.py
git commit -m "fix: log Zendesk fetch failures in refresh_ticket_ai instead of silently swallowing"
```

---

### Task 3: Add `message` to `coming_soon_response()` in registry

**Files:**
- Modify: `backend/products/registry.py`
- Modify: `tests/test_registry.py`

- [ ] **Step 1: Update the test to expect a `message` field**

In `tests/test_registry.py`, update `test_coming_soon_response_shape`:

```python
def test_coming_soon_response_shape():
    resp = coming_soon_response("inpatient")
    assert resp["status"] == "coming_soon"
    assert resp["product"] == "inpatient"
    assert resp["message"] is not None
    assert "coming soon" in resp["message"].lower()
    assert resp["classification"] is None
    assert resp["drafted_response"] is None
    assert resp["suggested_steps"] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_registry.py::test_coming_soon_response_shape -v`
Expected: FAIL — no `message` key.

- [ ] **Step 3: Add `message` field to `coming_soon_response()`**

In `backend/products/registry.py`, update `coming_soon_response()`:

```python
def coming_soon_response(product: str) -> dict:
    """Standard response for products not yet implemented."""
    return {
        "status": "coming_soon",
        "product": product,
        "message": f"Support for {product} is coming soon.",
        "classification": None,
        "drafted_response": None,
        "suggested_steps": None,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_registry.py -v`
Expected: All PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/products/registry.py tests/test_registry.py
git commit -m "feat: add message field to coming_soon_response"
```

---

### Task 4: Add route-level safety net in `tickets.py`

**Files:**
- Create: `tests/test_routes_error_handling.py`
- Modify: `backend/routes/tickets.py`

- [ ] **Step 1: Write failing test for route error handling**

Create `tests/test_routes_error_handling.py`:

```python
"""Tests for route-level error handling safety net."""

from unittest.mock import patch, MagicMock

import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


@patch("backend.routes.tickets.ensure_ticket_from_zendesk")
@patch("backend.routes.tickets.ticket_with_ai_response")
@patch("backend.routes.tickets.get_db")
@patch("backend.routes.tickets.close_db")
def test_get_ticket_returns_json_on_ai_error(mock_close, mock_db, mock_ai, mock_ensure, client):
    mock_ensure.return_value = {"id": 1, "zendesk_id": "44476"}
    mock_ai.side_effect = RuntimeError("unexpected failure")
    mock_db.return_value = MagicMock()

    resp = client.get("/api/tickets/by-zendesk/44476")
    assert resp.status_code == 500
    data = resp.get_json()
    assert data["error"] == "internal_error"
    assert "detail" in data


@patch("backend.routes.tickets.refresh_ticket_ai")
@patch("backend.routes.tickets.get_db")
@patch("backend.routes.tickets.close_db")
def test_refresh_returns_json_on_error(mock_close, mock_db, mock_refresh, client):
    mock_refresh.side_effect = RuntimeError("unexpected failure")
    mock_db.return_value = MagicMock()

    resp = client.post("/api/tickets/by-zendesk/44476/refresh")
    assert resp.status_code == 500
    data = resp.get_json()
    assert data["error"] == "internal_error"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_routes_error_handling.py -v`
Expected: FAIL — routes return raw 500 instead of JSON.

- [ ] **Step 3: Add safety net try/except to routes**

Add logging import at top of `backend/routes/tickets.py`:

```python
import logging

logger = logging.getLogger(__name__)
```

Update `get_ticket_by_zendesk_route` to wrap `ticket_with_ai_response`:

```python
@tickets_bp.route("/api/tickets/by-zendesk/<zendesk_id>", methods=["GET"])
def get_ticket_by_zendesk_route(zendesk_id):
    """Primary endpoint: Zendesk sidebar app calls this with the current ticket ID."""
    conn = get_db(Config.DB_PATH)
    try:
        try:
            ticket = ensure_ticket_from_zendesk(conn, str(zendesk_id))
        except Exception as e:
            return jsonify({"error": "zendesk_fetch_failed", "detail": str(e)}), 502
        if not ticket:
            return jsonify({"error": "Ticket not found"}), 404
        try:
            ticket = ticket_with_ai_response(conn, ticket)
        except Exception as e:
            logger.error("Unhandled error in ticket_with_ai_response for %s: %s", zendesk_id, e, exc_info=True)
            return jsonify({"error": "internal_error", "detail": str(e)}), 500
        return jsonify({"ticket": ticket})
    finally:
        close_db(conn)
```

Update `refresh_ticket_ai_route` similarly:

```python
@tickets_bp.route("/api/tickets/by-zendesk/<zendesk_id>/refresh", methods=["POST"])
def refresh_ticket_ai_route(zendesk_id):
    """Clear cached AI response for a single ticket and regenerate."""
    conn = get_db(Config.DB_PATH)
    try:
        try:
            ticket = refresh_ticket_ai(conn, str(zendesk_id))
        except Exception as e:
            logger.error("Unhandled error in refresh_ticket_ai for %s: %s", zendesk_id, e, exc_info=True)
            return jsonify({"error": "internal_error", "detail": str(e)}), 500
        if not ticket:
            return jsonify({"error": "Ticket not found"}), 404
        return jsonify({"ticket": ticket})
    finally:
        close_db(conn)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_routes_error_handling.py -v`
Expected: All PASS.

- [ ] **Step 5: Run full test suite**

Run: `python -m pytest tests/ -v`
Expected: All tests pass.

- [ ] **Step 6: Commit**

```bash
git add tests/test_routes_error_handling.py backend/routes/tickets.py
git commit -m "feat: add route-level safety net for unhandled exceptions"
```

---

### Task 5: Frontend warning box in `iframe.html`

**Files:**
- Modify: `zendesk_app/assets/iframe.html`

- [ ] **Step 1: Add `.warning-box` CSS**

In `zendesk_app/assets/iframe.html`, add this CSS block after the `.error-box button:hover` rule (after line 155):

```css
    /* Warning (non-fatal AI errors) */
    .warning-box {
      background: #fff8e8;
      border: 1px solid #e4c18a;
      color: #ad5e18;
      padding: 10px;
      border-radius: 6px;
      font-size: 12px;
      line-height: 1.5;
    }
```

- [ ] **Step 2: Update `renderTicket()` to show warning for non-OK statuses**

In the `renderTicket()` function, after the subtitle is set (after line 217), add an early return for non-OK statuses. Insert before the classification badges section:

```javascript
      // Non-OK status — show warning box with message
      if (ai.status && ai.status !== "ok") {
        var warnSec = document.createElement("div");
        warnSec.className = "warning-box";
        warnSec.textContent = ai.message || "Something went wrong. Try refreshing.";
        root.appendChild(warnSec);
        document.getElementById("refreshBtn").disabled = false;
        setTimeout(resizeApp, 50);
        return;
      }
```

- [ ] **Step 3: Manual test**

Start the Flask app and open a ticket that has no product tag. Verify the sidebar shows an amber warning box with "No product tag found on this ticket. Add a tag (e.g. 'periop') and refresh." instead of blank "(No response generated)".

- [ ] **Step 4: Commit**

```bash
git add zendesk_app/assets/iframe.html
git commit -m "feat: show warning box in sidebar for non-OK AI response statuses"
```

---

### Task 6: Final integration verification

- [ ] **Step 1: Run full test suite**

Run: `python -m pytest tests/ -v`
Expected: All tests pass.

- [ ] **Step 2: Verify no regressions in happy path**

Start the Flask app, open a ticket that has a `periop` tag and valid Azure config. Confirm the sidebar still shows the Suggested Reply and Suggested Steps as before.

- [ ] **Step 3: Final commit (if any fixups needed)**

```bash
git add -A
git commit -m "chore: final cleanup for error handling implementation"
```
