"""Periop context provider — keyword search over JSON knowledge base and playbook.

Moved from backend/shared/knowledge_base.py.  All logic is preserved;
the public surface is now PeriopContextProvider.get_context().
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from backend.products.base import BaseContextProvider

# ---------------------------------------------------------------------------
# Module-level caches (one per JSON file)
# ---------------------------------------------------------------------------

_kb_cache: dict = {"path": None, "mtime": None, "data": None}
_playbook_cache: dict = {"path": None, "mtime": None, "data": None}


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    words = re.findall(r"[a-zA-Z0-9]{3,}", (text or "").lower())
    return set(words)


def _clip(text: str | None, max_len: int) -> str:
    if not text:
        return ""
    t = text.strip()
    if len(t) <= max_len:
        return t
    return t[: max_len - 3] + "..."


def _load_kb_json(path: str | None):
    """Load KB JSON. Returns None if missing or invalid."""
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _kb_cache
    if _kb_cache["path"] == str(p.resolve()) and _kb_cache["mtime"] == mtime and _kb_cache["data"] is not None:
        return _kb_cache["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    entries = data.get("entries")
    if not isinstance(entries, list):
        return None
    _kb_cache = {"path": str(p.resolve()), "mtime": mtime, "data": data}
    return data


def _load_playbook_json(path: str | None):
    """Load playbook JSON. Returns None if missing or invalid."""
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _playbook_cache
    if (
        _playbook_cache["path"] == str(p.resolve())
        and _playbook_cache["mtime"] == mtime
        and _playbook_cache["data"] is not None
    ):
        return _playbook_cache["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    _playbook_cache = {"path": str(p.resolve()), "mtime": mtime, "data": data}
    return data


def _playbook_prompt_section(playbook_path: str | None, max_chars: int = 12000) -> str:
    """Return a compact playbook string for LLM system/user context, or empty string."""
    data = _load_playbook_json(playbook_path)
    if not data:
        return ""

    lines: list[str] = []
    meta = data.get("meta") or {}
    title = meta.get("title", "User access playbook")
    lines.append(f"## {title}\n")
    lines.append(
        "Map the ticket to the patterns below when helpful; combine with past ticket examples. "
        "Do not invent passwords or credentials.\n\n"
    )
    for note in meta.get("notes", []):
        lines.append(f"- {note}\n")
    lines.append("\n")

    gp = data.get("global_principles") or {}
    if gp.get("tone"):
        lines.append(f"**Tone:** {gp['tone']}\n")
    collect = gp.get("first_response_collect")
    if collect:
        lines.append("**Often collect first:** " + "; ".join(collect) + "\n")
    ctp = gp.get("common_technical_paths") or []
    if ctp:
        lines.append("**Common paths:**\n")
        for p in ctp:
            name = p.get("name") or ""
            when = p.get("when") or ""
            lines.append(f"- {name}: {when}\n")
    lines.append("\n### Issue patterns\n")

    for it in data.get("issue_types") or []:
        iid = it.get("id", "")
        lines.append(f"\n**{iid}** — {it.get('summary', '')}\n")
        sig = it.get("signals") or []
        if sig:
            lines.append(f"Signals: {', '.join(sig)}\n")
        for step in it.get("resolution_path") or []:
            lines.append(f"  - {step}\n")

    eh = data.get("escalation_hints") or {}
    when_esc = eh.get("when_to_escalate")
    if when_esc:
        lines.append("\n### When to escalate\n")
        for w in when_esc:
            lines.append(f"  - {w}\n")

    text = "".join(lines)
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3] + "..."


def _relevant_kb_context(
    ticket_text: str,
    organization: str | None,
    kb_path: str | None,
    limit: int = 5,
    max_chars: int = 6000,
) -> str:
    """Return a string of past ticket resolutions for the LLM, or empty string."""
    data = _load_kb_json(kb_path)
    if not data:
        return ""

    org = (organization or "").lower()
    q_tokens = _tokenize(ticket_text)

    scored: list[tuple[int, dict]] = []
    for e in data.get("entries", []):
        e_org = (e.get("organization") or "").lower()
        score = 0
        if org and e_org and (org in e_org or e_org in org):
            score += 5
        elif org and e_org:
            o1 = org.split("::")[0].strip()
            o2 = e_org.split("::")[0].strip()
            if o1 and o2 and (o1 in o2 or o2 in o1):
                score += 3

        e_text = " ".join(
            [
                e.get("subject") or "",
                " ".join(e.get("customer_public_messages") or [])[:1500],
            ]
        )
        overlap = len(q_tokens & _tokenize(e_text))
        score += min(overlap, 12)

        if score > 0:
            scored.append((score, e))

    scored.sort(key=lambda x: -x[0])
    picked = [e for _, e in scored[:limit]]

    lines: list[str] = []
    total = 0
    for e in picked:
        block_parts = [
            f"Ticket #{e.get('zendesk_id')} ({e.get('organization', '')}) — {e.get('subject', '')}",
        ]
        for i, rep in enumerate(e.get("agent_public_replies") or [], 1):
            block_parts.append(f"  Agent reply {i}: {_clip(rep, 900)}")
        for i, note in enumerate(e.get("internal_agent_notes") or [], 1):
            block_parts.append(f"  Internal note {i}: {_clip(note, 500)}")
        block = "\n".join(block_parts)
        if total + len(block) > max_chars:
            break
        lines.append(block)
        total += len(block) + 1

    if not lines:
        return ""

    return (
        "Past user-access tickets (reference for tone, steps, and solutions — adapt to the current case):\n"
        + "\n---\n".join(lines)
    )


# ---------------------------------------------------------------------------
# Cache helpers (useful for tests)
# ---------------------------------------------------------------------------


def clear_kb_cache() -> None:
    global _kb_cache
    _kb_cache = {"path": None, "mtime": None, "data": None}


def clear_playbook_cache() -> None:
    global _playbook_cache
    _playbook_cache = {"path": None, "mtime": None, "data": None}


# ---------------------------------------------------------------------------
# Public class
# ---------------------------------------------------------------------------


class PeriopContextProvider(BaseContextProvider):
    """Keyword-search context provider for the Periop product."""

    def __init__(self, kb_path: str, playbook_path: str) -> None:
        self.kb_path = kb_path
        self.playbook_path = playbook_path

    def get_context(self, ticket_text: str, organization: str | None = None) -> dict:
        """Return relevant KB context and playbook section for LLM prompts."""
        return {
            "relevant_tickets": _relevant_kb_context(ticket_text, organization, self.kb_path),
            "playbook": _playbook_prompt_section(self.playbook_path),
        }
