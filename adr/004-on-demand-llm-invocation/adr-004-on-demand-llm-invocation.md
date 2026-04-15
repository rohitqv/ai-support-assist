# ADR-004: On-Demand LLM Invocation vs Batch Processing

status: accepted

## Context
The original standalone dashboard design used a **two-phase LLM workflow**:

1. **Batch classification on fetch**: When the agent clicked "Fetch Tickets," the backend pulled all tickets updated in the last 48 hours from Zendesk, then batch-classified them (up to 20 per LLM call) into Tier 1/Tier 2 with issue types. This ran proactively on all fetched tickets.

2. **On-demand response drafting**: When the agent clicked a specific ticket, the backend generated an AI-drafted response and suggested steps for that single ticket.

With the move to a Zendesk sidebar app (ADR-001), agents no longer browse a ticket list in our app — they browse tickets in Zendesk itself. The app only activates when an agent opens a specific ticket and clicks QAssist. This changes the LLM invocation pattern fundamentally.

Key constraints:
- LLM calls cost money (Azure OpenAI token usage) and take 2-5 seconds per call
- Most tickets may never be viewed in QAssist — batch-classifying all of them wastes tokens
- The sidebar app context is always a single ticket
- Agents expect results within a few seconds of clicking the app

## Options Considered

- **Option 1: Keep batch classification + on-demand drafting** — Run a background job or webhook to classify all new tickets, then only draft responses on demand. Rejected because: (a) batch classification is wasted on tickets never viewed in QAssist, (b) requires a background scheduler or webhook infrastructure, (c) adds operational complexity for marginal benefit.

- **Option 2: Zendesk webhook triggers LLM on ticket creation** — Set up a Zendesk trigger/webhook that calls the API on every new ticket. Rejected because: (a) processes tickets that may never need QAssist, (b) requires webhook infrastructure and retry logic, (c) higher LLM cost from processing all tickets.

- **Option 3: On-demand everything (classify + draft) per ticket click** — When the agent clicks QAssist, run both classification and response drafting in a single LLM call for that one ticket. Selected as the simplest, most cost-efficient approach.

## Decision
Adopt a **fully on-demand, single-ticket LLM invocation pattern**: both classification and response drafting happen in one flow when the agent clicks QAssist.

**What was selected:**

When the sidebar app loads for a ticket:
1. Iframe reads `ticket.id` from ZAF SDK
2. Calls `GET /api/tickets/by-zendesk/{zendesk_id}`
3. Backend checks SQLite cache:
   - **Cache hit**: Return cached classification + AI response immediately (< 100ms)
   - **Cache miss**: Fetch ticket from Zendesk API → classify + draft response via Azure OpenAI → cache in SQLite → return
4. Sidebar renders the results

**Single combined LLM call:**
Instead of separate classification and drafting calls, the responder prompt is updated to return classification (tier, issue type, summary) AND the drafted response + suggested steps in one LLM call. This reduces latency from ~2 calls to ~1 call per uncached ticket.

**Why it was selected:**
- **Cost efficient**: Only tickets that agents actually look at in QAssist incur LLM costs — no wasted processing
- **Simpler architecture**: No batch jobs, no schedulers, no webhooks — the API is purely request-driven
- **Faster perceived latency**: One LLM call instead of two
- **Natural for sidebar model**: The sidebar activates per-ticket, so per-ticket processing is the natural fit

**Implementation constraints:**
- First load for an uncached ticket takes 3-6 seconds (Zendesk API fetch + LLM call) — the sidebar should show a loading state
- The combined prompt must be carefully designed to return both classification and response in a single structured JSON response
- Cache invalidation: if a ticket is updated in Zendesk after initial caching, the agent can click "Refresh" to regenerate

**Alignment with architectural principles:**
- Pay for what you use — don't pre-process data that may never be consumed
- Keep the system request-driven and stateless where possible

## Consequences

- **Expected benefit**: Significant reduction in LLM costs — only tickets viewed in QAssist are processed, vs. all tickets in the last 48 hours
- **Expected benefit**: Simplified backend — remove batch classification endpoint (`/api/tickets/fetch`), `fetch_log` table, and incremental sync logic
- **Expected benefit**: Single LLM call per ticket reduces average latency by ~40-50%
- **Trade-off**: No pre-computed ticket overview (tier counts, issue type distribution) — would need separate analytics if needed later
- **Trade-off**: First-time load for uncached tickets is slower (3-6s) vs. pre-classified tickets that only needed the drafting call
- **Operational risk**: If Azure OpenAI has latency spikes, agents experience delays in the sidebar — consider adding a timeout with graceful degradation
- **Additional complexity**: The combined LLM prompt is more complex than separate classification and drafting prompts — needs careful testing to ensure output quality

---

### Additional Context
- Components that can be removed or simplified:
  - `POST /api/tickets/fetch` bulk endpoint (no longer needed)
  - `fetch_log` database table (no periodic syncing)
  - Batch classification logic in `classifier.py` (replaced by per-ticket classification in responder)
  - Standalone frontend files (`static/index.html`, `static/css/`, `static/js/`)
- The `ai_responses` table in SQLite remains valuable as the response cache
- The `tickets` table can be simplified — it now serves as a ticket metadata cache, not a browsable list
- Related: ADR-001 (Zendesk sidebar app decision that drives this change)
