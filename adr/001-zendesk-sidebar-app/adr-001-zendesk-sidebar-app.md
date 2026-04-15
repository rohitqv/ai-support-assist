# ADR-001: Zendesk Sidebar App vs Standalone Dashboard

status: accepted

## Context
The AI Support Assistant was originally designed as a standalone Flask web dashboard that fetched tickets from Zendesk in batch, classified them via LLM, and presented them in a custom UI with filtering, search, and a detail panel showing AI-drafted responses.

During development, the team reconsidered the delivery model. Support agents already work inside Zendesk Support all day — requiring them to context-switch to a separate web app introduces friction, duplicates the ticket browsing experience Zendesk already provides, and adds authentication and hosting overhead.

Zendesk's Apps Framework (ZAF) v2 supports **ticket sidebar apps** — iframe-based panels that appear in the right side of the ticket view (the same area where Jira, Opsgenie, and other apps appear). This provides a natural integration point.

Key constraints:
- Agents already use Zendesk as their primary workspace
- Jira and Opsgenie apps are already installed in the sidebar panel
- Admin access to the Zendesk portal is available
- The core AI logic (classification, response drafting, knowledge base) is already built in the Flask backend

## Options Considered

- **Option 1: Standalone Flask Dashboard** — Full custom web app with ticket list, filters, and detail panel. Rejected because it duplicates Zendesk's ticket browsing, requires separate auth, and forces agents to context-switch between two tools.

- **Option 2: Zendesk Marketplace App** — Public marketplace listing with Zendesk review process. Rejected because this is an internal tool for Qventus support — no need for public distribution, and the review process adds unnecessary delay.

- **Option 3: Zendesk Sidebar App (Private)** — ZAF v2 private app deployed to the ticket sidebar. Selected as the best option — embeds directly in the agent workflow, no separate auth, minimal frontend to maintain, and the backend API already supports the required endpoint.

- **Option 4: Browser Extension** — Chrome extension that overlays AI insights on Zendesk pages. Rejected due to fragility (breaks on Zendesk UI changes), per-agent installation burden, and inability to use Zendesk's official SDK.

## Decision
Build QAssist as a **Zendesk Apps Framework (ZAF) v2 private sidebar app** that appears in the ticket sidebar panel alongside Jira and Opsgenie.

**What was selected:**
- A lightweight iframe-based sidebar app (`assets/iframe.html`) using the ZAF SDK
- The app reads `ticket.id` from Zendesk context and calls the Flask backend API
- The Flask backend remains the AI engine — it fetches ticket data, runs classification + response drafting via Azure OpenAI, and returns results
- Responses are cached in SQLite to avoid redundant LLM calls

**Why it was selected:**
- Zero context-switching for agents — AI insights appear right where they work
- Zendesk handles authentication — no separate login system needed
- The standalone dashboard's ticket list, filters, and search are unnecessary — Zendesk already provides all of that
- Reduces frontend surface area from a full SPA to a single iframe panel
- The existing `/api/tickets/by-zendesk/{id}` endpoint already supports this flow

**Implementation constraints:**
- The sidebar iframe has limited width (~350px) — UI must be designed for narrow layout
- The backend API must be HTTPS and reachable from agent browsers (Zendesk iframes make client-side fetch calls)
- CORS must be configured to allow requests from `*.zendesk.com` origins

**Alignment with architectural principles:**
- Integrate where users already are, rather than building parallel experiences
- Keep the AI backend decoupled from the delivery surface — the same API can serve future integrations

## Consequences

- **Expected benefit**: Agents get AI-assisted ticket analysis without leaving Zendesk; adoption friction is near-zero since the app is always visible in the sidebar
- **Trade-off**: No standalone dashboard means no bulk ticket overview or cross-ticket analytics — these would need to be built separately if needed in the future
- **Trade-off**: The standalone Flask frontend (`static/index.html`, `css/`, `js/`) becomes unused code that should be removed or archived
- **Operational risk**: Backend API availability directly affects the sidebar app — if the API is down, agents see an error in the sidebar
- **Additional complexity**: Need to manage ZAF app packaging, versioning, and deployment alongside the backend API

---

### Additional Context
- The existing `zendesk_app/` directory already contains a working ZAF v2 scaffold with `manifest.json` and `assets/iframe.html`
- The app name will be changed from "AI Support Assist" to **QAssist** for brevity in the sidebar
- Related: ADR-003 covers the decision to deploy as a private app (no marketplace subscription)
- Related: ADR-004 covers the shift to on-demand LLM invocation triggered by sidebar clicks
