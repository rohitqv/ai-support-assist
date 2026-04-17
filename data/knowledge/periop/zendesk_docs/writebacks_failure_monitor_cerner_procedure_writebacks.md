---
zendesk_doc_scope: conditional
zendesk_doc_target_category: writebacks
zendesk_doc_target_issue_type: Failure Monitor — Cerner Procedure Writebacks (Banner / VPN)
zendesk_doc_match_text_any: writeback|Automation in Progress|Failure Monitor|Banner|Cerner|Rhapsody|qventus_internal_alert|INT-|VPN|periop@qventus.com|Jackson|auto-release|block release writeback
---

# Periop | Writebacks | Failure Monitor — Cerner Procedure Writebacks

## Article type

Internal Tier 2 / Data Integration runbook (Banner + Jackson notes).

## Example alert

*[Attach your internal screenshot of the procedure writeback alert here. Example filename used in Zendesk: `b51644ae-1bd1-44bc-9ac3-0388998dd48e.png`]*

---

## Background (Banner)

This path is **specific to Banner** and should be treated as **high P1**, near **P0**.

An **alert email** is sent to **periop@qventus.com** when **Timefinder requests** remain in the **“Automation in Progress”** queue **longer than 24 hours**. That usually means the **writeback data interface** with Banner is **down**. At Banner, traffic goes through their **VPN** connection, which **can drop** intermittently.

**Routing**

- Tickets are tagged **`qventus_internal_alert`** and routed to **Tier 2** (typically **Data Integration**).
- **Not** a standard Tier 1 workflow — expect **Data Integration** involvement.

---

## Jackson-specific note

A **Jackson** incident showed that some **block owners** failed **block release writebacks** because of **missing auto-release configuration in Cerner**, **not** because Timefinder requests were stuck in **“Automation in Progress.”**

- **ENT/PED** and **NRS** blocks were affected.
- **ENT/PED** is configured as a **no-release** block; many **NRS** slots use **`auto_release_days = 0`**.

**How block release writebacks interact with Cerner**

Block release writebacks depend on Cerner’s **auto-release** configuration to know **where** the block is released. If a block owner has **no** auto-release policy, the writeback can **fail**.

At Jackson, **52** slot names were configured with **`auto_release_days = 0`** at the time of the write-up.

See **[INT-1657](https://qventus.atlassian.net/browse/INT-1657)** and the **screenshot** attached to that ticket / internal docs for full context.

---

## Support team — Tier 2 troubleshooting (Banner / stuck automation)

1. Open **Automation in Progress** on Banner:  
   [Periop Activity — Automation tab](https://bannerhealth.qventus.com/periop/activity?sort=last-updated&tab=AUTOMATION)

2. Check for **Timefinder requests** that are stuck **without** clear **red** automation errors.

3. Once **stuck requests** are confirmed:
   - Create an **INT** Jira **escalation** ticket.
   - Include **Timefinder slot request IDs** (URLs) in the ticket.
   - Mark priority **P1**.
   - Post the ticket link in Slack **`#integration`**.

4. **INT** checks **writeback API interfaces** in **Rhapsody** (see internal screenshot / runbook).

5. If interfaces are **healthy** and the issue is **not** on the Qventus side, **INT** contacts **Banner IT** and asks them to **restart VPN**.

6. After Banner IT restarts VPN, return to **Automation in Progress** and confirm **all** previously stuck Timefinder requests **process** through.

---

## References

- **Failure Monitor / Planned Action (ATC example):**  
  [ATC — Decision / Planned Action — Failure Monitor](https://bannerhealth.qventus.com/atc/decision/plannedaction/617/change/?_changelist_filters=q%3DFailure%2BMonitor)

- **Jira:**  
  [INT-1657](https://qventus.atlassian.net/browse/INT-1657)
