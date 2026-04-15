import json
from flask import Blueprint, jsonify
from db.database import (
    get_db, close_db, upsert_ticket, update_ticket_classification,
    get_ticket_by_id, get_ticket_by_zendesk_id, get_ai_response,
    save_ai_response, clear_ai_responses, clear_ai_response_for_ticket,
)
from services.zendesk import ZendeskClient
from services.responder import ResponseDrafter
from config import Config

tickets_bp = Blueprint("tickets", __name__)


def _get_zendesk_client():
    return ZendeskClient(Config.ZENDESK_URL, Config.ZENDESK_EMAIL, Config.ZENDESK_API_TOKEN)


def _get_responder():
    return ResponseDrafter(
        Config.AZURE_ENDPOINT, Config.AZURE_API_KEY,
        Config.AZURE_API_VERSION, Config.AZURE_MODEL_NAME,
        knowledge_base_path=Config.USER_ACCESS_KB_PATH,
        playbook_path=Config.USER_ACCESS_PLAYBOOK_PATH,
    )


def _load_clients():
    import os
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config", "clients.json")
    with open(path, "r") as f:
        return json.load(f)


def _match_client(organization, clients):
    """Fuzzy match a Zendesk organization string to a client config entry."""
    if not organization:
        return None
    org_lower = organization.lower()
    for key, client in clients.items():
        if client["name"].lower() in org_lower or key in org_lower:
            return client
    return None


def _ensure_ticket_from_zendesk(conn, zendesk_id_str):
    """Return local ticket row; fetch from Zendesk API and upsert if missing."""
    ticket = get_ticket_by_zendesk_id(conn, zendesk_id_str)
    if ticket:
        return ticket
    zd = _get_zendesk_client()
    full = zd.get_ticket_with_comments(zendesk_id_str)
    upsert_ticket(conn, full)
    return get_ticket_by_zendesk_id(conn, zendesk_id_str)


def _ticket_with_ai_response(conn, ticket):
    """Enrich ticket row with managed_by, ehr, and ai_response (generate if needed)."""
    ticket_id = ticket["id"]
    clients = _load_clients()
    client = _match_client(ticket.get("organization"), clients)
    ticket["managed_by"] = client["managed_by"] if client else "unknown"
    ticket["ehr"] = client["ehr"] if client else "unknown"

    ai_resp = get_ai_response(conn, ticket_id)
    if ai_resp:
        ticket["ai_response"] = {
            "drafted_response": ai_resp["drafted_response"],
            "suggested_steps": json.loads(ai_resp["suggested_steps"]) if ai_resp["suggested_steps"] else [],
            "generated_at": ai_resp["created_at"],
        }
        return ticket

    responder = _get_responder()
    try:
        zd = _get_zendesk_client()
        full_ticket = zd.get_ticket_with_comments(ticket["zendesk_id"])
        ticket_for_llm = {**ticket, **full_ticket}
    except Exception:
        ticket_for_llm = ticket

    result = responder.draft_response(
        ticket_for_llm,
        managed_by=ticket["managed_by"],
        ehr=ticket["ehr"],
    )

    # Store classification from the combined LLM response
    if result.get("tier") and not ticket.get("tier"):
        update_ticket_classification(
            conn, ticket["zendesk_id"],
            result["tier"],
            result.get("issue_type") or "Other",
            result.get("summary") or "",
        )
        ticket["tier"] = result.get("tier")
        ticket["issue_type"] = result.get("issue_type")
        ticket["summary"] = result.get("summary")

    save_ai_response(
        conn, ticket_id,
        result["drafted_response"],
        json.dumps(result["suggested_steps"]),
    )
    ticket["ai_response"] = {
        "drafted_response": result["drafted_response"],
        "suggested_steps": result["suggested_steps"],
        "generated_at": None,
    }
    return ticket


@tickets_bp.route("/api/tickets/by-zendesk/<zendesk_id>", methods=["GET"])
def get_ticket_by_zendesk_route(zendesk_id):
    """Primary endpoint: Zendesk sidebar app calls this with the current ticket ID."""
    conn = get_db(Config.DB_PATH)
    try:
        try:
            ticket = _ensure_ticket_from_zendesk(conn, str(zendesk_id))
        except Exception as e:
            return jsonify({"error": "zendesk_fetch_failed", "detail": str(e)}), 502
        if not ticket:
            return jsonify({"error": "Ticket not found"}), 404
        ticket = _ticket_with_ai_response(conn, ticket)
        return jsonify({"ticket": ticket})
    finally:
        close_db(conn)


@tickets_bp.route("/api/tickets/<int:ticket_id>", methods=["GET"])
def get_ticket(ticket_id):
    """Get ticket by internal ID (for debugging/testing)."""
    conn = get_db(Config.DB_PATH)
    try:
        ticket = get_ticket_by_id(conn, ticket_id)
        if not ticket:
            return jsonify({"error": "Ticket not found"}), 404
        ticket = _ticket_with_ai_response(conn, ticket)
        return jsonify({"ticket": ticket})
    finally:
        close_db(conn)


@tickets_bp.route("/api/tickets/by-zendesk/<zendesk_id>/refresh", methods=["POST"])
def refresh_ticket_ai(zendesk_id):
    """Clear cached AI response for a single ticket and regenerate."""
    conn = get_db(Config.DB_PATH)
    try:
        ticket = get_ticket_by_zendesk_id(conn, str(zendesk_id))
        if not ticket:
            return jsonify({"error": "Ticket not found"}), 404
        clear_ai_response_for_ticket(conn, ticket["id"])
        # Re-fetch ticket data from Zendesk to get latest comments
        try:
            zd = _get_zendesk_client()
            full = zd.get_ticket_with_comments(str(zendesk_id))
            upsert_ticket(conn, full)
            ticket = get_ticket_by_zendesk_id(conn, str(zendesk_id))
        except Exception:
            pass  # Fall back to cached ticket data
        ticket = _ticket_with_ai_response(conn, ticket)
        return jsonify({"ticket": ticket})
    finally:
        close_db(conn)


@tickets_bp.route("/api/tickets/clear-ai-cache", methods=["POST"])
def clear_ai_cache():
    """Delete cached AI drafts so the next view regenerates with current playbook/prompts."""
    conn = get_db(Config.DB_PATH)
    try:
        n = clear_ai_responses(conn)
        return jsonify({"cleared": n, "message": f"Removed {n} cached AI response(s)."})
    finally:
        close_db(conn)
