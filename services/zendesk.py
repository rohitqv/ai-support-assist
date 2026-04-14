import requests
from datetime import datetime, timedelta, timezone


class ZendeskClient:
    def __init__(self, subdomain, email, api_token):
        self.base_url = f"https://{subdomain}/api/v2"
        self.auth = (f"{email}/token", api_token)

    def fetch_tickets(self, updated_after=None, status="open"):
        """Fetch tickets from Zendesk. If updated_after is None, fetches last 48 hours."""
        if updated_after is None:
            updated_after = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()

        query = f"type:ticket updated>{updated_after}"
        if status:
            query += f" status:{status}"

        tickets = []
        url = f"{self.base_url}/search.json"
        params = {"query": query, "sort_by": "updated_at", "sort_order": "desc"}

        while url:
            response = requests.get(url, auth=self.auth, params=params)
            response.raise_for_status()
            data = response.json()
            tickets.extend(data.get("results", []))
            url = data.get("next_page")
            params = None  # next_page URL includes params

        return [self._normalize_ticket(t) for t in tickets]

    def get_ticket_with_comments(self, ticket_id):
        """Fetch a single ticket with its comments for full context."""
        resp = requests.get(
            f"{self.base_url}/tickets/{ticket_id}.json",
            auth=self.auth,
        )
        resp.raise_for_status()
        ticket = resp.json()["ticket"]

        resp_comments = requests.get(
            f"{self.base_url}/tickets/{ticket_id}/comments.json",
            auth=self.auth,
        )
        resp_comments.raise_for_status()
        comments = resp_comments.json().get("comments", [])

        normalized = self._normalize_ticket(ticket)
        normalized["comments"] = [
            {"body": c.get("plain_body", c.get("body", "")), "author_id": c.get("author_id")}
            for c in comments
        ]
        return normalized

    def _normalize_ticket(self, ticket):
        org_name = ticket.get("organization", {})
        if isinstance(org_name, dict):
            org_name = org_name.get("name", "")

        return {
            "zendesk_id": str(ticket["id"]),
            "subject": ticket.get("subject", ""),
            "description": ticket.get("description", ""),
            "organization": org_name or ticket.get("organization_id", ""),
            "status": ticket.get("status", ""),
            "zendesk_url": f"https://analyticsmd.zendesk.com/agent/tickets/{ticket['id']}",
            "created_at": ticket.get("created_at", ""),
            "updated_at": ticket.get("updated_at", ""),
        }
