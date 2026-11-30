# UI/UX

**Recommended UI.** Reuse frappe-ui components and the existing Tailwind tokens only (`text-ink-gray-*`, `bg-surface-*`, `border-outline-*`). The project has no DESIGN.md, so the patterns come from `GeneralSettings.vue`, `Notifications.vue`, `DashboardItem.vue`, `Tasks.vue` and `TaskArea.vue`.

### 1. Task create/edit modal
This is the existing `useDoctypeModal` with the FieldLayout "CRM Task-Quick Entry" layout. A **"Remind me"** select appears directly under **Due Date**. It renders automatically through `Field.vue` as a Select, so no custom component is needed. When a due date is set and nothing is chosen, it shows the default from settings, for example "1 hour before".

### 2. Overdue indicator
A new `OverdueBadge.vue` wraps frappe-ui `Badge` (`theme="red"`, `variant="subtle"`, `size="sm"`) with the text "Overdue 2d" and a frappe-ui `Tooltip` showing the exact due time ("Due Mon, Nov 24, 2026 | 10:00 am"). It appears in three places:
- **Tasks list** (`TasksListView.vue`): next to the due date in the `due_date` cell.
- **Tasks kanban** (`Tasks.vue` `#actions` slot): on the left of the card footer, next to the Lead/Deal link button.
- **Lead/Deal Tasks tab** (`TaskArea.vue`): after the due-date tooltip. The due date text also turns `text-ink-red-4`.

### 3. "Overdue" quick filter
- An outline/toggle `Button` with a red count-less dot icon sits at the start of the existing quick-filter row in `ViewControls`. Tasks.vue passes it through a new optional `#quick-filter-prefix` slot, so other list pages are unaffected.
- When active, it switches to `variant="subtle"` / `theme="red"` with an × to clear, and the URL gets `?overdue=1`.
- It works in both the list and kanban views and combines with the Filter, Sort and quick filters.

### 4. Notifications panel
- A Reminder item shows a clock icon in a gray circle (`size-7`, same slot as `WhatsAppIcon`) instead of the sender's avatar.
- The text reads "**Reminder:** *Call back Acme about pricing* is due at 3:00 pm today", with the usual time-ago line under it.
- Clicking marks it as read and opens the lead or deal on `#tasks`, or opens the Tasks page with that task's modal when there is no linked lead or deal.

### 5. Dashboard
- An **"Overdue tasks"** frappe-ui `NumberChart` card, styled the same as the existing cards, is placed in the current spacer slot of the second row. It shows the count with no delta.
- It respects the user filter.
- Clicking it, outside edit mode, goes to `/crm/tasks/view/list?overdue=1&assigned_to=<user>`.
- The card also appears in the "Add chart" list, because it is driven by the layout name.

### 6. Settings → General
Two rows in the existing `GeneralSettings.vue` style:
- **"Enable task reminders"** with a `Switch`. Description: "Notify assignees before their tasks are due".
- **"Default reminder"** with a `FormControl type="select"`. It is disabled when reminders are off.

### Test hooks
- `data-testid="overdue-badge"`, `data-testid="overdue-quick-filter"` and `data-testid="dashboard-card-overdue_tasks"` are added for the Playwright page objects.
- Everything else uses role and label selectors, matching `leads.page.ts`.

The interactive prototype below covers all six surfaces. Use the tabs to switch between them, toggle Overdue, and click the dashboard card and the notifications.
