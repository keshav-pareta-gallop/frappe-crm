# Locked Decisions for Story a9170c8e-41bf-4cfa-84e5-291d57d692a5

## Implementation Approach
**Recommended: one shared backend query for staleness, used by both the card and the Deals list click-through. No schema change and no new doctype.**

**Backend: `crm/api/dashboard.py`**
- Add `STALE_DEAL_DAYS = 14` and one helper, `_stale_deals_query(user)`. It is the only place the staleness rule lives:
  - `CRM Deal` joined with `CRM Deal Status`, where `Status.type NOT IN ('Won','Lost')`. This is the same join and condition `get_ongoing_deals` uses.
  - `Deal.deal_owner == user` when `user` is set. This is the same user filter as the existing deal cards.
  - `Deal.creation < cutoff`, where `cutoff = now_datetime() - 14 days`.
  - A `NOT EXISTS` check with `creation >= cutoff` against each activity source:
    - `FCRM Note`, `CRM Task` and `CRM Call Log`, matched on `reference_doctype='CRM Deal'` and `reference_docname=Deal.name`
    - `Comment`, matched on `reference_doctype='CRM Deal'`, `reference_name=Deal.name` and `comment_type='Comment'`
    - `CRM Status Change Log` child rows, matched on `parenttype='CRM Deal'` and `parent=Deal.name`, using `from_date >= cutoff`
- Add `get_stale_deals(from_date, to_date, user)`. It uses the existing `get_<name>` signature, so `get_dashboard` and `get_chart` pick it up through their current `hasattr` dispatch with no changes. It returns `{title: "Stale deals", tooltip, value: count, route: {name: "Deals", query: {stale: 1, user}}}`. The card has no `delta`, because staleness is measured from now and not over a period.
- Add a whitelisted `get_stale_deal_names(user=None)` decorated with `@sales_user_only`. It applies the same Sales User → self override as `get_dashboard` and returns the names from the same helper. The Deals list uses it, so the list and the count always run the same SQL.

**Layout: `crm_dashboard.py`**
- In `default_manager_dashboard_layout()`, add `{"name":"stale_deals","type":"number_chart","layout":{x:8,y:2,w:4,h:3}}` and narrow the existing row-2 spacer to `x:12,w:8`. Nothing else moves.
- Add a patch, `crm.patches.v1_0.add_stale_deals_dashboard_card`, for existing sites. If `stale_deals` is missing from the saved `Manager Dashboard` layout, the patch puts it in the default slot by shrinking the `spacer` item. If there is no spacer, it appends the card at the bottom. Layouts that already have the card are left alone.

**Frontend**
- `DashboardItem.vue`: if `item.data.route` is set and the dashboard is not in edit mode, clicking the number card calls `router.push(item.data.route)`. Existing cards don't return `route`, so they behave as they do today.
- `AddChartModal.vue`: add `{label: 'Stale Deals', value: 'stale_deals'}` so admins can add the card back after removing it.
- `Deals.vue`: when `route.query.stale` is set, call `get_stale_deal_names(user)` and pass `{name: ['in', names]}` to `ViewControls` through its existing `filters` prop. That prop becomes `default_filters` in `crm.api.doc.get_data`, so it is never saved into the user's view. Show a small "Stale deals" banner with a Clear action that removes the query param.

**Why this approach**
- Staleness depends on 5 child sources, so no plain list filter can express it. Filtering by name with the same helper is the only way to guarantee AC5 ("exactly the deals that were counted") without denormalising a `last_activity` field. A denormalised field would need hooks on every activity doctype, which breaks the "minimal change" constraint.
- The route stays short (`?stale=1&user=…`) and survives a page refresh, unlike putting hundreds of names in the URL.

**Tests:** add `crm/tests/test_dashboard_stale_deals.py`, built on `CRMTestCase`, with these cases:
- A stale open deal is counted.
- An open deal with a recent note is excluded.
- A Won deal and a Lost deal, both old, are excluded.
- The user filter limits the count to the owner's deals.
- `get_stale_deal_names` returns exactly the deals that make up the count.

Backdate rows with `frappe.db.set_value(..., 'creation', ...)` or `update_modified=False`.

## UI/UX
**Recommended: reuse the existing frappe-ui `NumberChart` card. The only new UI is a click-through and a filter banner on the Deals list.**

**Dashboard (`pages/Dashboard.vue`, `components/Dashboard/DashboardItem.vue`)**
- The "Stale deals" card renders through the existing `number_chart` branch: frappe-ui `NumberChart` inside `Tooltip`, with the same `rounded shadow` wrapper. It has no new styles and no custom component.
- **Default position:** row 2, `x:8`, width 4, height 3, next to "Avg. time to close a deal". It takes 4 columns from the existing spacer.
- **Content:**
  - Title: "Stale deals".
  - Value: an integer count.
  - No delta or prefix, because a period-over-period comparison doesn't apply.
  - Tooltip: "Open deals with no note, task, call, comment or status change in the last 14 days".
- **Interaction:**
  - The wrapper already has `cursor-pointer`. A click calls `router.push({name:'Deals', query:{stale:1, user}})`, and only does so when not in edit mode.
  - The Sales User picker carries over into `user`. The date range does not.
- In edit mode the card can be dragged and deleted like any other card. It also appears as "Stale Deals" under Number Chart in `AddChartModal`.

**Deals list (`pages/Deals.vue`)**
- With `?stale=1`, a slim banner appears above the list:
  - an info icon
  - "Showing stale deals — open deals with no activity in the last 14 days", plus "· Owner: {full name}" when a user is set
  - a frappe-ui `Button variant="ghost"` labelled "Clear"
- Banner styles use the existing Tailwind tokens: `bg-surface-gray-2`, `text-ink-gray-7`, `text-p-sm`.
- The list, columns, sort and view switcher stay the same. The rows are limited to the counted deals through `default_filters`, so the user's saved view is not changed.
- Clicking Clear runs `router.replace` without `stale`/`user` and returns to the normal list.
- **Empty state:** the existing Deals `EmptyState` shows, with the banner still visible.

The attached prototype shows how the flow works, with the user filter, the card click and Clear. It approximates the frappe-ui look and is not pixel-exact.
Artifacts: `artifacts/stale_deals_card___deals_click-through.html`

## Validation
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
