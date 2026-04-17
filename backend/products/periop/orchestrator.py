"""Periop orchestrator — handles ticket classification and AI drafting for Periop product."""

from __future__ import annotations

import os
from typing import Any

from backend.products.periop.context import PeriopContextProvider
from backend.shared.responder import ResponseDrafter
from config import Config

from openai import AzureOpenAI

import re

_PROMPTS_DIR = os.path.join(os.path.dirname(__file__), "prompts")

# LLM image summaries matching these patterns are non-informational and should be excluded
_NON_CONTENT_IMAGE_RE = re.compile(
    r'\b(logo|branding|signature|avatar|icon|banner|header image|footer image|'
    r'email signature|company logo|organization logo|decorative|placeholder)\b',
    re.IGNORECASE,
)


def _filter_non_content_images(summaries: list[str]) -> list[str]:
    """Remove image summaries the LLM identified as logos, signatures, or other non-content images."""
    return [s for s in summaries if not _NON_CONTENT_IMAGE_RE.search(s)]


def _load_prompt() -> str:
    """Load the Periop draft_response prompt template."""
    path = os.path.join(_PROMPTS_DIR, "draft_response.txt")
    with open(path, encoding="utf-8") as f:
        return f.read()


def _get_responder() -> ResponseDrafter:
    return ResponseDrafter(
        Config.AZURE_ENDPOINT,
        Config.AZURE_API_KEY,
        Config.AZURE_API_VERSION,
        Config.AZURE_MODEL_NAME,
    )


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
        past_tickets_path=os.path.join(kb_dir, "past_tickets"),
        nano_client=_get_nano_client(),
        nano_model=Config.NANO_MODEL_NAME,
    )


def _extract_tag_hint(ticket: dict) -> str:
    """Extract category hint from Zendesk tags (user_access__* or timefinder__*)."""
    tags = [t.lower().strip() for t in (ticket.get("tags") or [])]
    for tag in tags:
        if tag.startswith("user_access"):
            return "user_access (tag: " + tag + ")"
        if tag.startswith("timefinder"):
            return "timefinder (tag: " + tag + ")"
    return "unknown (no category tag found)"


def handle_ticket(ticket: dict, client_info: dict[str, Any] | None, conn) -> dict:
    """Classify and draft a response for a Periop ticket.

    Args:
        ticket: Ticket dict with zendesk_id, subject, description, organization, comments, etc.
        client_info: Matched client config (access_managed_by, ehr) or None.
        conn: DB connection (for future use; not used directly here).

    Returns:
        Standard response dict with status, product, classification, drafted_response, suggested_steps.
    """
    access_managed_by = client_info["access_managed_by"] if client_info else "unknown"
    ehr = client_info["ehr"] if client_info else "unknown"

    # Build context from knowledge base
    context_provider = _get_context_provider()
    ticket_text = " ".join([
        ticket.get("subject") or "",
        ticket.get("description") or "",
        " ".join(
            c.get("body", "") for c in (ticket.get("comments") or [])[:3]
        ),
    ])
    context = context_provider.get_context(
        ticket_text,
        organization=ticket.get("organization"),
        ticket=ticket,
    )

    # Build system prompt
    prompt_template = _load_prompt()
    tag_hint = _extract_tag_hint(ticket)
    system_prompt = prompt_template.format(
        organization=ticket.get("organization", "Unknown"),
        access_managed_by=access_managed_by,
        ehr=ehr,
        tag_hint=tag_hint,
    )
    if context["playbook"]:
        system_prompt += "\n\n" + context["playbook"]
    if context["investigation_docs"]:
        system_prompt += "\n\n" + context["investigation_docs"]

    # Build context block for user message
    context_block = ""
    if context.get("past_ticket_examples"):
        context_block = context["past_ticket_examples"]
    elif context["relevant_tickets"]:
        context_block = context["relevant_tickets"]

    # Call LLM
    responder = _get_responder()
    result = responder.draft_response(ticket, system_prompt, context_block=context_block)

    images = ticket.get("images") or []
    image_summaries = _filter_non_content_images(result.get("image_summaries", []))
    return {
        "status": "ok",
        "product": "periop",
        "classification": {
            "category": result.get("category"),
            "tier": result.get("tier"),
            "issue_type": result.get("issue_type"),
            "summary": result.get("summary"),
        },
        "required_info": result.get("required_info", {}),
        "drafted_response": result.get("drafted_response", ""),
        "suggested_steps": result.get("suggested_steps", []),
        "reference_tickets": context.get("kb_references", []),
        "images_detected": len(image_summaries),
        "image_summaries": image_summaries,
    }
