import requests


class ZendeskClient:
    def __init__(self, subdomain, email, api_token):
        self.base_url = f"https://{subdomain}/api/v2"
        self._agent_base = self.base_url.rsplit("/api/v2", 1)[0]
        self.auth = (f"{email}/token", api_token)

    @staticmethod
    def _embedded_org_name(ticket):
        org = ticket.get("organization")
        if isinstance(org, dict):
            return (org.get("name") or "").strip()
        return ""

    def _fetch_organization_names(self, org_ids):
        """Map organization_id -> name via show_many (batched)."""
        ids = sorted({str(x) for x in org_ids if x is not None})
        if not ids:
            return {}
        out = {}
        chunk_size = 100
        for i in range(0, len(ids), chunk_size):
            chunk = ids[i : i + chunk_size]
            resp = requests.get(
                f"{self.base_url}/organizations/show_many.json",
                auth=self.auth,
                params={"ids": ",".join(chunk)},
            )
            resp.raise_for_status()
            for org in resp.json().get("organizations", []):
                out[str(org["id"])] = (org.get("name") or "").strip()
        return out

    def get_ticket_with_comments(self, ticket_id):
        """Fetch a single ticket with its comments for full context."""
        resp = requests.get(
            f"{self.base_url}/tickets/{ticket_id}.json",
            auth=self.auth,
            params={"include": "organizations"},
        )
        resp.raise_for_status()
        payload = resp.json()
        ticket = payload["ticket"]
        org_lookup = {}
        for org in payload.get("organizations", []):
            org_lookup[str(org["id"])] = (org.get("name") or "").strip()

        resp_comments = requests.get(
            f"{self.base_url}/tickets/{ticket_id}/comments.json",
            auth=self.auth,
        )
        resp_comments.raise_for_status()
        comments = resp_comments.json().get("comments", [])

        normalized = self._normalize_ticket(ticket, org_lookup=org_lookup)
        normalized["comments"] = [
            {"body": c.get("plain_body", c.get("body", "")), "author_id": c.get("author_id")}
            for c in comments
        ]
        return normalized

    @staticmethod
    def _is_staff_user(user):
        if not user:
            return False
        role = (user.get("role") or "").lower()
        return role not in ("", "end-user")

    def get_ticket_for_knowledge(self, ticket_id):
        """Fetch ticket plus comments with side-loaded users to separate agent vs requester text."""
        tid = str(ticket_id)
        resp = requests.get(
            f"{self.base_url}/tickets/{tid}.json",
            auth=self.auth,
            params={"include": "organizations"},
        )
        resp.raise_for_status()
        payload = resp.json()
        ticket = payload["ticket"]
        org_lookup = {}
        for org in payload.get("organizations", []):
            org_lookup[str(org["id"])] = (org.get("name") or "").strip()

        comments = []
        users = {}
        url = f"{self.base_url}/tickets/{tid}/comments.json"
        params = {"include": "users"}
        while url:
            resp_c = requests.get(url, auth=self.auth, params=params)
            resp_c.raise_for_status()
            data_c = resp_c.json()
            comments.extend(data_c.get("comments", []))
            for u in data_c.get("users", []):
                users[str(u["id"])] = u
            url = data_c.get("next_page")
            params = None

        agent_public = []
        customer_public = []
        internal_agent = []
        for c in comments:
            uid = str(c.get("author_id") or "")
            u = users.get(uid, {})
            body = (c.get("plain_body") or c.get("body") or "").strip()
            if not body:
                continue
            is_staff = self._is_staff_user(u)
            is_public = bool(c.get("public", True))
            if is_public:
                if is_staff:
                    agent_public.append(body)
                else:
                    customer_public.append(body)
            elif is_staff:
                internal_agent.append(body)

        normalized = self._normalize_ticket(ticket, org_lookup=org_lookup)
        return {
            **normalized,
            "agent_public_replies": agent_public,
            "customer_public_messages": customer_public,
            "internal_agent_notes": internal_agent,
        }

    def _normalize_ticket(self, ticket, org_lookup=None):
        org_name = self._embedded_org_name(ticket)
        if not org_name:
            oid = ticket.get("organization_id")
            if oid is not None:
                oid_s = str(oid)
                if org_lookup and oid_s in org_lookup:
                    org_name = org_lookup[oid_s]
                if not org_name:
                    org_name = oid_s

        return {
            "zendesk_id": str(ticket["id"]),
            "subject": ticket.get("subject", ""),
            "description": ticket.get("description", ""),
            "organization": org_name,
            "status": ticket.get("status", ""),
            "tags": ticket.get("tags", []),
            "zendesk_url": f"{self._agent_base}/agent/tickets/{ticket['id']}",
            "created_at": ticket.get("created_at", ""),
            "updated_at": ticket.get("updated_at", ""),
            "custom_fields": ticket.get("custom_fields") or [],
        }
