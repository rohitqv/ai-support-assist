# Access Type & Timefinder Classification — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the generic Classification section in the Zendesk sidebar with category-aware access type / Timefinder issue detection, a required-info checklist, and missing-info requests in suggested replies.

**Architecture:** The LLM prompt is updated to classify tickets into two categories (user_access / timefinder) with specific issue types, extract required info fields from ticket text, and ask for missing info in the drafted reply. Tag hints from Zendesk are passed to the LLM. The sidebar UI renders a checklist of required info (present/missing) between the classification badges and the summary.

**Tech Stack:** Python/Flask backend, SQLite, Azure OpenAI, vanilla JS sidebar (iframe.html)

---

### Task 1: Database Schema — Add `category` and `required_info` columns

**Files:**
- Modify: `backend/db/schema.sql`
- Modify: `backend/db/database.py`

- [ ] **Step 1: Update schema.sql with new columns**

In `backend/db/schema.sql`, add `category TEXT` to the tickets table and `required_info TEXT` to ai_responses:

```sql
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
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
```

- [ ] **Step 2: Update `update_ticket_classification()` in database.py to accept `category`**

```python
def update_ticket_classification(conn, zendesk_id, tier, issue_type, summary, category=None):
    conn.execute(
        "UPDATE tickets SET tier=?, issue_type=?, summary=?, category=? WHERE zendesk_id=?",
        (tier, issue_type, summary, category, zendesk_id),
    )
    conn.commit()
```

- [ ] **Step 3: Update `save_ai_response()` to accept `required_info`**

```python
def save_ai_response(conn, ticket_id, drafted_response, suggested_steps, product=None, required_info=None):
    conn.execute(
        "INSERT INTO ai_responses (ticket_id, product, drafted_response, suggested_steps, required_info) VALUES (?, ?, ?, ?, ?)",
        (ticket_id, product, drafted_response, suggested_steps, required_info),
    )
    conn.commit()
```

- [ ] **Step 4: Add migration helper for existing databases**

Add a function at the bottom of `database.py`:

```python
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

    conn.commit()
```

- [ ] **Step 5: Call `migrate_db` during app startup**

In `backend/__init__.py`, after `init_db(...)`, add the migration call. Read `backend/__init__.py` first to find the exact location — add it right after `init_db`:

```python
from backend.db.database import init_db, get_connection, migrate_db

# inside create_app(), after init_db(db_path):
conn = get_connection(db_path)
try:
    migrate_db(conn)
finally:
    conn.close()
```

- [ ] **Step 6: Commit**

```bash
git add backend/db/schema.sql backend/db/database.py backend/__init__.py
git commit -m "feat: add category and required_info columns to DB schema"
```

---

### Task 2: Update LLM Prompt Template

**Files:**
- Modify: `backend/products/periop/prompts/draft_response.txt`

- [ ] **Step 1: Replace the prompt template**

Replace the entire content of `backend/products/periop/prompts/draft_response.txt` with:

