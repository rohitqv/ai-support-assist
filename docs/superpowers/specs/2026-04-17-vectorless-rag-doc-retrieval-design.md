# Vectorless RAG for Investigation Doc Retrieval

**Date:** 2026-04-17
**Status:** Approved
**Goal:** Replace keyword/tag matching for investigation docs with LLM-driven semantic retrieval using a pre-built document index.

## Problem

The current system in `context.py` uses frontmatter-based keyword/tag matching (`_investigation_doc_matches()`) to decide which investigation docs to include in the LLM context. This approach:

1. **Misses relevant docs** when ticket language doesn't overlap with hardcoded keywords (e.g., "surgery time looks wrong" won't match a doc keyed on "case duration")
2. **Includes irrelevant docs** when keyword overlap is superficial, wasting context window budget

## Solution: LLM-Enriched Index + LLM Retrieval

Inspired by the [PageIndex](https://github.com/...) vectorless RAG approach: build a structured index with LLM-generated summaries, then use a fast/cheap LLM to select relevant docs at query time.

### Architecture

```
OFFLINE (run once, re-run when docs change)
  scripts/build_doc_index.py
    -> reads each .md in zendesk_docs/
    -> sends full content to LLM for summary + symptom generation
    -> writes zendesk_docs/doc_index.json

QUERY TIME (per ticket)
  context.py: _retrieve_relevant_docs()
    1. Load doc_index.json (mtime-cached)
    2. Build prompt: ticket text + index summaries (no full doc content)
    3. Call gpt-5.4-nano -> returns relevant doc IDs
    4. Load full .md content for matched doc IDs only
    5. Return formatted string for main LLM context
```

## Index Format

File: `data/knowledge/periop/zendesk_docs/doc_index.json`

Supersedes the existing `knowledge_map.json`. Richer per-article metadata enables semantic matching.

```json
{
  "schema_version": 2,
  "built_at": "2026-04-17T12:00:00Z",
  "model_used": "gpt-5.4-nano",
  "articles": [
    {
      "id": "timefinder_case_duration_case_length_estimation",
      "file": "timefinder_case_duration_case_length_estimation.md",
      "title": "Case Duration (Case Length Estimation)",
      "summary": "Covers how TimeFinder estimates surgery duration using wheels-in/wheels-out data, weekly CPT sync, why duration may show 0 minutes, and when to escalate inaccurate estimates to CES.",
      "symptoms": [
        "surgery time looks wrong",
        "duration shows zero",
        "case length not updating",
        "estimated time too long/short"
      ],
      "categories": ["timefinder"],
      "char_count": 4523
    }
  ]
}
```

Fields:
- **`id`**: Derived from filename (stem), used as stable identifier
- **`file`**: Filename for loading full content
- **`title`**: Human-readable title (from frontmatter or LLM-extracted)
- **`summary`**: 2-3 sentence LLM-generated description of what the doc covers and when it's useful
- **`symptoms`**: LLM-generated list of how a support ticket might describe problems this doc addresses (bridges vocabulary gap between ticket language and doc language)
- **`categories`**: Product categories the doc relates to (extracted from frontmatter or LLM-inferred)
- **`char_count`**: Character count of full doc content, for context budget tracking

## Index Builder Script

File: `scripts/build_doc_index.py`

Reads all `.md` files from `zendesk_docs/`, sends each to the LLM with a prompt like:

```
You are building a search index for support documentation.
Given the document below, produce JSON with:
- "title": short descriptive title
- "summary": 2-3 sentences on what this doc covers and when a support agent should consult it
- "symptoms": list of 5-8 phrases a customer might use in a support ticket that this doc would help resolve
- "categories": list of product categories (e.g., "timefinder", "user_access", "ato")

Document:
{full markdown content}
```

Preserves existing frontmatter fields where available (title from frontmatter takes precedence over LLM-generated).

Uses the same Azure OpenAI credentials already in `.env`. Model: `gpt-5.4-nano` (cheap, sufficient for summarization).

## Retrieval at Query Time

### New function: `_retrieve_relevant_docs()`

Replaces `_load_investigation_docs()` as the primary retrieval path in `context.py`.

**Retrieval prompt** (sent to gpt-5.4-nano):

```
System:
You select which support documents are relevant to a Zendesk support ticket.
Return JSON: {"relevant_doc_ids": ["id1", "id2"]}
Rules:
- Include only docs that would genuinely help investigate or resolve the ticket.
- Return an empty list if no documents are relevant.
- Err on the side of inclusion when uncertain — missing a relevant doc is worse than including an extra one.

User:
## Ticket
Subject: {subject}
Organization: {organization}
Tags: {tags}
Description: {description, truncated to 3000 chars}

## Available Documents
{for each article in index:}
ID: {id}
Title: {title}
Summary: {summary}
Symptoms: {symptoms joined by ", "}
```

After receiving the response, load full `.md` content for each returned doc ID and format as the existing `## Investigation Documentation` block.

### Context budget

Track `char_count` from the index. If total selected doc content exceeds `max_chars` (16,000), prioritize docs in the order the LLM returned them (assumed relevance-ranked) and truncate.

## Config Changes

File: `config.py`

Add nano model configuration:

```python
NANO_ENDPOINT = os.getenv("azure_endpoint")  # same endpoint
NANO_API_KEY = os.getenv("GPT_5_4_NANO_API_KEY")
NANO_API_VERSION = os.getenv("api_version")
NANO_MODEL_NAME = os.getenv("MODEL_NAME", "gpt-5.4-nano")
```

## Integration Points

### `context.py` changes

- Add `_doc_index_cache` (same mtime-based caching pattern as `_kb_cache`)
- Add `_retrieve_relevant_docs(docs_path, ticket_text, ticket, nano_client, max_chars)` function
- `PeriopContextProvider.__init__()` accepts optional nano client config
- `get_context()` calls `_retrieve_relevant_docs()` instead of `_load_investigation_docs()`

### `orchestrator.py` changes

- `_get_context_provider()` passes nano config to `PeriopContextProvider`
- No other changes needed; the context dict shape (`investigation_docs` key) stays the same

### `responder.py` changes

None. The `ResponseDrafter` class is already generic. A second instance can be created for the nano model, or the nano call can be made directly in `context.py` using the `openai` client.

## Fallback Strategy

If the nano LLM call fails (timeout, API error, malformed response):
1. Log the error
2. Fall back to the existing `_load_investigation_docs()` with keyword/tag matching
3. No user-visible degradation

The existing frontmatter in `.md` files and the `_investigation_doc_matches()` function are preserved as the fallback path.

## What Changes vs. What Stays

| Component | Change |
|---|---|
| `scripts/build_doc_index.py` | New file |
| `zendesk_docs/doc_index.json` | New file (generated) |
| `context.py` | Add `_retrieve_relevant_docs()`, modify `get_context()` |
| `config.py` | Add nano model config vars |
| `orchestrator.py` | Pass nano config to context provider |
| `responder.py` | No changes |
| `knowledge_map.json` | Kept for reference, no longer used at runtime |
| Frontmatter in `.md` files | Kept for fallback path |
| `_load_investigation_docs()` | Kept as fallback, no longer primary |
| `_investigation_doc_matches()` | Kept as fallback, no longer primary |

## Testing

- Unit test for `_retrieve_relevant_docs()` with mocked nano response
- Integration test: run the index builder on actual docs, verify index structure
- Manual test: compare retrieval results (old keyword vs. new LLM) on a set of real tickets
