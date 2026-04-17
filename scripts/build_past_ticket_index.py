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
from concurrent.futures import ThreadPoolExecutor, as_completed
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


def _build_root_index(category_data: dict[str, dict]) -> dict:
    """Build the root doc_index.json with one entry per category.

    Args:
        category_data: Dict mapping category_id -> {"tickets": [{"llm": {...}}, ...]}.

    Returns:
        Dict matching the root doc_index.json schema.
    """
    categories = []
    for cat_id, data in sorted(category_data.items()):
        tickets = data.get("tickets") or []
        # Aggregate and deduplicate symptoms
        all_symptoms: list[str] = []
        seen: set[str] = set()
        for t in tickets:
            for s in (t.get("llm") or {}).get("symptoms") or []:
                sl = s.lower().strip()
                if sl not in seen:
                    seen.add(sl)
                    all_symptoms.append(s)
        categories.append({
            "id": cat_id,
            "title": CATEGORIES.get(cat_id, cat_id),
            "summary": CATEGORIES.get(cat_id, ""),
            "symptoms": all_symptoms[:20],  # cap at 20 to keep index prompt small
            "ticket_count": len(tickets),
        })
    return {
        "schema_version": 1,
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "categories": categories,
    }


def _summarize_ticket(client, model: str, entry: dict) -> dict | None:
    """Call LLM to classify and summarize a single ticket."""
    categories_str = ", ".join(CATEGORIES.keys())
    system_prompt = _CLASSIFY_SYSTEM_PROMPT.format(categories=categories_str)
    user_prompt = _build_ticket_prompt(entry)

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        timeout=30,
    )
    raw = response.choices[0].message.content
    return _parse_llm_ticket_result(raw)


def build_past_ticket_index(
    source_data: dict,
    output_dir: str,
    client,
    model: str,
) -> dict:
    """Process all tickets and write markdown files + indexes.

    Args:
        source_data: Parsed user_access_kb.json content.
        output_dir: Path to the past_tickets/ output folder.
        client: AzureOpenAI client instance.
        model: Model deployment name.

    Returns:
        Dict with processing stats.
    """
    out = Path(output_dir)
    entries = source_data.get("entries") or []

    # Group processed tickets by category
    by_category: dict[str, list[dict]] = {}
    ok_count = 0
    skip_count = 0

    def _process_one(entry):
        zid = entry.get("zendesk_id", "unknown")
        try:
            llm_result = _summarize_ticket(client, model, entry)
        except Exception as e:
            return ("skip", zid, str(e), entry, None)
        if llm_result is None:
            return ("skip", zid, "invalid LLM response", entry, None)
        return ("ok", zid, llm_result["category"], entry, llm_result)

    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(_process_one, e): e for e in entries}
        for future in as_completed(futures):
            status, zid, info, entry, llm_result = future.result()
            if status == "skip":
                print(f"  SKIPPED #{zid}: {info}", file=sys.stderr)
                skip_count += 1
            else:
                by_category.setdefault(info, []).append({
                    "zendesk_id": zid,
                    "entry": entry,
                    "llm": llm_result,
                })
                ok_count += 1
                print(f"  Processed #{zid} -> {info}", file=sys.stderr)

    # Write category subfolders, ticket .md files, and per-category indexes
    for cat_id, tickets in by_category.items():
        cat_dir = out / cat_id
        cat_dir.mkdir(parents=True, exist_ok=True)

        for t in tickets:
            md = _render_ticket_markdown(t["entry"], t["llm"])
            ticket_path = cat_dir / f"ticket_{t['zendesk_id']}.md"
            ticket_path.write_text(md, encoding="utf-8")

        cat_index = _build_category_index(cat_id, tickets)
        with open(cat_dir / "doc_index.json", "w", encoding="utf-8") as f:
            json.dump(cat_index, f, ensure_ascii=False, indent=2)

    # Write root index — wrap lists into the expected {"tickets": [...]} shape
    root_index = _build_root_index({cat: {"tickets": tix} for cat, tix in by_category.items()})
    with open(out / "doc_index.json", "w", encoding="utf-8") as f:
        json.dump(root_index, f, ensure_ascii=False, indent=2)

    return {"ok": ok_count, "skipped": skip_count, "categories": len(by_category)}


def main():
    parser = argparse.ArgumentParser(description="Build past_tickets/ index from user_access_kb.json")
    parser.add_argument(
        "--source",
        type=Path,
        default=ROOT / "data" / "knowledge" / "periop" / "user_access_kb.json",
        help="Path to source user_access_kb.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "data" / "knowledge" / "periop" / "past_tickets",
        help="Output directory for past_tickets/",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print stats without writing files")
    args = parser.parse_args()

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")

    from config import Config
    from openai import AzureOpenAI

    if not Config.NANO_API_KEY:
        print("GPT_5_4_NANO_API_KEY not set in .env", file=sys.stderr)
        sys.exit(1)

    client = AzureOpenAI(
        azure_endpoint=Config.AZURE_ENDPOINT,
        api_key=Config.NANO_API_KEY,
        api_version=Config.AZURE_API_VERSION,
    )

    with open(args.source, "r", encoding="utf-8") as f:
        source_data = json.load(f)

    print(f"Processing {len(source_data.get('entries', []))} tickets...", file=sys.stderr)

    if args.dry_run:
        print("Dry run — would process tickets to:", args.output_dir, file=sys.stderr)
        return

    stats = build_past_ticket_index(source_data, str(args.output_dir), client, Config.NANO_MODEL_NAME)
    print(
        f"Done: {stats['ok']} processed, {stats['skipped']} skipped, {stats['categories']} categories",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
