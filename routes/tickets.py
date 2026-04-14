import json
from flask import Blueprint, jsonify, request
from db.database import (
    get_db, close_db, upsert_ticket, update_ticket_classification,
    get_tickets, get_ticket_by_id, get_ai_response, save_ai_response,
    get_last_fetch_time, log_fetch, get_ticket_counts, get_unclassified_tickets,
)
from services.zendesk import ZendeskClient
from services.classifier import TicketClassifier
from services.responder import ResponseDrafter
from config import Config

tickets_bp = Blueprint("tickets", __name__)


def _get_zendesk_client():
    return ZendeskClient(Config.ZENDESK_URL, Config.ZENDESK_EMAIL, Config.ZENDESK_API_TOKEN)


def _get_classifier():
    return TicketClassifier(
        Config.AZURE_ENDPOINT, Config.AZURE_API_KEY,
        Config.AZURE_API_VERSION, Config.AZURE_MODEL_NAME,
    )


def _get_responder():
    return ResponseDrafter(
        Config.AZURE_ENDPOINT, Config.AZURE_API_KEY,
        Config.AZURE_API_VERSION, Config.AZURE_MODEL_NAME,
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


@tickets_bp.route("/api/tickets/fetch", methods=["POST"])
def fetch_tickets():
    conn = get_db(Config.DB_PATH)
    try:
        zd = _get_zendesk_client()
        last_fetch = get_last_fetch_time(conn)
        tickets = zd.fetch_tickets(updated_after=last_fetch)

        new_count = 0
        updated_count = 0
        for t in tickets:
            existing = conn.execute(
                "SELECT id FROM tickets WHERE zendesk_id = ?", (t["zendesk_id"],)
            ).fetchone()
            upsert_ticket(conn, t)
            if existing:
                updated_count += 1
            else:
                new_count += 1

        # Classify unclassified tickets
        unclassified = get_unclassified_tickets(conn)
        if unclassified:
            classifier = _get_classifier()
            classifications = classifier.classify_tickets(unclassified)
            for c in classifications:
                update_ticket_classification(
                    conn,
                    c["zendesk_id"],
                    c.get("tier", 1),
                    c.get("issue_type", "Other"),
                    c.get("summary", ""),
                )

        log_fetch(conn, len(tickets), new_count, updated_count)
        counts = get_ticket_counts(conn)

        return jsonify({
            "message": f"Fetched {len(tickets)} tickets ({new_count} new, {updated_count} updated)",
            "fetched": len(tickets),
            "new": new_count,
            "updated": updated_count,
            **counts,
        })
    finally:
        close_db(conn)


@tickets_bp.route("/api/tickets", methods=["GET"])
def list_tickets():
    conn = get_db(Config.DB_PATH)
    try:
        tier = request.args.get("tier", "all")
        org = request.args.get("org")
        search = request.args.get("search")
        sort_by = request.args.get("sort_by", "updated_at")
        sort_order = request.args.get("sort_order", "desc")

        tickets = get_tickets(conn, tier=tier, org=org, search=search,
                              sort_by=sort_by, sort_order=sort_order)
        counts = get_ticket_counts(conn)

        return jsonify({"tickets": tickets, **counts})
    finally:
        close_db(conn)


@tickets_bp.route("/api/tickets/<int:ticket_id>", methods=["GET"])
def get_ticket(ticket_id):
    conn = get_db(Config.DB_PATH)
    try:
        ticket = get_ticket_by_id(conn, ticket_id)
        if not ticket:
            return jsonify({"error": "Ticket not found"}), 404

        # Enrich with client info
        clients = _load_clients()
        client = _match_client(ticket.get("organization"), clients)
        ticket["managed_by"] = client["managed_by"] if client else "unknown"
        ticket["ehr"] = client["ehr"] if client else "unknown"

        # Check for cached AI response
        ai_resp = get_ai_response(conn, ticket_id)
        if ai_resp:
            ticket["ai_response"] = {
                "drafted_response": ai_resp["drafted_response"],
                "suggested_steps": json.loads(ai_resp["suggested_steps"]) if ai_resp["suggested_steps"] else [],
                "generated_at": ai_resp["created_at"],
            }
        else:
            # Generate on demand
            responder = _get_responder()

            # Fetch full ticket with comments from Zendesk for richer context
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

        return jsonify({"ticket": ticket})
    finally:
        close_db(conn)


@tickets_bp.route("/api/status", methods=["GET"])
def get_status():
    conn = get_db(Config.DB_PATH)
    try:
        counts = get_ticket_counts(conn)
        last_fetch = get_last_fetch_time(conn)
        return jsonify({"last_fetch": last_fetch, **counts})
    finally:
        close_db(conn)
