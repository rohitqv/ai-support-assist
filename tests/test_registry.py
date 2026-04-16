import pytest
from backend.products.registry import resolve_product, coming_soon_response


def test_resolve_periop():
    product_key, module = resolve_product({"tags": ["periop"]})
    assert product_key == "periop"
    assert hasattr(module, "handle_ticket")


def test_resolve_inpatient():
    product_key, module = resolve_product({"tags": ["inpatient"]})
    assert product_key == "inpatient"
    assert hasattr(module, "handle_ticket")


def test_resolve_pcc():
    product_key, module = resolve_product({"tags": ["pcc"]})
    assert product_key == "pcc"
    assert hasattr(module, "handle_ticket")


def test_resolve_unknown_returns_none():
    result = resolve_product({"tags": ["billing"]})
    assert result is None


def test_resolve_no_tags_returns_none():
    result = resolve_product({"tags": []})
    assert result is None


def test_resolve_case_insensitive():
    product_key, _ = resolve_product({"tags": ["Periop", "qventus"]})
    assert product_key == "periop"


def test_coming_soon_response_shape():
    resp = coming_soon_response("inpatient")
    assert resp["status"] == "coming_soon"
    assert resp["product"] == "inpatient"
    assert resp["message"] is not None
    assert "coming soon" in resp["message"].lower()
    assert resp["classification"] is None
    assert resp["drafted_response"] is None
    assert resp["suggested_steps"] is None
