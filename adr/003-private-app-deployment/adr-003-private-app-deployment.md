# ADR-003: Zendesk Private App Deployment vs Marketplace

status: accepted

## Context
Zendesk offers two distribution paths for apps built on the Apps Framework:

1. **Zendesk Marketplace** — Public listing, available to all Zendesk customers. Requires Zendesk's review and approval process, ongoing compliance with marketplace policies, and a Zendesk developer account.

2. **Private Apps** — Uploaded directly by a Zendesk admin, visible only to that Zendesk account. No review process, no public listing, no fees.

QAssist is an internal tool built specifically for Qventus support operations. It uses Qventus-specific client configuration, connects to Qventus's Azure OpenAI instance, and references Qventus-internal knowledge bases and playbooks.

Key constraints:
- The app is for internal Qventus use only — no external distribution needed
- We have Zendesk admin access
- The app calls a Qventus-hosted backend API with internal data
- Speed of deployment is important — we want to iterate quickly

## Options Considered

- **Option 1: Zendesk Marketplace (Public)** — Submit to marketplace for public distribution. Rejected because: (a) QAssist is an internal tool with no external audience, (b) the marketplace review process adds days/weeks of delay, (c) marketplace apps must meet additional security and UX requirements that are unnecessary for internal tools, (d) would expose internal tooling details publicly.

- **Option 2: Zendesk Marketplace (Private Listing)** — Some marketplace tiers allow private/unlisted apps. Rejected because it still involves the review process and offers no benefit over direct private app upload for a single-account deployment.

- **Option 3: Private App Upload** — Admin uploads a zip file directly via Admin Center. Selected as the simplest, fastest, and most appropriate path for an internal tool.

## Decision
Deploy QAssist as a **Zendesk private app** uploaded directly by the Zendesk admin.

**What was selected:**
- Package the app as a zip (`manifest.json` + `assets/` directory)
- Upload via **Admin Center → Apps and integrations → Zendesk Support apps → Upload private app**
- Configure the `api_base_url` parameter during installation to point to the production backend API

**Deployment process:**
```bash
# Package
cd zendesk_app
zip -r ../qassist-zendesk.zip manifest.json assets

# Or use ZCLI
zcli apps:validate
zcli apps:package
```

Then in Zendesk Admin Center:
1. Navigate to Apps and integrations → Zendesk Support apps
2. Click "Upload private app"
3. Upload `qassist-zendesk.zip`
4. Set `api_base_url` to production API URL (e.g., `https://qassist-api.qventus.com`)
5. Enable for all agents

**Updates:**
- To update, upload a new zip with an incremented version in `manifest.json`
- Zendesk preserves the app's configuration (parameters) across updates

**Why it was selected:**
- No subscription or marketplace fees required
- No review/approval delay — deploy in minutes
- Full control over update cadence
- The app never needs to be available to anyone outside Qventus's Zendesk account

**Alignment with architectural principles:**
- Use the simplest deployment mechanism that meets requirements
- Avoid unnecessary external dependencies and approval gates

## Consequences

- **Expected benefit**: Zero-cost, zero-delay deployment — admin can upload and enable the app in under 5 minutes
- **Expected benefit**: No ongoing marketplace compliance obligations
- **Trade-off**: No marketplace benefits (discovery, ratings, Zendesk support for marketplace apps)
- **Trade-off**: Updates must be manually uploaded by an admin (vs. marketplace auto-update) — can be automated with ZCLI in CI/CD if needed later
- **Operational risk**: Private apps are not backed by Zendesk support — if the ZAF SDK changes break the app, we fix it ourselves
- **Additional complexity**: None — this is simpler than the marketplace path

---

### Additional Context
- Zendesk private apps documentation: https://developer.zendesk.com/documentation/apps/getting-started/uploading-and-installing-a-private-app/
- If Qventus ever wants to offer this tool to other Zendesk customers, the marketplace path can be revisited — the ZAF v2 app structure is compatible with both distribution models
- Related: ADR-001 (decision to use Zendesk sidebar app)
- Related: ADR-002 (local dev and testing workflow before deployment)
