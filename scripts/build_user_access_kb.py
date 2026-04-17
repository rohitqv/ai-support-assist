#!/usr/bin/env python3
"""Build data/knowledge/user_access_kb.json from User Access Tickets.xlsx + Zendesk.

Requires: ZENDESK_URL, ZENDESK_EMAIL, ZENDESK_API_TOKEN, openpyxl, and network access.

Usage:
  python scripts/build_user_access_kb.py
  python scripts/build_user_access_kb.py --limit 10   # smoke test
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Project root
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from config import Config
from backend.shared.zendesk import ZendeskClient

DEFAULT_XLSX = ROOT / ".docs" / ".ticket-list" / "User Access Tickets.xlsx"
OUT_PATH = ROOT / "data" / "knowledge" / "periop" / "user_access_kb.json"


def read_ticket_ids_from_xlsx(path: Path):
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        return []
    header = rows[0]
    id_col = 0
    org_col = 1 if len(header) > 1 else None
    subj_col = 2 if len(header) > 2 else None
    out = []
    for row in rows[1:]:
        if not row or row[0] is None:
            continue
        tid = str(row[id_col]).strip()
        if not tid.isdigit():
            continue
        org = str(row[org_col]).strip() if org_col is not None and row[org_col] else ""
        subj = str(row[subj_col]).strip() if subj_col is not None and row[subj_col] else ""
        out.append({"zendesk_id": tid, "organization": org, "subject": subj})
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--xlsx", type=Path, default=DEFAULT_XLSX)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    parser.add_argument("--limit", type=int, default=0, help="Max tickets (0 = all)")
    parser.add_argument("--sleep", type=float, default=0.15, help="Seconds between API calls")
    args = parser.parse_args()

    if not Config.ZENDESK_URL or not Config.ZENDESK_EMAIL or not Config.ZENDESK_API_TOKEN:
        print("Missing ZENDESK_URL, ZENDESK_EMAIL, or ZENDESK_API_TOKEN in environment", file=sys.stderr)
        sys.exit(1)

    rows = read_ticket_ids_from_xlsx(args.xlsx)
    if args.limit:
        rows = rows[: args.limit]

    zd = ZendeskClient(Config.ZENDESK_URL, Config.ZENDESK_EMAIL, Config.ZENDESK_API_TOKEN)
    entries = []
    errors = []

    for i, row in enumerate(rows):
        tid = row["zendesk_id"]
        try:
            data = zd.get_ticket_for_knowledge(tid)
            entry = {
                "zendesk_id": data["zendesk_id"],
                "zendesk_url": data["zendesk_url"],
                "organization": data.get("organization") or row.get("organization", ""),
                "subject": data.get("subject") or row.get("subject", ""),
                "description_excerpt": (data.get("description") or "")[:2000],
                "agent_public_replies": data.get("agent_public_replies") or [],
                "internal_agent_notes": data.get("internal_agent_notes") or [],
                "customer_public_messages": data.get("customer_public_messages") or [],
            }
            entries.append(entry)
        except Exception as e:
            errors.append({"zendesk_id": tid, "error": str(e)})

        if args.sleep:
            time.sleep(args.sleep)
        if (i + 1) % 50 == 0:
            print(f"... {i + 1}/{len(rows)}", flush=True)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    try:
        src_rel = str(args.xlsx.relative_to(ROOT))
    except ValueError:
        src_rel = str(args.xlsx)
    payload = {
        "meta": {
            "source_xlsx": src_rel,
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ticket_count_requested": len(rows),
            "ticket_count_ok": len(entries),
            "errors": errors,
        },
        "entries": entries,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(
        f"Wrote {len(entries)} entries to {args.out} ({len(errors)} errors)",
        file=sys.stderr,
    )
    if errors[:5]:
        print("Sample errors:", errors[:5], file=sys.stderr)


if __name__ == "__main__":
    main()
