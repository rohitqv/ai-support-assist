# ADR-002: Local Development and Testing Strategy for Zendesk Sidebar App

status: accepted

## Context
With the move to a Zendesk sidebar app (ADR-001), the development and testing workflow changes fundamentally. The standalone Flask app could be tested entirely locally by visiting `localhost:5001` in a browser. The Zendesk sidebar app, however, runs inside a Zendesk-hosted iframe — the ZAF SDK (`ZAFClient.init()`) only works when loaded within the Zendesk agent interface.

This means we need a strategy for:
1. **Local development** — iterating on the sidebar UI without deploying to Zendesk each time
2. **Integration testing** — verifying the full flow (ZAF SDK → backend API → Azure OpenAI → response rendering) against a real Zendesk instance
3. **Backend testing** — testing the Flask API independently of the Zendesk frontend

Key constraints:
- The ZAF SDK requires a Zendesk host context to initialize
- Zendesk iframes make client-side HTTP requests to the backend API (not server-side)
- The backend must be reachable from the browser running the Zendesk agent UI
- We have admin access to the Zendesk portal for installing test apps

## Options Considered

- **Option 1: Deploy to Zendesk on every change** — Upload a new zip via Admin Center for each iteration. Rejected because the upload → install → test cycle is too slow for active development (minutes per iteration).

- **Option 2: Mock the ZAF SDK locally** — Create a mock `ZAFClient` that returns hardcoded ticket data and test the iframe standalone. Rejected as primary strategy because it doesn't validate real Zendesk integration, but useful as a supplementary approach for rapid UI iteration.

- **Option 3: ZCLI (Zendesk CLI) local server** — Use `zcli apps:server` to serve the app locally while loading it inside the real Zendesk UI via `?zcli_apps=true` query parameter. Selected as the primary approach — fast iteration, real ZAF SDK context, no deployment needed.

## Decision
Use a **three-layer testing strategy**:

### Layer 1: ZCLI for Sidebar Development (Primary)

```bash
# One-time setup
npm install -g @zendesk/zcli
zcli login -i <subdomain>.zendesk.com

# Start local app server (serves iframe.html on localhost:4567)
cd zendesk_app
zcli apps:server
```

Then open any Zendesk ticket with `?zcli_apps=true` appended to the URL:
```
https://<subdomain>.zendesk.com/agent/tickets/12345?zcli_apps=true
```

This loads the local `iframe.html` in the sidebar with full ZAF SDK context. Changes to `iframe.html` are reflected on page refresh — no redeployment needed.

**Why:** This is the Zendesk-recommended approach. It provides the real ZAF SDK environment while allowing rapid iteration on the sidebar UI.

### Layer 2: Flask Backend Testing (Independent)

The Flask API can be tested independently of Zendesk:

```bash
# Run the backend
python app.py  # Starts on localhost:5001

# Test the key endpoint directly
curl http://localhost:5001/api/tickets/by-zendesk/12345
```

- Unit tests for `services/classifier.py`, `services/responder.py`, `services/knowledge_base.py`
- Integration tests hitting the Flask API with known ticket IDs
- The backend does not depend on ZAF — it's a standard REST API

### Layer 3: End-to-End Testing

With both ZCLI app server and Flask backend running locally:
1. Open a Zendesk ticket with `?zcli_apps=true`
2. The sidebar app loads from ZCLI (localhost:4567)
3. The iframe calls the Flask backend (localhost:5001)
4. The backend fetches ticket data from Zendesk API, runs LLM, returns results
5. The sidebar renders the AI response

**Note on HTTPS/tunneling:** During local development, the iframe can call `http://localhost:5001` because ZCLI handles the local context. For sharing with teammates or testing on other machines, use `ngrok` or Cloudflare Tunnel to expose the backend over HTTPS:

```bash
ngrok http 5001
# Then set api_base_url in manifest.json to the ngrok HTTPS URL
```

## Consequences

- **Expected benefit**: Fast development cycle — change iframe HTML, refresh browser, see results in real Zendesk context within seconds
- **Expected benefit**: Backend can be tested entirely independently with curl/pytest — no Zendesk dependency for API logic
- **Trade-off**: ZCLI requires Node.js and npm installed on the development machine
- **Trade-off**: `?zcli_apps=true` only works when logged into Zendesk as an admin/agent — cannot test without a Zendesk account
- **Operational risk**: ZCLI versions occasionally lag behind ZAF SDK changes; may need to pin versions
- **Additional complexity**: Developers need to run two processes (ZCLI server + Flask backend) for full end-to-end testing

---

### Additional Context
- ZCLI documentation: https://developer.zendesk.com/documentation/apps/getting-started/using-zcli/
- The `manifest.json` `api_base_url` parameter defaults to `http://localhost:5001` for local development
- For production, this parameter is set to the deployed API URL during app installation
- Related: ADR-001 (decision to use Zendesk sidebar app)
