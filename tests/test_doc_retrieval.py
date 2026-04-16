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
