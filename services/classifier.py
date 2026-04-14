import json
from openai import AzureOpenAI

SYSTEM_PROMPT = """You are a support ticket classifier for Qventus, a healthcare software company.

Classify each ticket into:
- Tier: 1 (access-related: login issues, password resets, access provisioning, account setup) or 2 (data investigation: missing data, data discrepancies, report issues, system errors)
- Issue Type: one of [Login Issue, Password Reset, Access Request, Account Setup, Data Discrepancy, Missing Data, Report Issue, System Error, Other]
- Summary: one sentence describing the core issue

Return a JSON array. Each element must have: zendesk_id (string), tier (integer 1 or 2), issue_type (string), summary (string).
Return ONLY valid JSON, no markdown fences or extra text."""

BATCH_SIZE = 20


class TicketClassifier:
    def __init__(self, endpoint, api_key, api_version, model):
        self.client = AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version=api_version,
        )
        self.model = model

    def classify_tickets(self, tickets):
        """Classify a list of ticket dicts. Returns list of classification results."""
        all_results = []
        for i in range(0, len(tickets), BATCH_SIZE):
            batch = tickets[i : i + BATCH_SIZE]
            results = self._classify_batch(batch)
            all_results.extend(results)
        return all_results

    def _classify_batch(self, tickets):
        ticket_data = [
            {
                "zendesk_id": t["zendesk_id"],
                "subject": t["subject"],
                "description": (t.get("description") or "")[:500],
                "organization": t.get("organization", ""),
            }
            for t in tickets
        ]

        user_message = json.dumps(ticket_data, indent=2)

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            temperature=0.1,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content
        parsed = json.loads(content)

        # Handle both {"results": [...]} and direct [...] formats
        if isinstance(parsed, dict):
            parsed = parsed.get("results", parsed.get("tickets", list(parsed.values())[0]))
        if not isinstance(parsed, list):
            parsed = [parsed]

        return parsed
