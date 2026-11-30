# Validation

**Recommended business rules and edge cases**

**Rules**
- **Open deal** means the deal's `CRM Deal Status.type` is neither `Won` nor `Lost`. The INNER join drops deals with no status or an unknown status, the same way `get_ongoing_deals` does.
- **Stale** means the deal was created more than 14 days ago and has no activity since the cutoff. The cutoff is a rolling `now − 14 days`, at datetime precision.
- **Activity** is the creation of any of these on the deal:
  - an FCRM Note
  - a CRM Task
  - a CRM Call Log
  - a `Comment` with `comment_type='Comment'`
  - a status change, read from the `from_date` of the `status_change_log` row
- These don't count as activity: emails, WhatsApp messages, field edits, assignments, likes, and edits to existing tasks or notes. The AC lists exactly five sources, and keeping to that list makes the count predictable.
- **Deal creation acts as the floor.** Deal insert always writes the first status-change log row (`add_status_change_log`). Because of that, a deal converted from a lead with older notes is not stale just because those notes are old. This also matches the AC rule that a deal with no activity uses its creation date.
- **The Dashboard period filter does not change this card.** Staleness is measured from now. The tooltip says: "Open deals with no note, task, call, comment or status change in the last 14 days".
- **User filter:** Managers and admins get the selected `deal_owner`, or all deals when no owner is selected. A Sales User is always forced to their own deals, both in `get_dashboard`/`get_chart` and in the new `get_stale_deal_names`. That stops the click-through from leaking other users' deal names.

**Edge cases**
- No stale deals: the card shows `0`. Clicking it opens an empty Deals list, because `name in []` matches no rows, with the "Stale deals" banner showing.
- The list is fetched when the user clicks, not when the card loaded. If someone logs activity in between, the list reflects the current state. Both use the same helper, so the rule is always identical.
- The card counts with `frappe.qb`, which doesn't apply permissions, the same as the existing cards. The list goes through `get_data`, which does. Where hierarchy permissions narrow a manager's view, the list can be smaller than the count. That matches how the existing cards behave today and is not new.
- Editing the dashboard: clicking does nothing in edit mode. Removing the card and saving persists the removal. The patch only runs once and never re-adds the card.
- `?stale=1` on Deals never writes into the saved view, because it goes through `default_filters`. Clicking Clear returns the list to the user's normal view.

**Tests (AC6, AC7)**
- New backend cases:
  - A stale open deal is counted.
  - An open deal with a note from the last 14 days is excluded.
  - An old Won deal and an old Lost deal are excluded.
  - The owner filter works.
  - The names returned equal the count.
- The existing Python suites and `yarn test:run` must still pass. No other `get_*` card functions change.
