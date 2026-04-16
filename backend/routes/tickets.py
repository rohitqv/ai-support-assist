import logging

from flask import Blueprint, jsonify, request

from backend.db.database import close_db, get_db, get_ticket_by_id

logger = logging.getLogger(__name__)
from backend.shared.ticket_service import (
    clear_all_ai_cache,
    ensure_ticket_from_zendesk,
    refresh_ticket_ai,
    ticket_with_ai_response,
)
from config import Config

tickets_bp = Blueprint("tickets", __name__)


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


@tickets_bp.route("/api/tickets/<int:ticket_id>", methods=["GET"])
def get_ticket(ticket_id):
    """Get ticket by internal ID (for debugging/testing)."""
    conn = get_db(Config.DB_PATH)
    try:
        ticket = get_ticket_by_id(conn, ticket_id)
        if not ticket:
            return jsonify({"error": "Ticket not found"}), 404
        ticket = ticket_with_ai_response(conn, ticket)
        return jsonify({"ticket": ticket})
    finally:
        close_db(conn)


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


@tickets_bp.route("/api/tickets/clear-ai-cache", methods=["POST"])
def clear_ai_cache():
    """Delete cached AI drafts so the next view regenerates with current playbook/prompts."""
    conn = get_db(Config.DB_PATH)
    try:
        n = clear_all_ai_cache(conn)
        return jsonify({"cleared": n, "message": f"Removed {n} cached AI response(s)."})
    finally:
        close_db(conn)
