"""Central configuration — env vars and repo-root paths."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

_BASE_DIR = Path(__file__).resolve().parent
load_dotenv(_BASE_DIR / ".env", override=False)


class Config:
    """Application settings from environment."""

    BASE_DIR: str = str(_BASE_DIR)
    PROMPTS_DIR: str = str(_BASE_DIR / "prompts")

    ZENDESK_API_TOKEN = os.getenv("ZENDESK_API_TOKEN")
    ZENDESK_URL = os.getenv("ZENDESK_URL")
    ZENDESK_EMAIL = os.getenv("ZENDESK_EMAIL")

    AZURE_ENDPOINT = os.getenv("azure_endpoint")
    AZURE_API_KEY = os.getenv("api_key")
    AZURE_API_VERSION = os.getenv("api_version")
    AZURE_MODEL_NAME = os.getenv("AZURE_MODEL_NAME")

    DB_PATH = os.getenv("DB_PATH", str(_BASE_DIR / "data" / "tickets.db"))

    # Base directory for per-product knowledge files
    KNOWLEDGE_BASE_DIR = str(_BASE_DIR / "data" / "knowledge")

    # Zendesk numeric custom field id for the "Solution" dropdown (required for product routing).
    # Admin → Objects and rules → Tickets → Fields → open "Solution" → id appears in the URL
    # (e.g. .../ticket_fields/36001234567890) or via the Ticket Fields API.
    ZENDESK_SOLUTION_FIELD_ID = os.getenv("ZENDESK_SOLUTION_FIELD_ID")

    # Per-client metadata (display name, EHR, access_managed_by: qventus vs client).
    CLIENTS_JSON_PATH = os.getenv(
        "CLIENTS_JSON_PATH",
        str(_BASE_DIR / "config" / "client_access_delegation.json"),
    )

    LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY")
    LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY")
    LANGFUSE_HOST = os.getenv("LANGFUSE_HOST")
