"""Orchestration: Zendesk fetch, client matching, product routing, AI draft cache."""

from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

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


def _detect_product_from_ticket(ticket: dict) -> str | None:
    """Extract product key from ticket tags. Returns None if unknown."""
    result = resolve_product(ticket)
    if result:
        return result[0]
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
        req_info_raw = ai_resp.get("required_info")
        ref_tickets_raw = ai_resp.get("reference_tickets")
        img_summaries_raw = ai_resp.get("image_summaries")
        ticket["ai_response"] = {
            "status": "ok",
            "product": product_key,
            "drafted_response": ai_resp["drafted_response"],
            "suggested_steps": json.loads(ai_resp["suggested_steps"]) if ai_resp["suggested_steps"] else [],
            "required_info": json.loads(req_info_raw) if req_info_raw else {},
            "reference_tickets": json.loads(ref_tickets_raw) if ref_tickets_raw else [],
            "images_detected": ai_resp.get("images_detected") or 0,
            "image_summaries": json.loads(img_summaries_raw) if img_summaries_raw else [],
            "generated_at": ai_resp["created_at"],
        }
        return ticket

    # Resolve product and delegate
    resolved = resolve_product(ticket)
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

    product_key, product_module = resolved

    # Fetch full ticket from Zendesk for LLM context
    try:
        zd = _get_zendesk_client()
        full_ticket = zd.get_ticket_with_comments(ticket["zendesk_id"])
        ticket_for_llm = {**ticket, **full_ticket}
    except Exception:
        ticket_for_llm = ticket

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
            category=classification.get("category"),
        )
        ticket["tier"] = classification.get("tier")
        ticket["issue_type"] = classification.get("issue_type")
        ticket["summary"] = classification.get("summary")
        ticket["category"] = classification.get("category")

    required_info = result.get("required_info", {})
    reference_tickets = result.get("reference_tickets", [])
    image_summaries = result.get("image_summaries", [])
    save_ai_response(
        conn,
        ticket_id,
        result.get("drafted_response", ""),
        json.dumps(result.get("suggested_steps", [])),
        product=product_key,
        required_info=json.dumps(required_info) if required_info else None,
        reference_tickets=json.dumps(reference_tickets) if reference_tickets else None,
        images_detected=result.get("images_detected", 0),
        image_summaries=json.dumps(image_summaries) if image_summaries else None,
    )
    ticket["ai_response"] = {
        "status": "ok",
        "product": product_key,
        "drafted_response": result.get("drafted_response", ""),
        "suggested_steps": result.get("suggested_steps", []),
        "required_info": required_info,
        "reference_tickets": reference_tickets,
        "images_detected": result.get("images_detected", 0),
        "image_summaries": result.get("image_summaries", []),
        "generated_at": None,
    }
    return ticket


def refresh_ticket_ai(conn, zendesk_id: str) -> dict | None:
    """Clear cached AI for one ticket, re-fetch from Zendesk, regenerate."""
    ticket = get_ticket_by_zendesk_id(conn, str(zendesk_id))
    if not ticket:
        return None
    clear_ai_response_for_ticket(conn, ticket["id"])
    # Reset classification so it gets re-evaluated with the new AI response
    update_ticket_classification(conn, str(zendesk_id), None, None, None, category=None)
    try:
        zd = _get_zendesk_client()
        full = zd.get_ticket_with_comments(str(zendesk_id))
        full["product"] = _detect_product_from_ticket(full)
        upsert_ticket(conn, full)
        ticket = get_ticket_by_zendesk_id(conn, str(zendesk_id))
    except Exception as exc:
        logger.warning("Zendesk re-fetch failed for %s, using stale data: %s", zendesk_id, exc)
    return ticket_with_ai_response(conn, ticket)


def clear_all_ai_cache(conn) -> int:
    return clear_ai_responses(conn)
