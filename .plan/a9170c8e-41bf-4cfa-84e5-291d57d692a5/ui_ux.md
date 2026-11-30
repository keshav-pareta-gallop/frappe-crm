# UI/UX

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
