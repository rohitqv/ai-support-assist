import os
import sqlite3

SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def get_db(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def close_db(conn):
    if conn:
        conn.close()


def init_db(db_path):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = get_db(db_path)
    with open(SCHEMA_PATH, "r") as f:
        conn.executescript(f.read())
    conn.close()


def upsert_ticket(conn, ticket):
    conn.execute(
        """INSERT INTO tickets (zendesk_id, subject, description, organization, status, zendesk_url, created_at, updated_at)
        VALUES (:zendesk_id, :subject, :description, :organization, :status, :zendesk_url, :created_at, :updated_at)
        ON CONFLICT(zendesk_id) DO UPDATE SET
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


def update_ticket_classification(conn, zendesk_id, tier, issue_type, summary):
    conn.execute(
        "UPDATE tickets SET tier=?, issue_type=?, summary=? WHERE zendesk_id=?",
        (tier, issue_type, summary, zendesk_id),
    )
    conn.commit()


def get_tickets(conn, tier=None, org=None, search=None, sort_by="updated_at", sort_order="desc"):
    query = "SELECT * FROM tickets WHERE 1=1"
    params = []

    if tier and tier != "all":
        query += " AND tier = ?"
        params.append(int(tier))
    if org:
        query += " AND organization LIKE ?"
        params.append(f"%{org}%")
    if search:
        query += " AND (subject LIKE ? OR description LIKE ?)"
        params.append(f"%{search}%")
        params.append(f"%{search}%")

    allowed_sort = {"updated_at", "created_at", "zendesk_id", "organization", "tier"}
    if sort_by not in allowed_sort:
        sort_by = "updated_at"
    sort_order = "ASC" if sort_order.upper() == "ASC" else "DESC"
    query += f" ORDER BY {sort_by} {sort_order}"

    return [dict(row) for row in conn.execute(query, params).fetchall()]


def get_ticket_by_id(conn, ticket_id):
    row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return dict(row) if row else None


def get_ticket_by_zendesk_id(conn, zendesk_id):
    row = conn.execute(
        "SELECT * FROM tickets WHERE zendesk_id = ?",
        (str(zendesk_id),),
    ).fetchone()
    return dict(row) if row else None


def get_ai_response(conn, ticket_id):
    row = conn.execute(
        "SELECT * FROM ai_responses WHERE ticket_id = ? ORDER BY created_at DESC LIMIT 1",
        (ticket_id,),
    ).fetchone()
    return dict(row) if row else None


def save_ai_response(conn, ticket_id, drafted_response, suggested_steps):
    conn.execute(
        "INSERT INTO ai_responses (ticket_id, drafted_response, suggested_steps) VALUES (?, ?, ?)",
        (ticket_id, drafted_response, suggested_steps),
    )
    conn.commit()


def clear_ai_responses(conn):
    """Remove all cached LLM drafts so the next view regenerates with current prompts/playbook."""
    cur = conn.execute("DELETE FROM ai_responses")
    conn.commit()
    return cur.rowcount


def get_last_fetch_time(conn):
    row = conn.execute(
        "SELECT fetched_at FROM fetch_log ORDER BY fetched_at DESC LIMIT 1"
    ).fetchone()
    return row["fetched_at"] if row else None


def log_fetch(conn, ticket_count, new_tickets, updated_tickets):
    conn.execute(
        "INSERT INTO fetch_log (ticket_count, new_tickets, updated_tickets) VALUES (?, ?, ?)",
        (ticket_count, new_tickets, updated_tickets),
    )
    conn.commit()


def get_ticket_counts(conn):
    total = conn.execute("SELECT COUNT(*) as c FROM tickets").fetchone()["c"]
    tier1 = conn.execute("SELECT COUNT(*) as c FROM tickets WHERE tier = 1").fetchone()["c"]
    tier2 = conn.execute("SELECT COUNT(*) as c FROM tickets WHERE tier = 2").fetchone()["c"]
    return {"total": total, "tier1_count": tier1, "tier2_count": tier2}


def get_unclassified_tickets(conn):
    rows = conn.execute(
        "SELECT * FROM tickets WHERE tier IS NULL"
    ).fetchall()
    return [dict(row) for row in rows]
