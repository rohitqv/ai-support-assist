import os
import sqlite3

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def get_connection(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


get_db = get_connection


def close_db(conn):
    if conn:
        conn.close()


def init_db(db_path):
    os.makedirs(os.path.dirname(os.path.abspath(db_path)) or ".", exist_ok=True)
    conn = get_connection(db_path)
    with open(SCHEMA_PATH, "r") as f:
        conn.executescript(f.read())
    conn.close()


def upsert_ticket(conn, ticket):
    conn.execute(
        """INSERT INTO tickets (zendesk_id, product, subject, description, organization, status, zendesk_url, created_at, updated_at)
        VALUES (:zendesk_id, :product, :subject, :description, :organization, :status, :zendesk_url, :created_at, :updated_at)
        ON CONFLICT(zendesk_id) DO UPDATE SET
            product=excluded.product,
            subject=excluded.subject,
            description=excluded.description,
            organization=excluded.organization,
            status=excluded.status,
            updated_at=excluded.updated_at,
            fetched_at=CURRENT_TIMESTAMP
        """,
        ticket,
    )
    conn.commit()


def update_ticket_classification(conn, zendesk_id, tier, issue_type, summary, category=None):
    conn.execute(
        "UPDATE tickets SET tier=?, issue_type=?, summary=?, category=? WHERE zendesk_id=?",
        (tier, issue_type, summary, category, zendesk_id),
    )
    conn.commit()


def get_ticket_by_id(conn, ticket_id):
    row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return dict(row) if row else None


def get_ticket_by_zendesk_id(conn, zendesk_id):
    row = conn.execute(
        "SELECT * FROM tickets WHERE zendesk_id = ?",
        (str(zendesk_id),),
    ).fetchone()
    return dict(row) if row else None


def get_ai_response(conn, ticket_id, product=None):
    if product is not None:
        row = conn.execute(
            "SELECT * FROM ai_responses WHERE ticket_id = ? AND product = ? ORDER BY created_at DESC LIMIT 1",
            (ticket_id, product),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM ai_responses WHERE ticket_id = ? ORDER BY created_at DESC LIMIT 1",
            (ticket_id,),
        ).fetchone()
    return dict(row) if row else None


def save_ai_response(
    conn,
    ticket_id,
    drafted_response,
    suggested_steps,
    product=None,
    required_info=None,
    reference_tickets=None,
    images_detected=0,
    image_summaries=None,
):
    conn.execute(
        """INSERT INTO ai_responses (ticket_id, product, drafted_response, suggested_steps, required_info, reference_tickets, images_detected, image_summaries)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (ticket_id, product, drafted_response, suggested_steps, required_info, reference_tickets, images_detected, image_summaries),
    )
    conn.commit()


def clear_ai_responses(conn, product=None):
    """Remove cached LLM drafts. If ``product`` is set, only that product's rows are deleted."""
    if product is not None:
        cur = conn.execute("DELETE FROM ai_responses WHERE product = ?", (product,))
    else:
        cur = conn.execute("DELETE FROM ai_responses")
    conn.commit()
    return cur.rowcount


def clear_ai_response_for_ticket(conn, ticket_id, product=None):
    """Remove cached AI response for a ticket; optionally scoped to one product."""
    if product is not None:
        cur = conn.execute(
            "DELETE FROM ai_responses WHERE ticket_id = ? AND product = ?",
            (ticket_id, product),
        )
    else:
        cur = conn.execute("DELETE FROM ai_responses WHERE ticket_id = ?", (ticket_id,))
    conn.commit()
    return cur.rowcount


def migrate_db(conn):
    """Add columns introduced after initial schema. Safe to call repeatedly."""
    cur = conn.execute("PRAGMA table_info(tickets)")
    ticket_cols = {row[1] for row in cur.fetchall()}
    if "category" not in ticket_cols:
        conn.execute("ALTER TABLE tickets ADD COLUMN category TEXT")

    cur = conn.execute("PRAGMA table_info(ai_responses)")
    ai_cols = {row[1] for row in cur.fetchall()}
    if "required_info" not in ai_cols:
        conn.execute("ALTER TABLE ai_responses ADD COLUMN required_info TEXT")
    if "reference_tickets" not in ai_cols:
        conn.execute("ALTER TABLE ai_responses ADD COLUMN reference_tickets TEXT")
    if "images_detected" not in ai_cols:
        conn.execute("ALTER TABLE ai_responses ADD COLUMN images_detected INTEGER DEFAULT 0")
    if "image_summaries" not in ai_cols:
        conn.execute("ALTER TABLE ai_responses ADD COLUMN image_summaries TEXT")

    conn.commit()
