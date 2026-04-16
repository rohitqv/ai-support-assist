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

    # Lightweight model for doc retrieval (vectorless RAG)
    NANO_API_KEY = os.getenv("GPT_5_4_NANO_API_KEY")
    NANO_MODEL_NAME = os.getenv("MODEL_NAME", "gpt-5.4-nano")

    DB_PATH = os.getenv("DB_PATH", str(_BASE_DIR / "data" / "tickets.db"))

    # Base directory for per-product knowledge files
    KNOWLEDGE_BASE_DIR = str(_BASE_DIR / "data" / "knowledge")

    # Per-client metadata (display name, EHR, access_managed_by: qventus vs client).
    CLIENTS_JSON_PATH = os.getenv(
        "CLIENTS_JSON_PATH",
        str(_BASE_DIR / "config" / "client_access_delegation.json"),
    )

