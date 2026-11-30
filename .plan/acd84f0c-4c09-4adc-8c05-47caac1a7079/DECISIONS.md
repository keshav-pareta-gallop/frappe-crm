# Locked Decisions for Story acd84f0c-4c09-4adc-8c05-47caac1a7079

## Implementation Approach
**Recommended approach:** build everything inside the existing Frappe app, using hooks and files that already exist. Add no new services, dependencies or doctypes.

### Backend (crm/)
1. **Fields on CRM Task** (`crm_task.json`) — add `remind_me` and a hidden `reminder_sent_at`. **FCRM Settings** gets `enable_task_reminders` and `default_task_reminder`. **CRM Notification.type** gets a new option, `Reminder`.
2. **Task logic in `crm_task.py`**
   - `CRMTask.validate()`:
     - On a new task that has a due date and no `remind_me` value, copy in the default from FCRM Settings.
     - On an existing task where `due_date` or `remind_me` changed, clear `reminder_sent_at`.
   - Shared helpers, so the job, the API and the tests all use one definition:
     - `REMINDER_OFFSETS` maps each option to a time offset.
     - `get_reminder_time(due, option)`
     - `get_overdue_conditions(user=None)`
3. **Scheduler job** — add `send_task_reminders()` in `crm_task.py` and register it in `crm/hooks.py` under the existing cron key `"*/5 * * * *"` (next to the lead-sync job).
   - If `enable_task_reminders` is off, it returns immediately.
   - The query selects tasks that have a reminder option other than None and a due date, are not Done or Canceled, have an assignee and have an empty `reminder_sent_at`. It uses one `OR` clause per option, in the form `due_date <= now + offset`.
   - For each task, in a single transaction, it inserts a `CRM Notification` (type Reminder, to the assignee, linked to the task and its lead or deal) and sets `reminder_sent_at` with `frappe.db.set_value(..., update_modified=False)`. Then it commits.
   - Because `reminder_sent_at` is checked before inserting, each reminder fires exactly once, even when the job is re-run.
   - It does not reuse `notify_user()`, because that function skips notifications when the owner and the assignee are the same person, and reminders must still go out in that case.
4. **Notifications API** (`crm/api/notifications.py`)
   - `get_hash`: Reminder returns `#tasks`.
   - When a reminder's task has no lead or deal, return `route_name: "Tasks"` so the click opens the task on the Tasks page.
5. **Dashboard** (`crm/api/dashboard.py`) — add `get_overdue_tasks(from_date, to_date, user)`. It returns the same shape as the other number cards, plus a `route` field. It counts tasks that are overdue right now, so the date range does not apply. It filters on `assigned_to = user`, and `get_dashboard` already forces `user` to the session user for Sales Users. `create_default_manager_dashboard` gets an `overdue_tasks` number card in the current spacer slot (x 8, y 2, w 4), and the spacer shrinks to x 12, w 8.
6. **Overdue list filter** — in `crm/api/doc.py:get_data`, add one guarded branch for `doctype == "CRM Task"` when `default_filters` contains `overdue`:
   - Remove the `overdue` flag and set `due_date < now`.
   - Narrow any status filter the user already has to exclude Done and Canceled (the logic is a pure helper `apply_overdue_filter(filters)` in `crm_task.py`).
   - For a Sales User who is not a manager, force `assigned_to` to the session user.
   - This works in the list and kanban views and combines with the existing filters. When the flag is absent, the code path does not change.
7. **Patch** `crm/patches/v1_0/add_task_reminders.py` (in the `post_model_sync` section of `patches.txt`):
   - Set the two settings defaults, because default values on a single doctype are not applied to existing sites.
   - Add `remind_me` after `due_date` in the existing "CRM Task-Quick Entry" layout if it is missing.
   - Add the `overdue_tasks` card to the existing "Manager Dashboard" layout if it is missing.
   - Existing task rows are not changed. Their `remind_me` stays empty, so old tasks never trigger a flood of reminders.
   - Also update `install.py` so new sites get the updated quick-entry layout.

### Frontend (frontend/src)
- `utils/overdue.js` (new, pure functions): `isOverdue(task, now)`, `getOverdueDuration(due, now)` and `formatOverdueLabel(due, now)`, which returns labels like "Overdue 2d", "Overdue 3h" or "Overdue 15m".
- `components/OverdueBadge.vue` (new, small): a frappe-ui `Badge` with `theme="red"` and a tooltip showing the exact due time.
- `pages/Tasks.vue`:
  - An "Overdue" toggle button in a quick-filter row, stored in the route query as `?overdue=1`. It passes `{ overdue: 1 }` through the existing ViewControls `filters` prop (default_filters), and an `assigned_to` query parameter from the Dashboard is applied as a normal filter.
  - The badge appears in the kanban card actions slot and in the list view through `TasksListView.vue` on the `due_date` cell.
