#!/usr/bin/env python3
"""Build past_tickets/ folder from user_access_kb.json — LLM-classified and summarized.

Reads the raw ticket JSON, calls nano LLM to classify each ticket into a category
and produce a clean markdown summary, then writes individual ticket .md files
and doc_index.json files for two-stage PageIndex retrieval.

Usage:
  python scripts/build_past_ticket_index.py
  python scripts/build_past_ticket_index.py --source path/to/kb.json
  python scripts/build_past_ticket_index.py --dry-run
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CATEGORIES = {
    "password_reset": "Password Reset / Login — can't log in, password expired, locked out, temporary password needed",
    "user_provisioning": "User Provisioning — new user setup, account creation, mirroring another user's access",
    "access_update": "Access / Permission Update — add/remove surgeons, locations, providers, or features for existing users",
    "account_deactivation": "Account Deactivation — remove access for departed staff, disable accounts",
    "other": "Other — edge cases that don't cleanly fit the above categories",
}

_CLASSIFY_SYSTEM_PROMPT = """\
You are processing a past Zendesk support ticket for indexing.

Given the ticket below, produce JSON with exactly these keys:
- "category": one of: {categories}
- "title": short descriptive title (under 60 chars, no ticket number)
- "summary": 1-2 sentences on what happened and how it was resolved
- "symptoms": list of 3-5 short phrases a customer might use when they have this problem (natural language, not jargon)
- "problem": 1-2 sentences describing the core issue (strip email signatures, disclaimers, HTML artifacts)
- "resolution_steps": ordered list of strings, each a concrete step the agent took to resolve
- "key_details": list of strings with important specifics (URLs, tools, portals used)
- "sample_agent_response": one representative agent reply, cleaned of HTML artifacts — keep the full text

Rules:
- Strip all email signatures, confidentiality notices, forwarded chains, and HTML entities (&nbsp; etc.)
- Focus on actionable content: what the problem was, how it was solved
- If the ticket has no clear resolution, set resolution_steps to ["Ticket resolved without documented steps"]
- Return ONLY valid JSON, no markdown fencing."""


def _build_ticket_prompt(entry: dict) -> str:
    """Build the user message for the nano classification/summary call."""
    parts = [
        f"Ticket #{entry.get('zendesk_id', 'unknown')}",
        f"Organization: {entry.get('organization', '')}",
        f"Subject: {entry.get('subject', '')}",
        f"\nDescription:\n{entry.get('description_excerpt', '')}",
    ]
    replies = entry.get("agent_public_replies") or []
    if replies:
        parts.append("\nAgent replies:")
        for i, r in enumerate(replies, 1):
            parts.append(f"  Reply {i}: {r}")
    notes = entry.get("internal_agent_notes") or []
    if notes:
        parts.append("\nInternal notes:")
        for i, n in enumerate(notes, 1):
            parts.append(f"  Note {i}: {n}")
    msgs = entry.get("customer_public_messages") or []
    if msgs:
        parts.append("\nCustomer messages:")
        for i, m in enumerate(msgs, 1):
            parts.append(f"  Message {i}: {m}")
    return "\n".join(parts)


def _parse_llm_ticket_result(raw: str) -> dict | None:
    """Parse and validate the LLM JSON response for a ticket.

    Returns the parsed dict with category validated against CATEGORIES,
    or None if JSON is invalid.
    """
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    # Validate category
    if data.get("category") not in CATEGORIES:
        data["category"] = "other"
    return data
