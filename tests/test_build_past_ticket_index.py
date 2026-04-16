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
