import requests
from datetime import datetime, timedelta, timezone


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

    @staticmethod
    def _looks_like_zendesk_org_id(value):
        """Stored org field may be a raw id (long digit string) before name resolution."""
        if value is None:
            return False
        s = str(value).strip()
        return s.isdigit() and len(s) >= 8

    @staticmethod
    def has_pending_organization_id_backfill(conn):
        """True if any row still stores a long digit-only organization (likely Zendesk org id)."""
        row = conn.execute(
            """
            SELECT EXISTS(
                SELECT 1 FROM tickets
                WHERE organization IS NOT NULL
                AND trim(CAST(organization AS TEXT)) GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]*'
            )
            """
        ).fetchone()
        return bool(row[0])

    def backfill_stored_organization_names(self, conn):
        """Update rows that still store a numeric Zendesk organization_id as organization.

        Incremental ticket search often skips older tickets, so those rows never get
        re-upserted with resolved names. This heals the SQLite table in one pass.

        Skips quickly when nothing looks unresolved (no extra DISTINCT scan or Zendesk calls).
        """
        if not self.has_pending_organization_id_backfill(conn):
            return 0
        rows = conn.execute(
            "SELECT DISTINCT organization FROM tickets WHERE organization IS NOT NULL AND trim(organization) != ''"
        ).fetchall()
        ids = []
        for row in rows:
            o = row["organization"]
            if self._looks_like_zendesk_org_id(o):
                ids.append(str(o).strip())
        if not ids:
            return 0
        lookup = self._fetch_organization_names(ids)
        total = 0
        for oid_s, name in lookup.items():
            if not name:
                continue
            cur = conn.execute(
                "UPDATE tickets SET organization = ? WHERE trim(CAST(organization AS TEXT)) = ?",
                (name, oid_s),
            )
            total += cur.rowcount
        conn.commit()
        return total

    @staticmethod
    def _format_zendesk_date(ts):
        """Convert any ISO timestamp string or datetime to Zendesk-compatible format (no microseconds, Z suffix)."""
        if isinstance(ts, str):
            # Parse and reformat to strip microseconds and +00:00 offset
            ts = ts.replace("+00:00", "Z")
            for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S"):
                try:
                    dt = datetime.strptime(ts.rstrip("Z"), fmt.rstrip("Z"))
                    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                except ValueError:
                    continue
            return ts  # fallback: return as-is
        if isinstance(ts, datetime):
            return ts.strftime("%Y-%m-%dT%H:%M:%SZ")
        return ts

    def fetch_tickets(self, updated_after=None, status="open"):
        """Fetch tickets from Zendesk. If updated_after is None, fetches last 48 hours."""
        if updated_after is None:
            updated_after = (datetime.now(timezone.utc) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            updated_after = self._format_zendesk_date(updated_after)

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

        need_ids = []
        for t in tickets:
            if not self._embedded_org_name(t) and t.get("organization_id") is not None:
                need_ids.append(t["organization_id"])
        org_lookup = self._fetch_organization_names(need_ids)

        return [self._normalize_ticket(t, org_lookup=org_lookup) for t in tickets]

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
            "zendesk_url": f"{self._agent_base}/agent/tickets/{ticket['id']}",
            "created_at": ticket.get("created_at", ""),
            "updated_at": ticket.get("updated_at", ""),
        }
