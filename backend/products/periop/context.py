"""Periop context provider — keyword search over JSON knowledge base and playbook.

Moved from backend/shared/knowledge_base.py.  All logic is preserved;
the public surface is now PeriopContextProvider.get_context().
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from backend.products.base import BaseContextProvider

_logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level caches (one per JSON file)
# ---------------------------------------------------------------------------

_kb_cache: dict = {"path": None, "mtime": None, "data": None}
_playbook_cache: dict = {"path": None, "mtime": None, "data": None}
_doc_index_cache: dict = {"path": None, "mtime": None, "data": None}
_past_tickets_root_cache: dict = {"path": None, "mtime": None, "data": None}
_past_tickets_cat_cache: dict[str, dict] = {}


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


def _load_doc_index(docs_path: str | None) -> dict | None:
    """Load doc_index.json from the docs folder. Returns None if missing/invalid.

    Uses mtime-based caching identical to _load_kb_json / _load_playbook_json.
    """
    if not docs_path:
        return None
    p = Path(docs_path) / "doc_index.json"
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _doc_index_cache
    if (
        _doc_index_cache["path"] == str(p.resolve())
        and _doc_index_cache["mtime"] == mtime
        and _doc_index_cache["data"] is not None
    ):
        return _doc_index_cache["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data.get("articles"), list):
        return None
    _doc_index_cache = {"path": str(p.resolve()), "mtime": mtime, "data": data}
    return data


_RETRIEVAL_SYSTEM_PROMPT = """\
You select which support documents are relevant to a Zendesk support ticket.
Return JSON: {"relevant_doc_ids": ["id1", "id2"]}
Rules:
- Include only docs that would genuinely help investigate or resolve the ticket.
- Return an empty list if no documents are relevant.
- Err on the side of inclusion when uncertain — missing a relevant doc is worse than including an extra one."""

_MAX_TICKET_CHARS_FOR_RETRIEVAL = 3000


def _build_retrieval_user_prompt(ticket_text: str, ticket: dict | None, articles: list[dict]) -> str:
    """Build the user message for the nano retrieval call."""
    subject = (ticket or {}).get("subject", "")
    organization = (ticket or {}).get("organization", "")
    tags = ", ".join((ticket or {}).get("tags") or [])

    lines = [
        "## Ticket",
        f"Subject: {subject}",
        f"Organization: {organization}",
        f"Tags: {tags}",
        f"Description:\n{ticket_text[:_MAX_TICKET_CHARS_FOR_RETRIEVAL]}",
        "",
        "## Available Documents",
    ]
    for a in articles:
        symptoms = ", ".join(a.get("symptoms") or [])
        lines.append(f"ID: {a['id']}")
        lines.append(f"Title: {a['title']}")
        lines.append(f"Summary: {a['summary']}")
        lines.append(f"Symptoms: {symptoms}")
        lines.append("")
    return "\n".join(lines)


def _retrieve_relevant_docs(
    docs_path: str | None,
    ticket_text: str,
    ticket: dict | None,
    nano_client,
    nano_model: str,
    max_chars: int = 16000,
) -> str:
    """Retrieve relevant investigation docs using LLM-driven semantic matching.

    1. Load doc_index.json (cached).
    2. Ask nano model which docs are relevant to the ticket.
    3. Load full .md content for matched doc IDs.
    4. On any failure, fall back to _load_investigation_docs().

    Returns formatted string identical in shape to _load_investigation_docs().
    """
    if not docs_path:
        return ""

    index = _load_doc_index(docs_path)

    # Fallback: no index -> use legacy keyword matching
    if index is None:
        return _load_investigation_docs(docs_path, ticket=ticket, ticket_text=ticket_text, max_chars=max_chars)

    articles = index.get("articles") or []
    if not articles:
        return ""

    # Build lookup: id -> article
    articles_by_id = {a["id"]: a for a in articles}

    try:
        user_prompt = _build_retrieval_user_prompt(ticket_text, ticket, articles)
        response = nano_client.chat.completions.create(
            model=nano_model,
            messages=[
                {"role": "system", "content": _RETRIEVAL_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        parsed = json.loads(content)
        doc_ids = parsed.get("relevant_doc_ids") or []
    except Exception:
        _logger.warning("Nano retrieval failed, falling back to keyword matching", exc_info=True)
        return _load_investigation_docs(docs_path, ticket=ticket, ticket_text=ticket_text, max_chars=max_chars)

    if not doc_ids:
        return ""

    # Load full content for each matched doc, respecting char budget
    p = Path(docs_path)
    parts: list[str] = []
    total = 0
    for doc_id in doc_ids:
        article = articles_by_id.get(doc_id)
        if not article:
            continue
        fp = p / article["file"]
        try:
            raw = fp.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not raw:
            continue
        _, body = _parse_simple_frontmatter(raw)
        if not body:
            continue
        block = f"--- {fp.stem} ---\n{body}\n"
        if total + len(block) > max_chars:
            break
        parts.append(block)
        total += len(block)

    if not parts:
        return ""
    return "## Investigation Documentation\n\n" + "\n".join(parts)


_STAGE1_SYSTEM_PROMPT = """\
You select which past-ticket categories are relevant to a Zendesk support ticket.
Return JSON: {"relevant_category_ids": ["id1", "id2"]}
Rules:
- Include only categories that contain tickets similar to the incoming one.
- Return an empty list if no categories match.
- Err on inclusion when uncertain."""

_STAGE2_SYSTEM_PROMPT = """\
You select which specific past tickets are most relevant to a Zendesk support ticket.
Return JSON: {"relevant_ticket_ids": ["id1", "id2"]}
Rules:
- Pick up to 3 tickets that best match the incoming ticket's problem.
- Prefer tickets from the same organization when available.
- Return an empty list if none are relevant."""


def _load_past_tickets_root_index(past_tickets_path: str) -> dict | None:
    """Load the root doc_index.json from past_tickets/."""
    p = Path(past_tickets_path) / "doc_index.json"
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _past_tickets_root_cache
    if (
        _past_tickets_root_cache["path"] == str(p.resolve())
        and _past_tickets_root_cache["mtime"] == mtime
        and _past_tickets_root_cache["data"] is not None
    ):
        return _past_tickets_root_cache["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data.get("categories"), list):
        return None
    _past_tickets_root_cache = {"path": str(p.resolve()), "mtime": mtime, "data": data}
    return data


def _load_past_tickets_category_index(past_tickets_path: str, category_id: str) -> dict | None:
    """Load a per-category doc_index.json from past_tickets/{category_id}/."""
    p = Path(past_tickets_path) / category_id / "doc_index.json"
    if not p.is_file():
        return None
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    global _past_tickets_cat_cache
    cache_key = str(p.resolve())
    cached = _past_tickets_cat_cache.get(cache_key)
    if cached and cached["mtime"] == mtime and cached["data"] is not None:
        return cached["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    _past_tickets_cat_cache[cache_key] = {"mtime": mtime, "data": data}
    return data


def _build_stage1_user_prompt(ticket_text: str, ticket: dict | None, categories: list[dict]) -> str:
    """Build user message for stage 1 (category selection)."""
    subject = (ticket or {}).get("subject", "")
    organization = (ticket or {}).get("organization", "")
    tags = ", ".join((ticket or {}).get("tags") or [])
    lines = [
        "## Ticket",
        f"Subject: {subject}",
        f"Organization: {organization}",
        f"Tags: {tags}",
        f"Description:\n{ticket_text[:_MAX_TICKET_CHARS_FOR_RETRIEVAL]}",
        "",
        "## Available Categories",
    ]
    for c in categories:
        symptoms = ", ".join(c.get("symptoms") or [])
        lines.append(f"ID: {c['id']}")
        lines.append(f"Title: {c['title']}")
        lines.append(f"Summary: {c['summary']}")
        lines.append(f"Symptoms: {symptoms}")
        lines.append(f"Ticket count: {c.get('ticket_count', 0)}")
        lines.append("")
    return "\n".join(lines)


def _build_stage2_user_prompt(ticket_text: str, ticket: dict | None, tickets: list[dict]) -> str:
    """Build user message for stage 2 (ticket selection within a category)."""
    subject = (ticket or {}).get("subject", "")
    organization = (ticket or {}).get("organization", "")
    lines = [
        "## Ticket",
        f"Subject: {subject}",
        f"Organization: {organization}",
        f"Description:\n{ticket_text[:_MAX_TICKET_CHARS_FOR_RETRIEVAL]}",
        "",
        "## Available Past Tickets",
    ]
    for t in tickets:
        symptoms = ", ".join(t.get("symptoms") or [])
        lines.append(f"ID: {t['id']}")
        lines.append(f"Title: {t['title']}")
        lines.append(f"Summary: {t['summary']}")
        lines.append(f"Symptoms: {symptoms}")
        lines.append("")
    return "\n".join(lines)


def _retrieve_past_ticket_examples(
    past_tickets_path: str | None,
    ticket_text: str,
    ticket: dict | None,
    nano_client,
    nano_model: str,
    max_chars: int = 8000,
) -> tuple[str, list[dict]]:
    """Retrieve relevant past ticket examples using two-stage LLM-driven matching.

    Stage 1: Select relevant categories from root doc_index.json.
    Stage 2: For each matched category, select specific tickets.

    Returns (formatted_examples, ticket_references).
    """
    if not past_tickets_path:
        return "", []

    root_index = _load_past_tickets_root_index(past_tickets_path)
    if root_index is None:
        return "", []

    categories = root_index.get("categories") or []
    if not categories:
        return "", []

    # Stage 1: category selection
    try:
        stage1_prompt = _build_stage1_user_prompt(ticket_text, ticket, categories)
        response = nano_client.chat.completions.create(
            model=nano_model,
            messages=[
                {"role": "system", "content": _STAGE1_SYSTEM_PROMPT},
                {"role": "user", "content": stage1_prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        parsed = json.loads(content)
        category_ids = parsed.get("relevant_category_ids") or []
    except Exception:
        _logger.warning("Past ticket stage-1 retrieval failed", exc_info=True)
        return "", []

    if not category_ids:
        return "", []

    # Stage 2: ticket selection within each matched category
    all_ticket_ids: list[tuple[str, str]] = []  # (category_id, ticket_id)
    for cat_id in category_ids:
        cat_index = _load_past_tickets_category_index(past_tickets_path, cat_id)
        if not cat_index:
            continue
        cat_tickets = cat_index.get("tickets") or []
        if not cat_tickets:
            continue
        try:
            stage2_prompt = _build_stage2_user_prompt(ticket_text, ticket, cat_tickets)
            response = nano_client.chat.completions.create(
                model=nano_model,
                messages=[
                    {"role": "system", "content": _STAGE2_SYSTEM_PROMPT},
                    {"role": "user", "content": stage2_prompt},
                ],
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content
            parsed = json.loads(content)
            ticket_ids = parsed.get("relevant_ticket_ids") or []
        except Exception:
            _logger.warning("Past ticket stage-2 retrieval failed for %s", cat_id, exc_info=True)
            continue
        for tid in ticket_ids:
            all_ticket_ids.append((cat_id, tid))

    if not all_ticket_ids:
        return "", []

    # Load full markdown for matched tickets
    p = Path(past_tickets_path)
    parts: list[str] = []
    refs: list[dict] = []
    total = 0

    # Build lookup: category_id -> {ticket_id: ticket_entry}
    ticket_lookups: dict[str, dict[str, dict]] = {}
    for cat_id, tid in all_ticket_ids:
        if cat_id not in ticket_lookups:
            cat_index = _load_past_tickets_category_index(past_tickets_path, cat_id)
            if cat_index:
                ticket_lookups[cat_id] = {t["id"]: t for t in (cat_index.get("tickets") or [])}
        lookup = ticket_lookups.get(cat_id, {})
        ticket_entry = lookup.get(tid)
        if not ticket_entry:
            continue
        fp = p / cat_id / ticket_entry["file"]
        try:
            raw = fp.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not raw:
            continue
        _, body = _parse_simple_frontmatter(raw)
        if not body:
            continue
        block = f"--- {fp.stem} ---\n{body}\n"
        if total + len(block) > max_chars:
            break
        parts.append(block)
        total += len(block)
        # Extract zendesk_id from ticket_entry id (ticket_XXXXX -> XXXXX)
        zid = tid.replace("ticket_", "") if tid.startswith("ticket_") else tid
        refs.append({
            "zendesk_id": zid,
            "zendesk_url": f"https://analyticsmd.zendesk.com/agent/tickets/{zid}",
            "subject": ticket_entry.get("title", ""),
            "organization": "",
        })

    if not parts:
        return "", []
    formatted = "## Past Ticket Examples\n\nUse these past resolutions to inform your approach and tone. Adapt — do not copy verbatim.\n\n" + "\n".join(parts)
    return formatted, refs


def _playbook_prompt_section(playbook_path: str | None, max_chars: int = 24000) -> str:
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


def _parse_simple_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    """Parse a leading --- ... --- YAML-like block; return (metadata, body).

    If the file does not start with a valid frontmatter fence, returns ({}, raw).
    """
    s = raw.strip()
    if not s.startswith("---"):
        return {}, raw
    lines = s.splitlines()
    if lines[0].strip() != "---":
        return {}, raw
    meta: dict[str, str] = {}
    end_idx: int | None = None
    for i in range(1, len(lines)):
        line = lines[i]
        if line.strip() == "---":
            end_idx = i
            break
        if ":" in line:
            key, _, val = line.partition(":")
            k = key.strip()
            if k:
                meta[k] = val.strip()
    if end_idx is None:
        return {}, raw
    body = "\n".join(lines[end_idx + 1 :]).strip()
    return meta, body


def _investigation_doc_matches(meta: dict[str, str], ticket: dict | None, ticket_text: str) -> bool:
    """Whether a doc with metadata should be included for this ticket (pre-LLM gate)."""
    scope = (meta.get("zendesk_doc_scope") or "always").strip().lower()
    if scope != "conditional":
        return True

    tag_sub = (meta.get("zendesk_doc_match_tag_substring") or "").lower()
    text_any_raw = meta.get("zendesk_doc_match_text_any") or ""
    tags_lower = [t.lower() for t in (ticket.get("tags") or [])] if ticket else []
    text_lower = (ticket_text or "").lower()

    tag_ok = bool(tag_sub) and any(tag_sub in t for t in tags_lower)
    phrases = [p.strip().lower() for p in text_any_raw.split("|") if p.strip()]
    text_ok = bool(phrases) and any(p in text_lower for p in phrases)

    if tag_sub and not text_any_raw.strip():
        return tag_ok
    if text_any_raw.strip() and not tag_sub:
        return text_ok
    if tag_sub and text_any_raw.strip():
        return tag_ok or text_ok
    return False


def _investigation_doc_preamble(meta: dict[str, str]) -> str:
    """Optional line explaining which classification a gated doc is for."""
    cat = meta.get("zendesk_doc_target_category")
    tier = meta.get("zendesk_doc_target_tier")
    issue = meta.get("zendesk_doc_target_issue_type")
    if not any((cat, tier, issue)):
        return ""
    parts: list[str] = []
    if cat:
        parts.append(f'category "{cat}"')
    if tier:
        parts.append(f"tier {tier}")
    if issue:
        parts.append(f'issue type "{issue}"')
    return (
        "Target classification: "
        + ", ".join(parts)
        + ". If your final classification matches, prioritize this document in suggested_steps "
        "(and adapt customer-facing guidance into the reply when appropriate).\n\n"
    )


def _load_investigation_docs(
    docs_path: str | None,
    ticket: dict | None = None,
    ticket_text: str = "",
    max_chars: int = 16000,
) -> str:
    """Load .md and .txt files from the investigation docs folder.

    Files may start with frontmatter (see zendesk_docs conventions). Documents with
    zendesk_doc_scope: conditional are included only when tag/text signals match.

    Returns a single string with all selected docs concatenated, or empty string.
    """
    if not docs_path:
        return ""
    p = Path(docs_path)
    if not p.is_dir():
        return ""

    parts: list[str] = []
    total = 0
    for fp in sorted(p.iterdir()):
        if fp.suffix.lower() not in (".md", ".txt"):
            continue
        try:
            raw = fp.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not raw:
            continue
        meta, body = _parse_simple_frontmatter(raw)
        if not body:
            continue
        if not _investigation_doc_matches(meta, ticket, ticket_text):
            continue
        preamble = _investigation_doc_preamble(meta)
        block = f"--- {fp.stem} ---\n{preamble}{body}\n"
        if total + len(block) > max_chars:
            break
        parts.append(block)
        total += len(block)

    if not parts:
        return ""
    return "## Investigation Documentation\n\n" + "\n".join(parts)


def _relevant_kb_context(
    ticket_text: str,
    organization: str | None,
    kb_path: str | None,
    limit: int = 5,
    max_chars: int = 12000,
) -> tuple[str, list[dict]]:
    """Return (formatted_string, list_of_references) for matched KB entries."""
    data = _load_kb_json(kb_path)
    if not data:
        return "", []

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
                " ".join(e.get("customer_public_messages") or [])[:3000],
            ]
        )
        overlap = len(q_tokens & _tokenize(e_text))
        score += min(overlap, 12)

        if score > 0:
            scored.append((score, e))

    scored.sort(key=lambda x: -x[0])
    picked = [e for _, e in scored[:limit]]

    kb_references = [
        {
            "zendesk_id": e.get("zendesk_id", ""),
            "zendesk_url": e.get("zendesk_url", ""),
            "subject": e.get("subject", ""),
            "organization": e.get("organization", ""),
        }
        for e in picked
    ]

    lines: list[str] = []
    total = 0
    for e in picked:
        block_parts = [
            f"Ticket #{e.get('zendesk_id')} ({e.get('organization', '')}) — {e.get('subject', '')}",
        ]
        for i, rep in enumerate(e.get("agent_public_replies") or [], 1):
            block_parts.append(f"  Agent reply {i}: {_clip(rep, 1500)}")
        for i, note in enumerate(e.get("internal_agent_notes") or [], 1):
            block_parts.append(f"  Internal note {i}: {_clip(note, 900)}")
        block = "\n".join(block_parts)
        if total + len(block) > max_chars:
            break
        lines.append(block)
        total += len(block) + 1

    formatted = ""
    if lines:
        formatted = (
            "Past user-access tickets (reference for tone, steps, and solutions — adapt to the current case):\n"
            + "\n---\n".join(lines)
        )

    return formatted, kb_references


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Public class
# ---------------------------------------------------------------------------


class PeriopContextProvider(BaseContextProvider):
    """Context provider for the Periop product with optional LLM-driven doc retrieval."""

    def __init__(
        self,
        kb_path: str,
        playbook_path: str,
        docs_path: str | None = None,
        past_tickets_path: str | None = None,
        nano_client=None,
        nano_model: str = "gpt-5.4-nano",
    ) -> None:
        self.kb_path = kb_path
        self.playbook_path = playbook_path
        self.docs_path = docs_path
        self.past_tickets_path = past_tickets_path
        self.nano_client = nano_client
        self.nano_model = nano_model

    def get_context(
        self,
        ticket_text: str,
        organization: str | None = None,
        ticket: dict | None = None,
    ) -> dict:
        """Return relevant context for LLM prompts.

        Returns dict with: relevant_tickets (deprecated, empty), playbook,
        investigation_docs, past_ticket_examples, kb_references.
        """
        if self.nano_client:
            investigation_docs = _retrieve_relevant_docs(
                self.docs_path,
                ticket_text=ticket_text,
                ticket=ticket,
                nano_client=self.nano_client,
                nano_model=self.nano_model,
            )
        else:
            investigation_docs = _load_investigation_docs(
                self.docs_path, ticket=ticket, ticket_text=ticket_text
            )

        # Two-stage past ticket retrieval (replaces old keyword matching)
        past_ticket_text = ""
        past_ticket_refs: list[dict] = []
        if self.nano_client and self.past_tickets_path:
            past_ticket_text, past_ticket_refs = _retrieve_past_ticket_examples(
                self.past_tickets_path,
                ticket_text=ticket_text,
                ticket=ticket,
                nano_client=self.nano_client,
                nano_model=self.nano_model,
            )
        elif not self.past_tickets_path:
            # Legacy fallback: use old keyword matching if past_tickets not configured
            relevant_text, past_ticket_refs = _relevant_kb_context(
                ticket_text, organization, self.kb_path
            )
            past_ticket_text = relevant_text

        return {
            "relevant_tickets": "",  # deprecated
            "playbook": _playbook_prompt_section(self.playbook_path),
            "investigation_docs": investigation_docs,
            "past_ticket_examples": past_ticket_text,
            "kb_references": past_ticket_refs,
        }
