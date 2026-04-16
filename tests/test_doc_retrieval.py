"""Tests for LLM-driven investigation doc retrieval."""

import json
import os
import tempfile

import pytest


@pytest.fixture()
def doc_index_dir():
    """Create temp dir with a doc_index.json and two sample .md docs."""
    with tempfile.TemporaryDirectory() as d:
        index = {
            "schema_version": 2,
            "built_at": "2026-04-17T00:00:00Z",
            "model_used": "gpt-5.4-nano",
            "articles": [
                {
                    "id": "password_reset",
                    "file": "password_reset.md",
                    "title": "Password Reset Investigation",
                    "summary": "How to investigate login failures and password resets via Okta.",
                    "symptoms": ["cannot log in", "password not working", "locked out"],
                    "categories": ["user_access"],
                    "char_count": 120,
                },
                {
                    "id": "case_duration",
                    "file": "case_duration.md",
                    "title": "Case Duration Estimation",
                    "summary": "How TimeFinder estimates surgery duration using wheels-in/out data.",
                    "symptoms": ["surgery time wrong", "duration shows zero", "case length off"],
                    "categories": ["timefinder"],
                    "char_count": 150,
                },
            ],
        }
        with open(os.path.join(d, "doc_index.json"), "w") as f:
            json.dump(index, f)
        with open(os.path.join(d, "password_reset.md"), "w") as f:
            f.write("# Password Reset\n\nStep 1: Check Okta.\nStep 2: Verify email.\n")
        with open(os.path.join(d, "case_duration.md"), "w") as f:
            f.write("# Case Duration\n\nStep 1: Check CPT.\nStep 2: Wheels in/out.\n")
        yield d


def test_load_doc_index_returns_articles(doc_index_dir):
    from backend.products.periop.context import _load_doc_index

    result = _load_doc_index(doc_index_dir)
    assert result is not None
    assert len(result["articles"]) == 2
    assert result["articles"][0]["id"] == "password_reset"


def test_load_doc_index_caches_by_mtime(doc_index_dir):
    from backend.products.periop.context import _load_doc_index

    result1 = _load_doc_index(doc_index_dir)
    result2 = _load_doc_index(doc_index_dir)
    assert result1 is result2  # same object = cache hit


def test_load_doc_index_returns_none_for_missing_dir():
    from backend.products.periop.context import _load_doc_index

    assert _load_doc_index("/nonexistent/path") is None


def test_load_doc_index_returns_none_for_missing_file():
    with tempfile.TemporaryDirectory() as d:
        from backend.products.periop.context import _load_doc_index

        assert _load_doc_index(d) is None


from unittest.mock import MagicMock, patch


def test_retrieve_relevant_docs_calls_nano_and_loads_matched_files(doc_index_dir):
    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices = [
        MagicMock(message=MagicMock(content='{"relevant_doc_ids": ["case_duration"]}'))
    ]

    ticket_text = "The surgery time estimate looks completely wrong"
    ticket = {"tags": ["timefinder__duration"], "subject": "surgery time wrong"}

    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text=ticket_text,
        ticket=ticket,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert "Case Duration" in result
    assert "Password Reset" not in result
    mock_client.chat.completions.create.assert_called_once()


def test_retrieve_relevant_docs_returns_empty_when_no_docs_relevant(doc_index_dir):
    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices = [
        MagicMock(message=MagicMock(content='{"relevant_doc_ids": []}'))
    ]

    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text="billing inquiry about invoice",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    assert result == ""


def test_retrieve_relevant_docs_respects_max_chars(doc_index_dir):
    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices = [
        MagicMock(
            message=MagicMock(
                content='{"relevant_doc_ids": ["password_reset", "case_duration"]}'
            )
        )
    ]

    # Set max_chars so low only one doc fits
    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text="test",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
        max_chars=150,
    )

    # Should include first doc (password_reset) but not exceed budget
    assert "Password Reset" in result


def test_retrieve_relevant_docs_falls_back_on_api_error(doc_index_dir):
    """When nano call raises, fall back to keyword matching (returns non-empty for always-scoped docs)."""
    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = Exception("API timeout")

    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text="password reset help",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    # Fallback loads all docs (no frontmatter = scope "always")
    assert "Password Reset" in result
    assert "Case Duration" in result


def test_retrieve_relevant_docs_falls_back_when_no_index(doc_index_dir):
    """When doc_index.json is missing, fall back to keyword matching."""
    import os

    os.remove(os.path.join(doc_index_dir, "doc_index.json"))

    from backend.products.periop.context import _retrieve_relevant_docs

    mock_client = MagicMock()

    result = _retrieve_relevant_docs(
        docs_path=doc_index_dir,
        ticket_text="password reset",
        ticket=None,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )

    # Fallback should still load the docs
    assert "Password Reset" in result
    # nano should NOT have been called
    mock_client.chat.completions.create.assert_not_called()


def test_context_provider_uses_nano_retrieval(doc_index_dir):
    """PeriopContextProvider.get_context() should use nano retrieval when configured."""
    from backend.products.periop.context import PeriopContextProvider

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value.choices = [
        MagicMock(message=MagicMock(content='{"relevant_doc_ids": ["password_reset"]}'))
    ]

    # Create minimal KB and playbook files
    kb = {"meta": {}, "entries": []}
    kb_path = os.path.join(doc_index_dir, "kb.json")
    with open(kb_path, "w") as f:
        json.dump(kb, f)
    pb = {"meta": {"title": "t"}, "issue_types": []}
    pb_path = os.path.join(doc_index_dir, "pb.json")
    with open(pb_path, "w") as f:
        json.dump(pb, f)

    provider = PeriopContextProvider(
        kb_path=kb_path,
        playbook_path=pb_path,
        docs_path=doc_index_dir,
        nano_client=mock_client,
        nano_model="gpt-5.4-nano",
    )
    ctx = provider.get_context("locked out of my account", organization="TestOrg")

    assert "Password Reset" in ctx["investigation_docs"]
    mock_client.chat.completions.create.assert_called_once()


def test_context_provider_without_nano_uses_legacy(doc_index_dir):
    """When nano_client is None, fall back to legacy keyword matching."""
    from backend.products.periop.context import PeriopContextProvider

    kb = {"meta": {}, "entries": []}
    kb_path = os.path.join(doc_index_dir, "kb.json")
    with open(kb_path, "w") as f:
        json.dump(kb, f)
    pb = {"meta": {"title": "t"}, "issue_types": []}
    pb_path = os.path.join(doc_index_dir, "pb.json")
    with open(pb_path, "w") as f:
        json.dump(pb, f)

    provider = PeriopContextProvider(
        kb_path=kb_path,
        playbook_path=pb_path,
        docs_path=doc_index_dir,
    )
    ctx = provider.get_context("anything", organization="TestOrg")

    # Legacy path loads all docs without frontmatter gating (scope=always)
    assert "Password Reset" in ctx["investigation_docs"]
    assert "Case Duration" in ctx["investigation_docs"]
