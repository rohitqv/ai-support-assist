import base64
import logging
import re
import requests

logger = logging.getLogger(__name__)

# Limits for image extraction
_MAX_IMAGES_PER_TICKET = 5
_MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
_MIN_IMAGE_SIZE_BYTES = 2_000  # Skip only truly tiny images (tracking pixels, spacers)

# Regex to extract image URLs from HTML comment bodies
_IMG_SRC_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)

# Skip images whose filename or URL matches these patterns (logos, branding, signatures)
_SKIP_IMAGE_PATTERNS = re.compile(
    r'(logo|brand|signature|avatar|icon|banner|header|footer|spacer|pixel|tracking|badge)',
    re.IGNORECASE,
)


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

    def _download_image_as_base64(self, content_url):
        """Download an image from Zendesk and return a base64-encoded data URI, or None on failure."""
        try:
            # Zendesk content_urls are typically pre-authenticated; try without auth first,
            # fall back to authenticated request.
            resp = requests.get(content_url, timeout=15)
            if resp.status_code in (401, 403):
                resp = requests.get(content_url, auth=self.auth, timeout=15)
            resp.raise_for_status()
            if len(resp.content) < _MIN_IMAGE_SIZE_BYTES:
                logger.info("Skipping image (too small, likely logo/icon: %d bytes): %s", len(resp.content), content_url)
                return None
            if len(resp.content) > _MAX_IMAGE_SIZE_BYTES:
                logger.warning("Skipping image (too large: %d bytes): %s", len(resp.content), content_url)
                return None
            content_type = resp.headers.get("Content-Type", "image/png")
            b64 = base64.b64encode(resp.content).decode("utf-8")
            return f"data:{content_type};base64,{b64}"
        except Exception:
            logger.warning("Failed to download image: %s", content_url, exc_info=True)
            return None

    def _extract_images_from_conversation_log(self, ticket_id):
        """Fetch images from Zendesk Messaging conversation log (for messaging tickets)."""
        images = []
        url = f"{self.base_url}/tickets/{ticket_id}/conversation_log"
        params = {"page[size]": 100}
        try:
            while url and len(images) < _MAX_IMAGES_PER_TICKET:
                resp = requests.get(url, auth=self.auth, params=params)
                resp.raise_for_status()
                data = resp.json()
                for event in data.get("events", []):
                    content = event.get("content") or {}
                    if content.get("type") != "image":
                        continue
                    media_url = content.get("media_url")
                    if not media_url:
                        continue
                    alt_text = content.get("alt_text") or ""
                    if _SKIP_IMAGE_PATTERNS.search(alt_text) or _SKIP_IMAGE_PATTERNS.search(media_url):
                        logger.info("Skipping non-content image: %s", alt_text)
                        continue
                    media_size = content.get("media_size") or 0
                    if 0 < media_size < _MIN_IMAGE_SIZE_BYTES:
                        logger.info("Skipping small image (likely logo): %s (%d bytes)", alt_text, media_size)
                        continue
                    logger.info("Found messaging image: %s (size=%s)", alt_text, media_size)
                    data_uri = self._download_image_as_base64(media_url)
                    if data_uri:
                        images.append({
                            "data_uri": data_uri,
                            "file_name": content.get("alt_text") or "messaging_image",
                            "content_type": content.get("media_type") or "image/png",
                        })
                    if len(images) >= _MAX_IMAGES_PER_TICKET:
                        break
                url = data.get("links", {}).get("next")
                params = None
        except Exception:
            logger.warning("Conversation log fetch failed for ticket %s", ticket_id, exc_info=True)
        return images

    def _extract_images_from_comments(self, comments):
        """Extract and download images from comments (both attachments and inline HTML images)."""
        images = []
        seen_urls = set()

        for comment in comments:
            # 1) File attachments
            for att in comment.get("attachments") or []:
                ctype = (att.get("content_type") or "").lower()
                if not ctype.startswith("image/"):
                    continue
                url = att.get("content_url")
                fname = att.get("file_name") or ""
                if not url or url in seen_urls:
                    continue
                if _SKIP_IMAGE_PATTERNS.search(fname) or _SKIP_IMAGE_PATTERNS.search(url):
                    logger.info("Skipping non-content attachment: %s", fname)
                    continue
                seen_urls.add(url)
                data_uri = self._download_image_as_base64(url)
                if data_uri:
                    images.append({
                        "data_uri": data_uri,
                        "file_name": att.get("file_name", "image"),
                        "content_type": ctype,
                    })
                if len(images) >= _MAX_IMAGES_PER_TICKET:
                    return images

            # 2) Inline images from HTML body
            html_body = comment.get("html_body") or comment.get("body") or ""
            for img_url in _IMG_SRC_RE.findall(html_body):
                if img_url in seen_urls:
                    continue
                if _SKIP_IMAGE_PATTERNS.search(img_url):
                    continue
                seen_urls.add(img_url)
                logger.info("Found inline image: %s", img_url[:120])
                data_uri = self._download_image_as_base64(img_url)
                if data_uri:
                    images.append({
                        "data_uri": data_uri,
                        "file_name": "inline_image",
                        "content_type": "image/png",
                    })
                if len(images) >= _MAX_IMAGES_PER_TICKET:
                    return images

        logger.info("Total images from comments: %d", len(images))
        return images

    def _extract_all_images(self, ticket_id, comments):
        """Extract images from comments first, then fall back to conversation log for messaging tickets."""
        images = self._extract_images_from_comments(comments)
        if not images:
            logger.info("No images in comments, trying conversation log for ticket %s", ticket_id)
            images = self._extract_images_from_conversation_log(ticket_id)
        logger.info("Total images extracted: %d", len(images))
        return images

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
        normalized["images"] = self._extract_all_images(ticket_id, comments)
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
