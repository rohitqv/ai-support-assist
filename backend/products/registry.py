"""Product registry — maps Zendesk ticket to the correct product module.

Resolution strategy: check ticket tags for known product keywords.
The Zendesk "Solution" field (e.g., "Periop") typically appears as a
lowercase tag on the ticket.
"""

from __future__ import annotations

from typing import Any


# Lazy imports to avoid circular dependencies
_PRODUCT_MAP: dict[str, Any] = {}


def _get_product_map():
    """Lazily load product modules."""
    if not _PRODUCT_MAP:
        from backend.products.periop import orchestrator as periop_mod
        from backend.products.inpatient import orchestrator as inpatient_mod
        from backend.products.pcc import orchestrator as pcc_mod

        _PRODUCT_MAP["periop"] = periop_mod
        _PRODUCT_MAP["inpatient"] = inpatient_mod
        _PRODUCT_MAP["pcc"] = pcc_mod
    return _PRODUCT_MAP


_TAG_TO_PRODUCT = {
    "periop": "periop",
    "inpatient": "inpatient",
    "pcc": "pcc",
}


def resolve_product(ticket: dict) -> tuple[str, Any] | None:
    """Determine which product module handles this ticket.

    Checks ticket tags for known product keywords, then falls back to the
    stored ``product`` field (DB rows don't carry tags).
    Returns (product_key, module) or None if no match.
    """
    tags = [t.lower().strip() for t in (ticket.get("tags") or [])]
    product_map = _get_product_map()

    for tag in tags:
        if tag in _TAG_TO_PRODUCT:
            product_key = _TAG_TO_PRODUCT[tag]
            module = product_map.get(product_key)
            if module:
                return (product_key, module)

    # Fallback: use the stored product field (set during Zendesk fetch)
    stored = ticket.get("product")
    if stored:
        module = product_map.get(stored)
        if module:
            return (stored, module)

    return None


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
