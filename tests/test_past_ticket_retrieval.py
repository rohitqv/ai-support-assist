"""Tests for two-stage past ticket retrieval."""

import json
import os
import tempfile

import pytest
from unittest.mock import MagicMock


@pytest.fixture()
def past_tickets_dir():
    """Create a past_tickets/ folder with root index, one category subfolder, and ticket files."""
    with tempfile.TemporaryDirectory() as d:
        # Root index
        root_index = {
            "schema_version": 1,
            "built_at": "2026-04-17T00:00:00Z",
            "categories": [
                {
                    "id": "password_reset",
                    "title": "Password Reset / Login",
                    "summary": "Can't log in, password expired, locked out",
                    "symptoms": ["can't log in", "password not working", "locked out"],
                    "ticket_count": 2,
                },
                {
                    "id": "access_update",
                    "title": "Access / Permission Update",
                    "summary": "Add/remove surgeons, locations, providers",
                    "symptoms": ["need access to surgeon", "can't see provider"],
                    "ticket_count": 1,
                },
            ],
        }
        with open(os.path.join(d, "doc_index.json"), "w") as f:
            json.dump(root_index, f)

        # password_reset subfolder
        pr_dir = os.path.join(d, "password_reset")
        os.makedirs(pr_dir)
        pr_index = {
            "schema_version": 1,
            "category_id": "password_reset",
            "tickets": [
                {
                    "id": "ticket_100",
                    "file": "ticket_100.md",
                    "title": "Login Issue — Okta Reset",
                    "summary": "User locked out, reset via Okta.",
                    "symptoms": ["can't log in", "locked out"],
                    "category": "password_reset",
                },
                {
                    "id": "ticket_200",
                    "file": "ticket_200.md",
                    "title": "Expired Reset Link",
                    "summary": "Reset link expired, generated temp password.",
                    "symptoms": ["reset link expired", "password not working"],
                    "category": "password_reset",
                },
            ],
        }
        with open(os.path.join(pr_dir, "doc_index.json"), "w") as f:
            json.dump(pr_index, f)
        with open(os.path.join(pr_dir, "ticket_100.md"), "w") as f:
            f.write('---\nzendesk_id: "100"\ncategory: "password_reset"\n---\n\n# Login Issue\n\n**Problem:** Locked out.\n\n**Resolution path:**\n1. Reset via Okta\n')
        with open(os.path.join(pr_dir, "ticket_200.md"), "w") as f:
            f.write('---\nzendesk_id: "200"\ncategory: "password_reset"\n---\n\n# Expired Link\n\n**Problem:** Link expired.\n\n**Resolution path:**\n1. Generated temp password\n')

        # access_update subfolder
        au_dir = os.path.join(d, "access_update")
        os.makedirs(au_dir)
        au_index = {
            "schema_version": 1,
            "category_id": "access_update",
            "tickets": [
                {
                    "id": "ticket_300",
                    "file": "ticket_300.md",
                    "title": "Add Surgeon Access",
                    "summary": "Added surgeon to user's provider list.",
                    "symptoms": ["need access to surgeon"],
                    "category": "access_update",
                },
            ],
        }
        with open(os.path.join(au_dir, "doc_index.json"), "w") as f:
            json.dump(au_index, f)
        with open(os.path.join(au_dir, "ticket_300.md"), "w") as f:
            f.write('---\nzendesk_id: "300"\ncategory: "access_update"\n---\n\n# Add Surgeon\n\n**Problem:** User needs surgeon access.\n\n**Resolution path:**\n1. Updated provider mapping\n')

        yield d


def test_two_stage_retrieval_selects_category_then_tickets(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": ["password_reset"]}'
        ))]),
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_100"]}'
        ))]),
    ]

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="I can't log into Qventus",
        ticket={"subject": "Login Issues", "organization": "TestOrg", "tags": []},
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert "Login Issue" in result
    assert "Locked out" in result
    assert "Expired Link" not in result
    assert len(refs) == 1
    assert refs[0]["zendesk_id"] == "100"
    assert mock_client.chat.completions.create.call_count == 2


def test_two_stage_retrieval_multiple_categories(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": ["password_reset", "access_update"]}'
        ))]),
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_200"]}'
        ))]),
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_300"]}'
        ))]),
    ]

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="password issue and need surgeon access",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert "Expired Link" in result
    assert "Add Surgeon" in result
    assert len(refs) == 2
    assert mock_client.chat.completions.create.call_count == 3


def test_two_stage_retrieval_returns_empty_when_no_categories_match(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = MagicMock(
        choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": []}'
        ))]
    )

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="billing question",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert result == ""
    assert refs == []


def test_two_stage_retrieval_falls_back_on_api_error(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = Exception("API timeout")

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="login issue",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert result == ""
    assert refs == []


def test_two_stage_retrieval_respects_max_chars(past_tickets_dir):
    from backend.products.periop.context import _retrieve_past_ticket_examples

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": ["password_reset"]}'
        ))]),
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_100", "ticket_200"]}'
        ))]),
    ]

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=past_tickets_dir,
        ticket_text="login issue",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
        max_chars=200,
    )

    assert "Login Issue" in result


def test_two_stage_retrieval_none_path():
    from backend.products.periop.context import _retrieve_past_ticket_examples

    result, refs = _retrieve_past_ticket_examples(
        past_tickets_path=None,
        ticket_text="anything",
        ticket=None,
        nano_client=MagicMock(),
        nano_model="gpt-5.4-nano",
    )

    assert result == ""
    assert refs == []


def test_context_provider_returns_past_ticket_examples(past_tickets_dir):
    """PeriopContextProvider.get_context() should return past_ticket_examples."""
    from backend.products.periop.context import PeriopContextProvider

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = [
        # past tickets stage 1
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_category_ids": ["password_reset"]}'
        ))]),
        # past tickets stage 2
        MagicMock(choices=[MagicMock(message=MagicMock(
            content='{"relevant_ticket_ids": ["ticket_100"]}'
        ))]),
    ]

    # Minimal KB and playbook
    kb = {"meta": {}, "entries": []}
    kb_path = os.path.join(past_tickets_dir, "kb.json")
    with open(kb_path, "w") as f:
        json.dump(kb, f)
    pb = {"meta": {"title": "t"}, "issue_types": []}
    pb_path = os.path.join(past_tickets_dir, "pb.json")
    with open(pb_path, "w") as f:
        json.dump(pb, f)

    provider = PeriopContextProvider(
        kb_path=kb_path,
        playbook_path=pb_path,
        past_tickets_path=past_tickets_dir,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )
    ctx = provider.get_context("I can't log in", organization="TestOrg")

    assert "past_ticket_examples" in ctx
    assert "Login Issue" in ctx["past_ticket_examples"]
    assert "relevant_tickets" in ctx
    assert ctx["relevant_tickets"] == ""  # deprecated, should be empty
