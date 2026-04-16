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


def _render_ticket_markdown(entry: dict, llm_result: dict) -> str:
    """Render a single ticket as a markdown file with frontmatter."""
    zid = entry.get("zendesk_id", "unknown")
    url = entry.get("zendesk_url", "")
    org = entry.get("organization", "")
    cat = llm_result.get("category", "other")
    title = llm_result.get("title", "Untitled")
    problem = llm_result.get("problem", "")
    steps = llm_result.get("resolution_steps") or []
    details = llm_result.get("key_details") or []
    sample = llm_result.get("sample_agent_response", "")

    lines = [
        "---",
        f'zendesk_id: "{zid}"',
        f'zendesk_url: "{url}"',
        f'organization: "{org}"',
        f'category: "{cat}"',
        "---",
        "",
        f"# {title}",
        "",
        f"**Problem:** {problem}",
        "",
    ]
    if steps:
        lines.append("**Resolution path:**")
        for i, step in enumerate(steps, 1):
            lines.append(f"{i}. {step}")
        lines.append("")
    if details:
        lines.append("**Key details:**")
        for d in details:
            lines.append(f"- {d}")
        lines.append("")
    if sample:
        lines.append("**Sample agent response:**")
        lines.append(f"> {sample}")
        lines.append("")
    return "\n".join(lines)


def _build_category_index(category_id: str, tickets: list[dict]) -> dict:
    """Build a doc_index.json for a single category subfolder.

    Args:
        category_id: The category key (e.g. "password_reset").
        tickets: List of dicts, each with "zendesk_id" and "llm" (the parsed LLM result).

    Returns:
        Dict matching the per-category doc_index.json schema.
    """
    entries = []
    for t in tickets:
        zid = t["zendesk_id"]
        llm = t["llm"]
        entries.append({
            "id": f"ticket_{zid}",
            "file": f"ticket_{zid}.md",
            "title": llm.get("title", ""),
            "summary": llm.get("summary", ""),
            "symptoms": llm.get("symptoms") or [],
            "category": category_id,
        })
    return {
        "schema_version": 1,
        "category_id": category_id,
        "category_description": CATEGORIES.get(category_id, ""),
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tickets": entries,
    }
