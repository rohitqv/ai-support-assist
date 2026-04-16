"""Inpatient orchestrator — returns coming soon response."""

from __future__ import annotations

from backend.products.registry import COMING_SOON_RESPONSE


def handle_ticket(ticket: dict, client_info: dict | None, conn) -> dict:
    """Handle an Inpatient ticket. Not yet implemented."""
    return COMING_SOON_RESPONSE("inpatient")
