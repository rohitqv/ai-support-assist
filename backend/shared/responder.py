"""Azure OpenAI response drafter — generic LLM caller for ticket classification + drafting."""

import json
from openai import AzureOpenAI

# Character budgets for ticket text in the user message (full strings still capped by model context).
_MAX_DESCRIPTION_CHARS = 10_000
_MAX_COMMENTS_CHARS = 10_000


class ResponseDrafter:
    def __init__(self, endpoint, api_key, api_version, model):
        self.client = AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
        )
        self.model = model

    def draft_response(self, ticket, system_prompt, context_block=""):
        """Classify ticket and draft response in a single LLM call.

        Args:
            ticket: Dict with zendesk_id, subject, description, organization, status, comments.
                    May include 'images' list of dicts with data_uri, file_name, content_type.
            system_prompt: Fully constructed system prompt (including playbook if any).
            context_block: Additional context (e.g., relevant KB entries) appended to user message.

        Returns dict with: tier, issue_type, summary, drafted_response, suggested_steps.
        """
        description = ticket.get("description") or ""
        comments_text = ""
        if ticket.get("comments"):
            comments_text = "\n\nConversation history:\n" + "\n---\n".join(
                c["body"] for c in ticket["comments"] if c.get("body")
            )

        user_text = (
            f"Ticket #{ticket.get('zendesk_id')}\n"
            f"Subject: {ticket.get('subject', '')}\n"
            f"Organization: {ticket.get('organization', '')}\n"
            f"Status: {ticket.get('status', '')}\n\n"
            f"Description:\n{description[:_MAX_DESCRIPTION_CHARS]}\n"
            f"{comments_text[:_MAX_COMMENTS_CHARS]}"
        )

        if context_block:
            user_text += "\n\n" + context_block

        images = ticket.get("images") or []
        if images:
            # Multimodal content: text + image blocks
            content_blocks = [{"type": "text", "text": user_text}]
            for img in images:
                content_blocks.append({
                    "type": "image_url",
                    "image_url": {"url": img["data_uri"], "detail": "auto"},
                })
            user_message = content_blocks
        else:
            user_message = user_text

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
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
            "category": parsed.get("category"),
            "tier": parsed.get("tier"),
            "issue_type": parsed.get("issue_type"),
            "summary": parsed.get("summary"),
            "required_info": parsed.get("required_info", {}),
            "drafted_response": parsed.get("drafted_response", ""),
            "suggested_steps": parsed.get("suggested_steps", []),
            "image_summaries": parsed.get("image_summaries", []),
        }
