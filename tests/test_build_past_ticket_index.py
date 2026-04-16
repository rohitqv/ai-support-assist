"""Tests for the past ticket index build script."""

import json
import pytest


def test_build_ticket_prompt_includes_all_fields():
    from scripts.build_past_ticket_index import _build_ticket_prompt

    entry = {
        "zendesk_id": "44324",
        "zendesk_url": "https://analyticsmd.zendesk.com/agent/tickets/44324",
        "organization": "Allina::All Hospitals",
        "subject": "[Support] Login Issues",
        "description_excerpt": "Having difficulty logging in.",
        "agent_public_replies": ["I have triggered a password reset."],
        "internal_agent_notes": ["Checked Okta logs."],
        "customer_public_messages": ["I can't log in."],
    }
    prompt = _build_ticket_prompt(entry)
    assert "44324" in prompt
    assert "Allina" in prompt
    assert "Login Issues" in prompt
    assert "Having difficulty logging in" in prompt
    assert "triggered a password reset" in prompt
    assert "Checked Okta logs" in prompt
    assert "I can't log in" in prompt


def test_build_ticket_prompt_handles_empty_fields():
    from scripts.build_past_ticket_index import _build_ticket_prompt

    entry = {
        "zendesk_id": "99999",
        "zendesk_url": "",
        "organization": "",
        "subject": "Test",
        "description_excerpt": "",
        "agent_public_replies": [],
        "internal_agent_notes": [],
        "customer_public_messages": [],
    }
    prompt = _build_ticket_prompt(entry)
    assert "99999" in prompt
    assert "Test" in prompt


def test_parse_llm_ticket_result_valid_json():
    from scripts.build_past_ticket_index import _parse_llm_ticket_result

    raw = json.dumps({
        "category": "password_reset",
        "title": "Login Issues",
        "summary": "User locked out.",
        "symptoms": ["can't log in"],
        "problem": "Locked out after password change.",
        "resolution_steps": ["Reset password via Okta"],
        "key_details": ["Client URL: https://example.com"],
        "sample_agent_response": "I have reset your password.",
    })
    result = _parse_llm_ticket_result(raw)
    assert result["category"] == "password_reset"
    assert result["title"] == "Login Issues"
    assert len(result["symptoms"]) == 1


def test_parse_llm_ticket_result_invalid_category_defaults_to_other():
    from scripts.build_past_ticket_index import _parse_llm_ticket_result, CATEGORIES

    raw = json.dumps({
        "category": "made_up_category",
        "title": "T",
        "summary": "S",
        "symptoms": [],
        "problem": "P",
        "resolution_steps": [],
        "key_details": [],
        "sample_agent_response": "",
    })
    result = _parse_llm_ticket_result(raw)
    assert result["category"] == "other"


def test_parse_llm_ticket_result_rejects_invalid_json():
    from scripts.build_past_ticket_index import _parse_llm_ticket_result

    result = _parse_llm_ticket_result("not json at all {{{")
    assert result is None


def test_render_ticket_markdown_has_frontmatter_and_sections():
    from scripts.build_past_ticket_index import _render_ticket_markdown

    entry = {
        "zendesk_id": "44324",
        "zendesk_url": "https://analyticsmd.zendesk.com/agent/tickets/44324",
        "organization": "Allina::All Hospitals",
    }
    llm_result = {
        "category": "password_reset",
        "title": "Login Issues — Password Reset",
        "problem": "User unable to log in after setup.",
        "resolution_steps": ["Triggered Okta reset", "Generated temp password"],
        "key_details": ["Client URL: https://allinahealth.qventus.com/"],
        "sample_agent_response": "I have triggered a password reset for your account.",
    }
    md = _render_ticket_markdown(entry, llm_result)
    assert 'zendesk_id: "44324"' in md
    assert 'category: "password_reset"' in md
    assert "# Login Issues" in md
    assert "**Problem:**" in md
    assert "**Resolution path:**" in md
    assert "Triggered Okta reset" in md
    assert "**Key details:**" in md
    assert "**Sample agent response:**" in md
    assert "I have triggered a password reset" in md


def test_render_ticket_markdown_handles_empty_sections():
    from scripts.build_past_ticket_index import _render_ticket_markdown

    entry = {"zendesk_id": "99", "zendesk_url": "", "organization": ""}
    llm_result = {
        "category": "other",
        "title": "Misc Ticket",
        "problem": "Unknown issue.",
        "resolution_steps": [],
        "key_details": [],
        "sample_agent_response": "",
    }
    md = _render_ticket_markdown(entry, llm_result)
    assert 'zendesk_id: "99"' in md
    assert "# Misc Ticket" in md


