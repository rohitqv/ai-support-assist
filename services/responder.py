import json
from openai import AzureOpenAI

SYSTEM_PROMPT = """You are a Tier 1 support assistant for Qventus, a healthcare software company.

Given a support ticket, draft a professional response and suggest next steps for the support agent.

Context:
- Client: {organization}
- Access managed by: {managed_by} (qventus or client)
- EHR system: {ehr}
- Tier: {tier}

For Tier 1 (access) tickets:
- If managed by Qventus: suggest specific provisioning/reset steps the support team can take
- If managed by client: draft a response redirecting to the client's IT team with clear next steps

For Tier 2 (data investigation) tickets:
- Suggest investigation steps in plain English
- Identify what data points to check

Return JSON with:
- "drafted_response": a professional email/message response to the customer
- "suggested_steps": an array of strings, each a concrete next step for the support agent

Return ONLY valid JSON, no markdown fences or extra text."""


class ResponseDrafter:
    def __init__(self, endpoint, api_key, api_version, model):
        self.client = AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
        )
        self.model = model

    def draft_response(self, ticket, managed_by="unknown", ehr="unknown"):
        """Draft a response for a single ticket. Returns dict with drafted_response and suggested_steps."""
        system = SYSTEM_PROMPT.format(
            organization=ticket.get("organization", "Unknown"),
            managed_by=managed_by,
            ehr=ehr,
            tier=ticket.get("tier", "Unknown"),
        )

        description = ticket.get("description") or ""
        comments_text = ""
        if ticket.get("comments"):
            comments_text = "\n\nConversation history:\n" + "\n---\n".join(
                c["body"] for c in ticket["comments"] if c.get("body")
            )

        user_message = (
            f"Ticket #{ticket.get('zendesk_id')}\n"
            f"Subject: {ticket.get('subject', '')}\n"
            f"Organization: {ticket.get('organization', '')}\n"
            f"Status: {ticket.get('status', '')}\n\n"
            f"Description:\n{description[:2000]}\n"
            f"{comments_text[:2000]}"
        )

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_message},
            ],
            temperature=0.3,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content
        parsed = json.loads(content)
        return {
            "drafted_response": parsed.get("drafted_response", ""),
            "suggested_steps": parsed.get("suggested_steps", []),
        }
