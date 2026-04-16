"""Tests for route-level error handling safety net."""

from unittest.mock import patch, MagicMock

import pytest

from backend import create_app


@pytest.fixture
def client():
    with patch("backend.init_db"):
        app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


@patch("backend.routes.tickets.ensure_ticket_from_zendesk")
@patch("backend.routes.tickets.ticket_with_ai_response")
@patch("backend.routes.tickets.get_db")
@patch("backend.routes.tickets.close_db")
def test_get_ticket_returns_json_on_ai_error(mock_close, mock_db, mock_ai, mock_ensure, client):
    mock_ensure.return_value = {"id": 1, "zendesk_id": "44476"}
    mock_ai.side_effect = RuntimeError("unexpected failure")
    mock_db.return_value = MagicMock()

    resp = client.get("/api/tickets/by-zendesk/44476")
    assert resp.status_code == 500
    data = resp.get_json()
    assert data["error"] == "internal_error"
    assert "detail" in data


@patch("backend.routes.tickets.refresh_ticket_ai")
@patch("backend.routes.tickets.get_db")
@patch("backend.routes.tickets.close_db")
def test_refresh_returns_json_on_error(mock_close, mock_db, mock_refresh, client):
    mock_refresh.side_effect = RuntimeError("unexpected failure")
    mock_db.return_value = MagicMock()

    resp = client.post("/api/tickets/by-zendesk/44476/refresh")
    assert resp.status_code == 500
    data = resp.get_json()
    assert data["error"] == "internal_error"
