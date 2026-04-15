import json
from openai import AzureOpenAI

from services.knowledge_base import playbook_prompt_section, relevant_kb_context

SYSTEM_PROMPT = """You are a support assistant for Qventus, a healthcare software company.

Given a support ticket, perform the following:

1. CLASSIFY the ticket:
   - Tier: 1 (access-related: login issues, password resets, access provisioning, account setup) or 2 (data investigation: missing data, data discrepancies, report issues, system errors)
   - Issue Type: one of [Login Issue, Password Reset, Access Request, Account Setup, Data Discrepancy, Missing Data, Report Issue, System Error, Other]
   - Summary: one sentence describing the core issue

2. DRAFT a professional response to the customer and suggest next steps for the support agent.

When a "User access playbook" section is included below, use it to recognize issue patterns and resolution paths. Combine it with any "Past user-access tickets" examples: the playbook gives taxonomy and steps; the examples show real tone and wording.

Context:
- Client: {organization}
- Access managed by: {managed_by} (qventus or client)
- EHR system: {ehr}

For Tier 1 (access) tickets:
- If managed by Qventus: suggest specific provisioning/reset steps the support team can take
- If managed by client: draft a response redirecting to the client's IT team with clear next steps

For Tier 2 (data investigation) tickets:
- Suggest investigation steps in plain English
- Identify what data points to check

When the user message includes a "Past user-access tickets" section, treat it as real examples from your team: mirror successful resolution patterns and tone, and adapt steps to the current ticket (do not copy unrelated details).

Return JSON with:
- "tier": integer 1 or 2
- "issue_type": string (one of the types listed above)
- "summary": one sentence summarizing the core issue
- "drafted_response": a professional email/message response to the customer
- "suggested_steps": an array of strings, each a concrete next step for the support agent

Return ONLY valid JSON, no markdown fences or extra text."""


class ResponseDrafter:
    def __init__(
        self,
        endpoint,
        api_key,
        api_version,
        model,
        knowledge_base_path=None,
        playbook_path=None,
        playbook_max_chars=12000,
    ):
        self.client = AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
        )
        self.model = model
        self.knowledge_base_path = knowledge_base_path
        self.playbook_path = playbook_path
        self.playbook_max_chars = playbook_max_chars

    def draft_response(self, ticket, managed_by="unknown", ehr="unknown"):
        """Classify ticket and draft response in a single LLM call.

        Returns dict with: tier, issue_type, summary, drafted_response, suggested_steps.
        """
        system = SYSTEM_PROMPT.format(
            organization=ticket.get("organization", "Unknown"),
            managed_by=managed_by,
            ehr=ehr,
        )
        if self.playbook_path:
            pb = playbook_prompt_section(self.playbook_path, max_chars=self.playbook_max_chars)
            if pb:
                system = system + "\n\n" + pb

        description = ticket.get("description") or ""
        comments_text = ""
        if ticket.get("comments"):
            comments_text = "\n\nConversation history:\n" + "\n---\n".join(
                c["body"] for c in ticket["comments"] if c.get("body")
            )

        kb_block = ""
        if self.knowledge_base_path:
            kb_block = relevant_kb_context(ticket, self.knowledge_base_path)
            if kb_block:
                kb_block = "\n\n" + kb_block + "\n"

        user_message = (
            f"Ticket #{ticket.get('zendesk_id')}\n"
            f"Subject: {ticket.get('subject', '')}\n"
            f"Organization: {ticket.get('organization', '')}\n"
            f"Status: {ticket.get('status', '')}\n\n"
            f"Description:\n{description[:2000]}\n"
            f"{comments_text[:2000]}"
            f"{kb_block}"
        )

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_message},
            ],
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValueError(f"LLM returned non-JSON content: {content[:200]!r}") from exc
        return {
            "tier": parsed.get("tier"),
            "issue_type": parsed.get("issue_type"),
            "summary": parsed.get("summary"),
            "drafted_response": parsed.get("drafted_response", ""),
            "suggested_steps": parsed.get("suggested_steps", []),
        }
