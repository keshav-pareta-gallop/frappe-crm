# Validation

**Business rules**
- Open means `CRM Deal Status.type` is not Won or Lost. Deals whose status has a blank or Open/Ongoing type count as open, matching `get_ongoing_deals`.
- Stale means last activity < `now() − 14 days`, compared as a datetime, not a date. The boundary is strict: activity exactly 14 days ago still counts as active.
- Activity covers notes, tasks, call logs, user comments (`comment_type='Comment'` only; system comments such as assignments or likes are excluded) and status changes. Edits to deal fields, emails and WhatsApp messages do **not** count, as the AC lists the sources explicitly.
- A deal with no activity falls back to its `creation` date.
- The Dashboard date range is ignored for this card because it is a "right now" snapshot. Its tooltip says "Open deals with no activity in the last 14 days".

**User filter / permissions**
- Sales User: `user` is forced to `session.user`, both in `get_dashboard`/`get_chart` (already the case) and in the new `get_stale_deal_names`.
- Manager with the user filter set: `deal_owner == user`. With no filter set: all deals. This is the same as the existing deal cards.
- The Deals list then applies normal doctype and org-hierarchy permissions. No permission code changes.

**Edge cases & errors**
- No deals, or none stale: the card shows 0. On the Deals list, `name in []` shows an empty list rather than all deals; this is guarded by passing a sentinel when the list is empty.
- If `get_stale_deal_names` fails, Deals shows the normal error toast and falls back to the unfiltered list, with the stale badge hidden.
- The patch is idempotent: it does nothing if `stale_deals` is already in the layout or no dashboard exists.

**Tests (`crm/tests/test_stale_deals.py`, `CRMTestCase`)**
- Stale open deal: `creation` is backdated 20 days and the status log `from_date` is backdated too, with no other activity. It is counted.
- Recently active open deal: backdated, plus an `FCRM Note` created today. It is not counted.
- Won deal and Lost deal, both backdated with no activity. Neither is counted.
- `get_stale_deal_names` returns exactly the counted set.
- The user filter narrows the result to `deal_owner`.

Existing tests must still pass, and the layout only gains one entry, so existing cards and charts are unchanged (AC7).
