"""Base context provider — interface for knowledge base retrieval.

Each product implements get_context() to return relevant KB context for
the LLM. Today this is keyword search over JSON files; tomorrow it could
be a vector database query. The orchestrator only calls get_context() and
doesn't know the implementation details.
"""

from __future__ import annotations


class BaseContextProvider:
    """Abstract base for product-specific knowledge retrieval."""

    def get_context(
        self,
        ticket_text: str,
        organization: str | None = None,
        ticket: dict | None = None,
    ) -> dict:
        """Return context for LLM prompt construction.

        Args:
            ticket_text: Combined ticket subject + description + comments.
            organization: Zendesk organization name (for relevance scoring).
            ticket: Optional full ticket dict (e.g. tags for conditional investigation docs).

        Returns:
            dict with keys:
                "relevant_tickets": formatted string of similar past tickets
                "playbook": formatted playbook section for system prompt
        """
        raise NotImplementedError
