"""Tests for investigation docs loading in PeriopContextProvider."""

import json
import os
import tempfile

import pytest

from backend.products.periop.context import PeriopContextProvider


@pytest.fixture()
def tmp_knowledge_dir():
    """Create a temporary knowledge directory with KB, playbook, and zendesk_docs."""
    with tempfile.TemporaryDirectory() as d:
        # Minimal KB
        kb = {
            "meta": {"ticket_count_ok": 1},
            "entries": [
                {
                    "zendesk_id": "111",
                    "zendesk_url": "https://analyticsmd.zendesk.com/agent/tickets/111",
                    "organization": "TestOrg",
                    "subject": "Login issue",
                    "description_excerpt": "Cannot log in",
                    "agent_public_replies": ["Reset password sent."],
                    "internal_agent_notes": [],
                    "customer_public_messages": ["I cannot log in"],
                }
            ],
        }
        kb_path = os.path.join(d, "user_access_kb.json")
        with open(kb_path, "w") as f:
            json.dump(kb, f)

        # Minimal playbook
        playbook = {"meta": {"title": "Test playbook"}, "issue_types": []}
        pb_path = os.path.join(d, "user_access_ai_playbook.json")
        with open(pb_path, "w") as f:
            json.dump(playbook, f)

        # Zendesk docs folder with sample docs
        docs_dir = os.path.join(d, "zendesk_docs")
        os.makedirs(docs_dir)
        with open(os.path.join(docs_dir, "password_reset.md"), "w") as f:
            f.write("# Password Reset Investigation\n\nStep 1: Check Okta status.\nStep 2: Verify email domain.\n")
        with open(os.path.join(docs_dir, "new_user.md"), "w") as f:
            f.write("# New User Provisioning\n\nStep 1: Confirm org.\nStep 2: Create account.\n")
        # Non-doc file should be ignored
        with open(os.path.join(docs_dir, "notes.json"), "w") as f:
            f.write("{}")

        yield d


def test_get_context_includes_investigation_docs(tmp_knowledge_dir):
    provider = PeriopContextProvider(
        kb_path=os.path.join(tmp_knowledge_dir, "user_access_kb.json"),
        playbook_path=os.path.join(tmp_knowledge_dir, "user_access_ai_playbook.json"),
        docs_path=os.path.join(tmp_knowledge_dir, "zendesk_docs"),
    )
    ctx = provider.get_context("login issue password reset", organization="TestOrg")
    assert "investigation_docs" in ctx
    assert "Password Reset Investigation" in ctx["investigation_docs"]
    assert "New User Provisioning" in ctx["investigation_docs"]


def test_get_context_no_docs_folder():
    """When docs_path doesn't exist, investigation_docs should be empty string."""
    with tempfile.TemporaryDirectory() as d:
        kb = {"meta": {}, "entries": []}
        kb_path = os.path.join(d, "kb.json")
        with open(kb_path, "w") as f:
            json.dump(kb, f)
        pb = {"meta": {"title": "t"}, "issue_types": []}
        pb_path = os.path.join(d, "pb.json")
        with open(pb_path, "w") as f:
            json.dump(pb, f)

        provider = PeriopContextProvider(
            kb_path=kb_path,
            playbook_path=pb_path,
            docs_path=os.path.join(d, "nonexistent"),
        )
        ctx = provider.get_context("test", organization=None)
        assert ctx["investigation_docs"] == ""


def test_get_context_empty_docs_folder():
    """When docs folder exists but is empty, investigation_docs should be empty string."""
    with tempfile.TemporaryDirectory() as d:
        kb = {"meta": {}, "entries": []}
        kb_path = os.path.join(d, "kb.json")
        with open(kb_path, "w") as f:
            json.dump(kb, f)
        pb = {"meta": {"title": "t"}, "issue_types": []}
        pb_path = os.path.join(d, "pb.json")
        with open(pb_path, "w") as f:
            json.dump(pb, f)
        docs_dir = os.path.join(d, "zendesk_docs")
        os.makedirs(docs_dir)

        provider = PeriopContextProvider(
            kb_path=kb_path,
            playbook_path=pb_path,
            docs_path=docs_dir,
        )
        ctx = provider.get_context("test", organization=None)
        assert ctx["investigation_docs"] == ""


