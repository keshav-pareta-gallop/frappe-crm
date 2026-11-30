# Implementation Approach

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