def test_build_category_index_schema():
    from scripts.build_past_ticket_index import _build_category_index

    tickets = [
        {
            "zendesk_id": "111",
            "llm": {
                "title": "Login Issue",
                "summary": "User locked out.",
                "symptoms": ["can't log in", "locked out"],
                "category": "password_reset",
            },
        },
        {
            "zendesk_id": "222",
            "llm": {
                "title": "Another Login",
                "summary": "Password expired.",
                "symptoms": ["password expired"],
                "category": "password_reset",
            },
        },
    ]
    index = _build_category_index("password_reset", tickets)
    assert index["category_id"] == "password_reset"
    assert len(index["tickets"]) == 2
    assert index["tickets"][0]["id"] == "ticket_111"
    assert index["tickets"][0]["file"] == "ticket_111.md"
    assert "title" in index["tickets"][0]
    assert "summary" in index["tickets"][0]
    assert "symptoms" in index["tickets"][0]


def test_build_root_index_aggregates_categories():
    from scripts.build_past_ticket_index import _build_root_index

    category_data = {
        "password_reset": {
            "tickets": [
                {"llm": {"symptoms": ["can't log in", "locked out"]}},
                {"llm": {"symptoms": ["password expired", "can't log in"]}},
            ],
        },
        "access_update": {
            "tickets": [
                {"llm": {"symptoms": ["need access to surgeon"]}},
            ],
        },
    }
    index = _build_root_index(category_data)
    assert len(index["categories"]) == 2
    pr = next(c for c in index["categories"] if c["id"] == "password_reset")
    assert pr["ticket_count"] == 2
    # Symptoms should be deduplicated
    assert "can't log in" in pr["symptoms"]
    au = next(c for c in index["categories"] if c["id"] == "access_update")
    assert au["ticket_count"] == 1


def test_build_root_index_empty_input():
    from scripts.build_past_ticket_index import _build_root_index

    index = _build_root_index({})
    assert index["categories"] == []


import os
import tempfile
from unittest.mock import MagicMock


def test_build_past_ticket_index_end_to_end():
    """End-to-end: process a small KB and verify folder structure."""
    from scripts.build_past_ticket_index import build_past_ticket_index

    source = {
        "meta": {"ticket_count_ok": 2},
        "entries": [
            {
                "zendesk_id": "100",
                "zendesk_url": "https://example.com/100",
                "organization": "TestOrg",
                "subject": "Can't log in",
                "description_excerpt": "Password not working",
                "agent_public_replies": ["Reset sent."],
                "internal_agent_notes": [],
                "customer_public_messages": ["Help!"],
            },
            {
                "zendesk_id": "200",
                "zendesk_url": "https://example.com/200",
                "organization": "TestOrg",
                "subject": "Need new user",
                "description_excerpt": "Please set up access for John",
                "agent_public_replies": ["Done."],
                "internal_agent_notes": [],
                "customer_public_messages": ["New hire."],
            },
        ],
    }

    mock_client = MagicMock()
    # First call: classify ticket 100 as password_reset
    # Second call: classify ticket 200 as user_provisioning
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[MagicMock(message=MagicMock(content=json.dumps({
            "category": "password_reset",
            "title": "Login Issue",
            "summary": "User locked out.",
            "symptoms": ["can't log in"],
            "problem": "Password not working.",
            "resolution_steps": ["Reset password"],
            "key_details": [],
            "sample_agent_response": "Reset sent.",
        })))]),
        MagicMock(choices=[MagicMock(message=MagicMock(content=json.dumps({
            "category": "user_provisioning",
            "title": "New User Setup",
            "summary": "Set up new user.",
            "symptoms": ["new user"],
            "problem": "Need access for new hire.",
            "resolution_steps": ["Created account"],
            "key_details": [],
            "sample_agent_response": "Done.",
        })))]),
    ]

    with tempfile.TemporaryDirectory() as out_dir:
        build_past_ticket_index(source, out_dir, mock_client, "nano-model")

        # Root index
        root_index_path = os.path.join(out_dir, "doc_index.json")
        assert os.path.isfile(root_index_path)
        root_index = json.load(open(root_index_path))
        assert len(root_index["categories"]) == 2

        # Category subfolders
        pr_dir = os.path.join(out_dir, "password_reset")
        assert os.path.isdir(pr_dir)
        assert os.path.isfile(os.path.join(pr_dir, "ticket_100.md"))
        assert os.path.isfile(os.path.join(pr_dir, "doc_index.json"))

        up_dir = os.path.join(out_dir, "user_provisioning")
        assert os.path.isdir(up_dir)
        assert os.path.isfile(os.path.join(up_dir, "ticket_200.md"))

        # Verify ticket markdown content
        md = open(os.path.join(pr_dir, "ticket_100.md")).read()
        assert 'zendesk_id: "100"' in md
        assert "Login Issue" in md
