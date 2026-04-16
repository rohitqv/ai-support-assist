# Error Handling & Surfacing Design

**Date:** 2026-04-16
**Goal:** Surface meaningful, user-friendly error messages in the QAssist Zendesk sidebar instead of showing blank "(No response generated)" when failures occur.

## Approach

Backend error codes + frontend message map. The backend classifies each failure into a structured `ai_response.status` with a friendly `message` string. The frontend renders a warning box for non-OK statuses. Full technical details are logged server-side via Python `logging`.

## Error Status Vocabulary

| Status | Trigger | User-facing message |
|---|---|---|
| `ok` | Success | *(none — render response normally)* |
| `coming_soon` | Product supported but not yet implemented | "Support for {product} is coming soon." |
| `unknown_product` | No matching product tag on ticket | "No product tag found on this ticket. Add a tag (e.g. 'periop') and refresh." |
| `llm_error` | Azure OpenAI failure (timeout, auth, rate limit, bad JSON) | "AI analysis is temporarily unavailable. Try refreshing in a moment." |
| `kb_error` | Knowledge base or prompt template files missing/unreadable | "Knowledge base could not be loaded. Contact your admin." |
| `zendesk_error` | Failed to fetch full ticket from Zendesk for LLM context | "Could not retrieve full ticket details from Zendesk. Try refreshing." |

All error statuses return `drafted_response: null` and `suggested_steps: null`.

## Backend Changes

### `backend/shared/ticket_service.py`

1. **Wrap `product_module.handle_ticket()`** (currently line 112) in try/except:
   - Catch `FileNotFoundError` / `OSError` -> return `status: "kb_error"`
   - Catch `openai` exceptions / `ValueError` (bad JSON) -> return `status: "llm_error"`
   - Log full traceback with `logger.error(..., exc_info=True)`

2. **Enrich `unknown_product` response** (lines 92-100) with `message` field containing the friendly hint.

3. **Fix `refresh_ticket_ai()`** (lines 157-163): Replace `except Exception: pass` with `logger.warning(...)` so Zendesk fetch failures are visible in logs. Continue with stale data (existing behavior).

### `backend/products/periop/orchestrator.py`

1. **Let exceptions propagate** from `_get_context_provider()`, `_load_prompt()`, and `responder.draft_response()` — the caller (`ticket_service.py`) catches and classifies them.

### `backend/shared/responder.py`

No changes. Exceptions propagate naturally.

### `backend/routes/tickets.py`

1. **Wrap `ticket_with_ai_response()`** in try/except so unhandled errors return a JSON response (`{"error": "internal_error", "detail": "..."}`) instead of a raw HTML 500 page.

### Logging

- Add `import logging` + `logger = logging.getLogger(__name__)` to `ticket_service.py` and `orchestrator.py`
- Use `logger.error(msg, exc_info=True)` at each catch point for full tracebacks
- Output goes to stdout for now (visible in terminal / `docker logs` when containerized)
- Persistent log files (RotatingFileHandler) to be added when Colima deployment is set up

## Frontend Changes

### `zendesk_app/assets/iframe.html`

1. **Add `.warning-box` CSS**: Amber/yellow style, distinct from the red `.error-box` (which is for network failures).

2. **Update `renderTicket()`**: When `ai_response.status` is not `"ok"`, display `ai_response.message` in a warning box instead of showing blank sections. This covers `unknown_product`, `llm_error`, `kb_error`, `zendesk_error`, and `coming_soon` — all non-OK statuses get the same warning box treatment with their respective messages.

3. **Preserve ticket metadata**: Subtitle (ticket #, org name) still renders regardless of error status.

## Response Shape

Success:
```json
{
  "ticket": {
    "ai_response": {
      "status": "ok",
      "product": "periop",
      "drafted_response": "...",
      "suggested_steps": ["..."],
      "generated_at": "2026-04-16T..."
    }
  }
}
```

Error:
```json
{
  "ticket": {
    "ai_response": {
      "status": "llm_error",
      "product": "periop",
      "message": "AI analysis is temporarily unavailable. Try refreshing in a moment.",
      "drafted_response": null,
      "suggested_steps": null
    }
  }
}
```
