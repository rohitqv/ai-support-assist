"""Tests for scripts/build_doc_index.py index generation."""

import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def sample_docs_dir():
    """Temp dir with two sample .md files."""
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "password_reset.md"), "w") as f:
            f.write(
                "---\n"
                "zendesk_doc_scope: always\n"
                "---\n"
                "# Password Reset Investigation\n\n"
                "Step 1: Check Okta status.\n"
                "Step 2: Verify email domain.\n"
            )
        with open(os.path.join(d, "case_duration.md"), "w") as f:
            f.write(
                "---\n"
                "zendesk_doc_scope: conditional\n"
                "zendesk_doc_target_category: timefinder\n"
                "---\n"
                "# Case Duration\n\n"
                "How duration is estimated.\n"
            )
        # Non-md file should be skipped
        with open(os.path.join(d, "notes.json"), "w") as f:
            f.write("{}")
        yield d


def test_build_index_produces_valid_structure(sample_docs_dir):
    from scripts.build_doc_index import build_index

    mock_client = MagicMock()

    def fake_llm_call(*args, **kwargs):
        resp = MagicMock()
        resp.choices = [
            MagicMock(
                message=MagicMock(
                    content=json.dumps(
                        {
                            "title": "Test Title",
                            "summary": "Test summary of the document.",
                            "symptoms": ["symptom one", "symptom two"],
                            "categories": ["user_access"],
                        }
                    )
                )
            )
        ]
        return resp

    mock_client.chat.completions.create.side_effect = fake_llm_call

    index = build_index(sample_docs_dir, mock_client, "gpt-5.4-nano")

    assert index["schema_version"] == 2
    assert "built_at" in index
    assert index["model_used"] == "gpt-5.4-nano"
    assert len(index["articles"]) == 2

    ids = {a["id"] for a in index["articles"]}
    assert "password_reset" in ids
    assert "case_duration" in ids

    for article in index["articles"]:
        assert "summary" in article
        assert "symptoms" in article
        assert isinstance(article["symptoms"], list)
        assert "char_count" in article
        assert article["char_count"] > 0


def test_build_index_preserves_frontmatter_category(sample_docs_dir):
    """If frontmatter has zendesk_doc_target_category, it should appear in categories."""
    from scripts.build_doc_index import build_index

    mock_client = MagicMock()

    def fake_llm_call(*args, **kwargs):
        resp = MagicMock()
        resp.choices = [
            MagicMock(
                message=MagicMock(
                    content=json.dumps(
                        {
                            "title": "T",
                            "summary": "S",
                            "symptoms": ["s"],
                            "categories": ["other"],
                        }
                    )
                )
            )
        ]
        return resp

    mock_client.chat.completions.create.side_effect = fake_llm_call

    index = build_index(sample_docs_dir, mock_client, "gpt-5.4-nano")

    case_dur = next(a for a in index["articles"] if a["id"] == "case_duration")
    # Frontmatter category "timefinder" should be merged into categories
    assert "timefinder" in case_dur["categories"]
