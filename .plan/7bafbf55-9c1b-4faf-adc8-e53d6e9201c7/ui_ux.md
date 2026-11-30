# UI/UX

**Recommended: reuse the existing frappe-ui `NumberChart` card exactly as-is. Add one click handler and one filter badge on the Deals list.**

- **Card:** rendered by the existing `number_chart` branch in `DashboardItem.vue`, which wraps `Tooltip` and `NumberChart` (`rounded shadow`, `!items-start`). It shows the title "Stale deals", the value, and the tooltip "Open deals with no activity in the last 14 days". There is no delta line because the backend sends no `delta`, which matches how `NumberChart` already handles missing deltas. No new component and no new styles.
- **Placement:** in the default layout and the patch, it takes row 2, column 3 (`x:8,y:2,w:4,h:3`), the left part of today's empty spacer. Users can move or remove it in edit mode like any card, and can add it back from **Add Chart → Number Chart → Stale Deals**.
- **Interaction:** clicking the card (outside edit mode) opens `/deals/view/list?stale=1[&user=…]`. In edit mode the grid already sets `pointer-events-none`, so clicking does nothing there. The card already has `cursor-pointer`.
- **Deals list:** standard `ViewControls` list, scoped to the stale deals. A frappe-ui `Badge` ("Stale deals · 14d+", theme orange, with an `x`) sits in the header next to `ViewBreadcrumbs`. Clicking `x` clears `?stale` and returns the normal list. The user's existing filters, sort and columns still apply on top. Saved views are not modified.
- **Dashboard filters:** changing the user filter re-fetches the card through the existing `get_dashboard` call. Changing the date range has no effect on this card, and the tooltip explains why.

The prototype below approximates frappe-ui tokens. Click the Stale deals card to see the drill-down, and clear the badge to go back.