- `components/Activities/TaskArea.vue`: the badge appears next to the due date on the Lead and Deal Tasks tab.
- `components/Notifications.vue`: Reminder items show a clock icon instead of the sender's avatar, and `getRoute` handles `route_name === 'Tasks'` by going to `{name:'Tasks', query:{open: task}}`. Tasks.vue already supports the `open` parameter.
- `components/Dashboard/DashboardItem.vue`: when a number card's `item.data.route` is set and the dashboard is not being edited, clicking the card calls `router.push(route)`. Cards without a route behave as before.
- `components/Settings/GeneralSettings.vue`: an "Enable task reminders" `Switch` and a "Default reminder" `FormControl` select, following the existing rows.

### Tests
- **Backend** — `test_crm_task.py`, with new cases for:
  - the reminder time for each option
  - no duplicate reminders across two job runs
  - reset when the due date or reminder changes
  - Done and Canceled tasks being skipped
  - the settings toggle
  - the default reminder being applied
  - the `apply_overdue_filter` merge
- **Backend** — `crm/tests/test_dashboard_overdue.py`: the overdue count, and the user and role scoping.
- **Frontend unit** — `frontend/tests/unit/overdue.test.js`.
- **End-to-end** — `e2e/pages/tasks.page.ts` and `e2e/pages/dashboard.page.ts` (page objects), plus `e2e/tests/task-reminders.spec.ts`. Test data is set up through the existing `e2e/helpers/frappe.ts` REST helpers, for example creating a task whose due date is in the past.

**Rationale:** each change goes into a pattern the codebase already has: the scheduler cron key, CRM Notification, `GeneralSettings` switches, the `get_<name>` lookup for dashboard cards, the ViewControls `default_filters` prop and `patches.txt`. Every new behaviour only runs when a new flag or field is present, which keeps the constraint against changing existing behaviour.

## Data Mapping
**Recommended:** add fields only, with no new tables. Every change extends an existing doctype through its JSON definition, which `bench migrate` syncs, and one post-model-sync patch backfills settings and layouts.

```mermaid
erDiagram
    CRM_TASK {
        bigint name PK "autoincrement, existing"
        varchar title "existing"
        varchar status "existing: Backlog Todo In Progress Done Canceled"
        datetime due_date "existing"
        varchar assigned_to FK "existing, Link User"
        varchar reference_doctype "existing"
        varchar reference_docname "existing"
        varchar remind_me "NEW Select, blank None At due time 15 minutes before 1 hour before 1 day before"
        datetime reminder_sent_at "NEW hidden, read_only, no_copy"
    }
    CRM_NOTIFICATION {
        varchar name PK "existing"
        varchar type "existing Select, NEW option Reminder"
        varchar to_user FK "existing"
        varchar from_user FK "existing"
        varchar notification_type_doctype "CRM Task for Reminder"
        varchar notification_type_doc "task name"
        varchar reference_doctype "CRM Lead or CRM Deal"
        varchar reference_name "lead or deal id"
        text notification_text "existing"
        int read "existing"
    }
    FCRM_SETTINGS {
        int enable_task_reminders "NEW Check default 1"
        varchar default_task_reminder "NEW Select default 1 hour before"
    }
    CRM_DASHBOARD {
        varchar name PK "Manager Dashboard"
        longtext layout "JSON, NEW item overdue_tasks"
    }
    USER {
        varchar name PK
    }
    USER ||--o{ CRM_TASK : "assigned_to"
    CRM_TASK ||--o{ CRM_NOTIFICATION : "notification_type_doc"
    USER ||--o{ CRM_NOTIFICATION : "to_user"
```

### Field changes
| Doctype / table | Field | Type | Details | Existing data |
|---|---|---|---|---|
| CRM Task (`tabCRM Task`) | `remind_me` (label "Remind me") | Select | Options are blank, `None`, `At due time`, `15 minutes before`, `1 hour before` and `1 day before`. It is placed after `due_date` in `field_order`. A blank value means "not chosen", so the settings default applies on insert. `None` means the user opted out. | Stays NULL, so existing tasks get no reminders |
| CRM Task | `reminder_sent_at` | Datetime | `hidden`, `read_only`, `no_copy`. It is the only guard against sending a reminder twice. | Stays NULL |
| CRM Notification | `type` | Select (existing) | Adds `Reminder` to `Mention, Task, Assignment, WhatsApp`. The column is varchar, so no data is migrated. | No change |
| FCRM Settings (single doctype) | `enable_task_reminders` | Check | default 1, in the Settings tab after `auto_reopen_on_new_communication` | The patch sets it to 1 |
| FCRM Settings | `default_task_reminder` | Select | Same options as `remind_me` without the blank one. Default is `1 hour before`. `depends_on: enable_task_reminders` | The patch sets it to `1 hour before` |
| CRM Fields Layout "CRM Task-Quick Entry" | layout JSON | — | `remind_me` is added under `due_date` in `column_9XjK` | The patch adds it only if missing |
| CRM Dashboard "Manager Dashboard" | layout JSON | — | Adds `{"name":"overdue_tasks","type":"number_chart","tooltip":"Tasks past their due date that are not done or canceled","layout":{"x":8,"y":2,"w":4,"h":3,"i":"overdue_tasks"}}`. The spacer becomes `x 12, w 8`. | The patch appends the card only if it is missing. On a customised layout, the spacer is not moved and the card goes into the first free row. |