def test_get_context_returns_kb_references(tmp_knowledge_dir):
    """get_context should return kb_references with zendesk_id and url for matched entries."""
    provider = PeriopContextProvider(
        kb_path=os.path.join(tmp_knowledge_dir, "user_access_kb.json"),
        playbook_path=os.path.join(tmp_knowledge_dir, "user_access_ai_playbook.json"),
        docs_path=os.path.join(tmp_knowledge_dir, "zendesk_docs"),
    )
    ctx = provider.get_context("login issue cannot log in", organization="TestOrg")
    assert "kb_references" in ctx
    assert isinstance(ctx["kb_references"], list)
    assert len(ctx["kb_references"]) > 0
    ref = ctx["kb_references"][0]
    assert ref["zendesk_id"] == "111"
    assert "zendesk_url" in ref
    assert "subject" in ref


def test_conditional_investigation_doc_excluded_without_match(tmp_knowledge_dir):
    docs_dir = os.path.join(tmp_knowledge_dir, "zendesk_docs")
    with open(os.path.join(docs_dir, "gated_timefinder.md"), "w") as f:
        f.write(
            "---\n"
            "zendesk_doc_scope: conditional\n"
            "zendesk_doc_match_tag_substring: timefinder\n"
            "zendesk_doc_match_text_any: block time|open time\n"
            "---\n"
            "# Gated doc\n\nOnly for timefinder / block issues.\n"
        )
    provider = PeriopContextProvider(
        kb_path=os.path.join(tmp_knowledge_dir, "user_access_kb.json"),
        playbook_path=os.path.join(tmp_knowledge_dir, "user_access_ai_playbook.json"),
        docs_path=docs_dir,
    )
    ctx = provider.get_context(
        "unrelated billing question",
        organization="TestOrg",
        ticket={"tags": ["billing"]},
    )
    assert "Gated doc" not in ctx["investigation_docs"]


def test_conditional_investigation_doc_included_with_tag(tmp_knowledge_dir):
    docs_dir = os.path.join(tmp_knowledge_dir, "zendesk_docs")
    with open(os.path.join(docs_dir, "gated_timefinder.md"), "w") as f:
        f.write(
            "---\n"
            "zendesk_doc_scope: conditional\n"
            "zendesk_doc_target_category: timefinder\n"
            "zendesk_doc_target_tier: 2\n"
            "zendesk_doc_target_issue_type: Cannot find Block time or Open Time\n"
            "zendesk_doc_match_tag_substring: timefinder\n"
            "zendesk_doc_match_text_any: block time|open time\n"
            "---\n"
            "# Gated doc\n\nOnly for timefinder / block issues.\n"
        )
    provider = PeriopContextProvider(
        kb_path=os.path.join(tmp_knowledge_dir, "user_access_kb.json"),
        playbook_path=os.path.join(tmp_knowledge_dir, "user_access_ai_playbook.json"),
        docs_path=docs_dir,
    )
    ctx = provider.get_context(
        "help",
        organization="TestOrg",
        ticket={"tags": ["timefinder__cannot_find_block"]},
    )
    assert "Gated doc" in ctx["investigation_docs"]
    assert "Target classification" in ctx["investigation_docs"]


def test_conditional_investigation_doc_included_with_text_keywords(tmp_knowledge_dir):
    docs_dir = os.path.join(tmp_knowledge_dir, "zendesk_docs")
    with open(os.path.join(docs_dir, "gated_timefinder.md"), "w") as f:
        f.write(
            "---\n"
            "zendesk_doc_scope: conditional\n"
            "zendesk_doc_match_text_any: block time|open time\n"
            "---\n"
            "# Gated doc\n\nBody.\n"
        )
    provider = PeriopContextProvider(
        kb_path=os.path.join(tmp_knowledge_dir, "user_access_kb.json"),
        playbook_path=os.path.join(tmp_knowledge_dir, "user_access_ai_playbook.json"),
        docs_path=docs_dir,
    )
    ctx = provider.get_context(
        "I cannot find any open time in TimeFinder for next week",
        organization="TestOrg",
        ticket=None,
    )
    assert "Gated doc" in ctx["investigation_docs"]