```
You are a support assistant for Qventus, a healthcare software company.

Given a support ticket, perform the following:

1. CLASSIFY the ticket into one of two categories:

   A) USER ACCESS — login issues, password resets, access provisioning, account changes.
      Issue types:
      - "New user access" (Tier 2)
      - "Updating existing user" (Tier 2)
      - "Remove existing user access" (Tier 2)
      - "Trouble logging in" (Tier 1)
      - "Other" (Tier 2)

      Required info to extract (for ALL user access issue types):
      - Name
      - Organization
      - Email
      - Job Title

   B) TIMEFINDER — scheduling, block time, surgeon lookup, procedure/CPT issues.
      Issue types:
      - "Cannot find Block time or Open Time" (Tier 2)
        Required info: Surgeon Name, Surgery Date, Procedure Name, Service Line, Case Length, Time Slot Type
      - "Hospital Not Available" (Tier 2)
        Required info: Which hospitals missing, Surgeon Name, Surgery Date, Procedure Name, Service Line, Case Length, Time Slot Type
      - "Scheduling Form" (Tier 1)
        Required info: (none)
      - "Missing CPT codes or Procedures" (Tier 2)
        Required info: Procedure name, Whether used before without issues
      - "Surgeon Provider Not Listed" (Tier 2)
        Required info: Surgeon/provider name, Scheduled at hospital within previous 365 days
      - "Other" (Tier 2)
        Required info: (none — ask for more detail about the issue)

   Tag hint from Zendesk: {tag_hint}
   Use this as a hint but classify based on ticket content if the hint is unclear.

2. EXTRACT required info from the ticket text (subject, description, conversation). For each required field, determine if it is present and extract the value.

3. DRAFT a professional response to the customer:
   - If any required info is MISSING, politely ask for it in the response.
   - Combine the missing-info request naturally with any troubleshooting guidance.

4. Suggest next steps for the support agent.

Context:
- Client: {organization}
- Access managed by: {access_managed_by} (qventus or client)
- EHR system: {ehr}

For User Access tickets:
- If managed by Qventus: suggest specific provisioning/reset steps the support team can take
- If managed by client: draft a response redirecting to the client's IT team with clear next steps

For Timefinder tickets:
- Suggest investigation steps in plain English
- Identify what data points to check

When the user message includes a "Past user-access tickets" section, treat it as real examples from your team: mirror successful resolution patterns and tone, and adapt steps to the current ticket.

When a "User access playbook" section is included below, use it to recognize issue patterns and resolution paths.

Return JSON with:
- "category": "user_access" or "timefinder"
- "tier": integer 1 or 2
- "issue_type": string (one of the types listed above, exactly as written)
- "summary": one sentence summarizing the core issue
- "required_info": object where each key is a required field name and value is {{"present": true/false, "value": "extracted value or null"}}. Only include fields relevant to the detected issue type. If the issue type has no required fields, return an empty object {{}}.
- "drafted_response": a professional email/message response to the customer (include request for missing info if applicable)
- "suggested_steps": an array of strings, each a concrete next step for the support agent

Return ONLY valid JSON, no markdown fences or extra text.
```

- [ ] **Step 2: Commit**

```bash
git add backend/products/periop/prompts/draft_response.txt
git commit -m "feat: update prompt template with category-aware classification and required info extraction"
```

---

### Task 3: Update Orchestrator and Responder to Pass New Fields

**Files:**
- Modify: `backend/products/periop/orchestrator.py`
- Modify: `backend/shared/responder.py`

- [ ] **Step 1: Update responder to forward `category` and `required_info`**

In `backend/shared/responder.py`, update the return dict at the end of `draft_response()` (lines 59-65):

```python
        return {
            "category": parsed.get("category"),
            "tier": parsed.get("tier"),
            "issue_type": parsed.get("issue_type"),
            "summary": parsed.get("summary"),
            "required_info": parsed.get("required_info", {}),
            "drafted_response": parsed.get("drafted_response", ""),
            "suggested_steps": parsed.get("suggested_steps", []),
        }
```

- [ ] **Step 2: Update orchestrator to extract tag hint and pass it to the prompt**

In `backend/products/periop/orchestrator.py`, add a tag hint extraction helper and update `handle_ticket()`.

Add this helper function before `handle_ticket()`:

```python
def _extract_tag_hint(ticket: dict) -> str:
    """Extract category hint from Zendesk tags (user_access__* or timefinder__*)."""
    tags = [t.lower().strip() for t in (ticket.get("tags") or [])]
    for tag in tags:
        if tag.startswith("user_access"):
            return "user_access (tag: " + tag + ")"
        if tag.startswith("timefinder"):
            return "timefinder (tag: " + tag + ")"
    return "unknown (no category tag found)"
```

Then update the `system_prompt` formatting in `handle_ticket()` to include `tag_hint`. Change line 66-69:

```python
    tag_hint = _extract_tag_hint(ticket)
    system_prompt = prompt_template.format(
        organization=ticket.get("organization", "Unknown"),
        access_managed_by=access_managed_by,
        ehr=ehr,
        tag_hint=tag_hint,
    )
```

