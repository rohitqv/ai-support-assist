"""Tests for error handling in ticket_with_ai_response()."""

import json
from unittest.mock import MagicMock, patch

import pytest

from backend.shared.ticket_service import ticket_with_ai_response


def _fake_ticket(product="periop"):
    return {
        "id": 1,
        "zendesk_id": "44476",
        "subject": "Test",
        "description": "Test description",
        "organization": "Test Org",
        "status": "open",
        "tags": json.dumps(["periop"]),
        "product": product,
        "tier": None,
        "issue_type": None,
        "summary": None,
    }


@patch("backend.shared.ticket_service._load_clients", return_value={})
@patch("backend.shared.ticket_service.get_ai_response", return_value=None)
@patch("backend.shared.ticket_service.resolve_product", return_value=None)
def test_unknown_product_returns_message(mock_resolve, mock_ai, mock_clients):
    ticket = _fake_ticket(product=None)
    conn = MagicMock()
    result = ticket_with_ai_response(conn, ticket)
    ai = result["ai_response"]
    assert ai["status"] == "unknown_product"
    assert ai["message"] is not None
    assert "product tag" in ai["message"].lower()
    assert ai["drafted_response"] is None
    assert ai["suggested_steps"] is None


@patch("backend.shared.ticket_service._load_clients", return_value={})
@patch("backend.shared.ticket_service.get_ai_response", return_value=None)
@patch("backend.shared.ticket_service.resolve_product")
@patch("backend.shared.ticket_service._get_zendesk_client")
def test_kb_error_returns_kb_status(mock_zd, mock_resolve, mock_ai, mock_clients):
    mock_module = MagicMock()
    mock_module.handle_ticket.side_effect = FileNotFoundError("user_access_kb.json not found")
    mock_resolve.return_value = ("periop", mock_module)
    mock_zd.return_value = MagicMock()
    mock_zd.return_value.get_ticket_with_comments.return_value = {}

    ticket = _fake_ticket()
    conn = MagicMock()
    result = ticket_with_ai_response(conn, ticket)
    ai = result["ai_response"]
    assert ai["status"] == "kb_error"
    assert "knowledge base" in ai["message"].lower()


@patch("backend.shared.ticket_service._load_clients", return_value={})
@patch("backend.shared.ticket_service.get_ai_response", return_value=None)
@patch("backend.shared.ticket_service.resolve_product")
@patch("backend.shared.ticket_service._get_zendesk_client")
def test_llm_error_returns_llm_status(mock_zd, mock_resolve, mock_ai, mock_clients):
    mock_module = MagicMock()
    mock_module.handle_ticket.side_effect = ValueError("LLM returned non-JSON content")
    mock_resolve.return_value = ("periop", mock_module)
    mock_zd.return_value = MagicMock()
    mock_zd.return_value.get_ticket_with_comments.return_value = {}

    ticket = _fake_ticket()
    conn = MagicMock()
    result = ticket_with_ai_response(conn, ticket)
    ai = result["ai_response"]
    assert ai["status"] == "llm_error"
    assert "unavailable" in ai["message"].lower()


@patch("backend.shared.ticket_service._load_clients", return_value={})
@patch("backend.shared.ticket_service.get_ai_response", return_value=None)
@patch("backend.shared.ticket_service.resolve_product")
@patch("backend.shared.ticket_service._get_zendesk_client")
def test_generic_exception_returns_llm_error(mock_zd, mock_resolve, mock_ai, mock_clients):
    mock_module = MagicMock()
    mock_module.handle_ticket.side_effect = RuntimeError("something unexpected")
    mock_resolve.return_value = ("periop", mock_module)
    mock_zd.return_value = MagicMock()
    mock_zd.return_value.get_ticket_with_comments.return_value = {}

    ticket = _fake_ticket()
    conn = MagicMock()
    result = ticket_with_ai_response(conn, ticket)
    ai = result["ai_response"]
    assert ai["status"] == "llm_error"
    assert ai["drafted_response"] is None
    assert ai["suggested_steps"] is None
