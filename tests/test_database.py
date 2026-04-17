import os
import tempfile
import pytest
from backend.db.database import init_db, get_connection, get_db, close_db


@pytest.fixture
def db_path():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield path
    os.unlink(path)


def test_init_db_creates_tables(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    tables = [row[0] for row in cursor.fetchall()]
    close_db(conn)
    assert "tickets" in tables
    assert "ai_responses" in tables


def test_get_db_is_alias_for_get_connection(db_path):
    assert get_db is get_connection


def test_upsert_ticket(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    from backend.db.database import upsert_ticket
    upsert_ticket(conn, {
        "zendesk_id": "12345",
        "product": "periop",
        "subject": "Test ticket",
        "description": "A test",
        "organization": "TestOrg",
        "status": "open",
        "zendesk_url": "https://example.com/12345",
        "created_at": "2026-04-13T10:00:00Z",
        "updated_at": "2026-04-13T10:00:00Z",
    })
    row = conn.execute("SELECT * FROM tickets WHERE zendesk_id = '12345'").fetchone()
    close_db(conn)
    assert row is not None
    assert row["subject"] == "Test ticket"
    assert row["product"] == "periop"


def test_ai_response_scoped_by_product(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    from backend.db.database import upsert_ticket, save_ai_response, get_ai_response

    upsert_ticket(conn, {
        "zendesk_id": "99999",
        "product": "periop",
        "subject": "Product scoping test",
        "description": "Testing product-scoped AI responses",
        "organization": "TestOrg",
        "status": "open",
        "zendesk_url": "https://example.com/99999",
        "created_at": "2026-04-15T10:00:00Z",
        "updated_at": "2026-04-15T10:00:00Z",
    })
    ticket_row = conn.execute("SELECT id FROM tickets WHERE zendesk_id = '99999'").fetchone()
    ticket_id = ticket_row["id"]

    save_ai_response(conn, ticket_id, "Periop draft response", "Periop steps", product="periop")
    save_ai_response(conn, ticket_id, "Inpatient draft response", "Inpatient steps", product="inpatient")

    periop_resp = get_ai_response(conn, ticket_id, product="periop")
    assert periop_resp is not None
    assert periop_resp["drafted_response"] == "Periop draft response"
    assert periop_resp["product"] == "periop"

    inpatient_resp = get_ai_response(conn, ticket_id, product="inpatient")
    assert inpatient_resp is not None
    assert inpatient_resp["drafted_response"] == "Inpatient draft response"
    assert inpatient_resp["product"] == "inpatient"

    any_resp = get_ai_response(conn, ticket_id)
    assert any_resp is not None
    assert any_resp["drafted_response"] in ("Periop draft response", "Inpatient draft response")

    close_db(conn)


def test_save_ai_response_reference_tickets_json(db_path):
    import json

    init_db(db_path)
    conn = get_connection(db_path)
    from backend.db.database import upsert_ticket, save_ai_response, get_ai_response

    upsert_ticket(conn, {
        "zendesk_id": "77777",
        "product": "periop",
        "subject": "Ref tickets test",
        "description": "x",
        "organization": "Org",
        "status": "open",
        "zendesk_url": "https://example.com/77777",
        "created_at": "2026-04-16T10:00:00Z",
        "updated_at": "2026-04-16T10:00:00Z",
    })
    ticket_id = conn.execute("SELECT id FROM tickets WHERE zendesk_id = '77777'").fetchone()["id"]
    refs = [{"zendesk_id": "111", "zendesk_url": "https://z/t/111", "subject": "S", "organization": "O"}]
    save_ai_response(
        conn,
        ticket_id,
        "draft",
        '["a"]',
        product="periop",
        reference_tickets=json.dumps(refs),
    )
    row = get_ai_response(conn, ticket_id, product="periop")
    assert row is not None
    assert json.loads(row["reference_tickets"]) == refs
    close_db(conn)
