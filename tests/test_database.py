import os
import tempfile
import pytest
from db.database import init_db, get_db, close_db


@pytest.fixture
def db_path():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    yield path
    os.unlink(path)


def test_init_db_creates_tables(db_path):
    init_db(db_path)
    conn = get_db(db_path)
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    tables = [row[0] for row in cursor.fetchall()]
    close_db(conn)
    assert "tickets" in tables
    assert "ai_responses" in tables
    assert "fetch_log" in tables


def test_upsert_ticket(db_path):
    init_db(db_path)
    conn = get_db(db_path)
    from db.database import upsert_ticket
    upsert_ticket(conn, {
        "zendesk_id": "12345",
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
