# Zendesk sidebar app — AI Support Assist

This is a **Zendesk Apps Framework (ZAF) v2** private app that shows in the **ticket sidebar** (same area as Jira, Time Tracking, etc.). It loads the current ticket’s AI draft reply and suggested steps from your **AI Support Assist** API.

## Prerequisites

1. **HTTPS API URL** reachable from the internet (Zendesk agents’ browsers must call it). Local-only `http://localhost` works only if you use a tunnel (ngrok, Cloudflare Tunnel, etc.) for testing.
2. Flask app running with the same `.env` (Azure OpenAI, Zendesk API, SQLite DB).

## Install in Zendesk (Admin)

1. Zip the app (manifest + assets must be at the paths given in `manifest.json`):

   ```bash
   cd zendesk_app && zip -r ../ai-support-assist-zendesk.zip manifest.json assets
   ```

2. In Zendesk: **Admin** → **Apps and integrations** → **Zendesk Support apps** → **Private apps** → **Upload private app**.
3. Upload `ai-support-assist-zendesk.zip`.
4. When prompted for **parameters**, set **api_base_url** to your API root, e.g. `https://assist.yourcompany.com` (no trailing slash). Do not include `/api`.
5. Enable the app for agents and open a ticket — the app appears in the **Apps** panel on the right.

## How it works

- The iframe uses `client.get('ticket.id')` and calls:

  `GET {api_base_url}/api/tickets/by-zendesk/{zendesk_ticket_id}`

- If the ticket is not in SQLite yet, the server **fetches it from the Zendesk API**, upserts it, then runs the same AI flow as the standalone UI.

## Security note

The API is currently open to any origin that can guess the URL (`Access-Control-Allow-Origin: *`). Before production, add authentication (e.g. shared secret header configured in the app settings and validated by Flask) or host the API on a private network with VPN-only access.

## Customizing

- **manifest.json** — change `name`, `author`, `version`.
- **assets/iframe.html** — layout, labels, or extra fields from `client.get(...)` (requester, organization, tags).
