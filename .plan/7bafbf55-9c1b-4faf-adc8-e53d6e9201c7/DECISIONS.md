# Locked Decisions for Story 7bafbf55-9c1b-4faf-adc8-e53d6e9201c7

## Implementation Approach
**Recommended: one shared backend query used for both the count and the drill-down. It plugs into the existing `get_<name>` dispatch in `crm/api/dashboard.py`.**

**Backend (`crm/api/dashboard.py`)**
- `_stale_deals_query(user=None)` is a private helper built with frappe.qb. It joins `CRM Deal` to `CRM Deal Status` and keeps deals where `Status.type NOT IN ('Won','Lost')`. Its last-activity value is `GREATEST(deal.creation, COALESCE(MAX(activity_ts), deal.creation))`, taken across:
  - `FCRM Note`: `reference_doctype='CRM Deal'`, `reference_docname`, using `modified`
  - `CRM Task`: same reference fields, using `modified` (completing or editing a task counts)
  - `CRM Call Log`: same reference fields, using `creation`
  - `Comment`: `reference_doctype='CRM Deal'`, `reference_name`, `comment_type='Comment'`, using `creation`
  - `CRM Status Change Log` (child of the deal, `parenttype='CRM Deal'`), using `from_date`
  
  A deal is stale when its last activity is earlier than `now() − 14 days`. When `user` is set, the helper adds `deal.deal_owner == user`, the same rule as `get_ongoing_deals`.
- `get_stale_deals(from_date, to_date, user)` returns the same shape as the other number cards: `{title: "Stale deals", tooltip: "Open deals with no activity in the last 14 days", value}`. It has no `delta`, because a snapshot has no previous period. It ignores `from_date`/`to_date` because staleness is measured from today (see Validation).
- `get_stale_deal_names(user=None)` is a new `@frappe.whitelist()` + `@sales_user_only` endpoint. It forces `user = session.user` for plain Sales Users, the same way `get_dashboard` does, and returns the deal names from the same helper. This keeps the count and the list identical (AC5).
- `STALE_DEAL_DAYS = 14` is a module-level constant. There is no new setting.

**Making the card appear**
- `default_manager_dashboard_layout()` in `crm_dashboard.py`: add a `stale_deals` `number_chart` at `x:8,y:2,w:4,h:3` and shrink the existing spacer to `x:12,w:8`. All other entries stay the same.
- New patch `crm.patches.v1_0.add_stale_deals_to_dashboard` under `[post_model_sync]`. For an existing `Manager Dashboard`, it adds `stale_deals` only if it is missing. It takes the spacer slot if the spacer is present, otherwise it is appended at the next free row. No other layout item is touched.
- `AddChartModal.vue`: add `{label: 'Stale Deals', value: 'stale_deals'}` to `numberCharts`.

**Click-through (frontend)**
- `DashboardItem.vue`: when `item.name === 'stale_deals'` and the dashboard is not in edit mode, clicking goes to `{name:'Deals', query:{stale:'1', user: filters.user || undefined}}`. `filters` is already provided by the Dashboard page.
- `Deals.vue`: when `route.query.stale` is set, it calls `get_stale_deal_names` and only then mounts `ViewControls`, passing `:filters="{ name: ['in', names] }"`. That path uses the existing `default_filters` merge in `crm.api.doc.get_data`, so the user's saved standard view is never overwritten. A dismissible "Stale deals" badge clears the query param.

**Why:** It reuses the dashboard dispatch pattern and the `default_filters` hook that are already there. There are no new doctypes, fields or dependencies. The count and the list come from one query, so they cannot drift apart. Sending names via the API avoids URL-length limits.

## UI/UX
**Recommended: reuse the existing frappe-ui `NumberChart` card exactly as-is. Add one click handler and one filter badge on the Deals list.**

- **Card:** rendered by the existing `number_chart` branch in `DashboardItem.vue`, which wraps `Tooltip` and `NumberChart` (`rounded shadow`, `!items-start`). It shows the title "Stale deals", the value, and the tooltip "Open deals with no activity in the last 14 days". There is no delta line because the backend sends no `delta`, which matches how `NumberChart` already handles missing deltas. No new component and no new styles.
- **Placement:** in the default layout and the patch, it takes row 2, column 3 (`x:8,y:2,w:4,h:3`), the left part of today's empty spacer. Users can move or remove it in edit mode like any card, and can add it back from **Add Chart → Number Chart → Stale Deals**.
- **Interaction:** clicking the card (outside edit mode) opens `/deals/view/list?stale=1[&user=…]`. In edit mode the grid already sets `pointer-events-none`, so clicking does nothing there. The card already has `cursor-pointer`.
- **Deals list:** standard `ViewControls` list, scoped to the stale deals. A frappe-ui `Badge` ("Stale deals · 14d+", theme orange, with an `x`) sits in the header next to `ViewBreadcrumbs`. Clicking `x` clears `?stale` and returns the normal list. The user's existing filters, sort and columns still apply on top. Saved views are not modified.
- **Dashboard filters:** changing the user filter re-fetches the card through the existing `get_dashboard` call. Changing the date range has no effect on this card, and the tooltip explains why.

The prototype below approximates frappe-ui tokens. Click the Stale deals card to see the drill-down, and clear the badge to go back.
Artifacts: `artifacts/stale_deals_card___deals_drill-down.html`

## Validation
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
