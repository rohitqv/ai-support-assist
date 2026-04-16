"""Inpatient orchestrator — returns coming soon response."""

from __future__ import annotations

from backend.products.registry import coming_soon_response


def handle_ticket(ticket: dict, client_info: dict | None, conn) -> dict:
    """Handle an Inpatient ticket. Not yet implemented."""
    return coming_soon_response("inpatient")
