# Implementation Approach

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
