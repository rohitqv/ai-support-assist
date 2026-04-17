CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zendesk_id TEXT UNIQUE NOT NULL,
    product TEXT,
    subject TEXT NOT NULL,
    description TEXT,
    organization TEXT,
    status TEXT,
    category TEXT,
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
    product TEXT,
    drafted_response TEXT NOT NULL,
    suggested_steps TEXT,
    required_info TEXT,
    reference_tickets TEXT,  -- JSON array of {zendesk_id, zendesk_url, subject, organization}
    images_detected INTEGER DEFAULT 0,
    image_summaries TEXT,   -- JSON array of strings
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
