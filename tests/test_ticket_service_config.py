"""Ticket service — basic smoke tests for client matching."""

import pytest

from backend.shared.ticket_service import match_client


def test_match_client_returns_none_for_empty_org():
    clients = {"acme": {"name": "Acme Corp", "access_managed_by": "qventus", "ehr": "epic"}}
    assert match_client(None, clients) is None
    assert match_client("", clients) is None


def test_match_client_fuzzy_matches():
    clients = {"acme": {"name": "Acme Corp", "access_managed_by": "qventus", "ehr": "epic"}}
    result = match_client("Acme Corp Hospital", clients)
    assert result is not None
    assert result["name"] == "Acme Corp"
