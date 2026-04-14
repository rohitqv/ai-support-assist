import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    ZENDESK_API_TOKEN = os.getenv("ZENDESK_API_TOKEN")
    ZENDESK_URL = os.getenv("ZENDESK_URL")
    ZENDESK_EMAIL = os.getenv("ZENDESK_EMAIL")

    AZURE_ENDPOINT = os.getenv("azure_endpoint")
    AZURE_API_KEY = os.getenv("api_key")
    AZURE_API_VERSION = os.getenv("api_version")
    AZURE_MODEL_NAME = os.getenv("AZURE_MODEL_NAME")

    DB_PATH = os.getenv("DB_PATH", "data/tickets.db")

    LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY")
    LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY")
    LANGFUSE_HOST = os.getenv("LANGFUSE_HOST")
