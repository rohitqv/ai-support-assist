#!/usr/bin/env python3
"""Build doc_index.json -- LLM-enriched index for vectorless RAG retrieval.

Reads all .md files from the zendesk_docs folder, sends each to the LLM
for summary + symptom generation, and writes doc_index.json.

Usage:
  python scripts/build_doc_index.py
  python scripts/build_doc_index.py --docs-dir path/to/docs
  python scripts/build_doc_index.py --dry-run  # print index to stdout
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_INDEX_PROMPT = """\
You are building a search index for support documentation used by a healthcare IT support team.

Given the document below, produce JSON with exactly these keys:
- "title": short descriptive title (under 80 chars)
- "summary": 2-3 sentences on what this doc covers and when a support agent should consult it
- "symptoms": list of 5-8 phrases a customer might use in a support ticket that this doc would help resolve (use natural customer language, not technical jargon)
- "categories": list of product categories this doc relates to (e.g. "timefinder", "user_access", "ato", "insights", "email_nudges", "anytime_block_release", "activity_center", "writebacks")

Return ONLY valid JSON, no markdown fencing."""


def _parse_simple_frontmatter(raw: str) -> tuple[dict[str, str], str]:
    """Parse a leading --- ... --- YAML-like block; return (metadata, body)."""
    s = raw.strip()
    if not s.startswith("---"):
        return {}, raw
    lines = s.splitlines()
    if lines[0].strip() != "---":
        return {}, raw
    meta: dict[str, str] = {}
    end_idx = None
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


def _summarize_doc(client, model: str, content: str) -> dict:
    """Call LLM to generate summary, symptoms, and categories for a doc."""
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": _INDEX_PROMPT},
            {"role": "user", "content": content},
        ],
        response_format={"type": "json_object"},
    )
    raw = response.choices[0].message.content
    return json.loads(raw)


def build_index(docs_dir: str, client, model: str) -> dict:
    """Build the doc index from all .md files in docs_dir.

    Args:
        docs_dir: Path to the zendesk_docs folder.
        client: AzureOpenAI client instance.
        model: Model deployment name.

    Returns:
        Dict matching the doc_index.json schema.
    """
    p = Path(docs_dir)
    articles = []

    for fp in sorted(p.iterdir()):
        if fp.suffix.lower() != ".md" or fp.name.lower() == "readme.md":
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

        try:
            llm_result = _summarize_doc(client, model, body)
        except Exception as e:
            print(f"  SKIPPED: {fp.name} — {e}", file=sys.stderr)
            continue

        # Merge frontmatter category into LLM-generated categories
        categories = list(set(llm_result.get("categories") or []))
        fm_category = meta.get("zendesk_doc_target_category")
        if fm_category and fm_category not in categories:
            categories.append(fm_category)

        article = {
            "id": fp.stem,
            "file": fp.name,
            "title": llm_result.get("title") or fp.stem.replace("_", " ").title(),
            "summary": llm_result.get("summary", ""),
            "symptoms": llm_result.get("symptoms") or [],
            "categories": categories,
            "char_count": len(body),
        }
        articles.append(article)
        print(f"  Indexed: {fp.name} ({len(body)} chars)", file=sys.stderr)

    return {
        "schema_version": 2,
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model_used": model,
        "articles": articles,
    }


def main():
    parser = argparse.ArgumentParser(description="Build doc_index.json for vectorless RAG")
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=ROOT / "data" / "knowledge" / "periop" / "zendesk_docs",
        help="Path to zendesk_docs folder",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print index to stdout instead of writing file")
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

    print(f"Building index from {args.docs_dir} ...", file=sys.stderr)
    index = build_index(str(args.docs_dir), client, Config.NANO_MODEL_NAME)

    if args.dry_run:
        print(json.dumps(index, indent=2))
    else:
        out_path = args.docs_dir / "doc_index.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=2)
        print(
            f"Wrote {len(index['articles'])} articles to {out_path}",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
