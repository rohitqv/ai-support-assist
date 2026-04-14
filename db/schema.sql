CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zendesk_id TEXT UNIQUE NOT NULL,
    subject TEXT NOT NULL,
    description TEXT,
    organization TEXT,
    status TEXT,
    tier INTEGER,
    issue_type TEXT,
    summary TEXT,
    zendesk_url TEXT,
    created_at TEXT,
    updated_at TEXT,
    fetched_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ai_responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
    drafted_response TEXT NOT NULL,
    suggested_steps TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS fetch_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fetched_at TEXT DEFAULT CURRENT_TIMESTAMP,
    ticket_count INTEGER,
    new_tickets INTEGER,
    updated_tickets INTEGER
);
