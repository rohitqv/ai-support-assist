import json
import re
from pathlib import Path


def _tokenize(text):
    if not text:
        return set()
    words = re.findall(r"[a-zA-Z0-9]{3,}", (text or "").lower())
    return set(words)


def _clip(text, max_len):
    if not text:
        return ""
    t = text.strip()
    if len(t) <= max_len:
        return t
    return t[: max_len - 3] + "..."


_cache = {"path": None, "mtime": None, "data": None}
_playbook_cache = {"path": None, "mtime": None, "data": None}


def load_user_access_kb(path):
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
    global _cache
    if _cache["path"] == str(p.resolve()) and _cache["mtime"] == mtime and _cache["data"] is not None:
        return _cache["data"]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    entries = data.get("entries")
    if not isinstance(entries, list):
        return None
    _cache = {"path": str(p.resolve()), "mtime": mtime, "data": data}
    return data


def clear_kb_cache():
    global _cache
    _cache = {"path": None, "mtime": None, "data": None}


def _load_playbook_json(path):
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


def clear_playbook_cache():
    global _playbook_cache
    _playbook_cache = {"path": None, "mtime": None, "data": None}


def playbook_prompt_section(playbook_path, max_chars=12000):
    """Return a compact playbook string for LLM system/user context, or empty string."""
    data = _load_playbook_json(playbook_path)
    if not data:
        return ""

    lines = []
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


def relevant_kb_context(ticket, kb_path, limit=5, max_chars=6000):
    """Return a string of past ticket resolutions for the LLM, or empty string."""
    data = load_user_access_kb(kb_path)
    if not data:
        return ""

    org = (ticket.get("organization") or "").lower()
    subject = ticket.get("subject") or ""
    desc = ticket.get("description") or ""
    extra = ""
    if ticket.get("comments"):
        for c in ticket["comments"][:3]:
            extra += " " + (c.get("body") or "")
    query_text = f"{subject} {desc} {extra}"
    q_tokens = _tokenize(query_text)

    scored = []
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

    lines = []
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
