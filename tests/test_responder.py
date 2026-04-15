import json
import pytest
from unittest.mock import MagicMock, patch


def _make_mock_response(content_dict):
    """Build a mock Azure OpenAI response."""
    mock_choice = MagicMock()
    mock_choice.message.content = json.dumps(content_dict)
    mock_resp = MagicMock()
    mock_resp.choices = [mock_choice]
    return mock_resp


@patch("services.responder.AzureOpenAI")
def test_draft_response_returns_classification_fields(mock_azure_cls):
    """Responder must return tier, issue_type, summary alongside drafted_response and suggested_steps."""
    mock_client = MagicMock()
    mock_azure_cls.return_value = mock_client
    mock_client.chat.completions.create.return_value = _make_mock_response({
        "tier": 1,
        "issue_type": "Login Issue",
        "summary": "User cannot log in after password change",
        "drafted_response": "Hi, I can help with your login issue.",
        "suggested_steps": ["Check Okta status", "Reset password"],
    })

    from services.responder import ResponseDrafter
    drafter = ResponseDrafter(
        endpoint="https://fake.openai.azure.com",
        api_key="fake-key",
        api_version="2024-02-01",
        model="gpt-5-ces",
    )

    result = drafter.draft_response(
        {"zendesk_id": "100", "subject": "Login Issue", "description": "Can't log in",
         "organization": "TestOrg", "status": "open", "tier": None},
        managed_by="qventus",
        ehr="Epic",
    )

    assert result["tier"] == 1
    assert result["issue_type"] == "Login Issue"
    assert result["summary"] == "User cannot log in after password change"
    assert result["drafted_response"] == "Hi, I can help with your login issue."
    assert result["suggested_steps"] == ["Check Okta status", "Reset password"]


@patch("services.responder.AzureOpenAI")
def test_draft_response_defaults_missing_classification(mock_azure_cls):
    """If LLM omits classification fields, defaults are applied."""
    mock_client = MagicMock()
    mock_azure_cls.return_value = mock_client
    mock_client.chat.completions.create.return_value = _make_mock_response({
        "drafted_response": "Hi, let me help.",
        "suggested_steps": ["Step 1"],
    })

    from services.responder import ResponseDrafter
    drafter = ResponseDrafter(
        endpoint="https://fake.openai.azure.com",
        api_key="fake-key",
        api_version="2024-02-01",
        model="gpt-5-ces",
    )

    result = drafter.draft_response(
        {"zendesk_id": "200", "subject": "Help", "description": "Need help",
         "organization": "Org", "status": "open", "tier": None},
        managed_by="unknown",
        ehr="unknown",
    )

    assert result["tier"] is None
    assert result["issue_type"] is None
    assert result["summary"] is None
    assert result["drafted_response"] == "Hi, let me help."


@patch("services.responder.AzureOpenAI")
def test_draft_response_raises_on_invalid_json(mock_azure_cls):
    """Responder raises ValueError when LLM returns non-JSON content."""
    mock_client = MagicMock()
    mock_azure_cls.return_value = mock_client
    mock_choice = MagicMock()
    mock_choice.message.content = "This is not JSON"
    mock_resp = MagicMock()
    mock_resp.choices = [mock_choice]
    mock_client.chat.completions.create.return_value = mock_resp

    from services.responder import ResponseDrafter
    drafter = ResponseDrafter(
        endpoint="https://fake.openai.azure.com",
        api_key="fake-key",
        api_version="2024-02-01",
        model="gpt-5-ces",
    )

    with pytest.raises(ValueError, match="LLM returned non-JSON"):
        drafter.draft_response(
            {"zendesk_id": "300", "subject": "Test", "description": "Test",
             "organization": "Org", "status": "open", "tier": None},
        )
