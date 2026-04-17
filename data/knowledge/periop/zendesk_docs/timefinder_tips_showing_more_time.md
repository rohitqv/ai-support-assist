---
zendesk_doc_scope: conditional
zendesk_doc_target_category: timefinder
zendesk_doc_target_tier: 2
zendesk_doc_target_issue_type: Cannot find Block time or Open Time
zendesk_doc_match_tag_substring: timefinder
zendesk_doc_match_text_any: block time|open time|timefinder|cannot find|can't find|no slots|not finding
---

# Periop | Timefinder | Tips for showing more time in Timefinder

## Article type

Zendesk knowledge base article (end-user guidance).

## When to use

**Tier 2 · Timefinder · Cannot find Block time or Open Time** — tickets about TimeFinder not showing enough slots, missing OR times, or “no results” when booking surgery (including visibility into block vs. open time).

---

When using TimeFinder and searching for a slot to book a surgery, it's important to be aware that certain filters and settings may limit or exclude some available results from showing.

This guide will help you understand why results might not appear and how to adjust your search to maximize visibility into what's available.

---

## Things You Should Know Before You Start

Here are some key system behaviors that may impact which slots are shown:

### Procedure vs. Room Type Compatibility

Some OR rooms are configured to accept only procedures from specific service lines. If your procedure doesn’t align with the allowed service for that room, the room may not show up as an option.

### Robotic vs. Non-Robotic Procedures

TimeFinder applies filtering based on robotic capabilities. If you're searching for a robotic procedure in a location not equipped for robotic surgeries (or vice versa), those rooms may be excluded. This filtering logic is driven by a stack-based configuration.

### Procedure and Service Association

Some procedures are linked to multiple service lines. If a filter is applied for a specific service line, it may unintentionally exclude procedures associated with other lines.

---

## How to Maximize Your Search Results

Now that you're aware of what might impact the visibility of results, here's how to run a generic search to better understand the available slots.

> ⚠️ **Important:** This search is for **visibility only**.  
> Do **not** submit the request, as the OR Scheduling Team will receive it.

Here’s how to set up your search:

- **Patient Name:** Use `test` or any placeholder value.
- **Surgeon:** Select the relevant surgeon.
- **Timeline:** Choose any time range you want to check. You can view up to **6 months** of block time in advance.
- **Procedure:** Select the procedure you want.
- **Service:** Leave as autofilled.
- **Case Length / Duration:** Set to **0 minutes**.

Under **Filter Results → Surgeon Conflicts**, uncheck the following:

- Hide Unauthorized Locations.
- Hide unavailable slots due to Clinic/PTO/Admin Time.
- Hide unavailable slots due to Surgeon’s OR Cases.

This setup will give you the broadest view of available options. Once you've reviewed the results, you can apply filters more selectively as needed.

**Screenshot:** `Screenshot 2025-04-16 at 10.27.30.png` *(attach in Zendesk as needed.)*

---

## Still Not Seeing What You Expect?

You can use the **Waitlist** option if the red banner pops up for you to see even more times. We will only suggest some waitlist options if there **are** potential matches. These are not guarantees that you will be able to use the time, but you certainly can request the time.

---

## Need Help? We're Here for You

If you're still not seeing what you expected after adjusting your search, please open a support ticket. To help us investigate faster, include a screenshot of your search settings and provide the following information:

- Surgeon Name.
- Surgery Date.
- Procedure Name.  
  *(Please specify if you typed it manually or selected it from the dropdown.)*
- Service Line.
- Case Length/Duration.
- Which type of slot are you looking for?  
  Surgeon-owned block, group-owned block, or open time?