- [ ] **Step 3: Update orchestrator return dict to include `category` and `required_info`**

Update the return dict in `handle_ticket()` (lines 83-93):

```python
    return {
        "status": "ok",
        "product": "periop",
        "classification": {
            "category": result.get("category"),
            "tier": result.get("tier"),
            "issue_type": result.get("issue_type"),
            "summary": result.get("summary"),
        },
        "required_info": result.get("required_info", {}),
        "drafted_response": result.get("drafted_response", ""),
        "suggested_steps": result.get("suggested_steps", []),
    }
```

- [ ] **Step 4: Commit**

```bash
git add backend/products/periop/orchestrator.py backend/shared/responder.py
git commit -m "feat: pass category, tag hint, and required_info through orchestrator and responder"
```

---

### Task 4: Update Ticket Service to Cache and Return New Fields

**Files:**
- Modify: `backend/shared/ticket_service.py`

- [ ] **Step 1: Update classification storage to include category**

In `ticket_with_ai_response()`, update the classification block (lines 145-156). Replace:

```python
    classification = result.get("classification") or {}
    if classification.get("tier") and not ticket.get("tier"):
        update_ticket_classification(
            conn,
            ticket["zendesk_id"],
            classification["tier"],
            classification.get("issue_type") or "Other",
            classification.get("summary") or "",
        )
        ticket["tier"] = classification.get("tier")
        ticket["issue_type"] = classification.get("issue_type")
        ticket["summary"] = classification.get("summary")
```

With:

```python
    classification = result.get("classification") or {}
    if classification.get("tier") and not ticket.get("tier"):
        update_ticket_classification(
            conn,
            ticket["zendesk_id"],
            classification["tier"],
            classification.get("issue_type") or "Other",
            classification.get("summary") or "",
            category=classification.get("category"),
        )
        ticket["tier"] = classification.get("tier")
        ticket["issue_type"] = classification.get("issue_type")
        ticket["summary"] = classification.get("summary")
        ticket["category"] = classification.get("category")
```

- [ ] **Step 2: Update save_ai_response call to include required_info**

Replace the `save_ai_response` call (lines 158-164):

```python
    required_info = result.get("required_info", {})
    save_ai_response(
        conn,
        ticket_id,
        result.get("drafted_response", ""),
        json.dumps(result.get("suggested_steps", [])),
        product=product_key,
        required_info=json.dumps(required_info) if required_info else None,
    )
    ticket["ai_response"] = {
        "status": "ok",
        "product": product_key,
        "drafted_response": result.get("drafted_response", ""),
        "suggested_steps": result.get("suggested_steps", []),
        "required_info": required_info,
        "generated_at": None,
    }
```

- [ ] **Step 3: Update cached response retrieval to include required_info**

In the cache-hit block (lines 83-91), update the `ai_response` dict:

```python
    if ai_resp:
        req_info_raw = ai_resp.get("required_info")
        ticket["ai_response"] = {
            "status": "ok",
            "product": product_key,
            "drafted_response": ai_resp["drafted_response"],
            "suggested_steps": json.loads(ai_resp["suggested_steps"]) if ai_resp["suggested_steps"] else [],
            "required_info": json.loads(req_info_raw) if req_info_raw else {},
            "generated_at": ai_resp["created_at"],
        }
        return ticket
```

- [ ] **Step 4: Commit**

```bash
git add backend/shared/ticket_service.py
git commit -m "feat: store and return category and required_info through ticket service"
```

---

### Task 5: Update Sidebar UI — Classification + Required Info Checklist

**Files:**
- Modify: `zendesk_app/assets/iframe.html`

- [ ] **Step 1: Add CSS styles for the required info checklist**

Add these styles after the existing `.badge-type` rule (after line 85 in iframe.html):