### Index
- Add `search_index: 1` on `CRM Task.due_date`. Both the scheduler query and the overdue count filter on it.
- This is a non-destructive DDL change, applied by migrate.

### Patch
`crm/patches/v1_0/add_task_reminders.py`, listed under `[post_model_sync]` in `crm/patches.txt`.
- It is idempotent and does not change any rows in `tabCRM Task`.

**Rationale:** the destination already has every table involved: CRM Task, CRM Notification, FCRM Settings and CRM Dashboard. Reminders are one-per-task state, so a single `reminder_sent_at` column is simpler than a separate log table and gives the "exactly once" guarantee directly. Leaving existing tasks' `remind_me` empty satisfies "without changing existing task data" and avoids a burst of reminders for historical tasks on upgrade.

## UI/UX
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
Artifacts: `artifacts/task_reminders___overdue___ui_prototype.html`

## Validation
**Recommended business rules and edge cases**

### Reminder timing
- `reminder_time = due_date - offset`. The offsets are 0, 15m, 1h and 1d. `None` or blank means there is no reminder time.
- The job sends a reminder when all of these hold:
  - reminders are enabled in settings
  - `reminder_time <= now`
  - `status not in (Done, Canceled)`
  - `assigned_to` is set
  - `reminder_sent_at IS NULL`
- **Catch-up:** if the reminder time is already past when a task is saved (for example, "1 day before" on a task due in 2 hours), the reminder fires on the next 5-minute run rather than being skipped. Tasks that are already overdue still get their one reminder. This beats a silent miss, and it only applies to tasks that have a reminder set.
- All times use the system time zone (`frappe.utils.now_datetime()`), the same as the existing `due_date` handling.

### Defaults
- The settings default applies **only on insert**, and only when `due_date` is set and `remind_me` is blank.
- An explicit `None` is respected.
- A task with no due date keeps `remind_me` blank.

### Reset
- On update, if `due_date` or `remind_me` changed, set `reminder_sent_at = None`.
- Reassigning a task or changing its status does not reset the reminder, so moving a task back from Done does not send a second reminder for the same due time.

### Settings toggle
- When `enable_task_reminders = 0`, the job sends nothing and does not mark tasks.
- When the toggle is switched back on, tasks whose reminder time has passed and that were never reminded will fire on the next run. This is intended, and it is documented in the settings description.

### Overdue
- A task is overdue when `due_date < now` and `status not in (Done, Canceled)`.
- Tasks without a `due_date` are never overdue.
- The backend `get_overdue_conditions` and the frontend `isOverdue` use the same definition, and both are tested.

### Overdue label
- The duration is rounded down to the largest unit: under 1h shows "Overdue Nm", under 24h shows "Overdue Nh", otherwise "Overdue Nd".
- The minimum is "Overdue 1m".
- The tooltip shows the full due date and time.

### Role scoping (AC 9)
- This is done **without changing CRM Task permissions**, because the locked Security constraint says no changes. Only the new surfaces are scoped:
  - Reminders only ever go to `assigned_to`. CRM Notification already has a `to_user` permission query.
  - The overdue dashboard count: `get_dashboard` and `get_chart` already force `user = session user` for Sales Users who are not managers.
  - The Overdue quick filter: the backend forces `assigned_to = session user` for Sales Users in the `overdue` branch.
- Sales Managers and System Managers see everyone's overdue tasks, optionally narrowed by the Dashboard user filter.
- Existing task visibility in the normal Tasks list is left as it is today.

### Filter combination
- The Overdue filter is combined with AND alongside the user's filters.
- If the user already has a `status` filter, it is narrowed to exclude Done and Canceled.
- If the user already has a `due_date` filter, the overdue condition `due_date < now` replaces it while the toggle is on. This is shown in the UI, because the toggle replaces that filter chip.

### Errors and robustness
- The job processes each task in its own try/except. On failure it calls `frappe.log_error(title="Task reminder failed")`, rolls back that task and continues.
- If the assignee user is disabled, that task is skipped and `reminder_sent_at` is set, so it does not retry forever.
- If the linked lead or deal was deleted, the notification is still sent and routes to the Tasks page.

### Notification content
- `notification_text` is built server-side with escaped title and due time, using `frappe.utils.escape_html` and `format_datetime`. The frontend already applies `sanitizeHTML`.

### Testing
- Backend: freeze time with `frappe.tests.utils.change_settings` and `freeze_time` (both already used in Frappe tests) to cover every option at its boundary, the timestamps just before and just after.
- Existing suites must stay green, with no edits to existing tests other than the default-dashboard layout assertion, if one exists.