```css
    /* Required info checklist */
    .req-info-list {
      list-style: none;
      padding: 0;
      margin: 4px 0 0 0;
      font-size: 12px;
    }
    .req-info-list li {
      display: flex;
      align-items: baseline;
      gap: 6px;
      padding: 2px 0;
      line-height: 1.4;
    }
    .req-icon {
      flex-shrink: 0;
      font-size: 11px;
      width: 14px;
      text-align: center;
    }
    .req-icon.present { color: #038153; }
    .req-icon.missing { color: #cc3340; }
    .req-field {
      color: #49545c;
      min-width: 80px;
      font-weight: 600;
      font-size: 11px;
    }
    .req-value {
      color: #2f3941;
      font-size: 12px;
    }
    .req-value.missing {
      color: #87929d;
      font-style: italic;
    }
```

- [ ] **Step 2: Replace the Classification section rendering in renderTicket()**

Replace the classification badges block (lines 243-267 in the JS) — the block starting with `// Classification badges` and ending before `// Summary`. Replace with:

```javascript
      // Classification — tier + issue type badges
      if (t.tier != null || t.issue_type) {
        var sec = document.createElement("div");
        sec.className = "section";
        var label = document.createElement("div");
        label.className = "section-label";
        label.textContent = "Classification";
        sec.appendChild(label);
        var row = document.createElement("div");
        row.className = "badge-row";
        if (t.tier != null) {
          var b = document.createElement("span");
          b.className = "badge " + (t.tier === 1 ? "badge-tier1" : "badge-tier2");
          b.textContent = "Tier " + t.tier;
          row.appendChild(b);
        }
        if (t.issue_type) {
          var bt = document.createElement("span");
          bt.className = "badge badge-type";
          bt.textContent = t.issue_type;
          row.appendChild(bt);
        }
        sec.appendChild(row);
        root.appendChild(sec);
      }

      // Required Info checklist
      var reqInfo = ai.required_info || {};
      var reqKeys = Object.keys(reqInfo);
      if (reqKeys.length > 0) {
        var riSec = document.createElement("div");
        riSec.className = "section";
        var riLabel = document.createElement("div");
        riLabel.className = "section-label";
        riLabel.textContent = "Required Info";
        riSec.appendChild(riLabel);
        var ul = document.createElement("ul");
        ul.className = "req-info-list";
        reqKeys.forEach(function (key) {
          var info = reqInfo[key];
          var li = document.createElement("li");
          var icon = document.createElement("span");
          icon.className = "req-icon " + (info.present ? "present" : "missing");
          icon.textContent = info.present ? "\u2713" : "\u2717";
          li.appendChild(icon);
          var field = document.createElement("span");
          field.className = "req-field";
          field.textContent = key;
          li.appendChild(field);
          var val = document.createElement("span");
          val.className = "req-value" + (info.present ? "" : " missing");
          val.textContent = info.present ? (info.value || "\u2713") : "Missing";
          li.appendChild(val);
          ul.appendChild(li);
        });
        riSec.appendChild(ul);
        root.appendChild(riSec);
      }
```

- [ ] **Step 3: Commit**

```bash
git add zendesk_app/assets/iframe.html
git commit -m "feat: add required info checklist to sidebar UI, replace classification section"
```

---

### Task 6: Manual Testing and Verification

- [ ] **Step 1: Start the Flask app**

```bash
cd /Users/rohityadav/Desktop/analyticsMD/ai-support-assist
python app.py
```

Verify it starts without errors. Check logs for successful migration (`ALTER TABLE` should run on first start if DB exists).

- [ ] **Step 2: Test with a real ticket**

Open a Zendesk ticket that has a `timefinder__*` or `user_access__*` tag. Verify:
1. The sidebar shows the correct category/issue type
2. The required info checklist renders with checkmarks and X marks
3. The suggested reply asks for missing required info
4. The tier badge is correct

- [ ] **Step 3: Test cached response backward compatibility**

Load a ticket that already has a cached AI response. Verify:
1. No crash — `required_info` is null/missing in old cached data
2. Checklist section is simply hidden (no `required_info` keys)
3. Refreshing the ticket regenerates with the new format

- [ ] **Step 4: Final commit with any fixes**

If any fixes were needed during testing, commit them.
